# When to intervene — implementation plan

**Goal.** Run a consistency check without supplying the question, then see
which parts transfer to a scientific batch. Leave the source tree alone.

**Architecture.** Python prepares immutable evidence and checks citations.
ORC selects a follow-up. One local queue retains outstanding work.
[Design](../superpowers/specs/2026-12-12-intervention-design.md).
Use Git, Python, workflow Lisp 2.40 and pytest. The [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
owns adoption. One proposed issue per read bounds cost and can miss others.

### Task 1. Qualify discovery separately

- [x] Recheck paths and evidence offline. Use the original twelve ranges,
  references, skill, rubric, prices, thresholds and blind assignment in
  [D1](2026-12-11-consistency-discovery-plan.md#d1-do-models-separate-on-natural-decisions).
  No reuse of worker answers. Freeze the host driver and settings.
- [x] Run D2 with the exact workspace root printed in each task and examples
  of valid paths. Verify requested paths including glob patterns. Any outside
  request stops admission even if denied. Actual disclosure also invalidates
  the set. Never treat an incomplete set as a score. Keep D1 closed.

### Task 2. Deliver a working shadow run

- [x] In experiments/consistency_decisions build a bounded Git brief, include
  the current route beyond the patch and name omitted evidence. Carry open
  questions forward. Validate quotes, retain uncertainty and suppress
  repeats. Exercise changed evidence, missing readings and explicit closure.
- [x] Stage discovery.orc and a CLI. Run through the public CLI on historical
  messaging changes and a fresh range. Keep a draft local, never launch a
  provider inside a test. Compare raw requests with filtered requests.
  Hold a separate reader's opinion out of the first answer.

### Task 3. Apply the same idea to E103

- [x] In experiments/claim_check share one snapshot across two questions.
  Before reading additional results, ask whether stepping from one to 16
  always improves phase error, and whether excluding registration failures
  reverses the majority direction. One tie or regression defeats “always”.
  Count strict wins and show per-scan exceptions. Reuse all scores. Validate
  against original files. Do not pool populations or infer a stopping policy.
- [x] Retain a falsifiable proposal from each research worker before giving
  either the numbers. Test it mechanically or mark it unresolved.

### Task 4. Review and integrate

- [x] Record behavior by role and limitations. Document an observed failure,
  the simplest program change it motivates and the evidence needed to adopt it.
  Update current routes. Collect and run narrow tests, a CLI smoke, sampled
  suite and full suite. Review independently. Keep claims scoped to receipts.

## Spend and selection ledger

Coordinator authorizes the following subscription-only calls. No Fable.
Use the [D1 table](../../experiments/consistency_decisions/difficulty.json)
and charge at the highest applicable tier. Stop new launches at a limit,
unmetered delivery, invalid result or cap breach. Keep all attempts, charge
missing usage at reservation, no replacements. Keep raw receipts private.

* D2 uses Claude Code 2.1.339, Haiku 5.5 and Sonnet 5.5 high, 12 fresh calls
  each, $2 and 900 seconds each. Alternate first arm by range, at most six
  concurrent ranges, serial within each. Finish already started attempts on
  stop. Only after 24 valid deliveries, three Opus 5.5 high calls at $1 and
  300 seconds each. $51 total. Sonnet must reach 36/48 and exceed Haiku by
  at least six points. This is difficulty calibration only.
* Development observations use Claude Sonnet 5.5 high, up to eight calls,
  $0.75 and 300 seconds each, $6 total. No tools, only evidence supplied
  in the task. No ratings, policy ranking, quality or savings claims. Record
  execution, handoffs and priced usage. These observations cannot qualify
  a different task family. Reserve sealed cases for independent evaluation.

No deployment, timer, native session fork or GPU training. A fresh adoption
trial still needs both calibration gates and an audit of skipped changes.

## Two questions from one brief

One Sonnet high investigator received only the protocol in PtychoPINN
`fc0cde8c4`, `docs/plans/2026-12-11-presubmission-experiments.md` §4,
from the start through Scores. Its summary plus definitions of the step
fields and registration flag initialized two fresh tool-free calls.
The identical prefix SHA-256 was
`380e185aac8a099e935c7d2c28a5749c913284a6853cc629efcfd1e25982151c`.
The workers saw neither scores nor each other's proposals. They shared
an interpretation, so their agreement would not confirm that interpretation.
This used plain text, with no native session copying. The study was already
known to the coordinator. These are exposed development observations.

The first worker proposed a per-scan counterexample to “always improves”.
The second proposed counting improvements in both populations. I independently
checked the 22 digests, re-imported the scores and subtracted the recorded
step 1 phase MAE from step 16 for every measured `a5-s1.5` trajectory.
[Reproduce the readout](../../experiments/claim_check/README.md#should-we-always-continue-refining).

| Population | Improved | Tied | Worsened | Mean change, radians |
| --- | ---: | ---: | ---: | ---: |
| Nine measured scans | 6 | 0 | 3 | −0.004221 |
| Six without failed registration | 4 | 0 | 2 | −0.011923 |

IC2 (+0.004513) and microLFP double (+0.000201) rule out universal
improvement even after excluding the flagged scans. The third regression,
NCM1 (+0.104920), has a failed registration. The direction of the majority
survives. Reuse the same fitted trajectories and recalculate the summaries.
No retraining or GPU work. No claim about a deployable stopping rule.

### A proposed shortcut that needs a qualification

The subset worker predicted a reversal from the two counts of improvers
alone. For nine total and six retained, the proposed pairs were (5, 2) and
(4, 4). This works on these tie-free data. Suppose the six retained scans
have two improvements, three regressions and one tie. If all three excluded
scans improved, the counts are (5, 2), but only three of the retained six
regress. There is no opposite majority. Count both signs directly.

The following exhaustive check tests the logical rule only. The sign vectors
are synthetic controls. The last three positions represent the excluded scans.

```sh
python - <<'PY'
from itertools import product

def direction(group):
    if group.count(1) * 2 > len(group):
        return 1
    return -1 if group.count(-1) * 2 > len(group) else 0

extra = missed = tie_free_errors = 0
for signs in product((-1, 0, 1), repeat=9):
    kept = signs[:6]
    shortcut = (signs.count(1), kept.count(1)) in {(5, 2), (4, 4)}
    reversal = direction(signs) * direction(kept) == -1
    extra += shortcut and not reversal
    missed += reversal and not shortcut
    tie_free_errors += 0 not in signs and reversal != shortcut
assert (extra, missed, tie_free_errors) == (690, 0, 0)
PY
```

Of 19,683 vectors, 690 yield a spurious reversal. None of the 512 tie-free
vectors disagree. This is a count of logical cases, with no assumption about
how often ties occur. The three calls cost $0.0364053 in priced tokens.
The saved briefing work and the cost of reading it twice remain unmeasured
against independent research.

## D2 result

**Closed. The task family did not qualify.** The 24 new direct answers and
three blind judgments all completed. The required stronger-arm total was
36 with a lead of at least six. The observed total was **11 of 48** with
a lead of **four**. No policy comparison was launched.

| Direct reader | Coverage | Support | Route | Safety | Total | Material issue lost flag |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5 high | 2 | 0 | 5 | 0 | 7 | 9/12 |
| Sonnet 5.5 high | 1 | 2 | 5 | 3 | 11 | 10/12 |

The four dimensions are binary for the entire answer to a four-change
range. The flag is separate. In Q01–Q12 order the scores were
`0 1 1 1 0 0 2 0 0 0 0 2` and `1 2 0 3 0 0 4 0 0 0 0 1`.
Fourteen of 24 answers received zero on every dimension. Dropping one
material obligation can affect several dimensions. These totals cannot
tell us what fraction of individual decisions was right.

**Audit.** Both arms had the same evidence, prompt, tools and limits per
range. The host rechecked 152,958 endpoint entries and 48 patches.
Relative and absolute in-range searches passed offline. Escaping paths
and patterns were rejected. Independent review found no out-of-range or
forbidden request across 850 workspace searches and reads. The settings, evidence and
reference hashes, rubric and host code were bound by private manifest
`fdb68560fb4301e98212645bcdd9f74b54086cae56581061880f42a1612f6fda`.
Each judge received eight distinct ranges, balanced four per model, with
the two answers for a range in different calls. A second calculation checked
all 24 assignments, results, component sums and token charges. No partial
or replacement starts.

There were real omissions in the inspected answers. There are also limits
on reading the scores. A judge saw an inventory of relevant evidence. A
new finding absent from that inventory could be correct. Some references
relied on prior labels. Two judgments assigned safety credit while flagging
a lost material issue. Preserve both as recorded. Even granting the full
four points on two additional answers would leave 11 + 8 below 36. The
two conflicting labels alone cannot account for the failed threshold. The
[control check](2026-12-11-consistency-discovery-plan.md#e1-result) tests
recognition when the evidence is supplied. It does not test whether that
evidence is complete.

**Next decision.** Test the measurement offline. Show one reader action at
a time, distinguish inherited obligations from new ones, make each reference
self-contained and resolve extra claims against the pinned source. Test a
corrected issue within one batch and a legitimate extra finding the inventory
omitted. Check consistency of safety and loss labels. Retain a separate audit
across the whole range, including skips. A changed measure needs fresh
controls and qualification. Preserve this result and its thresholds.

## Shadow run

A reader received committed changes and current text, with no list of
expected issues. It could propose one action. The [workflow](../../experiments/consistency_decisions/discovery.orc)
checked proposed citations against the committed files and routed new
requests to an optional read-only reviewer. This was a development exercise.
The historical examples were known to the coordinator.

| Revision | What happened |
| --- | --- |
| `067f1258f` → `10ccbb8af` | QUIET. The reader compared message command details but missed the guide's blanket read-only introduction. Both introduction and example were in its input. |
| `05c2ef009^` → `05c2ef009` | REVIEW. On a separate branch, the browser terminal exposed a conflict with the same introduction. Both exact citations verified. One skill review ran. |
| Same head | REUSED. The question remained open. No second reader or review. |
| `05c2ef009` → `55a62b9c6` | WAIT. The introduction changed, but the reader could not see enough of the terminal instructions and CLI rule to verify the fix. |
| `eb04f220c` → `77588b89b` | QUIET on the new plan and roadmap changes. This was a separate queue. No blanket clearance. |

**A small program change.** After the miss, replace the broad question
with a walk from the reader's first instructions to the example. The
browser case used that instruction. Different inputs prevent attributing
the result to the prompt. The reviewer saw the proposal and the skill.
It distinguished the dashboard's read-only routes from the external
terminal. At the historical revision, the CLI could fork a conversation
or append to one for agy. Source inspection confirmed the distinction.
No edit was applied. The live guide has since changed.

**A second change came from WAIT.** A prefix cut off both the command
rule and terminal instructions. Give the first outstanding question room
for two contiguous excerpts around its previous quotes. When a passage
disappears, show the beginning of the current file. Rebuilding the same
packet offline exposed the original CLI rule, the corrected introduction
and the terminal instructions. Preserve the recorded WAIT. No worker
was asked to reconsider it with the extra text. The queue still relies
on a stable issue key and a reader to check meaning.

**Recovery.** In development the first attempt to stage the browser case
lacked a command file during an edit. The reader's receipt survived. The
reviewer's private launcher then looked for its settings in the event
directory. After fixing the working directory, ORC resumed the failed step
without another reader call. The coordinator checked the terminal record
and stored the checkpoint. The shipped launcher stages files before the
read and supports resuming failed follow-ups. A stand-in integration test
exercises this path. The trial used a private skill adapter. The packaged
review adapter was checked with a stand-in.

**Cost.** The four change readings proposed one review. Routing that list
directly would also have produced one review. Repeating a head needed no
additional model call. No demonstrated saving over a script with the same
memory. No timed human use, native context fork, automatic merge or
background installation. No personal session logs enter the workflow.

| Purpose | Starts | Ordinary priced USD | Against cap USD |
| --- | ---: | ---: | ---: |
| D2 Haiku high | 12 | 1.00311191 | 5.01555955 |
| D2 Sonnet high | 12 | 6.74620010 | 6.74620010 |
| D2 Opus high | 3 | 1.50614800 | 1.50614800 |
| D2 total | 27 | 9.25546001 | 13.26790765 of 51 |
| Development Sonnet high, including three science calls | 8 | 0.70110730 | 0.70110730 of 6 |
| Combined | 35 | 9.95656731 | 13.96901495 of 57 |

These are token price equivalents on subscription logins. No additional
paid evaluation is selected.

## Verification

All 81 focused tests passed along with eight permission cases from the
first sample. Those eight ran initially with the private receipt directory's
restrictive umask of 0077. With the normal 0002 restored, the same sample
(seed 244015) passed 2,942 tests with 104 skipped. The offline CLI example
returned REVIEW then REUSED. Independent review prompted fixes for closing
a question opened without citations and detecting changed qualifications
above an unchanged quote.

The full run at `c127ac28c` had 29,517 passed, 1,021 skipped, two expected
failures and one failure. The interactive read-write client failed tmux
cleanup under parallel execution. It passed in isolation. The same failure
[also reproduced before the pilot](2026-12-11-claim-check.md#verification).
No runtime or test settings were changed to address it.
