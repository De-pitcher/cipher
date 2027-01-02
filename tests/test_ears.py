import sys
import threading
import time
from types import SimpleNamespace as NS

import faster_whisper
import faster_whisper.tokenizer
import faster_whisper.vad
import numpy as np
import pytest

from cipher import cohere, ears, spelling, whisper
from cipher.app import Assistant
from cipher.config import CONFIG
from cipher.ears import SAMPLE_RATE, Recording
from cipher.whisper import Whisper


class FakeModel:
    """Records the hints it is given, without needing the real model."""

    def __init__(self, *args, **kwargs):
        self.hints, self.hf_tokenizer, self.model = {}, None, NS(is_multilingual=False)

    def get_prompt(self, tokenizer, previous, without_timestamps, hotwords):
        self.hints["short"] = hotwords
        return []

    def transcribe(self, audio, hotwords, **kwargs):
        self.hints["long"] = hotwords
        return [NS(text=" Hello.")], None


def seconds(n):
    return np.zeros(int(n * SAMPLE_RATE), np.float32)


@pytest.mark.parametrize("words, hint", [(["pytest", "Claude Code"], "pytest, Claude Code."), ([], None)])
def test_short_and_long_clips_get_the_same_hints(monkeypatch, words, hint):
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    monkeypatch.setattr(faster_whisper.tokenizer, "Tokenizer", lambda *args, **kwargs: None)
    monkeypatch.setattr(Whisper, "_transcribe_short", lambda self, audio, window: "")
    monkeypatch.setitem(CONFIG["stt"], "words", words)
    engine = Whisper("base.en")
    assert engine.transcribe(seconds(25)) == "Hello."
    assert engine._model.hints == {"short": hint, "long": hint}


@pytest.fixture
def speech(monkeypatch):
    """Sets where the speech detector finds speech, in seconds."""
    def at(*spans):
        found = [{"start": int(a * SAMPLE_RATE), "end": int(b * SAMPLE_RATE)} for a, b in spans]
        monkeypatch.setattr(faster_whisper.vad, "get_speech_timestamps", lambda *args, **kwargs: found)
    return at


@pytest.mark.parametrize("length, spans, cut", [
    (5, [(0, 4)], 0),                      # too short to be worth it
    (12, [(0, 12)], 0),                    # still talking
    (12, [(0, 11.7)], 0),                  # only a breath
    (12, [(0, 10)], 10.25),                # silent for two seconds
    (20, [(0, 9), (10, 14), (15, 20)], 14.25),  # the last pause that is long enough
    (20, [(0, 3), (4, 20)], 0),            # that would leave a piece without context
    (12, [], 0),
])
def test_cuts_only_in_pauses(speech, length, spans, cut):
    speech(*spans)
    assert ears.pause(seconds(length)) == int(cut * SAMPLE_RATE)


def test_long_speech_is_transcribed_while_it_goes_on(monkeypatch):
    monkeypatch.setattr(ears, "POLL", 0.01)
    monkeypatch.setattr(ears, "pause", lambda audio: 10 * SAMPLE_RATE if len(audio) >= 10 * SAMPLE_RATE else 0)
    heard, audio = [], np.arange(25 * SAMPLE_RATE, dtype=np.float32)

    def transcribe(piece):
        heard.append(piece)
        return f"part {len(heard)}."
    recording = Recording(transcribe, lambda: audio, live=True)
    deadline = time.monotonic() + 5
    while len(heard) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(heard) == 2  # before the user has finished
    recording.finish(audio)
    assert recording.text() == "part 1. part 2. part 3."
    assert np.array_equal(np.concatenate(heard), audio)  # nothing lost or heard twice


def test_whisper_waits_for_the_whole_recording(monkeypatch):
    monkeypatch.setattr(ears, "POLL", 0.01)
    monkeypatch.setattr(ears, "pause", lambda audio: pytest.fail("cut"))
    heard = []
    recording = Recording(lambda audio: heard.append(len(audio)) or "Hi.", lambda: seconds(30), live=False)
    time.sleep(0.05)
    recording.finish(seconds(30))
    assert recording.text() == "Hi." and heard == [30 * SAMPLE_RATE]


def test_an_error_reaches_the_app():
    def broken(audio):
        raise RuntimeError("no memory")
    recording = Recording(broken, lambda: seconds(1), live=False)
    recording.finish(seconds(1))
    with pytest.raises(RuntimeError, match="no memory"):
        recording.text()


def test_an_accidental_tap_is_not_transcribed():
    recording = Recording(lambda audio: pytest.fail("transcribed"), lambda: seconds(0), live=False)
    recording.finish(None)
    assert recording.text() == ""


@pytest.mark.parametrize("resumed", [False, True])
def test_preview_is_only_reused_when_speech_has_not_continued(resumed):
    prefix = seconds(1)
    preview = threading.Event()
    def decode(audio):
        preview.set()
        return "first"
    def span(audio):
        return 0, len(audio) - 200
    recording = Recording(lambda _: "first and second", lambda: prefix, True, span, decode)
    assert preview.wait(3)
    recording.finish(seconds(2) if resumed else prefix)
    assert recording.text() == ("first and second" if resumed else "first")
    assert recording.preview_used is not resumed


def test_dropped_preview_is_never_a_command():
    preview = threading.Event()
    rec = Recording(lambda _: "close", lambda: seconds(1), True, lambda _: (0, 5000),
                    lambda _: preview.set() or "close")
    assert preview.wait(3)
    rec.finish(None)
    assert rec.text() == ""


@pytest.fixture
def engines(monkeypatch):
    monkeypatch.setattr(whisper, "Whisper", lambda model: f"whisper {model}")
    monkeypatch.setitem(CONFIG["stt"], "model", "cohere-nano")
    monkeypatch.setitem(CONFIG["stt"], "fallback", "base.en")
    return lambda delay: monkeypatch.setattr(
        cohere, "CohereNano", lambda: NS(name="nano", _run=lambda audio: time.sleep(delay)))


def test_uses_nano_unless_it_is_slow_or_missing(engines, monkeypatch, tmp_path, capsys):
    engines(0)
    assert ears.load().name == "nano"
    monkeypatch.setattr(ears, "TOO_SLOW", 0.01)
    engines(0.05)
    assert ears.load() == "whisper base.en" and "too slow" in capsys.readouterr().out
    monkeypatch.undo()


def test_missing_model_falls_back_and_says_what_to_do(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(whisper, "Whisper", lambda model: f"whisper {model}")
    monkeypatch.setattr(cohere, "PATH", tmp_path / "missing.gguf")
    assert ears.load() == f"whisper {CONFIG['stt']['fallback']}"
    assert "setup.ps1" in capsys.readouterr().out


def test_a_whisper_model_can_be_chosen(engines, monkeypatch):
    monkeypatch.setitem(CONFIG["stt"], "model", "small.en")
    assert ears.load() == "whisper small.en"


WORDS = ["Cipher", "Claude Code", "pytest", "TypeScript", "GraphQL", "ESLint", "Ollama", "pyproject"]


@pytest.mark.parametrize("heard, fixed", [
    ("Check why the graph QL query returns null.", "Check why the GraphQL query returns null."),
    ("Open a terminal in Cypher.", "Open a terminal in Cipher."),
    ("Ask cloud code to run py test, then es-lint.", "Ask Claude Code to run pytest, then ESLint."),
    ("Is Olama running?", "Is Ollama running?"),
    # Ordinary words stay as they are
    ("Upload the project to the cloud.", "Upload the project to the cloud."),
    ("Sort by project, and write clean code.", "Sort by project, and write clean code."),
    ("The llama saw the test. Graph, QL.", "The llama saw the test. Graph, QL."),
    ("Run the latest pytests in both projects", "Run the latest pytests in both projects"),
    ("", ""),
])
def test_spelling(heard, fixed):
    assert spelling.fix(heard, WORDS) == fixed


def test_from_the_hotkey_to_the_reply(monkeypatch, tmp_path, capsys):
    """The app's own loop, with a fake microphone that delivers one second of sound at once."""
    class FakeStream:
        def __init__(self, callback, **kwargs):
            self.callback = callback

        def start(self):
            self.callback(np.ones((SAMPLE_RATE, 1), np.float32))

        def stop(self): pass
        def close(self): pass

    monkeypatch.setitem(sys.modules, "sounddevice", NS(InputStream=FakeStream))
    monkeypatch.setattr(ears, "load", lambda: NS(live=True, transcribe=lambda audio: f"{len(audio)} samples in cypher"))
    monkeypatch.setattr("cipher.app.ROOT", tmp_path)
    monkeypatch.setattr("cipher.app.Brain", lambda conversation: NS(warm_up=lambda: None))
    app, heard = Assistant(mute=True), []
    app.timings = True
    app.handle = lambda text, cancel: heard.append(text)
    threading.Thread(target=app._record_loop, daemon=True).start()
    for _ in range(2):  # the second one must not contain the first
        app._interrupt_and_listen()
        app._stop_listening()
        app._handle_speech(*app._recordings.get(timeout=5))
    assert heard == ["16000 samples in Cipher"] * 2
    assert capsys.readouterr().out.count("release to text") == 2
