# Roadmap

**Goal:** control your computer by voice, including starting and supervising AI agents that do
the heavy work.

> "Open a terminal in cipher and have an agent fix the failing timer test."
> "What is the agent doing?" ... "Cipher: it finished. Two files changed, tests pass."

Cipher is the voice layer, not another agent. A small local model understands the request and
picks one action; established agents and Windows itself carry it out.

Released work moves to [CHANGELOG.md](CHANGELOG.md). Version numbers are targets, not promises.

## 0.3.0 - Agents by voice

- [x] Known projects: every git repository in the folders listed in the config, with optional nicknames
- [x] List projects, and open and close terminals in them
- [ ] Start a coding agent there with a dictated task, after reading the task back
- [ ] One adapter per agent CLI, starting with Claude Code
- [ ] "What is it doing?", "stop it", and a spoken summary when it finishes
- [x] Vocabulary hints for technical words; project names are matched by sound instead

## 0.4.0 - Desktop control

- [ ] Say which windows are open, and switch, minimize, arrange and close them
- [ ] Dictate text into the active window
- [ ] Press buttons and menus by name through Windows UI Automation

## 0.5.0 - Browser

- [ ] Open sites and search the web by voice
- [ ] Switch, open and close tabs, read a page aloud and follow links
- [ ] Anything that submits, buys or sends is read back and confirmed first

## 0.6.0 - Files

- [ ] Find and open files in allowed folders
- [ ] Move and delete files, only with confirmation; deletes go to the Recycle Bin

## 0.7.0 - Hands-free

- [ ] Wake word (candidate: openWakeWord), with push-to-talk kept as an option
- [ ] Detect the end of speech automatically

## Later

- [ ] Routines: one phrase that runs several approved actions
- [ ] Read the screen with Windows' built-in OCR, then evaluate a small vision model
- [ ] macOS and Linux, by moving OS-specific tools behind a common interface

## Ongoing

- [ ] Re-benchmark Qwen3.5 after major Ollama updates (see the README for why it is slow today)
- [ ] Measure temperature and speed over long sessions

## Principles

- **The core is offline and free.** Agents that use the cloud are optional and off by default.
- **Misheard speech must be harmless.** Anything that changes files, spends money or is hard to
  undo is read back and confirmed first.
- **Model output never reaches a shell.** Tools act only on allowlisted targets. A dictated task
  is passed to an agent as data, never as part of a command line.
- **Agents keep their own permission prompts.** Cipher never turns them off.
- **Agent output is only read aloud.** It can never trigger a Cipher action.
- **A new skill is one new file** in `cipher/tools/`; the core loop stays small.
