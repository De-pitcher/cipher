# Cipher

A local voice control layer for your computer. Hold a key, say what you want, and Cipher does it.

**Today (Windows):** opens apps, reports system info and the time, and answers questions, fully
offline on an ordinary laptop CPU.

**Where it's going:** controlling the desktop by voice, and starting and supervising AI agents,
such as "open a terminal in my project and have an agent fix the failing test". See the roadmap.

[Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md)

## Run

Needs Windows, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/download).

```powershell
git clone https://github.com/De-pitcher/cipher.git
cd cipher
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # once; needs internet
uv run python main.py            # hold Right Ctrl, speak, release
uv run python main.py --text     # type instead of talking
uv run python -m pytest -q       # tests
```

Pressing the hotkey during a reply interrupts it. Settings are in `config.toml`.

## Layout

```
main.py               entry point
config.toml           models, hotkey, threads, allowed apps
cipher/
  app.py              core loop
  hotkey.py           hold-to-talk key (replace or add to this for a wake word)
  ears.py             microphone + faster-whisper
  brain.py            fast path, LLM, tool calls
  voice.py            Piper / Kokoro + interruptible playback
  tools/              one file per skill, loaded automatically
scripts/              setup and benchmarks
tests/
models/               downloaded models (not in git)
```

## Add a skill

Create `cipher/tools/coin.py`. Nothing else needs to change.

```python
import random
from . import tool

@tool(patterns=[r"flip a coin"])   # optional: matching requests skip the LLM
def flip_coin() -> str:
    """Flip a coin."""              # the LLM reads this to decide when to use it
    return random.choice(["Heads.", "Tails."])
```

Safety rule: never pass model output to a shell. Take a name, look it up in an
allowlist, as `tools/apps.py` does.

## Releasing

Versions follow [SemVer](https://semver.org): new skills bump the minor version, fixes bump the patch.

1. Run `uv version --bump minor` (or `patch`).
2. In `CHANGELOG.md`, move the Unreleased entries under the new version and update the links.
3. Commit, tag it `vX.Y.Z`, and push the tag.

## Why these models (measured on an i7-8650U, December 2026)

LLM, using the real prompt and tools (`scripts/bench_llm.py`, 7 requests, one run each):

| Model | Correct tool choice | Time to first output | RAM |
|---|---|---|---|
| **qwen3:4b-instruct** | 7/7 | 1-6 s | 3.2 GB |
| granite4:micro | 6/7 | 4-6 s | 2.5 GB |
| llama3.2 (3B) | 5/7 | 2-3 s | 2.6 GB |
| gemma4:e2b-it-qat | 4/7 | 4-9 s | 3.6 GB |
| qwen3.5:2b | 6/7 | 16-25 s | 2.4 GB |
| qwen3.5:4b | 6/7 | 23-33 s | 3.1 GB |

Qwen3.5 is slow here because its architecture can only rewind to saved checkpoints, so
Ollama often re-reads the whole system prompt. Re-test it after major Ollama updates.

Speech, for a sentence of about 5 s (`scripts/bench_speech.py`):

| Engine | Time |
|---|---|
| **Piper medium** | 0.28 s |
| Kokoro fp32 / int8 | 3.8 s / 3.6 s |
| Whisper tiny.en / **base.en** / small.en | 0.6 s / 1.1 s / 3.7 s |

## License

[GPL-3.0-or-later](LICENSE), the same license as Piper. Downloaded models have their own licenses.
