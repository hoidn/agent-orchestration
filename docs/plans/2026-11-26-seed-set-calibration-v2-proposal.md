# Seed-Set Calibration: What Next After The Stop (Proposal)

**Status: decided on 2026-11-30 (section 6): Option 3, with its probe as a hard go/no-go and Option 1 as its exit. Written as a
proposal for the owner on 2026-11-26; it changes nothing in the
[seed-set calibration plan](2026-11-11-seed-set-calibration-plan.md), starts nothing and authorizes no spend by itself.**
That plan, its frozen gates and its ledger stay the authority; its calibration ended in a stop, and under its
2026-11-11 ruling there is no later redraw. Every option below that spends is a top-up after a null result and a
change to frozen gates, so it needs the owner's approval (`AGENTS.md`, "Experiment rules", budget delegation).
Deviation: written by an Opus 5.5 planning subagent, not the planning role's Fable model, because Fable's weekly
meter was high (coordinator, 2026-11-26).

Sources: the plan's ledger rows of 2026-11-26 ("judging complete; the readout is a stop" and "The hand reading of
the largest judge-against-test disagreements"); the frozen runtime's readout
(`/home/ollie/seedset-rt/experiments/seed_set/results/readout.md`, `calibration.json`, `probe-readout.json`);
and kit functions run read-only on the frozen records, named beside each figure. No provider call was made.

## 1. What the calibration showed

The calibration ran 100 candidate runs (80 `claude-haiku-5-5`, 20 `claude-sonnet-5-5`, all `direct.orc`) on 20
tasks (9 of tier T0, 11 of T2) and 60 judge calls (30 per judge) on 30 pools (20 first, 10 retest). All 100 runs
completed with a final patch; the visible check passed in 79 of 80 Haiku runs and 20 of 20 Sonnet runs; mean wall
clock 600 s a Haiku run and 79 s a Sonnet run (readout, "Runs"). Priced: USD 10.6495 for the tranche, including
USD 1.7086 for the 20 runs superseded by ruling R19 (readout, "Spend"; freeze row of 2026-11-26). With the 26
earlier calls (USD 3.6620, the plan's status header) the line has spent USD 14.31 priced on 206 calls.

**The judge gate** (`gates.judge_gate`, as the ledger row "judging complete" reports it):

| Check | Haiku judge | Sonnet judge | Threshold |
| --- | --- | --- | --- |
| V1 controls | passes: 18 of 20; reference 7.44, base 0 | passes, same figures | 18 of 20; ≥ 6; ≤ 1 |
| V2 reference rank | fails: 15 of 20 (2 missing tasks, 3 misses) | fails: 15 of 20 (same) | 17 of 20 |
| V3 retest | fails: 63 clones, mean 0.476, 14.3% differ by ≥ 2 | passes: 0.032, none ≥ 2 | ≤ 0.75 and ≤ 10% |
| V4 agreement with tests | fails: 0.743 (33 passing, 57 failing) | fails: 0.703 | ≥ 0.75 |

Neither judge passed, so the task gates G1 to G4 were not computed and the readout's decision is a stop.

**The arm comparison** (computed for this proposal). Records: `study.load_records` on the frozen study (the
calibration's 20 tasks from `layout.tranche_tasks`, models from `layout.load_arms`): 90 rated candidates in 18
tasks; the 10 runs of `ef68af8963-t0` and `c48d8fcc06` are incidents through their pools and left out.

- *Hidden tests:* `gates.tests_primary(gates.task_table(records, HAIKU, tasks))` gives a Haiku pass rate of 34.7%
  (25 of 72 runs) and Sonnet minus Haiku 9.7 points (Sonnet 8 of 18 runs), under the plan's 10-point line
  (`gap_ok` false). Only 4 tasks have 1 to 3 Haiku passes of 4. Each task has one Sonnet run, so one task moves the
  gap by 5.6 points: on `0e8d6f1e10-t0` Haiku passes 0 of 4 and Sonnet 1 of 1.
- *Judges:* `gates.task_gates(records, pools, judge, tasks)`, gate G3 (Sonnet mean minus Haiku mean over the 18
  paired tasks): +0.04 point by the Haiku judge, −0.24 by the Sonnet judge, against the 0.5 the gate needs. The same
  call gives 6 survivors of the 12 G1 needs, and a Haiku mean of 6.79 (Haiku judge) and 6.57 (Sonnet judge), above
  G2's band of 2.5 to 6.5. These are diagnostics of the task set, not quality figures: neither judge is qualified.

So the stronger arm's advantage is not observed on these 20 tasks, by either judge or by the hidden tests. Under
the owner's calibration rule this task set cannot qualify, whatever a judge does.

**What can be claimed:** measure-free figures only (runs, completion, visible checks, durations, tokens, priced
cost) and the apparatus findings below. No quality figure, no ordering of arms, no seed.

## 2. Root causes

1. **V4 pools across tasks.** `gates.v4_agreement` compares every hidden-passing candidate with every
   hidden-failing one over all tasks. In 13 of 18 tasks all five candidates fall in the same hidden class
   (counted over the records `study.load_records` returns), so almost every pair is between tasks. On four tasks
   every candidate fails hidden checks the statement barely names while the judges, scoring inside one batch, give
   7 or 8; those candidates then outrank hidden-passing ones of other tasks. Inside a task the judges mostly agree
   with the tests (the hand reading's own count over 24 pairs; not a harness figure).
2. **V2 counts a missing task as failing.** `gates.v2_reference_rank` divides by all 20 tasks. The two tasks lost
   to apparatus faults cost two of the five misses; with them present and meeting V2 both judges stand at 17 of 20
   (ledger row "judging complete", "Reading"). The other three misses are the judges marking the reference down for
   intended strictness or on a speculative point (`2aaf1ecc8e-t0`, `db209a27f3-t0`, `e0e53c4dda-t0`).
3. **Hidden tests unfit as functional evidence** (hand reading, rerun in scratch where marked):
   - double counting: `hidden_tests.txt` lists named tests and whole-file nodes, each run as its own call, so one
     failing test counts twice (`abb3d5e92c`, `cc4f804136` sit at 0.6 for one failing test); the fraction is not
     comparable across tasks, though the all-pass class is unaffected;
   - checks that pin literal prompt wording (`7d719eed79`, against this repository's test rule), an exception
     subclass (`e1b500dcb9-t0`), a fallback only the reference chose (`2aaf1ecc8e-t0`), a required field the
     statement does not ask for (`abb3d5e92c`), or a second authority check it does not name (`cc4f804136`).
4. **Statements at T0 and T2 do not name what the hidden tests check.** T2 is the commit subject plus file names
   (a recorded deviation); `d3f83ef4c4`'s statement is "close isolation policy validation gaps" and names neither
   gap its hidden tests check. A candidate cannot be expected to satisfy an unnamed check, and a judge reading the
   statement cannot see it either.
5. **Little variation among candidates inside a task.** Beside the 13 single-class tasks above, the four Haiku
   patches of `0e8d6f1e10-t0` share one gap (three distinct patch digests among four). Within-task agreement then
   has few pairs to rest on, whatever V4's form.
6. **Two apparatus faults, each costing a whole task.** A Haiku judge reason holding a lone surrogate character was
   refused by the transport (`provider_result_invalid`, `ef68af8963-t0` first and retest; the task is about
   escaping such characters). A Sonnet rating list out of the batch's order failed the join, and with it the whole
   pool (`c48d8fcc06` first). The frozen rule allows no retry.
7. **Task difficulty and form.** The ladder probe bisected: T2 gave 0 of 4 hidden passes, T0 gave 1 of 4, and T0
   was chosen and filled from T2; T1 and T3 to T5 were never probed (`probe-readout.json`, "first"). Every in-tree
   probe run ran the visible test itself (`self_check_share` 1.0), but the switch to the check-withheld form
   applies only to T1 to T4, so T0 kept the in-tree form. With the failing test in the tree, Haiku passes the
   visible check in 79 of 80 runs: a retry or repair workflow would have nothing to fire on, and Sonnet has little
   room to do better than Haiku.

## 3. Options

Per-call priced costs from this calibration (`spend.rows`, `spend.starts` and `spend.settled` on the ledger,
summed per tranche, kind and model; settled USD over calls): Haiku candidate USD 0.0186 (80 calls, USD 1.4845),
Sonnet candidate USD 0.1043 (20, USD 2.0865), Haiku judge USD 0.0221 (30, USD 0.6624), Sonnet judge USD 0.1569
(30, USD 4.7076). Harder tasks will cost more per call; the ranges below assume up to three times these figures
(an assumption, not a measurement). Hours are rough.

### Option 1: End the seed-set line with a measure-free report

- **Build:** a closing row in the plan's ledger and a disposition in the
  [current roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md): the measure-free figures of
  section 1, the root causes of section 2, the apparatus left usable. About 3 hours. Zero spend.
- **Claims:** measure-free figures and apparatus findings only.
- **Main risk:** the later program search has no calibrated seeds and no task family; the kit, the ladder and the
  judge route sit idle, and a later restart pays for the same lessons again unless this report carries them.

### Option 2: Re-judge the existing 100 patches under revised gates

- **Build (zero spend first, about 2 days):** the two apparatus fixes (strip or escape lone surrogates before the
  transport; match ratings by clone id, refusing only an unmatched rating); V2 with a missing task rebuilt once and
  then left out of numerator and denominator (at most two); V4 over within-task pairs only, with a minimum pair
  count; hidden sets with one node per test function. The kit's rule for a repeat after a stop is a new freeze
  and a fresh ledger, the old one moved aside (kit README, "Running a tranche again after a stop or a failed
  smoke"). Re-judging old runs needs one change beyond that: `layout.counted_runs` drops superseded runs by the
  ledger's history, which a fresh ledger lacks, so the 20 superseded and the probe runs would pool again; the new
  study needs an explicit run list taken from the old ledger and a `rejudge` tranche in `spend.CAPS`.
- **Spend:** 60 judge calls (30 Haiku, 30 Sonnet) on 20 first and 10 retest pools, about USD 5.4.
- **Reuses:** all 100 candidate runs, their patches and hidden results; no new candidate run.
- **Claims at best:** that one judge passes revised gates on these tasks. It cannot qualify the task set: the
  arms do not separate (section 1), and re-judging cannot change the hidden-test gap or which patches exist.
- **Main risk:** the gates and the hidden-check selection would be revised after seeing these ratings, so a pass
  is post hoc; and the spend buys a judge for a task family that cannot be used.

### Option 3: Redesign the task family and calibrate once more, behind a cheap arm-separation probe

- **Build (zero spend, about 5 to 7 days):** everything in Option 2's build except the re-judge path, plus:
  - a written fitness rule for hidden checks, applied by hand to every candidate task and recorded per task: a
    check counts only if the statement names the behaviour it checks and it does not pin wording, an exception
    subclass the statement does not name, or a choice only the reference made; a task left with fewer than two
    fit checks leaves the set;
  - statements that name every behaviour the kept hidden checks test, followed by the leak audit and the anchor
    stability run again (`leak_audit.py`, `anchors.py`);
  - tasks drawn from T3 and T4 in the check-withheld form, so that `direct` has no test to run and a workflow's
    check is the only executed signal. T3 has 19 usable tasks and T4 6 (the plan, "Changes since review 2"),
    25 in all; T4 and T5 together hold only 11 (readout, "Limits"). The package tree holds 57 check-withheld
    packages. If the fitness audit removes more than 5 of the 25, new tasks must be mined (Thread M item 5's
    method), which needs the harness to accept another candidate source;
  - an arm-separation probe before the calibration, and two Sonnet runs per task in the calibration.
- **Spend, in two approvals:**
  - *Probe:* 8 tasks, 2 Haiku and 2 Sonnet `direct` runs each, hidden tests only, no judge: 16 Haiku and 16 Sonnet
    calls, about USD 2 at this calibration's per-call costs, up to about USD 6. Go on only if Sonnet's hidden pass
    rate exceeds Haiku's by a margin frozen before the probe; otherwise end as Option 1.
  - *Smoke and calibration* (a fresh ledger needs a passed smoke again): smoke 10 Haiku, 1 Sonnet and 1 call per
    judge, USD 1.46 last time (readout, "Spend"); calibration 80 Haiku and 40 Sonnet candidates and 30 calls per
    judge, about USD 11 at this calibration's per-call costs, up to about USD 33.
  - In all about 225 calls and USD 15 to 45 priced, inside the delegation's size but still a top-up after a null.
- **Reuses:** the kit, the gates' code, the judge route, the price table and guards, the ladder's packages; no
  candidate run of this calibration (the tasks and their form change).
- **Claims if it passes:** a qualified task family and judge with an observed stronger-arm advantage, which is the
  precondition for asking to run the seed evaluation.
- **Main risk:** the fitness audit and the new statements shrink the supply below 20 tasks; T3 and T4 in the
  withheld form may be too hard for Haiku (the other end of G1 and G2); and within-task variation may still be too
  low for a within-task V4 to be assessed.

### Option 4: Make hidden tests the primary measure

- **Build (zero spend, about 3 days):** the node fix and the fitness audit of Option 3, and a readout that reports
  hidden pass rate as primary (`gates.tests_primary` exists). No judge.
- **Spend:** Option 3's probe and candidate calls without judges: about USD 8 to 25.
- **Claims:** differences in hidden pass rate only; no functional-quality claim.
- **Against it:** the owner's scoring decision of 2026-11-11 ("tests are brittle") and the experiment rule that
  the blind rubric is primary; the hand reading found brittle hidden checks of five kinds (section 2,
  item 3); and on this calibration the tests-primary figures fail too (4 tasks with 1 to 3 passes of 4, a gap of
  9.7 points). It needs the owner to change the rule. It would also leave the later search with a measure that
  rewards matching the reference's incidental choices.

## 4. Recommendation

**Option 3, with its probe as a hard go/no-go, and Option 1 as its exit.** The deciding fact is that the two
arms do not separate on T0 and T2: no judge or gate revision can repair that, so Option 2 spends on a family that
cannot qualify, and Option 4 changes the measure without fixing the tasks. The faults found are specific and
cheap to fix offline, and the probe tests the one thing that has never been observed here (Sonnet beating Haiku)
for about USD 2 to 6 before the larger calibration is asked for. If the probe shows no separation at T3 and T4 in
the withheld form, the line ends with Option 1's report and the probe's figures added to it.

What it makes harder later: the seeds would be tuned to the check-withheld form, which favours programs with a
check step by construction; this calibration's records cannot be pooled with the new one; the hand fitness audit
and hand-written statements add a reviewer's judgement to the task set, which must be recorded per task and
reviewed independently; and a task family built from 25 or fewer tasks leaves no reserve for a later redraw.

## 5. Decisions for the owner

1. Which option: 1 (end), 2 (re-judge), 3 (redesign behind a probe) or 4 (tests primary)?
2. For Option 3: approve the arm-separation probe (16 Haiku and 16 Sonnet calls, priced ceiling USD 6)?
3. For Option 3: may the calibration that follows a passing probe (about 195 calls, ceiling USD 40) be approved by
   the coordinating session under the delegation, or must it come back to you?
4. Accept the gate changes for a new study only: V2 with apparatus-missing tasks rebuilt once, then left out (at
   most two); V4 computed within tasks?
5. Accept a hand fitness audit of hidden checks, and statements that name every checked behaviour?
6. Sonnet runs per task in a new calibration: 1, 2 or 4?
7. Keep both judges (the Haiku judge adds about USD 0.7 a calibration), or the Sonnet judge only?
8. For Option 4: amend the experiment rule so hidden tests may be primary?

## 6. Decisions (2026-11-30)

Authority: owner, 2026-11-30, in the coordinating session: "i delegate decisions to you", said in reply to the coordinator's list of decisions waiting for the owner (this one among them). Coordinator's reading: it covers the decisions on that list; it changes no model rule (Haiku by default, Sonnet ceiling, no Fable), not the credential rule, and nothing that needs the owner's hands or the owner's knowledge of the account. The answers follow section 5's numbering; the coordinator decided them and the recommendation
of section 4 is the reason for the first.

1. **Option 3,** with Option 1 as its exit. The first study stays closed as its plan records: no redraw, no
   re-judging of its 100 patches.
2. **The arm-separation probe is approved in size only:** at most 16 `claude-haiku-5-5` and 16 `claude-sonnet-5-5`
   calls, priced ceiling USD 6, no retry. It may not start until the new study has its own plan (the zero-spend
   build of Option 3, the pass margin frozen before the probe, an independent review), its own paragraph in
   `AGENTS.md`'s experiment rules, and a ledger row with these caps written before the first call. It also waits
   for the weekly usage meters to reset (2026-12-04, 2 pm Pacific): on 2026-11-30 the account read 64% for all
   models and 93% for the coordinating session's own model.
3. **The calibration after a passing probe** (about 195 calls, priced ceiling USD 40) is approved by the
   coordinating session under the delegation, after the probe's result has been reported to the owner. A probe that
   does not meet its frozen margin ends the line with Option 1's report; there is no second probe.
4. **Gate changes, for the new study only:** accepted as section 5 item 4 states them.
5. **The hand fitness audit and the rewritten statements:** accepted, recorded per task, and checked by a reviewer
   who did not do the audit.
6. **Sonnet runs per task:** 2.
7. **Judges:** both are kept.
8. Not taken: the blind rubric stays primary and the experiment rule is unchanged.

Next: the new study's [plan](2026-11-30-seed-set-study-2-plan.md), written at zero spend. The seed evaluation still needs its own approval after a
calibration result.
