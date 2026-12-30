"""Console windows that Cipher starts, and may therefore close."""
import os
import subprocess
import sys
from pathlib import Path

import psutil


def environment() -> dict[str, str]:
    """Ours without Cipher's virtual environment, or "python" would mean Cipher's Python."""
    if sys.prefix == sys.base_prefix:
        return dict(os.environ)
    ours = str(Path(sys.prefix)).lower()
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")}
    for key in env:
        if key.upper() == "PATH":
            env[key] = os.pathsep.join(p for p in env[key].split(os.pathsep) if not p.lower().startswith(ours))
    return env


def start(command: list[str], folder: Path, env: dict[str, str] | None = None) -> subprocess.Popen:
    """Windows shows it in the user's default terminal app. The folder is the working
    directory, never part of the command line, and nothing the user said may be either."""
    return subprocess.Popen(command, cwd=folder, env=env or environment(),
                            creationflags=subprocess.CREATE_NEW_CONSOLE)


def open_shell(folder: Path) -> subprocess.Popen:
    from .config import CONFIG
    if os.name == "nt" and CONFIG["agents"].get("program") == "claude" and CONFIG["agents"].get("reuse_shell", True):
        from . import shell
        return shell.open_shell(folder)
    return start(["powershell.exe", "-NoLogo"], folder)


def end(process: subprocess.Popen) -> bool:
    """Close a window and whatever runs in it. False if it is still there."""
    if process.poll() is not None:
        return True
    try:
        children = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return process.poll() is not None
    except psutil.Error:
        return False
    if process.poll() is not None:
        return True
    for p in reversed(children):
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            continue
        except (psutil.Error, OSError):
            return False
    if children and psutil.wait_procs(children, timeout=1)[1]:
        return False
    try:
        if process.poll() is None:
            process.terminate()
        process.wait(3)
    except (subprocess.TimeoutExpired, OSError, psutil.Error):
        return process.poll() is not None
    return process.poll() is not None
