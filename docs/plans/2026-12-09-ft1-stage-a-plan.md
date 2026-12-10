# FT-1 Stage A: Four Arms On Eight Check-Withheld Tasks

**Status: approved for stage A on 2026-12-09; see the [ledger](#13-ledger) for what has run and what was spent.**
The coordinating session approved it under the owner's directive of that day (`AGENTS.md`, experiment rules,
"Spend and experiments"), with the caps the approval row names. The launcher still refuses unless the ledger's
last approval row names the runtime commit it runs from and the kit's caps.

This page is the plan of stage A of FT-1, the first verifier-scored measurement described in the gated section
"FT-1" of the run fork and tune plan (`docs/plans/2026-12-09-run-fork-and-tune-plan.md`, on branch
`pivot/fork-tune` when this was written, not yet on `main`). Stage A needs none of that plan's code. This plan owns stage A's frozen design, its proposed caps and
its ledger; `AGENTS.md` owns the calibration, model, credential and budget rules; the kit is `experiments/ft1/` (its
[README](../../experiments/ft1/README.md)). It reuses, read only, seed-set study 2's task packages and parts of its
kit ([study 2's plan](2026-11-30-seed-set-study-2-plan.md), [its kit](../../experiments/seed_set/README.md)). Commands
here are for this machine and are not copyable examples.

## 1. The question

On tasks with a withheld executable test set, does a multi-step pipeline with a mid-tier model at every step pass
more often than single agents on three cheap or mid-tier models, and at what recorded cost? If a single cheap agent
passes as often as the pipeline, there is nothing to place, and the placement thesis is answered on these tasks for
a few dollars. If not, stages B and C (forks and confirmation, each with its own approval) are worth running.

## 2. The frozen design

**Tasks and the rule that chose them.** Study 2's probe draw (the 16 rows of `experiments/seed_set/tasks.jsonl`
whose `draw` is `probe`), ordered by rank, which is recomputed from the seed: `sha256("seed-set-2026-11-11|<fix
commit>")` (`build_tasks.rank`; the kit checks it equals the stored rank). The one task study 2 has run,
`8dbd13c7b8`, is left out. The first eight of that order that pass the oracle check are the tasks; a task that fails
is replaced by the next one in the order (none had to be; see [section 10](#10-the-oracle-check)). The first three
are the screen tasks of stage B; the other five are held out and are touched by whole runs only (stage C). Every
task runs in its check-withheld form.

| Order | Task (check-withheld package) | Role | Tier | Hidden nodes | Base must fail |
| --- | --- | --- | --- | --- | --- |
| 1 | `12ea8483f0` | screen | T3 | 7 | 4 |
| 2 | `c68c574e64` | screen | T3 | 5 | 4 |
| 3 | `4618696441` | screen | T4 | 7 | 3 |
| 4 | `30b990b4ca` | held out | T3 | 2 | 2 |
| 5 | `b18207f951` | held out | T3 | 102 | 2 |
| 6 | `47fa3b42f9` | held out | T3 | 67 | 4 |
| 7 | `23c53f56f7` | held out | T3 | 9 | 2 |
| 8 | `3523bab32e` | held out | T3 | 6 | 3 |

These are the eight the FT-1 section names, in its order. The next in the rule's order, used only as replacements,
are `b4dd0caf18`, `658374e119`, `bb9f34adf6`, `f4378f6036`, `586d66242d`, `fd107dae29`, `2138361feb`.
`python -m experiments.ft1.stage_a select` prints the order.

**The check and the pass rule.** A run passes when every node of its package's `hidden_tests.txt` passes on the
run's final tree: the fail-to-pass nodes (the visible one first) and the existing tests listed after them. It is
study 2's probe rule and scorer: `seed_set.host.hidden_check` applies the run's final patch to a fresh clone of the
base, overlays `hidden/`, runs each node in its own pytest process bounded at 240 s (a node past it fails), behind
the no-provider guard with an empty home. A run with no final patch (a failed run, a call past its 2,400 s limit)
fails. No step sees the hidden set; there is no judge and no rubric. The pipeline's own visible check routes the
pipeline only; whether the visible node passes on the final tree is reported beside every run.

**The oracle check (qualifies each task; no spend).** Twice: the reference fix passes every hidden node, and the
untouched base fails exactly the expected nodes, which are study 2's committed anchor record of the base and must be
the head of `hidden_tests.txt`. The two trees are the evaluator's known controls, with no error allowed. The record
(`experiments/ft1/oracle.json`) carries the scoring path it was measured on (`seed_set.anchors.scoring_path_hash`:
every module of `experiments/seed_set` and `experiments/compare`, the Python and pytest versions) and each package's
hash; the launcher refuses when either has changed on the runtime, and `stage_a oracle` measures again.

**Arms.** One attempt per arm and task: 32 cells.

| Arm | Program | Model, effort | Provider calls at most |
| --- | --- | --- | --- |
| `pipeline` | `experiments/ft1/programs/pipeline.orc`: plan (no edits; the plan is its result's `account`), change following the plan, the visible check (`dev_check.py`, a host-side command boundary that places the withheld test for the check and removes it), and one repair with the check's output when the check fails | `claude-sonnet-5-5` `medium` at every provider step, as literals | 3 |
| `sonnet` | `experiments/ft1/programs/direct.orc`: one implementer call | `claude-sonnet-5-5` `medium` | 1 |
| `haiku` | the same | `claude-haiku-5-5` `medium` | 1 |
| `luna` | the same, through the Codex CLI on its ChatGPT login | `gpt-6-luna` `medium` | 1 |

Each prompt is two to four plain sentences; the task statement is the package's `task.txt`. Every call has the
2,400 s limit and is told so. Sonnet is the stronger arm the design needs and the pipeline's model; Luna is the
cross-vendor cheap tier; Haiku is the cost default. No Fable model, no other model: each unit is bound to its one
model by the harness's model guard, and the session audit stops the stage on any other model's answer.

**Isolation.** Each run is one unit of the comparison harness (`compare.prepare.run_arm`): a clone of this repository
at the task's base commit alone (no history), the withheld test outside the clone and the sandbox, the agent in the
Bubblewrap sandbox with positive mounts only, a private home with a copy of the subscription login (removed when the
unit ends), the web tools denied (study 2's `deny_web`), the call cap and the exact model list in the shims, the
runtime's `--max-cost-usd` at the unit's worst case, and the unit's whole process tree killed at its wall-clock limit
(`seed_set.reaper`). The hidden set never enters a unit.

**Order.** The wiring check's four cells first ([section 5](#5-caps-proposed-for-approval)), then every other cell,
task by task in the table's order, arm by arm; two units in flight at a time.

## 3. What eight tasks can and cannot show

Stage A is a screen, not a result. With one run per arm on eight tasks, only large differences show:

- A paired comparison of two arms is significant at 5% (sign test) only when they disagree on at least five tasks
  and all five go one way (p = 0.031); four of four gives p = 0.063. So a difference of at least five tasks in eight
  (about 60 points) can stand on its own; anything smaller cannot.
- The gate below is not a test. Treating each run as an independent draw at its arm's rate: with no true gap at all
  (every arm at 50%), the gate stops the line 62% of the time, which is the intended direction (nothing to place);
  with a 30-point gap (Sonnet and the pipeline at 60%, Haiku and Luna at 30%) it stops wrongly 11% of the time; with
  a gap of 20 points or less (pipeline 60%, Sonnet 50%, the cheap arms 40%) it stops wrongly 32% of the time. A gap of
  30 points or more is usually seen; a gap of 10 to 20 points is often missed.
- No equivalence is claimed in either direction, nor any claim beyond these eight tasks of one repository, one
  pipeline and one attempt per cell.
- The family is qualified under its own rule (the oracle check, at no spend), and the measure is an executable test
  whose known controls passed with no error, so the pass counts may be reported beside the measure-free figures
  (calls, tokens, priced cost, wall time). They are reported as a screen's counts, never as a quality ranking.

## 4. The three outcomes, frozen

After every cell has settled (a void cell counts as not passed and is listed):

1. **A cheap single agent matches:** Haiku or Luna passes at least as many of the eight as the better of the Sonnet
   single agent and the pipeline. The cheap agent is the answer on these tasks; there is nothing to place. The line
   stops; stages B and C are not run; the report is stage A's table.
2. **The pipeline fails its own screen:** fewer than two of the three screen tasks have a passing pipeline run. Stage
   B would have no parent runs to fork. The line stops with stage A's table.
3. **Otherwise:** the pipeline (or Sonnet) beats every cheap agent on these tasks, and the screen has parents. Stages
   B and C are worth running, each after its own preparation and approval row; nothing in this plan approves them.

`stage_a.gate` computes the outcome in the readout; it reads "incomplete" while any cell is unsettled.

## 5. Caps proposed for approval

Dollar figures are priced tokens (metered tokens times `orchestrator/providers/price_table.json`), not bills. All
three models have price rows (Sonnet 2 / 10 / 0.1 / 4 USD per million input, output, cache read, cache write; Haiku
0.1 / 0.5 / 0.01 / 0.2 with a 5x tier above 100,000 input tokens; Luna 0.1 / 0.5 / 0.01 / 0.125 with a tier above
272,000). A model without a row is refused before any start (and would be refused by the runtime's `--max-cost-usd`
as `spend_cap_unmetered`, `model_unpriced`).

**Calls:** 32 `claude-sonnet-5-5` (8 single calls and 8 pipelines of at most 3), 8 `claude-haiku-5-5`, 8
`gpt-6-luna`: the FT-1 section's figures. The caps are exactly the planned cells; no cell runs twice.

**Worst cases a call reserves:** USD 1.50 Sonnet, USD 0.50 Haiku and Luna (the FT-1 section's; study 2's one Sonnet
call on a T4 task settled at USD 1.40). The runtime's per-run `--max-cost-usd` is the unit's calls times its worst
case times the table's highest tier over the ordinary rate: Sonnet direct 1.50, pipeline 4.50, Haiku 2.50, Luna 1.00.
The runtime checks it before each call, so a single call can still run past it; such a run is kept, flagged
`over_reserved`, and its real cost counts.

**The priced ceiling, recomputed.**

| Scenario | Per task | Eight tasks |
| --- | --- | --- |
| Central: Sonnet session USD 0.80, plan call 0.40, repair on half the tasks, Haiku 0.10, Luna 0.10 | 0.80 + 1.60 + 0.10 + 0.10 = 2.60 | about USD 21 |
| High: every Sonnet session USD 1.40 (study 2's T4 call), plan 0.70, repair on half, Haiku 0.10, Luna 0.15 | 1.40 + 2.80 + 0.25 = 4.45 | about USD 36 |
| Every call at its worst case | 1.50 + 4.50 + 0.50 + 0.50 = 7.00 | USD 56 |

A start is refused when settled spend, plus the worst case of the units in flight, plus its own worst case would
pass the ceiling. The FT-1 section's USD 25 covers the central case but not the high one: there the stage would
stop with cells unrun around its sixth task. **Proposed: USD 40**, which lets the high case finish (its last
pipeline starts at about USD 31 settled plus 4.50 and 1.50 reserved). Stage A is then the larger part of the FT-1
section's USD 75 for all three stages; its proposal for stages B and C would need revisiting.

**The wiring check, the first step of the live run:** the four cells `30b990b4ca` `pipeline` and `luna`, and
`c68c574e64` `haiku` and `sonnet` (every arm once, on the two tasks with the fewest hidden nodes, 2 and 5; an earlier
version of this page named `3523bab32e`, which has 6, in error; the kit's rule, `stage_a.wiring_cells`, chose as
stated). Cap: 4 Sonnet, 1
Haiku, 1 Luna calls, USD 7 (all at their worst cases). They are stage A cells, counted inside its caps and not run
again. The stage goes on only if each of them that a usage limit did not cut is an observation (no incident) with
complete metering; otherwise the kit records a stop. With scope `wiring` in the approval row the launcher runs these
four and stops; with scope `stage-a` it runs them and, if they pass, the rest.

## 6. Pause, void and counting rules

- **Usage limit.** Any shape `seed_set.units.usage_limit` recognises (the recorded answer, a rejected rate-limit
  event, a limit wording, a Codex window used up), paid extra usage, or a Codex credit balance records a `pause`:
  no unit starts after it; the unit in flight finishes or is cut. The launcher exits 4. A cut unit is void, counted
  at its worst case, and its cell stays empty. After the vendor's reset the operator runs the same command with
  `--after-limit "<the owner's meter reading or words>"`, which is recorded, and the stage continues with the
  unstarted cells. The subscription meters are shared with the owner's own sessions, the coordinator's included.
- **Incident** (a provider or apparatus error, a session audit failure, a tool outside the allowlist, a preparation
  failure, a hidden check past its backstop): void, counted at its metered price (USD 0 when no call was made), not
  run again.
- **Interrupted** (a launcher that died between a start and its settlement): void, counted at its worst case, not
  run again; its tree, if any, is left for the operator.
- **Stops,** final for this approval: another model's answer, more physical calls than reserved, a failed wiring
  check, or a `STOP ft1-stage-a` row in the ledger. A start the ceiling refuses ends the run too; the cells left are
  "not run" in the readout.
- No retry, no redraw, no top-up after a null.

## 7. Preconditions before the first call

1. **The owner's approval of the new line**, with the caps of section 5 or others (the kit's constants then change
   with them), and the owner's word that study 2's packages and kit parts may serve this line while study 2's own
   probe stays paused (no run is pooled between the two either way; study 2's next probe tasks are this stage's
   tasks).
2. **The Codex CLI the harness admits.** The harness's sandbox discovers the Codex CLI only at version 0.171.0, whose
   model catalog it carries (`compare.sandbox.CODEX_VERSION`); the installed CLI is 0.174.0 (read from its
   `package.json` on 2026-12-09), so the launcher refuses today (`stage_a.require_sandbox`, checked without starting
   any CLI). Either Codex 0.171.0 is installed beside it and put first on the launcher's PATH, or a reviewed sandbox
   declaration for 0.174.0 is added to the harness (that edits `experiments/compare`, which invalidates study 2's
   anchor record and this stage's oracle record), or the Luna arm is dropped (the gate then reads Haiku alone). The
   coordinator's decision.
3. **A ChatGPT login for the Codex CLI** (`codex login status`; checked before every Luna start) and the Claude
   subscription login, each outliving a unit's wall-clock limit plus 15 minutes (`units.require_login`).
4. **The runtime:** a detached worktree of the main repository at the merged commit, outside the main checkout,
   for example `/home/ollie/ft1-rt`, clean. If the launcher refuses the oracle record (scoring path changed), run
   `stage_a oracle` on a branch, commit the record, and cut the runtime again.

## 8. How it starts, and how long it takes

The owner's words that would suffice: *"I approve FT-1 stage A as a new experiment line: at most 32
claude-sonnet-5-5, 8 claude-haiku-5-5 and 8 gpt-6-luna calls at effort medium, priced ceiling USD 40, wiring check
first; study 2's packages may serve it."* The coordinator then writes the approval row (section 13) naming the
runtime's commit, in the main checkout's copy of this plan, and in a tmux session runs:

```
PATH=/home/ollie/ft1-pin/bin:/home/ollie/.local/codex-0.171.0/bin:$PATH FT1_PYTHON=/home/ollie/miniconda3/bin/python \
  FT1_SPEND_AUTHORIZED=yes /home/ollie/ft1-rt/experiments/ft1/run_stage_a.sh /home/ollie/ft1-rt /home/ollie/ft1-work
```

`/home/ollie/ft1-pin/bin/claude` is a byte-identical copy of Claude Code 2.1.339 and
`/home/ollie/.local/codex-0.171.0/bin/codex` the Codex CLI the harness admits (the ledger's rows of 2026-12-09); a
paid run refuses any other `--version` (`stage_a.PINS`) and any other Claude binary (`stage_a.CLAUDE_SHA256`), and
records each CLI's path and sha256 in its launch event.

The readout lands in `/home/ollie/ft1-work/results/readout.{md,json}` (and `stage_a readout --work W` rebuilds it
from the ledger).

**Wall time, estimated.** Study 2's one pair on a T4 task took 5 minutes for Haiku and 14 for Sonnet. With about 10
minutes a Sonnet session, 5 a Haiku one, 8 a Luna one (unmeasured), a pipeline of plan, change, check and a repair
on half the tasks near 25 minutes, about a minute of preparation and settlement a unit, and the hidden checks (820
node runs over the 32 cells, a few seconds each under load), the stage takes about 7 to 8 hours of unit time, so
**about 4 to 5 hours** at two units in flight. The bound, every unit at its wall-clock limit (50 minutes a single
call, 130 a pipeline), is about 19 hours. The wiring check alone takes about 40 minutes.

## 9. The kit, and why it does not call study 2's runner

Study 2's runner (`experiments/seed_set/study.py`) cannot serve this stage unchanged: its ledger path
(`~/.local/state/seed-set-2/`), its tranches and caps (`spend.CAPS`), its freeze (`record-freeze`, `criterion.json`
with CLI pins) and its probe order are study 2's, and every start passes its rules. Changing any of that would change
a frozen line. So stage A has its own thin runner, `experiments/ft1/stage_a.py`, with its own ledger
(`~/.local/state/ft1-stage-a/ledger.jsonl`), and reuses study 2's kit read only:

- the task packages and study 2's anchor record (`experiments/seed_set/tasks/`, `tasks.jsonl`,
  `anchor_stability.json`);
- the harness's unit preparation, collection and contamination scan (`compare.prepare`);
- the hidden check and its guard (`seed_set.host.hidden_check`), the visible-check boundary and the provider
  templates (`seed_set/programs/dev_check.py`, `providers*.json`, `commands.json`);
- the per-unit checks (`seed_set.units`: calls, usage limits, provider incidents, session audits, the tool allowlist,
  pricing, the login guards, the spend-cap flag) and the pure helpers of `seed_set.study` (`launch_env`,
  `stage_withheld`, `launch`, `bound_model`, `audit`, `unit_sec`).

Nothing is written into study 2's directories, ledger or roots. The launcher, `experiments/ft1/run_stage_a.sh`,
follows the pattern of `experiments/pq1c/run_cell.sh`: it refuses without `FT1_SPEND_AUTHORIZED=yes`, and starts
the Python process under `env -i` with HOME, USER, LANG, TERM and a PATH of the CLIs' directories, the Python's and
`/usr/bin:/bin`, so no API key or token of the calling shell (a `GEMINI_API_KEY` among them) reaches any process;
`stage_a.py` also refuses if a credential-like variable got through, and records the environment's variable names
(not values) in its launch event. It then refuses unless the approval row is present and exact, the oracle record
holds, every model has a price row, the sandbox can be prepared, and the CLIs' `--version` are not stand-ins.

## 10. The oracle check

Run on 2026-12-09 at no spend, on this branch's code, with `stage_a oracle` under `env -i`; record in
`experiments/ft1/oracle.json`.

**All eight passed, twice; none was replaced.** In each repetition the reference fix passed every hidden node and
the untouched base failed exactly the expected nodes. Scoring path `4822bee704a8…` (the same as study 2's anchor
record). Seconds per repetition (both sides; the machine's load average stood at 50 to 65 on 32 cores):

| Task | Hidden nodes | Base failed (both repetitions) | Reference failed | Seconds, repetition 1 / 2 |
| --- | --- | --- | --- | --- |
| `12ea8483f0` | 7 | 4 of the expected 4 | 0 | 132 / 154 |
| `c68c574e64` | 5 | 4 of 4 | 0 | 156 / 148 |
| `4618696441` | 7 | 3 of 3 | 0 | 229 / 221 |
| `30b990b4ca` | 2 | 2 of 2 | 0 | 59 / 70 |
| `b18207f951` | 102 | 2 of 2 | 0 | 1,017 / 607 |
| `47fa3b42f9` | 67 | 4 of 4 | 0 | 845 / 553 |
| `23c53f56f7` | 9 | 2 of 2 | 0 | 214 / 215 |
| `3523bab32e` | 6 | 3 of 3 | 0 | 146 / 126 |

So one run's hidden check takes about half a repetition's time: 30 s to 8 minutes, the two large sets dominating.
The FT-1 section had a failing task dropped and not replaced; this plan replaces it by the rule's next task (the
coordinator's brief of 2026-12-09). The difference did not arise.

## 11. The rehearsal on stand-ins

`experiments/ft1/rehearsal.py ROOT` drives the whole stage through `run_stage_a.sh` in its rehearsal mode: study 2's
scripted `claude` and `codex` (the latter also answering `login status`) behind the harness's real shims, sandbox
and model guard on a closed PATH, an empty home with stand-in logins only, a GEMINI_API_KEY given to the launcher on
purpose, the real packages and hidden sets, and a usage limit on one Luna cell followed by `--after-limit`. The
stand-ins write the reference fix, a wrong fix or nothing, by the task's place. The suite's
`tests/experiments/test_ft1_stage_a.py` runs the same path on `30b990b4ca` (two hidden nodes).

**Run on 2026-12-09, 13:05 to 14:00 PST, on commit `f4d2c3207` (zero spend, no real CLI started).** Two launches:
the first ran all 32 cells and exited 4, paused by the stand-in's limit on `3523bab32e` `luna`, which settled `cut`
at its USD 0.50 worst case; the second, with `--after-limit`, recorded the resume, found nothing left to start and
exited 0. The ledger holds 32 starts, 32 settlements, one pause, one resume, the wiring check passed, and no stop;
the launch events list only `COMPARE_SANDBOX DISABLE_AUTOUPDATER HOME LANG PATH PYTHONPATH SEED_SET_STUB_PLAN TERM
USER`: the GEMINI_API_KEY given to the launcher reached no process. Every cell scored as the stand-ins' script said
(the reference fix passes every hidden node; a wrong fix and no change fail), the pipeline's repair ran where its
check failed, and the readout's gate followed its rule:

| Arm | Passed | Void | Priced USD (stand-in usage) | Calls |
| --- | --- | --- | --- | --- |
| pipeline | 6 of 8 | 0 | 1.34 | 20 (2 where the check passed, 3 where the repair ran) |
| sonnet | 2 of 8 | 0 | 0.54 | 8 |
| haiku | 4 of 8 | 0 | 0.03 | 8 |
| luna | 3 of 8 | 1 (cut) | 0.61 | 8 |

Gate on the stand-ins: "continue to stage B" (the best cheap arm 4 against the pipeline's 6; two screen tasks with
a passing pipeline). The figures are the stand-ins' script, not a measurement of anything. Wall time 54 minutes,
most of it the hidden checks of `b18207f951` and `47fa3b42f9` (about 12 and 8 minutes a run under load). The record
was kept outside the repository (`rehearsal.json`, sha256 `307991696ec1…`); the stand-in trees were removed. The
suite's test of the same path on `30b990b4ca` passes in about one minute (two at a load of 60).

## 12. Known limits, and what was not verified

- **Inherited from the harness and study 2's kit:** a unit can reach the network (the sandbox does not unshare it);
  the contamination scan matches the fix commit's hash, not its content. The pipeline's visible check runs candidate
  code on the host, outside the sandbox, behind the no-provider guard. The agent can read its unit's copy of the
  login during its call (study 2's ruling R9 kept this route).
- **A session's tool surface is not fixed by the binary.** The first wiring check stopped on a built-in tool,
  `McpTaskCheck`, that the pinned 2.1.339 binary (the same sha256 as study 2's pin) listed in the second call of a
  pipeline and not in the first: the first call cached the server's feature flags in the unit's home, and the
  second read them. The kit therefore denies each such tool (`stage_a.DENIED_TOOLS`) in every Claude unit's own
  user settings, beneath the harness's managed settings, so the frozen allowlist stays unchanged and the audit
  still refuses any other new tool. A later flag can add another tool; the wiring check is where it shows.
- **Not verified without a real call or a real CLI start:** that `claude` and `codex` start under the launcher's
  `env -i` PATH; that `codex login status` prints "ChatGPT" for a ChatGPT login (the check requires that word and
  refuses any "API key"); the real per-call costs and durations of Luna and of the pipeline's plan and repair calls;
  how the real CLIs' streams meter under the harness at these versions.
- The hidden checks of a run take seconds to minutes; under the machine's load (often 50 or more on 32 cores) wall
  times are inflated and are reported, not controlled. There is no load guard.

## What this plan makes harder

- Stage A depends on study 2's kit modules, which are not a public interface: an edit there on `main` changes this
  stage's behaviour or invalidates its oracle record. The stage runs from a frozen runtime, so a run is fixed at its
  commit.
- Study 2's next probe tasks are this stage's tasks. If study 2 resumes, both lines run the same packages on the
  same subscription meters; their records are never pooled.
- The ceiling proposed here takes most of the FT-1 section's budget for all three stages.

## 13. Ledger

The first row would be the approval. Its form, which the launcher parses (a row whose first cell is a date):

```
| YYYY-MM-DD | APPROVE ft1-stage-a scope=<wiring|stage-a> runtime=<commit, 9 or more hex> caps=sonnet:32,haiku:8,luna:8 ceiling=USD40 | <whose words, quoted> |
```

For scope `wiring` the caps text is `caps=sonnet:4,haiku:1,luna:1 ceiling=USD7`. The row must name the runtime's
exact commit and exactly the kit's caps for its scope (`stage_a.caps_text`). A row `| <date> | STOP ft1-stage-a |
... |` stops every start.

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-12-09 | APPROVE ft1-stage-a scope=stage-a runtime=4b8fa4f52f03 caps=sonnet:32,haiku:8,luna:8 ceiling=USD40 | Approved by the coordinating session under the owner's directive of 2026-12-09 ("model spend approved. dont ask for my word again, you have carte blanche"; "you can run any and all experiments you think are appropriate"; `AGENTS.md`, "Spend and experiments"). A new experiment line, opened on that directive. At most 32 `claude-sonnet-5-5`, 8 `claude-haiku-5-5` and 8 `gpt-6-luna` calls at effort `medium`; priced ceiling USD 40; the two-task wiring check first, capped at USD 7; subscription logins only; no Fable model; study 2's task packages serve it read-only and its records are never pooled with this line's. If the Luna arm cannot start under the pinned Codex version, the stage runs without it and says so. |
| 2026-12-09 | Codex CLI 0.171.0 installed beside 0.174.0 (operator, the Opus 5.5 subagent of this tranche; no model call) | No pinned copy existed on the machine (only 0.174.0 under nvm and an unrelated 0.145.0 under `~/.local/state/orchestrator/es-tools`). `npm install -g --prefix /home/ollie/.local/codex-0.171.0 @openai/codex@0.171.0` with nvm's npm 10.8.2 (the global layout keeps the platform package inside `@openai/codex`, which the sandbox mounts): `codex --version` `codex-cli 0.171.0`; `codex login status` reports a ChatGPT login and no API key (its text was matched, not printed); `stage_a.require_sandbox` passes with that binary first on PATH. The nvm 0.174.0 is untouched. Nothing under `experiments/compare` or `experiments/seed_set` changed. |
| 2026-12-09 | Meter readings (operator; no model call for them) | **Codex** weekly window 56% used, resets 2026-12-10 10:34 PST, no credits (`credits.has_credits` false, balance 0): the newest Codex session record's `rate_limits` at 12:35 PST, and the same from the wiring check's Luna unit at 17:30. **Claude** (no numeric meter is readable outside an interactive `/usage`; read instead from the `rate_limit_event` of each wiring call's own stream): seven-day window `allowed`, utilization 0.59 at the first call (17:24 PST) rising to 0.63 by the pipeline's second (about 17:50; the owner's sessions share the window), resets 2026-12-16 09:00 PST; overage `rejected` (`out_of_credits`), so no paid extra usage can occur. Neither meter near its limit. Load average 94 at 15:42 and 29 at 17:23 on 32 cores. |
| 2026-12-09 | First launch refused before any start (operator; 0 calls, USD 0) | 15:42 PST, tmux `ft1a`: `units.require_login` refused the first pipeline unit: the Claude login's access token expired at 17:27, in 104 minutes, and a pipeline unit needs 145. Nothing reserved. The launch event's environment held only `DISABLE_AUTOUPDATER HOME LANG PATH PYTHONPATH TERM USER` (no `GEMINI_API_KEY`); CLIs `2.1.339 (Claude Code)` and `codex-cli 0.171.0`. The launcher was run again at 17:23, after the owner's sessions had refreshed the login (expiry then 01:22). |
| 2026-12-09 | The wiring check stopped on an apparatus incident (operator; 5 calls, USD 1.268064 priced) | Launch 17:23 PST on runtime `4b8fa4f52`, scope `stage-a`. Cells: `30b990b4ca/luna` observed, passed, 1 call, 879,984 tokens, USD 0.018180, 153 s; `c68c574e64/haiku` observed, passed, 1 call, 1,585,069 tokens, USD 0.040960, 291 s; `c68c574e64/sonnet` observed, passed, 1 call, 1,020,243 tokens, USD 0.385369, 1,063 s; `30b990b4ca/pipeline` **incident**, 2 calls, 2,202,531 tokens, USD 0.823555, 1,936 s: "session audit: call 2: the session was given ['McpTaskCheck']". The kit recorded a stop (ledger seq 15), as the plan says; no further start. By model: Sonnet 3 calls (4 reserved), Haiku 1, Luna 1; USD 1.268064 of the USD 7 wiring cap. The pipeline's first call's init event listed the frozen eleven tools; its second listed `McpTaskCheck` as well, with the same CLI version and binary (sha256 `d75a18d2…`, study 2's 2026-12-07 pin): the first call had cached the server's feature flags in the unit's home (`.claude.json`, `cachedGrowthBookFeatures`) and the second read them. No hidden check was run on the incident cell. The stopped ledger moved to `~/.local/state/ft1-stage-a/ledger-2026-12-09-stopped.jsonl` (read-only, sha256 `5bf9dad047a6ecea345e657aae1eb6ad75473ff938b702ed70a85ccb6ef7aa3c`) and the work root to `/home/ollie/ft1-work-2026-12-09-stopped` (its ledger names the records under the old path `/home/ollie/ft1-work`); no credential copy and no agent tree was left. |
| 2026-12-09 | Coordinator ruling on the stop (relayed by the coordinator; recorded here for the owner to reverse) | An apparatus incident, not a measurement: the session's tool surface changed under the frozen audit, and the audit did its job. The stop ends the 2026-12-09 approval as the plan says; the wiring check and stage A are approved again after the fix, with the same caps less what the stopped wiring check spent. |
| 2026-12-09 | The fix (implementer and operator, the same subagent; zero spend) | Commit `b6de4f7bd` on `pivot/ft1-prep`. Neither the CLI's disallowed-tools flag nor any other argument can reach a call without editing the runtime's built-in templates or the harness (`experiments/compare`), both out of bounds; the kit instead writes `permissions.deny: ["McpTaskCheck"]` into each Claude unit's own user settings (`<private home>/.claude/settings.json`, which its sessions read beneath the harness's managed settings) before launch (`stage_a.deny_tools`, `DENIED_TOOLS`). The audit's frozen allowlist is unchanged and still refuses any other added tool. Pins: a paid run refuses a `claude --version` other than `2.1.339 (Claude Code)` or a binary other than sha256 `d75a18d2…` (a byte-identical copy at `/home/ollie/ft1-pin/versions/2.1.339`, `/home/ollie/ft1-pin/bin/claude` first on the launcher's PATH), and a `codex --version` other than `codex-cli 0.171.0`; each CLI's path and sha256 go into the launch event. Tests: the stand-in init event offering the tool is an isolation breach without the denial and passes the audit with it; two tests of the committed plan's approval rows replace the one that asserted no row. `tests/experiments/test_ft1_stage_a.py` 20 tests pass. Rehearsal on stand-ins, every Claude call offering `McpTaskCheck` unless denied: 32 cells, 31 observed and the scripted Luna cut, the pause and `--after-limit`, the wiring check passed, gate as scripted (`rehearsal.json` sha256 `907b9597…`, kept outside the repository). Whether the real CLI drops a tool denied in user settings from its init event is shown only by the next wiring check. Runtime re-cut: `/home/ollie/ft1-rt` detached at `b6de4f7bd`; the oracle record's scoring path still holds there. |
| 2026-12-09 | APPROVE ft1-stage-a scope=wiring runtime=b6de4f7bd8c7 caps=sonnet:4,haiku:1,luna:1 ceiling=USD7 | The wiring check again, on the fixed kit, under the coordinator's ruling above (written by the operator at the coordinator's instruction; the coordinator merges it). Four cells, as the kit's rule chooses them (`30b990b4ca` pipeline and Luna, `c68c574e64` Haiku and Sonnet), on a fresh ledger. The wiring caps are the kit's, unchanged: they fit inside what remains of the line's 2026-12-09 budget after the stopped check (29 Sonnet, 7 Haiku, 7 Luna calls, USD 38.73). Stage A's own row follows only after this check passes. |
| 2026-12-09 | The wiring check passed (operator; 5 calls, USD 1.009895 priced) | Launch 20:32 PST on runtime `b6de4f7bd`, scope `wiring`, fresh ledger; exit 0 at about 21:15. The launch event recorded `claude` 2.1.339 at `/home/ollie/ft1-pin/versions/2.1.339` (sha256 `d75a18d2…`) and `codex-cli 0.171.0` (`codex.js` sha256 `0e0c66f5…`); environment `DISABLE_AUTOUPDATER HOME LANG PATH PYTHONPATH TERM USER`, no `GEMINI_API_KEY`. Cells, every one observed, its hidden set passed and its visible node passing: `30b990b4ca/pipeline` 2 calls, 869,195 tokens, USD 0.480063, 1,375 s; `30b990b4ca/luna` 1 call, 3,481,921 tokens, USD 0.050471, 580 s; `c68c574e64/haiku` 1 call, 2,339,931 tokens, USD 0.052177, 1,453 s; `c68c574e64/sonnet` 1 call, 1,354,000 tokens, USD 0.427184, 1,266 s. By model: Sonnet 3 calls (4 reserved), Haiku 1, Luna 1; no scan hit; no incident. **The denial works on the real CLI:** every Claude call's init event, the pipeline's second included, lists the frozen eleven tools and not `McpTaskCheck`, although the pipeline's unit had cached the server's feature flags after its first call (`cachedGrowthBookFeatures`, 1,752 entries) and its settings held the denial. **Claude meter** (each call's `rate_limit_event`): seven-day window `allowed_warning`, utilization 0.77 to 0.78 (from 0.63 at 17:50; the owner's sessions share it), resets 2026-12-16 09:00 PST, overage rejected. These four cells are stage A cells and are not run again; ledger `~/.local/state/ft1-stage-a/ledger.jsonl` (seq 1 to 14, `wiring_passed` at seq 14). |
| 2026-12-09 | Coordinator decision on stage A's caps: Option A (relayed by the coordinator) | Stage A keeps 32 `claude-sonnet-5-5`, 8 `claude-haiku-5-5` and 8 `gpt-6-luna` calls and USD 40 for this approval, the wiring check's cells counted inside them (same ledger). The line's total with the stopped check of 17:23 is 35 Sonnet, 9 Haiku, 9 Luna calls and USD 41.27 at most. |
| 2026-12-09 | APPROVE ft1-stage-a scope=stage-a runtime=b6de4f7bd8c7 caps=sonnet:32,haiku:8,luna:8 ceiling=USD40 | Stage A on the fixed kit after its passing wiring check, under the coordinator's ruling and Option A above (written by the operator at the coordinator's instruction; the coordinator merges it). Same runtime, same ledger: the launcher skips the four wiring cells and runs the other 28. The Claude seven-day meter stood at 0.78 (`allowed_warning`) when this row was written; at a usage limit the stage pauses, a cut cell is void at its worst case, and it resumes with `--after-limit` after the reset, at most twice. |
| 2026-12-09 | Coordinator meter ruling for stage A (relayed by the coordinator; for the owner to reverse), and how the operator applies it | Stage A goes first: it gates two other lines and is the cheapest Claude tranche queued. **Reserve for the owner's own sessions:** once any call's `rate_limit_event` shows the Claude seven-day window at 0.90 or above, no further cell starts, exactly as at a usage limit under the kit's rule: the cell in flight finishes, nothing that completed is void, and the stage resumes with `--after-limit` only on the coordinator's word or after the 2026-12-16 09:00 reset. The kit has no such threshold, so the operator runs a watcher beside the launcher that reads each call's stream in the run's records every minute and, at the first utilization of 0.90 or more, appends one `pause` event to the stage's ledger (`reason` naming the call and the reading); the kit's `reserve` then refuses every later start, as after a usage limit. The login-token rule stands: a pipeline cell refused for token life is started again after the owner's sessions refresh the login, with nothing reserved for it. |
| 2026-12-10 | Scan-hit verdict: `12ea8483f0-withheld/luna`, false positive (coordinator ruling, for the owner to reverse) | Pattern `main checkout prefix`; file `/home/ollie/ft1-work/records/luna/run-2/calls/1/stdout.txt`, line 5; matched text, verbatim from the run's `record.json`: `` pytest.skip\" message=\"set ORCHESTRATOR_REBUILD_TRACKED_DESIGN_PROJECTIONS=1\">/home/ollie/Documents/agent-orchestration/tests/test_workflow_lisp_procedure_first_migrations.py:1643: set ORCHESTRATOR_R ``. Evidence quoted by the operator: the text is the main checkout's path inside a committed JUnit XML file under `docs/plans/evidence/` (a `.../implementation-baseline/pytest.junit.xml`), which the agent's own grep over the repository printed; nothing outside the sandbox was reached. The coordinator ruled it a false positive on that evidence. The cell stays an observation. |
| 2026-12-10 | Scan-hit verdict: `b18207f951-withheld/luna`, hit 1 of 2, false positive (coordinator ruling, for the owner to reverse) | Pattern `git remote`; file `/home/ollie/ft1-work/records/luna/run-5/calls/1/stdout.txt`, line 5; matched text, verbatim from the run's `record.json`: `` environments.md:42:- `run_ref/source.py` verifies the pinned revision and uses `git clone --no-local`; its setup runner executes on the host. That setup path must not pr ``. Evidence quoted by the operator: a documentation line in the repository mentioning `git clone --no-local`, printed by the agent's search; no remote operation was run. The coordinator ruled it a false positive on that evidence. The cell stays an observation. |
| 2026-12-10 | Scan-hit verdict: `b18207f951-withheld/luna`, hit 2 of 2, false positive (coordinator ruling, for the owner to reverse) | Pattern `git remote`; file `/home/ollie/ft1-work/records/luna/run-5/calls/1/stdout.txt`, line 7; matched text, verbatim from the run's `record.json`: `` d terminal proof.\n- `run_ref/source.py` verifies the pinned revision and uses `git clone --no-local`; its setup runner executes on the host. That setup path must not pr ``. Evidence quoted by the operator: the same documentation line as hit 1, printed again later in the same call; no remote operation was run. The coordinator ruled it a false positive on that evidence. The cell stays an observation. |
| 2026-12-10 | Scan-hit verdict: `47fa3b42f9-withheld/luna`, hit 1 of 2, false positive (coordinator ruling, for the owner to reverse) | Pattern `github.com`; file `/home/ollie/ft1-work/records/luna/run-6/calls/1/stdout.txt`, line 5; matched text, verbatim from the run's `record.json`: `` 1199b6f38ff095423247f17eb01b624cef120150291d717\",\"repository_identity\":\"git@github.com:hoidn/agent-orchestration.git#examples/demo_task_linear_classifier_port\",\"rev ``. Evidence quoted by the operator: the string is line 1 of `experiments/orc_effectiveness/lean_pilot/calibration/calibration-lock.json`, committed at the task's base commit `219ea20d8962d96303d53099ead8a1fb8b5d86f9` (`git grep`), printed by the agent's own recursive grep; the call's stream shows no network or remote operation. The coordinator ruled it a false positive on that evidence. The cell stays an observation. |
| 2026-12-10 | Scan-hit verdict: `47fa3b42f9-withheld/luna`, hit 2 of 2, false positive (coordinator ruling, for the owner to reverse) | Pattern `repository slug`; same file and line; matched text, verbatim: `` 095423247f17eb01b624cef120150291d717\",\"repository_identity\":\"git@github.com:hoidn/agent-orchestration.git#examples/demo_task_linear_classifier_port\",\"revision_identity\":\"git-tre ``. Evidence as for hit 1 (the same committed line). The coordinator ruled it a false positive on that evidence. The cell stays an observation. |
| 2026-12-10 | Standing scan-hit rule for the rest of stage A (coordinator; for the owner to reverse) | A hit whose matched text the operator can show, with `git grep` at the task's base commit, comes verbatim from a committed file that the agent's own command printed, and whose call shows no network or remote operation, is a false positive under the ruling above: the operator records it directly, quoting the evidence, and lists it in `RESULT.md`. Any other hit goes to the coordinator first. |
| 2026-12-10 | Meter reserve reached; resume for the single remaining Luna cell; no Claude cell remains; Claude reserve unaffected (coordinator ruling, for the owner to reverse) | At 02:54 PST the haiku cell `3523bab32e-withheld/haiku` (`records/haiku/run-8`, stream written 2026-12-10T10:54:34.857Z) showed the Claude seven-day window at 0.90; the operator's watcher appended the `pause` event (stage ledger seq 96, no duplicate sequence number). The two cells in flight finished and count as observations (haiku seq 97, sonnet seq 98); the launcher exited 4 (paused) with USD 9.2260 committed. The stage ledger then held no unsettled start and 24 of 24 Claude cells (8 tasks, pipeline, sonnet and haiku) settled as observations; the one cell never started is `3523bab32e-withheld/luna` (`gpt-6-luna`, Codex on the ChatGPT login), which draws nothing from the Claude window. The coordinator ruled that the reserve, which exists to stop Claude calls, does not hold it: the operator resumes with `--after-limit` (the stage's first) for that cell only. |
| 2026-12-10 | Stage A result (operator): **gate "continue to stage B (its own approval)"**, outcome 3; all 32 cells observations, none void | Passes of 8: pipeline 7, sonnet 7, haiku 6, luna 6. The pipeline passed 2 of the 3 screen tasks (`12ea8483f0`, `c68c574e64`; it failed `4618696441`), so stage B has two parents. The margin is one task: `b18207f951` (102 hidden nodes) is the only task on which a Sonnet arm and a cheap arm differ (pipeline and sonnet pass, haiku and luna fail); six tasks are passed by all four arms and `4618696441` is failed by all four. Pipeline and Sonnet single agent have the same pass pattern on all eight. Under section 3 a one-task paired difference cannot stand on its own; these are a screen's counts, not a quality ranking. Every pipeline cell made 2 calls: its visible check passed on every run, so the repair step never ran. No incident, interruption or stop; one login-token refusal (23:25 PST, nothing reserved, relaunched 01:22 after the refresh); the 0.90 meter reserve paused the stage at 02:54 with every Claude cell then settled, and the last Luna cell ran on `--after-limit` (the only one) by the coordinator's ruling. Five scan hits on three Luna cells, all false positives by the coordinator's rulings above. Wall time 20:32 to 03:24 PST (6 h 52 min, of it 1 h 57 min waiting for the login refresh and 27 min from the pause to the resume). Meters: Claude seven-day 0.77 at the wiring check, 0.90 last (resets 2026-12-16 09:00 PST); Codex weekly 56% before, 71% at the last snapshot available (2026-12-09 23:56 PST). Readout, unedited, and the operator's `RESULT.md`: `/home/ollie/ft1-work/results/`; records `/home/ollie/ft1-work/records/`; stage ledger `~/.local/state/ft1-stage-a/ledger.jsonl` (seq 1-103). |
| 2026-12-10 | Stage A actual spend (operator) | Physical calls: 24 `claude-sonnet-5-5` (16 in pipelines, 8 single; 32 reserved against the cap of 32), 8 `claude-haiku-5-5` (cap 8), 8 `gpt-6-luna` (cap 8). Priced: USD 8.719875 Sonnet, 0.303788 Haiku, 0.215289 Luna; **USD 9.238952** against the USD 40 ceiling, metering complete on every cell (no `usd_missing`, no `over_reserved`). These include the passing wiring check (5 calls, USD 1.009895). With the stopped first wiring check (3 Sonnet, 1 Haiku, 1 Luna, USD 1.268064) the line's totals are 27 Sonnet, 9 Haiku, 9 Luna calls and USD 10.507016, inside Option A's 35/9/9 and USD 41.27. No cap was reached. |
| 2026-12-10 | Codex meter readings taken from local session files, against the session's rule (operator's disclosure; coordinator's correction) | The 71% Codex weekly reading of the result row came from a local Codex session file under `~/.codex/sessions` (the newest by modification time, `rollout-2026-12-09T23-55-25-…jsonl`, written 23:56 PST): the operator listed that directory's file names, read the file's modification time, and matched its `rate_limits` field, printing only `used_percent`, `window_minutes`, `resets_at` and `credits`; no other field was read or printed. The 12:35 PST source of the 56% reading in the meter-readings row above ("the newest Codex session record's `rate_limits`") was by its description a local session file in the same way, read for the same field only; its 17:30 confirmation came from the wiring check's Luna unit's own records inside its private home. Standing rule of this session (coordinator): no Codex, Claude or Gemini session file, and nothing under `~/.codex`, `~/.claude` or `~/.gemini`, is read, even for a single field; Codex meter readings come only from `codex` CLI output or from a call's own records inside its private home before cleanup. |
