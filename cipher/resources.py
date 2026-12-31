"""Cipher-owned terminal sessions. Keep process lifetimes separate from agent turns."""
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import console
from .projects import Project

if TYPE_CHECKING:
    from .agents import Agent


@dataclass(eq=False)
class Terminal:
    project: Project
    process: object
    agent: "Agent | None" = None
    server: object | None = None
    revision: int = 0

    def snapshot(self):
        return (self.revision, self.process, self.agent, self.server)

    @property
    def live(self):
        return self.process.poll() is None

    @property
    def label(self):
        if self.agent and self.agent.process.poll() is None:
            return self.agent.name
        if self.server:
            return f"server in {self.project.name}"
        return f"PowerShell in {self.project.name}"

    def close(self) -> bool:
        from . import agents
        if not self.live:
            return True
        if self.agent and self.agent.process is self.process:
            return agents.stop(self.agent)
        if self.agent and self.agent.process.poll() is None and not agents.stop(self.agent):
            return False
        if self.server and not self.server.stop():
            return False
        return console.end(self.process) and not self.live


class Registry:
    """One owner per console. Only the assistant turn thread mutates this registry."""
    def __init__(self):
        self._live = []
        self.total = 0
        self.last = ""

    def track(self, project, process, agent=None):
        entry = Terminal(project, process, agent)
        self._live.append(entry)
        self.total += 1
        self.last = entry.label
        return entry

    def running(self) -> list[Terminal]:
        # A surviving agent is still ours if its host shell exits independently.
        for entry in self._live:
            if entry.agent and entry.agent.process.poll() is not None:
                entry.agent = None
                entry.revision += 1
            elif entry.agent and not entry.live:
                entry.process = entry.agent.process
                entry.revision += 1
            if entry.server and not entry.server.live:
                entry.server = None
                entry.revision += 1
            elif entry.server and not entry.live:
                # Keep a surviving child stoppable without advertising an idle shell.
                entry.process = entry.server.process
                entry.revision += 1
        self._live = [entry for entry in self._live if entry.live]
        return list(self._live)

    def shells(self):
        return [entry for entry in self.running() if not entry.agent and not entry.server]

    def status(self, detail="live"):
        live = self.running()
        if detail == "last":
            if not self.last:
                return "I haven't opened any terminals this session."
            return f"The last terminal I opened was {self.last}."
        count = len(live)
        prefix = ""
        if detail == "total":
            noun = "terminal" if self.total == 1 else "terminals"
            prefix = f"I opened {self.total} {noun} this session. "
        if not live:
            return prefix + "None of the terminals I opened this session are still running."
        names = ", ".join(t.label for t in live[:5])
        more = f" and {count - 5} more" if count > 5 else ""
        noun = "terminal is" if count == 1 else "terminals are"
        return f"{prefix}{count} {noun} still open. {names}{more}."


registry = Registry()
