import os
import threading
import time
from threading import Event
from types import SimpleNamespace as NS

import numpy as np
import pytest

from cipher import intent, tools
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
    assert "can't find an app" in tools.run("open_app", {"name": name})
    assert launched == []


def test_open_app_accepts_a_name_written_like_a_command(launched):
    assert tools.run("open_app", {"name": "task_manager"}) == "Opening task manager."


def test_bad_tool_calls_do_not_crash():
    assert "don't have" in tools.run("format_disk", {})
    assert "failed" in tools.run("open_app", {"wrong": 1})


def test_reply_streams_whole_sentences():
    brain = Brain(FakeClient(['{"intent":"answer","text":"Hello the', 're. How are', ' you?"}']))
    assert list(brain.reply("greet me", Event())) == ["Hello there.", "How are you?"]


def test_tool_result_is_spoken_without_second_llm_call(launched):
    client = FakeClient(['{"intent":"open', '_app","name":"calcu', 'lator"}'])
    assert list(Brain(client).reply("I need a calculator for these numbers", Event())) == ["Opening calculator."]
    assert len(client.requests) == 1 and launched == ["calc.exe"]


def test_guessed_app_needs_approval(launched):
    client = FakeClient(['{"intent":"open_app","name":"calculator"}'])
    brain = Brain(client)
    assert list(brain.reply("I have to split a bill", Event())) == ["Open calculator?"]
    assert not launched
    assert list(brain.reply("yes", Event())) == ["Opening calculator."]
    assert launched == ["calc.exe"] and len(client.requests) == 1


@pytest.mark.parametrize("line", [
    '{"intent":"open_app","name":"notepad"}',
    '{"intent":"set_timer","duration":"1 hour 30 minutes"}',
    '{"intent":"set_volume"}', '{"intent":"get_time"}',
    '{"intent":"start_agent","project":"shop"}',
])
def test_parse_intent(line):
    plan = intent.decode(line)
    assert plan and intent.decode(plan.encode()) == plan


def test_new_tool_is_available_without_engine_changes(monkeypatch):
    def compare(left: str, right: str) -> str:
        """Compare two things."""
    monkeypatch.setitem(tools._registry, "compare", tools.Tool(compare, [], True, {}))
    assert "compare" in intent.schema()["properties"]["intent"]["enum"]
    assert intent.decode('{"intent":"compare","left":"A","right":"B"}').args == {"left": "A", "right": "B"}
    assert intent.decode('{"intent":"compare","left":"A"}') is None


def test_command_after_other_words_is_rejected(launched):
    brain = Brain(FakeClient(["Sure. Let me", " see.\n/open_app note", "pad\n"]))
    assert "didn't run" in list(brain.reply("I want to write", Event()))[0]
    assert launched == []


@pytest.mark.parametrize("line", ["/open_app", "/open_app <name>", "/get_time <name>", "/",
                                  "/open_app calculator\n/open_app notepad", "/open_app calculator /get_time"])
def test_bad_model_commands_never_reach_tools(monkeypatch, line):
    monkeypatch.setattr(tools, "run", lambda *_: pytest.fail("unexpected dispatch"))
    assert "didn't run" in list(Brain(FakeClient([line])).reply("do something", Event()))[0]


@pytest.mark.parametrize("text", ["What can you do?", "List your commands",
                                  "What are the list of the capabilities which you can do?"])
def test_capabilities_need_no_model_or_tools(monkeypatch, text):
    monkeypatch.setattr(tools, "match", lambda *_: pytest.fail("unexpected fast path"))
    assert "timers" in list(Brain(FakeClient()).reply(text, Event()))[0]


@pytest.mark.parametrize("text", ["Stop the agent and close the terminal",
                                  "Close the agent and the terminal",
                                  "Open notepad and then open calculator",
                                  "Start Claude in blog and open a terminal to run tests"])
def test_compound_requests_do_nothing(launched, text):
    assert "one action" in " ".join(Brain(FakeClient()).reply(text, Event()))
    assert launched == []


@pytest.mark.parametrize("content", [
    '{"intent":"open_app","name":"notepad","name":"calculator"}',
    '{"intent":"open_app","name":"powershell"}', '{"intent":"open_app","name":3}',
    '{"intent":"start_agent","task":"do something"}', '{"intent":"start_agent","_session":"override"}',
    '{"intent":"get_time","extra":"value"}', '{"intent":"get_time"}{"intent":"get_time"}',
    '{"intent":"open_app","name":"<name>"}', '{"intent":"open_app"}',
    '{"intent":"set_volume","change":"150"}', '{"intent":"set_timer","duration":"tomorrow"}',
    '{"intent":"answer","text":"Hi","name":"notepad"}', '{"intent":"format_disk"}',
    '[{"intent":"get_time"}]', '{"intent":"start_agent","project":"shop|whoami"}',
    '{"intent":"remember_project","alias":"bad"}',
])
def test_model_cannot_bypass_schema(content, monkeypatch):
    monkeypatch.setattr(tools, "run", lambda *_: pytest.fail("unexpected dispatch"))
    assert intent.decode(content) is None
    assert "didn't run" in list(Brain(FakeClient([content])).reply("try that", Event()))[0]


def test_history_shows_the_llm_commands_not_claims(launched):
    brain = Brain(FakeClient())
    list(brain.reply("open notepad", Event()))
    assert [m["content"] for m in brain._history] == [
        "open notepad", intent.Intent("open_app", {"name": "notepad"}).encode(), "Opening notepad."]
    assert [m["role"] for m in brain._history] == ["user", "assistant", "tool"]


def test_every_example_is_a_valid_call_the_fast_path_misses(monkeypatch):
    for name, t in tools._registry.items():
        for request, value in t.examples.items():
            for other in tools._registry.values():
                assert not any(p.fullmatch(tools.clean(request)) for p in other.patterns), request
            example = next(line for line in intent.system_prompt().splitlines() if line.startswith(request + " -> "))
            assert intent.decode(example.split(" -> ")[1]).name == name


def test_cancel_stops_reply():
    cancel = Event()
    replies = Brain(FakeClient(['{"intent":"answer","text":"One. ', 'Two. ', 'Three."}'])).reply("count", cancel)
    assert next(replies) == "One."
    cancel.set()
    assert list(replies) == []


def test_history_is_trimmed_to_start_at_a_user_message():
    limit = CONFIG["llm"]["max_history"]
    reply = intent.Intent("answer", {"text": "Ok."}).encode()
    brain = Brain(FakeClient(*[[reply] for _ in range(limit * 2)]))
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
