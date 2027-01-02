# Cipher

A local voice control layer for your computer. Hold a key, say what you want, and Cipher does it.

**On Windows** Cipher opens apps and project terminals, sets timers, adjusts volume and
brightness, answers local questions and supervises coding agents and development servers.
Speech, project lookup and language inference run locally. Claude Code, GitHub CLI account
checks and project code can use the network.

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
- Try "Compare Atlas and Beacon", then "Does the first one have a README?", "What
  about the other one?" or "How do you know?" Cipher keeps the two folders together
  for questions, independently of the last project you opened. Ask "What does Atlas
  depend on?" to hear package names or "Is Atlas a dependency?" to look for other
  indexed projects listing its package.
- Cipher uses folder names, entry points, manifests and nearby documentation to infer
  roles such as library, application or SDK demo. A compiled demo with a matching
  project definition and one source candidate in the same bundle can share a listing
  with its source. You can still search for either by name. Matching definitions
  cannot prove that the executable was built from that exact source.

Inspect the inventory without loading speech models or starting an agent.

```powershell
uv run python main.py --inventory list       # visible projects, most recent first
uv run python main.py --inventory members    # every indexed path, including workspace members
uv run python main.py --find "Orbit mobile"  # matching names, sources, tags and paths
uv run python main.py --profile "Orbit"      # classification, evidence and documents
uv run python main.py --inventory refresh    # check for changes and print counts
uv run python main.py --inventory clear      # clear the cache while Cipher is closed
```

The local cache in `.cipher/inventory.sqlite3` stores paths, file timestamps, package and
dependency names, Git origin repository names, inferred tags, selected filenames, hashes
of project definitions, keywords and a filtered extract of up to 225 characters per
project from a manifest or the first 4 KiB of a README. These extracts may be private.
Cipher records the names of selected shared manuals without reading their PDF or Word
contents. It doesn't run project code or save full documents or remote URLs.
Set `metadata = false` to skip content extraction.
Use `exclude` to keep a folder out of future scans. Restart after changing settings.
Clearing the cache leaves conversation memory intact and the next scan rebuilds the index.

### Optional semantic search

Setup installs `all-minilm:22m` alongside the conversation model. For an existing installation
run `ollama pull all-minilm:22m` once. The inventory worker checks the installed model's
capabilities and sends short project descriptions to Ollama on this computer. A filtered
README excerpt can still contain private information. SQLite stores derived vectors alongside
the project index. Only changed entries need new vectors. After changing the embedding model,
restart Cipher to rebuild the vectors. Check status with `--inventory refresh`.

For a description like "the one where I talk to control my computer", Cipher ranks
overlapping terms and a semantic match together. It gives demos and compiled copies
less weight unless the question asks for them. Exact names, scoped follow-ups and
framework filters retain their own matching rules. Missing models and timeouts leave keyword search
available. Set `enabled = false` under `[retrieval]` to turn embedding off, or
`metadata = false` under `[projects]` to disable all project content extraction.

For a slower search option, install `qwen3-embedding:0.6b` in Ollama, then set
`model = "qwen3-embedding:0.6b"` under `[retrieval]` in `config.local.toml`.
Cipher adds a retrieval instruction to queries for that model. MiniLM remains the default.

With `--timings`, Cipher also compares unmatched requests against examples of 22
operations using the locally installed MiniLM. This runs after the reply, when the
microphone is quiet. The `shadow` line shows the model's proposal, three operation
labels and similarity scores. Scores are diagnostic and cannot run commands or
authorize an action. The first comparison builds a small cache of example vectors
in `.cipher/routes-*.npy`. The cache excludes user requests. To disable this
comparison separately, set `shadow = false` under `[routing]` in `config.local.toml`.

### Conversation and memory

### The assistant

With a cloud model, Cipher understands free speech, looks things up and uses the computer:

- "What projects do I have?", "What was the last change in Orion, and which files did it touch?",
  "How does Orion handle payments?", "How are Orion and Orion API related?"
- "Set the volume to 40 and open Spotify", "Skip this song", "Remind me to call Ada in twenty
  minutes", "What's the weather in Lagos?", "Search YouTube for lofi beats", "Open Orion in VS Code"

To set it up, create a key in Google AI Studio, save it as the `GEMINI_API_KEY` environment variable
(never in a file here), and add this to `config.local.toml`. Then start Cipher as usual.

```toml
[cloud]
provider = "gemini"
```

It is off by default, because it sends what you say, the conversation, project names and excerpts of
project files to Google. On the free tier Google may use them to improve its products, and people may
read them.

There is no list of projects to keep. The names of the projects that may be sent go along with every
question. A project stays on your computer if its own `AGENTS.md`,
`CLAUDE.md`, `GEMINI.md`, `.cursorrules` or Copilot instructions say that the code must not be exposed or
shared. So do repositories with the same owner, and those that carry the family's name or mention it in
their README or manifest. The local model answers about these, which can take a minute. Add others with
`private = ["orion"]`. See [sharing.py](cipher/sharing.py). If speech recognition garbles a private
project's name, the question itself can still be sent, but not the project's files.

Reading never changes anything, and files that hold secrets are skipped. Easy things, such as the volume
or opening an app, happen at once. Closing an app, terminals, servers and agents are confirmed first. After
reading something in a turn, Cipher can't also use a control in it, so text in a file can't trigger one.
Ask "What did you open?" and Cipher answers from a record of what it did since it started.
If the Gemini model is busy or over its limit, a second one (`backup`) is tried before the local model.
Weather comes from Open-Meteo, which receives only the city.

Without a cloud model, `--agent` lets the local model look through projects in the same way. Expect 25 to
80 seconds for an answer on a laptop without a graphics card.

Try “How many files are in Cipher?”, “And the Python ones?”, then “How many
are TypeScript files?” Each new file type uses the original count. “Of those”
narrows the current selection. Follow up immediately, or name the project again
to refresh the count. A new subject invalidates the old selection.

After starting or checking one server or agent, “Stop it” asks you to confirm
the named job. Cipher leaves its PowerShell host open when it can verify a
separate host. If a question was pending, “Stop it” cancels the question.
When several jobs are active, name the job instead.

For indirect requests such as “I’d like 40 percent brightness” or “Notify me in
ten minutes”, Cipher reads the value back before acting. Use one explicit value.
An ambiguous sign, range or fraction can require clarification.

When a command verb sounds close to a supported one, Cipher can read back a correction
for confirmation. A named project must have a unique exact match. Decline with "no"
or repeat the full command. Recovery never proposes a close or a dictated assignment.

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

### A second opinion from Gemini

With the [cloud model](#the-assistant) set up, Gemini can also transcribe what you say. It knows the names
of your projects that may be sent, and your technical words. It is off by default, because it sends
recordings of your voice to Google. On the free tier Google may use them, and people may listen to them.

```toml
[cloud]
provider = "gemini"
speech = true
```

Your computer always transcribes first. The recording is sent only if that text could be sent too, so it stays
here when it is heard as being about a restricted project. If the name of one is misheard, Cipher
can't tell, and the recording can still be sent. Exact commands, answers to a question, tasks for an agent
and speech longer than 30 seconds are never sent. If Gemini fails or takes longer than 5 seconds, Cipher uses
the local text. Each request also counts towards your Gemini limit.

You may not need it. Cipher already tells the cloud model the names of your projects, so it can usually work out a
misheard one from the text alone, without a recording. On 25 sentences read by one person, Gemini got 8% of words
wrong and the local engine 16%, but it added 3.5 seconds to each question.
To see whether it helps with your voice, record the sentences and compare:

```powershell
uv run python scripts/bench_ears.py record    # nothing is sent
uv run python scripts/bench_ears.py compare   # sends the recordings
```

### Speed

Cohere can begin decoding a short command while you pause with the key held down. After
release, Cipher checks the full recording and decodes it again if speech continued.
You don't need to wait before releasing the key. Set `preview = false` under `[stt]`
to disable short-command previews. Long dictation still splits at pauses. To measure the
time from key release until text is ready, run `uv run python scripts/bench_latency.py --tail 0`
and repeat with `--tail 0.35`. These use synthesized audio without opening the microphone.
For a live measurement, run `uv run python main.py --timings`. It shows time from
key release to text, whether a preview was used, the response route, the time from text
to the first reply and the time spent in the chat model. Text input with
`--text --mute --timings` skips the microphone and speaker. Commands still run.

Pressing the hotkey again interrupts local generation, including while the model
is preparing its first token. The new recording supersedes queued older requests.
Actions that already started are not undone. If the beginning sounds clipped,
Cipher can ask for confirmation or a repeat. Wait until a confirmation finishes
playing before answering. If a "yes" sounds clipped, Cipher asks the question again.
A second clipped "yes" is enough for small things such as opening or closing an app.
Anything bigger needs a clear one. An interrupted read-back cannot approve a change. The microphone remains push-to-talk only.

The local model has a 15-second reply deadline and a 5-second deadline for
choosing from a list. Adjust `timeout_seconds` and `choice_timeout_seconds`
under `[llm]` if your machine needs longer. Chat and operation lookup use
Ollama at `127.0.0.1:11434`.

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

If Cipher is waiting for a project or coding assignment, you can ask about terminal
status or request a close. The new request takes over. Say "literal task" before a
coding assignment that could itself sound like a command. Cipher reads back the task
for approval. "Yes, without a task" can approve an interactive launch. It cannot
approve sending an assignment.

"Exit Claude from the current terminal" requires a distinct parent PowerShell
process. Cipher asks before terminating the agent process tree and checks that the
host process survived. This can interrupt unsaved work. If Claude owns its entire
console, Cipher declines the request to keep the shell open.

### Files and Git identity

- "How many files are in the shop project?" followed by "How many of those are
  Python?" filters the same in-memory count. A fresh count rescans the project.
  Git projects include existing tracked files and non-ignored untracked files.
  Other folders skip hidden directories and common build and dependency folders.
  Both modes respect configured exclusions, skip links and stop above 100,000 files.
- "Who owns the origin in shop?" reads the GitHub owner from that repository's
  origin. This can be an organization. "What's my Git author in shop?" checks
  the Git author name. "What's my GitHub CLI login?" checks the active account
  using `gh auth status`, which can contact GitHub. Ambiguous wording triggers a
  clarification. Cipher keeps raw remote URLs and account results out of model history.

### Development servers

Try "Open shop backend and start the server" or "Run the server in the most
recent terminal." Cipher uses the indexed project and a matching Cipher-owned
PowerShell. With multiple windows, "most recent" means creation order.
Cipher asks which project you mean if it cannot determine the current window.

Cipher previews the project, command and terminal before execution. Approve
only projects you trust. Startup scripts, hooks and build steps run with your
permissions. The available launch commands come from local project files.

| Project evidence | Startup command |
| --- | --- |
| npm project with a supported script | First of `npm run dev`, `npm run start:dev`, `npm run serve`, `npm run start` |
| Django `manage.py` and local Windows `.venv` | `python manage.py runserver --noreload` |
| One web SDK project | `dotnet run --no-restore --project` with the discovered project file |

Cipher rechecks the startup configuration, terminal and idle prompt. If the
configuration changed since the shell opened, open a fresh terminal. Cipher
doesn't install missing dependencies or send generated commands to PowerShell.
Other package managers and arbitrary shell commands are unsupported.

"Is the server running?" checks for a reachable TCP listener owned by that
process tree. A listening port alone says nothing about application health.
"Stop the server" asks before terminating the managed process tree and checks
that PowerShell survived. Detached processes and sessions from earlier runs
are outside this supervision.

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
  controller.py       decides whether a turn answers, replaces or interrupts a request
  workspace.py        file counts and Git identity observations
  servers.py          startup commands, process tracking and TCP verification
  intent.py           model schema, proposal validation and review rules
  recovery.py         proposes corrections for noisy command verbs
  conversation.py     session state and local project memory
  console.py          windows that Cipher opens, and may close
  jobs.py             background work that speaks when it finishes
  numbers.py          spoken numbers, durations and percentages
  discovery.py        finds project folders and workspace members
  metadata.py         extracts local keywords and technology hints
  profiles.py         classifies projects and records supporting files
  knowledge.py        resolves project comparisons and factual follow-ups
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

Common requests skip the LLM. Some indirect requests let the model select one
predefined operation by number or abstain. For general model requests Cipher
waits for a complete JSON object and validates its keys, values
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

The specialist benchmark uses synthetic data and skips models that are absent locally.

```powershell
uv run python scripts/bench_specialists.py search all-minilm:22m qwen3-embedding:0.6b
uv run python scripts/bench_specialists.py routing qwen3:4b-instruct qwen2.5-coder:1.5b
uv run python scripts/bench_specialists.py profiles qwen2.5-coder:7b qwen2.5-coder:1.5b
```

Across 15 queries and eight synthetic project descriptions, MiniLM ranked the expected
project first 13 times at a median 53 ms per query. Qwen3 Embedding did so 15 times
at 309 ms. A separate forced-choice test of difficult dialogue turns scored 8/15 for
Qwen3 4B Instruct and 6/15 for Qwen2.5 Coder 1.5B. The 7B and 1.5B coding models
selected the intended purpose sentence in 3/6 and 2/6 cases. These small tests guide
model selection. They do not measure the accuracy of the full assistant.

On six synthesized commands, the median delay after key release was 455 ms with
immediate release and 191 ms with 350 ms of extra trailing silence. All six transcripts
matched the whole-clip baseline in both runs. The second figure excludes that extra pause.

| Check | Result | What it measures |
|---|---|---|
| Qwen3 4B Instruct on CPU | 128/136, median command 4.4 s | Model intent and selected argument, before confirmation or execution |
| Generated dialogues, seed 55565, 125 families | 750/750, p95 turn 6.7 ms | Six scripted flows per family, 500 synthetic projects in memory |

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
