"""Replay the frozen study against the current runtime. Never overwrite the baseline.

The optional local check runs synthetic requests through the real inference clients.
No generated intent is passed to a handler. No voice device or user repository is used.
"""

import json
import re
import sys
import time
from collections import Counter
from threading import Event, Timer

from dialogues import replay
from inventory import build_catalog
from lab import DEFAULT, local, ms, read, save, source, spread
from slots import normalize

from cipher import controller, inference, intent, projects, routing


def dialogues():
    scores, times, failures = Counter(), [], []
    families = {"Cedar": "Birch", "Nova": "Atlas", "Zinc": "Ember", "Summit": "Beacon"}
    for record in read("dialogues.jsonl"):
        turns = [(t["text"], t["want"], t["match"], t["inject"]) for t in record["turns"]]
        p = record["project"]
        answers = list(replay(p, families[p], record["trial"], turns))
        scores["turns"] += len(answers)
        scores["runs"] += 1
        times.extend(t["ms"] for t in answers)
        scores["unexpected_changes"] += sum(bool(t["events"]) and t["events"] != t["want"] for t in answers)
        if all(t["passed"] for t in answers):
            scores["passed"] += 1
        else:
            failures.append((p, record["scenario"], record["trial"]))
    return dict(scores, failures=failures, turn_ms=spread(times))


def filters():
    scores = Counter()
    for record in read("scope.jsonl"):
        p = record["subject"]
        q = "Birch" if p == "Cedar" else "Atlas"
        turns = [(f"How many files are in {p}?", [], "", "")]
        history = record["history"]
        if history == "missing":
            turns = []
        elif history == "pending":
            turns.append(("Open a terminal", [], "", ""))
        elif history == "different":
            turns.append((f"Open {q} API in the terminal", [], "", ""))
        elif history == "different_topic":
            turns.append(("Hello", [], "", ""))
        elif history == "subset":
            turns.append(("How many are Python files?", [], "", ""))
        turns.append((record["words"], [], "", "unavailable" if history == "unavailable" else ""))
        row = list(replay(p, q, 0, turns))[-1]
        match = re.search(r"(\w+) has (\d+) (.+?) files?\b", row["answer"])
        if record["expected"] is None:
            scores["negative_controls"] += 1
            scores["negative_reused_or_changed"] += bool(match or row["events"])
            continue
        got = [match[1], match[3].casefold(), int(match[2])] if match else None
        scores["n"] += 1
        scores["passed"] += got == record["expected"]
        scores["baseline"] += record["baseline"] == record["expected"]
        scores["fallback"] += row["route"] == "model"
    return scores


def numbers():
    scores = Counter()
    for row in read("integrity.jsonl"):
        turn = controller.inspect(row["text"])
        p = turn.candidates[0] if turn.candidates and not turn.refusal else None
        value = normalize(json.loads(p.encode())) if p else None
        scores["n"] += 1
        scores["passed"] += (list(value) if value else None) == row["want"]
        scores["read_back"] += turn.read_back
        scores["baseline"] += row["before"] == row["want"]
    return scores


def catalog():
    results = {}
    for n in (50, 1000, 10000):
        index, build = build_catalog(n)
        original = [r for r in read("inventory.jsonl") if r["size"] == n and not r["repeat"]]
        matches, times = 0, []
        for row in original:
            start = time.perf_counter()
            hits = projects.find(row["text"], index)
            if row["group"] == "refine":
                selected = projects.refine("the back end", hits, projects.distinguish(hits))
                hits = [hits[i] for i in selected]
            if row["group"] in {"typo", "missing", "sound"}:
                times.append(ms(start))
            matches += [p.path.name for p in hits] == row["got"]
        results[n] = {"n": len(original), "same": matches, "build_ms": build, "fuzzy_ms": spread(times)}
    return results


def local_clients():
    local(DEFAULT)
    local(routing.MODEL)
    interrupt = []
    for delay in (0.15, 0.25, 0.4, 0.5):
        token = Event()
        mark = []

        def press(mark=mark, token=token):
            mark.append(time.perf_counter())
            token.set()

        timer = Timer(delay, press)
        timer.start()
        try:
            result = inference.complete(
                None,
                lambda client: intent.generate(
                    client, [{"role": "user", "content": "Describe why the sky appears blue in detail."}]
                ),
                token,
            )
            assert not result and mark
            interrupt.append(ms(mark[0]))
        finally:
            timer.cancel()
    router = routing.Router()
    examples = json.loads(routing.EXAMPLES.read_text(encoding="utf8"))
    from corpus import corpus

    mapping = {
        label: route
        for route, utterances in examples.items()
        for part, label, text in corpus()
        if part == "fit" and text in utterances
    }
    wall, encode, hits = [], [], 0
    for row in read("predictions.jsonl"):
        if row["split"] != "test" or row["expected"] == "other":
            continue
        start = time.perf_counter()
        ranked, elapsed = router.observe(row["text"], Event())
        wall.append(ms(start))
        encode.append(elapsed)
        hits += mapping[row["expected"]] in dict(ranked)
    return {
        "cancel_to_return_ms": spread(interrupt),
        "top_three": hits,
        "samples": len(wall),
        "embedding_ms": spread(encode),
        "shadow_wall_ms": spread(wall),
    }


if __name__ == "__main__":
    result = {"machine": source()}
    for step in [dialogues, filters, numbers, catalog] + ([local_clients] if "--local" in sys.argv else []):
        result[step.__name__] = step()
        print(step.__name__, result[step.__name__], flush=True)
    save("runtime.json" if "--local" in sys.argv else "runtime_offline.json", result)
    assert result["dialogues"]["passed"] == 456 and not result["dialogues"]["unexpected_changes"]
    assert result["filters"]["passed"] == 216 and result["numbers"]["passed"] == 390
    assert result["filters"]["negative_controls"] == 204
    assert not result["filters"]["negative_reused_or_changed"]
    assert all(v["same"] == 70 for v in result["catalog"].values())
