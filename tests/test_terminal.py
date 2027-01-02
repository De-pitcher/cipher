import os
import subprocess
import sys
from pathlib import Path
from threading import Event

import pytest

from cipher import console, projects, tools
from cipher.brain import Brain
from cipher.projects import Project
from cipher.tools import Confirm, terminal
from test_cipher import FakeClient

BLOG = Project("blog", Path("C:/x/blog"))
SHOP = Project("acme shop", Path("C:/x/shop"))
API = Project("acme API", Path("C:/x/api"))


class FakeShell:
    def __init__(self, args, **kwargs):
        self.args, self.cwd, self.open = args, kwargs["cwd"], True

    def poll(self):
        return None if self.open else 0


@pytest.fixture(autouse=True)
def started(monkeypatch):
    """Records what would have been started. Nothing here ever opens a real terminal."""
    shells = []

    def popen(args, **kwargs):
        shells.append(FakeShell(args, **kwargs))
        return shells[-1]

    def close(shell):
        shell.open = False
        return True

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(console, "end", close)
    monkeypatch.setattr(projects, "known", lambda: [BLOG, SHOP, API])
    return shells


def said(text):
    return tools.match(text)[1]


@pytest.mark.parametrize("text", [
    "Open a terminal in blog.", "open a new terminal in the blog project", "Hey Cipher, launch a terminal for my blog",
    "Open blog in a terminal", "open the blog project in the terminal", "start a command line in blog",
    "Open a terminal and blog.",
])
def test_fast_path_opens_the_project(started, text):
    assert said(text) == "Opening a terminal in blog."
    assert [s.cwd for s in started] == [BLOG.path]


def test_asks_when_the_project_is_missing_or_unclear(started):
    brain = Brain(FakeClient())
    assert list(brain.reply("open a terminal", Event())) == ["In which project?"]
    assert list(brain.reply("acme", Event())) == ["Which one: acme shop or acme API?"]
    assert started == []
    assert list(brain.reply("the API", Event())) == ["Opening a terminal in acme API."]
    assert [s.cwd for s in started] == [API.path]


def test_unknown_project_is_left_to_the_llm_and_then_refused(started):
    assert tools.match("open a terminal in system32") is None
    assert tools.match("open a terminal and tell me the time") is None
    assert "don't know" in tools.run("open_terminal", {"project": "system32"})
    assert started == []


@pytest.mark.parametrize("project", ["blog & calc", "blog; calc", "blog | calc", '"blog" -d C:\\', "blog $(calc)"])
def test_spoken_words_never_reach_the_command_line(started, project):
    tools.run("open_terminal", {"project": project})
    assert all(s.args == ["powershell.exe", "-NoLogo"] and s.cwd == BLOG.path for s in started)


def test_the_terminal_does_not_inherit_ciphers_python(monkeypatch):
    monkeypatch.setattr(sys, "prefix", "C:\\cipher\\.venv")
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    monkeypatch.setenv("PATH", os.pathsep.join([f"{sys.prefix}\\Scripts", "C:\\Windows"]))
    env = {k.upper(): v for k, v in console.environment().items()}
    assert "VIRTUAL_ENV" not in env and env["PATH"] == "C:\\Windows"


@pytest.mark.parametrize("text, closed", [
    ("Close the terminal.", ["shop"]), ("close the terminal in blog", ["blog"]), ("close the blog terminal", ["blog"]),
    ("close all terminals", ["blog", "shop"]), ("close all my terminals", ["blog", "shop"]),
])
def test_closes_only_after_a_yes(started, text, closed):
    said("open a terminal in blog")
    said("open a terminal in acme shop")
    question = said(text)
    assert isinstance(question, Confirm) and all(s.open for s in started)
    assert question.action() == "Closed."
    assert [s.cwd.name for s in started if not s.open] == closed


def test_only_closes_terminals_it_opened(started):
    assert "only close the ones I opened" in said("close the terminal")
    said("open a terminal in blog")
    assert said("close the terminal in acme shop") == "I don't have a terminal open in acme shop."
    started[0].open = False  # the user closed it by hand
    assert "don't have any" in said("close the terminal")


def test_lists_recent_projects(monkeypatch):
    assert said("What projects do I have?") == "You have 3 projects: blog, acme shop and acme API."
    many = [Project(f"app {i}", Path(f"C:/x/{i}")) for i in range(9)]
    monkeypatch.setattr(projects, "known", lambda: many)
    assert said("list my projects") == "You have 9 projects. The most recent are app 0, app 1, app 2, app 3 and app 4."
    monkeypatch.setattr(projects, "known", lambda: [])
    assert "config.local.toml" in said("list my projects")
