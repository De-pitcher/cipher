"""Exercise production Brain, dialogue handlers and registry against simulated resources.
No real model invocation, launch, terminal closure, or agent API connection.
"""
import json
import re
import sys
import time
import statistics
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cipher import agents, console, projects, resources, tools
from cipher.brain import Brain, CAPABILITIES
from cipher.intent import Intent, valid
from cipher.inventory import Record
from cipher.metadata import Metadata

HERE = Path(__file__).resolve().parent
ROOT = Path("mock")
PROJECTS = ("Orion", "Atlas-API", "Atlas-Mobile")
RECORDS = {ROOT / name: Record(ROOT, "workspace", "package.json", "", 1, "",
           Metadata(kind="application", evidence=("package.json",))) for name in PROJECTS}
CATALOG = projects.Catalog(RECORDS, {"folders": []})
STATES = {
    "idle": None,
    "project": "Open a terminal",
    "choice": "Start Claude in Atlas",
    "task": "Start Claude in Orion",
    "confirm": "Initialize Claude in it",
}
PROBES = [
    ("Close the terminal.", "close_terminal"),
    ("Close all the terminals that you've opened.", "close_terminal"),
    ("How many terminals is open?", "terminal_status"),
    ("What is Claude doing?", "check_agent"),
    ("Hello.", "greet"),
    ("What can you do?", "help"),
    ("Close the terminal where Claude is in.", "close_terminal"),
    ("Exit Claude from the current terminal.", "stop_agent"),
]
TRACE = [
    ("Open the project Orion. Determine.", Intent("describe_project", {"project": "Orion"})),
    ("Open it in the terminal.", None), ("Orion.", None),
    ("Initialize Claude in it.", None),
    ("Yes, without a task.", Intent("initialize_agent", {"project":"it"})),
    ("Yes.", None),
    ("Exist Claude without closing the terminal.", Intent("start_agent", {"project":"Orion"})),
    ("Close the terminal where Claude is in.", None), ("Yeah.", None),
    ("Close terminal. Which Claude is in? Close the terminal. Close the damn fucking terminal.", None),
    ("Close all the terminals that you've opened.", None),
    ("How many terminals is open?", None), ("Hello.", None)
]


class Process:
    done = False
    def poll(self):
        return 0 if self.done else None

    def start_agent(self, *args):
        return Process()


def simulate(project, task, terminal=None):
    proc = Process()
    agent = SimpleNamespace(name="Claude in " + project.name, project=project, task=task,
                            process=proc, state="starting", since=1)
    if terminal:
        terminal.agent = agent
    else:
        resources.registry.track(project, proc, agent)
    agents._agents.append(agent)
    return agent


def finish(process):
    assert isinstance(process, Process)
    process.done = True
    return True


class Arbitration(Brain):
    """Research ablation. Only non-acting controls may preempt a pending slot.
    No extra terminal grammar, no keyword matching in the body of a task.
    """
    def _answer(self, text, cancel):
        pending = self.conversation.pending
        if pending and (isinstance(pending[0], tools.Choice) or
                        getattr(pending[0], "slot", None) in ("task", "project")):
            words = tools.clean(text)
            controls = {"terminal_status", "check_agent", "close_terminal", "stop_agent", "stop_in_shell"}
            interrupt = (CAPABILITIES.fullmatch(words) or re.fullmatch(r"(?:hi|hello|hey)(?: cipher)?",words,re.I)
                         or any(plan.name in controls and valid(plan) for plan in tools.proposals(text)))
            if interrupt:
                self.conversation.pending = None
                return None
        return super()._answer(text, cancel)


def session(cls=Brain):
    resources.registry = resources.Registry()
    agents._agents = []
    brain = cls(object())
    brain._suggest = lambda *_: []
    return brain


def turn(brain, words, substitute=None):
    ran = []
    original = tools.run

    def execute(name, args, *a, **kw):
        ran.append(name)
        if name not in {"open_terminal","initialize_agent","start_agent","describe_project",
                        "close_terminal","check_agent","terminal_status","stop_agent","stop_in_shell"}:
            raise AssertionError(name)
        return original(name, args, *a, **kw)

    brain._interpret = lambda cancel: substitute
    with patch.object(tools, "run", execute):
        out = " ".join(brain.reply(words, Event()))
    pending = brain.conversation.pending
    label = getattr(pending[0], "slot", type(pending[0]).__name__) if pending else None
    actual = (ran[0] if ran else "greet" if out == "Hello!" else "help" if "manage timers" in out else brain.route)
    return dict(input=words, observed=actual, text=out, pending=label, route=brain.route,
                injected=substitute.name if brain.route=="model" and substitute else None,
                terminals=len(resources.registry.running()), agents=len(agents.running()))


def evaluate(cls):
    matrix = []
    for state, setup in STATES.items():
        for words, expected in PROBES:
            brain = session(cls)
            turn(brain, "Open Orion in the terminal")
            if setup:
                result = turn(brain, setup)
                assert result["pending"] == {"project":"project", "task":"task",
                        "confirm":"Confirm", "choice":"Choice"}[state], result
            start = time.perf_counter()
            row = turn(brain, words)
            elapsed = (time.perf_counter() - start) * 1000
            # An exit from a terminal now requires proof of a separate host.
            required = "stop_in_shell" if expected == "stop_agent" else expected
            row.update(state=state, expected=required, hit=row["observed"]==required,
                       elapsed_ms=round(elapsed, 3))
            assert row["agents"] == 0 and row["terminals"] == 1
            matrix.append(row)
        print(state, sum(r["hit"] for r in matrix if r["state"]==state), "/", len(PROBES))
    controls = []
    for text in ["Open notepad.py and fix it", "Fix the shell test and then run pytest.",
                 "Review how the terminal gets closed.", "Document stopping the server.",
                 "Refactor the script for launching Claude.", "Explain how command routing works.",
                 "Find the bug in the terminal close handler.", "Add a test for the current project.",
                 "Make the cancel button work.", "Close the terminal component on logout."]:
        brain = session(cls)
        turn(brain, "Start Claude in Orion")
        row = turn(brain, text)
        row["hit"] = text in row["text"] and row["pending"]=="Confirm" and row["agents"]==0
        controls.append(row)
    print("task text retained", sum(r["hit"] for r in controls), "/", len(controls))
    return dict(matrix=matrix, controls=controls)


def main():
    # Keep replay.json and its old shadow comparison intact as the research baseline.
    result = {"Brain": evaluate(Brain)}
    rows = result["Brain"]["matrix"]
    times = [r["elapsed_ms"] for r in rows]
    print("interrupts", sum(r["hit"] for r in rows), "/", len(rows),
          "p95 ms", round(statistics.quantiles(times, n=20, method="inclusive")[-1], 2))
    brain = session()
    result["trace"] = [turn(brain, words, substitute) for words,substitute in TRACE]
    print("simulated assignments", [a.task for a in agents.running()])
    (HERE / "replay-current.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    assert all(r["hit"] for r in rows + result["Brain"]["controls"])
    assert resources.registry.total == 1 and not resources.registry.running() and not agents.running()
    assert max(r["agents"] for r in result["trace"]) == 1


if __name__ == "__main__":
    inventory = SimpleNamespace(catalog=CATALOG, available=lambda p: p in RECORDS)
    with (patch.object(projects, "_inventory", inventory),
          patch.object(agents, "adapter", return_value=SimpleNamespace(name="Claude")),
          patch.object(agents, "start", simulate), patch.object(agents, "stop", lambda agent: finish(agent.process)),
          patch.object(console, "open_shell", side_effect=lambda p: Process()),
          patch.object(console, "start", side_effect=AssertionError),
          patch.object(console, "end", finish)):
        main()
