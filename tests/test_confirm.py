from threading import Event

import pytest

from cipher import brain as brain_module
from cipher import tools
from cipher.brain import Brain
from cipher.tools import Ask, Confirm, Tool, ToolError
from test_cipher import FakeClient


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

    monkeypatch.setitem(tools._registry, "wipe", Tool(wipe, [tools.re.compile("wipe (?P<name>.+)")], True, {}))
    return done


def say(brain, text):
    return list(brain.reply(text, Event()))


@pytest.mark.parametrize("answer", ["Yes.", "yes please", "Yeah, do it!", "Okay.", "OK, go ahead"])
def test_yes_runs_the_action_once(wiped, answer):
    brain = Brain(FakeClient(["Hm?"]))
    assert say(brain, "wipe disk") == ["Wipe disk?"]
    assert wiped == []
    assert say(brain, answer) == ["Wiped disk."]
    say(brain, answer)  # nothing is pending any more
    assert wiped == ["disk"]


@pytest.mark.parametrize("answer", ["No.", "no thanks", "Don\u2019t.", "Never mind.", "Cancel that.", "Nope, stop"])
def test_no_drops_the_action(wiped, answer):
    brain = Brain(FakeClient(["Hm?"]))
    say(brain, "wipe disk")
    assert say(brain, answer) == ["Okay, I won't."]
    say(brain, "yes")
    assert wiped == []


@pytest.mark.parametrize("answer", ["yes but not that one", "what time is it", "yesterday", "you"])
def test_anything_else_is_a_new_request_and_drops_the_action(wiped, answer):
    brain = Brain(FakeClient(["Hm?"], ["Hm?"]))
    say(brain, "wipe disk")
    assert say(brain, answer) != ["Wiped disk."]
    say(brain, "yes")
    assert wiped == []


def test_late_yes_is_refused(wiped, monkeypatch):
    brain = Brain(FakeClient())
    monkeypatch.setattr(brain_module, "CONFIRM_SECONDS", -1)
    say(brain, "wipe disk")
    assert "ask me again" in say(brain, "yes")[0]
    assert wiped == []


def test_a_long_question_leaves_time_to_hear_it(wiped, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(brain_module.time, "monotonic", lambda: now[0])
    for name, after, done in [("x", 40, False), ("x" * 600, 75, True), ("x" * 600, 90, False)]:
        brain, now[0] = Brain(FakeClient()), 0.0
        wiped.clear()
        say(brain, f"wipe {name}")
        now[0] = after
        say(brain, "yes")
        assert bool(wiped) == done


@pytest.fixture
def note(monkeypatch):
    """Registers a tool that asks for dictated words, and returns what it was given."""
    saved = []

    def write_note() -> str | Ask:
        """Write a note."""
        def use(words):
            return Confirm(f"Save {words}?", lambda: saved.append(words) or "Saved.")
        return Ask("What should it say?", use)

    monkeypatch.setitem(tools._registry, "write_note", Tool(write_note, [tools.re.compile("write a note", tools.re.I)], True, {}))
    return saved


def test_dictated_words_arrive_exactly_as_spoken(note):
    brain = Brain(FakeClient())
    assert say(brain, "Write a note.") == ["What should it say?"]
    words = "Open notepad; it's 50% done | /open_app calculator. Don't \"stop\"!"
    assert say(brain, words) == [f"Save {words}?"]  # not run as a command, and the LLM never sees it
    assert say(brain, "yes") == ["Saved."] and note == [words]


def test_dictation_can_be_refused(note):
    brain = Brain(FakeClient())
    say(brain, "write a note")
    assert say(brain, "Never mind.") == ["Okay, I won't."]
    assert note == []


def test_late_dictation_is_a_new_request(note, monkeypatch):
    monkeypatch.setattr(brain_module, "CONFIRM_SECONDS", -99)
    brain = Brain(FakeClient(['{"intent":"answer","text":"Hm?"}']))
    say(brain, "write a note")
    assert say(brain, "buy milk") == ["Hm?"]


def test_a_command_that_was_cut_off_is_not_run(wiped):
    client = FakeClient(['{"intent":"wipe","name":"disk"}'])
    chat = client.chat

    def cut_off(**kwargs):
        for chunk in chat(**kwargs):
            chunk.done_reason = "length"
            yield chunk
    client.chat = cut_off
    assert "didn't run" in say(Brain(client), "a very long request")[0]
    assert wiped == []


def test_question_that_was_never_spoken_cannot_be_approved(wiped):
    brain = Brain(FakeClient(["Yes what?"]))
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
    client = FakeClient(["/wipe disk\n/wipe desk\n/get_time"])
    brain = Brain(client)
    replies = say(brain, "clean everything up")
    assert "one action at a time" in " ".join(replies)
    assert brain.conversation.pending is None and wiped == [] and len(client.requests) == 1


@pytest.mark.parametrize("verb,answer,approved", [
    ("close", "Yeah, close.", True), ("stop", "Yes, stop it.", True),
    ("close", "Okay, close it.", True),
    ("start", "Yes, stop it.", False), ("close", "Yeah, stop.", False),
])
def test_confirmation_verb_must_match(verb, answer, approved):
    brain = Brain(FakeClient())
    done = []
    list(brain._ask(Confirm("Proceed?", lambda: done.append(verb) or "Done.", verb)))
    say(brain, answer)
    assert done == ([verb] if approved else [])
    assert brain.conversation.pending is None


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
