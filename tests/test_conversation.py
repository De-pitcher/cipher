from datetime import date, timedelta
from threading import Event
from types import SimpleNamespace

import pytest

from cipher import agents, console, projects, resources, tools
from cipher.brain import Brain
from cipher.conversation import Conversation
from cipher.projects import Project
from test_cipher import FakeClient


def say(brain, words):
    return " ".join(brain.reply(words, Event()))


@pytest.fixture
def inventory(monkeypatch, tmp_path):
    items = [Project(name, tmp_path / name) for name in ("Orbit Mobile", "Orbit API", "Orbit Admin", "River API")]
    monkeypatch.setattr(projects, "known", lambda: items)
    monkeypatch.setattr(agents, "adapter", lambda: SimpleNamespace(name="Claude"))
    monkeypatch.setattr(console, "start", lambda args, path: SimpleNamespace(poll=lambda: None))
    return items


def test_proposals_are_side_effect_free(inventory):
    plans = list(tools.proposals("Open a terminal in Orbit API"))
    assert any(p.name == "open_terminal" and p.args == {"project": "Orbit API"} for p in plans)
    assert not resources.registry.running()


def test_model_can_get_direction_wrong_even_when_json_is_valid(monkeypatch):
    monkeypatch.setattr(tools, "run", lambda *_: pytest.fail("device accessed before approval"))
    brain = Brain(FakeClient(['{"intent":"set_brightness","change":"down"}']))
    assert "brightness down?" in say(brain, "It's sunny and I can't read the screen")
    assert "won't" in say(brain, "No")


def test_focus_survives_trimming_and_is_local_to_one_conversation(inventory):
    brain = Brain(FakeClient())
    say(brain, "Open a terminal in Orbit Mobile")
    say(brain, "Open a terminal in Orbit API")
    for _ in range(10):
        say(brain, "What can you do?")
        brain.trim()
    assert "Orbit API" in say(brain, "Start Claude on it")
    assert brain.conversation.intent.name == "start_agent"
    assert brain.conversation.pending[0].slot == "task"
    say(brain, "No")
    assert "Orbit Mobile" in say(brain, "Start Claude in the previous project")
    assert "Which project" in say(Brain(FakeClient()), "Start Claude on it")


def test_alias_requires_confirmation_and_cannot_authorize_a_stale_path(tmp_path, inventory):
    db = tmp_path / "memory.sqlite"
    brain = Brain(FakeClient(), Conversation(db))
    say(brain, "Open a terminal in Orbit API")
    assert "Orbit API" in say(brain, "Remember this project as lunar service")
    say(brain, "no")
    assert brain.conversation.resolve("lunar service") is None
    say(brain, "Remember this project as lunar service")
    say(brain, "yes")
    again = Brain(FakeClient(), Conversation(db))
    assert "Orbit API" in say(again, "Start Claude in lunar service")
    say(again, "Never mind")
    inventory.pop(1)
    assert "Which project" in say(again, "Start Claude in lunar service")
    say(again, "Cancel")
    say(again, "Forget the nickname lunar service")
    say(again, "yes")
    assert again.conversation.resolve("lunar service") is None


def test_yesterday_uses_actual_project_history(tmp_path, inventory):
    db = tmp_path / "history.sqlite"
    session = Conversation(db)
    session.used(inventory[0])
    session.used(inventory[1])
    with session.db:
        session.db.execute("UPDATE recent SET day=?", ((date.today() - timedelta(days=1)).isoformat(),))
    brain = Brain(FakeClient(), Conversation(db))
    assert "Which one" in say(brain, "Start Claude in the project from yesterday")
    assert "Orbit API" in say(brain, "the API")


def test_descriptive_initial_request_uses_only_the_relevant_candidates(inventory):
    client = FakeClient(["2"])
    brain = Brain(client)
    assert "Orbit API" in say(brain, "Start Claude in Orbit that handles server requests.")
    request, = client.requests
    assert "River API" not in str(request) and "Orbit API" in str(request)
    assert request["format"]["enum"] == [0, 1, 2, 3]


def test_model_intent_can_use_a_reference(inventory):
    brain = Brain(FakeClient(['{"intent":"start_agent","project":"it"}']))
    brain.conversation.used(inventory[2])
    assert say(brain, "Put someone on it please") == "What should Claude do in Orbit Admin?"


def test_project_removed_while_user_decides_is_not_started(inventory, monkeypatch):
    monkeypatch.setattr(agents, "start", lambda *_: pytest.fail("stale path executed"))
    brain = Brain(FakeClient())
    assert "Shall I start" in say(brain, "Start Claude in Orbit Admin to run tests.")
    inventory.clear()
    assert "no longer available" in say(brain, "Yes")


def test_other_terminal_needs_confirmation(inventory):
    brain = Brain(FakeClient())
    say(brain, "Open a terminal in Orbit API")
    say(brain, "Open a terminal in Orbit Mobile")
    assert "Close the terminal in Orbit API?" in say(brain, "Close the other terminal.")
    say(brain, "cancel")
    assert len(resources.registry.running()) == 2


def test_change_target_after_dictation_requires_new_confirmation(inventory, monkeypatch):
    launches = []
    def launch(project, task):
        launches.append((project, task))
        return SimpleNamespace(name="Claude")
    monkeypatch.setattr(agents, "start", launch)
    brain = Brain(FakeClient())
    say(brain, "Start Claude in Orbit API.")
    task = "Fix the API docs. Run pytest."
    assert task in say(brain, task)
    assert "Orbit Mobile" in say(brain, "No, switch project to Orbit Mobile.")
    assert not launches
    assert brain.conversation.intent.args == {"project": "Orbit Mobile", "task": task}
    say(brain, "yes")
    assert launches == [(inventory[0], task)] and brain.conversation.intent is None


def test_long_dictation_does_not_extend_confirmation_deadline(inventory, monkeypatch):
    now = 0
    monkeypatch.setattr("cipher.brain.time.monotonic", lambda: now)
    brain = Brain(FakeClient())
    say(brain, "Start Claude in Orbit Admin.")
    now += 75
    assert "Shall I start" in say(brain, "Review the login flow.")
    now += 75
    assert "didn't do it" in say(brain, "Yes.")


def test_a_new_real_name_can_never_be_hidden_by_a_saved_alias(inventory):
    brain = Brain(FakeClient())
    brain.conversation.nickname("Moon", inventory[0])
    inventory.append(Project("Moon", inventory[0].path.parent / "Moon"))
    assert say(brain, "Start Claude in Moon") == "What should Claude do in Moon?"


def test_fresh_phonetic_variant_does_not_change_task_text(inventory):
    brain = Brain(FakeClient())
    assert "Orbit API" in say(brain, "Start agent Klyde in Orbit API.")
    assert "Klyde" in say(brain, "Fix the Klyde page.")


def test_conflicting_suggestions_keep_choices_available(inventory):
    inventory.append(Project("Orbit Operations", inventory[0].path.parent / "Orbit-Ops"))
    client = FakeClient(["1"], ["2"])
    brain = Brain(client)
    say(brain, "Start Claude in Orbit")
    assert "Say a number" in say(brain, "The one we use for deployments")
    assert len(client.requests) == 2
    assert "4, Orbit Operations" in say(brain, "More.")
    assert "What should Claude do in Orbit Operations?" == say(brain, "Number four.")


def test_consistent_semantic_match_keeps_the_original_task(inventory):
    inventory.append(Project("Orbit Operations", inventory[0].path.parent / "Orbit-Ops"))
    brain = Brain(FakeClient(["2"], ["3"]))
    assert "Orbit API is: fix foo.py." in say(
        brain, "Start an agent in Orbit that handles server requests to fix foo.py.")
