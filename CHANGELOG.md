# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixes from the first voice session

- Keep the question when a "yes" sounds clipped, and ask it again. Small actions accept a second clipped "yes",
  others need a clear one. Noise or music at the start of a recording no longer counts as a lost word.
- Accept a "yes" that repeats the request, such as "Yes, close Spotify", and name the app when asking.
- Try a busy Gemini model once more, then a second one (`backup` under `[cloud]`), before the local model takes over.
- Keep a record of what Cipher did since it started, and answer questions such as "What did you open?" from it.

### Misheard names

- Tell the cloud model the names of the projects it may see and the words in `[stt]`, so it can work out which one
  was misheard. A misheard project is read back before it is opened.
- Never claim that something was done when it wasn't, or read out the model's reasoning.
- Say so when a project has no commits. An empty result led to made-up ones.
- Fix: keep packages inside a restricted project on this computer too.
- Add `speech = true` under `[cloud]`, off by default, to have Gemini transcribe open questions. The local
  transcript decides first whether a recording may be sent, and is used if Gemini fails.
- Add `scripts/bench_ears.py` to compare both on your own voice.

### Agent mode

- Add `--agent`: the local model looks through projects, files, Git history and running
  apps until it can answer, then speaks in its own words. It can compare two projects,
  find the code that answers a question and follow up on earlier answers.
- Lookups only read, and files that hold secrets are skipped. A computer control can be
  proposed only before anything was read, and goes through the usual confirmation.
- Don't speak an answer about a project or this computer until something was looked up.
- Add an optional Gemini model, off by default. When it is set up it handles everything that isn't a
  simple command, and `--agent` isn't needed.
- Projects whose own rules say the code must not be exposed stay with the local model, along with their
  sister repositories. There is no list to keep.
- Add media keys, reminders, weather, websites, web search, screenshots, screen lock, closing apps and
  opening projects in VS Code or File Explorer. `open_app` now finds everything in the Start menu.
- Several easy requests can be made at once. Every turn is part of one conversation, so corrections
  and "tell me more" work.

- Remove `--investigate`. The model now looks things up itself and understands wording that fixed rules missed.
- Keep failed turns out of the chat history. The chat model repeated an earlier
  "please repeat that" as if it were an answer.

### Speech priority and contextual requests

- Cancel local inference and stale recordings on a new push-to-talk gesture.
  Check for a missed first word and invalidate interrupted confirmations.
- Preserve source and filtered file counts separately. Resolve a recent server
  or agent before asking for approval to stop it.
- Check raw numeric text before punctuation cleanup. Read back indirect requests
  for levels and timers. Reject invented project names in model output.
- Speed up fuzzy project lookup in catalogs of at least 1,000 entries.
  Compare MiniLM suggestions in the background with `--timings`.

### Conversation control and workspace operations

- Restore the PowerShell prompt below child output, including after a full-screen
  agent exits. Keep terminal history and restore the original window title.
- Prefer exact spoken project labels during disambiguation. Resolve simple SSH
  aliases locally for GitHub owner questions and reuse the last file count for
  spoken follow-ups. Ask for clarification if the requested scope changes.

- Recognize a new status or control request during project selection or task dictation.
  Keep an explicit literal dictation channel and check qualified launch approvals.
- Offer a short list of operations to local inference for indirect workspace questions.
  Recheck the selected process and its role when the user confirms an action.
- Count project files, filter a prior count and distinguish a Git author, GitHub
  repository owner and active GitHub CLI account.
- Preview and approve development server startup from local project evidence.
  Verify listening ports and stop a managed server while preserving PowerShell.

### Project understanding and command recovery

- Hear a likely correction for a misheard command verb and approve it before execution.
- Search by purpose, compare projects and ask about documentation, entry points and dependencies.
  Cipher uses cached evidence and distinguishes a folder's README from a shared one.
- Review local classification evidence with `--profile`. The inventory now caches short filtered
  purpose extracts. It groups matched compiled demos with their sources in recent project lists.
- Inspect transcription and response delays with `--timings`. Added a local specialist benchmark
  and optional Qwen3 Embedding support alongside the default MiniLM search.

### Terminal sessions, interactive agents and latency

- PowerShell and coding agents share one terminal registry. Ask for live counts and the
  last terminal. Confirmed closes recheck the processes and retain failed closures for retry.
- Initialize Claude without dictating a task, including at an idle, unchanged PowerShell
  prompt opened by Cipher. A failed task and an exited process have separate statuses.
- Correct a pending launch, ask about the current shell or say "no task yet" during dictation.
- Ask for a count of projects in the parent folder or hear an indexed project's description.
  MiniLM can supplement keyword matches with a local semantic suggestion.
- Warm Qwen in the background, skip unused speech timestamps and prepare short transcriptions
  during pauses. Added a synthetic speech latency benchmark.

### Project discovery and search

- Cipher discovers Git repositories and projects with common manifests under workspace roots.
  Spoken lists group nested packages and apps under their parent. Individual members remain searchable.
- A local SQLite inventory refreshes in the background, watches for Windows file changes and
  reuses unchanged metadata. Configure exclusions, depth and optional editor or agent sources.
- Find projects by role, framework, language or keywords, and look for projects related to
  the current one. Repeated confirmed choices can change the order of suggestions.
- Inspect or clear the cache with `--inventory` and search it with `--find`. Added a filesystem
  benchmark and tests for discovery, privacy, refreshes and conversational selection.

### Conversation and project context

- Cipher validates one structured intent at a time. Only a person can supply an agent task
  or confirm an action. Inferred changes to device settings and timers get a read-back.
- Refer to the current project, a previous project, yesterday's projects or another running
  agent. Say "switch project to shop" during a launch to correct the target.
- Say "remember this project as storefront" to save a local nickname after confirmation.
- Added generated conversation tests and updated the local model benchmark for structured output.

### Fixed

- When several projects sound alike, Cipher remembers the choices and your original
  request. You can answer with a qualifier or number. Dots in spoken initials no longer
  split a project name into a name and an unintended agent task.
- "Start Agent Claude" asks for a project. "Start Claude on it" can use the single
  project open in Cipher's terminals. Common mishearings of Claude work in these requests.
- Asking "what can you do?" gets a short spoken answer. Cipher rejects command lists,
  mixed prose and commands, and incomplete command templates before acting.
- When the model selects a project, Cipher asks you to dictate the task. Only your words
  go into the task read-back.
- Confirmations such as "yeah, close" and "yes, stop it" must match the pending action.
- When Cipher detects multiple requests, it asks for one at a time. A dictated coding task
  can still contain multiple steps.

### Added

- Cipher starts turning long speech into text while you are still talking, so there is less to wait
  for at the end.
- Technical words from the config are spelled right even if they are heard as "graph QL" or "py test".
- If a project's name is badly misheard when starting an agent, Cipher guesses the closest one and
  says so in the read-back.

### Changed

- Speech-to-text uses Cohere Transcribe 2 Nano, which copes much better with accents and noise.
  Whisper takes over if it is missing or too slow. Run `scripts/setup.ps1` again to download it
  (528 MB).
- More misheard commands work, such as "stopped agent" for "stop the agent".

## [0.3.0] - 2026-12-26

### Added

- Known projects: Cipher finds every git repository in the folders you list, so new ones need no
  setup. Part of a name or a slightly misheard one is enough, and nicknames are optional.
- Open a terminal in a known project, and close the ones Cipher opened, after a confirmation.
- "What projects do I have?" lists them, most recent first.
- Vocabulary hints: technical words listed in the config are recognized more reliably.
- Start a coding agent by voice. Cipher reads the task back and waits for a yes, then opens Claude
  Code in its own window. Off by default: set `program` under `[agents]`.
- Cipher says when an agent needs you, and reads a short summary when it finishes. "What is it
  doing?" and "stop it" work too.
- Tools can ask for dictated words, which reach them exactly as spoken.
- Private settings in `config.local.toml`, which git ignores.

### Fixed

- Reading out a long question no longer uses up the 30 seconds for answering it.
- A command that the LLM didn't get to finish is no longer run.

## [0.2.1] - 2026-12-26

### Fixed

- After a few quick commands, the LLM would say it had opened an app or set a timer without doing
  it. The conversation history now shows it the commands that ran instead of the spoken replies.

### Changed

- Requests that need the LLM are much faster: it calls tools with a short line instead of JSON.
- Speech-to-text is several times faster on short requests, by not padding them to 30 seconds.
- The LLM reads each finished turn in advance, and stays loaded while Cipher runs.
- More phrasings skip the LLM, such as "make it louder" and "remind me in ten minutes".
- Tools can give the LLM example requests.
- The LLM benchmark has 110 requests, asked mid-conversation.

## [0.2.0] - 2026-12-25

### Added

- Spoken confirmation: a tool can ask before it acts, and only a clear "yes" from the user within
  30 seconds lets it go ahead.
- Background jobs that speak when they finish, without talking over the user or a reply.
- Timers: set, check and cancel, with several at once. Cancelling asks for confirmation.
- Volume: set, raise, lower, mute and check.
- Screen brightness: set, raise, lower and check, on built-in screens.
- GPL-3.0-or-later license.

### Changed

- The fast path keeps numbers such as "1.5" intact, and tries the other tools when the first match
  can't handle a request.
- Project goal and roadmap: from voice assistant to voice control layer for the desktop and AI agents.

## [0.1.0] - 2026-12-25

### Added

- Push-to-talk loop: hold a key, speak, and hear a spoken reply. Pressing the key again interrupts it.
- Offline speech-to-text with faster-whisper (`base.en`).
- Local LLM with tool calling through Ollama (`qwen3:4b-instruct`).
- Fast path that runs common commands without the LLM.
- Offline text-to-speech with Piper, or optionally Kokoro.
- Tools: open allowlisted apps, system information, and date and time.
- Automatic loading of tools from `cipher/tools/`.
- Text mode (`--text`) and silent mode (`--mute`).
- Setup script, and speech and LLM benchmarks.

[Unreleased]: https://github.com/De-pitcher/cipher/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/De-pitcher/cipher/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/De-pitcher/cipher/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/De-pitcher/cipher/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/De-pitcher/cipher/releases/tag/v0.1.0
