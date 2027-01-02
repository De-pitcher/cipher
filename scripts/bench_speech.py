"""Measure TTS and STT speed on this machine. Close heavy apps first.

    uv run python scripts/bench_speech.py [whisper models...]
"""
import sys
import time
from pathlib import Path

import numpy as np

MODELS = Path(__file__).resolve().parent.parent / "models"
TEXT = "Your battery is at eighty percent, and the laptop has twenty gigabytes of memory free."
THREADS = 4


def resample_16k(audio: np.ndarray, rate: int) -> np.ndarray:
    n = int(len(audio) * 16000 / rate)
    return np.interp(np.linspace(0, len(audio), n, endpoint=False), np.arange(len(audio)), audio).astype(np.float32)


def timed(fn, runs=3):
    fn()  # warm-up
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t)
    return sorted(times)[runs // 2], out


def main() -> None:
    from piper import PiperVoice

    voice = PiperVoice.load(MODELS / "piper/en_US-lessac-medium.onnx")
    rate = voice.config.sample_rate
    secs, audio = timed(lambda: np.concatenate([c.audio_float_array for c in voice.synthesize(TEXT)]))
    print(f"TTS {'piper medium':<22}{secs:6.2f}s for {len(audio) / rate:.1f}s audio", flush=True)
    speech = resample_16k(audio, rate)

    import onnxruntime as ort
    from kokoro_onnx import Kokoro

    for name in ("kokoro-v1.0.onnx", "kokoro-v1.0.int8.onnx"):
        path = MODELS / "kokoro" / name
        if not path.exists():
            continue
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = THREADS
        session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        kokoro = Kokoro.from_session(session, str(MODELS / "kokoro/voices-v1.0.bin"))
        secs, (a, r) = timed(lambda: kokoro.create(TEXT, voice="af_heart", lang="en-us"))
        print(f"TTS {name:<22}{secs:6.2f}s for {len(a) / r:.1f}s audio", flush=True)

    sys.path.insert(0, str(MODELS.parent))
    from cipher.cohere import PATH, CohereNano

    if PATH.exists():
        secs, text = timed(lambda engine=CohereNano(): engine.transcribe(speech))
        print(f"STT {'cohere-nano':<22}{secs:6.2f}s for {len(speech) / 16000:.1f}s audio -> {text}", flush=True)

    from faster_whisper import WhisperModel

    for name in sys.argv[1:] or ["tiny.en", "base.en", "small.en"]:
        model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=THREADS,
                             download_root=str(MODELS / "whisper"))
        secs, text = timed(lambda: " ".join(
            s.text.strip() for s in model.transcribe(speech, language="en", beam_size=1)[0]))
        print(f"STT {name:<22}{secs:6.2f}s for {len(speech) / 16000:.1f}s audio -> {text}", flush=True)


if __name__ == "__main__":
    main()
