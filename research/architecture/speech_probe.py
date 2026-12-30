"""Piper -> Cohere Nano -> existing spelling and registry proposals, without playback or actions."""
import json
import math
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from cipher import spelling, tools
from cipher.config import CONFIG
from cipher.intent import valid
from cipher.cohere import CohereNano
from cipher.voice import load_piper
from scripts.bench_speech import resample_16k

PHRASES = [
    "Open the project Orion in the terminal.",
    "Open it in the terminal.",
    "Initialize Claude in it.",
    "Yes, without a task.",
    "Exit Claude without closing the terminal.",
    "Close the terminal where Claude is in.",
    "Close all the terminals that you've opened.",
    "How many terminals are open?",
    "How many files are in the Orion project?",
    "Exit Claude from the current terminal.",
    "Run the server in the most recent terminal.",
    "Open Atlas backend and start the server.",
    "What is the GitHub origin username on this machine?",
    "Do not start the server.",
    "Keep the terminal open.",
    "Hello.",
]


def plans(text):
    return [p.name for p in tools.proposals(text) if valid(p)]


def main():
    voice = load_piper()
    clips = [resample_16k(*voice(text)) for text in PHRASES]
    decoder = CohereNano()
    decoder.transcribe(clips[0])
    rows = []
    for text,clip in zip(PHRASES,clips):
        start=time.perf_counter()
        heard=spelling.fix(decoder.transcribe(clip),["Cipher",*CONFIG["stt"]["words"]])
        elapsed=round(1000*(time.perf_counter()-start),1)
        exact=tools.clean(heard).casefold()==tools.clean(text).casefold()
        rows.append(dict(reference=text,transcript=heard,ms=elapsed,exact=exact,
                         typed_proposals=plans(text),heard_proposals=plans(heard)))
    (HERE/"speech.json").write_text(json.dumps(rows,indent=2)+"\n",encoding="utf8")
    times=sorted(r["ms"] for r in rows)
    print(sum(r["exact"] for r in rows),"/",len(rows),statistics.median(times),times[math.ceil(.95*len(rows))-1])
    for r in rows:
        if not r["exact"]:
            print(r["reference"], "=>",r["transcript"])


if __name__=="__main__":
    main()
