import pytest

from cipher import resources, console


@pytest.fixture(autouse=True)
def isolated_sessions(monkeypatch):
    monkeypatch.setattr(resources, "registry", resources.Registry())
    monkeypatch.setattr(console, "open_shell", lambda folder: console.start(["powershell.exe", "-NoLogo"], folder))
