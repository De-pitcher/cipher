"""Turn cancellation, numeric evidence and local semantic retrieval without live tools."""

import asyncio
import json
import queue
import threading
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from test_cipher import FakeClient

from cipher import controller, inference, routing, tools
from cipher.app import Assistant, SpeechTurn
from cipher.brain import Brain
from cipher.ears import Recording
from cipher.intent import Intent


@pytest.mark.parametrize("stage", ["headers", "stream"])
def test_interrupt_while_waiting_for_network(monkeypatch, stage):
    entered, closed, cancel = Event(), Event(), Event()

    class Blocking:
        def __init__(self, **kwargs):
            assert kwargs["host"] == "http://127.0.0.1:11434"

        async def close(self):
            closed.set()

        async def chat(self, **kwargs):
            async def pieces():
                yield SimpleNamespace(done_reason=None, message=SimpleNamespace(content='{"intent":'))
                entered.set()
                await asyncio.sleep(20)

            if stage == "headers":
                entered.set()
                await asyncio.sleep(20)
            return pieces()

    monkeypatch.setattr(inference.ollama, "AsyncClient", Blocking)
    brain = Brain()
    output = []
    thread = threading.Thread(
        target=lambda: output.extend(brain.reply("Explain gravity", cancel)), daemon=True
    )
    thread.start()
    assert entered.wait(3)
    cancel.set()
    thread.join(2)
    assert not thread.is_alive() and closed.is_set()
    assert output == [] and not brain._history and not brain.conversation.pending


def test_deadline_closes_request(monkeypatch):
    closed = Event()

    class Waiting:
        def __init__(self, **kwargs):
            pass

        async def close(self):
            closed.set()

    monkeypatch.setattr(inference.ollama, "AsyncClient", Waiting)
    with pytest.raises(TimeoutError):
        inference.complete(None, lambda _: asyncio.sleep(10), Event(), budget=0.02)
    assert closed.is_set()


def test_press_owns_recording_even_when_capture_thread_lags():
    app = Assistant.__new__(Assistant)
    app._keys, app._recordings = queue.Queue(), queue.Queue()
    app._cancel, app.brain, app.speaker = Event(), Brain(object()), None
    app.ears = SimpleNamespace(start=lambda: None, stop=lambda: object())
    app._interrupt_and_listen()
    first = app._cancel
    app._stop_listening()
    app._interrupt_and_listen()
    second = app._cancel
    app._stop_listening()
    threading.Thread(target=app._record_loop, daemon=True).start()
    old = app._recordings.get(timeout=2)
    assert old[1] is first and first.is_set()
    assert app._recordings.get(timeout=2)[1] is second and not second.is_set()
    assert app.brain.warm_cancel.is_set()
    app._handle_speech(*old)  # no text() call on a superseded recording


def test_cancel_at_tool_boundary(monkeypatch):
    signal = Event()
    brain = Brain(object())
    original = tools.dispatch

    def interrupt(*args):
        signal.set()
        return original(*args)

    monkeypatch.setattr(tools, "dispatch", interrupt)
    monkeypatch.setattr(tools._registry["open_app"], "func", lambda name: pytest.fail("late action"))
    list(brain.reply("Open calculator", signal))
    assert not brain.conversation.pending


def asked(name, monkeypatch):
    """A brain waiting for a yes, the answers it ran, and a turn whose start sounds cut off."""
    brain, ran, clipped = Brain(object()), [], SpeechTurn()
    clipped.uncertain_onset = True
    brain.conversation.intent = Intent(name, {})
    list(brain._tell(tools.Confirm("Go ahead?", lambda: ran.append(name) or "Done."), Event()))
    return brain, ran, clipped


@pytest.mark.parametrize("name, runs", [("close_app", True), ("stop_server", False), ("start_agent", False)])
def test_a_clipped_yes_keeps_the_question(monkeypatch, name, runs):
    brain, ran, clipped = asked(name, monkeypatch)
    assert list(brain.reply("Yes", clipped)) == ["I may have missed part of that.", "Go ahead?"]
    assert not ran and brain.conversation.pending
    second = list(brain.reply("Yes", clipped))
    assert bool(ran) is runs
    if not runs:  # anything bigger needs a clear yes, and doesn't ask forever
        assert second[-1] == "Go ahead?"
        assert "didn't do it" in " ".join(brain.reply("Yes", clipped))
        assert not ran and not brain.conversation.pending


def test_a_clear_yes_after_a_clipped_one_is_enough(monkeypatch):
    brain, ran, clipped = asked("stop_server", monkeypatch)
    list(brain.reply("Yes", clipped))
    assert list(brain.reply("Yes", Event())) == ["Done."] and ran == ["stop_server"]


def test_two_questions_do_not_share_a_clipped_yes(monkeypatch):
    brain, ran, clipped = asked("close_app", monkeypatch)
    list(brain.reply("Yes", clipped))
    brain.conversation.intent = Intent("close_app", {})
    list(brain._tell(tools.Confirm("Another?", lambda: ran.append("other") or "Done."), Event()))
    assert list(brain.reply("Yes", clipped))[-1] == "Another?" and not ran


@pytest.mark.parametrize("start, suspect", [(None, False), (.3, False), (0.0, True)])
def test_noise_at_the_start_is_not_a_lost_word(start, suspect):
    rec = Recording(lambda _: "Yes", lambda: None, False, begins=lambda _: start)
    rec.finish(np.full(8000, 0.2, "f"))
    assert rec.text() == "Yes" and rec.uncertain_onset is suspect


def test_a_failed_check_never_loses_the_recording():
    rec = Recording(lambda _: "Yes", lambda: None, False, begins=lambda _: 1 / 0)
    rec.finish(np.full(8000, 0.2, "f"))
    assert rec.text() == "Yes" and rec.uncertain_onset


@pytest.mark.parametrize("warning", ["interrupted_prompt"])
def test_unheard_approval_expires(monkeypatch, warning):
    monkeypatch.setattr("os.startfile", lambda name: pytest.fail("unexpected action"), raising=False)
    brain = Brain(FakeClient(['{"intent":"open_app","name":"calculator"}']))
    assert "Open calculator?" in list(brain.reply("Split this bill", Event()))
    signal = SpeechTurn()
    setattr(signal, warning, True)
    list(brain.reply("Yes", signal))
    assert not brain.conversation.pending
    assert "nothing waiting" in " ".join(brain.reply("Yes", Event()))


def test_onset_uses_audio_only_at_release():
    for pad, suspect in [(0, True), (320, False)]:
        rec = Recording(lambda _: "Open calculator", lambda: None, False)
        rec.finish(np.r_[np.zeros(pad), np.full(8000, 0.2)].astype("f"))
        assert rec.text()
        assert rec.uncertain_onset is suspect
    signal = SpeechTurn()
    signal.uncertain_onset = True
    brain = Brain(object())
    assert "Open calculator?" in " ".join(brain.reply("Open calculator", signal))
    assert "missed part" in " ".join(brain.reply("Yes", signal))
    assert "won't" in " ".join(brain.reply("No", signal))
    assert not brain.conversation.pending
    assert "None of the terminals" in " ".join(brain.reply("How many terminals are open?", signal))


@pytest.mark.parametrize("value", ["-5", "−5", "1/2", "1..5", "1–2", "1,2", ".5", "≈ 5", "- 5", "5%6", "1+2"])
@pytest.mark.parametrize(
    "form",
    [
        "Set the volume to {} percent",
        "Set brightness to {} percent",
        "Set a timer for {} minutes",
        "Cancel the {} minute timer",
    ],
)
def test_number_cleanup_never_creates_an_action(value, form):
    text = form.format(value)
    turn = controller.inspect(text)
    assert not turn.candidates
    assert not turn.allows_model(Intent("set_timer", {"duration": "5 minutes"}))


@pytest.mark.parametrize(
    "text", ["Set the volume to 42 %.", "Set a 5-minute timer", "Set a timer for 1.5 hours", "Volume 10%"]
)
def test_ordinary_quantities_remain_direct(text):
    assert controller.inspect(text).candidates


@pytest.mark.parametrize(
    "phrase,plan",
    [
        ("Who owns it?", Intent("git_identity", {"project": "blog", "kind": "owner"})),
        ("Please don't open calculator", Intent("open_app", {"name": "calculator"})),
        ("Can you start this server", Intent("stop_server", {})),
        ("Set a 50 minute timer", Intent("set_timer", {"duration": "15 minutes"})),
        ("Never mute the laptop", Intent("set_volume", {"change": "mute"})),
    ],
)
def test_bad_model_direction_or_scope_is_rejected(phrase, plan):
    assert not controller.inspect(phrase).allows_model(plan)


def test_shadow_learns_only_examples_and_caches_only_derived_features(tmp_path, monkeypatch):
    seen = []

    class Embeddings:
        def __init__(self, **kwargs):
            assert kwargs["host"].startswith("http://127.0.0.1:") and not kwargs["trust_env"]

        async def close(self):
            pass

        async def list(self):
            return SimpleNamespace(models=[SimpleNamespace(model=routing.MODEL, size=2000000, digest="a")])

        async def embed(self, input, **kwargs):
            seen.extend(input)
            vectors = np.zeros((len(input), 384))
            vectors[:, 0] = 1.0
            return SimpleNamespace(embeddings=vectors)

    monkeypatch.setattr(routing.ollama, "AsyncClient", Embeddings)
    for run in range(2):
        seen.clear()
        router = routing.Router(tmp_path)
        labels, ms = router.observe("PRIVATE utterance", Event())
        assert len(labels) == 3 and ms >= 0 and seen[-1] == "PRIVATE utterance"
        assert len(seen) == (111 if run == 0 else 1)
        assert all(name.split(".")[0] in tools._registry for name in router.labels)
    (cache,) = tmp_path.iterdir()
    assert b"PRIVATE" not in cache.read_bytes()
    assert np.load(cache, allow_pickle=False).shape == (22, 384)
    assert json.loads(routing.EXAMPLES.read_text(encoding="utf8"))


def test_unavailable_router_does_not_dispatch(tmp_path, monkeypatch):
    def offline(**kwargs):
        raise ConnectionError()

    monkeypatch.setattr(routing.ollama, "AsyncClient", offline)
    router = routing.Router(tmp_path)
    assert router.observe("start everything", Event()) is None
    assert router.retry > 0 and not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "text,tool,field,value",
    [
        ("Give me thirty-five percent brightness", "set_brightness", "change", "thirty five percent"),
        ("I want my volume at 42 %", "set_volume", "change", "42"),
        ("Notify me in an hour and a half", "set_timer", "duration", "an hour and a half"),
    ],
)
def test_indirect_quantity_requires_explicit_permission(monkeypatch, text, tool, field, value):
    calls = []
    monkeypatch.setattr(tools, "run", lambda name, args, session: calls.append((name, args)) or "Done.")
    brain = Brain(object())
    assert "?" in " ".join(brain.reply(text, Event()))
    assert not calls
    assert "Done." in list(brain.reply("Yes", Event()))
    assert calls == [(tool, {field: value})]
    assert brain.model_seconds == 0


@pytest.mark.parametrize(
    "text",
    [
        "I need 10 or 20 percent volume",
        "I need -5 percent brightness",
        "Alert me in 1/2 minute",
        "Notify me in 15 minutes and open calculator",
    ],
)
def test_ambiguous_quantity_never_uses_fast_path(text):
    assert tools.match(text) is None


@pytest.mark.parametrize(
    "phrase, action",
    [
        ("Set the volume to 20%", "volume"),
        ("Mute the speakers", "mute"),
        ("Set the brightness to 40%", "brightness"),
        ("Set a timer for 2 minutes", "timer"),
    ],
)
def test_suspect_onset_immediate_actions_become_confirmations(phrase, action, monkeypatch):
    monkeypatch.setattr(tools, "run", lambda *args, **kw: pytest.fail("premature action"))
    signal = SpeechTurn()
    signal.uncertain_onset = True
    brain = Brain(object())
    assert action in " ".join(brain.reply(phrase, signal)).lower()
    assert isinstance(brain.conversation.pending[0], tools.Confirm)
    assert "won't" in " ".join(brain.reply("No", Event()))


def test_a_shadow_result_is_never_a_tool_call_or_permission(capsys):
    app = Assistant.__new__(Assistant)
    app.brain = Brain(object())
    app._shadow = "PRIVATE", "abstain", 0, Event()
    app._router = SimpleNamespace(observe=lambda *_: ([("open_terminal", 0.99)], 2))
    app._compare_routes(Event())
    log = capsys.readouterr().out
    assert "open_terminal" in log and "PRIVATE" not in log
    assert not app.brain.conversation.pending and not app._shadow
    assert not app.brain._history
