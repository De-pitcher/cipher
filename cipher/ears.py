"""Microphone capture and speech-to-text."""
import numpy as np

from .config import CONFIG, MODELS

SAMPLE_RATE = 16000
MIN_SECONDS = 0.3


class Recorder:
    """The microphone is open only while the hotkey is held."""

    def __init__(self):
        self._stream = None
        self._chunks: list[np.ndarray] = []

    def start(self) -> None:
        import sounddevice as sd

        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            callback=lambda data, *_: self._chunks.append(data[:, 0].copy()),
        )
        self._stream.start()

    def stop(self) -> np.ndarray | None:
        """Return the recording, or None if it was too short to be speech."""
        if self._stream is None:
            return None
        self._stream.stop()
        self._stream.close()
        self._stream = None
        audio = np.concatenate(self._chunks) if self._chunks else np.empty(0, np.float32)
        return audio if len(audio) >= MIN_SECONDS * SAMPLE_RATE else None


class Transcriber:
    def __init__(self):
        from faster_whisper import WhisperModel

        cfg = CONFIG["stt"]
        self._model = WhisperModel(
            cfg["model"], device="cpu", compute_type="int8", cpu_threads=cfg["threads"],
            download_root=str(MODELS / "whisper"), local_files_only=True,
        )
        self.transcribe(np.zeros(SAMPLE_RATE, np.float32))  # warm-up

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio, language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()
