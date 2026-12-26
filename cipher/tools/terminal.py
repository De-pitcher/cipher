import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import projects
from . import ToolError, tool

TERMINAL = r"(?:terminal|command line|command prompt|console)(?: window)?"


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


def _open(folder: Path) -> None:
    # The folder is the working directory, never part of the command line.
    windows_terminal = shutil.which("wt.exe")
    if windows_terminal:
        subprocess.Popen([windows_terminal, "-d", "."], cwd=folder, env=_environment())
    else:
        subprocess.Popen(["powershell.exe"], cwd=folder, env=_environment(),
                         creationflags=subprocess.CREATE_NEW_CONSOLE)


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
    found = projects.find(project)
    if not found:
        raise ToolError(f"I don't know a project called {project}.")
    if len(found) > 1:
        return projects.which(found)
    try:
        _open(found[0].path)
    except OSError:
        return "I couldn't open a terminal."
    return f"Opening a terminal in {found[0].name}."
