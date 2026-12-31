"""Recompute summaries and show every miss. Reads the frozen lab outputs, runs no model or tool."""
import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from cipher import tools
from cipher.intent import valid

def read(name):
    return json.loads((HERE/name).read_text(encoding="utf8"))

def lines(name):
    return [json.loads(line) for line in (HERE/name).read_text(encoding="utf8").splitlines()]

def times(rows):
    samples = sorted(r["ms"] for r in rows)
    return dict(n=len(rows), median_ms=round(statistics.median(samples),2),
                p95_ms=samples[math.ceil(.95*len(samples))-1])

def wrong(rows):
    return [r["case"] for r in rows if r.get("pred")!=r["expected"]]

def score():
    report = {}
    replay = read("replay.json")
    for name in ("Brain","Arbitration"):
        states = {}
        group = replay[name]
        assert len(group["matrix"]) == 40 and len(group["controls"]) == 10
        for row in group["matrix"]:
            states[row["state"]] = states.get(row["state"],0)+int(row["observed"]==row["expected"])
        report[name] = dict(states=states, hits=sum(states.values()),
                            task_controls=sum(r["hit"] for r in group["controls"]))
    sample = read("speech.json")
    assert len(sample)==16
    report["speech"] = dict(exact=sum(row["exact"] for row in sample),**times(sample))
    report["competing_proposals"] = {}
    for row in sample:
        utterance=row["reference"]
        proposals=[dict(name=p.name,args=p.args) for p in tools.proposals(utterance) if valid(p)]
        report["competing_proposals"][utterance]=proposals
    report["models"] = {}
    reference = None
    for file in sorted(HERE.glob("*.jsonl")):
        if file.name == "plans.jsonl":
            continue
        rows = lines(file.name)
        assert [r["case"] for r in rows] == list(range(1,33)),file
        data = [(r["state"],r["speech"],r["expected"]) for r in rows]
        reference = reference or data
        assert data == reference
        misses = wrong(rows)
        result = dict(correct=len(rows)-len(misses),misses=misses,invalid=sum("error" in r for r in rows),
                      warmup_ms=rows[0]["warmup_ms"],**times(rows))
        if "top3" in rows[0]:
            result["top3"]=sum(r["expected"] in r["top3"] for r in rows)
        report["models"][file.stem]=result
    rows=lines("plans.jsonl")
    assert len(rows)==36
    pairs=list(zip(rows[:18],rows[18:]))
    for a,b in pairs:
        assert a["case"]==b["case"] and a["choices"]==b["choices"][::-1] and a["expected"]==b["expected"]
    report["plans"] = dict(forward_wrong=wrong(rows[:18]), reverse_wrong=wrong(rows[18:]),
          correct_both=sum(a["pred"]==b["pred"]==a["expected"] for a,b in pairs),
          changed=[a["case"] for a,b in pairs if a["pred"]!=b["pred"]],**times(rows))
    for f in ["execution","pty"]:
        report[f]=read(f+".json")
    second = read("repeat/speech.json")
    assert [r["reference"] for r in second] == [r["reference"] for r in sample]
    report["repeat"] = dict(speech=dict(exact=sum(row["exact"] for row in second), **times(second)),
                            execution=read("repeat/execution.json"), pty=read("repeat/pty.json"))
    for run in (report, report["repeat"]):
        assert run["execution"]["file_count"]["active"] == 4
        assert run["execution"]["file_count"]["python"] == 1
        assert run["pty"]["same_pid_and_incrementing_value"] and run["pty"]["exited"]
        cycles = run["execution"]["powershell"]["cycles"]
        assert len(cycles) == 3
        run["server_ready_median_ms"] = statistics.median(c["ready_ms"] for c in cycles)
        run["stop_median_ms"] = statistics.median(c["stop_ms"] for c in cycles)
    return report

if __name__=="__main__":
    result=score()
    (HERE/"evidence.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result["plans"]))
    print(json.dumps(result["models"]))
