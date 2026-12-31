"""Compare the local speech engine with Gemini on your own voice.

    uv run python scripts/bench_ears.py record     # read the sentences aloud; nothing is sent
    uv run python scripts/bench_ears.py compare    # sends the recordings to Gemini and scores both
    uv run python scripts/bench_ears.py synthetic  # the same with computer voices, to test the script

Recordings and results stay in .cipher/speech, which git ignores. A sentence that mentions a
restricted project, or is heard as mentioning one, is never sent.
"""
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from threading import Event

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cipher import cloud, cloud_ears, explore, projects, sharing  # noqa: E402
from cipher.config import CONFIG  # noqa: E402
from cipher.inventory import Inventory  # noqa: E402

FOLDER = ROOT / ".cipher" / "speech"
RATE = 16000
# {0} to {5} become names of your own projects that may be sent.
SENTENCES = [
    "What projects do I have on this system?",
    "What can you tell me about the Cipher project?",
    "What was the last thing changed in {0}?",
    "What files did that touch?",
    "I need more details.",
    "Do {1} and {2} share any code?",
    "How does {3} handle logging in?",
    "Which of my projects deal with PDFs?",
    "Open {4} in VS Code.",
    "What folder are you running in right now?",
    "Set the volume to fifteen and open Spotify.",
    "Set the brightness to fifty percent.",
    "Remind me to call my sister in twenty minutes.",
    "What's the weather like in Lagos tomorrow?",
    "Search YouTube for lofi beats.",
    "Skip this song and turn it down a little.",
    "How much memory is free on this computer?",
    "Where in Cipher is the timeout for Gemini decided?",
    "Does {5} use TypeScript or JavaScript?",
    "When did I last commit to the back end?",
    "Is there a README, and what does it say about pytest?",
    "Which branch am I on, and is anything uncommitted?",
    "What's the difference between a merge and a rebase?",
    "Compare the last two commits in {0}.",
    "Actually, I meant the other one.",
]


def words(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    text = text.lower().replace("'", "").replace("%", " percent ")
    numbers = {"15": "fifteen", "50": "fifty", "20": "twenty", "2": "two"}
    return [numbers.get(w, w) for w in re.findall(r"[a-z0-9]+", text)]


def errors(said, heard):
    """Word errors, not counting how a word is split: "read me" is README."""
    a, b = words(said), words(heard)
    if "".join(a) == "".join(b):
        return 0
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def inventory():
    projects._inventory = index = Inventory(ROOT / ".cipher" / "inventory.sqlite3", CONFIG["projects"], CONFIG.get("retrieval"))
    index.refresh()
    return index


def sentences():
    known = [p.name for p in projects.known() if sharing.allowed(p) and p.name.lower() != "cipher"
             and 1 <= len(words(p.name)) <= 3 and len(p.name) > 4]
    step = max(1, len(known) // 6)
    chosen = (known[::step] + ["the website"] * 6)[:6]
    return [s.format(*chosen) for s in SENTENCES]


def save(number, said, audio):
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{number:02}.wav").write_bytes(cloud_ears.wav(audio))
    (FOLDER / f"{number:02}.txt").write_text(said, "utf-8")


def record():
    from cipher.ears import Recorder

    print("Read each sentence the way you normally talk. Enter starts and stops a recording.\n"
          "Type r and Enter to redo the last one, s to skip, q to stop. Finished ones are kept.\n")
    todo, i = sentences(), 0
    while i < len(todo):
        if (FOLDER / f"{i + 1:02}.wav").exists() and "--again" not in sys.argv:
            i += 1
            continue
        answer = input(f"{i + 1}/{len(todo)}  {todo[i]}\n   Enter to start: ").strip().lower()
        if answer == "q":
            break
        if answer == "s":
            i += 1
            continue
        if answer == "r" and i:
            i -= 1
            (FOLDER / f"{i + 1:02}.wav").unlink(missing_ok=True)
            continue
        recorder = Recorder()
        recorder.start()
        input("   Recording. Enter to stop: ")
        audio = recorder.stop()
        if audio is None:
            print("   That was too short. Try again.")
            continue
        save(i + 1, todo[i], audio)
        i += 1
    print(f"{len(list(FOLDER.glob('*.wav')))} recordings in {FOLDER}. Nothing was sent.")


def synthetic():
    global FOLDER
    from piper import PiperVoice

    FOLDER = ROOT / ".cipher" / "speech-synthetic"
    voice = PiperVoice.load(ROOT / "models/piper/en_US-lessac-medium.onnx")
    for i, said in enumerate(sentences(), 1):
        audio = np.concatenate([c.audio_float_array for c in voice.synthesize(said)])
        n = int(len(audio) * RATE / voice.config.sample_rate)
        save(i, said, np.interp(np.linspace(0, len(audio), n, endpoint=False), np.arange(len(audio)), audio))


def compare(models):
    import wave

    from cipher.ears import load

    clips = sorted(FOLDER.glob("*.wav"))
    if not clips:
        raise SystemExit("There are no recordings yet. Run it with record first.")
    engine, names, rows, failed = load(), cloud_ears.names(), [], Counter()
    remote = cloud.Gemini(explore.CLOUD_SCHEMAS)
    remote.connect()
    time.sleep(2)
    for clip in clips:
        said = clip.with_suffix(".txt").read_text("utf-8")
        with wave.open(str(clip)) as f:
            audio = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32768
        t = time.perf_counter()
        local = engine.transcribe(audio)
        row = {"said": said, "seconds": len(audio) / RATE, "local": (local, time.perf_counter() - t)}
        if sharing.mentions_private(said) or sharing.mentions_private(local):
            print(f"{clip.stem}: kept on this computer")
            continue
        for name in models:
            t = time.perf_counter()
            heard, problem = remote.hear(cloud_ears.wav(audio), names, Event(), name)
            row[name] = (heard or "", time.perf_counter() - t)
            if problem:
                print(f"{clip.stem}: {name}: {problem}")
                failed[name] += 1
                row[name] = (local, row[name][1])  # what Cipher would use
            time.sleep(4)  # stay under the free tier's limit
        rows.append(row)
        print(f"\n{clip.stem}  {said}")
        for name in ("local", *models):
            print(f"    {errors(said, row[name][0])} errors  {row[name][1]:4.1f}s  {name}: {row[name][0]}", flush=True)
    if not rows:
        return
    total = sum(len(words(r["said"])) for r in rows)
    print(f"\n{len(rows)} sentences, {total} words")
    for name in ("local", *models):
        wrong = [errors(r["said"], r[name][0]) for r in rows]
        times = sorted(r[name][1] for r in rows)
        print(f"{name:<26} {sum(wrong) / total:6.1%} of words wrong, {wrong.count(0)}/{len(rows)} sentences right, "
              f"median {times[len(times) // 2]:.1f}s, slowest {times[-1]:.1f}s, {failed[name]} failed")
    (FOLDER / "results.json").write_text(json.dumps(rows, indent=1), "utf-8")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in {"record", "compare", "synthetic"}:
        raise SystemExit(__doc__)
    index = inventory()
    try:
        if mode == "record":
            record()
        else:
            if mode == "synthetic":
                synthetic()
            compare([a for a in sys.argv[2:] if not a.startswith("-")] or [CONFIG["cloud"]["speech_model"]])
    finally:
        index.close()
