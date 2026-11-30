# A Chat Tab On The Run Page: Implementation Plan

**Status: Plan in execution.** T1 (level 1) is built, reviewed and on `main`; T2 is in
implementation; T3 to T5 are not started. The owner asked for the tab on 2026-11-29; the
[ledger](#ledger) holds the request and the coordinator's rulings. It plans levels 1 and 2 of the
[design](../design/dashboard_chat.md) and the open-input launch mode they need. Level 3, a
terminal in the tab, is not built: it is an [open owner decision](#user-input-conditions). It is
a plan, not a contract and not copy-safe guidance. Behavior is owned by `specs/` and by the
design's contracts I, O, A, B and S. Read against `main` at `1e17aa68`. No task makes a provider
call; every run uses stand-ins on a closed `PATH`. The live checks are
[gated](#gated-live-checks) and none of them is approved.

## What The Owner Can Do After Each Tranche

"Claude plain call" is a `provider-result` bound to `claude_unrestricted_workspace`. The other
Claude built-ins (`claude`, `claude_sonnet_summary`, `claude_haiku_summary`) take the prompt in
argv and are in the "other" column.

| After | Claude plain call | Codex plain call, `agy` call, other Claude templates | Agent turn | Phased call, OMP call |
| --- | --- | --- | --- | --- |
| **T1** level 1 | On the Chat tab of a step: the readable stream, one line that says why the call cannot be messaged, and commands to copy. Live: `tail -f` on the stream. Ended: `claude --resume <id> --fork-session`, when the call recorded a session id (every call bound to a built-in name records one; a `<name>_plain` call does not) | The same. Ended: `codex fork <id>`, or `agy --conversation <id>` with the note that it appends to the conversation, on the same condition | The stream and the reason `agent_turn`. No continue command until the fork probes pass | Phased, live: a read-only `tmux attach` line. OMP: the stream where there is one. No continue command |
| **T2** open input | Nothing new to do. `run --chat` and `resume --chat` exist; a call launched under them keeps its input open, ends as before and leaves `messages/` in its attempt directory. The tab's line for a run started without the flag says to stop it and `resume --chat` | Unchanged: `--chat` does not change how these launch | Unchanged | Unchanged |
| **T3** operator messages | **Send a message from a terminal** to a live call of a `--chat` run: `orchestrator message RUN_ID "text"`. The message shows in the stream as `Operator (name): text`, the reply follows, `report` counts it, and the tab lists it with its state and shows the command with the run and step filled in | Cannot be messaged. The tab says why | Cannot be messaged | Cannot be messaged |
| **T4** web form | **Send it from the tab**, under `dashboard --write`, from a browser on the same machine (or through an SSH port forward that keeps the port number), after entering the secret the dashboard printed | Unchanged | Unchanged | Unchanged |
| **T5** reach | Unchanged | Nothing until a gate passes: `agy` after G2 and a design revision; Codex only if G3 shows a route | Unchanged | Unchanged |

Not delivered by any tranche: a terminal or TUI in the tab; messages to agent turns, phased calls
or Codex calls.

**Goal:** a person watching a run can follow a live call from the run page, send it a message
while it runs, and continue an ended call's conversation in their own terminal.

**Approach:** five slices in the design's order, each mergeable alone. The tab is one more entry
in the run page's tab table; open input is one argument of M1's `plain_call` and one writer in
the executor; a message is a file in the attempt directory. One new production module in the
whole plan (`orchestrator/workflow/evaluated/operator_messages.py`); everything else extends the
page, stream, attempt-file and registry code that exists. What this makes harder is listed in the
[design](../design/dashboard_chat.md#what-this-makes-harder).

**Not in this plan:** level 3; messages to agent turns or phased calls; stopping a turn to
redirect it; any dashboard action other than creating one message file; a chat client in the
terminal; `codex app-server`; open input as the default.

**Roadmap position.** A line outside the phases of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md), asked for by the owner on
2026-11-29 (roadmap owner decision 21). It displaces no phase.

## Prerequisites

| Prerequisite | State | Needed by |
| --- | --- | --- |
| The redesigned run page (run visibility Tranche 7) | On `main` | T1 |
| The readable stream `activity.txt` (run visibility Tranche 1) | On `main` | T1 |
| **M1**: metering by default through `ProviderRegistry.plain_call` ([run visibility plan, Tranche 3](2026-11-29-run-operator-visibility-plan.md#tranche-3-usage-by-default-design-m1-to-m3)) | On `main` | T2.4, T2.5 and T2.7 directly; T3 through T2. T1 does not need it |
| G1a, the scripted capture of Claude's stream input | Run; [result](#ledger) | T2 |
| The fork design's `_FORKS` table ([plan](2026-11-29-provider-session-context-plan.md)) | On `main` | Nothing. T1 task 2 added the interactive commands (`INTERACTIVE_CONTINUE`) beside `_TRANSPORTS`, and `_FORKS` landed beside them; the move into one table is not done ([ledger](#ledger)) |

## Rules For Every Task

A tranche brief repeats these; they are stated once here.

- Work in an own worktree on a branch, from its root. No `git stash`: set work aside with a WIP
  commit. Commit with pathspecs (`git commit -- <paths>`), with no assistant attribution and no
  `Co-Authored-By` line.
- Tests never reach a real provider CLI. A test that launches a provider installs a stand-in and
  gives its subprocesses `closed_path(...)` from `tests/agent_session_shims.py`. No task sets
  `ORC_TEST_ALLOW_REAL_PROVIDERS`.
- Run tests as `/home/ollie/miniconda3/bin/python -m pytest -n 6 --basetemp <dir>/t <selector>`,
  with `PYTHONPATH` set to the worktree root and `<dir>` a short private directory made with
  `mkdir -m 700`. After the narrow selector: `--dist=worksteal --sample 10` in the same form.
  Tests added or renamed: `--collect-only` on their modules.
- Every task writes its failing test first and shows it failing for the stated reason.
- A function's cyclomatic complexity is at most 12. `_execute`,
  `_run_bound_controlled_invocation` and `DashboardApp.handle` gain no branches: new logic goes
  into helpers.
- No test asserts literal prompt text. A test of the tab reads a reason by its code and a command
  by its argv, not a sentence's wording.
- A workflow launched from the main checkout must not be running when `main` is fast-forwarded.
- Spec text, the capability matrix row and the code land in the same change.

## Tranches

Task ids are `T<tranche>.<n>`. Every task has one implementer and one review. The selector is
what the task's own tests run under.

### T1: Level 1, the tab, the reasons and the commands (design A1 to A5)

**Goal.** A fifth tab that shows, for the selected row, one state line, the readable stream as
Activity shows it, and the commands that apply. The dashboard stays read-only.

**Prerequisites.** None. All four tasks can start now.

**Files.** `orchestrator/dashboard/run_page.py` (`TABS`, a `_chat` entry in `_TAB_CONTENT`; it
reads the row's payload from `detail.state["steps"]`, as `_result` does, so `DashboardStep` gains
no field); `orchestrator/dashboard/commands.py` (the reason of a row and its follow, attach and
continue commands, as pure functions; the unused `CommandSet.tmux` slot is used or removed);
`orchestrator/providers/registry.py` (the interactive continue command per CLI, beside
`_TRANSPORTS`); `orchestrator/dashboard/server.py` (the module's route text only). Tests in a new
`tests/test_dashboard_chat_tab.py`, with readers added to `tests/dashboard_html.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T1.1 | `tab=chat`; the state line with one reason code; the follow command `tail -f <path>` of `views.readable_stream` for a live row. Reasons for the rows a kit run has: a live plain call by its template's CLI and input mode (`run_without_chat`, `prompt_in_argv`, `cli_reads_prompt_once`), a command row (`not_a_provider_call`) | Each row kind shows exactly one reason code; a live row shows the path `report` prints; an unknown `tab` still falls back to Activity | `tests/stand_in_kit.py` (`block`, `ok`), a command step from `tests/test_dashboard_server.py::_failing_run` | `tests/test_dashboard_chat_tab.py -k "reason or follow"` |
| T1.2 | The continue command of an ended row (A4): the session id read by the CLI's transport codec from at most 64 KiB of the attempt's `stdout.txt` (whole lines only), shown only in its CLI's shape, as `cd <launch directory> && <command>` from the new per-CLI table, with the reason `call_ended`; `agy` with the note that it appends; `no_session_id` and no command otherwise | A captured stream gives the command with its id; a stream without an id, a plain-text stdout, an id that is not a canonical UUID (for `agy`, not `[A-Za-z0-9][A-Za-z0-9_-]*`) and an id that starts with `-` give `no_session_id` and no command; the command has no permission-bypass flag | The kit built with `metered=True`, mode `replay` with the stream fixtures under `tests/fixtures/provider_usage/` and `tests/fixtures/agy/` and, for Codex, the lines the `codex` shim of `tests/agent_session_shims.py` prints, then released | `tests/test_dashboard_chat_tab.py -k continue` |
| T1.3 | The remaining rows of the reach table: a live phased row's `tmux -S ... attach -r` line, built only from a reservation `InteractiveTerminalReservation.from_dict` accepts (`phased`, `no_session_id` when ended); an agent turn (`agent_turn`, live and ended, no command); an OMP row and a template the registry does not know (`no_open_input`) | Each row shows its command or exactly one reason; a `phased-attempt.json` with a forged token, namespace or boot id shows no command | `tests/workflow_evaluated_phased_helpers.py` with `tests/fixtures/providers/fake_phased_interactive.py`; `tests/agent_session_shims.py` for agent turns | `tests/test_dashboard_chat_tab.py -k "phased or agent or omp"` |
| T1.4 | A5 pinned, and the documents: `specs/cli.md` (evaluated readers: the fifth tab, the reasons, the commands, what the page reads under `effects/`), [run visibility](../design/run_operator_visibility.md) D3 (five tabs), the capability matrix's dashboard row | The Chat tab's response headers equal the Activity tab's for the same row; no body holds a `<script`, `<form` or `<iframe`; a POST is still 405; the file routes and the other four tabs are byte-identical to before for one recorded run | The kit | `tests/test_dashboard_chat_tab.py -k posture` |

**Decisions the tasks take as given.**

- **One reason per row.** A2 lists the reasons and the reach table names more than one for some
  rows; the tab shows the first that applies: `not_a_provider_call`; `agent_turn`; for an ended
  row, `call_ended` when it has a continue command and `no_session_id` when it has none; for a
  live row, `phased`, `no_open_input`, `prompt_in_argv`, `cli_reads_prompt_once`,
  `run_without_chat`, `input_closed`; none for a live row that accepts messages. This is the
  plan's reading of A2.
- T1 ships every reason of A2. `run_without_chat` is the reason of a live plain call whose
  template is a Claude built-in with the prompt on standard input and whose attempt has no
  `messages/`. Until T2 lands its sentence says only that the call cannot be messaged, because
  `resume --chat` does not exist yet; T2.5 changes the sentence and replaces the template test by
  the registry's input-flag table.
- The `orchestrator message` line of A3 and the message list of A1 arrive with T3.5.
- The continue command on agent turns arrives after the fork probes; it is
  [deferred](#deferred-with-t5).

**Closes.** A1 (without the message list), A2, A3 (without the message line), A4 (without agent
turns), A5.

**End-to-end check.** In a scratch directory, the kit's workflow through `python -m orchestrator`
on a closed `PATH`: `run` with a blocked metered Claude call; `dashboard --workspace ws`; fetch
`?step=<identity>&tab=chat` and read the reason and the `tail -f` line, and run that line;
release the call; fetch again and read the continue command.

**Gate.** The four selectors, the sampled suite, the end-to-end check, and a review that confirms
no response differs in headers from today's.

### T2: Open input (design I1 to I6)

**Goal.** Under `run --chat` or `resume --chat`, a plain call of `claude_unrestricted_workspace`
is launched with its input kept open and closed by the rule of I3. Nobody can send a message yet;
an unattended run behaves as before.

**Prerequisites.** M1 for tasks 4, 5 and 7; it is on `main`. Without it, tasks 1, 2, 3 and 6 could be built.
Tasks 1, 2 and 6 can also be merged (a test fixture, a codec callback nobody passes, and a usage
rule for a stream shape no call produces today). Task 3 is reviewed on the tranche branch and
merges with tasks 4 and 5: a kept-open input path is not put on `main` without its caller.

**Files.** `tests/stand_in_kit.py` and a fixture directory `tests/fixtures/providers/claude_stream_input/`;
`orchestrator/providers/session_transport_claude.py` (and the factory in `session_transport.py`);
`orchestrator/providers/types.py` (one optional field on `ProviderInvocation`);
`orchestrator/providers/executor.py` (a second stdin writer and its close rule, as helpers);
`orchestrator/providers/registry.py` (input flags in `_TRANSPORTS`, the argument of
`plain_call`); `orchestrator/providers/usage.py` (`_claude`); `orchestrator/cli/main.py` and the
path `stream_output` already takes (`cli/commands/run.py`, `resume.py`, `evaluated.py`,
`workflow/evaluated/runtime.py`, `effect_execution.py`, `providers.py`).

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T2.1 | The fixture and the `converse` stand-in. The fixture is G1a's two captures and the argv that produced them, reduced before it is committed: only the line kinds and keys the codec, the close rule and the usage reader read. The captures hold the owner's hook output, tool, plugin, skill and MCP server lists, working directory and credential expiry; none of that is committed. `converse` is a mode of the kit's stand-in that branches before the script's `sys.stdin.read()`: it reads input lines, re-emits each with `isReplay`, answers, prints a `result` line whose key order and `user_message_uuids` are the fixture's, records the lines it received, and writes the result bundle and exits 0 at end of input. Variants: a first turn that blocks until released and folds the lines that arrived into one `result` (the captured behavior); never acknowledging a later line; an undecodable line; ignoring end of input; exiting before any `result` | The stand-in driven by a pipe, with no orchestrator, shows each variant; its line kinds and keys equal the fixture's | itself | `tests/test_stand_in_kit.py -k converse` |
| T2.2 | The Claude codec frames a user line (one JSON object and a newline, whatever the text holds) and reports each `result` event's `user_message_uuids` through an optional callback; an unreadable stream is reported once | Both fixture streams report the sent uuids; a replayed `user` line yields no text and no tool notice; `command_lifecycle` and `rate_limit_event` lines are ignored; text with a newline, a quote and a control character frames as one line that decodes to the same text | the fixture | `tests/test_provider_session_transport_claude.py -k "frame or acknowledg or replay"` |
| T2.3 | The executor's open-input writer (I2, I3, I5): `ProviderInvocation` carries an optional open-input value (the framing function, the source of further messages, the quiet period and the exit grace). The writer writes the prompt line and keeps the pipe; it closes at the first `result` when nothing else was written, at a `result` that has acknowledged every written line, after the quiet period following a `result`, at once on an unreadable stream, and returns when the process ends. A process alive after the grace is ended as a timeout ends it and the call fails. `_write_controlled_stdin` and the one-shot path do not change | An invocation built by hand over the `converse` script: closes at the first `result` and exits 0; an unacknowledged line closes after the quiet period (a short one, passed in); an undecodable line closes at once and the call ends as a one-shot call; a process that ignores end of input is ended after the grace, the call fails and no process of its group is left; a process that exits before any `result` fails as today and no writer thread outlives it; `:timeout-sec` ends the tree while the input is open | `converse` and its variants, through `ProviderExecutor.execute` | `tests/test_provider_open_input.py` (new) |
| T2.4 | After M1. Claude's input flags join `_TRANSPORTS`; `plain_call(name, open_input=...)` returns the open-input command for a built-in whose prompt travels on standard input and whose CLI has input flags, and the metered command otherwise | The open-input argv of `claude_unrestricted_workspace` equals the fixture's recorded argv but for the model, effort and budget values; every other built-in, and a template a workflow registers under a built-in's name, resolves as without the argument; template data and the program digest do not change | none | the test module in which M1 tests `plain_call`, `-k open_input` |
| T2.5 | After M1. `--chat` on `run` and `resume`, carried like `stream_output` to `launch_provider`, which asks `plain_call` for open input, creates `messages/` (mode `0700`) at launch and `messages/closed` before the input closes and before every terminal record. T1's `run_without_chat` sentence names `resume --chat` | Through `main()`: with `--chat` the stand-in's argv has the input flags and its first input line carries the prompt and a `uuid`; without it argv is as before; the committed value, the program digest and the attempt's file names (but for `messages/`) equal those of a run without the flag, and `prompt.txt` holds the same bytes; the Codex and `agy` items of the same map launch as before; a run started without the flag resumes with it, and the reverse; `closed` exists after commit, failure, timeout and an unreadable stream | the kit with `converse` installed as `claude` | `tests/test_workflow_evaluated_chat_launch.py` (new) |
| T2.6 | **Closed without code** by the coordinator's ruling of 2026-11-30 ([ledger](#ledger)). Its first step found a one-shot Claude stream with three `result` lines (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`), so the `complete: false` rule would have changed calls that are not messaged. Each later line's `modelUsage` and `total_cost_usd` there are running totals (output tokens 10,922, 11,113, 11,204; cost USD 0.0305, 0.0314, 0.0323), so I6 keeps today's rule: the last line's usage, complete | Already pinned: `tests/experiments/test_seed_set_real_cli.py::test_one_call_with_three_cumulative_results_is_priced_at_its_last` | none | none |
| T2.7 | After M1. The documents: `specs/providers.md` (the open-input command, when it is used, the prompt as first input line, when the input closes, the usage rule), `specs/cli.md` (`--chat`), `specs/state.md` (attempt directories: `messages/`, `closed`), a capability matrix row for open-input calls (stand-ins only; G1b not run) | The end-to-end check below | the kit | none of its own |

**What T2 makes harder.** A messaged call's usage is read from its last `result` line as complete
(I6, as ruled on 2026-11-30). If the totals do not run across turns started by input lines, a
messaged call under `--max-cost-usd` is undercounted until the reader is revised; gate G1b
[checks it](#gated-live-checks).

**Closes.** I1 to I6, and the creation half of O2.

**End-to-end check.** The kit's workflow with `converse` as `claude`, through
`python -m orchestrator`: `run --chat`, kill it mid-call, `resume --chat`, `report`; then the
same without `--chat`; compare the outputs, the committed values and the attempt directories.

**Gate.** The selectors, the sampled suite, the end-to-end check, and the whole suite before the
merge (it changes what a launch does).

### T3: Operator messages and `orchestrator message` (design O1 to O6)

**Goal.** A person sends a message from a terminal to a live open-input call; the run delivers
it, records what it did, shows it in the stream, and `report` and the tab say the step was
steered.

**Prerequisites.** T2, and through it M1 (on `main`). Before T2 lands: task 1 and the `report` half of task
4 can be built against `messages/` directories a test makes by hand; they merge with the
tranche, since nothing creates such a directory before T2.

**Files.** One new module, `orchestrator/workflow/evaluated/operator_messages.py` (send, scan,
outcome, reader states, counts), used by the launch, the command, `report` and the dashboard;
`orchestrator/workflow/evaluated/providers.py` (`launch_provider` gives the executor the message
source; `orchestrator/providers` does not import the module);
`orchestrator/cli/main.py` (the parser, `PUBLIC_COMMANDS`) and
`orchestrator/cli/commands/human_input.py` (the command's function beside `input answer`'s, with
its `_run_root` and refusal printing); `orchestrator/workflow/evaluated/views.py`
(`report_snapshot`) and `orchestrator/observability/report.py`;
`orchestrator/dashboard/run_page.py` and `commands.py`. Tests in a new
`tests/test_operator_messages.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T3.1 | The module (O2, O3's limits, the reader rule). A message file is created atomically and exclusively under the next free number; the limits are checked (UTF-8, no NUL, 8,000 bytes, 100 messages); a sender refuses when `closed` exists. The outcome file is created exclusively. A reader shows `recorded`, `offered` or `offer_failed`, and a message without an outcome as `offer_failed`, `call_ended`, when its attempt has a terminal record or its run is not live | Two senders get two numbers; a message over a limit is refused and writes nothing; a message after `closed` is refused with `input_closed`; the three states and the `call_ended` rule | none (files under `tmp_path`) | `tests/test_operator_messages.py -k files` |
| T3.2 | Delivery in the launch (O3, O4). The message source looks twice a second, decides from the numbers it has handled, kept in memory; for each new file it writes one user line, then the outcome `offered`, then `Operator (<by>): <text>` to `activity.txt` and, unless quiet, the console, sanitized as assistant text is. A write error on an operator line is `offer_failed`, `write_failed`, and the call goes on; an outcome that cannot be written cancels the call through `ProviderExecutionControl.request_cancel`; an unreadable stream leaves unwritten messages `offer_failed`, `stream_unreadable`; after `closed` it looks once more | A message file created while the stand-in blocks reaches it as one line, appears once in `activity.txt` and reads `offered`; text with a newline, a quote and a control character arrives as data; a broken pipe on an operator line leaves the call's outcome unchanged; with `messages/` made read-only after the message file exists, the call is cancelled and the stand-in received the line once | the blocking `converse` variant | `tests/test_operator_messages.py -k deliver` |
| T3.3 | The command (O1): `orchestrator message RUN_ID TEXT [--step IDENTITY] [--by NAME] [--state-dir DIR]`. Without `--step` it addresses the only in-flight row whose attempt has `messages/` and no `closed`, and refuses when there are none or several; it refuses `call_not_running` when the row is not in flight or the run's writer does not hold the run lock; it waits up to 10 seconds for the outcome, prints it, and exits 0 for `offered`, 1 otherwise. It takes no lock | Through `main()`: a message sent while the stand-in blocks prints `offered` and exits 0; two in-flight calls without `--step` are refused and name both; a killed run answers `call_not_running`, and a message file left in its attempt reads `offer_failed`, `call_ended` | the kit with `converse` | `tests/test_operator_messages.py -k command` |
| T3.4 | The record (O5, O6). `report` prints `operator messages: N offered, M offer_failed (attempt K)` for a provider row with message files, and its JSON form carries the counts per step and for the run; a row without `messages/` prints nothing | Kill mid-call and `resume --chat`: attempt 2 receives nothing from attempt 1 and commits; `invalidate` reruns the step without the messages; the counts in both forms; the expected reports of the recorded runs are byte-identical | the kit with `converse` | `tests/test_operator_messages.py -k "resume or report"` |
| T3.5 | The tab: the messages of the row's attempts, grouped by attempt, each with its state (A1); the `orchestrator message` line with the run and the step filled in, for a row that accepts messages (A3); the reasons `input_closed` and `call_ended` | A live open-input row shows the line and no reason; the same row after its input closed shows `input_closed`; an ended row lists its messages with their states; message text holding markup is shown escaped | the kit with `converse` | `tests/test_dashboard_chat_tab.py -k message` |
| T3.6 | The documents: `specs/cli.md` (the `message` command, its refusals and exit statuses, the list of public commands), `specs/state.md` (`messages/` is written partly by a process that is not the run writer; what `resume` does with it), `specs/observability.md` (the operator entry in the readable stream, the report's counts), a capability matrix row for operator messages, the monitoring guide | The end-to-end check below | the kit | none of its own |

**Closes.** O1 to O6; the rest of A1 and A3.

**End-to-end check.** The design's acceptance check on a stand-in run, through
`python -m orchestrator`: `run --chat` with a blocked call; `message RUN_ID "stop after the first
file"`; the entry and the stand-in's reply appear in the path `report` prints; the step commits;
`report` shows the count; the Chat tab lists the message as `offered`.

**Gate.** The selectors, the sampled suite, the end-to-end check, the whole suite before the
merge. Then G1b, when approved: until it has run, the matrix rows say "stand-ins only".

### T4: The web form and the write path (design B1 to B4, S1 to S9)

**Goal.** Under `dashboard --write`, the Chat tab of a row that accepts messages has a form that
creates one message file. Without the flag the dashboard is what it was after T3.

**Prerequisites.** T3 merged. The ruling is that the form ships after `orchestrator message` has
been used from a terminal: T4 can be built once T3 is merged, and merges after G1b has passed or
the owner has sent a message to a real call from a terminal.

**Files.** `orchestrator/dashboard/server.py` (the flag, the bind check, the credential,
`do_POST`, the two `chat/` routes, the response headers; `DashboardApp.handle` gains optional
`headers` and `body`); `orchestrator/dashboard/preview.py` (the policy with one frame);
`orchestrator/dashboard/run_page.py` (the form, the frame); `orchestrator/dashboard/file_pages.py`
(`page`: no self-reload for the form's page); `orchestrator/cli/main.py` and
`orchestrator/cli/commands/dashboard.py` (`--write`). No new module. Tests in a new
`tests/test_dashboard_write_path.py`, against a real `make_dashboard_server` on a loopback port.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T4.1 | S1 to S3 and the headers of S7: `dashboard --write`; the refusal to serve when the bound address is not loopback (exit 2, with the reason); a 256-bit secret per launch, in memory, printed on its own line after the address; HTTP Basic on every route under the flag, compared in constant time, 401 with a challenge otherwise; `Referrer-Policy: same-origin`, `Cache-Control: no-store` and `Cross-Origin-Resource-Policy: same-origin` on every response | Without the flag every page and header is as before and a POST is 405. With it: no credential and a wrong one are 401 on every route, the file route with `?raw=1` included; a bind to a non-loopback address exits 2; the secret is in no page, no log line and no argument | none | `tests/test_dashboard_write_path.py -k "credential or bind or headers"` |
| T4.2 | S4, S5, B2: `POST /runs/<workspace>/<run>/chat/messages`, form-encoded, at most 16 KiB; `Origin` must name a loopback host with the dashboard's port (a missing one is refused); `Sec-Fetch-Site`, when present, `same-origin` or `none`; today's `Host` check; a token that is an HMAC, under the launch secret, of the route, the run, the step and the attempt; then `operator_messages` send with `via: "dashboard"` for the attempt the form was shown for, and `303` back to the tab | A wrong, missing and `null` `Origin` are 403; a cross-site `Sec-Fetch-Site` is 403; a token made for another route, run, step or attempt is 403; a body over the limit is 403; a good post creates one message file and changes nothing else under the workspace; a post for an ended attempt writes nothing and answers the tab with `call_ended`; the step is looked up among the run's rows and an unknown one is 404 | the kit with `converse` | `tests/test_dashboard_write_path.py -k post` |
| T4.3 | B2 to B4 and the rest of S7: the form (one text area, one button, the step, the attempt and the token hidden); the page that holds the form does not reload itself; the stream sits in a frame, `chat/stream?step=<identity>`, that reloads every 3 seconds while the row is live and shows the end; the run page adds `frame-src 'self'` and `form-action 'self'`, the frame route sends `frame-ancestors 'self'`; `script-src 'none'` on every page. Without `--write` the tab shows the `orchestrator message` line and neither form nor frame | The form appears only under the flag and only for a row that accepts messages; the form page has no refresh and the frame has one while the row is live and none after; the header pair `Referrer-Policy: same-origin` and the `Origin` check hold together on the page that holds the form; no response holds a script | the kit with `converse` | `tests/test_dashboard_write_path.py -k "form or frame"` |
| T4.4 | **The security review, as its own task.** A reviewer who did not write T4.1 to T4.3 is told to attack the diff, not to confirm it, with a running `dashboard --write` over a stand-in run. The brief lists at least: a form post from a page on another local port; a rebinding `Host`; `Origin: null` from a sandboxed frame; a missing `Origin`; a replayed token against another attempt, step, run and route, and after a restart; traversal and odd characters in the workspace, run and step segments; a body without a length, over the limit, or of another content type; `HEAD`, `OPTIONS`, `PUT` and a method override; every read route without the credential; the secret or the `Authorization` header in a log line, a page, the process list or a redirect; a bind to `0.0.0.0`, `::`, a name that resolves elsewhere, `::1` and `127.0.0.2`; message text as an argument, a path, an environment variable or markup (NUL, CR, LF, 8,001 bytes, the 101st message); the frame inside another origin's page; a state change by GET; the `Location` of the `303`. Each finding gets a failing test and a fix by the implementer, then a second look | The reviewer's findings, as tests | the kit with `converse` | `tests/test_dashboard_write_path.py` |
| T4.5 | The check by hand in a real browser, and the documents. The Python client does not compute `Origin` or `Sec-Fetch-Site` as a browser does, and a frame's reload cannot be tested without one. The check: a stand-in `run --chat` with a blocked call; `dashboard --workspace ws --write`; open the Chat tab in a browser, enter the secret; type a message and send it. Pass: the browser returns to the tab with no 403; the message file exists with `via: dashboard`; the entry and the reply appear in the frame within a few seconds, without a reload of the page and without losing text typed in the box meanwhile; the browser's network panel shows the post's `Origin` naming the dashboard's address and port and `Sec-Fetch-Site: same-origin`. The browser's name and version go in the ledger. Documents: `specs/cli.md` (`dashboard --write`, the two `chat/` routes), `specs/security.md` (dashboard content isolation: the read-only rule holds without `--write`; with it, the one write of S5, the credential, the checks of S4, the frame policy; the sentence that durable host input has no dashboard write endpoint stays true and is said to stay true), the matrix's dashboard row | The check's four observations | the kit with `converse`; no provider | by hand |

**A point for T4.3 and T4.5.** B3 says the frame's reload address "ends in a fragment that names
the stream's last line". A reload whose address differs from the frame's current one only in its
fragment is a move inside the document: the browser fetches nothing and the stream would stop
updating. T4.3 therefore makes the reload address differ in its query as well (the stream's size
in bytes), which keeps B3's wording true. This is reasoned from the navigation rules, not tested;
T4.5's third observation tests it. If the frame still does not update, T4 stops and B3 returns to
design.

**Closes.** B1 to B4, S1 to S9.

**End-to-end check.** T4.5's check, and the same post from a Python client against
`python -m orchestrator dashboard --write`.

**Gate.** The selectors; T4.4 closed with no open finding; T4.5 passed and recorded; the sampled
suite; the whole suite before the merge.

### T5: Reach to `agy` and Codex (a gated stub)

No task and no code. This section records what must happen before either becomes a tranche.

| Reach | Gate | What the gate must show | Then |
| --- | --- | --- | --- |
| `agy` open input | G2, not approved; it also needs the owner's word for the Google login, which the credential rule does not name | How print mode takes the first prompt beside stream input; the input line's shape; exit at end of input | The design gains `agy`'s contract lines (I1's scope, the line codec, the close rule) and a reviewed revision; then tasks like T2.2, T2.4 and T2.5 for `agy` |
| Codex live messages | G3, not approved; the design expects it to fail | Whether `codex queue` reaches a running `codex exec` | If it does: a design revision first. If not: nothing is built; `codex app-server` is an owner decision of the design |

<a id="deferred-with-t5"></a>**Deferred with T5: the continue command on agent turns (A4).** It
needs the fork design's probes P1 and P2 (not approved) and one check per CLI that makes no model
request: open the interactive fork, leave it, compare the source file's digest. Until then an
agent turn's row shows `agent_turn`.

## Order And Dependencies

```text
T1: done, on main (four tasks; no M1)
T2: in implementation; M1 has landed, so T2.1 to T2.7 run in the table's order
T3: T3.1 buildable now; after T2: T3.2 → T3.3 → T3.4 → T3.5 → T3.6  then G1b (not approved)
T4: after T3 is merged; merges after G1b or the owner's own use
T5: after G2 or G3 is approved and passed, and a design revision
```

T1 and the first tasks of T2 touch disjoint files and run in parallel. T2.3 edits
`orchestrator/providers/executor.py` and T2.4 `orchestrator/providers/registry.py`, which M1 and
the fork plan also edit, in other functions: whichever lands second rebases. T3.5 and T4.3 edit
the files T1 created; they follow it.

## Verification

Per task: its failing test, then its selector, then the sampled suite. Per tranche: the
end-to-end check through `python -m orchestrator` on a closed `PATH`, because every tranche
changes a reader or the runtime. Before a merge to `main`: the whole suite, in tmux. An
implementer's report quotes the command output; a reviewer who did not write the task reads the
diff against the contract ids the task closes.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task: Opus 5.5
high, by an agent that did not write it. A task that turns out to need a new architectural
decision returns to design. The coordinator inspects each diff and its verification output before
merging, and runs no live check without a ledger row that approves it.

## Gated Live Checks

None is approved. Each needs its own approval and a ledger row, with the commit it runs on,
before its first call. Each reports measure-free figures only. A call the vendor refuses for a
usage limit is not counted and ends the check unanswered; an attempt cut off mid-call counts.
The models, calls and caps are the [design's](../design/dashboard_chat.md#gated-live-checks).

| Check | Establishes | Cap | State |
| --- | --- | --- | --- |
| G1a | Claude stream input by a direct scripted call | 2 `claude-haiku-5-5` calls, effort `low`, USD 0.50 priced | **Run**, 2 calls, USD 0.00855 priced; the approval is used up |
| A third scripted call under G1a's script: a line written after the first `result` line, the input kept open until a second | Whether a second `result` line's usage covers the first turn (design I6; T2.6's rule) | Proposed: 1 `claude-haiku-5-5` call, effort `low`, USD 0.25 priced | Not approved. Since the ruling of 2026-11-30 a call with two `result` lines reads the last one as complete; G1b also checks it |
| G1b | The same through `orchestrator run --chat` and `orchestrator message`, on the merged T3 | 2 `claude-haiku-5-5` calls, effort `low`, one more on an infrastructure failure; USD 0.50 priced | Not approved |
| G2 | `agy` stream input | 2 `gemini-3.8-flash` calls, effort `low`; 60,000 input tokens; the owner's Google login | Not approved; needs the owner's word |
| G3 | Whether `codex queue` reaches a running `codex exec` | 2 `gpt-6-luna` calls, effort `low`; USD 0.10 priced; the Codex CLI's ChatGPT login | Not approved |
| Fork probes P1 and P2 | Owned by the [fork plan](2026-11-29-provider-session-context-plan.md#probe-tranche) | That plan's | Not approved |

## User-Input Conditions

- **Level 3** (design, owner decision 1): stop at the level 1 command, a real terminal in the
  browser, or a terminal-backed launch mode as its own design. The design recommends the first.
  Open; no tranche depends on it.
- **Codex live messages through `codex app-server`** (design, owner decision 2): open;
  recommended not now.
- **Approval of each live check** above, when its tranche is reached; G2 also needs the owner's
  word for the Google login.
- **When T4 may merge.** This plan reads "after `orchestrator message` has been used from a
  terminal" as: after G1b has passed, or after the owner has sent a message to a real call. The
  owner can say otherwise.
- The design's two open questions (open input as the default; which attempts' messages the tab
  lists), if a task cannot proceed on the assumption the design states.

## Terminal Blocker Conditions

- M1 changes shape: `plain_call` does not land, or lands without one place where a plain call's
  command is resolved. T2.4 and T2.5 stop and I1 returns to design. T1 is not affected.
- T2.6's search finds a one-shot Claude stream with two `result` lines: the usage rule returns to
  design before it changes calls that are not messaged. (It did; the 2026-11-30 ruling keeps the
  last line's usage, complete.)
- T4.5 shows that a real browser refuses the post or that the frame does not update: T4 stops
  before the merge and S4, S7 or B3 returns to design.
- T4.4 leaves a finding that cannot be fixed inside S1 to S9: T4 does not merge.
- A tranche cannot keep a named invariant (the program digest and a step's input digest
  unchanged by `--chat`; the memo without a new field; `script-src 'none'` on every page; the
  dashboard without `--write` byte-identical to the one before T4): it stops and returns to
  design. No test is disabled to pass it.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Owner: "could we have a 'chat' tab where if the provider / agent is active we drop into chat/tui and are able to message the agent? (if the step already completed this would be a noop or equiv to 'activity'", then "draft design / plan for levels 1-3; then dispatch". No provider spend approved for the design. |
| 2026-11-29 | Design written (`69368534`): the prerequisite is a call whose input stays open under `run --chat`, not the tmux mode, which serves phased Codex calls only. |
| 2026-11-29 | Independent design review (Opus 5.5 high): ready with changes; 2 critical (form posts refused under `Referrer-Policy: no-referrer`; an idle rule that could hang a run), 8 important, 9 minor; six statements about today's code wrong or too firm. |
| 2026-11-29 | Coordinator's rulings. Every critical, important and minor finding is taken as stated, except the one on level 3. Level 3: no live headless call has a TUI, so a terminal in the tab cannot give "drop into the TUI of an active call", and the designed text screen was a web shell with little live use; the terminal routes are removed from the design and level 3 is recorded as an owner decision with three options; levels 1 and 2 proceed; the owner was told and asked. The write path is accepted for level 2 and ships after `orchestrator message` has been used from a terminal. A native session id is shown on the tab only in its CLI's own shape. |
| 2026-11-29 | Spend approved by the coordinating session under the budget delegation of 2026-11-12, for G1a only: at most 2 `claude-haiku-5-5` calls at effort `low` on the owner's subscription login, USD 0.50 priced, by a direct scripted `claude -p`. G1b, G2, G3 and the fork probes are not approved. |
| 2026-11-29 | Design revised (`6663935c`): level 3 not built; the close rule bounded; the record's crash and write-failure cases; level 1 first; the fork design cited. Not applied, with evidence: a continue command for OMP calls (no evaluated run writes the session link). |
| 2026-11-29 | **G1a run**, started 21:41 local: 2 `claude-haiku-5-5` calls, effort `low`, subscription login, `claude` 2.1.332; priced USD 0.00394 and 0.00461, USD 0.00855 of the 0.50 cap. Gate passed. The captures are kept, untracked, under `.tmp/chat-g1a-2026-11-29/` of the main checkout (`sent<n>.jsonl`, `out<n>.tsv`, `exit<n>`, `closed<n>`, `second2`); they hold the owner's hook output and tool lists and are not committed as they are (T2.1). Shown: the input line is accepted; every sent line is re-emitted with its `uuid` and `isReplay: true`; each `result` line lists the uuids it consumed; a line written during a tool call joined the running turn (one `result`, `num_turns` 2, one reply to both); the process stayed alive while its input was open and exited 0 about 0.3 s after the close; the one `result` line's usage covers both model requests of its turn; `--max-budget-usd` and `--effort low` are accepted. The script's pattern for the `result` line never matched, because that line's first key is not `type`, so both calls kept their input open until the wait ran out (120 s and 103 s after the `result`); the pattern is corrected in the design. |
| 2026-11-29 | `main` merged into `opvis/chat` (`fa789c1c`). Design updated with the captured facts (`ac49cec2`): I2, I3 and I6 restated as established. One reading differs from the coordinator's summary of G1a: neither call produced a second `result` line, so "usage is cumulative" is shown inside one turn only; I6 keeps `complete: false` for a stream with two `result` lines, and a third scripted call is proposed above, not approved. |
| 2026-11-29 | This plan written (planning agent, no code, no provider call). Found while planning and carried as tasks or conditions: B3's fragment-only reload (T4.3, T4.5); A2 names more than one reason for some rows, and T1's reasons name commands that later tranches add (T1's decisions); the captures hold owner data (T2.1); `complete: false` and the spend cap (T2). |
| 2026-11-30 | **T1 built and reviewed** on `opvis/chat` (T1.1 `a94a19e9`, T1.2 `3977ecd6`, T1.3 `ecb96262` and `7f85c7ff`, T1.4 `35cf40d7`, review fixes `fe088666`; review by an agent that did not write it). `main` merged in with five conflicts, both sides kept; `main` fast-forwarded to `adf6c82e`. Checks before the merge: the dashboard modules (159 passed), the fork-session and Chat modules (126 passed), the sampled suite (seed 661670: 2,591 passed, 104 skipped). The whole suite, which [Verification](#verification) requires before a merge, was not run before it; it was run after it, on the merged tip (the "Whole suite" row below). |
| 2026-11-30 | **Whole suite** on `main` at `65d2f40c` (T1 merged, later changes documents only), `pytest -q -n 16 --dist=worksteal`: 26,058 passed, 1,021 skipped, 2 xfailed, 4 failed in 25 min 21 s under load from other sessions' suites. The four failures are the nanobragg reference-harness tests (`tests/test_demo_nanobragg_reference_harness.py`, `tests/test_demo_nanobragg_entrypoint_reference_harness.py`), which fail on `main` without this work. |
| 2026-11-30 | M1 and the fork design's `_FORKS` table are on `main`. `INTERACTIVE_CONTINUE` and `_FORKS` stand side by side in `orchestrator/providers/registry.py`; the prerequisite table's "whichever lands second moves them into one table" is not done. Coordinator's reading: they hold different things (the interactive command a person runs; the native store a headless fork is looked up in), so the move is left until a task needs both. |
| 2026-11-30 | T2 dispatched (Opus 5.5 high) on branch `chat/t2`, from `main` at `adf6c82e`: stand-ins only, no provider call. |
| 2026-11-30 | Coordinator's rulings on T2's review. **R2:** the exit grace (I3.3, I4) counts from the later of the input's close and the last stream event, so a call whose stream goes on after its first `result` (a one-shot call can run turns of its own) is not failed while it works; a process silent for the whole grace after the close is still ended and fails `provider_open_input_not_exited`. **R3:** I6's `complete: false` rule is dropped and T2.6 closed without code: its stop condition fired on `tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`, whose later `result` lines carry running totals (output tokens 10,922, 11,113, 11,204; cost USD 0.0305, 0.0314, 0.0323); the usage of a stream with several `result` lines is the last line's, complete, as the reader does today. Still not established: whether the totals also run across turns started by input lines in stream-input mode (G1b). |
| open | **Owner decision, level 3:** stop at the level 1 command (recommended), a browser terminal, or a terminal-backed launch mode. |
