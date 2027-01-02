import time
from threading import Event

from .. import jobs
from ..numbers import parse_duration, say_duration
from . import Confirm, ToolError, tool

MAX_SECONDS = 24 * 3600
NONE_RUNNING = "You don't have any timers running."


def _wait(due: float, message: str, cancelled: Event) -> str | None:
    # Short waits against the clock, because one long wait would pause while the laptop sleeps.
    while (left := due - time.monotonic()) > 0:
        if cancelled.wait(min(left, 5)):
            return None
    return message


def _names(timers: list[jobs.Job]) -> str:
    return ", and a ".join(t.name for t in timers)


@tool(patterns=[
    r"(?:set|start|create|make)(?: me)?(?: a| another)?(?: new)? timer (?:for|of) (?:the )?(?P<duration>.+)",
    r"(?:set|start|create|make)(?: me)?(?: another| a(?! minute| second| half| hundred))? (?P<duration>.+) timer",
    r"timer for (?P<duration>.+)",
    r"(?:remind|wake) me(?: up)? in (?P<duration>.+)",
    r"count ?down(?: from)? (?P<duration>.+)",
], examples={"tell me when fifteen minutes are up": "15 minutes"})
def set_timer(duration: str) -> str:
    """Start a countdown timer that speaks when it finishes.

    Args:
        duration: How long, with units, for example "10 minutes" or "1 hour 30 minutes"
    """
    seconds = parse_duration(str(duration))
    if seconds is None:
        raise ToolError("I didn't catch how long the timer should be.")
    if not 1 <= seconds <= MAX_SECONDS:
        return "A timer can be anything from one second to 24 hours."
    name = f"timer for {say_duration(seconds)}"
    due = time.monotonic() + seconds
    jobs.start("timer", name, lambda cancelled: _wait(due, f"Your {name} is done.", cancelled), due)
    return f"Okay, {name} started."


@tool(patterns=[
    r"(?:check|what(?:'s| is) on|how(?:'s| is)) (?:the|my) timers?",
    r"how (?:much time|much longer|long)(?: is| do i have)?(?: left)?(?: is)?(?: left)?(?: on| for) (?:the|my) timers?",
    r"(?:what|which|how many) timers (?:do i have|are running|are there)(?: running)?",
], examples={"when will the rice timer ring": ""})
def check_timers() -> str:
    """Say which timers are running and how much time is left on each."""
    timers = jobs.running("timer")
    if not timers:
        return NONE_RUNNING
    return " ".join(
        f"{say_duration(max(1, t.due - time.monotonic()))} left on your {t.name}." for t in timers)


@tool(patterns=[
    r"(?:cancel|stop|delete|clear|remove|turn off) (?P<which>all)(?: of)?(?: the| my)? timers",
    r"(?:cancel|stop|delete|clear|remove|turn off)(?: the| my)? (?P<which>.+) timer",
    r"(?:cancel|stop|delete|clear|remove|turn off)(?: the| my)? timer for (?P<which>.+)",
    r"(?:cancel|stop|delete|clear|remove|turn off)(?: the| my)? timers?",
], examples={"never mind that timer": "", "scrap the five minute one": "5 minutes"})
def cancel_timer(which: str = "") -> str | Confirm:
    """Cancel a running timer.

    Args:
        which: The timer's length, for example "10 minutes", or "all". Leave empty if not stated
    """
    timers = jobs.running("timer")
    if not timers:
        return NONE_RUNNING
    if str(which).strip().lower() != "all":
        seconds = parse_duration(str(which))
        if seconds is not None:
            wanted = f"timer for {say_duration(seconds)}"
            timers = [t for t in timers if t.name == wanted][:1]
            if not timers:
                return f"You don't have a {wanted}."
        elif len(timers) > 1:
            return f"Which one? You have a {_names(timers)}."

    question = (f"Cancel your {timers[0].name}?" if len(timers) == 1
                else f"Cancel all {len(timers)} timers?")

    def cancel() -> str:
        if not sum([t.cancel() for t in timers]):
            return "Too late, it already finished."
        return "Timer cancelled." if len(timers) == 1 else "Timers cancelled."

    return Confirm(question, cancel, verb="cancel")
