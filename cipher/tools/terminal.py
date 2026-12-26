import subprocess

from .. import console, projects
from ..projects import Project
from . import Confirm, tool
from ._which import one_project

TERMINAL = r"(?:terminal|command line|command prompt|console)(?: window)?"

_opened: list[tuple[Project, subprocess.Popen]] = []  # Cipher only ever closes its own


def _running() -> list[tuple[Project, subprocess.Popen]]:
    _opened[:] = [(project, shell) for project, shell in _opened if shell.poll() is None]
    return list(_opened)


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
    chosen = one_project(project)
    if isinstance(chosen, str):
        return chosen
    try:
        _opened.append((chosen, console.start(["powershell.exe", "-NoLogo"], chosen.path)))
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
        chosen = one_project(project)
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
        closed = [console.end(shell) for _, shell in running]
        return "Closed." if all(closed) else "I couldn't close all of it."

    return Confirm(question, close)
