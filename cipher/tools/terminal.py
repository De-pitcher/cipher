import os
import subprocess
import sys
from pathlib import Path

import psutil

from .. import projects
from ..projects import Project
from . import Confirm, ToolError, tool

TERMINAL = r"(?:terminal|command line|command prompt|console)(?: window)?"

_opened: list[tuple[Project, subprocess.Popen]] = []  # Cipher only ever closes its own


def _environment() -> dict[str, str]:
    """Ours without Cipher's virtual environment, or "python" would mean Cipher's Python."""
    if sys.prefix == sys.base_prefix:
        return dict(os.environ)
    ours = str(Path(sys.prefix)).lower()
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")}
    for key in env:
        if key.upper() == "PATH":
            env[key] = os.pathsep.join(p for p in env[key].split(os.pathsep) if not p.lower().startswith(ours))
    return env


def _start(folder: Path) -> subprocess.Popen:
    # The folder is the working directory, never part of the command line. Windows shows the
    # shell in the user's default terminal app, and the process is ours to close.
    return subprocess.Popen(["powershell.exe", "-NoLogo"], cwd=folder, env=_environment(),
                            creationflags=subprocess.CREATE_NEW_CONSOLE)


def _running() -> list[tuple[Project, subprocess.Popen]]:
    _opened[:] = [(project, shell) for project, shell in _opened if shell.poll() is None]
    return list(_opened)


def _end(shell: subprocess.Popen) -> None:
    """Close a shell and whatever it is running."""
    try:
        tree = [*psutil.Process(shell.pid).children(recursive=True), shell]
    except psutil.NoSuchProcess:
        return
    for process in tree:
        try:
            process.terminate()
        except (psutil.Error, OSError):
            pass  # it ended by itself
    try:
        shell.wait(3)
    except subprocess.TimeoutExpired:
        raise ToolError("The terminal didn't close.")


def _one(project: str) -> Project | str:
    """The project meant, or the question to ask."""
    found = projects.find(project)
    if not found:
        raise ToolError(f"I don't know a project called {project}.")
    return found[0] if len(found) == 1 else projects.which(found)


@tool(patterns=[
    # Speech-to-text often hears "in" as "and".
    rf"(?:open|start|launch)(?: up)?(?: me)?(?: a| the)?(?: new)? {TERMINAL} (?:in|and|for|at|on)(?: the| my)? "
    r"(?P<project>.+?)(?: project| folder| repo)?",
    rf"open(?: up)?(?: the| my)? (?P<project>.+?)(?: project| folder| repo)? in (?:a |the )?(?:new )?{TERMINAL}",
    rf"(?:open|start|launch)(?: up)?(?: a| the)?(?: new)? {TERMINAL}",
], examples={"I want to run some commands in my blog project": "blog"})
def open_terminal(project: str = "") -> str:
    """Open a terminal window in one of the user's projects.

    Args:
        project: The project's name as the user said it. Leave empty if not stated
    """
    if not project.strip():
        return "In which project?"
    chosen = _one(project)
    if isinstance(chosen, str):
        return chosen
    try:
        _opened.append((chosen, _start(chosen.path)))
    except OSError:
        return "I couldn't open a terminal."
    return f"Opening a terminal in {chosen.name}."


@tool(patterns=[
    rf"(?:close|exit|shut)(?: down)?(?: the| my| that)? {TERMINAL}",
    rf"(?:close|exit|shut)(?: down)?(?: the| my| that)? {TERMINAL} (?:in|and|for|at|on)(?: the| my)? "
    r"(?P<project>.+?)(?: project| folder| repo)?",
    r"(?:close|exit|shut)(?: down)? (?P<project>all)(?: of)?(?: the| my)? terminals",
    rf"(?:close|exit|shut)(?: down)?(?: the| my)? (?P<project>.+?) {TERMINAL}",
], examples={"I'm finished with that terminal": ""})
def close_terminal(project: str = "") -> str | Confirm:
    """Close a terminal that you opened earlier.

    Args:
        project: The project it is in, or "all". Leave empty if not stated
    """
    project = project.strip()
    running = _running()
    if not running:
        return "I don't have any terminals open. I can only close the ones I opened."
    if project and project.lower() != "all":
        chosen = _one(project)
        if isinstance(chosen, str):
            return chosen
        running = [(p, shell) for p, shell in running if p.path == chosen.path]
        if not running:
            return f"I don't have a terminal open in {chosen.name}."
    elif not project:
        running = running[-1:]  # the newest is the one people mean by "the terminal"
    question = (f"Close the terminal in {running[0][0].name}? Anything running in it will stop." if len(running) == 1
                else f"Close {len(running)} terminals? Anything running in them will stop.")

    def close() -> str:
        for _, shell in running:
            _end(shell)
        return "Closed."

    return Confirm(question, close)
