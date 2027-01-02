# Roadmap

**Goal:** control your computer by voice, including starting and supervising AI agents that do
the heavy work.

> "Open a terminal in cipher and have an agent fix the failing timer test."
> "What is the agent doing?" ... "Cipher: it finished. Two files changed, tests pass."

Cipher coordinates local tools and coding agents. A conversation controller combines
spoken requests, model suggestions and verified workspace state before execution.

Released work moves to [CHANGELOG.md](CHANGELOG.md). Version numbers are targets, not promises.

## 0.3.1 - Voice reliability

- [x] Transcribe while listening, improve technical vocabulary and handle common mishearings
- [x] Read back the project and dictated task, reject multiple commands and require clear approval
- [ ] Verify with a fresh microphone session and a real coding task

## 0.3.2 - Conversation and project context

- [x] Route recognized commands and model proposals through the same intent validation
- [x] Keep the original request through project selection, corrections and task dictation
- [x] Resolve references using project names, active sessions and recent activity
- [x] Save user-confirmed nicknames locally and recheck their targets
- [x] Benchmark the local model separately from generated multi-turn conversations
- [ ] Evaluate live response time and remaining model errors before release

## 0.3.3 - Project discovery

- [x] Discover Git and manifest-based projects under configured roots, with depth limits and exclusions
- [x] Group workspace members, keep them searchable and support optional editor and agent workspace records
- [x] Persist a local index, monitor Windows changes and refresh metadata only for changed entries
- [x] Inspect, refresh and clear the inventory from the command line
- [x] Benchmark discovery and lookup on a temporary filesystem with 1,000 projects
- [ ] Verify optional sources with live editor workspaces and a mounted WSL folder

## 0.3.4 - Project selection

- [x] Search package names, README keywords, languages, frameworks and project roles locally
- [x] Infer related projects from workspace membership, dependencies, Git origins and names
- [x] Give the local model a shortlist with role and technology hints for ambiguous descriptions
- [x] Reorder suggestions using repeated confirmed choices and keep alternatives available
- [ ] Evaluate descriptions spoken into a microphone and compare retrieval with local embeddings
      when an embedding model is available

## 0.3.5 - Terminal ownership

- [x] Track shells and agent terminals together, including failed tasks with live processes
- [x] Verify closure, retain failed attempts and report session totals from observed state

## 0.3.6 - Interactive sessions and corrections

- [x] Support interactive Claude launches with no submitted task and explicit confirmation
- [x] Reuse an idle, unchanged PowerShell prompt owned by Cipher
- [x] Distinguish corrections, cancellations and terminal questions from dictated assignments
- [ ] Verify real Claude interaction and permission prompts in the reused shell

## 0.3.7 - Semantic project retrieval

- [x] Add local MiniLM search, persistent vector reuse and lexical fallback
- [x] Answer parent directory and project description questions from the inventory

## 0.3.8 - Model selection and response time

- [x] Separate direct operations, local semantic search and structured language model inference
- [x] Check embedding capabilities, warm models in the background and preview short utterances
- [x] Measure key-release latency using synthetic audio and compare the transcripts
- [ ] Measure end-to-end latency and recognition quality in a fresh microphone session

## 0.3.9 - Project understanding and command recovery

- [x] Measure time from key release to text and from text to first reply. Confirm likely misheard verbs.
- [x] Link compiled SDK demos to a unique source within the same bundle using project definitions.
- [x] Cache project purpose extracts, classification evidence and document names during background indexing.
- [x] Rank descriptive searches by independent terms and local semantic similarity. Preserve explicit names.
- [x] Keep comparison subjects and search results available for scoped factual follow-ups.
- [x] Compare local specialists for search, routing and selecting purpose sentences.
- [ ] Validate latency and recovery on live speech and collect more ambiguous project queries.

## 0.4.0 - Conversation control and supervised execution

- [x] Arbitrate new requests while a question is pending and retain explicit literal dictation.
- [x] Keep scoped file counts, Git identity distinctions and terminal references across turns.
- [x] Preview an indexed project's startup command and require approval before execution.
- [x] Verify a disposable npm process and listener in Windows PowerShell, stop it and reuse the shell.
- [x] Log MiniLM suggestions without acting on them.
- [x] Let the local model look through projects, files and Git history to answer, behind `--agent`.
- [x] Offer an optional cloud model that answers and acts, and respects each project's own rules.
- [ ] Make local agent mode fast enough for conversation, then make it the default.
- [x] Offer Gemini as a second opinion on what was said, for speech that may leave the computer.
- [x] Work out misheard project names from the text, which is faster than a second transcript.
- [ ] Validate live microphone sessions, additional application stacks and agent lifecycle failures.
- [ ] Benchmark unseen conversations with ambiguous targets before adding more multi-step plans.

### Findings from the first live voice session (2027-01-01)

Volume, opening and closing apps, opening a project and a reminder worked. These did not, most disruptive first:

- [x] **A clear "Yes" is rejected as clipped.** It happened twice in a row, and each time the request had to start
      again. Ask for the "yes" again and keep the question, and check whether the clipping test suits short words.
- [x] **A busy cloud model makes Cipher very slow.** One 503 error hands everything to the local model for a minute.
      Replies took 17 to 66 seconds. Try again once first, rest for less time, and say so sooner.
- [x] **Cipher doesn't know what it did.** "How many applications did you open?" failed, and it denied opening Spotify
      after opening it. Keep a log of the actions it ran, and answer from that.
- [ ] **Playing music isn't understood without the cloud model.** "Play the current music on Spotify" should press
      the play key at once. Only shorter forms such as "play the music" match today.
- [x] **Unclear and repeated confirmations.** "Did you want me to close app?" doesn't name the app, and a yes that
      repeats the request ("Yes, close VS Code") is asked about again.
- [ ] **Closing an app is slow.** "Close Spotify" took 1.6 to 4.4 seconds before the question. Match it directly,
      as opening an app already is.
- [ ] **A yes or no question gets a list.** "Is Spotify open now?" named every open app.
- [ ] **VS Code writes its log into Cipher's window** when Cipher opens it. Discard that output.
- [ ] **Misheard command words.** "Open Cipher in VS Code" was heard as "Open SciPhone VS Code".

See the [implementation measurements](research/architecture/IMPLEMENTATION.md).

## Later - Agents that talk to each other

> "Connect the agent in the app with the one in the backend, and have them agree on the login API."

- [ ] Connect two running agents by voice: the same CLI in two sessions, or two different CLIs
- [ ] A small MCP server inside Cipher that gives connected agents tools to send, read and wait for messages
- [ ] Deliver a message while the other agent is working, and wake it when it is idle. First check what
      each CLI offers: Claude Code sessions can already message each other
- [ ] Hear the conversation as it happens, or a summary, and join in, pause or end it by voice
- [ ] Limits on messages and time, so two agents can't keep each other busy forever
- [ ] Choose the agent by name: "start Codex in the backend"
- [ ] Adapters, in this order. Each must also start, report, ask for approval and stop like Claude Code:
  - [ ] Codex: its hooks are close to Claude Code's, but the user has to review and trust them once
  - [ ] OpenCode: through its local server instead of hooks
  - [ ] Antigravity CLI, which replaced Gemini CLI: through its hooks, which run a command instead of
        calling an address. They have no event for "needs approval", so first find another way to know

## 0.5.0 - Desktop control

- [x] Say which apps are open, close one after confirmation and open anything in the Start menu
- [x] Control media playback, take a screenshot, lock the screen and set spoken reminders
- [x] Open a project in Visual Studio Code or File Explorer
- [ ] Switch to, minimize and arrange windows, and tell apart several windows of one app
- [ ] Dictate text into the active window
- [ ] Press buttons and menus by name through Windows UI Automation

## 0.6.0 - Browser

- [x] Open sites and search Google, YouTube or Maps by voice, through the cloud model
- [ ] Switch, open and close tabs, read a page aloud and follow links
- [ ] Anything that submits, buys or sends is read back and confirmed first

## 0.7.0 - Files

- [ ] Find and open files in allowed folders
- [ ] Move and delete files, only with confirmation; deletes go to the Recycle Bin

## 0.8.0 - Hands-free

- [ ] Wake word (candidate: openWakeWord), with push-to-talk kept as an option
- [ ] Detect the end of speech automatically

## Later - Operate any app

> "Play my workout playlist on Spotify." "Pause the video in the browser and open my email in a new tab."

Opening an app is not enough. Cipher should use apps the way a person does, including ones that are already open. Start
this once the versions above are finished. It builds on 0.5.0 and 0.6.0.

- [ ] One way to describe what an app can do, so that adding an app doesn't change the core loop. Use an app's own
      interface when it has one, then Windows UI Automation, and reading the screen last
- [ ] Any open app: bring it to the front, minimize, arrange or close it, and choose between its windows
- [ ] Any media player: say what is playing and control that player, not only whichever one answers the media keys.
      Look at Windows' media session interface first
- [ ] Spotify: search for a song, artist, album or playlist and play it, list and start the user's own playlists, queue
      a song, shuffle and repeat. First check what its API allows: controlling playback needs a Premium account, and
      signing in must keep the token out of this repository
- [ ] The browser: list, switch, open and close tabs, play or pause a video, search inside a site, follow links and fill
      in fields. Compare a small browser extension with UI Automation
- [ ] Other apps: press buttons and menus and type into fields by name, and say what is on the screen
- [ ] Requests with several steps: show the plan, run one step at a time, check that each worked and stop when one fails
- [ ] Safety: reading an app or a page can't trigger an action by itself. Anything that sends, buys, posts or deletes
      is read back first. Never type into password or payment fields
- [ ] Measure it: a fixed list of everyday tasks for each app, with success rate and time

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
- **Agent output never triggers a Cipher action.** It is only read aloud, or passed to another agent
  that the user connected it to.
- **A new skill is one new file** in `cipher/tools/`; the core loop stays small.
