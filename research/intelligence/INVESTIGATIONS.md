# Read-only workspace investigations

## Decision

`--investigate` was removed in favour of a model that looks things up itself (`cipher/explore.py`).
On fresh phrasings the fixed rules answered 214 of 288 supported cases, below the 95% target, and
couldn't understand unfamiliar questions.

This page is kept as a record. The scripts that import `cipher.investigation` or `cipher.evidence`
need commit `3014bed`.

[Interactive results and failure browser](dashboard.html) ·
[Regression and speech results](workspace_results.json) ·
[Fresh answers and misses](challenge_results.json) · [Agreement study](agreement.json)

## How a question reaches an answer

1. The planner extracts the requested facts, named projects, references, language
   filters and comparison direction. A turn can combine two observations across
   up to two projects. The conversation holds four recent project identifiers for
   up to eight turns, separate from the current file selection and pending approvals.
   Scope is session-local. An unclear pair prompts for both names.
2. A complete read-only plan can proceed despite a warning about the first 20 ms
   of speech. It discards an older confirmation. A clipped yes cannot grant
   permission. Free dictation stays outside this route.
3. Project availability is checked before reading and before publishing. Each
   project gets a fresh evidence object. Multiple projections within a turn share
   reads. Counts cover the same Git or filesystem inventory as ordinary file counts.
   Recognized language suffixes are listed in [evidence.py](../../cipher/evidence.py).
   Tests and declarations count. Markup, data and shell scripts do not. File
   frequency is a proxy for language use. It doesn't measure lines or complexity.
4. Git runs fixed arguments for folder-scoped status and the latest commit.
   Status counts staged, unstaged, untracked and conflicted paths separately.
   One file can be both staged and unstaged. Renames are counted as delete and add.
   Submodules are ignored. The reference is the checkout, not a search for the
   speaker's most recent authored commit. A commit title is untrusted local text
   that may be read aloud. It never enters model history or a shell.
5. Startup inspection uses the existing npm, Django and .NET recipe resolver.
   A package script is selected from supported names in the manifest. The model
   cannot supply a command, script body, argument or working directory. For npm
   the preflight checks local manifest files for recognized direct dependencies.
   Hoisted or linked dependencies may look absent. It cannot verify versions,
   environment settings, ports or external services. It never reads secrets to
   diagnose missing configuration. An actual server start follows the separate
   existing approval flow and revalidates the launch recipe.
6. An eligible unmatched question can reach the configured local chat model for
   an integer menu choice. Cipher asks the user to confirm its interpretation
   before checking. A timeout, decline or unknown choice cannot run an investigation.
   The trained embedding classifiers below are offline comparisons only.

This is a bounded query planner with lexical rules and a model fallback. It has
no open-ended shell interpreter. The investigation flag adds a path to the
existing assistant and does not convert ordinary desktop controls into a sandbox.

## Replay of the reported sequence

A Windows text replay used the live Git worktrees and a restricted catalog of
Cipher and neighboring private projects. It ran the five preceding count turns,
including the noisy project name, then the six questions. The original onset
warning was forced for questions 1, 5 and 6. Chat generation was disabled.
These are single observations of text-to-answer time with the other experiments
idle. They exclude transcription, playback and indexing. File totals change
with development. A separate run under load reached 1,078 ms on the comparison.

| Question | Observed answer or evidence | Time |
|---|---|---:|
| Main language | 488 TypeScript files and 81 JavaScript files in the backend | 214 ms |
| More source files | 569 recognized source files versus 109 in Cipher | 292 ms |
| Last work in Cipher | Latest folder commit plus staged, unstaged and untracked status | 160 ms |
| Backend startup blockers | Found npm and 66 declared local packages, stated runtime limits | 23 ms |
| Changes since commit | One unstaged path and five untracked paths in the backend at replay time | 97 ms |
| Startup instructions | Verified `npm run dev` without launching | 9 ms |

The recent-work answer is partial evidence. It cannot identify unfinished work
from editor history. A successful static check does not establish that a server
will start. No real microphone, agent session or server launch was used here.

## Performance and generalization

The [first run](workspace_first.json) missed 16 of 600 supported cases across
two phrasing patterns. The revised planner passed all 600 and declined the 120
routing controls. These are combinatorial regression checks. The controls reuse
20 phrases six times and check eligibility for the new route only. The supported
set covers 144 current-project turns, 144 named projects, 72 combinations,
120 named comparisons and 120 comparisons by reference. Registry calls are
blocked. Git, package recipes and inventories are fixtures. No model rescues a
miss. Tests also exercise real disposable Git repositories, recipe drift, clipped
and interrupted approvals, missing evidence and cancellation.

The selector benchmark used 24 supported and 12 unsupported questions. Chat models
saw the same six operations and an abstention option. MiniLM chose the nearest
example from a small prototype set. All models were installed locally. These are
warm single-query latencies, excluding model loading and subsequent checks.

| Selector | Supported | Declined out of scope | Median | p95 |
|---|---:|---:|---:|---:|
| MiniLM 22M | 16/24 | 2/12 | 24 ms | 30 ms |
| Qwen 2.5 Coder 1.5B | 5/24 | 9/12 | 508 ms | 600 ms |
| Qwen3 4B Instruct | 16/24 | 11/12 | 1,344 ms | 1,579 ms |
| Qwen 2.5 7B Instruct | 15/24 | 9/12 | 2,367 ms | 2,852 ms |

A separate [72-phrase set](transfer.py) gave 51 correct decisions for the first
fast router and 54 for Qwen3 4B. After reviewing misses, the revised fast router
matched 64. This last figure is a regression score. The benchmark supplied raw
text. The running assistant cleans it and uses a different generation budget.
In a three-question live suggestion smoke test using simulated project facts,
the installed model suggested a Git check for “Is my local checkout pristine?”
in 0.76 seconds and declined two other cases. The Git read happened only after
a yes. A late or clipped answer is tested separately.

### Fresh phrasing challenge

The final fast planner was then evaluated on [48 additional templates](challenge.py)
with six different project labels, plus 12 distinct unsupported inputs. Each
supported case starts with a different recent project. Half carry an onset warning.
The result checks route, requested evidence, project name, no pending question
and no transfer of a simulated malicious commit title into model history.
A request for clarification is a miss here. The same author wrote the tests
and implementation. Repeated templates are correlated and these numbers do
not estimate general-population accuracy.

| Category | Answered correctly |
|---|---:|
| Languages | 34/48 |
| Source files | 30/48 |
| Git changes | 36/48 |
| Recent activity | 36/48 |
| Readiness | 36/48 |
| Startup instructions | 42/48 |
| All supported | 214/288 |
| Unsupported requests declined by the new planner | 8/12 |

It can still give an adjacent answer when asked about memory requirements,
hours worked, running a benchmark or searching source files for a comment.
A better next experiment would explicitly check whether the available evidence
can answer the requested measure before speaking. Keep these misses as regression
cases and collect an independent set of questions before enabling this by default.

### Can specialists cover the gap?

Ridge classifiers were fitted separately on normalized embeddings of the earlier
108 phrases. Neither fit used a challenge label. Only classification is measured,
with no inference about project choice or command permission.

| Encoder | Correct operation | Declined out of scope | Median embedding | p95 |
|---|---:|---:|---:|---:|
| MiniLM | 228/288 | 5/12 | 34 ms | 55 ms |
| Qwen3 Embedding 0.6B | 203/288 | 10/12 | 196 ms | 271 ms |

An exploratory analysis after seeing both results found agreement on 177 proposed
operations, including three errors. Two were unsupported requests. A simulation
that assumed confirmation of every agreed suggestion when the fast planner had
no plan recovered 40 more complete answers, for 254/288 (88.2%). This is an
optimistic post-hoc estimate. It skips the cost of confirmation, eligibility
checks and the consequences of a wrong suggestion. It still misses the target.
Neither classifier is authorized to act.

## Learned router

A router built on two local embedding models was also tried. On 300 supported and 201 unsupported
questions, written before tuning, it answered 88% of the supported ones, compared with 47% for the fixed
rules. It wrongly answered 9 unsupported ones. Both targets were missed, so it was never released.

## Speech

[70 clips](plan_audio.jsonl) came from Piper and Cohere Nano with a single
synthetic voice. The same decoded text was rescored after normalizing split
project roles. Each condition has eight questions and six controls. Clean,
10 dB noise, 1.17× speed and a 20 ms simulated key sound gave 32/32 matching
operation labels. The prior repeat policy flagged six questions with noise
and six with the key sound. Only one of eight questions still matched after
removing the first 300 ms. None of the 30 control clips mapped to a new
investigation. These checks test recognition of the topic, not full answers.
They cannot show that a clipped command retained its original meaning.

## Reproduce from the repository root

The first three commands reuse stored local measurements and run simulations.
The last command rebuilds the dashboard after any new runs.

```powershell
uv run python research/intelligence/probe_workspace.py
uv run python research/intelligence/challenge.py
uv run python research/intelligence/agreement.py
uv run python research/intelligence/dashboard.py
```

To regenerate the underlying model measurements first, run these commands.
They overwrite the corresponding study outputs. Use the installed Ollama
models, Piper voice and Cohere Nano assets. No downloads are initiated.

```powershell
uv run python research/intelligence/probe_plans.py
uv run python research/intelligence/transfer.py
uv run python research/intelligence/probe_audio.py
uv run python research/intelligence/learned.py
```

Run the unit and integration suite with `uv run python -m pytest -q`.
The saved first-pass scores describe earlier working trees. They are retained
for comparison, not regenerated from the current source.
