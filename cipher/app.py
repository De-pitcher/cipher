"""The core loop. It knows nothing about individual tools."""
import queue
import threading
import time
from threading import Event

from .brain import Brain
from .config import CONFIG


class Assistant:
    def __init__(self, mute: bool = False, use_mic: bool = True):
        print("Loading models...")
        self.speaker = None
        if not mute:
            from .voice import Speaker
            self.speaker = Speaker()
        if use_mic:
            from .ears import Recorder, Transcriber
            self.recorder = Recorder()
            self.transcriber = Transcriber()
        self.brain = Brain()
        self.brain.warm_up()
        self._cancel = Event()  # belongs to the newest turn; set to interrupt it
        self._keys: queue.Queue = queue.Queue()
        self._recordings: queue.Queue = queue.Queue()

    def handle(self, text: str, cancel: Event) -> None:
        start, first = time.perf_counter(), None
        for sentence in self.brain.reply(text, cancel):
            if cancel.is_set():
                break
            first = first or time.perf_counter() - start
            print(f"Cipher: {sentence}")
            if self.speaker:
                self.speaker.say(sentence)
        if first is not None:
            print(f"        [first sentence {first:.1f}s, total {time.perf_counter() - start:.1f}s]")

    def run_text(self) -> None:
        print("Type a request, or press Ctrl+C to quit.")
        try:
            while True:
                text = input("You: ").strip()
                if text:
                    self.handle(text, Event())
                    if self.speaker:
                        self.speaker.wait()
        except (KeyboardInterrupt, EOFError):
            pass

    def run_voice(self) -> None:
        from .hotkey import PushToTalk

        threading.Thread(target=self._record_loop, daemon=True).start()
        key = CONFIG["hotkey"]["key"]
        hotkey = PushToTalk(key, self._interrupt_and_listen, lambda: self._keys.put("up"))
        hotkey.start()
        print(f"Ready. Hold {key} and speak. Press Ctrl+C to quit.")
        try:
            while True:
                try:
                    audio, cancel = self._recordings.get(timeout=0.2)  # keeps Ctrl+C responsive
                except queue.Empty:
                    continue
                try:
                    self._handle_audio(audio, cancel)
                except Exception as e:
                    print(f"[error] {e}")
                    if self.speaker:
                        self.speaker.say("Sorry, something went wrong.")
        except KeyboardInterrupt:
            pass
        finally:
            hotkey.stop()

    def _interrupt_and_listen(self) -> None:
        self._cancel.set()
        if self.speaker:
            self.speaker.stop()
        self._keys.put("down")

    def _record_loop(self) -> None:
        while True:
            try:
                if self._keys.get() == "down":
                    self.recorder.start()
                    print("Listening...")
                    continue
                audio = self.recorder.stop()
                if audio is not None:
                    self._cancel = Event()
                    self._recordings.put((audio, self._cancel))
            except Exception as e:
                print(f"[microphone error] {e}")

    def _handle_audio(self, audio, cancel: Event) -> None:
        start = time.perf_counter()
        text = self.transcriber.transcribe(audio)
        if not text:
            print("(heard nothing)")
            return
        print(f"You: {text}   [transcribed in {time.perf_counter() - start:.1f}s]")
        self.handle(text, cancel)
