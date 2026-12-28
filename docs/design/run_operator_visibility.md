# Run Visibility For The Operator

**What this page is.** The design for what a person running a workflow can see and do
while a run is in flight, after it fails and when it is interrupted: live output of a
running call, readable rows in `report` and the dashboard, usage recorded by default, a
stall signal, and the messages and exit behavior around failure and interruption. It adds
no new view. It makes the four existing surfaces (the `run` console, `report`, the
dashboard, `monitor`) answer five questions from data the runtime already has.

**Status.** `Implemented`: every contract of this page is built and tested with stand-in
providers on a closed `PATH`:
[processes and interruption](#processes-and-interruption) (P1 to P3),
[live output](#live-output) (V1 to V3), [readable rows](#readable-rows) (R1 to R6, R2 and
R3 as amended), [usage by default](#usage-by-default) (M1 to M3),
[messages and launch](#messages-and-launch) (E1 to E5), the
[dashboard's presentation](#dashboard-presentation) (D1 to D5) and
[liveness](#liveness) (L1, L2). The limits each contract states stay: OMP calls, phased
providers and confined run-reference leaves have no readable stream; a process that cleared
its environment is outside P2's check; one `monitor` scan reports one stall per run. The
[open prerequisites](#open-prerequisites) and [open questions](#open-questions) remain open.
Not done: the plan's records tranche, item 1 (closing the dashboard proposal under
`docs/backlog/active/` and retiring the step-visit summaries draft). The
owner agreed to the direction ("yes; write up the design and plan"); an independent review
returned "accept after fixes" (no blocker, six majors), which this text carries. The
[plan's ledger](../plans/2026-11-29-run-operator-visibility-plan.md#ledger) records the
review, the rulings and what landed. For the implemented contracts the rules are
[specs/cli.md](../../specs/cli.md), [specs/observability.md](../../specs/observability.md),
[specs/state.md](../../specs/state.md), [specs/io.md](../../specs/io.md) and
[specs/providers.md](../../specs/providers.md); where this page and they differ, they state
what runs. "What Is True Today" below describes `main` as it is. The operator's guides are
[Watch a running run](../workflow_monitoring.md#watch-a-running-run) and
[Interrupt a run](../runtime_execution_lifecycle.md#interrupt-a-run). This page is not
copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts numbered below. It consumes,
and does not change, effect identity, the memo, resume and the single read model of
[evaluated execution](workflow_lisp_evaluated_execution.md). Each contract that changes
specified behavior names the spec section that must change with it
([Spec impact](#spec-impact)); the spec edit lands in the same change as the code.

## The Five Questions

| The operator asks | Answered by |
| --- | --- |
| Is it alive, or hung? | [L1, L2](#liveness), [P1](#processes-and-interruption) |
| What is it doing now? | [V1, V2, V3](#live-output), [R3](#readable-rows) |
| Which step is this, and which model runs it? | [R1, R2, R4](#readable-rows), [M2](#usage-by-default) |
| What has it used? | [M1, M3](#usage-by-default) |
| It stopped. What failed, where is the evidence, what do I run next? | [P2, P3](#processes-and-interruption), [E1 to E5](#messages-and-launch) |

## What Is True Today

What the code on `main` does; the behavior before this design, which the probes measured,
is in the [plan](../plans/2026-11-29-run-operator-visibility-plan.md#probes-that-shaped-the-plan).

- Processes (P1 to P3). Each provider call and command runs in a process group of its
  own. While a run evaluates on the main thread, SIGINT, SIGTERM and SIGHUP end every
  running call's group and raise `RunSignal` (`signals_end_calls` and `_end_run` in
  `orchestrator/providers/control.py`); `main` in `orchestrator/cli/main.py` returns 128
  plus the signal number (130 for Ctrl-C) after one `resume` line, in a serial step and in
  a parallel map alike. A timeout ends the call's group. `resume` and `invalidate` refuse
  `resume_attempt_process_alive` while a process carrying a pending attempt's
  locator is alive (`refuse_live_attempts` in
  `orchestrator/workflow/evaluated/resume_prefix.py`, over `attempt_processes` in
  `orchestrator/workflow/evaluated/attempt_processes.py`). Both skip a pending agent turn,
  which has its own recovery (`RESUME_EXEMPT`; the `exempt` argument in `memo.py`); `resume`
  also leaves a pending phased provider attempt to its own cleanup, `invalidate` does not.
- Live output (V1 to V3). `stdout.txt` and `stderr.txt` of a provider call, agent turn and
  command are created at launch and grow (`launch_provider` in
  `orchestrator/workflow/evaluated/providers.py`; `StepExecutor.execute_command` in
  `orchestrator/exec/step_executor.py`). Inside a parallel map each console line carries
  the item's label (`map_item` in `orchestrator/workflow/evaluated/attempts.py`). A call
  whose stdout is a Claude, Codex or `agy` transport writes `activity.txt`
  (`_activity_stream` in `orchestrator/workflow/evaluated/providers.py`,
  `ActivityStream` in `orchestrator/providers/observation.py`); the dashboard links it in
  place of that call's raw `stdout.txt` (`orchestrator/dashboard/attempt_files.py`).
  A failure the transport alone reports adds one `Provider error: <message>` line
  (`orchestrator/providers/session_transport.py`).
- Rows (R1 to R6). `load_evaluated_view(..., describe=True)` adds `call` on the read path;
  `effect_label` and `duration_text` in `orchestrator/workflow/evaluated/views.py` label
  rows and times for `report` (`orchestrator/observability/report.py`) and the dashboard.
- Launch and messages (E1 to E5). Manifest and `inputs.json` defaults beside the source
  (`apply_manifest_defaults` in `orchestrator/cli/defaults.py`); the extern-target check
  (`require_extern_targets` in `orchestrator/workflow_lisp/closed/artifact.py`); the
  `ended` line (`TerminalReporter.ended` in `orchestrator/cli/progress.py`); recovery
  commands prefixed `cd <workspace> && ` (`orchestrator/cli/recovery.py`).
- Usage (M1 to M3). A provider call without a session that names a built-in `claude*`,
  `codex*` or `agy` template launches its `<name>_metered` twin (`ProviderRegistry.plain_call`
  in `orchestrator/providers/registry.py`), so it writes `usage.json` and `activity.txt`;
  `<name>_plain` (`metered_templates`, same module) is the explicit unmetered call. The spend
  cap's check resolves the template the same way (`_unmeterable` in
  `orchestrator/workflow/evaluated/spend_cap.py`). `usage.json` records `requested_model`, and
  `report` prints a `model` line with the requested id beside the served one when they differ
  (`_model_text` in `orchestrator/observability/report.py`); an unpriced model shows its
  tokens and cost `unknown`.
- Dashboard (D1 to D5). The run list and run page of `orchestrator/dashboard/` follow
  D1 to D5; [specs/cli.md](../../specs/cli.md#evaluated-readers) states the layout,
  including that the content-security policy leaves no copy button.
- Liveness (L1, L2). `last_output` in `orchestrator/workflow/evaluated/views.py` gives a
  running row's `last_output_at`, which `report` and the dashboard show;
  `_classify_evaluated_run` in `orchestrator/monitor/classifier.py` reports `STALLED`, and
  the notification ledger keys it by step and attempt;
  [specs/cli.md](../../specs/cli.md#evaluated-readers) and
  [specs/observability.md](../../specs/observability.md) state the rules.
- Not yet: a provider call has no default deadline.

## Live Output

**V1. Attempt output files grow while the call runs.** `stdout.txt` and `stderr.txt` are
created exclusively when the process is launched and appended as bytes arrive. When the
call ends, the files hold exactly the bytes they hold today, are flushed to disk and are
closed. They are never rewritten. The rule "created exclusively, never overwritten" of
`specs/state.md` stands; what changes is when the bytes arrive.

- A file's existence does not mean the attempt ended. The memo's commit or failure row is
  the only completion authority, as today.
- An attempt that is killed keeps its partial files. The next attempt gets a new attempt
  directory, as today.
- The `--quiet` path is included: it moves to the process-with-readers path the other
  modes use, which also gives it a null stdin (E5).
- Commands follow the same rule, with one exception: when a redaction token is configured
  for the command's stderr, stderr is written at completion, after redaction, as today.
- A command's files are written by the runtime from the child's pipes, not by handing the
  child the file: a background grandchild would otherwise append after the command exited.
- Not covered: confined run-reference leaves and phased providers. They write their files
  when the call ends.

**V2. Console lines from a parallel map carry their item.** Inside a parallel map, each
console line of provider output is prefixed with the item's label, `r[1] | `, taken from
the `par-map:` segments of the identity the launch already holds (the pattern the runtime
already uses to recognize a map item, not a second parser). Lines are prefixed whole, at
every site that writes provider output to the console, including decoded assistant text
of metered calls. Output of a serial call stays byte-identical.

**V3. Every provider and agent call has a readable live stream.** Whatever CLI runs a
call, and whether it is a plain provider call or an agent turn, a person can read what it
is doing as it happens, in three places: the console, a file beside the attempt, and the
dashboard.

- **What "readable" is.** The assistant's text and one notice per tool call, in order, as
  plain text. It is the rendering the runtime already produces for session panes: the
  transport readers of Claude, Codex and `agy` each emit text and tool-activity events.
  The raw transport stream (JSON lines) is not the readable stream.
- **Where it is written.** The runtime appends that rendering to `activity.txt` in the
  attempt directory as it arrives, whether or not the console is quiet. A call whose
  stdout is already plain text (a `<name>_plain` or workflow-registered template) needs no
  second file: its `stdout.txt` is its readable stream.
- **Console.** The same lines, prefixed per item inside a parallel map (V2).
- **Dashboard.** The run page and the effect page link each attempt's readable stream and
  preview it while the call runs. The raw `stdout.txt` of a transport-stream call is not
  linked, which extends the 2026-11-11 ruling from agent turns to every such row; an agent
  turn, which shows nothing live today, gains its `activity.txt`. The file route still
  serves `stdout.txt` to someone who types its path.
- **`report`.** Each in-flight entry (R3) prints the path of its readable stream, so one
  call can be followed from a terminal with `tail -f`.
- **Detail of a tool notice.** A notice names the tool and gives a one-line summary of the
  call (the start of a command, a file path, a search pattern), with the home directory
  written `~` and cut to 80 characters ending in `…`: `→ <tool> <summary>`. A call that
  succeeds adds no line; one that fails adds `✗ <tool> failed` (owner, 2026-11-30: the
  two-line form was "too long / verbose"). Results, full command bodies and
  thinking payloads stay out. The owner approved the summary on 2026-11-29 ("tool summary
  ok"); it supersedes, for the readable stream, the part of the 2026-11-11 ruling and of
  today's display contract that omitted arguments. The summary is one line: newlines are
  replaced, control characters are sanitized as assistant text is, and nothing beyond the
  limit is kept. A truncated argument can still carry a secret; the readable stream is
  therefore labelled as unmasked provider output wherever it is linked.
- **Not covered yet:** OMP calls, phased providers and confined run-reference leaves. OMP
  has its own protocol and observation module; whether it can feed the same rendering is
  an [open prerequisite](#open-prerequisites).

The owner asked for this on 2026-11-29: "id prefer user to be able to see streams of all
agents / providers in a readable form". It also resolves a conflict: without V3, M1 would
make the dashboard link a raw stream the owner has ruled it should not link.

Consequence of V1 and V3: the dashboard's existing file links and previews show, for
every running effect, its readable stream, its stderr and a command's output, with no new
page.

## Readable Rows

**R1. The read model can describe a row.** `load_evaluated_view(..., describe=True)` adds
one optional key, `call`, to each row the replay reaches:

| Field | Present for | Source |
| --- | --- | --- |
| `source` | every reached row | the checked node's source span |
| `provider` | provider rows | the node's template id |
| `prompt` | calls with a prompt asset | the checked path |
| `slash_command` | [native commands](../../specs/providers.md#native-provider-commands) | the checked token alone, without the evaluated argument |
| `policy` | provider rows that set [visible call policies](../../specs/cli.md#evaluated-readers) | the evaluated operands |
| `command` | command rows | the command boundary name |
| `workspace` | rows launched outside the run workspace | the launch directory |
| `files` | committed rows | the path-typed leaves of the committed value |

Rules:

- `call` is computed on the read path only. It is not written to `state.json` and not
  journaled: the published view must stay byte-identical to a replayed one, and a start
  row is published without replay.
- Evaluated argv is never included; it can carry secrets.
- Only reached rows are described. Dependents of an invalidated effect and rows of a
  superseded program keep the bare identity.
- `report` and the dashboard pass `describe=True`. There is still one projection.

**R2. One label, used everywhere.** One function renders a row's label for `report` and
the dashboard; its map-item part is the function V2 uses:

```text
round 2 · carbon — agy · gemini-4-carbon · high
r[3] reviews/r4 — agy · gemini-4-carbon · high
```

The parts are the row's place in the program, when its identity has one; the map item and
its launch directory when the row is inside a map; then the provider template, model and
effort, or the command name. The place is the identity's segments after its `workflow:`
entry, without the structural segments (`then`, `else`, `body`, `#<n>`) and without the map
items the second part shows; `loop:<name>[N]` reads `round N`, and every other segment (a
binding name, a call frame `name=callee`, a case variant, `block`, `exhausted`) stays as
written, joined with ` · `; its last segment is dropped when it is the first name of the part
that follows (a binding named like its command), so no name is said twice in a row. Two calls with the same provider, model and effort then read
apart (coordinator's amendment of 2026-11-29, after the approved mock-up's
`round 1 · carbon — ...` rows). A row with no `call` is labelled
by its identity. The canonical identity is always shown with the label (a details line in
`report`, the title and the effect page in the dashboard), because `invalidate` takes it.

**R3. In flight is a set.** `report` prints an "In Flight" section listing every row whose
status is running, settling or suspended, in start order, each with its elapsed time,
attempt and the path of its readable stream (V3). In the dashboard these rows are rows of
the run page's steps column, each with its attempt and elapsed time, the first of them
selected so that its readable stream shows in the Activity tab (D2, D3), and the run list's
`Now` field names the first and how many more (D1); there is no separate cursor block.
`current_step` stays in the view,
documented as "the most recent start".

**R4. Items of one map are one group.** Rows of one parallel map fold into one group with
status counts: `map reports over r: 4 items — 3 completed, 1 running`. The dashboard uses
a native `<details>` element, open up to 8 items and closed above. Attempt file links move
to the effect page. `loop:` iterations are not grouped.

**R5. A finished row links what it produced.** The `files` of R1 are shown as links
through the dashboard's existing workspace file route, and as paths in `report`.

**R6. Values a person reads are formatted for a person.** `report` markdown prints inputs
as fenced JSON, not as a Python repr; both tools print durations as `8m 32s`; a running
row shows elapsed time so far.

## Usage By Default

**M1. A plain provider call is metered.** At launch, the name of a built-in template
resolves to its built-in `<name>_metered` twin when one exists
(`ProviderRegistry.plain_call(name)`), at the three places that read a plain call's
command or transport: the invocation builder, the spend cap's meterability check and the
usage transport lookup. `<name>_plain` names the unmetered command explicitly.

- Only built-ins are redirected. A template a workflow registers under a built-in's name
  is used as registered.
- Template data does not change, so the program digest and agent-session pins do not
  change. A run recorded before the change resumes unchanged; its new attempts are metered.
- `<name>_metered` keeps its meaning.
- Under metering the console shows decoded assistant text, and `stdout.txt` holds the raw
  transport stream. For ordinary file delivery, the validator reads the provider's
  `result.json`. For a [native provider command](../../specs/providers.md#native-provider-commands),
  the coordinator creates that result from the verified terminal reply.
  An [ordinary text call](../../specs/providers.md#ordinary-text-delivery)
  commits the verified reply inline. A stray result file has no effect.
- For ordinary file delivery, unreadable transport alone leaves usage unknown
  for Claude, Codex and `agy`. Native commands and text calls require a verified terminal
  reply. [Pi](../../specs/providers.md#pi-transport-and-sessions) also requires
  valid transport evidence of session identity and settlement for success.

Rejected: flipping the built-in templates themselves. The plain command is part of the
agent-session pin, so a run with an allocated agent would refuse with
`agent_policy_mismatch`.

**M2. The served model is recorded beside the requested one.** `usage.json` gains
`requested_model`. `report` prints `model X (requested Y)` when they differ. Claude and
`agy` streams name the served model; Codex's JSON stream is not known to, so a Codex row
shows the requested one.

**M3. An unpriced model shows tokens, not a guess.** A step whose model has no row in the
price table shows its tokens and model with cost `unknown`, and a spend cap refuses it as
`model_unpriced`, as today. No price is invented. Prices come only from a vendor's public
price page read on a recorded date. A `--price-table` option on `run` and `resume` (as
`report` has) would let a run cap an unpriced model; it is future work and not part of
this design. Codex `/review` reports partial usage and refuses
`--max-cost-usd`, as specified under
[native provider commands](../../specs/providers.md#native-provider-commands).

## Liveness

**L1. A running attempt has a last-output time.** `last_output_at` is the newest
modification time among the non-empty `stdout.txt`, `stderr.txt` and `result.json` of a
running attempt. `report` and the dashboard show it. It is a view of file times and no
authority. It reads file metadata under `effects/`, never file content; the spec's rule
that `report` reads only `usage.json` there is amended to say so.

**L2. `monitor` reports a stall of an evaluated run.** A run is `STALLED` when a running
attempt that has produced output has produced none for longer than `stale_after_seconds`.
The event names the step. Notification is deduplicated per attempt, so a later stall of
the same run is reported.

- An attempt that has produced no output yet is never classified as stalled. This is
  honest only because of M1: the plain `claude -p` command prints nothing until it ends,
  while its metered twin emits events throughout.
- A false stall is possible: a metered stream can be silent during one long tool run, and
  the default threshold is 900 s. `STALLED` therefore means "quiet for this long", and the
  message says so; it does not say "hung".
- A silent command or call is bounded only by a deadline. L2 complements `:timeout-sec`
  and does not replace it.

## Processes And Interruption

**P1. A call's processes end with the call.** On a timeout, and when the run receives
SIGINT, SIGTERM or SIGHUP, the runtime ends the whole process tree of each running call,
on the plain and the metered path alike. The plain path gets the process-group handling
the session path already has, together with the signal handling that makes a call in its
own group reachable: a call must never be moved into its own group before the run can
signal that group. This holds for a run evaluated on the main thread of its process (the
command line, the REPL, the Python SDK called from the main thread, and run-reference
children). Python can install signal handlers only there; a program that evaluates a run
from another thread must do its own signal handling, and its calls are not ended by a
signal to the process.

A run-reference child is a separate run with its own handlers; a signal sent only to the
parent process is not forwarded to it.

**P2. `resume` checks for a surviving attempt process before dispatch.**
The runtime scans same-user process environments for the attempt's
`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` or, for a native command or ordinary text call,
`ORCHESTRATOR_ATTEMPT_PROMPT_PATH`. A descendant can retain its locator after
the leader exits. The [CLI contract](../../specs/cli.md#resume-preflight-precedence)
defines the scan and its limits. If the scan finds a live process carrying
that attempt's locator, `resume`
refuses, names the process ids, prints the command that stops them and writes nothing. It
does not stop them itself. No new record file is needed. A pending phased provider attempt is
ended by its own exact-attempt cleanup when `resume` reaches it, so `resume` does not refuse for
it; `invalidate`, which runs no such cleanup, still refuses beside it. Neither command
refuses for a pending agent turn: its recovery reads the turn's own record and settles it.

**P3. An interrupt is reported as an interrupt.** Ctrl-C ends the run with exit status
130, no traceback, and one `resume` line, in a serial step and inside a parallel map
alike.

## Messages And Launch

**E1. A failure message carries what the operator needs to act.**

- An input binding failure names the input and says why in every case: missing, unknown
  name, missing record field, as a failed coercion already does.
- A result-contract violation includes the offending value or path.
- A `resume` or `report` hint is location-independent: `cd <workspace> && ...`.
- The dashboard prints the installed command name, `orchestrator`.

**E2. Missing prompt files and unknown templates fail before the first call.** `run`
checks before its first call, and `run --dry-run` checks, that every prompt asset file
exists and every provider template name resolves. A prompt's content stays editable
during a run. For [native commands](../../specs/providers.md#native-provider-commands)
and ordinary text calls, both check the dispatch route.
The CLI resolves installed skills at launch.

**E3. A run ends with one summary line** on stderr: outcome (completed, failed,
interrupted or waiting), elapsed time, run root. The
result value stays alone on stdout.

**E4. `inputs.json` beside the source is the default input file**, like the three
manifests already defaulted by name, and only when the command line gives neither
`--input-file` nor `--input`. The `using ...` line names it. A launch that passes any
input flag behaves as today, so a kit that already has an `inputs.json` beside its source
and binds its inputs by flags does not change.

**E5. A quiet provider does not inherit the orchestrator's stdin.** With `--quiet`, an
argv-mode provider gets a null stdin, as the streaming path already gives it.

## Dashboard Presentation

The owner judged the dashboard's look unacceptable on 2026-11-29 and approved a mock-up of the run list and the run page the same day (a private design artifact; its two source files are kept with the plan's task files). These contracts restyle the two existing pages; they add no route except query parameters.

**D1. The run list is one readable row per run.** A status chip, the workflow as its directory and file name, the workspace and the local start time, what is happening now in words (the in-flight rows' labels, the failing row and its error code, or the result), step counts and elapsed time. The row links to the run page. Filter links narrow the list by status. Raw run ids and ISO timestamps are not on this page.

**D2. The run page shows the run at a glance.** A summary bar (status, workflow, workspace, run id, start, elapsed, steps done, usage; the steps done are counted over the rows that are not invalidated, and the invalidated rows are counted after them, as `report` counts them apart), and the steps as cards: a parallel map is one card with its count line and one row per item, each row with a status icon, its label (R2), its produced file or attempt number, and its time.

**D3. The selected step's output sits beside the steps.** One panel with six tabs (Activity, Prompt, Result, Errors, Chat, designed in [the chat tab design](dashboard_chat.md#level-1-the-command), and Source, which shows the step's form in its `.orc` file and whose rules are in the [CLI readers](../../specs/cli.md#evaluated-readers)), chosen by query parameters. Activity shows the tail of the step's readable stream (V3), labelled as unmasked provider output for a provider-class row. The default selection is the first in-flight row, else the last failed row, else the last row, among the rows that are not invalidated when the run has any; an invalidated row's panel says that its result is not part of the run's outcome.

**D4. A running run's pages refresh themselves.** A page whose run is running reloads every 5 seconds and keeps its selection; a page whose run has ended does not. There is no client framework and no build step. A reload of the whole page is the accepted first form.

**D5. The dashboard stays what it was in every other respect.** It is read-only and executes nothing (the one write, a message posted from the Chat tab under `dashboard --write`, belongs to [the chat tab design](dashboard_chat.md#level-2-the-message-box)); every value from a run is escaped; no page makes an external request; path safety, the file route and the link policy are unchanged.

## What This Makes Harder

- The view has two shapes: a described view has `call`, the published `state.json` does
  not. If `state.json` ever becomes an interface, these facts must move to the memo.
- A built-in template's `command` is no longer exactly what a plain call launches.
- `stdout.txt` of a provider becomes a raw transport stream that includes tool arguments
  and results. On disk the exposure is earlier and more detailed, not wider. In the
  dashboard it would be wider, which is why V3 withholds the link.
- Every transport-stream call writes a third output file, `activity.txt`, and the display
  contract of `specs/observability.md` grows from session panes to every provider call.
- Partial output files remain after a kill.
- About 70 tests pin plain argv, terminal text or `unknown` usage and must be retargeted.

## Spec Impact

| Contract | Spec text that changes |
| --- | --- |
| V1 | `specs/state.md`: attempt files exist from launch and grow until exit. `specs/io.md`: the evaluated command and provider IO sections that say when the files are written |
| V3 | `specs/state.md` (a new attempt file), `specs/observability.md` (the display contract extends from session panes to every provider and agent call and to a file, and a notice gains a truncated summary of the call), `specs/cli.md` (evaluated readers: the dashboard's link policy), `specs/security.md` if it states that policy |
| V2, P3, E3, E4 | `specs/cli.md`: console line grammar, interrupt exit status, summary line, default input file |
| R1 to R6 | `specs/cli.md` (evaluated readers), `specs/observability.md` (report) |
| M1, M2 | `specs/providers.md` (metered templates and usage) |
| L1 | `specs/cli.md` (evaluated readers: `report` and the dashboard read file times under `effects/`) |
| L2 | `specs/observability.md` (monitor classification of evaluated runs) |
| P1, P2 | `specs/cli.md` (resume preflight and its refusal table), `specs/providers.md` (termination) |
| E1, E2 | `specs/cli.md` (message texts; what `run` and `--dry-run` check) |
| E5 | `specs/providers.md` (stdin of an argv-mode call) |
| none | Corrections of drift, made: `specs/observability.md` and `specs/cli.md` described `--stream-output` as the enabling flag while streaming is the default and the flag changes nothing; `specs/cli.md` and the capability matrix said the SDK `run()` takes no cap, and it accepts the `run` options |

## Evidence Required Before Promotion

Each contract becomes `Implemented` on tests that use stand-in providers on a closed
`PATH` and no real provider:

- V1: a stand-in prints, then blocks; the prefix is in `stdout.txt` while the row is
  `running`; after release the final bytes equal an unpatched run's. The same for a
  metered stand-in, a `--quiet` run and a command. Kill mid-attempt, then `resume`:
  `attempt-2` commits.
- V2: two parallel items; every console line carries its label; a serial run's console
  bytes are unchanged.
- V3: for a stand-in replaying a captured stream of each of Claude, Codex and `agy`, as a
  plain call and as an agent turn, `activity.txt` holds the assistant text and one notice
  per tool call, with a summary of at most 80 characters on one line and no result body,
  while the row is `running`; the run page links and previews it and does
  not link `stdout.txt`; two parallel items have two separate files.
- R1 to R6: a parallel run described with `describe=True` and not without; N running
  items give N in-flight entries; one group per map; a produced file is served.
- M1, M2: usage for plain names; a registered template that shadows a built-in is not
  redirected; a run recorded under plain templates resumes with the same digest; a
  recorded pending agent turn recovers; a stand-in answering with another model id shows
  both.
- L1, L2: classifier tests with an injected clock: quiet after output is `STALLED` naming
  the step; fresh output and no output are not.
- P1: SIGINT, SIGTERM and SIGHUP to a run with a plain and with a metered stand-in that
  has a descendant: no process of the call survives.
- P2: a surviving stand-in of attempt 1 makes `resume` refuse and name it; after it ends,
  `resume` proceeds.
- P3 and E1 to E5: one test per behavior, through the public command line.

The carried-over usability checks of the retired dashboard proposal are the acceptance
test of the whole: on a running parallel run, a person can identify the active provider
and model, find the latest failure and its stderr, open a produced file, and copy a
`report` and a `resume` command that work.

M1 also needed one live Codex call before the default changed: the metered Claude template
ran live on 2026-11-12 and `agy_metered` on 2026-11-24. The Codex call was made under the
plan's gate on 2026-11-29 ([ledger](../plans/2026-11-29-run-operator-visibility-plan.md#ledger)).

## Open Prerequisites

- **P2 and processes that drop their environment.** Settled as a stated limit: the scan
  finds a process by an environment variable, a stand-in descendant started with a cleared
  environment is invisible to it, and `specs/cli.md` (resume preflight, step 10) says such
  a process is outside the check. Whether the provider CLIs' own long-lived descendants
  keep the variable was not re-checked against a real CLI; if one is found that does not,
  P2 needs the process-group record this design first proposed.
- **OMP and V3.** Whether OMP's observation module can feed `activity.txt` is open; OMP
  calls have none.

## Non-Goals

- No new dashboard route beyond the two restyled pages of "Dashboard Presentation", no
  summary written by a model, no control action from the dashboard (the Chat tab's message
  form and browser terminal are [another design's](dashboard_chat.md)), no persistent index.
- No default call deadline and no `:timeout-sec` on `command-result`. Both are reasonable
  and are left as an open question.
- No token cap as a second kind of cap, and no `--price-table` on `run`.
- Usage of killed attempts and of run-reference children stays `unknown`.
- The unused summary observers and their historical flags are not removed here.

## Owner Decisions

1. **The readable stream (V3).** Settled on 2026-11-29 in two answers: every provider and
   agent call has a readable live stream, and a tool notice carries a truncated one-line
   summary of the call.
2. **Whether `<name>_plain` should exist.** It gives no usage and no stall signal. The
   design assumes it exists as an escape hatch.

## Open Questions

1. Should `run` take an invocation-scoped default call deadline, and `command-result` a
   `:timeout-sec`?
2. Should the label show the template id (`claude_unrestricted_workspace`) or the extern
   alias (`providers.claude`)? This page assumes the template id.
3. Should failed rows get a duration? It changes the published `state.json`.

## Alternatives Rejected

- **Put `call` in the published view.** It breaks two tested invariants: a start row is
  published without replay and must equal the replayed bytes, and the view of a recorded
  run is byte-identical to its `state.json`. Journaling the facts in `started` rows
  changes authority: the memo reducer refuses unknown fields.
- **Reuse the tmux observation pane for every call.** It is stdout only, a display
  projection, needs tmux, opens only for agent programs and is disabled for parallel items.
- **Flip the built-in templates to metered.** See M1.
- **A new per-attempt record of the process group for P2.** The environment scan already
  exists, survives the leader's exit and needs no new file. A leader's start time cannot
  be read once the leader has exited, which is the case P2 exists for.
- **A dashboard live panel fed by a note-taking model**, as the removed Summary Hub had.
  The text the console already shows answers the question at no cost and with no second
  source of truth.
