"""The core loop. It knows nothing about individual tools."""
import queue
import threading
import time
from threading import Event

from . import jobs
from .brain import Brain
from .config import CONFIG, ROOT
from .conversation import Conversation


KEEP_WARM_SECONDS = 600  # must be shorter than keep_alive in config.toml


class Assistant:
    def __init__(self, mute: bool = False, use_mic: bool = True):
        print("Loading models...")
        self.speaker = None
        if not mute:
            from .voice import Speaker
            self.speaker = Speaker()
        if use_mic:
            from .ears import Ears
            self.ears = Ears()
        self.brain = Brain(conversation=Conversation(ROOT / ".cipher" / "projects.sqlite3"))
        self._cancel = Event()  # belongs to the newest turn; set to interrupt it
        self._turn = threading.Lock()  # held while a request is being handled
        self._turn_done = Event()
        self._turn_done.set()  # load Qwen in the background, never block direct commands
        self._listening = False  # True while the hotkey is held
        self.timings = False
        self._keys: queue.Queue = queue.Queue()
        self._recordings: queue.Queue = queue.Queue()

    def handle(self, text: str, cancel: Event) -> None:
        with self._turn:
            try:
                self._reply(text, cancel)
            finally:
                self.brain.trim()
                self._turn_done.set()

    def _warm_loop(self) -> None:
        """Between requests, let the LLM read the last turn, and keep it loaded."""
        while True:
            completed = self._turn_done.wait(KEEP_WARM_SECONDS)
            self._turn_done.clear()
            if completed and getattr(self.brain, "route", "model") not in ("", "model") and self.brain.model_seconds == 0:
                continue
            while self._listening or self._turn.locked() or (self.speaker and self.speaker.preparing()):
                time.sleep(0.05)  # speech first: both need the processor
            try:
                self.brain.warm_up()
            except Exception as e:
                print(f"[warm-up error] {e}")

    def _reply(self, text: str, cancel: Event) -> None:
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
            if getattr(self, "timings", False):
                print(f"        [{self.brain.route}, first reply {first*1000:.1f} ms, "
                      f"language model {self.brain.model_seconds*1000:.1f} ms]")

    def _announce_loop(self) -> None:
        """Speak what background jobs have to say, once there is a quiet moment."""
        while True:
            text = jobs.announcements.get()
            try:
                while not self._announce(text):
                    time.sleep(0.2)
            except Exception as e:
                print(f"[announcement error] {e}")

    def _announce(self, text: str) -> bool:
        """False if now is a bad time: the user is speaking, or Cipher is."""
        with self._turn:
            if self._listening or (self.speaker and not self.speaker.idle()):
                return False
            if self.speaker:
                self.speaker.say(text)
                if self._listening:  # the key went down just now; don't talk into the microphone
                    self.speaker.stop()
                    return False
            print(f"\nCipher: {text}")
            return True

    def run_text(self) -> None:
        threading.Thread(target=self._announce_loop, daemon=True).start()
        threading.Thread(target=self._warm_loop, daemon=True).start()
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
        threading.Thread(target=self._announce_loop, daemon=True).start()
        threading.Thread(target=self._warm_loop, daemon=True).start()
        key = CONFIG["hotkey"]["key"]
        hotkey = PushToTalk(key, self._interrupt_and_listen, self._stop_listening)
        hotkey.start()
        print(f"Ready. Hold {key} and speak. Press Ctrl+C to quit.")
        try:
            while True:
                try:
                    recording, cancel, released = self._recordings.get(timeout=0.2)  # keeps Ctrl+C responsive
                except queue.Empty:
                    continue
                try:
                    self._handle_speech(recording, cancel, released)
                except Exception as e:
                    print(f"[error] {e}")
                    if self.speaker:
                        self.speaker.say("Sorry, something went wrong.")
        except KeyboardInterrupt:
            pass
        finally:
            hotkey.stop()

    def _interrupt_and_listen(self) -> None:
        self._listening = True  # before stop(), or _announce could slip in between
        self._cancel.set()
        if self.speaker:
            self.speaker.stop()
        self._keys.put(("down", None))

    def _stop_listening(self) -> None:
        self._listening = False
        self._keys.put(("up", time.perf_counter()))

    def _record_loop(self) -> None:
        while True:
            try:
                key, released = self._keys.get()
                if key == "down":
                    self.ears.start()
                    print("Listening...")
                    continue
                recording = self.ears.stop()
                if recording is not None:
                    self._cancel = Event()
                    self._recordings.put((recording, self._cancel, released))
            except Exception as e:
                print(f"[microphone error] {e}")

    def _handle_speech(self, recording, cancel: Event, released: float) -> None:
        start = time.perf_counter()
        text = recording.text()
        ready = time.perf_counter()
        if not text:
            print("(heard nothing)")
            return
        print(f"You: {text}   [transcribed in {ready - start:.1f}s]")
        if self.timings:
            print(f"        [release to text {(ready - released)*1000:.1f} ms, "
                  f"preview {'reused' if recording.preview_used else 'unused'}]")
        self.handle(text, cancel)
