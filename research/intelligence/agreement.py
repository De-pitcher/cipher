"""Post-hoc upper bound on recovering missed facts from two agreeing classifiers.

A hypothetical oracle accepts their suggested topic on every unmatched input.
Do not use this oracle for actions. The results include wrong suggestions on
unsupported questions. Real prompts, eligibility rules and clipping reduce coverage.
"""
import json
from unittest.mock import patch

from challenge import cases
from lab import HERE, save, source
from probe_workspace import trial

from cipher import investigation


def study():
    def load(name):
        return json.loads((HERE / name).read_text(encoding="utf8"))

    first = load("challenge_results.json")
    misses = {r["case"] for r in first["failures"]}
    a = load("learned_all-minilm_22m.json")["cases"]
    b = load("learned_qwen3-embedding_0.6b.json")["cases"]
    topics = {}
    proposals = []
    rows = list(cases())
    assert len(rows) == len(a) == len(b)
    for i, ((kind, text, _, _), x, y) in enumerate(zip(rows, a, b)):
        assert x["case"] == y["case"] == i
        if x["got"] != y["got"] or x["got"] == "skip":
            continue
        topics[text] = x["got"]
        proposals.append({"i": i, "topic": x["got"], "matched": x["got"] == kind})
    direct = investigation.plan

    def assumed_confirmation(words):
        chosen = direct(words)
        if chosen or words not in topics:
            return chosen
        return investigation.Query(words.casefold(), (topics[words],), False)

    with patch.object(investigation, "plan", assumed_confirmation):
        hybrid = trial(cases)
    remaining = {r["case"] for r in hybrid["failures"]}
    assert not any(rows[i][0] != "control" for i in remaining - misses)
    result = {
        "agreements": len(proposals),
        "correct_topics": sum(x["matched"] for x in proposals),
        "false_topics_on_controls": sum(rows[x["i"]][0] == "control" for x in proposals),
        "correct_topics_on_supported_misses": sum(x["matched"] and x["i"] in misses for x in proposals),
        "additional_complete_answers": sum(rows[i][0] != "control" for i in misses - remaining),
        "extra_false_matches": len(remaining - misses),
        "combined_scores": hybrid["scores"],
        "source": source()["source"],
    }
    save("agreement.json", result)
    print(result)


if __name__ == "__main__":
    study()
