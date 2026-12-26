"""The microphone, and turning speech into text while the user is still talking."""
import threading
import time
from threading import Event
from typing import Callable

import numpy as np

from . import spelling
from .config import CONFIG

SAMPLE_RATE = 16000
MIN_SECONDS = 0.3
TOO_SLOW = 1.5   # seconds to transcribe a two-second clip; slower than this, use the fallback
POLL = 0.5       # seconds between looks for a pause
PAUSE = 0.6      # seconds of silence that end a piece
MIN_PIECE = 8.0  # seconds; short pieces lose the context that helps with hard words
EDGE = 0.25


class Recorder:
    """The microphone is open only while the hotkey is held."""

    def __init__(self):
        self._stream = None
        self._chunks: list[np.ndarray] = []

    def start(self) -> Callable[[], np.ndarray]:
        """Start recording. Returns a function that gives the audio recorded so far."""
        import sounddevice as sd

        chunks = self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            callback=lambda data, *_: chunks.append(data[:, 0].copy()),
        )
        self._stream.start()
        return lambda: np.concatenate(chunks) if chunks else np.empty(0, np.float32)

    def stop(self) -> np.ndarray | None:
        """Return the recording, or None if it was too short to be speech."""
        if self._stream is None:
            return None
        self._stream.stop()
        self._stream.close()
        self._stream = None
        audio = np.concatenate(self._chunks) if self._chunks else np.empty(0, np.float32)
        return audio if len(audio) >= MIN_SECONDS * SAMPLE_RATE else None


class Recording:
    """What the user is saying. Each stretch between pauses is transcribed while they go on,
    so after a long task only the last stretch is left to wait for."""

    def __init__(self, transcribe: Callable[[np.ndarray], str], so_far: Callable[[], np.ndarray], live: bool):
        self._transcribe, self._so_far, self._live = transcribe, so_far, live
        self._ended, self._audio, self._text, self._error = Event(), None, "", None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def finish(self, audio: np.ndarray | None) -> None:
        self._audio = audio
        self._ended.set()

    def text(self) -> str:
        """Wait for the rest of the words."""
        self._thread.join()
        if self._error:
            raise self._error
        return self._text

    def _run(self) -> None:
        try:
            pieces, done = [], 0
            while not self._ended.wait(POLL):
                cut = pause(self._so_far()[done:]) if self._live else 0
                if cut:
                    pieces.append(self._transcribe(self._so_far()[done:done + cut]))
                    done += cut
            if self._audio is not None and len(self._audio) > done:
                pieces.append(self._transcribe(self._audio[done:]))
            self._text = spelling.fix(" ".join(p for p in pieces if p), ["Cipher", *CONFIG["stt"]["words"]])
        except Exception as e:
            self._error = e


def pause(audio: np.ndarray) -> int:
    """Where to cut: in the last long pause that leaves a big enough piece. 0 if there is none."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if len(audio) < (MIN_PIECE + PAUSE) * SAMPLE_RATE:
        return 0
    speech = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=int(PAUSE * 1000), speech_pad_ms=0))
    ends = [s["end"] for s in speech]
    resumes = [s["start"] for s in speech[1:]] + [len(audio)]
    cuts = [end for end, resume in zip(ends, resumes)
            if end >= MIN_PIECE * SAMPLE_RATE and resume - end >= PAUSE * SAMPLE_RATE]
    return int(cuts[-1] + EDGE * SAMPLE_RATE) if cuts else 0


class Ears:
    def __init__(self):
        self._recorder, self._engine = Recorder(), load()
        self._lock = threading.Lock()  # an engine handles one clip at a time
        self._recording: Recording | None = None

    def start(self) -> None:
        self._recording = Recording(self._transcribe, self._recorder.start(), self._engine.live)

    def stop(self) -> Recording | None:
        """The finished recording, or None if it was too short to be speech."""
        recording, self._recording = self._recording, None
        if recording is None:
            return None
        audio = None
        try:
            audio = self._recorder.stop()
        finally:
            recording.finish(audio)
        return recording if audio is not None else None

    def _transcribe(self, audio: np.ndarray) -> str:
        with self._lock:
            return self._engine.transcribe(audio)


def load():
    """The speech engine from the config, or Whisper if it is missing or too slow on this computer."""
    from .whisper import Whisper

    model, fallback = CONFIG["stt"]["model"], CONFIG["stt"]["fallback"]
    if model != "cohere-nano":
        return Whisper(model)
    try:
        from .cohere import CohereNano
        engine = CohereNano()
        start = time.perf_counter()
        engine._run(np.zeros(2 * SAMPLE_RATE, np.float32))
        seconds = time.perf_counter() - start
        if seconds <= TOO_SLOW:
            return engine
        reason = f"it is too slow on this computer ({seconds:.1f} s for a short clip)"
    except Exception as e:
        reason = str(e)
    print(f"Using Whisper {fallback} instead of {model}: {reason}.")
    return Whisper(fallback)
