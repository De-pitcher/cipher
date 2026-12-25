from threading import Event

import pytest

from cipher import brain as brain_module
from cipher import tools
from cipher.brain import Brain
from cipher.tools import Confirm, Tool, ToolError
from test_cipher import FakeClient, call


@pytest.fixture
def wiped(monkeypatch):
    """Registers a tool that must be confirmed, and returns the list of what it did."""
    done = []

    def wipe(name: str) -> str | Confirm:
        """Wipe something."""
        def action():
            done.append(name)
            return f"Wiped {name}."
        return Confirm(f"Wipe {name}?", action)

    monkeypatch.setitem(tools._registry, "wipe", Tool(wipe, [tools.re.compile("wipe (?P<name>.+)")], True))
    return done


def say(brain, text):
    return list(brain.reply(text, Event()))


@pytest.mark.parametrize("answer", ["Yes.", "yes please", "Yeah, do it!", "Okay.", "OK, go ahead"])
def test_yes_runs_the_action_once(wiped, answer):
    brain = Brain(FakeClient([("Hm?", None)]))
    assert say(brain, "wipe disk") == ["Wipe disk?"]
    assert wiped == []
    assert say(brain, answer) == ["Wiped disk."]
    say(brain, answer)  # nothing is pending any more
    assert wiped == ["disk"]


@pytest.mark.parametrize("answer", ["No.", "no thanks", "Don\u2019t.", "Never mind.", "Cancel that.", "Nope, stop"])
def test_no_drops_the_action(wiped, answer):
    brain = Brain(FakeClient([("Hm?", None)]))
    say(brain, "wipe disk")
    assert say(brain, answer) == ["Okay, I won't."]
    say(brain, "yes")
    assert wiped == []


@pytest.mark.parametrize("answer", ["yes but not that one", "what time is it", "yesterday", "you"])
def test_anything_else_is_a_new_request_and_drops_the_action(wiped, answer):
    brain = Brain(FakeClient([("Hm?", None)], [("Hm?", None)]))
    say(brain, "wipe disk")
    assert say(brain, answer) != ["Wiped disk."]
    say(brain, "yes")
    assert wiped == []


def test_late_yes_is_refused(wiped, monkeypatch):
    brain = Brain(FakeClient())
    say(brain, "wipe disk")
    monkeypatch.setattr(brain_module, "CONFIRM_SECONDS", -1)
    assert "ask me again" in say(brain, "yes")[0]
    assert wiped == []


def test_question_that_was_never_spoken_cannot_be_approved(wiped):
    brain = Brain(FakeClient([("Yes what?", None)]))
    replies = brain.reply("wipe disk", Event())
    next(replies)
    replies.close()  # what the app does when the user interrupts first
    say(brain, "yes")
    assert wiped == []


def test_newer_words_replace_an_interrupted_yes(wiped):
    brain = Brain(FakeClient())
    say(brain, "wipe disk")
    interrupted = Event()
    interrupted.set()
    assert list(brain.reply("yes", interrupted)) == []
    assert say(brain, "no") == ["Okay, I won't."]
    assert wiped == []


def test_llm_cannot_confirm_for_the_user(wiped):
    client = FakeClient([("", call("wipe", name="disk") + call("wipe", name="desk") + call("get_time"))])
    brain = Brain(client)
    replies = say(brain, "clean everything up")
    assert replies[-1] == "Wipe disk?" and "one thing at a time" in replies[0]
    assert len(replies) == 3 and wiped == [] and len(client.requests) == 1
    assert say(brain, "yes") == ["Wiped disk."]
    assert wiped == ["disk"]


def test_failing_action_is_reported():
    def fail(error):
        raise error
    assert tools.run_confirmed(Confirm("?", lambda: fail(ToolError("It's gone.")))) == "It's gone."
    assert "didn't work" in tools.run_confirmed(Confirm("?", lambda: fail(OSError())))


@pytest.mark.parametrize("text, cleaned", [
    ("Set a timer for 1.5 hours, please.", "Set a timer for 1.5 hours"),
    ("twenty-five", "twenty five"), ("50%", "50"), ("at 10:30.", "at 10:30"),
])
def test_clean_keeps_numbers(text, cleaned):
    assert tools.clean(text) == cleaned
