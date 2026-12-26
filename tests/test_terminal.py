import subprocess
import sys
from pathlib import Path

import pytest

from cipher import projects, tools
from cipher.projects import Project
from cipher.tools import terminal

BLOG, SHOP, API = Project("blog", Path("C:/x/blog")), Project("acme shop", Path("C:/x/shop")), Project("acme API", Path("C:/x/api"))


@pytest.fixture(autouse=True)
def started(monkeypatch):
    """Records what would have been started. Nothing here ever opens a real terminal."""
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(terminal.shutil, "which", lambda name: "C:/wt.exe")
    monkeypatch.setattr(projects, "known", lambda: [BLOG, SHOP, API])
    return calls


@pytest.mark.parametrize("text", [
    "Open a terminal in blog.", "open a new terminal in the blog project", "Hey Cipher, launch a terminal for my blog",
    "Open blog in a terminal", "open the blog project in the terminal", "start a command line in blog",
    "Open a terminal and blog.",
])
def test_fast_path_opens_the_project(started, text):
    assert tools.match(text)[1] == "Opening a terminal in blog."
    (args, kwargs), = started
    assert args == ["C:/wt.exe", "-d", "."] and kwargs["cwd"] == BLOG.path


def test_asks_when_the_project_is_missing_or_unclear(started):
    assert tools.match("open a terminal")[1] == "In which project?"
    assert tools.match("open a terminal in acme")[1] == "Which one: acme shop or acme API?"
    assert started == []


def test_unknown_project_is_left_to_the_llm_and_then_refused(started):
    assert tools.match("open a terminal in system32") is None
    assert tools.match("open a terminal and tell me the time") is None
    assert "don't know" in tools.run("open_terminal", {"project": "system32"})
    assert started == []


@pytest.mark.parametrize("project", ["blog & calc", "blog; calc", "blog | calc", '"blog" -d C:\\', "blog $(calc)"])
def test_spoken_words_never_reach_the_command_line(started, project):
    tools.run("open_terminal", {"project": project})
    assert all(args == ["C:/wt.exe", "-d", "."] and kwargs["cwd"] == BLOG.path for args, kwargs in started)


def test_falls_back_to_powershell(started, monkeypatch):
    monkeypatch.setattr(terminal.shutil, "which", lambda name: None)
    tools.run("open_terminal", {"project": "blog"})
    (args, kwargs), = started
    assert args == ["powershell.exe"] and kwargs["cwd"] == BLOG.path


def test_the_terminal_does_not_inherit_ciphers_python(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    monkeypatch.setenv("PATH", f"{sys.prefix}\\Scripts;C:\\Windows")
    env = {k.upper(): v for k, v in terminal._environment().items()}
    assert "VIRTUAL_ENV" not in env and env["PATH"] == "C:\\Windows"
