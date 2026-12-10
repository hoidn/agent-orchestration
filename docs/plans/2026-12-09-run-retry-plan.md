# Retry Inside A Run: Implementation Plan

**Status: Tasks 1, 2, 3 and 5 are built with stand-ins (see the [ledger](#ledger)); retries are off unless
`--max-retries` is given.** It plans the contracts RT1 to RT16 of the [design](../design/run_retry.md). Not built,
and waiting for the owner's [decisions](../design/run_retry.md#owner-decisions): Task 4 (RT14) and Task 6 (the
default; [User-Input Conditions](#user-input-conditions)). It is a plan, not a contract and not copy-safe
guidance. Behavior is owned by `specs/` and by
[evaluated execution](../design/workflow_lisp_evaluated_execution.md). Written from the code at
`816f05e76` and from ten stand-in probes recorded in the design; no provider was called. No task
makes a provider call: every run uses stand-ins on a closed `PATH`.

**Goal:** a run whose provider call fails transiently finishes without a person: the runtime
starts the call's next attempt itself, within a stated bound, under the spend cap, and shows it on
every surface; a call that finished is no longer failed for the children it left.

**Approach:** one small module that decides whether and when to retry; two loops that call it
(the serial effect path and the parallel item's worker); one optional key on the `failed` row for
readers; one rule in the provider executor. The flags `--max-retries` and `--retry-delay` are
read from Task 1 on, `--max-retries` defaulting to `0`, so every task merges alone without
changing what an unchanged command line does; the default changes in the last task. What this
makes harder is listed in the [design](../design/run_retry.md#what-this-makes-harder-later).

**Size:** six tasks, about five working days for one implementer.

**Not in this plan:** the design's [non-goals](../design/run_retry.md#non-goals): a wait at a
usage limit, a per-call keyword, retry of agent turns, phased calls, run references and commands,
a correction turn for composed calls, a stall restart, jitter, pricing of a cut-off attempt.

**Roadmap position.** Not a phase of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md). It needs the owner's
selection, like the run-visibility line.

## Rules For Every Task

- No provider spend. A test that launches a provider uses the stand-in kit
  (`tests/stand_in_kit.py`) or a stand-in of its own on `closed_path(...)` from
  `tests/agent_session_shims.py`.
- The failing test is written and seen to fail before the change. Each task ends in one commit
  made with pathspecs; no `git stash`; any pytest basetemp is created with `mkdir -m 700`.
- Run from the worktree root with `PYTHONPATH=$PWD` (the editable install on this machine points
  at another checkout).
- The spec text of a task lands in the same commit as its code.
- Function complexity stays at 12 or less. `prepare_effect`, `finish_effect` and
  `_update_effect_row` (`workflow/evaluated/`) and `_run_bound_controlled_invocation`
  (`providers/executor.py`) are already above it: new logic goes into helpers and adds no branch
  to them.
- No file under `orchestrator/workflow_lisp/`, `orchestrator/contracts/` or `orchestrator/py/`
  is edited. A task that finds it must edit one stops ([Terminal Blocker Conditions](#terminal-blocker-conditions)).
- Named invariants, each with a test that would fail if it broke: a program's digest and each
  attempt's `input_digest` do not depend on the flags; one memo attempt is one external dispatch;
  the cap's check precedes every `started`; attempt files are created exclusively and never
  rewritten; the outcome of a launch under a caller's control (agent turns, phased calls) does
  not change.
- A test never sleeps for a guessed time. One that needs the run inside a wait passes a long
  `--retry-delay` and watches the journal for the `failed` row; every other test passes
  `--retry-delay 0`.
- No test asserts prompt text. Console assertions are limited to the terminal-line formats
  `specs/cli.md` fixes.
- Every task's kit tests drive the public command line (`python -m orchestrator`), which is its
  end-to-end check; Tasks 1 and 6 name one more.
- Run `pytest --collect-only -q` on every module a task adds tests to, and
  `python scripts/check_doc_links.py` on every `.md` file it changes.

## Points Settled From The Code

Each was read in the code or run with a stand-in; the probe numbers are the design's.

| Point | Decision | Evidence |
| --- | --- | --- |
| Whether a second `prepare_effect` in one process numbers the next attempt | It does, with no change to the reducer: `started n+1` after `failed n` reduces, the view publishes and the reporter prints | Probe 5: a loop around `prepare_effect` and `_start_and_perform_effect` in `runtime._execute_effect` |
| Whether `resume` is correct for a run killed between the attempts | Yes, with today's `resume`: the journal `started 1`, `failed 1` and no terminal continues at attempt 2 | Probe 6 |
| Where a parallel item's loop goes | In `parallel._Worker.__call__`: after a durable failure `_finish` removes the identity from `active`, so a second `prepare` request is admitted | Probe 8 |
| Which thread decides | The one that publishes. The decision reads the memo (the cap) and `/proc`, so in a map it is made in the coordinator's `_finish`, never in the worker thread, which only waits | `ParallelCoordinator._service`; `memo_reducer._LAST` is process state used from one thread |
| How the loop learns of the decision | The decision is made before the `failed` row is appended and written into it as `retry_at` (Task 5); until then, and for the loop, it travels as an attribute on the failure's exception, which the Future hands to the worker unchanged | `finish_effect` re-raises the attempt's exception; `_service` replies with the same object |
| How a wait ends on a signal | On the main thread a signal raises inside `time.sleep` (exit 130, one `resume` line). A worker waits on an event the coordinator sets in `_stop` | Probe 10; `ParallelCoordinator._stop`, `parallel_map` |
| Where the policy is carried | Two fields on `RunAuthority`, `max_retries: int = 0` and `retry_delay_ms: int = 30000`, set in `_execute_reported` beside `spend_cap_usd`; "never stored, not authority" | `orchestrator/workflow/evaluated/authority.py`; `orchestrator/cli/commands/evaluated.py` |
| What a child run gets | The fields' defaults: a run-reference child builds its own authority, so it never retries | `orchestrator/workflow/run_ref/evaluated_child.py`, `child.py` |
| Whether the cap needs new code | No. A retry passes `check_spend_cap` in `prepare_effect` like any attempt; the decision calls the same function once more to avoid scheduling a retry the cap would refuse | Probe 4; `spend_cap.py` |
| Whether the kit can count launches | Yes: every launch appends a line to `kit/argvs-<name>.jsonl` | `tests/stand_in_kit.py` |
| Which existing tests state today's behavior and change | `tests/test_workflow_evaluated_providers.py::test_public_provider_failure_keeps_one_attempt_and_complete_streams` (passes `--max-retries 4`, expects one request); the rows of `tests/test_provider_execution.py::test_owned_group_cleanup_settles_all_provider_paths` for a launch without a control whose leader exits early and whose child stays in the group | Read |
| Which existing tests must not change | `tests/test_provider_execution_control.py` (the control's own record of a lingering group), `tests/test_agent_session_transport.py` (an agent turn's lingering grandchild is refused) | RT14, point 5 |
| Whether the cleanup rule can be told from the other boundary failures | Yes: the boundary's error is the lingering-group message only when no signal error, no unproved cancellation and no I/O error is present. Task 4 makes that one boolean on the boundary instead of a string comparison | Probe 9; `_proof_error_locked` in `orchestrator/providers/control.py` |
| Whether the old `RetryPolicy` is used | No importer in the tree | `grep` over `orchestrator/`, `tests/`, `experiments/` |

## Files Changed

- New: `orchestrator/workflow/evaluated/retry.py` (the decision, the delay, the wait),
  `tests/test_run_retry.py`.
- Modified: `orchestrator/workflow/evaluated/` `runtime.py`, `parallel.py`, `authority.py`,
  `memo_reducer.py`, `views.py`, `providers.py`; `orchestrator/providers/` `control.py`,
  `executor.py`; `orchestrator/cli/` `main.py`, `progress.py`, `commands/evaluated.py`,
  `commands/resume.py`; `orchestrator/observability/report.py`; `orchestrator/dashboard/`
  (the step row's status text); `tests/stand_in_kit.py` and the tests named per task; the
  experiment launchers of Task 6.
- Deleted: `orchestrator/exec/retry.py`.
- Documents: the files of the design's [Spec Impact](../design/run_retry.md#spec-impact).

## Tasks

| Task | Days | Failing test first | Selector | Change |
| --- | --- | --- | --- | --- |
| 1. One call, tried again (RT1, RT2, RT3, RT8, RT12, RT15) | 1 | `test_a_call_that_fails_once_completes_without_a_person` | `pytest -q tests/test_run_retry.py tests/test_stand_in_kit.py tests/test_workflow_evaluated_providers.py tests/test_cli_defaults_and_help.py` | Kit mode `fail_first:<k>`; the two flags read; the serial loop; `retry.py` with class, code, budget and delay |
| 2. What is never retried (RT4, RT6, RT7, RT9, RT13) | 0.5 | `test_never_retried` (one row per line of RT4's table) | `pytest -q tests/test_run_retry.py tests/test_workflow_evaluated_spend_cap.py` | The remaining conditions of the decision |
| 3. Parallel maps and interrupts (RT10, RT11) | 0.75 | `test_a_map_item_is_retried_while_its_siblings_run` | `pytest -q tests/test_run_retry.py tests/test_provider_call_processes.py` | The worker's loop; the wait that ends with the run |
| 4. A finished call and its children (RT14) | 0.75 | `test_a_call_that_leaves_a_child_commits_and_the_child_is_ended` | `pytest -q tests/test_run_retry.py tests/test_provider_execution.py tests/test_provider_execution_control.py tests/test_agent_session_transport.py tests/test_stand_in_kit.py` | The boundary fact; the executor's rule; `process-cleanup.json` |
| 5. `retry_at` and the surfaces (RT16) | 1 | `test_a_failed_row_may_carry_retry_at` | `pytest -q tests/test_run_retry.py tests/test_workflow_evaluated_memo.py tests/test_workflow_evaluated_views.py tests/test_cli_run_output.py tests/test_cli_report_command.py tests/test_workflow_evaluated_monitor.py tests/test_workflow_evaluated_dashboard.py` | The row's key; the view; the `retry` line; `report`, dashboard |
| 6. Defaults, launchers, documents (RT8, the authored form) | 1 | `test_run_help_lists_the_retry_flags_with_their_defaults` | `pytest -q tests/test_cli_defaults_and_help.py tests/test_run_retry.py tests/test_workflow_python_cli.py` and the launchers' own modules | The default; `--max-retries 0` in launchers; guides, matrix, indexes; delete the dead policy |

### Task 1: One call, tried again

The thinnest slice. At its end a stand-in that fails once and then succeeds gives a run that
completes without a person, a journal with two attempts of one effect, and a correct `resume`
after a kill between the attempts.

- **Kit.** `fail_first:<k>` in `tests/stand_in_kit.py`: each of the first `k` launches of a call
  prints one stderr line and exits 3; later launches behave as `ok`. The launch number is read
  from the call's `kit/argvs-<name>.jsonl`. `Kit.launches(name)` returns the number of lines. A
  kit test holds the mode.
- **Tests** (`tests/test_run_retry.py`, the kit's serial call in `fail_first:1`, its map items
  `ok`, `--no-chat`):
  1. `test_a_call_that_fails_once_completes_without_a_person`: `run --max-retries 1
     --retry-delay 0` exits 0; `Kit.launches("serial") == 2`.
  2. `test_the_journal_shows_two_attempts_of_one_effect`: the rows of the serial call's identity
     are `started 1`, `failed 1`, `started 2`, `committed 2`; the only `terminal` row is the
     completed one; both attempt directories exist and the first is untouched after the second
     starts.
  3. `test_resume_of_a_run_killed_between_the_attempts_starts_the_next_attempt`: `--max-retries 1
     --retry-delay 600000`; when the journal holds `failed 1`, SIGKILL the run; `resume` exits 0
     with the rows of test 2 and two launches.
  4. `test_retries_used_up_end_the_run_as_today`: mode `fail`, `--max-retries 2 --retry-delay 0`:
     exit 1, three `started` and three `failed` rows, one failed terminal with the last attempt's
     code, one `resume` line.
  5. `test_max_retries_zero_makes_one_attempt`: one launch, the journal of today.
  6. `test_the_digests_do_not_depend_on_the_flags`: two runs of one source, `--max-retries 0` and
     `3`: equal `program_digest` in `run.json` and equal `input_digest` in each first `started`
     row.
  7. `test_a_run_failed_without_retries_is_resumed_with_them`: mode `fail_first:2`; `run
     --max-retries 0` exits 1 after one launch; `resume --max-retries 1 --retry-delay 0` exits 0
     after two more, with the rows `started 1`, `failed 1`, a failed terminal, `started 2`,
     `failed 2`, `started 3`, `committed 3`.
  8. Unit: `retry.delay_ms` for `(30000, 1..3)`, `(30000, 6)` (the ten-minute ceiling),
     `(900000, 2)` (a base above the ceiling stays the base) and `(0, 1)`.
  9. Changed: `test_public_provider_failure_keeps_one_attempt_and_complete_streams` passes
     `--max-retries 0`, which keeps its meaning (one attempt, one dispatch).
- **Code.**
  - `retry.py`: `TRANSIENT = {"provider_exit_nonzero", "provider_timeout"}`;
    `delay_ms(base_ms, k)`; `retry_time(attempt, error, used) -> float | None` (class `provider`,
    code in `TRANSIENT`, `used < max_retries`); `wait_until(when, stop=None) -> bool`.
  - `runtime._start_and_perform_effect` asks `retry_time` before it calls `finish_effect` with
    the error and marks the exception; `_execute_effect` becomes the loop of probe 5.
  - `RunAuthority.max_retries` and `retry_delay_ms`; `_execute_reported`,
    `run_evaluated_workflow`, `resume_evaluated_workflow` and `resume_workflow` pass them.
  - `orchestrator/cli/main.py`: both flags leave `HIDDEN_RUN_FLAGS`, take a non-negative integer
    (a parser type like `usd`), default `0` and `30000`, with help text. A value of `0` or less
    reaching the runtime from the SDK means no retry.
- **Spec.** `specs/cli.md` (the flags, the "does not read" paragraph, a "Retry" item with the
  default written as `0`); evaluated execution §8.2 and its evidence row "Dispatch accounting".
- **End to end.** The kit through `python -m orchestrator run` and `report`, as tests 1 and 3.

### Task 2: What is never retried

- **Tests.** `test_never_retried`, parametrized, against `retry.retry_time` with a prepared
  attempt built from a real attempt directory: each contract code; `provider_preparation_failed`;
  `provider_exit_nonzero` with error type `provider_process_cleanup_failed`; a node with
  `repeat: never`; each class other than `provider`; an attempt directory holding
  `interactive.json`; one whose `messages/` holds a message; `used == max_retries`. End to end
  with the kit, `--max-retries 2 --retry-delay 0`, one launch and today's journal in each:
  `test_a_missing_result_is_not_retried` (mode `missing`);
  `test_a_capped_run_does_not_retry_an_attempt_without_usage` (on the fixtures of
  `tests/test_workflow_evaluated_spend_cap.py`, whose stand-in reports priced usage: a launch
  that exits non-zero without a usage event under `--max-cost-usd` ends in a failed terminal, not
  in a refusal after a wait), and its twin for a failed attempt that left no `usage.json` at all
  (the retry is scheduled and the cap refuses at the next `started`: the design's RT12, last
  row);
  `test_no_retry_beside_a_live_process_of_the_failed_attempt` (a new kit mode: start a child in
  its own session that keeps the result locator, then exit 3);
  `test_a_command_failure_is_not_retried` (a command step that exits 1).
- **Code.** `retry_time` gains its conditions, one line each: `repeat`, the cleanup error type,
  `attended(attempt_files)`, `attempt_processes(run_id, [attempt directory])` (a live pid, or
  `None`, means no retry), and `check_spend_cap` (a `SpendCapRefusal` means no retry).
- **Spec.** `specs/providers.md`, a new section "Retry inside a run" with the classification
  table.

### Task 3: Parallel maps and interrupts

- **Tests.** `test_a_map_item_is_retried_while_its_siblings_run` (item 1 `fail_first:1`, items 0 and
  2 `block`: the journal shows item 1's `committed 2` while the siblings are pending; then
  release; exit 0); `test_an_item_out_of_retries_fails_the_map_after_its_siblings_commit`;
  `test_ctrl_c_during_a_wait_exits_130_with_one_resume_line` (serial, `--retry-delay 600000`);
  `test_ctrl_c_during_a_wait_in_a_map_does_not_wait_for_the_delay` (the process exits within
  seconds); `test_resume_after_an_interrupted_wait_starts_the_next_attempt`.
- **Code.** `_Worker.__call__` loops as probe 8 did; the decision moves into
  `ParallelCoordinator._finish` (it reads the memo); the coordinator owns a `threading.Event`
  set in `_stop`, and the worker waits on it. The serial wait stays a sleep on the main thread.
- **Spec.** evaluated execution §11 (one paragraph); `specs/cli.md`, Diagnostics (a wait ends
  like a call).

### Task 4: A finished call and its children

Independent of Tasks 2, 3 and 5. It waits for
[owner decision 2](../design/run_retry.md#owner-decisions).

- **Kit.** `leave_child`: as `ok`, then start a child that inherits stdout and stderr and sleeps,
  record its pid in `kit/child-<name>` and exit 0. `leave_child_fail`: the same, exit 3.
- **Tests.** `test_a_call_that_leaves_a_child_commits_and_the_child_is_ended` (exit 0, one
  attempt per effect, the recorded pid is not alive when the run exits, `process-cleanup.json`
  in the attempt directory);
  `test_a_failing_leader_keeps_its_own_exit_status` (`exit_info` is `{exit_code: 3, error: null}`
  and, under `--max-retries 1`, the call is retried); in
  `test_owned_group_cleanup_settles_all_provider_paths`, the rows without a control and without
  `escape_group` whose leader exits `0` or `7` now expect that status and no error, the child
  reaped and the group empty; the `escape_group` rows and the `controlled` rows keep their
  expectations. `tests/test_provider_execution_control.py` and
  `tests/test_agent_session_transport.py` pass unchanged.
- **Code.** `_ProviderExecutionBoundary` gains one boolean: every completeness condition holds
  but the leader left a group, which is now empty. In `_run_bound_controlled_invocation` the
  boundary-failure block moves into a helper; for a launch without a control and with that
  boolean the natural result is returned, carrying the fact. `providers._launch_once` writes
  `process-cleanup.json` and the `[provider_children_ended]` line.
- **Spec.** `specs/providers.md`, Timeouts; `specs/state.md`, attempt directories; run visibility
  P1; the checkpoint controller's leftover table.

### Task 5: `retry_at` and the surfaces

- **Tests.** The reducer admits a `failed` row with a finite `retry_at` and refuses a string or
  `NaN` (`tests/test_workflow_evaluated_memo.py`); the row is written with the key exactly when a
  retry was admitted, in a serial step and in a map; the view's step row has `retry_at` while the
  run is `running` and lacks it once the run is interrupted (kill inside a wait); the console
  prints `retry   <identity>  attempt 2 in <duration>` after the `failed` block, also under
  `--quiet`; `report` and the dashboard's step row read `failed, retry at <time>`; a monitor scan
  during a wait emits no event; a non-refusal error after a retried failure still gets its
  pointer line.
- **Code.** `memo_reducer.failed` (the optional key); `_fail_started_effect` and `finish_effect`
  take `retry_at` as a keyword, with no new branch in `finish_effect`; `views` (a helper that adds
  the key to the row and one that drops it when the run is not `running`);
  `TerminalReporter._record` (the `retry` line; `_failure_shown` only for a `failed` row without
  the key); `report.py`; the dashboard's step row.
- **Spec.** `specs/state.md` (the `failed` row, the view's rows); `specs/cli.md` (terminal
  lines); `specs/observability.md`; `specs/versioning.md` (forward-only journals; the entry under
  "Run-time corrections without a new target").

### Task 6: Defaults, launchers, documents

It waits for [owner decision 1](../design/run_retry.md#owner-decisions). With "off", the default
stays `0` and the launcher edits are dropped; the rest stands.

- **Tests.** `run --help`, `py run --help` and `resume --help` list both flags with their
  defaults; a bare `run` parses to `2` and `30000`; `-1` and `x` are usage errors (exit `2`);
  `orchestrator.py.run(..., max_retries=0)` reaches the runtime as `0`; each launcher that builds
  an `orchestrator run` or `resume` command line (`experiments/compare/repos.py`,
  `experiments/long_horizon_seed/demo.py`, `experiments/mutants/check.py`,
  `experiments/orc_gp_example/evolve.py`, and any other the task finds by reading every match of
  `"orchestrator"` followed by `"run"` or `"resume"` under `experiments/` and `scripts/`) has a
  test that its line carries `--max-retries 0`.
- **Code.** The defaults; the launchers; `orchestrator/exec/retry.py` deleted. A kit that the
  ledger of its own plan records as frozen is not edited: it is listed in this plan's ledger with
  the runtime commit it is pinned to.
- **Documents.** The [lifecycle guide](../runtime_execution_lifecycle.md) (a failed call is tried
  again, then the run stops; the timeout bounds an attempt), the
  [monitoring guide](../workflow_monitoring.md), a row of the
  [capability matrix](../capability_status_matrix.md), entries in [docs/index.md](../index.md)
  and the [design index](../design/README.md), the README's sentence on failures, the design's
  status line and, under decision 1, the `AGENTS.md` line the owner words.
- **End to end.** The whole kit through the public command line: `compile`, `run` with one item
  in `fail_first:1` and one in `leave_child`, `report`, one dashboard page; then the same with
  `--max-retries 0`, where the first item fails the map as today.

## Order And Dependencies

```text
T1 → T2 → T3 → T5 → T6
T4: after T1 (it shares the kit and the test module), beside T2, T3 and T5, before T6
```

Tasks 2, 3 and 5 edit `retry.py`, `runtime.py` and `parallel.py` and run in sequence. Task 4
edits the provider executor and its control and can be done by a second implementer, if there is
one, without a conflict outside `tests/stand_in_kit.py` and `tests/test_run_retry.py`.

## Verification

Per task: its selector, then `pytest -q -n 16 --dist=worksteal --sample 10`. A task merges to
`main` on those, its end-to-end check where it names one, the link check of its documents and an
independent review by a reviewer who wrote none of it.

**The review's focus.** (1) No digest or input part reads the policy (Task 1, test 6). (2) Every
attempt's `started` is preceded by the cap's check, and the decision does not schedule what the
cap would refuse. (3) Nothing reads the memo or `/proc` from a worker thread. (4) A launch under
a caller's control returns exactly what it returned before Task 4. (5) Branch counts of the four
oversized functions did not grow, and each new function is at 12 or less. (6) No test sleeps for
a guessed time.

**The generated differential against `main` is not owed.** `AGENTS.md` asks for it on compiler
changes, and no file under `orchestrator/workflow_lisp/`, `orchestrator/contracts/` or
`orchestrator/py/` is edited. The equivalent evidence that no identity moved is produced once,
before Task 6 merges: `scripts/invariants/inv.sh <base> OUT/base` and
`scripts/invariants/inv.sh <tip> OUT/tip`, then `cmp OUT/base/digests.json OUT/tip/digests.json`
and the comparison of `compile.json` given in `scripts/invariants/README.md`. A review finding
that a task edited one of those directories reverses this, and the differential is then run.

When Task 6 is merged the plan is a finished line of work: the whole suite runs once
(`pytest -q -n 16 --dist=worksteal`, in tmux), and failures are compared with a run on the base
before they are blamed on the change.

## User-Input Conditions

- **Acceptance of the design.** No task starts without it.
- **Decision 1** (on or off by default, and the numbers). Tasks 1 to 5 do not depend on it; Task
  6 waits for it. Under "on", the owner words the `AGENTS.md` line.
- **Decision 2** (RT14 reverses a spec sentence). Task 4 waits for it. Under "no", Task 4 is
  dropped, and the cleanup error type stays in RT4's never-retried row.
- **Decision 3** (a wrong answer of a composed call). The plan proceeds on "never retried"
  unless told otherwise; one blind retry would be one more code set and one more bound in Task 2.
- **Decision 4** (a usage limit). Nothing here waits for it; it selects or leaves a later slice.
- **Decision 5** (timeouts). The plan proceeds on "retried"; "never" removes one code from
  `TRANSIENT`.
- A frozen experiment kit that would need `--max-retries 0`: the owner or the coordinating
  session decides whether its freeze is reopened; this plan does not edit it.

## Terminal Blocker Conditions

- Task 1: the journal of RT1 cannot be produced without a change to the reducer's state or to a
  digest. Stop; the design returns to its author. (Probe 5 says it can.)
- Task 2: none of its own. One case is expected and is not a blocker: a failed attempt that has
  no `usage.json` at all is still in flight when the decision is made, so the cap's check passes
  there and refuses at the next `started` instead (`spent` in `orchestrator/providers/usage.py`
  skips an in-flight attempt without the file). The run then stops as the design's RT12
  describes for a wait that ends in a refusal. A test holds it. A way for a capped run to start
  an attempt the cap cannot meter would be a blocker.
- Task 3: a waiting worker cannot be made to end with the run within the time an interrupt takes
  today. Maps then ship without retry (an item fails as today), the serial path keeps it, and
  the design is amended.
- Task 4: the rule changes the outcome of any launch under a caller's control, or cannot be told
  from a cleanup that failed. Task 4 stops and returns to design; the other tasks proceed.
- Task 5: a recorded run fixture or a reader refuses a journal with `retry_at` in a way the
  forward-only rule does not cover. Stop.
- Any task: a named invariant cannot be kept, or a file of the three compiler directories must
  be edited. Stop and return to design. No test is disabled or weakened to pass.

## Not Verified While Planning

- The day figures are estimates from the size of the two scratch patches (about 15 lines each)
  and of the neighbouring changes; nothing was built.
- The interruptible wait in a worker, the decision inside `_finish`, `retry_at` in the reducer
  and the view, and the detection of an attended attempt were read, not run.
- Task 4's rule ran as a patch on one path (a metered call with closed input). The stream,
  observed, session and transport rows of the executor test decide the rest.
- That every launcher is found by the search Task 6 names. The four listed were found by their
  `--no-chat`.
- That the REPL's `:run` passes the two options. Task 6's first step reads its route.

## Ledger

| Date | Entry | Decision | Authority |
| --- | --- | --- | --- |
| 2026-12-09 | Branch brought up to `main` (`3d5872947`) by the merge `702f5044c`. `main`'s "has no effect" line for `--max-retries` and `--retry-delay`, its two tests and its `specs/cli.md` sentence are replaced in Task 1 by the flags' real behavior | Merge, not rebase | Coordinator's brief |
| 2026-12-09 | Task 1 built (`f53a75829`): `retry.py` (class, code, budget, delay, wait), the serial loop in `runtime._execute_effect`, `RunAuthority.max_retries` and `retry_delay_ms`, both flags read (parser type `count`, defaults `0` and `30000`, no longer hidden), kit mode `fail_first:<k>` and `Kit.launches`. Test 6 compares two runs under one fixed run id, since every prompt names its result path, which holds the run id. Selector: 239 passed | Defaults stay `0`; help text names no default (Task 6) | Plan Task 1 |
| 2026-12-09 | Task 2 built (`bf9338a74`, test fix `86149e20d`): `repeat: never`, the cleanup error type, an attended attempt (`interactive.json`, a message in `messages/`, or a `messages/` that cannot be listed), a live process of the attempt and the cap's check end retry; kit mode `fail_escaped`, usage stand-in modes `fail_bare` and `fail_unrecorded`. Selector: 179 passed | The "no `usage.json`" case is scheduled and refused at the next `started`, as the plan expects | Plan Task 2 |
| 2026-12-09 | Task 3 built (`0e839f2ba`): the worker's loop in `parallel._Worker.__call__`, the decision in `ParallelCoordinator._finish`, the coordinator's `stopping` event set in `_stop`. The parallel interrupt, marked not verified in the design, holds: SIGINT during an item's 600 s wait exits 130 with one `resume` line in about 0.3 s, also with a sibling still running. Selector: 86 passed | No blocker | Plan Task 3 |
| 2026-12-09 | Task 5 built (`d11dd4f9a`): optional `retry_at` on `failed` (reducer checks a finite number), written by `_fail_started_effect`; the view's `retry_at` while the run is `running`; the `retry` console line (also under `--quiet`; `_failure_shown` only for a row without the key); `report`'s `failed, retry at <time>`; the dashboard row's `retry at <time>`. `monitor` needed no change: a waiting step is `failed`, not `running`, so it has no `last_output_at` and is never `STALLED`. Selector: 273 passed | `activity.txt` gets no line, as RT16 says | Plan Task 5 |
| 2026-12-09 | Verification after Task 5: the evaluated-runtime modules and the retry, kit, CLI, report, monitor, two-turn, interactive and provider-execution modules, 4,399 passed and 4 failed under load (two interactive-turn rows, two monitor FIFO rows with a 5 s subprocess deadline), all 6 parametrizations passing alone. Kit differential with `--max-retries 0`, one fixed run id, branch against `main` `3d5872947`: exit, stdout, journal (each identity's rows in order), `run.json`, `state.json` and the run's file list equal apart from clock fields, in three cases (all succeed, a map item fails, the serial call fails). `scripts/invariants/inv.sh` on `3d5872947` and `195fea4a0`: `digests.json` (`91b92f17…`) and `compile.json` (`c825f4ed…`, 694 sources; the 7 under `workflows/examples/`, 6 of which build) byte-identical. Sampled suite, seed 415520: 2,828 passed, 104 skipped | Tasks 4 and 6 not started (owner decisions 1 and 2) | Coordinator's brief |
| 2026-12-09 | Review round 1 ("ready after fixes"). F1 `5d6ecc768`: a retry decision that raises (`OSError`, `ValueError`, `OverflowError`, `TypeError`) is no retry, logged `[retry_undecided]`; the failure and a map's siblings are recorded as without retry. F2 `757fb8fdd`: a `messages/` that cannot be opened counts as attended. F3 `7f6b4b9ba`: `--retry-delay` 0 to 86,400,000 and `--max-retries` 0 to 100 (a call that always fails with a delay of 0 ends), usage errors beyond; the SDK's values are held to the same bounds; the reducer reads `retry_at` from 0 to 253,402,300,799 (a time the readers can show). F4 `c9fc3f009`: the view drops a `retry_at` once a later row shows its invocation gone (a terminal, an invalidation, an accepted edit, a `started` over a pending attempt) or carries a later time. F5 `716dda949`: end-to-end tests for a two-turn contract failure, a `:continue-session` call, an operator message, a close marker alone, an authority read back from a run root; each caught its mutation. F6 `f3f8a01e5`: the design's status, RT12's row for an error during the wait, the bounds, the review's questions for the owner. Smaller `8dc293bd5`: readable retry times, one default constant, the `--chat` fallback limit stated. Zero-retries differential against `main` `3d5872947`: equal in all three cases. Module set: 4,968 passed, 4 failed under load, all passing alone. Sampled suite, seed 234161: 2,829 passed, 104 skipped, 1 failed (`test_hold_before_the_task_is_taken_holds_the_start_grace_and_a_release_starts_it_again[codex]`, a timing assertion of an interactive hold that also fails on `main` run alone, 1 of 5 there) | The order of F1: decide before the row (the row carries `retry_at`), catching what a decision can raise | Coordinator's revision brief |
| 2026-12-09 | Review round 2, independent ("merge after two small fixes"), the last round before the merge. Fixed: a `max_retries` of NaN from a library caller defeated the bound of 100 (`retry.retry_time` now tests `not used < bound`, so NaN retries nothing; one test); this plan's status line. Recorded as known limits, not fixed: the retry decision catches four exception classes, and a failure of another class inside it would lose the failed row as before F1 (no real path found that raises one); a map item's announced retry can be refused by the spend cap with no line until `resume` prints `[spend_cap_reached]`; `[retry_undecided]` is hidden under `--quiet`, as `[effect_rerun]` is; `views._retry_times` is at complexity 13 by radon's count (12 by ruff's); the capability matrix row and the guides belong to Task 6. Held: kills and signals during a wait, resume under other flags, the cap between attempts, what is never retried, no stale `retry_at`, and equality with `main` without the flag in four further cases | No provider call |
