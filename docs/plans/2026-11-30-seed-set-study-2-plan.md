# Seed-Set Study 2: A Check-Withheld Task Family Behind An Arm-Separation Probe

**Status: plan, zero spend; nothing is built and nothing may start.** This page plans the second seed-set study
that the coordinating session chose on 2026-11-30 under the owner's delegation: Option 3 of the
[proposal](2026-11-26-seed-set-calibration-v2-proposal.md) (its section 3, decided in its section 6), with Option 1
as its exit. It owns this study's task family, thresholds, probe margin, caps, stop rules and [ledger](#6-ledger).
`AGENTS.md` ("Experiment rules") owns the calibration, cost, model and credential rules; the
[first study's plan](2026-11-11-seed-set-calibration-plan.md) stays the record of the first study, which is closed;
the kit's [README](../../experiments/seed_set/README.md) and the harness's
[README](../../experiments/compare/README.md) own the mechanics this plan extends. Commands named here are for this
machine and are not copyable examples. Spend is authorized only as the [ledger](#6-ledger) records, and today it
records none. Deviation: planning normally runs on the Fable model; this plan was written by an Opus 5.5 planning
subagent because the coordinating session's weekly meter stood at 93% on 2026-11-30.

## 1. Purpose, what the first study showed, and what this one may claim

**Purpose.** Qualify a task family of 20 small changes from this repository, in the check-withheld form, and a
blind judge, with the stronger arm's advantage observed, as the precondition for asking the owner to run a seed
evaluation. Before the calibration spends, a cheap probe on hidden tests alone checks the one thing never observed
in this line: that `claude-sonnet-5-5` does better than `claude-haiku-5-5` on these tasks.

**What the first study showed** (its ledger rows of 2026-11-26 and the proposal's sections 1 and 2). Its
calibration ran 100 candidate runs and 60 judge calls on 20 tasks of tiers T0 and T2, in the in-tree form. Neither
judge passed its gate: V2 failed on two tasks lost to apparatus faults (a lone surrogate in a judge reason; a
rating list out of order) and three judged references, V4 failed because it pooled candidates across tasks, and
the Haiku judge also failed its retest. The hidden tests double-counted nodes and checked behaviour the statements
did not name. Sonnet beat Haiku on hidden tests by 9.7 points and by neither judge, so the task set could not
qualify whatever a judge did.

**This study may claim**, if every gate passes: a qualified task family and judge on which Sonnet's advantage over
Haiku was observed, at this size. **It may not claim:** any seed, any ordering of workflows, any quality figure for
a workflow, anything beyond small changes in this repository at effort `medium`, or anything from the probe beyond
its per-arm hidden pass counts as a difficulty observation. If the probe misses its margin, the line ends with
Option 1's measure-free report plus the probe's figures. The first study's records are never pooled, re-judged or
recomputed here; its figures come only from its frozen runtime (`/home/ollie/seedset-rt` at `8e19f8e1`).

## 2. Zero-spend build

Every task runs with `experiments/thread_m/no_provider/` first on `PATH`, `PYTHONPATH` set to the working tree,
and no provider call; tests use stand-ins only. Each task is implemented test-first, reviewed by a reviewer who is
not its author, and merged to `main` on its own. Changes stay inside the existing kit (`experiments/seed_set/`) and
harness (`experiments/compare/`) modules; only Task 3 may reach the runtime. Order: Task 1 first; Tasks 2 to 5 in
any order; Tasks 6 to 9 in sequence after Task 5; Task 10 after Tasks 1 and 9; Task 11 last.

### Task 1: The second study beside the first's frozen records

- **Files:** `spend.py`, `layout.py`, `study.py`, `rules.py`, `gates.py` (the stop wording), the kit's README.
- **Change.** The spend ledger moves to `~/.local/state/seed-set-2/spend-ledger.jsonl` (`spend.LEDGER`; the lock and
  `host-temp.jsonl` follow it), so the first study's ledger stays where it is, untouched. The command-line defaults
  become `/home/ollie/seedset2-rt`, `~/seedset2-work` and `~/seedset2-pools`, so a forgotten flag cannot write into
  the first study's roots. `spend.CAPS` gains the tranche `arm_probe` (candidates 16 Haiku and 16 Sonnet, judges
  0) and holds this study's `smoke` (10 and 1; judges 1 and 1) and `calibration` (80 and 40; judges 32 and 32); the
  `redraw` tranche admits no start. `layout.PLANNED` gives `arm_probe` two `direct` and two `direct_sonnet` runs per
  task and `calibration` four and two; `layout.STUDY_TRANCHES` names `smoke`, `arm_probe` and `calibration`.
  `study.CALIBRATION_POOLED` takes the smoke's and the calibration's runs only, so no probe run is pooled. The
  smoke still gates the calibration (`rules.require_order`); the probe needs only the freeze (section 3).
- **Test first:** a 17th Sonnet `arm_probe` call is refused; any `redraw` start is refused; an `arm_probe` run is in
  no first or retest pool; with `--work` pointing at a root whose runs the new ledger does not hold, every start
  refuses (`rules.audit_ledger`); the ledger path is the study-2 path.
- **Exit:** the kit's tests pass; the README's "Before a tranche's first start" names the study-2 roots and says the
  first study is read only from its frozen runtime.
- **Makes harder:** the kit on `main` can no longer operate the first study's ledger or roots; anyone re-reading the
  first study must use its frozen runtime.

### Task 2: Ratings joined by clone id (apparatus fix 1)

- **Files:** `experiments/compare/summarize.py` (`join`), its tests under `tests/experiments/`.
- **Change.** A batch's ratings are matched to its listed clones by clone id, not by position. The batch is still
  refused when a listed clone has no rating, a rating names a clone the batch does not list, a clone is rated
  twice, or a score is invalid.
- **Test first:** a rating list in another order than the batch joins to the same ratings as the ordered list; each
  of the four refusals above still refuses.
- **Exit:** the harness's and the kit's tests pass; every other caller of `join` (the comparison harness's own
  tests and kits) is checked to accept the change.
- **Makes harder:** the order in which a judge lists its ratings is no longer checked by anything.

### Task 3: A lone surrogate in a provider result (apparatus fix 2)

- **First, reproduce at zero spend:** feed the first study's recorded Haiku judge result for `ef68af8963-t0` (read
  only, from its frozen pool records) through the same validation path and name the line that refuses it. The
  first study recorded `provider_result_invalid`; that code is raised by the runtime's result validation
  (`orchestrator/workflow/evaluated/providers.py`), and the only unpaired-surrogate check in the tree is
  `_canonical_json` in `orchestrator/contracts/closed_program/program.py`. So the fix is likely a runtime change,
  not a kit change (open point 1).
- **Change, at the point the reproduction names:** each unpaired surrogate in a provider result's string values is
  replaced by U+FFFD before validation, and the attempt's record counts the replacements. Paired surrogates and
  every other character are unchanged.
- **Test first:** a scripted provider whose `result.json` holds `"reason": "\ud800"` completes and its stored reason
  holds U+FFFD with a count of 1; a result holding an emoji (a valid pair) is stored unchanged with a count of 0.
- **Exit:** the reproduction passes on the fixed code; if the change is in the runtime, `specs/providers.md` says it
  in one sentence and the runtime's provider tests pass.
- **Makes harder:** a provider result is no longer byte-identical to what the provider wrote; the count shows where.

### Task 4: V2 and V4 for this study; a pool rebuilt once after a judging fault

- **Files:** `gates.py` (`v2_reference_rank`, `v4_agreement`), `study.py` (the pool rebuild), their tests.
- **V2.** A task's first pool lost to a **judging fault** (a judge unit that ended with a provider error that is
  not a usage limit, such as `provider_result_invalid`, or `summarize` refusing the pool's ratings) is rebuilt
  once, as `first.2`, from the same run records and judged by both judges, from the two spare judge calls per model
  in the calibration's caps (shared with a pool rebuilt after a usage-limit cut, as the kit already does). A task
  whose rebuilt pool is lost again, or that the spare calls cannot cover, leaves V2's numerator and denominator. At
  most two tasks may leave; with `k` left out V2 needs `floor(17/20 × (20 − k))`: 17 of 20, 16 of 19, 15 of 18; a
  third such task fails V2 for that judge. A task missing for any other reason (no usable run, contamination, an
  anchor failure) still counts as failing V2, as in the first study.
- **V4, within tasks.** Over each task's first pool, every pair of a rated hidden-passing and a rated
  hidden-failing candidate of the same task; the probability that the passing one scores higher (ties count half)
  over all such pairs must be at least 0.75. It is assessed only with at least 30 pairs from at least 6 tasks;
  otherwise it is "not assessed", which does not block, as the first study's ruling of 2026-11-11 set (open point
  3). The ten largest within-task disagreements are listed for a hand reading. Reason for 30 and 6: a task with six
  candidates gives at most 9 pairs, so 30 pairs need four tasks at the least and six tasks keep one or two tasks
  from deciding it; near 0.8 the standard error of the probability at 30 pairs is about 0.07, as coarse as the
  first study's 15 per class.
- **Test first:** V2 with two tasks left out passes at 15 of 18 and fails at 14; a third judging fault fails V2; a
  task with no usable run counts as failing; a fixture where cross-task pairing gives 0.6 and within-task pairing
  0.9 passes V4; 29 pairs, or 30 pairs from 5 tasks, is "not assessed"; a third rebuild is refused.
- **Exit:** the gate tests pass; V1 and V3 are unchanged (open point 4).
- **Makes harder:** the current gates no longer reproduce the first study's V2 and V4 figures.

### Task 5: Hidden sets with one node per test function

- **Files:** `build_tasks.py` (`write_package`, `leak_reason`'s caller), `tiers.py` (a step that rewrites the
  hidden sets of existing packages), their tests.
- **Change.** `hidden_tests.txt` lists one node per fail-to-pass test function of the fix and no whole-file node.
  For a check-withheld package the visible check's function is listed too: `direct` never sees it, and the
  whole-file node used to run it. The function nodes are those Task 6 keeps. The seeded-tree leak grep still runs
  over the hidden functions only, since the visible function's name is in `seed/dev-check.json` by design. The
  rewrite applies to the T3 and T4 check-withheld packages and to the smoke's (`194ad866a1-withheld`), and updates
  `withheld_sha256` in `tasks.jsonl`.
- **Test first:** a package whose test file holds the visible and two hidden fail-to-pass functions lists three
  function nodes and no file node; with one of them failing, the hidden fraction falls by exactly one node; the
  leak check passes a package whose visible name is in `dev-check.json`.
- **Exit:** the builder's and tiers' tests pass; `tiers verify` passes on the rewritten packages.
- **Makes harder:** the other test functions of a touched test file are no longer run, so a candidate that breaks
  one of them passes the hidden set (open point 2).

### Task 6: The fitness rule, applied by hand and checked independently

**The rule (frozen here).** A fail-to-pass test function is a **fit check** when all of these hold, judged from the
test, the fix and the commit message:

- **F1** it reaches the behaviour through an entry point a caller of the changed code uses (a public function, the
  CLI, the compiler or runtime surface), not a private helper whose name or signature only the reference chose;
- **F2** what it asserts follows from the change's intent as the commit message and the fix describe it: an outcome
  (accepted or rejected, a value, an effect, an error), not one way of reaching it;
- **F3** it does not pin the literal wording of a message, prompt or diagnostic, unless that text is itself the
  asked behaviour (a stable error code, a flag name, a documented output format);
- **F4** it does not pin an exception's class or subclass more narrowly than the behaviour needs, unless the class
  is part of the public contract the change sets;
- **F5** it does not pin a choice that only the reference made among choices the intent leaves open (a fallback,
  an order, a default, an internal name);
- **F6** a statement can name what it checks without dictating code (which function to edit, which line to write).

An unfit check leaves the task's hidden set. The visible check is the first fit check in the builder's rank order;
the package is rebuilt when that changes. A task with fewer than two fit checks leaves the study.

- **Record:** `experiments/seed_set/fitness.jsonl`, one row per audited task: the package id and commit; every
  fail-to-pass node with `fit` true or false and, when false, the rule it fails and one sentence why; the visible
  node; the sha256 of the statement (Task 7); the auditor; the reviewer and their verdict per node (`agree`, or a
  dispute with its reason); the coordinator's ruling on each dispute, which also goes into this plan's ledger; and
  `kept`.
- **Who:** one auditor reads all 25 tasks; a reviewer who did not audit reads every row against the test, the fix
  and the statement. Both are development subagents of the coordinating session, not experiment calls.
- **Check in code:** `tiers verify` refuses a package the study can draw, probe or smoke on (the smoke exempt from
  the audit) whose `hidden_tests.txt` differs from its row's fit nodes, whose row has fewer than two fit nodes, a
  node without the reviewer's agreement or ruling, or a statement whose sha256 differs from the row's.
- **Test first:** `tiers verify` refuses each of those four cases on fixtures and passes a sound row.
- **Exit:** 25 rows, every node agreed or ruled, the verify check passing.
- **Makes harder:** the task set now carries a reviewer's judgement, recorded per node; a later study that reuses it
  inherits that judgement or audits again.

### Task 7: Statements that name every checked behaviour

Each kept task gets a new statement, written by the auditor of Task 6 in the same pass and reviewed with it:

- **S1** it starts from the commit message and keeps what the message says;
- **S2** it names, for every fit check, the behaviour checked: the situation and the expected outcome (F2's terms);
- **S3** it names no test function or hidden test file and copies no assertion text; it repeats no 20-character
  line the fix adds (`build_tasks.statement_reason`, `leak_reason`);
- **S4** it names no file, function or line to change unless the commit message already does;
- **S5** it is plain prose of at least 80 characters.

The statement is the package's `intent.txt` (what the judges read) and the first part of `task.txt` (what the
candidates read), followed by the check-withheld paragraph the builder already writes. **Exit:** every kept
package's statement passes S3 and S5 in code and S1, S2 and S4 in the reviewer's row. **Makes harder:** T3 and T4
are no longer "the statement is the commit message" (the first plan's ladder); their difficulty is the commit's
plus the auditor's wording, and the seeds will be tuned to it.

### Task 8: Leak audit and anchors run again

On every package the study can draw, probe or smoke on, after Tasks 5 to 7: `leak_audit.py --work <dir>`, then
`anchors.py --work <dir>` (about an hour), then `tiers verify`. A package that fails the leak audit or is not stable
(reference passes all its nodes and base fails one, three of three, under the current scoring path) leaves the set
and is marked `rejected` in `tasks.jsonl`. **Exit:** `leak_audit.json` and `anchor_stability.json` hold a clean,
stable entry for every package of the draw and the smoke. The anchors run again at the freeze (Task 11) on the
frozen code.

### Task 9: The draw from T3 and T4

**Supply.** `tasks.jsonl` holds 19 usable T3 tasks and 6 usable T4 tasks, 25 in all, each with a check-withheld
package (57 such packages in the tree); none of them was run in the first study's paid tranches, and none shares a
commit with T0, T1, T2, T5 or T6. Counting the visible check, each has 2 to 14 fail-to-pass functions (T3) or 3 to
4 (T4); three T3 tasks have exactly two, so each of those leaves if either check is unfit. The calibration needs
20, so Tasks 6 to 8 together may remove at most 5.

**The rule (by tier and rank only, never by an outcome):**

- **D1** the pool: T3 and T4 tasks in their check-withheld form, kept by Task 6, clean and stable after Task 8;
- **D2** order: the miner's `rank` (sha256 seed order, fixed on 2026-11-11);
- **D3** the calibration's 20: every kept T4 task, then kept T3 tasks in rank order until 20, listed in rank order;
- **D4** the probe's 8, from those 20: the first `round(8 × n4 / 20)` T4 tasks by rank (halves up; `n4` the T4
  tasks among the 20; with 6, two) and the first T3 tasks by rank for the rest;
- **D5** the retest's 10 and the early look's 3: the first of the 20 by rank.

The draw is written into `tasks.jsonl` (a field naming each task's role: probe, calibration or smoke), so the
freeze binds it through the task list's sha256; `layout.tranche_tasks` reads `arm_probe`'s 8 from it, and the
calibration's list file is written only by a passing probe (Task 10).

**Fewer than 20 after the audits:** mine more T3 and T4 tasks from this repository by the same method
(`build_tasks.mine`, `tiers.build` with a later tip): the commits after the miner's tip `4a9dd007` (2026-11-11),
of which there are 1,641 non-merge commits, 282 of them with a subject starting `fix` (counted 2026-11-30 to
`ff8193fc`), through the same oracle, split, Task 6,
Task 7 and Task 8; they fill the list after the 25 in their own rank order. This needs no other candidate source.
Tasks whose base postdates the kit hold the other packages in their tree, which the leak audit does not treat as a
leak of their own fix. If the list still holds fewer than 20, stop before any spend and close the line with
Option 1's report.

**Exit:** the draw is in `tasks.jsonl`, 20 tasks and 8 probe tasks, with a test that the rule reproduces it.
**Makes harder:** a draw of 20 from 25 leaves no reserve: a later redraw needs new mining.

### Task 10: The arm-probe readout

- **Files:** `probing.py` (beside the ladder probe), `study.py` (the command `arm-probe-readout`), their tests.
- **Change.** For every settled `arm_probe` run without a hidden result, the command runs the hidden set on its
  final patch behind the host guard (`host.hidden_check`, as the ladder probe does), then computes section 3's
  figures and verdict and records an `arm_probe` event in the ledger. On a pass it writes
  `results/calibration-tasks.json` from the draw and records the existing `probe_readout` event with its sha256, so
  `rules.require_order` needs no new rule; on a miss it records a `stop`; when incomplete it records the event
  with no list and no stop. It refuses while a planned slot is neither settled nor named by `--incomplete --reason`.
- **Test first:** a pass at exactly 3/16, a miss at 2/16 with its stop, an arm with 13 valid runs is incomplete, a
  run cut by a usage limit is invalid, a run failed at the call limit is valid and failing, a task without a valid
  run in one arm is incomplete, a second readout after a verdict refuses.
- **Exit:** the tests pass; the README routes to the command.
- **Makes harder:** `probing.py` holds two probes; the ladder probe's code stays, unused by this study.

### Task 11: Rehearsal, review and freeze

1. An independent review of the merged build, the code and the Task 6 and 7 records, by a reviewer who wrote
   neither.
2. Rehearsals with stand-ins on their own ledgers (`rehearsal.py` extended): the probe's pass path through the
   smoke, the calibration and its readout, with a usage limit injected in the probe and a judging fault rebuilt
   once; and the probe's miss path, which must end in a stop with nothing started after it.
3. The whole suite on the merge.
4. The runtime worktree `/home/ollie/seedset2-rt` at the merged commit; the anchors on it; `judge-calibration.json`
   (both judges, the functional rubric, no calibration block); the price table read again; `criterion.json` with
   section 3's and section 4's terms and the CLI pin; `study.py record-freeze` on the fresh ledger; the hashes in
   this ledger.

**Exit:** a freeze row in this ledger. Then section 3's own preconditions apply.

## 3. The arm-separation probe (frozen protocol)

- **Tranche** `arm_probe` on the 8 probe tasks of D4, check-withheld form. Arms: `direct` on `claude-haiku-5-5` and
  `direct_sonnet` on `claude-sonnet-5-5`, both `direct.orc` at effort `medium` with the 2,400 s call limit; two runs
  of each per task. Hidden tests only, no judge, no pool, no visible-check selection.
- **Caps:** 16 Haiku and 16 Sonnet candidate calls; priced ceiling USD 6; per-call worst case USD 0.50 for Haiku
  (ruling R11 of the first study) and USD 1.00 for Sonnet (open point 6: at R11's USD 2.00, two Sonnet units in
  flight would refuse every start once USD 2 is committed); no retry, no top-up. Expected priced cost USD 2.0 at
  the first study's per-call figures, up to USD 5.9 at three times.
- **Order:** for each task in D4's order, its two `direct_sonnet` runs, then its two `direct` runs (one command each,
  two units in flight), so neither arm runs in a different hour of load or meter than the other.
- **A valid run** settled, is not an incident, was not cut by a usage limit, has a clean or cleared scan, and its
  hidden check finished. A run that failed (no final patch, the 2,400 s call limit, a failing visible check) is
  valid and fails the hidden set: the limits are the same for both arms. **An invalid run** is not replaced, since
  the caps are full and there is no retry; it is left out of its arm's rate and listed. A slot that never started
  (the ceiling refused it, or a stop) is named in the readout.
- **Complete** when each arm has at least 14 valid runs of 16 and each task at least one valid run in each arm.
  Otherwise the probe is **incomplete**: no verdict, no calibration list, a report to the owner. Only the owner's
  word may let slots that never started run; no slot runs twice, and there is no second probe.
- **Pass margin (frozen):** Sonnet's hidden pass rate over its valid runs minus Haiku's over its valid runs is at
  least 3/16, 18.75 points, compared exactly. A pass is a run whose hidden set passes on every node.
- **Why 3/16.** One run is 6.25 points of a 16-run arm. With each run passing independently at the arm's rate
  (task effects shared by both arms partly cancel, so this errs toward caution), a margin of two runs goes on 25%
  to 30% of the time with no true gap (arms at 20% to 50%), which is no evidence; three runs goes on 13% to 19% of
  the time with no gap, 61% at a true 20-point gap and 81% at 30; four runs cuts the chance at a true 20-point gap
  to 46%. A miss ends the line for good while a false pass costs at most the calibration's USD 40, which has its
  own G3, so three runs is the margin. The first study's 10-point line is under two runs here.
- **Verdict:** pass, the result is reported to the owner, then section 4 may be approved; miss, a `stop` event and
  the line ends with Option 1's report and the probe's figures; there is no second probe.
- **Reported:** per arm and task the valid runs, passes, invalid runs and why, call-limit failures, durations,
  metered tokens and priced cost, cut runs' placeholder cost apart. No quality claim.
- **Stops:** the kit's (a forbidden model, three contaminated tasks, incidents above 10% of the 32 planned runs,
  that is four, the ceiling, under 20 GB free), and the first study's rule R18 (no candidate command with under
  50 GB free on `/home`).
- **Usage limits:** a limit answer cuts its unit and closes every start (the kit's pause). The cut run is invalid
  and not run again. After the vendor's named reset, `resume-after-limit` with the owner's meter reading reopens
  starts and the slots not yet started run; a limit is not a stop. The login guard (a token that outlives 65
  minutes), the load guard and paid extra usage (off; its pause reopens only by `resume-after-limit`) are the kit's.
- **Before the first start:** the build (section 2), an independent review of this plan and of the build, the
  experiment-rule paragraph of section 5 in `AGENTS.md`, the freeze, the probe's spend row in this ledger with these
  caps and a meter reading of the account in use (the first study's ruling R13(4); the line is the owner's
  allowance then in force and the five-hour meter at or under 50%), and the weekly meters' reset on 2026-12-04, 2 pm
  Pacific.

## 4. Smoke and calibration after a passing probe

Approved by the coordinating session under the budget delegation, only after the probe's result has been reported
to the owner (proposal, section 6 item 3), with a spend row in this ledger before the first call. Caps in all: 197
calls, priced ceiling USD 40 (smoke USD 5, calibration USD 35; open point 7). Before the smoke, the probe's
per-call means project the two tranches; a projection above their ceilings goes to the owner, and the coordinator
does not raise them.

- **Smoke:** task `194ad866a1-withheld` (the first study's smoke task in the check-withheld form, hidden set
  rewritten by Task 5, not audited, not drawn; open point 5). The five programs once each: `direct` and
  `direct_sonnet`, `retry_until_check`, `implement_check_repair`, `implement_review_revise`; 10 Haiku and 1 Sonnet
  candidate calls; one pool judged by both judges (1 and 1). It is the first paid run of the withheld check through
  a workflow's `dev_check`, which the probe never exercises. Pass: the kit's eleven smoke checks. A cut slot is not
  run again; a failed smoke is a stop for the owner.
- **Calibration:** the 20 tasks; per task four `direct` runs on Haiku and two `direct_sonnet` runs (80 and 40
  calls); one first pool per task and a retest pool for the first ten, each one batch of six candidates and both
  anchors, judged by both judges (30 and 30 calls), plus at most two rebuilt pools (Task 4) by both judges (2 and
  2): judge caps 32 and 32. A run cut by a usage limit runs again only where its cap has room, which the planned
  slots leave none of; its task keeps the runs it has.
- **Stages:** four candidate stages of five tasks in rank order, each running both arms. Before each later stage,
  if the counted runs that cannot be rated are 10% or more of the counted runs so far, nothing further starts and
  the result goes to the owner. Then the first three tasks' pools and the early look: if, for both judges, the
  reference scores less than 4 points above the base on two of the three, stop for the owner before any further
  judge call. Then the other pools, the retests, the readout. No freeze between the first calibration call and the
  readout.
- **Judge gate, per judge** (first judgment unless stated):

  | Check | Threshold |
  | --- | --- |
  | V1 controls | reference minus base at least 4 on at least 18 of 20 tasks; mean reference at least 6; mean base at most 1 (unchanged) |
  | V2 reference rank | the reference at least the mean of its batch's candidates on `floor(17/20 × (20 − k))` tasks, `k` at most 2 tasks left out after one rebuild (Task 4) |
  | V3 retest | on the ten retest tasks, mean absolute difference per clone at most 0.75, at most 10% of clones differing by 2 or more (unchanged) |
  | V4 agreement | within tasks, at least 0.75 over at least 30 pairs from at least 6 tasks, else not assessed (Task 4) |

  A judge passes on V1 to V3 and a V4 that is passed or not assessed; the cheaper passing judge is selected,
  Haiku, else Sonnet.
- **Task gates, on the selected judge** (hidden-test figure beside each; unchanged from the first study): a survivor
  has a Haiku mean between 2.0 and 6.5; G1 at least 12 survivors; G2 Haiku mean over the drawn tasks between 2.5
  and 6.5; G3 Sonnet mean minus Haiku mean at least 0.5 over the paired tasks, with the other judge tried when G3
  fails while the hidden pass-rate gap is at least 10 points; G4 at least 90% of the 120 candidate runs pooled and
  rated, no forbidden-model hit, no judge excluded on more than two pools.
- **Decision:** `qualified` only when a judge passes and G1 to G4 pass. Anything else is a stop with no quality
  claim and no redraw. If no judge passes, the readout reports the hidden pass rates as the first study's fallback
  does and stops for the owner. The seed evaluation needs a new owner approval after the result is reported.

## 5. Proposed paragraph for `AGENTS.md`, "Experiment rules"

For the coordinator to add after this plan's review; this plan does not edit `AGENTS.md`. The links are written
for `AGENTS.md` at the repository root.

```markdown
- The seed-set study 2 (decided 2026-11-30 by the coordinating session under the owner's delegation of that day; Option 3 of the [proposal](docs/plans/2026-11-26-seed-set-calibration-v2-proposal.md)) is limited to [its plan](docs/plans/2026-11-30-seed-set-study-2-plan.md): qualify a task family of 20 check-withheld changes from this repository, with hand-audited hidden checks and statements that name every checked behaviour, and a blind judge, as the precondition for asking to run a seed evaluation. Its primary measure is a blind judge's functional 0–8 score; hidden executable tests are secondary evidence and the only measure of its arm-separation probe, which makes no quality claim. Authorized spend, each tranche only after its spend row in the plan's ledger: the probe, at most 16 `claude-haiku-5-5` and 16 `claude-sonnet-5-5` `direct` calls, priced ceiling USD 6, no judge, no retry; then, only if the probe meets the margin frozen in the plan and its result has been reported to the owner, a smoke and the calibration approved by the coordinating session (at most 90 `claude-haiku-5-5` and 41 `claude-sonnet-5-5` candidate calls and 33 judge calls on each model, priced ceiling USD 40 for both). A probe below its margin ends the line with a measure-free report; there is no second probe, no redraw and no top-up. The first seed-set study's records are never pooled, re-judged or recomputed in it. The seed evaluation needs a new owner approval after the calibration result is reported. No Fable model; subscription login only.
```

## 6. Ledger

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-11-30 | Decision: Option 3 behind an arm-separation probe, Option 1 as its exit (coordinator, under the owner's delegation; zero spend) | The [proposal](2026-11-26-seed-set-calibration-v2-proposal.md)'s section 6: the probe approved in size only (at most 16 `claude-haiku-5-5` and 16 `claude-sonnet-5-5` calls, priced ceiling USD 6, no retry), the calibration after a passing probe (about 195 calls, priced ceiling USD 40) approved by the coordinating session after the probe's result is reported to the owner, V2 and V4 changed for this study only, the hand fitness audit and rewritten statements accepted with an independent check, two Sonnet runs per task, both judges kept, the blind rubric primary. Authority, quoted from that section: "Authority: owner, 2026-11-30, in the coordinating session: "i delegate decisions to you", said in reply to the coordinator's list of decisions waiting for the owner (this one among them)." The first study stays closed, with 206 calls and USD 14.31 priced in its own ledger. |
| 2026-11-30 | This plan written (planning, by an Opus 5.5 subagent; zero spend) | The planning role's Fable model was not used because the coordinating session's weekly meter stood at 93%. The plan freezes the probe's margin (3/16), its validity rule and its draw, the gate changes of Task 4, the fitness rule and the statement rules, the caps and ceilings of sections 3 and 4, and the open points below with their defaults. No provider call was made. |
| 2026-11-30 | No spend approved to start yet | The probe waits for the build, an independent review of this plan and of the build, the rule paragraph, a ledger row with caps, and the usage meters' reset on 2026-12-04. |

## 7. Open points, each with a recommended default

1. **Where the surrogate fix lives** (Task 3). The proposal says "before the transport"; the code shows the refusal
   in the runtime's result validation. *Default:* fix it where the reproduction shows, in the runtime if that is
   where, with one sentence in `specs/providers.md` and a runtime review.
2. **Regression tests of the touched test files** (Task 5). One node per function either drops them (the fitness
   rule cannot apply to behaviour the change does not touch) or expands every file into its functions. *Default:*
   drop them; the judges still read whether a candidate broke something.
3. **V4 "not assessed"** (Task 4). *Default:* non-blocking, as the first study's ruling of 2026-11-11 had it, with
   the readout saying the judge passed on V1 to V3 alone. Making it blocking would end the line after the full
   calibration spend whenever variation inside tasks is low.
4. **V1 with tasks lost to judging faults.** Decision 4 changes V2 only. *Default:* V1 unchanged; the rebuild of
   Task 4 gives V1 its anchors back in most cases.
5. **The smoke task.** *Default:* `194ad866a1-withheld`, not audited, outside the draw, so the smoke exercises the
   withheld check through a workflow before the calibration does.
6. **Sonnet's per-call worst case.** *Default:* USD 1.00 for this study (`largest_call_usd` 0.50, against a Sonnet
   candidate mean of USD 0.10 and a Sonnet judge call of USD 0.19 in the first study), so the probe's USD 6 ceiling does not refuse its own planned
   starts; a Sonnet call stopped at that bound is an invalid run, recorded.
7. **The split of USD 40.** *Default:* smoke USD 5, calibration USD 35, set in `criterion.json` at the freeze and
   checked against the probe's per-call means before the smoke.
8. **The account and allowance for the probe.** Since 2026-11-25 the units have used the owner's other account.
   *Default:* the account in use at the first start, the owner's allowance then in force (on 2026-11-25: 20 points
   of the weekly meter a day), read and recorded before the first start.
9. **The Luna smoke on the new ledger.** Its tranche stays in `spend.CAPS`. *Default:* no Luna start on this
   ledger before this study's calibration readout; the Luna plan keeps its own spend row.
10. **Mining after a short audit** (Task 9). *Default:* this repository's later history by the same method, as
    written; only if that also falls short does the line end.

## What this plan makes harder

- The seeds a later evaluation selects will be tuned to the check-withheld form, which favours programs with a
  check step, and to statements an auditor wrote.
- The first study's records cannot be pooled with this one's; its figures are read from its frozen runtime only.
- The task set carries a recorded reviewer's judgement per hidden check; a draw of 20 from at most 25 leaves no
  reserve.
- A probe miss ends the seed-set line; reopening it needs a new decision.
