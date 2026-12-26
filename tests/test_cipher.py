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


def result_of(text):
    """What the fast path did with the text, or None if it left it to the LLM."""
    found = tools.match(text)
    return found and found[1]


class FakeClient:
    """Plays back scripted turns; each turn is a list of streamed pieces of text."""

    def __init__(self, *turns):
        self.turns, self.requests = list(turns), []

    def chat(self, **kwargs):
        self.requests.append(kwargs)
        return iter([NS(message=NS(content=c)) for c in self.turns.pop(0)])


@pytest.mark.parametrize("text", ["Open Notepad.", "please open notepad", "Hey Cipher, launch the notepad app please"])
def test_fast_path_opens_app(launched, text):
    assert result_of(text) == "Opening notepad."
    assert launched == ["notepad.exe"]


@pytest.mark.parametrize("text", ["open notepad and tell me the time", "open powershell", "tell me a joke"])
def test_fast_path_defers_to_llm(launched, text):
    assert result_of(text) is None
    assert launched == []


@pytest.mark.parametrize("text", ["What's the time?", "what time is it", "How much RAM do I have left?",
                                  "How much disk space do I have?", "check my battery", "What's my battery level?"])
def test_fast_path_info(text):
    assert result_of(text)


@pytest.mark.parametrize("name", ["powershell", "notepad.exe & calc", "C:\\Windows\\System32\\cmd.exe"])
def test_open_app_rejects_anything_off_the_allowlist(launched, name):
    assert "allowed apps" in tools.run("open_app", {"name": name})
    assert launched == []


def test_open_app_accepts_a_name_written_like_a_command(launched):
    assert tools.run("open_app", {"name": "task_manager"}) == "Opening task manager."


def test_bad_tool_calls_do_not_crash():
    assert "don't have" in tools.run("format_disk", {})
    assert "failed" in tools.run("open_app", {"wrong": 1})


def test_reply_streams_whole_sentences():
    brain = Brain(FakeClient(["Hello the", "re. How are", " you?"]))
    assert list(brain.reply("greet me", Event())) == ["Hello there.", "How are you?"]


def test_tool_result_is_spoken_without_second_llm_call(launched):
    client = FakeClient(["/open", "_app calcu", "lator"])
    assert list(Brain(client).reply("I need to add some numbers", Event())) == ["Opening calculator."]
    assert len(client.requests) == 1 and launched == ["calc.exe"]


@pytest.mark.parametrize("line, name, args", [
    ("/open_app notepad", "open_app", {"name": "notepad"}),
    ("/set_timer 1 hour 30 minutes", "set_timer", {"duration": "1 hour 30 minutes"}),
    ("/set_volume", "set_volume", {}),
    ("/get_time now", "get_time", {}),
    ("/format_disk c:", "format_disk", {}),
    ("/", "", {}),
])
def test_parse_command(line, name, args):
    assert tools.parse(line) == (name, args)


def test_command_with_several_arguments(monkeypatch):
    def start_agent(project: str, task: str) -> str:
        """Start an agent."""
    monkeypatch.setitem(tools._registry, "start_agent", tools.Tool(start_agent, [], True, {}))
    line = "/start_agent cipher | fix the test. Then run a | b"
    assert tools.parse(line) == ("start_agent", {"project": "cipher", "task": "fix the test. Then run a | b"})
    assert "/start_agent <project> | <task>  Start an agent." in tools.describe()


def test_command_after_other_words_still_runs_and_is_never_spoken(launched):
    brain = Brain(FakeClient(["Sure. Let me", " see.\n/open_app note", "pad\n"]))
    assert list(brain.reply("I want to write", Event())) == ["Sure.", "Let me see.", "Opening notepad."]


def test_command_argument_may_contain_sentences():
    from cipher.brain import _split
    assert _split("/start fix it. Then test it.") == ([], "/start fix it. Then test it.")
    assert _split("Hi. /a b. c\nBye. Now") == (["Hi.", "/a b. c", "Bye."], "Now")


def test_unknown_command_is_refused():
    assert "don't have" in list(Brain(FakeClient(["/format_disk c:"])).reply("wipe it", Event()))[0]


def test_history_shows_the_llm_commands_not_claims(launched):
    brain = Brain(FakeClient())
    list(brain.reply("open notepad", Event()))
    assert [m["content"] for m in brain._history] == ["open notepad", "/open_app notepad", "Opening notepad."]
    assert [m["role"] for m in brain._history] == ["user", "assistant", "tool"]


def test_every_example_is_a_valid_call_the_fast_path_misses(monkeypatch):
    for name, t in tools._registry.items():
        for request, value in t.examples.items():
            for other in tools._registry.values():
                assert not any(p.fullmatch(tools.clean(request)) for p in other.patterns), request
            assert tools.parse(tools.command(name, value))[0] == name


def test_cancel_stops_reply():
    cancel = Event()
    replies = Brain(FakeClient(["One. ", "Two. ", "Three."])).reply("count", cancel)
    assert next(replies) == "One."
    cancel.set()
    assert list(replies) == []


def test_history_is_trimmed_to_start_at_a_user_message():
    limit = CONFIG["llm"]["max_history"]
    brain = Brain(FakeClient(*[["Ok."] for _ in range(limit * 2)]))
    for i in range(limit * 2):
        list(brain.reply(f"message {i}", Event()))
        brain.trim()
        assert len(brain._history) < limit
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
