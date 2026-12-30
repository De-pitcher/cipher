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

Point Cipher at a folder where you keep projects. It discovers Git repositories and
folders with common project files such as `package.json`, `pyproject.toml`, `Cargo.toml`,
`go.mod` or `pubspec.yaml`. A new checkout under an existing root needs no configuration.
The defaults include `~\source\repos` and `~\Documents\GitHub`. For other locations,
put the parent folders in `config.local.toml`.

```toml
[projects]
folders = ['D:\work']              # replaces the usual places
max_depth = 8                      # levels below each folder
refresh_seconds = 90               # periodic check, also runs on Windows file changes
exclude = ['archive', '*-backup']  # names, absolute paths or wildcard patterns
sources = []                       # opt in to 'vscode', 'jetbrains', 'claude' or 'codex'
metadata = true                    # set false for discovery by path and marker only

[projects.nicknames]               # optional, for names that are hard to say
shop = 'my-company-storefront-v2'
```

Then try "what projects do I have?" or "open a terminal in shop". If several projects fit,
Cipher keeps your request open. Answer with a detail like "the back end", "the one with
the underscore" or "the second one". Say "pick one" to use the first choice, "different
project" to give a new name or "never mind" to cancel. For longer lists, say "more"
and then the number of the project you want. For technical words, use `words`
under `[stt]`.

### How discovery works

Cipher opens a saved index and refreshes it in the background. The first scan may take
a few seconds. Each refresh checks the folders and reparses metadata only for new or
changed entries. Voice lookups use the last complete snapshot. Cipher rechecks a
selected folder and its project marker before launching an agent or opening a terminal.

- Cipher skips hidden and generated subfolders, dependency trees, linked directories
  and Git worktrees with a `.git` file. Inside a project it looks for members under
  `apps`, `packages`, `services`, `libs`, `modules` and `crates`. The project counts once
  in spoken lists. A member like `Orbit/packages/payments` is searchable as "Orbit payments".
- Optional sources use local workspace records. For example, `sources = ['vscode', 'codex']`
  adds individual projects from those apps. Cipher doesn't read chat transcripts.
  To include a mounted WSL directory, add a path such as
  `'\\wsl.localhost\Ubuntu\home\me\code'` to `folders`.
- Try "how many projects are in the parent directory?" to count immediate project folders
  above the directory where Cipher started. "What do you know about Orbit?" reads the
  project's tags and a short excerpt from its README. "Find projects using Flutter"
  searches the index. After opening a frontend, try "find the backend
  connected to this frontend". Cipher uses names, languages, frameworks and keywords.
  It infers possible connections from local package dependencies, workspace membership,
  Git origin names and shared project names. These are clues and can be ambiguous.

Inspect the inventory without loading speech models or starting an agent.

```powershell
uv run python main.py --inventory list       # visible projects, most recent first
uv run python main.py --inventory members    # every indexed path, including workspace members
uv run python main.py --find "Orbit mobile"  # matching names, sources, tags and paths
uv run python main.py --inventory refresh    # check for changes and print counts
uv run python main.py --inventory clear      # clear the cache while Cipher is closed
```

The local cache in `.cipher/inventory.sqlite3` stores paths, file timestamps, package and
dependency names, Git origin repository names, inferred tags and keywords from manifests
and the first 4 KiB of READMEs. These terms may be private. Cipher doesn't run project code
or store the documents or full remote URLs. Set `metadata = false` to skip content extraction.
Use `exclude` to keep a folder out of future scans. Restart after changing settings.
Clearing the cache leaves conversation memory intact and the next scan rebuilds the index.

### Optional semantic search

Setup installs `all-minilm:22m` alongside the conversation model. For an existing installation
run `ollama pull all-minilm:22m` once. The inventory worker checks the installed model's
capabilities and sends short project descriptions to Ollama on this computer. A filtered
README excerpt can still contain private information. SQLite stores derived vectors alongside
the project index. Only changed entries need new vectors. After changing the embedding model,
restart Cipher to rebuild the vectors. Check status with `--inventory refresh`.

For a description like "the one where I talk to control my computer", Cipher can add a
semantic suggestion to the first two keyword results. Names, scoped follow-ups and framework
filters retain their own matching rules. Missing models and timeouts leave keyword search
available. Set `enabled = false` under `[retrieval]` to turn embedding off, or
`metadata = false` under `[projects]` to disable all project content extraction.

### Conversation and memory

After opening a terminal or starting an agent, say "start Claude on it" or "open a terminal
in the previous project". "Check the other agent" uses the projects of running agents.
If the read-back names the wrong project, say "switch project to shop". Cipher keeps the
dictated task and asks for approval again. Say "never mind" to abandon the request.

Say "remember this project as storefront" to save a nickname, or "forget the nickname
storefront" to remove it. Both require confirmation. The local SQLite file
`.cipher/projects.sqlite3` stores nicknames, paths, dates and counts of confirmed choices.
After two successful launches with the same explicit choice, Cipher can put that project
earlier in the list. It still asks when several projects fit. The file contains no recordings
or task text. Startup removes activity dates older than 30 days. You can ask for "the project
from yesterday" even after a restart. Cipher checks saved names against the current inventory
before using them. To clear saved nicknames, activity and choice counts, close Cipher and
delete that file. Configured nicknames stay intact.

## Speech-to-text

Cipher uses Cohere Transcribe 2 Nano, which runs on the processor and copes well with accents and
noise. If it isn't downloaded, or takes too long on your computer, Cipher says so when it starts and
uses Whisper instead. To choose Whisper yourself, set `model` under `[stt]`.

Cohere can begin decoding a short command while you pause with the key held down. After
release, Cipher checks the full recording and decodes it again if speech continued.
You don't need to wait before releasing the key. Set `preview = false` under `[stt]`
to disable short-command previews. Long dictation still splits at pauses. To measure the
time from key release until text is ready, run `uv run python scripts/bench_latency.py --tail 0`
and repeat with `--tail 0.35`. These use synthesized audio without opening the microphone.

Ask "What can you do?" for a short overview. Give Cipher one action at a time.
If it detects two requests together, it asks you to repeat them separately.

## Coding agents

Cipher can hand a task to [Claude Code](https://code.claude.com/docs), which must be installed and
signed in. It uses the cloud and your account, so it is off until you add this to
`config.local.toml`:

```toml
[agents]
program = "claude"
```

- "Initialize Claude in the current terminal." Cipher asks before opening an interactive
  session without submitting a task. You can also answer a task question with "no task yet".
  "Start Agent Claude" keeps the normal flow that asks for a task.
  If you describe a project instead of naming one of the choices, the local model can
  suggest a match from that list. Check the project and task in the read-back before saying yes.
  The model sees candidate names and short role, language and framework hints.
  For 4 to 12 choices Cipher checks the list in both
  orders and asks you if the answers differ. For larger lists, narrow the choice by
  name or number. You have five minutes to dictate a task after Cipher asks for it.
- "Start Claude on it." Cipher uses the most recent project this session. With no session
  focus, it can use a single open terminal project or ask you which one you mean.
- "Start an agent in shop." Cipher asks for the task, reads it back, and starts after a yes.
- "Have an agent fix the failing test in shop" does it in one go.
  You can include several steps in the task. When the model interprets a launch
  instead of a direct pattern, Cipher asks for the task separately.
- "What is it doing?", "is it done?" and "stop it".

Dictated work runs in a separate terminal. Interactive launches can reuse the most recent
matching PowerShell that Cipher opened. The shell checks for an idle prompt, an empty input
line and the original working directory. If that check fails, Cipher reports the failure.
Set `reuse_shell = false` under `[agents]` to always open a separate window.
Claude Code keeps its own permission settings. The
first time in a project, that window asks whether you trust the folder. Cipher tells you when the
agent needs an answer there, but never answers for you. If you close Cipher, agents keep running.

### Terminals and status

Ask "which terminals are open?", "what was the last terminal you opened?" or "how many
terminals have you opened so far?" Cipher tracks PowerShell and agent consoles that it
started during the current run. An agent in an existing shell counts as one terminal.
An error can end a task while the terminal stays open. "Stop Claude" ends the agent and
leaves a reused shell open. "Close all terminals" also closes agent consoles after approval.
Cipher checks the selected processes again and keeps failed closures available for retry.
It cannot verify a terminal emulator tab kept open by Windows after its process exits.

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
  intent.py           model schema, proposal validation and review rules
  conversation.py     session state and local project memory
  console.py          windows that Cipher opens, and may close
  jobs.py             background work that speaks when it finishes
  numbers.py          spoken numbers, durations and percentages
  discovery.py        finds project folders and workspace members
  metadata.py         extracts local keywords and technology hints
  inventory.py        saves the index and monitors workspace changes
  retrieval.py        optional local embedding search and SQLite vector cache
  resources.py        tracks current and past terminal activity in this session
  shell.py            cooperative handoff at an idle Windows PowerShell prompt
  projects.py         ranks project names, descriptions and related projects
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

Common requests skip the LLM. Both routes propose an intent with named arguments.
For model requests Cipher waits for a complete JSON object and validates its keys, values
and tool signature before dispatch. Inferred volume, brightness and timer changes need
confirmation. Explicit commands such as "volume 30 percent" still run immediately.

- Whisper normally pads every clip to 30 s. Cipher uses a 10 or 20 s window for short requests.
  Do not go lower: at 5 s it loops.
- The LLM warms up in the background. Direct commands can run before it is ready.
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

These numbers were measured with an earlier prompt. To evaluate the current version, run
`uv run python scripts/bench_llm.py`. It checks model proposals without executing tools.
The agent cases score the target project because the model cannot supply task text.

Run `uv run python scripts/bench_dialogue.py --seed 391 --families 50` to test the
conversation manager against 200 generated projects. Change the seed for new names.
The test uses text input, an in-memory inventory and simulated launches. It fails if
a turn needs the model or an agent would launch before confirmation.

Run `uv run python scripts/bench_inventory.py --count 1000` to measure discovery with
real temporary folders. It times the first scan, reopening the cache, two refreshes
and exact name lookups. It checks that changing one README reparses only that project.

### Development measurements, December 30, 2026

| Check | Result | What it measures |
|---|---|---|
| Qwen3 4B Instruct on CPU | 128/136, median command 4.4 s | Model intent and selected argument, before confirmation or execution |
| Generated dialogues, seed 55565, 125 families | 750/750, p95 turn 10.1 ms | Six scripted flows per family, 500 synthetic projects in memory |

The model missed eight cases. It confused file browsing with project listing, missed
Wi-Fi settings, downloads and a battery question, and implied Notepad was available
without opening it. It used an earlier clock reading for a bedtime question, suggested a
timer for a question about midnight and proposed lowering brightness in sunlight.
The timer and brightness proposals now require approval. A valid response can still
misinterpret intent. The benchmark checks the response type for conversational answers,
not their factual accuracy. Neither benchmark measures microphone or speech playback time.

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
