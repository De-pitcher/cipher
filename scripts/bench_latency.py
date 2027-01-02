"""Replay local synthesized audio at 1x speed. No microphone, playback or actions."""
import argparse
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cipher.cohere import CohereNano
from cipher.ears import Recording, SAMPLE_RATE
from cipher.voice import load_piper
from scripts.bench_speech import resample_16k

COMMANDS = ["Yes.", "Open Cipher in the terminal.", "Initialize Claude in the current terminal.",
            "How many terminals have you opened so far?", "Close all the terminals that you opened.",
            "What do you know about Cipher?"]


def main(tail):
    voice = load_piper()
    clips = [resample_16k(*voice(text)) for text in COMMANDS]
    model = CohereNano()
    model.transcribe(clips[0])

    def baseline(audio):
        # Previous whole-clip path, with the engine's default timestamps and padding.
        from faster_whisper.vad import get_speech_timestamps
        speech = get_speech_timestamps(audio)
        if not speech:
            return ""
        wave = audio[max(0, speech[0]["start"] - SAMPLE_RATE // 4):speech[-1]["end"] + SAMPLE_RATE // 4]
        return model._session.run(np.ascontiguousarray(wave), language="en").text.strip()

    direct, live, matches = [], [], 0
    for i, clip in enumerate(clips):
        audio = np.pad(clip, (0, int(tail * SAMPLE_RATE)))
        # Match CPU idle time and alternate order to avoid always measuring
        # the baseline immediately after the previous clip's decode.
        for preview in ((False, True) if i % 2 == 0 else (True, False)):
            start = time.perf_counter()

            def so_far():
                return audio[:int((time.perf_counter() - start) * SAMPLE_RATE)]

            current = Recording(model.transcribe if preview else baseline, so_far, live=True,
                                span=model.span if preview else None, decode=model._run)
            time.sleep(len(audio) / SAMPLE_RATE)
            release = time.perf_counter()
            current.finish(audio)
            result = current.text()
            elapsed = time.perf_counter() - release
            if preview:
                recording, actual = current, result
                live.append(elapsed)
            else:
                expected = result
                direct.append(elapsed)
        matches += actual == expected
        print(f"{direct[-1]*1000:.0f} -> {live[-1]*1000:.0f} ms, preview={recording.preview_used}, {actual}", flush=True)
        if actual != expected:
            print("Full-clip result:", expected)
    print(f"Added silence {tail:.2f}s. Median after key release {statistics.median(direct)*1000:.0f} -> "
          f"{statistics.median(live)*1000:.0f} ms. Identical transcripts {matches}/{len(clips)}.")
    return matches != len(clips)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tail", type=float, default=.35, help="extra seconds of silence before simulated release")
    args = parser.parse_args()
    if not 0 <= args.tail <= 2:
        parser.error("Choose a tail between 0 and 2 seconds.")
    sys.exit(main(args.tail))
