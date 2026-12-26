"""Microphone capture and speech-to-text."""
import numpy as np

from .config import CONFIG, MODELS

SAMPLE_RATE = 16000
MIN_SECONDS = 0.3
# Whisper pads every clip to 30 s, and the padding is most of the work. A shorter window
# is several times faster with the same words, but at 5 s it breaks down and loops.
WINDOWS = (10, 20)
MARGIN = 2  # seconds of the window that must stay silent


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
        from faster_whisper.tokenizer import Tokenizer

        cfg = CONFIG["stt"]
        self._model = WhisperModel(
            cfg["model"], device="cpu", compute_type="int8", cpu_threads=cfg["threads"],
            download_root=str(MODELS / "whisper"), local_files_only=True,
        )
        self._tokenizer = Tokenizer(
            self._model.hf_tokenizer, self._model.model.is_multilingual, task="transcribe", language="en")
        self._hints = ", ".join(cfg["words"]) + "." if cfg["words"] else None
        self._prompt = self._model.get_prompt(
            self._tokenizer, [], without_timestamps=True, hotwords=self._hints)
        silence = np.zeros(SAMPLE_RATE, np.float32)
        self.transcribe(silence)  # warm up the speech detector, then the model
        self._transcribe_short(silence, WINDOWS[0])

    def transcribe(self, audio: np.ndarray) -> str:
        from faster_whisper.vad import get_speech_timestamps

        if len(audio) > WINDOWS[-1] * SAMPLE_RATE:
            return self._transcribe_long(audio)
        speech = get_speech_timestamps(audio)
        if not speech:
            return ""
        audio = audio[speech[0]["start"]:speech[-1]["end"]]
        for window in WINDOWS:
            if len(audio) <= (window - MARGIN) * SAMPLE_RATE:
                text = self._transcribe_short(audio, window)
                if text is not None:
                    return text
                break
        return self._transcribe_long(audio)

    def _transcribe_short(self, audio: np.ndarray, window: int) -> str | None:
        """None if the result can't be trusted."""
        import ctranslate2

        mel = self._model.feature_extractor(audio)[:, :window * 100]
        mel = np.pad(mel, ((0, 0), (0, window * 100 - mel.shape[1]))).astype(np.float32)
        limit = 20 + 8 * len(audio) // SAMPLE_RATE  # tokens; nobody talks faster than this
        result = self._model.model.generate(
            ctranslate2.StorageView.from_array(np.ascontiguousarray(mel[None])), [self._prompt],
            beam_size=1, max_length=len(self._prompt) + limit)[0]
        tokens = result.sequences_ids[0]
        return None if len(tokens) >= limit - 1 else self._tokenizer.decode(tokens).strip()

    def _transcribe_long(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio, language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False,
            hotwords=self._hints,
        )
        return " ".join(s.text.strip() for s in segments).strip()
