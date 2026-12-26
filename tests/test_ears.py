from types import SimpleNamespace as NS

import faster_whisper
import faster_whisper.tokenizer
import numpy as np
import pytest

from cipher.config import CONFIG
from cipher.ears import Transcriber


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


@pytest.mark.parametrize("words, hint", [(["pytest", "Claude Code"], "pytest, Claude Code."), ([], None)])
def test_short_and_long_clips_get_the_same_hints(monkeypatch, words, hint):
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    monkeypatch.setattr(faster_whisper.tokenizer, "Tokenizer", lambda *args, **kwargs: None)
    monkeypatch.setattr(Transcriber, "_transcribe_short", lambda self, audio, window: "")
    monkeypatch.setitem(CONFIG["stt"], "words", words)
    ears = Transcriber()
    assert ears.transcribe(np.zeros(16000 * 25, np.float32)) == "Hello."
    assert ears._model.hints == {"short": hint, "long": hint}
