"""Turns a request into spoken sentences.

1. Fast path: a tool's regex matches, so it runs with no LLM call at all.
2. Otherwise the local LLM answers or picks a tool. A tool's result is already a
   speakable sentence, so it is read out directly instead of paying for a second
   LLM pass (set direct=False on a tool to let the LLM interpret the result).

A tool may return a Confirm instead of acting. Its action then waits here for the
user's next words. Only those words can approve it; nothing the LLM says can.
"""
import re
import time
from threading import Event
from typing import Iterator

import ollama

from . import tools
from .config import CONFIG
from .tools import Confirm

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
MAX_TOOL_ROUNDS = 3
CONFIRM_SECONDS = 30  # a "yes" later than this is not trusted
YES = re.compile(r"(?:yes|yeah|yep|yup|sure|ok|okay|confirm|do it|go ahead)"
                 r"(?: (?:yes|sure|confirm|do it|go ahead|i'm sure))?", re.I)
NO = re.compile(r"(?:no|nope|nah|don't|cancel|stop|never ?mind)"
                r"(?: (?:no|thanks|thank you|don't|cancel|stop|never ?mind|it|that))*", re.I)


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
        self._pending: tuple[Confirm, float] | None = None  # and when it was asked

    def warm_up(self) -> None:
        """Load the model and cache the system prompt and tool definitions."""
        for _ in self._chat([{"role": "user", "content": "Hi"}], max_tokens=1):
            pass

    def reply(self, text: str, cancel: Event) -> Iterator[str]:
        """Yield the reply one sentence at a time."""
        if self._pending and cancel.is_set():
            return  # the user is already speaking again; let those words be the answer
        self._remember({"role": "user", "content": text})
        fast = self._answer(text)
        if fast is None:
            fast = tools.match(text)
        if isinstance(fast, Confirm):
            self._remember({"role": "assistant", "content": fast.question})
            yield from self._ask(fast)
            return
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
            all_direct, confirm = True, None
            for call in calls:
                name = call.function.name
                result = tools.run(name, dict(call.function.arguments or {}))
                if isinstance(result, Confirm):
                    if confirm is None:
                        confirm = result
                        self._remember({"role": "tool", "tool_name": name, "content": result.question})
                        continue
                    result = "I can only confirm one thing at a time, so ask me again for the rest."
                self._remember({"role": "tool", "tool_name": name, "content": result})
                if tools.is_direct(name):
                    yield result
                else:
                    all_direct = False
            if confirm:
                yield from self._ask(confirm)  # last, so the question is what the user hears
                return
            if all_direct:
                return
        yield "Sorry, I got stuck on that one."

    def _ask(self, confirm: Confirm) -> Iterator[str]:
        yield confirm.question
        # Reached only if the caller spoke the question. An interrupted caller stops
        # iterating, so a question nobody heard can't be answered.
        self._pending = (confirm, time.monotonic())

    def _answer(self, text: str) -> str | None:
        """Settle a pending question. None means the text is a new request, not an answer."""
        if self._pending is None:
            return None
        (confirm, asked), self._pending = self._pending, None
        words = tools.clean(text)
        if YES.fullmatch(words):
            if time.monotonic() - asked > CONFIRM_SECONDS:
                return "That was a while ago, so I didn't do it. Please ask me again."
            return tools.run_confirmed(confirm)
        if NO.fullmatch(words):
            return "Okay, I won't."
        return None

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
