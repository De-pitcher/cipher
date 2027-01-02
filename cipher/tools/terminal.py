import re

from .. import console, projects, resources
from ..conversation import OTHER, key
from ..projects import Project
from . import Ask, Choice, Confirm, Question, tool
from ._which import in_project

TERMINAL = r"(?:terminal|command line|command prompt|console)(?: window)?"


def sole_project() -> Project | None:
    """Resolve 'it' only when all live Cipher shells point to one project."""
    by_path = {t.project.path: t.project for t in resources.registry.shells()}
    return next(iter(by_path.values())) if len(by_path) == 1 else None


@tool(patterns=[
    rf"(?:open|start|launch)(?: up)?(?: me)?(?: a| the)?(?: new)? {TERMINAL} (?:in|and|for|at|on)(?: the| my)? "
    r"(?P<project>.+?)(?: project| folder| repo)?",
    rf"open(?: up)?(?: the| my)? (?:project )?(?P<project>.+?)(?: project| folder| repo)? in (?:a |the )?(?:new )?{TERMINAL}",
    rf"(?:open|start|launch)(?: up)?(?: a| the)?(?: new)? {TERMINAL}",
], examples={"I want to run some commands in my blog project": "blog"})
def open_terminal(project: str = "", *, _session=None) -> str | Question:
    """Open a terminal window in one of the user's projects.

    Args:
        project: The project's name as the user said it. Leave empty if not stated
    """
    if _session and key(project) in {"it", "that", "that one", "this", "there"} and _session.subjects:
        inventory = projects.known()
        labels = inventory.labels if isinstance(inventory, projects.Catalog) else {p.path: p for p in inventory}
        options = [labels[path] for path in _session.subjects if path in labels]
        if len(options) != len(_session.subjects):
            return "A project in that selection changed. Please say its name."
        if len(options) == 1:
            return _open(options[0], _session)
        return Choice(projects.which(options), tuple(p.name for p in options),
                      lambda words: projects.refine(words, options, options),
                      lambda i: _open(options[i], _session),
                      Ask("Which project should I open?", lambda words: open_terminal(words, _session=_session),
                          slot="project"))
    return in_project(project, lambda p: _open(p, _session), session=_session)


def _open(chosen: Project, session) -> str:
    if session and not projects.available(chosen.path):
        return "That project is no longer available."
    if session and session.cancel and session.cancel.is_set():
        return "Interrupted."
    try:
        resources.registry.track(chosen, console.open_shell(chosen.path))
    except OSError:
        return "I couldn't open a terminal."
    if session:
        session.used(chosen)
        session.last_topic = "terminal"
    return f"Opening a terminal in {chosen.name}."


@tool(patterns=[
    r"(?:what|which|how many|show|list|check|are|is|do|did|have|has|tell me)\b.*\b(?:terminal|console|shell|powershell|command prompt)s?\b.*",
])
def terminal_status(detail: str = "", *, _session=None) -> str:
    """Check terminals opened this session, including agent consoles.

    Args:
        detail: live, total or last
    """
    if _session:
        _session.last_topic = "terminal"
        words = _session.current_words
        if re.search(r"\b(last|latest|most recent)\b", words) and "how many" not in words:
            detail = "last"
        elif re.search(r"\b(so far|in total|this session|have you opened|did you open|ever opened)\b", words):
            detail = "total"
    return resources.registry.status(detail)


@tool(patterns=[
    r"(?:close|shut|exit)(?: down)? (?P<project>all|every)(?: of)?(?: the| my| your)? terminals?(?: (?:that |which )?you(?:'ve| have)? (?:opened|started)(?: so far)?)?",
    r"(?:close|shut) (?P<project>everything) (?:you|you've|you have) (?:opened|started)",
    r"(?:close|shut) (?:the |that )?(?P<project>claude|agent|coding agent) (?:terminal|window|console)",
    rf"(?:close|shut|exit)(?: down)? (?:the |that )?{TERMINAL} (?:where |which |that |with |running |hosting )?"
    r"(?:the )?(?P<project>claude|agent|coding agent)(?: code)?(?: is)?(?: running)?(?: in| inside| in it)?",
    r"(?:close|shut) (?:the |that )?(?P<project>remaining|last) (?:one|window|terminal)(?: as well| too)?",
    rf"(?:close|exit|shut) (?:the )?(?P<project>other) {TERMINAL}",
    rf"(?:close|exit|shut)(?: down)?(?: the| my| that)? (?:(?:damn|bloody|fucking) )*{TERMINAL}",
    rf"(?:close|exit|shut)(?: down)?(?: the| my| that)? {TERMINAL} (?:in|and|for|at|on)(?: the| my)? "
    r"(?P<project>.+?)(?: project| folder| repo)?",
    rf"(?:close|exit|shut)(?: down)?(?: the| my)? (?P<project>.+?) {TERMINAL}",
], examples={"I'm finished with that terminal": ""})
def close_terminal(project: str = "", *, _session=None) -> str | Question:
    """Close a terminal that you opened earlier.

    Args:
        project: The project it is in, or "all". Leave empty if not stated
    """
    project = project.strip()
    if _session:
        _session.last_topic = "terminal"
    value = key(project)
    running = resources.registry.running()
    if value in {"all", "every", "everything"}:
        return _close(None, every=True)
    if value in {"claude", "agent", "coding agent"}:
        running = [t for t in running if t.agent]
        if not running:
            return "I don't have any agent terminals open."
        if len(running) > 1:
            options = [t.project for t in running]
            labels = projects.distinguish(options)
            return Choice(projects.which(labels), tuple(t.label for t in running),
                          lambda words: projects.refine(words, options, labels),
                          lambda i: _confirm([running[i]]),
                          Ask("Which terminal should I close?", lambda words: close_terminal(words, _session=_session),
                              slot="project"))
        return _confirm(running)
    if value in {"last", "remaining"}:
        if value == "remaining" and len(running) > 1:
            return "Several terminals are still open. Name a project or say close all terminals."
        return _close(None)
    if project and running:
        active = list({t.project.path: t.project for t in running}.values())
        scope = active if value.removeprefix("the ") in OTHER else None
        return in_project(project, _close, session=_session, active=scope)
    return _close(None)


def _close(chosen: Project | None, every: bool = False) -> str | Confirm:
    running = resources.registry.running()
    if not running:
        return "I don't have any terminals open. I can only close the ones I opened."
    if chosen:
        running = [t for t in running if t.project.path == chosen.path]
        if not running:
            return f"I don't have a terminal open in {chosen.name}."
    elif not every:
        running = running[-1:]
    return _confirm(running, every)


def _confirm(running, every=False):
    expected = [(t, t.snapshot()) for t in running]
    names = [t.label for t in running if t.agent or t.server]
    if len(running) == 1:
        name = names[0] if names else f"the terminal in {running[0].project.name}"
        question = f"Close {name}? Anything running in it will stop."
    else:
        extra = f", including {', '.join(names[:3])}" if names else ""
        question = f"Close {len(running)} terminals{extra}? Anything running in them will stop."

    def close() -> str:
        live = resources.registry.running()
        if any(t not in live or t.snapshot() != state for t, state in expected) or (every and live != running):
            return "The open terminals changed. Please ask again."
        failed = [t for t in running if not t.close()]
        remaining = resources.registry.running()
        if failed or any(t in remaining for t in running):
            return "I couldn't verify every closure. " + resources.registry.status()
        return "Closed."

    return Confirm(question, close, verb="close")
