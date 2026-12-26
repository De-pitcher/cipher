"""Text-to-speech. Synthesis and playback run on separate threads so the next
sentence is prepared while the current one plays."""
import queue
import threading
from typing import Callable

import numpy as np

from .config import CONFIG, MODELS

Synth = Callable[[str], tuple[np.ndarray, int]]


def load_piper() -> Synth:
    from piper import PiperVoice

    voice = PiperVoice.load(MODELS / "piper" / f"{CONFIG['tts']['piper_voice']}.onnx")

    def synth(text: str):
        chunks = [c.audio_float_array for c in voice.synthesize(text)]
        audio = np.concatenate(chunks) if chunks else np.empty(0, np.float32)
        return audio, voice.config.sample_rate

    return synth


def load_kokoro() -> Synth:
    import onnxruntime as ort
    from kokoro_onnx import Kokoro

    cfg = CONFIG["tts"]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = cfg["threads"]
    session = ort.InferenceSession(
        str(MODELS / "kokoro" / cfg["kokoro_model"]), opts, providers=["CPUExecutionProvider"])
    kokoro = Kokoro.from_session(session, str(MODELS / "kokoro" / "voices-v1.0.bin"))
    return lambda text: kokoro.create(text, voice=cfg["kokoro_voice"], lang="en-us")


ENGINES = {"piper": load_piper, "kokoro": load_kokoro}


def play(audio: np.ndarray, rate: int, cancelled: Callable[[], bool]) -> None:
    import sounddevice as sd

    block = rate // 20  # 50 ms, so an interruption is heard almost at once
    with sd.OutputStream(samplerate=rate, channels=1, dtype="float32") as out:
        for i in range(0, len(audio), block):
            if cancelled():
                out.abort()
                return
            out.write(audio[i:i + block].astype(np.float32).reshape(-1, 1))


class Speaker:
    def __init__(self, synth: Synth | None = None, player=play):
        self._synth = synth or ENGINES[CONFIG["tts"]["engine"]]()
        self._play = player
        self._epoch = 0  # bumped by stop(); anything queued under an older epoch is dropped
        self._texts: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue(maxsize=3)
        threading.Thread(target=self._synth_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    def say(self, text: str) -> None:
        if text.strip():
            self._texts.put((self._epoch, text))

    def stop(self) -> None:
        self._epoch += 1

    def wait(self) -> None:
        self._texts.join()
        self._audio.join()

    def idle(self) -> bool:
        # Texts first: a sentence joins the audio queue before it leaves the text queue.
        return not self._texts.unfinished_tasks and not self._audio.unfinished_tasks

    def preparing(self) -> bool:
        return bool(self._texts.unfinished_tasks)

    def _synth_loop(self) -> None:
        while True:
            epoch, text = self._texts.get()
            try:
                if epoch == self._epoch:
                    self._audio.put((epoch, *self._synth(text)))
            except Exception as e:
                print(f"[tts error] {e}")
            finally:
                self._texts.task_done()

    def _play_loop(self) -> None:
        while True:
            epoch, audio, rate = self._audio.get()
            try:
                if epoch == self._epoch:
                    self._play(audio, rate, lambda: epoch != self._epoch)
            except Exception as e:
                print(f"[audio error] {e}")
            finally:
                self._audio.task_done()
