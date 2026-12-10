# Harness Evolution: Plan And Ledger

**Role:** plan of the harness-evolution track. It owns what is approved, the frozen design of each approved
experiment, the caps and the [ledger](#7-ledger). The [design](../design/harness_evolution.md) owns the question, the
literature, the operators, the stage 0 results and the later stages; `AGENTS.md` owns the calibration, model,
credential and spend rules; the kit is `experiments/harness_evolution/` (its
[README](../../experiments/harness_evolution/README.md)). Commands here are for this machine and are not copyable
examples.

**Status:** two experiments approved by the coordinating session on 2026-12-09 (section 1). Nothing spends except
through the two launchers, each of which refuses without its approval row in the ledger below.

## 1. What is approved, and the rulings it rests on

The coordinating session's message of 2026-12-09 ("Design accepted as the track's working design; rulings and
go-ahead for its first two paid experiments"), under `AGENTS.md`, "Spend and experiments", "Who writes a workflow"
and "Stronger models for the benchmark line":

| | Approved | Priced cap |
| --- | --- | --- |
| Experiment 1, proposer smoke | 150 calls: 90 by the strong authors `claude-opus-5-5`, `gpt-6.2-astra` and Gemini 4 Carbon at declared effort, 60 by the cheap breadth arm; compile outcomes and distinctness only; the first five calls of each author alone, read, then the rest | USD 80 |
| Experiment 2, variance and effect pilot | 8 programs × 12 oracle-checked repository-edit tasks × 3 trials, workers `claude-haiku-5-5` and `gpt-6-luna`, after the oracle check passes for those 12 on this machine; a wiring check of one program on one task first | USD 180 |

Not approved here: experiment 3 of the design (the reviewer search), which waits for the reviewer test on
`pivot/tb-p1`; every later stage.

**Ruling 1 (qualification).** FT-1's oracle rule qualifies a family for search: each task's reference passes its
hidden set and the untouched base fails it, checked on this machine. Fitness is the verifier and priced cost; no
model judges anything.

**Ruling 2 (forks).** No fork in experiments 1 and 2: every candidate is a whole new registered run through public
`run`. Whether a search may continue a copy of a run is being settled separately as an explicit amendment to boundary
invariant 1. The loop keeps reuse behind a switch and reports costs without it.

**Binding on every live call.** Subscription logins only. The launchers start everything under `env -i` with a short
allowlist, so that no key of the calling shell reaches any process; the names of the variables of each launch are
recorded, never values, and a variable whose name holds KEY, TOKEN, SECRET or PASSWORD refuses the launch.
`codex login status` must report a ChatGPT login. No model id containing `fable` is launched, and the read-outs fail
if a record holds one. `agy usage` is read and recorded before the first and after the last Gemini call. Nothing
answers a CLI's trust or login dialog: such a call is an `error`. Each run has a fresh scratch workspace holding
nothing of the owner's. Live runs are started in tmux. At a usage limit every start pauses and the stop is reported;
a call a limit cut is recorded as `cut` and is not run again inside the tranche. An isolation incident stops the
tranche, and so does incomplete metering, read as follows (the track lead's reading of the coordinating session's
rule, recorded here for it to reverse): a call that ended normally without complete usage means the metering is
broken and stops the tranche; a call that was killed at its time limit, failed, or was cut has no usage for a known
reason, is counted at its worst-case reservation, never lower, and stops nothing.

## 2. Experiment 1: proposer smoke

**Question.** How often does a strong model's proposed harness program compile; how many proposals are distinct
programs, from each other and from the 116 mechanical mutants of the seeds; what kinds of edit do the strong authors
make that the operators cannot; what does an admitted proposal cost; and what does a cheap author lose on each count?

**No task is run and no quality is claimed.** Compile outcomes, program digests and priced cost are measure-free
figures, so no family is qualified for this experiment.

| Author | CLI | Model id | Effort | Calls |
| --- | --- | --- | --- | --- |
| `opus` | Claude Code | `claude-opus-5-5` | high | 30 |
| `astra` | Codex | `gpt-6.2-astra` | high | 30 |
| `carbon` | Antigravity CLI | `gemini-4-carbon-high` (the CLI's ids carry the effort; priced by the `gemini-4-carbon` row) | high | 30 |
| `haiku` (breadth arm) | Claude Code | `claude-haiku-5-5` | medium | 30 |
| `luna` (breadth arm) | Codex | `gpt-6-luna` | medium | 30 |

**One proposal** is one run of `experiments/harness_evolution/proposer/mutator.orc` (a one-step typed program)
through public `orchestrator run`, in a fresh scratch workspace that holds four things, the same for every author:
the parent program, the other two seeds as examples of the language, a note of what the stage style and the language
allow, and three failed stand-in runs of the parent with their typed step results and check output. The author
writes its changed program to a file and returns that path with one sentence of rationale. Each author makes 10
proposals for each of the three seeds, in a fixed interleaved order; proposal k of a seed is shown the k-th set of
three failed runs. The author is not told to compile and is given no compile command; the read-out says whether it
ran one anyway.

**Counting; none is retried.**

| Status | What it is |
| --- | --- |
| `ok` | the run ended with a program file: then `compiles` (with its digest), or `refused` with the compiler's codes |
| `invalid` | the run ended without a valid typed result or without the file |
| `timeout` | past the call's 900 s limit or the run's wall-clock guard |
| `cut` | a usage limit cut it: every start pauses |
| `error` | any other failure, a trust or login dialog included |

**Read-out, frozen.** Per author: calls by status; the compiled share of all calls with a Wilson interval; refusals
by code; distinct digests; proposals equal to their parent; proposals inside the mechanical neighbourhood (the three
seeds and their 116 one-edit mutants); novel proposals (compiled, outside that neighbourhood) and how many of those
are distinct, within the author and across authors; per novel proposal the features the operators cannot produce
(new prompts, records or commands; forms the seeds do not use; a changed prompt body; a model outside the workers'
table); priced cost per call, per compiled proposal and per distinct novel proposal; wall time. The strong author
with the lowest priced cost per distinct novel compiled proposal proposes in the stage 1 search.

**Caps.** 30 calls an author; priced ceiling USD 80 for the experiment, USD 20 of it for the first five calls of
each author. A call reserves its worst case before it starts (USD 2.00 `opus` and `astra`, 3.00 `carbon`, 0.30
`haiku` and `luna`; `carbon` reserved 1.50 in the first five calls, one of which metered 2.10, so the rest reserves
3.00 to keep the ceiling exact) and the run carries the runtime's `--max-cost-usd` at that figure (not for `carbon`, whose model
id has no price row of its own: its reservation, its 900 s limit and the wall-clock guard bound it); a start that would take
settled cost plus open reservations past the ceiling is refused. Two calls in flight at most.

**Stops.** A usage limit (pause; exit 4). Three calls in a row by one author that give no result (`error` or `timeout`) end that author's part. The
Gemini quota is read with `agy usage` before the first `carbon` call, before every fifth and after the last; below
15% remaining on either of its two meters no `carbon` call starts (at zero the CLI draws paid credits). Any
record with a model id containing `fable`, or a call that ended normally without complete priced usage, stops the
tranche (exit 5).

**Prices.** `gpt-6.2-astra` and `gemini-4-carbon` have no row on `main`; this branch adds the two rows the reviewer
test's branch uses (list prices per million tokens read 2026-12-09 from LiteLLM's public table, which cites the
vendors' pages): `gpt-6.2-astra` input 8, output 40, cached input 0.4, cache write 10, and above 272,000 input tokens
16, 60, 0.8, 20; `gemini-4-carbon` input 4, output 20, cached input 0.2, cache write taken as the input rate.

**How it starts.** `HEVO_SPEND_AUTHORIZED=yes experiments/harness_evolution/proposer/run_proposer.sh RUNTIME WORK
--scope <first5|rest>`, in tmux, from the runtime's own copy. `RUNTIME` is a frozen worktree of this branch outside
the main checkout; `WORK` is a scratch root outside every repository. The run's ledger is
`~/.local/state/hevo-e1/ledger.jsonl`.

## 3. Experiment 2: variance and effect pilot

**Question.** What are the trial and task variances of the repository-edit family at the cheap worker tier, and does
any single structural edit move the pass rate by an amount a race of affordable length can see?

**Tasks and the rule that chose them.** Seed-set study 2's check-withheld packages of its `ladder` and `drawn` sets
that no draw of that study names (`draw` empty), that are not rejected, and whose anchor record FT-1's oracle check
can read (measured on the package as it is now, its base failures the head of the hidden list): two of tier T3, ten of T2, eleven of T1. Order within a tier:
`sha256("harness-evolution-pilot-2026-12-09|<fix commit>")`. The tasks are the first two of T3, the first six of T2
and the first four of T1 that pass the oracle check; a package that fails is replaced by the next of its tier.
(Amended before any call: the rule first took the one undrawn T4 package and five of T1. That package's anchor record
is of an earlier package version, so FT-1's oracle check refuses it, as it refuses the record of one T2 package (`9f46516eae`)
whose base failures are not the head of the hidden list; this track does not rewrite study 2's records. The two
undrawn T3 packages with a readable record take the harder end instead.)

**Kept apart from FT-1 stage A and from study 2.** FT-1 runs study 2's `probe` draw (tier T3 and T4 packages) from
`/home/ollie/ft1-rt`; study 2's own tranches use its `probe`, `calibration` and `smoke` draws. No task here is in any
of them. This experiment has its own frozen runtime, its own work root, its own ledgers
(`~/.local/state/hevo-e2/ledger.jsonl`, which holds the first wiring cell alone, and
`~/.local/state/hevo-e2b/ledger.jsonl`) and its own read-out; no record of one is read, pooled or recomputed by the
other. It shares two things with FT-1 and says so: the subscription logins, and so their usage limits, and this
machine. The first wiring cell ran beside FT-1 at two units in flight. By the coordinating session's ruling the
pilot proper starts only after FT-1 stage A has finished or stopped for good, on that session's word and not on a
reading of FT-1's files, and then runs four units at a time; it pauses on any limit.

**Oracle check (qualifies each task; no spend).** FT-1's, by its own function (`ft1.stage_a.oracle_task`): twice,
the reference fix passes every hidden node and the untouched base fails exactly the nodes study 2's anchor record
lists. The record is `experiments/harness_evolution/pilot_oracle.json`, with the scoring path it was measured on; the
launcher refuses when the path or a package has changed.

**Programs** (`experiments/harness_evolution/pilot_programs/`; every call at effort medium with a 2,400 s limit, and
every prompt says so in FT-1's words: "This call ends after 40 minutes of wall-clock time; work that is not finished
and reported by then is lost."):

| Program | Structure | Calls at most: Haiku, Luna |
| --- | --- | --- |
| `single` | one Haiku agent (seed 1) | 1, 0 |
| `single_luna` | the same on `gpt-6-luna` | 0, 1 |
| `check_repair` | `single`, then up to two rounds of the visible check and a repair | 3, 0 |
| `check_repair_luna` | the same with both calls on `gpt-6-luna` | 0, 3 |
| `plan_check_repair` | plan, change, check and repair (seed 2) | 4, 0 |
| `review_luna` | `single`, a `gpt-6-luna` reviewer, one Haiku revision when it objects | 2, 1 |
| `retry` | up to three fresh Haiku attempts, the tree reset before each, stopping at the first that passes the visible check | 3, 0 |
| `takeover` | `retry` with the second attempt by `gpt-6-luna` | 2, 1 |

Seed 3 of the kit (two candidates kept and restored in one tree) is not run: it needs a command that saves and
restores a git tree, which no reviewed boundary of the comparison harness provides; `retry` and `takeover` use the
harness's own `reset-clone`. The Sonnet program of the design's pilot is dropped: the approval names Haiku and Luna
as the workers.

**Why the limit is in the prompt.** The first wiring cell (`4da856acda-withheld/review_luna/0`) lost its first call
at the limit. The clone is the repository at the task's base commit and carries its `AGENTS.md` and `CLAUDE.md`,
which tell an agent to follow narrow tests with a broad check. The worker made its change in the first six minutes,
then ran a broad selector of the suite on 16 workers inside the sandbox at a machine load of about 55, compared three
unrelated failures with the base, and started the broad selector again; it was killed at 2,400 s. The clone's rules
are part of the task as packaged and stay. FT-1 stage A, on packages of the same family, leaves them too and tells
every worker its limit; the pilot's first programs did not, and their plan and review calls had 1,200 s. They now do
exactly as FT-1's (kit commit of 2026-12-09; no other change to a program).

**Cells.** 8 programs × 12 tasks × 3 trials = 288, one unit each, named `<task>/<program>/<trial>`. The first wiring
check was `review_luna`, trial 0, on the task with the fewest hidden nodes (`4da856acda-withheld`); it failed its
gate as told above and stays on record in its own ledger, unchanged and never run again. The second wiring check is
`review_luna`, trial 0, on `0877dcf095-withheld` (the coordinating session's ruling), under the ledger `hevo-e2b`: it
runs both CLIs in one unit. Then the other 286 cells, trial by trial, task by task, program by program, so that a
stop leaves a balanced prefix. No cell runs twice.

**Scoring.** FT-1's: a run passes when every node of the package's hidden set passes on the run's final patch,
applied to a fresh clone behind the no-provider guard; a run without a final patch fails. The visible check only
routes the program.

**Isolation.** FT-1's unit runner (`compare.prepare.run_arm`): a clone at the task's base commit alone, the withheld
test outside the clone and the sandbox, the agents in the Bubblewrap sandbox with positive mounts only, a private home
with a copy of the login of each CLI the program names (removed when the unit ends), web tools denied, the unit's
call cap and its exact model lists in the shims (`claude-haiku-5-5` for Claude Code, `gpt-6-luna` for Codex, either
list empty when the program does not name that CLI), the runtime's `--max-cost-usd` at the unit's worst case, and the
unit's process tree killed at its wall-clock limit. The session audit of each CLI must find only the bound model.

**Read-out, frozen before the first call.** Per program: pass count and rate with a Wilson interval, calls, tokens,
priced cost and wall time per unit, cut and void cells. Variances: the within-cell trial variance of one program
(unbiased, from three trials), the variance of its pass rate across tasks (the variance of the task rates less their
trial noise) and, for each contrast below, the trial variance of one paired task-trial and the
variance of the difference across tasks, estimated as `power.py` does. Contrasts, each a paired difference in pass
rate over the 12 tasks with a 95% interval from resampling tasks: `check_repair` − `single`; `check_repair_luna` −
`single_luna`; `plan_check_repair` − `check_repair`; `review_luna` − `single`; `retry` − `single`; `takeover` −
`retry`; `single_luna` − `single`. For each contrast, the number of paired task-trials a race needs to detect the
measured difference with 80% power at the gate's level, and the stage 1 search repriced at that length. The first
wiring cell enters as the observation it is (not passed; run alone before the pilot at two in flight and a load of
about 55, before the prompts named the limit); `review_luna` − `single` is given with it and without it.

**What it can and cannot say.** 36 paired task-trials a contrast resolve about 18 points on these 12 tasks (5%
one-sided, 80% power; 21 two-sided), if the trial variance is near the public Terminal-Bench figure of 0.2. The
experiment states no harness as better than another beyond what an interval above supports, and nothing about tasks
outside the 12. A contrast whose interval includes zero is reported as inconclusive, with the effect sizes it excludes
and the trials that would resolve it; it is never reported as no effect, and the word null is kept for an interval
that excludes the effect sizes that matter (owner, 2026-12-09: "that sounds like insufficient statistics not a null
result").

**Caps.** For the experiment: 540 `claude-haiku-5-5` and 216 `gpt-6-luna` calls (every cell at its most; each wiring
cell is one of the 288) and a priced ceiling of USD 180, USD 2 of it for a wiring check. The first wiring cell took 2
and 1 of those calls as reserved and USD 0.50, its worst case; the ledger `hevo-e2b` therefore carries 538 and 215
calls and USD 179.50, its wiring check USD 2 of that. A call reserves USD 0.50 (FT-1's worst case for both models).

**Stops.** As FT-1's: a usage limit, paid extra usage or a Codex credit balance pauses every start (exit 4); a
session audit that finds another model, more calls than reserved, an isolation breach, or a completed run with a call
that has no usage stops the stage (exit 5); a wiring cell that is not an observation with complete metering stops it,
a call killed at its limit included (the coordinating session's ruling: the gate exists to show complete metering
and the two-CLI unit working).

**How it starts.** `HEVO_SPEND_AUTHORIZED=yes experiments/harness_evolution/run_pilot.sh RUNTIME WORK`, in tmux, from
the runtime's own copy, after `python -m experiments.harness_evolution.pilot oracle --runtime RUNTIME` has written
the oracle record and it is committed.

## 4. Later stages

The design's section 6 and 13, repriced after experiment 2's read-out. Each needs its own approval row here. The race of stage 1b allocates its units equally and paired (the design's section 4.5, frozen 2026-12-09 on the stage 0 simulator: no adaptive rule saved trials at K = 3 to 6), 192 units a generation; each search's final program is confirmed against the seed by the held-out scoring, a paired comparison of 100 task-trials frozen before the search and scored by the kit's sign-flip test at one-sided 0.1. Experiment 2 stays at fixed allocation: its job is unbiased variances.

## 5. What this plan makes harder

- Two experiments share logins with FT-1 stage A; a limit reached by one pauses the others, and whose calls reached
  it cannot be told.
- The proposer smoke runs each CLI on the owner's login on this host, so the owner's user-level settings of that CLI
  are loaded with it; what an author sees beyond its workspace is not fenced, only recorded.
- The pilot's programs are those the harness's reviewed commands allow, not the kit's three seeds.
- Price rows for two models are added on this branch and on the reviewer test's; the two must agree when merged.

## 6. Records

Run records and read-outs are untracked: live trees and unit records under the scratch work root, read-outs and
ledger copies under `.tmp/pitch-2026-12-09/harness-evolution/results/` of the main checkout.

## 7. Ledger

Row forms, which the launchers parse (a row whose first cell is a date). The plan's authoritative copy is the main
checkout's once this branch is merged, and this branch's worktree (`.worktrees/px-hevo`) until then.

```
| YYYY-MM-DD | APPROVE hevo-e1 scope=<first5|rest> runtime=<commit, 9 or more hex> caps=<the kit's caps text> | <whose words> |
| YYYY-MM-DD | APPROVE hevo-e2b scope=<wiring|pilot> runtime=<commit, 9 or more hex> caps=<the kit's caps text> | <whose words> |
```

A row `| <date> | STOP hevo-e1 | … |` or `| <date> | STOP hevo-e2b | … |` stops every start of that experiment. The
one `APPROVE hevo-e2` row below opened the first wiring cell; the kit no longer reads that name.

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-12-09 | Design accepted as the track's working design; experiments 1 and 2 approved with the caps of section 1; rulings 1 and 2 | The coordinating session's message of 2026-12-09, under `AGENTS.md` "Spend and experiments", "Who writes a workflow", "Stronger models for the benchmark line" |
| 2026-12-09 | Zero-spend kit moved under version control on `pivot/harness-evolution`: design, plan, kit, 76 tests on stand-in agents | Nothing spent |
| 2026-12-09 | Both launchers built (impl_code, two Opus 5.5 implementers; stand-ins only) and read by the track lead: `proposer/` and `pilot.py` with `run_pilot.sh`; a rehearsal of each on stand-in CLIs | Nothing spent. 72 tests in the two new modules pass, with the kit's 76 and 5 on the power table's reading rule. Departure from the first design: experiment 1 runs on the host through the built-in metered provider templates under `env -i` (the comparison harness runs neither Opus nor `agy`); experiment 2 runs in the comparison harness's sandboxed units as FT-1 does. The seed with saved candidates is not in the pilot (no reviewed tree save and restore inside a unit); `retry` and `takeover` take its place |
| 2026-12-09 | Rules fixed before any call (track lead): (1) the pilot's tasks come from study 2's undrawn `ladder` and `drawn` packages whose anchor record FT-1's oracle check can read, 2 of T3, 6 of T2, 4 of T1 (section 3 says why the first rule's T4 package and one T2 package are out); (2) incomplete metering stops a tranche when a call ended normally without usage, and a killed, failed or cut call counts at its reservation and stops nothing (section 1); (3) three calls in a row without a result, errors or timeouts, end an author's part in experiment 1; (4) a contrast whose interval includes zero is reported as unresolved, never as no effect | For the coordinating session to reverse |
| 2026-12-09 | Owner's correction on how stage 0 was reported ("that sounds like insufficient statistics not a null result") applied to the design | Comparisons whose intervals include zero are now reported as inconclusive with their standard error and smallest detectable effect (design, section 10.6; `stage0_power.py`): against the leader +2.3 points, detectable only from 6.7; the family specialisation contrast +0.8 with a standard error of 2.5 over tasks (the 0.6 reported first was over splits), detectable only from 7.1. Nothing spent |
| 2026-12-09 | Preflight readings under `env -i`, no model call | `codex login status` (0.171.0 at `~/.local/codex-0.171.0/bin`): a ChatGPT login. `agy usage` at 17:40 PST: Gemini weekly 36%, five-hour 92%; at 18:36 PST: weekly 34%, five-hour 96% (another session is using Gemini). CLIs: `claude` 2.1.339, `agy` 1.5.27. The calling shell holds `GEMINI_API_KEY` and `CLAUDE_CODE_MESSAGING_TOKEN` (names only); neither is on the launchers' allowlist |
| 2026-12-09 | Oracle check of the pilot's tasks on this machine (`pilot oracle`, FT-1's `oracle_task`; no model call) | All 12 of the rule's first tasks pass, none replaced: twice each, the reference fix passes every hidden node and the untouched base fails exactly the recorded nodes. Record: `experiments/harness_evolution/pilot_oracle.json`. Tasks: T3 `02a0067be4`, `4da856acda`; T2 `3442aef203`, `0877dcf095`, `d3f83ef4c4`, `53e7ea6a0d`, `c48d8fcc06`, `7d719eed79`; T1 `e1b500dcb9`, `4a287cbdb5`, `f7822614a6`, `f57104af2a`. None is in FT-1's order or in a draw of study 2 (`pilot.kept_apart` refuses one that is) |
| 2026-12-09 | APPROVE hevo-e1 scope=first5 runtime=b0a7d40aef72 caps=opus:5,astra:5,carbon:5,haiku:5,luna:5 ceiling=USD20 | The coordinating session's message of 2026-12-09: experiment 1, 150 calls, priced cap USD 80, "first five calls per author alone, read, then the rest". This row opens the first five calls of each of the five authors (25 calls, USD 20 of the USD 80). Runtime frozen at `/home/ollie/hevo-rt`; work root `/home/ollie/hevo-work/proposer`; run ledger `~/.local/state/hevo-e1/ledger.jsonl`; inputs built on stand-ins before this row (30 sets, manifest in the work root). Codex 0.171.0. Authors run on the host with the owner's logins, so the owner's user-level CLI settings load with them and their session files land in the owner's stores |
| 2026-12-09 | APPROVE hevo-e2 scope=wiring runtime=b0a7d40aef72 caps=haiku:2,luna:1 ceiling=USD2 | The coordinating session's message of 2026-12-09: experiment 2 after the oracle check passes, "a wiring check of one program on one task first". This row opens one unit: `review_luna`, trial 0, on `4da856acda-withheld` (the selected task with the fewest hidden nodes), at most 2 `claude-haiku-5-5` calls and 1 `gpt-6-luna` call, USD 2. Runtime `/home/ollie/hevo-rt`; work root `/home/ollie/hevo-work/pilot`; run ledger `~/.local/state/hevo-e2/ledger.jsonl`. At a usage limit the launcher pauses (exit 4) and the cut unit is recorded as cut, counted at its worst case and not run again |
| 2026-12-09 | Experiment 1, first five calls per author: done and read (runtime `b0a7d40aef72`; 18:47 to 19:38 PST) | 25 calls, none cut, timed out or failed; 24 proposals compile (the one refusal: `luna`, `frontend_parse_error`); every proposal of the three strong authors is outside the 116 mechanical mutants and distinct from the others (15 of 15); `haiku` 3 and `luna` 3 novel of 5. Priced USD 12.25 of the USD 20 (per call: `opus` 0.31, `astra` 0.49, `carbon` 1.63, `haiku` 0.011, `luna` 0.004). Metering complete on every call; `carbon` reports `gemini-4-carbon-high` and is priced by its declared row; no Fable model id in any record. `agy usage`: Gemini weekly 34% and five-hour 96% before the first `carbon` call, 32% and 89% after the fifth. Read: `carbon` calls run 344 to 877 s against a 900 s limit and metered up to USD 2.33 against a reservation of 1.50, so the rest reserves USD 3.00 a `carbon` call (kit and section 2 changed before the rest's row); the 900 s limit is kept as declared, a `carbon` call that passes it is a `timeout` |
| 2026-12-09 | Experiment 2, wiring cell: run, and the wiring check failed; the experiment is stopped by its own gate (runtime `b0a7d40aef72`; 18:50 to 19:30 PST) | `4da856acda-withheld/review_luna/0`: observed, not passed. Its first `claude-haiku-5-5` call was killed at its 2,400 s limit while the agent, its change made in the first minutes, ran and re-ran the clone's own sampled broad test check at a machine load of about 55; the Luna review never ran, so the two-CLI path was not exercised. 1 Claude Code call, 0 Codex calls; session audit clean (Haiku only), no scan hit, no isolation breach; 1.64 M tokens read from the stream; the killed call has no final usage, so it is counted at its worst case, USD 0.50 of the USD 2. The gate reads a wiring cell without complete metering as a failure and recorded a stop: nothing more can start under `hevo-e2`. Not rerun and not reopened: a second wiring cell, the call limit under this load and when to run beside FT-1 are the coordinating session's to rule |
| 2026-12-09 | APPROVE hevo-e1 scope=rest runtime=9ef4e5f41596 caps=opus:30,astra:30,carbon:30,haiku:30,luna:30 ceiling=USD80 | The coordinating session's message of 2026-12-09: experiment 1, 150 calls, priced cap USD 80, "first five calls per author alone, read, then the rest". The first five are read (row above); this row opens the other 25 calls of each author, the USD 80 counting the USD 12.25 already settled. Runtime `/home/ollie/hevo-rt` at `9ef4e5f41596`, which differs from the first five's only in `carbon`'s reservation (USD 3.00) and this plan. Same work root, inputs and run ledger. Gemini quota read before the next `carbon` call and every fifth; below 15% ends `carbon`'s part |
| 2026-12-09 | Rulings of the coordinating session on experiment 2, for the owner to reverse | (1) A second wiring cell, `review_luna` trial 0 on `0877dcf095-withheld`, under a new ledger name and approval row, priced cap USD 2; the first cell stays on record unchanged, its USD 0.50 counted against the USD 180. Before it, find why the worker spent 40 minutes on the clone's broad test check, and treat it as FT-1 does. (2) The pilot proper after FT-1 stage A has finished or stopped for good, on that session's word, at the same 2,400 s limit, four in flight. (3) The wiring gate stays strict: a call killed at its limit fails it. (4) Experiment 1 accepted so far; the USD 3.00 `carbon` reservation inside the USD 80 approved. (5) The price rows: no re-pin of other kits' manifests on this branch; `pivot/plan-apply` re-pins and merges first |
| 2026-12-09 | Found, and done as FT-1 does (zero spend) | The clone carries the repository's `AGENTS.md` and `CLAUDE.md` at the task's base commit; the worker obeyed their broad-check rule (section 3, "Why the limit is in the prompt"). FT-1's and study 2's programs keep the clone as packaged and put one sentence in every prompt ("This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost."), every call at 2,400 s. The pilot's eight programs now carry the same sentence in all 13 prompts and 2,400 s on all 15 calls. Kit: ledger `hevo-e2b`, the second wiring cell, the first cell read from `hevo-e2` and never rerun, caps 538 and 215 calls and USD 179.50, four units in flight |
| 2026-12-09 | Standing condition of the coordinating session on the Claude seven-day window, for the owner to reverse | The window read about 0.78 (0.78 in experiment 1's latest `opus` rate-limit event), shared with the owner's own sessions until 12-16 09:00 PST. If a Claude call's rate-limit event in experiment 1, or in anything else this track runs, shows a seven-day utilization of 0.90 or above, no further Claude call starts: calls in flight settle, the other vendors' cells continue, and it is reported at that milestone. Applied to experiment 1 without changing the running launcher: a watcher outside it reads the `opus` and `haiku` call streams each minute and, at 0.90, appends the launcher's own `stop_author` rows for `opus` and `haiku` to its run ledger, which the launcher reads before every start of an author's job. Experiment 2's launch checks the same before each start |
| 2026-12-09 | Owner's direction on data-efficient allocation ("you should consider using a data effieicnt strategy such as thomson sampling"), done at zero spend | `experiments/harness_evolution/allocation.py` on the stage 0 simulator, 40 halves × 20 repetitions, both worlds, 33 and 15 search tasks, K = 6 children and K = 3 and 4 independent policies. Equal paired allocation, successive halving, top-two Thompson sampling (paired) and successive elimination: to name the search tasks' best within 2 points 90% of the time, equal 384 to 1,536 trials; elimination the same in 12 of 12 configurations; Thompson the same in 10, half in 1, twice in 1; halving the same in 7, twice in 5. On held-out tasks no rule at any budget passes the task sample's ceiling (more than 2 points worse 16 to 52% of the time at 6,144 trials). Confirmation: a fixed-size paired comparison (84 to 91 task-trials for 10 points) has about three times the power per trial of a betting confidence sequence on these effects. Frozen in the design (section 4.5): equal paired allocation for stage 1 at 192 units a generation; confirmation of a search's final program by its held-out scoring, fixed in size beforehand, on fresh tasks. Stage 1b (about 3,300 units, USD 1,250) and the benchmark pilot (15 tasks × 3 trials an arm) keep their counts. Thompson sampling not adopted on this evidence; a screen of tens of candidates was not tested |
| 2026-12-09 | Owner's correction ("that sounds like insufficient statistics not a null result") carried through | The design, the plan, the pilot's read-out and the stage 0 power table call an interval that includes the effects that matter inconclusive, with the estimate and interval; null is kept for an interval that excludes them (commit `acbca1609`; `stage0_power.txt` regenerated, the label its only change) |
| 2026-12-09 | Gemini reserve of the coordinating session (the rule given to the harness study's P1, whose Carbon lane shares the quota), for the owner to reverse | No G1 credits in experiment 1 or 2: if an `agy usage` reading shows the Gemini weekly quota at 10% left or less, no further `carbon` call starts, calls in flight settle, and it is reported. Applied to experiment 1 without changing the running launcher: the watcher outside it reads `agy usage` (under an environment of HOME, USER, LANG, TERM and PATH only) at most every 9 minutes while a `carbon` call is in flight, records each reading in the run ledger as an `agy_usage` row marked as the watcher's, and appends the launcher's own `stop_author` row for `carbon` when either Gemini figure is below the plan's floor of 15% (which the launcher itself checks only every fifth `carbon` start) or the reading does not parse; the floor is stricter than the reserve and so applies it. First reading by the watcher: weekly 26%, five-hour 67%. Experiment 2 calls no Gemini model |
| 2026-12-09 to 12-10 | Experiment 1, the rest: ended and read (runtime `9ef4e5f41596`; 19:43 to 00:09 PST) | The launcher refused `carbon/28` at the ceiling (USD 77.48 committed, USD 3.00 more would pass USD 80; exit 5) and started nothing after it: 138 of 150 calls ran, 12 not run (`opus` and `astra` 29 and 30, `haiku` 29 and 30, `luna` 28 to 30, `carbon` 28 to 30). No stop, cut, pause, error or isolation incident; no Fable model id in any record; served models as declared (`carbon` as `gemini-4-carbon-high`). Read-out (frozen, `smoke readout`; copies in `.tmp/pitch-2026-12-09/harness-evolution/results/e1/`): compiled `opus` 28/28, `astra` 28/28, `carbon` 18/27 (9 `timeout` at 900 s, the rest compile), `haiku` 27/28, `luna` 21/27 (refusals all `frontend_parse_error`, 1 and 6). Novel (compiled, outside the seeds and their 116 one-edit mutants) and distinct within and across authors: `opus` 27 (1 in the neighbourhood), `astra` 28, `carbon` 18, `haiku` 16 (11 in the neighbourhood; 15 unique across authors), `luna` 16 (5 in the neighbourhood; 15 distinct, 14 unique); 103 distinct novel programs in all. Priced USD 77.19 of the USD 80 (`opus` 8.97, `astra` 12.09, `carbon` 55.67 of which 27.00 is the nine timeouts at their reservation, `haiku` 0.33, `luna` 0.12); per distinct novel proposal `opus` 0.33, `astra` 0.43, `carbon` 3.09, `haiku` 0.021, `luna` 0.008. Stage 1 proposer by the frozen rule: `opus`. Metering complete on every call that ended normally; the nine `carbon` timeouts unmetered for a known reason and counted at USD 3.00. Meters: Claude seven-day utilization 0.77 to 0.85 in the calls' rate-limit events (never 0.90; no Claude stop); Gemini weekly 32% to 20% and five-hour 83% at the last reading, after the last `carbon` call (the floor never reached; no `carbon` stop); `astra` ran the compiler unasked in 17 calls, no other author did |
| 2026-12-10 | APPROVE hevo-e2b scope=wiring runtime=205fb2bd444c caps=haiku:2,luna:1 ceiling=USD2 | The coordinating session's rulings of 2026-12-09 (a second wiring cell, `review_luna` trial 0 on `0877dcf095-withheld`, priced cap USD 2, under the ledger `hevo-e2b`) and its word of 2026-12-10 that FT-1 stage A has finished (rows on `main` at `0722620df`). Runtime `/home/ollie/hevo-rt2` at `205fb2bd444c`, a fresh detached worktree; the oracle record holds on it (checked, no spend). Not started yet: the Claude seven-day window reads 0.90, the reserve, until 2026-12-16 09:00 PST, and the wiring cell calls `claude-haiku-5-5`; it starts after that reset, or earlier on the coordinating session's word. The pilot proper needs its own row after the gate |
| 2026-12-10 | Experiment 2 waits for the Claude window's reset rather than running its Luna cells first (track lead's choice, for the coordinating session to reverse) | Three reasons. (1) The wiring cell the rulings name, `review_luna`, runs Haiku and Luna in one unit, so it cannot start under the Claude hold, and the strict gate admits no other cell before it passes; running Luna first would need another wiring cell, which no ruling gives. (2) One of the seven frozen contrasts, `single_luna` − `single` (the worker tier), would compare cells run six or more days apart, confounding the tier with the date (provider model or service changes, machine load); the other six stay within one CLI group and would not be biased. (3) Only 72 of the 287 cells (`single_luna`, `check_repair_luna`) call Luna alone, so little is gained by starting early. If the coordinating session prefers to start now: rule a Luna-only wiring cell (`check_repair_luna` trial 0 on `0877dcf095-withheld`), add an explicit Claude hold to the launcher (today's hold reads only this stage's own records, which start empty), run the 72 Luna cells, then `review_luna`'s two-CLI wiring cell and the Haiku cells after the reset, and the read-out says that the tier contrast spans the gap |
| 2026-12-10 | Stage 0 with the reviewers P1 measured (zero spend; the coordinating session's request) | `stage0_measured.py` (gated evolution, 160 evaluations, 20 seeds, selector at the measured pair accuracy, Beta-propagated; results `.tmp/.../results/stage0_measured.txt`). Frozen figures, on the board's 66 tasks: the evolved policy (open pool) predicts 71.9 (67.0 to 75.3) with Astra S2 at 0.767, +0.6 against 71.2 (−4.2 to +4.1: inconclusive), and 66.1 to 66.4 with Opus S2 or S2-pair (below the leader); the leader plus selection predicts 75.1 (73.8 to 77.9) with Astra S2, +3.9 (+2.6 to +6.7), P(≥ 75.7) 0.30: inconclusive against 75.7. Pair accuracy 75.7 needs: 0.870 (0.843 to 0.903) for the evolved policy, 0.787 (0.770 to 0.811) for the leader plus selection, on the board; on new tasks the intervals reach from 0.66 and 0.50 to above 0.95. The exploratory ensembles (optimistic: fitted on the same pairs) do not pass Astra S2 alone except the partial Carbon one (0.9 on 10 pairs: 76.8 and 78.5, intervals including 75.7). The agreement cascade equals Astra S2 by construction (0.767 [0.683, 0.850]: right 0.889 on the 27 agreed pairs, 0.667 on the 33 others) and costs about USD 1.23 a selection against 0.56 for Astra S2 alone (P1's frozen USD per call). Measured detectors (catch and false alarm of the same reviewer's S2) lower every point estimate by 0.1 to 1.1 |
| 2026-12-10 | Experiment 2 moved into the seed-selection plan (the coordinating session, after the owner made seed selection the main line) | The variance pilot is not launched at the Claude window's reset and does not run under this plan: it folds into `docs/plans/2026-12-10-seed-selection-plan.md` on `pivot/seed-select`, whose implementer may take `experiments/harness_evolution/pilot.py` as its runner. The `APPROVE hevo-e2b scope=wiring` row above is left unused and opens nothing under this plan; the first wiring cell's USD 0.50 stays on record here. Runtime `/home/ollie/hevo-rt2` stays as cut, for the seed plan to use or remove |
| 2026-12-10 | Allocation for a screen of 20 to 50 candidates (zero spend; the coordinating session's request) | `allocation.py --screen` (K = 20 and 50, children and independent policies, both worlds, 40 halves × 10 repetitions, 200 to 12,800 trials). To name the search tasks' best within 2 points 90% of the time: successive halving fastest in 8 of 8 configurations (3,200 to 12,800 trials, about half of equal allocation, which never gets there at K = 50); top-two Thompson half of equal in 5 of 8, as many in 3, never fewer than halving; elimination slowest. Halving's winner least optimistic (+3 to +7 points against held-out tasks). Held-out: more than 2 points worse 51 to 90% of the time at every budget (candidates a median 0.0 to 1.4 points apart). Design section 4.5: a screen of tens shortlists by successive halving; a shortlist of three to six is compared by equal paired allocation and confirmed on fresh tasks |
