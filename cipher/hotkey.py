"""Global hold-to-talk key."""
from typing import Callable


class PushToTalk:
    """Callbacks run inside a Windows keyboard hook, so they must return at once:
    Windows silently removes hooks that are slow."""

    def __init__(self, key: str, on_press: Callable[[], None], on_release: Callable[[], None]):
        from pynput import keyboard

        self._key = getattr(keyboard.Key, key)
        self._on_press, self._on_release = on_press, on_release
        self._held = False  # Windows repeats key-down events while a key is held
        self._listener = keyboard.Listener(on_press=self._down, on_release=self._up)

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()

    def _down(self, key) -> None:
        if key == self._key and not self._held:
            self._held = True
            self._on_press()

    def _up(self, key) -> None:
        if key == self._key and self._held:
            self._held = False
            self._on_release()
