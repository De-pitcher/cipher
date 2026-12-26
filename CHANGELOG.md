# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
