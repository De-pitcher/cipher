"""Can examples improve transfer without more patterns? Leave challenge out of all fits."""
import time

import numpy as np
from challenge import cases
from lab import CLIENT, local, ms, save, spread
from probe_plans import CASES as DEV
from probe_plans import OPTIONS
from transfer import CASES as TRANSFER

LABELS = tuple(OPTIONS)


def embed(model, phrases, measure=None):
    values = []
    size = 16 if measure is None else 1
    for i in range(0, len(phrases), size):
        start = time.perf_counter()
        result = CLIENT.embed(model=model, input=phrases[i:i+size], options={"num_thread": 4})
        if measure is not None:
            measure.append(ms(start))
        values.extend(result.embeddings)
    a = np.asarray(values)
    return a / np.linalg.norm(a, axis=1, keepdims=True)


def ridge(train, y, test):
    # Normalize to an equal intercept for the abstain class and each operation.
    # Fix regularization in advance, no threshold fitted on the challenge.
    return test @ train.T @ np.linalg.solve(train @ train.T + np.eye(len(train)), y)


def run(model):
    digest = local(model)
    data = DEV + TRANSFER
    inputs = [text for _, text in data]
    y = np.eye(len(LABELS))[[LABELS.index(want) for want, _ in data]]
    challenge = list(cases())
    train = embed(model, inputs)
    timings = []
    test = embed(model, [t[1] for t in challenge], timings)
    choices = ridge(train, y, test)
    result = []
    for i, (scores, (target, _, _, _)) in enumerate(zip(choices, challenge)):
        want = "skip" if target == "control" else target
        order = np.argsort(-scores)
        result.append({"case": i, "want": want, "got": LABELS[order[0]],
                       "second": LABELS[order[1]], "ms": timings[i]})
    summary = {"model": model, "digest": digest, "queries": spread(timings),
               "correct": sum(r["want"] == r["got"] != "skip" for r in result),
               "rejected": sum(r["want"] == r["got"] == "skip" for r in result)}
    print(summary, flush=True)
    save("learned_" + model.replace(":", "_") + ".json", {"summary": summary, "cases": result})


if __name__ == "__main__":
    for name in ("all-minilm:22m", "qwen3-embedding:0.6b"):
        run(name)
