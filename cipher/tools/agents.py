import re
import time

from .. import agents, jobs, projects, resources
from ..conversation import CURRENT, key
from ..numbers import say_duration
from ..projects import Project
from ..spelling import name_pattern
from . import Ask, Choice, Confirm, Question, ToolError, tool
from ._which import in_project
from .terminal import sole_project

PROGRAM = rf"(?:{name_pattern('claude')}|lord)(?: code)?"
NOUN = r"agent(?:s|['’]s)?"
AGENT = (rf"(?:an? |the |my |another )?(?:new )?(?:coding )?"
         rf"(?:{NOUN}(?: {PROGRAM})?|{PROGRAM}(?: {NOUN})?)")
LAUNCH = rf"(?:it )?(?:starts?|launch|run|open) {AGENT}"
IN = r"(?:in|and|on|for) (?:the |my )?"  # speech-to-text often hears "in" as "and"
# Don't split a spoken initialism at the first period and pass the rest as a task.
INITIALS = r"\b(?:[a-z]\.\s*)+[a-z]\b\.?"
PROJECT = rf"(?P<project>(?:(?>{INITIALS}|[^,.:;]))+?)(?: project| folder| repo)?"
# Said even if "is it done?" meant something else. Left to the LLM, it made up a "yes".
NONE_RUNNING = "No agents are running."
NO_TASK = r"(?:no (?:task|tasks|tax|assignment)(?: yet| for now)?|without (?:a |any )?(?:task|prompt|assignment)|only|for now)"
SHELL = r"(?:(?:the |that |my )?(?:current |same |last |newest |existing )?(?:terminal|shell|console)(?: (?:that |which )?(?:you|i|we) (?:just )?opened)?)"
INIT = rf"(?:just )?(?:initiali[sz]e|bring up|open|launch|start|run) (?:{AGENT}|it)"
CORRECTION = re.compile(r"^(?:(?:no|nope|sorry|actually|nothing|i (?:said|meant)|you should|please|just) )+", re.I)


def interactive_reply(words: str, chosen: str) -> str | None:
    """Recognise a launch correction before accepting the next turn as task text."""
    words = re.sub(r"\b(?:um|uh)\s+", "", words.lower()).strip()
    if re.fullmatch(rf"(?:nothing|{NO_TASK})(?: please)?", words):
        return chosen
    # A short false start before an explicit no-task clause can be a split
    # pronunciation of "nothing". Never change the body of a coding task.
    if repeated := re.fullmatch(rf"([a-z]+(?: [a-z]+)?) (?:{NO_TASK})", words):
        from ..recovery import similarity
        if similarity(repeated[1].replace(" ", ""), "nothing") >= .8:
            return chosen
    rest = CORRECTION.sub("", words)
    match = re.fullmatch(rf"{INIT}(?: (?:in|on|for) (.+?))?(?: {NO_TASK})?", rest)
    if not match:
        return None
    target = match[1] or chosen
    if target in {"it", "its", "there"}:
        return chosen
    # Speech can merge a determiner into the name after a false start. Only
    # reuse the previously spoken target, and always read it back again.
    short = re.sub(r"^(?:the |my )| project$", "", target)
    if chosen and len(projects._sound(chosen)) >= 5 and short.split():
        name, heard = projects._sound(chosen), projects._sound(short.split()[-1])
        if heard in {"de" + name, "the" + name}:
            if not any(projects._sound(p.name) == heard for p in projects.known()):
                return chosen
    return target


@tool(patterns=[
    rf"{INIT} (?:in|on) (?P<project>{SHELL})(?: {NO_TASK})?",
    rf"{INIT}(?: (?:in|on) (?P<project>.+?))? {NO_TASK}",
    rf"(?:just )?(?:initiali[sz]e|bring up) {AGENT}(?: (?:in|on|for) (?P<project>.+?))?",
    rf"(?:just )?(?:open|launch|start) (?:an? )?interactive {AGENT}(?: (?:in|on|for) (?P<project>.+?))?",
])
def initialize_agent(project: str = "", *, _session=None) -> str | Question:
    """Open a coding assistant interactively with no assignment. Confirm before starting.

    Args:
        project: A project name, it, or the current terminal
    """
    program = agents.adapter()
    if not program:
        return "Coding agents are turned off. Set the program under agents in config.local.toml."
    target = re.sub(r"\b(?:uh|um)\s+", "", project, flags=re.I).strip()
    shell_request = re.fullmatch(SHELL, target, re.I)
    named = re.fullmatch(r"(?:the )?(.+?) project (?:that )?(?:i|you|we) (?:just )?opened in (?:the )?terminal", target, re.I)
    if named:
        target = named[1]
    if shell_request or named or target.lower() in {"it", "its", "there", "this", "current"}:
        shells = resources.registry.shells()
        if named:
            shells = [t for t in shells if projects._sound(t.project.name) == projects._sound(target)]
        elif not shell_request and _session and _session.focus:
            shells = [t for t in shells if t.project.path == _session.focus.path]
        if shells:
            entry = shells[-1]
            return _confirm(entry.project, "", _session, entry)
        if shell_request:
            return Ask("I don't have a free terminal. Which project should I open in a new one?",
                       lambda name: initialize_agent(name, _session=_session), slot="project")
        if not named:
            target = "it" if _session and _session.focus else ""
    target = re.sub(r"^(?:the |my )| (?:folder|project|repo)$", "", target, flags=re.I)
    return in_project(target, lambda p: prepare_interactive(p, _session),
                      prompt=f"Which project should I open {program.name} in?", allow_guess=True, session=_session)


def prepare_interactive(project: Project, session) -> Confirm:
    shells = [t for t in resources.registry.shells() if t.project.path == project.path]
    return _confirm(project, "", session, shells[-1] if shells else None)


@tool(verbatim=True, dictated=("task",), patterns=[
    rf"{LAUNCH} {IN}{PROJECT}"
    r"(?:,? (?:and )?(?:have it|tell it to|ask it to|get it to|to)|[,.:]) (?P<task>.+)",
    rf"(?:have|get|ask|tell) {AGENT} {IN}{PROJECT} to (?P<task>.+)",
    rf"(?:have|get|ask|tell) {AGENT} (?:to )?(?P<task>.+) in (?:the |my )?{PROJECT}[.!?]*",
    rf"{LAUNCH} {IN}{PROJECT}[.!?]*",
    rf"{LAUNCH}[.!?]*",
    # A stray word after an explicit agent name isn't enough to identify a project.
    rf"(?:start|launch) {NOUN} {PROGRAM} [\w'’]+[.!?]*",
], examples={"the imports in my blog are a mess, put an agent on it": "blog"})
def start_agent(project: str = "", task: str = "", *, _session=None) -> str | Question:
    """Start a coding agent on a task in one of the user's projects.

    Args:
        project: The project's name as the user said it
        task: What the agent should do, in the user's words. Leave empty if not stated
    """
    program = agents.adapter()
    if program is None:
        return "Coding agents are turned off. Set the program under agents in config.local.toml."
    if key(project) in CURRENT and not (_session and _session.focus):
        current = sole_project()
        if current is not None:
            return _request_task(current, task, program.name, _session)
        project = ""
    return in_project(project, lambda p: _request_task(p, task, program.name, _session),
                      prompt=f"Which project should I start {program.name} in?", allow_guess=True, session=_session)


def _request_task(chosen: Project, task: str, program: str, session) -> Question:
    if not task.strip():
        return Ask(f"What should {program} do in {chosen.name}?",
                   lambda words: _confirm(chosen, words, session), slot="task", project=chosen.name, target=chosen)
    return _confirm(chosen, task, session)


def _confirm(project: Project, task: str, session, terminal=None) -> Confirm:
    task = task.strip()
    state = terminal.snapshot() if terminal else None

    def start() -> str:
        if session and not projects.available(project.path):
            return "That project is no longer available."
        if terminal and (terminal not in resources.registry.shells() or terminal.snapshot() != state):
            return "That terminal is no longer available. Please ask again."
        if session and session.cancel and session.cancel.is_set():
            return "Interrupted."
        try:
            if terminal and hasattr(terminal.process, "start_agent"):
                agent = agents.start(project, task, terminal=terminal)
            else:
                agent = agents.start(project, task)
        except FileNotFoundError:
            raise ToolError("I couldn't find the agent program. Is it installed?")
        except OSError:
            if terminal:
                raise ToolError("I couldn't verify the launch. Check that the terminal is idle and still in the project.")
            raise ToolError("I couldn't start the agent. Check the terminal and try again.")
        if session:
            session.used(project, confirmed=True)
            session.last_topic = "terminal"
            host = next((t for t in resources.registry.running() if t.agent is agent), None)
            if host:
                session.foreground_job(host)
        if not task:
            return f"Starting {agent.name} without a task."
        return f"Starting {agent.name}. Keep an eye on its window for questions."

    if not task:
        location = "in a new terminal"
        if terminal:
            location = ("in the existing terminal" if hasattr(terminal.process, "start_agent")
                        else "in a new terminal because I can't reuse that shell")
        return Confirm(f"Open Claude for {project.name} {location}, without a task?", start,
                       verb="start", qualifier=NO_TASK, project=project.name, target=project)
    end = "" if task[-1:] in ".!?" else "."
    return Confirm(f"The task for {project.name} is: {task}{end} Shall I start?", start,
                   verb="start", project=project.name, target=project)


def _running(chosen: Project | None) -> list[agents.Agent]:
    return [a for a in agents.running() if chosen is None or a.project.path == chosen.path]


def _none(chosen: Project | None) -> str:
    return f"No agent is running in {chosen.name}." if chosen else NONE_RUNNING


@tool(patterns=[
    r"(?:check|check on|how is|what is) (?:the )?(?P<project>other) agent(?: doing)?",
    r"what(?:'s| is|s) (?:it|he|she|claude|the agent|my agent)(?: up to| doing)(?: now| right now)?",
    r"what is it to (?:you|mean)",  # "what is it doing", as heard
    r"how(?:'s| is) (?:it|claude|the agent|my agent)(?: doing| getting on| going)",
    r"(?:what|how)(?:'s| is) (?:the|my) agent (?:in|and) (?P<project>.+?)(?: doing| getting on| going)?",
    r"(?:is|has) (?:it|claude|the agent|my agent) (?:done|finished|still working)(?: yet)?",
    r"(?:check|check on) (?:the|my) agents?",
], examples={"how far along is Claude": ""})
def check_agent(project: str = "", *, _session=None) -> str | Question:
    """Say what the coding agents are doing, or what they did.

    Args:
        project: The project it is working in. Leave empty if not stated
    """
    def check(chosen: Project | None) -> str:
        active = _running(chosen)
        if _session and len(active) == 1:
            host = next((t for t in resources.registry.running() if t.agent is active[0]), None)
            if host:
                _session.foreground_job(host)
        return " ".join(_status(agent) for agent in active) or _none(chosen)

    return _in_running(project, check, _session) if project.strip() and agents.running() else check(None)


def _in_running(project, use, session):
    active = list({a.project.path: a.project for a in agents.running()}.values())
    return in_project(project, use, session=session, active=active)


def _status(agent: agents.Agent) -> str:
    # Only fixed words here, because replies go into the LLM's history. The agent's own words
    # go out as an announcement, which the LLM never sees.
    ago = say_duration(max(1, time.monotonic() - agent.since))
    if agent.state == "idle":
        return f"{agent.name} is open with no task assigned."
    if agent.state == "failed":
        return f"{agent.name} couldn't complete the request because {agent.doing}. Its terminal is still open."
    if agent.state == "finished":
        if agent.summary:
            jobs.announcements.put(f"It said: {agent.summary}")
        return f"{agent.name} finished {ago} ago."
    if agent.state == "waiting":
        return f"{agent.name} is waiting for you to {agent.doing}, in its window."
    if agent.state == "starting":
        return f"{agent.name} is still starting."
    return f"{agent.name} is {agent.doing or 'thinking'}. It has been working for {ago}."


KEEP_SHELL = (r"(?:(?:without|but (?:do not|don't)) (?:clos(?:e|ing)|shut(?:ting)?(?: down)?|exiting) "
              r"(?:the |this |that |my )?(?:terminal|shell|window|console)|"
              r"(?:(?:and|but) )?(?:keep|leave) (?:the |this |that |my )?(?:terminal|shell|window|console) open)")
STOP_IN_SHELL = (rf"(?:stop|quit|exit|end|close|shut down) (?:{AGENT}|it) "
                 rf"(?:(?:from|in) {SHELL}(?: {KEEP_SHELL})?|{KEEP_SHELL})")


@tool(patterns=[rf"(?P<request>{STOP_IN_SHELL})"], dictated=("request",))
def stop_in_shell(request: str, *, _session=None) -> str | Question:
    """Stop an agent only when a separate parent shell can survive."""
    if _session:
        _session.last_topic = "terminal"
    return _stop(None, keep_shell=True)


@tool(patterns=[
    r"(?:stop|cancel|end|close) (?:the )?(?P<project>other) agent",
    rf"(?:exit|quit|shut down) {AGENT}",
    r"(?:stop|cancel|kill|end|close|call off) (?:it|claude|the agent|my agent|that agent)",
    r"(?:stop|stops|stopped)(?: the)? agents?",
    r"(?:stop|cancel|kill|end|close|call off) (?:the |my )?agent (?:in|and|on) (?:the |my )?(?P<project>.+?)(?: project)?",
    r"(?:stop|cancel|kill|end|close|call off) (?P<project>all)(?: of)?(?: the| my)? agents",
], examples={"tell Claude to give up on that": ""})
def stop_agent(project: str = "", *, _session=None) -> str | Question:
    """Stop a coding agent.

    Args:
        project: The project it is working in, or "all". Leave empty if not stated
    """
    every = project.strip().lower() == "all"
    if project.strip() and not every and agents.running():
        return _in_running(project, _stop, _session)
    return _stop(None, every)


def _stop(project: Project | None, every: bool = False, *, keep_shell=False) -> str | Question:
    chosen = _running(project)
    if not chosen:
        return _none(project)
    if len(chosen) > 1 and not every:
        options = projects.distinguish([a.project for a in chosen])
        return Choice(projects.which(options), tuple(p.name for p in options),
                      lambda words: projects.refine(words, [a.project for a in chosen], options),
                      lambda i: _confirm_stop([chosen[i]], keep_shell=keep_shell),
                      Ask("Which agent should I stop?", lambda words: _in_running(
                          words, lambda p: _stop(p, keep_shell=keep_shell), None), slot="project"))
    return _confirm_stop(chosen, keep_shell=keep_shell)


def _confirm_stop(chosen: list[agents.Agent], *, keep_shell=False) -> str | Confirm:
    processes = tuple(a.process for a in chosen)
    host = None
    if keep_shell:
        agent, = chosen
        host = next((t for t in resources.registry.running()
                     if t.agent is agent and t.process is not agent.process), None)
        if not host:
            return "I can't verify a separate shell would stay open. I didn't stop anything."
        snapshot = host.snapshot()

    def stop() -> str:
        current = agents.running()
        if any(a not in current or a.process is not p for a, p in zip(chosen, processes)):
            return "The running agents changed. Please ask again."
        if host and (host not in resources.registry.running() or host.snapshot() != snapshot or host.agent is not chosen[0]
                     or host.process is chosen[0].process):
            return "The terminal changed. I didn't stop anything."
        stopped = [agents.stop(agent) for agent in chosen]
        if not all(stopped):
            return "I couldn't verify that the agent stopped."
        if host:
            if host in resources.registry.shells():
                return f"Stopped {chosen[0].name}. PowerShell is still open."
            return "The agent stopped. I couldn't verify that PowerShell stayed open."
        return "Stopped."

    who = chosen[0].name if len(chosen) == 1 else f"all {len(chosen)} agents"
    if host:
        return Confirm(f"Stop {who} and keep PowerShell open?", stop, verb="stop")
    return Confirm(f"Stop {who}? Changes already made will stay.", stop, verb="stop")
