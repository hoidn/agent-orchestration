# Run Fork And Tune: Implementation Plan

**Status: Plan of 2026-12-09, executed.** Tasks T1 to T5 are built as a
prototype and reviewed twice, and G0 ran ([ledger](#ledger)). The
[design](../design/run_fork_and_tune.md) it orders is not accepted. FT-1 is
described here and not run by this plan; its first stage has a
[plan of its own](2026-12-09-ft1-stage-a-plan.md).

It is a plan, not a contract and not copy-safe guidance. Behavior is owned by
`specs/` and, once accepted, by the design's contracts S1 to S5, F1 to F9 and
T1 to T9. Read against `main` at `2af5ad09c`.

**Goal.** In five working days of one implementer: `run --snapshots`,
`orchestrator fork` and `orchestrator tune`, proved on stand-in agents; and a
described real tranche that would give a first verifier-scored placement
result, which this plan does not run.

**Not in this plan.** The export of typed examples per site; search over
structure or prompts; parallel forks; containers; a snapshot store; early
stopping; any provider call.

No task makes a provider call. Every run uses stand-ins on a closed `PATH`.
`bwrap` is the real one. The live checks are [gated](#gated-live-checks).

## What The Owner Can Do After Each Task

| After | What works, on stand-ins |
| --- | --- |
| T1 (day 1) | `orchestrator run … --snapshots DIR`, then `orchestrator fork RUN --at SITE --model M --snapshots DIR --into DIR`: a copy of a finished run continues from one step on another model, in the workspace as it was, and the pipeline's check gives the answer a fresh run gives |
| T2 (day 2) | The same on another vendor's CLI (`--provider`), at another effort, or as a plain re-run of the step (`--rerun`); every case the fork cannot make sound is refused with a code |
| T3 (day 3) | `orchestrator tune RUN --candidates FILE …` prints, per provider step, which candidate settings kept the check passing and what each cost |
| T4 (day 4) | `tune` writes the combined choice as a patch, runs it whole, and prints the result line; `--verify CMD` decides with a command the steps cannot see |
| T5 (day 5) | The contracts are in `specs/`, the guide has a section, and an independent review has passed |

## Rules For Every Task

- **Branches and commits.** Work in an own worktree on a branch, from its
  root. No `git stash`: set work aside with a WIP commit. Commit with
  pathspecs (`git commit -- <paths>`), with no assistant attribution and no
  `Co-Authored-By` line.
- **No real provider CLI.** Tests never reach one. A test that launches a
  provider installs the kit's stand-in and gives its subprocesses
  `closed_path(...)` from `tests/agent_session_shims.py`. No task sets
  `ORC_TEST_ALLOW_REAL_PROVIDERS`. No task runs an experiment kit's launcher.
- **How to run tests.** `/home/ollie/miniconda3/bin/python -m pytest -n 6
  --basetemp <dir>/t <selector>`, with `PYTHONPATH` set to the worktree root
  and `<dir>` a short private directory made with `mkdir -m 700`. After the
  narrow selector, run `-n 16 --dist=worksteal --sample 10` in the same
  form. For tests added or renamed, run `--collect-only` on their modules.
- **Test first.** Every task writes its failing test first and shows it
  failing for the stated reason.
- **`bwrap`.** A test that needs the namespace skips, with the reason, where
  `bwrap` is missing or cannot bind (the check of
  `tests/experiments/compare_harness_support.py`). On this machine none
  skips.
- **What tests assert.** Outcomes, diagnostic codes, journal records, file
  digests and the fields of `fork.json` and `tune.jsonl`. No test asserts
  prompt text or the wording of a printed line.
- **Complexity.** A function's cyclomatic complexity is at most 12.
  `runtime.prepare_effect` gains one call and no branch.
- **The runtime's side stays small.** The runtime gains the snapshot hook
  and nothing else. `fork` uses `rebase.plan_resume`, `resume`, `invalidate`
  and the usage readers as they are. `tune` calls public commands and
  readers only (design decision 1).
- **Disk.** Check `df` before a test run that copies workspaces; the fixture
  workspace is a few kilobytes, and no test copies a clone of this
  repository.
- **Merging.** Spec text, the capability matrix row and the code land in the
  same change (T5). A workflow launched from the main checkout must not be
  running when `main` is fast-forwarded.

## Files

| File | Task | What |
| --- | --- | --- |
| `tests/fork_tune_kit.py` | T1 | The fixture: a pipeline of three provider sites and a check, its manifests (two vendor roles), and one stand-in script installed as `claude` and `codex` that answers by a role marker and by `--model`, reports usage in each vendor's format, and takes its flaws per model from a file |
| `orchestrator/workflow/evaluated/snapshots.py` | T1 | S1 to S5: the copy, the index row, the refusals |
| `orchestrator/workflow/evaluated/runtime.py`, `authority.py` | T1 | One call beside `check_spend_cap`; one unstored field |
| `orchestrator/cli/main.py`, `cli/commands/run.py`, `resume.py`, `evaluated.py` | T1 | `--snapshots DIR` on `run` and `resume`; the `fork` and `tune` subcommands |
| `orchestrator/cli/commands/fork.py` | T1, T2 | F1 to F9 |
| `orchestrator/cli/commands/tune.py` | T3, T4 | T1 to T9 |
| `tests/test_workflow_evaluated_snapshots.py`, `tests/test_cli_fork.py`, `tests/test_cli_fork_refusals.py`, `tests/test_cli_tune.py` | T1 to T4 | |
| `specs/cli.md`, `specs/state.md`, `specs/observability.md`, `specs/providers.md`, `docs/runtime_execution_lifecycle.md`, `docs/capability_status_matrix.md`, `docs/design/workflow_lisp_program_search_boundaries.md` | T5 | The rows of the design's "Spec impact" |

## Tasks

Hours are for one implementer. The selector is what the task's gate runs
before the sampled suite.

| Task | Hours | What | Failing test first | Selector |
| --- | ---: | --- | --- | --- |
| **T1 The slice** | 8 | The fixture kit. `--snapshots DIR` (S1 to S5). `fork` with `--model` only: restore the snapshot of the site's first effect, copy the run root, replace the model literal at the call form's recorded position, read the plan and require its first effect to be the snapshot's, accept it at the parent's path through `bwrap` (the minimum of F1 to F4) | `test_snapshots_precede_each_provider_attempt` (the flag is unknown); `test_a_run_without_the_flag_writes_the_same_journal`; `test_a_fork_gives_the_fresh_runs_verdict_where_accepting_in_place_does_not`: with a cheap stand-in that writes nothing at the coding step, accepting the edit in a copy of the finished workspace ends `DONE`, the fork ends `FAILED`, and a fresh run of the edited program ends `FAILED` (design probe P3; fails because `fork` does not exist); `test_the_parent_is_unchanged_and_the_fork_ran_at_its_path` (a digest of the parent's files before and after; the stand-in's logged working directory) | `tests/test_workflow_evaluated_snapshots.py tests/test_cli_fork.py` |
| **T2 Fork in full** | 8 | `--provider`, `--effort`, `--rerun` (F9), a source outside the workspace (F4), `fork.json` (F6), own attempts and their priced usage (F7), `--continue` (F8), `--no-run`, and every refusal of F5. Fixtures added to the kit: a site inside a loop that the parent reached twice; a workspace file that holds the workspace's absolute path and that the check reads; a program with a parallel map; settings given as inputs; a model literal shared by two sites through a procedure | One test per code of F5, each failing because the code is not raised; `test_a_cross_vendor_fork_runs_the_site_on_the_other_cli_and_meters_it`; `test_rerun_runs_the_parents_setting_again_from_the_site`; `test_a_fork_at_a_loop_site_runs_every_later_round_again`; `test_a_workspace_file_that_names_its_path_points_into_the_fork`; `test_own_usage_counts_only_attempts_after_the_fork`; `test_a_refused_fork_leaves_no_directory` | `tests/test_cli_fork.py tests/test_cli_fork_refusals.py` |
| **T3 Tune, the screen** | 8 | The check by contract (T2), sites and order (T3), the candidates file (T4), control then candidates (T5), the decision (T6), the log (T8), the caps (T9), and the report through its `screen` line | `test_the_check_is_found_by_type_and_refused_when_ambiguous`; `test_sites_are_ordered_by_the_parents_priced_cost`; `test_tune_chooses_per_site_the_cheapest_setting_that_passes` (the flaws of design probe P7; read from `tune.jsonl`); `test_a_failing_control_keeps_the_parents_setting_and_tries_no_candidate`; `test_a_cap_stops_before_the_next_fork`; `test_every_figure_of_the_report_is_in_the_log` | `tests/test_cli_tune.py` |
| **T4 Tune, the whole run** | 6 | `tuned.patch`, the confirmation runs from the first snapshot (T7), `--verify`, `--repeats`, deleting a fork's workspace after its row, the report's `tuned`, `confirm` and `result` lines | `test_the_patch_applies_to_the_parents_source_and_compiles`; `test_confirm_runs_the_patched_program_whole_under_new_run_ids`; `test_choices_that_fail_together_fail_the_confirmation` (a stand-in whose cheap planner and cheap coder each pass alone and fail together); `test_verify_decides_and_no_step_can_read_it`; `test_only_whole_runs_reach_the_result_line` | `tests/test_cli_tune.py` |
| **T5 Contracts and review** | 8 | The spec and guide rows of the design's "Spec impact", in the same change as the code. The demo of the pitch note as a test that runs its commands. An independent review of the whole diff against the contract ids, by an agent that wrote none of it, and its fixes | `test_the_demo_commands_run_as_written` | The four modules, `python scripts/check_doc_links.py` on every changed `.md`, the sampled suite |

Total 38 hours.

**T1 is the thinnest slice and is the whole argument in small.** At the end
of day 1 one test shows three verdicts for one edit: wrong when the edit is
accepted in place, and equal for a fork and a fresh run. If only one day of
this plan were built, it would still answer the objection that reuse is
unsound when a step writes files.

## Order And Dependencies

```text
T1 → T2 → T3 → T4 → T5
G0 (gated, no model call): any time after T1; its result decides a terminal blocker
FT-1 stage A (gated, spend): needs none of this plan's code; may run during the build
FT-1 stages B and C (gated, spend): after T4, G0 and the tranche's preparation
```

T1 to T4 are one implementer in sequence: each task edits the previous
task's files. T5's review is a second agent. `orchestrator/cli/main.py` and
`runtime.py` are edited by other lines too, in other functions; whichever
lands second rebases.

## Verification

- **Per task:** its failing tests, then its selector, then the sampled suite.
- **End to end, after T2 and after T4:** through `python -m orchestrator` in
  a clean environment (`env -i`, the kit's stand-ins first on `PATH`): run
  the fixture with `--snapshots`, fork it, tune it, and compare the printed
  figures with `tune.jsonl`. The runtime changed, so isolated tests are not
  enough.
- **Unchanged behavior:** the spend-cap, edited-program resume and
  invalidate suites pass with no test changed
  (`tests/test_workflow_evaluated_spend_cap.py`,
  `tests/test_workflow_evaluated_edit_resume_*.py`,
  `tests/test_workflow_evaluated_invalidate*.py`).
- **Before a merge to `main`:** the narrow modules and a sampled run; the
  whole suite once, in tmux, when T5 is done (AGENTS.md, owner, 2026-12-01).
- **Reports:** an implementer's report quotes command output. The reviewer
  reads the diff against the contract ids.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review:
Opus 5.5 high, by an agent that did not write the task. A task that turns
out to need a new architectural decision returns to design. The coordinator
reads each diff and its verification output before merging, and runs no
gated check without a ledger row that approves it and names the commit.

## Gated Live Checks

Neither check is approved by this plan. A subagent never spends on its own
authority; its brief names the approved check.

### G0: the real CLIs start at a bound path (no model call)

- **What.** On the commit of T1: inside the namespace of F4, with a scratch
  workspace bound at another path, `claude --version` and `codex --version`
  each exit 0. Then a listing of each CLI's directory under the home
  directory, to record which of its entries are keyed by the working
  directory.
- **Why gated.** It starts the owner's real CLI binaries. It makes no
  request to a model and spends nothing.
- **Cap.** Two process starts. No prompt is sent.
- **Reads on.** The terminal blocker below, and the design's "Not verified".

### FT-1: a first verifier-scored placement measurement (spend; a new experiment line)

This is an experiment under the "Experiment rules" of
[`AGENTS.md`](../../AGENTS.md). It is a new line that is not on the roadmap,
so it needs the owner's approval, and a ledger row with its caps before the
first call. It is described here and not run by this plan.

**Question.** On one pipeline and eight tasks with a withheld executable
verifier, does the placement that `tune` picks keep the verifier passing at
a lower priced cost than the pipeline with the stronger model at every step,
and than the best single agent?

| Term | Value |
| --- | --- |
| Tasks | Eight check-withheld packages of [seed-set study 2](2026-11-30-seed-set-study-2-plan.md)'s draw: the first eight of its probe order after `8dbd13c7b8`, which that study has run once: `12ea8483f0`, `c68c574e64`, `4618696441`, `30b990b4ca`, `b18207f951`, `47fa3b42f9`, `23c53f56f7`, `3523bab32e`. Each is a clone of this repository at a base commit with a statement that names every checked behaviour. The first three are the screen tasks; the other five are held out and are touched by whole runs only |
| The check | The package's hidden set, run on the run's final tree by the kit's scorer: pass when every fail-to-pass node passes and every kept existing test still passes. It is executable and exact, and no step sees it. The pipeline's own visible check routes the pipeline and is reported beside it. There is no judge and no rubric |
| Oracle check (qualifies each task; no spend) | On the tranche's frozen runtime, twice: the reference fix passes every node, and the untouched base fails exactly the fail-to-pass nodes. These two trees are also the evaluator's known controls, with no error allowed. A task that fails is dropped and not replaced; with fewer than six left the tranche does not start |
| Pipeline | `plan` (writes a plan document), `change` (implements it), the visible check, and `repair` once when the check fails: three provider sites, at most three provider calls a run, under 50 lines, settings as literals. Parent: `claude-sonnet-5-5` at effort `medium` at each site |
| Candidates | `claude-haiku-5-5` `medium` through the `claude` CLI; `gpt-6-luna` `medium` through the Codex CLI. The second is the cross-vendor placement. Sonnet is the stronger arm the design needs, and the reason is recorded in the ledger row |
| Single agents | One direct call a task, on each of the three models at `medium` |
| Logins | The owner's Claude subscription and the Codex CLI's ChatGPT login (`codex login status`), no API key. The launcher refuses any model other than the three |

**Stages.** Each starts only after the gate before it and a ledger row of its
own.

| Stage | Runs | Calls at most | Priced ceiling |
| --- | --- | --- | --- |
| A, arms (whole runs, eight tasks) | Three single agents a task; the parent pipeline once a task | 32 Sonnet, 8 Haiku, 8 Luna | USD 25 |
| B, screen (forks, the screen tasks whose parent passed) | Per reached site: one control fork and one fork per candidate | 36 Sonnet, 9 Haiku, 9 Luna | USD 25 |
| C, confirmation (whole runs, five held-out tasks) | The tuned pipeline twice a task; the parent pipeline once more a task; the best single agent of stage A once more a task | 40 Sonnet, 30 Haiku, 30 Luna | USD 25 |
| All | | **110 `claude-sonnet-5-5`, 50 `claude-haiku-5-5`, 50 `gpt-6-luna`** | **USD 75** |

Dollar figures are priced tokens (metered tokens times
`orchestrator/providers/price_table.json`), not bills. A start is refused
when settled spend, plus the worst case of every run in flight, plus its own
worst case would pass the stage's ceiling; worst cases are USD 1.50 for a
Sonnet call (study 2's one Sonnet call settled at USD 1.40), and USD 0.50
for a Haiku or Luna call. No retry, no redraw, no top-up after a null. At a
usage limit the tranche stops between runs; a run that a limit cut off is
void, is counted at its worst case, and its cell stays empty.

**Gates, frozen before the first call.**

- *After A.* The tranche stops if a cheap single agent (Haiku or Luna)
  passes at least as many of the eight tasks as the better of the Sonnet
  single agent and the parent pipeline: the cheap single agent is then the
  answer on these tasks and there is nothing to place. It also stops if
  fewer than two of the three screen tasks have a passing parent.
- *After B.* A candidate holds at a site when its fork passes on every
  screen task whose control fork passed there, and on at least two. A
  site's choice is the holding candidate with the lowest summed
  run-equivalent cost. The tranche stops if no site changes.

**What is reported, a null included.**

1. Stage A: per arm, tasks passed of eight and mean priced cost a task.
2. Stage B: the site by candidate table of pass counts with its control
   rows, own and run-equivalent cost, and the calls the forks made against
   the same screen as whole runs.
3. Stage C: per arm, passes of ten held-out runs and mean priced cost a run;
   the tuned pipeline's cost as a share of the parent's and of the best
   single agent's.
4. One sentence: "the tuned placement passed x of 10 held-out runs against y
   of 10 for the best single agent, at z% of its priced cost." The
   investor's bar is met for this one pipeline when x is at least y and z is
   at most 70.
5. The nulls, each reported with the tables it reached: a cheap single agent
   already matches (after A); the parent pipeline fails its own verifier
   (after A); no step tolerates a cheaper model (after B); the tuned
   pipeline passes less often than the best single agent, or is not 30%
   cheaper (after C).

**What its size allows.** Ten runs an arm tell apart only differences of
about 40 points; no equivalence is claimed. It is one pipeline on tasks from
one repository. The bar names two pipelines; the second is a second tranche.
Forks are screening evidence; only stage C's whole runs carry the sentence.

**What forks add to this tranche, plainly.** On a pipeline of two or three
sites a screen on forks costs between two thirds and five sixths of the same
screen as whole runs. Stage B is in the tranche because it is the first
measurement of a fork on a real agent: its control forks should pass as
often as the parent pipeline's whole runs do, and if they do not, forks of
real runs are not yet sound and stage C is chosen from whole runs instead.

**Preparation, after approval in principle (about two days, zero spend, not
part of the five).** The pipeline program and its arms. An adapter so that a
fork made with `--no-run` continues inside that kit's sandbox unit with the
fork's tree bound at its parent's tree path; the unit is what withholds the
fix, which is in the runtime's own source. A rehearsal on stand-ins along
the path of each gate. Stage A needs none of this plan's code; if it runs
before T1 is merged, its parent runs have no snapshots and stage B starts
with one new parent run a screen task, inside stage B's cap.

## User-Input Conditions

- **The track itself.** The coordinator and the owner select it or not. No
  task starts before that.
- **Design decisions 1 to 4** (the design's last section). This plan assumes
  the recommendations: `tune` is a command of the package; snapshots precede
  provider attempts only; `fork` is a user command; FT-1 uses study 2's
  packages.
- **G0.** The coordinator's word, because it starts real CLI binaries.
- **FT-1.** The owner's approval of a new experiment line, with the caps
  above or others; the owner's word that study 2's packages and unit runner
  may serve this line, and what becomes of study 2's own paused probe (no
  run is pooled between the two either way); a present ChatGPT login for the
  Codex CLI.
- **Vendor terms.** Whether driving subscription CLIs from an automated
  pipeline fits each vendor's terms was raised by the investor critique and
  is not answered here.

## Terminal Blocker Conditions

**The kill criterion.** The track stops if, by the end of day 2, a fork
cannot be shown to give a fresh run's verdict while running at the parent's
path. Concretely, any of:

- T1's three-verdict test cannot be made to pass: the fork's verdict differs
  from the fresh run's for a reason inside the workspace.
- A T2 fixture shows the same at a loop site, or for the workspace file that
  names its own path.
- G0 shows that neither real CLI starts inside the namespace, and no other
  way of giving the fork the parent's path passes T1's test.

Why this and nothing softer: what this track adds to a whole-run grid is
reuse that is sound. A grid needs no design and no week. If forks are not
sound for real agents, `tune` is a loop over `run`, and continuing would add
apparatus without a result.

Other blockers:

- **FT-1, after stage A:** either stop of its first gate. The fork screen is
  then not used on a real agent, T3 and T4 stay as built, and the report is
  stage A's table. A different task family is a new line.
- **FT-1, stage B:** control forks pass clearly less often than the parent
  pipeline's whole runs. Forks of real runs are unsound for a reason the
  stand-ins do not show; the design's soundness statement returns to design,
  and no fork figure is reported as more than an incident.
- **The snapshot hook** cannot be placed without a second branch in
  `prepare_effect` or a change to what a run without the flag writes. The
  hook returns to design; the alternative is the outside driver the design
  rejected.
- **A vendor CLI's files under the home directory** (G0's listing) turn out
  to carry a step's work from the parent into the fork. The fork binds an
  empty directory over them, or that CLI's forks are refused; a design
  decision.

## What This Plan Makes Harder Later

The design's section of that name lists what the feature costs. The plan
adds: the fixture kit is one more stand-in beside `tests/stand_in_kit.py`
and `tests/agent_session_shims.py`, and FT-1's adapter would put a second
consumer on the seed-set kit's sandbox, which is frozen for another study.

## Not Verified While Planning

- Hours. The estimate rests on the probes' 90-line script doing the screen
  by hand; the hook's plumbing through `run` and `resume` was read, not
  built.
- That `bwrap` binds work inside the suite's own sandboxed tests.
- Everything in the design's "Not verified".

## Ledger

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-12-09 | T1 built | `run`/`resume --snapshots DIR` (S1 to S5; one call beside `check_spend_cap` in `prepare_effect`, one unstored authority field) and `fork --model` (the minimum of F1 to F4) at `bf8193cbf`. Selector `tests/test_workflow_evaluated_snapshots.py tests/test_cli_fork.py`: 7 passed. The three-verdict test: accepted in place `DONE`, fork `FAILED`, fresh run `FAILED`. The same stand-in run under a fixed run id at one path writes the same workspace files, clock readings aside, on `2af5ad09c`, on `main` at `816f05e76`, on this branch, and on this branch with `--snapshots` (42 files each). Runtime modules (resume, edit-resume, invalidate, script-fix retry, spend cap, launch, first hour): 485 passed |
| 2026-12-09 | G0 approved and run | G0 approved by the coordinating session, 2026-12-09: two process starts, `--version` only, no prompt. On `bf8193cbf`, inside `bwrap --dev-bind / / --bind <scratch>/fork <scratch>/parent --chdir <scratch>/parent`: `claude --version` exit 0, `2.1.339 (Claude Code)`; `codex --version` exit 0, `codex-cli 0.174.0`. Top-level names only (`ls -1`, no file opened, no subdirectory listed): `~/.claude` holds `projects`, `sessions`, `session-env`, `file-history`, `shell-snapshots`, `history.jsonl` (34 names); `~/.codex` holds `sessions`, `session_index.jsonl`, `memories`, `memories_1.sqlite`, `state_5.sqlite`, `thread_history_1.sqlite`, `history.jsonl` (43 names). Known from names: Claude Code has a `projects` directory, the one name that suggests state keyed by working directory; Codex has no top-level name keyed by directory, so any per-directory state would sit inside its stores or `memories`. Not verified: what either keeps per working directory, and whether a fork's steps read it |
| 2026-12-09 | T2 built | `fork` in full at `b7e90ae2e`: `--provider`, `--effort`, `--rerun` (F9), a source outside the workspace bound read-only at its path (F4), `fork.json` (F6), `own_usage` (F7), `--continue` (F8), `--no-run`, and every code of F5. Selector `tests/test_cli_fork.py tests/test_cli_fork_refusals.py`: 25 passed (with the snapshot module, 30). Loop site and a workspace file naming its own path: the fork's verdict equals the fresh run's. Runtime modules: 485 passed. Sampled suite (`-n 8 --dist=worksteal --sample 10`, seed 998275): 2815 passed, 104 skipped |
| 2026-12-09 | T3 built | `tune`, the screen, at `a4afbc1be`: the check by contract (T2), sites and order (T3), the candidates file (T4), control then candidates (T5), the decision (T6), `tune.jsonl` (T8), the caps (T9), the report through its `screen` line. Before any fork runs, every fork the screen needs is made with `fork --no-run` and deleted; a refusal refuses the tune by the site's name (`tune_site_refused`); a site whose setting is not a literal is listed `not tunable`. A cross-vendor candidate (`providers.codex gpt-6-luna`) is screened like a same-vendor one. Selector `tests/test_cli_tune.py`: 9 passed |
| 2026-12-09 | T4 built | `tune`, the whole run, at `af9807b81`: `tuned.patch`, the confirmation runs from the first snapshot under the parent's recipe at the parent's path (T7), `--verify` (the parent's checked in a copy), `--repeats`, a fork's workspace deleted once its row is written, the report's `tuned`, `confirm`, `result` and `combined` lines; only whole runs reach `result`. Selector `tests/test_cli_tune.py`: 15 passed. Snapshot, fork, tune and runtime modules together: 530 passed |
| 2026-12-09 | T5 built, the review excepted | Tests at `394aa82fc`: `--max-cost-usd` and `tune_unmetered` stop the tune; `--repeats 2` through the command; a source outside the workspace patched and confirmed at its path; `test_the_demo_commands_run_as_written` runs the pitch note's four commands as written (the kit's stand-in now answers a call launched with its input open). The contracts as built: `specs/cli.md` ("Run fork and tune", the codes), `specs/state.md`, `specs/io.md`, `specs/security.md` ("Fork Namespace"), `specs/observability.md`, `specs/providers.md`, the lifecycle guide's section "Fork a finished run and tune its steps", the capability matrix row, and the design's status, §12, decision 5 (whether `fork` and `tune` ship in the package and in `--help`, left open) and §14 (departures). `scripts/check_doc_links.py` on every changed `.md`: ok. The independent review is the coordinator's |
| 2026-12-09 | Revision round 1 (review of `eb1015432..e004f4691`) | Commits `774c7a7b9` to `4d1b2adfc`, one per finding, each failing test first; the reviewer's 11 tests moved into the branch's modules, each seen failing for its stated reason. Rulings, the coordinator's: a fork's run root holds only what existed before the forked step (journal cut at the snapshot's `journal_bytes`, attempt directories started at or after it and `state.json` removed; `own_usage` counts from that offset; `--rerun` continues without `invalidate`); a fork passes only on a check it committed itself (`check not reached` is a fail); a candidate is chosen only when it passes and its mean cost is below the control's (`passes, not cheaper` otherwise); a failed confirmation exits 1 (`tune_not_confirmed`). Process ending: `--unshare-pid --proc /proc` in the namespace (with `--die-with-parent` alone, bubblewrap 0.9.0 left the command running after SIGTERM or SIGKILL of the caller; with it, none survived either); `tune` starts each `fork` with `PR_SET_PDEATHSIG` and turns SIGTERM into Ctrl-C (fork in flight stopped, its workspace removed, report printed, exit 130). Liveness: an interrupted fork continues with `fork --continue`; a second `--continue` beside a live attempt is refused (`workspace_run_already_active`, the workspace lock); `resume`'s `/proc` scan sees only the namespace's processes, and no attempt of a fork outlives its namespace. Also: `fork_git_worktree` (and a `--snapshots` warning), `fork_destination_inside_parent`, `tune_out_inside_parent`, the snapshot directory and `fork.json` bound read-only (an outside source too with `--rerun`), `remove_tree` for read-only trees, `tune_first_snapshot_missing`, a `stopped` report line, `tune_unmetered` before any fork for an unmetered parent or an unpriced candidate model, `fork_run_not_found`, `tune_run_not_found`, `fork_setting_value_invalid`, `bwrap` probed by `fork --continue` and `tune`, the run root copied under the parent's writer lock, changed sites read from `site_nodes`. Mutations caught: `decide` ignoring cost; no `pending_starts` guard on snapshots; `tune`'s children without `PR_SET_PDEATHSIG` (SIGKILL case). Boundary questions (invariants 1, 3, 5) added to design §13 for the owner; the branch does not merge before they are decided. Snapshot, fork, tune and runtime modules: 568 passed. Byte-identical without `--snapshots`: base `2af5ad09c`, main `3d5872947`, branch and branch with `--snapshots` (42 files). Demo rerun, transcripts replaced. Sampled suite (`-n 8 --dist=worksteal --sample 10`, seed 89374 kept): 2815 passed, 104 skipped, 3 failed (`test_provider_inference_gateway`, `test_dashboard_terminal`, `test_workflow_evaluated_monitor`), each passing alone on the branch and on `main`'s code. No provider call |
| 2026-12-09 | Revision round 2 (second review of `c37e19ab3..8812d010c`) | Commits `64f90830b` to `fae8299e4`, one per finding, each failing test first; the reviewer's six tests moved into the branch's modules (the git test as four layouts, a clone at the workspace forkable), each seen failing for its stated reason. Hidden directories: the snapshot directory and every `fork --hide DIR` lie under an empty tmpfs in the namespace, and `tune` hides its OUT, so no step reads the parent's later snapshots, another fork, or the log. Git: `git rev-parse --absolute-git-dir --git-common-dir` in the workspace, with the steps' environment, names a directory outside the workspace in a worktree, a subdirectory of a clone, `GIT_DIR`, or a linked `.git`: refused as `fork_git_outside_workspace` (the code that replaced `fork_git_worktree`). A failed fork names `fork --continue FORK_DIR` and its files, never the parent's `resume` line. Item 3, coordinator's ruling: the stronger option (the fork's run root outside its workspace copy) changes how `fork.json`, `--continue`, `own_usage`, `report` on a fork and `tune`'s readers find the run root, so the smaller fix was built: `resume` and `invalidate` refuse a fork's workspace copy on the host (`fork_workspace_outside_namespace`), with the limit stated in `specs/cli.md`. Item 4: a patch written and not confirmed (`--confirm 0`, a stop before the whole runs) exits 1 with `tune_not_confirmed` and says so on its `tuned` line; an unmetered fork row prints no priced figure; SIGHUP is handled as SIGTERM; the dearer-candidate test reads costs, not wording; `specs/security.md` names a step's rename of an ancestor directory. Design §13 rows 6 to 8 in the reviewer's wording; the `result` line says the confirmation is on the same task and parent and is not held-out evidence. Snapshot, fork, tune and runtime modules: 577 passed, 2 failed by the kit's 180 s command timeout under load (load average 50 to 80), both passing alone in 77 s. Byte-identical without `--snapshots`: base `2af5ad09c`, main `88c17a7d2`, branch and branch with `--snapshots` (42 files). Demo rerun, transcripts replaced. Sampled suite (`-n 8 --dist=worksteal --sample 10`, seed 89374 kept): 2815 passed, 104 skipped, 3 failed: `test_kill_at_parent_settlement_gap_recovers[memo-before-finalize-evaluated]` passes alone; the two `test_provider_isolation_environment_cli` tests fail alone on the branch and on `main`'s code alike. No provider call |
| 2026-12-09 | Boundary invariant 1 amended; the feature checked against it | Ruling of the coordinating session, under the owner's delegation and for the owner to reverse: [invariant 1](../design/workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries) of the program-search boundaries now admits the continuation of a copy as a way to start a candidate execution (`aaf2a068d`; its change note holds the earlier text). The design's [§15](../design/run_fork_and_tune.md#15-conformance-with-the-program-search-boundaries) checks `fork` and `tune` against each clause. Three clauses were met only after a fix, each with its failing test first (`c94055423`): `fork.json` gains `snapshot.journal_sha256`, the digest of the journal prefix; a fork asked for in a fork's workspace is refused with `fork_parent_edited` (a `--rerun` fork's journal holds no `rebased` record, and such a fork was accepted, to run at the first fork's path); a patch is confirmed only when its whole runs also cost less than the parent on average (it was confirmed on passing alone, so that the choice is cheaper rested on fork rows). Design §13 rows 5 to 8 are settled: 5, 7 and 8 decided as built, 6 answered by the amendment; row 7 records that `tune` reads the parent through helpers of the package, short of the letter of invariant 3, with the smallest change that would meet it, not built. `main` was merged into the branch twice (`ea1a96bb6` before the work; `686712aa3` after it, when retry inside a run had landed: conflicts in `cli/main.py`, `cli/commands/evaluated.py`, `cli/commands/resume.py` and `evaluated/authority.py`, each resolved by keeping both invocation options, `--snapshots` and the retry policy). On the merged tree, the fork, refusal, tune, snapshot, retry (`test_run_retry.py`, `test_workflow_evaluated_resume_retry.py`) and spend-cap modules: 201 passed. One test added for the two features together, passing as written: a retry inside the run takes no second snapshot (`test_a_retry_inside_the_run_takes_no_second_snapshot`). Before the second merge the four fork and tune modules gave 94 passed and 3 failed by the kit's 180 s command timeout at a load average near 100, all three passing alone. The sampled suite was not run for this change. `scripts/check_doc_links.py` on every changed `.md`: ok. No provider call |
| 2026-12-09 | Live fork check approved; caps written before the first call | Approved by the coordinating session, 2026-12-09, as the first live check of a fork against a real provider CLI. Caps: at most 20 provider calls in all, priced USD 3; models `claude-haiku-5-5` (effort `medium` for the parent, `low` as the tune candidate) and `claude-sonnet-5-5` (one fork); no `gpt-6-luna`, Gemini or Fable; subscription login only. Scope: one workflow of two provider steps (`plan`, `code`) and a command check, run with `run --snapshots DIR` in a fresh scratch workspace under `/tmp/claude-1000/forklive/` (outside every repository, nothing of the owner's); one `fork --at` the second step with `--model claude-sonnet-5-5`; one `fork --rerun` of that step; one `tune` with the parent's setting and one candidate per site, `--confirm 1`, `--max-calls` and `--max-cost-usd` set to what is left of the caps. Expected: 2 + 1 + 1 + at most 8 calls. Every process launched with `env -i` and the allowlist `HOME`, `USER`, `LOGNAME`, `PATH`, `LANG`, `TERM`, `PYTHONPATH` (names only; the calling shell's `GEMINI_API_KEY` and `CLAUDE_*` variables reach no process); nothing read under `~/.claude`, `~/.codex` or `~/.gemini`; no CLI dialog answered; live runs in tmux |
| 2026-12-09 | Live fork check run (real Claude Code CLI) | On `main` `695b00b62`, Claude Code 2.1.339, in `/tmp/claude-1000/forklive/` (records in the untracked evidence directory `.tmp/pitch-2026-12-09/fork-demo/live/`). Parent `run --snapshots` (`plan`, `code` on `claude-haiku-5-5` medium, then a command check): `DONE`, 2 calls, 21 s; three snapshots (start, before `plan`, before `code`). `fork --at code --model claude-sonnet-5-5`: `DONE`, 1 call, USD 0.1055, 13 s; `fork.json` `changes` model haiku → sonnet, `snapshot` seq 2 at journal byte 2434, `hidden` the snapshot directory, `binds` none. `fork --rerun` at `code`: `DONE`, 1 call, USD 0.0019, 12 s; `changes` and `token` empty. `tune` with the candidate `claude-haiku-5-5` low, `--confirm 1`: 4 forks, 6 calls, USD 0.0255, 71 s; at both sites the candidate passed and cost more than the control (`passes, not cheaper`), so no site changed, nothing was patched and nothing confirmed; exit 0. In all: 10 of 20 calls; tokens input 56, output 12,295, cache read 814,581, cache write 155,825; USD 0.1453 priced of 3; wall 116 s. The CLI started and worked inside the namespace (`--unshare-pid --proc /proc`, the snapshot directory and `fork.json` as built) with the real `HOME`, so its credentials were reachable (not read) and the host network was used; no dialog appeared; it wrote no state into any workspace copy; it wrote one session directory per call under `/tmp/claude-1000/<the parent workspace's path as a slug>/`, the parent's and the forks' alike, because a fork runs at the parent's path (`~/.claude` not inspected); no process or mount was left. Finding: priced costs carry the provider's prompt cache. The control repeats the parent's setting right after it and reads a warm cache (cache write 22,897 and 1,494 tokens at `plan` and `code`), while the candidate at another effort writes it afresh (41,723 and 19,008) with similar output (2,331 against 2,541; 1,266 against 1,327); the controls also priced 34% and 41% below the parent. So this `passes, not cheaper` is a cache effect, not the setting's cost. Spend: 10 calls, USD 0.1453, all `claude-haiku-5-5` but one `claude-sonnet-5-5` call |
