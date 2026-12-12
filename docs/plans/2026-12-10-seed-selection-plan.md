# Seed Selection: A Few Simple Workflows That Measurably Do Well

**Deferred by the owner’s 11 December 2026 [research decision](../superpowers/specs/2026-12-11-orc-research-direction-design.md#which-experiments-to-defer).**
The [consistency discovery study](2026-12-11-consistency-discovery-plan.md)
takes priority after the [scripted replay](2026-12-11-consistency-decisions-plan.md#replay-evidence).
S2 through S7, including S2L and S7a, are deferred. Retain S1 only if a
selected comparison needs the host proof. The registered tasks, arms,
split and caps remain unchanged.
See the [ledger](#13-ledger) before considering any start.

On 10 December the coordinator accepted this design and approved the
sizes of S1, S2 and S2L. Each stage still requires a runtime-specific
approval row before spending.

This page owns the task split, candidates, allocation rule, confirmation
rule, caps and ledger. `AGENTS.md` ("Experiment rules")
owns the calibration, model, credential and spend rules; the
[structural search driver](../design/orc_structural_search_driver.md#objective-selection-and-local-observations) owns
the dominance definition; the [first seed-set study](2026-11-11-seed-set-calibration-plan.md) owns the goal note
this plan serves; the [second study](2026-11-30-seed-set-study-2-plan.md) owns the judge, rubric and gate design
reused here; [FT-1 stage A](2026-12-09-ft1-stage-a-plan.md) owns the launcher this plan's runner descends from.
Commands named here are for this machine and are not copyable examples.

## 1. Goal, and what "well" means

Find one to three simple `.orc` workflows that do measurably better than one direct call of the cheap worker on a
calibrated task family, at a recorded cost, as the seeds of a later evolutionary search. "Better" is Pareto
dominance over quality and model-aware priced cost (the driver's definition, `tau_q` and `tau_c` below). Quality is
the blind judge's functional 0–8 score when the judge passes its gate (section 6), otherwise the hidden-test pass
rate, labelled as the fallback. Hidden tests are always reported beside the judge and are its control.

**What it may claim:** for each selected seed, its paired difference from direct Haiku on held-out tasks with an
interval, its priced cost, and its place on the Pareto table beside direct Haiku, Luna and Sonnet. **What it may not
claim:** anything beyond small changes in this repository at the stated efforts; an ordering among the seeds; that
an unselected candidate is worse (an interval that includes zero is inconclusive, never null).

## 2. What the earlier lines showed, and what this plan changes

- **Study 1** stopped at its gates: no judge passed, and Sonnet's advantage over Haiku was not observed.
- **Study 2** built the check-withheld family, the fitness audit and the V1–V4 gates; its probe is paused with one
  void pair. This plan closes that probe and takes its tasks through L3's freeze (ledger row of 2026-12-10).
- **FT-1 stage A** (8 tasks, one run a cell): pipeline 7, Sonnet 7, Haiku 6, Luna 6. Six tasks were all-pass and one
  all-fail; one task separated the arms. The pipeline's repair never ran: the one visible node always passed for
  Sonnet. Its lessons, applied here: drop tasks outside the difficulty band by a rule frozen before the screen
  (section 3); a visible check that can fail (section 4, "the wide check"); size for 15 to 25 points, not 60
  (section 7); the login-token, tool-surface, meter-reserve and scan-triage rules (section 10).
- **Harness evolution's allocation study** (simulator, K = 3 to 6): no adaptive rule saved trials over equal paired
  allocation, and the winner's estimate is optimistic mostly from the task sample. So winners are confirmed on fresh
  tasks at a size frozen beforehand. K = 8 is simulated here (section 5).
- **The proposer experiment:** Opus 5.5 writes the most distinct valid `.orc` programs per dollar. It is the
  mutator of the later search, not of this plan (section 4, "Who writes the seeds").

## 3. The task family and its split

**The family.** L3's audited, oracle-checked set as frozen at **2026-12-15 20:00 PST**
(`experiments/plan_apply_check/l3/tasks.json` on branch `pivot/plan-apply-l3`; 31 tasks on 2026-12-10, more being
mined). Each task is a check-withheld package: the statement, the seeded tree with one visible test withheld, and a
hidden set of the audited fail-to-pass nodes plus the existing tests of the touched files. The oracle check (twice:
the reference passes every hidden node, the untouched base fails exactly its recorded nodes) qualifies each task at
no spend. Nominal size below: N = 45 at the freeze; every count is also given as a rule in N.

**Second freeze.** Mining continues with the same pipeline (study 2's Tasks 6 to 9, an independent reviewer,
FT-1's oracle check) to a second freeze at **2026-12-22 20:00 PST**. Every task qualified by then joins the
held-out side only (nominal M = 10). Nothing mined after the first freeze ever enters the search.

**Split rule, frozen here before any spend.** Two tier groups: T1 and T2 together, T3 and T4 together. Within each
group, order the first freeze's tasks by `sha256("seed-select-2026-12-10|<package id>")`. Walking that order from
position 0, position `i` goes to the **search** side when `i mod 5` is 1 or 3, else to the **held-out** side: 40%
search, 60% held-out, balanced by tier. The rule depends only on the frozen list, so the split is fixed the moment
the list is. The held-out side is larger because the confirmation carries the claim and has no other source of
tasks; the search compensates with more trials per task (section 5).

**Calibration subset, frozen here.** The first 20 tasks of the whole first-freeze list in
`sha256("seed-select-calibration|<package id>")` order, from both sides, chosen without regard to any outcome.

**Difficulty screen, frozen here before any result.** Screen runs per task: `direct_luna` once (S2) and
`direct_haiku` twice (S4), each scored by the hidden set.

1. All three pass: the task is **too easy** and leaves both sides (no seed can beat direct there).
2. All three fail: the task stays only if a `direct_sonnet` run passes (the calibration run for a task in the
   subset, else one Sonnet run made for this rule in S4); otherwise it is **too hard** and leaves.
3. Otherwise the task is **in band** and stays.

A void screen run (incident, cut) is not counted; a task with fewer than two valid screen runs stays. Screen runs
are never observations of the search or the confirmation; they feed only the band rule, the calibration and the
allocation simulator. Screening both sides with one outcome-blind rule changes the population the claim speaks for
("tasks in band"), not the comparison: every arm's confirmation runs are fresh draws on the same kept tasks.

**Expected sizes.** The band share is unknown. FT-1's eight T3 tasks gave one or two in band; the T1 and T2 tasks are
smaller and may be easier still. With first-freeze size N, band share b and second-freeze size M:

| N | b = 0.35 | b = 0.50 | b = 0.65 |
| --- | --- | --- | --- |
| 31 | search 4, held-out 7 | search 6, held-out 9 | search 8, held-out 12 |
| 45 | search 6, held-out 9 | search 9, held-out 13 | search 12, held-out 18 |
| 60 | search 8, held-out 13 | search 12, held-out 18 | search 16, held-out 23 |

The second freeze adds about `b × M` held-out tasks (nominal 5). Nominal plan: N = 45, b = 0.5, M = 10, so 9 search
and 18 held-out band tasks. Section 7 gives the power at each size.

**How the calibration requirement is met.** `AGENTS.md` asks for a qualified family (the oracle check, done per task)
and an observed stronger-arm advantage. On the calibration subset: `direct_sonnet` once (S4) against the two
`direct_haiku` screen runs, outcome-blind, so neither arm's runs are selected on. Passed when the selected judge's
Sonnet mean exceeds Haiku's by at least 0.5 point (study 2's G3); under the hidden-test fallback, when Sonnet's pass
rate exceeds Haiku's by at least 10 points (study 2's trigger for trying the other judge). The paired interval is
reported beside either figure. **One top-up, declared here:** if the figure is at or above zero but under its
threshold, one more Sonnet run per subset task (20 calls) and the test again on both runs. Still short: no quality
claim on this family (section 11, risk 2). Cost: 20 Sonnet calls, about USD 8.40 priced (FT-1's USD 0.42 a Sonnet
session), 20 more on the top-up.

## 4. Candidates

### One seed with search dimensions, and a few structures (the owner's two directions reconciled)

The owner prefers one seed program with defined search dimensions (model and effort per role, prompt wording,
structure) to many seed arms (2026-11-12/13), and asked for a few seeds (2026-11-11). This plan reconciles them:

- **Structures are the arms; placements are dimensions.** Each candidate is a structurally distinct program run at
  one default placement (every worker `claude-haiku-5-5` at effort `medium`; a reviewer or second attempt on the
  other vendor, `gpt-6-luna` `medium`, for diversity). Moving a role to another model or effort is a one-token edit
  of a literal, which the later search's mutator makes; it is not a separate arm here.
- **No placement arms** (coordinator's ruling 3, on the owner's rule). The Sonnet-repair placement of `check_repair`
  (first drafted here as an `escalate` arm) is a declared dimension of row 4, not an arm.
- **The output is one primary seed plus up to two runners-up.** The primary seed is the best confirmed structure
  with its dimension list. Runners-up are kept only when they are structurally distinct (local mutation cannot
  easily cross from review to best-of-two), so they serve as alternative starting points, not as extra arms.

### The candidates

Every program is one file under 50 physical lines (every line counted; `common.orc` exempt and frozen to the shared
`Change`, `CheckReport` and `Outcome`, as `experiments/seed_set/selection.py` enforces). Every prompt is two to four
plain sentences in FT-1's wording, including its sentence on the 40-minute limit; every call has the 2,400 s limit.
All implement prompts are the same text, so candidates differ in structure only. Models and efforts are literals in
the program, as in harness evolution's pilot programs, so the shims' model lists come from the program.

| # | Name | Structure | Workers (default placement) | Calls at most (Haiku / Luna / Sonnet) | Source |
| --- | --- | --- | --- | --- | --- |
| 1 | `direct_haiku` | one implementer call | Haiku | 1 / 0 / 0 | `pilot_programs/single.orc` (19 lines) |
| 2 | `direct_luna` | one implementer call | Luna | 0 / 1 / 0 | `pilot_programs/single_luna.orc` (19) |
| 3 | `plan_implement` | a read-only plan, then the change following it | Haiku planner, Haiku coder | 2 / 0 / 0 | new, FT-1's `pipeline.orc` without its check (about 28) |
| 4 | `check_repair` | change, the wide check, up to two repairs with the check's output | Haiku | 3 / 0 / 0 | `pilot_programs/check_repair.orc` (36) |
| 5 | `review_fix` | change, an independent review of the diff, one fix when it objects | Haiku coder, Luna reviewer | 2 / 1 / 0 | `pilot_programs/review_luna.orc` (29) |
| 6 | `retry` | up to three fresh attempts, the tree reset before each, stopping at the first that passes the wide check | Haiku | 3 / 0 / 0 | `pilot_programs/retry.orc` (30) |
| 7 | `best_of_2` | two independent attempts kept apart (Haiku, then Luna, the tree saved and reset between); the wide check selects; a Haiku selector call reads both diffs when both or neither pass; the chosen tree restored | Haiku, Luna, Haiku selector | 2 / 1 / 0 | adapted from `seeds/candidates_select.orc` (49; its repair tail removed for the selector) |
| 8 | `test_first` | a call that writes tests for each behaviour the statement names and no implementation; a call that implements until those tests and the wide check pass; one repair on a wide-check failure | Haiku | 3 / 0 / 0 | new (about 40) |
| — | `direct_sonnet` | one implementer call: the calibration's stronger arm and the confirmation's quality reference, not a seed candidate | Sonnet | 0 / 0 / 1 | `single.orc` with a Sonnet literal |

`pilot_programs/` and `seeds/` are `experiments/harness_evolution/` on branch `pivot/harness-evolution`. Harness
evolution's `plan_check_repair` and `takeover` are compositions of rows 3, 4 and 6 and are left to the later search.
Search K = 8 (rows 1 to 8). `check_repair_luna` (row 4 with Luna in both roles) is run only in S1 and S2L, as a
placement point that needs no Claude call; it is not a search arm.

**Declared dimensions, per role** (for the later search; none is an arm here): the model of each role from
`claude-haiku-5-5`, `gpt-6-luna` and `claude-sonnet-5-5`; its effort from `low`, `medium` and `high`; the wording of
each prompt (two to four sentences); the number of repair or retry rounds; and, named in advance, the Sonnet repairer
of `check_repair`.

**Effort and model reasons.** Haiku is the cost default for every repeated worker call. Luna (the third tier) is a
baseline and the cross-vendor reviewer and second attempt, for diversity of errors. Sonnet appears only where the
design needs a stronger model: the calibration's stronger arm and the confirmation's quality reference. If the
Sonnet-over-Haiku calibration fails, `claude-opus-5-5` becomes the stronger arm for the calibration subset only
(coordinator's ruling 8), with the reason in the ledger. No Fable model anywhere.

### The wide check: a visible check that can fail

FT-1's check ran one visible node, which a strong worker always passed. The check here runs the visible node plus
every existing-test node of the task's hidden list (its tail after the fail-to-pass nodes). Those existing tests are
already in the seeded tree by design (study 2's Task 6), so the check reveals no hidden behaviour; the hidden
fail-to-pass nodes other than the visible one are not in the tree and cannot be run. Every wide-check node is a
hidden node, so a run that passes the hidden set always passes the wide check: no false alarms except flakes. The
runner writes the wide argv into the clone's `dev-check.json` at preparation; the packages and the oracle record are
unchanged, and `dev_check.py` places and removes the withheld file as before.

For `4da856acda-withheld`, the visible fixture imports `AgentViews` at collection time for an existing test
outside the visible selector. On the published base that module has not yet been added. For the reviewed fixture
digest, the seed runner moves that import into its sole consuming test in the staged copy used by candidates
and by the wide oracle. The designated test still runs its original assertions on the observation manager.
A candidate that fixes the display names can pass this visible test before moving the class. The hidden scorer still checks the new module. The source package, hidden scorer and task membership retain their original identities.

**Measured before spend (S0, zero spend):** FT-1's 32 final patches replayed through the wide check, counting the
hidden-failing cells it flags against the narrow check's. **Measured in the screen:** `direct_haiku`'s wide-check
failure rate on band tasks (study 1's visible-power figure). Both are reported; neither withholds a candidate (the
allocation decides, not a forecast).

### Who writes the seeds

Hand-written by the implementing development subagent (Opus 5.5, the strong model the rule "Who writes a workflow"
asks for), following `docs/lisp_workflow_drafting_guide.md` and the existing programs. Reason: most of the files
are existing, reviewed programs re-pointed at the wide check, and three are small adaptations; an Opus experiment
call through the proposer's `mutator.orc` would add spend and variance for no gain on three small files, and no
Claude experiment call is possible before 2026-12-16. Opus as an experiment-call author is the later search's
mutator (the proposer experiment's frozen rule).

**Before any spend, each program** compiles, runs through the public CLI on scripted `claude` and `codex` stand-ins
on its pass and fail paths with the call counts of the table, shows its bound models on every call, and passes the
line-limit test (the pattern of `tests/experiments/test_seed_set_programs.py`).

## 5. Allocation in the search

**Rule, frozen here as the default: equal paired allocation with a fixed budget.** Every candidate runs the same
search-band tasks the same number of times, task by task, so every comparison is paired and a pause leaves a
balanced prefix. Trials per candidate and task: `r_s = clip(ceil(22 / B_s), 2, 4)`, with `B_s` the search band size,
so each candidate gets at least 22 paired task-trials where the band allows (nominal B_s = 9, r_s = 3, 216 units).
No early stop.

**Prior simulation, run while planning (zero spend; the rules of `experiments/harness_evolution/allocation.py`,
equal paired, top-two Thompson paired, and successive elimination at δ = 0.1 adapted to keep the top three).** K = 8;
per-task Haiku pass rates uniform on 0.15 to 0.85 (band tasks); candidate effects with task-level spread 0.10;
the truly best is the best on 40 fresh tasks; 400 repetitions. P(the truly best is among the three named), equal /
Thompson / elimination:

| Effects | Band tasks, units | Equal | Thompson | Elimination |
| --- | --- | --- | --- | --- |
| one +20, two +10, one −5 | 11, 176 | 0.92 | 0.86 | 0.91 |
| one +20, two +10, one −5 | 16, 256 | 0.93 | 0.89 | 0.94 |
| one +15 | 11, 176 | 0.86 | 0.82 | 0.84 |
| one +15 | 16, 256 | 0.91 | 0.87 | 0.92 |
| graded +20 to −5 | 11, 176 | 0.90 | 0.86 | 0.86 |
| graded +20 to −5 | 16, 256 | 0.94 | 0.84 | 0.92 |

Thompson sampling names the single best slightly more often (0.72 against 0.65 at 16 tasks and 256 units, first
scenario) but includes it in the top three less often, which is what the confirmation needs. (A first run at K = 9,
before the coordinator made `escalate` a dimension, gave the same ordering.) Elimination ties with
equal allocation within the simulator's noise. So equal paired allocation is the default, as in harness evolution.

**Freeze rule (S5, before the search's first call).** The simulator is rebuilt from FT-1's per-task outcomes and the
screen's (per-task Haiku rates from the two Haiku and one Luna screen runs with beta-binomial shrinkage), the same
three effect scenarios plus, if S2L ran, its measured `check_repair_luna` minus `direct_luna` effect, at the actual
B_s and K. Equal paired allocation stays unless an adaptive rule raises P(truly best in the named three) by at least
0.05 in all three scenarios at the same budget, or matches it with at least 20% fewer units. The chosen rule, its
budget and its stopping rule (fixed budget; for elimination, the leftover units spent equally on the survivors) go
into the S6 approval row. An adaptive rule steers on the hidden-test outcome of each unit (available at once); the
final ranking uses the primary measure.

**Finalists, frozen here.** Rank the eight by the primary measure's mean over the search band (the mean of per-task
means). Finalists: the top three non-baseline candidates (rows 3 to 8) whose point estimate exceeds `direct_haiku`'s
and whose runs complete at least 95% of the time (study 1's rule 1). If none exceeds it, the top one is still a
finalist: the confirmation measures it, a forecast does not drop it. `direct_luna` and `direct_haiku` are in the
confirmation as baselines whatever their rank.

## 6. The judge

Study 2's design, reused unchanged except where stated. Judge program `experiments/compare/score_functional.orc`
(effort `high`, the functional 0–8 rubric); pools of one task, each batch at most six candidates plus both anchors
(the untouched base and the reference fix), random clone ids, the clone-id join of `experiments/compare/summarize.py`;
gates of `experiments/seed_set/gates.py`.

**The gate, on the 20 calibration tasks.** Pools: the four screen and calibration runs of each task (Luna, Haiku
twice, Sonnet) and both anchors; a retest of identical batches on the first ten.

| Check | Threshold (study 2's section 4) |
| --- | --- |
| V1 controls | reference minus base at least 4 on at least 18 of 20 tasks; mean reference at least 6; mean base at most 1 |
| V2 reference rank | the reference at least its batch's candidate mean on `floor(17/20 × (20 − k))` tasks, at most two left out after one rebuild |
| V3 retest | mean absolute difference per clone at most 0.75; at most 10% of clones differing by 2 or more |
| V4 agreement with hidden tests | within tasks, at least 0.75 over at least 30 pairs from at least 6 tasks, else not assessed (non-blocking) |
| G3 stronger arm | Sonnet mean minus Haiku mean at least 0.5 (section 3) |
| G4 coverage | at least 90% of the 80 calibration runs pooled and rated; no forbidden-model hit |

**Deviations from study 2, accepted by the coordinator (rulings 4).** (1) Judges run one after another: `claude-haiku-5-5`
first; `claude-sonnet-5-5` judges the same pools only if Haiku fails V1 to V4. The cheaper passing judge is selected
either way, so this changes only what is spent. (2) G1 and G2 (Haiku means in a band) are replaced by the
difficulty screen, which does that job on hidden tests for every task. **If no judge passes:** the hidden-test pass
rate is the primary measure everywhere, labelled "fallback: hidden tests". Judge calls follow the cost rules: Haiku
or Sonnet, never Fable, subscription login only.

## 7. Confirmation and the decision rule

**Arms and size, fixed here.** On every held-out band task (first freeze's held-out side plus the second freeze's
band tasks): each finalist 4 runs, `direct_haiku` 4, `direct_luna` 4, `direct_sonnet` 1. Nominal 18 tasks, 21 units a
task, 378 units. All runs of a task are made before the next task starts. Each finalist and baseline run is judged
by the selected judge (pools of at most six candidates and both anchors, about four batches a task).

**The test.** For each finalist F against `direct_haiku`: per task, the mean primary-measure difference over its four
paired runs; the exact sign-flip test over tasks, one-sided; Holm's step-down over the finalists at family-wise
0.05. The 90% paired interval (task bootstrap) is reported for every contrast, including each finalist against
`direct_sonnet` and `direct_luna`.

**Power of the primary test** (simulated while planning, hidden-test measure, the model of section 5 with a
task-level effect spread of 0.15, four runs per arm and task, one-sided 0.05; the judge's graded score is expected
to do at least as well: with a per-run spread of 2.5 points, 12 tasks resolve a 1.5-point difference and 26 tasks a
1-point difference at 80%):

| Held-out band tasks | 15 points | 20 points | 25 points |
| --- | --- | --- | --- |
| 8 | 0.18 | 0.24 | 0.41 |
| 12 | 0.32 | 0.46 | 0.63 |
| 16 | 0.39 | 0.61 | 0.78 |
| 20 | 0.50 | 0.75 | 0.89 |
| 25 | 0.60 | 0.81 | 0.93 |

So the nominal 18 tasks see a 25-point effect about four times in five and a 20-point effect about two times in
three. A 15-point effect needs about 40 band tasks. These are the sizes the read-out quotes when an interval includes
zero.

**The Pareto read-out.** Per arm: quality (judge mean or hidden pass rate), deployed cost (mean priced USD per task
run, every call counted, failed runs included; `orchestrator/providers/price_table.json`, frozen at the S7 approval),
calls, tokens, wall time, completion. Dominance by the driver's definition with `tau_q` = 0.5 judge point (5 points
of pass rate under the fallback) and `tau_c` = 10% (`selection.TAU_Q`, `TAU_C`). Judge, screen and search spend are
evaluation cost, reported apart.

**"Seed selected", frozen here.** A finalist is selected when all hold: (1) it passes the Holm-adjusted test against
`direct_haiku`; (2) its runs complete at least 95% of the time; (3) no confirmation arm dominates it; (4) its file is
under 50 lines. The **primary seed** is the selected finalist with the highest quality (ties: lower cost); the others
selected are runners-up. Each is recorded with its program sha256, quality, cost, intervals and dimension list
(roles, models from `claude-haiku-5-5`, `gpt-6-luna` and `claude-sonnet-5-5`, efforts `low`, `medium` and `high`,
each prompt's sentences, structure edits under the line limit). **None selected:** "no seed confirmed at this
size", with each finalist's interval and the band size that would resolve it; the best-quality undominated arm is
handed on, labelled unconfirmed. Either outcome is a decision, not a stop.

## 8. Stages, caps and timeline

**Original schedule, superseded on 11 December.** The dates and capacity
estimates below preserve the registered design. No stage starts from a
calendar date. The latest [ledger entry](#13-ledger) governs priority.

Nominal sizes: N = 45, b = 0.5, M = 10. Priced USD are metered tokens times the frozen price table, not bills.
Central figures use FT-1's per-run costs (Haiku 0.04, Luna 0.03, Sonnet 0.42; extra Haiku calls 0.03, a Luna review
0.02, a Sonnet repair 0.30) and study 1's judge costs (Haiku 0.025 and Sonnet 0.18 a batch). Every call reserves
FT-1's worst case (Haiku and Luna 0.50, Sonnet 1.50; judges 0.50 and 1.00); a start is refused when settled spend,
in-flight worst cases and its own would pass the ceiling. **Claude window share** uses FT-1's upper bound of about
1.3 points of the seven-day window per priced Claude dollar (Haiku and Sonnet weights not measured separately).
**Codex window share** per Luna call is not measured; FT-1's readings bound it at about 1.7 points per agentic call,
and S1 measures it.

| Stage | When | What | Calls (nominal) | USD central / ceiling | Claude window | Codex window | Wall |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S0 build | now to 12-15 | section 9's build; stand-in rehearsal; wide-check replay; simulator | 0 | 0 / 0 | 0 | 0 | about 4 dev-days |
| S1 Luna smoke | 12-13 to 12-14 | `direct_luna` and `check_repair_luna` once on `4618696441-withheld` (outside the family; Luna failed its visible node in FT-1, so the repair path runs) | Luna ≤ 4 | 0.10 / 2 | 0 | 2 to 7 points | 1 h |
| S2 Luna screen | first freeze (12-15 20:00) to 12-16 | `direct_luna` once per task | Luna N = 45 | 1.35 / 5 | 0 | 25 to 75 points | 3 h |
| S2L Luna probe (optional) | 12-16 to 12-17, only if the Codex meter reads ≤ 60% after S2 | `check_repair_luna` once per search-side task (a placement point of row 4), paired with S2; feeds the simulator only | Luna ≤ 3 × 0.4N = 54 | 0.90 / 4 | 0 | 20 to 40 points | 3 h |
| S3 Haiku smoke | 12-16 09:00, on the coordinator's word | the nine programs (eight candidates and `direct_sonnet`) once on `4618696441-withheld` | Haiku ≤ 16, Luna ≤ 3, Sonnet ≤ 1 | 0.95 / 8 | 1.2 points | 2 points | 3 h |
| S4 Haiku screen and calibration runs | 12-16 to 12-17 | `direct_haiku` twice per task; `direct_sonnet` once on the 20 calibration tasks and once on each other all-fail task | Haiku 2N = 90; Sonnet ≤ 20 + 0.2N = 29 | 13.10 / 25 | 17 points | 0 | 10 h |
| S5 judge gate and allocation freeze | 12-17 to 12-18 | Haiku judge on 20 pools and 10 retests; Sonnet judge only if Haiku fails; G3 with its top-up rule; the simulator rebuilt and the rule frozen | judge Haiku ≤ 32; judge Sonnet ≤ 32; Sonnet top-up ≤ 20 | 0.80 / 30 (USD 14.20 more if the Sonnet judge and the top-up both run) | 1 point (up to 19) | 0 | 1 day |
| S6 search | 12-18 to 12-20 | eight candidates × B_s × r_s, task by task; selected judge on every run | Haiku ≤ 16 × 27 = 432, Luna ≤ 81; judge ≤ 45 | 15 / 40 | 16 points | about 81 calls' worth | 1.5 to 2 days |
| S7a second-freeze screen | 12-22 20:00 to 12-23 | the band rule's runs on the new tasks | Luna 10, Haiku 20, Sonnet ≤ 3 | 2.40 / 8 | 3 points | about 10 calls' worth | 4 h |
| S7 confirmation | 12-23 to 12-28 | section 7's arms on the held-out band; selected judge | set by formula at the finalists' row: per task ≤ 40 Haiku, 16 Luna, 13 Sonnet worst case; nominal 18 tasks | 32 / 80 | 40 points (57 if the Sonnet judge is selected) | 100 to 290 calls' worth, by the finalists | 4 to 5 days |

**Totals, central:** about USD 69 priced (USD 63 Claude, about 80 points of Claude window across two weeks; USD 6
Luna, about 260 Luna calls). Ceilings sum to about USD 200 and are reservation bounds, not forecasts.

**Original allowance before the 2026-12-16 reset:** S0 entirely; S1; S2 after the first freeze; S2L if the Codex meter
allows; continued mining for the second freeze; the wide-check replay and the prior simulation (done, section 5).
Nothing calls Claude before 09:00 PST on 2026-12-16.

**Original Claude window allocation for the week of 12-16 (superseded).** S3 to S6 take the fresh window
first: about 35 points central (about 55 if the Sonnet judge and the calibration top-up both run), so S6 ends about
12-20 without waiting for the 12-23 reset. L3 starts only after S6 is done, or on the coordinator's word; its gate
(launch below 0.20) then needs the coordinator's ruling, since this line will have used the window first. S7 runs
in the window that opens on 12-23. This line's 0.85 stop applies to every stage.

**Pause rules (every stage).** FT-1's: a usage limit, paid extra usage or a Codex credit balance pauses every start;
the unit in flight finishes or is cut (a cut unit is void at its worst case); resume with `--after-limit` after the
vendor's reset. Claude: no new start once any unit's `rate_limit_event` reads 0.85 or more (the 0.90 owner reserve
stays untouched). Codex: no new Luna-bearing start once a Luna unit's own records
read 85% or more of the weekly window (read from the unit's records inside its private home before cleanup, never
from `~/.codex`). Login tokens: a unit starts only if the token outlives its wall-clock limit plus 15 minutes; a unit
refused for token life starts after the refresh with nothing reserved. S6 and S7 run task by task, every arm and
trial of a task before the next, so a pause leaves a balanced prefix and the read-outs use complete tasks only.
**Stops:** another model's answer, more physical calls than reserved, a failed wiring smoke, or a
`STOP seed-select` row. No retry, no redraw, no top-up other than section 3's.

## 9. What is reused, and what must be built

**Reused, not rebuilt.**

- *Tasks and audit:* L3's kit, `experiments/plan_apply_check/l3/` (the list, audited copies, oracle record) and
  `l3_tasks.py` (mining, study 2's Tasks 6 to 9, the oracle check), branch `pivot/plan-apply-l3`; study 2's packages
  in `experiments/seed_set/tasks/`.
- *Runner parts:* [FT-1's launcher](../../experiments/ft1/README.md) (`experiments/ft1/stage_a.py`: the ledger, the
  pause, resume and stop rules, the launch checks, the collection, the usage-limit rules, the wiring gate, the
  metering) and harness evolution's `experiments/harness_evolution/pilot.py` (branch `pivot/harness-evolution`: the
  helpers for units that hold two CLIs: launch environment, binding check, Codex audit beside Claude, collection,
  calls by CLI), imported, not copied; `run_pilot.sh`'s `env -i` launcher pattern. The cell functions (reserve,
  prepare, run, settle, audit, price, score) are re-implemented over a per-program model table, since `pilot.py`
  binds every Claude call to Haiku and reads its own task rule and package location.
- *Harness and kit parts:* `experiments/compare/` (`prepare.run_arm`, `sandbox.py`, `scan.py`, `pool.py`,
  `summarize.py`, `score_functional.orc`); `experiments/seed_set/` (`units.py`, `host.hidden_check`,
  `programs/dev_check.py`, `programs/reset_clone.py`, `programs/common.orc`, `gates.py`, `selection.py`, the report
  shape of `seeds.py`, `blinding.py`); FT-1's `DENIED_TOOLS` and CLI pins.
- *Programs:* harness evolution's `pilot_programs/` and `seeds/candidates_select.orc`.
- *Allocation:* the rule functions of `experiments/harness_evolution/allocation.py`.
- *Pricing:* `orchestrator/providers/price_table.json` through `pricing.load_price_table`.
- *Ledger:* FT-1's format, with `APPROVE` and `STOP` rows the launcher parses.

**Built (zero spend, test-first, each reviewed by a reviewer who is not its author), about 1,100 lines with tests:**

| Item | Size | Where |
| --- | --- | --- |
| The ten programs (the eight candidates, `direct_sonnet` and `check_repair_luna`; most copied, three adapted) and their stand-in tests | 10 files under 50 lines, about 200 test lines | `experiments/seed_select/programs/` |
| `ws.py`, the save and restore boundary `best_of_2` needs (no reviewed boundary exists; the reason harness evolution did not run its seed 3) | about 60 lines | same |
| The wide check: a boundary `wide_check.py` that runs the visible node plus the existing-test nodes the runner writes into a git-excluded `wide-check.json`, through `dev_check.py`'s own placing and running (study 2's kit is not edited, so no scoring path changes); and its zero-spend oracle on every task (the reference passes, the base fails) | about 60 lines | `experiments/seed_select/programs/` and the runner |
| The runner: the frozen list, split, screen and calibration rules, the stage cells, caps and approval parsing | about 450 lines | `experiments/seed_select/run.py` |
| The judge adapter: this runner's units into compare pools, the judge, the clone-id join, the gates | about 200 lines | `experiments/seed_select/judge.py` |
| The simulator over `allocation.py`'s rules | about 120 lines | `experiments/seed_select/allocation_sim.py` |
| The read-outs: screen, calibration, search, confirmation (sign-flip, Holm, bootstrap, the Pareto table) and the FT-1 wide-check replay | about 200 lines | the runner |

**Order of the build.** S0a, before S1: the programs, `ws.py`, the wide check, the runner with the stages S1 to S4,
the screen read-out, the FT-1 replay, the stand-in rehearsal. S0b, before S5: the judge adapter, the simulator and
the search and confirmation read-outs. Each lands on this branch with its tests.

**Dependencies:** `pivot/harness-evolution` (`pilot.py`, `allocation.py`, the programs) and `pivot/plan-apply-l3`
(the packages, the list) merged to `main` before the runtime is cut; the runtime is a detached worktree at that
commit, as FT-1's was.

### Using the offline readouts

Run `python -m experiments.seed_select.judge prepare-calibration` to prepare the blind first and retest pools. Use `join-pool` on each set of returned ratings, then `evaluate-calibration` for the staged judge decision. Each command's `--help` lists its input paths. The gate binds the frozen family and its ledger prefix. Once the gate selects Sonnet, pass `--judge claude-sonnet-5-5 --gate G --family F` to `prepare-pool` for the search or confirmation.

In the commands below, `F` is the first family manifest, `F2` the second, `G` the calibration gate and `L` the study ledger. If S5 selects equal paired allocation, pass its simulation report (`SIM`) and the trial budget recorded for S6 (`BUDGET`). The resulting draft includes per-model call counts.

```sh
python -m experiments.seed_select.schedule --stage s6 --family "$F" --gate "$G" --ledger "$L" --simulation "$SIM" --allocation-rule equal_paired --budget-units "$BUDGET" --out s6-schedule.json
```

For a judged stage, combine its joined pools and give the combined receipt to the readout. `J` is the selected judge and `S` is the schedule for that stage. Set `RESULT` to its output path, such as `s6-result.json` for search.

```sh
python -m experiments.seed_select.judge aggregate-ratings --joins joined-*.json --judge "$J" --ledger "$L" --family "$F" --out ratings.json
python -m experiments.seed_select.selection_readout --family "$F" --schedule "$S" --ledger "$L" --gate "$G" --ratings ratings.json --out "$RESULT"
```

Under the qualified hidden-test fallback, omit `--ratings`. Omitting `--gate` produces a measure-free report. Rehearsals carry their execution mode through these receipts.

After S7a, build the confirmation draft with the completed S6 readout, the second family manifest and the ledger containing the second screen.

```sh
python -m experiments.seed_select.schedule --stage s7 --family "$F" --gate "$G" --ledger "$L" --second-family "$F2" --search-readout s6-result.json --out s7-schedule.json
```

## 10. Relation to other lines

- **L3** shares the family and the scorer and runs Opus-planned against Opus alone after the reset. Its records are
  never pooled here; its Opus results are quoted beside the confirmation's per-task table as a ceiling reference.
  The original ordering in section 8 is superseded. L3 keeps its [separate launch decision](2026-12-09-agent-plan-and-apply-plan.md#ledger).
- **Harness evolution's experiment 2** (eight harness programs, 12 study-2 tasks, three trials, 288 cells, waiting
  for the Claude reset) asks the same question with the same programs on tasks of which nine are in L3's list (in
  their unaudited form). Run separately, it spends about USD 180 of Haiku and Luna on the same windows and puts runs
  of family tasks outside this split. **Folded into this plan** (coordinator's ruling 2): it does not launch; its
  operator holds; its programs are rows 1, 2, 4, 5 and 6 here and its contrasts come out of the search as a
  by-product. Its `pilot.py` binds one Claude model (Haiku), its own task rule and package location, so it is not
  used unchanged: this plan's runner imports its two-CLI helpers and FT-1's ledger, pause, launch-check, collection
  and wiring-gate functions, and re-implements the cell functions over a per-program model table (section 9).
- **FT-1 stages B and C** (forks) wait behind this line (coordinator's ruling 6).
- **Seed-set study 2:** its probe is closed by this plan (ledger); its 22 tasks reach this plan through L3: 15 are in
  L3's list, and 7 were screened out on FT-1's records (two of those serve as smoke tasks here). Its records are never
  pooled.
- **The long-horizon family** (Terminal-Bench 4 tasks with Haiku success 10–30%, its own container harness and
  relay) is not folded in: it uses another harness, task format and credential route, so folding it in is not
  cheap. It is related in two ways. The seeds keep the plain `(task, repo)` interface, so a later adapter can run
  them there as a transfer check under that line's own plan. And it is the fallback family if this one's band is too
  thin or its calibration fails (section 11, risks 1 and 2): long tasks are where check-and-repair and review have
  most room.

## 11. Risks and mitigations

1. **The band is too thin** (FT-1: one or two of eight in band; the T1 and T2 tasks may be easier). Mitigations: the
   second freeze adds held-out tasks; four runs a task in the confirmation; the graded judge score; the read-out
   gives the band size that would resolve each interval. If fewer than 8 held-out band tasks exist after the second
   freeze, the confirmation still runs and reports what it can, and the coordinator weighs the long-horizon family.
2. **The stronger-arm advantage is not observed** (Sonnet ≈ Haiku). Mitigations: the outcome-blind subset; the one
   declared top-up; then `claude-opus-5-5` as the stronger arm on the calibration subset only (coordinator's ruling
   8, the reason in the ledger). Still short: no quality claim on this family; measure-free figures only; the line
   moves to the long-horizon family.
3. **The judge fails its gate.** Hidden tests become the primary measure, labelled; nothing else changes.
4. **The Claude window.** This line takes the fresh window first and L3 follows; the owner's own sessions share
   it. Mitigations: the 0.85 pause; S7 placed in the week of 12-23; balanced task blocks.
5. **The Codex window per Luna call is unmeasured** and may be large (about 260 Luna calls in all). Mitigations: S1
   measures it from the units' own records; the 85% pause; Luna stages spread over three Codex windows (resets
   12-17 and 12-24 at 10:34 PST); balanced blocks.
6. **The search set is small,** so a wrong three may go forward. Mitigations: top three, not one; the simulator's
   inclusion rates (section 5); the held-out confirmation makes the claim.
7. **The winner's curse.** Held-out tasks never touched by the search; a fixed confirmation size; screen runs never
   reused as observations.
8. **The wide check changes the task for check-using candidates** (it names existing tests). Those tests are in the
   seeded tree and the statement already says they must keep passing; the check is a structure's step, as a review
   is.
9. **Login token life, tool-surface drift, scan false positives, machine load:** FT-1's rules (the token guard, the
   tool denial and the wiring smoke, the standing `git grep` rule for scan hits, four units in flight and the 240 s
   hidden-node bound).
10. **Network reach and contamination:** inherited from the harness (web tools denied, the scan; the network is not
    unshared), stated in every read-out.
11. **Unmerged dependencies:** the build starts on a branch that merges both; the runtime is cut only after.
12. **Overlap with experiment 2 or FT-1 stage B:** both held behind this line (section 10).

## 12. Decisions taken

The coordinator's rulings of 2026-12-10 (the [ledger](#13-ledger)) settled every open decision of the first draft:
this line first at the reset and L3 after S6; harness evolution's experiment 2 folded in; `escalate` a dimension,
leaving eight candidates; judges in sequence and the screen in place of G1/G2; the second freeze and its mining;
FT-1 stages B and C behind this line; the pointer rows written on this branch; Opus as the stronger arm if Sonnet
fails the calibration, then the long-horizon family; S1, S2 and S2L approved in size; the two branches merged to
`main` as the build needs them.

## What this plan makes harder

- Seeds are tuned to small check-withheld changes in this repository and to the wide check.
- Study 2's probe and harness evolution's experiment 2 do not run as planned; L3 and FT-1's later stages wait.
- The held-out side and the second freeze's tasks are spent on one confirmation; a later claim needs fresh tasks.
- The runner depends on two branches' kits, which are not public interfaces.

## 13. Ledger

Approval rows take this form, which the runner parses (a row whose first cell is a date):

```
| YYYY-MM-DD | APPROVE seed-select scope=<s1|s2|s2l|s3|s4|s5|s6|s7a|s7> runtime=<commit, 9 or more hex> caps=haiku:N,luna:N,sonnet:N,judge-haiku:N,judge-sonnet:N ceiling=USDx | <whose words> |
```

A row `| <date> | STOP seed-select | ... |` stops every start.

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-12-10 | This plan written (design_plan, an Opus 5.5 subagent; 0 provider calls, USD 0) | The main line from 2026-12-10, on the owner's words of that day. Written on Opus at the coordinator's brief; the standing rule puts planning on Fable. The coordinator's corrections of the same day are applied: the judge as primary measure with hidden tests as fallback and control; seed files under 50 lines with `common.orc` exempt and frozen; structures as arms and placements as dimensions; the long-horizon family related, not folded in. |
| 2026-12-10 | Seed-set study 2's arm-separation probe closed, superseded by this plan (for the coordinator to confirm and to mirror in study 2's ledger) | The probe's spend row (2026-12-07) is used up as it stands: one pair ran, void (2 calls, USD 1.50 priced), and no further start is made under it. Its 22 kept tasks move here through L3's freeze: 15 are in L3's list; 7 (`12ea8483f0`, `c68c574e64`, `30b990b4ca`, `47fa3b42f9`, `23c53f56f7`, `3523bab32e`, `4618696441`) were screened out by L3 on FT-1's records, and `4618696441` serves here as a smoke task outside the family. Study 2's records, ledger and roots are not read or written by this line, and nothing is pooled. |
| 2026-12-10 | Prior allocation simulation (planning; zero spend) | Section 5's table: at K = 9 and 11 or 16 band tasks, equal paired allocation includes the truly best in its named three 0.86 to 0.96 of the time, top-two Thompson 0.82 to 0.93, top-three successive elimination 0.83 to 0.94. Equal paired allocation is the default; S5 rebuilds the simulator on the screen's outcomes and keeps it unless section 5's rule says otherwise. |
| 2026-12-10 | No spend approved | Nothing starts before the build and its review, the stand-in rehearsal, the merges of section 9, and an approval row per stage with its caps written before its first call. No Claude call before 2026-12-16 09:00 PST. |
| 2026-12-10 | Plan accepted with the coordinator's rulings 1 to 10 (coordinator, for the owner to reverse; applied in this revision by the implementer; zero spend) | **1** Seed selection first at the reset, L3 after: S3 to S6 take the fresh window first; L3 starts only after S6 is done or on the coordinator's word; this line's 0.85 stop applies to everything; S6 no longer slips to 12-23. **2** Harness evolution's experiment 2 folded in; its operator holds; its `pilot.py` used if it fits with little change, otherwise what fits is reused and named (section 9). **3** `escalate` is a dimension, not an arm (the owner's rule that placements are dimensions around a seed): eight candidates; the Sonnet-repair placement is a declared dimension of `check_repair`. **4** Judges in sequence, Haiku first, Sonnet only if Haiku fails; the screen replaces study 2's G1/G2. **5** The second freeze at 2026-12-22 20:00 PST and its mining (the L3 operator already mines T1/T2 candidates). **6** FT-1 stages B and C wait behind this line. **7** The pointer rows (study 2's ledger, `AGENTS.md`, `docs/index.md`) written on this branch. **8** If the Sonnet-over-Haiku calibration fails, `claude-opus-5-5` becomes the stronger arm for the calibration subset only, its reason in this ledger; the long-horizon family is the fallback after that. **9** Spend approved: S1 (at most 4 `gpt-6-luna` calls, priced ceiling USD 2), S2 (at most 45 `gpt-6-luna` calls, USD 5), and S2L if the Codex weekly meter reads 60% or less (at most 54 `gpt-6-luna` calls, USD 4); each stage's caps row is written before its first call; Codex readings only from the `codex` CLI or a call's own records, never session files; Claude stages S3 and later need the coordinator's word at the reset. **10** `pivot/seed-select` made ready to merge (S0 build, tests, stand-in rehearsal); the coordinator merges `pivot/plan-apply-l3` and `pivot/harness-evolution` as the build needs them. The prior simulation was run again at K = 8 (section 5's table); the ordering is unchanged. |
| 2026-12-10 | S0 wide-check replay completed, zero provider calls and USD 0 | All 32 original FT-1 finals joined by package, arm, run record and patch digest. The wide check detected 4 of 6 hidden failures, exactly the four the narrow check detected. Both missed the pipeline and Sonnet finals on `4618696441-withheld`. All 26 hidden-passing finals passed the wide check. The reference passed and the untouched base failed for all eight packages. The 40/60 split and eight-candidate allocation still apply. [Per-cell results and provenance](../../experiments/seed_select/ft1_wide_replay.json). |
| 2026-12-10 | S0 existing-check nodes, verified against the packaged visible-check fixture | Some existing controls live in the fixture that the visible check temporarily places over the seeded tree. The wide check includes these controls from the already-approved fixture and excludes every hidden fail-to-pass node except the designated visible one. All 32 historical replays used this definition. The original family and scoring packages keep their digests. |
| 2026-12-10 | S0a runner and S1 rehearsal, zero experiment spend | On `d1614bf3522a`, `python -m experiments.seed_select.rehearsal` ran the normal stage through its launcher with synthetic logins and scripted executables. The direct Luna stand-in failed the hidden check in one call. The repair placement passed in two. Repeating S1 preserved both settled observations and added zero starts. Result on this host: `/home/ollie/seed-select-results/s0/s1-rehearsal-03/rehearsal.json`. The earlier rehearsal exposed a false rejection of pytest output when the compiler logged ERROR; the harness now recognizes pytest's own failure summary. The sample passed on seed 113477 (2,911 passed, 104 skipped). |
| 2026-12-10 | Before screen outcomes, an extreme difficulty classification requires three valid screen observations | A task with two passing observations and a void stays in band, as does one with two failures and a void. The plan excludes a task as too easy only on three passes and calls the stronger arm on three failures. The same rule applies on the search and held-out sides. |
| 2026-12-10 | The S1 live launch still requires host-only subscription authentication | The inherited comparison launcher copies its login into the worker's Bubblewrap home. The current credential rule keeps it in a host process. The standalone S1 rehearsal uses generated stand-ins and a synthetic home. The live stage stays closed until the host transport has passed its own checks. The S1 spending limit remains four Luna calls and USD 2 priced. |
| 2026-12-10 | S0a screen and analysis inputs fixed before any candidate observation | The sealed family includes its tiers, split and ordered calibration subset. The screen distinguishes unfinished cells and pending scan adjudication from terminal voids. When all three direct runs fail and the required Sonnet result is void, the task remains unresolved and contributes to neither band's analysis, under the rule that a Sonnet pass is required. S4 reports wide-check failures over measured direct Haiku finals on retained tasks, with the checked and scheduled denominators. |
| 2026-12-10 | S0a provisional language-task oracle check | On `d1614bf3522a`, the eight compiler and typing packages in `/home/ollie/seed-select-results/s0/wide-language.json` had 752 passing reference test cases in total. Each untouched base failed its designated assertion, with zero omitted control selectors. Each receipt passed the kit's runtime, package and scoring-path check. These eight pre-freeze checks exercise the apparatus. The final family still takes the scheduled freeze and its own runtime-bound receipts. |
| 2026-12-10 | Independent host transport feasibility review, zero experiment spend | The pinned Codex CLI accepted the isolated profile and produced the public schemas. A benign candidate edit failed at native sandbox startup on this host. The standard interface has no verified token-expiry receipt yet. S1 remains unstarted. See the [host transport plan and its reviewed dependencies](2026-12-10-seed-selection-host-transport-plan.md#review-focus). |
| 2026-12-10 | S0a integration verification and simulation provenance | The S1 rehearsal on `4606e77672b5` identifies its observations and prices as synthetic, including after re-entry. The runner keeps rehearsal and live stage identities in separate ledgers. The direct attempt used one stand-in call and failed the hidden check; the repair used two and passed. Standalone report: `/home/ollie/seed-select-results/s0/s1-rehearsal-05/rehearsal.json`. The dependency integration passed the broad sample on seed 2070 (2,913 passed, 104 skipped). Its earlier runs exposed a process-disappearance race in a test helper and a one-second helper startup timeout under load; the process-disappearance case was fixed and both narrow tests passed. |
| 2026-12-10 | Native protocol handshake with an empty synthetic account | On the reviewed 0.171.0 binary, a network-isolated `app-server` accepted `initialize` over stdio, then `account/read` returned a null account and required OpenAI authentication. No login, threads, turns or provider requests. Receipt: `/home/ollie/seed-select-results/s0/transport-review/public-stdio/result.json`. This verifies the local client protocol only. |
| 2026-12-10 | Clarified the single diagnostic finalist before any search outcome | Apply the search advantage rule among structures with at least 95% completion. If none qualifies on both conditions, confirm the highest-quality structure reaching 95% completion when available. If every structure falls below 95% completion, confirm the highest-quality observed non-baseline structure as the one diagnostic finalist and disclose its completion. Without usable paired observations there is no ranking. Confirmation still requires at least 95% completion, Holm, the Pareto condition and the line limit. This ruling keeps section 5's single diagnostic place within the planned cap. |
| 2026-12-10 | S5 simulation target clarified before any screening data | All eight programs consume the simulated budget. Its inclusion event is whether the best non-baseline structure on the 40 fresh simulated tasks reaches the named structural finalists. Direct Haiku and direct Luna already reach confirmation automatically. The simulated search uses binary outcomes, treats simulated runs as complete, applies the strict advantage over direct Haiku and keeps a single diagnostic structure when needed. Section 5's historical planning table retains its original eight-arm calculation. The live S5 comparison uses the same clarified target for all allocation rules and effect scenarios. |
| 2026-12-10 | S0b search allocation rehearsal, zero experiment calls | On `cdbf096c4` the S5 CLI used the canonical FT-1 receipt (eight direct Haiku observations, six passes) and an explicitly synthetic S4 screen with two search-band tasks. Each of the three declared effect scenarios used 400 repetitions and 40 fresh simulated tasks per repetition. Two invocations with seed 20261210 returned byte-identical JSON. Report: `/home/ollie/seed-select-results/s0/allocation-rehearsal/structural-committed.json`. The kit reserves the empirical allocation choice until the real family and S4 screen exist. |
| 2026-12-10 | S0 family cutoff tooling independently verified | On `7238626f8`, both freeze commands read the locally published L3 list and its package/oracle evidence at the scheduled second. The second manifest binds the first and admits only new published IDs as held-out. A dated empty delta is valid. Fifty-eight runner tests passed. A read-only historical check at 11:40 PST recovered `b71875f68f6d` and all 31 matching package digests. Neither study freeze was performed. |
| 2026-12-10 | S0 end-to-end S3 rehearsal, zero experiment spend | In the first synthetic rehearsal eight programs settled; preparation refused the Sonnet reference because the command omits the default Claude model. The stopped ledger remained closed on re-entry. On `1f023e394534` the record and environment still have to match the expected model. A fresh S1 and S3 rehearsal passed all nine S3 units, including Sonnet, with 14 Haiku, 1 Sonnet and 3 Luna stand-in calls. Re-entry left all nine settlements and the entire readout unchanged. [S3 rehearsal receipt on this machine](/home/ollie/seed-select-results/s0/s3-rehearsal-02/verification-summary.json). |
| 2026-12-10 | S0b independent review of the offline calibration gate | On `d277b0029`, the public offline commands exercised Haiku alone, failed Haiku followed by Sonnet on the same calibration batches, and canonical aggregation of multiple tasks and batches. Known false-qualification cases were rejected, including incomplete original coverage, a forbidden-model observation, early top-up success, rerated original scores, and a top-up with no ratings. Sixteen focused judge tests passed. These are apparatus checks using synthetic receipts. |
| 2026-12-10 | Search and confirmation rehearsed through the public CLIs | The historical FT-1 receipt and a synthetic S4 screen supplied 400 simulation repetitions per scenario. S6 scheduled 12 search tasks across eight arms with two trials each (192 cells). S7 replayed S6 and completed 117 cells on nine held-out tasks including one from the synthetic second freeze. The readouts marked both decisions as rehearsal outcomes. Cost or mode mismatches and a premature live start were rejected. Zero experiment calls and USD 0. The coordinator repeated both CLIs from `b527d6c04` and verified the source digests and each distinct start, preparation and settlement. [Combined receipt on this machine](/home/ollie/seed-select-results/s0/pipeline-b527d6c04/verified.json). |
| 2026-12-10 | Offline selection kit merged to local main | On `b527d6c04` all 198 seed-selection tests passed. The harness dependency passed its 165 focused tests. The broad sample passed with seed 268417 (2,918 passed, 104 skipped). Local `main` advanced to `5e24f948d`, including harness `805c5de88` and the published L3 inventory at `b71875f68`. The live runtime and both dated family freezes remain pending. |
| 2026-12-10 | S1 offline receipt reader independently reviewed | On `317ae17aa`, 17 focused tests passed. The broad sample passed with seed 202452 (2,920 passed, 104 skipped). A CLI rehearsal retained the latest usage snapshot after interruption and left complete usage and answering identity unknown. It rejected duplicate starts and usage preceding the thread start. No live login, provider turn or stage reservation. [CLI receipt on this machine](/home/ollie/seed-select-results/s0/host-receipt-317ae17aa/verified.json). |
| 2026-12-10 | Pre-freeze wide controls on nine more published tasks, zero provider calls | On `7f202ca60`, all nine references passed (212 cases). Eight bases failed their designated test, including its parameterized cases. The ninth, `4da856acda-withheld`, stopped at collection because another test in the file imports the new display module. No existing selector was omitted. [Raw check on this machine](/home/ollie/seed-select-results/s0/wide-runtime-7f202.json). Before any study candidate outcome, the coordinator selected the fixture correction in section 4 to exercise the designated assertion on both anchors and all arms. The original collection failure remains unqualified. |
| 2026-12-10 | Verified the corrected visible fixture and pre-freeze controls | On `ef68f5654`, the designated test ran on both display-task anchors. The base failed when the second manager tried to create the same display file. The reference passed. The ordinary candidate preparation staged the same bytes as the wide oracle. All 18 reference/base pairs passed their wide qualification (17 published tasks plus the separate smoke task, 984 passing reference cases and 748 existing selectors with none omitted). The public S1 rehearsal passed on first run and on resume. All 62 runner tests passed. The broad sample passed with seed 175129 (2,920 passed, 104 skipped). Zero real provider calls and USD 0. [Aggregate receipt on this machine](/home/ollie/seed-select-results/s0/wide-ef68f5654-verified.json) and [ordinary candidate preparation](/home/ollie/seed-select-results/s0/view-ordinary-preparation-ef68f5654/verification.json). |
| 2026-12-10 | Five additional pre-freeze wide controls | On `ef68f5654`, the two resume/YAML cases, command bytecode evidence, run-reference typing and Unicode diagnostic rendering all passed on the reference (540 test cases). Only the designated visible test or its parameterizations failed on each base. The combined receipt accepts 22 of the 31 published task IDs plus the external smoke task. It binds the two original measurements and passed the runner’s per-task validation on all 23 entries (1,524 passing reference cases, 1,036 existing selectors). No family freeze, provider calls or spend. [Combined receipt on this machine](/home/ollie/seed-select-results/s0/wide-pre-freeze-23-ef68f5654.json). |
| 2026-12-10 | Portable S1 host check reproduced the native failure | On `e7a256e59`, Codex matched the pinned digest and strict startup reported 0.171.0. The native sandbox exited 101 before copying the synthetic candidate file. It reported a denied loopback operation and a path-type error while inspecting the synthetic result mount. S1 still needs a compatible host and the outstanding login-lifetime and per-turn accounting evidence. Independent review accepted the offline check. All 25 focused tests passed. The 10% sample passed with seed 160144 (2,921 passed, 104 skipped). Zero study provider calls and USD 0. [Portable host receipt on this machine](/home/ollie/seed-select-results/s0/transport-review/portable-e7a256e59.json). |
| 2026-12-10 | Corrected the terminal outcomes of the two repair placements and test-first before live runs | At `4b3bace0a`, the programs check the final repair and return its actual visible result. The call limits, candidate structures and independent hidden scoring are unchanged. Five of six new scripted public-CLI cases caught the old reporting errors. All six pass after the correction. At `7f27aeca1`, 137 focused runner/program tests passed; the 10% sample passed on seed 729039 (2,922 passed, 104 skipped). Two additional development prototypes and their separate paired pilot are tracked in the [seed improvement plan](2026-12-10-seed-improvement-pilot.md). Zero study calls or priced spend. |
| 2026-12-11 | Defer S2 through S7, including S2L and S7a | The owner approved the [research direction](../superpowers/specs/2026-12-11-orc-research-direction-design.md). It supersedes ruling 1 on priority at the reset. Keep S1 only for a selected comparison requiring the host proof. The [first replay](2026-12-11-consistency-decisions-plan.md) needs none. Preserve the study design and dated inventories. No stage launch, release of another line or transfer of budget follows from this decision. No experiment model used, 0 provider calls, USD 0. |
