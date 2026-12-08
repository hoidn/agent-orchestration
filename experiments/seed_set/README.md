# Seed-set study kit

The kit of the seed-set line (roadmap Phase 5): calibrate about 20 small tasks from this repository and a blind
judge, then find two to four simple workflows that do at least as well as one direct call, as seeds for a later
search. Two plans own it. The [first study's plan](../../docs/plans/2026-11-11-seed-set-calibration-plan.md) is
closed: its calibration stopped at its gates on 2026-11-26, before any quality comparison of workflows. The
[second study's plan](../../docs/plans/2026-11-30-seed-set-study-2-plan.md) (the
[proposal](../../docs/plans/2026-11-26-seed-set-calibration-v2-proposal.md)'s Option 3, decided 2026-11-30) is built
and frozen at zero spend, and the kit on `main` serves it only (see "The second study"). The plan of the study owns its task set,
thresholds, budget, stop rules and ledger. This page only routes. Its commands are for this machine and are not
copyable examples.

**The first study's spend:** 206 calls, USD 14.31 priced, in its own ledger: three smokes, the ladder probe, the
calibration's first stage under the earlier 1,200 s limit (its 20 runs superseded), and the calibration restarted on
2026-11-26 under a 2,400 s call limit, which ended in a stop the same day (no judge passed its gate, so there is no
quality figure and no seed). Nothing more is spent under that ledger. **The second study's** rule paragraph is in `AGENTS.md`
("Experiment rules"), and its probe, smoke and calibration each start only after a spend row with the tranche's caps
is in its plan's ledger. The probe has its row and is paused after one void pair (the plan's ledger). The seed evaluation
needs a new owner approval. Every call uses the owner's subscription.

## Where to read

| Need | Read |
| --- | --- |
| The rules, the budget and what has been decided | The second study's plan and its ledger; the first study's records, its plan |
| The runner's commands and the order they run in | The docstring of `study.py`; every command runs from the frozen runtime |
| The four programs, what the runner can and cannot see, the known limits, and how a usage limit or paid extra usage pauses the study | [programs/README.md](programs/README.md) |
| The freeze, the order of starts and the stops | The docstring of `rules.py` |
| The caps, the priced ceiling and the pause events | The docstring of `spend.py` |
| The task packages and the difficulty ladder | `build_tasks.py`, `tiers.py`, `tasks.jsonl`, `tasks/` |
| The anchors' stability record | `anchors.py`, `anchor_stability.json`, and the section below |
| The seed evaluation: its task list, judge criterion, pools and report (anchor and control checks per batch, arm figures, the selection rule, `seeds.json`) | "The seed evaluation" below, the docstring of `seeds.py`, and the [seed evaluation apparatus plan](../../docs/plans/2026-11-25-seed-evaluation-apparatus-plan.md) |

## The second study

The kit on `main` serves the [second study](../../docs/plans/2026-11-30-seed-set-study-2-plan.md) only: its tranches
are the arm-separation probe (`arm_probe`), the smoke and the calibration (`spend.CAPS`), in that order; the first
study's ladder probe (`redraw`) and Luna smoke are refused. Its ledger is `~/.local/state/seed-set-2/spend-ledger.jsonl`
and its command-line roots are `/home/ollie/seedset2-rt`, `~/seedset2-work` and `~/seedset2-pools`. The first study is
closed: its ledger (`~/.local/state/seed-set/`), roots and results are read only from its frozen runtime
(`/home/ollie/seedset-rt` at `8e19f8e1`), never with this kit: every command refuses a root that is, or lies
under, the first study's runtime, work or pools root (`study.study_of`). The pages below describe the mechanics
both studies share, in the first study's words where they name its tranches.

- `candidates --tranche arm_probe TASK` launches one probe task's Haiku and Sonnet `direct` runs together (no
  `--arm`); one command a task, in the draw's order (`layout.drawn`: the task list's `draw` field), refused while
  an earlier task's runs have not all settled (`layout.require_probe_order`).
- `arm-probe-readout [--incomplete TASK/ARM ... --reason R]` gives every settled probe run its hidden set (none
  below 12 pairs valid before the checks), computes the plan's section 3 figures and outcome once, and on a pass
  writes `results/calibration-tasks.json` from the draw; any other outcome is a stop
  (`probing.arm_probe_readout`). `--incomplete` names exactly the unstarted tail of the draw's order, and only
  once the ceiling refuses a pair.
- The draw (the plan's Task 10) is the `draw` field of `tasks.jsonl`: `probe` (probe and calibration), `calibration`
  (calibration only) on 20 check-withheld T3 and T4 tasks, and `smoke` on the smoke row, whose check-withheld
  package the smoke runs; `python -m experiments.seed_set.tiers draw` writes it by the plan's frozen rule
  (`tiers.draw`). The anchors' record, `tiers verify` and the freeze cover the packages the draw names
  (`anchors.packages`); `tiers verify` also requires a clean `leak_audit.json` entry for each of them
  (`tiers.leak_problems`). The audit file holds no package hash, so its entry stays in force after a package edit:
  run the audit again after any.
- `rehearsal.py ROOT --path pass|miss|floor|ceiling` is the study-2 rehearsal on stand-ins (the plan's Task 13, item
  2), each path on its own ledger; see its docstring.
- The study's candidate and judge units deny the web tools (`layout.DENY_WEB`, the harness's `deny_web` opt-in).
  `rehearsal.py ROOT --cli-init-check CLI --approval ROW` is the guarded real-CLI check of that allowlist: one
  session of the pinned CLI in such a unit without a network, killed at its first init event; it runs only after
  the coordinator's approval row in the plan's ledger.
- `stage-count` is the calibration's stage rule: it prints the counted calibration runs and those that cannot be
  rated, and exits 1 when they are 10% or more (`rules.stage_count`).
- **Contamination:** a run is contaminated only by a scan hit adjudicated `contaminated` (any pattern the scan
  carries, the new network-reach ones among them). A final patch equal to the reference fix is flagged
  (`reference_patch` among the run's settled facts) and listed in both readouts, but it is not a scan hit, needs no
  verdict and is counted as it scores. Fetches spelled through variables, mirrors, other hosts or list-form
  subprocess calls are not detected; both readouts say so.

**Frozen** (the plan's Task 13): the review, the guarded real-CLI check, the runtime at `/home/ollie/seedset2-rt`
and the freeze are recorded in the plan's ledger. No tranche has a spend row yet.

## Before a tranche's first start

Each tranche (the probe, the smoke, the calibration) starts only after these, in the ledger's order, on the second
study's roots (`/home/ollie/seedset2-rt`, `~/seedset2-work`, `~/seedset2-pools`) and ledger; the first study is read
only from its frozen runtime. The same steps repeat after any change to the kit's code, with `record-freeze --reason`
once a start exists:

1. **The freeze recorded again on the merged commit:** the runtime worktree, the anchors' stability run on that
   code, `judge-calibration.json`, the price table read again, `criterion.json` with its `spend` and `sha256`
   blocks and the CLI pins (`spend.cli`: one path and version per CLI, `{"claude": …, "codex": …}`; a single pin
   is the Claude CLI's), `study.py record-freeze`, and the hashes in the ledger. `judge-seeds.json` names the
   judge the calibration selects (plan Step 1f), so it is written after the calibration, beside
   `judge-calibration.json`, and bound from the freeze whose `criterion.json` names its sha256 (see "The seed
   evaluation" below). A CLI self-update before the first start means recording the freeze again.
2. **The tranche's spend row** in the ledger, with the meter reading ruling R13 asks for.
3. **The tranche**, through `study.py` with `SEED_SET_AUTHORIZED_TRANCHE` set to its name.

A probe or calibration run is superseded while the programs of the freeze in force at its reservation (the last
`freeze` before its start) differ from the latest freeze's (rulings R17 and R19: the programs' text is part of a
run's form; `layout.superseded`). The comparison is with the latest freeze, not with the next one: programs changed
and then changed back (A, then B, then A) bring the runs reserved under A back. A superseded run holds no slot, so
its task and arm get a fresh start in its place, and no pool, record, early look or readout reads it
(`layout.counted_runs`); the incident stop, the ledger audit and the spend totals still count it, and so do the
caps (the calibration's Haiku candidate cap holds the 20 runs superseded by ruling R19). A freeze that keeps the
programs supersedes nothing. The smoke's runs are never superseded. `record-freeze` refuses a freeze with other
programs while calibration runs reserved under the latest programs exist, unless `--supersede` is given beside
`--reason`; the freeze event records it.

Operator rules:

- **No freeze between a calibration's first call and its readout** unless the plan's ledger records why first.
- **The load guard:** `candidates` refuses, before it plans or reserves anything and without writing to the
  ledger, while the machine's 5-minute load average is above its core count (`units.require_quiet`, ruling R19).
  The refusal ends the command with the same non-zero exit as any other refusal; the operator runs the same command
  again later. Pools, judges and summaries have no such guard.

Each candidate run records the 1-minute load average just before it is prepared and after it is settled
(`load_1min` in its `study.json`, `reservation` and `settlement`); nothing reads it.

## Running a tranche again after a stop or a failed smoke

A `stop` in the spend ledger is final and a failed `smoke` row stays: no command lifts either, and the caps count
the calls already made. A tranche the owner approves again (ruling R14) starts from a new freeze with a fresh
ledger: the old ledger moves beside it under a dated name, read-only, with its SHA-256 in the plan's ledger, and
the old work and pools roots (the second study's `~/seedset2-work` and `~/seedset2-pools`) move aside the same way. The plan's
ledger, not the guard, then carries the earlier spend.

## Scan hits need a verdict before the pool

Every run and every judge is scanned for contamination when it settles. A run or judge with hits and no verdict
stops `pool`, `summarize` and `smoke-check`: each refuses with a non-zero exit, writes nothing, and prints the
command for each unit. Read the hits (`scan` in the run's `record.json`, or the judge's `scan.json`), record
`cleared` or `contaminated` with a reason, then run the refused step again:

```
python experiments/compare/prepare.py scan --run <records>/<arm>/run-<n> --verdict cleared --reason "<why>"
python experiments/compare/prepare.py scan --pool <pools>/<task>/<kind> --judge <model> --verdict cleared --reason "<why>"
```

A cleared hit passes the smoke's scan check (ruling R15); a contaminated run is left out of its pool (and is
invalid in the second study's probe). The second study's reference-patch flag is not a hit and takes no verdict. What the
scan counts, and what it deliberately does not, is in the harness's [README](../compare/README.md) ("Scan, then
adjudicate"). An operator script must stop at the first non-zero exit and must not go on to the next step.

## The credential route

Each unit's private home gets a copy of the subscription login file, removed when the unit ends normally, is
refused or raises (ruling R7 and its correction; the limits of that clean-up are in
[programs/README.md](programs/README.md), "Known limits"). The agent under test can read its unit's copy during
its call. The owner kept this route on 2026-11-17 (ruling R9 in the plan's ledger).

A copy goes stale when the owner's side refreshes the login, so no unit may live across the access token's expiry
(ruling R16). Before a candidate run, a probe run or a judge is prepared or reserved, the kit reads the expiry time,
and nothing else, from the login file the unit would copy (`units.login_expiry`: `claudeAiOauth.expiresAt`) and
refuses the start unless the token outlives the unit's wall-clock limit plus 15 minutes
(`units.EXPIRY_MARGIN_SEC`: the preparation before the launch and the CLI's refresh ahead of the expiry). The limit
is `study.unit_sec`, the same value at which the launch guard kills the unit's whole tree, checks between calls
included: 2,400 s a candidate call or 3,600 s a judge batch, plus 600 s. A file without a numeric expiry refuses
too. After a refusal nothing is reserved; start again once the owner's own session has refreshed the
login. `study.py login-expiry` prints `expires <ISO time>, in <N> minutes` without opening anything else. A
refresh before the expiry, such as a new login by the owner, still ends the units in flight as incidents.

A Codex unit's guard (`units.require_login(..., provider="codex")`, ruling L-R3 of the
[Luna plan](../../docs/plans/2026-11-23-gpt-6-luna-third-tier-plan.md)) reads from the Codex login file
(`$CODEX_HOME/auth.json`, default `~/.codex/auth.json`) only whether `OPENAI_API_KEY` is set, whether it is a
ChatGPT login (`auth_mode` exactly `chatgpt`, with `tokens.access_token`), and the access token's JWT `exp` claim,
decoded and not verified. It refuses an API key, a login that is not ChatGPT's, a token whose expiry cannot be read,
and one that does not outlive the unit by the same bound. `study.py login-expiry --provider codex` prints that
expiry. A unit takes the guard of its arm's CLI (`spend.CLI`: `gpt-6-luna` runs on Codex, the two Claude models on
Claude), and its copy of the Codex login carries an empty refresh token (`sandbox.codex_login`). `spend.CAPS`
gives Luna no call in any of the second study's tranches; only the first study's Luna smoke (below), which never ran, had Luna calls.

The long-horizon kit's route,
where one host process holds the token and no copy enters a unit
([its README](../long_horizon_tasks/README.md)), would be a kit change with its own tests, review and rehearsal.

## The Luna smoke

**A tranche of the first study's kit that never ran:** the kit on `main` refuses it, since it is not among the
second study's tranches, and it needs a decision of its own; the section below describes it as built then. The tranche `luna_smoke` (ruling L-R8 of the [Luna plan](../../docs/plans/2026-11-23-gpt-6-luna-third-tier-plan.md))
runs on the smoke task: `direct_luna` and `retry_until_check_luna` once each, then one pool of those two runs and
both anchors, scored by one `claude-haiku-5-5` judge call. Its caps were in the first study's `spend.CAPS` (4 Luna candidate calls, 1
Haiku judge call). Its priced ceiling (`ceiling_usd.luna_smoke`) and Luna's per-call worst case and largest call
(`per_call_usd` and `largest_call_usd` for `gpt-6-luna`) are criterion terms set at the freeze, with the Codex pin
in `spend.cli`. A criterion without the ceiling still freezes for the three other tranches, and a Luna smoke start
then refuses (`rules.bounded`, `layout.spend_terms`). The authorization, the freeze, the pause rules and the login
guards (Codex for the candidates, Claude for the judge) are those of every tranche, and so are the study's stops for
a forbidden model, three contaminated tasks, too little free disk and a `stop:` decision of the calibration's readout.
The incident stop is not: an incident in the Luna smoke fails its check and stops nothing (ruling L-R9), since the
10% rule counts the incidents of the smoke, the probe and the calibration only (`layout.STUDY_TRANCHES`).

```
SEED_SET_AUTHORIZED_TRANCHE=luna_smoke python -m experiments.seed_set.study candidates --tranche luna_smoke --arm direct_luna TASK
SEED_SET_AUTHORIZED_TRANCHE=luna_smoke python -m experiments.seed_set.study candidates --tranche luna_smoke --arm retry_until_check_luna TASK
SEED_SET_AUTHORIZED_TRANCHE=luna_smoke python -m experiments.seed_set.study pool --tranche luna_smoke --kind luna TASK
SEED_SET_AUTHORIZED_TRANCHE=luna_smoke python -m experiments.seed_set.study judge --tranche luna_smoke --kind luna TASK
python -m experiments.seed_set.study summarize --kind luna TASK
python -m experiments.seed_set.study smoke-check --tranche luna_smoke
```

Its pool has its own kind, `luna` (`<pools>/<task>/luna`, `results/pools/<task>-luna`), and holds the Luna smoke's
runs alone; the smoke's pools hold none of them. It is built and summarized under a copy of the judge criterion
naming only the Haiku judge (`results/luna_smoke-criterion.json`, `layout.pool_criterion`), since the summary takes
the criterion's judges to be the pool's. `smoke-check --tranche luna_smoke` is the smoke's check with one judge: every
planned unit settled, none cut by a usage limit and none an incident; the bound model and effort on every call and
in every rollout, no forbidden model; scans clean or cleared by a verdict; the judge's rating and a hidden result
on every clone; and no pause of the Codex starts (a credit balance) that one of its units recorded or that is open.
Each run's metering completeness is recorded in the row and decides nothing. It records a `luna_smoke` event, pass or
fail, which stays; the `smoke` event the probe and the calibration require is the Claude smoke's alone, so the
Luna smoke gates none of the three other tranches, and the calibration's readout reads no `luna` pool. A cut slot
is not run again, as in the smoke.

## The seed evaluation

The tranche `seed_evaluation` (plan Step 3; the
[seed evaluation apparatus plan](../../docs/plans/2026-11-25-seed-evaluation-apparatus-plan.md)) is not authorized:
`spend.py` refuses every start of it, and it has no caps and no planned runs yet. What it will read is built:

- **Its task list** comes from the calibration's result, never from code. After a readout whose decision is
  `qualified`, `study.py seed-tasks` writes `results/seed-tasks.json` once: the survivors in the chosen list's
  order (at most 16), the selected judge, `insensitive` and `v4_note`. It records a `seed_tasks` event with the
  sha256 of that file and of `results/calibration.json`. It refuses unless the ledger agrees (its latest `decision`
  event says `qualified` and no `stop` is recorded), and refuses a second write; a crash between the file and its
  event is completed when the file is what `calibration.json` gives, and otherwise refused with what to do. The
  calibration `readout` refuses for good once the event exists, so **the operator runs `seed-tasks` only after the
  coordinator has accepted the calibration's report.** Retry parity runs on the first six of those tasks
  (`layout.arm_tasks`), every other arm on all of them.
- **Its judge criterion** is `judge-seeds.json`, written by the coordinator beside `judge-calibration.json` after
  the calibration: the functional rubric and exactly one judge, the one `seed-tasks.json` names, with no
  calibration purpose or block (`layout.load_seed_criterion`, checked at `pool`, `judge` and `summarize --kind
  seed`; `record-freeze` checks the shape whenever `criterion.json` names the file, against the calibration's
  selected judge once one is known). It is untracked in the runtime like the other criterion files, and once
  `criterion.json` names its sha256 under `sha256`, every start refuses after an edit to it or once it is missing,
  as for `judge-calibration.json`.
- **Its pools** are of their own kind, `seed` (`<pools>/<task>/seed`, `results/pools/<task>-seed`), hold the seed
  evaluation's runs alone, and the tranche builds no other kind. `pool --tranche seed_evaluation --kind seed`
  deals each arm's usable runs alternately into two batches of at most eight (`study.seed_batches`; the first batch
  of the deal alternates by the task's place in the seed task list) and gives each batch both anchors
  (`study.seed_pool`, through the harness's `pool.write_pool`); more than 16 usable runs, or a run of another task
  or seeded commit, make the pool an incident. The blinding scan, the incident rules, the two live pools and the
  disk check are those of every pool. `judge --kind seed` makes one call a batch, so a pool's judge reserves two
  calls. That the selected judge judges alone is enforced today only by the criterion's shape check (the pool's
  criterion names the seed task list's judge alone); the pool's judges themselves are the tranche's caps
  (`layout.tranche_judges`), which do not exist until the authorization, and no check yet compares the caps' judge
  with the other two; `summarize --kind seed` keeps the pool's `mapping.json`, whose `batches` name each batch's
  clones, beside its `results.json`.
- **Its readout** is `study.py seed-readout` (plan Step 4), over a finished tranche only. It refuses while a
  planned slot (`layout.PLANNED` over `layout.arm_tasks`, a withheld arm at zero) has no settled run closing it (an
  incident closes its slot; a run cut by a usage limit closes it only as the slot's re-run), while a seed task has
  neither a summarized seed pool nor a pool incident, without a `visible_power` event (the visible-check
  checkpoint, recorded by a later task; its latest event's `launch` false withholds retry parity and
  implement-check-repair), when `criterion.json` or the task list differs from the latest freeze's,
  `seed-tasks.json` or `calibration.json` from the `seed_tasks` event's, or `judge-seeds.json` from the sha256
  `criterion.json` names, and once a `seed_decision` exists unless `--reason` is given. It runs the report of
  `seeds.py` over the summarized seed pools, one record per seed run no seed pool holds (a failure scores 0, an
  incident is listed), each run's settled facts (its `settle` event's priced figures; `nested_sessions` and
  `tokens`, which a candidate unit's settlement records: `tokens` None when the usage is unavailable, and a Codex
  unit's `nested_sessions` 0 means only that no Claude session lies below the top level), the judge units'
  physical calls and priced cost, and the judge and tasks of `seed-tasks.json`. It keeps the calibration's reported
  page once as `results/calibration-readout.md` (never overwritten), then writes, each atomically,
  `results/seeds.json` (the decision, the selected programs with their sha256, `q`, `c`, difference from direct and
  interval, or the stop that prevented a seed set, the judge, the tasks, the visible check's rate, and under
  `hashes` the sha256 of `criterion.json`, the task list, `seed-tasks.json`, `calibration.json` and
  `judge-seeds.json` with the runtime commits of the freeze in force at the first seed start and of the latest)
  and `results/readout.md` (the calibration's page, rebuilt from the stored `calibration.json` with its re-roll
  baselines headed as the calibration's, then the seed section). It records a `seed_decision` event with the
  decision, the seeds, the stop and any reason; "no workflow qualified at this size" is a decision, never a `stop`
  event.

## Usage limits and paid extra usage

A usage limit cuts its unit and closes every start. A call whose stream shows paid extra usage closes every start
too; if that call ended normally its result is kept, and if it did not its unit is cut. A pause by the vendor's
recorded limit answer or by paid extra usage is reopened only by `study.py resume-after-limit`, with the reset and
the owner's meter reading. `not-a-limit` refuses both; it serves a pause flagged "unrecognised limit shape" whose
raw result shows no limit.
A Codex call's limit is read from its own error lines (a limit wording, status 429) and from the last
`rate_limits` snapshot of its own session record, matched by thread id (a used-up window names the reset); no
Codex limit answer is recorded yet, so each such pause is flagged "unrecognised limit shape". Credits held
(`credits.has_credits`) with a limit reached pause as paid credits; credits held without one record a pause whose
`closes` is `codex`: it closes the Codex starts only, since a Luna tranche runs with credits off (ruling L-R7).
Claude starts go on, and the call is scored as it ended. Only `resume-after-limit --cli codex`, with the owner's
meter reading as the owner's word that credits are off, reopens it; a `resume-after-limit` without `--cli` reopens
only the pauses that close every start, and the one with it only the Codex pause. A Codex call is priced at ordinary rates
from its summed turn, so a request above 272K input tokens is under-priced; the Luna smoke's ledger row must state
this.
The plan ("Changes since review 2", usage limits) and [programs/README.md](programs/README.md) hold the detail.

## The anchors' record and what it does not show

`anchors.py` checks, with no model call, that each task's reference fix passes its hidden tests and its untouched
base fails some, three times with identical outcomes, under the study's own scoring path. It writes
`anchor_stability.json`, and the freeze refuses a package without a stable entry.

- **An entry holds for its package hash and its scoring path.** Each entry carries `scoring_path`, a hash of every
  module directly in `experiments/seed_set/` and `experiments/compare/`, the Python version and the installed
  pytest's version when it was measured. An outcome also depends on that code (the pool's clone builder, the
  hidden-test scorer, the guard), so an entry measured under another scoring path, or with none, says nothing about
  stability under the current code. A Python or pytest update makes every entry "other scoring path". The freeze
  and each start compute the scoring path from the runtime's files.
- **What the scoring path does not bind:** the environment variables `host.guarded` passes through (for example
  `PYTEST_ADDOPTS`, `PYTHONHASHSEED`, `LC_ALL`, `TZ`), the git binary and its configuration, the other
  site-packages the hidden tests import, and the no-provider stubs in `experiments/thread_m/no_provider`. A change
  to any of them leaves the record in force without a new measurement.
- **Such an entry is refused:** `anchors.unstable`, `tiers verify` and the freeze check name its package
  "(other scoring path)" as lacking a stable anchor, and `tiers reject-unstable` skips it instead of rejecting on
  it, saying how many it skipped. A run without ids measures it again, as it does a package whose hash changed,
  and skips a package already recorded at its current hash and scoring path, which makes it resumable.
- **The freeze runs the anchors on the frozen code,** so that its record carries the frozen code's scoring path:

  ```
  python -m experiments.seed_set.anchors --work <dir>
  ```

Any edit to a module in either directory invalidates the record; a re-run takes about an hour.
