"""Exercise the live shortlist selector with synthetic speech. Never dispatch an operation."""
import statistics
import sys
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import ollama

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cipher import controller, resources
from cipher.brain import Brain
from cipher.config import CONFIG

CASES = (
    ("Which owner is upstream under on the origin URL?", "owner"),
    ("What name will Git put on the next commit?", "author"),
    ("Who is the GitHub CLI currently signed in as?", "account"),
    ("Get rid of every console you started.", "close_terminal"),
    ("Leave my prompt up and quit the coding assistant.", "stop_in_shell"),
    ("Get the dev site running here.", "start_server"),
    ("Is my development site still accepting connections?", "server_status"),
    ("What is a Git commit?", "abstain"),
    ("Who invented Git?", "abstain"),
    ("Get the current terminal's font size.", "abstain"),
)


def evaluate():
    brain = Brain(ollama.Client(host="http://127.0.0.1:11434", trust_env=False, timeout=90))
    print(CONFIG["llm"]["model"])
    elapsed, correct = [], 0
    for text, expected in CASES:
        turn = controller.inspect(text)
        options = controller.options(turn.words)
        assert options and not turn.candidates and not turn.refusal, turn
        brain.model_seconds = 0
        plan = brain._choose(options, turn.words, Event())
        actual = plan.args.get("kind", plan.name) if plan and turn.allows_model(plan) else "abstain"
        elapsed.append(brain.model_seconds)
        correct += actual == expected
        print(f"{elapsed[-1]:.2f}s {expected} -> {actual}  {text}", flush=True)
    print(f"{correct}/{len(CASES)}, median {statistics.median(elapsed):.2f}s")


if __name__ == "__main__":
    with patch.object(resources.registry, "running", return_value=[
            SimpleNamespace(agent=True, server=False), SimpleNamespace(agent=False, server=True)]):
        evaluate()
