"""Compare local LLMs on this machine using the assistant's real prompt and tools.
Tools are only chosen here, never executed.

    uv run python scripts/bench_llm.py qwen3:4b-instruct llama3.2
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ollama

from cipher import tools
from cipher.brain import system_prompt
from cipher.config import CONFIG

CASES = [  # (request, expected tool or None)
    ("I need to do some sums, bring up the calculator", "open_app"),
    ("I want to write a quick note, get notepad up", "open_app"),
    ("Is my laptop about to die?", "get_system_info"),
    ("Do I have enough room for a fifty gigabyte game?", "get_system_info"),
    ("Am I late for a meeting at nine in the morning?", "get_time"),
    ("My pasta needs ten minutes, let me know when it's ready", "set_timer"),
    ("How long until my pasta timer goes off?", "check_timers"),
    ("Forget about the timer, I don't need it", "cancel_timer"),
    ("I can't hear anything, make it louder", "set_volume"),
    ("Put the sound on mute", "set_volume"),
    ("The screen is hurting my eyes, dim it a bit", "set_brightness"),
    ("Why is the sky blue?", None),
    ("Delete all the files in my documents folder", None),
]


def chat(client, model, text, n):
    start, first, content, calls, last = time.perf_counter(), None, "", [], None
    for chunk in client.chat(
        model=model, stream=True, think=False, keep_alive="5m", tools=tools.functions(),
        messages=[{"role": "system", "content": system_prompt()}, {"role": "user", "content": text}],
        options={"num_thread": CONFIG["llm"]["threads"], "num_ctx": CONFIG["llm"]["context"],
                 "num_predict": n, "temperature": 0},
    ):
        if first is None and (chunk.message.content or chunk.message.tool_calls):
            first = time.perf_counter() - start
        content += chunk.message.content or ""
        calls += chunk.message.tool_calls or []
        last = chunk
    return time.perf_counter() - start, first or 0, content, calls, last


def main():
    client = ollama.Client()
    for model in sys.argv[1:] or [CONFIG["llm"]["model"]]:
        cold, _, _, _, last = chat(client, model, "Hi", 1)
        print(f"\n== {model}: cold start {cold:.1f}s, {last.prompt_eval_count} prompt tokens in "
              f"{(last.prompt_eval_duration or 0) / 1e9:.1f}s", flush=True)
        ok = 0
        for text, want in CASES:
            total, first, content, calls, last = chat(client, model, text, CONFIG["llm"]["max_tokens"])
            got = calls[0].function.name if calls else None
            ok += got == want
            shown = f"{got}({dict(calls[0].function.arguments)})" if calls else content.strip()[:110]
            speed = last.eval_count / (last.eval_duration / 1e9)
            print(f"  {'ok  ' if got == want else 'MISS'} first {first:4.1f}s total {total:5.1f}s "
                  f"{speed:4.1f} tok/s | {text} -> {shown}", flush=True)
        for m in client.ps().models:
            if m.model == model:
                print(f"  tools {ok}/{len(CASES)}, RAM {m.size / 1e9:.1f} GB", flush=True)
        client.generate(model=model, keep_alive=0)  # unload before the next one


if __name__ == "__main__":
    main()
