"""An optional cloud model for open questions. Off unless [cloud] is set up.

sharing.py decides which projects may be sent. The local model answers about the others, so
their files and commits stay on this computer. The key comes from the GEMINI_API_KEY
environment variable and is only ever sent to Google in a request header.
"""

import asyncio
import base64
import json
import os
import queue
import sys
import threading
import time
from collections import Counter

import httpx

from .config import CONFIG
from .inference import interruptible

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:streamGenerateContent?alt=sse"
WHOLE = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
KEY = "GEMINI_API_KEY"
SECONDS = 12  # for one model turn; the local model takes over after that
AGAIN = 0.4  # seconds before trying a busy model once more
AVOID = 60  # seconds to start with the backup model after the usual one failed
HEAR_SECONDS = 5  # for one transcript; the local one is ready by then


def key():
    """The key, also when it was saved in Windows after this terminal was opened."""
    if value := os.environ.get(KEY):
        return value.strip()
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as settings:
                return str(winreg.QueryValueEx(settings, KEY)[0]).strip()
        except OSError:
            pass
    return ""


def configured():
    return CONFIG.get("cloud", {}).get("provider") == "gemini"


def contents(messages):
    """Our messages in Gemini's format: the system text and the turns."""
    system, turns, waiting = "", [], []

    def add(role, parts):
        if turns and turns[-1]["role"] == role:
            turns[-1]["parts"] += parts
        else:
            turns.append({"role": role, "parts": list(parts)})

    def settle():
        # Every call needs an answer, including any that were not run.
        if waiting:
            add("user", [_result(c, "Not run. Ask again if you need it.") for c in waiting])
            waiting.clear()

    for m in messages:
        if m["role"] == "system":
            system = m["content"]
        elif m["role"] == "tool":
            made = next((c for c in waiting if c["name"] == m["tool_name"]), None)
            if made:
                waiting.remove(made)
                add("user", [_result(made, m["content"])])
            else:  # a lookup Cipher made itself, before asking the model
                add("user", [{"text": f"[Already looked up with {m['tool_name']}]\n{m['content']}"}])
        elif m["role"] == "assistant":
            settle()
            if m.get("parts"):  # returned unchanged: it carries the model's signatures
                add("model", m["parts"])
                waiting.extend(p["functionCall"] for p in m["parts"] if "functionCall" in p)
            elif m["content"]:
                add("model", [{"text": m["content"]}])
        else:
            settle()
            add("user", [{"text": m["content"]}])
    settle()
    return system, turns


def _result(made, text):
    return {"functionResponse": {"name": made["name"], "response": {"result": text},
                                 **({"id": made["id"]} if made.get("id") else {})}}


class Gemini:
    """Streams one model turn, with the same events as the local model."""

    def __init__(self, tools, model=None, transport=None):
        cfg = CONFIG.get("cloud", {})
        self.model = model or cfg.get("model", "gemini-3.5-flash-lite")
        self.backup = cfg.get("backup", "gemini-3.1-flash-lite")
        self.used = self.model  # the one that answered last
        self._avoid = 0.0  # start with the backup until this time
        self.thinking = cfg.get("thinking", "low")
        self.tools = [{"functionDeclarations": [t["function"] for t in tools]}]
        self.transport = transport
        self.seconds, self.usage = 0.0, Counter()
        self._loop = self._client = None

    def _connection(self):
        """One client on one background loop, so only the first question waits to connect."""
        if not self._loop:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, daemon=True).start()
            self._client = httpx.AsyncClient(transport=self.transport, timeout=SECONDS,
                                             limits=httpx.Limits(keepalive_expiry=300))
        return self._loop, self._client

    def connect(self):
        """Open the connection early. Nothing about the user is sent."""
        loop, client = self._connection()

        async def touch():
            try:
                await client.get(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}",
                                 headers={"x-goog-api-key": key()})
            except httpx.HTTPError:
                pass
        asyncio.run_coroutine_threadsafe(touch(), loop)

    def hear(self, wav, names, cancel, model=None):
        """What a recording says, and what went wrong. Either can be None."""
        model = model or CONFIG.get("cloud", {}).get("speech_model", "gemini-transcribe-1")
        # The default mode is literal. The other one rewrites what was said and follows spoken edits.
        body = {"contents": [{"role": "user", "parts": [
                    {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode()}}]}],
                "generationConfig": {"audioTranscriptionConfig": {"languageCodes": ["en-US"], "customVocabulary": names}}}
        loop, client = self._connection()

        async def read():
            reply = await client.post(WHOLE.format(model), json=body, headers={"x-goog-api-key": key()})
            if reply.status_code != 200:
                return None, _problem(reply.status_code, reply.text)[0]
            parts = reply.json()["candidates"][0].get("content", {}).get("parts", ())
            return " ".join("".join(p.get("text", "") for p in parts).split()) or None, None

        try:
            done = asyncio.run_coroutine_threadsafe(interruptible(read, cancel, HEAR_SECONDS), loop).result()
            return done or (None, None)
        except TimeoutError:
            return None, "Gemini took too long to transcribe"
        except (OSError, httpx.HTTPError):
            return None, "I can't reach Gemini"
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return None, "Gemini sent something I couldn't read"

    def __call__(self, messages, cancel, limit):
        """One model turn. A busy model gets a second try, then the backup answers: each model has its own limit."""
        order = [self.model, self.model, self.backup]
        if self.backup in ("", self.model):
            order.pop()
        elif time.monotonic() < self._avoid:
            order = [self.backup, self.model]
        problem = kind_of = None
        for number, model in enumerate(order):
            if number and model == order[number - 1]:
                if kind_of != "busy":
                    continue
                if cancel.wait(AGAIN):
                    return
            problem, started, self.used = None, False, model
            for kind, value in self._turn(model, messages, cancel):
                if kind == "failed":
                    problem, kind_of = value
                else:
                    started = True
                    yield kind, value
            if not problem:
                if model == self.model:
                    self._avoid = 0.0
                return
            if started or kind_of == "final":
                break  # half an answer was given already, or no model would do better
            if model == self.model:
                self._avoid = time.monotonic() + AVOID
        yield "failed", problem

    def _turn(self, model, messages, cancel):
        events, started = queue.Queue(), time.perf_counter()
        system, turns = contents(messages)
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": turns, "tools": self.tools,
                "generationConfig": {"maxOutputTokens": 4096}}  # includes thinking
        if self.thinking:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking}

        loop, client = self._connection()

        async def read():
            parts = []
            async with client.stream(
                    "POST", URL.format(model), json=body, headers={"x-goog-api-key": key()}) as reply:
                if reply.status_code != 200:
                    detail = (await reply.aread()).decode("utf-8", "replace")
                    events.put(("failed", _problem(reply.status_code, detail)))
                    return
                usage = {}
                async for line in reply.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = json.loads(line[5:])
                    usage = chunk.get("usageMetadata") or usage
                    for candidate in chunk.get("candidates", ())[:1]:
                        for part in candidate.get("content", {}).get("parts", ()):
                            parts.append(part)
                            if part.get("text") and not part.get("thought"):
                                events.put(("text", part["text"]))
                self.usage.update({k: v for k, v in usage.items() if isinstance(v, int)})
                self.usage["requests"] += 1
                if calls := [(p["functionCall"]["name"], dict(p["functionCall"].get("args") or {}))
                             for p in parts if "functionCall" in p]:
                    events.put(("parts", parts))
                    events.put(("calls", calls))

        async def work():
            try:
                await interruptible(read, cancel, SECONDS)
            except TimeoutError:
                events.put(("failed", ("Gemini took too long", "slow")))
            except (OSError, httpx.HTTPError):
                events.put(("failed", ("I can't reach Gemini", "final")))
            except (ValueError, KeyError, TypeError, AttributeError):
                events.put(("failed", ("Gemini sent something I couldn't read", "other")))
            finally:
                events.put(None)

        asyncio.run_coroutine_threadsafe(work(), loop)
        while (event := events.get()) is not None:
            yield event
        self.seconds += time.perf_counter() - started


def _problem(status, detail):
    """What to tell the user, and whether trying again could help."""
    if status == 429:
        return "Gemini's usage limit is reached", "limit"
    if status in (401, 403) or "API_KEY" in detail or "API key" in detail:
        return "Gemini didn't accept the key", "final"
    print(f"        [Gemini error {status}: {' '.join(detail.split())[:300]}]")
    return "Gemini isn't available", "busy" if status >= 500 else "other"
