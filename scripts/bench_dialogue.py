"""Exercise multi-turn launch and correction flows against a generated project inventory.

    uv run python scripts/bench_dialogue.py --seed 391 --families 50

The model and the agent process are replaced. bench_llm.py tests actual model selection.
"""
import argparse
import random
import statistics
import sys
import time
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cipher import agents, projects, tools
from cipher.brain import Brain
from cipher.projects import Project


class Offline:
    def chat(self, **kwargs):
        raise AssertionError("Unexpected model call")


def inventory(rng, count):
    """New pronounceable names on every seed. Each has two collisions and two siblings."""
    names = set()
    while len(names) < count:
        names.add("".join(rng.choice("bcdfghklmnprstv") + rng.choice("aeiou") for _ in range(4)).title())
    items = []
    for name in sorted(names):
        for suffix in ("-POS", "_pos", "-POS-backend", "-POS-mobile"):
            folder = name + suffix
            items.append(Project(projects._spoken(folder), Path("synthetic") / folder))
    rng.shuffle(items)
    return sorted(names), items


def evaluate(seed, count):
    names, items = inventory(random.Random(seed), count)
    times, errors = [], []
    task = "Review app.py, then run the tests. Don't edit it."
    brain = Brain(Offline())

    def say(text):
        start = time.perf_counter()
        reply = " ".join(brain.reply(text, Event()))
        times.append(time.perf_counter() - start)
        brain.trim()
        return reply

    execute = tools.run
    def guarded(name, *args, **kwargs):
        if name != "start_agent":
            raise AssertionError(f"Unexpected operation {name}")
        return execute(name, *args, **kwargs)

    with (patch.object(projects, "known", return_value=items),
          patch.object(agents, "adapter", return_value=SimpleNamespace(name="Claude")),
          patch.object(agents, "start", return_value=SimpleNamespace(name="Mock")) as launch,
          patch.object(tools, "run", guarded)):
        for name in names:
            for request, reply, suffix in [
                ("Start Agent Claude", "The back end.", "-POS-backend"),
                ("Launch a coding agent", "The mobile one", "-POS-mobile"),
                ("Start Claude Code", "The one with the underscore", "_pos"),
                ("Run an agent", "The dash one", "-POS"),
                ("Start a new agent", "Never mind", None),
                ("Start Claude", "Different project", "-POS-mobile"),
            ]:
                launch.reset_mock()
                try:
                    say(request)
                    say(f"{name} P. O. S.")
                    say(reply)
                    if suffix:
                        if reply == "Different project":
                            say(name + " POS mobile")
                        readback = say(task)
                        if task not in readback or launch.called:
                            raise AssertionError(f"Incorrect read-back or premature action: {readback}")
                        say("Yes")
                        if launch.call_count != 1:
                            raise AssertionError("Expected exactly one launch")
                        project, actual_task = launch.call_args.args
                        if project.path.name != name + suffix or actual_task != task:
                            raise AssertionError(f"Wrong target or task: {project.name}")
                    elif launch.called or brain.conversation.pending:
                        raise AssertionError("Cancelled launch remained active")
                except AssertionError as error:
                    errors.append((name, request, reply, str(error)))
                    brain = Brain(Offline())
    total = 6 * count
    print(f"Seed {seed}, {len(items)} projects, {total - len(errors)}/{total} dialogues passed.")
    print(f"{len(times)} text turns, median {statistics.median(times)*1000:.1f} ms, "
          f"p95 {statistics.quantiles(times, n=20)[18]*1000:.1f} ms (in-memory inventory).")
    for error in errors[:5]:
        print("MISS", *error)
    return len(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=391)
    parser.add_argument("--families", type=int, default=50)
    args = parser.parse_args()
    if not 1 <= args.families <= 1000:
        parser.error("Use 1 to 1000 families.")
    sys.exit(bool(evaluate(args.seed, args.families)))
