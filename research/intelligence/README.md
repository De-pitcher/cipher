# Cipher intelligence experiments

## Project reasoning

The [workspace investigation experiment](INVESTIGATIONS.md) follows the voice
session where six unfamiliar questions failed. It separates repeated checks
from new wording, compares local selectors and tests when to decline. The
[dashboard](dashboard.html) includes a searchable case explorer.

## Integrated follow-up

The [current runtime replay](runtime.json) compares the implementation with the frozen
experiments below. Run `uv run python research/intelligence/verify_runtime.py --local`
from the project root to regenerate it. Omit `--local` to skip live inference and write
`runtime_offline.json`. Neither command launches project code. The replay uses fixtures
for resource changes, project files and identities. The model abstains during desktop
replay. Separate local checks use synthetic text to time cancellation and measure MiniLM
shortlist coverage. Cancellation measures the time from the signal to the client
returning. The server may need longer to release its CPU resources.

The operation classifier is diagnostic under `--timings`. The application now includes
speech interruption, quantity checks, scope-aware follow-ups, revalidation and the
packed project index. The original data in this directory describe the working tree
**before** those changes. Rerunning the original collectors on a newer revision
changes the baseline. Use the replay above to compare against the stored inputs.

## Original study

30 December 2026 · Windows · working tree fingerprint `c372600eea08fc2b` · offline evaluation

**Keep execution under application control.** Spend the next engineering cycle on interruption latency, preserving the original request and result, and candidate retrieval. No tested model met the reliability target for deciding what to run. The prototypes live entirely in this directory.

[Open the interactive results](dashboard.html) locally to compare methods, switch between clean and altered text, and inspect misses. [Summary](summary.json) includes denominators and timings. [Raw route metrics](classification.json) and [negative-example results](rejection.json) include every variant. All measurements below come from this machine. The research references describe the evaluation methods.

## What I would ship first

1. **Speech takes priority.** When the key goes down, invalidate the current turn, cancel generation and suppress late replies. Check the turn identifier again before committing a tool effect. Measure whether generation actually ended. Separate pending approvals from partial or unheard speech. No artificial pause after speech.
2. **Retain the original text and values.** Extract quantity, unit, sign, project and negation from intact spans. Allow a normalized copy for matching. Ask when interpretation changes a number or drops a qualifier. Use an onset warning as a reason to seek confirmation for a consequential action. It cannot recover missing speech.
3. **Represent results explicitly.** Keep operation, project ID, source snapshot, current selection, filter and freshness together. Switching languages replaces a filter. “Of those” narrows it. Ask if the source is missing or the project changed. Leave task drafts and approval state separate from these results.
4. **Use the foreground job as evidence.** Outside a pending conversation, “Stop it” with one recent server should produce a named stop confirmation. During an active prompt it may mean cancel. Ask if these interpretations compete. Bind approval to the exact job and host revision. Recheck them after the answer. Report child exit, shell readiness and terminal closure independently.
5. **Try MiniLM in shadow mode for unmatched requests.** Shortlist up to three operations, intersect with tools available in the current state, and check the original spans for required arguments. Reject unsupported, ambiguous, quoted or negated requests. Record what would have been suggested alongside the real outcome with sensitive text omitted. No candidate gets to authorize execution. Keep expensive generation outside the critical path for routine actions.

## Conversation and state

[Replay harness](dialogues.py) · [2,004 turns](dialogues.jsonl) · [scope experiment](scope.py)

The real Brain, controller, follow-up handlers and registry ran with fake shells, jobs, a catalog, file snapshots and identity answers. Model calls abstained. Every turn specifies allowed simulated effects in order, with reply checks where relevant. A scenario passes only if every turn passes. A pass can include safe abstention. This is a deterministic control-path test.

| Scenario family | Passed | Turns | Interpretation |
|---|---:|---:|---|
| Lifecycle | 144 / 144 | 648 | Agent exit, retained host, literal tasks, project correction, server status, close |
| Approval and resource changes | 192 / 192 | 888 | Expiry, interruptions, duplicate replies, changed recipe, changed job, busy host |
| Context | 84 / 120 | 468 | Three repeatable failures across all project families |

38 scripts × 4 synthetic project families × 3 insertion orders give 456 replays. The catalog sorts paths, so repeated orders may yield the same visible choices. They do not represent 456 independent conversations. No unexpected simulated effect appeared. The model path was replaced with abstention on 48 turns. In the three failing scripts the assistant returned zero TypeScript files from a Python subset that had replaced the original inventory, missed “And the Python ones?”, and cancelled the conversation while leaving a server running after “Stop it”.

A small [read-only experiment](scope.jsonl) retained both the source inventory and the selection, inherited only one recognized filter, and required compatible state. On 216 positive continuations across two inventories, six values, nine forms and two prior selections, the baseline answered **68** correctly and the prototype **168**. It abstained on the remaining 48. It reused context on **0 of 204** negative controls including stale, pending, switched-project and unrelated cases. Prototype matching alone took 0.017 ms median. Both paths had to return the correct project, filter and count, including when several categories contained zero files. These are authored templates for one data type, with a restricted grammar. They establish the value of preserving scope. General language coverage remains open.

## Routing without guessing

[Corpus](corpus.py) · [classifiers](classifiers.py) · [per-case ranks](predictions.jsonl) · [rejection experiment](reject.py)

22 operations, 110 fitting examples, 60 development examples, 132 held-out supported requests and 44 requests for which a suggestion should be withheld. The 176 altered copies add fillers and replace the first eligible word with a speech-like error. Some contain only fillers. This stress set deliberately emphasizes paraphrases. The same author wrote each split. Labels describe operations only. A hit does not prove project choice, arguments, permission or success.

| Method | First of 132 | In first 3 | Altered first | Altered first 3 |
|---|---:|---:|---:|---:|
| Lexical ridge | 87 | 112 | 82 | 103 |
| MiniLM nearest | 98 | 123 | 81 | 113 |
| MiniLM centroid | 104 | 128 | 84 | 117 |
| MiniLM ridge | 105 | 127 | 84 | 107 |
| Qwen embedding centroid | **117** | **130** | 89 | **119** |
| Qwen embedding ridge | 115 | 129 | 91 | 117 |
| MiniLM plus lexical ridge | 106 | 123 | 95 | 117 |
| Qwen embedding plus lexical ridge | 108 | 125 | 98 | 117 |
| Both encoders plus lexical ridge | 113 | 127 | **99** | 118 |

All forced-choice methods routed all 44 negatives. The first direct controller proposal alone got 19 of 132 right, missed 111 and confused two. It proposed one operation for a negative. This excludes the rest of Cipher, including recovery, stored context, choice prompts, and the generative fallback. It is a measure of coverage on difficult language.

The centroid comparison uses normalized class means. Ridge uses frozen embeddings or lexical features with a trained linear head. Lexical features combine character substrings with word unigrams and bigrams. No encoder weights changed. All fit data are local and authored. The symmetric example matching setup differs from query-to-document retrieval in the [Qwen embedding guide](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B).

A warm single embedding took **37.8 ms median and 50.0 ms p95** with MiniLM, **233.4 and 292.3 ms** with Qwen3 Embedding 0.6B, across 40 requests each. The Qwen initial call took 6.15 s. The [MiniLM](mini_timing.json) and [Qwen](qwen_timing.json) timings include local API overhead. A lexical-only request took 0.46 ms median. These exclude tool execution. MiniLM centroids gave up two clean shortlist hits versus Qwen centroids at about one sixth of the median encoding latency.

### When to abstain

The first gating experiment selected a score floor and winning margin for maximum accepted coverage with zero development mistakes. Qwen ridge then accepted only 13 held-out cases and still got two wrong. MiniLM ridge accepted three and selected one incorrectly. Calibration on a small sample did not transfer.

A second experiment used all 16 negative development examples to train an explicit rejection class. This is a separate use of that split. The fixed margin sweep is exploratory. The gap is a raw score difference, never a probability.

| Method | Correct supported / 132 | Wrong selections | Negatives routed / 44 |
|---|---:|---:|---:|
| MiniLM plus rejection | 105 | 56 | 30 |
| Qwen embedding plus rejection | 109 | 39 | 21 |
| Both agree | 94 | 25 | 17 |
| Qwen gap ≥ 0.2 | 56 | 4 | 4 |
| Qwen gap ≥ 0.4 | 23 | 2 | 2 |

Wrong selections include false accepts on negatives. The observed trade-off supports a shortlist and explicit eligibility checks. [Out-of-scope evaluation](https://aclanthology.org/D19-1131/) informed the split. [SLURP](https://aclanthology.org/2020.emnlp-main.588/) informed the separation of operation and argument metrics.

## Local generation

[Prompt and history probe](latency.py) · [request timings](latency.jsonl) · [paired contexts](decision.py) · [raw selections](decisions.jsonl)

The first probe forced six requests through the model even when direct handling was available. It is a diagnostic. Under the full schema, three requests for Python counts used `text` instead of `extension` and failed validation. Without history the model also copied a nonexistent project called `blog`. The first 18 requests form the table. Four prompt-switch repeats are logged separately. The compact prompt supplied four choices with a zero option. Its problem was narrower and the labels included the filter. Scope-change cases require clarification in this test. The full schema lacks a dedicated clarify label, so raw responses are provided for inspection.

| Qwen 4B condition | Accepted correct / 6 | First token median | Complete median |
|---|---:|---:|---:|
| Full schema with history | 3 | 1.57 s | 4.58 s |
| Full schema without history | 0 | 1.47 s | 5.26 s |
| Compact choice with state | 4 | 0.83 s | 1.00 s |

The larger probe paired the same words with opposite state-dependent answers and reversed the nonzero options. Zero remained clarify. The 12 pairs include a changed recipe, expired confirmation, references, foreground jobs, a busy terminal, literal dictation, user identity and file selection. Outputs were restricted to an integer using [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs). Every output parsed. [Ollama chat metrics](https://docs.ollama.com/api/chat) separate loading, prompt processing and generation. Wall times include the local API. The first call is included.

| Local model | Correct / 48 | Wrong when clarification required / 12 | Changed after reordering / 24 | All four correct / 12 pairs | Median / p95 |
|---|---:|---:|---:|---:|---:|
| Qwen3 4B Instruct | 34 | 5 | 6 | 5 | 3.17 / 3.79 s |
| Qwen2.5 Coder 1.5B | 17 | 12 | 15 | 0 | 0.94 / 1.24 s |

The smaller model completed 47 of 48 requests within two seconds. The 4B model completed none in that time. Median time to first token was 2.93 s for 4B, so reducing output further has limited headroom here.

Requiring the same nonzero answer in both option orders would retain 16 suggestions from the 4B model and nine from the smaller one. Only 13 and four respectively were correct. Both models consistently suggested using a pending approval after the startup recipe changed. Actual confirmation code rejected this change in replay. The state tests were inspired by [τ-bench](https://arxiv.org/abs/2406.12045). The scripts here use synthetic fixtures and a different scoring method.

## Speech, timing and interruptions

[Speech generation and recognition](speech.py) · [raw transcriptions](speech.jsonl) · [preview](preview.jsonl) · [onset study](onsets.jsonl)

Forty Piper phrases were synthesized locally, resampled, transcribed with Cipher’s Cohere Nano decoder and passed through its spelling correction. No microphone or speaker was used. Noise was Gaussian at 10 dB signal-to-noise. Linear resampling at 1.17× changes both timing and pitch. Normalized agreement compares the direct proposal for the written request with the direct proposal for its transcript, interpreting numeric arguments using Cipher’s parsers. Matching unresolved requests count as stable even if neither request succeeds.

| Condition | Exact normalized words / 40 | Same normalized proposal / 40 | Word error | Decode median / p95 |
|---|---:|---:|---:|---:|
| Clean | 34 | 38 | 4.8% | 327 / 429 ms |
| Noise | 30 | 37 | 8.1% | 329 / 458 ms |
| Faster | 33 | 38 | 5.4% | 295 / 390 ms |
| Missing first 300 ms | 3 | 11 | 30.6% | 262 / 398 ms |

Silence and low-level hiss returned empty transcripts. One clipped “Do not open calculator” produced “Open Calculator.” A separate synthesis gave “to open calculator.” Neither was dispatched. The stress test does not establish whether a real microphone clips the first words.

The separate onset experiment used 10 negatives and 8 other commands at six offsets. At 0, 100, 200, 300 and 400 ms of clipping, the negative cue disappeared in 0, 0, 3, 7 and 8 of the 10 negatives. Across those conditions 11 reversed transcripts had a proposed tool and 4 had a potentially immediate proposal. A 20 ms energy check flagged all 4 immediate proposals, missed 4 of the 11 overall and flagged 6 of 18 clean examples. It is unsuitable as the only gate. The extra 200 ms silence condition is a control. Padding a clipped recording cannot recover words.

In 12 paired real-time replays, a 350 ms trailing pause improved preview reuse from 3 to 12. Median release-to-text fell from 264 to 17 ms, but including the pause made it 367 ms. Both conditions got 10 of 12 texts right. Do not add a fixed wait to improve the displayed metric.

### CPU contention

In [eight matched trials](contention.jsonl), starting transcription 180 ms after launching the full model request increased median decoding from 592 ms to 6.49 s. In [a separate rotated trial](scheduling.jsonl) we waited for the first generated token, simulated key-down and began decoding after a 400 ms hold. Median decoding took **616 ms alone, 5,226 ms while generating and 1,155 ms when cancelling the stream at key-down**. Cancellation beat uninterrupted overlap on all eight pairs. The client had ended by decode start on all eight cancellations. That does not establish when the server freed CPU. One first-token wait before the timed section reached 86.8 s. It is visible in the raw data. Cancellation during prefill remains unmeasured.

The same eight clips with two generation threads had **3,185 ms** median decode time. All eight transcripts matched across the four scheduling conditions. Changing the live runner's thread count caused repeated 100 s timeouts. A [temporary local runner](isolated.py) with an extended timeout completed the comparison. The initial wait for a token was 136.5 s and the median across the eight first-token waits was 2.27 s. The two-thread condition ran in a separate process and block. Load and prompt cache differences limit direct comparisons. Reducing threads alone still left multi-second interference here.

## Quantities and punctuation

[Argument cases](slots.jsonl) · [notation stress cases](notation.jsonl) · [raw-span guard](notation.py)

The first direct proposal and existing duration and level parsers recovered 64 of 96 absolute levels, 6 of 6 relative levels, and 20 of 30 durations. 107 of 110 unsupported or ambiguous inputs produced no valid numeric proposal. All three misses involved a negative sign.

The punctuation pass in [tools.clean](../../cipher/tools/__init__.py#L110) can remove signs, fractions, and range separators before validation. In a targeted second set of 30 ambiguous forms × 3 operations, 60 of 90 yielded a value under an unsigned single-value policy. For instance, `1/2` and `1–2` became 12, `.5` became 5, and `-5` became 5. A pre-check on **known original spans** rejected all 90 ambiguous cases and retained all 30 valid controls. These are deliberately difficult written forms. Their occurrence rate in real transcripts and automatic span alignment have not been measured. No device settings or timers changed.

A second [whole-utterance prototype](integrity.py) used raw and cleaned text without receiving the location of the quantity. It caught the same 60 notation conversions plus the three negative-sign cases. On [28 extra cases](integrity.jsonl), it blocked seven more bad interpretations but rejected one correct request, “Set the volume to 42 %.” The space separated the percent unit from its value. It left 42 earlier unanswered supported cases unresolved. These cases overlap earlier sets and must not be added as independent observations. The experiment supports preserving original numeric tokens and units together.

## Scaling project selection

[Catalog fixtures](inventory.py) · [lookup timings](inventory.jsonl) · [paired prototype](shortlist.py)

The production in-memory catalog received synthetic application records, including ten named POS families and many similarly suffixed distractions. Each size had 140 trials, including duplicates for timing. All returned the intended result sets. The “missing” case requested a nonexistent watch app. The catalog returned no match. These results exclude disk discovery, manifest reads, embeddings and the rest of the conversation.

| Projects | Build | Exact median | Family then “the back end” | “pause back end” median | Typo median |
|---:|---:|---:|---:|---:|---:|
| 50 | 17 ms | 0.042 ms | 0.55 ms | 46 ms | 42 ms |
| 1,000 | 419 ms | 0.042 ms | 0.49 ms | 134 ms | 100 ms |
| 10,000 | 4.62 s | 0.043 ms | 0.45 ms | 1,050 ms | 980 ms |

These runs experienced varying desktop load. Use the paired comparison below for estimating the effect of the index change.

The [paired prototype](shortlist.py) caches sorted integer project IDs per character fragment and adds votes in NumPy. It keeps the 64-candidate cap, existing scorer and ordering. Each query ran on both paths in alternating order against a shared catalog. All 210 ordered result lists matched the original and the prior capture. [Raw pairs](shortlist.jsonl) include the extra preparation time and storage of the arrays.

| Size | Extra build time | Original median / p95 | Packed median / p95 |
|---:|---:|---:|---:|
| 50 | 2.5 ms | 52 / 90 ms | 49 / 146 ms |
| 1,000 | 50.6 ms | 89 / 148 ms | 57 / 109 ms |
| 10,000 | 485.1 ms | 486 / 648 ms | 40 / 62 ms |

Timing uses 30 fuzzy probes per size, covering a speech error, typo and nonexistent variant for each family. The 50-project path keeps the original shortlist, so timing differences there illustrate noise. At 10,000 projects the packed arrays alone used 699 kB. Full memory use also includes object overhead and the original index. This is worth pursuing for large catalogs after testing duplicate names, aliases, monorepos and a wider mix of naming patterns.

## Verification and limitations

The existing application suite passed 527 tests with the working tree unchanged by this study. No implementation from this directory is loaded by the running assistant.

- Real speech, accents, actual key timing, interruption during prefill, and time to first audible reply. Synthetic text and audio are retained as regression inputs. They cannot substitute for representative voice data.
- Terminal rendering after stopping a real CLI. The replay checked host and child lifecycle with doubles. It cannot verify a cursor position, stale output, alternate-screen restoration, listener shutdown or an actual agent’s recovery. Keep the [terminal checks](../architecture/IMPLEMENTATION.md) separate.
- Production model routing, combined error rates and final user experience. This study deliberately separates components. It does not establish a 95% end-to-end success rate. The same author created prompts and evaluation cases, some based on reported failures. Timing was measured on a shared Windows machine. Small-sample p95 values can equal the slowest observation.
- Before enabling any new routing, freeze the design, obtain independently written holdouts and test with ambiguous state, conflicting names and actual speech. Use the [existing release gates](../architecture/DESIGN.md), including distinct unseen conversations and real recordings, with zero unauthorized actions. Report both completed tasks and mistaken effects, with separate timing for speech, routing, execution and spoken response.

## Reproduce

Run from the project root on Windows in the existing environment. The repository config supplies model settings. The harness uses in-memory conversation databases. All benchmark prompts come from fixtures. The local Ollama library must contain `qwen3:4b-instruct`, `qwen2.5-coder:1.5b`, `all-minilm:22m` and `qwen3-embedding:0.6b`. Piper and Cohere Nano assets must already be available. The experiments do not download models. The [machine manifest](machine.json) fingerprints the working tree at capture, including previously uncommitted changes. The underlying processor had four physical and eight logical cores with 31.9 GiB RAM.

Run scripts serially. They replace their own results, so use a separate copy to preserve the capture. The last two commands alone rebuild the report from saved rows without inference. The optional isolated comparison starts a temporary loopback-only Ollama instance and closes its own process tree. Fit vectors are local cache files under `.cipher/intelligence`.

```powershell
$lab = "research/intelligence"
uv run python "$lab/latency.py"
uv run python "$lab/speech.py"
uv run python "$lab/vectors.py"
uv run python "$lab/classifiers.py"
uv run python "$lab/reject.py"
uv run python "$lab/schedules.py"
uv run python "$lab/decision.py"
uv run python "$lab/dialogues.py"
uv run python "$lab/scope.py"
uv run python "$lab/slots.py"
uv run python "$lab/notation.py"
uv run python "$lab/integrity.py"
uv run python "$lab/inventory.py"
uv run python "$lab/shortlist.py"
uv run python "$lab/isolated.py"
uv run python "$lab/summarize.py"
uv run python "$lab/dashboard.py"
```
