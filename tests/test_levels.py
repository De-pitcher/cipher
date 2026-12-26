import pytest

from cipher import tools
from cipher.numbers import parse_level
from cipher.tools import ToolError, brightness, volume
from test_cipher import result_of


class FakeSpeakers:
    level, muted = 0.5, False

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, level, _):
        self.level = level

    def GetMute(self):
        return self.muted

    def SetMute(self, muted, _):
        self.muted = bool(muted)


class FakeScreen:
    level = 50

    def get(self):
        return self.level

    def set(self, level):
        self.level = level


@pytest.fixture(autouse=True)
def speakers(monkeypatch):
    fake = FakeSpeakers()
    monkeypatch.setattr(volume, "_speakers", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    fake = FakeScreen()
    monkeypatch.setattr(brightness, "_Screen", lambda: fake)
    return fake


@pytest.mark.parametrize("change, level", [
    ("40", 40), ("40%", 40), ("forty percent", 40), ("max", 100), ("half", 50), ("0", 0),
    ("up", 60), ("down", 40), ("up by 20", 70), ("down twenty percent", 30), ("up by 90", 100), ("down by 90", 0),
    ("101", None), ("-10", None), ("1.5", None), ("loud", None), ("up by a lot", None), ("", None),
])
def test_parse_level(change, level):
    assert parse_level(change, 50) == level


@pytest.mark.parametrize("text, level", [
    ("Set the volume to 40%.", 40), ("turn the volume down to thirty percent", 30), ("Volume 25", 25),
    ("Turn up the volume.", 60), ("turn the volume down", 40), ("Turn the volume up by 20.", 70),
    ("volume down", 40), ("Make it a bit louder", 60), ("quieter", 40), ("set volume to max", 100),
])
def test_fast_path_volume(speakers, text, level):
    assert result_of(text) == f"Volume at {level} percent."
    assert round(speakers.level * 100) == level


def test_mute(speakers):
    assert result_of("Mute.") == "Muted." and speakers.muted
    assert result_of("What's the volume?") == "The volume is muted."
    result_of("turn down the volume")
    assert speakers.muted
    result_of("turn up the volume")
    assert not speakers.muted
    result_of("mute the sound")
    assert result_of("unmute") == "Unmuted, at 50 percent." and not speakers.muted


@pytest.mark.parametrize("text, level", [
    ("Set the brightness to 40 percent.", 40), ("set screen brightness to 80", 80), ("Turn down the brightness", 40),
    ("turn the brightness up by twenty", 70), ("brightness 0", brightness.LOWEST),
])
def test_fast_path_brightness(screen, text, level):
    assert result_of(text) == f"Brightness at {level} percent."
    assert screen.level == level


def test_checking_changes_nothing(speakers, screen):
    assert result_of("what's the volume") == "The volume is at 50 percent."
    assert result_of("What is the brightness?") == "The brightness is at 50 percent."
    assert (speakers.level, screen.level) == (0.5, 50)


@pytest.mark.parametrize("text", ["set the volume to 400", "set the brightness to cosy", "volume of a sphere"])
def test_unclear_levels_go_to_the_llm(speakers, screen, text):
    assert result_of(text) is None
    assert (speakers.level, screen.level) == (0.5, 50)


def test_llm_errors_are_spoken():
    assert "0 to 100" in tools.run("set_volume", {"change": "150"})
    assert "0 to 100" in tools.run("set_brightness", {"change": "cosy"})


def test_screen_without_brightness_control(monkeypatch):
    def unsupported():
        raise ToolError("I can't control the brightness of this screen.")
    monkeypatch.setattr(brightness, "_Screen", unsupported)
    assert "can't control" in tools.run("set_brightness", {"change": "40"})
