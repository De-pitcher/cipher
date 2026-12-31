"""Coding agents, each running in its own visible window.

Cipher starts the agent's command-line program, hands it the dictated task as data, and
listens for its reports. The program's own permission prompts stay in its window: Cipher
says when one is waiting, and never answers it. What an agent writes is only ever queued
to be read aloud, so it can't trigger an action.

Each program has an adapter (see claude_code.py) with:

    name                      what to call it
    launch(url, interactive=...) -> command    fixed words only, never the task
    environment(token)        extra environment variables, and None for ones to remove
    receive(agent, report)    turns a report into calls to the agent, and returns the answer
"""
import json
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import console, jobs, resources
from ..config import CONFIG
from ..projects import Project
from .claude_code import ClaudeCode

ADAPTERS = {"claude": ClaudeCode}
SLOW_START = 45  # seconds; by then the program is probably asking something in its window
MAX_REPORT = 50_000_000  # bytes; reports can include whole files
MAX_SPOKEN = 300  # characters of an agent's own words

_agents: list["Agent"] = []
_server: ThreadingHTTPServer | None = None
_lock = threading.Lock()


class Agent:
    def __init__(self, project: Project, task: str, adapter):
        self.project, self.task, self.adapter = project, task, adapter
        self.token = secrets.token_urlsafe(32)
        self.state = "starting" if task else "idle"
        self.stopping = False
        self.doing = ""          # one of the adapter's fixed phrases, never the agent's words
        self.summary = ""        # the agent's words: only for announce()
        self.since = time.monotonic()
        self.process: subprocess.Popen | None = None
        self.job: jobs.Job | None = None

    @property
    def name(self) -> str:
        return f"{self.adapter.name} in {self.project.name}"

    def _change(self, state: str, doing: str = "") -> None:
        if state != self.state:
            # Working and waiting are one stretch of work, timed from its start.
            if not {state, self.state} <= {"working", "waiting"}:
                self.since = time.monotonic()
            self.state = state
        self.doing = doing

    def working(self, doing: str = "") -> None:
        self._change("working", doing)

    def waiting(self, what: str) -> None:
        self._change("waiting", what)
        jobs.announcements.put(f"{self.name} needs you to {what}.")

    def finished(self, message: str) -> None:
        self.summary = speakable(message)
        self._change("finished")
        jobs.announcements.put(f"{self.name} has finished. {self.summary}".strip())

    def failed(self, reason: str) -> None:
        self.summary = ""
        self._change("failed", reason)
        live = " Its terminal is still open." if self.process and self.process.poll() is None else ""
        jobs.announcements.put(f"{self.name} couldn't complete the request because {reason}.{live}")

    def _watch(self, cancelled: threading.Event) -> str | None:
        """Runs until the window closes."""
        warned = False
        while self.process.poll() is None:
            if cancelled.wait(0.5):
                return None
            if not warned and self.state == "starting" and time.monotonic() - self.since > SLOW_START:
                warned = True
                jobs.announcements.put(f"{self.name} hasn't started yet. It may be asking something in its window.")
        with _lock:
            if self in _agents:
                _agents.remove(self)
        if self.stopping or self.state in {"finished", "idle", "failed"}:
            return None
        return f"{self.name} was closed before it finished."


def adapter():
    """The agent program chosen in the config, or None if agents are turned off."""
    chosen = ADAPTERS.get(CONFIG["agents"]["program"])
    return chosen and chosen()


def start(project: Project, task: str, terminal=None) -> Agent:
    program = adapter()
    agent = Agent(project, task, program)
    env = console.environment()
    for key, value in program.environment(agent.token).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    with _lock:
        _agents.append(agent)  # before it starts, so its first report is recognized
    try:
        command = program.launch(_listen(), interactive=not task)
        if terminal:
            agent.process = terminal.process.start_agent(command, env, project.path)
            terminal.agent = agent
            terminal.revision += 1
        else:
            agent.process = console.start(command, project.path, env)
            resources.registry.track(project, agent.process, agent)
    except OSError:
        with _lock:
            _agents.remove(agent)
        raise
    agent.job = jobs.start("agent", agent.name, agent._watch)
    return agent


def stop(agent: Agent) -> bool:
    """Close its window. False if it wouldn't close."""
    agent.stopping = True
    try:
        if agent.process.poll() is None:
            console.end(agent.process)
    except OSError:
        pass
    if agent.process.poll() is None:
        agent.stopping = False
        return False
    if agent.job:
        agent.job.cancel()
    with _lock:
        if agent in _agents:
            _agents.remove(agent)
    return True


def running() -> list[Agent]:
    """Oldest first."""
    with _lock:
        return [a for a in _agents if a.process and a.process.poll() is None]


def speakable(text: str) -> str:
    """The first sentence or two of what an agent wrote, without markdown."""
    text = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:#+|[-*+>]|\d+\.)\s+", "", text, flags=re.M)
    text = " ".join(re.sub(r"[*`|]+|__", "", text).split())
    short = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text)[:2]:
        if len(short) + len(sentence) > MAX_SPOKEN:
            break
        short = f"{short} {sentence}".strip()
    return short or text[:MAX_SPOKEN].rsplit(" ", 1)[0]


def _listen() -> str:
    """The address agents report to. Only this computer can reach it, and each report needs
    the token of a running agent."""
    global _server
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(("127.0.0.1", 0), _Reports)
            threading.Thread(target=_server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{_server.server_port}/"


class _Reports(BaseHTTPRequestHandler):
    timeout = 10

    def do_POST(self) -> None:
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        with _lock:
            agent = next((a for a in _agents if secrets.compare_digest(a.token.encode(), token.encode())), None)
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = -1
        if agent is None or not 0 <= size <= MAX_REPORT:
            self.send_error(403)
            return
        try:
            answer = agent.adapter.receive(agent, json.loads(self.rfile.read(size)))
        except Exception as e:
            print(f"[agent error] {agent.name}: {e!r}")
            answer = {}
        body = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass
