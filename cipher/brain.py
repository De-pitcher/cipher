"""Turns a request into spoken sentences.

1. Fast path: a tool's regex matches, so it runs with no LLM call at all.
2. Otherwise the local LLM answers, or picks a tool by writing a line such as
   "/open_app notepad". That is about a quarter of the tokens of a JSON tool call,
   and writing tokens is the slowest step on a CPU. A tool's result is already a
   speakable sentence, so it is read out directly instead of paying for a second
   LLM pass (set direct=False on a tool to let the LLM interpret the result).

A tool may return a Confirm instead of acting. Its action then waits here for the
user's next words. Only those words can approve it; nothing the LLM says can. An Ask
waits in the same way for words to be dictated.
"""
import re
import time
from functools import cache
from threading import Event
from typing import Iterator

import ollama

from . import tools
from .config import CONFIG
from .tools import Confirm, Question

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
MAX_TOOL_ROUNDS = 3
CONFIRM_SECONDS = 30  # a "yes" later than this is not trusted
SPEECH_RATE = 12  # characters a second, on the slow side; the time to hear the question is extra
YES = re.compile(r"(?:yes|yeah|yep|yup|sure|ok|okay|confirm|do it|go ahead)"
                 r"(?: (?:yes|sure|confirm|do it|go ahead|i'm sure))?", re.I)
NO = re.compile(r"(?:no|nope|nah|don't|cancel|stop|never ?mind)"
                r"(?: (?:no|thanks|thank you|don't|cancel|stop|never ?mind|it|that))*", re.I)


@cache
def system_prompt() -> str:
    # Small wording changes move accuracy a lot, so run scripts/bench_llm.py after any edit.
    # Keep this static: Ollama caches the processed prefix, so any change
    # (such as inserting the current time) forces a slow re-read every turn.
    return (
        "You are Cipher, a voice assistant that controls a Windows laptop. Your replies are read "
        "aloud: one or two short plain sentences from your own knowledge, with no markdown, lists "
        "or emoji. If the user wants something done that no command can do, say you can't do it. "
        "Never claim to have done something.\n\n"
        "These commands are the only way to do things, or to know anything about this laptop, its "
        "timers, or the current time and date:\n"
        f"{tools.describe()}\n\n"
        f"Apps you can open: {', '.join(CONFIG['apps'])}.\n\n"
        "If a command fits the request, even loosely, your whole reply is that one command line, "
        "starting with / and with no other words. The laptop runs it and tells the user the "
        "result. For example:\n"
        f"{tools.examples()}\n"
        "who invented the telephone -> Alexander Graham Bell patented the telephone in 1876.\n"
        "turn off the lights -> I can't control the lights.\n"
        "how long do potatoes boil -> Boil potatoes for about fifteen to twenty minutes.\n\n"
        "General knowledge questions are always answered, never refused."
    )


def _split(text: str) -> tuple[list[str], str]:
    """Finished sentences and command lines, and the unfinished rest. A command runs to
    the end of its line, since its argument may contain several sentences."""
    done = []
    while True:
        text = text.lstrip()
        end = re.search(r"\n+", text) if text.startswith("/") else SENTENCE_END.search(text)
        if not end:
            return done, text
        done.append(text[:end.start()].strip())
        text = text[end.end():]


class Brain:
    def __init__(self, client=None):
        self._client = client or ollama.Client()
        self._history: list[dict] = []
        self._pending: tuple[Question, float] | None = None  # and when an answer is too late

    def warm_up(self) -> None:
        """Have Ollama load the model and read everything up to the next request, so that
        request doesn't pay for it. Cheap when there is nothing new to read."""
        for _ in self._chat([*self._history, {"role": "user", "content": "Hi"}], max_tokens=1):
            pass

    def trim(self) -> None:
        """Forget old messages, in bulk because each trim invalidates Ollama's prompt cache.
        Call it between requests and warm up after it, so nobody waits for the re-read."""
        if len(self._history) >= CONFIG["llm"]["max_history"]:
            self._history = self._history[len(self._history) // 2:]
            while self._history and self._history[0]["role"] != "user":
                self._history.pop(0)

    def reply(self, text: str, cancel: Event) -> Iterator[str]:
        """Yield the reply one sentence at a time."""
        if self._pending and cancel.is_set():
            return  # the user is already speaking again; let those words be the answer
        self._remember({"role": "user", "content": text})
        settled = self._answer(text)
        if settled is not None:
            yield from self._tell(settled)
            return
        fast = tools.match(text)
        if fast is not None:
            # Remembered as a command, as if the LLM had written it. A history full of
            # "Opening notepad." would teach it to say so without doing anything.
            used, result = fast
            self._remember({"role": "assistant", "content": used})
            yield from self._tell(result)
            return

        for _ in range(MAX_TOOL_ROUNDS):
            content, commands, buffer, cut_off = "", [], "", False
            for chunk in self._chat(self._history):
                if cancel.is_set():
                    break
                content += chunk.message.content or ""
                buffer += chunk.message.content or ""
                cut_off = getattr(chunk, "done_reason", None) == "length"
                done, buffer = _split(buffer)
                commands += [s for s in done if s.startswith("/")]
                yield from (s for s in done if not s.startswith("/"))
            if cancel.is_set():
                self._remember({"role": "assistant", "content": content or "(interrupted)"})
                return
            last = buffer.strip()
            if last.startswith("/") and cut_off:
                # Half a command could mean something else, so don't run it.
                self._remember({"role": "assistant", "content": "(too long)"})
                yield "That was too long for me to pass on. Start the agent first, and I'll ask for the task."
                return
            if last.startswith("/"):
                commands.append(last)
            elif last:
                yield last
            self._remember({"role": "assistant", "content": content})
            if not commands:
                return

            all_direct, question = True, None
            for line in commands:
                name, args = tools.parse(line)
                result = tools.run(name, args)
                if isinstance(result, Question):
                    if question is None:
                        question = result
                        self._remember({"role": "tool", "content": result.question})
                        continue
                    result = "I can only ask one thing at a time, so ask me again for the rest."
                self._remember({"role": "tool", "content": result})
                if tools.is_direct(name):
                    yield result
                else:
                    all_direct = False
            if question:
                yield from self._ask(question)  # last, so the question is what the user hears
                return
            if all_direct:
                return
        yield "Sorry, I got stuck on that one."

    def _tell(self, result: str | Question) -> Iterator[str]:
        """Say a tool's result, or ask its question."""
        if isinstance(result, Question):
            self._remember({"role": "tool", "content": result.question})
            yield from self._ask(result)
        else:
            self._remember({"role": "tool", "content": result})
            yield result

    def _ask(self, question: Question) -> Iterator[str]:
        yield question.question
        # Reached only if the caller spoke the question. An interrupted caller stops
        # iterating, so a question nobody heard can't be answered. It is only queued by
        # now, not heard, so a long one gets the time it takes to read out as well.
        seconds = CONFIRM_SECONDS + len(question.question) / SPEECH_RATE
        self._pending = (question, time.monotonic() + seconds)

    def _answer(self, text: str) -> str | Question | None:
        """Settle a pending question. None means the text is a new request, not an answer."""
        if self._pending is None:
            return None
        (question, deadline), self._pending = self._pending, None
        words, late = tools.clean(text), time.monotonic() > deadline
        if NO.fullmatch(words):
            return "Okay, I won't."
        if not isinstance(question, Confirm):
            return None if late else tools.run_answered(question, text.strip())
        if YES.fullmatch(words):
            if late:
                return "That was a while ago, so I didn't do it. Please ask me again."
            return tools.run_confirmed(question)
        return None

    def _chat(self, messages: list[dict], max_tokens: int | None = None):
        cfg = CONFIG["llm"]
        return self._client.chat(
            model=cfg["model"],
            messages=[{"role": "system", "content": system_prompt()}, *messages],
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
        self._history.append(message)
