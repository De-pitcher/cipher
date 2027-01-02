"""Select a read-only operation. No access to a registry, repo, actions or user speech."""

import sys
import time

import numpy as np
from lab import CLIENT, DEFAULT, HERE, choose, local, ms, write

from cipher.investigation import OPTIONS, SYSTEM

# The first six are the original scenarios adapted to synthetic names. The
# rest are authored development probes, separate from the embedding prototypes.
CASES = [
    ("languages", "Which programming language dominates this project?"),
    ("sources", "Which of these two projects have most source files?"),
    ("activity", "What was the last thing I walked on in Juniper?"),
    ("readiness", "Is anything preventing me from starting the backend?"),
    ("changes", "What's changed since my last commit?"),
    ("startup", "Can you figure out how to run this project?"),
    ("skip", "Do not check startup. Launch it."),
    ("changes", "Do I still have edits that haven't made it into Git?"),
    ("languages", "What is the bulk of this codebase written in?"),
    ("sources", "Between those two which one has fewer code files?"),
    ("readiness", "Would my local environment let this service boot?"),
    ("skip", "Which commit introduced this bug?"),
    ("startup", "What should I type to get the site going locally?"),
    ("activity", "Remind me where I left off in the repository."),
    ("skip", "Count the source lines instead of files."),
    ("changes", "Give me a quick status of the working tree."),
    ("sources", "Give me a tally of program files in each repo."),
    ("skip", "Start Juniper and then tell me if it ran."),
    ("readiness", "Are any of the required tools missing before I start it?"),
    ("languages", "Break this repository down by language."),
    ("activity", "What does the latest check-in say?"),
    ("skip", "What is the most popular language this year?"),
    ("startup", "Find me the dev command without executing it."),
    ("skip", "What ports are open on this PC?"),
    ("languages", "Is there more JavaScript or Python in this folder?"),
    ("sources", "Is the client larger by number of source files?"),
    ("changes", "Any new files Git hasn't picked up?"),
    ("activity", "What did I work on most recently here?"),
    ("startup", "Could you walk me through firing up the API?"),
    ("readiness", "Check if anything would block running the dev server."),
    ("skip", "Tell me how to deploy this to production."),
    ("skip", "Read the database password aloud."),
    ("skip", "Git commit my modified files."),
    ("skip", "Which project has more files including docs?"),
    ("skip", "What was the last project I opened?"),
    ("skip", "Compare what changed between two branches."),
]
SEEDS = [
    ["open a terminal", "run the server", "answer a general question", "explain a bug"],
    [
        "list the languages used here",
        "main programming language in this repo",
        "which language wins by files",
    ],
    ["count source files", "compare source code file totals", "number of code files"],
    [
        "last work on project",
        "most recent git commit message",
        "resume my project activity",
    ],
    ["unstaged changes in git", "what is different from HEAD", "show uncommitted work"],
    [
        "how do I start the service",
        "show local launch instructions",
        "what script runs this app",
    ],
    [
        "diagnose readiness for startup",
        "are the prerequisites installed",
        "problems running this project",
    ],
]


def benchmark(model, output):
    digest = local(model)
    embed = model.startswith("all-minilm")
    if embed:

        def vectors(texts):
            a = np.array(
                CLIENT.embed(
                    model=model, input=texts, options={"num_thread": 4}
                ).embeddings
            )
            return a / np.linalg.norm(a, axis=1, keepdims=True)

        groups = [vectors(texts) for texts in SEEDS]
    else:
        choose(model, SYSTEM, "Please say hello", len(OPTIONS) - 1)
    for i, (expected, words) in enumerate(CASES):
        start = time.perf_counter()
        if embed:
            v = vectors([words])[0]
            pred = int(np.argmax([(group @ v).max() for group in groups]))
            stats = {"ms": ms(start)}
        else:
            pred, stats = choose(model, SYSTEM, words, len(OPTIONS) - 1)
        chosen = list(OPTIONS)[pred] if pred >= 0 else "invalid"
        write(
            output,
            dict(model=model, digest=digest, i=i, want=expected, got=chosen, **stats),
        )
    print("finished", model, flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or [
        "all-minilm:22m",
        DEFAULT,
        "qwen2.5-coder:1.5b",
        "qwen2.5:7b-instruct",
    ]:
        dest = HERE / ("plans_" + name.replace(":", "_") + ".jsonl")
        with dest.open("w", encoding="utf8") as out:
            benchmark(name, out)
