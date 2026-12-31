import pytest

from cipher import resources, console
from cipher.config import CONFIG


@pytest.fixture(autouse=True)
def isolated_sessions(monkeypatch):
    monkeypatch.setitem(CONFIG, "cloud", {})  # tests never reach a cloud model
    monkeypatch.setattr(resources, "registry", resources.Registry())
    monkeypatch.setattr(console, "open_shell", lambda folder: console.start(["powershell.exe", "-NoLogo"], folder))
