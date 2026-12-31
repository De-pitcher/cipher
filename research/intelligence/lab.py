"""Shared utilities. Standalone, no microphone, no cloud and no execution of model output."""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
import tomllib

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import ollama
import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from cipher.config import CONFIG

CONFIG.clear()
CONFIG.update(tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8-sig")))
CLIENT = ollama.Client(host="http://127.0.0.1:11434", trust_env=False, timeout=100)
DEFAULT = "qwen3:4b-instruct"


def local(model):
    item = next((m for m in CLIENT.list().models if m.model == model and m.size > 1_000_000), None)
    if not item or "cloud" in model:
        raise ValueError("Only locally installed models are eligible.")
    return item.digest[:12]


def source():
    h = hashlib.sha256()
    for f in sorted((ROOT / "cipher").rglob("*.py")) + [ROOT / "config.toml"]:
        h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n"))
    return dict(source=h.hexdigest()[:16], python=platform.python_version(), system=platform.platform(),
                physical_cores=psutil.cpu_count(logical=False), logical_cores=psutil.cpu_count(),
                ram_gib=round(psutil.virtual_memory().total/2**30, 1))


def ms(start):
    return round(1000 * (time.perf_counter() - start), 3)


def spread(values):
    a = sorted(values)
    if not a:
        return {}
    return {"n":len(a), "median":round(statistics.median(a), 3),
            "p95":round(a[math.ceil(.95*len(a))-1], 3), "max":round(max(a), 3)}


def save(name, data):
    path = HERE / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True)+"\n", encoding="utf8")


def write(f, row):
    print(json.dumps(row, ensure_ascii=True, separators=(",",":")), file=f, flush=True)


def read(name):
    return [json.loads(line) for line in (HERE/name).read_text(encoding="utf8").splitlines() if line.strip()]


def stream(chunks, start):
    first, raw, last = None, "", None
    for chunk in chunks:
        last = chunk
        if chunk.message.content:
            if first is None:
                first = ms(start)
            raw += chunk.message.content
    stats = dict(ms=ms(start), first_ms=first, in_tokens=last.prompt_eval_count,
                 out_tokens=last.eval_count, finish=last.done_reason)
    for key in ("load_duration","prompt_eval_duration","eval_duration","total_duration"):
        stats[key.removesuffix("_duration")+"_ms"] = round((getattr(last,key,None) or 0)/1e6, 2)
    return raw,stats


def choose(model, system, user, count, threads=4):
    start = time.perf_counter()
    chunks = CLIENT.chat(model=model, stream=True, think=False, keep_alive="15m",
        messages=[dict(role="system", content=system),dict(role="user",content=user)],
        format={"type":"integer","enum":list(range(count+1))},
        options={"num_thread":threads, "num_ctx":4096, "num_predict":5, "temperature":0, "seed":314})
    raw, stats = stream(chunks, start)
    index = next((i for i in range(count+1) if str(i)==raw.strip()), -1)
    return index,stats
