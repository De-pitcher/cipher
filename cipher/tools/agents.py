import time

from .. import agents, jobs
from ..numbers import say_duration
from ..projects import Project, closest
from . import Ask, Confirm, Question, ToolError, tool
from ._which import one_project

AGENT = r"(?:an? |the |my |another )?(?:new )?(?:coding )?(?:agent|(?:claude|cloud|clawed|lord)(?: code)?)"  # as heard
IN = r"(?:in|and|on|for) (?:the |my )?"  # speech-to-text often hears "in" as "and"
PROJECT = r"(?P<project>[^,.:;]+?)(?: project| folder| repo)?"
# Said even if "is it done?" meant something else. Left to the LLM, it made up a "yes".
NONE_RUNNING = "No agents are running."


@tool(verbatim=True, patterns=[
    rf"(?:it )?(?:starts?|launch|run|open) {AGENT} {IN}{PROJECT}"
    r"(?:,? (?:and )?(?:have it|tell it to|ask it to|get it to|to)|[,.:]) (?P<task>.+)",
    rf"(?:have|get|ask|tell) {AGENT} {IN}{PROJECT} to (?P<task>.+)",
    rf"(?:have|get|ask|tell) {AGENT} (?:to )?(?P<task>.+) in (?:the |my )?{PROJECT}[.!?]*",
    rf"(?:it )?(?:starts?|launch|run|open) {AGENT} {IN}{PROJECT}[.!?]*",
], examples={"the imports in my blog are a mess, put an agent on it": "blog | tidy up the imports"})
def start_agent(project: str, task: str = "") -> str | Question:
    """Start a coding agent on a task in one of the user's projects.

    Args:
        project: The project's name as the user said it
        task: What the agent should do, in the user's words. Leave empty if not stated
    """
    program = agents.adapter()
    if program is None:
        return "Coding agents are turned off. Set the program under agents in config.local.toml."
    heard = ""
    try:
        chosen = one_project(project)
    except ToolError:
        chosen = closest(project)  # safe to guess: the user hears it and has to say yes
        if chosen is None:
            raise
        heard = f"I heard {project.strip()}, and guessed {chosen.name}. "
    if isinstance(chosen, str):
        return chosen
    if not task.strip():
        return Ask(f"{heard}What should {program.name} do in {chosen.name}?", lambda words: _confirm(chosen, words))
    return _confirm(chosen, task, heard)


def _confirm(project: Project, task: str, heard: str = "") -> Confirm:
    task = task.strip()

    def start() -> str:
        try:
            agent = agents.start(project, task)
        except FileNotFoundError:
            raise ToolError("I couldn't find the agent program. Is it installed?")
        return f"Starting {agent.name}. Keep an eye on its window for questions."

    end = "" if task[-1:] in ".!?" else "."
    return Confirm(f"{heard}The task for {project.name} is: {task}{end} Shall I start?", start)


def _chosen(project: str) -> list[agents.Agent] | str:
    """The running agents meant, or what to say instead."""
    running = agents.running()
    if running and project.strip():
        chosen = one_project(project)
        if isinstance(chosen, str):
            return chosen
        running = [a for a in running if a.project.path == chosen.path]
        return running or f"No agent is running in {chosen.name}."
    return running or NONE_RUNNING


@tool(patterns=[
    r"what(?:'s| is|s) (?:it|he|she|claude|the agent|my agent)(?: up to| doing)(?: now| right now)?",
    r"what is it to (?:you|mean)",  # "what is it doing", as heard
    r"how(?:'s| is) (?:it|claude|the agent|my agent)(?: doing| getting on| going)",
    r"(?:what|how)(?:'s| is) (?:the|my) agent (?:in|and) (?P<project>.+?)(?: doing| getting on| going)?",
    r"(?:is|has) (?:it|claude|the agent|my agent) (?:done|finished|still working)(?: yet)?",
    r"(?:check|check on) (?:the|my) agents?",
], examples={"how far along is Claude": ""})
def check_agent(project: str = "") -> str:
    """Say what the coding agents are doing, or what they did.

    Args:
        project: The project it is working in. Leave empty if not stated
    """
    chosen = _chosen(project)
    if isinstance(chosen, str):
        return chosen
    return " ".join(_status(agent) for agent in chosen)


def _status(agent: agents.Agent) -> str:
    # Only fixed words here, because replies go into the LLM's history. The agent's own words
    # go out as an announcement, which the LLM never sees.
    ago = say_duration(max(1, time.monotonic() - agent.since))
    if agent.state == "finished":
        if agent.summary:
            jobs.announcements.put(f"It said: {agent.summary}")
        return f"{agent.name} finished {ago} ago."
    if agent.state == "waiting":
        return f"{agent.name} is waiting for you to {agent.doing}, in its window."
    if agent.state == "starting":
        return f"{agent.name} is still starting."
    return f"{agent.name} is {agent.doing or 'thinking'}. It has been working for {ago}."


@tool(patterns=[
    r"(?:stop|cancel|kill|end|close|call off) (?:it|claude|the agent|my agent|that agent)",
    r"(?:stop|stops|stopped)(?: the)? agents?",
    r"(?:stop|cancel|kill|end|close|call off) (?:the |my )?agent (?:in|and|on) (?:the |my )?(?P<project>.+?)(?: project)?",
    r"(?:stop|cancel|kill|end|close|call off) (?P<project>all)(?: of)?(?: the| my)? agents",
], examples={"tell Claude to give up on that": ""})
def stop_agent(project: str = "") -> str | Confirm:
    """Stop a coding agent.

    Args:
        project: The project it is working in, or "all". Leave empty if not stated
    """
    every = project.strip().lower() == "all"
    chosen = _chosen("" if every else project)
    if isinstance(chosen, str):
        return chosen
    if len(chosen) > 1 and not every:
        return f"Which one? There is {' and '.join(a.name for a in chosen)}."

    def stop() -> str:
        stopped = [agents.stop(agent) for agent in chosen]
        return "Stopped." if all(stopped) else "I couldn't stop it. Please close its window."

    who = chosen[0].name if len(chosen) == 1 else f"all {len(chosen)} agents"
    return Confirm(f"Stop {who}? Changes already made will stay.", stop)
