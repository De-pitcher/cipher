"""When a recording may be sent for a second opinion. Requests go to a fake transport, never to Google."""

import base64
import io
import json
import wave
from threading import Event

import httpx
import numpy as np
import pytest

from cipher import cloud, cloud_ears, explore, projects, sharing
from cipher.app import Assistant
from cipher.brain import Brain
from cipher.config import CONFIG
from cipher.explore import Explorer
from cipher.tools import Ask, Confirm

AUDIO = np.full(3 * 16000, 0.1, np.float32)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    items = [projects.Project(n, tmp_path / n) for n in ("Birch", "Iris Ledger")]
    for item in items:
        item.path.mkdir()
    (items[1].path / "AGENTS.md").write_text("Do not expose our codebase.")
    monkeypatch.setattr(projects, "known", lambda: items)
    monkeypatch.setitem(CONFIG["routing"], "agent", True)
    monkeypatch.setitem(CONFIG, "cloud", {"provider": "gemini", "speech": True})
    monkeypatch.setattr(sharing, "_seen", None)
    monkeypatch.setenv(cloud.KEY, "test-key")
    sent, reply = [], {"text": "What changed in Birch?", "status": 200}

    def answer(request):
        sent.append(json.loads(request.content))
        if reply["status"] != 200:
            return httpx.Response(reply["status"], text="no")
        parts = [{"text": reply["text"]}]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})

    brain = Brain(object())
    brain.explorer = Explorer(lambda *_: iter([]), cloud.Gemini(explore.CLOUD_SCHEMAS, transport=httpx.MockTransport(answer)))
    ears = cloud_ears.CloudEars(brain.explorer)
    ears.sent, ears.reply, ears.brain = sent, reply, brain
    ears.hear = lambda text, audio=AUDIO: ears.improve(text, audio, brain.conversation, Event())
    return ears


def test_an_open_question_gets_a_better_transcript(lab):
    assert lab.hear("What changed in birds?") == "What changed in Birch?"
    data = lab.sent[0]["contents"][0]["parts"][0]["inlineData"]["data"]
    with wave.open(io.BytesIO(base64.b64decode(data))) as f:
        assert (f.getframerate(), f.getnchannels(), f.getnframes()) == (16000, 1, len(AUDIO))
    names = lab.sent[0]["generationConfig"]["audioTranscriptionConfig"]["customVocabulary"]
    assert "Birch" in names and "Iris Ledger" not in names


@pytest.mark.parametrize("text", ["What changed in Iris Ledger?", "Is the ledger finished?", "", "Set the volume to 30",
                                  "Have Claude fix the login page", "Tell the agent to rename it", "Open a terminal"])
def test_other_recordings_stay_here(lab, text):
    assert lab.hear(text) is None and not lab.sent


@pytest.mark.parametrize("question", [Confirm("Close it?", lambda: None), Ask("What should Claude do?", lambda t: t, slot="task")])
def test_an_answer_never_comes_from_the_cloud(lab, question):
    lab.reply["text"] = "Yes"
    lab.brain.conversation.pending = question, float("inf")
    assert lab.hear("Guess") is None and not lab.sent


def test_a_follow_up_about_a_restricted_project_stays_here(lab):
    lab.brain.conversation.discussed = projects.known()[1]
    assert lab.hear("What was the last thing changed in it?") is None and not lab.sent


def test_long_speech_stays_here(lab):
    assert lab.hear("What changed in birds?", np.zeros(31 * 16000, np.float32)) is None and not lab.sent


def test_a_failure_keeps_the_local_text_and_rests(lab):
    lab.reply["status"] = 429
    assert lab.hear("What changed in birds?") is None and lab.hear("What changed in birds?") is None
    assert len(lab.sent) == 1


@pytest.mark.parametrize("text", ["", "word " * 40])
def test_an_impossible_transcript_is_ignored(lab, text):
    lab.reply["text"] = text
    assert lab.hear("What changed in birds?") is None


@pytest.mark.parametrize("cfg", [{}, {"provider": "gemini"}, {"speech": True}, {"provider": "gemini", "speech": "yes"}])
def test_off_unless_both_settings_are_on(monkeypatch, cfg):
    monkeypatch.setitem(CONFIG, "cloud", cfg)
    assert not cloud_ears.enabled()


@pytest.mark.parametrize("better, expected", [("What changed in Birch?", "What changed in Birch?"), (None, "What changed in birds?")])
def test_the_app_uses_the_better_text(monkeypatch, better, expected):
    app, handled = Assistant.__new__(Assistant), []
    app.timings, app._cancel, app._transcribing = False, Event(), True
    app.brain = type("B", (), {"conversation": None})()
    app.cloud_ears = type("C", (), {"improve": lambda *_: better})()
    app.handle = lambda text, cancel: handled.append(text)
    recording = type("R", (), {"text": lambda _: "What changed in birds?", "audio": AUDIO, "uncertain_onset": False,
                               "preview_used": False})()
    app._handle_speech(recording, app._cancel, 0.0)
    assert handled == [expected] and not app._transcribing
