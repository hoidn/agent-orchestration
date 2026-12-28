# Runtime Execution Lifecycle

This document describes what the orchestrator does at runtime for a workflow run.
It focuses on execution order and state transitions, not DSL authoring style.

Normative behavior is defined by `specs/`. This file is explanatory.

## Frontend And Compatibility Boundary

Ordinary `run` accepts only a workflow path whose suffix compares
case-insensitively as `.orc`. YAML/YML and every other non-`.orc` path fail
with `.orc required` before a run root or `state.json` is created. There is no
production YAML parser. The [bounded Python frontend](python_workflow_drafting_guide.md)
uses `py check/build/run` to publish retained `.orc` and invokes this same
compiler/runtime. It introduces no Python executor or resume command.

The [typed Python frontend](python_workflow_drafting_guide.md) is an upstream
source generator: `py build` and `py check` import and trace trusted Python into
retained ordinary `.orc`; `py run` delegates that source to the runtime below.
Python callbacks never execute in the runtime. Ordinary `resume RUN_ID` uses the
saved generated source/configuration snapshots without importing Python, under
the same program, input and closure freshness checks.

Executable entries through 2.34 are retired. `resume` admits only a supported
evaluated header and refuses old profiles, including force-restart, before
changing their run contents. Invalidation has the same old-profile boundary;
see [CLI](../specs/cli.md#executable-support-boundary). Source compiles at one
target, 2.41 in package 0.5.0. A run recorded at 2.35–2.40 is read-only (see
[Resume](#resume)). `report` and the
dashboard read evaluated runs only and refuse older runs with
`workflow_execution_profile_retired`; the old readers are kept at the git tag
`archive/retired-run-readers-2026-11-11`. Native `prompt resume [--in-place]` is a separate retained session
bridge; it does not resume old workflow execution.

## Execution Profiles

Evaluated execution is the sole current workflow runtime. For historical flat states use the archived readers. A run stays in
its original profile.

| Profile | Targets | Authority on disk | Sections |
| --- | --- | --- | --- |
| Flat (historical, read-only) | through 2.34 | `state.json` (schema `2.1`, optionally `derived_pure_replay.v1`) | [Historical protocol](#execution-timeline); no creation, replay, repair or translation in this package |
| Evaluated | 2.41 includes ordinary text and checked results, bounded parallel map, bounded Agent Sessions and command-only confined run-ref children, procedure authoring, bounded phased providers and serial typed host input. Runs recorded at 2.35–2.40 are read-only | `run.json` + `closed_program.json` + `memo.jsonl` (schema `3.0`, `evaluated_execution.v1`); `state.json` is a derived view | [Evaluated Profile (Target 2.35)](#evaluated-profile-target-235); [Agent Sessions guide](lisp_workflow_drafting_guide.md#agent-sessions-target-238); [confined-command recipe](lisp_workflow_drafting_guide.md#confined-workflow-children-target-238-command-only) (public confined providers remain closed); [2.39 procedure contracts](lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239) (same profile); [2.39 phased delivery](lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239) (commit/settlement and exact-attempt recovery; paid-provider qualification unselected) |

The linked flat record preserves the historical protocol for interpreting
old state, not commands to execute with this package. Recovery requires an
exact retained release/environment and evidence for that run family; the
[retirement contract](design/workflow_lisp_executor_retirement.md#7-recovery-policy-and-one-deletion-gate)
states the limits. The normative format owner is [State](../specs/state.md), with the evaluated profile in its
[target-2.35 section](../specs/state.md#evaluated-execution-persistence-profile-target-235);
the evaluated profile's design is
[evaluated execution](design/workflow_lisp_evaluated_execution.md).

<a id="execution-timeline"></a>
<a id="run-artifacts"></a>
<a id="step-state-machine"></a>
<a id="provider-step-runtime-order"></a>
<a id="consumepublish-runtime-semantics-v12"></a>
<a id="control-flow-resolution-order"></a>
<a id="retry-and-timeout-behavior"></a>
<a id="for_each-runtime-shape"></a>
<a id="failure-taxonomy-common"></a>

The retired flat timeline/state machine/provider/call protocol is preserved for historical interpretation. No creation, replay, repair or translation is supported; historical recovery needs demonstrated exact-release/environment evidence under the retirement contract. See the [preserved record](reports/documentation-history/docs-runtime_execution_lifecycle-history.md#historical-operational-record-1).

## Evaluated Profile (Target 2.35)

A program is compiled to a checked closed program and evaluated;
there is no flat IR, no `step_id`, no `call_frames`, no heartbeat and no
`transition_count` for it. Normative keys and transitions are in
[State](../specs/state.md#evaluated-execution-persistence-profile-target-235);
entries, exits and locks in [CLI](../specs/cli.md#evaluated-execution-target-235)
and its [resume preflight precedence](../specs/cli.md#resume-preflight-precedence);
command closure and typed inputs in
[Step IO](../specs/io.md#evaluated-command-and-provider-io-target-235); the design is
[evaluated execution §§7–10](design/workflow_lisp_evaluated_execution.md#7-the-effect-memo).
The [drafting guide recipe](lisp_workflow_drafting_guide.md#a-complete-235-recipe-compile-run-resume-report-invalidate)
shows the commands on one public fixture.

### Run

Four phases; the exact order inside each is normative in
[writer sequence and durability](../specs/state.md#writer-sequence-and-durability)
and [CLI](../specs/cli.md#evaluated-execution-target-235).

```text
1) Build and bind, with no lock: build the closed program from source, roots, entry and
   the four manifests (publishing the same build directory `compile` writes under
   .orchestrate/build/<key>/), then bind the typed inputs (--input / --input-file).
   A manifest flag that is absent takes commands.json, providers.json or prompts.json
   beside the source, inputs.json is the input file when no input flag is given, and a
   module that exports one workflow needs no --entry-workflow. Before any call, a
   missing prompt file or unknown provider template refuses (exit 2, no run root).
   --dry-run returns here: exit 0, no lock, no run root (exit 2 on a compile, binding
   or extern-target error)
2) Take the workspace lock, then the run writer lock; publish run authority durably
   before any effect, in this order: empty memo.jsonl, closed_program.json, run.json
   (program/input digests, bound inputs, representation, pinned interpreters, the
   rebuild recipe `resume_request`, `run_ref_root`, `result_root`), each synchronized
3) Evaluate the program from its entry. Each reached effect is identified by its site and
   activation path; its input is resolved (argv/closure/contract and implementation-file
   digests for a command; prompt source, dependency and policy digests for a provider;
   config and inputs for a run reference). An active commit in the memo for that identity
   is reused and nothing is dispatched. Otherwise: synchronized `started` row with the
   next attempt ordinal, exclusive creation of effects/<sha256(identity)>/attempt-N/,
   one dispatch (or host request suspension), validation of the result against the declared type, rehash of the
   command's closure, then `committed` or `failed`; a path run reference adds `settled`
   after its child completes (or by reconciliation on the next resume). After every
   synchronized record, including `started`, state.json is atomically replaced
4) If deliberately suspended for host input, return exit 0 with no terminal and release locks. Otherwise append the `terminal` record (`completed` with the value, or `failed` with the code),
   replace the view, release the locks. Exit 0 or 1
```

### Run artifacts

- `.orchestrate/runs/<run_id>/run.json`: immutable header (authority)
- `closed_program.json`: the checked program (authority; digest in the header)
- `memo.jsonl`: append-only journal of `started`, `committed`, `failed`, `settled`,
  `invalidated`, `suspended` and `terminal` rows (authority)
- `effects/<sha256(identity)>/attempt-N/` can contain `result.json`, `stdout.txt`, `stderr.txt`,
  `prompt.txt` (rendered prompt or [native command before CLI translation](../specs/providers.md#native-provider-commands)),
  `activity.txt` (the readable stream of a call whose stdout
  is a Claude, Codex or `agy` transport), `inputs.json` (typed external document); a
  run-reference attempt holds only `result.json`. `stdout.txt`, `stderr.txt` and
  `activity.txt` exist from launch and grow while the call runs
  ([attempt directories](../specs/state.md#attempt-directories);
  [watch a running run](workflow_monitoring.md#watch-a-running-run))
- `state.json`: derived view, replaced after every synchronized row; never authority
- `run.lock`, `run-ref-attempts.jsonl` (coordinator ledger)
- `.orchestrate/build/<key>/manifest.json`: build metadata, not a resume recipe

For a checked provider or Agent turn, the runtime supplies the result
path and validates the bundle. A native command uses coordinator-written
JSON. For [ordinary text](../specs/providers.md#ordinary-text-delivery), the
attempt retains the prompt and transport evidence. The runtime strips any
inherited `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` and ignores stray files. The
reserved `result_path` identifies the attempt. A text commit needs no
`result.json` and has no `committed_result_path`, including on replay.

The memo binds `text/1`, the delivered prompt and declaration to the
effect input. It records the exact terminal string and its canonical
digest inline. A completed replay reuses it without a provider call.
A change of mode alone changes the program and effect inputs at the same
site. Inspect the resume plan for the delivery change. Incompatible reuse
fails with `effect_input_diverged`.

A text Agent turn records its request key and generation before sending
the prompt. After interruption, recovery requires proof of the exact
native successor. An uncertain continuation stays blocked. A committed
turn can settle and replay from its inline proof even after the native
store disappears. See [text recovery](../specs/state.md#text-results-and-agent-recovery).

### Status and effect rows

Run `status` comes from the last record and the writer lock, not from a
heartbeat ([derived view](../specs/state.md#evaluated-execution-persistence-profile-target-235)):
`suspended` for an active durable request even while its writer holds the lock;
otherwise `completed`/`failed` from the terminal; otherwise `settling` when a writer
holds the lock and replay reaches `halt`, `running` when a writer holds the
lock, `interrupted` when none does. A stored `state.json`
can say `interrupted` after external host settlement, because settlement never
executes continuation; otherwise readers reconstruct it from writer absence. Effect rows,
keyed by identity in order of first `started`, are `running`, `completed`,
`settling` (coordinator between `committed` and `settled`), `suspended`, `failed` or
`invalidated`; `current_step` is the most recent start (every row `running`,
`settling` or `suspended` is in flight, and `report` lists them all),
`workflow_outputs` the terminal value. A failed attempt is retried on the next resume with the next
ordinal, never by rewriting the old one.

### Resume

For a 2.35–2.40 run, use `report`, the dashboard or the monitor to inspect
history. Use `input get` to read a pending host request. Package 0.5.0
blocks live controls, messages and forks.
`resume` with or without `--accept-changes`, `invalidate`, `input answer`,
`input cancel` and REPL attach refuse with `run_target_retired` before lock,
compilation or write. Startup exits 2. An open REPL prints the refusal and
continues its session.

To finish the run, keep its original workspace and use the matching full
build in a separate environment. Use `v0.2.1` for 2.35–2.39 and
`archive/last-2.40-b014f8486` (local package 0.4.1) for 2.40. For 2.41,
start a new run from [migrated source](lisp_workflow_drafting_guide.md#migrating-from-an-older-target).

For a run launched with `--editable`, step 3 below rebuilds from the
[source revision stored with the run](../specs/state.md#run-header-runjson).
ORC starts with the revision in the header and follows the complete
`rebased` records in order. If you lost the connection after
[confirming an edit](workflow_monitoring.md#edit-a-future-expression),
resume the same run. A complete record selects the new revision.
Without it, the previous version remains in force. ORC ignores
unreferenced bundles. A missing or damaged bundle required by the
history blocks recovery.

Removing or editing a workflow source file in the checkout leaves the
pinned version unchanged. ORC still checks configuration, inputs and
external dependencies. Both forms of `--accept-changes` refuse with
`resume_editable_acceptance`.

```text
1) Load and validate the header (profile, schema, run id, shapes of the recipe and roots)
   without reading the program or the memo; a header without a recipe refuses
   `resume_request_missing`; `--force-restart` refuses `evaluated_execution_unavailable`
2) Compare an explicit --run-ref-root with the header (`resume_run_ref_root_changed`), then
   the run root's relation to the workspace (`resume_result_root_changed`)
3) Rebuild the program in memory from the recipe and compare digests
   (`resume_program_changed`, which prints the plan an acceptance would apply and its
   `--accept-changes=plan-…` command, or why no plan can be accepted); re-read the input
   file, apply the overrides, bind and compare (`resume_inputs_changed`). Fresh build and
   binding publish nothing
4) Load the stored artifact and pins (`interpreter_changed` is a warning; a missing pin
   refuses); read the complete memo prefix, ignoring a torn tail
5) Refuse `resume_attempt_process_alive` when the [process scan](../specs/cli.md#resume-preflight-precedence)
   detects a pending attempt by its locator. Native provider commands and ordinary text
   calls use the prompt path for this check ([Interrupt a run](#interrupt-a-run)). Then replay the committed
   prefix in journal order, checking each resolved input
   (`effect_input_diverged` at the first divergence; for a committed step it prints the plan,
   as in 3) before any launch, reconciliation or tail repair; a completed terminal that
   replay reaches returns without writing. With `--accept-changes=plan-TOKEN` steps 3 and 5
   recompute the plan instead and compare it with the token: a plan that changed since it
   was printed refuses, names what changed and prints the new one; the plan it names is
   applied (the edited program stored, one `rebased` or `invalidated` record appended and
   synced), then evaluation continues as in 6
6) Continue evaluation as in Run from the first uncommitted effect; retried attempts take
   the next ordinal. A command retried with changed declared files needs its last attempt's
   `failed` row to say `closure: unchanged` (not a parallel-map item), or
   `resume --accept-changes`; the flag is refused when no unfinished command attempt needs it
   (a killed step whose files did not change resumes without it)
```

Every refusal in steps 1–5 exits 2 and writes nothing; exit 1 is a run that
executed and failed. A failure after an accepted plan's record exits 2 and
says that the change may be, or is, in force and that nothing was
dispatched; `report --run-id RUN_ID` lists the run's programs and `resume`
continues under the one in force.

After a stop, `resume` keeps every committed step; a new `run` of the same
file starts over and runs them again. When `run` starts in a workspace that
holds a failed or interrupted run of the same workflow with at least one
committed step, it prints a `stopped` notice after its `run` line: that
run's id, how and when it stopped, its committed steps and their recorded
time, and the `resume` command. For an earlier editable run, that command
continues the saved program in force, including any confirmed switch, and
may start work immediately even if the checkout has changed. For an earlier
ordinary run, plain `resume` continues an unchanged program or prints a
plan for a changed program under
[Edit the workflow and continue](#edit-the-workflow-and-continue).
The new run continues. In an ordinary foreground launch you can press
Ctrl-C and run the printed command to continue the earlier run. `--quiet`
and `--log-level error` suppress the notice. See the
[CLI terminal contract](../specs/cli.md#evaluated-execution-target-235)
for how the earlier run is selected.

### Interrupt a run

In the [navigator](workflow_monitoring.md#launch-and-rejoin-a-workflow),
Ctrl-C detaches the terminal and leaves the executor running. The
following interrupt rules apply to signals sent to the executor.

Each provider call and command runs in a process group of its own. Ctrl-C
(SIGINT), SIGTERM or SIGHUP to a running `run` or `resume` ends every running
call's process group, prints one `resume` line and an `ended interrupted`
line, and exits `130` for SIGINT (`143` for SIGTERM, `129` for SIGHUP),
without a traceback. A second signal can shorten cleanup but keeps
the first exit status. A third requests a hard kill and exits at once
without printing recovery instructions. A [phased call](../specs/providers.md#evaluated-phased-provider-delivery-target-239)
in an editable run may leave its client or private tmux server alive
if the system cannot safely signal that exact process. Resume the
same run so ORC can verify ownership and finish cleanup before retrying.

An interrupted run retains its pending attempts. For ordinary repeatable
calls, `resume` starts the next attempt after preflight. For a
[managed call](workflow_monitoring.md#answer-a-live-question), the writer
first checks the recorded turn and delivery evidence. A proven result can
settle the original attempt. Unknown delivery blocks dependent work.
Inspect the report before resuming. Never resend a reply or steer to
resolve uncertainty. See the [recovery rules](../specs/state.md#live-interaction-journal-target-240).

If a workflow [waits for evidence](workflow_monitoring.md#inspect-a-readiness-check),
resume uses the recorded snapshot for a check already in progress. A
settled positive decision stays in force if its body needs recovery.
A pending deadline requires the same boot. Once overdue it wakes once.
An exhausted wait cannot be extended by resuming.

A two-item parallel map interrupted with Ctrl-C exited 130 in this
stand-in run.

```text
run     20261130T085217Z-z0bs0p  /tmp/demo/ws/.orchestrate/runs/20261130T085217Z-z0bs0p
start   workflow:main::run / reports / body / par-map:r[0] / then / #1  attempt 1
start   workflow:main::run / reports / body / par-map:r[1] / else / else / #1  attempt 1
resume  cd /tmp/demo/ws && orchestrator resume 20261130T085217Z-z0bs0p
ended   interrupted  0:00:03  /tmp/demo/ws/.orchestrate/runs/20261130T085217Z-z0bs0p
```

A run that could not end its calls (killed with SIGKILL, for example) can
leave a call running. `resume` then refuses
to start a second attempt beside it, names the process ids and prints the
command that stops them; it writes nothing and stops nothing itself:

```text
[resume_attempt_process_alive] a process of an unfinished attempt is still running; its next attempt is not started beside it: workflow:main::run / reports / body / par-map:r[0] / then / #1 attempt 1 (pids 2728043)
step workflow:main::run / reports / body / par-map:r[0] / then / #1 attempt 1: processes 2728043 are still running
stop them, then resume, which starts the next attempt:
    cd /tmp/demo/ws && kill 2728043
    cd /tmp/demo/ws && orchestrator resume 20261130T085222Z-w8bjs9
```

In this example, the second command starts attempt 2. `invalidate` refuses
the same way beside a pending attempt of the range it would retire. A pending
phased provider attempt is not refused by `resume`: its own cleanup ends its
terminal's processes first. A process that cleared its environment is outside
the check. Rules: [CLI diagnostics](../specs/cli.md#diagnostics), resume
preflight step 10, and [providers](../specs/providers.md), Timeouts.

### Invalidation

`orchestrator invalidate RUN_ID IDENTITY [--state-dir DIR]` takes the writer
lock, validates the whole suffix from the chosen active commit in journal
order, and appends one synchronized `invalidated` row (`from_commit` is the
commit's byte offset); the next resume runs those effects again as new
attempts, earlier commits stay. It never resumes, forces, cascades by value
dependence or bypasses C4; a suffix containing a committed coordinator is
refused whole, and so is one holding another committed step that must not
repeat (a `must_not_repeat` command, a `:continue-session` call;
`invalidate_must_not_repeat_committed`), while invalidating such a step
itself is the consent to run it once more ([CLI](../specs/cli.md)); a chosen
identity without an active commit refuses `invalidate_not_committed`.

### Edit a prompt and continue

You can change a provider step's prompt in the middle of a run and continue
the same run, as long as the prompt lives in its own file. Bind each prompt
to a file in the prompt manifest, `prompts.json`:

```json
{"prompts.one": {"asset_file": "one.md"},
 "prompts.two": {"asset_file": "two.md"},
 "prompts.three": {"asset_file": "three.md"}}
```

and refer to it from the step with `:prompt prompts.two`. Inline
`defprompt` strings belong to the workflow program. On a run launched with
`--editable`, [select a future expression](workflow_monitoring.md#edit-a-future-expression)
while the writer is active. On an ordinary run,
[edit the workflow and continue](#edit-the-workflow-and-continue).

For an `--editable` run, external prompt files, scripts and manifests
still matter. Restore a missing or changed manifest before resuming.
If ORC cannot open it, check the file type and read permissions first.
For invalid JSON the diagnostic gives the location of the error.
If ORC cannot prove a command left its declared files unchanged,
check for effects from the attempt before choosing a recovery command.

- If ORC offers `resume` after restoration, restore all the listed
  files first. A committed step can share them with unfinished work.
- If ORC offers `invalidate`, it will rerun the chosen step and every
  later step on resume. Choosing a committed `must_not_repeat` step
  explicitly authorizes its repeat. Another protected commitment later
  in the run prevents this operation.
- An unfinished `must_not_repeat` command can block resume even after
  restoration. Starting a fresh run repeats every step. Account for
  anything the command has already done before starting again.

An editable history always rejects offline `--accept-changes` flags.

The examples below show ordinary runs of
[`tests/test_workflow_evaluated_prompt_edit_continue.py`](../tests/test_workflow_evaluated_prompt_edit_continue.py)'s
fixture, with a stand-in `codex` on a closed `PATH` (no model is called):
a workflow `main.orc` whose three provider steps, in a `let*`, use those
three prompts through the provider `providers.review`, bound in the provider
manifest `providers.json`:

```json
{"providers.review": "codex"}
```

The run command is:

```bash
orchestrator run main.orc --provider-externs-file providers.json \
  --prompt-externs-file prompts.json --input message=hi
```

`orchestrator report` shows the run id (`run_id`), the status, the step that
failed and, under "Steps", every step's identity, such as
`workflow:main::run / two`.

**The step failed, or has not run yet.** Edit its prompt file and resume.
The step runs again as a new attempt with the new prompt; steps that already
committed are reused, not run again.

```bash
orchestrator resume 20261112T035933Z-d60jut
# [effect_rerun] workflow:main::run / two attempts=[1]
```

**The step already committed.** Editing its prompt file makes `resume`
refuse, exit 2, without running anything. After the refusal it prints the
plan: which committed steps are kept and which run again, and the command
that accepts it:

```console
$ orchestrator resume 20261209T201304Z-e4mj19
[effect_input_diverged] workflow:main::run / two: effect input diverged (input parts changed: ['prompt', 'source:asset_file:two.md']; dependency identities changed: False; previous sha256:a5ac4620d7e65f2c1ad3f380328ed9a771aa0672ed9914f597af702811ed1f7a, current sha256:07afde650d516bbba676e62679f5fc51e21ab659391d75c692bc3f4ef0bd34f2)
step workflow:main::run / two was committed with other inputs; changed: prompt, source:asset_file:two.md; files: none recorded
if accepted, this run cancels from the changed step, as invalidate does:
  kept      1 committed step:
    workflow:main::run / one
  cancelled 2 committed steps, which run again when reached:
    workflow:main::run / two   (provider cost unknown)
    workflow:main::run / three   (provider cost unknown)
  retired   none
  the cut is at workflow:main::run / two: its input changed (parts: prompt, source:asset_file:two.md; files: none)
  asked again: none
  unfinished steps retried: none
  runs first: workflow:main::run / two
  files that cancelled steps wrote in the workspace are not rolled back
to accept this plan:
    cd /home/you/review && orchestrator resume 20261209T201304Z-e4mj19 --accept-changes=plan-2c7f5538-8a51f853-62585571-8925d117
to run this step and every later one again (workspace files are not rolled back):
    cd /home/you/review && orchestrator invalidate 20261209T201304Z-e4mj19 'workflow:main::run / two'
    cd /home/you/review && orchestrator resume 20261209T201304Z-e4mj19
```

Run the printed `--accept-changes=plan-…` command. It prints the plan it
applied once its record is durable, then continues: `one` is reused, `two`
and `three` run again as attempt 2 with their current prompt files; the
result, on standard output, is the line before `ended`:

```console
$ orchestrator resume 20261209T201304Z-e4mj19 --accept-changes=plan-2c7f5538-8a51f853-62585571-8925d117
[changes_accepted] plan-2c7f5538-8a51f853-62585571-8925d117: record invalidated at journal byte 6753
accepted: this run cancels from the changed step, as invalidate does:
  kept      1 committed step:
    workflow:main::run / one
  cancelled 2 committed steps, which run again when reached:
    workflow:main::run / two   (provider cost unknown)
    workflow:main::run / three   (provider cost unknown)
  retired   none
  the cut is at workflow:main::run / two: its input changed (parts: prompt, source:asset_file:two.md; files: none)
  asked again: none
  unfinished steps retried: none
  runs first: workflow:main::run / two
  files that cancelled steps wrote in the workspace are not rolled back
run     20261209T201304Z-e4mj19  /home/you/review/.orchestrate/runs/20261209T201304Z-e4mj19
start   workflow:main::run / two  attempt 2
commit  workflow:main::run / two  attempt 2
start   workflow:main::run / three  attempt 2
commit  workflow:main::run / three  attempt 2
{"ok":true}
ended   completed  0:00:00  /home/you/review/.orchestrate/runs/20261209T201304Z-e4mj19
```

The token (`plan-…`) names that one plan: the run's journal, the programs,
the cut and the steps it cancels, not the contents of the files. Editing
`two.md` again before you run the command leaves the plan and the token as
they were, and the command is accepted: accepting a plan reruns from the cut
with the files as they are at that moment, here the newest `two.md`. A
change that moves the cut, such as an edit of `one.md`, or another record
in the run, makes the command refuse, exit 2, without writing anything; the
refusal says what changed and prints the new plan with a new token:

```text
[effect_input_diverged] the plan token names another plan: the cut moved; it is now at workflow:main::run / one: its input changed (parts: prompt, source:asset_file:one.md; files: none); the cancelled steps, the questions asked again, or the unfinished steps or their files changed
```

The two commands after it, `invalidate` then `resume`, do the same in two
steps. To undo the edit instead, restore the file's old contents and resume.

**A command step failed because of its script.** If the runtime
recorded `closure: unchanged` on a failed serial step, fix the script
and resume. The retry’s `[effect_rerun]` line ends with
`changed_files=<script>`. A killed attempt, an attempt that changed
its own files or a parallel item lacks that proof. On an ordinary run,
check the affected steps in the refusal before using `--accept-changes`.
If a committed step shares that script, follow the listed recovery
commands in order. [`tests/test_workflow_evaluated_script_fix_retry.py`](../tests/test_workflow_evaluated_script_fix_retry.py)
pins these cases.

**Limits.**

- Neither an accepted plan nor `invalidate` rolls back files in the
  workspace. Anything the cancelled steps wrote stays until the steps run
  again and overwrite it.
- If a step after the edited one is a committed agent turn or run reference,
  no plan can be accepted and `invalidate` refuses
  (`invalidate_coordinator_committed`); start a new run.

[`tests/test_workflow_evaluated_prompt_edit_continue.py`](../tests/test_workflow_evaluated_prompt_edit_continue.py)
pins the failed, not-yet-run, committed-then-invalidate, restore and inline
cases above; the `invalidate_coordinator_committed` limit is pinned for agent turns by
[`tests/test_workflow_evaluated_agent_invalidate.py`](../tests/test_workflow_evaluated_agent_invalidate.py).

### Edit the workflow and continue

This section covers ordinary launches. For a run started with `--editable`,
use the [navigator](workflow_monitoring.md#edit-a-future-expression).

An edit of the workflow source (a step added, removed or changed, an inline
prompt, a manifest entry) changes the program. `resume` refuses with
`resume_program_changed`, exit 2, writes nothing, and prints which effect
sites changed, the plan and the command that accepts it. Here the inline
`defprompt` of step `two` was edited after `two` failed:

```console
$ orchestrator resume 20261209T201309Z-a1nja1
[resume_program_changed] current program differs from the run's program in force
effect sites that differ from the recorded program:
  changed workflow:main::run / two
if accepted, this run continues under the edited program:
  kept      1 committed step:
    workflow:main::run / one
  cancelled none
  retired   none
  the cut: none, nothing is cancelled
  asked again: none
  unfinished steps retried: none
  runs first: workflow:main::run / two
to accept this plan:
    cd /home/you/inline && orchestrator resume 20261209T201309Z-a1nja1 --accept-changes=plan-d0e55f74-ba10a8b2-0551d8b6-7c5958d1
restore the source as it was and resume:
    cd /home/you/inline && orchestrator resume 20261209T201309Z-a1nja1
or start a new run, in which every step runs again:
    cd /home/you/inline && orchestrator run main.orc --provider-externs-file providers.json --prompt-externs-file prompts.json --input message=hi --run-ref-root /home/you/.local/state/orchestrator/run-ref
```

Following the first command, the run continues under the edited program:

```console
$ orchestrator resume 20261209T201309Z-a1nja1 --accept-changes=plan-d0e55f74-ba10a8b2-0551d8b6-7c5958d1
[changes_accepted] plan-d0e55f74-ba10a8b2-0551d8b6-7c5958d1: record rebased at journal byte 3417
accepted: this run continues under the edited program:
  kept      1 committed step:
    workflow:main::run / one
  cancelled none
  retired   none
  the cut: none, nothing is cancelled
  asked again: none
  unfinished steps retried: none
  runs first: workflow:main::run / two
run     20261209T201309Z-a1nja1  /home/you/inline/.orchestrate/runs/20261209T201309Z-a1nja1
start   workflow:main::run / two  attempt 2
[effect_rerun] workflow:main::run / two attempts=[1]
commit  workflow:main::run / two  attempt 2
start   workflow:main::run / three  attempt 1
commit  workflow:main::run / three  attempt 1
{"ok":true}
ended   completed  0:00:00  /home/you/inline/.orchestrate/runs/20261209T201309Z-a1nja1
```

A committed step is kept only if every step before it is kept and its
identity and inputs are unchanged under the edited program; the first one
that is not is the cut, and it and every later commit run again. With no
cut nothing runs again (`the cut: none`), and what runs first is the next
step not yet committed, or nothing when the run is complete. `report
--run-id RUN_ID` then lists the run's programs under "Programs", each with
the time it was accepted (`since …`) and, when it cancelled anything, its
cut (in `--format json`, `run.programs[*].cut`, the journal offset it
cancelled from, `null` when nothing was cancelled), and which program each
step ran under.

What the plan says it cannot do, with its code after `no plan can be
accepted:`, has its own way forward:

- **A committed agent turn, run reference or phased provider at or after the
  cut** (`invalidate_coordinator_committed`): start a new run.
- **A step declared `must_not_repeat` whose commit the plan would cancel**
  (`lexical_restore_pending_effect_unsafe`): the refusal prints
  `invalidate RUN_ID 'IDENTITY'` for it; run that if repeating the step is
  safe, then `resume` prints a new plan.
- **A pending run reference or phased provider the plan would not keep**
  (`resume_program_changed`, "the pending attempt of IDENTITY would not be
  kept"): restore the source and resume, so that the attempt settles under
  the program that started it, then edit again.
- **A pending agent turn the plan would not keep**
  (`invalidate_agent_session_advanced`): restore the source, `resume` so the
  turn is reconciled under the run's own program, then edit again.
- **A run-reference child.** A child never changes program. Running
  `resume` in a path-mode child's workspace (under the run-reference root)
  after editing the child's source prints `no plan can be accepted:
  [resume_program_changed] a run-reference child changes program only with
  its parent; resume its parent run RUN_ID`: restore the child's source and
  resume the parent run it names. Such a child runs no command or provider,
  so `invalidate` there refuses with `invalidate_not_committed`. A confined
  child has committed steps, and its workspace exists only
  while its parent runs; its refusal reads "a confined run-reference child
  never changes program; resume its parent run" without the id (the parent
  is the run whose run-reference step started it). If a file one of its
  committed steps read was changed, `resume` there refuses
  `effect_input_diverged` and still prints `invalidate` lines: do not run
  them in the child, since the parent re-reads the child's journal; restore
  the file and resume the parent, or start a new parent run.

A kill during the acceptance leaves the run under the old program or under
the new one, never between; `resume` (or the same command) continues. A kill
while the edited program is being stored can leave a temporary file
`.closed_program.<digest>.json.<16 hex digits>.tmp` in the run directory. No
command reads it; it is harmless and may be deleted while no `resume` of
that run is running.

### Plan an edit without changing the run

For an ordinary run with edited source, plain `resume` prints the plan and
writes nothing. The same plan is a library call, for scripts that compare
edits: `orchestrator.workflow.evaluated.rebase.plan_resume(run_root,
workspace)` returns the plan, or raises the refusal (`PlanRefusal`, or the
coded error of the check that refused). It reads the run and the workspace
and takes no lock. Plan against the run's own workspace, not a clean clone:
files earlier steps left can move the cut earlier, and a clean clone would
overstate what is kept. Copied from a run of the fixture above, after
`two.md` was edited:

```python
from pathlib import Path
from orchestrator.workflow.evaluated.rebase import plan_resume

plan = plan_resume(Path.cwd() / ".orchestrate" / "runs" / "20261113T233951Z-w5hv0y", Path.cwd())
print(plan.record, plan.token)
print("kept:", [entry.data["identity"] for entry in plan.kept])
print("cancelled:", [entry.data["identity"] for entry in plan.cancelled])
print("runs first:", list(plan.runs_first))
```

```console
$ python plan.py
invalidated plan-5eeb3808-2a455c78-5a572204-8925d117
kept: ['workflow:main::run / one']
cancelled: ['workflow:main::run / two', 'workflow:main::run / three']
runs first: ['workflow:main::run / two']
```

No file under `.orchestrate` changed. `plan.record` is `rebased` for an
edited program and `invalidated` for a changed input under the run's own
program. [`tests/test_workflow_evaluated_edit_resume_plan.py`](../tests/test_workflow_evaluated_edit_resume_plan.py)
and [`tests/test_workflow_evaluated_edit_resume_accept.py`](../tests/test_workflow_evaluated_edit_resume_accept.py)
pin the plan and its acceptance.

### Fork a finished run and tune its steps

`resume --accept-changes` continues a run under an edited program in the same
workspace, and the files that cancelled steps wrote stay there. When the
question is "would this step on a cheaper model still pass my check", that is
the wrong workspace: a cheap model that writes nothing at the coding step
passes the check on the file the expensive model left. `orchestrator fork`
answers it in a copy of the workspace as it was before that step, at the
parent's path, so the check gives the answer a fresh run of the edited program
gives. `orchestrator tune` asks it at every provider step for a list of
candidate settings and runs the combined choice whole. Both are a prototype,
tested on stand-in agents only, Linux with `bwrap` only, and not named in
the usage line of `orchestrator --help`; the contract is
[CLI, "Run fork and tune"](../specs/cli.md#run-fork-and-tune-prototype) and the
design is [Run fork and tune](design/run_fork_and_tune.md).

**When a fork is sound.** For a program of command and provider steps run one
at a time, a fork continues as a fresh run of the edited program would from the
changed step on, as far as the workspace directory decides it: every kept
result was committed before the snapshot was taken, the snapshot is the
directory the step first saw, the fork's run root holds only the journal and the
attempt files that existed then (no step reads what the parent's later steps
recorded), and every process sees it at the parent's path,
so a workspace file that names the workspace's absolute path (a virtual
environment, an editable install) points into the fork. It is not sound for
anything outside the workspace: the home directory and an agent CLI's files
there, `/tmp`, processes an earlier step left running, remote state. The
Claude Code CLI keeps one session directory per workspace path, named after
the path (`/tmp/claude-<uid>/<workspace path with / as ->/`, one subdirectory
per call); a fork runs at the parent's path, so its calls write into the
parent's session directory, and they stay there after the fork's workspace is
deleted. A fork is
refused, with a code and before any step runs, when the parent is running or
was itself edited (a fork of a fork), when the step is not a provider step the
parent reached, when the setting is not a string literal at the call form (a
model given as an input) or is shared with another step through a procedure,
when the run had no `--snapshots` there, when the program holds a run
reference, a host request, an agent or a parallel map, when a later step
rewrote a file an earlier step read (`fork_cut_moved`: the plan would cut
before the step), and when `bwrap` cannot bind. A refused fork leaves no
directory.

**A worked example on stand-ins.** The fixture of
[`tests/fork_tune_kit.py`](../tests/fork_tune_kit.py) is a pipeline `plan`,
`change`, `docs` on `claude-sonnet-5-5`, then a command `report` whose result
`Check` has the `Bool` field `passed` (true when `src/app.txt` holds
`correct`); its `claude` and `codex` stand-ins write files by role and model
and report token usage, and no provider is called. To make the workspace:

```python
from pathlib import Path
from tests.fork_tune_kit import build

kit = build(Path("/tmp/forkdemo"))          # /tmp/forkdemo/ws, /tmp/forkdemo/bin, /tmp/forkdemo/kit
kit.flaws({"claude-haiku-5-5": {"change": "wrong", "docs": "break"}, "gpt-6-luna": {"change": "nothing"}})
```

Run in `/tmp/forkdemo/ws` with `PATH=/tmp/forkdemo/bin:...` and
`FORK_TUNE_KIT=/tmp/forkdemo/kit`; the output below is copied from such a run, trimmed
(`test_the_demo_commands_run_as_written` in
[`tests/test_cli_tune.py`](../tests/test_cli_tune.py) runs commands of this kind as a
test). The parent run takes a snapshot before each provider step:

```console
$ orchestrator run pipe.orc --snapshots ../snaps
{"summary":"docs by claude-sonnet-5-5","variant":"DONE"}
$ cat ../snaps/20261209T211515Z-rijcfk/index.jsonl
{"identity": null, "journal_bytes": 0, ...  "seq": 0}
{"identity": "workflow:pipe::run / plan", "journal_bytes": 0, ... "seq": 1}
{"identity": "workflow:pipe::run / change", "journal_bytes": 2275, ... "seq": 2}
{"identity": "workflow:pipe::run / docs", "journal_bytes": 4587, ... "seq": 3}
```

One fork moves `change` to the other vendor's CLI. The `codex` stand-in runs
`change` with the parent's path as its working directory, the `claude` stand-in
runs `docs` on the parent's model, and the check fails, because this cheap
model writes nothing at `change`; the parent's files are unchanged:

```console
$ orchestrator fork 20261209T211515Z-rijcfk --at 'workflow:pipe::run / change' \
    --provider providers.codex --model gpt-6-luna --effort medium --snapshots ../snaps --into ../fork-luna
...
{"excerpt":"src/app.txt is wrong","variant":"FAILED"}
```

The candidates file names a same-vendor and a cross-vendor setting:

```json
[{"provider": "providers.claude", "model": "claude-haiku-5-5", "effort": "high"},
 {"provider": "providers.codex", "model": "gpt-6-luna", "effort": "high"}]
```

```console
$ orchestrator tune 20261209T211515Z-rijcfk --snapshots ../snaps --candidates candidates.json --out ../tune
tune     run 20261209T211515Z-rijcfk   program sha256:48830183…
check    workflow:pipe::run / report .passed   (command site, Bool field; true in the parent)
parent   3 provider sites reached, 3 calls, USD 0.0120 priced, USD 0.0120 cache-neutral
order    by the parent's priced cost at the site, largest first; 1 fork per setting
         control = the parent's own setting run again from the site
         settings are compared cache-neutral: cache reads and writes at the plain input rate

site                          setting                                   pass  calls  own USD  run-equivalent  cache-neutral  cache read/write  against parent
workflow:pipe::run / docs     control                                   1/1       1   0.0040          0.0120         0.0120               0/0            0.0%
                              providers.claude claude-haiku-5-5 high    0/1       1   0.0002          0.0082         0.0082               0/0    check failed
                              providers.codex gpt-6-luna high           1/1       1   0.0002          0.0082         0.0082               0/0          -31.7%  chosen
workflow:pipe::run / change   control                                   1/1       2   0.0080          0.0120         0.0120               0/0            0.0%
                              providers.claude claude-haiku-5-5 high    0/1       2   0.0042          0.0082         0.0082               0/0    check failed
                              providers.codex gpt-6-luna high           0/1       2   0.0042          0.0082         0.0082               0/0    check failed
workflow:pipe::run / plan     control                                   1/1       3   0.0120          0.0120         0.0120               0/0            0.0%
                              providers.claude claude-haiku-5-5 high    1/1       3   0.0082          0.0082         0.0082               0/0          -31.7%  chosen
                              providers.codex gpt-6-luna high           1/1       3   0.0082          0.0082         0.0082               0/0          -31.7%

screen   9 forks, 18 provider calls, USD 0.0492 priced
         the same 9 as whole runs, from the parent's recorded usage: 27 calls, USD 0.0852
tuned    /tmp/forkdemo/tune/tuned.patch: 2 sites changed
confirm  1 whole runs of the patched program: the check passed 1/1, 3 calls, USD 0.0044 priced, USD 0.0044 cache-neutral
result   1 of 1 whole runs of the tuned program passed the check at 36.7% of the parent's cache-neutral priced cost (USD 0.0120). The confirmation is on the same task and parent that chose the settings: not held-out evidence.
         Fork rows are screening evidence (inherited) and are not counted here. One parent: no rate is claimed.
```

The run id and the paths differ in every run; the stand-ins ignore the
effort. The stand-ins report the same token counts for
every model and no cache tokens, so the cache-neutral and metered figures
agree and the percentages say nothing about real models.

**Reading the report.** `check` is the site and field that decide, found by
type: the one command site whose record result has one `Bool` field
(`--check SITE[:FIELD]` when there are several). `order` is the order the sites
were screened in. In the table, `control` is the parent's own setting run again
from that step: when it fails, the site is `unstable`, keeps the parent's
setting, and no candidate is tried there. `pass` counts forks that completed
with the check true (and `--verify` exiting 0); `calls` and `own USD` are the
forks' own provider calls and priced cost; `run-equivalent` is what a whole run
with that setting would have cost (the parent's cost before the step plus the
fork's own), metered, and `cache-neutral` the same with cache reads and
writes priced at the plain input rate; `cache read/write` is the forks' own
cache tokens; `against parent` and `chosen` read the cache-neutral cost.
`chosen` marks the cheapest setting whose every fork passed and
whose run-equivalent cost is below the control's (a dearer one that passes
says `passes, not cheaper`; a fork that never reached the check says
`check not reached`).
`screen` compares the forks' spend with the same comparisons made as whole
runs. `tuned`, `confirm` and `result` are about the combined choice, run whole
from the first snapshot under new run ids: only those runs are a result. Forks
are screening evidence, one sample each on one shared prefix. When choices
that passed at their own steps fail together, a `combined` line says so,
`result` counts the failure, and `tune` exits 1: the patch is not confirmed,
as it is when the whole runs pass and do not cost less than the parent on
average, with `--confirm 0`, or after a stop before the whole runs. The
settings are chosen on forks; that the choice passes and is cheaper is
confirmed on whole runs only. The `result` line
also says the confirmation ran on the same task and parent that chose the
settings, so it is not held-out evidence.
After a stop (a cap, unmetered usage, Ctrl-C) a `stopped` line says how many
sites were not screened, and no patch is named unless it was written. A site whose setting is not a literal is listed on
a `skip` line and not screened; any other site `fork` would refuse refuses the
whole tune, by name, before any step runs.

**Prices.** Every figure is the attempts' recorded usage (`usage.json`) times
the packaged price table at ordinary rates, as `report` prices. A metered price
includes cache effects: the control repeats the parent's setting and reads the
cache the parent warmed, while a candidate writes it afresh, so on real models
metered prices make candidates look dearer than they are. `tune` therefore
chooses and confirms on the cache-neutral cost (input tokens, cache reads and
cache writes at the model's plain input rate, output at the output rate),
compares the confirmation runs with the parent's cache-neutral cost, and
reports the metered cost beside it; `--max-cost-usd` caps metered cost. Where usage is
missing, incomplete or unpriced, the figure is not known: `tune` refuses
(the parent's usage, a candidate's model) or stops (a fork's usage) with
`tune_unmetered` rather than count it as zero. `--max-calls` and
`--max-cost-usd` stop it between runs. `OUT/tune.jsonl` holds every row the
report is computed from; a fork's workspace is deleted after its row, its run
root and `fork.json` kept. [`tests/test_cli_fork.py`](../tests/test_cli_fork.py),
[`tests/test_cli_fork_refusals.py`](../tests/test_cli_fork_refusals.py) and
[`tests/test_cli_tune.py`](../tests/test_cli_tune.py) pin this behaviour.

### Readers

`report`, the dashboard scanner, the monitor classifier and scanner, the
watchdog probe and the usage-limit watcher share one read-only projection,
`orchestrator/workflow/evaluated/views.py::load_evaluated_view`, which
reconstructs the view from header, program and memo when `state.json` is
missing, stale or unparseable. Readers never append, repair or rebuild; a
preview or an explicit output of a reader is the reader's file, not a
mutation of the observed run; the one write of a reader is the operator
message a post from the dashboard's Chat tab creates for an ordinary
open-input call under `dashboard --write`, as `orchestrator message` does.
[Managed inputs](../specs/cli.md#managed-live-controls-target-240) go through
the executor's writer. `report` and the dashboard read the view
described (each reached row gains `call`, from which its label is built) and,
for a running step, the modification times of its attempt's output files (its
last output, which `monitor` also uses to report a quiet run `STALLED`); how
to use them on a live run is in
[Watch a running run](workflow_monitoring.md#watch-a-running-run).
`monitor --once --dry-run` reads and classifies; it is not an installed
service and sends nothing.

The shared watchdog probe remains a reader. The watchdog workflow's executable
route is retired; keeping its probe does not preserve that runtime.

## Runtime vs Authoring Boundary

This file describes runtime behavior.
For writing workflows and prompt patterns, use:
- `docs/orchestration_start_here.md`
- [Workflow Lisp guide](lisp_workflow_drafting_guide.md)
- [Typed Python guide](python_workflow_drafting_guide.md)

Use `docs/workflow_drafting_guide.md` only to translate or audit historical
YAML/YML definitions.

## Durable host request lifecycle (Target 2.40)

1. Reaching `request-input` prepares a typed question without dispatching a
   provider. A synchronized start freezes its ID, contracts, evidence, creation
   time and deadline before attempt views. One suspension row stops evaluation
   and returns exit `0`; no continuation or terminal runs.
2. Read-only pending/report/dashboard validates checked memo authority. Missing
   request view files do not change the request; elapsed wall-clock deadline
   remains observational until resume. A start without a suspension needs resume
   recovery, preserving its ordinal, ID and deadline, before host settlement.
3. Host answer/cancel takes the run writer lock and ordinary read-only resume
   preflight, then validates typed value, attribution, evidence and acceptance
   time. It commits only the inline reply. The resulting `interrupted` state
   means resume is needed. An identical retry reuses the commit without a row.
4. Resume validates the prefix and consumes the reply with full generic/branch
   provenance. Without a reply it exits suspended again, or commits runtime
   `EXPIRED` at/after the frozen deadline and continues immediately. All writer
   operations serialize with invalidation under the same lock.

Question/doc/producer inputs remain content-bound. Show-only file bytes are
presentation snapshots with an explicit recorded override for drift; the
existing semantic/path checks cannot be waived. Earlier suffix invalidation
retires later pending request IDs; no direct pending-request invalidation door
exists. The [state](../specs/state.md#evaluated-durable-host-input-target-240),
[IO](../specs/io.md#evaluated-host-input-io-target-240) and
[CLI](../specs/cli.md#evaluated-host-input-target-240) contracts define exact
publication, recovery and refusal behavior. Follow the [Lisp recipe](lisp_workflow_drafting_guide.md#durable-host-input)
or [Python recipe](python_workflow_drafting_guide.md) for executable commands.

Python-authored runs retain generated `.orc`/manifest rebuild paths. Resume
never imports the author module or rereads a build-time prompt template;
generated inputs must remain available and unmodified. Runtime document inputs
keep their ordinary divergence checks. Source maps provide initial diagnostic
attribution, while runtime reports name generated source and effect/request IDs.
