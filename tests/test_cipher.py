import os
import threading
import time
from threading import Event
from types import SimpleNamespace as NS

import numpy as np
import pytest

from cipher import tools
from cipher.brain import Brain
from cipher.config import CONFIG
from cipher.voice import Speaker


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "startfile", calls.append, raising=False)
    return calls


class FakeClient:
    """Plays back scripted turns; each turn is a list of (content, tool_calls)."""

    def __init__(self, *turns):
        self.turns, self.requests = list(turns), []

    def chat(self, **kwargs):
        self.requests.append(kwargs)
        return iter([NS(message=NS(content=c, tool_calls=t)) for c, t in self.turns.pop(0)])


def call(tool_name, **args):
    return [NS(function=NS(name=tool_name, arguments=args))]


@pytest.mark.parametrize("text", ["Open Notepad.", "please open notepad", "Hey Cipher, launch the notepad app please"])
def test_fast_path_opens_app(launched, text):
    assert tools.match(text) == "Opening notepad."
    assert launched == ["notepad.exe"]


@pytest.mark.parametrize("text", ["open notepad and tell me the time", "open powershell", "tell me a joke"])
def test_fast_path_defers_to_llm(launched, text):
    assert tools.match(text) is None
    assert launched == []


@pytest.mark.parametrize("text", ["What's the time?", "what time is it", "How much RAM do I have left?",
                                  "How much disk space do I have?", "check my battery", "What's my battery level?"])
def test_fast_path_info(text):
    assert tools.match(text)


@pytest.mark.parametrize("name", ["powershell", "notepad.exe & calc", "C:\\Windows\\System32\\cmd.exe"])
def test_open_app_rejects_anything_off_the_allowlist(launched, name):
    assert "allowed apps" in tools.run("open_app", {"name": name})
    assert launched == []


def test_bad_tool_calls_do_not_crash():
    assert "don't have" in tools.run("format_disk", {})
    assert "failed" in tools.run("open_app", {"wrong": 1})


def test_reply_streams_whole_sentences():
    brain = Brain(FakeClient([("Hello the", None), ("re. How are", None), (" you?", None)]))
    assert list(brain.reply("greet me", Event())) == ["Hello there.", "How are you?"]


def test_tool_result_is_spoken_without_second_llm_call(launched):
    client = FakeClient([("", call("open_app", name="calculator"))])
    assert list(Brain(client).reply("I need to add some numbers", Event())) == ["Opening calculator."]
    assert len(client.requests) == 1 and launched == ["calc.exe"]


def test_cancel_stops_reply():
    cancel = Event()
    replies = Brain(FakeClient([("One. ", None), ("Two. ", None), ("Three.", None)])).reply("count", cancel)
    assert next(replies) == "One."
    cancel.set()
    assert list(replies) == []


def test_history_is_trimmed_to_start_at_a_user_message():
    limit = CONFIG["llm"]["max_history"]
    brain = Brain(FakeClient(*[[("Ok.", None)] for _ in range(limit * 2)]))
    for i in range(limit * 2):
        list(brain.reply(f"message {i}", Event()))
        assert len(brain._history) <= limit + 1
        assert brain._history[0]["role"] == "user"


def test_speaker_stop_drops_queue_and_later_speech_still_plays():
    played, started = [], threading.Event()

    def player(audio, rate, cancelled):
        played.append(int(audio[0]))
        started.set()
        while audio[0] == 1 and not cancelled():
            time.sleep(0.01)

    speaker = Speaker(synth=lambda t: (np.array([int(t)]), 16000), player=player)
    speaker.say("1")
    speaker.say("2")
    assert started.wait(2)
    speaker.stop()
    speaker.say("3")
    speaker.wait()
    assert played == [1, 3]
