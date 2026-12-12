# When to intervene — implementation plan

**Goal.** Run a consistency check without supplying the question, then see
which parts transfer to a scientific batch. Leave the source tree alone.

**Architecture.** Python prepares immutable evidence and checks citations.
ORC selects a follow-up. One local queue retains outstanding work.
[Design](../superpowers/specs/2026-12-12-intervention-design.md).
Use Git, Python, workflow Lisp 2.40 and pytest. The [roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md)
owns adoption. One proposed issue per read bounds cost and can miss others.

### Task 1. Qualify discovery separately

- [ ] Recheck paths and evidence offline. Use the original twelve ranges,
  references, skill, rubric, prices, thresholds and blind assignment in
  [D1](2026-12-11-consistency-discovery-plan.md#d1-do-models-separate-on-natural-decisions).
  No reuse of worker answers. Freeze the host driver and settings.
- [ ] Run D2 with the exact workspace root printed in each task and examples
  of valid paths. Verify requested paths including glob patterns. Any outside
  request stops admission even if denied. Actual disclosure also invalidates
  the set. Never treat an incomplete set as a score. Keep D1 closed.

### Task 2. Deliver a working shadow run

- [ ] In experiments/consistency_decisions build a bounded Git brief, include
  the current route beyond the patch and name omitted evidence. Carry open
  questions forward. Validate quotes, retain uncertainty and suppress
  repeats. Exercise changed evidence, missing readings and explicit closure.
- [ ] Stage discovery.orc and a CLI. Run through the public CLI on historical
  messaging changes and a fresh range. Keep a draft local, never launch a
  provider inside a test. Compare raw requests with filtered requests.
  Hold a separate reader's opinion out of the first answer.

### Task 3. Apply the same idea to E103

- [ ] In experiments/claim_check share one snapshot across two questions.
  Before reading additional results, ask whether stepping from one to 16
  always improves phase error, and whether excluding registration failures
  reverses the majority direction. One tie or regression defeats “always”.
  Count strict wins and show per-scan exceptions. Reuse all scores. Validate
  against original files. Do not pool populations or infer a stopping policy.
- [ ] Retain a falsifiable proposal from each research worker before giving
  either the numbers. Test it mechanically or mark it unresolved.

### Task 4. Review and integrate

- [ ] Record behavior by role and limitations. Document an observed failure,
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
