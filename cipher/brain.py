"""Turns a request into spoken sentences.

1. Fast path: a tool's regex matches, so it runs with no LLM call at all.
2. Otherwise the local LLM answers or picks a tool. A tool's result is already a
   speakable sentence, so it is read out directly instead of paying for a second
   LLM pass (set direct=False on a tool to let the LLM interpret the result).
"""
import re
from threading import Event
from typing import Iterator

import ollama

from . import tools
from .config import CONFIG

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
MAX_TOOL_ROUNDS = 3


def system_prompt() -> str:
    # Keep this static: Ollama caches the processed prefix, so any change
    # (such as inserting the current time) forces a slow re-read every turn.
    return (
        "You are Cipher, a voice assistant on a Windows laptop. Your replies are read aloud: "
        "answer in one or two short plain sentences, with no markdown, lists or emoji. "
        "Use a tool only when the request needs one, and never claim to have done something "
        "without calling its tool. If no tool can do it, say so. "
        f"Apps you can open: {', '.join(CONFIG['apps'])}."
    )


class Brain:
    def __init__(self, client=None):
        self._client = client or ollama.Client()
        self._history: list[dict] = []

    def warm_up(self) -> None:
        """Load the model and cache the system prompt and tool definitions."""
        for _ in self._chat([{"role": "user", "content": "Hi"}], max_tokens=1):
            pass

    def reply(self, text: str, cancel: Event) -> Iterator[str]:
        """Yield the reply one sentence at a time."""
        self._remember({"role": "user", "content": text})
        fast = tools.match(text)
        if fast is not None:
            self._remember({"role": "assistant", "content": fast})
            yield fast
            return

        for _ in range(MAX_TOOL_ROUNDS):
            content, calls, buffer = "", [], ""
            for chunk in self._chat(self._history):
                if cancel.is_set():
                    break
                calls.extend(chunk.message.tool_calls or [])
                content += chunk.message.content or ""
                buffer += chunk.message.content or ""
                *done, buffer = SENTENCE_END.split(buffer)
                yield from (s for s in done if s.strip())
            if cancel.is_set():
                self._remember({"role": "assistant", "content": content or "(interrupted)"})
                return
            if buffer.strip():
                yield buffer.strip()
            if not calls:
                self._remember({"role": "assistant", "content": content})
                return

            self._remember({"role": "assistant", "content": content, "tool_calls": calls})
            all_direct = True
            for call in calls:
                name = call.function.name
                result = tools.run(name, dict(call.function.arguments or {}))
                self._remember({"role": "tool", "tool_name": name, "content": result})
                if tools.is_direct(name):
                    yield result
                else:
                    all_direct = False
            if all_direct:
                return
        yield "Sorry, I got stuck on that one."

    def _chat(self, messages: list[dict], max_tokens: int | None = None):
        cfg = CONFIG["llm"]
        return self._client.chat(
            model=cfg["model"],
            messages=[{"role": "system", "content": system_prompt()}, *messages],
            tools=tools.functions(),
            stream=True,
            think=False,
            keep_alive=cfg["keep_alive"],
            options={
                "num_thread": cfg["threads"],
                "num_ctx": cfg["context"],
                "num_predict": max_tokens or cfg["max_tokens"],
                "temperature": 0.2,
            },
        )

    def _remember(self, message: dict) -> None:
        # Trim only when a new request arrives, and in bulk: each trim
        # invalidates Ollama's prompt cache.
        if message["role"] == "user" and len(self._history) >= CONFIG["llm"]["max_history"]:
            self._history = self._history[len(self._history) // 2:]
            while self._history and self._history[0]["role"] != "user":
                self._history.pop(0)
        self._history.append(message)
