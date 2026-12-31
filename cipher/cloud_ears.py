"""An optional second opinion on what was said. Off unless [cloud] speech is on.

This computer always transcribes first. A recording is sent only when that text may be sent
too, so speech that is heard as being about a restricted project stays here. A restricted name that was
misheard can't be recognized, so a recording of it can still be sent.
"""
import io
import re
import time
import wave

import numpy as np

from . import controller, sharing, spelling, tools
from .brain import INSTANT
from .config import CONFIG

SAMPLE_RATE = 16000
LONGEST = 30  # seconds; longer speech is dictation, and slow to upload
REST = 60  # seconds without the cloud after it failed
FASTEST = 6  # words a second; more than this was made up
AGENT = re.compile(rf"\b(?:{spelling.name_pattern('claude')}|codex|agents?|coding assistant)\b", re.I)


def enabled():
    cfg = CONFIG.get("cloud", {})
    return cfg.get("provider") == "gemini" and cfg.get("speech") is True


def may_send(text, session, explorer):
    """Whether the recording behind this local transcript may leave the computer, and is worth sending."""
    if not text or session.pending:
        return False  # an answer to a question, such as a yes or a task, is never taken from the cloud
    if AGENT.search(text) or tools.without_task(text) != text:
        return False
    if any(p.args.get("task") or p.name in INSTANT for p in controller.inspect(text).candidates):
        return False  # an exact command needs no second opinion
    return explorer.ready(text, session)


def names():
    """Words that a speech model can't know: the user's projects that may be sent, and their usual terms."""
    return ["Cipher", *CONFIG["stt"]["words"], *sharing.names()]


def wav(audio):
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return data.getvalue()


class CloudEars:
    def __init__(self, explorer):
        self.explorer = explorer
        self.resting = 0.0

    def improve(self, text, audio, session, cancel):
        """A better transcript, or None to keep the local one."""
        if audio is None or len(audio) > LONGEST * SAMPLE_RATE or time.monotonic() < self.resting:
            return None
        if not may_send(text, session, self.explorer):
            return None
        heard, problem = self.explorer.remote.hear(wav(audio), names(), cancel)
        if problem:
            self.resting = time.monotonic() + REST
            print(f"        [{problem}. Using the local transcript for a minute]")
        if not heard or len(heard.split()) > FASTEST * len(audio) / SAMPLE_RATE + 3:
            return None
        return spelling.fix(heard, ["Cipher", *CONFIG["stt"]["words"]])
