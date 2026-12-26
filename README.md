# Cipher

A local voice control layer for your computer. Hold a key, say what you want, and Cipher does it.

**Today (Windows):** opens apps and project terminals, sets timers, changes the volume and
screen brightness, reports system info and the time, and answers questions, fully offline on an
ordinary laptop CPU. Optionally, it starts and supervises Claude Code, which uses the cloud.

**Where it's going:** agents that talk to each other through Cipher, and controlling the desktop and
the browser by voice. See the roadmap.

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

Pressing the hotkey during a reply interrupts it. Settings are in `config.toml`. Put your own in
`config.local.toml`, which git ignores.

Try "set a timer for ten minutes", "how long is left on my timer?", "turn the volume down to 30
percent" or "turn up the brightness". Timers end when Cipher closes. Brightness works on built-in
screens only.

## Projects

Cipher knows every git repository in your projects folders, including ones you add while it runs.
The usual places, such as `~\source\repos` and `~\Documents\GitHub`, work without setup. For
others, create `config.local.toml`:

```toml
[projects]
folders = ['D:\work']              # replaces the usual places

[projects.nicknames]               # optional, for names that are hard to say
shop = 'my-company-storefront-v2'
```

Then try "what projects do I have?" or "open a terminal in shop". Part of a name is enough
if only one project fits; otherwise Cipher asks which one you mean. If speech-to-text keeps getting a
name wrong, add what it writes as a nickname. For technical words, use `words` under `[stt]`.

## Speech-to-text

Cipher uses Cohere Transcribe 2 Nano, which runs on the processor and copes well with accents and
noise. If it isn't downloaded, or takes too long on your computer, Cipher says so when it starts and
uses Whisper instead. To choose Whisper yourself, set `model` under `[stt]`.

## Coding agents

Cipher can hand a task to [Claude Code](https://code.claude.com/docs), which must be installed and
signed in. It uses the cloud and your account, so it is off until you add this to
`config.local.toml`:

```toml
[agents]
program = "claude"
```

- "Start an agent in shop." Cipher asks for the task, reads it back, and starts after a yes.
- "Have an agent fix the failing test in shop" does it in one go.
- "What is it doing?", "is it done?" and "stop it".

The agent runs in its own window, with whatever permission settings you use for Claude Code. The
first time in a project, that window asks whether you trust the folder. Cipher tells you when the
agent needs an answer there, but never answers for you. If you close Cipher, agents keep running.

## Layout

```
main.py               entry point
config.toml           models, hotkey, threads, projects folders, allowed apps
cipher/
  app.py              core loop
  hotkey.py           hold-to-talk key (replace or add to this for a wake word)
  ears.py             microphone, live transcription, choice of speech engine
  cohere.py           speech-to-text: Cohere Transcribe 2 Nano
  whisper.py          speech-to-text: faster-whisper, the fallback
  spelling.py         corrects technical words
  agents/             coding agents: one adapter per program
  brain.py            fast path, LLM, tool calls, spoken confirmation
  console.py          windows that Cipher opens, and may close
  jobs.py             background work that speaks when it finishes
  numbers.py          spoken numbers, durations and percentages
  projects.py         finds the user's projects by spoken name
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

@tool(patterns=[r"flip a coin"],            # optional: matching requests skip the LLM
      examples={"heads or tails": ""})      # optional: {request: argument}, helps the LLM
def flip_coin() -> str:
    """Flip a coin."""              # the LLM reads this to decide when to use it
    return random.choice(["Heads.", "Tails."])
```

Safety rules:

- Never pass model output to a shell. Take a name, look it up in an allowlist, as
  `tools/apps.py` does.
- If misheard speech could do harm, return a `Confirm` instead of acting. Cipher asks the
  question, and runs the action only if your next words are a clear yes, within 30 seconds:

  ```python
  return Confirm("Cancel your timer?", lambda: cancel(timer))
  ```

To let the user dictate something, return an `Ask`. It gets their next words exactly as spoken:

```python
return Ask("What should the note say?", lambda words: save(words))
```

For work that takes a while, call `jobs.start(...)` and return at once. Cipher speaks the job's
result when nobody is talking. `tools/timers.py` uses both.

## Releasing

Versions follow [SemVer](https://semver.org): new skills bump the minor version, fixes bump the patch.

1. Run `uv version --bump minor` (or `patch`).
2. In `CHANGELOG.md`, move the Unreleased entries under the new version and update the links.
3. Commit, tag it `vX.Y.Z`, and push the tag.

## Speed (measured on an i7-8650U, December 2026)

Common requests skip the LLM. For the rest, almost all the wait is the LLM writing its reply at
about 6 tokens per second, so Cipher keeps that short: the LLM calls a tool with a line such as
`/open_app notepad` instead of JSON. What else matters:

- Whisper normally pads every clip to 30 s. Cipher uses a 10 or 20 s window for short requests.
  Do not go lower: at 5 s it loops.
- Between requests, the LLM reads the last turn in advance and stays loaded.
- Four threads, one per physical core, is as fast as more. For Cohere Nano it is faster than more
  threads, and than the integrated graphics.
- Cohere Nano takes about 0.35 s for a 2 s clip and 3.6 s for a 24 s one, so Cipher transcribes long
  speech at each pause instead of at the end.
- Ollama's flash attention made no clear difference, and the Intel UHD 620 was slower than the CPU.

## Why these models

| Model | Correct | Mean for a command |
|---|---|---|
| **qwen3:4b-instruct** | 43/48 | 1.9 s |
| granite4:micro | 41/48 | 1.6 s |
| llama3.2 (3B) | 40/48 | 1.4 s |
| qwen2.5:1.5b-instruct | 30/48 | 0.8 s |
| qwen3:1.7b | 24/48 | 1.2 s |

This compared the models on an early version of the prompt. With the current one,
qwen3:4b-instruct gets 127 of 136 right mid-conversation. Check any change to the prompt, tools
or model with `scripts/bench_llm.py`: small wording changes move accuracy a lot.

Qwen3.5 (2B and 4B) took 16-33 s in an older test because its architecture can only rewind to
saved checkpoints, so Ollama often re-reads the whole system prompt. Re-test it after major
Ollama updates.

Speech, for a sentence of about 5 s (`scripts/bench_speech.py`):

| Engine | Time |
|---|---|
| **Piper medium** | 0.28 s |
| Kokoro fp32 / int8 | 3.8 s / 3.6 s |
| Whisper tiny.en / **base.en** / small.en, with the full 30 s window | 0.6 s / 1.1 s / 3.7 s |

## License

[GPL-3.0-or-later](LICENSE), the same license as Piper. Downloaded models have their own licenses.
