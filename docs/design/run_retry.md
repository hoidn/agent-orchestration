# Retry Inside A Run

**What this page is.** The design for trying a failed provider call again inside the run that
made it: which failures are tried again and which never, where the policy is given and what its
defaults are, what a retry does to the journal, the workspace, the spend cap and a parallel map,
and what the console, `report`, the dashboard and `monitor` show. It also decides one defect of
process cleanup that fails a call which had finished
([RT14](#rt14-a-finished-call-is-not-failed-for-its-children)).

**Status.** `Proposed, not accepted` (2026-12-09). Built with stand-ins, on the branch of its
[plan](../plans/2026-12-09-run-retry-plan.md) (Tasks 1, 2, 3 and 5): RT1 to RT13, RT15 and RT16.
`--max-retries` and `--retry-delay` are read, and `--max-retries` defaults to `0`, so a run
retries only when the flag is given ([CLI](../../specs/cli.md#evaluated-execution-target-235),
"Retry"). Not built, and waiting for the owner: RT14 (Task 4, [decision 2](#owner-decisions))
and the default of RT8 (Task 6, decision 1). Not observed against a real CLI's failure. This
page is not copy-safe guidance; the command lines in it are probes against stand-ins.

**What it owns and what it consumes.** It owns the contracts RT1 to RT16 below. It consumes, and
does not change: effect identity, the memo's record kinds, attempt numbering and `resume` of
[evaluated execution](workflow_lisp_evaluated_execution.md) (§6 to §8); the launch sequence of
[two-turn delivery](provider_two_turn_contract_delivery.md); the recovery of agent turns
([Agent Sessions](workflow_lisp_agent_sessions.md)) and of
[phased delivery](workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration); the
spend cap ([CLI](../../specs/cli.md#evaluated-execution-target-235), "Spend cap"); and P1 to P3
of [run visibility](run_operator_visibility.md#processes-and-interruption). It amends one
sentence of evaluated execution §8.2 and one paragraph of
[Providers](../../specs/providers.md), Timeouts; [Spec Impact](#spec-impact) lists every text
that changes. Each spec edit lands in the same change as its code.

**Evidence that asks for it.** The owner's log of 32 runs over two days (a working note, not in
the repository) has 23 stops: 13 interruptions and 10 failed calls. Of the 10, 9 were recorded as
a non-zero exit of the provider's process and 1 wrote no result. Of the 9, 4 are one event in
which one vendor's CLI failed in four runs within 28 seconds, and 1 is a call failed as
`provider_process_cleanup_failed` after it had written its result and complete usage, which was
then run again (5 min 44 s). A reviewer found that `--max-retries` is accepted and does
nothing. The vendor's own orchestration feature retries a schema-invalid result up to five times,
restarts a stalled agent up to five times and waits out a usage limit
(<https://code.claude.com/docs/en/workflows.md>, read 2026-12-09). The log is one person's two
days: it shows that the stops happen, not how often.

## The Decision In Short

- **A retry is the next attempt of the same effect** (RT1). The invocation that saw the failure
  waits and then does what `resume` would do: the next ordinal, a new attempt directory, a new
  `started` row. No new record kind, no terminal between the attempts, no digest moved.
- **Only a failed launch is retried** (RT3): a `provider` effect whose attempt ended
  `provider_exit_nonzero` or `provider_timeout`. The runtime cannot tell an overloaded vendor
  from an expired login from a crash, so a non-zero exit is treated as transient and the bound
  keeps a wrong guess cheap (RT5).
- **A wrong answer is not retried** (RT4). A missing or invalid result means the call ran to its
  end and was paid for; running the whole task again blind is the wrong tool. The correction turn
  of `:delivery :two-turn` is the right one, and exists.
- **The policy is given per run, by two flags that become real** (RT2, RT8): `--max-retries N`
  (proposed default 2) and `--retry-delay MS` (proposed default 30000, doubling). Nothing is
  authored in the program, so an unchanged program keeps its digest and identities, and a run
  started under one value is resumed under another.
- **The spend cap still holds** (RT9): every attempt passes the cap's check before it starts. A
  capped run therefore retries seldom, because a launch that dies early reports no usage.
- **A usage limit is not waited out** (RT5). No recorded form of one exists for any of the three
  CLIs, so it gets the same bounded retries and then the run stops as it does today.
- **A person present decides** (RT6): an attempt someone typed into, or sent a message to, is
  never retried. Agent turns, phased calls, run references and commands keep their own rules
  (RT13).
- **A call that finished is not failed for the children it left** (RT14): the runtime ends them,
  as it does today, and then commits the valid result instead of failing the attempt.

Five points need the owner's word: [Owner Decisions](#owner-decisions).

## What Is True Today

Read in the code and run with stand-ins on 2026-12-09 at `816f05e76` (the branch point; `main`
at `ec632b13e` differs from it in documents only). No provider was called and no real run was
read.

| Fact | Where |
| --- | --- |
| A failed attempt appends `failed`, the exception leaves the evaluator, and the run appends a failed `terminal` and exits 1. "Retryable failures still stop this run; resume reserves the next ordinal" | `finish_effect` and `execute_pure_run` in `orchestrator/workflow/evaluated/runtime.py`; evaluated execution §8.2 |
| `resume` after a failed attempt starts the next ordinal in a new directory and logs `[effect_rerun] <identity> attempts=[1]`; a call that declares `repeat: never` is refused instead | `attempt_paths` and `_retry_baseline` in `attempts.py`; `prepare_effect` in `runtime.py`; evaluated execution §8.1 |
| The reducer admits `started n+1` directly after `failed n`; a terminal between them is not required | `_Reducer.started` in `memo_reducer.py`; probe 5 |
| `--max-retries` (parser default 1) and `--retry-delay` (default 1000) are parsed, hidden from help and never read. A test passes `--max-retries 4 --retry-delay 0` and asserts one request | `HIDDEN_RUN_FLAGS` in `orchestrator/cli/main.py`; `tests/test_workflow_evaluated_providers.py` (`test_public_provider_failure_keeps_one_attempt_and_complete_streams`); `specs/cli.md`; probe 1 |
| The retired runtime's policy class is still in the tree (`RetryPolicy.for_provider`: one retry on exit 1 or 124 after 1 s, the two flags' parser defaults) and nothing imports it | `orchestrator/exec/retry.py` |
| A failed launch is recorded as `provider_exit_nonzero` with `exit_info {exit_code, error}`, or `provider_timeout`. A stream that reports a vendor error and exits 1 records `{exit_code: 1, error: null}`: the vendor's words reach `activity.txt` (`Provider error: ...`) and the raw stream in `stdout.txt`, not the journal | `_provider_execution_failure` in `providers.py`; probe 3 |
| No code recognizes a usage limit, a rate limit or an authentication failure. A plain call that exits 0 without a result file is `provider_result_missing` whatever its stream says | `provider_result` in `providers.py`; `_finalize_session_result` in `orchestrator/providers/executor.py` ("the result file decides") |
| Correction of a wrong answer inside an attempt exists for two deliveries only: `:delivery :two-turn` (one more launch in the same session with the validator's message) and `:delivery :phased` (`:materialization-attempts`, 1 to 3 submissions, default 2, interactive `codex` template, not in a parallel map). A composed call has none. An agent turn has none, and `resume` refuses a turn whose last attempt closed `agent_turn_result_invalid` | `launch_two_turn` in `providers.py`; `form_registry.py`; `_check_pending_turn` in `effect_inputs.py` |
| Under `--max-cost-usd`, any earlier attempt whose `usage.json` is not complete and priced stops the next provider attempt with `spend_cap_unmetered` | `check_spend_cap` in `spend_cap.py`; probe 4 |
| In a parallel map an item's failure is durable at once, its siblings run to their end, and then the map fails | `ParallelCoordinator` and `_Worker` in `parallel.py`; probe 7 |
| A provider leader that exits by itself while its process group still holds a process has the group ended (SIGTERM, then SIGKILL) and is then failed: `provider_exit_nonzero`, error type `provider_process_cleanup_failed`, exit status 1 recorded in place of the leader's 0. The spec states the rule: "A natural leader exit with a residual owned group is rejected even when subsequent cleanup succeeds" | `record_leader_reaped` and `record_execution_boundary` in `orchestrator/providers/control.py`; `_run_bound_controlled_invocation` in `executor.py`; `specs/providers.md`, Timeouts; `tests/test_provider_execution.py` (`test_owned_group_cleanup_settles_all_provider_paths`); probe 2 |
| A script outside the runtime, `scripts/watch_workflow_usage_limit.sh` (734 lines), watches a tmux pane for limit wording, probes the vendor with a real call and sends `resume` | the script and `tests/test_watch_workflow_usage_limit.py` |

### Probes

The original 2.40 probe files were scratch and are removed. The following
2.41 version keeps the checked calls for a repeat with stand-ins. The files include one workflow, one
stand-in installed as `claude`, and a wrapper that runs the worktree's `orchestrator` in an empty
environment whose `PATH` holds the stand-in and no real CLI. `$S` is the scratch directory and
`$REPO` the checkout.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (let* ((first (provider-result providers.review :prompt prompts.base
                    :inputs (message) :model "stand-in" :effort "low" :returns Result))
           (second (provider-result providers.review :prompt prompts.base
                    :inputs (message) :model "stand-in" :effort "low" :returns Result)))
      second)))
```

`providers.json` binds `providers.review` to `claude_unrestricted_workspace`. The stand-in reads
stdin, counts its launches in `$KIT/launches` and takes its mode for launch `n` from
`$KIT/plan.json` (`{"1": "exit1"}`; the default is `ok`):

| Mode | What the stand-in does |
| --- | --- |
| `ok` | Prints a Claude-shaped stream (`system/init`, one `assistant` line, a `result` line with usage), writes `{"ok": true}` to `$ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, exits 0 |
| `exit1` | Prints one line to stderr, exits 1 |
| `overloaded` | Prints `system/init` and a `result` line with `is_error: true`, `api_error_status: 529`, `result: "API Error: overloaded"` (the fields a case of `tests/test_p2_smoke_kit.py` uses; not a recording), exits 1 |
| `missing` | As `ok` without the result file |
| `invalid` | As `ok` with `{"ok": "not-bool"}` |
| `leave_child` | As `ok`, then starts `python -c "import time; time.sleep(120)"`, which inherits stdout and stderr and stays in the call's process group, records the child's pid and exits 0 |

```sh
# $S/orc.sh
cd "$S/ws" && exec env -i HOME=$S/home KIT=$S/kit PATH=$S/bin:$PYBIN:/usr/bin:/bin \
  PYTHONPATH=$REPO PYTHONDONTWRITEBYTECODE=1 LANG=C.UTF-8 TERM=xterm python -B -m orchestrator "$@"
```

`$PYBIN` is the directory of the Python the repository runs under; none of `claude`, `codex`,
`agy`, `omp`, `pi` or `gemini` resolves from it, `/usr/bin` or `/bin` on the probing machine.

Attempt directories are shown as `<attempt-1>` and journal rows with the keys that matter. The
lines `using providers.json beside main.orc`, the `run` line and the stand-in's one word of
assistant text, which the console prints in front of the next line, are left out.

**Probe 1: the flags are accepted and do nothing; `resume` numbers the next attempt.**

```text
$ echo '{"1": "exit1"}' > $S/kit/plan.json
$ $S/orc.sh run main.orc --input-file inputs.json --no-chat --max-retries 4 --retry-delay 0
start   workflow:main::run / first  attempt 1
stand-in: transient failure
failed  workflow:main::run / first  attempt 1  [provider_exit_nonzero]
        stderr: <attempt-1>/stderr.txt
        | stand-in: transient failure
[provider_exit_nonzero] evaluated provider failed: 1
resume  cd $S/ws && python -m orchestrator resume 20261209T202550Z-7gqd0d
ended   failed  0:00:00  ...
exit=1                                   # one launch
$ $S/orc.sh resume 20261209T202550Z-7gqd0d --no-chat
start   workflow:main::run / first  attempt 2
[effect_rerun] workflow:main::run / first attempts=[1]
commit  workflow:main::run / first  attempt 2
start   workflow:main::run / second  attempt 1
commit  workflow:main::run / second  attempt 1
{"ok":true}
ended   completed  0:00:01  ...
```

The journal after both commands: `started first 1`, `failed first 1 provider_exit_nonzero`,
`terminal failed`, `started first 2`, `committed first 2`, `started second 1`,
`committed second 1`, `terminal completed`. The effect's directory holds `attempt-1` and
`attempt-2`.

**Probe 2: the cleanup case, reproduced.**

```text
$ echo '{"1": "leave_child"}' > $S/kit/plan.json
$ $S/orc.sh run main.orc --input-file inputs.json --no-chat
start   workflow:main::run / first  attempt 1
failed  workflow:main::run / first  attempt 1  [provider_exit_nonzero]
        stderr: <attempt-1>/stderr.txt
[provider_exit_nonzero] evaluated provider failed: {'type': 'provider_process_cleanup_failed',
  'message': 'provider leader exited while its owned process group was non-empty', 'context': {}}
resume  cd $S/ws && python -m orchestrator resume 20261209T202607Z-h4cz3b
ended   failed  0:00:00  ...
exit=1
```

Afterwards the child is gone (the runtime ended it), and the failed attempt holds a valid result
and complete usage:

```text
failed row:   {"code": "provider_exit_nonzero", "exit_info": {"exit_code": 1, "error": {"type":
              "provider_process_cleanup_failed", "message": "provider leader exited while its
              owned process group was non-empty", "context": {}}}}
result.json:  {"ok": true}
usage.json:   {"complete": true, "reported_cost_usd": 0.0, "rows": [{"model": "stand-in",
              "tokens": {"cache_read": 0, "cache_write": 0, "input": 1, "output": 1}}],
              "source": "result.modelUsage", "status": "reported", ...}
```

This is the owner's run `…zdbm0a` in small: the same message, a written result, `complete: true`.

**Probe 3: what three failures look like to the runtime.**

| Mode | `failed` row | `usage.json` | `activity.txt` |
| --- | --- | --- | --- |
| `overloaded` | `provider_exit_nonzero`, `exit_info {"exit_code": 1, "error": null}` | `{"status": "unknown", "reason": "no_usage_event"}` | `Provider error: API Error: overloaded` |
| `missing` | `provider_result_missing`, `exit_info {}` | reported, `complete: true` | `ok` |
| `invalid` | `provider_result_invalid`, `exit_info {}`, `violations [{"type": "invalid_bool", ...}]` | reported, `complete: true` | `ok` |

**Probe 4: the cap after a failed launch.** The same workflow with `:model "claude-haiku-5-5"`
(a priced model) in a second workspace, `$S/ws2`, and plan `{"1": "exit1"}`:

```text
$ $S/orc.sh run main.orc --input-file inputs.json --no-chat --quiet --max-cost-usd 5
failed  workflow:main::run / first  attempt 1  [provider_exit_nonzero]
...
$ cat <attempt-1>/usage.json
{"reason": "no_usage_event", "requested_model": "claude-haiku-5-5", "status": "unknown"}
$ $S/orc.sh resume <run id> --no-chat --quiet --max-cost-usd 5
[spend_cap_unmetered] 1 earlier provider attempt(s) were cut off or have no complete priced
  usage (first: effects/<sha>/attempt-1)
cause attempt_unmetered: an earlier attempt was cut off or has no complete priced usage, so the
  cap cannot be checked
to continue this run without a cap:
    cd $S/ws2 && python -m orchestrator resume <run id>
```

**Probe 5: the retry loop, as a scratch patch.** A wrapper replaced
`runtime._execute_effect` with a loop that calls `prepare_effect` again after a
`provider_exit_nonzero` (two retries, 0.5 s apart) and printed one line per retry; nothing else
was changed.

```text
$ $S/proto.sh run main.orc --input-file inputs.json --no-chat        # plan {"1": "exit1"}
start   workflow:main::run / first  attempt 1
failed  workflow:main::run / first  attempt 1  [provider_exit_nonzero]
retry   workflow:main::run / first  attempt 2 in 0.5s  [provider_exit_nonzero]
start   workflow:main::run / first  attempt 2
[effect_rerun] workflow:main::run / first attempts=[1]
commit  workflow:main::run / first  attempt 2
start   workflow:main::run / second  attempt 1
commit  workflow:main::run / second  attempt 1
{"ok":true}
ended   completed  0:00:01  ...
exit=0
```

Journal: `started first 1`, `failed first 1`, `started first 2`, `committed first 2`,
`started second 1`, `committed second 1`, `terminal completed`. The unpatched reducer, view
publication and reporter accepted it.

**Probe 6: killed between the attempts, then `resume`.** The same patch killed its own process
(SIGKILL) after printing the `retry` line. The journal held `started first 1`,
`failed first 1` and no terminal; `report` gave status `interrupted` and the step `failed`,
attempt 1. The unpatched `resume` then printed `start ... first attempt 2`,
`[effect_rerun] ... attempts=[1]` and ran to `ended completed`; three launches in all.

**Probe 7: a parallel map today.** Three items in their own directories, `:parallel 3`; item
`r[1]` in mode `exit1`, the others delayed 2 s: `failed ... par-map:r[1] / #1 attempt 1`, then
both siblings commit, then `[provider_exit_nonzero]`, the `resume` line and exit 1.

**Probe 8: a map item retried while its siblings run.** The patch of probe 5 applied to
`parallel._Worker.__call__` (a second `prepare` request after a durable failure); the console
from the first failure on:

```text
failed  workflow:main::run / par-map:r[1] / #1  attempt 1  [provider_exit_nonzero]
retry   workflow:main::run / par-map:r[1] / #1  attempt 2 in 0.5s  [provider_exit_nonzero]
start   workflow:main::run / par-map:r[1] / #1  attempt 2
[effect_rerun] workflow:main::run / par-map:r[1] / #1 attempts=[1]
commit  workflow:main::run / par-map:r[1] / #1  attempt 2
commit  workflow:main::run / par-map:r[0] / #1  attempt 1
commit  workflow:main::run / par-map:r[2] / #1  attempt 1
[{"ok":true},{"ok":true},{"ok":true}]
ended   completed  0:00:02  ...
```

**Probe 9: the cleanup rule, as a scratch patch.** A wrapper made
`ProviderExecutionControl.record_execution_boundary` return the boundary as a natural exit when
its only defect was the lingering group, the group was empty and the pipes were drained. With
plan `{"1": "leave_child"}`: `commit ... first attempt 1`, `ended completed`, exit 0; the child
was gone (SIGTERM was enough); the journal has one attempt per effect.

**Probe 10: Ctrl-C during the wait.** The patch of probe 5 with a 30 s wait; SIGINT sent to the
run during the wait: the `resume` line, `ended interrupted`, exit 130; one launch; the journal
ends with `failed first 1`.

## Contracts

Each contract names the plan task whose tests hold it.

### RT1. A retry is the next attempt of the same effect

When an attempt of a provider call fails and RT3 to RT9 admit a retry, the invocation that ran it
waits (RT8) and then starts the effect's next attempt itself, still holding the run's writer lock
and the workspace lock. The next attempt is made by the rule `resume` applies to a failed attempt
([evaluated execution §8.1](workflow_lisp_evaluated_execution.md#81-what-the-memo-decides), the
row "a `started` or `failed` attempt with no commit";
[§8.2](workflow_lisp_evaluated_execution.md#82-running-an-attempt), steps 1 to 5):

- the next ordinal for the identity, a new directory `effects/<digest>/attempt-<n+1>/` and a
  `started` row synchronized before the directory exists;
- every check a first attempt passes before `started`, made again (output slots, session source,
  two-turn capability, the spend cap, `must_not_repeat`), and the input resolved again, so a
  prompt file edited during the wait is read as `resume` would read it;
- the `[effect_rerun] <identity> attempts=[...]` line;
- no `terminal` row between the attempts and no new record kind.

The journal of a call that failed once and then committed is
`started 1`, `failed 1`, `started 2`, `committed 2`. One memo attempt stays one external
dispatch (for a two-turn call, its two or three launches): the executor never launches again
inside an attempt. Test: plan Task 1.

### RT2. The policy belongs to the invocation, and no digest moves

`--max-retries` and `--retry-delay` (RT8) are options of `run`, `py run` and `resume`, like
`--max-cost-usd` and `--chat`. They are not written to `run.json`, the closed program, a
`started` row or any input part. A program's `program_digest`, its effect identities and the
`input_digest` of every attempt are the same bytes under any values. A run started under one
value is resumed under another, and the `resume` line the runtime prints carries neither flag.

The budget counts the attempts of an effect that this invocation started. A `resume` begins
with the full budget whatever the journal holds: a person, or a script, chose to continue. A
run-reference child run is evaluated without the policy (RT13). Test: plan Task 1 (equal digests
under two values; a run failed under `--max-retries 0` and resumed under `2`).

### RT3. What is retried

Only effects of class `provider` are eligible, including
[native commands](../../specs/providers.md#native-provider-commands).
The `failed` row's code must be `provider_exit_nonzero` or `provider_timeout`.
These are failures of the launch itself. The CLI's process ended
non-zero, its stream ended in an error marker or failed its transport check, or it ran past
`:timeout-sec`. Test: plan Tasks 1 and 2.

### RT4. What is never retried

| Never retried | Why | What happens |
| --- | --- | --- |
| A refusal before `started` (`provider_timeout_nonpositive`, `provider_two_turn_unsupported`, a session-source refusal, an output-slot collision, an unreadable prompt source, `spend_cap_reached`, `spend_cap_unmetered`, `effect_input_diverged`) | No attempt exists; the cause is the program, its inputs or the invocation | As today: the refusal's line and its recovery lines |
| `provider_slash_unsupported` or `provider_slash_result_invalid` | Dispatch is unsupported or the coordinator cannot publish a verified reply | The attempt stands |
| `provider_preparation_failed` | Nothing was dispatched: a template or parameter error, or an `agy` fork step that failed | As today |
| A contract failure: `provider_result_missing`, `provider_result_invalid`, `provider_result_unreadable`, `provider_result_contract`, `provider_result_projection` | The call ran to its end and was paid in full; the agent answered wrongly. See below | As today |
| A call that declares it must not repeat (`repeat: never`: a `:continue-session` call) | A second attempt would append to a person's conversation twice; `resume` refuses it too (`lexical_restore_pending_effect_unsafe`) | As today |
| `provider_exit_nonzero` whose `exit_info.error.type` is `provider_process_cleanup_failed` | After RT14 this type means the runtime could not show that the call's processes ended | As today |
| An attempt a person took part in (RT6) | The person decides | As today |
| A failed attempt one of whose processes may be alive (RT7) | A retry must not run beside it | As today |
| Every other effect class: `command`, `provider_phased`, `agent`, `agent_turn`, `run_ref`, `request_input` (RT13) | Each has its own failure meaning or recovery | As today |
| A failure of the run's own records (`memo_*`, `view_write_failed`, `reserved_run_root_changed`, `effect_attempt_path_exists`, `effect_attempt_allocation_failed`) | The journal or the run root is in doubt | As today |

A code this table and RT3 do not name is never retried. A new failure code is therefore safe by
default and must be placed deliberately.

**A wrong answer and its correction.** Feeding the validator's message back to the agent is a
different thing from a blind retry, and it belongs to the call's delivery, which is part of the
program:

| Delivery | Correction inside the attempt | Not covered |
| --- | --- | --- |
| composed (the default) | None | Everything: a missing or invalid result fails the attempt |
| Native provider command | None | One terminal reply supplies the `String` |
| `:delivery :two-turn` | One launch in the same session with the validator's code and message, then the contract again | A result still invalid after it; an agent turn; `:continue-session` |
| `:delivery :phased` | Up to `:materialization-attempts` submissions (1 to 3, default 2) | Any template but the interactive `codex`; a parallel map |
| agent turn | None; `resume` refuses a turn that closed `agent_turn_result_invalid` | Everything |

This design adds no correction and no blind retry for a wrong answer. An author who wants a
wrong answer corrected writes `:delivery :two-turn` once, in the role procedure
([recipe](../lisp_workflow_drafting_guide.md#two-turn-contract-delivery)). A blind retry of a
composed call's wrong answer pays for the whole task again to fix what is usually one path or
one field, over the files the first attempt edited. Whether one blind retry should nevertheless
be the default for composed calls is [owner decision 3](#owner-decisions). Test: plan Task 2
(one row per line of the table).

### RT5. What cannot be classified, and the default

From a failed launch the runtime has: the exit status, whether the deadline passed, the bytes of
stderr and stdout, and for a transport stream whether it ended in an error marker, with the
vendor's text. It does not have: whether the vendor refused the request (an overload, a rate
limit, a usage limit, an expired login), whether the network failed, or whether the CLI crashed
after doing its work. Probe 3 shows a vendor error that the stream reports arriving in the
journal as `{exit_code: 1, error: null}`. The repository holds no table of exit statuses for
`claude`, `codex` or `agy` and no recording of any of these failures.

**Default: a non-zero exit and a timeout are transient** (RT3). The bound keeps a wrong guess
cheap. A permanent cause (a wrong flag, an expired login) fails again within seconds, `N` more
times, and the run stops as today about a minute and a half later. A call that fails after long
work repeats that work, exactly as a person's `resume` would.

**A usage limit is not recognized and not waited out.** How a subscription limit appears in an
attempt is recorded nowhere
([checkpoint controller §8](orc_search_checkpoint_controller.md#8-the-pause-at-a-usage-limit-and-two-options);
`specs/providers.md` lists the `agy` case as not observed). It is therefore one more non-zero
exit: retried `N` times over the waits of RT8, then the run stops with the `failed` block, which
shows the last ten lines of the attempt's `stderr.txt`, and the `resume` line; `activity.txt`
ends with the transport's `Provider error:` line when the stream carried one. A person continues
after the reset with `resume`. The vendor's feature does not wait either when it runs
non-interactively ("A run doesn't pause in non-interactive mode with `claude -p`"). Waiting for
a reset is a later slice that needs a recorded form first ([Non-Goals](#non-goals),
[owner decision 4](#owner-decisions)).

One known hole: a CLI that reports a vendor error and still exits 0 without a result lands in
`provider_result_missing` and is not retried. Whether any of the three CLIs does this is not
recorded.

### RT6. An attempt a person took part in is never retried

An attempt is attended when its directory holds `interactive.json` (its task turn ran in the
CLI's own terminal under `run --chat`:
[providers](../../specs/providers.md#interactive-task-turns-run---chat)) or its `messages/` holds
a message ([operator messages](dashboard_chat.md#operator-messages)), or cannot be opened or listed.
An interactive turn whose client did not take the task and that then ran headless keeps its
`interactive.json`, so it is not retried either: the cautious side. The person is present and
can type `resume`; a retry would repeat a turn they watched, in a new terminal, or drop what they
wrote. The rule reads the attempt, not the invocation: other calls of a `--chat` run are retried
as usual. Test: plan Task 2.

### RT7. The workspace: `resume`'s rule, and one condition more

The existing rule, which a retry follows unchanged
([evaluated execution §8.1 and §8.3](workflow_lisp_evaluated_execution.md#83-what-a-stop-leaves-and-what-resume-does)):

- The next attempt of a provider call runs in the same directory, over whatever the failed one
  left. Nothing is rolled back, removed or compared.
- An earlier attempt's directory is never removed or overwritten. The result path is the new
  attempt's own `result.json`, so a result file left by the failed attempt cannot be read as the
  new one's.
- Declared output files are validated as they are after the new attempt. A file the failed
  attempt left can satisfy it. This is true of `resume` today.
- A command's script-fix rule (§8.1, `closure`) concerns commands, which are not retried.

What must differ: `resume` is typed by a person after the fact; a retry happens with nobody
looking. So **a retry is not scheduled while a process of the failed attempt may be alive**.
Before the `failed` row is written the runtime applies the scan `resume` uses for a pending
attempt (run visibility P2, `attempt_processes`) to the failed attempt's directory. If a live
process carries the [attempt locator](../../specs/cli.md#resume-preflight-precedence),
or the platform cannot read process environments, the failure stands without a retry. The executor has already ended the call's own process group
on every failure path (P1); the scan finds a descendant that left the group. Test: plan Task 2.

### RT8. The bound and the delay

- **`--max-retries N`**: an integer from `0` to `100`: how many further attempts of one effect this
  invocation may start after its first. Proposed default `2`
  ([owner decision 1](#owner-decisions)). `0` turns retry off, and the run behaves as today.
- **`--retry-delay MS`**: an integer of milliseconds from `0` to `86400000` (a day): the wait before the first
  retry. Proposed default `30000`. The wait before retry `k` is
  `min(MS × 2^(k−1), max(MS, 600000))`: it doubles, and no single wait is longer than ten minutes
  unless `MS` itself is.
- **Total wait** for one effect in one invocation is the sum of its waits: 90 s with the defaults
  (30 s, then 60 s), and never more than `N × max(MS, 600 s)`.
- No randomness: the waits are a function of `N`, `MS` and `k`.
- The parser refuses any other value as a usage error (exit `2`). The bounds keep a call that
  always fails from looping without end and keep every `retry_at` a time the readers can show; the
  Python SDK's values are held to them.
- **`:timeout-sec`.** Each attempt gets the call's full timeout, as an attempt started by
  `resume` does (a two-turn attempt takes a new deadline). The worst case for one call with
  timeout `T` is `(N+1) × T` plus the total wait: `3T + 90 s` with the defaults. The timeout
  bounds an attempt, not the step; a guide must say so.
- During a wait the invocation holds the run lock and the workspace lock and no call is running.

The defaults are a judgment, not a measurement. The log cannot say how long the 28-second event
lasted: three of its four failures were first steps of runs a person launched one after another.
Two retries over 90 s pass a short fault and cost under two minutes when the cause is permanent.
Test: plan Tasks 1 and 6.

### RT9. The spend cap holds

Every attempt, the first or a retry, passes the existing `--max-cost-usd` check before its
`started` ([CLI](../../specs/cli.md#evaluated-execution-target-235), "Spend cap"), with every
earlier attempt of the run counted, failed ones included. In addition, a retry is scheduled only
if that check passes when the failure is recorded, with the failed attempt counted. (An attempt
that left no `usage.json` at all is still in flight at that moment and is caught at the next
`started` instead: RT12, last row.) So under a cap:

- a failed attempt whose `usage.json` is not complete and priced ends retry for the run (the
  check would refuse `spend_cap_unmetered`);
- spend at or over the cap ends it (`spend_cap_reached`).

In both cases the failure stands as today, with today's recovery lines. Probe 4 is the common
case: a launch that exits non-zero early reports no usage. **A capped run therefore retries
seldom.** The cap wins; this design does not weaken it and does not price a cut-off attempt.
Without a cap a retry can spend up to `N` more calls per effect, which is what the flag asks for.
Test: plan Task 2.

### RT10. Parallel maps

Each item's call is retried by the item's own worker, under its own budget, while its siblings
run. The wait is the item's: it blocks no running sibling and not the coordinator. An item that
waits keeps its slot of `:parallel`, so items still queued start later. The decision to retry and
the retry's rows are made and published by the map's coordinator, as every attempt's rows are
([evaluated execution §11](workflow_lisp_evaluated_execution.md#11-parallel-effects)), and its
console lines carry the item label. The map's outcome is decided as today, when every item has
ended: an item whose retries are used up fails the map after its siblings finish, and their
commits are kept for `resume`. A sibling's permanent failure does not stop an item's retry, for
the same reason a sibling's failure does not stop a running item today. When the coordinator is
stopping (an interrupt, a publication failure) no retry starts and every wait ends. Up to
`:parallel` items can wait and retry at the same moments; there is no jitter
([Non-Goals](#non-goals)). Test: plan Task 3.

### RT11. An interrupt during a wait

SIGINT, SIGTERM and SIGHUP during a wait end the run as they end it during a call
([CLI, Diagnostics](../../specs/cli.md#diagnostics); run visibility P3): exit `130`, `143` or
`129`, one `resume` line, no terminal row and no further attempt. A waiting worker of a parallel
map ends with the run; the exit does not wait for the delay. The journal ends with the `failed`
row. Test: plan Task 3 (probe 10 is the serial case).

### RT12. A stop, and what `resume` does

No state is kept outside the journal. An invocation's counter is lost with its process, and RT2
says that is right.

| The process stops | The journal holds | `resume` |
| --- | --- | --- |
| During attempt `n` | `started n`, pending | Today's rule: the P2 scan, then attempt `n+1` with `effect_rerun` |
| After `failed n`, during the wait | `failed n` with `retry_at`; no terminal | Attempt `n+1` at once, under a fresh budget; `retry_at` is not read (probe 6) |
| After `started n+1` | `started n+1`, pending | As the first row |
| After the last admitted attempt failed | `failed` without `retry_at`; `terminal failed` | Today's rule |
| A wait ended in a refusal before `started n+1` (the cap after a sibling spent) | `failed n` with `retry_at`; no terminal | The refusal's own recovery lines, as for any refusal today |
| A wait ended in another error before `started n+1` (a prompt file removed: `asset_file_read_failed`) | `failed n` with `retry_at`; a failed terminal with that error's code, as the same error writes today | Today's rule for that terminal |

Test: plan Tasks 1 and 3.

### RT13. Other effect classes and call shapes

| Shape | Rule |
| --- | --- |
| A composed call | RT3 |
| A two-turn call | The whole call is retried: a new attempt, a fresh session, the task turn again, then the contract and at most one correction, exactly as `resume` reruns it ([two-turn D5](provider_two_turn_contract_delivery.md#d5-crash-kill-and-resume)). A transient failure of any of its launches is retried; a result still invalid after the correction is a contract failure and is not. Re-sending only the contract stays that design's later slice |
| A `:fork-session` call | Retried: the fork is made again from the source session, which no attempt changes |
| A `:continue-session` call | Never (RT4) |
| An interactive task turn; an open-input call that was sent a message | Never (RT6) |
| An agent turn | Never. A turn appends to a native session and has its own recovery from its receipt and the native store; evaluated execution §8.1 says "never the generic retry rule" |
| A phased provider call | Never. Its submissions, cleanup and proof are its coordinator's |
| A run reference | Never; and its child run is evaluated without the policy, so the child's calls are not retried either |
| A command | Never. A command's non-zero exit is its answer; the script-fix rule of §8.1 is unchanged |
| A host-input request | It has no failing attempt |

Test: plan Task 2.

### RT14. A finished call is not failed for its children

For a provider launch that runs without a caller's execution control (every launch of an
ordinary provider call and of a two-turn call):

1. When the leader exits by itself and its process group still holds processes, the runtime ends
   them: SIGTERM, then SIGKILL after the grace. This is P1 and does not change.
2. When the group is then empty, the leader was reaped and the output pipes are drained, the
   launch's outcome is the leader's own. Exit 0 goes on to result validation as any exit 0 does.
   A non-zero exit is `provider_exit_nonzero` with the leader's own status and no cleanup error,
   so RT3 applies to it.
3. The attempt directory gets `process-cleanup.json`
   (`{"ended_after_leader_exit": true, "sigkill": <bool>}`), beside `usage.json` and like
   `result-repair.json`: a view, in no digest. The console gets one line,
   `[provider_children_ended] <identity>`. The memo row is the ordinary one.
4. It stays a failure, `provider_exit_nonzero` with error type `provider_process_cleanup_failed`,
   when the group cannot be shown empty, a signal fails, or a pipe is still held after the
   bounded join (a descendant that left the group). The runtime then cannot say the call's
   processes ended, and RT4 forbids a retry.
5. A launch under a caller's control (an agent turn, a phased call) keeps today's rule: its
   natural-exit proof belongs to its owner.

This reverses one sentence of [Providers](../../specs/providers.md), Timeouts ("A natural leader
exit with a residual owned group is rejected even when subsequent cleanup succeeds") for
launches without a control; it is [owner decision 2](#owner-decisions). The reason: rejecting
protects nothing that running the call again does not also lose. Once the group is empty nothing
of the call can write, and validation of the result and the declared files happens after that.
Rejecting costs a whole paid call, and the agent that left a child once is as likely to leave it
again. Keeping the children alive and committing, as a command step does, was rejected: P1 says
a provider call's processes end with the call, and a living child can edit the workspace under
later steps. Test: plan Task 4 (probes 2 and 9).

### RT15. When retry ends, the failure stands as today

When the budget is used up, RT4 to RT9 do not admit a retry, or the decision cannot be made (an
attempt directory, the journal or a usage file that cannot be read), nothing differs from today: the
`failed` row has no `retry_at`, the failed terminal carries that attempt's code and message, the
exit status is `1` and the `resume` line is printed once. Test: plan Task 1.

### RT16. What is recorded for readers, and what each surface shows

**The journal.** A `failed` row gains one optional key, `retry_at`: a finite number, the Unix
time before which the invocation that wrote the row will not start the next attempt. It is
present exactly when a retry was admitted at the failure. It is a note for readers: the reducer
checks its type and keeps no state from it, and `resume` does not read it (RT12). It is needed
because a `failed` item in a running parallel map already exists today while its siblings
finish, so a reader cannot otherwise tell "will be tried again at 01:02" from "the map is about
to fail". It follows the precedent of `closure`
([versioning](../../specs/versioning.md), "Evaluated journals are read forward only"): a build
that predates it answers `memo_inconsistent` for a journal that holds it, and journals without
it reduce as before.

| Surface | A retried call |
| --- | --- |
| Console (stderr) | The `failed` block as today, then `retry   <identity>  attempt <n+1> in <duration>`, a view of the `failed` row's `retry_at`; both print under `--quiet` too, as the block does today. When the wait ends: `start   <identity>  attempt <n+1>` (not under `--quiet`) and the `[effect_rerun]` line. No `resume` line and no `ended` line until the run ends. Inside a map the provider's lines carry the item label as today |
| `state.json` and the read model | The step's row is its latest attempt, as today: status `failed` with `error`, plus `retry_at` (ISO time) while the run's status is `running`; then `running` with `attempt: n+1`; then the outcome. The run's status stays `running` during a wait |
| `report` | In the steps table the status cell reads `failed, retry at <time>` during a wait. Afterwards the row is the new attempt's; the step's detail shows `attempt: <n>` and `usage: ... attempts <n>`, which already sum every attempt (probe 1) |
| Dashboard | The same text on the step's row; the run stays among the running ones, not under attention; each attempt's files stay reachable as they are after a `resume` today |
| `monitor` | No event for a failure that is retried: the run's status does not change. `FAILED` when the terminal is failed, as today. `STALLED` is unchanged: no attempt runs during a wait, so none is reported quiet |
| `activity.txt`, `stdout.txt`, `stderr.txt`, `usage.json` | One set per attempt, unchanged. The failed attempt's files end where its stream ended; the next attempt's begin empty. No line about the retry is written into an attempt's files: they are evidence of the attempt |

A failure that was retried must not change how a later, unrelated error is reported: today the
reporter skips the pointer line of a non-refusal error once any `failed` block was shown, on the
ground that the block already named the failing step. Test: plan Task 5.

## Classification

The whole rule in one table. "Transient" is the only class that is retried.

| Class | What the runtime sees | Policy |
| --- | --- | --- |
| Transient | `provider_exit_nonzero` (any exit status; a stream ending in an error marker; a transport failure) and `provider_timeout`, on a `provider` effect | The next attempt after a wait, at most `--max-retries` times (RT3, RT8) |
| Contract | `provider_result_missing`, `provider_result_invalid`, `provider_result_unreadable`, `provider_result_contract`, `provider_result_projection` | Never blind. Corrected inside the attempt where the delivery has a correction: two-turn once, phased up to `:materialization-attempts` (RT4) |
| Permanent | Every refusal before `started`; `provider_preparation_failed`; a `repeat: never` call; cleanup that could not be shown complete; an attended attempt; every other effect class; failures of the run's own records | Never (RT4, RT6, RT13) |
| Usage limit | Not distinguishable: arrives as `provider_exit_nonzero`, or as `provider_result_missing` if the CLI exits 0 | No wait. The transient policy, then the run stops as today, its `failed` block showing the attempt's last stderr lines (RT5) |
| Unclassifiable | A non-zero exit or a timeout says nothing about its cause | Default: transient (RT5) |

## The Authored Form And Its Defaults

Nothing is authored in the program. The policy is two options of the invocation:

```sh
orchestrator run main.orc                               # proposed default: 2 retries, 30 s then 60 s
orchestrator run main.orc --max-retries 0               # today's behavior; what an experiment launcher passes
orchestrator run main.orc --max-retries 5 --retry-delay 60000
orchestrator resume RUN_ID --max-retries 1
```

- Both flags leave the hidden list, appear in `--help` of `run`, `py run` and `resume`, and are
  read. The Python SDK's `orchestrator.py.run()` already accepts every parser option as a
  keyword (its docstring names `max_retries=2` as an example): `max_retries` and `retry_delay`
  become real there too. The REPL's `:run` takes whatever its route passes from the same parser.
- **The hidden flags are made real, not removed.** They exist on every runtime version, so a
  launcher can pass `--max-retries 0` to old and new runtimes alike; removing them would break
  command lines that pass them, and inventing new names would leave two spellings for one idea.
  Their unit stays milliseconds, as `specs/cli.md` already writes it. Their parser defaults
  change from the retired runtime's (1 and 1000, never read) to the ones accepted here.
- **Not per call.** A `:retries` keyword on `provider-result` is not added. A transient failure
  is a property of the environment a run executes in (the vendor's service, the network), not of
  the program. A keyword would also enter the call's `policy` input part, so changing a count
  would be a source edit that moves the call's `input_digest` and makes `resume` ask for
  acceptance; and it needs the parser, the typechecker, the closed program, its checker, the
  form registry, the Python frontend and the language server. No use asks for
  different counts per call yet. The one per-call fact that matters, "this call must not run
  twice", is already declared (`repeat: never`) and obeyed (RT4).
- **Experiments.** A launcher whose command lines must launch what was calibrated passes
  `--max-retries 0`, as it passes `--no-chat`. A kit pinned to a frozen runtime is unaffected
  until it is frozen again on a runtime that has this change.
- The dead `RetryPolicy` of `orchestrator/exec/retry.py` is deleted, so the tree has one retry
  policy.

## Owner Decisions

1. **On by default, or off.** Recommended: on, `--max-retries 2`, `--retry-delay 30000`. A fix
   that must be asked for does not help the run that dies at 1 a.m. The cost: every experiment
   launcher must pass `--max-retries 0`, and `AGENTS.md` needs a line saying so beside the
   `--no-chat` practice; a kit that forgets it spends more calls than its plan counts. If the
   answer is "off", everything else here stands and the default is `0`.
2. **RT14 reverses a sentence of `specs/providers.md`.** Recommended: yes, for launches without a
   caller's control only.
3. **A wrong answer of a composed call.** Recommended: never retried blind; the author uses
   `:delivery :two-turn`. The alternative is one blind retry for the contract class, which might
   have passed the one `provider_result_missing` stop of the log at the price of a second whole
   call.
4. **A usage limit.** Recommended: no wait until a form is recorded for each CLI. The owner
   decides who records it (the long-horizon recordings are named as the source in the checkpoint
   controller design) and whether `scripts/watch_workflow_usage_limit.sh` is kept meanwhile.
5. **Timeouts.** Recommended: retried like a non-zero exit, because a timeout in practice is a
   hung launch. The alternative, never, keeps a step's worst case at `T` instead of `(N+1) × T`.

### Open questions from the review

Observations of the independent review of Tasks 1, 2, 3 and 5, put to the owner as questions; none
is ruled here.

- With retries on, a hidden leftover process (one that cleared its environment, so the scan of RT7
  cannot see it), a call that wrote a valid result and then exited non-zero, and a CLI someone
  killed by hand are all relaunched with nobody looking. Should any of them stand instead?
- A two-turn call whose contract launch fails reruns its whole task turn (RT13). Is that the cost
  the owner accepts until re-sending only the contract is built?
- Under a spend cap a launch that fails early reports no usage, so it is almost never retried
  (RT9). Should a capped run retry such a failure, which needs a price for a cut-off attempt?
- A task turn that always uses its whole `:timeout-sec` repeats up to `N` times, so the step's
  worst case is `(N+1) × T` plus the waits (RT8, decision 5). Is that acceptable as a default?
- A build older than this change reads any run that retried (a `failed` row with `retry_at`) as
  `memo_inconsistent`. Is forward-only reading acceptable for such runs?

## What This Makes Harder Later

- A `failed` row no longer means the run is about to stop. Every reader that treats a failed
  step as the run's end must look at the terminal, and a journal with `retry_at` is refused by
  an older build.
- The policy is per invocation. A later per-call keyword needs a precedence rule against the
  flag, and must stay out of the `policy` input part or it moves digests.
- Calls and effects no longer count the same within one invocation. A readout that assumes one
  launch per effect per invocation must count attempts, and an experiment that forgets
  `--max-retries 0` spends more than its plan.
- A step's worst-case duration is no longer its `:timeout-sec`.
- An invocation can be quiet for minutes while it holds the workspace lock. A second `run` in
  the workspace is refused for longer, and a wrapper that polls for a dead run sees a live, quiet
  process.
- The transient class is two codes. Each new provider failure code is "never" until someone
  places it.
- A usage-limit wait added later is a second kind of wait that should not consume the retry
  budget. `retry_at` can carry it; the budget of RT2 would need a second counter and the wait a
  ceiling of hours, not minutes.
- Children ended after the leader's exit are no longer a failure, so a CLI regression that
  leaves children behind shows only in `process-cleanup.json` and one console line.
- If two-turn's later slice (re-sending only the contract) is built, a retry of a two-turn call
  should prefer it, and the order of the two has to be designed then.
- A capped run that should survive transient failures needs a way to price or bound a cut-off
  attempt. RT9 keeps the cap strict instead.

## Non-Goals

- Waiting for a usage limit to reset, and any recognition of limit wording.
- A per-call or per-role retry keyword; a workflow-wide default in the module header.
- Retry of agent turns, phased calls, run references and the calls of their child runs, and
  commands.
- A correction turn for composed calls, more than one correction for two-turn calls, or
  re-sending only the contract after a crash.
- Restarting a call because it is silent. `:timeout-sec` bounds a call and `monitor` reports a
  stall; acting on silence needs per-CLI knowledge of a long tool run.
- Jitter, a run-wide ceiling on the number of retries, and a different bound per failure code.
- Pricing a cut-off attempt so that a capped run can retry.
- A change to `scripts/watch_workflow_usage_limit.sh`. It keeps working from outside the run.
- Rolling the workspace back between attempts.
- Any claim about how often retries succeed. No real provider was called.

## Spec Impact

No source form is admitted or refused, no target is added, and no program digest, effect
identity or input part moves. `specs/versioning.md` gets an entry because a journal row gains an
optional key and a run-time rule changes, not because any identity does.

| File | Section | Change |
| --- | --- | --- |
| `specs/cli.md` | "Debugging and recovery flags"; "Extended CLI Options" | `--max-retries` and `--retry-delay`: meaning, defaults, bounds; no longer listed as unread |
| `specs/cli.md` | Evaluated execution: the paragraph "The route does not read ..." | Remove the two flags from it; add a "Retry" item beside "Spend cap" stating RT1 to RT3, RT8, RT9 and RT15 |
| `specs/cli.md` | "Terminal lines of `run` and `resume`" | The `retry` line; no `resume` or `ended` line after a failure that is retried |
| `specs/cli.md` | Diagnostics | An interrupt during a wait (RT11) |
| `specs/providers.md` | New section "Retry inside a run" | RT3 to RT7, RT13 and the classification table |
| `specs/providers.md` | Timeouts: the paragraph on a natural leader exit with a residual group | RT14 for launches without a control; the controlled rule unchanged |
| `specs/providers.md` | Two-turn contract delivery, the crash rule | One sentence: a retry reruns the whole call as `resume` does |
| `specs/state.md` | Memo records, the `failed` row | Optional `retry_at` (RT16) |
| `specs/state.md` | Attempt directories | `process-cleanup.json` (RT14) |
| `specs/state.md` | The view's `steps` rows | `retry_at` on a failed row of a running run |
| `specs/io.md` | Evaluated command IO: "`--max-retries` and `--retry-delay` are not read" | They do not apply to commands |
| `specs/observability.md` | Report markdown; dashboard; monitor | The status text of RT16; no monitor event for a retried failure |
| `specs/versioning.md` | The paragraph "Evaluated journals are read forward only"; "Run-time corrections without a new target" | Optional `retry_at`: an older build answers `memo_inconsistent` once a retry was scheduled; an entry for retry in a run and for RT14 |

Designs and guides that state today's behavior and change in the same line of work:
[evaluated execution](workflow_lisp_evaluated_execution.md) §8.2 ("Retryable failures still stop
this run"), its §11 and its evidence row "Dispatch accounting", which cites the test that passes
`--max-retries 4`; [run visibility](run_operator_visibility.md) P1;
[checkpoint controller](orc_search_checkpoint_controller.md), the leftover table and §8; the
[lifecycle guide](../runtime_execution_lifecycle.md) and the
[monitoring guide](../workflow_monitoring.md); a row of the
[capability matrix](../capability_status_matrix.md); entries in
[docs/index.md](../index.md) and the [design index](README.md); and, under owner decision 1, one
line of `AGENTS.md`.

## Alternatives Rejected

- **A wrapper script that loops `resume`.** One exists:
  `scripts/watch_workflow_usage_limit.sh`. From outside the run a script sees text, not a
  failure's code or class, so it matches wording with a regular expression; it cannot bound
  attempts per effect; each round is a new process that replays the journal, and between rounds
  the run has a failed terminal, which is what `report`, the dashboard and `monitor` then show;
  between rounds the workspace lock is free, so another run can start (the script has a branch
  for exactly that refusal); its readiness probe is a real provider call; and a person has to
  set it up, which is what did not happen at 1 a.m.
- **Retrying everything.** A contract failure would pay for a whole task again to fix a path; a
  preflight refusal is deterministic; a `:continue-session` call would append to a person's
  conversation twice; a command's failure is an answer (the tests failed); an agent turn has a
  recovery from its receipt that a blind rerun would bypass.
- **A `:retries` keyword on `provider-result`, now.** See
  [The Authored Form](#the-authored-form-and-its-defaults).
- **Retry inside the executor, within one attempt** (the retired `RetryPolicy`). It breaks "one
  memo attempt is one external dispatch": one attempt's `prompt.txt`, streams and usage would mix
  several tries, the journal would not show them, and a crash in the middle could not be told
  from a crash in the first try.
- **A new record kind, `retry_scheduled`.** `failed` with an optional `retry_at` says the same
  with no new reducer state. An older build refuses either.
- **Counting the budget from the journal**, so that it survives `resume`. A person's `resume`
  after the budget was used up would then get no retry at all, and a flag would mean something
  different depending on the run's past.
- **Keep failing the cleanup case and call it transient.** The retry would rerun a finished,
  paid call, and likely leave the same child.
- **Leave the children running and commit**, as a command step does. See RT14.
- **Recognize a usage limit by wording inside the runtime** (the watchdog's pattern). Wording
  changes without notice; a false match would hold a run for hours, while a miss costs two
  cheap attempts.
- **Wait for hours by default on any non-zero exit.** A permanent failure would hold the
  workspace lock all night.
- **Retry only when the journal shows the failure was fast.** An attractive proxy for "the
  vendor refused", but a `failed` row has no time and a slow failure can be transient too.

## Evidence Required Before Promotion

The tests of the [plan](../plans/2026-12-09-run-retry-plan.md), all with stand-ins on a closed
`PATH`: each contract's test; one end-to-end run of the stand-in kit through the public command
line with an item that fails once and an item that leaves a child; the sampled suite; the
identity check of the plan's gate (no digest of the tracked corpus moves); an independent review.
No live provider call is needed or asked for: a transient failure cannot be ordered from a
vendor. Until the plan's last task merges, the capability matrix says "designed". After it, the
row says "implemented with stand-ins; not observed against a real CLI's failure".

## Not Verified

- How a usage limit, a rate limit, an overload or an expired login appears from each real CLI
  (exit status, stream, stderr). No provider was called and no real run's output was read. The
  `overloaded` stand-in copies a shape another test uses, not a recording.
- That the children real CLIs leave behind stay in the call's process group. The owner's log
  reports that message for one Claude call; its attempt files were not read.
- RT14 on the stream, observed, session and transport paths, and on an open-input call. Probe 9
  ran a metered call with closed input.
- The interruptible wait inside a parallel worker. Probe 8 slept; probe 10 interrupted the
  serial wait only.
- `retry_at` in the reducer, the view, `report` and the dashboard: designed from the code, not
  run.
- RT6's and RT7's detection (`interactive.json`, `messages/`, a descendant that left the group):
  read in the code, not run.
- That the REPL's `:run` passes the two options through.
- The whole suite. This change is two documents.
