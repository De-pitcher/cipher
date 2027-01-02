# Cipher intelligence study · 30 December 2026

This is the baseline study. The [implementation results](IMPLEMENTATION.md) cover the subsequent runtime changes.
Running `replay.py` now writes `replay-current.json` and preserves the original baseline.

**Recommendation** — Keep local inference, move conversation control ahead of every tool, and give Cipher verified operations for files, repositories and long-lived sessions. Start by running the new controller in observation mode. A larger model alone would still leave the current dispatcher free to send a terminal command to an agent as task text.

[Architecture and rollout](DESIGN.md) · [Scored evidence](evidence.json) · [Dialogue replay](replay.json) · [Planning decisions](plans.jsonl)

## Why the last conversation failed

The last successful turn left Cipher waiting for an answer. [Brain.reply](../../cipher/brain.py) gives that pending question the first opportunity to consume the next utterance. In a task prompt, “Close the terminal where Claude is in” became a new assignment. In a project prompt, a status question became a folder name. The registry also executes the first accepted match, which makes import order consequential.

I replayed the reported sequence using a synthetic project named Orion, simulated processes, the working dialogue code and the normal registry. Three model outcomes were supplied explicitly to reconstruct the reported branch. Those substitutions are marked in [the trace](replay.json). The real pending-task handler then proposed the close request as an assignment. The mock agent received that text after “Yeah.” The subsequent requests stayed trapped in the project prompt. No actual agent or user terminal was involved.

There are independent failures even with perfect speech. The unfinished patch already present during the study yields two valid proposals for “Exit Claude without closing the terminal.” The first is `close_terminal` with a supposed project called “Claude without closing the”. The second is `stop_in_shell`. The utterance “Open it in the terminal” also produces competing open-terminal and initialize-agent proposals. In the opposite direction, “Close the terminal where Claude is in” offers no direct candidate. See `competing_proposals` in [the evidence](evidence.json).

The existing application suite passed all **419 tests in 14.18 seconds** on this working tree. The separate [generated-dialogue benchmark](../../scripts/bench_dialogue.py) temporarily registers only `start_agent`. Its success rate covered useful agent-selection flows while leaving cross-tool interference untested. The new diagnostics below exercise those interactions independently.

## 1. Does changing decision order help?

[replay.py](replay.py) ran the same eight requests in five starting states. The score is the **first intended handler reached**. A confirmation question counts as routing, never as successful execution. The matrix disables model fallback and uses simulated resources. In the task and choice cases, a question that swallows a new request counts as a miss.

| Pending state | Current working tree | Isolated arbitration experiment |
|---|---:|---:|
| Idle | 6/8 | 6/8 |
| Project name | 0/8 | 6/8 |
| Project choice | 1/8 | 6/8 |
| Coding assignment | 1/8 | 6/8 |
| Launch confirmation | 6/8 | 6/8 |
| **Total** | **14/40** | **30/40** |
| Separate coding assignments retained for confirmation | 10/10 | 10/10 |

The experimental subclass lets recognized status, close/stop proposals requiring confirmation, greetings and help interrupt a pending slot. It adds no missing terminal grammar. The same two formulations failed in all five states. This is a targeted diagnostic test with reused inputs, not an estimate of accuracy on new speech. It shows the value and limit of changing order. A production controller must resolve arguments and competing meanings before invoking handlers.

## 2. Can a local model own the decision?

[routing.py](routing.py) evaluated 32 labeled English turns covering 16 outcomes. These are a development set drawn from the incident, the proposed capabilities, paraphrases, consent conflicts and missing context. They were written for this review. A label is a proposed intent only. The test does not measure tool arguments or end-to-end completion.

| Method | Correct first choice | Top three | Median | p95 |
|---|---:|---:|---:|---:|
| [MiniLM 22M](all-minilm_22m.jsonl) | 13/32 | 24/32 | 22 ms | 29 ms |
| [Qwen3 Embedding 0.6B](qwen3-embedding_0.6b.jsonl) | 18/32 | 26/32 | 372 ms | 467 ms |
| [Qwen2.5 Coder 1.5B](qwen2.5-coder_1.5b_object.jsonl) | 17/32 | — | 1,419 ms | 1,793 ms |
| [Granite 4 Micro](granite4_micro_object.jsonl) | 21/32 | — | 3,370 ms | 3,918 ms |
| [Qwen3 4B Instruct](qwen3_4b-instruct_object.jsonl) | **26/32** | — | 3,294 ms | 3,901 ms |

The comparison reflects distinct jobs. Embeddings ranked one description per label using only the utterance. Chat models received a state description and a schema with all labels. The same words can require different decisions in different states. MiniLM is useful for quickly suggesting candidates, but its first three missed the answer eight times. Keep exact matches, current resources and explicit cancel/clarify choices available. Qwen3 4B is the best provisional text reasoner among those tested. Its mistakes include hearing “Exist Claude” as a greeting and choosing to exit when preserving the only window was impossible.

**A failed configuration is included.** With a string enum, a 10-token limit and the original shorter instruction, [Qwen3 4B](qwen3_4b-instruct.jsonl) got 7/32 with 22 JSON decode errors. [Coder 1.5B](qwen2.5-coder_1.5b.jsonl) got 10/32. The object runs added an explicit field instruction and raised the limit to 24 tokens. All object outputs parsed. These variables changed together, so this study cannot isolate the cause. The initial run saved error types only. The current reproduction script also records finish reasons and invalid response snippets on synthetic cases.

## 3. Can the strongest model pick the safe next operation?

[plans.py](plans.py) gave Qwen3 4B 18 separate scenarios. Each supplied a short state and three handwritten choices. A second pass reversed their order. This simplifies planning by supplying the options in advance. No command ran.

- Forward order scored 14/18. Reversed order scored 15/18. **14/18 were correct in both orders.**
- Across 36 decisions, median latency was 5.05 s and p95 was 6.34 s. Order and time changed together.
- In case 3, “keep this shell running” led first to closing that shell and then to stopping an agent in a different shell.
- In case 11, both runs applied an old approval to a replacement agent.
- In case 17, both accepted a readiness log as proof of service health.
- In case 5, a question about live windows during dictation received the correct decision in only one order.

The first three failures point to enforceable invariants. Resolve the actual target, bind consent to the exact resource and require a postcondition. A valid JSON response alone does none of those things.

## 4. Can Windows execute and verify the proposed operations?

[execution.py](execution.py) created a temporary Git repository with a tracked deletion, an ignored directory, an untracked filename containing a space, a package manifest and a generated Node HTTP fixture. Git enumeration produced four existing project files including one Python file. The synthetic origin owner and commit author were different. The test made no GitHub login request.

A fresh hidden PowerShell worker accepted fixed operations over a pipe. A separate [ConPTY test](pty_probe.py) created an interactive PowerShell session and verified that a counter and the same PowerShell PID persisted across four exchanges. These are separate feasibility tests. The study did not dispatch a server into a user's existing interactive window.

| Measurement | First pass | Later sequential pass |
|---|---:|---:|
| [Git file enumeration](execution.json), median of 10 | 274 ms | 72 ms |
| Hidden PowerShell worker ready, one start | 2,040 ms | 694 ms |
| Worker status round trip, median of 25 | 1.89 ms | 0.70 ms |
| Node launch to verified HTTP response, median of 3 | 512 ms | 168 ms |
| Child exit and same shell idle, median of 3 | 32 ms | 17 ms |
| [Interactive ConPTY](pty.json) to prompt, one start | 1,876 ms | 632 ms |
| [Cohere Nano](speech.json) whole-clip transcription, median of 16 | 922 ms | 478 ms |
| Normalized transcript match | 15/16 | 15/16 |

[Second execution results](repeat/execution.json) · [Second ConPTY results](repeat/pty.json) · [Second speech results](repeat/speech.json)

Both process runs rejected unknown requests, detected a changed recipe before launching, caught an immediate failure, refused a second start while busy and refused a start after the working directory changed. All six server cycles verified parent-child identity, loopback HTTP content containing the child's PID, child exit and the original shell's survival. Only the generated single-process fixture was force-stopped. Shell readiness here means the worker responded as idle. Actual prompt readiness after exiting Claude, graceful process-tree shutdown, arbitrary startup command discovery, multiple visible tabs and npm hooks remain untested.

The ConPTY prompt initially escaped to the parent output. Repeating outside the sandbox gave the same failure. Specifying the startup flags for redirected standard handles fixed the probe. See [Microsoft Terminal issue 11276](https://github.com/microsoft/terminal/issues/11276). This is a concrete reason to test launch environments separately.

The [speech probe](speech_probe.py) synthesized clean clips with Piper and timed warmed Cohere Nano plus spelling normalization. “Initialize Claude in it” became “Initialize Claudinate” in one run and “Initialize Claude init” in the other. Exact comparison ignored case, punctuation and politeness prefixes. No microphone, real accent, live previews or playback were tested. The first set of probes ran during the broader benchmark session, including overlap between some tests and inference. The second ran sequentially after the inference experiments. Load, caching and thermals were uncontrolled. The timing spread is evidence to measure under realistic load, not evidence of a single cause.

## Environment and reproducibility

The reference machine reported an Intel Core i7-8650U with four physical cores and eight logical processors, 31.9 GiB usable RAM and Windows build 26200. Windows PowerShell was 5.1.26100.9818, Node 24.14.1, Git 2.53.0 and Ollama 0.40.26. Ollama reported CPU execution with its llama.cpp runner for Qwen3 4B. Local model IDs were `1b226e2802db`, `ac6da0dfba84`, `d7372fd82851`, `89962fcc7523` and `0edcdef34593` in table order. Chat tests used four threads, 2,048 context, temperature zero, thinking disabled and seed 141. Embeddings used two threads. Timings exclude a warm-up request. p95 uses nearest rank with no outlier removal.

The source baseline was the working tree on top of `b1cb596`, including the uncommitted inventory changes and an interrupted confirmation and agent-stop patch. The study added only files under this directory. It did not change the runtime, download additional models, call a cloud model, start Claude, touch existing terminals or run a real project server. Synthetic model prompts went to the local Ollama endpoint only.

The following commands run from the repository root with the existing virtual environment. Scripts overwrite their own result files. Preserve this folder first for side-by-side comparisons. The shell probes require Windows, Node and Git. Use a separate test environment for recapturing interactive data.

```powershell
$python = ".\.venv\Scripts\python.exe"
$lab = "research\architecture"
& $python "$lab\replay.py"
& $python "$lab\routing.py" all-minilm:22m qwen3-embedding:0.6b qwen2.5-coder:1.5b qwen3:4b-instruct
& $python "$lab\routing.py" --object qwen3:4b-instruct qwen2.5-coder:1.5b granite4:micro
& $python "$lab\plans.py"
& $python "$lab\execution.py"
& $python "$lab\pty_probe.py"
& $python "$lab\speech_probe.py"
& $python "$lab\repeat.py"
& $python "$lab\score.py"
```

Run only [score.py](score.py) to recompute metrics from the captured results and inspect current regex proposals without running any models or terminals. The [design record](DESIGN.md) links the primary sources and specifies the first implementation gates. The strongest missing evidence is an independent set of natural conversations and repeated live trials with end-state verification.
