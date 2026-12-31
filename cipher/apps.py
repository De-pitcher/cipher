"""Apps installed on this computer, and the windows that are open."""

import ctypes
import json
import re
import subprocess
import threading
from ctypes import wintypes
from dataclasses import dataclass

import psutil

from .config import CONFIG

# Command lines have their own tool. The rest are not apps.
BLOCKED = re.compile(r"uninstall|powershell|command prompt|\bcmd\b|terminal|regist(?:ry|er)|\bbash\b|ubuntu|debian|\bwsl\b|"
                     r"cygwin|msys|mingw|\bprompt\b|native tools|recovery|documentation|\bdocs?\b|read ?me|manual|"
                     r"release notes|website|\bhelp\b|on the web|debuggable|administrative|\bodbc\b|run$", re.I)
SPOKEN = {"vs code": "visual studio code", "code": "visual studio code", "vscode": "visual studio code",
          "browser": "chrome", "google chrome": "chrome", "explorer": "file explorer", "files": "file explorer",
          "calc": "calculator", "windows settings": "settings"}
_found: dict[str, tuple[str, str]] = {}  # comparable name: (spoken name, target)
_started = threading.Event()


def _key(name):
    return " ".join(re.findall(r"[a-z0-9+#]+", name.casefold().replace("_", " ")))


def load():
    """Read the Start menu once, in the background. The command is fixed."""
    if _started.is_set():
        return
    _started.set()
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, timeout=40, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        items = json.loads(out.decode("utf-8", "replace"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return
    for item in items if isinstance(items, list) else [items]:
        name, target = str(item.get("Name", "")), str(item.get("AppID", ""))
        if name and target and not BLOCKED.search(name) and "://" not in target:
            _found.setdefault(_key(name), (name, "shell:AppsFolder\\" + target))


def find(name, exact=False):
    """(spoken name, target) for an installed app, or None. The name only ever selects an entry."""
    wanted = re.sub(r"^(?:the|my) | (?:app|application|program)$", "", _key(name))
    wanted = SPOKEN.get(wanted, wanted)
    if wanted in CONFIG["apps"]:
        return wanted, CONFIG["apps"][wanted]
    if hit := _found.get(wanted):
        return hit
    if exact or len(wanted) < 3:
        return None
    close = [k for k in _found if f" {wanted} " in f" {k} "]
    return _found[min(close, key=len)] if close else None


@dataclass(frozen=True)
class Window:
    handle: int
    process: str
    title: str


def windows():
    """Open windows that belong to apps, front to back."""
    user, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if user.IsWindowVisible(handle) and user.GetWindowTextLengthW(handle) and not user.GetWindow(handle, 4):
            kind, title, pid = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(256), wintypes.DWORD()
            user.GetClassNameW(handle, kind, 64)
            user.GetWindowTextW(handle, title, 256)
            user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if kind.value not in {"Progman", "WorkerW", "Shell_TrayWnd"}:  # the desktop itself
                cloaked = wintypes.DWORD()  # set for Store apps that are suspended, which look open but aren't
                ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(cloaked), 4)
                try:
                    name = psutil.Process(pid.value).name().removesuffix(".exe")
                    if name == "ApplicationFrameHost":
                        name = title.value.rpartition(" - ")[2]  # the frame around a Store app
                    if name != "TextInputHost" and not cloaked.value:
                        found.append(Window(handle, name, title.value))
                except psutil.Error:
                    pass
        return True

    user.EnumWindows(each, 0)
    return found


def running():
    return sorted({w.process for w in windows()}, key=str.casefold)


def belonging(name):
    """The windows of one app, or an empty list if the name doesn't fit exactly one."""
    wanted = _key(name)
    wanted = {"google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge", "file explorer": "explorer",
              "vs code": "code", "visual studio code": "code"}.get(wanted, wanted)
    found = [w for w in windows() if wanted.replace(" ", "") == _key(w.process).replace(" ", "")
             or f" {wanted} " in f" {_key(w.title.rpartition(' - ')[2])} "]
    return found if len({w.process for w in found}) == 1 else []


def close(found):
    for w in found:
        ctypes.windll.user32.PostMessageW(w.handle, 0x0010, 0, 0)  # the same as clicking X


def press(*keys):
    """Press a fixed key combination."""
    for k in keys:
        ctypes.windll.user32.keybd_event(k, 0, 0, 0)
    for k in reversed(keys):
        ctypes.windll.user32.keybd_event(k, 0, 2, 0)
