"""Local, read-only specialist evaluation. Uses synthetic inputs and never starts tools."""
import argparse
import json
import statistics
import time

import numpy as np
import ollama

CLIENT = ollama.Client(host="http://127.0.0.1:11434", trust_env=False, timeout=120)
OPTIONS = {"num_thread": 4, "temperature": 0, "num_ctx": 1024}
DOCS = [
    "Quartz. Offline speech interface for controlling a computer, adjusting brightness and launching applications.",
    "Control Console. SDK demonstration for attendance devices. Shows enrollment, logs and users.",
    "Market. Mobile point of sale, checkout and order entry for restaurants. Dart and Flutter.",
    "Market Gateway. HTTP server for orders, customer accounts and inventory. Express and MongoDB.",
    "Beacon. Expense planning, budget forecasts and financial analysis.",
    "Nimbus. Python machine learning service. Trains predictive models.",
    "Atlas. Website for the customer portal, browser dashboard and reports.",
    "Control console compiled. Prebuilt distribution of the device management demo.",
]
QUERIES = [
    ("the one where I talk to control my computer", 0), ("change the screen using my voice", 0),
    ("app that opens programs when I speak", 0), ("enrolling a new employee on the clock", 1),
    ("example for managing attendance hardware", 1), ("the client for taking orders on a phone", 2),
    ("the handheld cash register", 2), ("which service stores stock counts in the database", 3),
    ("the API for purchases", 3), ("annual spending estimates", 4), ("predict next month's bills", 4),
    ("training the predictor", 5), ("the front end that shows charts to customers", 6),
    ("where do I see reports online", 6), ("already built device sample", 7),
]
ROUTES = ["cancel", "correct", "launch", "dictate", "status", "close", "knowledge", "clarify"]
CASES = [
    ("choosing a project", "Forget it.", 0), ("awaiting approval", "Leave the window alone.", 0),
    ("asking for task", "No, I meant the current terminal.", 1),
    ("asking for task", "Switch to the API project.", 1),
    ("shell open", "Initialize Claude in it, no task yet", 2),
    ("asking for task", "Just open it without giving it any work", 2),
    ("asking for task", "Write tests for the terminal exit handler.", 3),
    ("asking for task", "Explain how the build works.", 3),
    ("after closing", "Did both windows actually close?", 4),
    ("one terminal", "How many did you start today?", 4),
    ("two terminals", "Please close every one of them.", 5),
    ("two projects", "Are those libraries or demos?", 6),
    ("two projects", "Do either of them have documentation?", 6),
    ("unknown", "Weapon something", 7),
    ("shell open", "Would closing the terminal interrupt a running build?", 7),
]


def classify(model):
    labels = ("Classify the spoken turn. cancel=decline, correct=change target, launch=open an assistant, "
              "dictate=coding assignment, status=verify processes, close=explicit request to close, "
              "knowledge=project facts, clarify=unclear or other. Return one label.")
    right, timings = 0, []
    for i, (context, text, expected) in enumerate([CASES[0], *CASES]):
        start = time.perf_counter()
        r = CLIENT.chat(model=model, messages=[dict(role="system", content=labels),
                        dict(role="user", content=f"Context: {context}\nTurn: {text}")],
                        options={**OPTIONS, "num_predict": 10}, think=False,
                        format={"type": "string", "enum": ROUTES}, keep_alive="3m")
        if i:
            timings.append(time.perf_counter()-start)
            right += r.message.content.strip(' "\n') == ROUTES[expected]
    print(model, "routing", right, "/", len(CASES), "median seconds", round(statistics.median(timings), 3), flush=True)


def extract(model):
    pairs = [
        ("Run npm install.", "A browser dashboard for customer reports.", 2),
        ("Track invoices, payments, and vendors.", "Make sure Python is installed.", 1),
        ("Sample code for managing attendance devices.", "Run the deployment steps below.", 1),
        ("See the changelog for updates.", "A desktop assistant for hands-free control.", 2),
        ("Hello and welcome.", "Installation prerequisites.", 0),
        ("License and copyright.", "Table of contents.", 0),
    ]
    start = time.perf_counter()
    r = CLIENT.chat(model=model, messages=[dict(role="user", content=
        "For each pair of README sentences select which one describes the application purpose. "
        "Return a list of integers using 1 or 2, or 0 if neither. " + json.dumps([p[:2] for p in pairs]))],
        options={**OPTIONS, "num_predict": 40}, think=False, keep_alive="3m",
        format={"type": "array", "items": {"type": "integer", "enum": [0,1,2]}, "minItems": 6, "maxItems": 6})
    out = json.loads(r.message.content)
    print(model, "purpose selection", sum(v == p[2] for v,p in zip(out,pairs)), "/ 6 in",
          round(time.perf_counter()-start, 2), "seconds", flush=True)


def retrieval(model):
    def embed(text):
        return np.array(CLIENT.embed(model=model, input=text, options=OPTIONS, keep_alive="3m").embeddings)
    matrix = embed(DOCS)
    hits, timings = [], []
    for text, target in QUERIES:
        if model.startswith("qwen3-embedding"):
            text = "Instruct: Retrieve the software project matching this description.\nQuery: " + text
        start = time.perf_counter()
        hits.append(int((matrix @ embed(text)[0]).argmax()) == target)
        timings.append(time.perf_counter()-start)
    print(model,"retrieval",sum(hits),"/",len(hits),"median ms",round(statistics.median(timings)*1000,1),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("routing", "profiles", "search"))
    parser.add_argument("models", nargs="+")
    args = parser.parse_args()
    installed = {m.model for m in CLIENT.list().models}
    for model in args.models:
        if model not in installed:
            print(model, "missing, skipping")
            continue
        {"routing": classify, "profiles": extract, "search": retrieval}[args.mode](model)
