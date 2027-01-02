"""Speech-to-text with Cohere Transcribe 2 Nano: made for accents and noise."""
import numpy as np

from .config import CONFIG, MODELS

PATH = MODELS / "cohere" / "cohere-transcribe-2.0-nano-Q8_0.gguf"
SAMPLE_RATE = 16000
EDGE = SAMPLE_RATE // 8  # keep 125 ms around detected speech


class CohereNano:
    live = True  # long speech takes seconds, so start on it before the user has finished

    def __init__(self):
        import transcribe_cpp

        if not PATH.exists():
            raise FileNotFoundError("it isn't downloaded yet. Run scripts/setup.ps1")
        transcribe_cpp.set_log_callback(lambda *_: None)
        # The library's own choices, integrated graphics or every thread, are much slower.
        self._model = transcribe_cpp.Model(PATH, backend="cpu")
        self._session = self._model.session(n_threads=CONFIG["stt"]["threads"])
        self._run(np.zeros(SAMPLE_RATE, np.float32))  # warm up
        self.span(np.zeros(SAMPLE_RATE, np.float32))  # load the speech detector before the first command

    @staticmethod
    def span(audio):
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        speech = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=160, speech_pad_ms=0))
        if speech:
            return max(0, speech[0]["start"] - EDGE), min(len(audio), speech[-1]["end"] + EDGE)

    def transcribe(self, audio: np.ndarray) -> str:
        span = self.span(audio)
        if not span:
            return ""  # given silence or noise, it would make words up
        return self._run(audio[span[0]:span[1]])

    def _run(self, audio: np.ndarray) -> str:
        return self._session.run(np.ascontiguousarray(audio), language="en", timestamps="none").text.strip()
