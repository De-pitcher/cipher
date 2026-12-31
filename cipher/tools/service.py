"""Compose project discovery, shell selection, launch and verification as a single request."""
import re

from .. import console, projects, resources, servers, workspace
from ..conversation import CURRENT, key
from . import Confirm, tool
from ._which import in_project
from .agents import KEEP_SHELL

START = r"(?:run|start|launch|bring up|spin up)"
SERVICE = r"(?:the |a |my )?(?:dev |development |web |api )?server"
WHERE = r"(?:in|on|for|from) (?:the |my )?"
WINDOW = r"(?:terminal|console|shell)"
LOCATION = rf"(?P<location>(?:(?:most recent|last|latest|newest|current|this|that|same) )?{WINDOW}|here)"


@tool(patterns=[
    rf"(?P<opening>open) (?:the |my )?(?:project )?(?P<project>.+?)(?: project| folder| repo)?"
    rf"(?: in (?:a |the )?{WINDOW})? and (?:then )?{START} {SERVICE}",
    rf"{START} {SERVICE} (?:{WHERE})?{LOCATION}",
    rf"{START} {SERVICE}(?: {WHERE}(?:project )?(?P<project>.+?)(?: project| folder| repo)?)?",
], dictated=("opening",))
def start_server(project: str = "", location: str = "", opening: str = "", *, _session=None):
    """Propose running a project's development server. Never accept commands or arguments.

    Args:
        project: Project name, it, or blank
        location: Current terminal, last terminal or blank
    """
    if project and re.search(r"\b(?:and|then|also) (?:close|stop|start|open|run|delete)\b", project, re.I):
        return "I didn't start anything. Please give me one server request."
    live = resources.registry.running()
    if location:
        if not live:
            return "I don't have an open terminal to run the server in."
        latest = bool(re.search(r"\b(?:last|latest|newest|recent)\b", location, re.I))
        if not latest and len(live) != 1:
            def existing(chosen):
                matches = [t for t in live if t.project.path == chosen.path and t in resources.registry.running()]
                if len(matches) != 1:
                    return "I can't identify a single existing terminal. Please ask again."
                return _propose(chosen, matches[0], _session)
            return in_project(project, existing, active=[t.project for t in live], session=_session,
                              prompt="I can't tell which terminal is focused. Which project should I use?")
        target = live[-1]
        if project and projects._sound(project) != projects._sound(target.project.name):
            return "The terminal and project don't match. Nothing started."
        return _propose(target.project, target, _session, latest)

    def select(chosen):
        matches = [t for t in resources.registry.running() if t.project.path == chosen.path]
        if len(matches) > 1:
            return "Several terminals are open for that project. Please select the most recent terminal explicitly."
        return _propose(chosen, matches[0] if matches else None, _session)

    if not project or key(project) in CURRENT:
        if _session and _session.discussed and len(_session.subjects) == 1:
            return select(_session.discussed)
        if len(live) == 1 and not (_session and len(_session.subjects) > 1):
            return select(live[0].project)
        project = ""
    return in_project(project, select, session=_session, prompt="Which project should I run the server in?")


def _propose(project, shell, session, latest=False):
    if shell and shell.server:
        return _status(shell)
    if shell and shell.agent:
        return f"{shell.label} is using that terminal. I didn't send it a command."
    if not projects.available(project.path):
        return "That project is no longer available."
    try:
        recipe = servers.recipe_for(project.path)
    except workspace.Unavailable as error:
        return str(error)
    if not recipe:
        return f"I couldn't verify a supported server command in {project.name}. Nothing started."
    if shell and getattr(shell.process, "server_recipe", None) != recipe:
        return "The terminal doesn't have this startup configuration. Open a fresh terminal for that project."
    snapshot = shell.snapshot() if shell else None
    existing = tuple(t for t in resources.registry.running() if t.project.path == project.path)
    if any(t.server for t in existing):
        return "A managed server is already running in that project."

    def start():
        live = resources.registry.running()
        if (tuple(t for t in live if t.project.path == project.path) != existing
                or shell and (shell not in live or shell.snapshot() != snapshot or latest and shell is not live[-1])):
            return "The terminal selection changed. Please ask again."
        try:
            if not projects.available(project.path) or servers.recipe_for(project.path) != recipe:
                return "The project or startup configuration changed. Please ask again."
            if session and session.cancel and session.cancel.is_set():
                return "Interrupted."
            target = shell or resources.registry.track(project, console.open_shell(project.path))
            if getattr(target.process, "server_recipe", None) != recipe:
                return "The new terminal couldn't verify the startup configuration. The server was not requested."
            if session and session.cancel and session.cancel.is_set():
                return "The server launch was interrupted. The terminal is open."
            child = target.process.start_server(recipe)
        except (OSError, workspace.Unavailable):
            return "I couldn't verify startup. Check the terminal for a busy prompt or a changed directory."
        target.server = servers.Server(project, child)
        target.revision += 1
        target.server.watch()
        if session:
            session.used(project, confirmed=True)
            session.last_topic = "terminal"
            session.foreground_job(target)
        return f"I started the process in {project.name}. I'll check for a listening port."

    place = "the existing terminal" if shell else "a new terminal"
    return Confirm(f"Start {project.name} with {recipe.label} in {place}? This executes project code.",
                   start, verb="start", target=project, project=project.name)


def _status(shell):
    port = servers.listening(shell.server.process)
    if port:
        return f"The server process in {shell.project.name} is listening on port {port}."
    return f"The process in {shell.project.name} is running. I haven't verified a listening port."


def _select_server(project, session, use):
    live = [t for t in resources.registry.running() if t.server]
    if not live:
        return "I don't have any managed servers running."
    if not project and len(live) == 1:
        return use(live[0])

    def selected(p):
        found = [t for t in live if t.project.path == p.path and t in resources.registry.running() and t.server]
        if len(found) != 1:
            return "I can't identify that server. Please ask again."
        return use(found[0])
    return in_project(project, selected, active=[t.project for t in live], session=session,
                      prompt="Which project's server do you mean?")


@tool(patterns=[
    rf"(?:stop|shut down|terminate) {SERVICE}(?: {WHERE}(?P<project>.+?))?(?: {KEEP_SHELL})?",
    r"(?:i )?(?:stop|shut down|terminate) (?:the |this |my |the current )(?P<subject>project)",
], dictated=("subject",))
def stop_server(project: str = "", subject: str = "", *, _session=None):
    """Confirm termination of a server started by Cipher, keeping the terminal open.

    Args:
        project: Optional project name
    """
    if subject:
        current = _session.discussed if _session else None
        active = [t for t in resources.registry.running() if t.server or t.agent]
        if not current or len(active) != 1 or active[0].project.path != current.path or not active[0].server:
            return "Which running server or agent do you mean? Nothing stopped."

    def propose(shell):
        current = shell.server
        snapshot = shell.snapshot()
        process = current.process
        def stop():
            if (shell not in resources.registry.running() or shell.server is not current
                    or current.process is not process or shell.snapshot() != snapshot):
                return "That server changed. I didn't stop anything."
            if not current.stop():
                return "I couldn't verify that the server stopped."
            if shell in resources.registry.shells():
                return "The server process stopped. PowerShell is still open."
            return "The server process stopped. I couldn't verify that the shell stayed open."
        return Confirm(f"Terminate the server process and its children in {shell.project.name}?", stop, verb="stop")
    return _select_server(project, _session, propose)


@tool(patterns=[rf"(?:is {SERVICE} (?:up|running|ready)|check {SERVICE}|{SERVICE} status)(?: {WHERE}(?P<project>.+?))?"])
def server_status(project: str = "", *, _session=None):
    """Verify whether a managed server process owns a listening TCP port.

    Args:
        project: Optional project name
    """
    def report(shell):
        if _session:
            _session.foreground_job(shell)
        return _status(shell)
    return _select_server(project, _session, report)
