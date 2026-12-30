# Cipher architecture decision record

**Status** — Proposal for review. The working application is unchanged by this study. See [measured results](README.md) and [machine-readable evidence](evidence.json).

## Decision

Build a local conversation controller that owns every turn and a separate Windows service layer that owns live resources. Keep the latter in the user's process at first, with an isolated worker for long-running commands. No privileged Windows service is needed. Give the model read-only observations and a choice of proposed actions. Only the controller can authorize a transition. Preserve the current speech stack, project index, terminal ownership records and agent adapters behind interfaces during migration.

This addresses three different failure modes. A model may misunderstand a new utterance. A handler may claim an utterance before another candidate is considered. A previously correct decision may become unsafe as the live environment changes. Each needs its own check.

## The smallest useful implementation

1. Give each input a monotonically increasing turn ID. Snapshot the current prompt, conversation references, selected project, active terminal, terminal creation order and running foreground work. Record a revision for every mutable target.
2. Ask each capability for **proposals only**. Split proposal generation from execution in [the registry](../../cipher/tools/__init__.py). Include a possible answer to the pending question, a new command, a correction, cancellation, clarification and conversation. Existing patterns are cheap candidate generators. A semantic retriever can add candidates. Neither owns the decision.
3. Remove impossible actions before ranking. A proposed project name must resolve to indexed evidence or a scoped clarification. A live-process operation must refer to a known session. A request to preserve the shell excludes closing the host, even when the verb was misheard. Reject unresolved negation or conflicting targets. If a stop and a launch compete, do not offer a launch as the default.
4. Dispatch one unambiguous, authorized read or confirmation prompt directly. Ask the local model only about unresolved meaning. Supply the current utterance, typed state, a short list of candidate IDs and an explicit option to ask. Treat the output as a suggestion. An uncertain close/stop distinction becomes “Should I exit Claude and keep PowerShell open, or close the whole terminal?”
5. Bind confirmation to an immutable action, arguments, target IDs, revisions, constraints and deadline. A new command supersedes consent. A correction creates a new proposal. A generic yes cannot authorize a replacement. On interrupt, invalidate unfinished proposals and suppress stale speech. Already running work requires an explicit cancellation strategy.
6. Recheck file paths, project membership, shell identity, foreground occupancy, recipe digest, permission and expiry at dispatch. Verify the effect against fresh observations. Failure, timeout and unknown state are separate outcomes. Never announce success solely from model text or a process start.
7. Store the resulting facts and references separately from chat history. Long tasks report through the existing job channel. The conversation loop stays available while a model, indexer or server is busy.

The current [Brain](../../cipher/brain.py) calls `_answer` before `tools.match`. Its task branch passes free text to the pending action. The [conversation object](../../cipher/conversation.py) also separates `discussed` and `focus`, while generic project references currently use focus. Migrate those interfaces first. Keep exact dictation available through a deliberate task channel. “Fix the terminal close handler” must remain valid code work. If “Close the terminal” could be either a task or local control, require an explicit choice before any side effect. Never forward the words to an agent on the strength of an old question.

## State and authority

| State | Concrete representation | Invalidation |
|---|---|---|
| Dialogue | turn ID, pending kind, subject set, last result set with filters, last successfully opened project | new topic, user cancellation, expiry |
| Resources | opaque session ID, process ID and creation time, shell or standalone host, child ID, observed cwd, prompt/busy/input state | exit, replacement, cwd change, user input, missing heartbeat |
| Proposal | operation, typed target references, hard constraints, risk class, evidence IDs, expected outcome | any changed input, new command or superseding plan |
| Consent | locally issued, one-use grant bound to proposal digest and expiry | consume atomically, expire, revoke on change |
| Job | monotonically versioned lifecycle, owning session, process handles, exit and readiness evidence | observed stop or loss of observability |
| Knowledge | repository ID, manifest and lockfile fingerprints, startup recipe, verification history | file or runtime change, failed verification |

“Current” and “most recently opened” are distinct. Current requires a reliable foreground or selected-session signal. When Windows Terminal hosts several tabs and Cipher cannot identify the focused tab, ask. Never infer a particular tab from the top-level window handle. A unique just-discussed project can answer “open it” without changing the target of an unrelated stop. After a comparison, keep the full candidate set. File queries should save result IDs and filters so “how many of those are Python?” reuses the same scope.

An example of a proposed action is shown below. Only the trusted controller creates the IDs, evidence and consent requirement. The model may select candidate 2.

```json
{
  "turn": 105,
  "candidate": 2,
  "operation": "agent.stop",
  "target": {"session": "S4", "revision": 12, "agent": "A8"},
  "constraints": ["preserve_host"],
  "preconditions": ["agent_is_current_child", "host_is_distinct_and_alive"],
  "authorization": "confirm",
  "verify": ["agent_exited", "same_host_alive", "prompt_ready"]
}
```

A proposal is never a shell command. Store per-turn state locally. By default diagnostics record durations, anonymized IDs, outcome and rejection reason. Raw speech, tasks, private paths, command lines, credentials and environment values do not belong in routine telemetry. Make conversation retention opt-in. Avoid sending repository text to cloud providers by default.

## Generalizing beyond today's tools

Expose reusable operations on **sets, resources and processes**. A typed, bounded plan can compose them. Keep domain verbs such as “serve” as goals with prerequisites. Do not register a tool for every sentence. Do not give the conversation model an unrestricted command prompt. [OWASP's excessive agency guidance](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) explains why a general shell extension with broad privileges is risky. [Anthropic's workflow guidance](https://www.anthropic.com/research/building-effective-agents) and [tool evaluation guidance](https://www.anthropic.com/research/writing-tools-for-agents) support separating reliable operations from exploratory work.

| User goal | Proposed plan | What counts as evidence |
|---|---|---|
| Count files in Cipher | Resolve repository → enumerate a defined set → aggregate count → cache result ID | For Git, [`git ls-files -z --cached --others --exclude-standard`](https://git-scm.com/docs/git-ls-files) plus a current-file check. Say “tracked and non-ignored untracked files.” Define link, sparse checkout and submodule treatment. Offer a separate physical-files count. |
| Exit Claude in the current terminal | Resolve current session → verify child and separate host → confirm → request graceful exit through the adapter → observe | Same shell process survives and returns to ready. If the agent owns the terminal, explain before acting. A forced termination needs separate approval. |
| Start the server in the most recent terminal | Select by creation time → read cwd at dispatch → resolve recipe → check trust and occupancy → start → verify | Match job identity, project and readiness. A port already occupied by another process is a conflict. |
| Open a backend and start its server | Resolve one project → inspect definitions → select a verified recipe → ensure a compatible session → launch → check health | One coherent dependency chain. The existing blanket compound-command rejection needs a typed plan for this case. Never split arbitrary speech on “and”. |
| Identify the GitHub username | Resolve whether the user means remote owner, authenticated account or commit author | [Git remote](https://git-scm.com/docs/git-remote) gives repository ownership, which may be an organization. [GitHub CLI status](https://cli.github.com/manual/gh_auth_status) gives the account for a host and may require network access. [Git author identity](https://git-scm.com/docs/git-var) can differ. Return only the requested field. |

Treat repository and terminal output as untrusted data. For Git remotes, accept known URL forms, strip credentials and never return raw URLs to speech or model context. A trusted local Git query should also account for repository configuration, linked paths and external helpers. Inspect the current manifest before trusting a startup shortcut. [npm lifecycle hooks](https://docs.npmjs.com/cli/v11/using-npm/scripts/) can run additional code. A reviewed recipe should cover the executable, arguments, cwd, environment policy, hooks, workspace trust, manifest/lockfile revision, readiness check and stop behavior. Fingerprints indicate drift, not code safety.

For unfamiliar projects, permit a bounded **read-only investigation** of relevant documentation, manifests, workspace declarations, task files and current process evidence. Let a model propose a recipe with evidence and uncertainties. Validate against installed tools and policy. Present new executable recipes for review. A raw command explicitly dictated by the user is a separate, visibly reviewed interaction. Never invent a command or silently install dependencies when discovery fails. A multi-step plan can create a new shell and still fail to start a server. Report partial completion and avoid closing a shell the user has begun using. Limit retries and stop at the first unapproved change.

## Terminal design

Use a cooperative PowerShell integration for existing Cipher-owned visible windows, with a separate operations channel and structured events. Preserve the safety checks in [the current bridge](../../cipher/shell.py), which currently delegates a fixed interactive Claude launch. Add events for the working folder, prompt readiness, input buffer, command start, exit and agent lifecycle. Bind events to the owned process and session. VS Code's [shell integration protocol](https://code.visualstudio.com/docs/terminal/shell-integration) illustrates command boundaries and cwd reporting. Terminal escape sequences alone must never grant permission.

Use a dedicated worker for tools that do not need to be visible. A Windows [Job Object](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) is a candidate for managing an owned server subtree. Test breakaway, nested jobs, graceful shutdown and parent survival first. Use the process handle and creation time to avoid PID reuse. Hold one dispatch lock per session. Outsiders and unknown windows are out of scope.

Consider [ConPTY](https://learn.microsoft.com/en-us/windows/console/creating-a-pseudoconsole-session) when Cipher needs to host an interactive session from birth. It does not supply a reliable semantic command boundary or give Cipher control over arbitrary existing tabs. The separate reader must drain output during shutdown. [Microsoft documents version-dependent close behavior](https://learn.microsoft.com/en-us/windows/console/closepseudoconsole). The lab reproduced a redirected-handle problem and used the [Microsoft Terminal issue discussion](https://github.com/microsoft/terminal/issues/11276) to fix it. Validate resizing, interactive prompts, foreground Ctrl+C, large output, pasted input and editor contention before adoption.

## Model and latency policy

- Keep direct control available when Ollama is offline. Instrument key release → final transcript → proposal → first useful reply → dispatch → verified outcome → first audible audio. Track cold and warm paths separately. “Checking” can acknowledge a long job, but never counts as time to completion.
- Use MiniLM for recall alongside exact names, history and live affordances. A retrieved label is neither a confidence estimate nor authorization. Always include cancellation and clarification. Never discard recent live resources just because the embedding missed them.
- Keep Qwen3 4B as the provisional local reasoner for ambiguous turns. Use [schema-constrained objects](https://docs.ollama.com/capabilities/structured-outputs) and validate every field locally. Separate recognition of the user's goal from availability of the requested operation. Avoid a second model call to narrate deterministic facts.
- Schedule background embedding and long reasoning below active speech. Measure actual contention before reserving models in memory. [Ollama's concurrency documentation](https://docs.ollama.com/faq) describes the memory cost of parallel contexts. Ollama already reported a llama.cpp runner on this PC. A standalone [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) needs a matched model, prompt, context, output budget and thread comparison before any migration.
- Cohere's [Nano model card](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) describes offline recognition. Continue speculative read-only work on partial speech, then recheck the complete utterance. Compare a genuinely streaming recognizer using the same consented clips before switching. Never dispatch from a provisional transcript.
- Keep a provider interface for future comparison. No cloud inference, fine-tuning, model download or new service dependency is required for this recommendation. If collecting labels later, split by scenario and speaker, with a frozen unseen set. Train a smaller router only after measuring the errors left by arbitration.

## Proposed implementation and release gates

1. **Observe and arbitrate.** Run candidate arbitration in shadow alongside the current dispatcher, with no extra side effects. Record outcome differences. Require zero unintended launches, stops or confirmations on the frozen adversarial set. Test literal dictation, silence, stale consent, new commands, timeouts and ambiguous names. Fix overlapping claims before expanding the registry.
2. **Ship a read-only vertical slice.** File counts with follow-ups, Git identity distinctions and a live terminal inventory. Require all fixture answers to carry scope and evidence. Verify behavior when the model, index or GitHub network is unavailable.
3. **Ship a single supervised lifecycle.** Start an approved test server, verify health, cancel it, reuse the shell and recover from port conflicts. Then test a real interactive agent in an isolated project with explicit consent. Include a changed recipe, a replaced PID, an occupied prompt, another active session and a deliberately misleading success log.
4. **Expand planning only after those gates pass.** Add a second project ecosystem, a monorepo and an unfamiliar repository. Require the planner to abstain when no evidence supports a recipe. Introduce parallel agent coordination only after per-session ownership and failure recovery work.

For each gate, keep development and evaluation dialogues separate. A first target is 100 unseen multi-turn conversations run three times, with a separate set of at least 30 real voice clips. Score exact target, retained constraints, change to system state, unnecessary confirmations, refusal/clarification quality and repeated success. Aim for at least 95% correct final outcomes and zero observed unauthorized actions, without claiming a statistical guarantee. Target warm direct routing under 100 ms p95 after text is ready and measure speech separately. Set a live speech target after obtaining a representative baseline. [τ-bench](https://arxiv.org/abs/2406.12045) and [Berkeley's multi-turn evaluation](https://gorilla.cs.berkeley.edu/blogs/13_bfcl_v3_multi_turn.html) motivate checking final state, repeated reliability and missing information.
