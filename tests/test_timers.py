import queue
import time
from threading import Event

import pytest

from cipher import jobs, tools
from cipher.brain import Brain
from cipher.numbers import parse_duration, parse_number, say_duration
from cipher.tools import Confirm
from test_cipher import FakeClient, launched, result_of  # noqa: F401


@pytest.fixture(autouse=True)
def clean_jobs(monkeypatch):
    monkeypatch.setattr(jobs, "announcements", queue.Queue())
    monkeypatch.setattr(jobs, "_running", [])
    yield
    for job in jobs.running("timer"):
        job.cancel()


def names():
    return [t.name for t in jobs.running("timer")]


@pytest.mark.parametrize("text, value", [
    ("5", 5), ("1.5", 1.5), ("twenty-five", 25), ("ninety", 90), ("a hundred", 100),
    ("one hundred and ten", 110), ("two and a half", 2.5), ("half", 0.5),
    ("-10", None), ("four five", None), ("twenty ten", None), ("the", None), ("", None),
    ("hundred hundred", None), ("9" * 50, None),
])
def test_parse_number(text, value):
    assert parse_number(text) == value


@pytest.mark.parametrize("text, seconds", [
    ("5 minutes", 300), ("5 minute", 300), ("five minutes", 300), ("90 seconds", 90), ("1.5 hours", 5400),
    ("an hour", 3600), ("half an hour", 1800), ("an hour and a half", 5400), ("two and a half minutes", 150),
    ("1 hour 20 minutes", 4800), ("one hour, and 5 seconds".replace(",", ""), 3605), ("5min", 300),
    ("5", None), ("minutes", None), ("a while", None), ("10:30", None), ("0 minutes", None),
    ("5 minutes 5 minutes", None), ("5 minutes and open notepad", None), ("", None),
])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("seconds, text", [
    (60, "1 minute"), (5400, "1 hour and 30 minutes"), (3661, "1 hour, 1 minute and 1 second"), (0.2, "0 seconds"),
])
def test_say_duration(seconds, text):
    assert say_duration(seconds) == text


@pytest.mark.parametrize("text", [
    "Set a timer for 5 minutes.", "start a timer for five minutes", "Set a 5-minute timer.",
    "Hey Cipher, set another 5 minute timer please", "Timer for 5 minutes", "start a five minute timer",
    "Remind me in 5 minutes.",
])
def test_fast_path_sets_timer(launched, text):  # noqa: F811
    assert result_of(text) == "Okay, timer for 5 minutes started."
    assert names() == ["timer for 5 minutes"] and launched == []


@pytest.mark.parametrize("text", ["set a timer", "set a timer for the pasta", "set a timer for 5 minutes and open notepad"])
def test_unclear_timer_goes_to_the_llm(text):
    assert result_of(text) is None
    assert names() == []


def test_timer_limits():
    assert "24 hours" in tools.run("set_timer", {"duration": "25 hours"})
    assert "didn't catch" in tools.run("set_timer", {"duration": 5})
    assert names() == []


def test_timer_announces_when_done():
    start = time.monotonic()
    result_of("Set timer for the 1 second.")  # as heard
    assert jobs.announcements.get(timeout=5) == "Your timer for 1 second is done."
    assert time.monotonic() - start >= 0.95
    assert names() == []


@pytest.mark.parametrize("text", ["How much time is left on my timer?", "How long is left on the timer?",
                                  "check my timers", "What timers do I have?", "how long left on my timer"])
def test_check_timers(text):
    assert result_of(text) == "You don't have any timers running."
    result_of("set a timer for 5 minutes")
    assert result_of(text) == "5 minutes left on your timer for 5 minutes."


def test_cancel_needs_a_yes():
    brain = Brain(FakeClient())
    say = lambda text: list(brain.reply(text, Event()))
    say("set a timer for 5 minutes")
    assert say("Cancel the timer.") == ["Cancel your timer for 5 minutes?"]
    assert say("No.") == ["Okay, I won't."] and len(names()) == 1
    say("cancel my timer")
    assert say("Yes.") == ["Timer cancelled."] and names() == []


def test_cancel_picks_the_right_timer():
    assert result_of("cancel my timer") == "You don't have any timers running."
    for text in ("5 minutes", "10 minutes", "10 minutes"):
        result_of(f"set a timer for {text}")
    assert result_of("cancel the timer").startswith("Which one?")
    assert result_of("cancel the 7 minute timer") == "You don't have a timer for 7 minutes."
    assert result_of("cancel the ten minute timer").action() == "Timer cancelled."
    assert names() == ["timer for 5 minutes", "timer for 10 minutes"]
    everything = result_of("cancel all my timers")
    assert everything.question == "Cancel all 2 timers?"
    assert everything.action() == "Timers cancelled." and names() == []


def test_timer_that_finishes_before_the_yes():
    result_of("set a timer for 5 minutes")
    confirm = result_of("cancel the timer")
    assert isinstance(confirm, Confirm)
    jobs.running("timer")[0].cancel()
    assert confirm.action() == "Too late, it already finished."


def test_llm_sees_every_tool_described():
    from cipher.intent import schema, system_prompt
    text = system_prompt()
    for name in schema()["properties"]["intent"]["enum"]:
        assert name == "answer" or f"{name}: " in text
    assert "set_timer: Start a countdown timer" in text and "Args:" not in text
