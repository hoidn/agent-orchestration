# A Chat Tab On The Run Page: Implementation Plan

**Status: Plan in execution.** T1 (level 1), T2 (open input), T3 (operator messages), T5's `agy`
reach with the task turn of two-turn calls, and T6 (the browser terminal) are on `main`; gates G1a,
G1b and G2 are run, and `agy` under two-turn was confirmed live once. T4 (the message box on the
tab): T4.1 to T4.3 are built on branch `chat/t4`, not merged; T4.4 (the attack review) is done and its
findings are fixed; T4.5 (the check in a real browser) is open. Not done: T6.7, the owner's twelve-step check of the terminal in a browser, as a
recorded check. The owner asked for the tab on 2026-11-29 and decided
level 3 on 2026-11-30; the [ledger](#ledger) holds both and the coordinator's rulings. It plans
the three levels of the [design](../design/dashboard_chat.md) and the open-input launch mode
level 2 needs. Level 3, a link to a terminal in the browser for an ended call's conversation, is
tranche [T6](#t6-the-browser-terminal-design-x1-to-x10). The link to a live interactive task
turn's pane is tranche T2 of the
[interactive calls plan](2026-11-30-interactive-provider-calls-plan.md) (on `main`); a live
headless call has no terminal, and this plan plans none. It is
a plan, not a contract and not copy-safe guidance. Behavior is owned by `specs/` and by the
design's contracts I, O, A, B, S and X. Read against `main` at `1e17aa68`. No task makes a provider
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
| **T4** web form | **Send it from the tab**, under `dashboard --write`, from a browser on the same machine (or through an SSH port forward that keeps the port number), after signing in as `orc` with the secret the dashboard printed: a text box and a Send button replace the `orchestrator message` line, the stream updates in a frame every 3 s while the page itself stays put, and a message for an attempt that has ended is not written and the tab says so (T4.1 to T4.3 built on `chat/t4`; T4.4 done; T4.5 open) | Unchanged | Unchanged | Unchanged |
| **T5** reach | A two-turn call of it takes messages in its task turn | `agy` (plain, and two-turn in its task turn): **send it a message** as for the Claude plain call; it runs as a turn of its own after the running one. Codex only if G3 shows a route; other Claude templates unchanged | Unchanged | Unchanged |
| **T6** browser terminal (needs T1 only) | Ended: under `dashboard --terminal`, **open the continued conversation in a browser tab**, from a link above the command, after entering the user and password the dashboard printed. It is a tmux session: closing the tab keeps it, the link opens it again, quitting the CLI ends it, and a new one starts only after the operator has answered the terminal's question. The command text stays | The same for `codex fork`, and for `agy --conversation`, which appends to the call's own conversation | Unchanged: no continue command, so no link | Unchanged: a phased row keeps its `tmux attach` line and gets no link |

Not delivered by any tranche: a terminal or TUI for a live call; messages to agent turns,
phased calls or Codex calls.

**Goal:** a person watching a run can follow a live call from the run page, send it a message
while it runs, and continue an ended call's conversation in their own terminal or in a browser
tab.

**Approach:** six slices, each mergeable alone: five in the design's order, and the browser
terminal, which needs only the first. The tab is one more entry
in the run page's tab table; open input is one argument of M1's `plain_call` and one writer in
the executor; a message is a file in the attempt directory; the terminal is `ttyd` beside the
dashboard and a wrapper that runs the command the tab displays. Two new production modules in the
whole plan (`orchestrator/workflow/evaluated/operator_messages.py` and
`orchestrator/dashboard/terminal.py`); everything else extends the
page, stream, attempt-file and registry code that exists. What this makes harder is listed in the
[design](../design/dashboard_chat.md#what-this-makes-harder).

**Not in this plan:** a terminal for a live headless call (the design's level 3, option (c)); a
browser link to a live phased pane (withdrawn);
messages to agent turns or phased calls; stopping a turn to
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
| `ttyd` and tmux on the machine where `--terminal` is used (probed: `ttyd` 1.7.4, tmux 3.4) | Installed on the owner's machine; not dependencies of the package | T6 where it runs, and T6.7. T6.3 tests the real tmux and the real `ttyd` and skips the group whose program is missing; every other test uses stand-ins |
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

### T5: Reach to `agy` and Codex

`agy` is built (2026-11-30, on `chat/agy`, the coordinator's rulings A to G in the [ledger](#ledger));
Codex stays gated.

| Task | Built | Commit |
| --- | --- | --- |
| T5.1 | The reduced G2 fixture (`tests/fixtures/providers/agy_stream_input/`); the kit's `converse` stand-in as `agy`: a turn per line, a line queued during a turn runs next, `user_input` steps, cumulative usage | `a64d9764` |
| T5.2 | `agy`'s line codec (`frame_input_line`), its `result` acknowledgments, and `OpenInput.by_count` (revised by T5.7: a `result` acknowledges the lines whose `user_input` step began) | `eedf0b8e` |
| T5.3 | `_TRANSPORTS` gains `agy`'s input flags; `open_input_argv` puts them before `-p ""`; a plain `agy` call under `--chat` opens its input, the explicit twins do not | `c27dd42e` |
| T5.4 | The task launch of a two-turn call of `claude_unrestricted_workspace` or `agy` opens its input; `closed` when it ends; the contract launch resumes the id it printed | `d86396ba` |
| T5.5 | The Chat tab: no reason and the message line for such a live call; `orchestrator message` reaches it unchanged | `28f43d14` |
| T5.6 | Design, specs, matrix, guide and this plan | `a961ba2a` |
| T5.7 | Review rulings R1 to R5 (ledger): no quiet close while an `agy` line's turn runs; two mutation pins; acknowledgment by `user_input` steps; two-turn and `offered` text | on `chat/agy-2` |

| Reach | Gate | What the gate must show | Then |
| --- | --- | --- | --- |
| `agy` open input | G2, **run and passed** | How print mode takes the first prompt beside stream input; the input line's shape; exit at end of input | Built (T5.1 to T5.6). A live `--chat` run of a two-turn `agy` call messaged mid-turn is the confirmation left, not approved |
| Codex live messages | G3, not approved; the design expects it to fail | Whether `codex queue` reaches a running `codex exec` | If it does: a design revision first. If not: nothing is built; `codex app-server` is an owner decision of the design |

<a id="deferred-with-t5"></a>**Deferred with T5: the continue command on agent turns (A4).** It
needs the fork design's probes P1 and P2 (not approved) and one check per CLI that makes no model
request: open the interactive fork, leave it, compare the source file's digest. Until then an
agent turn's row shows `agent_turn`.

### T6: The browser terminal (design X1 to X10)

**Goal.** Under `dashboard --terminal`, the Chat tab of an ended plain call has a link that opens
its continued conversation in a browser tab: a tmux session behind `ttyd`, which survives closing
the tab. Without the flag the dashboard is what it was. A live phased row keeps T1's attach line
and gets no link.

**Prerequisites.** T1, which is on `main`, and nothing else. T6 does not depend on T2, T3, T4 or
T5, on `--chat`, on `orchestrator message` or on the write path (`--write`, design S1 to S9), and
none of them depends on it. `ttyd` and tmux are needed where the option is used, not by the
package or the suite. No task calls a provider and none spends, the check by hand included, so
T6 has no gated live check.

**Files.** One new module, `orchestrator/dashboard/terminal.py`: `ttyd`'s argument list and
environment, its start and end, the link, the session name, and the wrapper
(`python -m orchestrator.dashboard.terminal`). `orchestrator/dashboard/run_page.py` (`_chat`);
`orchestrator/dashboard/server.py` (`serve_dashboard` starts and ends `ttyd`; `DashboardApp` is
given the link builder; `handle` gains no branch); `orchestrator/cli/main.py` and
`orchestrator/cli/commands/dashboard.py` (`--terminal`). `orchestrator/dashboard/commands.py`
does not change: the tab and the wrapper take the continue command from `chat_state` as it
returns it, the one command under the reason `call_ended`. Tests in a new
`tests/test_dashboard_terminal.py`, with the stand-in scripts it installs.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T6.1 | The names, the link and `ttyd`'s launch (X2 to X4, X6), as pure functions in `terminal.py` that start nothing. The step digest (the first 32 hexadecimal digits of the SHA-256 of the identity); the session name (`orc-chat-` and 16 digits of the SHA-256 of a JSON array of the resolved workspace root, the run directory name, the identity and the session id, the id read from the continue command at the place `INTERACTIVE_CONTINUE` puts it); the link for a port and a base path, or none when the run directory's name is outside `[A-Za-z0-9._-]{1,128}`; `ttyd`'s argument list and environment for a port, a base path, a password and the roots | Names differ when the root, the run, the step or the session id differs, are equal otherwise, and match `orc-chat-[0-9a-f]{16}`. The link is `http://127.0.0.1:<port>/<path>/` with exactly three `arg` values, each inside the pattern, for an identity of 400 bytes that holds `+`, `&`, `;` and `%`; a run directory named `a b` or `x;` has no link. The argument list equals X2's, word for word: `-d 1`, `-i lo`, the port, `-b`, `-c`, `-O`, `-a`, `-W`, the three `-t`, then the running interpreter, `-P`, `-m`, the module and the roots as one JSON list in the given order, and no `-m` of `ttyd`'s own. The environment has `PYTHONPATH` equal to the parent directory of the imported `orchestrator` package and no result locator | The kit with `replay`, as T1.2 | `tests/test_dashboard_terminal.py -k "name or link or launch"` |
| T6.2 | The wrapper (X4 to X6): `python -P -m orchestrator.dashboard.terminal <roots as JSON> <workspace id> <run directory> <step digest>`. No option parsing; exactly three request arguments, each inside the pattern; refused when its input is not a terminal; the run found among the scanned roots as `DashboardApp._find_detail` finds it, the row by its digest, the command from `chat_state` only under the reason `call_ended`; the launch directory resolved inside the workspace root and entered; `tmux -L orc-chat has-session -t =<name>`; without a session, pending input discarded (`termios.tcflush`), the command, its directory and what it means printed, control characters replaced, and one line read: `y` goes on, anything else ends; the wrapper's `PYTHONPATH` removed; then the process is replaced by `tmux -L orc-chat new-session -A -s <name> -- env -u ORCHESTRATOR_OUTPUT_BUNDLE_PATH -u <variable> ... sh -c 'cd -P -- "$1" && [ "$(pwd -P)" = "$1" ] || { printf "\n[the launch directory changed; nothing was started; press Enter to close] "; read -r _; exit 2; }; shift; "$@" || { s=$?; printf "\n[exited with status %s; press Enter to close] " "$s"; read -r _; }' sh <directory> <words>`. A refusal prints one fixed line with a code and exits 2 | Under a pseudo-terminal. Refused, with nothing started and nothing of the request in the output: zero, two and four request arguments; `--help`, `-L`, `a;`, `../x`, an empty argument, one of 129 bytes, a digest that is not 32 hexadecimal digits; an unknown workspace id, run and digest; a row whose reason is not `call_ended` (a live call, an agent turn, a phased row, a stream whose id is not of its CLI's shape); a launch directory that is missing, or a symlink that leads outside the workspace root; an input that is a pipe. Without a session: a bare Enter, `n`, another line and the end of input start nothing; `y` and Enter written before the question appears start nothing; `y` and Enter after it make the stand-in `tmux` record exactly the argument list above, whose words after `env -u ...` equal `chat_state`'s `argv` and hold no permission-bypass flag, with the launch directory as its directory and no `PYTHONPATH` of the wrapper's in its environment. With a session (the stand-in's `has-session` exits 0): no question. A directory name that holds an escape character is printed without it | The kit with `replay`; a stand-in `tmux` on `closed_path` that records its arguments, directory and environment and answers `has-session` as the test sets | `tests/test_dashboard_terminal.py -k wrapper` |
| T6.3 | The real programs (X2, X3, X6 to X9), two groups, each skipped where its program is not installed. No new behavior is expected. **tmux:** T6.2's wrapper under a pseudo-terminal, against a private tmux server reached through `TMUX_TMPDIR`, a short directory made with `mkdir -m 700` (tmux refuses a long socket path), and a stand-in `claude` that records its arguments, directory and environment and waits for a line; every test ends with `kill-server`. **`ttyd`:** the real `ttyd` started with T6.1's argument list on a free loopback port, a stand-in command in the wrapper's place that records its arguments, and a websocket handshake written with `socket` (no new dependency) | **tmux:** after `y` and Enter a session of the expected name exists and the stand-in ran once, in the launch directory, with the displayed words. A hangup of the client leaves the session; a second wrapper attaches with no question and no second launch. When the stand-in exits 0 the session is gone, and the next wrapper asks again. When it prints an error and exits 3, the session stays with that error and the status line on its screen, a second wrapper attaches to it and starts nothing, and after Enter the session ends and the next wrapper asks again; a CLI that is not installed shows status 127 the same way; a word holding spaces, quotes and `$(...)` reaches the stand-in as one unchanged argument and runs nothing. The stand-in's environment has no `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` when the wrapper's has one, and when the server was started by a client that had one, and no `PYTHONPATH` of the wrapper's. No file under the run root changed. **`ttyd`:** a request without the password gets 401 with `realm="ttyd"`; with it, the base path answers 200 and `/` answers 404; a websocket handshake gets 101 under the base path with the right `Origin`, and no 101 for a missing, a foreign and a `null` `Origin`, nor outside the base path; the three `arg` values of the link reach the stand-in command decoded; `ttyd`'s output, through all of this and a wrong token, holds neither the password, nor its base64, nor the base path; on a taken port it exits and its output names the bind error | Real tmux and a stand-in `claude` on `closed_path`; real `ttyd` with a stand-in command | `tests/test_dashboard_terminal.py -k "session or ttyd"` |
| T6.4 | `dashboard --terminal` (X1 to X3, X8, X9). The refusal of a bound address that is not loopback; `ttyd` and `tmux` looked up on `PATH`; a free loopback port; the password and the base path; `ttyd` started from the main thread with T6.1's argument list and environment, its standard error the dashboard's, and the parent-death signal; started when a GET of the base path answers 401 with `realm="ttyd"` and the child is alive, within 5 seconds, else exit 2; the terminal's host and port, the user, the password and the sentence about a shared machine printed once on standard output; a `finally` that ends `ttyd` and prints the commands that list and end sessions, on a normal exit and on Ctrl-C; no signal handler | Through `python -m orchestrator dashboard` on a real loopback port. Without the flag: no child is started, a `PATH` without `ttyd` serves as before, and the output is as before. With it: `--host 0.0.0.0` exits 2 and starts nothing; no `ttyd`, or no `tmux`, exits 2 and names the missing one; the stand-in's recorded arguments and environment equal T6.1's; started from a working directory that holds another `orchestrator/` package, the wrapper run as the stand-in recorded it imports the dashboard's package and not that one; two launches print two passwords of at least 43 URL-safe characters and use two base paths; the password is on standard output once and in no page, no line of standard error, no file under the workspace or the test's directory, and not in the stand-in's environment; the base path is in terminal links and in none of those other places; a line the stand-in writes to its standard error appears on the dashboard's; a stand-in that exits at once, and one that answers 200, give exit 2. After Ctrl-C, SIGTERM, SIGHUP and SIGKILL of the dashboard the stand-in is gone and its port is closed; after Ctrl-C the commands are printed | A stand-in `ttyd` on `closed_path` that records its arguments and environment and answers 401 with `realm="ttyd"` on the port it is given; variants that exit at once and that answer 200 | `tests/test_dashboard_terminal.py -k "start or stop or password"` |
| T6.5 | The tab (X7, X10) and the documents. For an ended row with a continue command, on a dashboard with a live terminal: the link, then one line on how to leave, then the command text and `agy`'s note as before; the line that the terminal has stopped when `ttyd` has ended; the ended row's state sentence. Documents: `specs/cli.md` and `specs/security.md` as the design's Spec Impact row lists them; the capability matrix's dashboard row; the monitoring guide (the option, the password, how to leave, how to list and end sessions, what a failed session looks like) | Through `DashboardApp.handle`. The link stands before the command text, has `target="_blank"` and a `rel` that holds `noopener` and `noreferrer`, and its address is T6.1's. The command text and `agy`'s note are unchanged. The line on leaving carries the session name, read by an attribute and not by its wording. A row without a continue command (a live phased row among them, which keeps its attach line), a run directory outside the pattern and an ended `ttyd` show no link. Without a terminal every response for a recorded run is byte-identical to before T6. With one, the response headers equal those without; no body holds `<script`, `<form` or `<iframe`; a POST is still 405 | The kit with `replay` | `tests/test_dashboard_terminal.py -k tab` |
| T6.6 | **The security review, as its own task.** A reviewer who did not write T6.1 to T6.5 is told to attack the diff, not to confirm it, with a running `dashboard --terminal` over a stand-in run and the real `ttyd`. The brief lists at least: request arguments (`--`, `-L`, `-S`, a trailing `;`, `%00`, a newline, 251 bytes, a fourth argument, a repeated `arg`, another query key); a run directory, a workspace path and a launch directory that hold `;`, a space, a quote, an escape character or a leading `-`; a symlinked launch directory; a `stdout.txt` with a forged id; any route by which a value of the run's records becomes an argument of tmux; the password or its base64 in a page, a link, a log line, a file, an environment, the wrapper's arguments or a redirect; the base path anywhere but a terminal link and `ttyd`'s arguments, and any address that answers without it; an `orchestrator/` package in the working directory, and a `PYTHONPATH` that reaches a session; keys typed ahead of the question; the result locator in any process of the terminal; `ttyd` left behind by each way of ending the dashboard; a bind that is not loopback; a second dashboard over the same workspace; two rows with one session name; a failed session and what the link does with it; the dashboard's own routes under the flag (a POST, a method override, the headers); the wrapper run by hand with other roots. Each finding gets a failing test and a fix by the implementer, then a second look | The reviewer's findings, as tests | As T6.2 to T6.5 | `tests/test_dashboard_terminal.py` |
| T6.7 | **The check by hand in a real browser**, by the owner, and the ledger. Tests cannot show what a browser does. Setup: the kit's workflow run to its end with stand-ins; a stand-in `claude` first on `PATH` that prints its arguments and echoes lines; `orchestrator dashboard --workspace ws --terminal` with the real `ttyd` and tmux. The [steps](#t67-the-check-by-hand) are below | Its nine observations | Stand-in run and stand-in `claude`; real `ttyd`, tmux and browser; no provider | by hand |
| T6.8 | **Withdrawn** with the design's X11: a read-only link to a live phased call's pane (design, Not Chosen) | | | |

<a id="t67-the-check-by-hand"></a>**T6.7, the check by hand.** It passes when all twelve are seen;
the browser's name and version, `ttyd --version` and `tmux -V` go in the ledger.

1. The dashboard prints the terminal's host and port, the user, the password and the sentence
   about a shared machine, and `ss -ltn` shows the terminal's port on 127.0.0.1 only.
2. The link on the Chat tab of the ended call opens a new browser tab. The browser asks for the
   user and the password and refuses a wrong one. The dashboard's tab is where it was.
3. The link's address without its base path, `http://127.0.0.1:<port>/`, answers 404.
4. The terminal shows the wrapper's question, and `tmux -L orc-chat ls` shows no session. Enter
   alone starts nothing. After `y` and Enter the stand-in's screen appears and typed text
   reaches it.
5. Closing the tab asks nothing. `tmux -L orc-chat ls` lists the session. The link opens it again
   with no question and with the earlier screen.
6. Ctrl-b d shows "Press ⏎ to Reconnect", and the page does not reconnect by itself.
7. After the stand-in is quit, with status 0, the session is gone. Enter on the page brings the
   question back, and nothing starts before `y` and Enter. After the stand-in is quit with
   another status, the terminal shows `[exited with status N; press Enter to close]`; Enter
   ends the session, and the link asks again.
8. The link with one digit of its digest changed shows the refusal line once, with no loop of
   reconnects.
9. Ctrl-C on the dashboard: the terminal's port is closed, no `ttyd` of this dashboard is left,
   the session is still listed, and the exit lines give the commands. `tmux -L orc-chat
   kill-server` ends it.
10. The password prompt appears once per launch: a second link, and a reload of the terminal
    page, open without it; after the dashboard is restarted the browser asks again. The run page
    stays where it was throughout.
11. A URL the stand-in CLI prints, clicked in the terminal, opens without a `Referer` that carries
    the base path (seen in the browser's network panel, or by a local listener such as `nc -l`
    on another loopback port).
12. A page of another origin (a local `file://` page, or one served on another loopback port)
    that holds the terminal's address in an `<iframe>` does not show the terminal, and its script
    cannot open the terminal's websocket (the browser's console shows the refusal).

T6.3 also tests the websocket refusal on the real `ttyd`, and without the base path such a page
cannot name the terminal; item 12 checks what a browser does. The first
real conversation in the terminal is the owner's own use of their own CLI, as with the level 1
command; it is not a check of this plan. What it shows of the CLI (whether it makes a request
before the first typed line, and with which status it exits when quit) goes in the ledger.

**Decisions the tasks take as given.**

- **The wrapper asks before every start of a session, and takes `y` and Enter** (design X6). It
  is the guard against a silent second fork, or for `agy` a second append, when the page
  reconnects after the CLI has exited. It is not the guard against a hostile page; the base path
  is.
- No test asserts the wording of the wrapper's question, of a refusal or of the line on leaving:
  it reads a code, an attribute or what was started.
- The 5-second wait, the user `orc` and the server name `orc-chat` are constants, not options.
  The link always names `127.0.0.1`.
- A test that starts the wrapper as a subprocess sets `PYTHONPATH` to the worktree root, as the
  [rules](#rules-for-every-task) say, which is also what the dashboard gives `ttyd` (X2).

**Closes.** X1 to X10. X11 and T6.8 are withdrawn.

**End-to-end check.** In a scratch directory, the kit's workflow through `python -m orchestrator`
on a closed `PATH` that holds the stand-in `ttyd`, a stand-in `claude` and the real `tmux`: `run`
to the end; `dashboard --workspace ws --terminal`; fetch the Chat tab of the ended serial call and
read the link; start the wrapper as the stand-in `ttyd` recorded it, with the link's three values,
under a pseudo-terminal; answer `y`; find the session with `tmux -L orc-chat ls` under the
check's `TMUX_TMPDIR`; end the dashboard, and see the stand-in `ttyd` gone and the session still
there; `kill-server`.

**Gate.** The selectors, the sampled suite, the end-to-end check; T6.6 closed with no open
finding; T6.7 passed and recorded; the whole suite before the merge.

## Order And Dependencies

```text
T1: done, on main
T2: done, on main
T3: done, on main; G1b run and passed
T4: T4.1 to T4.3 built on chat/t4; T4.4 (attack review) done, its findings fixed; T4.5 (browser check) open
T5: `agy` done, on main (G2 run; one live confirmation); Codex after G3 is approved and passed, and a design revision
T6: done, on main (T6.1 to T6.6); T6.7, the owner's check in a browser, not recorded
    T6.1 → T6.2 → T6.3, with T6.4 beside T6.2 and T6.3 → T6.5 → T6.6 → T6.7 (the owner)
```

T1 and the first tasks of T2 touch disjoint files and run in parallel. T2.3 edits
`orchestrator/providers/executor.py` and T2.4 `orchestrator/providers/registry.py`, which M1 and
the fork plan also edit, in other functions: whichever lands second rebases. T3.5 and T4.3 edit
the files T1 created; they follow it. T6.5 edits `run_page.py`, which T3.5 and T4.3 also edit,
and T6.4 edits `server.py` and the `dashboard` parser, which T4.1 also edits: whichever lands
second rebases.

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

G1b and G2 are run and passed; no open check is approved. Each needs its own approval and a ledger row, with the commit it runs on,
before its first call. Each reports measure-free figures only. A call the vendor refuses for a
usage limit is not counted and ends the check unanswered; an attempt cut off mid-call counts.
The models, calls and caps are the [design's](../design/dashboard_chat.md#gated-live-checks).

| Check | Establishes | Cap | State |
| --- | --- | --- | --- |
| G1a | Claude stream input by a direct scripted call | 2 `claude-haiku-5-5` calls, effort `low`, USD 0.50 priced | **Run**, 2 calls, USD 0.00855 priced; the approval is used up |
| A third scripted call under G1a's script: a line written after the first `result` line, the input kept open until a second | Whether a second `result` line's usage covers the first turn (design I6; T2.6's rule) | Proposed: 1 `claude-haiku-5-5` call, effort `low`, USD 0.25 priced | Not approved. Since the ruling of 2026-11-30 a call with two `result` lines reads the last one as complete; G1b also checks it |
| G1b | The same through `orchestrator run --chat` and `orchestrator message`, on the merged T3 | 2 `claude-haiku-5-5` calls, effort `low`, one more on an infrastructure failure; USD 0.50 priced | **Run 2026-11-30, passed**: 3 calls, USD 0.018 priced; the approval is used up ([ledger](#ledger)) |
| G2 | `agy` stream input | 2 `gemini-3.8-flash` calls, effort `low`; 60,000 input tokens; the owner's Google login | **Run 2026-11-30, passed**: 2 launches with model turns, about 30,000 uncached input tokens of the 60,000; the approval is used up ([ledger](#ledger)) |
| G3 | Whether `codex queue` reaches a running `codex exec` | 2 `gpt-6-luna` calls, effort `low`; USD 0.10 priced; the Codex CLI's ChatGPT login | Not approved |
| Fork probes P1 and P2 | Owned by the [fork plan](2026-11-29-provider-session-context-plan.md#probe-tranche) | That plan's | Not approved |

## User-Input Conditions

- **Level 3** was decided on 2026-11-30: a terminal in the browser, tranche T6. The points the
  design had left to the owner were ruled by the coordinator the same day ([ledger](#ledger)):
  the password and the path in the process list are accepted with the printed warning; the
  question before a session starts stays; the tmux server of its own stays; the phased pane gets
  no link; one tab title serves every row. The owner can say otherwise; another answer changes
  T6.2 and T6.3 and nothing else.
- **A terminal for a live headless call** (design, level 3, option (c)): open; its own design.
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
- T6.3 shows that the real `ttyd` does not behave as X2 and X3 state (an address that answers
  without the base path, a websocket accepted from another origin, the password or the path in
  its output): T6 stops and X2 or X3 returns to design.
- T6.7 shows that a real browser does not reach the terminal as designed (no credential on the
  websocket, a reconnect that starts by itself, a link the browser blocks): T6 stops before the
  merge and X2, X6 or X10 returns to design.
- T6.6 leaves a finding that cannot be fixed inside X1 to X10: T6 does not merge.
- A tranche cannot keep a named invariant (the program digest and a step's input digest
  unchanged by `--chat`; the memo without a new field; `script-src 'none'` on every page; the
  dashboard without `--write` byte-identical to the one before T4; the dashboard without
  `--terminal` byte-identical to the one before T6, and starting no process): it stops and
  returns to design. No test is disabled to pass it.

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
| 2026-11-30 | **Owner decision, level 3: a terminal in the browser.** Shown level 1's sentence, the owner asked: "instead of 'This call has ended; continue its conversation in your own terminal with the command below.' could we have a link that takes you to an inbrowser tmux session", and after trying a prototype: "terminal prototype go". This selects option (b) of the design's level 3, for the two things level 1 gives as commands: an ended plain call's continued conversation, and a live phased call's pane, read-only. A live headless call still has no terminal. The prototype, run by hand on the owner's machine (`ttyd` 1.7.4, tmux 3.4): `ttyd -i lo -p 8767 -W -O -c <user>:<random password> tmux new-session -A -s orc-chat-<id prefix> -c <launch directory> 'claude --resume <id> --fork-session'`. Observed: it listens on 127.0.0.1 only; a request without the credential gets 401 and with it 200; the tmux session, and so the provider CLI, starts at the first browser connection, and later connections attach to it. |
| 2026-11-30 | Owner, using the prototype: "why is it stuck in the tmux view how do i get back". The terminal page is only a terminal and has no route back. Carried into the design: the link opens a new browser tab, the tab says in one line how to leave, the terminal's tab title says to close it, and `ttyd`'s "leave page?" alert is off (X7, X10); a reconnect after the CLI has exited asks before it forks the conversation again (X6). |
| 2026-11-30 | Design revised for level 3 and tranche T6 written (design agent; documents only: no code, no provider CLI, no spend). Shape: one `ttyd` started with the dashboard under `--terminal`, and a wrapper that resolves the command the tab displays from the run's records; the dashboard's routes do not change; a route that starts a `ttyd` per click was not chosen. `ttyd` 1.7.4 and tmux 3.4 were probed with a stand-in command ([record](../design/dashboard_chat.md#ttyd-and-tmux-as-probed)), and five findings shaped the contracts: the credential is readable in the process list (X3); `ttyd` logs it, so its output is discarded (X2); an argument over 250 bytes is dropped, so the step travels as a digest (X4); tmux ends a command at an argument's trailing `;` and accepts a missing directory (X5); a session's process gets the tmux server's environment (X9). Differences from the prototype: a tmux server of its own, no shell around the command, a key before a session starts, a port the dashboard picks. Assumed, and the owner's to change: the limit on a machine with other accounts, and the three reversible choices ([conditions](#user-input-conditions)). |
| 2026-11-30 | **Independent review of the level 3 design and of T6** (Opus 5.5 high): ready after changes, nothing critical. **Coordinator's rulings**, applied to the design and to T6: (1) a secret base path (`-b`), drawn at launch and carried in the link, beside the password; `-m 8` dropped; (2) the wrapper launched with `-P` and a `PYTHONPATH` that names the dashboard's own package; (3) one test group on the real `ttyd`, skipped where it is missing; (4) the question before a start stays, as the guard against a silent second fork: pending input flushed, `y` and Enter; (5) `ttyd` at `-d 1` with its standard error passed through; (6) `ttyd` counts as started on a 401 with `realm="ttyd"` from its base path; (7) `remain-on-exit failed`, so that a CLI that fails leaves its error readable; (8) `--terminal` refuses a bind that is not loopback; (9) the phased pane withdrawn (X11, T6.8, the second `ttyd`, the kind argument); (10) the parent-death signal ends `ttyd`, with a `finally` for a normal exit and Ctrl-C and no signal handler; (11) no mark on `CommandModel`, so `commands.py` does not change; (12) wording. On the choices the design had left to the owner: the password in the process list is accepted with the printed warning; the question, the tmux server of its own and one tab title for every row stay; the pane is dropped. The design agent repeated the reviewer's base-path measurement and probed `-d 1`, `Origin: null`, a SIGKILL of `ttyd` and `remain-on-exit failed` ([record](../design/dashboard_chat.md#ttyd-and-tmux-as-probed)). Two rules were added because the rulings need them: the wrapper removes its `PYTHONPATH` before it starts tmux, so that no session inherits it, and it refuses an input that is not a terminal, which the flush requires. |
| 2026-11-30 | **tmux 3.4 measured unreliable for `remain-on-exit failed`** (T6.3, implementer, stand-in CLI, private tmux server): a command that exits 0 often leaves its pane dead with no exit status and its process unreaped, so its session stays instead of ending (design X6). Counts: through the real wrapper with a client attached, the session stayed in 10 of 11 runs; with `-f /dev/null` and no client, in 4 of 12 and in 1 of 8 trials; without `remain-on-exit`, it ended in 12 of 12. **Coordinator's ruling:** drop `remain-on-exit failed`; the session's command is a fixed tail, `sh -c '"$@" || { s=$?; printf "\n[exited with status %s; press Enter to close] " "$s"; read -r _; }' sh <words>`, which keeps the CLI's words as arguments: exit 0 ends the session at once; another status (127 for a CLI that cannot be started) stays on screen until Enter, then the session ends. Applied to the wrapper, its tests (the exit-0 test passed 20 of 20 runs), the design's X6 to X8, T6.2, T6.3, T6.7 step 7, the specs, the matrix and the guide. |
| 2026-11-30 | **Attack review of T6** (T6.6, Opus 5.5 high, against a running `dashboard --terminal` with the real `ttyd`): ready after fixes; two important, four minor; nothing lets a request choose a command, a word or a session. **Coordinator's rulings**, applied test-first: **F1** (X5) the wrapper refuses `launch_directory` unless the directory it entered is the one it checked (a directory swapped for a symlink while the question waited had started the CLI outside the workspace); **F2** (X2, X9) `ttyd_env` drops `CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT` and every `CLAUDE_CODE_*` variable, and the session's command unsets a fixed list of the known names with the result locator, which also covers a tmux server started earlier; the limit (a variable not on the list that the server already holds reaches later sessions until `kill-server`) is stated in X9 and `specs/security.md`; **F3** (X2) text only: `PYTHONPATH` precedes the standard library, so a module planted in the parent directory of the dashboard's `orchestrator` package is imported by the wrapper, which loads the package fresh at each connection; a writer of that checkout already controls the dashboard's next start; **F4** `ttyd` counts as started only when it is still alive after its 401; **F5** one end-to-end test with the real `ttyd` and tmux, from the link to the dashboard's SIGTERM; **F6** the wrapper resolves `tmux` to an absolute path before it enters the launch directory and refuses `no_tmux` when there is none. T6.7 gains the reviewer's browser items 10 to 12. |
| 2026-11-30 | **Owner approves G1b.** Asked for "the live check for messaging a running call: one short Claude call on your subscription", the owner answered "1 ok". Terms as the gated-checks table states them: at most 2 `claude-haiku-5-5` calls at effort `low`, one more on an infrastructure failure, USD 0.50 priced, the Claude subscription login, through `orchestrator run --chat` and `orchestrator message` on `main` once T3 is merged. The commit it runs on is recorded here before its first call. No other check is approved. |
| 2026-11-30 | **T3 built and reviewed** on `chat/t3` (implementer Opus 5.5 high; stand-ins only, no provider call): T3.1 `5c3a50fd` (message files), T3.2 `9e609ea5` (delivery in the launch), T3.3 `83e595e6` (`orchestrator message`), T3.4 `ad92d71d` (`report` counts), T3.5 `067f1258` (the tab's messages and message line), T3.6 `10ccbb8a` (documents). Deviations accepted by the coordinator: refusal codes beyond O1 (`unknown_run`, `unknown_step`, `no_open_input`, `no_call_accepts_messages`, `several_calls_accept_messages`, `message_invalid`, `too_many_messages`), a 200-byte limit on `by`, the operator entry as one terminal-safe line, one more branch in `_main`, an invalid message file being no message, `input_closed` at the executor's last look on an abnormal end, an unwritable `offer_failed` outcome logged, and two tests that patch or race by design. **Independent review** (Opus 5.5 high): ready after fixes, one important and the rest minor. **Coordinator's rulings**, applied test-first: **R1** (important) an unreadable `messages/` (an agent can `chmod 000` it) reads as none, so `report` and the run page no longer fail and the sender refuses `no_open_input` (`38a243cf`); **R2** message names take ASCII digits only (`82cb5234`); **R3** a sender skips a number whose outcome file exists (`82cb5234`); **R4** the tab reads a dangling `closed` symlink as closed, as the runtime does (`38a243cf`); **R5** tests pin delivery by handled numbers and the last look's `input_closed`, and bound the unwritable-outcome test (`4263617b`); **R6** not needed: the compiler refuses host input in a parallel worker (`parallel_host_input_boundary`), so no open-input call is in flight while the run is `suspended`; **R7** `specs/cli.md` states the limit of a message created after the run's last look. Not changed: the tab of an interrupted run, whose in-flight row the projection already shows as ended. |
| 2026-11-30 | **T3 merged; G1b about to run.** T3 is on `main` at `57074a366` (whole suite on `1c2765e79`: 26,262 passed, 1,021 skipped, 2 xfailed, 4 failed, the nanobragg reference-harness tests that fail on `main` without this work; then one coordinator fix, `57074a366`, with its module tests and a sampled run whose one failure, a load-sensitive test of `tests/test_provider_execution_control.py`, passed three times alone). G1b runs on that commit, under the owner's approval above: at most 2 `claude-haiku-5-5` calls at effort `low`, one more on an infrastructure failure, `--max-cost-usd 0.25` each, USD 0.50 priced in all, `claude` 2.1.332 on the subscription login, in a scratch workspace, by the coordinating session. A call the vendor refuses for a usage limit is not counted and ends the check unanswered. |
| 2026-11-30 | **G1b run, passed**, 13:27 to 13:29 local, on `main` at `57074a366`, `claude` 2.1.332, `claude-haiku-5-5` at effort `low`, subscription login, a clean environment (`env -i`), in a scratch workspace; 3 calls, priced USD 0.00585, 0.00618 and 0.00593, USD 0.018 of the 0.50 cap. Call 1, unattended under `--chat`: one `result` line, the input closed at it, the step committed in 9 s, `messages/closed` written, usage complete. Call 2 was meant to be messaged and was not: the coordinator's shell script lost its variables in a backgrounded command and sent nothing (an error of the harness, not of the product); the call ran `sleep 20` and committed unmessaged in 28 s. Call 3, the one allowed for an infrastructure failure, with the script corrected: `orchestrator message` sent while the first turn ran its tool answered `offered` and exit 0 within a second; the stream shows `Operator (primate): …` after the tool's line and before the reply; the call wrote both files and committed; `0001.outcome.json` is `offered`; `report` prints `operator messages: 1 offered, 0 offer_failed (attempt 1)`. Established for design I6 and [Not Established](../design/dashboard_chat.md#not-established): a line written mid-turn joins the running turn, so the stream had one `result` line, which acknowledged both input lines (two `user_message_uuids`, two replayed lines) and whose usage covers the whole call. Not established by this check: a line written after a `result` line (a second `result`), which needs the input still open then; no call here produced one. Evidence kept, untracked, under `.tmp/chat-g1b-2026-11-30/` of the main checkout; it holds the owner's hook output and tool lists and is not committed. The approval is used up. |
| 2026-11-30 | **Owner's report from the first real use: "orc-chat refused".** On the live dashboard, the terminal link of an item of a `list/map-effect ... :workspace dir` call, launched in `/home/ollie/Documents/PtychoPINN` while the run's workspace was `/home/ollie/Documents/ptycho-2026`, answered `orc-chat: refused: launch_directory`: X5 required the launch directory inside the workspace root, so it refused a row the runtime itself had launched there, and the tab had offered a link the wrapper refuses. **Coordinator's ruling** (X5 changed): the invariant is that the link runs the displayed command in exactly the directory the tab displays. The wrapper accepts the call's recorded launch directory when it is an absolute directory that resolves to itself (no symlink component), with F1's re-check after `chdir`; containment is dropped, since the runtime launches calls in the program's `:workspace` and the record comes from the run's own journal, which an agent can rewrite only if it already acts as the operator. The tab applies the same check (one shared function) and shows a line that the terminal is unavailable instead of a link that would be refused; under the link it says to sign in as `orc` with the printed password. |
| 2026-11-30 | **Attack re-review of the launch-directory change** (Opus 5.5 high): ready after fixes, nothing important. **Coordinator's rulings:** **A** the tmux client hands the server its working directory as a string and the server enters it again by path when it starts the pane (falling back to `$HOME`), so a directory swapped just after the wrapper's last check could start the pane somewhere nobody displayed (3 such starts in 150 racing trials); the directory is now the fixed tail's first argument and the pane enters it with `cd -P` and starts nothing unless `pwd -P` equals it; since the directory is a tmux argument, `launch_directory` also refuses a path ending in `;`. **B** the tab's unavailable line names a path that is not a directory too. **C** a recorded launch directory that is a regular file is pinned by a wrapper test and a tab test. **D** the wrapper's question marks a launch directory outside the run's workspace: `in <directory> (outside the run's workspace)`. |
| 2026-11-30 | **G2 approved by the coordinator under the owner's word.** The owner, shown the Chat tab's sentence for a live `agy` call, asked: "feature request: remove this agy provider wrapper limitation"; asked whether to approve the small live checks then waiting (this one among them, on the Google login), the owner answered "you decide". Coordinator's reading: the check is approved. Found without a model call: `agy` 1.5.20's help lists `--input-format stream-json`, which "reads one NDJSON message per line from stdin and runs a turn for each" and requires `--output-format stream-json`. Terms: at most 2 launches of `agy` with `gemini-3.8-flash-low`, one more on an infrastructure failure; 60,000 input tokens in all (Gemini has no price row); the owner's Google login of `agy`, the key variables of `AGY_ENV_UNSET` unset; a direct scripted `agy -p`, in a scratch directory, on `agy` 1.5.20. It must show: how print mode takes the first prompt beside stream input, the input line's shape, what a line written while a turn runs does, and whether the process exits at end of input. |
| 2026-11-30 | **G2 run, passed**, about 14:50 local, `agy` 1.5.20, `gemini-3.8-flash` at effort `low`, the Google login of `agy`, a clean environment (`env -i`), a scratch directory, by the coordinator's script. Established without a model turn (the CLI's own refusals; `usage` all zero): with `--input-format stream-json --output-format stream-json`, print mode takes its prompt from the stream when `-p` is given the empty string; with no input line it prints `init` and exits 0 at end of input; an input line is `{"event": "user", "message": {"content": <a string or a list of content blocks>}}` (a line without `event` ends the launch with a `result` of status `ERROR`; an unknown `event` is ignored with a warning). Launch 1 (a second line written 3 s after the first `result`): the process stays alive with its input open; the second line runs a second turn in the same conversation and prints a second `result`; exit 0 within 0.3 s of end of input. Launch 2 (a second line written while the first turn ran a 15 s tool): the line is **queued, not folded into the running turn**: the first turn ends with its own `result`, then the line runs as a second turn with a second `result`. Each turn begins with a `step_update` of step type `user_input`; a `result` carries `num_turns` and usage that is cumulative over the launch (uncached input 15,110 then 17,228; output 63 then 64), so the last `result` covers the launch. Uncached input in all: 12,653 and 17,228 tokens. What this means for I1 to I6 on `agy`, to be designed before any code: a message always makes one more turn and one more `result` (Claude folds a mid-turn line into the running turn); there is no per-line acknowledgment id, so a line is acknowledged by the count of `user_input` steps or `result` lines; the output contract is satisfied by the first turn, and a later turn may rewrite the result. Evidence kept, untracked, under `.tmp/chat-g2-2026-11-30/` of the main checkout. |
| 2026-11-30 | **Owner's request and the coordinator's rulings for `agy`.** Shown the Chat tab's sentence on a live `agy` call ("This call cannot be messaged: its provider has no input that stays open."), the owner asked: "feature request: remove this agy provider wrapper limitation". The call was a `:delivery :two-turn` call bound to `agy`, so two things stood in the way: `agy` was not wired for open input, and two-turn calls never opened theirs. Rulings: **A** under `--chat` a plain call of the built-in `agy` launches its metered command with `--input-format stream-json` and `-p ""`, the prompt as the first line; the explicit twins and a registered `agy` do not open; no template data or digest changes. **B** `agy`'s line has no id; the n-th `result` acknowledges the n-th line written, inside the existing writer. **C** the input closes at the first `result` when only the prompt was written, else when the `result` count equals the lines written after the last look found nothing new; quiet period, unreadable stream and grace unchanged. **D** the result is read after exit, a later turn may rewrite it; usage is the last `result`'s, complete. **E** such a live call has no reason line and shows the message command. **F** the task launch of a two-turn call of a built-in that opens its input opens it too; contract and correction launches do not; `closed` when the task launch's input closes. **G** fork, continue-session, agent turns, phased and Codex out of scope. **Built** on `chat/agy` (implementer Opus 5.5 high; stand-ins only, no provider call), T5.1 to T5.6 above. F needed no design decision: both built-ins' fresh-session command equals their metered command, so the same input-flag rule (`open_input_argv`) applies to it. Usage needed no code: the `agy` reader sums the launch's steps, which equals the last `result`'s usage in both G2 captures (a test pins it). Verified against the real `agy`: only the G2 facts. Covered by stand-ins only: everything this change builds. |
| 2026-11-30 | **Independent review of `chat/agy`** (Opus 5.5 high): ready after fixes. **Coordinator's rulings**, applied test-first on `chat/agy-2`: **R1** (important) an `agy` message runs as its own turn after a `result`, so the 30 s quiet close could fire during a silent tool in that turn and the grace then end the process with the message shown `offered`; for a count-acknowledged input the quiet close no longer applies while a written line is unacknowledged (the unreadable stream, `:timeout-sec` and the process's exit still bound the call). **R2** (important, tests) two surviving mutations pinned: acknowledging every written line at the first `result` (the `agy` blocking stand-in now holds its second turn until a second release, and end of input must follow the second `result`), and `by_count` off for `agy` (a public-path run messaged by `orchestrator message` must end well under the quiet period). **R3** acknowledge by `user_input` steps, not by bare `result` count: a turn `agy` starts by itself acknowledges no line (stand-in mode `converse_block_self`). **R4** (text) a two-turn task launch is judged by its last `result`, so an operator's turn ending in an error fails it. **R5** (text) the design's status; "built after G2; covered by stand-ins only"; what `offered` means for `agy`. Not changed: a template registered as `agy` shows the built-in's reason; the operator entry's position. |
| 2026-11-30 | **`agy` open input and the two-turn task turn merged** to `main` at `c35b783c8` (whole suite on that commit: 26,418 passed, 1,021 skipped, 2 xfailed, 4 failed, the nanobragg reference-harness tests that fail on `main` without this work). **Live confirmation approved by the coordinator** under the owner's "you decide" (above): one `run --chat` of a `:delivery :two-turn` call bound to `agy`, messaged while its task turn runs a tool, on `c35b783c8`; at most 2 runs (one more on an infrastructure failure), each up to 3 launches of `agy` 1.5.20 with `gemini-3.8-flash` at effort `low`; 80,000 uncached input tokens in all; the Google login of `agy`; a scratch workspace; clean environment. It must show: the message `offered`; the task launch's input closed only after the second `result`; `messages/closed` before the contract launch; the contract launch resuming the task launch's `conversation_id`; `usage.json` complete; a committed value; `report` counting the message. |
| 2026-11-30 | **Live confirmation, first try: refused by the CLI before any model call**, 16:15 local. `agy` 1.5.20 ended the task launch with a `result` of status `ERROR`, "invalid model selection (--model \"gemini-3.8-flash\" --effort \"low\"): --effort is not supported for model \"gemini-3.8-flash\"", usage all zero; the run failed `provider_exit_nonzero` in 4 s and the notice was shown in the stream. Not a fault of this change: the same flags, launched directly with a deliberately malformed input line (so no turn can run), were refused 6 times in 8 and accepted twice within one minute; `gemini-4-argon` at `low` was accepted 2 times in 4; `gemini-4-carbon` at `high`, `gemini-4-hydrogen` at `low` and `gemini-4-neon` at `low` were accepted 4 times in 4. The same two flags ran both G2 launches two hours earlier. Cause on the vendor's side, not established. Not counted against the cap (no model call). **The confirmation's model is changed to `gemini-4-hydrogen` at effort `low`**; the other terms stand. Noted for the built-in `agy` template, whose default is `gemini-3.8-flash` at `low`: a call on its defaults can currently be refused at launch at random. |
| 2026-11-30 | **Live confirmation of `agy` open input under two-turn: passed**, 16:18 to 16:19 local, on `main` at `c35b783c8`, `agy` 1.5.20, `gemini-4-hydrogen` at effort `low`, the Google login, a clean environment, a scratch workspace; one run, two launches, 23,185 uncached input tokens of the 80,000. `run --chat` of a `:delivery :two-turn` call bound to `agy`, with `orchestrator message` sent 2 s after the task turn's `run_command` tool started: the command answered `offered`, exit 0, at once. Task launch: two `user_input` steps and two `result` lines (`num_turns` 1 then 2) in one conversation; the operator's line ran as the second turn after the first ended; the input closed after the second `result` and the launch exited; `messages/` holds `0001.json`, `0001.outcome.json` (`offered`) and `closed`. Contract launch: resumed the same `conversation_id` (`num_turns` 3) and wrote the result; the step committed `{"words": "FIRST SECOND"}`; the run completed in 41 s. `usage.json` is complete, its two rows (18,189 and 4,996 uncached input) summing to the conversation's cumulative 23,185; `report` prints `operator messages: 1 offered, 0 offer_failed (attempt 1)` and no cost (Gemini has no price row). The stream shows the operator entry after the tool's line and before the first turn's text, as O4 states. Not shown: a turn `agy` starts by itself; a line still queued at end of input; an operator turn that ends in an error. Evidence kept, untracked, under `.tmp/chat-agy-live-2026-11-30/` of the main checkout. |
| 2026-11-30 | **Open input becomes the default** (design Open Question 1, now an owner decision). Shown the Chat tab's sentence "This call cannot be messaged: its run was not started with --chat. Stop the run and continue it with `resume RUN_ID --chat`.", the owner said: "this should be the default". **Coordinator's decisions:** `run`, `py run` and `resume` take `--chat` / `--no-chat` (`argparse.BooleanOptionalAction`, default on; `--chat` still accepted); the library functions keep `chat=False`, the command line owns the default (exception: the Python SDK `orchestrator.py.run()` goes through the parser, so it opens input by default and takes `chat=`); the `run_without_chat` key stays and its sentence says the call was launched with its input closed (`--no-chat`, or a release before this default) and that stopping the run and `resume RUN_ID` opens the input of the calls still to run; an experiment launcher passes `--no-chat`, except one that runs a frozen runtime, which is left unedited (an older runtime refuses the flag and already launches closed); tests that mean closed input pass `--no-chat`. **Verified with stand-ins only; no real CLI call was made for this change.** Launchers given `--no-chat`: `experiments/mutants/check.py`, `experiments/orc_gp_example/evolve.py` and `experiments/long_horizon_seed/demo.py` (all three run this checkout with a stand-in `claude`). Left unedited, each on a frozen or pinned runtime or calling no provider: the `orc_vs_single_call/harness/` scripts (historical, a pinned runner), `adversarial_daq/run.sh` (its own pinned `orchestrator` and a plain `claude` binding), `compare/studies/prr_direct_orc/runner.py`, `p2_smoke/run_smoke.sh` and `pq1c/run_cell.sh` (frozen runtimes), and `authoring_check/check.py` and `mlevolve_pair/compare.py` (commands only). A frozen runtime at or after this commit opens input unless its harness passes `--no-chat`, and the compare harness's own `claude` shim (`experiments/compare/shim/claude`) reads its prompt to the end of standard input, so such a call would wait until its timeout (`tests/experiments/test_compare_filesystem_isolation.py::test_evaluation_entrypoint_prepares_from_its_effective_environment[False]` ended `incident`). **Coordinator's ruling:** the compare harness (`experiments/compare/repos.py::shim_commands`, used by `orc_structural_search` and edited by `seed_set/units.py::cap_command`) asks the frozen runtime's own `run --help` and passes `--no-chat` on `command.sh` and `resume.sh` only when that runtime takes it (`closed_input_args`); the command lines of an older frozen runtime are unchanged, and that test passes again |
| 2026-11-30 | **Second ruling: the default keeps calls headless.** On `main`, `--chat` had come to also run the task turn of every two-turn `claude_unrestricted_workspace` call in Claude Code's TUI in a private tmux server (interactive task turns). Asked whether a run with no flag should do that too, or only keep calls messageable, the owner chose "Messages only". **Built** on `chat-default` after merging `main`: `--chat` / `--no-chat` stay `argparse.BooleanOptionalAction` with default `None`; `chat_flags` (`orchestrator/cli/commands/evaluated.py`) turns the parsed value into two booleans, `chat` (open input: neither flag or `--chat`) and `interactive` (`--chat` given), carried beside each other through `resume.py`, `runtime.py`, `PreparedAttempt` and `launch_two_turn` to `_task_session`, the one place that decides; library defaults stay `False` for both, so a caller that sets neither value gets neither. The `two-turn task turn:` console line is printed only when the interactive turn was asked for, so a default run prints nothing new. **Verified with stand-ins only; no real CLI call was made for this change.** |
| 2026-12-01 | **Independent review** (on `66db097a3`, the second merge of `main`): no blockers, ready after changes. Whole suite on that commit: 26,970 passed, 8 failed (the four known nanoBragg worktree failures and the four below). Findings and what was done: **F1** (the four failures of `tests/test_workflow_lisp_ask_roles_example.py`, a module that arrived with `main`; they pass on `main`): the shared fake CLIs of `tests/agent_session_shims.py` read their prompt to the end of standard input, so on the default an open-input launch waited; the fakes now read the first stream-input line when launched with input flags, and the module runs the default. **S2** (the riskiest paths tested only under `--no-chat`): default-path tests added: SIGINT and SIGTERM of open-input calls (a map Claude item, a map `agy` item, the serial call) then a default `resume`, and SIGKILL then `resume` (`tests/test_provider_call_processes.py`); a two-turn Claude run interrupted in its open task launch then resumed, and a two-turn `agy` call with no flag (`tests/test_workflow_evaluated_chat_launch.py`); the Chat tab of a live default Claude row shows the message command and no reason (`tests/test_dashboard_chat_tab.py`). **S4**: the drafting guide's sentence that a call can be messaged when the run is started with `--chat` now says unless it is started with `--no-chat`. **S5** (run-reference child runs never open their input): kept, as on `main`, and stated in `specs/cli.md` and `specs/providers.md`. **Small findings:** `closed_input_args` is cached per runtime and reports the runtime's stderr when `run --help` fails; `specs/cli.md` says the printed and shown `resume` lines carry no flag, and that the SDK `run()` opens input by default and takes `chat`; the `run_without_chat` text states the rule without chronology; `_chat_kwargs` is inlined. **Accepted risk (coordinator's ruling):** on the default a call fails `provider_open_input_not_exited` when its CLI is still alive and silent 10 s after its input closed, even with a valid result, where a closed-input call only waited; kept as design I3.3 states it, because the recorded real calls exited 0.3 s after the close; reported to the owner. **Left unedited:** `experiments/adversarial_daq/research/attached-demo` (the recorded 2026-10-23 study's kit): its fake `bin/claude` reads standard input to its end and its scripts run whatever runtime `AO_REPO` names, so against a runtime with this default its calls wait until their timeout (the reviewer ran `tests/smoke.sh` and saw it); it is a historical record and keeps its files; running it on a current runtime needs `--no-chat` added by hand. **Not done here:** reviewer N2 (the index and design-README rows that still call the interactive design "not built") belongs to the session that owns that design. Verification of these fixes: stand-ins only, no real CLI call; the coordinator reruns the whole suite before merging. |
| 2026-12-09 | **T4.1 to T4.3 built** on branch `chat/t4` (implementer Opus 5.5 high; stand-ins only, no provider call), from `main` at `4b3d304a4`: T4.1 `7108554d` (`--write`, the loopback check on the bound address, a 256-bit secret per launch as HTTP Basic for the user `orc` on every route (GET and POST; another method keeps the server's 501), the S7 headers on every response), T4.2 `7a6f33ce` (`POST .../chat/messages`: `Origin`, `Sec-Fetch-Site`, form body and HMAC token checks, then `operator_messages.send` with `via: "dashboard"` for the attempt the form named, `303` to the tab with `refused=<code>` when nothing was written), T4.3 `9ecf3a84` (the form in place of the `orchestrator message` line, the stream in a frame `chat/stream`, the page holding the form without self-reload, `frame-src`/`form-action 'self'` on the run page and `frame-ancestors 'self'` on the frame), and the documents. Tests in `tests/test_dashboard_write_path.py`, against a real server on a loopback port; the invariant that the dashboard without `--write` is byte-identical is tested against the merge base with `main`. Readings taken without a ruling: `--write` and `--terminal` are independent, each with its own credential and loopback check (design, Security, "The terminal has its own rules"); the frame's reload address carries the stream's size and also `n`, alternating 0 and 1, because a stream that did not grow would otherwise give the same address and fragment, a move inside the document that fetches nothing and ends the reloads; the `Host` check keeps its 421 on a POST; a POST without `--write` keeps the server's 501, as before T4 (the 405 of `DashboardApp.handle` is unchanged); the write is `DashboardApp.post`, so `handle` gains no parameter. **Open:** T4.4 (attack review) and T4.5 (the check in a real browser), then the merge gate. |
| 2026-12-09 | **T4 revision round 1** on `chat/t4` (implementer Opus 5.5 high; stand-ins only, no provider call), after `main` was merged in (`999ef7ce`) and the no-`--write` comparison was pointed at `main`'s dashboard package (`044c32de`). **T4.4, the attack review** of `111c4cd8`, run against a running `dashboard --write` over a stand-in run: no finding breaks S1 to S9; as reported to the coordinator, every write-path check held against every bypass tried, among them foreign, `null` and missing `Origin`, a rebinding `Host`, cross-site `Sec-Fetch-Site`, replayed and re-targeted tokens, odd path segments, bodies without a length, over the limit or of another type, other methods, every read route without the credential, and binds that are not loopback. Four findings, each confirmed by running and fixed test-first: **F1** (medium) the request log printed the request line raw, so a local client without the credential could write terminal sequences over the screen that shows the address and the secret: the log now escapes control characters as the standard library's does (`46bcef41`; this also changes the log bytes of such a request without `--write`, a fix, while pages and headers stay byte-identical); **F2** (low) no socket timeout, so half-open requests held threads: 30 s per socket operation, closed with a log line and no traceback (`fad99e2a`); **F3** (low) a 16 KiB form body could not carry an O3-legal 8,000-byte message that is not ASCII, and the owner got a bare 403: **coordinator's ruling**, the limit is 32 KiB (8,000 bytes tripled by form encoding, plus the other fields), S4's number changed in the design and the specs (`4741a7b9`); **F4** (low) under `--write` the server's own 400, 414 and 501 pages had no content policy and no `nosniff`, and a request without a version was answered as HTTP/0.9 with no headers: they now carry both, every answer has a status line, and such a request gets 400; without `--write` those pages stay as the standard library makes them (`57020b65`). **Preliminary T4.5** in headless Chromium 159: all seven items passed; three observations, fixed test-first: **B-1** each frame reload went to `#last`, which scrolled the top page to the frame every 3 s: **coordinator's ruling on B3**, its purpose is that the newest line is in view and the fragment is dropped; the stream now sits in a reversed-column box that a browser keeps anchored at its end, and no address has a fragment (`afaeec6a`); **B-2** the frame did not say that the call had ended: its last render now says so, with a link that reloads the tab in the top window (`82f7f994`); **B-3** the page's message list went stale: under `--write` the messages and their states are listed in the frame, not on the form page (`74873f1b`). Left as they are, by the coordinator: the frame's fixed height, and the form page's header, step list and state line as of its loading (stated in the monitoring guide). The recorded T4.5 is the coordinator's. **Security second look** (on `10e5d696`): F1 to F3 fixed; nothing found on the frame surface, the ended notice's link or the merge of `main`; one residual of F4 found and fixed (`52819a83`): a request line that names `HTTP/0.9` passed the standard library's parsing with that version and was answered without a status line or headers, and is now refused with a 400 that carries them; the comparison with `main` now also reaches the fallback 404 (`c2ab3c30`). Stated limit, accepted for a loopback tool: the 30 s timeout applies to each read, so a local client that sends a byte every 29 s can hold a thread; it can write nothing. |
