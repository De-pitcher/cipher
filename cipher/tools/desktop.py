"""Everyday controls: media, apps, websites, projects on screen and reminders."""
import ctypes
import os
import re
import subprocess
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

from .. import apps, jobs, projects
from ..numbers import parse_duration, say_duration
from . import Confirm, ToolError, timers, tool

MEDIA = {"play": 0xB3, "pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
KEEP_OPEN = {"windowsterminal", "powershell", "pwsh", "cmd", "conhost"}  # Cipher may be running in one


@tool(patterns=[r"(?P<action>play|pause|resume)(?: the| my)?(?: music| song| video| media)?",
                r"(?P<action>next|previous|skip)(?: the| this)?(?: song| track| video)"])
def media_control(action: str) -> str:
    """Play, pause or skip whatever is playing.

    Args:
        action: play, pause, next, previous or stop
    """
    name = {"resume": "play", "skip": "next"}.get(action.lower().strip(), action.lower().strip())
    if name not in MEDIA:
        raise ToolError("I can play, pause, stop or skip.")
    apps.press(MEDIA[name])
    return {"play": "Okay.", "pause": "Okay.", "next": "Next.", "previous": "Going back.", "stop": "Stopped."}[name]


@tool(patterns=[r"lock (?:the |my |this )?(?:computer|laptop|screen|pc|system)"])
def lock_computer() -> str:
    """Lock the screen. The user has to sign in again."""
    return "Locking." if ctypes.windll.user32.LockWorkStation() else "I couldn't lock the screen."


@tool(patterns=[r"take (?:a )?screenshot"])
def take_screenshot() -> str:
    """Save a picture of the screen in the Screenshots folder."""
    apps.press(0x5B, 0x2C)
    return "Screenshot saved in your Pictures folder."


@tool()
def close_app(name: str) -> str | Confirm:
    """Close an app that is open. Asks the user first.

    Args:
        name: The app's name, for example "Spotify"
    """
    found = apps.belonging(name)
    if not found:
        return f"I can't find one open app called {name}."
    process = found[0].process
    if process.casefold() in KEEP_OPEN:
        return "I don't close terminals that way. Ask me to close a terminal I opened."
    count = f"{len(found)} {name} windows" if len(found) > 1 else name

    def act():
        now = [w for w in apps.belonging(name) if w.process == process]
        if not now:
            return f"{name} is already closed."
        apps.close(now)
        return f"Closing {name}. It may ask you to save."
    return Confirm(f"Close {count}?", act, verb="close", qualifier=rf"close (?:it|that|{re.escape(name)})")


@tool()
def open_website(site: str) -> str:
    """Open a website in the browser.

    Args:
        site: The site's address without a path, for example "youtube.com"
    """
    host = re.sub(r"^https?://", "", site.strip().lower()).rstrip("/")
    if not HOST.fullmatch(host):
        raise ToolError("I need a site name, like youtube.com.")
    webbrowser.open(f"https://{host}/")
    return f"Opening {host.removeprefix('www.')}."


@tool()
def search_web(query: str, where: str = "google") -> str:
    """Open search results in the browser, on Google, YouTube or Maps. For news and anything current.

    Args:
        query: What to search for
        where: google, youtube or maps
    """
    pages = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query=",
             "maps": "https://www.google.com/maps/search/"}
    place = where.strip().lower() if where.strip().lower() in pages else "google"
    webbrowser.open(pages[place] + quote_plus(query.strip()[:200]))
    return f"Here's {query.strip()[:80]} on {'Google Maps' if place == 'maps' else place.replace('youtube', 'YouTube').replace('google', 'Google')}."


@tool()
def open_project(project: str, where: str = "folder", *, _session=None) -> str:
    """Show a project on screen, in Visual Studio Code or in File Explorer.

    Args:
        project: The project's name
        where: editor or folder
    """
    from ..explore import NotFound, _project
    try:
        chosen = _project(project)
    except NotFound:
        raise ToolError(f"I don't know a project called {project}.") from None
    if not projects.available(chosen.path):
        return "That project is no longer available."
    if _session:
        _session.used(chosen)
    if where.strip().lower() in {"editor", "vs code", "vscode", "code", "visual studio code"}:
        for base in (os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("PROGRAMFILES", "")):
            editor = Path(base) / "Microsoft VS Code" / "Code.exe"
            if editor.is_file():
                subprocess.Popen([str(editor), str(chosen.path)], close_fds=True)
                return f"Opening {chosen.name} in VS Code."
        return "I couldn't find VS Code on this computer."
    os.startfile(chosen.path)
    return f"Opening the {chosen.name} folder."


@tool()
def remind_me(about: str, duration: str) -> str:
    """Speak a reminder later, while Cipher is running.

    Args:
        about: What to be reminded of, for example "call Ada"
        duration: How long from now, with units, for example "25 minutes"
    """
    seconds = parse_duration(str(duration))
    if seconds is None or not 1 <= seconds <= timers.MAX_SECONDS:
        raise ToolError("I need a time within the next 24 hours.")
    what = " ".join(about.split())[:160].rstrip(".")
    due = time.monotonic() + seconds
    jobs.start("timer", f"reminder to {what}", lambda cancelled: timers._wait(due, f"Reminder: {what}.", cancelled), due)
    return f"Okay, I'll remind you in {say_duration(seconds)}: {what}."
