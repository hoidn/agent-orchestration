# Seed-Set Study 2: A Check-Withheld Task Family Behind An Arm-Separation Probe

**Status: closed on 2026-12-10, superseded by the [seed selection plan](2026-12-10-seed-selection-plan.md); its build is
done and its arm-separation probe ended with one void pair.** The probe's spend row is in the [ledger](#6-ledger); its first pair ran
(2 calls, USD 1.50 priced) and is void, a Sonnet run having settled above its per-call worst case, and the
reopening the coordinator ruled was refused by the kit for want of a numeric meter reading (the ledger's rows of
2026-12-07). Tasks 1 to 8 and 12 are built and reviewed, with the review's rulings applied
(the [ledger](#6-ledger)'s rows of 2026-11-30); Tasks 9 and 10 are done (22 tasks kept, so Task 11 is not needed;
the draw is written); of Task 13 the stand-in rehearsal has run, its pass path stopped short of the calibration's
readout by the kit's disk rule and its rerun after the review's rulings ran to its end; the real-CLI check passed
and the freeze is recorded (the ledger's rows of 2026-12-01). This page plans the second seed-set study that the coordinating session chose on
2026-11-30 under the owner's delegation: Option 3 of the [proposal](2026-11-26-seed-set-calibration-v2-proposal.md)
(its section 3, decided in its section 6), with Option 1 as its exit. It owns this study's task family, thresholds,
probe margin, caps, stop rules and [ledger](#6-ledger). `AGENTS.md` ("Experiment rules") owns the calibration, cost,
model and credential rules; the [first study's plan](2026-11-11-seed-set-calibration-plan.md) stays the record of the
first study, which is closed; the kit's [README](../../experiments/seed_set/README.md) and the harness's
[README](../../experiments/compare/README.md) own the mechanics this plan extends. Commands named here are for this
machine and are not copyable examples. Spend is authorized only as the [ledger](#6-ledger) records: today the probe's
tranche only. Deviation: planning normally runs on the Fable model; this plan was written and revised by an Opus 5.5
planning subagent because the coordinating session's weekly meter stood at 93% on 2026-11-30.

## 1. Purpose, what the first study showed, and what this one may claim

**Purpose.** Qualify a task family of 20 small changes from this repository, in the check-withheld form, and a
blind judge, with the stronger arm's advantage observed, as the precondition for asking the owner to run a seed
evaluation. Before the calibration spends, a cheap probe on hidden tests alone screens for the one thing never
observed in this line: that `claude-sonnet-5-5` does better than `claude-haiku-5-5` on these tasks.

**What the first study showed** (its ledger rows of 2026-11-26 and the proposal's sections 1 and 2). Its
calibration ran 100 candidate runs and 60 judge calls on 20 tasks of tiers T0 and T2, in the in-tree form. Neither
judge passed its gate: V2 failed on two tasks lost to apparatus faults (a lone surrogate in a judge reason; a
rating list out of order) and three judged references, V4 failed because it pooled candidates across tasks, and
the Haiku judge also failed its retest. The hidden tests double-counted nodes and checked behaviour the statements
did not name. Sonnet beat Haiku on hidden tests by 9.7 points and by neither judge, so the task set could not
qualify whatever a judge did.

**This study may claim**, if every gate passes: a qualified task family and judge on which Sonnet's advantage over
Haiku was observed, at this size. **It may not claim:** any seed, any ordering of workflows, any quality figure for
a workflow, or anything beyond small changes in this repository at effort `medium`. **The probe's pass counts are a
screen, not a difficulty calibration:** they decide whether the calibration is worth its spend, and they qualify
nothing; the calibration's gates are the difficulty calibration. If the probe does not pass, the line ends with
Option 1's measure-free report plus the probe's figures. The first study's records are never pooled, re-judged or
recomputed here; its figures come only from its frozen runtime (`/home/ollie/seedset-rt` at `8e19f8e1`).

## 2. Zero-spend build

Every task runs with `experiments/thread_m/no_provider/` first on `PATH`, `PYTHONPATH` set to the working tree,
and no provider call; tests use stand-ins only. Each task is implemented test-first, reviewed by a reviewer who is
not its author, and merged to `main` on its own. Changes stay inside the existing kit (`experiments/seed_set/`) and
harness (`experiments/compare/`) modules; only Task 3 may reach the runtime. **Order:** Task 1 first; Tasks 2 to 6
in any order; Tasks 7 to 10 in sequence after Task 6; Task 11 only if Task 10 finds fewer than 20 tasks, after which
Tasks 7 to 10 run for its new rows; Task 12 after Tasks 1 and 10; Task 13 last. Task 5 must pass before the probe.

### Task 1: The second study beside the first's frozen records

- **Files:** `spend.py`, `layout.py`, `study.py`, `rules.py`, `gates.py` (the stop wording), the kit's README.
- **Change.**
  - The spend ledger moves to `~/.local/state/seed-set-2/spend-ledger.jsonl` (`spend.LEDGER`; the lock and
    `host-temp.jsonl` follow it), so the first study's ledger stays where it is, untouched. The command-line
    defaults become `/home/ollie/seedset2-rt`, `~/seedset2-work` and `~/seedset2-pools`, so a forgotten flag cannot
    write into the first study's roots.
  - `spend.CAPS` holds this study's tranches only: `arm_probe` (candidates 16 Haiku and 16 Sonnet, judges 0),
    `smoke` (10 and 1; judges 1 and 1) and `calibration` (80 and 40; judges 32 and 32). `redraw` admits no start and
    `luna_smoke` is not among this study's caps. `layout.PLANNED` gives `arm_probe` one `direct` and one
    `direct_sonnet` run per task and `calibration` four and two; `layout.RETESTS["arm_probe"]` is 0;
    `layout.STUDY_TRANCHES` names `smoke`, `arm_probe` and `calibration`.
  - **Pairs in flight.** `candidates --tranche arm_probe` takes one task and both arms in one command and launches
    that task's Sonnet and Haiku runs together; no two runs of one arm are ever in flight together. (One study
    command at a time holds the study lock, so two single-arm commands could not pair.)
  - **Order.** The probe needs only the freeze. `rules.require_order` refuses a smoke start before an `arm_probe`
    event whose verdict is `pass`, and a calibration start before a passed smoke and the probe's calibration list,
    as today. Inside the probe, a task's pair waits for every earlier task's runs to settle (section 3, "Pairs").
  - **The first study's roots refused (review ruling 2).** Every command refuses a root that is, or lies under, the
    first study's runtime, work or pools root (`study.study_of`).
  - **Probe runs kept apart (ruling R6).** The 16 probe tasks are among the 20 calibration tasks, and their runs
    share the arm names `direct` and `direct_sonnet`. They are told apart by the `tranche` of each run's
    `study.json`: `study.CALIBRATION_POOLED` takes the smoke's and the calibration's runs only, so no probe run is
    pooled; `study.unpooled_runs` and the stage rule's count of unrated runs (a kit function the operator script
    calls, not a count in the script) read the smoke and calibration tranches only; `slot_limits` counts starts per
    tranche, so no probe run fills a calibration slot; the probe readout reads `arm_probe` only.
- **Test first:** a 17th Sonnet `arm_probe` call is refused; any `redraw` or `luna_smoke` start is refused; an
  `arm_probe` command never has two runs of one arm in flight; a smoke start before a passing probe is refused; a
  calibration readout over fixtures holding probe runs of a drawn task (a failure and an incident among them) shows
  none of them, and the stage count ignores them; with `--work` pointing at a root whose runs the new ledger does
  not hold, every start refuses (`rules.audit_ledger`); the ledger path is the study-2 path.
- **Exit:** the kit's tests pass; the README's "Before a tranche's first start" names the study-2 roots and says the
  first study is read only from its frozen runtime.
- **Makes harder:** the kit on `main` can no longer operate the first study's ledger or roots, nor the Luna smoke;
  anyone re-reading the first study must use its frozen runtime.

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

- **Start by reproducing the failure at zero spend:** feed the first study's recorded Haiku judge result for
  `ef68af8963-t0` (read only, from its frozen pool records) through the same validation path, and record the line
  that refuses it. The recorded code is `provider_result_invalid`, raised in the runtime's result validation
  (`orchestrator/workflow/evaluated/providers.py`). Several runtime paths encode JSON in a way that refuses an
  unpaired surrogate (for example `_canonical_json` in `orchestrator/contracts/closed_program/program.py`), so the
  reproduction, not a reading, names the site; the fix is likely in the runtime, not the kit (open point 1, closed:
  the fix is in the runtime, for every evaluated provider result, review ruling 6).
- **Change, at the site the reproduction names:** each unpaired surrogate in a provider result's string values is
  replaced by U+FFFD before validation, and the attempt's record counts the replacements (as built: the attempt's
  `result-repair.json`, written only when a replacement was made; `result_digest` is of the repaired bytes,
  `specs/state.md`). Paired surrogates and every other character are unchanged.
- **Test first:** a scripted provider whose `result.json` holds `"reason": "\ud800"` completes and its stored reason
  holds U+FFFD with a count of 1; a result holding an emoji (a valid pair) is stored unchanged with a count of 0.
- **Exit:** the reproduction passes on the fixed code; if the change is in the runtime, `specs/providers.md` says it
  in one sentence and the runtime's provider tests pass.
- **Makes harder:** a provider result is no longer byte-identical to what the provider wrote; the count shows where.

### Task 4: V2 and V4 for this study; a pool rebuilt once after a judging fault

- **Files:** `gates.py` (`v2_reference_rank`, `v4_agreement`), `study.py` (the pool rebuild), their tests.
- **V2.** A task's first pool lost to a **judging fault** (a judge unit that ended, without a usage-limit cut, in
  the runtime's `provider_result_invalid` or `provider_result_missing`, or `summarize` refusing the pool's ratings:
  `study.JUDGING_FAULTS`, review ruling 5) is rebuilt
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
  3). The first study's cross-task figure is computed beside it and reported as a diagnostic only. The ten largest
  within-task disagreements are listed for a hand reading. Reason for 30 and 6: a task with six candidates gives at
  most 9 pairs, so 30 pairs need four tasks at the least and six tasks keep one or two tasks from deciding it; near
  0.8 the standard error of the probability at 30 pairs is about 0.07, as coarse as the first study's 15 per class.
- **Test first:** V2 with two tasks left out passes at 15 of 18 and fails at 14; a third judging fault fails V2; a
  task with no usable run counts as failing; a fixture where cross-task pairing gives 0.6 and within-task pairing
  0.9 passes V4 and reports 0.6 as the diagnostic; 29 pairs, or 30 pairs from 5 tasks, is "not assessed"; a third
  rebuild is refused.
- **Exit:** the gate tests pass; V1 and V3 are unchanged (open point 4).
- **Makes harder:** the current gates no longer reproduce the first study's V2 and V4 figures.

### Task 5: Network reach of the fix commits (must pass before the probe)

**What is true today** (from the code; the repository's publicity is the coordinator's statement). The candidate
sandbox (`experiments/compare/sandbox.py`) does not unshare the network, because the Claude CLI inside it must
reach the vendor's API. The clone has no remote (`repos.build_candidate`). The repository is public on GitHub
(`origin` is `github.com/hoidn/agent-orchestration`), and every fix commit of the draw is on `main`, so **a fix
commit is reachable from inside a run**: by `git fetch` or `git clone` of the public URL, by `curl` of a commit page
or a raw file, and by the CLI's `WebFetch` and `WebSearch` tools, which are on a candidate session's allowlist
(`sandbox.CLAUDE_TOOLS`).

**What the first study's scanner covers** (`scan.patterns`, over tool inputs, assistant text, stdout and patches):
`github.com`, the `gh` command, `git fetch` written as `git` then `fetch`, and the solution commit's first seven
characters. **What it misses:** `raw.githubusercontent.com` (no `github.com` in it), `git -C <dir> fetch`, `git
pull`, `git clone` or `git ls-remote` of a URL not spelled with `github.com`, a `WebSearch` query naming the commit's
subject, a URL assembled from variables, and a fetched fix's content without its hash. So the reach is not covered,
and this task closes what it can:

- **Change.** (a) Candidate sessions deny `WebFetch` and `WebSearch` (the managed settings' deny list) and the
  allowlist the isolation check reads is set to what the real CLI then lists, checked on the real CLI without a
  model call as the first study's isolation fix was (network unshared, session killed at its first event). Both
  arms lose the tools alike. The denial is an opt-in of the shared harness (`deny_web`), on for this study's
  candidate and judge units and off, as before, for every other kit (review ruling 10, 2026-11-30); the real-CLI
  check is the guarded step of Task 13's rehearsal (review ruling 12). (b) The scan adds `githubusercontent\.com`, the repository's slug
  (`hoidn/agent-orchestration`), and `git` followed by any options and then `fetch`, `pull`, `clone`, `ls-remote`
  or `remote add`. (c) A candidate patch whose source part equals the reference diff after whitespace is ignored is
  flagged ("reference patch") as a reported diagnostic only: no scan hit, no verdict, not contamination by itself
  (review ruling 3, 2026-11-30, which replaced the hand verdict first built here).
- **How a run that reached the fix is counted.** Every hit needs a recorded verdict before a pool or a readout reads
  the run (the kit already refuses otherwise). A run adjudicated `contaminated` (any upheld scan hit, whatever its
  pattern; section 3, "A valid run") is invalid in the probe and excluded in the calibration (G4 counts it); three
  contaminated tasks stop the study (the kit's rule).
- **Residual limit, stated in the readouts** (the calibration's and the arm probe's; review ruling 7): a fetch
  spelled through variables, another host, a mirror or a list-form subprocess call is not
  detected; full network isolation needs a host-side relay for the vendor's API, the long-horizon kit's route,
  which this study does not build.
- **Test first:** a planted line for each new pattern is a hit; a patch equal to the reference is flagged and is
  not a hit (review ruling 3); a candidate unit whose session lists `WebFetch` is an isolation incident.
- **Exit:** the tests pass and the real-CLI check is recorded in this ledger.
- **Makes harder:** candidates cannot read online documentation; the tool set differs from the first study's.

### Task 6: Hidden sets with one node per test function

- **Files:** `build_tasks.py` (`write_package`, `leak_reason`'s caller), `tiers.py` (a step that rewrites the
  hidden sets of existing packages), their tests.
- **Change, in this order (ruling R7).** First `hidden_tests.txt` lists one node for **every** fail-to-pass test
  function of the fix, the visible check's included (for a check-withheld package `direct` never sees it, and the
  whole-file node used to run it), and then one node for every other test function of the touched test files that
  passes on the base and with the reference: existing tests the fix must not break. No whole-file node remains.
  Task 7 then prunes unfit fail-to-pass nodes; the existing-test nodes stay. The seeded-tree leak grep runs over the
  hidden fail-to-pass functions only, since the visible function's name is in `seed/dev-check.json` and the
  existing tests are in the seeded tree by design. The rewrite applies to the T3 and T4 check-withheld packages and
  to the smoke's (`194ad866a1-withheld`), and updates `withheld_sha256` in `tasks.jsonl`.
- **Test first:** a package whose test file holds the visible function, two hidden fail-to-pass functions and two
  existing tests lists five function nodes and no file node; with one failing, the hidden fraction falls by exactly
  one node; the leak check passes a package whose visible name is in `dev-check.json`.
- **Exit:** the builder's and tiers' tests pass; `tiers verify` passes on the rewritten packages; the node counts
  and hidden-check times per package are recorded (each node is its own pytest call with its own 240 s bound).
- **Makes harder:** hidden checks take longer per clone, and a candidate that breaks a neighbouring existing test
  now fails the hidden set.

### Task 7: The fitness rule, applied by hand and checked independently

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
the package is rebuilt when that changes. A task with fewer than two fit checks leaves the study. Existing-test
nodes (Task 6) are not audited; they stay.

- **Record:** `experiments/seed_set/fitness.jsonl`, one row per audited task: the package id and commit; every
  fail-to-pass node with `fit` true or false and, when false, the rule it fails and one sentence why; the visible
  node; the sha256 of the statement (Task 8); the auditor; the reviewer and their verdict per node (`agree`, or a
  dispute with its reason); the coordinator's ruling on each dispute, which also goes into this plan's ledger; and
  `kept`.
- **Who:** one auditor reads all candidate tasks; a reviewer who did not audit reads every row against the test,
  the fix and the statement. Both are development subagents of the coordinating session, not experiment calls.
- **Check in code:** `tiers verify` refuses a package the study can draw, probe or smoke on (the smoke exempt from
  the audit) whose `hidden_tests.txt` differs from its row's fit nodes plus its existing-test nodes, whose row has
  fewer than two fit nodes, a node without the reviewer's agreement or ruling, or a statement whose sha256 differs
  from the row's.
- **Test first:** `tiers verify` refuses each of those four cases on fixtures and passes a sound row.
- **Exit:** a row per candidate task, every node agreed or ruled, the verify check passing.
- **Makes harder:** the task set now carries a reviewer's judgement, recorded per node; a later study that reuses it
  inherits that judgement or audits again.

### Task 8: Statements that name every checked behaviour

Each kept task gets a new statement, written by the auditor of Task 7 in the same pass and reviewed with it:

- **S1** it starts from the commit message and keeps what the message says;
- **S2** it names, for every fit check, the behaviour checked: the situation and the expected outcome (F2's terms),
  and says that the existing tests must keep passing;
- **S3** it names no test function or hidden test file and copies no assertion text; it repeats no 20-character
  line the fix adds (`build_tasks.statement_reason`, `leak_reason`);
- **S4** it names no file, function or line to change unless the commit message already does;
- **S5** it is plain prose of at least 80 characters.

The statement is the package's `intent.txt` (what the judges read) and the first part of `task.txt` (what the
candidates read), followed by the check-withheld paragraph the builder already writes. **Exit:** every kept
package's statement passes S3 and S5 in code and S1, S2 and S4 in the reviewer's row. **Makes harder:** T3 and T4
are no longer "the statement is the commit message" (the first plan's ladder); their difficulty is the commit's
plus the auditor's wording, and the seeds will be tuned to it.

### Task 9: Leak audit and anchors run again

On every package the study can draw, probe or smoke on, after Tasks 6 to 8: `leak_audit.py --work <dir>`, then
`anchors.py --work <dir>` (about an hour, more with the existing-test nodes), then `tiers verify`. A package that
fails the leak audit or is not stable (reference passes all its nodes and base fails one, three of three, under the
current scoring path) leaves the set and is marked `rejected` in `tasks.jsonl`. **Exit:** `leak_audit.json` and
`anchor_stability.json` hold a clean, stable entry for every package of the draw and the smoke. The anchors run
again at the freeze (Task 13) on the frozen code.

### Task 10: The draw from T3 and T4

**Supply.** `tasks.jsonl` holds 19 usable T3 tasks and 6 usable T4 tasks, 25 in all, each with a check-withheld
package (57 such packages in the tree); none of them was run in the first study's paid tranches, and none shares a
commit with T0, T1, T2, T5 or T6. Counting the visible check, each has 2 to 14 fail-to-pass functions (T3) or 3 to
4 (T4); three T3 tasks have exactly two, so each of those leaves if either check is unfit. The calibration needs
20, so Tasks 7 to 9 together may remove at most 5.

**The rule (by tier and rank only, never by an outcome):**

- **D1** the pool: T3 and T4 tasks in their check-withheld form, kept by Task 7, clean and stable after Task 9;
- **D2** order: the miner's `rank` (sha256 seed order, fixed on 2026-11-11);
- **D3** the calibration's 20: every kept T4 task, then kept T3 tasks in rank order until 20, listed in rank order;
- **D4** the probe's 16: the first 16 of the 20 by rank (ruling R1);
- **D5** the retest's 10 and the early look's 3: the first of the 20 by rank.

The draw is written into `tasks.jsonl` (a field naming each task's role: probe and calibration, calibration only,
or smoke), so the freeze binds it through the task list's sha256; `layout.tranche_tasks` reads `arm_probe`'s 16
from it, and the calibration's list file is written only by a passing probe (Task 12). Fewer than 20 tasks after
Tasks 7 to 9: Task 11; still fewer than 20 after it: stop before any spend and close the line with Option 1's
report. **Exit:** the draw is in `tasks.jsonl` with a test that the rule reproduces it. **Makes harder:** a draw of
20 from 25 leaves no reserve: a later redraw needs new mining.

### Task 11: More tasks mined from later history (only if Task 10 finds fewer than 20)

- **Source.** This repository's commits after the miner's tip `4a9dd007` (2026-11-11): 1,641 non-merge commits, 282
  of them with a subject starting `fix` (counted 2026-11-30 to `ff8193fc`). No other candidate source is needed.
- **Change.** A mining step that reads the later history with the same filters, oracle, split and check-withheld
  form and **appends** new rows and packages: it refuses to write a package directory that exists and never
  rewrites an existing row, so it does not call `tiers.build` (which writes `tasks/`, `tasks.jsonl` and
  `ladder_screening.jsonl` whole). `tiers.candidates` rejects every T3-sized candidate ("T3 is the first build's");
  this step admits T3 and T4 candidates whose commit is not already in `tasks.jsonl`. New rows then pass Tasks 6 to 9
  and fill the draw after the 25, in their own rank order.
- **Note.** Tasks whose base postdates the kit hold the other packages in their tree, which the leak audit does not
  treat as a leak of their own fix.
- **Test first:** a run of the step over a fixture leaves every existing row and package byte-identical and appends
  only new ids; a T3-sized new commit is admitted; an existing package directory refuses the write.
- **Exit:** at least 20 tasks after Tasks 6 to 10, or the stop above.

### Task 12: The arm-probe readout

- **Files:** `probing.py` (beside the ladder probe), `study.py` (the command `arm-probe-readout`), their tests.
- **Change.** For every settled `arm_probe` run without a hidden result, the command runs the hidden set on its
  final patch behind the host guard (`host.hidden_check`, as the ladder probe does), then computes section 3's
  figures and outcome and records an `arm_probe` event. On a pass it writes `results/calibration-tasks.json` from
  the draw and records the existing `probe_readout` event with its sha256; on any other outcome it records a
  `stop`. It refuses while a run or its hidden check has a scan hit without a verdict, and while a planned slot is
  neither settled nor named by `--incomplete --reason` (a slot that will never start; only the unstarted tail, once
  a pair's worst case passes the ceiling: section 3, "Stops").
- **Test first:** a pass at exactly the margin and a miss one below it (with its stop), at 12 and at 16 complete
  pairs; 11 complete pairs is incomplete and its output holds valid-run counts and no pass counts; a Sonnet floor
  of 2 passes is "tasks too hard for both arms"; a run cut by a usage limit or stopped at its cost bound is invalid
  and voids its pair; a hidden node past its bound fails that node and the run stays valid; an unadjudicated scan
  hit refuses the readout; a second readout after an outcome refuses.
- **Exit:** the tests pass; the README routes to the command.
- **Makes harder:** `probing.py` holds two probes; the ladder probe's code stays, unused by this study.

### Task 13: Rehearsal, review and freeze

1. An independent review of the merged build, the code and the Task 7 and 8 records, by a reviewer who wrote
   neither.
2. Rehearsals with stand-ins on their own ledgers (`rehearsal.py` extended): the probe's pass path through the
   smoke, the calibration and its readout, with a usage limit injected in the probe and a judging fault rebuilt
   once; the probe's miss path; and the ceiling path, where stand-in Sonnet runs priced at USD 0.45 leave fewer
   than 12 pairs startable and the readout ends incomplete. The miss and ceiling paths must end in a stop with
   nothing started after it.
3. The whole suite on the merge, then the guarded real-CLI check of the allowlist (Task 5; review ruling 12), only
   after the coordinator's approval row in this ledger: `rehearsal.py ROOT --cli-init-check <pinned CLI> --approval
   <that row>` prepares one study-2 unit with the web tools denied and no network (bwrap's `--unshare-net`, after a
   probe in such a namespace can neither connect nor resolve), starts one session of the pinned CLI through the
   harness's shim, kills it at its first `system/init` event and requires `units.foreign(init) == []` with
   `WebFetch` and `WebSearch` absent; ROOT/cli-init-check.json goes to this ledger.
4. The runtime worktree `/home/ollie/seedset2-rt` at the merged commit; the anchors on it; `judge-calibration.json`
   (both judges, the functional rubric, no calibration block); the price table read again; `criterion.json` with
   section 3's and section 4's terms and the CLI pin; `study.py record-freeze` on the fresh ledger; the hashes in
   this ledger.

**Exit:** a freeze row in this ledger. Then section 3's own preconditions apply.

## 3. The arm-separation probe (frozen protocol)

- **Tranche** `arm_probe` on the 16 probe tasks of D4, check-withheld form. Arms: `direct` on `claude-haiku-5-5` and
  `direct_sonnet` on `claude-sonnet-5-5`, both `direct.orc` at effort `medium` with the 2,400 s call limit; one run
  of each per task, paired by task. Hidden tests only, no judge, no pool, no visible-check selection. The probe's
  runs are not calibration runs and are never reused by it.
- **Pairs.** Tasks run one at a time in D4's order; a task's Sonnet and Haiku runs are launched together and are the
  only two runs in flight; the next task starts when both have settled. The kit refuses a task's pair while any
  earlier task's runs have not all started and settled (review ruling 1, 2026-11-30).
- **Caps:** 16 Haiku and 16 Sonnet candidate calls; priced ceiling USD 6; per-call worst case USD 0.50 for Haiku
  (the first study's ruling R11) and USD 1.00 for Sonnet; no retry, no top-up.
- **What the ceiling allows** (`spend.reserve`: a start is refused when the tranche's committed total, settled units
  at their metered price and open ones at their worst case, plus its own worst case would pass USD 6). A pair's
  second start needs `settled + 1.00 + 0.50 ≤ 6.00`, so with `c` the mean priced cost of a settled pair, the pairs
  that can start are `min(16, floor(4.50 / c) + 1)`. A run with no final usage (a cut, an unmetered call) is settled
  at its worst case, USD 1.00 for Sonnet and 0.50 for Haiku.

  | Mean priced cost of a pair `c` (Sonnet + Haiku) | Pairs that can start |
  | --- | --- |
  | USD 0.12 (the first study's per-call figures: 0.1043 + 0.0186) | 16 |
  | USD 0.30 (Sonnet about USD 0.28) | 16, the last at USD 4.50 + 1.50 = 6.00 |
  | USD 0.37 (three times the first study's figures) | 13 |
  | USD 0.41 | 11: incomplete |

  So refusals begin once a Sonnet run averages about USD 0.28 with Haiku near USD 0.02, and 12 complete pairs need
  `c ≤ 4.50 / 11 = 0.409`. Each Sonnet run settled at its USD 1.00 worst case uses more than two pairs' room at
  `c = 0.30`.
- **A valid run** settled, is not an incident, was not cut by a usage limit, was not stopped at its cost bound (a
  Sonnet run stopped at USD 1.00 is invalid), has a clean or `cleared` scan, and its hidden check finished. A hidden
  node past its 240 s bound is a failing node and the run stays valid; only the check's own backstop (the harness
  hanging, not a test) makes a run invalid (open point 12). A run that failed (no final patch, the 2,400 s call
  limit, a failing visible check) is valid and fails the hidden set: the limits are the same for both arms. An
  invalid run is not replaced, since the caps are full and there is no retry. A run is contaminated, and so
  invalid, only when a scan hit on it is upheld (network reach of the fix, or any other pattern the scan carries,
  such as withheld material); the reference-patch flag is not such a hit and takes no verdict, so a final patch
  equal to the reference with no upheld hit is counted as it scores and listed in the readout (review ruling 3,
  2026-11-30; the coordinator's wording of the same day, matching what the kit does).
- **Read on complete pairs only:** a task whose two runs are both valid. A pass is a run whose hidden set passes on
  every node. `S` and `H` are Sonnet's and Haiku's passes over the complete pairs, `n` their number.
- **Outcomes, in this order (frozen):**
  1. **Incomplete:** fewer than 12 complete pairs. The readout shows valid-run counts only, never passes; the line
     ends with Option 1's report; no top-up and no second probe. The readout first counts the pairs valid before any
     hidden check; with fewer than 12 it runs no hidden check and saves no pass. A hidden check past its backstop
     still makes its run invalid afterwards, and if that leaves fewer than 12 the probe is incomplete in the same
     way (review ruling 4, 2026-11-30).
  2. **Too hard for both arms (the floor):** Sonnet passes at most 2 of its valid runs. Reported as "tasks too hard
     for both arms", not as "no separation"; the line ends with Option 1's report.
  3. **Pass:** `S − H ≥ 3`, for every `n` from 12 to 16. The result is reported to the owner, then section 4 may be
     approved.
  4. **Miss:** anything else. A `stop`; the line ends with Option 1's report and the probe's figures.
- **The margin, as a count over complete pairs.** Each figure treats the `2n` runs as independent, each passing at
  its arm's rate: false pass at no true gap with both arms at 20%, 35% or 50%, and the chance of passing at a true
  gap of 20 points (30% against 50%) or 30 points (25% against 55%).

  | Complete pairs `n` | Pass needs `S − H ≥` | False pass, no gap (20 / 35 / 50%) | Pass at a 20-point gap | Pass at a 30-point gap |
  | --- | --- | --- | --- | --- |
  | 12 | 3 | 10% / 14% / 15% | 49% | 69% |
  | 13 | 3 | 11% / 15% / 16% | 52% | 73% |
  | 14 | 3 | 12% / 16% / 17% | 55% | 76% |
  | 15 | 3 | 13% / 17% / 18% | 58% | 79% |
  | 16 | 3 | 13% / 18% / 19% | 61% | 81% |

  **Why 3 at every `n`.** A margin of 2 passes 20% to 30% of the time with no gap (27% at 12 pairs, 30% at 16),
  which is no evidence; a margin of 4 passes a true 20-point gap only 32% (12 pairs) to 46% (16 pairs) of the time.
  A miss ends the line for good, while a false pass costs at most the calibration's USD 40, which has its own G3,
  so the margin is the smallest count that keeps the false pass under 20% at every rate checked. The floor never
  overlaps a pass, since a pass needs `S ≥ 3`. **These figures are optimistic:** runs of one task share its
  difficulty, so both arms tend to pass or fail it together, which makes discordant pairs rarer than the
  independence model assumes; the chance of passing at a true gap is likely lower than shown.
- **Reported:** per arm and task the valid runs, passes (unless incomplete), invalid runs and why, call-limit
  failures, durations, metered tokens and priced cost, cut runs' placeholder cost apart. No quality claim.
- **Stops:** the kit's (a forbidden model, three contaminated tasks, incidents above 10% of the 32 planned runs,
  that is four, under 20 GB free), and the first study's rule R18 (no candidate command with under 50 GB free on
  `/home`). A ceiling refusal is not a stop; the slots it leaves are named by `--incomplete`, which names exactly
  the remaining tail of unstarted slots in D4's order and is accepted only when the committed spend plus one pair's
  worst case (USD 1.50) passes the ceiling; any other use refuses the readout (review ruling 1, 2026-11-30).
- **Usage limits:** a limit answer cuts its unit and closes every start (the kit's pause). The cut run is invalid,
  voids its pair and is not run again. After the vendor's named reset, `resume-after-limit` with the owner's meter
  reading reopens starts and the pairs not yet started run; a limit is not a stop. The login guard (a token that
  outlives 65 minutes), the load guard and paid extra usage (off; its pause reopens only by `resume-after-limit`)
  are the kit's.
- **Before the first start:** the build (section 2, Task 5 included), an independent review of this plan and of
  the build, the experiment-rule paragraph of section 5 in `AGENTS.md`, the freeze, the probe's spend row in this
  ledger with these caps and a meter reading of the account the units use (the first study's ruling R13(4)); the
  row names which account's allowance is in force by its role, never by the account's name, and the line is that
  allowance and the five-hour meter at or under 50%; and the weekly meters' reset on 2026-12-04, 2 pm Pacific.

## 4. Smoke and calibration after a passing probe

Approved by the coordinating session under the budget delegation, only after the probe's result has been reported
to the owner (proposal, section 6 item 3), with a spend row in this ledger (caps, meter reading, the allowance in
force named as in section 3) before the first call. Caps in all: 197 calls, priced ceiling USD 40.

- **Ceilings (ruling R10):**
  - **Smoke USD 7.50**, every smoke call at its worst case: 10 × 0.50 + 1 × 1.00 + 0.50 + 1.00 = 7.50, so the
    smoke cannot be refused by its ceiling.
  - **Calibration USD 32.50.** Before the smoke, project `P = 80·h + 40·s + 32 × 0.0221 × 8/7 + 32 × 0.1569 × 8/7`,
    where `h` and `s` are the probe's mean priced cost per Haiku and Sonnet run (runs settled at their worst case
    included) and the judge terms are the first study's per-call means, scaled by 8/7 for a batch of eight clones
    instead of seven (an assumption). Add the in-flight worst case, two Sonnet units at USD 1.00, so the projection
    must meet `P + 2.00 ≤ 32.50`. At the first study's candidate figures `P = 1.49 + 4.17 + 0.81 + 5.74 = 12.21`
    and `P + 2.00 = 14.21`; the calibration fits until per-call costs reach about `30.50 / 12.21 = 2.5` times the
    first study's. A projection above the line goes to the owner; the coordinator does not raise the ceilings.
- **Smoke:** task `194ad866a1-withheld` (the first study's smoke task in the check-withheld form, hidden set
  rewritten by Task 6, not audited, not drawn; open point 5). The five programs once each: `direct` and
  `direct_sonnet`, `retry_until_check`, `implement_check_repair`, `implement_review_revise`; 10 Haiku and 1 Sonnet
  candidate calls; one pool judged by both judges (1 and 1). It is the first paid run of the withheld check through
  a workflow's `dev_check`, which the probe never exercises. Pass: the kit's eleven smoke checks. A cut slot is not
  run again; a failed smoke is a stop for the owner.
- **Calibration:** the 20 tasks; per task four `direct` runs on Haiku and two `direct_sonnet` runs (80 and 40
  calls); one first pool per task and a retest pool for the first ten, each one batch of six candidates and both
  anchors, judged by both judges (30 and 30 calls), plus at most two rebuilt pools (Task 4) by both judges (2 and
  2): judge caps 32 and 32. A run cut by a usage limit runs again only where its cap has room, which the planned
  slots leave none of; its task keeps the runs it has. Probe runs of the same tasks stay out (Task 1).
- **Stages:** four candidate stages of five tasks in rank order, each running both arms. Before each later stage,
  if the counted calibration runs that cannot be rated are 10% or more of the counted calibration runs so far, nothing
  further starts and the result goes to the owner. Then the first three tasks' pools and the early look: if, for
  both judges, the reference scores less than 4 points above the base on two of the three, stop for the owner
  before any further judge call. Then the other pools, the retests, the readout. No freeze between the first
  calibration call and the readout.
- **Judge gate, per judge** (first judgment unless stated):

  | Check | Threshold |
  | --- | --- |
  | V1 controls | reference minus base at least 4 on at least 18 of 20 tasks; mean reference at least 6; mean base at most 1 (unchanged) |
  | V2 reference rank | the reference at least the mean of its batch's candidates on `floor(17/20 × (20 − k))` tasks, `k` at most 2 tasks left out after one rebuild (Task 4) |
  | V3 retest | on the ten retest tasks, mean absolute difference per clone at most 0.75, at most 10% of clones differing by 2 or more (unchanged) |
  | V4 agreement | within tasks, at least 0.75 over at least 30 pairs from at least 6 tasks, else not assessed; the cross-task figure a diagnostic only (Task 4) |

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

For the coordinator to add before any spend (section 3, "Before the first start"); this plan does not edit
`AGENTS.md`. The links are written
for `AGENTS.md` at the repository root.

```markdown
- The seed-set study 2 (decided 2026-11-30 by the coordinating session under the owner's delegation of that day; Option 3 of the [proposal](docs/plans/2026-11-26-seed-set-calibration-v2-proposal.md)) is limited to [its plan](docs/plans/2026-11-30-seed-set-study-2-plan.md): qualify a task family of 20 check-withheld changes from this repository, with hand-audited hidden checks and statements that name every checked behaviour, and a blind judge, as the precondition for asking to run a seed evaluation. Its primary measure is a blind judge's functional 0–8 score; hidden executable tests are secondary evidence and the only measure of its arm-separation probe, a screen that makes no quality claim and qualifies nothing. Authorized spend, each tranche only after its spend row in the plan's ledger: the probe, 16 tasks with one `claude-haiku-5-5` and one `claude-sonnet-5-5` `direct` run each (at most 16 and 16 calls), priced ceiling USD 6, no judge, no retry; then, only if the probe passes under the rule frozen in the plan and its result has been reported to the owner, a smoke and the calibration approved by the coordinating session (at most 90 `claude-haiku-5-5` and 41 `claude-sonnet-5-5` candidate calls and 33 judge calls on each model; priced ceilings USD 7.50 and USD 32.50). A probe that does not pass (incomplete, too hard for both arms, or a miss) ends the line with a measure-free report and the probe's own figures; there is no second probe, no redraw and no top-up. The first seed-set study's records are never pooled, re-judged or recomputed in it. The seed evaluation needs a new owner approval after the calibration result is reported. No Fable model; subscription login only.
```

## 6. Ledger

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-11-30 | Decision: Option 3 behind an arm-separation probe, Option 1 as its exit (coordinator, under the owner's delegation; zero spend) | The [proposal](2026-11-26-seed-set-calibration-v2-proposal.md)'s section 6: the probe approved in size only (at most 16 `claude-haiku-5-5` and 16 `claude-sonnet-5-5` calls, priced ceiling USD 6, no retry), the calibration after a passing probe (about 195 calls, priced ceiling USD 40) approved by the coordinating session after the probe's result is reported to the owner, V2 and V4 changed for this study only, the hand fitness audit and rewritten statements accepted with an independent check, two Sonnet runs per task, both judges kept, the blind rubric primary. Authority, quoted from that section: "Authority: owner, 2026-11-30, in the coordinating session: "i delegate decisions to you", said in reply to the coordinator's list of decisions waiting for the owner (this one among them)." The first study stays closed, with 206 calls and USD 14.31 priced in its own ledger. |
| 2026-11-30 | This plan written (planning, by an Opus 5.5 subagent; zero spend) | The planning role's Fable model was not used because the coordinating session's weekly meter stood at 93%. The first version froze a probe of 8 tasks with two runs per arm and a 3/16 margin; the revision below replaces it. No provider call was made. |
| 2026-11-30 | No spend approved to start yet | The probe waits for the build, an independent review of this plan and of the build, the rule paragraph, a ledger row with caps, and the usage meters' reset on 2026-12-04. |
| 2026-11-30 | Independent review of this plan: "ready after fixes", two blockers and four majors (review_plan; zero spend) | Among them the blocker that probe runs of drawn tasks would enter the calibration readout through `study.unpooled_runs` (the review's B2), the ceiling arithmetic of the probe, and the uncovered network reach of the fix commits. The review's simulation of `spend.reserve`: with the USD 6 ceiling refusals begin once a Sonnet run averages about USD 0.28. |
| 2026-11-30 | Coordinator rulings R1 to R10 on the review, applied in this revision (zero spend) | **R1** the probe is 16 tasks, the first 16 of the 20 by rank, one Haiku and one Sonnet `direct` run each, paired by task, at most 16 + 16 calls, USD 6, no retry; the two runs in flight are one Sonnet and one Haiku of the same task. **R2** ceiling USD 6, worst cases Sonnet USD 1.00 and Haiku USD 0.50, the reserve arithmetic stated; read on complete pairs only; valid with at least 12 complete pairs, otherwise incomplete, ending with Option 1's report and no top-up; the margin recomputed as a count over complete pairs (section 3's table: 3 for 12 to 16 pairs). **R3** a floor outcome: Sonnet passing at most 2 of its valid runs is reported as "tasks too hard for both arms" and ends the line. **R4** a Sonnet run stopped at its bound is invalid; a hidden-check timeout is a failing node; the readout refuses an unadjudicated scan hit; an incomplete readout shows valid-run counts only. **R5** the probe's pass counts are a screen, not a difficulty calibration. **R6** probe runs never enter the calibration readout or the stage count (Task 1). **R7** the hidden-node task lists every fail-to-pass function first and the audit prunes; existing passing tests of the touched files stay as nodes (open point 2 closed). **R8** mining is its own appending task (Task 11), and the network reach is checked and closed where it can be before the probe (Task 5). **R9** no smoke before a passing probe; `RETESTS["arm_probe"]`; `luna_smoke` removed from this study's caps (open point 9 closed); the surrogate task starts by reproducing. **R10** smoke USD 7.50, calibration USD 32.50, the in-flight worst case in the projection, the allowance in force named without the account's name (open points 6 and 7 closed). Open points 1, 3, 4, 5, 8 and 10 keep their defaults; on 3 the cross-task figure is reported as a diagnostic only. **Why Sonnet is used** (`AGENTS.md`, cost default): as the stronger arm, whose advantage the calibration rule requires to be observed, and as the second judge, kept by decision 7. |
| 2026-11-30 | Tasks 6, 7 and 8 done, awaiting the independent check of the audit (impl_code and auditor, an Opus 5.5 subagent; zero spend, no provider call) | **Task 6:** the builder lists every fail-to-pass function (visible first) then the existing tests of the touched files, and its oracle's base must fail exactly the fail-to-pass nodes; `tiers rehide` rewrote the 25 usable T3 and T4 check-withheld packages and the smoke's. Per package the node counts, the existing tests kept and dropped, and one scored repetition's seconds are in `experiments/seed_set/hidden_sets.jsonl`: 2 to 106 nodes, 22 s to 777 s for one repetition scoring both anchors (b18207f951, 106 nodes, the longest); on all 26 final sets the reference passed every node and the base failed exactly the fail-to-pass nodes. The anchors' backstop on a repetition was a fixed 600 s, which the larger sets passed; it is now two clones' `host.backstop`. **Task 7:** `fitness.jsonl`, one row per task, with every check's verdict, rule and reason and, for a fit check, the statement sentence that names it; `tiers verify` checks the rows. 110 checks, 82 fit; unfit by main rule F5 14, F1 9, F3 4, F2 1. 22 tasks kept; 1f424cc9ae (0 fit), 6ab22c3619 (1) and 1716076357 (1) leave the study, so Task 11 is not needed unless Task 9 removes more than 2. The visible check moved to the first fit check in 658374e119, bb9f34adf6, 4da856acda and fd107dae29 (rebuilt; the withheld-form oracle passes on each). `tasks.jsonl` rows keep the in-tree `visible` and `hidden`; the check-withheld visible node is the row's in `fitness.jsonl`. **Task 8:** the 22 statements are the commit message, minus review trailers, line counts and validation logs (one named a hidden test file), plus one sentence per fit check and the existing-tests sentence; all pass S3 and S5 in code. **Open:** the reviewer's verdict per node and the coordinator's rulings; until then, and until Task 9's anchors run on the merged code, `tiers verify` refuses (the exits of Tasks 6 and 7 that say it passes can only be met after both). The first study's packages and records are unchanged: only the 26 check-withheld packages and their `withheld_sha256` changed. |
| 2026-11-30 | Independent check of the Task 7 and 8 records: 107 of 110 checks agreed, 3 disputed, rulings owed (review, an Opus 5.5 subagent with five read-only sub-reviewers that did not read the audit; zero spend, no provider call) | Verdicts per check are the `review` fields of `fitness.jsonl`, and the statement verdicts are `statement_review`. Disputes, each "should be dropped": the internal generated-name count in 4618696441 (F5); the workflow-key and capture cases in 586d66242d, which pass only by the reference's check order on a tree the base also rejects by name (F5); and the agent-views import location in 4da856acda (F2), on which the kept checks of that task also depend through a module-level import. If all three are upheld, 22 tasks stay. Statement disputes: 12ea8483f0 says the existing tests must keep passing, but the fix must break one existing base test that only the hidden helper repairs. The sentences of 4618696441 and 586d66242d name the disputed checks. Every dropped check, the three removed tasks and the eight tasks with two checks were agreed. The anchors bound (two clones' `host.backstop` per repetition, replacing 600 s) was found sound: it changes only the bound and the error text, and the first study runs from its frozen runtime. `tiers verify` refuses on the three disputes until they are ruled. |
| 2026-11-30 | Coordinator rulings on the independent check, applied (revise, the auditor; zero spend, no provider call) | **1** All three disputes upheld, recorded as a `ruling` on each check (by, fit false, rule, reason) beside the auditor's and reviewer's fields: 4618696441 drops the generated-name check (F5, 4 to 3 fit), 586d66242d the workflow-key, capture and default check (F5, 14 to 13), 4da856acda the no-manager check (F2, 3 to 2). Hidden sets updated; one scored repetition on each of the three: the reference passes every node and the base fails exactly the fit nodes (`ruled_*` fields of `hidden_sets.jsonl`). **2** The sentences naming only the dropped checks are removed; fd107dae29 says resume logs exactly one error line; 12ea8483f0 names the existing test the fix breaks and the sources file it is expected to update. **3** 4da856acda's statement now states the class's move to its new module in a sentence of its own; its two checks stay. **4** 658374e119 stays, with a caveat on its record (the review rows hold only `agree`, so the caveat records the auditor's statement of the limit). **5** `tiers verify` reads a ruling's verdict and accepts an `agree` with a note; it now refuses only for the anchors record (Task 9): "110 usable packages lack stable anchors under study conditions". 22 tasks, 79 fit checks. |
| 2026-11-30 | Tasks 1, 2, 3, 4, 5 and 12 built (impl_code, an Opus 5.5 implementer; zero spend, no provider or CLI call; not yet reviewed or merged) | One commit a task on the implementer's branch; tests written first and seen failing. **Choices the plan left open, for review:** (1) the draw is read from a `draw` field on `tasks.jsonl` rows (`probe`: probe and calibration; `calibration`: calibration only), naming each row's check-withheld package (`layout.drawn`), which Task 10 must write; the smoke still runs the `set: smoke` row's in-tree id, not `194ad866a1-withheld`, until Task 10 gives the smoke its role. (2) The smoke's order rule applies while `arm_probe` is among the caps, so the first study's ladder-probe and Luna-smoke tests still run under its caps (`first_study` in the tests). (3) The stage rule had no kit function (the first study's was the operator's script): `study.py stage-count` counts settled calibration runs that are incidents, cut, without a final patch or contaminated, and exits 1 at 10% or more. (4) A judging fault is a judge that failed without a usage-limit cut, or summarize.py refusing the ratings; a hung harness stays an incident; only first pools are rebuilt. (5) A run "stopped at its cost bound" is read as the runtime's `spend_cap` refusal or a settlement above its worst case (the runtime checks its cap before each call, so a one-call run is not stopped mid-call). (6) The surrogate count is the attempt's `result-repair.json`, written only when a replacement was made. **Not done:** Task 5's real-CLI check (the brief forbade any CLI call), so the allowlist without `WebFetch` and `WebSearch` is unverified; the web-tool denial is in the harness's shared managed settings and reaches every kit that uses it. `rehearsal.py` still runs the first study's path and refuses until Task 13 rewrites it. **First study unchanged:** its ledgers, results and criterion files (378 files) hash identically before and after, and its readout recomputed read-only by its frozen runtime's code equals its stored `calibration.json` and `readout.md`. |
| 2026-11-30 | The independent review of the build ("fix first": the money path holds; five gaps let an operator choose outcomes or reach the first study's records) and the coordinator's twelve rulings, applied (revise_code, the same Opus 5.5 implementer; zero spend, no provider or CLI call) | **Major.** (1) A probe task's pair starts only when every earlier task's runs have settled; `--incomplete` names exactly the unstarted tail and only once the committed spend plus a pair's worst case (USD 1.50) passes the ceiling (section 3 amended). (2) Every command refuses a root that is, or lies under, the first study's runtime, work or pools root (`study.study_of`). (3) A final patch equal to the reference is a reported diagnostic, listed in both readouts and counted as it scores; a run is contaminated only when a network-reach scan hit on it is upheld (section 3 amended). **Minor.** (4) No hidden check runs below 12 pairs valid before the checks (section 3 amended). (5) Judging faults are named (`study.JUDGING_FAULTS`: the runtime's `provider_result_invalid` or `_missing`, read from the scoring run's terminal code, and summarize.py's rating refusals); a rebuilt pool no judge could start for want of spare judge calls leaves V2, inside the limit of two. (6) `specs/state.md` says `result_digest` is of the repaired bytes for a repaired provider result; the `specs/providers.md` sentence has a bullet of its own, for every evaluated provider result. The repair replayed read-only over the first study's 62 judge results changed only the two `ef68af8963-t0` files (its first and retest pools' Haiku judges), one surrogate each. (7) Both readouts state Task 5's limit (`readout.NETWORK_LIMIT`: fetches through variables, mirrors, other hosts and list-form subprocess calls are not detected); `LIMITS` no longer calls the repository's publicity unverified. (8) `arm_runs` refuses two runs for one slot. (9) Complexity measured with radon's counting rules (an AST script; no radon here): `summarize_pools` 16 to 4 (`summarize_pool` 11), `require_order` 16 to 8, `arm_probe_result` 17 to 9. (10) The web-tool denial is the harness's `deny_web` opt-in, on for this study's candidates and judges (`layout.DENY_WEB`), off for every other kit; a default unit's declaration, managed settings and bwrap arguments are byte-identical with `main`'s. (11) The smoke waits for a passing probe unconditionally; the first study's tests already recorded a passing probe event where they start a smoke, so none changed. (12) The real-CLI check is `rehearsal.py ROOT --cli-init-check CLI --approval ROW`, built and tested on a stand-in only; it needs the coordinator's approval row here first. `unshare --map-root-user` is refused on this machine and a nested bwrap cannot make a user namespace, so the unit itself runs without a network (`network=False`: bwrap's `--unshare-net`, an opt-in of the harness), after a probe in such a namespace can neither connect nor resolve. **Read for review:** ruling 3's frozen sentence is written as ruled ("only when a network-reach scan hit on it is upheld"); the kit still treats any upheld scan verdict as contamination, whatever the pattern (hidden-test names, another run's tree), as the first study did. |
| 2026-11-30 | Task 9: the leak audit and the anchors run again (run_experiment, an Opus 5.5 subagent; zero spend, no provider or CLI call) | **Leak audit** (`leak_audit.py --work /tmp/s2t9/leak2`, 18:41 to 18:56 PST, 15 min): 118 packages, one failing, a8ffc5997a's in-tree form (`lines`), rejected since the first build; the 22 kept check-withheld packages and the smoke's clean; `leak_audit.json` unchanged. A first pass (17:31 to 17:40) found the same and showed the audit's `network` record reading true, because it searched the sandbox's source for `--unshare-net`, which the real-CLI check's opt-out now holds; it now reads the harness's network flag for a declaration without the opt-out (`sandbox.network_args({})`, false), which candidate units get because `prepare.run_arm` takes no network argument; it is the harness default, not read from a prepared candidate unit (corrected by review ruling 5) (test first; the rerun's record reads false, as committed). **Anchors** (`anchors.py --work /tmp/s2t9/anchors` on the 22 kept packages and the smoke's, the kit's width of 4, 18:41 to 20:19, 98 min, on the kit code of `2ac7c4ae7`; the machine's 1-minute load average 51 to 104 at the repetitions): 23 of 23 stable, three repetitions of three each. **Nothing rejected: 22 tasks remain, Task 11 is not needed.** The anchors' scope (`anchors.packages`, which `tiers verify` and the freeze read) had stayed the first study's whole ladder (110 packages); it now covers the packages the draw names, as this task's "every package the study can draw, probe or smoke on" says, so `tiers verify` passes once Task 10 writes the draw. Any later edit to a kit or harness module puts these entries on another scoring path; the freeze runs the anchors again on its own code (Task 13). |
| 2026-11-30 | Task 10: the draw written (impl_code, the same subagent; zero spend) | `python -m experiments.seed_set.tiers draw` (committed 20:21:04 PST) wrote D1 to D5 into `tasks.jsonl`'s `draw` field from the 22 kept, clean and stable tasks (`tiers.draw`: every kept T4, then kept T3 in rank order until 20, in rank order; a pool short of 20 refuses), then `tiers verify` passed (118 packages, anchors stable for every package the draw names). **Probe and calibration (`probe`, D4, in rank order):** 8dbd13c7b8, 12ea8483f0, c68c574e64, 4618696441, 30b990b4ca, b18207f951, 47fa3b42f9, 23c53f56f7, 3523bab32e, b4dd0caf18, 658374e119, bb9f34adf6, f4378f6036, 586d66242d, fd107dae29, 2138361feb (each its `-withheld` package; three T4, 8dbd13c7b8, 4618696441 and fd107dae29, and thirteen T3). **Calibration only:** 5581e78b2a, 53f2778113 (T3), d1d4172d72, c9527756fe (T4). Counts corrected by review ruling 2. **Retest and early look (D5):** the first ten and the first three of those 20. **Smoke:** 194ad866a1-withheld (`draw: smoke` on the `set: smoke` row; the smoke now runs that package, not the in-tree row). **Left out:** 02a0067be4 and 4da856acda, the last two kept T3 by rank, with no reserve beyond them. A test recomputes the rule over the committed rows and requires the committed draw. |
| 2026-11-30 | Task 13, item 2: the rehearsal on stand-ins along study 2's path (run_experiment, the same subagent; zero spend, no provider or CLI call; the guarded real-CLI check neither built further nor run) | `rehearsal.py ROOT --path pass\|miss\|floor\|ceiling` replaces the first study's path (commit `2ac7c4ae7`), each path on its own ledger under ROOT/state, the real draw and packages, the stand-in `claude`, the plan's terms (probe USD 6, smoke 7.50, calibration 32.50; worst cases Haiku 0.50, Sonnet 1.00). The machine's load average stood at 50 to 175 on 32 cores all evening, so every stand-in start waited on the load guard; `--no-load-guard` (`b00ecabd7`) skips it for the rehearsal's own process and is recorded (`load_guard: off`); the anchors were run again on that code (20:25 to 21:34, 23 of 23 stable, `c3c004664`). Runs 21:36 to 22:53 PST, four paths in parallel. **Every path:** the smoke refused before the probe's outcome; a later task refused before the earlier pair settled; the readout refused with slots open and, after two pairs, with `--incomplete` inside the ceiling; each command started exactly its task's two runs, every pair in flight together, no two runs of one arm or of two tasks overlapping (ledger times); a second readout refused. **ceiling** (Sonnet at USD 0.45 a call): ten pairs and one Sonnet run started, the next Haiku start refused at USD 5.536 committed; an `--incomplete` one slot short of the unstarted tail refused; the tail named: incomplete, 10 pairs, valid runs 10 and 11, no hidden check run, no pass count; stop; USD 4.986 settled. **miss** (both arms fix the same 8): 16 pairs, S 8, H 8: miss, stop. **floor** (Sonnet fixes two): 16 pairs, S 2: "too hard for both arms", stop. After each stop the smoke, the calibration and another pair were refused and no start followed the stop. **pass** (usage limit on the first task's Haiku run): cut, starts closed, `resume-after-limit` reopened them, the cut slot not run again and its pair void; 15 pairs, S 15, H 8: pass, `calibration-tasks.json` (the draw's 20) and its `probe_readout` event; the smoke on 194ad866a1-withheld passed all eleven checks; the calibration's 18 runs on its first three tasks, the stage count, and the first pool of 8dbd13c7b8 judged by both judges; then **the kit's disk stop fired during that pool's summary (17.0 GB free on /, below 20 GB; other sessions' data)**, so the pass path did not reach the judging-fault rebuild, the early look, the other pools, the retests, the hidden-test hang or the calibration readout on real packages (the kit's offline tests cover each on toy packages). Every hidden result matched the stand-in plan: each reference patch passed every node, each unfixed run failed. Records: `/tmp/s2t13/kept/`. |
| 2026-11-30 | Coordinator rulings on the independent review of Tasks 9, 10 and 13 (coordinator; applied by revise_code, the same Opus 5.5 subagent; zero spend) | The review found nothing that mis-spends or changes the probe's result. **1** (accepted, blocks the freeze) Task 13 item 2 is unmet until the pass path runs to its end: re-run it after the fixes below, keep its footprint small, and if the kit's 20 GB rule fires again stop and report, never lowering the guard. **2** (accepted) The Task 10 row's tier counts and time corrected from `tasks.jsonl`. **3** (accepted, money path) A probe pair reserves both runs or neither: `study.candidates` refuses the pair before either run is prepared when the committed total plus the pair's worst case passes the ceiling (`layout.require_pair_fits`; `spend.reserve` unchanged), so no lone run can come from a ceiling refusal. **4** (accepted) No probe start after an `arm_probe` event, whatever its verdict (`rules.require_order`). **5** (accepted as wording) The leak audit's network record is the harness default for a declaration without the opt-out, not a prepared candidate unit; `prepare.run_arm` takes no network argument, and a shared expression would change the harness's signature. **6** (accepted) A draw test with a T4 ranked after every T3, which fails the mutation that drops D3. **7** (declined) No tests for the rehearsal or `--no-load-guard`: rehearsal-only, and the real guard is tested. **8** (accepted, minimal) `tiers verify` requires a clean `leak_audit.json` entry for every package the draw names; the audit file holds no package hash (stated where the check is documented). The freeze itself reads the anchors' record directly, not `tiers verify`, so ruling 8 binds the freeze through the procedure (Task 13 item 4 runs `tiers verify`). **Disk on `/home` (the first study's R18, section 3's stops):** no candidate command may run with under 50 GB free on `/home`; it has 24 GiB free today, so the probe cannot start until the owner frees room there; the coordinator neither deletes the owner's data nor lowers the rule. |
| 2026-12-01 | Task 13 rehearsal rerun after the review's rulings (revise_code and run_experiment, the same Opus 5.5 subagent; stand-ins only, zero spend) | Kit code at 6783ffb72 (rulings 3, 4, 6 and 8 applied). **Anchors** again, 2026-11-30 23:10 to 23:41 PST: 21 of 21 drawn and smoke packages stable (5912b7434); `tiers verify`: 118 packages of 67 tasks verified, anchors stable, leak audit clean. **Ceiling** (23:41 to 23:43): 10 pairs; at USD 4.536 committed the 11th pair (658374e119) was refused whole, neither run started (ruling 3), so no lone run; readout incomplete, 10 pairs, no hidden check; after the stop the smoke, the calibration and a further probe pair (ruling 4) refused, nothing started. **Pass** (23:41 to 01:28 PST): the cut voided pair 0's Haiku run; 15 complete pairs, Sonnet 15, Haiku 8, a pass; the smoke passed 11 of 11 checks; the calibration's 18 runs, the judging-fault rebuild (12ea8483f0, fault recorded, both judges rated twice, summarized), the early look, the three retest pools, the hidden-test hang (8dbd13c7b8, one node hung 4 times, none left running) and the calibration readout all ran to the end. The readout's decision: no judge passed its gate (V1 and V2 fail for both judges, V3 holds), as it must with stand-in judges that rate every changed clone S8; identity hits 0 in all seven pools. **Miss** and **floor** (01:31 to 01:59): miss (16 pairs, Sonnet 8, Haiku 8) and too_hard (Sonnet 2); after each stop a further probe pair refused (ruling 4), nothing started. Free space: `/` 27 GiB before, 37 GiB after, never under 25 GiB, so the kit's 20 GB rule did not fire; `/home` 24 GiB at the start and 51 GiB at the end (room freed outside this work). Records: `/tmp/s2t13/kept/` (`*-rerun.json`, `pass-rerun/`); the stand-in work directories were removed. |
| 2026-12-01 | Merge gate passed and merged to `main` (`5b170f859`); the `AGENTS.md` rule added; the guarded real-CLI check approved (coordinator; zero spend) | **Gate:** the whole suite on `main` `821b6dbf7` plus the study-2 branch `079cfd9c0` and the `AGENTS.md` paragraph: 26,994 passed, 8 failed: the four nanoBragg reference-harness tests that fail in any worktree, and four `SIGHUP` cases (`tests/test_provider_call_processes.py`, three; `tests/test_dashboard_terminal.py`, one) caused by the coordinator's launch under `nohup`, which ignores that signal; both modules pass run directly (143 passed). The fixes for the review rulings were read by the coordinator and not sent to a second independent review (about 40 lines of kit code; `spend.reserve` unchanged). **Rule:** section 5's paragraph is in `AGENTS.md`, "Experiment rules", unchanged. **Approval of Task 13, item 3 (this row is the `--approval` it names):** one start of the pinned Claude CLI by `rehearsal.py ROOT --cli-init-check`, in a study-2 unit without a network (bwrap's `--unshare-net`, after the kit's probe shows such a namespace can neither connect nor resolve), model argument `claude-haiku-5-5`, killed at its first `system/init` event; no request can reach the vendor, so the caps are 0 calls and USD 0; at most one repeat after an apparatus failure, none after a failed allowlist; the unit's credential copy is removed by the kit and is not read, printed or hashed by anyone. Authority: owner, 2026-11-30, "i delegate decisions to you", and, the same day, "you decide" on zero-spend probes that launch a real CLI. **Disk:** `/home` had 51 GiB free at 02:00 PST, so section 3's 50 GB stop is met by 1 GiB; it is read again before the first probe start. |
| 2026-12-01 | Task 13, items 3 and 4 up to the freeze: the guarded real-CLI check, the runtime, its anchors, the price table; the freeze not recorded (run_experiment, an Opus 5.5 subagent; 0 calls, USD 0) | **Real-CLI check** (`rehearsal.py /home/ollie/seedset2-cli-check --cli-init-check /home/ollie/.local/share/claude/versions/2.1.333 --approval` the Entry text of the row above). First attempt 02:20:41 PST: an apparatus failure before any session: the sandbox's dependency discovery refused the installed Codex CLI (0.172.0, installed 2026-11-23; `sandbox.CODEX_VERSION` admits 0.171.0) found on `PATH` through nvm; the no-network probe had passed; no CLI started, no credential was copied, the empty ROOT was removed. The one repeat, 02:21:02, with `PATH` `~/.local/bin`, miniconda's `bin`, `/usr/bin`, `/bin` (no nvm, so no Codex is discovered; the unit is Claude-only): passed. The no-network probe passed; the unit's declared `claude` is the pin `/home/ollie/.local/share/claude/versions/2.1.333`; the init event (`claude_code_version` 2.1.333, model `claude-haiku-5-5`, `apiKeySource` none, no MCP server) lists Bash, Edit, EnterWorktree, ExitWorktree, NotebookEdit, Read, ReportFindings, Skill, TaskStop, ToolSearch and Write; `foreign` [], `WebFetch` and `WebSearch` absent; the session was killed at that event, so no request reached the vendor. No `.credentials.json` or `auth.json` remains under ROOT (the kit removed the unit's copy; nobody read it). `cli-init-check.json` sha256 `b8e9b495b2032e310bf60001a190b421452b825f74ad16eb7feac78d2d825d51`. `--version` was not run (no other CLI start was approved); the pin's version string `2.1.333 (Claude Code)` follows the first study's pins and the init event, and `rules.check_cli` checks it at every start before the reservation. **Runtime** `/home/ollie/seedset2-rt`, detached at `7fe7d4dfe`: `main` `65c1958a5` plus the anchors record; its kit and harness code is `main`'s (the merge brought `experiments/compare/repos.py`'s `--no-chat` change, which moved the scoring path). **Anchors** on it, 02:21 to 02:54 PST: 21 of 21 drawn and smoke packages stable; `anchor_stability.json` sha256 `a0a0dcde…`; `tiers verify`: 118 packages of 67 tasks, anchors stable, leak audit clean. **`judge-calibration.json`**: both judges, the functional rubric, no calibration block, the same bytes as the first study's (sha256 `15748aea…`). **Price table read again**: the vendor page of 2026-12-01 gives the table's figures (Haiku 0.10 / 0.50, cache read 0.01, 1-hour write 0.20, five times above 100,000 prompt tokens; Sonnet 2 / 10, cache read 0.10, 1-hour write 4, no tier); table sha256 `41f32e59…`, unchanged since 2026-11-23. **Freeze not recorded: one term is open.** `record-freeze` requires `spend.largest_call_usd` per model, and this plan names none (the first study's plan took it "from the smoke or earlier sessions"). The freeze admits Haiku at most 0.10 (0.50 per call over the long-context ratio of 5) and Sonnet at most 1.00. The first study's largest metered calls: Haiku 0.0515 (candidate), Sonnet 0.3431 (judge). Option A: Haiku 0.10, Sonnet 1.00 (the most each per-call worst case admits; Haiku the first study's figure); option B: Haiku 0.10, Sonnet 0.35 (the first study's largest Sonnet call, rounded up). Both pass the freeze's checks in a dry run that writes no ledger; neither changes a cap, a ceiling or a per-call worst case. Every other term is drafted from sections 3 and 4 with the pin (`spend`: ceilings 6, 7.50, 32.50; per call 0.50 and 1.00). Free space: `/` 37 GiB and `/home` 51 GiB before and after; the kit's 20 GB rule did not fire. |
| 2026-12-01 | Coordinator ruling on `spend.largest_call_usd` (coordinator; zero spend) | **Option B:** `claude-haiku-5-5` USD 0.10, `claude-sonnet-5-5` USD 0.35. Basis: the first study's plan defines the term as the largest ordinary-rate call the criterion expects "from the smoke or earlier sessions", so it is set from what was metered, not from what the worst case would admit. The first study's largest calls were Haiku USD 0.0515 and Sonnet USD 0.3431; Sonnet is that figure rounded up; Haiku is the largest value its per-call worst case admits at the tier ratio of 5 (about twice the metered figure). The term changes no cap, ceiling or per-call worst case; a study-2 call larger than it is still bounded by its reserved worst case, and a unit settled above that closes every start, as the kit already has it. |
| 2026-12-01 | Task 13, item 4: the freeze recorded (run_experiment, an Opus 5.5 subagent; 0 calls, USD 0) | **`record-freeze` exit 0** at 02:56:40 PST: freeze event seq 1, the only row of the fresh ledger `~/.local/state/seed-set-2/spend-ledger.jsonl` (sha256 `72a1c2a8cc672464ab5f1f3ea66cd7a0508b05b9d41f345156c5a4b9bdf8c349`). **Runtime** `/home/ollie/seedset2-rt` detached at `7fe7d4dfe3827dae636fa58f9f3e1b71e88471dc` (`main` `65c1958a5` plus the anchors record); code trees `experiments/seed_set` `eb65c1fcb7517c4fed1435f965f2624297c7097d`, `experiments/compare` `bf90d074c44e174d0a011cfe832341f529866773`. Placing `criterion.json` (untracked and excepted, like `judge-calibration.json`) changed neither the runtime's commit nor a tracked file, so the anchors record and `tiers verify` stood and nothing was rerun. **Hashes (sha256):** `criterion.json` `890a76a53ee04205d2fba2140e73c58ef45a6254e9a7b1eeab9f5e2f22ce3dc6` (the drafted terms of sections 3 and 4, `spend` with ceilings 6, 7.50 and 32.50, per call 0.50 and 1.00, `largest_call_usd` 0.10 and 0.35 by the ruling above, and the CLI pin); `judge-calibration.json` `15748aea841b3f021e6c79b5022feee9ac43e0842dfd183af7a03d323323600a`; `tasks.jsonl` `690b5caf995be0b863e39ba8e28b3c4518240337c73340f23fbabccd535d32d8`; `anchor_stability.json` `a0a0dcdef21674b786b0f598308aab57873de8606ba75d9e9c6107c3a1a143c3`; the price table `41f32e59ee88828b03a8f2e80907f04dc59ff2cb8431eedc268e2aa943182230`; `score_functional.orc` `8bba062e9f48beba38de0b0d722298fc86e83f1af3ae6d64f6b01f9dbb48edd4`; programs `common.orc` `d8c46f534c74cd1642ba9f8d086170075f6e64b9c5c3afe8d312132f9797cf15`, `direct.orc` `b222dec818b2bfd03be1c5886c723ec4d4322cbfd7e87b13876dea7457c9a0da`, `implement_check_repair.orc` `353f6bb19896a93cfe4a555981009b3f9a58c22700051ba4cd6f0b525cbd65d8`, `implement_review_revise.orc` `a64fc42189474755d4ab4ceebd42f3dcc56e5428a3a633b04b96d3a9fd45293c`, `retry_until_check.orc` `a916b4c924ad80c8adb9e0c0dddc9a53869db98b31faeac3398a28dc7140bda2`; each package's tree id is in the freeze event. **CLI pin:** path `/home/ollie/.local/share/claude/versions/2.1.333`, version `2.1.333 (Claude Code)`; the version string was taken from the init event of the real-CLI check and the first study's pins' form, not from `--version`; every start checks it (`rules.check_cli`) before it reserves. **`cli-init-check.json`** sha256 `b8e9b495b2032e310bf60001a190b421452b825f74ad16eb7feac78d2d825d51`. **Operator conditions for paid starts:** (1) a `PATH` without the Codex 0.172.0 install (nvm's `bin`): the sandbox's dependency discovery refuses any Codex other than 0.171.0, so a unit's preparation fails, before its reservation, while that install is on `PATH`; (2) the pinned CLI first on `PATH` (a directory whose `claude` is the 2.1.333 version file, as the first study's `~/seedset-pin/bin`), not the no-provider stubs, or the unit declares another CLI and the pin check refuses; a self-update of `~/.local/bin/claude` before the first start means renewing the pin and recording the freeze again. Free space: `/` 37 GiB, `/home` 51 GiB. |
| 2026-12-07 | The CLI pin renewed and the freeze recorded again (approval; coordinator; 0 calls, USD 0) | **Why:** the pinned file `/home/ollie/.local/share/claude/versions/2.1.333` no longer exists (Claude Code's self-update keeps only recent versions; 2.1.334 to 2.1.339 are installed, 2.1.339 the newest, 2026-12-07 13:29), so every start would fail `rules.check_cli`; the freeze row's operator condition (2) names this case. **Approved:** copy the newest installed version file to a directory the updater does not prune (`/home/ollie/seedset2-pin/versions/<version>`, with `/home/ollie/seedset2-pin/bin/claude` linking to it), and make that copy the pin; then one guarded real-CLI check of the new pin by `rehearsal.py ROOT --cli-init-check <pin> --approval` this row's Entry text, on the terms of the 2026-12-01 approval row (a unit without a network, model argument `claude-haiku-5-5`, killed at its first `system/init` event, so no request can reach the vendor: 0 calls, USD 0; at most one repeat after an apparatus failure, none after a failed allowlist; the unit's credential copy removed by the kit and not read, printed or hashed); then `criterion.json`'s `spend.cli` pin set to the new path and version, every other term unchanged, and `record-freeze` again on the same runtime. If the allowlist differs from the 2026-12-01 check's (Bash, Edit, EnterWorktree, ExitWorktree, NotebookEdit, Read, ReportFindings, Skill, TaskStop, ToolSearch, Write; `WebFetch` and `WebSearch` absent; no MCP server; `apiKeySource` none), stop and report: no freeze and no probe. Authority: the owner's delegation of 2026-11-30 ("i delegate decisions to you"; "you decide" on zero-spend probes that launch a real CLI). |
| 2026-12-07 | Spend row: the arm-separation probe (coordinator, under the budget delegation and section 3; to be spent by a run_experiment Opus 5.5 subagent named in its brief) | **Tranche** `arm_probe`, section 3 unchanged: the 16 D4 tasks in order, one `direct` `claude-haiku-5-5` and one `direct_sonnet` `claude-sonnet-5-5` run each at effort `medium`, 2,400 s call limit; at most 16 Haiku and 16 Sonnet calls; priced ceiling USD 6; per-call worst case USD 0.50 Haiku and USD 1.00 Sonnet; no judge, no retry, no top-up. Starts only after the row above has produced a passing check and a new freeze. **Account and allowance:** the units use the owner's Claude subscription login (the account of the coordinating session). **Meter line:** section 3 asks for the five-hour meter at or under 50%. The owner, 2026-12-07, answering the coordinator's report that the probe waited on that reading and on disk: "free up disk space. you have carte blanche on usage". The coordinator reads "carte blanche on usage" as releasing the meter line for this tranche, so no meter reading is recorded; a usage-limit answer still cuts its unit and closes every start (section 3, "Usage limits"), and reopening after one needs `resume-after-limit`. **Disk:** `/home` 119 GiB free and `/` 59 GiB at 21:31 PST (section 3's 50 GB rule and the kit's 20 GB rule met). **Cumulative delegated spend** stays far below the USD 300 line (this study's ledger: 0 so far; the first study's USD 14.31 priced). |
| 2026-12-07 | The pin renewed, its guarded real-CLI check passed, the freeze recorded again (run_experiment, an Opus 5.5 subagent; 0 calls, USD 0) | **Pin** (21:32 PST): `/home/ollie/.local/share/claude/versions/2.1.339` (the newest installed; 2.1.338 is not installed, none newer) copied byte-identical to `/home/ollie/seedset2-pin/versions/2.1.339` (sha256 `d75a18d2410ad9e4975803acf90135def745fa25a676baf84387265e82254bfe`), `/home/ollie/seedset2-pin/bin/claude` linking to it; `--version` run once as `rules.check_cli` runs it (empty home, `PATH` `/usr/bin:/bin`, no session): `2.1.339 (Claude Code)`, exit 0. **Check** (`rehearsal.py /home/ollie/seedset2-cli-check-2 --cli-init-check /home/ollie/seedset2-pin/versions/2.1.339 --approval` the Entry text of the first 2026-12-07 row, 21:32:38 to 21:32:39 PST, `PATH` the pin's `bin`, `~/.local/bin`, miniconda's `bin`, `/usr/bin`, `/bin`): passed on the first attempt. The no-network probe passed; the init event (`claude_code_version` 2.1.339, model `claude-haiku-5-5`, `apiKeySource` none, no MCP server) lists Bash, Edit, EnterWorktree, ExitWorktree, NotebookEdit, Read, ReportFindings, Skill, TaskStop, ToolSearch and Write, the 2026-12-01 allowlist; `foreign` [], `WebFetch` and `WebSearch` absent; no credential file remains under ROOT. `cli-init-check.json` sha256 `2aeca4a83b2bd7dd0d53c41509d16b83ea4fe2ffc3ee29b5800f0313bdc1e885`. **Freeze:** `criterion.json`'s `spend.cli` set to that path and `2.1.339 (Claude Code)`, nothing else changed (sha256 `890a76a5…` to `e50cc7f8fbc254141caf966c1b4d9dfa50f767e60fe250ca260d55d461479227`); `tiers verify` passed (118 packages of 67 tasks, anchors stable, leak audit clean); no tracked file changed, so the anchors were not rerun; `record-freeze --reason` exit 0 at 21:32:56 PST, freeze event seq 2, runtime `7fe7d4dfe3827dae636fa58f9f3e1b71e88471dc`, code trees, `judge-calibration.json`, `tasks.jsonl`, `anchor_stability.json`, price table and programs hashes unchanged from seq 1. |
| 2026-12-07 | The probe's first pair, then a pause: a Sonnet run settled above its worst case (run_experiment, the same subagent; 2 calls, USD 1.50 priced; the probe stopped for a coordinator ruling) | **Disk before the first start** (21:33:37 PST): `/home` 118 GiB, `/` 59 GiB. **Pair 1, 8dbd13c7b8-withheld** (both reserved 21:33:39, `PATH` the pin's `bin` first, then the check's): `direct` `claude-haiku-5-5` completed, settled 21:38:37 (5 min), 1 call, 42 messages, 3,064,315 metered tokens (output 37,919, cache write 104,560, cache read 2,921,752), USD 0.1021, visible check passed, scan clean, not the reference patch; `direct_sonnet` `claude-sonnet-5-5` completed, settled 21:47:53 (14 min), 1 call, 36 messages, 4,241,619 tokens (output 35,946, cache write 158,565, cache read 4,047,036), **USD 1.3986, above its USD 1.00 per-call worst case** (`over_reserved`; the runtime's cap is checked before each call, and the one call ran the whole session), visible check passed, scan clean. No hidden check was run (the readout runs them). **The kit's consequence:** a `pause` event (seq 7) closing every start, "a unit settled above its worst case"; the next pair (12ea8483f0-withheld) was refused at 21:47:54 before anything was prepared or reserved. Under section 3 and the kit (`probing.py`: a settlement above the worst case is "stopped at its cost bound") that Sonnet run is invalid and voids pair 1. **Not resumed:** the brief allows `resume-after-limit` after a usage limit only, and this pause is not one. **What the figures imply, for the ruling:** a pair here cost USD 1.50 against the plan's USD 0.12 to 0.41 (Haiku about 5 times and Sonnet about 13 times the first study's per-call figures); at that mean only pairs 2 to 4 could start before `require_pair_fits` refuses (committed 1.50 + 3 × 1.50 = 6.00), and every Sonnet run above USD 1.00 is invalid and pauses again, so 12 complete pairs are out of reach unless Sonnet runs fall to about USD 0.28. Ledger `~/.local/state/seed-set-2/spend-ledger.jsonl`: 7 rows, sha256 `eb27492378b49ef9803039d9fb859470a25d4987133b4e303fe533652679b917`; committed `arm_probe` USD 1.5006 (1 Haiku, 1 Sonnet call). Disk after: `/home` 119 GiB, `/` 53 GiB. The Haiku call (USD 0.1021) also passes the criterion's `largest_call_usd` of 0.10, a term only the freeze reads. Records: `/home/ollie/seedset2-work/records/{direct,direct_sonnet}/run-1`. Measure-free figures only; no quality claim. |
| 2026-12-07 | Coordinator ruling on the pause: reopen under the frozen terms (coordinator; zero spend) | **Reopen** the starts with the kit's own reopening command, every frozen term unchanged: caps 16 + 16, ceiling USD 6, worst cases USD 0.50 and 1.00, validity, outcomes and margin as section 3 states them; pair 1 stays void. Where the command asks for the owner's meter reading, the entry is the owner's words of 2026-12-07 ("you have carte blanche on usage"; the second 2026-12-07 row), no number; if the kit refuses without a number, stop and report, and no reading is made up. **A later settlement above its worst case** voids its pair as the kit has it, and is reopened again under this ruling, at most four times in all, so the in-flight overshoot of the ceiling stays bounded by one pair's excess each time; a fifth such pause, or any kit stop, ends the probe at that point. At the ceiling, `--incomplete` names the unstarted tail exactly as section 3 says. **Why reopen:** pair 1 is one of the three T4 tasks (106 hidden nodes), and thirteen of the remaining fifteen are T3, where the first study's Sonnet calls were priced about USD 0.10, so 12 complete pairs remain possible (they need a mean pair near USD 0.27 or less from here); the probe's per-task costs are also the figures any later plan must be priced from. **Not done:** raising a cap, the ceiling or a worst case, which would be a top-up that this study's rule in `AGENTS.md` forbids; it is the owner's decision. **Noted for the owner:** at pair 1's costs the calibration's USD 32.50 would not hold either. |
| 2026-12-07 | The reopening under that ruling refused by the kit: it needs a numeric meter reading (run_experiment, the Opus 5.5 subagent of the probe; 0 calls, USD 0; the probe stays paused) | `study.py resume-after-limit --reset <now> --five-hour "you have carte blanche on usage" --weekly "you have carte blanche on usage" --read-at <now>`, run once from the runtime: exit 2, "argument --five-hour: invalid float value" (the command's `--five-hour` and `--weekly` are required floats, and `spend.require_reading` also requires two percentages below 100 read between the reset and now). Nothing was written: the spend ledger is unchanged (7 rows, sha256 `eb27492378b49ef9803039d9fb859470a25d4987133b4e303fe533652679b917`), the pause (seq 7) stays open, no pair 2 started. Per the ruling, no reading was made up and the probe stopped here for the coordinator. |
| 2026-12-10 | The arm-separation probe closed, superseded by the [seed selection plan](2026-12-10-seed-selection-plan.md) (coordinator; zero spend) | No further start is made under the probe's spend row of 2026-12-07: one pair ran and is void (2 calls, USD 1.50 priced). The study's 22 kept tasks reach the seed selection line through L3's freeze (15 are in L3's list; 7 were screened out on FT-1 stage A's records). This study's records, ledger and roots are not read or written by that line, and nothing is pooled. The smoke and calibration of section 4 will not run. |

## 7. Open points, each with a recommended default

Points 2, 6, 7 and 9 of the first version were settled by rulings R7, R2, R10 and R9. Ruling R10 kept the
defaults of points 1, 3, 4, 5, 8 and 10; points 1, 3, 4, 11 and 12 are closed below by the build and the rulings
on its review (ledger rows of 2026-11-30); points 5, 8 and 10 stay open until Tasks 10 and 13 and the probe's
first start.

1. **Where the surrogate fix lives** (Task 3). *Default:* where the reproduction shows, in the runtime if that is
   where, with one sentence in `specs/providers.md` and a runtime review. *Closed:* in the runtime, for every
   evaluated provider result, with its own bullet in `specs/providers.md` and `result_digest` defined in
   `specs/state.md` (review ruling 6).
3. **V4 "not assessed"** (Task 4). *Default:* non-blocking, as the first study's ruling of 2026-11-11 had it, with
   the readout saying the judge passed on V1 to V3 alone; the cross-task figure is a diagnostic only. *Closed:*
   kept by R10 and built so in Task 4.
4. **V1 with tasks lost to judging faults.** Decision 4 changes V2 only. *Default:* V1 unchanged; the rebuild of
   Task 4 gives V1 its anchors back in most cases. *Closed:* kept by R10; V1 is unchanged in the build.
5. **The smoke task.** *Default:* `194ad866a1-withheld`, not audited, outside the draw, so the smoke exercises the
   withheld check through a workflow before the calibration does. Until Task 10 gives it its role in
   `tasks.jsonl`, the kit's smoke still runs the in-tree smoke row (the build's choice 1).
8. **The account and allowance for the probe.** *Default:* the account the units use at the first start and the
   owner's allowance then in force (on 2026-11-25: 20 points of the weekly meter a day), read and recorded before
   the first start without naming the account.
10. **Mining after a short audit** (Task 11). *Default:* this repository's later history by the same method; only
    if that also falls short does the line end.
11. **The web tools in candidate sessions** (Task 5). *Default:* denied for both arms; the alternative, keeping
    them and relying on the scan, leaves a `WebSearch` for the commit's subject undetected. *Closed:* denied for
    this study's candidate and judge units, by the harness's `deny_web` opt-in (review ruling 10); the real-CLI
    check of the allowlist is Task 13's guarded step (review ruling 12).
12. **A hidden check past its backstop** (section 3). R4 makes a hidden-check timeout a failing node; the kit
    bounds each node at 240 s and the whole check by a backstop for a harness that itself hangs. *Default:* a node
    past its bound fails the node; a check past its backstop is an apparatus failure that makes the run invalid,
    as the first study treated it. *Closed:* the default, as section 3 states it (review ruling 4: such a run is
    invalid afterwards, and the probe is incomplete if that leaves fewer than 12 pairs).

## What this plan makes harder

- The seeds a later evaluation selects will be tuned to the check-withheld form, which favours programs with a
  check step, and to statements an auditor wrote.
- The first study's records cannot be pooled with this one's; its figures are read from its frozen runtime only.
- The task set carries a recorded reviewer's judgement per hidden check; a draw of 20 from at most 25 leaves no
  reserve.
- Candidates lose the web tools, and full network isolation stays unbuilt.
- A probe that does not pass ends the seed-set line; reopening it needs a new decision.
