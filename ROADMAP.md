# Roadmap

Released work moves to [CHANGELOG.md](CHANGELOG.md). Version numbers are targets, not promises.

## 0.2.0 - Everyday controls

- [ ] Timers that announce when they finish
- [ ] Volume: set, up, down, mute
- [ ] Screen brightness

## 0.3.0 - Files

- [ ] Find files by name in allowed folders (read-only)
- [ ] Open a file that was found
- [ ] Spoken confirmation step for tools that change anything
- [ ] Move and delete files, only behind that confirmation; deletes go to the Recycle Bin

## 0.4.0 - Hands-free

- [ ] Wake word (candidate: openWakeWord), with push-to-talk kept as an option
- [ ] Detect the end of speech automatically

## 0.5.0 - Screen

- [ ] Read text from a screenshot with Windows' built-in OCR
- [ ] Evaluate a small local vision model; expected to be slow on a CPU-only laptop

## Ongoing

- [ ] Re-benchmark Qwen3.5 after major Ollama updates (see the README for why it is slow today)
- [ ] Measure temperature and speed over long sessions

## Principles

- Works offline, with no paid services.
- Model output never reaches a shell. Tools act only on allowlisted targets.
- A new skill is one new file in `cipher/tools/`; the core loop stays unchanged.
