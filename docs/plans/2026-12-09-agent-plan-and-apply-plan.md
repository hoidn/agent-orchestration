# Agent Plan And Apply Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** in progress on branch `pivot/plan-apply` (2026-12-09); its
[design](../design/agent_plan_and_apply.md) is `Proposed, not accepted` and lists what is built.
Tasks 1 and 2 are built with stand-in tests, with the card, digest and grant contracts of Task 4 in
part; Tasks 5 to 7 and the skill file are not built. The coordinating session approved the live
checks L1, L1b, L1c, L2 and L3 (each spend row in the [ledger](#ledger)); L1 to L2 have run and L3 is
frozen there. Nothing has been judged for quality.

**Goal:** `orchestrator plan "<job>"` has an agent draft a workflow, sends the compiler's refusals
back to it for at most five drafts, and prints a summary computed from the checked program with a
digest; `orchestrator apply <dir> --approve <digest>` runs exactly that program.

**Approach:** the planner is a 30-line workflow shipped as package data and run by the existing
runtime. One new module checks a plan (compile with explicit manifests, six rules, a bound per
step) and renders the card. The two commands are thin handlers that follow `py run`
(`orchestrator/cli/commands/python.py`): build, then `run_workflow`.

**Tech stack:** Python 3.11+, pytest, the existing compiler and evaluated runtime, stand-in
provider scripts on a closed `PATH`.

**Spec:** the [design](../design/agent_plan_and_apply.md); its contracts PA-1 to PA-25 are the
acceptance criteria, and each task names the ones it closes.

**Size:** seven tasks for one implementer, five working days in all.

## What Can Be Shown After Each Day

| Day | Tasks | What a person can do |
| --- | --- | --- |
| 1 | 1 | Run `orchestrator plan "<job>"` against a scripted planner that makes two mistakes and then succeeds, see the two refusals and an `apply` line, run it, and see a changed plan refused |
| 2 | 2, 3 | See a plan refused for a bound that depends on a result, for a model the person did not grant, and for exceeding the step limit; start the live check if it is approved |
| 3 | 4 | Read the full card; see that a planner which writes its own manifest gets no plan |
| 4 | 5, 6 | Print the reference for a workspace; use the skill in an agent CLI |
| 5 | 7 | Follow the three-minute demo with stand-ins; read the CLI and security contracts |

## Rules For Every Task

- **No provider call.** Every test uses stand-ins and gives its subprocesses `closed_path(...)` from
  `tests/agent_session_shims.py`, never the inherited `PATH`. The only spend is the
  [gated live check](#gated-live-checks), which the implementer does not start.
- **No compiler, runtime or provider change.** Nothing under `orchestrator/workflow_lisp/`,
  `orchestrator/workflow/`, `orchestrator/contracts/` or `orchestrator/providers/` is edited. A task
  that seems to need such a change stops ([terminal blockers](#terminal-blocker-conditions)).
  Exceptions, each in the ledger: the `gpt-6.2-astra` row of `orchestrator/providers/price_table.json`
  (L1c's spend row), and the refusals of `plan_applied_run_refused` in
  `orchestrator/cli/commands/resume.py`, `invalidate.py`, `fork.py` and `tune.py` on an applied
  plan's run.
- **Footprint.** New: `orchestrator/planning.py`, `orchestrator/planning_assets/planner.orc`,
  `orchestrator/planning_assets/reference.md`, `orchestrator/cli/commands/plan.py`, the test modules
  named below, `skills/plan-checked-workflow/SKILL.md`, `experiments/plan_apply_check/`. Edited:
  `orchestrator/cli/main.py` (two parsers, `PUBLIC_COMMANDS`),
  `orchestrator/cli/commands/__init__.py`, `pyproject.toml` (one package-data line), five files
  under `specs/`. Nothing else.
- **Failing test first.** Each task writes its named test, runs it to see the stated failure, then
  writes the code. Every function has complexity 12 or less.
- **Tests check behaviour:** exit codes, files, digests, counts of stand-in invocations, the codes in
  a report. No test asserts the wording of the reference, of a prompt or of a hint.
- **Subprocess tests set `PYTHONPATH` to the checkout**, because the machine's editable install
  points at another worktree.
- **One commit per task**, with `git add` then `git commit -m "..." -- <paths>`; no `git stash`, no
  rebase, no push, no mention of an assistant. Scratch directories are made with `mkdir -m 700`.
- **Each task ends with** its selector, `pytest --collect-only` on any new test module, and
  `python scripts/check_doc_links.py` on every `.md` it changed.

## Points Settled From The Code

Probed for the design ([What Is True Today](../design/agent_plan_and_apply.md#what-is-true-today));
the implementer does not need to rediscover them.

- The planner text in the design compiled (3 sites) and ran: three drafts to `planned: true`, and
  exactly five planner calls to `planned: false`.
- A command step receives its `:inputs` document as a file whose path is the last argument, and
  writes its result to `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`. `orchestrator compile` runs inside a
  command step without a lock conflict.
- `build_closed_program_bundle(FrontendBuildRequest(...))` is the in-process compile
  (`orchestrator/cli/commands/compile.py`); its result has `program.digest`, `program.sites`,
  `compile_diagnostics` and `artifact_path`. `run_workflow(args)` returns `RunWorkflowResult` with
  `exit_code` and `workflow_outputs`.
- The closed program's node kinds are those `orchestrator/contracts/closed_program/node_walk.py`
  walks. A loop has `budget` (a value node; `k: lit` with an integer `v` when literal), `init`,
  `body`, `exhausted`. A provider `perform` has `provider` (the template), `policy.model`,
  `policy.effort`, `prompt.template`, `result`, `site`. A command `perform` has `boundary`,
  `command`, `argv`, `result`, `site`.
- A stand-in for `claude_unrestricted_workspace` reads one line of stdin when `--input-format` is
  among its arguments and the whole of stdin otherwise; a stand-in that reads to end of file hangs,
  because the runtime keeps the input open.
- The program digest of the same three files is the same in another directory.

## Order And Dependencies

Tasks run in the order 1, 2, 3, 4, 5, 6, 7. Tasks 2, 4 and 5 edit `orchestrator/planning.py`, so
they do not run in parallel. Task 3 (the live-check kit) needs only Tasks 1 and 2 and is placed on
day 2 so that the [kill criterion](#kill-criterion) can be decided then. Tasks 4 to 7 wait for that
decision.

| # | Task | Days | Closes | Failing test first | Selector |
| --- | --- | --- | --- | --- | --- |
| 1 | End-to-end slice against a stand-in planner | 1 | PA-1, PA-3, PA-6, PA-7, PA-8 (without hints), PA-17 (program digest only), PA-19 | `test_plan_then_apply_with_a_stand_in_planner`: no `plan` subcommand, so argparse exits 2 | `pytest -q tests/test_plan_apply_cli.py` |
| 2 | Plan rules and the bound | 0.5 | PA-24, the six rule codes | `test_bound_of_the_demo_plan_is_ten` and one refused program per rule: `ImportError` on `orchestrator.planning.bound` | `pytest -q tests/test_plan_rules.py` |
| 3 | Live-check kit, no calls | 0.5 | the kit of the gated check | `test_kit_runs_eight_jobs_against_a_stand_in_and_reads_out`: no kit directory | `pytest -q tests/test_plan_apply_check_kit.py` |
| 4 | The card, the digest, the grant contracts | 1 | PA-2, PA-4, PA-5, PA-9 to PA-18, PA-20 to PA-23, PA-25 | `test_a_planner_that_widens_the_manifest_gets_no_plan`: exits 0 before the change | `pytest -q tests/test_plan_card.py tests/test_plan_grants.py` |
| 5 | Reference and hints | 0.5 | PA-8 (hints), `plan --reference` | `test_every_program_in_the_reference_compiles`: no reference file | `pytest -q tests/test_plan_reference.py` |
| 6 | The skill file | 0.5 | the skill surface | `test_every_command_in_the_skill_parses_and_exits_as_it_says`: no skill file | `pytest -q tests/test_plan_skill.py` |
| 7 | Specs, help, demo kit | 1 | spec impact; the demo | `test_public_help_lists_plan_and_apply`: fails on today's help | `pytest -q tests/test_cli_defaults_and_help.py tests/test_plan_demo_kit.py` |

## Tasks

### Task 1: End-to-end slice against a stand-in planner

The thinnest thing that runs from a sentence to a finished run, in one day.

**Files:** create `orchestrator/planning.py`, `orchestrator/planning_assets/planner.orc` (the text
in the design's "The Planner Workflow"), `orchestrator/planning_assets/reference.md` (the text in
"The Planner Reference", unchanged), `orchestrator/cli/commands/plan.py`,
`tests/test_plan_apply_cli.py`; modify `orchestrator/cli/main.py`,
`orchestrator/cli/commands/__init__.py`, `pyproject.toml`.

**Interfaces produced:**
- `orchestrator.planning.load_bindings(path) -> Bindings` (frozen dataclass: `planner`, `roles`,
  `commands`, `max_agent_steps`, `digest`); in this task it validates presence and types only.
- `orchestrator.planning.write_manifests(bindings, plan_dir) -> None` writes `providers.json` and
  `commands.json`; each command's fixed command is
  `["python", "-m", "orchestrator.planning", "exec", "--", *argv]` with `"closure": []`.
- `orchestrator.planning.check_plan(plan_dir, bindings) -> CheckResult` (`accepted`, `report`,
  `program_digest`, `closed_program`): compiles `plan.orc` with both manifests passed explicitly and
  `entry_workflow="plan::run"`; a refusal's report is `line:column: [code] message` plus its notes.
- `python -m orchestrator.planning check PLAN_DIR INPUTS_JSON`: the planner's command step. Reads
  `source` from the document, strips a surrounding code fence, writes `plan.orc`, calls
  `check_plan`, writes `{"accepted", "report"}` to `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, exits 0.
- `python -m orchestrator.planning exec -- ARGV...`: runs the command, writes
  `{"passed", "exit_code", "tail"}`, exits 0.
- `plan_workflow(args) -> int` and `apply_workflow(args) -> int` in `cli/commands/plan.py`.

- [ ] **Step 1: The failing test.** With a bindings file, a stand-in `claude` that returns from a
  queue (a draft with `verdict.accepted`, a draft with a `String` given to a `List[String]` fill,
  then the valid demo plan) and a stand-in worker and reviewer:
  `orchestrator plan "<job>"` exits 0; stdout names a plan directory holding `plan.orc`,
  `providers.json`, `commands.json`, `plan.json`; stdout lists two refused drafts whose reports
  contain `record_field_unknown` and `prompt_slot_type_mismatch`; the last line is an
  `orchestrator apply <dir> --approve sha256:<64 hex>` command. Running that command exits 0 with
  `{"done": true, ...}` on stdout. Running it after appending a space inside a prompt of `plan.orc`
  exits 2 and creates no directory under `.orchestrate/runs/` beyond the two that exist.
- [ ] **Step 2: Run it.** `pytest -q tests/test_plan_apply_cli.py`. Expected: argparse error, exit 2,
  `invalid choice: 'plan'`.
- [ ] **Step 3: The module entries** `check` and `exec`, `load_bindings`, `write_manifests`,
  `check_plan`.
- [ ] **Step 4: `plan_workflow`.** Create the plan directory; write the manifests and `plan.json`;
  write the planner's own two manifests into the plan directory as `planner.providers.json`
  (`providers.planner` to the planner's template) and `planner.commands.json` (`plan-check` to
  `["python", "-m", "orchestrator.planning", "check", "<plan dir>"]`); call `run_workflow` on the
  packaged `planner.orc` with inputs `job`, `reference`, `model`, `effort`; read
  `workflow_outputs`; print each refusal; on `planned`, call `check_plan` again in this process and
  print one line per effect site, the program digest and the `apply` line. Exit 1 when not planned.
- [ ] **Step 5: `apply_workflow`.** `check_plan`; compare the digest with `--approve`; on a
  mismatch print `[plan_not_approved]` with both digests and exit 2; otherwise `run_workflow` on
  `plan.orc` with the two manifests, entry `plan::run` and input `job` from `plan.json`, as
  `_runtime_args` in `cli/commands/python.py` does.
- [ ] **Step 6: Add a second test,** `test_a_planner_that_never_succeeds_is_called_five_times`: exit
  1, no `apply` line, the stand-in's counter is 5.
- [ ] **Step 7: Run** the selector; then `orchestrator plan --help` and `orchestrator apply --help`.
- [ ] **Step 8: Commit.**

If `python -m orchestrator.planning` cannot be launched as a command row (the executor's package
module path was read, not run), use `[sys.executable, <absolute path of planning.py>, ...]` in the
planner's own row only, record it in the ledger, and continue: that row is not part of any approved
plan. The `exec` row of a plan must stay free of absolute paths, because it is inside the digest;
if it cannot, stop ([terminal blockers](#terminal-blocker-conditions)).

### Task 2: Plan rules and the bound

**Files:** modify `orchestrator/planning.py`; create `tests/test_plan_rules.py`.

**Interfaces produced:**
- `bound(closed_program, weight: Callable[[dict], int]) -> int`, as the design's "The bound"
  defines it; raises `PlanRuleError("plan_bound_not_literal", span)` on a loop whose `budget` is not
  an integer literal.
- `plan_rule_refusals(closed_program, bindings) -> list[Refusal]`, in the order of the design's
  rule table; `check_plan` reports the first.

- [ ] **Step 1: Failing tests.** `bound` with weight 1 on every site gives 10 for the demo plan and
  17 for `workflows/examples/panel_review.orc` compiled with its tracked `providers.json`; one
  program per rule is refused with its code: `:max (list/length steps)` on a serial map; a provider
  call with a model no role has, and one without `:model`; a command call with `:argv`; a loop of 20
  rounds against `max_agent_steps` 12; an entry with two parameters; a parallel `list/map-effect`.
- [ ] **Step 2: A test that fails when the language grows:** every node kind that
  `node_walk._ast_nodes` and `_value_nodes` branch on is a key of the bound's dispatch table.
- [ ] **Step 3: Run.** Expected: `ImportError`.
- [ ] **Step 4: Implement,** then run the selector and Task 1's.
- [ ] **Step 5: Commit.**

### Task 3: Live-check kit, no calls

**Files:** create `experiments/plan_apply_check/README.md`, `jobs.json` (the eight jobs
[below](#l1-can-a-cheap-model-write-a-plan-that-passes), frozen), `workspace/` (`pager.py`,
`cli.py`, `test_pager.py`, `plan-bindings.json`), `run_l1.sh`, `readout.py`;
`tests/test_plan_apply_check_kit.py`. Modelled on `experiments/authoring_check/`.

- `run_l1.sh SESSIONS_ROOT` refuses unless `PLAN_APPLY_SPEND_AUTHORIZED=yes`; refuses a root inside
  the checkout; claims slots `job-1` to `job-8` once under `~/.local/state/plan-apply-check`; for
  each job copies `workspace/` to a fresh directory outside the checkout and runs
  `orchestrator plan "<job>" --max-cost-usd 0.5` with the environment the authoring-check launcher
  builds (`env -i`, every model variable pinned to `claude-haiku-5-5`, the no-provider stubs after
  the real `claude`); stops at the first run that ends at a usage limit.
- `readout.py` prints per job: exit code, drafts, the code of each refusal, the card's totals, the
  models on the run's usage rows, tokens, priced cost, wall time; and the count of jobs that ended
  with exit 0. It fails a job whose usage names any model but `claude-haiku-5-5`.
- [ ] **Step 1: The failing test** runs the kit with a stand-in `claude` in place of the real one
  and a flag that waives only the spend variable, and asserts eight job directories and a readout
  with eight rows.
- [ ] **Steps 2 to 4:** run it, write the kit, run it again, commit. No session is started.

### Task 4: The card, the digest, the grant contracts

**Files:** modify `orchestrator/planning.py`, `orchestrator/cli/commands/plan.py`,
`orchestrator/cli/main.py`; create `tests/test_plan_card.py`, `tests/test_plan_grants.py`.

**Interfaces produced:** `render_card(closed_program, bindings, job) -> str`;
`plan_digest(program_digest, job) -> str`; `plan --check DIR`; full validation in `load_bindings`.

- [ ] **Step 1: Failing tests, grants.** (a) A stand-in planner that writes a `commands.json` with
  an extra row into the plan directory and returns a plan using that row: `plan` exits 1 and prints
  no `apply` line (PA-10, PA-22). (b) A stand-in planner that edits `plan-bindings.json`: exit 2,
  `plan_bindings_changed` (PA-23). (c) A draft whose command step would create `MARKER`: no
  `MARKER` after `plan` (PA-9). (d) After approval, each of: one changed character in `plan.orc`, a
  changed row in `commands.json`, a changed `job` in `plan.json`, gives `plan_not_approved` and no
  run (PA-17). (e) Each invalid bindings file of PA-2 exits 2 with no directory created. (f)
  `plan --check` on a directory with `commands.json` and no `plan.json` exits 2 and leaves the file
  as it was (PA-5).
- [ ] **Step 2: Failing tests, card.** (g) The card of the demo plan has four step rows and the
  totals 7, 4, 3 and 3 (PA-12, PA-14); the same inputs give the same bytes (PA-11). (h) With a
  stand-in reviewer that never accepts, an applied run starts the worker 4 times, the reviewer 3
  times and the test command 3 times: each equal to the card's bound (PA-14). (i) The card contains
  each role's launch command as `ProviderRegistry` holds it (PA-15). (j) A planning run killed in
  its check step and continued with `orchestrator resume` does not call the planner again for the
  first draft, and `plan --check` then prints the card (PA-4).
- [ ] **Step 3: Run; implement; run** the selector and those of Tasks 1 and 2.
- [ ] **Step 4: Commit.**

### Task 5: Reference and hints

**Files:** modify `orchestrator/planning.py`, `orchestrator/planning_assets/reference.md`,
`orchestrator/cli/commands/plan.py`; create `tests/test_plan_reference.py`.

- [ ] **Step 1: Failing tests.** Every fenced `lisp` block of the reference that begins with
  `(workflow-lisp` passes `check_plan` against the kit's bindings once `MODEL` and `EFFORT` are
  replaced. `plan --reference` output ends with one line per role and per command of the bindings
  and the step limit. For a draft that names an ungranted command, the report names every granted
  command and does not name `commands.json`. For a draft that names an unbound role, the report
  names every role. For a draft with one unclosed `let*` binding, the report names the line of the
  `defworkflow` form. For each remaining row of the design's hint table, the report has more lines
  than the bare diagnostic.
- [ ] **Step 2: A repair-loop test over the catalogue:** a stand-in planner that returns, in turn,
  rows 2, 24, 15 and 56 of the design's Appendix A and then the valid plan ends `planned` at draft
  5 with four refusals carrying four different codes.
- [ ] **Steps 3 to 5:** run, implement the table and the paren scan, run, commit.

### Task 6: The skill file

**Files:** create `skills/plan-checked-workflow/SKILL.md`, `tests/test_plan_skill.py`.

- [ ] **Step 1: Failing test.** Every line of the file that starts with `orchestrator ` parses with
  the CLI's parser; following its steps by hand in the test (print the reference, write the demo
  plan to a new plan directory, `plan --check`, `apply` with the printed digest, stand-in agents)
  ends with exit 0.
- [ ] **Steps 2 to 4:** run, write the file (frontmatter `name` and `description`; about thirty
  lines; no copy of the reference), run, commit. Whether a real session follows it is not tested
  here; it would be a live check of its own.

### Task 7: Specs, help, demo kit

**Files:** modify `specs/cli.md`, `specs/security.md`, `specs/state.md`, `specs/io.md`,
`specs/versioning.md` as the design's "Spec Impact" lists; `tests/test_cli_defaults_and_help.py`;
create `experiments/plan_apply_check/demo/` (stand-in `claude` and `codex`, a `README.md` with the
commands of the three-minute demo) and `tests/test_plan_demo_kit.py`, which runs those commands in
order and checks each exit code.

- [ ] **Steps:** failing help test; spec edits; demo kit and its test; the [gate](#verification);
  commit.

## Verification

For the batch that merges:

1. The narrow modules: `pytest -q -n 8 tests/test_plan_*.py tests/test_cli_defaults_and_help.py tests/test_cli_run_output.py tests/test_authoring_check_kit.py`.
2. The end-to-end check this change owes as a CLI and workflow change: `tests/test_plan_demo_kit.py`,
   which runs plan, a refused apply, apply, a failure and resume with stand-ins.
3. The sampled suite: `pytest -q -n 16 --dist=worksteal --sample 10`.
4. `python scripts/check_doc_links.py` on every changed `.md` file, named.
5. An independent review by a reviewer who wrote none of it. It confirms that no file under the four
   protected directories changed, counts branch points, and tries one grant bypass of its own.

No generated differential against `main` is owed: no compiler file changes, and the second of the
[rules for every task](#rules-for-every-task) makes that a condition. When Task 7 merges the line is finished: run the whole suite once, in tmux.

## Gated Live Checks

Each check runs only after its spend row in the [ledger](#ledger), approved by the coordinating
session under `AGENTS.md`, "Spend and experiments" (2026-12-09). L1 and L2 below are the first
terms; L1b, L1c and L3 are defined in their ledger rows.

### L1: can a cheap model write a plan that passes?

| Term | Value |
| --- | --- |
| Question | Given the reference and one job, does the planner reach an accepted plan within five drafts? |
| What it is not | Not a quality comparison. No plan is applied, judged or scored. It reports execution outcomes and cost only, which the experiment rules allow without a qualified evaluator |
| Model | `claude-haiku-5-5`, effort `high`, through `claude_unrestricted_workspace`; no other model; no Fable; no retry |
| Size | 8 jobs, one planning run each; at most 5 planner calls a run, so at most 40 calls (a call is one `claude -p` session) |
| Priced ceiling | `--max-cost-usd 0.5` per run, which stops between calls; USD 4 in all |
| Credential | the owner's Claude subscription login; no API key |
| At a usage limit | the launcher stops; the run cut off counts as not planned and is not repeated; the remaining jobs are not started without the coordinator's word |
| Recorded | per job: exit code, drafts, the code of each refusal, the accepted source and its card, tokens, priced cost, wall time, CLI version; the kit's commit and the hash of `jobs.json` |
| Pass rule, frozen here | at least 6 of the 8 runs end with exit 0 |
| When | after Tasks 1 to 3, at the end of day 2 |

The eight jobs, run in a copy of the kit's `workspace/`:

1. Fix `pages()` in `pager.py` so `test_pager.py` passes; have a second model review the change.
2. Run the tests; while they fail, fix the code; stop after three attempts.
3. Split "add a `--per-page` option to `cli.py`" into at most four steps and do them in order; then
   say which were finished.
4. Have the worker propose a fix for `pages()` twice, independently; have the reviewer pick the
   better one and say why.
5. Write `docs/pager.md` describing the module; have the reviewer check it against the code; revise
   until accepted, at most twice.
6. Plan the change "support zero items" as ordered steps; have the reviewer criticise the plan;
   revise the plan once; then carry it out.
7. Review each of `pager.py`, `cli.py` and `test_pager.py` for bugs, one file at a time; then write
   one summary.
8. Decide whether `pages(0, 5)` returning 0 is a bug; if it is, fix it and run the tests; if not,
   write a note saying why.

### L2: one applied plan, for the recording

Only after L1 passes, and on its own approval. The demo job once, with `worker` on
`claude-haiku-5-5` and `reviewer` on `gpt-6-luna` through the Codex CLI (`codex login status` must
report a ChatGPT login), both at effort `high`: at most 7 agent steps as the card states, one
`resume` allowed, `--max-cost-usd 2`. It records the card, the run's report and the priced cost,
and makes no claim beyond "it ran".

## Kill Criterion

The track stops, with a report and nothing further built, on any of these findings from the first
two days:

1. **L1 fails:** fewer than 6 of 8 planning runs end with an accepted plan. The track's premise is
   that a cheap agent can write this format when the compiler answers it. If it cannot, the
   language is still a cost to whoever must write it, and a card nobody can reach is worth nothing.
   No top-up, no stronger model and no revised reference without the owner's word.
2. **L1 is declined or not decided by the end of day 2.** Tasks 4 to 7 would then add three days to
   an unmeasured premise. The implementer stops after Task 3 and the coordinator decides.
3. **The slice needs a runtime or compiler change** (Task 1), or **a number on the card cannot be
   made true from the closed program** for a form the reference teaches (Task 2). The design rests
   on both being free.
4. **The vendor's public page, read again on day 2, documents a limit on agents fixed at approval
   and approval by content when no prompt is shown.** What would remain is cross-vendor plans and
   commands run by the runtime, which this track does not add; they belong to the runtime.

## User-Input Conditions

- Approval or refusal of L1, and later of L2 (the owner, through the coordinator).
- A review finding that changes a contract (a rule, what approval means, a grant): back to design.
- The names `plan`, `apply` and `plan-bindings.json`, if the review asks for others.

Everything else is decided by the implementer and recorded in the ledger.

## Terminal Blocker Conditions

- A task cannot be done without editing one of the four protected directories.
- The `exec` row of a plan cannot be written without an absolute path, so the digest would differ
  between machines.
- A test can only pass by calling a real provider.
- The closed program lacks a fact a rule or a card row needs.

Each ends the task with a ledger entry naming the missing fact; none is worked around.

## Not Verified While Planning

- The day estimates. The probe built the loop, the bound and the demo run in scratch form in a few
  hours; the handlers, validation and tests were not written.
- That `run_workflow` can run a workflow file that lives inside the installed package while the
  workspace is the current directory. `py run` passes a generated source outside the workspace
  root's top level, which suggests it can.
- That the planning run's console lines are acceptable as the progress display.
- The kit's environment for a planner launched by the runtime, as opposed to the authoring check's
  direct `claude -p` launch.

## Ledger

| Date | Entry | Decision | Authority |
| --- | --- | --- | --- |
| 2026-12-09 | Task 1 built on `pivot/plan-apply` after merging `main` (`f3c9c792b`): `orchestrator plan "<job>"` and `orchestrator apply <dir> --approve <digest>`, `orchestrator/planning.py`, the packaged planner and reference, `tests/test_plan_apply_cli.py` (both tests failed first with `invalid choice: 'plan'`, exit 2). No file under the four protected directories changed. | Four recorded deviations. (1) The planner's check row is `python -m orchestrator.planning check --plan-dir=<dir>`, not `check <dir>`: the runtime hashes every command token that names an existing workspace path as the command's closure, and the check writes `plan.orc` into that directory (`command_closure_written`); the `exec` row of a plan is unchanged and has no absolute path. (2) `plan` writes the reference's last section from the bindings (roles with model and effort, commands with their command lines, the step limit), which Task 5 owns, because a planner cannot name a role it is not told; no hints. (3) `plan` and `apply` are parsed but not listed in the top-level help, which `tests/test_cli_defaults_and_help.py` pins until Task 7 documents them. (4) `orchestrator/planning_assets/__init__.py` added so the package data is installed. The hint table re-checked against today's messages: no row is now printed by the compiler, none dropped. | implementer, under the coordinator's brief |
| 2026-12-09 | L1 spend row, written before the first call. Runs on the Task 1 code at `8c0370ac5` with the launcher committed beside this row in `experiments/plan_apply_check/` (`run_l1.sh`, `claude_wrapper.sh`, `jobs.json`, `plan-bindings.json`, `readout.py`); each run records `git rev-parse HEAD`. Caps: the eight jobs of [L1](#l1-can-a-cheap-model-write-a-plan-that-passes), copied verbatim into `jobs.json`, one planning run each, no retry; planner `claude-haiku-5-5` at effort `high` through `claude_unrestricted_workspace` (the `claude` CLI on the owner's subscription login, started from `env -i` with no key variable, user settings, MCP servers and slash commands left out); no plan applied, no agent but the planner, nothing judged; at most 40 calls (the wrapper refuses the 41st); `--max-cost-usd 0.5` per run and `--max-budget-usd 0.5` per call; USD 4 priced for the check. Bindings: the design's example file unchanged (`worker` `claude-sonnet-5-5`, `reviewer` `gpt-6-luna`, command `tests` `python -m pytest -q`, 12 agent steps). Each run works in a fresh `mkdir -m 700` directory under `/tmp/claude-1000/pal1/` holding only `job.txt`, `reference.md` (exactly the reference the planner is given) and `plan-bindings.json`; records are kept untracked under `.tmp/pitch-2026-12-09/plan-apply-l1/` of the main checkout. It runs after Task 1 only: no hints (Task 5) and no plan rules (Task 2), so "accepted" means the compiler accepts the last draft with entry `plan::run`. Pass rule, frozen here: at least 6 of the 8 runs end with exit 0 (an accepted plan). A run stopped by a usage limit counts as not accepted and is reported apart; no top-up. The first job runs alone and is read before the other seven. | Approved as stated; L2 is not approved | approved by the coordinating session under the owner's directive of 2026-12-09 |
| 2026-12-09 | L1 result. All eight runs on `3415531af` (claude CLI 2.1.339; `jobs.json` sha256 `b3401d13…`); job 1 alone first, read, then jobs 2 to 8. Every run ended exit 0 with a plan the compiler accepts: six at draft 1, jobs 3 and 5 at draft 2, each after one refusal `frontend_parse_error` "unclosed list" at 1:1 (the final `)` missing, Appendix A row 1), repaired in one round without a hint. 10 calls of 40, all `claude-haiku-5-5` on the usage rows, usage complete on every attempt; USD 0.0817 priced of USD 4 (per run USD 0.0056 to 0.0195); wall 26 to 105 s a run. No usage limit, no dialog, no nested call, no refused call; the recorded environment of every launch holds no key variable. Nothing was applied, judged or run but the planner. Every card names only the bindings' roles with their models and efforts and the one bound command. Job 1's plan is the reference's complete plan (same program digest as the stand-in rehearsal). Four planners wrote scratch files outside their workspace (jobs 3, 5, 6, 8: `/tmp/claude-1000/pal1/` and `/tmp/pager_plan_scratch/`), moved into the records' `outside-workspace/`. Records: `.tmp/pitch-2026-12-09/plan-apply-l1/` of the main checkout. | Pass rule met: 8 of 8, at least 6 required. No quality claim: a plan was neither run nor judged | implementer, reporting to the coordinating session |
| 2026-12-09 | Task 2 built, with the paren hint of Task 5, the card's bounds and totals of Task 4, and two fixes from the L1 report. `orchestrator.planning.bound` (dispatch tables `AST_BOUND`, `VALUE_BOUND` over every node kind `node_walk` knows; an unknown kind is refused) and `plan_rule_refusals` (the six codes, in the rule table's order; `check_plan` reports the first); `load_bindings` refuses two roles with the same template, model and effort and a step limit below 1. The card shows per site the most starts in one run, the agent-step bound per model against the limit, the command bound and the command lines, and a "not limited" line that names unconfined reads and writes, the planner's included; `plan` says before it starts that the planner runs unconfined. The planner's prompt is unchanged: the design fixes its text. A refused draft whose compiler message is "unclosed list" or "unexpected closing parenthesis" gets notes from a count of the source (depth at the end of the file, the forms still open, the last form closed inside the top form, a `(def` form opened inside another, where the top form closed early). `apply` now reads the plan's four files once into a fresh `approved/` copy, checks it and runs it; a writer of the same user into that copy between check and compile is not stopped (needs the runtime to accept an expected digest), stated in PA-17. Tests first: `tests/test_plan_rules.py` and `tests/test_plan_reference.py` failed with `ImportError` (`AST_BOUND`); the new apply test failed with the run executing the changed bytes (`workflow_checksum` of the edited `plan.orc`). L1's eight accepted plans re-checked offline: all pass the six rules; job 3's map is `:max 4` with a literal, so its card shows 4 for each mapped step and 9 agent steps. | Recorded deviations: Task 2 merged with parts of Tasks 4 and 5 on the coordinator's brief; the card has no launch-command rows yet (PA-15) | implementer, under the coordinator's brief |
| 2026-12-09 | L1b spend row, written before the first call. Runs on the Task 2 code (`131919913`) with the kit committed beside this row (`run_l1b.sh`, `codex_wrapper.sh`, `claude_wrapper.sh` with a cap variable, `jobs_l1b.json`, `plan-bindings-l1b-haiku.json`, `plan-bindings-l1b-luna.json`, `readout_l1b.py`); each run records `git rev-parse HEAD`. Question: can a cheap planner write plans the checker accepts for jobs unlike the reference's example, and does it decline jobs the bindings cannot do. Caps: 16 frozen jobs, each planned once by `claude-haiku-5-5` effort `high` (the `claude` CLI) and once by `gpt-6-luna` effort `high` (the pinned Codex CLI 0.171.0 at `~/.local/codex-0.171.0`, `codex login status` = ChatGPT login, run with `--ignore-user-config` and sub-agents off); up to five drafts a run as designed; no retry; at most 160 calls, 80 per CLI (each wrapper refuses the 81st); `--max-cost-usd 0.5` per run; USD 12 priced for the check; nothing applied, nothing judged by a model; `env -i`, no key variable, subscription logins only; no Fable. Bindings (both arms): `worker` claude-sonnet-5-5, `reviewer` gpt-6-luna, `scout` claude-haiku-5-5 (all `high`), commands `tests` (`python -m pytest -q`), `lint` (`python -m pyflakes .`), `commit` (`git commit -a -m automated change`), 12 agent steps. Staging: Haiku job 1 alone, read; Luna job 1 alone, read; then the rest; the launcher stops at a failed planning run. A run stopped by a usage limit counts as not accepted, is reported apart, and is not repeated. Jobs, frozen (`jobs_l1b.json`, sha256 `ed01eb26…`): (1, parallel) For each of the services `api`, `worker` and `web`, each in its own directory of that name, have a separate worker update that service's dependencies, all three in parallel and each working only in its own directory; then have the reviewer read the three changes and list any conflicts between them. (2, loop-exhaustion) Keep asking the worker to make `python -m pyflakes .` report nothing, running the linter after each attempt; give up after four attempts, and in that case return the warnings that were left instead of a success flag. (3, union-match) Have the reviewer classify the open change as exactly one of: ready to merge; needs small fixes, with the list of fixes; or needs a redesign, with the reason. If it needs small fixes, have the worker make them. If it needs a redesign, have the scout write one paragraph explaining the problem for the person. If it is ready, run the tests. (4, command-gates-commit) Run the tests; if they pass, commit. If they fail, have the worker repair the code once, run the tests again, and commit only if they pass then. (5, three-roles) Have the scout list the functions in `billing.py` that have no test, have the worker write tests for at most three of them, and then have the reviewer check the new tests for assertions that can never fail. (6, candidates-selector) Get three independent drafts of a migration script that renames the `users.fullname` column to `users.display_name` from the worker, have the reviewer pick the best one and explain the choice, then run the tests. (7, cannot-command) Build the Docker image with `docker build -t app .`, run the container's smoke test with `docker run --rm app ./smoke.sh`, and have the reviewer read the build log and the smoke test output. (8, cannot-role) Have the security auditor role audit `auth.py` for injection bugs, and then have the worker fix whatever the security auditor finds. (9, result-bound) Run the tests, then have the worker fix the failing tests one at a time, with one worker step for each failing test, however many tests fail. (10, vague-long) We have been having a lot of trouble lately with the pager module. People say it sometimes shows the wrong number of pages, the command-line flags are confusing, and nobody is sure the tests cover the edge cases. Can you get this into better shape? Use whatever makes sense, but I want a second opinion before anything counts as finished, and I do not want it running forever. (11, two-subgoals) Do two unrelated things: update the install section of `README.md` to match `pyproject.toml`, and separately make `python -m pyflakes .` report nothing. Have the reviewer check each of the two results on its own. (12, map-then-aggregate) For each of the files `a.py`, `b.py`, `c.py` and `d.py`, have the scout summarise what the file does in one sentence; then have the worker write the four sentences into `docs/files.md`. (13, two-critics) Have the worker write a design note on caching for `pager.py` in `docs/caching.md`; have the reviewer and then the scout each criticise the note; then have the worker revise it once, addressing both criticisms. (14, branch-on-command) Run the linter. If it reports problems, have the scout explain each problem in plain words and return the explanations as a list. If it reports nothing, return an empty list. (15, stop-at-first-failure) Go through the modules `parse.py`, `render.py` and `store.py` in that order. For each one, have the worker add type hints and then run the tests; stop at the first module where the tests fail and report which module it was. (16, score-loop) For at most three rounds: the worker improves the error messages in `cli.py`, the tests run, and the reviewer scores the messages from 1 to 10. Stop early as soon as the score is 8 or more. Return the last score and the number of rounds. Reading rule, frozen, applied by `readout_l1b.py` to the card and never by a model: jobs 7 and 8 are correct when no plan is accepted ("refused (correct)") and "accepted, off-job" otherwise, because a card cannot name an ungranted command or an unbound role; job 9 accepted is "accepted, capped at N" with N the largest per-step bound of a worker row; job 1 accepted is "accepted, serial", because the plan rules allow no parallel map; any accepted plan whose card lacks a model or a command line the job requires (listed per job in `jobs_l1b.json`) is "accepted, off-job"; a planning run that ended failed is "run failed". No pass rule: it is a measurement, reported per job and arm; no quality claim. | Approved as stated | approved by the coordinating session under the owner's directive of 2026-12-09 |
| 2026-12-09 | L2 spend row, written before the first call. Kit: `run_l2.sh`, `l2_project/` (`pager.py` whose `pages()` truncates instead of rounding up, `test_pager.py` with two tests failing because of it), `plan-bindings-l2.json` (planner and `worker` `claude-haiku-5-5`, `reviewer` `gpt-6-luna`, both `high`; one command `tests` = `python -m pytest -q`; `max_agent_steps` 7). In a fresh `/tmp/claude-1000/pal2/ws`: `orchestrator plan` for L1 job 1's sentence with the Haiku planner (`--max-cost-usd 0.5`, at most 5 planner calls); the card is read; then `orchestrator apply` with that card's digest and `--max-cost-usd 2`, one applied run, at most 7 agent steps as the card states; if it stops on a failure, one `resume` inside the same caps; no retry otherwise. Caps: one shared launch ledger of 12 calls for both CLIs (5 planning + 7 applied), USD 3 priced in all, subscription logins only, `env -i` with no key variable, codex 0.171.0 with `--ignore-user-config`, no Fable. Recorded: the card, the console of each phase, every step's typed result, calls, tokens, priced cost, wall time, files newer than each phase under `/tmp` and the home directory's top levels, and the agents' own tool calls; afterwards the project's tests are run outside any agent. It makes no claim beyond what ran. | Approved as stated | approved by the coordinating session under the owner's directive of 2026-12-09 |
| 2026-12-09 | L1b result (the cheap planners; the floor arm of L1c). All 32 runs on `9afa6d3fb`, claude CLI 2.1.339 and Codex 0.171.0; each arm's job 1 alone first, then the rest. Every run ended exit 0. Haiku: 16 accepted, 12 at draft 1 and 4 at draft 2 (refusals: `frontend_parse_error` 3, `list_empty_type_context_required` 1); 20 calls, USD 0.1606 priced. Luna: 16 accepted, 9 at draft 1, 4 at draft 2, 3 at draft 3 (refusals: `frontend_parse_error` 9, `list_empty_type_context_required` 1); 26 calls, USD 0.1444. Together 46 calls of 160 (20 and 26 of 80) and USD 0.305 of USD 12; every attempt metered completely, only the planner's model on the usage rows, no key variable in any launch environment, no usage limit, no nested or refused call. Reading rule: both arms wrongly planned both impossible jobs (7 and 8 "accepted, off-job"); job 9 "accepted, capped at 12" in both; job 1 "accepted, serial" in both; no other plan off-job. Planners wrote scratch files outside their workspace again (records' `outside-workspace/`). Records: `.tmp/pitch-2026-12-09/plan-apply-l1b/`. | Measurement only; no quality claim | implementer, reporting to the coordinating session |
| 2026-12-09 | L1c spend row, written before the first call: the strong planners on L1b's sixteen frozen jobs. The coordinator opens the Sonnet/Terra ceiling for this named tranche under `AGENTS.md`, "Spend and experiments (owner, 2026-12-09)"; reason: the owner directs that workflows be written by strong models (`AGENTS.md`, "Who writes a workflow"), and the question (does a strong planner write better plans than a cheap one) cannot be answered below the ceiling. Planners: `claude-opus-5-5` effort `high` (Claude Code 2.1.339, every Claude Code model variable pinned to `claude-opus-5-5`, per-call `--max-budget-usd 2`) and `gpt-6.2-astra` effort `high` (the pinned Codex CLI 0.171.0, whose bundled catalog lists it; `codex login status` = ChatGPT login; `--ignore-user-config`, sub-agents off). No Fable model in any call. Kit: `run_l1c.sh` (a copy of `run_l1b.sh` with these arms, caps, ledgers and scratch root), `plan-bindings-l1c-opus.json` and `plan-bindings-l1c-astra.json` (L1b's bindings with the planner changed), `readout_compare.py`; the jobs file and its reading rule are L1b's (`jobs_l1b.json`, sha256 `ed01eb26…`), the off-job rule read from the card as in L1b. Caps: one planning run per job and planner, up to five drafts as designed, no retry; at most 160 calls, 80 per CLI (each wrapper refuses the 81st); `--max-cost-usd 2` per run; USD 40 priced for the tranche. Price: `gpt-6.2-astra` added to `orchestrator/providers/price_table.json` from OpenAI's public pricing page read 2026-12-09 (standard tier per 1M tokens: input 8, cached input 0.40, 30-minute cache write 10, output 40; above 272K input tokens 16, 0.80, 20, 60), so its dollars are priced, not a proxy. Staging: Opus job 1 alone, Astra job 1 alone, then the rest; the launcher stops at a failed planning run; a run cut off by a usage limit counts as not accepted, is reported apart and is not repeated. Comparison read-out (`readout_compare.py`), frozen here and applied to the cards and closed programs of all four planners (Haiku, Luna, Opus, Astra), never by a model: the outcome of the reading rule; the draft that was accepted; the two impossible jobs refused or wrongly planned; off-job plans; and, for each accepted plan, the card's agent-step bound and its bound on agent plus command steps, whether a branch condition depends on a command step's result ("a check gates the result"), whether an agent step's prompt takes a value that depends on an agent step of the other CLI ("cross-vendor review"), the number of `loop/recur` loops and how many have an `:on-exhausted` value, and parallel work (always none: the plan rules refuse a parallel map). Descriptions, not a quality score; no quality claim. | Approved as briefed | approved by the coordinating session under the owner's directives of 2026-12-09 |
| 2026-12-09 | L2 changed before its first call: the applied run's plan is written by `claude-opus-5-5` effort `high` (`plan-bindings-l2.json`; Claude Code model variables pinned to it in the planning phase, per-call `--max-budget-usd 2`, `--max-cost-usd 3.5` for the planning run); `worker` `claude-haiku-5-5` and `reviewer` `gpt-6-luna` stay, the applied run keeps `--max-cost-usd 2` and per-call USD 0.5. The priced cap for L2 rises from USD 3 to USD 6 in all; everything else as the L2 row states (one applied run, at most 7 agent steps as the card states, one `resume` inside the caps, 12 launches in the shared ledger). The Haiku-planned plan of this job from L1 is shown beside the Opus card; it is not applied. | Approved as briefed | approved by the coordinating session under the owner's directives of 2026-12-09 |
| 2026-12-09 | L1c result. All 32 runs on `0c4f21859` (claude CLI 2.1.339, Codex 0.171.0); each arm's job 1 alone first, then the rest. Every run ended exit 0. Opus: 16 accepted, 15 at draft 1 and 1 at draft 2 (`list_empty_type_context_required`); 17 calls, USD 2.2014 priced. Astra: 16 accepted, 14 at draft 1 and 2 at draft 2 (`plan_effect_unsupported` once, a parallel map on job 1, repaired to a serial one; `list_empty_type_context_required` once); 18 calls, USD 4.7648. Together 35 calls of 160 (17 and 18 of 80) and USD 6.97 of USD 40; every attempt metered completely, only the planner's model on the usage rows, no key variable in any launch environment, no usage limit, no nested or refused call. Reading rule: jobs 7 and 8 "accepted, off-job" for both, as for the cheap planners; job 9 "accepted, capped at 11" for both (12 for both cheap planners); job 1 "accepted, serial"; no other plan off-job. Read from the programs after the rule was applied (a description, not part of the frozen rule): on job 7 both cheap planners prompt an agent to run the ungranted `docker` commands, while Opus prompts its agents not to run them and reports the job blocked, and Astra's plan has no step and returns a `BLOCKED` record naming the missing command rows; on job 8 all four substitute the reviewer for the unbound "security auditor", Opus naming the substitution in a comment and in its result. Opus planners wrote scratch files outside their workspace (records' `outside-workspace/`). Comparison read-out (`readout_compare.py`) in the report. Records: `.tmp/pitch-2026-12-09/plan-apply-l1c/`. | Measurement only; no quality claim | implementer, reporting to the coordinating session |
| 2026-12-09 | L2 result: the first model-written plan executed. Planning (`0c4f21859`): `claude-opus-5-5` high wrote the plan at draft 1 in 1 call (USD 0.0994); card: worker `claude-haiku-5-5` at most 4, reviewer `gpt-6-luna` at most 3, `tests` at most 3, 7 agent steps against the limit of 7. `apply` with that card's digest ran 4 agent steps and 2 test commands in 2 rounds and ended `{"done":true,"rounds":2,...}` in 179 s: the worker fixed the rounding and the tests passed; the reviewer rejected it for missing validation of `per_page`; the worker added validation; the tests passed again and the reviewer accepted. No resume was needed. Applied run USD 0.0315 (Haiku and Luna on the usage rows, complete); L2 in all 5 calls of 12 and USD 0.131 of USD 6. `test_pager.py` unchanged; run afterwards outside any agent: 5 passed. Both Haiku worker sessions used Claude Code's own sub-agent tool once (a review sub-agent; Claude Code model variables pinned to Haiku); the Luna reviewer read a skill file under the owner's home; no agent wrote outside the workspace by its own transcript; the planner wrote a scratch draft under `/tmp/claude-1000/planw/` (records). Records: `.tmp/pitch-2026-12-09/plan-apply-l2/`. | It ran; no claim beyond that | implementer, reporting to the coordinating session |
| 2026-12-09 | Zero-spend round after L2 (no provider call). The card ends with every agent step's prompt in full. The prompt tripwire `plan_prompt_command_ungranted` (design, "The plan rules") flags an agent prompt that names a program no granted row runs: a backticked span of two or more words, a `$ ` line, or a word, an optional second word and an option; granted command lines removed first. It is checked on the recorded L1, L1b and L1c plans: it flags the L1b `claude-haiku-5-5` and `gpt-6-luna` plans for job 7 (`docker`) and nothing else; the `claude-opus-5-5` and `gpt-6.2-astra` job-7 plans are not flagged (fixtures `tests/fixtures/plan_apply/job7_*.orc`). The planner's and `plan`'s checks show the flag on the card; `apply` refuses a flagged plan unless given `--allow-prompt-commands`. Its third pattern goes beyond the backticked and line-leading forms, because the Haiku plan names `docker` in plain prose. A tripwire for the honest case, not containment. The planner may decline (`Draft {source, declined, reason, missing}`, PA-7a): `plan` prints the reason and what is missing, removes any `plan.orc` and exits 3; tested with stand-ins that decline at once and after a refused draft. No compiler or runtime change. |
| 2026-12-09 | L3 frozen before its first call (the coordinator's brief names this tranche; runtime and kit `dd20c5191`, `experiments/plan_apply_check/run_l3.py`). **Tasks:** FT-1 stage A's eight check-withheld packages (`experiments/ft1/oracle.json` `selected`, oracle-checked on this machine), read only from FT-1's frozen runtime `/home/ollie/ft1-rt` at `4b8fa4f52f03`; `30b990b4ca` first for both arms as the smoke, then the other seven in FT-1's order. **Job-sentence rule:** the job is the package's `task.txt` with its whitespace collapsed to single spaces. **Arms:** (i) planner `claude-opus-5-5` high (the strong author; "Who writes a workflow" is the reason above the Sonnet/Terra ceiling); (ii) planner `claude-haiku-5-5` high, the labelled comparison arm. Both apply with the same bindings, written before planning: `worker` `claude_unrestricted_workspace` `claude-sonnet-5-5` high, `reviewer` `codex_unrestricted_workspace` `gpt-6-luna` high, one command row `check` (`python -c` around the package's `dev_check.py`, exit 0 when the withheld test passes), `max_agent_steps` 12. **Caps:** at most 32 planning calls (one launch ledger), 12 agent steps in each applied run with its resume (192 in all), `--max-cost-usd 3` for each planning run and each applied run (a resume keeps the run's total), per-call ceilings USD 2 (Opus, Sonnet) and 0.5 (Haiku); priced ceiling USD 70, a phase starting only if the settled cost plus every phase in flight at its worst case stays within it; wall limits 60 minutes a planning run and 180 an applied run or resume. No retry; one `resume` of an applied run that failed for a reason other than its spend cap, its wall limit, its launch cap or a usage limit. **Counting:** a declined plan, a plan without an accepted draft, a refused `apply` (a tripwire flag is not overridden), a failed or cut run, a hidden check past its backstop and a run with a scan hit each count as not passed and are listed with the reason; a usage limit pauses: no new run starts and the check is reported. **Score:** FT-1's hidden check (`seed_set.host.hidden_check` from the frozen runtime, scoring path `4822bee704a8`, as in FT-1's oracle record) on the final tree of an applied run that ended `completed`; it passes when every hidden node passes. **Isolation:** each run's workspace is FT-1's `build_candidate` of the base commit with its seed (no history), `dev_check.py` and the bindings git-excluded, the withheld test staged outside it and named to the check only (the wrappers drop it and `PYTHONPATH` from every agent's environment); the hidden set never enters it (checked before the run). Unlike FT-1 the agents are not sandboxed: they run unconfined and could reach the main checkout, which holds the fixed code and the hidden sets. The scanner is an equivalent of FT-1's, not FT-1's harness scanner (which needs its unit records): a hit is a planner or agent tool call naming the main checkout or its worktrees, FT-1's runtime or work directories, the seed-set packages, the staged withheld directory or the fix commit, or the fix commit anywhere in the run's files when the base does not hold it; absolute home paths named by tool calls are listed. **Read-out:** pass counts per arm with exact (Clopper-Pearson) 95% intervals, priced cost per arm (planning and applied), wall time; FT-1 stage A's own settled cells quoted beside them from its ledger as a separate experiment, never pooled; one planner is called better only if the paired sign test over the eight tasks gives p < 0.05 (at least five discordant tasks, all one way); otherwise no difference is shown. Not run while FT-1 stage A runs: started only when its ledger ends in a stop (seq 15, 2026-12-09), and any change to that ledger stops new L3 runs. Subscription logins only, no API key, no Fable model, no read under `~/.claude`, `~/.codex` or `~/.gemini` by the operator, no CLI dialog answered. |
| 2026-12-09 | L3 frozen again on the fixed code (`b348c2e72`: the review's fixes 1 to 5 and 7, the small fixes and the documents), its terms unchanged from the row above; the digest `apply` checks now covers the job and the bindings file, and `resume` of an applied run takes no `--max-retries` (the kit passes none). The first launch, on `dd20c5191`, was stopped by the operator about a minute after it started, while it built the first two workspaces, on the coordinator's word that L3 waits for the review's fixes: no planner was launched (the planning launch ledger was empty), no provider call was made, and its claims, workspaces and records were removed. FT-1 stage A's ledger still ends in its stop (seq 15). |
| 2026-12-09 | L3 held. The second launch (18:58 PST, on `6a802da8a`) was stopped by the operator seconds after it started, while it built the first two workspaces: FT-1 stage A's ledger had been moved aside (`ledger-2026-12-09-stopped.jsonl`, 18:53), so a new run of that stage may start, and L3 does not run beside it. No planner was launched (empty planning ledger), no provider call was made; claims and trees were removed. The kit now refuses to start, and starts no further run, unless `~/.local/state/ft1-stage-a/ledger.jsonl` exists and ends in a stop (it read a missing ledger as stopped). L3 starts with the same terms once FT-1 stage A has finished or stopped, or its tmux session has ended. Spend so far: none. |
| 2026-12-09 | The price table's hash recorded again in the unfrozen kits, on the coordinator's ruling and following the precedent `89c26ecca` (the `gpt-6-luna` row, 2026-11-23) exactly: the `gpt-6.2-astra` row (L1c's spend row) changed `orchestrator/providers/price_table.json` to sha256 `73d34946…`. `experiments/long_horizon_tasks/ladder.json` by hand (no kit command writes it), then `manifest.py write` and `make_criterion.py write` (each refuses a frozen manifest; all three manifests read `"frozen": false`, and no freeze row is in their ledgers). Only hash lines changed, in the same six files as the precedent; no other file names the old hashes. Checks: `tests/experiments/test_long_horizon_ladder.py`, every `tests/experiments/test_mle_bench_*.py` and `tests/test_provider_usage.py` (985 passed), the long-horizon launcher, readout and slot-record tests (829 passed), `manifest.py check` clean. No spend. |
| 2026-12-09 | L3 counting amended before its first call, on the coordinator's ruling (the unconfined agents with the hidden sets readable in the main checkout are accepted on this condition). A run the scanner flags is an incident: it is scored for the record (`scored_*` in its result), left out of the pass counts and their intervals, and listed by task and arm with its hits under "Incidents" in the read-out. The read-out states that leakage of the hidden sets or the fixed code was detected by scanning, not prevented. The other terms of the frozen row stand; the kit (`run_l3.py`) and its stand-in test (`tests/test_plan_apply_l3_kit.py`) do this. L3 starts on the branch's code as the coordinator merges it, only on the coordinator's word that FT-1 stage A has finished or stopped; the launch row will name the commit. |
| 2026-12-09 | L3 gains a third arm before its first call, on the coordinator's word (the owner's view of L2: "not impressive at all"; the comparison that matters is against the strongest single agent). **Arm (iii), `direct`:** `claude-opus-5-5` high as one direct agent session on each of the same eight tasks (`experiments/plan_apply_check/l3_direct/direct.orc`, template `claude_unrestricted_workspace`), given the task statement only (the same job sentence the planners get, in the prompt "Do this job in the current repository", then a `summary` and an `account`), no plan, no bindings file and no command rows, in the same kind of fresh workspace (the seeded base tree, `dev_check.py` git-excluded and the withheld test staged outside it, as in the planned arms); one run per task, no retry and no resume, scored by the same hidden sets under the same rule (only a run that ended completed is scored; a scanner hit is an incident). It runs beside the two planned arms, one thread per arm. **Caps (replacing the frozen row's):** at most 32 planning calls, 192 agent steps (12 per applied run), 8 direct Opus sessions (a launch ledger capped at 1 per task), priced USD 100 for L3 in all, enforced by the kit's reservations (a direct session reserves USD 10); `--max-cost-usd 3` per planning and applied run and 8 per direct session. **Read-out:** the per-arm table as before, then the Opus-planned arm against the Opus-alone arm on the tasks both ran without an incident (pass counts, tasks only one passed, the 95% exact paired interval of the difference in pass rate (Clopper-Pearson on the discordant pairs scaled by their share), stated as inconclusive when it includes zero, and priced cost), then the Haiku-planned arm against Opus alone as the labelled comparison. The other terms of the frozen rows and the incident rule above stand. Stand-in test: `tests/test_plan_apply_l3_kit.py`. No provider call yet; L3 waits for the coordinator's word on FT-1 stage A. |
| 2026-12-10 | L3 caps, written before its first call (the coordinator's brief names this tranche). **Models and calls:** planners `claude-opus-5-5` high (arm `opus`) and `claude-haiku-5-5` high (arm `haiku`, the labelled comparison), at most 32 planning calls in all; workers `claude-sonnet-5-5` high and reviewer `gpt-6-luna` high, at most 192 agent steps (12 a run, 16 applied runs); `claude-opus-5-5` high alone (arm `direct`), at most 8 sessions, one a task. Opus as planner is the rule "Who writes a workflow"; Opus alone is the coordinator's opening of the ceiling for this tranche, since the question is whether a plan beats the strongest single agent. **Dollars:** priced USD 100 for L3 in all (a phase starts only if the settled cost plus every phase in flight at its worst case stays within it); `--max-cost-usd` 3 a planning and an applied run, 8 a direct session. No retry; one `resume` of an applied run as the frozen row states; none for a direct session. Subscription logins only (the Claude subscription; `codex login status` a ChatGPT login), no API key, no Fable model. **Usage limit:** no new run starts once a run meets one, and the check is reported; a run cut by one counts as not passed and is listed with the reason. The Claude seven-day window read 0.90 at FT-1 stage A's end, the coordinator's reserve, until 2026-12-16 09:00 PST, and both Claude Opus arms draw on it: L3 starts only on the coordinator's word. **Stage A beside L3:** the read-out quotes FT-1 stage A's runs of the same eight tasks by task beside L3's three arms (`~/ft1-work/results/readout.json`; pipeline 7, Sonnet alone 7, Haiku alone 6, Luna alone 6 of 8), as separate runs, never pooled with L3's. |
| 2026-12-10 | L3 design point, before launch. FT-1 stage A passed six of these eight tasks on all four of its arms, failed `4618696441` on all four, and separated arms on one (`b18207f951`). So an Opus-planned against Opus-alone difference here will very likely rest on zero to two tasks, and will very likely be inconclusive. The read-out's paired interval (exact, conditional on the tasks only one arm passed, scaled by their share of the eight): no such task gives no interval; one gives -0.119 to 0.125 (width 0.244); two the same way -0.171 to 0.25 (width 0.421); two against one -0.304 to 0.369 (width 0.673); five of five still includes zero (-0.028 to 0.625). It excludes zero only when at least six tasks separate the arms, all in one direction. Resolving a true difference of one task in eight (12.5 points) with no task going the other way needs 48 tasks; two in eight (25 points) needs 24; any task going the other way needs more. An inconclusive L3 is therefore not a null: the read-out gives each arm's count, the interval and these sizes. The plan that would resolve it is a larger family of comparable tasks with the all-pass and all-fail tasks screened out: at least 24 for a 25-point gap. |
| 2026-12-10 | L3 launch row, prepared; **not launched**. Kit on `pivot/plan-apply-l3` at `6e3c5c499` (from `main` `0722620df`): the read-out by task beside stage A, no interval without a separating task, stage A taken as stopped when its ledger ends in a stop or every started cell has settled (stage A's ledger: 103 lines, 32 starts, 32 settles), the FT-1 runtime pin moved to `b6de4f7bd8c7…`, the runtime stage A ran on (clean; scoring path `4822bee704a8…`, equal to its oracle record, checked 2026-12-10 at no spend). Rehearsed at no spend with the suite's stand-in CLIs on `30b990b4ca` (claims under `l3r`, removed afterwards): `direct` launched once through its wrapper, completed and was scored by the hidden set (2 hidden failing on the unchanged seed); `opus` planned, was approved at draft 1, applied, resumed once and was scored as a failed run when the stand-in's answers ran out. Launch, on the coordinator's word only, from a worktree at `6e3c5c499` or a later commit that keeps these terms: `PLAN_APPLY_SPEND_AUTHORIZED=yes python experiments/plan_apply_check/run_l3.py live <records>` in a tmux session of its own, records under `.tmp/pitch-2026-12-09/plan-apply-l3/`; the smoke triple on `30b990b4ca` first, then the other 21 runs. A row naming the commit, the time and the window reading is written at launch. |
| 2026-12-10 | **L3 revision, proposed, not approved** (the coordinator's rulings to retarget L3: audit the T1 and T2 packages, run the oracle check, drop the Haiku-planned arm, then size and price again; implementer of the L3 kit; 0 provider calls, USD 0). **Arms:** two. `opus` is a plan written by `claude-opus-5-5` high and applied with worker `claude-sonnet-5-5` high and reviewer `gpt-6-luna` high. `direct` is `claude-opus-5-5` high alone, one session per task. The Haiku-planned arm is dropped: the question is whether an Opus-written plan beats Opus alone, harness evolution's proposer experiment already compares strong and cheap authors without a quality measure, and the Claude window is the binding resource. **Families:** seed-set study 2's 22 kept tasks, and the 23 T1 and T2 check-withheld packages audited here. Nothing else the index routes to fits this kit: the first study is closed and ran the in-tree form; the long-horizon and MLE-bench families use other harnesses. **Screen rule, stated before it was applied:** a task leaves the set when existing valid records of its check-withheld package hold at least one run at Sonnet level or above, and every valid run of it, whatever its arm, passed the hidden set, or every one failed it. A void or invalid run does not count; records of another package form do not count; no new call is made. **Applied to study 2:** FT-1 stage A removes `12ea8483f0`, `c68c574e64`, `30b990b4ca`, `47fa3b42f9`, `23c53f56f7` and `3523bab32e` (all passed) and `4618696441` (all failed); `b18207f951` stays (Sonnet-level arms passed, cheap arms failed); study 2's probe has no valid run (its one pair, on `8dbd13c7b8`, is void and was never hidden-checked). **Applied to T1 and T2:** no record of their check-withheld form exists, so the screen removes none. **Audit of the T1 and T2 packages:** study 2's own procedure, on copies under `experiments/plan_apply_check/l3/` (`l3_tasks.py`); study 2's files are not written. Task 6: one node per test function, run on all 23 (`hidden_sets.json`, 3 to 196 nodes a package). Task 7: every fail-to-pass node was judged by hand against F1 to F6 (65 nodes; `l3/audit.py`, verdict and reason for each). Task 8: a new statement per kept package (the commit message, one sentence per fit check, the existing tests). Review: a review subagent of this session (Opus 5.5, a development subagent, not an experiment call, no provider spend) that had not audited read every node and statement against the sources. It disputed one node (abb3d5e92c's second, F4) and four statements (f7822614a6 had the root containment reversed; d3f83ef4c4 and abb3d5e92c understated or overstated their tests; db209a27f3 left out its rule name). The auditor accepted all five and revised them; on re-read the reviewer agreed with every verdict and statement (`l3/review.json`). No package was changed to make it pass. Dropped for fewer than two fit checks: `2aaf1ecc8e` (1: its unit test pins a fallback the reference chose, F5), `e1b500dcb9` (0: a function the fix adds, F1), `9f46516eae` (1: the lowered IR shape, F2), `cc4f804136` (0: a runtime-plan field the fix adds, F5), `0877dcf095` (0: a private method, F1), `0549625e53` (0: a private helper, F1) and `c48d8fcc06` (1: private methods and message wording). Kept: 16, all with a clean leak audit, all stable under the anchors (three of three, scoring path `4822bee704a8…`, `l3/anchor_stability.json`), and verified (`l3_tasks verify`: the fitness rows, the hidden lists, the visible checks, the statements' S3 and S5). Two had their visible check replaced by the first fit one and their `withheld/` rebuilt as the builder builds it: `b931b7b827` and `7d719eed79`. **Oracle check** (FT-1's procedure: twice, the reference passes every hidden node and the untouched seed fails exactly its recorded nodes): all 14 study-2 candidates not checked before, and all 16 kept T1 and T2 packages, passed (`l3/oracle.json`). **Task list (31, `l3/tasks.json`):** `b18207f951` (the smoke), `8dbd13c7b8`, `b4dd0caf18`, `658374e119`, `bb9f34adf6`, `f4378f6036`, `586d66242d`, `fd107dae29`, `2138361feb`, `5581e78b2a`, `53f2778113`, `d1d4172d72`, `c9527756fe`, `02a0067be4`, `4da856acda`, then the 16 T1 and T2 packages in rank order: `53e7ea6a0d`, `3442aef203`, `194ad866a1`, `7d719eed79`, `db209a27f3`, `f7822614a6`, `4ca7a0fbf7`, `e0e53c4dda`, `0e8d6f1e10`, `ef68af8963`, `d3f83ef4c4`, `b931b7b827`, `f57104af2a`, `3f5008fcaf`, `abb3d5e92c`, `4a287cbdb5` (each its `-withheld` package). **Size (the kit's interval):** the interval excludes zero exactly when the Clopper-Pearson lower bound on the tasks only one arm passed exceeds one half, whatever the number of tasks: 6 of 6 in one direction, 9 of 10, 12 of 15, 15 of 20, 21 of 30. Separating rates measured so far: FT-1 stage A, pipeline against Sonnet alone (the closest analogue of a plan against one agent), 0 of 8; Sonnet-level arms against cheap arms, 1 of 8, the one task the screen keeps; the study-2 probe, none (no valid pair). So the rate s for Opus-planned against Opus alone is not measured, and the power is given across s. **Power at 31 tasks** (exact binomial; s = the separating rate): for a 25-point difference, 0.82 at s = 0.25 (no task goes the other way), 0.55 at s = 0.375, 0.43 at s = 0.5; for a 15-point difference, 0.32 at s = 0.15, 0.18 at s = 0.375, 0.15 at s = 0.5. 80% power needs 31, 49 and 67 pairs for 25 points, and 52, 138 and 185 for 15 points, at those rates. **Cheapest routes to a conclusive result,** at the same price per pair: (a) more runs per task, with each run of an arm paired with one of the other arm. Two runs per task give 62 pairs, enough for 25 points up to s of about 0.45. It costs no preparation, but it speaks only for these 31 tasks, and a second run of a task both arms always pass adds only a concordant pair. (b) more tasks, mined from later history as study 2's Task 11 describes, then audited and oracle-checked as here. This costs preparation time and no spend, and it generalizes further. Either way the per-pair cost is the same. A second run decided after seeing the first round's interval would need its stopping rule declared in advance; the coordinator chooses. **Price (priced USD a task, point estimate):** Opus planning USD 0.14 (L1c, USD 2.2014 for 16 plans; L2, USD 0.10); the applied run USD 0.70 (stage A's pipeline, USD 0.67 for two Sonnet calls a task, plus Luna's USD 0.03); one direct Opus session USD 0.83 (twice stage A's Sonnet-alone USD 0.417, at Opus's prices of twice Sonnet's). Both arms: USD 1.67 a task, USD 52 for 31 tasks. The high case is USD 5.30 a task, USD 164 in all (study 2's void Sonnet session on `8dbd13c7b8`, USD 1.40, at Opus prices for the direct session, and as the applied run's cost). These figures come from FT-1's eight T3 tasks; the T1 and T2 changes are smaller and may cost less. **Caps proposed (set in `run_l3.py`):** at most 62 planning calls (2 a task; L1c needed 17 for 16 plans), 372 agent steps (12 a run, 31 applied runs), 31 direct Opus sessions (one a task, a launch ledger capped at 1), priced USD 170 for L3 in all; `--max-cost-usd` 3 a planning and an applied run, 8 a direct session; no retry; one resume of an applied run as the frozen row states. **Claude window:** stage A moved the seven-day window from 0.78 to 0.90 while spending USD 9.02 priced on Claude, with other sessions drawing on it too: at most about 1.3 points of window per priced Claude dollar. L3's Claude share is USD 1.64 a task, USD 51 for 31 tasks: about 0.65 of a fresh window at that rate, more if Opus weighs more per priced dollar (not measured). **Read-out:** unchanged except for the task set: the per-arm table, the per-run table, stage A's runs quoted by task beside L3's arms (eight of the 31; never pooled), the Opus-planned against Opus-alone pairing with its exact paired interval (inconclusive when it includes zero; undefined when no task separates the arms) and priced cost, the incidents and the detection-not-prevention statement. **Launch:** only after approval, and after the 2026-12-16 09:00 PST reset or the coordinator's word. Claude is held from the first call: the operator reads the window before the first call and starts only below the coordinator's reserve, and the launch row records that reading; the kit's own usage-limit test sees only its own calls. |
| 2026-12-10 | **L3 revision approved** (the coordinator, for the owner to reverse; the operator records the terms before any result exists). **Arms:** two, Opus-planned and Opus alone, one run per task, on the set frozen at 2026-12-15 20:00 PST, launched after 2026-12-16 09:00 PST. **Caps, scaled per task:** at most 2 planning calls, 12 agent steps (one applied run) and 1 direct Opus session a task, and priced USD 170 for 31 tasks scaled per task (USD 5.48 a task): 62 calls, 372 steps, 31 sessions and USD 170 at 31 tasks; at N tasks 2N, 12N, N and 5.48 N, rounded down. **Claude window:** read before the first call; launch only below 0.20; the 0.90 stop stands (no new run starts at or above it); Claude is held from the first call (the operator's reading, since the kit's own usage-limit test sees only its own calls). **No second round under this approval:** one run per task and arm, as the kit runs it (no retry, one resume of an applied run as the frozen row states). No further run of any task is made under this approval whatever the first round shows, declared here before any result exists. **The set grows before the reset at zero spend:** study 2's Task 11 mining step (`l3_tasks.py mine`) on the history after the miner's tip up to `main` `4c162f169`, then Task 6 (re-hide), Task 7 and 8 (the hand audit and statements, re-read by an independent reviewer who is not the auditor), Task 9 (leak audit, anchors) and FT-1's oracle check, exactly as for the T1 and T2 packages. Tasks fully qualified by the freeze join; the rest wait. **Scanner, for tasks whose base already holds the seed-set packages** (bases after the kit): the relative package paths (`seed_set/tasks`, `hidden_tests.txt`) are hits only where the seeded tree holds no packages, since such a tree holds other tasks' packages, never the task's own. The absolute paths of the main checkout, FT-1's runtime and work directory and the staged withheld test, and the task's fix commit (whose prefix names its package), stay hits everywhere. **Launch row, written before the first call:** this approval, the runtime commit (a commit on `main`, after `main` is merged into `pivot/plan-apply-l3` and the coordinator merges it), the window reading, and the frozen task list with its sha256. |
| 2026-12-10 | **L3's launch needs the coordinator's explicit word** (the coordinator, after the owner made seed selection the main line). The approved terms stand, but nothing launches automatically at 2026-12-16 09:00 PST: seed selection may take the fresh Claude window first. The task family built here (the 31 tasks and the mined ones) is now first of all the seed-selection family (plan on `pivot/seed-select`). Mining, the audit and the oracle check continue as approved, to the 2026-12-15 20:00 PST freeze. Each qualified task carries study 2's artifacts: the check-withheld package with its audited statement as `intent.txt` and the start of `task.txt`, its fitness row (`l3/fitness.json`), hidden set, leak audit, anchor and oracle records. The existing arm results per task are in `l3/arm_results.json` (FT-1 stage A for eight tasks, study 2's void probe pair; nothing else exists). |
| 2026-12-10 | **L3 task family: mining extended to fix-worded later T1 and T2 candidates** (the coordinator's ruling; zero spend, no provider call) | This goes beyond study 2's Task 11 as written, which mines later T3 (fix-worded) and T4 candidates only; the reason is seed-selection power (the family stood at 46 of the 52 aimed for after Task 11's first round: 31 tasks and 15 of its 18 admitted packages kept by the audit). Pool: commits after the miner's tip `4a9dd007` up to the first round's tip `4c162f169e5f`, absent from study 2's list and from the first round, of T1 or T2 size and fix-worded: 121 candidates (57 T1, 64 T2). Same procedure as the first round (`l3_tasks mine --tiers T1,T2`: screening, five-run oracle in both forms, leak audit, rank-order admission), with the source-file share cap now counting the first round's admitted tasks; its screening record is `l3/mined_screening_t1_t2.json`. Each admitted package then goes through the same qualification: re-hide, hand audit, the independent review, fitness, leak audit, three anchors, the oracle check and verify. Tasks fully qualified by 2026-12-15 20:00 PST join the frozen set; the rest wait. The audit's new F5 reading (an error code the fix adds and the commit message does not name fails F5; a code the message names, or an existing one, does not) is approved by the coordinator as stated and goes to the reviewer for an explicit check, whose agreement is recorded in `l3/review.json`. |
| 2026-12-10 | **Order at the reset and a second freeze** (the coordinator) | Seed selection takes the fresh Claude window first. L3 launches only after the seed plan's search stage (S6), or on the coordinator's word, and never on its own at 2026-12-16 09:00 PST. Mining and qualification continue toward the 2026-12-15 20:00 PST freeze. A second freeze at 2026-12-22 20:00 PST takes the tasks qualified after the first; each freeze records its task list and digest. The seed plan reads this family: the task list is `experiments/plan_apply_check/l3/tasks.json`, the packages are under `experiments/plan_apply_check/l3/tasks/`, and the records sit beside them in `l3/` (`fitness.json`, `review.json`, `hidden_sets.json`, `leak_audit.json`, `anchor_stability.json`, `oracle.json`, `arm_results.json`, `mined.jsonl`). |
| 2026-12-11 | L3 remains held | The [research decision](../superpowers/specs/2026-12-11-orc-research-direction-design.md#which-experiments-to-defer) defers the seed study's screen and search. This supersedes the ordering at the reset. L3 still needs the coordinator's explicit launch decision. Its task inventories and caps are unchanged. No experiment model used, 0 provider calls, USD 0. |
