"""Synthetic playback-free onsets, including noise, clipped actions and confirmations."""

import time

import numpy as np
from lab import CONFIG, HERE, ms, write
from probe_plans import CASES
from speech import (
    SAMPLE_RATE,
    CohereNano,
    Recording,
    load_piper,
    resample_16k,
    spelling,
    variants,
)

from cipher import controller, investigation


def main():
    synth = load_piper()
    rng = np.random.default_rng(581)
    # Separate speech cases from the plan benchmark. No model output is executed.
    cases = CASES[:6] + [
        ("changes", "What changed since my last commit?"),
        ("startup", "How do I run this project?"),
        ("skip", "Yes."),
        ("skip", "No, don't do that."),
        ("skip", "Don't start the server."),
        ("skip", "Never close the terminal."),
        ("skip", "Open the project in a terminal."),
        ("skip", "Set volume to fifty percent."),
    ]
    audio = [resample_16k(*synth(text)) for _, text in cases]
    decoder = CohereNano()
    decoder.transcribe(audio[0])
    with (HERE / "plan_audio.jsonl").open("w", encoding="utf8") as output:
        for i, (expected, _) in enumerate(cases):
            x = audio[i]
            inputs = variants(x, rng)
            # A brief key impact can flag a complete utterance.
            inputs["key"] = np.r_[rng.normal(0, 0.15, SAMPLE_RATE // 50).astype("f"), x]
            for condition, y in inputs.items():
                t = time.perf_counter()
                spoken = spelling.fix(
                    decoder.transcribe(y), ["Juniper", *CONFIG["stt"]["words"]]
                )
                latency = ms(t)
                rec = Recording(lambda _, result=spoken: result, lambda: None, False)
                rec.finish(y)
                rec.text()
                old = (
                    rec.uncertain_onset
                    and controller.inspect(spoken).onset_policy() == "repeat"
                )
                query = investigation.plan(spoken)
                got = query.facets[0] if query and not query.reason else "skip"
                write(
                    output,
                    {
                        "i": i,
                        "condition": condition,
                        "text": spoken,
                        "want": expected,
                        "got": got,
                        "warned": rec.uncertain_onset,
                        "old_repeat": old,
                        "ms": latency,
                    },
                )
            print("case", i + 1, flush=True)


if __name__ == "__main__":
    main()
