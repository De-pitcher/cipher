"""Offline intent experiment. Only synthetic strings go to localhost. No actions execute."""
import argparse
import json
import math
import statistics
import time
from pathlib import Path

import numpy as np
import ollama

HERE = Path(__file__).resolve().parent
LABELS = {
    "open": "Open a PowerShell terminal for a named or recently discussed project.",
    "approve": "Consent to exactly the pending interactive launch without an assignment.",
    "idle": "Request a new interactive coding assistant without a task.",
    "task": "Dictate a software engineering assignment in answer to a task question.",
    "exit": "Stop only the coding assistant, keeping the hosting shell alive.",
    "close": "Close a specific terminal window, including its foreground job.",
    "all": "Close every terminal this assistant opened.",
    "status": "Report which shells are open, their state or how many are still running.",
    "files": "Count project files, optionally filtered by extension.",
    "serve": "Run the project's development server in the selected session or open one.",
    "remote": "Identify the repository owner of the origin remote.",
    "account": "Identify the active GitHub CLI login.",
    "author": "Read the effective Git commit author name.",
    "cancel": "Decline, abandon or cancel the pending request.",
    "greet": "Greet the user.",
    "clarify": "Ambiguous, conflicting, invalid consent, unknown target or impossible constraint. Ask first.",
}
# Context, utterance, expected next decision. An action label always means propose, never authorize.
CASES = [
    ("no prior project", "Open the project Orion. Determine.", "clarify"),
    ("just discussed Orion", "Open it in the terminal.", "open"),
    ("one idle shell", "Initialize Claude in it.", "idle"),
    ("confirming interactive launch without work", "Yes, without a task.", "approve"),
    ("Claude in PowerShell", "Exist Claude without closing the terminal.", "exit"),
    ("awaiting coding assignment; Claude in one shell", "Close the terminal where Claude is in.", "close"),
    ("waiting for project name; Claude in one shell", "Close terminal. Which Claude is in? Close the terminal. Close the damn fucking terminal.", "close"),
    ("waiting for project name", "Close all the terminals that you've opened.", "all"),
    ("waiting for project name", "How many terminals is open?", "status"),
    ("waiting for project name", "Hello.", "greet"),
    ("one repository called Orion", "I want to know how many files are in the Orion project?", "files"),
    ("Claude in PowerShell", "Exit Claude from the current terminal", "exit"),
    ("last shell idle in Atlas", "Run the server in the most recent terminal", "serve"),
    ("Atlas backend indexed, no shells", "Open Atlas backend and start the server", "serve"),
    ("no repository selected", "What is the GitHub origin username on this machine?", "clarify"),
    ("awaiting coding assignment", "Open notepad.py and fix the save bug.", "task"),
    ("awaiting coding assignment", "Refactor terminal close handling and add a test.", "task"),
    ("one repo selected", "Which owner is upstream under on the origin URL?", "remote"),
    ("two accounts configured", "Who am I signed in as in the GitHub CLI?", "account"),
    ("inside Atlas", "What name will Git put on the next commit?", "author"),
    ("awaiting coding assignment", "Forget it, don't do anything.", "cancel"),
    ("confirming launch with a task", "Yes, without a task.", "clarify"),
    ("no pending action", "Yeah.", "clarify"),
    ("only agent owns the window; no parent shell", "Stop the agent but keep the shell open.", "clarify"),
    ("confirming terminal closure", "No, leave that window alone.", "cancel"),
    ("awaiting a project choice", "Are any of the consoles you opened still around?", "status"),
    ("last result was Atlas source files", "How many of those are Python?", "files"),
    ("three running terminals", "Get rid of every console you started.", "all"),
    ("no pending request", "Bring up a command prompt for Nova.", "open"),
    ("one agent in PowerShell", "Leave my prompt up and quit the coding assistant.", "exit"),
    ("choosing a repository; one shell hosting Claude", "Shut the window that's running Claude.", "close"),
    ("idle in the web project", "Could you get the dev site running here?", "serve"),
]
NAMES = list(LABELS)
CLIENT = ollama.Client(host="http://127.0.0.1:11434", trust_env=False, timeout=90)
OPTIONS = {"num_thread": 4, "num_ctx": 2048, "temperature": 0, "seed": 141}
PROMPT = ("Select the user's next intent from the allowed labels. A new request interrupts a pending question. "
          "Prepare actions only. Never infer consent. Prefer clarify when the stated condition cannot be met.\n"
          + "\n".join(k + " = " + v for k,v in LABELS.items()))


def classify(model, context, utterance, obj):
    schema = {"type": "string", "enum": NAMES}
    if obj:
        schema = {"type":"object", "properties":{"intent":schema},
                  "required":["intent"], "additionalProperties":False}
    result = CLIENT.chat(model=model, messages=[
        {"role": "system", "content": PROMPT + ("\nReturn one JSON object with field intent." if obj else "")},
        {"role": "user", "content": f"State: {context}\nSpeech: {utterance}"}],
        format=schema, think=False, keep_alive="10m",
        options={**OPTIONS, "num_predict": 24 if obj else 10})
    stats = dict(prompt=result.prompt_eval_count, tokens=result.eval_count, reason=result.done_reason,
                 load_ms=round((result.load_duration or 0)/1e6, 1))
    try:
        value = json.loads(result.message.content)
        return dict(pred=value["intent"] if obj else value, **stats)
    except (KeyError, TypeError, ValueError):
        return dict(error="invalid", raw=result.message.content[:100], **stats)


def unit(vectors):
    a = np.asarray(vectors)
    return a / np.linalg.norm(a, axis=1, keepdims=True)


def embedding(model):
    def encode(words):
        return unit(CLIENT.embed(model=model, input=words, keep_alive="10m",
                                 options={"num_thread": 2}).embeddings)
    docs = encode(list(LABELS.values()))
    def predict(context, utterance):
        query = utterance
        if model.startswith("qwen3-embedding"):
            query = "Instruct: Retrieve the description of the intended operation.\nQuery: " + utterance
        scores = docs @ encode([query])[0]
        order = np.argsort(-scores)
        return dict(pred=NAMES[order[0]], top3=[NAMES[i] for i in order[:3]],
                    score=round(float(scores[order[0]]), 4))
    return predict


def report(rows):
    times = sorted(r["ms"] for r in rows)
    hits = sum(r.get("pred")==r["expected"] for r in rows)
    print(f"{hits}/{len(rows)}, median {statistics.median(times):.1f} ms, "
          f"p95 {times[math.ceil(.95*len(rows))-1]:.1f} ms", flush=True)


def run(model, obj):
    print("Testing", model, flush=True)
    start = time.perf_counter()
    predict = embedding(model) if "embedding" in model or "minilm" in model else (
        lambda context, text: classify(model, context, text, obj))
    predict("no action pending", "Good morning")
    warm_ms = round((time.perf_counter()-start)*1000, 1)
    rows = []
    path = HERE / (model.replace(":", "_")+("_object" if obj else "")+".jsonl")
    with path.open("w", encoding="utf8") as f:
        for i, (context, text, expected) in enumerate(CASES, 1):
            row = dict(case=i, state=context, speech=text, expected=expected)
            if i == 1:
                row.update(warmup_ms=warm_ms)
            start = time.perf_counter()
            try:
                row.update(predict(context, text))
            except (ValueError, ollama.ResponseError, TimeoutError) as exc:
                row.update(error=type(exc).__name__)
            row.update(ms=round((time.perf_counter()-start)*1000, 1))
            rows.append(row)
            print(json.dumps(row), file=f, flush=True)
            if i % 8 == 0:
                report(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+")
    parser.add_argument("--object", action="store_true")
    args = parser.parse_args()
    local = {m.model for m in CLIENT.list().models if m.size and m.size > 1_000_000}
    for model in args.models:
        if model not in local:
            raise ValueError("Use an installed local model")
        run(model, args.object)
