# Conversation and workspace implementation · 30 December 2026

The [original study](README.md) used the earlier working tree on top of `b1cb596`.
This report covers the subsequent changes on the same Windows laptop. The new
controller runs in the application. This is an unreleased development build.

## What changed

1. [The controller](../../cipher/controller.py) collects candidate operations before
   the pending question receives the transcript. The current prompt type, the
   requested effect and constraints such as keeping a shell open determine which
   proposals survive. A control request can interrupt an assignment. Prefixing
   the words with “literal task” keeps a command-shaped assignment intact.
2. [The brain](../../cipher/brain.py) routes common requests without inference.
   For some indirect requests, the model can return an index into a list of
   operations or abstain. The general parser still handles other wording.
   An index never counts as consent. Approval binds a proposed action to its
   arguments, selected resources and expiry. Confirmed operations recheck
   relevant live state before acting.
3. [Workspace observations](../../cipher/workspace.py) separate local counts,
   origin ownership, author names and the active GitHub CLI login. Filters
   operate on a prior count by suffix. A failed rescan invalidates the old set.
4. [Server startup](../../cipher/tools/service.py) combines project resolution,
   shell selection, a discovered command, confirmation and startup verification.
   The [PowerShell bridge](../../cipher/shell.py) accepts fixed operation IDs.
   The project code itself runs with the user's privileges. An approved startup
   script can change files, access the network or run other programs.

## Measurements

| Exercise | Observations |
| --- | --- |
| Regression suite | 513 passed in 22.44 s |
| [Interrupt replay](replay-current.json) | 40/40 correct operations across five prompt states, 10/10 coding tasks retained, p95 0.60 ms for the interruption turns |
| Generated project selection | 750/750 scripted dialogues across 500 synthetic project names, 3,625 turns, median 0.4 ms, p95 5.0 ms |
| File count on this project | 117.5 ms for the Git scan and 1.5 ms for the Python subset in one run |
| Real project preview | The requested backend resolved to its npm development script. Confirmation was cancelled. Preview took 27.2 ms. |
| Existing PowerShell | 354 ms from approval to confirmed process launch, 1.09 s from approval to a verified listener |
| Fresh PowerShell | 1.10 s from approval to confirmed launch, 1.85 s from approval to a verified listener |

These are text and process timings. They exclude recording, transcription, playback
and the time a person spends deciding. The generated benchmark uses a memory
inventory and simulated agent launches. All tools can propose, with an execution
guard allowing only the simulated launch flow. It tests varied names against
six dialogue templates. It does not measure unconstrained speech understanding.

The [baseline replay](replay.json) scored 14/40 and the initial arbitration experiment
scored 30/40. The new replay keeps the same 40 inputs. The expected operation for
“Exit Claude from the current terminal” now explicitly requires shell preservation.
The replay uses mock processes and scripted model substitutions where needed.
It checks that no interruption starts an agent or closes a terminal before approval.
In the full incident trace, one interactive agent starts. No closing instruction
becomes a coding assignment. The final state contains no live agents or terminals.

### Indirect wording

Two runs of the [selector exercise](../../scripts/bench_choices.py) with
`qwen3:4b-instruct` scored 9/10 each. Median inference was 2.58 s and 2.01 s.
Both runs include the first request, which took 18.47 s and 12.77 s respectively.
The same question caused both misses. “Which owner is upstream under on the
origin URL?” produced an abstention. The expected label was the origin owner.
Upstream and origin can refer to different remotes. “Who owns the origin in
shop?” uses the direct Git lookup. Three unrelated questions correctly produced
no workspace operation. This is a small development set of synthetic requests,
with simulated session counts and no execution. It includes cases from the
earlier study and cannot establish production accuracy.

### Process verification

The first fresh-shell run failed before the prompt became available. The bridge
now waits for registration before publishing any operation and uses a separate
deadline for the idle prompt. Both startup modes then passed multiple times.
The table shows the last pair of runs. In another run after the change the fresh
shell took 4.39 s from approval to a verified listener. Startup costs vary with load.

The Windows fixture replaces the visible console with a private ConPTY,
uses the production bootstrap in a profile-free PowerShell and runs a generated
offline npm project. The fresh mode submits approval while the fixture shell
is initializing. The existing mode also verifies refusal with a nonempty input
buffer and after changing directories. The draft expression survives intact.
Both modes verify the HTTP response names a live descendant of the approved
process, terminate that tree, and execute four marker commands under the same
PowerShell PID. Production status checks a reachable owned TCP listener.
Only the fixture checks an HTTP response.

### Follow-up after live voice testing

The first shell probe checked whether commands worked after stopping a process.
It missed a display failure. Windows PowerShell with PSReadLine 2.0 redrew the
prompt on row zero, above the output. The default [InvokePrompt implementation](https://github.com/PowerShell/PSReadLine/blob/v2.0.0/PSReadLine/ReadLine.cs#L905-L936)
uses the saved input row. Cipher now supplies the current row after the child
exits and finishes any partial output line. It restores the title and exits
an agent's alternate screen before asking PSReadLine to redraw.

The expanded fixture records the row, title and invocation number of each new
prompt. It terminates a disposable full-screen Node process through the same
handoff used by interactive agents. A unique prompt number avoids mistaking old
screen contents for a fresh prompt. In the scrolling case, the fixture writes
80 lines into 40 rows. The next two prompts both appeared on the bottom row
and all four subsequent commands succeeded. The fixture never starts Claude.

## Reproduction

From the repository root, run the following with the project environment.
The selector exercise needs Ollama and the configured model. The two service
exercises need Windows PowerShell, Node and npm. They use temporary folders.
The Git tests use disposable repositories. The real-project observations above
are machine-specific and are excluded from these scripts.

```powershell
uv run python -m pytest -q
uv run python research/architecture/replay.py
uv run python scripts/bench_dialogue.py --seed 55565 --families 125
uv run python scripts/bench_choices.py
uv run python scripts/bench_service.py
uv run python scripts/bench_service.py --fresh
uv run python scripts/bench_service.py --scroll
```

## Remaining verification

Use the [30-turn microphone checklist](VOICE_TESTS.md) for a first live pass.

- No live microphone, actual Claude session, GitHub account lookup or user project
  startup was used. Agent lifecycle and authenticated identity tests use doubles.
- Django and .NET command discovery has fixture coverage. Only the npm stack
  ran end to end. Detached services and terminals opened outside this session
  remain outside supervision.
- The [release gates](DESIGN.md) for unseen conversations, representative speech,
  other project layouts and real agent recovery remain open. Arbitrary command
  generation and general multi-step planning remain outside this build.
