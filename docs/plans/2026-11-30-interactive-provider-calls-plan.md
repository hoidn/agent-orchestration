# Interactive Provider Calls: Implementation Plan

**Status: T1 and T2 on `main` (T2.1 and T2.2; owner decision 6, 2026-12-02), T2's owner's
browser check T2.3 not recorded; T3 (the Codex client) on `main` (T3.6 not needed), L1-Codex run
in two stages and one further call (2026-12-03: items 5 and 10 answered, item 4 in part), the
sub-agent call left to stand-ins; T5 (the `agy` client)
built, on `main` (T5.1 to T5.3, T5.5 to T5.7; T5.8 not needed), its live check L3 run
by hand and then through the built turn (stage C) with no terminal answer, what it did not show
live left to stand-ins; the two changes the owner's answers of 2026-12-03 selected are built
(`agy`'s launch directory trusted for the TUI's session, in the turn and the fork step; a
read-write client holding the start grace, for all three CLIs), covered by stand-ins until a live
call runs them; T4 not started; of
T6, `--chat` added to the paper repository's launch scripts (2026-12-03, outside this
repository), the workflows' edits not recorded.**
T1 (the Claude client) is built and merged, and its live check L1-Claude passed
([ledger](#ledger)). This plan orders the prerequisites of the
[design](../design/provider_interactive_calls.md):

- In a run started with `--chat`, a `:delivery :two-turn` call runs its task turn in the CLI's
  own TUI, inside a private tmux server that a person can attach to.
- Once the session's store shows that turn ended, and no read-write client holds it, the runtime
  sends the contract as two-turn's existing headless resume of the same session.
- The last tranche is the migration of the owner's three workflows.

It is a plan, not a contract and not copy-safe guidance. Behavior is owned by `specs/` and by the
design's contracts N1 to N12. Read against `main` at `8982d01b`, merged again on 2026-11-30.

No task makes a provider call. Every run uses stand-ins on a closed `PATH`; tmux is the real one.
The live checks are [gated](#gated-live-checks).

## What The Owner Can Do After Each Tranche

A "two-turn call" is a `provider-result` with `:delivery :two-turn`. "Claude", "Codex" and "`agy`"
mean such calls bound to `claude_unrestricted_workspace`, to `codex_unrestricted_workspace` (or
its `gpt55` twin), and to `agy`.

| After | Claude two-turn call | Codex two-turn call | `agy` two-turn call, other calls |
| --- | --- | --- | --- |
| **T1** Claude client (on `main`) | **Under `run --chat`, attach to its TUI while it works.** The Chat tab and `report` show `tmux -S … attach -r` to watch and `tmux -S … attach` to type. While a person is attached to type, the call waits for them. When the agent has stopped, with no background work of its own still running, and nobody holds it, the client closes and the contract turn runs headless in the same session. The result commits as without the flag, and the attempt keeps a copy of the session (`session.jsonl`) and a record of what was typed. Each call prints one line saying whether it runs interactive and why not (a second line when its client did not take the task). A dialog at start makes the call fall back to its open-input task launch, with a reason. Usage is marked incomplete: a run with an interactive attempt cannot be resumed under a cap, and under `--max-cost-usd` calls run headless | Headless, as today; the line gives the reason | Unchanged |
| **T2** browser link (owner decision 6) | Under `dashboard --terminal`, the Chat tab's live row links to the TUI in a browser tab, to type in; the call waits while that tab is open and goes on once it is closed | Unchanged | Unchanged |
| **T3** Codex client | Unchanged, but a task of one word now runs headless | **The same as T1, for Codex,** with these differences. The call waits for sub-agents and for a goal's turns, but not for a shell command the agent left running in the background. A dialog at start makes the call fall back to its headless task launch, since Codex has no open input. `/new`, a resumed or a forked session inside the terminal fails the attempt. No other session can message the agent through a registry | Unchanged |
| **T4** the rest | `activity.txt` shows each line typed in the terminal; if L2 requires it, usage includes the task turn | The same | Unchanged |
| **T5** `agy` (owner decision 3, decided 2026-12-02) | Unchanged | Unchanged | Its TUI, as in T1, for a call that has a `:timeout-sec`, in any directory: the launch directory is trusted for the TUI's session (owner, 2026-12-03). The call waits for background commands, subagents and timers the agent set, and not for a daemon. Elsewhere, without a timeout, and for a call that forks a session: headless with a reason |
| **T6** migration | The three workflows run their calls this way when launched with `--chat` | The same | `agy` calls run this way where they have a `:timeout-sec` (T5; their launch directory is trusted for the session) |

Not delivered by any tranche:

- the contract typed into the client (owner decision 1);
- messages to an interactive call through `orchestrator message` or the message box (owner
  decision 5);
- interactive composed (one-turn) calls and interactive agent turns;
- a live rendering of the task turn's text in `activity.txt` (the pane is the live view);
- a task over tmux's limit of about 16 KiB, which runs headless.

**Goal:** a person can watch, and type into, the agent of a live two-turn call of the owner's
workflows, and the workflow still receives its typed result.

**Approach:** L0 and a registry probe have run; then six tranches, each mergeable alone. They reuse the interactive
adapter, the native-store module and two-turn's launches. There is one new production module,
`orchestrator/workflow/evaluated/interactive_turns.py`, which holds the task turn that replaces
two-turn's first launch. Everything else extends existing code:

- the adapter: a start without a turn queue, and `hang_up`;
- `native_store.py`: the Claude transcript and registry reads, the Codex rule and the claim;
- `registry.py`: the command table and the environment rule;
- the Chat tab, `report`, and `resume`'s message.

What this makes harder is listed in the
[design](../design/provider_interactive_calls.md#what-this-makes-harder-later).

**Not in this plan:**

- changes to phased delivery or its adapter paths;
- a call keyword or a template binding for interactive mode;
- `codex app-server`, `agy acp` and `claude --bg`;
- reading pane text;
- automatic cleanup of a surviving client on `resume`.

**Roadmap position.** A line outside the phases of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md), asked for by the owner on
2026-11-30 (roadmap owner decision 22). It displaces no phase.

## Prerequisites

| Prerequisite | State | Needed by |
| --- | --- | --- |
| Two-turn delivery (`launch_two_turn`, its session commands on the three templates, its probe) | On `main` | T1, T3 |
| `--chat` threaded to the launch (`attempt.chat`, Chat T2) | On `main` | T1.5 |
| The Chat tab, level 1 (A1 to A5), and its phased attach line built from a reservation | On `main` | T1.7 |
| The browser terminal (`dashboard --terminal`, Chat T6) | On `main` | T2 |
| tmux on the machine (3.4 here) | Installed; not a package dependency. Tests that need it skip where it is missing, as Chat T6.3 does | T1 to T5 |
| L0, the zero-turn launch check | Run 2026-11-30 ([ledger](#ledger)); findings in the design (*Live*) | Done |
| The registry probe (two live Claude task turns), standing for T1.0's replay | Run 2026-11-30 ([ledger](#ledger)) | Done; it set Claude's end rule (design N5) |
| L1-Claude, with L2 inside it | Run 2026-11-30 on `ea8b87226`, passed with cases not shown ([ledger](#ledger)) | T1.6 to T1.9, which ran after it; T4's metering |
| L1-Codex | Stages 1 and 2 run on 2026-12-02 with no terminal answer ([ledger](#ledger)); items 4, 5 and 10 and the sub-agent call not answered live, covered by stand-ins only | Stage 1 before T3.1 to T3.3; stage 2 before the owner relies on T3 |
| L3-`agy` | Stages A, B and C run on 2026-12-02 with no terminal answer ([ledger](#ledger)); what stage C did not show live covered by stand-ins only | Stages A and B before T5.1; stage C before T5 merges |

## Rules For Every Task

A tranche brief repeats these; they are stated once here.

- **Branches and commits.** Work in an own worktree on a branch, from its root. No `git stash`: set
  work aside with a WIP commit. Commit with pathspecs (`git commit -- <paths>`), with no assistant
  attribution and no `Co-Authored-By` line.
- **No real provider CLI.** Tests never reach one. A test that launches a provider installs a
  stand-in and gives its subprocesses `closed_path(...)` from `tests/agent_session_shims.py`,
  including the panes of a tmux server, which get the attempt's environment. No task sets
  `ORC_TEST_ALLOW_REAL_PROVIDERS`.
- **Store homes.** A stand-in TUI writes only into a `CLAUDE_CONFIG_DIR` or `CODEX_HOME` under the
  test's own directory, never the owner's home. A test that reads the store sets those variables
  in the call's environment, which is where the reader looks (N5).
- **How to run tests.** `/home/ollie/miniconda3/bin/python -m pytest -n 6 --basetemp <dir>/t
  <selector>`, with `PYTHONPATH` set to the worktree root. `<dir>` is a short private directory
  made with `mkdir -m 700`, because tmux socket paths are limited to 103 bytes. After the narrow
  selector, run `--dist=worksteal --sample 10` in the same form. For tests added or renamed, run
  `--collect-only` on their modules.
- **Test first.** Every task writes its failing test first and shows it failing for the stated
  reason.
- **Complexity.** A function's cyclomatic complexity is at most 12. `launch_two_turn`,
  `_dispatch_provider` and `DashboardApp.handle` gain at most one branch each; new logic goes into
  helpers.
- **What tests assert.** No test asserts literal prompt text or a sentence's wording. A test reads
  a reason by its code, a command by its argv, and a record by its fields.
- **The owner's files.** Fixtures of store files are synthesized with the key shapes named by the
  design's *Store* reads. No line of the owner's own transcripts or rollouts enters the repository,
  and a script that reads them prints counts, key names and enum values only.
- **Merging.** A workflow launched from the main checkout must not be running when `main` is
  fast-forwarded. Spec text, the capability matrix row and the code land in the same change.

## Tranches

Task ids are `T<tranche>.<n>`. Every task has one implementer and one review. The selector is what
the task's own tests run under.

### L0 and the registry probe (run)

Both ran on 2026-11-30 ([ledger](#ledger)), and their findings are in the design (*Live*). The
start grace keeps to the transcript (T1.5). Codex needs no outside-git flag (T3.2). Claude's end
rule reads the process registry (T1.4, T1.5).

### T1: The Claude client (design N1 to N12, Claude rows)

**Goal.** Under `run --chat`, a two-turn call of `claude_unrestricted_workspace` runs its task turn
in a stand-in Claude TUI, in a private tmux server. Then:

- The end rule fires (an end marker, the registry `idle` for the quiet window), unless a
  read-write client holds the turn.
- The client is hung up, its session is copied and its turn recorded.
- Two-turn's launches 2 and 3 resume the pinned session.

A person can attach, and processes, resume, the cap and the environment behave as N11 and N12
state. Every other call is unchanged.

**Order.**

1. T1.1 to T1.4 can start now, in parallel. T1.0 is done.
2. T1.5 after them.
3. L1-Claude runs on the commit that completes T1.4 and T1.5.
4. Then T1.6 to T1.9.

**Files.**

- New:
  - `tests/fixtures/providers/fake_interactive_claude.py`;
  - `orchestrator/workflow/evaluated/interactive_turns.py`;
  - `tests/test_workflow_evaluated_interactive_turn.py`.
- Changed, with what changes in each:
  - `tests/stand_in_kit.py`;
  - `orchestrator/providers/interactive_terminal.py`;
  - `orchestrator/providers/registry.py` and `orchestrator/providers/executor.py`: the
    environment of `prepare_interactive_invocation`;
  - `orchestrator/providers/native_store.py`;
  - `orchestrator/workflow/evaluated/providers.py` (`launch_two_turn`) and
    `effect_execution.py` (passing `chat`);
  - `orchestrator/workflow/evaluated/resume_prefix.py`: the message;
  - `orchestrator/dashboard/commands.py` and `run_page.py`: the row's reason and lines;
  - the `report` renderer.
- Tests also go into `tests/test_provider_interactive_terminal.py` and
  `tests/test_provider_native_store_interactive.py` (the interactive store tests; moved out of `tests/test_provider_native_store.py` before the merge, see the ledger).

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T1.0 | **Done: the recorded evidence.** L0 and the registry probe ([ledger](#ledger)) stand for the replay this task was. Old transcripts carry no registry history, so no replay is run. The probe's two turns are the sequences T1.1's stand-in reproduces | none | none | none |
| T1.1 | **Built (5753dcec4).** **`fake_interactive_claude.py`, a Claude-shaped TUI.**<br>Arguments: it takes `--session-id <uuid>` and its last argument as the first prompt, records its argv in the kit, and prints a ready line.<br>Store: it writes `<CLAUDE_CONFIG_DIR>/projects/<dir>/<uuid>.jsonl` one line at a time. Each turn is a submitted `user` row, then assistant rows (one per content block, with equal `message.usage` and a `message.model`, `stop_reason` `end_turn` on the last), then `system`/`turn_duration`.<br>Registry: it writes `<CLAUDE_CONFIG_DIR>/sessions/<pid>.json` with `pid`, `sessionId` and `status` once it is at its prompt, and removes it on exit. It moves the status as the real client did in the probe: `idle` at its prompt, `busy` from the submitted prompt, `shell` from a `turn_duration` while background work runs, `busy` while a report starts the next turn, and `idle` 0.1 s before the last `turn_duration`.<br>Terminal: each line typed into its terminal is a further turn. It stays alive until SIGHUP, then exits 0.<br>The kit's `claude` stand-in branches on `-p`: without it, it runs this TUI; with it, it keeps the kit's stream behavior, whose stream names the resumed id.<br>Modes (kit plan):<br>• `ok`; `block` (the first turn waits for `Kit.release`)<br>• `dialog` (prints a question and writes neither file until a line is typed)<br>• `exit_unstarted` (exits 1 before writing any file)<br>• `interrupt` (an interrupt marker, no `turn_duration`)<br>• `bg_after_end` (probe turn 1: `shell` from the first `turn_duration` for 5 s, then a `<task-notification>` turn with `busy`, then `idle` and a second `turn_duration`)<br>• `bg_during_turn` (probe turn 2: a report enqueued and removed inside the turn, `busy` throughout, one `turn_duration`)<br>• `bg_never` (`shell` from its `turn_duration` until it is ended)<br>• `no_registry` (writes no registry file); `unknown_status` (a status on no list after its `turn_duration`)<br>• `peer` (a `turnOrigin` `peer` row mid-turn)<br>• `switch` (on a typed `/clear`, a new session id in its registry file and a new transcript)<br>• `exit_early` (exits 3 before any `turn_duration`)<br>• `ignore_hup` (ignores SIGHUP)<br>• `torn` (writes its last line in two parts, a second apart) | Driven in a real private tmux server by a test, with no orchestrator, each mode shows in the transcript and registry files with the timing stated. Its row and registry keys equal the design's *Store* and *Live* shapes | itself | `tests/test_stand_in_kit.py -k interactive` |
| T1.2 | **Built (380e768c2).** **The adapter (N7).** `InteractiveMemberInvocation` accepts a start with no declared turn queue, and `offer` and `offer_close` then refuse with a typed code. `hang_up(handle, grace, deadline)` sends `kill-pane`, waits for `group_empty` up to `grace`, then runs the existing cleanup, and returns the same proof type as `abort`. Phased delivery's paths do not change | An `offer` without a queue refuses. `hang_up` ends the CLI child of the `sh -c` wrapper within the grace, and an `ignore_hup` child by the cleanup; the server is absent in both cases and no exit-status file is read. A read-write client attached during `hang_up` does not stop the cleanup. The phased adapter and recovery tests pass unchanged | `fake_interactive_claude.py`; a `sh` pane command | `tests/test_provider_interactive_terminal.py tests/test_provider_interactive_terminal_recovery.py` |
| T1.3 | **Built (5b1c6f410).** **The command table and the environment (N3, N11).** `INTERACTIVE_LAUNCH` in `registry.py` has one row, `claude_unrestricted_workspace`. `ProviderRegistry.interactive_call(name)` returns the row for a built-in and `None` otherwise, as M1 does. `prepare_interactive_invocation` removes the template's `env_unset`, and the exact names of `SESSION_UNSET` (`dashboard/terminal.py`) other than the result locator; no prefix is stripped | The argv for model `m`, effort `e` and id `u` equals the table with those values. A template a workflow registers under the name gets `None`. The invocation's environment holds no `env_unset` name and no name of `SESSION_UNSET` but the locator, while the parent's has them. Another `CLAUDE_CODE_` variable passes through. Template data and the program digest are unchanged | none | `tests/test_provider_execution.py -k interactive`, `tests/test_provider_agy.py -k env` |
| T1.4 | **Built (b2e9840ee).** **The Claude reads (N5, N6, N9)** in `native_store.py`. Small: two reads, no rule state.<br>Transcript: complete lines from a byte cursor (a torn last line is never parsed); whether an end marker (`turn_duration` or the interrupt marker) follows the task's prompt row; the typed and peer counts (N9's exclusions); the models the assistant rows name.<br>Registry: the file of `<home>/sessions/` whose `pid` is in a given process group, as `sessionId` and `status`, or `missing` or `unreadable`.<br>The home comes from the call's environment (`CLAUDE_CONFIG_DIR`, else `~/.claude` of its `HOME`) | Over synthesized files:<br>• an end marker before the task's prompt row does not count; one after it does<br>• a torn line is not read until complete; a line that is not JSON raises `NativeStoreError`; a missing transcript reports `missing`<br>• the registry read returns the file of a pid in the group and ignores others; a missing or malformed file reports `missing` or `unreadable`<br>• a home set only in the orchestrator's own environment is not used<br>• the typed count excludes meta, sidechain, compact-summary, task-notification, interrupt and `peer` rows; `peer` counts the last | synthesized fixtures | `tests/test_provider_native_store.py -k interactive` |
| T1.5 | **Built (ea8b87226).** **The task turn** in `interactive_turns.py`. `launch_two_turn` calls it in place of its first launch when `chat` is set. Under `--chat` every two-turn call prints its one console line (N1).<br>The call runs headless, with its reason, when:<br>• the run has a cap, or the template has no row<br>• `T1` begins with `-`<br>• the tmux command it would send is 16,000 bytes or more<br>Otherwise:<br>• Start: write `interactive.json`, pin the id, start the client, add the attach line to `activity.txt`.<br>• Wait: every 0.5 s, read the transcript and the registry (T1.4). The turn has ended when an end marker follows the task's prompt row, the registry names the pinned id and has read `idle` for 3 s, and no hold is on. Keep the last registry `sessionId` and `status` seen; never read the registry after the client ends. The hold is on while `tmux list-clients -F '#{client_readonly}'` shows a 0; when it starts, a `display-message` notice goes to that client and an `activity.txt` line is written. Also watch the 60-second start grace, the deadline and the client's exit.<br>• A client that exits with no store file, or an expired grace, gives the headless run with `interactive_task_not_taken`.<br>• End: `hang_up` with 5 s, then return the id to launches 2 and 3.<br>Failures: `interactive_client_exited`, `interactive_store_unreadable`, `provider_timeout`.<br>`usage.json` is `complete: false` | Through `python -m orchestrator run --chat`, with the kit and one two-turn Claude call:<br>• the committed value, `prompt.txt` and the program digest equal a run without the flag<br>• the console prints one line per call with its code<br>• the interactive argv carries the pinned id and `T1`; launches 2 and 3 carry `--resume <id>` and the contract<br>• `dialog` and `exit_unstarted` give the headless run with `interactive_task_not_taken`, their client gone<br>• the registry's `idle` before the prompt is submitted does not end the turn<br>• `bg_after_end` waits for the second end; `bg_during_turn` ends after its one end<br>• `bg_never`, `no_registry` and `unknown_status` wait until their timeout<br>• a read-write client attached through `tmux attach` in a pty holds the turn until it detaches, and a read-only one does not<br>• `exit_early` fails `interactive_client_exited`<br>• a 2-second timeout over `block` fails `provider_timeout` with no process of the attempt left<br>• a task over the limit runs headless with `interactive_task_too_long`<br>• `--max-cost-usd` gives `interactive_capped_run`<br>• after one interactive attempt, `resume --max-cost-usd` of the run refuses `spend_cap_unmetered` (cause `attempt_unmetered`), and `report` prints the step's usage with `≥` and `cost_usd unknown`<br>• the Codex and `agy` items of a map launch as today | the kit with `fake_interactive_claude.py` | `tests/test_workflow_evaluated_interactive_turn.py -k "launch or headless or hold or timeout or cap"` |
| T1.6 | **Built (536cb2952).** **Processes (N11).** The client's process group is registered with the run's live calls, and the wait loop polls the registration's `cancellation_requested`: the first signal hangs the client up and ends its server. The third signal SIGKILLs the group and the tmux server whose pid `server.json` records. A run killed by SIGKILL leaves the client and the server alive. `resume` and `invalidate` then refuse with `resume_attempt_process_alive`, and the message adds the attach line and the `kill-server` command built from `interactive.json` | • Ctrl-C (the kit's `interrupt` mode, in a serial call and in a map call) exits 130 with one `resume` line, and leaves no process carrying the locator and no tmux server.<br>• Three signals in a row leave no tmux server of the run and no process with the locator in its environment.<br>• After SIGKILL of the run, `call_processes` lists the client and the server, and `resume` and `invalidate` refuse with that message.<br>• After the printed `kill-server`, `resume` reruns the call with the next ordinal and commits.<br>• A forged `interactive.json` gives no command in the message | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "signal or kill or resume"`, `tests/test_resume_live_attempt.py` |
| T1.7 | **Built (7f7e22d0d, fixed in bdfd17eb7).** **The operator (N10).** The Chat tab's live row gets the reason `interactive`, the watch and type lines (built only from a reservation `from_dict` accepts) and its state (running, held, ended). `report`'s "In Flight" entry prints the type line. `orchestrator message` refuses `no_open_input`. An ended row keeps its continue command. A line sent with `tmux send-keys` into the `block` client during its turn is a further turn, and the run waits for it. A `/clear` typed into a `switch` client fails the attempt with `interactive_session_switched`, from the last registry `sessionId` the poll saw, once no read-write client is attached | Each assertion is read by code and argv. A forged reservation token shows no line. For a run without interactive rows, the headers and the other tabs are byte-identical to before. The typed turn delays the contract launch until its own end. The switched attempt is not resumed | the kit; `tmux send-keys` from the test | `tests/test_dashboard_chat_tab.py -k interactive`, `tests/test_workflow_evaluated_interactive_turn.py -k "typed or switch"` |
| T1.8 | **Built (5b4081720).** **The record (N9).** At hang-up: `session.jsonl`, a byte copy of the transcript, created exclusively with mode 0600 and labelled as unmasked provider content wherever it is linked; and `interactive-turn.json` (session id, how the turn ended, `typed`, `peer`, `models`, the last registry `sessionId` and `status` seen). `report` prints `typed in the terminal: <n> (attempt <k>)` for a row whose count is above 0, and its JSON form carries the count. A run without interactive rows reports byte-identically | Each ending (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`, `session_switched`) writes its value. The copy equals the store file at hang-up and has mode 0600. A model switched by the stand-in shows in `models`. The `peer` mode counts 1 in `peer` and 0 in `typed`. The report line appears only with a count above 0 | the kit | `tests/test_cli_report_command.py -k interactive`, `tests/test_workflow_evaluated_interactive_turn.py -k record` |
| T1.9 | **Built (this change).** **The documents.**<br>• `specs/providers.md`: the subsection and the open-input sentence<br>• `specs/cli.md`: `--chat`'s line and reasons, the P2 message, the tab, `report`, the cap's refusal<br>• `specs/state.md`: the three files<br>• `specs/security.md`: the private server, the environment, the task in the process list, `session.jsonl`, and that any Claude session of the owner can message the call's agent, which runs with permission checks bypassed<br>• a capability matrix row ("Claude only; stand-ins and real tmux; L1 result")<br>• the drafting guide's two-turn recipe (a pointer and the advice to set `:timeout-sec`)<br>• the monitoring guide's attach lines | The end-to-end check below; `scripts/check_doc_links.py` on each changed file | the kit | none of its own |

**Decisions the tasks take as given.**

- The quiet window is 3 s, the start grace 60 s, the poll 0.5 s, the hang-up grace 5 s and the tmux
  command limit 16,000 bytes. They are constants, not options (design N4, N5, N7). A test may pass
  shorter durations to the function, as Chat T2.3 passes a short quiet period.
- `interactive.json` is written before the adapter's first backend action, as phased delivery
  writes its receipt. Its reservation is the one the adapter is given.
- When a call runs headless for a reason, its launch 1 is two-turn's own, unchanged.

**What T1 makes harder.**

- A run with an interactive attempt cannot be resumed under a cap.
- A survivor of a killed run blocks `resume` until the owner stops it.
- A task turn whose background work never ends holds the call until its timeout, and the call
  fails (design N5).
- Any Claude session of the owner can message the call's agent (design N10).

**Closes.** N1 (Claude), N2, N3 (Claude row), N4, N5 (Claude), N6 (Claude), N7, N8, N9 (but the
typed lines in `activity.txt`), N10 (but T2), N11, and N12 (without L2's answer).

**End-to-end check.** In a scratch directory, run the kit's two-turn workflow through
`python -m orchestrator` on a closed `PATH` with `fake_interactive_claude.py`:

1. `run --chat`. Read the console line and the attach line from `report`. Attach read-only with
   `tmux`; attach read-write in a second terminal and type a line; detach; release the call. Read
   the committed value, `session.jsonl` and `interactive-turn.json`.
2. Run the same without `--chat`, and compare the values and the attempt directories. Only
   `interactive.json`, `session.jsonl`, `interactive-turn.json` and the activity lines differ.
3. Repeat with `kill -9` of the run mid-turn. `resume` refuses with the lines; stop the server;
   `resume` commits.

**Gate.** The selectors, the sampled suite, the end-to-end check, L1-Claude's result in the ledger,
the whole suite before the merge (T1 changes what a launch does), and a review against N1 to N12.

### T2: A browser link to a live interactive pane (owner decision 6)

**Goal.** Under `dashboard --terminal`, the Chat tab of a live interactive row links to the
browser terminal. Its wrapper attaches read-write to the call's pane with the type line the tab
prints. The browser's client holds the turn as any read-write client does, and closing the tab
releases it. The contracts are the [Chat design](../design/dashboard_chat.md#level-3-a-terminal-in-the-browser)'s
X5 to X10 as amended on 2026-12-02, and N10's Dashboard bullet.

**Decided** by the owner on 2026-12-02 ([ledger](#ledger)). The coordinator's rulings are in the
Chat design's Owner Decisions.

**Prerequisites, as they stand.**

- T1 is on `main`, and L1-Claude passed ([ledger](#ledger), 2026-11-30).
- Chat T6, the browser terminal, is on `main`.
- tmux 3.4 and `ttyd` 1.7.4 are on the owner's machine. Tests that need the real program skip
  where it is missing, as Chat T6.3's do.

**Files.** No new module.

- Changed:
  - `orchestrator/dashboard/terminal.py`: the wrapper's second row kind;
  - `orchestrator/dashboard/run_page.py`: `_terminal_lines` and the state sentence;
  - `orchestrator/dashboard/commands.py`: the `interactive` sentence only.
- Unchanged: `chat_state`, `ttyd_argv`, `ttyd_env` and the runtime.
- Tests: `tests/test_dashboard_terminal.py`, with the `interactive_live` fixture imported from
  `tests/test_dashboard_chat_tab.py`.

**Order.** T2.1, then T2.2 (both edit `specs/cli.md`), then T2.3. One implementer.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T2.1 | **Built (159302a96).** **The wrapper's attach (X5, X6, X9).** The wrapper goes on for the reason `interactive` when `chat_state` gives the row its attach lines, and takes the type line, the last of them. It checks that the reservation's `tmux.sock` is a socket, discards pending input (`termios.tcflush`) and replaces itself with the type line, `tmux` resolved to an absolute path on `PATH`. It enters no directory, asks nothing and leaves `TMUX` as it is. An `interactive` row without attach lines, or one whose socket is missing, is refused `no_terminal`.<br>**Documents:** `specs/cli.md`, the `--terminal` sentence and the wrapper's paragraph (it names `call_ended` as its only row kind today: add the second kind, the attach command, no question, the refusal `no_terminal`); `specs/security.md`, the terminal paragraph (what an attach can cause: typing into the agent, holding its turn) and the interactive turns' readers bullet | Over the `interactive_live` fixture (a `--chat` run whose two-turn Claude call waits in the TUI stand-in in mode `block`):<br>• With `tmux_stand_in` first on the wrapper's `PATH`, the wrapper in a pty runs it once. Its argv equals the tab's type line from the second word on, and its first word is the stand-in's absolute path. Nothing is printed before it, so there is no question. Its environment has no `PYTHONPATH` and no result locator.<br>• Each of these refuses with `orc-chat: refused: no_terminal`, exits 2 and makes no tmux call: a forged reservation token; an `interactive-turn.json` beside the record; a record that names a reservation made with `reserve` (a private directory that has no socket). With no tmux on `PATH` the code is `no_tmux`.<br>• With the real tmux, the wrapper's client is listed by `list-clients` with `client_readonly` 0. The tab's `data-state` reads `held`, and `activity.txt` has the hold line.<br>• SIGHUP of the pty, which `ttyd` sends when a tab closes, leaves no client, and the state reads `running`. After `kit.release` the call commits.<br>• With `TMUX` in the wrapper's environment naming the call's own socket, it still attaches.<br>• Bytes written to the pty before the wrapper starts do not reach the TUI: its transcript gains no user row from them.<br>• Two wrappers give two clients. After one hang-up the state stays `held`; after both it reads `running`.<br>• Through the real `ttyd` started by `terminal.start` over the run's workspace, a websocket opened with the link's three values attaches a read-write client, and closing the websocket leaves none.<br>• The module's ended-row tests pass unchanged | The kit with `tests/fixtures/providers/fake_interactive_claude.py` on a closed `PATH`; `tmux_stand_in`; the real tmux and `ttyd`, skipped where missing | `tests/test_dashboard_terminal.py -k interactive`, then `tests/test_dashboard_terminal.py` |
| T2.2 | **Built (b2950e94f).** **The tab (X10).** Under a running terminal, `_terminal_lines` gives a live `interactive` row that has its attach lines the link, the login line and the line on how to leave (the call waits while the tab is open; quitting the CLI there fails the call). The state sentence names the link. The `interactive` sentence names the tmux commands instead of counting them, since the follow command comes first.<br>**Documents:** `specs/cli.md`, the Chat tab's passage (the link and its lines for a live `interactive` row, and the cases without one); `docs/workflow_monitoring.md`, the browser terminal bullet and "Type Into A Live Call" (the link opens the pane; the call waits while the tab is open; leave by closing the tab; quitting Claude there fails the call); `docs/capability_status_matrix.md`, the "Dashboard and `report`" row and the "Interactive task turns" row; the Status lines of both designs and of this plan | • The live `interactive` row's commands group starts with the link, whose `href` equals the row's `Terminal.link`. Then come the login line, the line on how to leave (read by its attribute) and the follow, watch and type lines, unchanged. `data-reason` stays `interactive` and `data-state` stays.<br>• No link: without a terminal; with `ttyd` ended (the stopped line instead); for a forged reservation; once the turn's record exists; for a run directory outside the pattern; for a live plain row and a phased row.<br>• With a terminal, only the Chat tab of rows with a continue command or attach lines differs from the same dashboard without one, on every route (the existing every-route test, over a run with an interactive row) | The kit with the TUI stand-in in real tmux, skipped where tmux is missing | `tests/test_dashboard_terminal.py -k "interactive and tab"`, `tests/test_dashboard_chat_tab.py -k interactive` |
| T2.3 | **The owner's check in a browser**, as Chat T6.7. The steps are [below](#t23-the-check-by-hand) | The owner's account in the ledger, with the browser's name and version, `ttyd --version` and `tmux -V` | The TUI stand-in; the real `ttyd`, tmux and browser; no provider | by hand |

No test asserts the wording of a sentence. A test reads the link by its `href`, a line by its
attribute and a refusal by its code.

<a id="t23-the-check-by-hand"></a>**T2.3, the check by hand.** Setup, prepared by the coordinator
in a scratch directory:

- the kit's two-turn workflow (`tests/stand_in_kit.py`, with `fake_interactive_claude.py` in mode
  `block`), started with `python -m orchestrator run --chat` on a closed `PATH`;
- `python -m orchestrator dashboard --workspace <ws> --terminal`, with the real `ttyd` and tmux;
- the command that releases the stand-in's first turn (`touch <kit>/release-item0`), written
  beside them.

It passes when all seven are seen:

1. The live row's Chat tab shows the link above the commands, the login line, and the line that
   the call waits while the tab is open. A dashboard over the same workspace started without
   `--terminal` shows no link.
2. The link opens a new browser tab showing the stand-in's screen at once, with no question.
   `tmux -S <socket> list-clients`, with the socket of the tab's type line, lists one client with
   `client_readonly` 0.
3. A line typed in the browser and Enter reaches the stand-in as a further turn.
4. After the release the stand-in stops, and the call does not go on: the run page reads `held`
   for a minute. Ctrl-b d shows "Press ⏎ to Reconnect", and Enter attaches again with no
   question.
5. A second browser tab on the same link shows the same screen. Closing one leaves the page at
   `held`. Closing the other lets the step commit within seconds, and `report` prints its typed
   count.
6. The same link, opened after the step has committed, shows X6's question for the continued
   conversation, and Enter alone starts nothing.
7. In a second run, Ctrl-C on the dashboard while a browser tab is attached ends the hold, and
   the call goes on.

**What T2 makes harder.**

- A browser tab left open holds a live call until its `:timeout-sec`, and a call without one
  without limit. A connection that drops without closing holds it until `ttyd` hangs it up, which
  is not established (Chat design, Not Established).
- One link has two meanings, chosen by the row's state. A change to the attach lines (N10) is a
  change to an executed command.
- The link is CLI-agnostic: a Codex interactive row gets it as soon as it shows attach lines, so
  T3 must give Codex the hold first (T3.4 repeats T2.1's hold tests for a Codex row).
- `interactive-turn.json` does not tell typing in the browser from typing in the operator's own
  terminal.
- A read-only browser link would need a request value X4 does not have, or a second `ttyd`.

**End-to-end check.** T2.1's test through the real `ttyd`, then T2.3.

**Gate.**

- The selectors.
- The two dashboard modules whole, and `tests/test_workflow_evaluated_interactive_turn.py -k hold`.
- A sampled suite.
- An independent review of the diff against X4 to X10 and N10, with an attacker's eye on the
  wrapper: forged records, the socket, input typed ahead.

T2 changes no launch, so under the owner's rule of 2026-12-01 (AGENTS.md) it merges on these,
without the whole suite. T2.3 is not a condition of the merge, as Chat T6.7 was not. Until the
owner's account is in the ledger, the capability matrix row says that it is not recorded.

**Spend.** None. No task calls a provider, and no live check is planned: T2.3 uses the TUI
stand-in.

### T3: The Codex client (design N3, N5, N6, Codex rows)

**Goal.** Under `run --chat`, a two-turn call of `codex_unrestricted_workspace` or
`codex_gpt55_unrestricted_workspace` runs its task turn in a stand-in Codex TUI, in a private tmux
server. Then:

- The runtime claims the rollout that the processes of the client's session hold open (design
  N6).
- The end rule fires: the task's turn has its end, every thread of the session is at rest, and
  that has held for the quiet window, unless a read-write client holds the turn (design N5).
- The client is hung up, its rollout is copied and its turn recorded.
- Two-turn's launches 2 and 3 resume the claimed session.

Processes, `resume`, the cap and the environment behave as N11 and N12 state. A Claude call
behaves as before, except that a task of one word now runs headless; every other call is
unchanged.

**Prerequisites, as they stand.**

| Prerequisite | State |
| --- | --- |
| T1: the adapter's start without a turn queue and its `hang_up`; the wait loop with the hold; the records' writer; the Chat tab's row, `report`'s lines and `resume`'s message | On `main` |
| T2: the browser link to a live interactive pane, which reaches any row that shows attach lines | On `main` |
| Two-turn delivery on the two Codex templates (`codex exec --json`, then `codex exec resume ${SESSION_ID} - --json`) | On `main`; probed against the real CLI on 2026-11-30 |
| L0's Codex result | In the [ledger](#ledger) |
| The design's Codex evidence: the help, the local rollouts and the running processes | In the design (*Help*, *Store*, *Measured*, and its table of rollout lines) |
| A readable `/proc` | Needed by the claim; the adapter and `resume`'s refusal need it already |
| tmux | Installed (3.4); tests skip where it is missing |
| `codex-cli` with a ChatGPT login | Installed (0.172.0); needed by L1-Codex only |
| The re-check of Claude's path after T3.0 | Run on 2026-12-02 in two calls; every condition held, and T3.0 merged ([ledger](#ledger)) |
| L1-Codex, in two stages | Both run on 2026-12-02 with no terminal answer ([ledger](#ledger)); stage 2 ended with items 4, 5 and 10 and the sub-agent call unanswered, so those stay covered by stand-ins only |

**Order.**

1. T3.0 first, alone, with its own commit, review and gate. It lands on `main` before the rest
   of T3 and before T5, which builds on the same seam.
2. L1-Codex stage 1 has run, with no terminal answer ([ledger](#ledger)), so nothing holds
   T3.1 to T3.3 back but T3.0.
3. T3.1, T3.2 and T3.3 can start together.
4. T3.4 after them, then T3.5.
5. L1-Codex stage 2 runs on the commit that completes T3.5, so that it runs the end path as it
   will ship.
6. T3.6 only if stage 2 finds a process alive in the client's session after the hang-up.
   Stage 1 found the rollout's writer in the pane's own process group and no such process.
7. T3.7 last, with L1-Codex's result.

**Files.**

- New: `tests/fixtures/providers/fake_interactive_codex.py`.
- Changed, with what changes in each:
  - `orchestrator/workflow/evaluated/interactive_turns.py`: Claude's reads behind a reader
    (T3.0); then Codex's reader, the one-word refusal, the set of claimed ids, and
    `interactive.json`'s `session_id` only where one is pinned (T3.4);
  - `tests/stand_in_kit.py`: the `codex` stand-in's TUI branch and its `exec` stream;
  - `orchestrator/providers/registry.py`: two rows in `INTERACTIVE_LAUNCH`;
  - `orchestrator/providers/executor.py`: how `prepare_interactive_invocation` selects the
    launch row;
  - `orchestrator/providers/native_store.py`: the Codex reads;
  - `orchestrator/dashboard/commands.py`: one condition in `_interactive_attempt` (T3.5).
- Expected to stay as they are: `interactive_terminal.py`, `_interactive_terminal_lifecycle.py`,
  `providers.py`, `dashboard/terminal.py`, `run_page.py`, the `report` renderer and
  `resume_prefix.py`. A task that finds it must change one of them stops and returns to
  design.
- Tests go into the modules T1 and T2 used: `tests/test_stand_in_kit.py`,
  `tests/test_provider_execution.py`, `tests/test_provider_native_store_interactive.py`,
  `tests/test_workflow_evaluated_interactive_turn.py`, `tests/test_dashboard_chat_tab.py`,
  `tests/test_dashboard_terminal.py` and `tests/test_cli_report_command.py`.

In the stand-in column, "the kit" is `tests/stand_in_kit.py` with `fake_interactive_codex.py`, on
`closed_path(...)`. Every test that can start a Codex TUI sets `HOME` and `CODEX_HOME` to scratch
directories, so none reads or writes the owner's store. That includes the existing tests which
run a two-turn Codex call under `--chat` and start no TUI today.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T3.0 | **Built (f457cb8bf, revised in 7e0abf8bf).** **The reader seam: Claude's reads behind one object, with no change in behaviour.**<br>Today `_Watch` (`_read_transcript`, `_read_registry`, `_quiet`, `_exited`, the switched check), `_record`, `_failed_start`, `_abandon_start` and `_started_turn` call Claude's readers of `native_store.py` directly. They move into one reader for Claude in `interactive_turns.py`, made once for the call from the launch row's first word through a one-entry mapping.<br>The reader answers the seven questions of the design's table: read what is new; whether the task was taken, while the client lives and once it has ended; the session's id; whether the client has left the session; whether the turn is over and the session has been at rest for the quiet window, with the clock a hold restarts; whether a client that exited had ended its turn; the file to copy and the record's facts.<br>`_Watch` keeps the loop and the hold. Nothing else changes: the same reads in the same order in each poll, the same reasons and failures, the same records byte for byte, no new option. There is no base class, no registration and no question that neither Claude nor Codex needs.<br>The names the tests reach stay where they are: the module's constants, `_invocation`, and `_Watch` with `run`, `_held` and `_tmux` | A refactor has no failing test to write first. In its place:<br>• every test of the selectors passes with no test changed<br>• a mutation check, reported with its output: with the reader's quiet answer made always true, `test_launch_registry_idle_before_the_prompt_does_not_end_the_turn` and `test_launch_short_idle_between_two_turns_of_the_client_does_not_end_the_turn` fail; with its taken answer made always false, `test_headless_never_after_a_watch_that_read_not_taken_just_before_the_transcript` fails; with its switched answer made always false, `test_switch_by_clear_fails_interactive_session_switched_once_the_terminal_detaches` fails; each is restored | the kit with `fake_interactive_claude.py`, as T1 | the whole of `tests/test_workflow_evaluated_interactive_turn.py`; `tests/test_dashboard_chat_tab.py -k interactive`; `tests/test_dashboard_terminal.py -k interactive`; `tests/test_cli_report_command.py -k interactive`; `tests/test_resume_live_attempt.py`; `tests/test_provider_native_store_interactive.py` |
| T3.1 | **Built (ee6cfae26).** **The Codex stand-ins.**<br>**`fake_interactive_codex.py`, a Codex-shaped TUI.** Arguments: the row of design N3, with the first prompt last; it records its argv in the kit and prints a ready line.<br>Store: half a second after its start, and not before, it creates `<CODEX_HOME>/sessions/YYYY/MM/DD/rollout-<local time>-<uuid>.jsonl` (the home from its own environment, else `$HOME/.codex`), opens it once for appending and keeps it open until it exits.<br>Lines: each has the envelope the design's [Codex Rollout Lines](../design/provider_interactive_calls.md#codex-rollout-lines) table gives its kind: the place of its name (`type`, or `payload.type` under `event_msg`, or `payload.item.type`), `turn_id` where the table says so, and `thread_id` equal to the rollout's own `id` on every `item_completed`. It writes no key the table does not name.<br>First `session_meta` (`id` equal to `session_id` and to the file name's id, `cwd`, `timestamp` in UTC, `source` `cli`, `originator` `codex-tui`, `history_mode` `paginated`). The first turn is `task_started` (`turn_id`, `turn_attribution.turn_trigger` `user`), an injected user-role `response_item`, `world_state`, `turn_context` (`turn_id`, `model`, `effort`, `cwd`), `thread_settings_applied`, a user-role `response_item` with the prompt, the `UserMessage` item, a reasoning `response_item`, `token_count` with a cumulative `total_token_usage`, an `AgentMessage` item, and `task_complete` with the same `turn_id`. A later turn starts with `thread_settings_applied`, then `task_started`.<br>Terminal: a line typed while a turn is open joins it as a further `UserMessage` item; a line typed at rest starts a turn. `/model NAME` writes `thread_settings_applied` and names the model of the turns after it. It exits 0 on a hang-up and writes `kit/tui-exit-<name>.json` (its turn ends and its exit time), as the Claude stand-in does.<br>Modes (the first turn unless stated):<br>• `ok`; `block` (waits for `Kit.release`)<br>• `dialog` (prints a question and writes no file until a line is typed); `exit_unstarted` (exits 1 before any file)<br>• `exit_early` (exits 3 after its `UserMessage`, before any end)<br>• `abort` (a `turn_aborted`, no `task_complete`)<br>• `self_start` (1 s after its end, a `task_started` with `turn_trigger` `goal` and no `UserMessage`, ended 2 s later)<br>• `late_item` (a `CommandExecution` `item_completed` 1 s after its end, then nothing); `settings_only` (a `thread_settings_applied` 1 s after its end, then nothing)<br>• `unknown_after_end` (a line of an unknown `type` 1 s after its end); `work_after_end` (a reasoning `response_item` and a `token_count` 1 s after its end, with no `task_started`)<br>• `subagent` (in its turn it writes a `SubAgentActivity` item with `kind` `started` and an `agent_thread_id`, and opens and keeps open that thread's rollout, whose `session_meta` has the thread's `id` and the root's id in `session_id` and `parent_thread_id`; the thread's turn ends 4 s after the root's)<br>• `subagent_late` (the same item, but the thread's rollout is created 5 s after the root's end and its turn ends 2 s after that); `subagent_never` (the thread's turn never ends)<br>• `foreign_thread` (it also holds a rollout whose `id`, `session_id` and `parent_thread_id` are of no thread of this session and which is not a root)<br>• `switch` (on a typed `/new` and then a line, it opens a second root rollout and writes the turn there)<br>• `decoy` (before its own rollout it writes and closes another root rollout with the same `cwd`, a later `session_meta.timestamp` and the same first `UserMessage`)<br>• `child_writer` (a child in the TUI's session, in a process group of its own, writes the rollout and holds it, and exits when the TUI does)<br>• `handed_off` (a child in a session of its own, with no terminal, writes the rollout and holds it, as a shared server would, and exits when the TUI does)<br>• `ignore_hup`; `torn` (writes its `task_complete` in two parts, a second apart); `garbled` (writes a line that is not JSON)<br>**The kit's `codex` stand-in.** A launch whose first argument is not `exec` runs this TUI, as `claude` without `-p` runs Claude's. An `exec` launch with `--json` reads its prompt from standard input and prints a Codex-shaped stream: `thread.started` with a new id, or the id given after `exec resume`; `turn.started`; an `agent_message` item; `turn.completed` with a `usage` that is cumulative over the launches of one thread, as the two-turn tests' stand-in reports it (`tests/test_provider_two_turn.py`); then the report and the result bundle | Driven in a real private tmux server by a test, with no orchestrator:<br>• each mode shows in the rollout with the lines and timing stated<br>• no rollout exists before the half second has passed<br>• the stand-in's process holds its rollout open (the test reads `/proc/<pid>/fd`); in `child_writer` a process of its session outside its process group does; in `handed_off` no process of its session does<br>• every line's envelope is its row of the design's table, and every key it writes is one the table names<br>• an `exec resume ID` launch's stream names `ID`, and a fresh one a new id | itself | `tests/test_stand_in_kit.py -k codex` |
| T3.2 | **Built (48877a380).** **The rows and how a row is selected (N3).** `INTERACTIVE_LAUNCH` gains `codex_unrestricted_workspace` and `codex_gpt55_unrestricted_workspace`, both with the command of design N3. `prepare_interactive_invocation` takes the launch row on a keyword of its own (`task_turn=True`) and no longer because a session id is given; it passes the id only into a row that has `${SESSION_ID}`. `interactive_turns._invocation` passes the keyword | New:<br>• the argv of each Codex name for model `m`, effort `e` and prompt `p` equals the row with those values: `--no-daemon`, the bypass flag, the two `--config` words, `p` last, and no id<br>• a row with `${SESSION_ID}` and no id given is a preparation error; Claude's argv is unchanged<br>• without the keyword, a Codex template still fails `interactive_session_capability_invalid`: its `interactive_session_support` is unset, so it is not admitted to phased delivery<br>• a template a workflow registers under a Codex name gets `None`; the built-in `codex` template's phased capability is unchanged<br>• the invocation's environment holds no name of `SESSION_UNSET` but the locator; template data and the program digest are unchanged<br>Existing tests of `tests/test_provider_execution.py` that change, because they select the row by passing `session_id`: `test_interactive_call_argv_equals_the_table_row_with_the_call_values`, `test_interactive_invocation_environment_drops_env_unset_and_claude_session_names` and `test_interactive_call_is_a_built_in_row_only`, which also asserts today that the Codex name has no row. `test_interactive_row_leaves_the_template_out_of_phased_delivery` passes unchanged | none | `tests/test_provider_execution.py -k interactive`; `tests/test_provider_interactive_terminal.py` passes unchanged |
| T3.3 | **Built (b44b635b0).** **The Codex reads (N5, N6, N9)** in `native_store.py`. Small: reads, no rule state.<br>Home: the call's `CODEX_HOME`, else `.codex` of its `HOME`, never the orchestrator's own environment.<br>Held rollouts: for a session id, by pid, the files named `rollout-*.jsonl` under `<home>/sessions/` that each process of that session has open, from `/proc/<pid>/fd`, with real paths compared. A pid that cannot be read is skipped. The same read over every process of the user, with whether each holder has a controlling terminal, serves the check before a headless run.<br>Thread facts, over the rows `read_complete_lines` returns: the `session_meta` identity (`id`, `session_id`, `cwd`, `timestamp`, `originator`) and whether it is a root (`id` equals `session_id`); whether a turn end follows the first `UserMessage` item; whether the rollout is at rest (design N5: the last `task_started` has an end with its `turn_id`, and every line after that end is a `thread_settings_applied` or an `item_completed` of a `CommandExecution` or a `SubAgentActivity`); the thread ids its `SubAgentActivity` items name; the number of `UserMessage` items; the models the `turn_context` lines name. It reuses `_codex_events`. A first line that is not a `session_meta` with a UUID `id` equal to the file name's, or a turn event with no string `turn_id`, raises `NativeStoreError`.<br>Created since: the rollouts under `<home>/sessions/` that are roots with `originator` `codex-tui`, whose `cwd` is a given directory (real paths compared) and whose `session_meta.timestamp`, read as UTC, is at or after a given wall-clock time; less those a live process with a controlling terminal holds open, and less a given set of ids | Over synthesized files and helper processes:<br>• at rest after `task_complete` and after `turn_aborted`; not while the last `task_started` has no end; not when the last end names another turn; an earlier turn that never got its end does not keep a later ended turn open<br>• after an end, `thread_settings_applied` and a `CommandExecution` or `SubAgentActivity` item leave it at rest; a `response_item`, a `token_count`, a `thread_goal_updated`, an item of another type and a line of an unknown `type` do not; a further end restores it<br>• an end before the first `UserMessage` item is not the task's<br>• the named threads are the `agent_thread_id` values of its `SubAgentActivity` items, of any `kind`<br>• the `UserMessage` count leaves out user-role `response_item` lines; the models are in order of use<br>• a torn last line is not read until complete; a line that is not JSON raises; a `session_meta` whose `id` differs from the file name's raises<br>• a child that opens a rollout for appending is listed under its pid, also when it is in the session but in a process group of its own; a rollout it has closed, a file outside `sessions/` and a process of another session are not<br>• a home set only in the orchestrator's own environment is not used<br>• created since: a root TUI rollout of the directory made after the time is found, also when a process with no terminal holds it; an older one, one of another directory, a sub-agent's, one whose `originator` is `codex_exec`, one that a process started under a pty holds, and one whose id is in the given set are not | synthesized fixtures; child processes of the test | `tests/test_provider_native_store_interactive.py -k codex` |
| T3.4 | **Built (f507cb304; revised after review in cdf6b9238, fa34a55c9, 7ba679670).** **The Codex task turn** in `interactive_turns.py`: Codex's reader beside Claude's, in the seam of T3.0, with no change to the loop.<br>Claim: among the processes of the client's session (its id is the `pgid` of `client.json`), exactly one root rollout held open; the reader keeps the path, the id and the set of pids that hold it, reads only those pids afterwards, and adds the id to the run's set of claimed ids.<br>Left the session: a pinned pid holds a root rollout of another id, or two roots are held before a claim. A rollout that is neither of the claimed session nor a root is logged once and left alone.<br>At rest: design N5 over the claimed rollout and the other held rollouts of the session, with the claimed rollout still held and with every named thread held and at rest.<br>Taken, once the client has ended: created since the client's start for the launch directory, the start taken from `time.time()` just before `adapter.start`, less the run's claimed ids.<br>The quiet clock restarts when a poll reads a new line from any of those rollouts, and when a hold is released, as built.<br>Also: `task_turn` pins an id only for a row with `${SESSION_ID}`, and `interactive.json` has `session_id` only then. `_refusal` gains `interactive_task_one_word` for every row: a task with no whitespace inside it | Through `python -m orchestrator run --chat`, with the kit and one two-turn Codex call unless stated:<br>• the committed value, `prompt.txt` and the program digest equal a run without the flag; the console prints the interactive line with the attach command<br>• the interactive argv is the row with `T1` last; launch 2's argv is `exec resume ID - --json` with the id of the rollout the stand-in held, also under `decoy` and under `child_writer`<br>• two Codex items of one map, each with its `:workspace`: two terminals, two claims, each contract resuming its own id; the same for two items that share one directory and one prompt<br>• `dialog` and `exit_unstarted` give the headless task launch with `interactive_task_not_taken` and a second line that reads `headless`, their client gone<br>• a root TUI rollout that appears in the launch directory during a `dialog` call's grace, held by nobody, fails the attempt `interactive_client_exited` with no headless launch; the same rollout does not when its id is among the run's claimed ids, or when a process started under a pty holds it<br>• `handed_off` fails `interactive_client_exited` after a shortened grace and makes no headless launch<br>• `self_start` waits for the second end; `late_item` and `settings_only` end after one<br>• `subagent` hangs up only after the sub-agent's end, and `subagent_late` only after the end of the rollout that appeared 5 s after the parent's<br>• `unknown_after_end`, `work_after_end` and `subagent_never` wait until their timeout<br>• `foreign_thread` commits, and the log names the rollout once<br>• `abort` goes on to the contract launch<br>• a read-write client attached in a pty holds the turn until it detaches, and a read-only one does not<br>• T2.1's hold tests for a Codex row: the browser terminal's wrapper attaches read-write to a live Codex pane and holds the turn, and its hang-up releases it<br>• a line sent with `tmux send-keys` during `block` joins the turn; one sent after its end starts a further turn the contract waits for<br>• a `/new` and a line typed into `switch` fail `interactive_session_switched` once the client has detached, and no launch resumes<br>• `exit_early` fails `interactive_client_exited`; `garbled` fails `interactive_store_unreadable`; `torn` ends only with the whole line; a 2-second timeout over `block` fails `provider_timeout` with no process of the attempt left<br>• a one-word task gives `interactive_task_one_word`, for a Codex call and for a Claude call<br>• `--max-cost-usd` gives `interactive_capped_run`; usage is `complete: false`; a capped `resume` after an interactive Codex attempt refuses `spend_cap_unmetered`<br>Existing tests that change: `tests/test_dashboard_chat_tab.py::test_reason_of_a_two_turn_codex_call_is_no_open_input`, whose call now runs interactive (its reason becomes `interactive`, and it needs tmux and scratch homes); and the `kits` fixture of `tests/test_workflow_evaluated_interactive_turn.py`, which plans every non-Claude item as `converse`. Every other test of these modules passes unchanged | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k codex`, then the whole module; `tests/test_dashboard_terminal.py -k "interactive and codex"`; `tests/test_dashboard_chat_tab.py -k "two_turn or interactive"` |
| T3.5 | **Built (ef52ab1e8; revised after review in cdf6b9238, fa34a55c9, 7ba679670).** **Processes, the operator and the record for a Codex call (N9 to N11).**<br>One production change, with its failing test first: `commands._interactive_attempt` does not count an attempt whose turn record reads `ended` `not_taken`, so a Codex call whose client did not take the task shows its template's reason (`no_open_input`) and not the sentence of an ended interactive row.<br>The rest are T1's paths, which read nothing of the CLI's. They need no production change, so their tests cannot fail first. Each group below is instead shown to fail under a mutation of the code it pins, with the output in the report, and the code restored; a defect they find is fixed test-first | • Ctrl-C in a serial call and in a map call exits 130 with one `resume` line, and leaves no process carrying the locator and no tmux server; three signals in a row likewise (mutation: the client's registration with the live calls removed)<br>• after SIGKILL of the run, `resume` and `invalidate` refuse with the attach and `kill-server` lines; after the printed `kill-server`, `resume` reruns the call with the next ordinal and commits (mutation: `attempt_terminal` returning `None`)<br>• each ending writes its `ended` value; `session.jsonl` equals the claimed rollout at hang-up, with mode 0600; `interactive-turn.json` holds the claimed id, `typed`, `peer` 0 and `models`, with a model switched by `/model` in it, and no `registry`; `interactive.json` has no `session_id`; a turn that was not taken has `session_id` null and no `session.jsonl` (mutation: the copy skipped)<br>• the Chat tab's live row has the reason `interactive`, the watch and type lines and its state; its ended row's continue command is `codex fork ID` in the launch directory, with the id launch 2 printed (mutation: the row's state read as ended)<br>• `report` prints the type line for a row in flight and the typed count for a row that has one (mutation: the count read as 0) | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "codex and (signal or kill or resume or record)"`, `tests/test_dashboard_chat_tab.py -k "interactive and codex"`, `tests/test_cli_report_command.py -k "interactive and codex"` |
| T3.6 | **Not built: stage 2 found no process of the client's session alive after the cleanup in any call ([ledger](#ledger)).** **Only if stage 2 calls for it: ending the client's session (N7).** It is built when stage 2 finds a process alive in the client's session after the hang-up's cleanup. Stage 1 found none: the helper `codex-code-mode` ended with the client, and the rollout's writer is in the pane's own process group. The step does not reach a command of the agent's, which Codex runs in a session of its own; whether the runtime ends such commands is a separate decision after stage 2 (design N7), and no task here builds it.<br>After the adapter's cleanup has proved the client's group and server gone, `_hang_up` sends SIGKILL to every process whose session id is the client's process group id (`client.json`), waits up to 2 seconds for none to be left, and fails the attempt `interactive_cleanup_incomplete` otherwise, unless another failure is already the attempt's. The stand-in gains the mode `helper`: a child that leads a process group of its own in the TUI's session, ignores SIGHUP and SIGTERM and outlives its parent | In `helper`, and in `child_writer` with a child that does not exit by itself, no process of the client's session is left when launch 2 starts, and none after a timeout or a first signal. Claude's tests pass unchanged | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "helper or child_writer"` |
| T3.7 | **Built (4c540fa1a).** **The documents,** with L1-Codex's result.<br>• `specs/providers.md`, "Interactive task turns (`run --chat`)": the opening and "Which calls" (the two Codex names); the reasons (`interactive_task_one_word`; for Codex, not taken means no rollout held within 60 seconds, and the fallback is headless with the input closed); "The task turn" (the Codex command; no pinned id); "The end rule" (Codex's beside Claude's); "Failures" (as they arise for Codex); "Typing"; "Usage"; "Verified". The command table gains the row of the two Codex templates under `--chat`<br>• `specs/cli.md`: `--chat`'s paragraph (the calls it makes interactive, the new reason code) and the Chat tab's passage (a Codex row's continue command; a call whose client did not take the task is not an interactive row)<br>• `specs/state.md`, attempt directories: `session_id` in `interactive.json` is Claude's; `session.jsonl` copies a Codex rollout; a Codex `interactive-turn.json` has no `registry`, and a null `session_id` when nothing was claimed<br>• `specs/security.md`, the interactive bullet: the Codex task text in the process list, the copied rollout, the reads of `/proc/<pid>/fd`, and `codex queue`<br>• `docs/capability_status_matrix.md`: the interactive row names Codex, what L1-Codex verified and what only stand-ins cover<br>• `docs/workflow_monitoring.md`, "Type Into A Live Call": Codex calls and what differs for them, among it that a Codex call neither waits for nor ends a command the agent left running in the background, worded by what stage 2 finds<br>• `docs/lisp_workflow_drafting_guide.md`, the two-turn recipe's pointer; `docs/index.md`'s row<br>• the design: its Status, "What is true today", the Codex column of the per-CLI table, and Not Established | The end-to-end check below; `scripts/check_doc_links.py` on each changed file | the kit | none of its own |

**Decisions the tasks take as given.**

- The constants are T1's: the quiet window 3 s, the start grace 60 s, the poll 0.5 s, the hang-up
  grace 5 s, the tmux command limit 16,000 bytes. A test may set shorter ones on the module.
- The claim is by the open files of the client's session and needs no lock (design N6). There
  is no claim by directory or text, and no `interactive_session_ambiguous`.
- The allowlist after an end has two kinds, and anything else keeps the turn open (design N5).
- A sub-agent's thread is known from the parent's `SubAgentActivity` items and from the held
  rollouts, and both must show it at rest. Its rollout is not looked up by file name.
- T3 adds one reason code, `interactive_task_one_word`, and no failure code.
- The readers are small objects in `interactive_turns.py` with the same methods, chosen from a
  mapping by the launch row's first word. There is no base class and no registration.
- The run's claimed ids are one set in `interactive_turns.py`, added to under a lock, as the
  live calls of `control.py` are kept.
- A Codex call that does not run interactive runs two-turn's own launch 1, unchanged.
- A Codex call neither waits for nor ends a shell command the agent left running. Codex runs
  such a command outside the client's session (design N5, N7), and no task here tracks it.

**What T3 makes harder.**

- Claude's end path is moved into a reader by T3.0. Its tests and one live call are the guard;
  what L1-Claude showed with the old code is not shown again.
- The kit gains a second TUI stand-in and a Codex `exec` stream. Each follows one CLI version's
  files, and a vendor change shows only in a live check.
- Stage 2 of L1-Codex runs after all of T3's code. Stage 1 has taken the one question
  everything rests on out of that risk, but a failure of a later item still sets built code
  aside.
- A Codex call does not wait for a background command and does not end it, so a workflow moved
  from Claude to Codex can end its task turn earlier than before and leave the command running
  after the call.

**Closes.** N3 (the Codex rows), N4 (the one-word task), N5 and N6 (Codex), and N7 and N9 to N12
for a Codex call, without L1-Codex's answers on usage.

**End-to-end check.** T1's three steps, with a two-turn Codex call and
`fake_interactive_codex.py`: `run --chat` with an attach, a typed line and a detach; the same
without `--chat`, compared; `kill -9` of the run mid-turn, then `resume`.

The browser link of T2 reaches any interactive row that shows attach lines, so T3.4 also repeats T2.1's hold tests (`tests/test_dashboard_terminal.py -k interactive`) for a Codex row: the browser's read-write client holds the turn, and a hang-up releases it.

**Gate.**

- *T3.0:* its selectors with no test changed, its mutation check, the sampled suite, a review
  by an agent that did not write it, and the re-check of Claude's path
  ([below](#gated-live-checks)) with its result in the ledger. It merges by itself.
- *The rest of T3:* the selectors, the sampled suite, the end-to-end check, L1-Codex's result
  for both stages in the ledger, a review against the Codex statements of N3 to N12, and the
  whole suite as the repository's rule for a merge requires.

### T4: The rest (design N9, N12)

**Prerequisites.** T1, and T3 for the Codex half. T4.2 needs L2's answer.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T4.1 | Typed lines in the stream. When the end rule's poller sees a line a person submitted (N9's count), it appends `Operator (terminal): <text>` to `activity.txt`, sanitized as assistant text is | A line typed with `send-keys` shows once, in order. A task notification, a meta row and an injected Codex item show none | the T1 and T3 stand-ins | `tests/test_workflow_evaluated_interactive_turn.py -k typed_activity` |
| T4.2 | After L2:<br>• If the resumed launch's usage includes the task turn, `complete` follows the launches, the cap admits interactive calls (lifting `interactive_capped_run`), and a later capped resume is no longer refused for them.<br>• If not, the task turn's usage is read from `session.jsonl` and becomes the merge's first row (Claude: `message.usage` once per `message.id`; Codex: the last `total_token_usage` before the contract launch). The cap stays off for interactive calls until the owner decides | The branch L2 selects, over fixtures: the merged figures, `complete`, and the cap's admission | fixtures | `tests/test_workflow_evaluated_report_usage.py -k interactive` |
| T4.3 | The documents: the specs' records and usage rule, and the capability matrix row | T1's end-to-end check | the kit | none of its own |

### T5: `agy` (owner decision 3; gated)

Designed and selected on 2026-12-02 and built that day and the next, on `main` (T5.1 to T5.3, T5.5
to T5.7; T5.8 not needed). The contract is the design's
[The `agy` Client](../design/provider_interactive_calls.md#the-agy-client), items AG1 to AG12.
L3's two hand stages ran that day with the real CLI and gave no terminal answer, and its stage C
then ran the built turn and gave none either ([ledger](#ledger)).

**Goal.** Under `run --chat`, a two-turn call of the built-in `agy` that has a `:timeout-sec`
runs its task turn in the `agy` TUI, in the attempt's private tmux server. Then:

- The runtime finds the call's conversation by the lock file the client's own process holds.
- The end rule fires when the CLI's own terminal status has read done for the quiet window (an
  `idle` after a done still counts), the transcript ends on a reply, the conversation index does
  not object and the client is still on that conversation, unless a read-write client holds the
  turn. So the call waits for a background command, a subagent and a timer the agent set, and
  not for a daemon.
- The client is hung up, as Claude's is; the transcript is copied and the turn recorded.
- Two-turn's launches 2 and 3 resume the conversation headless.

A person can attach, and processes, resume, the cap and the environment behave as N11 and N12
state. A call whose `agy` shows a trust dialog despite the session setting, a call with no `:timeout-sec`, a call
that forks a session and a CLI whose index has another shape run headless, each with its reason.

**Prerequisites, as they stand.**

| Prerequisite | State | Needed by |
| --- | --- | --- |
| The Claude client (T1) and the browser link (T2) | On `main` | All tasks |
| The agy fork step (`orchestrator/providers/agy_fork.py`) and its stand-in TUI | On `main` | T5.1, T5.5 |
| The reader seam (T3.0): `_READERS` in `interactive_turns.py` | On `main` (`f457cb8bf`, revised in `7e0abf8bf`) | T5.5 |
| L3 stages A and B, with no terminal answer | Run on 2026-12-02 ([ledger](#ledger)) | Done |
| T3.2: an interactive row is selected by `task_turn=True`, and an id is passed only into a row with `${SESSION_ID}` | On `main` (`48877a380`) | T5.2, T5.5 |
| T3.4 on `main`: Codex's reader beside Claude's, and `interactive.json` with a `session_id` only where one is pinned | On `main` (`f507cb304`, revised) | T5.2, T5.5: they change the same module |
| The owner's choice on trust (design, open decision 1) | Decided (b) on 2026-12-03 and built: the session-only trust passed always; T5 had been built with the refusal | Nothing: a later switch |
| The coordinator's ledger row for stage C, naming its commit | Written ([ledger](#ledger)); stage C run | Stage C |
| Linux `/proc` and tmux | On this machine | T5.1, T5.3, T5.5 |

**What T5 adds to the seam.** T3.0 put Claude's reads behind a reader, made for the call from
its launch row's first word, and the loop asks it seven questions (design, "The Codex Client").
`agy`'s reader answers those seven (design AG11). Its client needs four things more, which T5.5
adds, each answered with nothing by Claude's and Codex's readers:

- reasons of its own to run headless, asked before the reservation: no timeout, the index's
  shape;
- variables for the TUI's environment: the two status variables;
- to be told the pane once it has started, with the attempt's directory and the two functions
  that write to `activity.txt` and to the console: with them it pipes the pane into the status
  filter, looks for the trust dialog until the claim, and writes the notices of a stalled rule;
- a sentence for the console line when the task was not taken: the trust dialog, a sign-in.

The review of T5 added a fifth, `refused`: whether the client shows the trust dialog, which ends
the turn as not taken through the shared hang-up (before, the reader closed the pane itself).

The client is ended by the shared `hang_up`, so nothing is added there.

Two things the review of T3.0 and the building of T3.2 left for this task:

- `task_turn` looks the reader up with `_READERS[<the row's first word>]`, and a row whose first
  word has no reader raises a plain `KeyError`. So the `agy` row (T5.2) and the `agy` reader
  (T5.5) land in one change, and never the row alone.
- T3.2 selects the launch row by a `task_turn=True` keyword and passes an id only into a row
  that has `${SESSION_ID}`. `agy`'s row has none, so T5 passes no id and pins none.

**Order.**

1. **Now, beside T3.1 to T3.5,** whose files they do not touch: T5.1 and T5.3, together.
2. **After T3.4 is on `main`:** T5.2 and T5.5 in one change, then T5.6.
3. L3 stage C, on the commit that completes T5.6, on a ledger row of its own.
4. T5.8 only if stage C finds a process left. T5.7 last.

There is no T5.4. It was the fork step's pane reading and typing moved into pieces the turn
could import, for a typed `/exit`. The typed exit is not built (design AG6): the hang-up was
shown clean by R4, the lock was shown to follow a `/fork`, and the typed exit cost keys, a line
in the owner's input history for each call and the fork step's screens as a dependency. So
`orchestrator/providers/agy_fork.py` does not change in this tranche.

In the stand-in column, "the kit" is `tests/stand_in_kit.py` with `fake_agy.py`, on
`closed_path(...)`. Every test that can start an `agy` TUI sets `HOME` to a scratch directory, so
none reads or writes the owner's store.

| Task | When it can start, and its files | What | Failing test first | Stand-in | Selector | Spec passages it changes |
| --- | --- | --- | --- | --- | --- | --- |
| T5.1 | **Built (f462ac735), on `main`.** New: `tests/fixtures/providers/fake_agy.py`, `tests/test_provider_agy_stand_in.py`. Changed: `tests/test_provider_fork_session.py` (the stand-in's source moves out of it). Not the kit (`tests/stand_in_kit.py`), which T3.1 is changing: T5.5 wires the kit | **The stand-in.** The `agy` stand-in (`AGY_FORK`) becomes the file `fake_agy.py`, with its fork behaviour unchanged; the fork tests install it from there.<br>It gains a TUI mode for `-i <prompt>` without `--conversation`, which follows what L3 recorded (design, *Live*):<br>• Status: with `AGY_CLI_OSC7501=on` in its environment it writes ESC `]7501;` value BEL to its terminal: `state=blocked:kind=auth:app=antigravity:msg=…` for about a second at its start, then `state=idle:app=antigravity`; `state=working:app=antigravity` from the prompt on; `state=done:app=antigravity:msg=…` when nothing is outstanding; `state=idle:app=antigravity` again at the first key typed at its prompt after a done. Without the variable it writes none.<br>• Store: it creates `conversations/<id>.db` in the stand-in's JSON-lines form, opens `presence/<id>.lock` and keeps it open under an exclusive `flock`, and appends the transcript pair under `brain/<id>/.system_generated/logs/` with the design's measured keys (a `USER_INPUT` row's content is `<USER_REQUEST>`, a newline, the prompt and added text).<br>• Index: a real SQLite database in WAL mode, `conversation_summaries.db`, with the measured columns. The stand-in opens and closes it for every write. The row reads `CASCADE_RUN_STATUS_RUNNING` while a turn runs and `CASCADE_RUN_STATUS_IDLE` after it; `last_user_input_step_index` stays -1.<br>• Screens: the prompt as the fork step's ready fixture shows it, the status lines the design quotes (`esc to cancel` while a turn runs; `? for shortcuts` with `1 task(s)` while a task waits), and the trust dialog. No capture of L3 enters the repository: its files hold the owner's account line.<br>• Terminal: a line typed during a turn runs as a turn of its own when the current one ends; `/fork` moves its lock to the new conversation; it stays alive until it is hung up; ended from outside while it asks a question, it appends that call's result row with status `CANCELED`.<br>Modes:<br>• `ok`; `block` (the first turn waits for `Kit.release`)<br>• `trust` (the dialog; no store write); `quote_trust` (its reply prints the dialog's sentence on the pane after the conversation exists); `auth` (the status stays `blocked` with `kind=auth`; no conversation); `exit_unstarted` (exits 1 before any write)<br>• `no_prompt` (creates the conversation and its lock, never stores a user input)<br>• `no_lock` (holds no lock); `child_lock` (it holds none, and a child process it starts holds a new conversation's)<br>• `bg_after_end` (L3's turn: after its reply the status stays working and the row reads idle with `not_fully_idle` 1 for 5 s; then a report row, a turn it starts itself, and done)<br>• `reconciled` (as `bg_after_end`, and during the wait another process rewrites the row to idle and fully idle)<br>• `timer` (as `bg_after_end`, the waiting work being a timer of its own)<br>• `subagent` (a second conversation at depth 1 that names its parent, with a database and no presence file; the parent's status working and its row not fully idle until the report's turn)<br>• `daemon` (it starts a child in a session of its own that outlives it; the status done and the row fully idle while that child runs)<br>• `early_done` (the status reads done after the reply while the row reads `not_fully_idle` 1 and a turn of its own follows)<br>• `written_done` (during a tool step a done sequence is written to the pane's terminal by another process; the status the CLI holds is working)<br>• `no_status` (writes no status); `unknown_state` (a `state` on no list after its reply); `bg_never` (the status stays working)<br>• `question` (its turn ends on a call of the ask tool and the status reads `blocked` with `kind=question`)<br>• `finish` (its turn ends on a `PLANNER_RESPONSE` whose only call is `finish` and that call's `DONE` result row, with the status done)<br>• `no_row` (writes no index row)<br>• `queued` (the status reads done for 1 s between a turn and the queued line's turn)<br>• `index_replaced` (after its reply it replaces the index by a new file whose row reads running, the old file's row staying idle, while the status reads done)<br>• `compacted` (mid-turn it rewrites the transcript shorter, then appends)<br>• `exit_early` (exits 3 mid-turn); `ignore_hup`<br>The modes of its `/exit` screens and exit pair stay the fork tests' own; the interactive turn types nothing and uses none of them | Driven in a real private tmux server by a test, with no orchestrator, each mode shows in the status sequences a `pipe-pane -O` receives, in the index row, in the lock its process holds (read from `/proc/<pid>/fd`, and named for the same pid in `/proc/locks`), in the transcript and on the pane, with the timing stated. Its values, column names and key names equal the design's *Live* and *Measured (store)* shapes. Every fork test passes against the moved file | itself | `tests/test_provider_agy_stand_in.py`, `tests/test_provider_fork_session.py` | None |
| T5.2 | **Built (b89e6ef7f), on `main`.** **After T3.4 is on `main`, in one change with T5.5:** a row whose first word has no reader raises a plain `KeyError` in `task_turn`. Changed: `orchestrator/providers/registry.py`, `orchestrator/workflow/evaluated/interactive_turns.py` (`REASONS`), `orchestrator/workflow/evaluated/providers.py` (`_task_session`), `tests/test_provider_execution.py`, `tests/test_provider_agy.py`, `tests/test_provider_fork_session.py` | **The row and the reasons (AG1, AG10).** `INTERACTIVE_LAUNCH` gains the `agy` row of design AG1, with no `--settings`: T5 is built with the refusal of the trust dialog. T3.2 selects the row by its own keyword (`task_turn=True`) and passes an id only into a row with `${SESSION_ID}`, which this row has not. Beside the row: the two status variables for the TUI's environment, and a constant beside `AGY_FORK_VERIFIED` that names the version L3 checked, 1.5.22. `REASONS` gains `interactive_store_unsupported`, `interactive_fork_session` and `interactive_no_timeout`, and `_task_session` gives a fork call the second | The argv for model `m` and effort `e` equals the row, with the prompt last and no session id. `agy_metered`, `agy_plain` and a template a workflow registers as `agy` get `None`. The invocation's environment holds no name of `AGY_ENV_UNSET`, each of which the parent sets. Template data and the program digest are unchanged. A two-turn `agy` fork under `--chat` prints `headless [interactive_fork_session]` and launches as before | none; the fork stand-in for the fork call | `tests/test_provider_execution.py -k interactive`, `tests/test_provider_agy.py -k env`, `tests/test_provider_fork_session.py -k chat` | Providers: "Which calls", the reasons list, the agy fork's console line. CLI: the reasons |
| T5.3 | **Built (16a2d2add, b75b94e56), on `main`.** New: `orchestrator/providers/native_store_agy.py`, `tests/test_provider_native_store_agy.py`. It imports `read_complete_lines` from `native_store.py` and changes nothing there | **The reads of the client's state (AG2, AG3, AG4, AG9).** Small functions, no rule state:<br>• the home, from the call's `HOME`<br>• the status filter, run as a module by `pipe-pane`: it reads the pane's output from standard input and appends one line to a file for each OSC 7501 sequence, ended by BEL or by ST, with its time and value; a value over 256 bytes is recorded as too long; it writes nothing else<br>• the reader of that file's complete lines: each value's fields (`state`, and `kind` when it has one), the last status, and the last one whose `state` is not `idle`<br>• whether the index exists with the columns the turn reads (`conversation_id`, `status`, `not_fully_idle`, `workspace_uris`)<br>• a reader of one conversation's index row over one `mode=ro` connection. At every read it compares the device and inode of the index's path with the open file's, and opens again on a difference or after an error. It returns the row, or `missing` or `unreadable`, and leaves no transaction open<br>• the one child of a given parent pid, and the `presence` files it holds open (`/proc/<pid>/fd`); nothing is matched by `exe`<br>• the conversations new since a listing whose index row names a directory, compared as decoded real paths, and whose transcript holds a `USER_INPUT` row<br>• the transcript: `transcript.jsonl` as complete lines from a cursor, read again from its start when the file is shorter than the cursor or has another inode; whether it holds a `USER_INPUT` row; whether it ends on a reply (a last `PLANNER_RESPONSE` with status `DONE` and no tool call, or one whose only call is `finish` followed by that call's `DONE` result row); and, for the record, the path of `transcript_full.jsonl` (else `transcript.jsonl`), the typed count and the models | Over synthesized bytes, files and child processes:<br>• the filter writes one line for a sequence ended by BEL and one for a sequence ended by ST, also when a sequence arrives split over two reads; it writes none for other output; a value that is too long is recorded as such<br>• each of the six values L3 recorded gives its `state` and `kind`; the done value with its `msg` reads `done`; a value with no `state` field reads as unknown<br>• over the lines done then idle, the last state that is not `idle` is `done`; over working then idle it is `working`; over idle alone there is none<br>• a row read while another connection holds rows not yet checkpointed returns the newer value (the test fails with `immutable=1`)<br>• after the index is replaced by a new file, the reader returns the new file's row (the test fails without the inode comparison)<br>• a locked index, a missing index, a missing row, a NULL and a missing column read as `unreadable` or `missing`, never as idle<br>• the lock read returns the id held by the child of the given pid, and ignores a lock held by a grandchild, a lock held by a process outside, and a lock file nobody holds; a child whose `exe` link names a deleted file is still found<br>• a home set only in the orchestrator's own environment is not used<br>• a transcript ending on a tool row, a `SYSTEM_MESSAGE`, a `CHECKPOINT`, an error row, a `CANCELED` row, a reply that calls a tool or the input itself does not end on a reply; one ending on a `DONE` reply without a tool call does, and so does one ending on a `finish` call and its `DONE` result; a reply that calls `finish` and another tool does not; a transcript rewritten shorter is read again from its start<br>• a directory given through a symlink, and a URI with an escaped character, compare equal to their real path; a conversation whose transcript begins with a system row is not counted as taken<br>• the typed count leaves out the first input and every row whose `source` is not `USER_EXPLICIT`; the models are those of the `PLANNER_RESPONSE` rows | synthesized fixtures | `tests/test_provider_native_store_agy.py` | None |
| T5.5 | **Built (b89e6ef7f, 9cb9bff5c), on `main`.** **After T3.4 is on `main`** (the same module), in one change with T5.2. Changed: `orchestrator/workflow/evaluated/interactive_turns.py`, `tests/stand_in_kit.py` and `tests/test_stand_in_kit.py` (the kit's `agy` runs `fake_agy.py` by `exec` when its argv has `-i`, so the TUI is the wrapper's one child; with `-p` it keeps its stream behaviour), `tests/test_workflow_evaluated_interactive_turn.py` | **The task turn (AG1 to AG9):** `agy`'s reader in `_READERS` and the four additions to the seam (above). Claude's and Codex's readers answer each addition with nothing. The trust condition (`TRUST`, `_rows`) and `_version` are imported from `agy_fork.py`, which does not change.<br>• Before the reservation: no `:timeout-sec`, headless with `interactive_no_timeout`; the index's shape, else headless with `interactive_store_unsupported`.<br>• Start: list `conversations/`, record `agy --version`, write `interactive.json` with no `session_id`, start the row with the two status variables in the TUI's environment, then pipe the pane into the status filter.<br>• Each poll until a conversation is claimed: the trust dialog's text on the pane gives `interactive_task_not_taken` at once; the claim, by the wrapper's child; the "taken" condition (a `USER_INPUT` row in the transcript) and the 60-second grace. A status still `blocked` with `kind=auth` when the grace ends makes the fallback's line say that a sign-in is needed. After the claim the pane is not searched for the dialog's text.<br>• Each poll after it: the end rule's five conditions, with done read as "the last state that is not `idle` is `done`" and the status unknown when the pane is no longer piped; the notices of design AG3, one line to `activity.txt` and one to the console, once a turn each; a lock on another conversation, with nobody attached to type, gives `interactive_session_switched`.<br>• Not taken: end the client, then the check for a conversation taken in the last moment.<br>• End: `hang_up`, as for Claude; then the record and the copy. The runtime types nothing into the client.<br>`usage.json` is `complete: false` | Through `python -m orchestrator run --chat`, with the kit and one two-turn `agy` call:<br>• the committed value, `prompt.txt` and the program digest equal a run without the flag; one console line with its code<br>• the interactive argv is the row with `T1` last; the pane's `PATH` is the call's; the TUI's environment holds the two status variables, and the contract launches' does not; `interactive.json` has no `session_id`; launches 2 and 3 carry `--conversation C`, `C` being the id whose lock the stand-in held<br>• the status at the start, `blocked` for a second and then `idle`, ends nothing and writes no notice; `auth` is not taken, and its line names the sign-in<br>• `trust` runs headless within seconds, long before the grace, with `interactive_task_not_taken`; the stand-in received no key<br>• `quote_trust` commits: the sentence on the pane after the claim ends nothing<br>• `exit_unstarted`, `no_prompt`, `no_lock` and `child_lock` are not taken<br>• `ok` ends on a done value that carries a `msg`<br>• `bg_after_end`, `timer` and `subagent` wait for the turn the stand-in starts itself; so does `reconciled`, whose row reads idle and fully idle through the wait; so does `early_done`, held by the row; so does `index_replaced`<br>• `daemon` ends after its turn with the stand-in's child still running<br>• `written_done` does not end during the tool step<br>• `queued` waits for the queued line's turn; `compacted` and `finish` end after their turn<br>• a key sent to the prompt after the done, with nothing submitted, does not hold the turn: the status reads `idle`, the turn ends, and the contract follows<br>• a key and then a submitted line after the done do hold it: the status reads `working`, and the contract follows that turn's end<br>• an `idle` with no done before it, as at the start, ends nothing<br>• `bg_never`, `no_status`, `unknown_state`, `question` and `no_row` wait until their timeout; so does a turn whose status filter is killed<br>• `no_status`, a killed filter, `question`, `unknown_state` and `early_done` each write their one line, with the code that names the cause; `question`'s names the kind and `early_done`'s the index<br>• a read-write client holds the turn and a read-only one does not<br>• in every mode the stand-in received no key from the runtime; after `ok` it was ended by the hang-up, and nothing of it is left<br>• a typed `/fork` moves the lock, and the attempt fails `interactive_session_switched` with `C` not resumed; `exit_early` fails `interactive_client_exited`<br>• two items of a map with the same prompt in one directory resume their own conversations; with `:workspace` per item and one `trust` directory, that item runs headless and the other interactive<br>• an index without a column the turn reads gives `interactive_store_unsupported`, and a call with no `:timeout-sec` gives `interactive_no_timeout`, each with nothing started<br>• `--max-cost-usd` gives `interactive_capped_run`; the attempt's usage is incomplete<br>• the module's existing test of a map with an `agy` item changes: that item's line reads `interactive`; every other Claude and Codex test of the module passes unchanged | the kit with `fake_agy.py` | `tests/test_workflow_evaluated_interactive_turn.py -k agy`, then the whole module; `tests/test_stand_in_kit.py` | Providers: "The task turn", "The end rule", "Ending the client", "Failures", "Usage"; the open-input sentence on a two-turn `agy` call; that the `agy` turn is Linux only. State: the attempt files |
| T5.6 | **Built (a8e75e240), on `main`.** **After T5.5.** Tests only: `tests/test_workflow_evaluated_interactive_turn.py`, `tests/test_dashboard_chat_tab.py`, `tests/test_cli_report_command.py`. No production file is expected to change; a defect a test finds is fixed test-first | **Processes, the operator and the record for `agy` (AG9, AG10, AG12).** T1.6 to T1.8's tests, repeated for an `agy` call | • Ctrl-C during the turn exits 130 with one `resume` line and leaves no process with the locator, no status filter and no server<br>• three signals; SIGKILL of the run, then `resume` and `invalidate` refusing with the lines; after the printed `kill-server`, `resume` reruns the call in a new conversation and commits<br>• `daemon`, ended by a timeout: the stand-in's child, in a session of its own, is not ended by the hang-up; `resume` then refuses and names its pid<br>• a line sent with `tmux send-keys` is a further turn the contract waits for; with a read-write client attached, a typed `/fork` fails `interactive_session_switched` only once the terminal detaches<br>• each ending writes its value; `session.jsonl` equals `transcript_full.jsonl`, with mode 0600, and no database is copied; `interactive-status.jsonl` holds the statuses and no other pane output; `models`, `typed`, `status`, `index` and `agy_version` are recorded<br>• the Chat tab's live and ended rows for an `agy` call; the ended row's command is `agy --conversation C`<br>• `report`'s typed count | the kit; `tmux send-keys` from the test | `tests/test_workflow_evaluated_interactive_turn.py -k "agy and (signal or kill or resume or typed or switch or record)"`, `tests/test_dashboard_chat_tab.py -k interactive`, `tests/test_cli_report_command.py -k interactive` | CLI: the failure codes. Security: that the runtime types nothing into the client, the status filter, the look for the trust dialog, the index and process-table reads, a background command outside the client's group, the conversation left in the owner's store |
| T5.7 | **Built (`0b0511c43`, `8d4f86eb9`, `ae7f5a7b4`, `542a20a48` and this plan's status), on `main`.** **Last,** with stage C's result. Documents only (and the turn module's docstring, whose trust sentence predated the review's revision): `specs/providers.md`, `specs/cli.md`, `specs/state.md`, `specs/security.md`, `docs/capability_status_matrix.md`, `docs/lisp_workflow_drafting_guide.md`, `docs/workflow_monitoring.md`, `docs/index.md`, `docs/design/README.md`, the design and this plan | **The documents.** The passages the design lists under "Spec passages T5 changes" that no task above wrote; the capability matrix row (what stage C verified and what only stand-ins cover); the drafting guide (the trust remedy; that an `agy` call needs `:timeout-sec` to run interactive; that a timer the agent sets holds the call, a long one to its timeout; that a daemon is not waited for); the monitoring guide (the notices of a stalled rule; what typing at the prompt after the end does); the design's status, its per-CLI table and its *Live* facts from stage C | The end-to-end check below; `scripts/check_doc_links.py` on each changed file | the kit | none of its own | The rest |
| T5.8 | **Not built: stage C found nothing of the client alive after its end (E22), by the coordinator's ruling.** **Only if stage C calls for it:** it is built when stage C finds a process of the client alive after its end (design E22), as T3.6 is for Codex. Changed then: `orchestrator/workflow/evaluated/interactive_turns.py` and its test module | **Ending the client's leftover processes (AG12).** After the adapter's cleanup has proved the client's group and server gone, the turn ends the processes that still carry the attempt's result locator, found as `resume`'s refusal finds them, waits up to 2 seconds for none to be left, and fails the attempt `interactive_cleanup_incomplete` otherwise, unless another failure is already the attempt's. Whether it runs after every end or only after a normal one is settled with stage C's record | In `daemon`, no process that carries the attempt's locator is left when launch 2 starts, and none after a timeout or a first signal. Claude's and Codex's tests pass unchanged | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "agy and daemon"` | Providers: "Ending the client". Security: what the runtime ends |

**Decisions the tasks take as given.**

- The quiet window, the start grace, the poll, the hang-up grace and the tmux command limit are
  T1's constants. A notice of a stalled rule is written after 30 s. They are module constants; a
  test may pass shorter ones.
- The status says done when the last state that is not `idle` is `done`. If stage C contradicts
  that (design E23), the rule falls back to `done` alone, by a ruling. Stage C did not: the rule
  stands.
- The trust dialog is never answered; since the owner's choice of 2026-12-03 the launch directory
  is trusted for the TUI's session (design, open decision 1, decided (b)), and a dialog shown all
  the same is refused.
- The client is ended by `hang_up` alone, and the runtime types nothing into it.
- The call waits for a timer the agent set and not for a daemon, and no witness is added for
  either.
- The claim is by the lock the wrapper's child holds. There is no claim by directory or text.
- A fact the tasks need that L3 did not settle returns to design. No task guesses it.

**Trust before a run, for the `agy` calls** (read on this machine as booleans; the design's
*Measured (store)* and *Live*):

| Directory | In the owner's `trustedWorkspaces` | What to expect |
| --- | --- | --- |
| `/home/ollie/Documents/PtychoPINN` | Yes | No dialog |
| `/home/ollie/Documents/ptycho-2026` | Yes | No dialog |
| A new directory under `/home/ollie/Documents/ptycho-referee` | No; a parent of it is listed | Trust is not inherited (L3, E11), but the turn passes the session-only trust for it (design, open decision 1, decided (b)): no dialog expected; covered by stand-ins until a live call |

**What T5 makes harder.**

- The `agy` turn rests on the status the CLI writes to its terminal, whose form the vendor has
  not documented, on the conversation index's column names, on the `presence` lock files and on
  `/proc`. A release that changes the status holds every `agy` call under `--chat` to its timeout
  until the hand steps are run again; one that changes the columns turns those calls headless,
  with a reason, until the reader follows.
- The turn imports the fork step's trust condition. A change to it for the fork must be run
  against the turn's tests.
- The seam gains five additions that only `agy` uses. Every reader has to answer them, and any
  change to them must leave Claude's and Codex's tests unchanged.
- A run with an interactive `agy` attempt cannot be resumed under a cap, and no later answer of L2
  changes that for `agy`.
- Each interactive `agy` attempt leaves a conversation in the owner's store, as each headless one
  does; after a SIGKILL of the run no record names it.
- L3's hand steps have to be run again when someone wants to know that a new release still
  tells the truth in the status it writes to its terminal. Nothing in the suite can show it.

**Closes.** AG1 to AG12.

**End-to-end check.** T1's, with a two-turn `agy` call and `fake_agy.py`: `run --chat`; read the
console line and the attach line; attach read-only; attach read-write, type a line and detach;
read the committed value, `session.jsonl` and `interactive-turn.json`. Then the same without
`--chat`, and the comparison of the attempt directories. Then `kill -9` of the run mid-turn,
`resume` refusing, the server stopped, `resume` committing. Then once more in a directory whose
stand-in shows the trust dialog.

**Gate.** The selectors, the sampled suite, the end-to-end check, L3 stage C's result in the
ledger, a review against AG1 to AG12 and N1 to N12, and the whole suite as the repository's rule
for a finished line of work requires.

### T6: The migration of the three workflows (no code in this repository)

**Prerequisites.** T1 merged and L1-Claude passed. The Codex calls also need T3 and L1-Codex;
without them they run headless under `--chat` with a reason, which is safe too. The changes belong
to the owner's repository (`/home/ollie/Documents/ptycho-2026`) and are made by the owner or with
their word. This plan makes none.

| File | Change |
| --- | --- |
| `discuss/main.orc` | None: every call already has `:delivery :two-turn` and `:timeout-sec 2400`. The two `gemini-4-carbon` calls (draft and revise) run interactive with T5 in their launch directory, which the turn trusts for the session (the trust table under T5). The one-item maps that give the reviewers their working directory stay; each item gets its own terminal |
| `discuss/run.sh` | `run` gains `--chat`: `… python -B -m orchestrator run --chat "$kit/main.orc" --input "out=$out"` |
| `referee/panel.orc` | Its four `provider-result` calls in source (three referee branches and the synthesis; five calls at run time) gain `:delivery :two-turn` and a `:timeout-sec`, for example 2400 as in `discuss` (recommended, design N5). The prompts already say what the result means ("your result is the path …"), which two-turn's task turn needs. In the parallel map each referee gets its own terminal, the two `agy` referees included: each works in a directory made for the run, which the turn trusts for its session (design, `agy` open decision 1, decided (b)) |
| `referee/run.sh` | `run` gains `--chat`. The script runs `main.orc` by default; `ORC=panel.orc` selects this file |
| `converge/main.orc` | The three calls (`fable`, `carbon`, `mediator`) gain `:delivery :two-turn`; they already have `:timeout-sec 2400`. Two-turn admits the prompt externs with `:inputs` and `:returns`. `carbon` (`agy`) runs interactive with T5, in `/home/ollie/Documents/PtychoPINN` (trusted by the owner, and for the session) |
| `converge/run.sh` | `run` gains `--chat` |

**Trust before a run**, read on this machine as booleans (design *Store*) and observed by L0
(design *Live*):

| Workflow | Where the Claude and Codex calls run | Trusted today | What to do |
| --- | --- | --- | --- |
| `discuss` | The reviewers in `/home/ollie/Documents/PtychoPINN` (`:workspace`) | Yes, by both CLIs | Nothing |
| `converge` | `/home/ollie/Documents/PtychoPINN` (`run.sh` changes into it) | Yes, by both CLIs | Nothing |
| `referee` | A new directory per run, `~/Documents/ptycho-referee/<time>/reviews/r<n>`, outside git | No, and none needed | Nothing: L0 saw no dialog in a new directory of that shape outside git |

Claude's bypass-permissions warning does not appear: the owner's settings set
`skipDangerousModePermissionPrompt`.

- **Identity.** Adding `:delivery :two-turn` changes those calls' identities. A run in progress
  that is resumed after the edit gets a plan and the command that accepts it (edited-program
  resume), so the edits are best made between runs. `--chat` changes no identity, and a run in
  progress can be resumed with it.
- **Spend cap.** These workflows are launched without `--max-cost-usd`, so N12's cap rule does not
  affect them, though a later capped resume of their runs is refused.

## Order And Dependencies

```text
L0 and the registry probe: run (ledger)
T1: T1.1 | T1.2 | T1.3 | T1.4 in parallel, now → T1.5
    → L1-Claude (+ L2) on that commit → T1.6, T1.7, T1.8 → T1.9; merge after the whole suite
T2: after T1, L1-Claude and the owner's decision (all met on 2026-12-02); T2.1 → T2.2 → T2.3
T3: after T1 and T2: T3.0 (+ the re-check of Claude's path); L1-Codex stage 1 has run
    → T3.1 | T3.2 | T3.3 in parallel → T3.4 → T3.5
    → L1-Codex stage 2 on that commit → T3.6 only if L1-Codex calls for it → T3.7
T4: after T1 (Claude half) and T3 (Codex half); T4.2 after L2
T5: L3 stages A and B: run (ledger). Now, beside T3: T5.1 | T5.3
    after T3.4 is on main: T5.2 + T5.5 in one change → T5.6
    → L3 stage C on that commit → T5.8 only if stage C calls for it → T5.7
T6: after T1 and L1-Claude (and T3 and L1-Codex for the Codex calls); the owner's repository
```

Shared files:

- T1.2 edits the adapter, which phased delivery shares. Its gate includes the phased adapter,
  recovery and evaluated phased suites, unchanged.
- T1.3 edits `registry.py` and `executor.py`, which other lines also edit, in other functions.
- T1.7 and T2 edit `commands.py` and `run_page.py`, which Chat T4 also edits.

In each case, whichever lands second rebases.

## Verification

- **Per task:** its failing test, then its selector, then the sampled suite.
- **Per tranche:** the end-to-end check through `python -m orchestrator` on a closed `PATH`,
  because every tranche changes the runtime or a reader.
- **Before a merge to `main`:** the narrow modules and a sampled run; the whole suite, in tmux,
  once the plan's line of work is finished (AGENTS.md, owner, 2026-12-01).
- **Reports and review:** an implementer's report quotes the command output. A reviewer who did not
  write the task reads the diff against the contract ids the task closes.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task: Opus 5.5
high, by an agent that did not write it. A task that turns out to need a new architectural
decision returns to design. The coordinator inspects each diff and its verification output before
merging. It runs no live check without a ledger row that approves the check and names the
commit it runs on.

## Gated Live Checks

L0, the registry probe, L1-Claude, the re-check of Claude's path after T3.0 and both stages of L1-Codex have run. A further L1-Codex call for its items 4, 5 and 10 is not approved; it needs the owner to sign in to Codex again and a ledger row of its own. L3's three stages have run.
Each check needs a ledger row with the commit it runs on before its first call. The rules that apply to all of them:

- Each reports measure-free figures only.
- A call the vendor refuses for a usage limit is not counted and ends the check unanswered. An
  attempt cut off mid-call counts.
- Each runs in a scratch workspace through the subscription logins: Claude through the Claude
  subscription, Codex with `codex login status` reporting a ChatGPT login. Never an API key.
- Evidence that holds the owner's hook output or tool lists is kept untracked, as for Chat G1a.

**L0 and the registry probe** ran on 2026-11-30 under the terms in the [ledger](#ledger).

**L1-Claude (and L2).** It runs on the T1 commit that completes T1.4 and T1.5.

- *Establishes,* through `orchestrator run --chat` of a one-call two-turn workflow on
  `claude_unrestricted_workspace`, the cases the probe did not show. In every case the check reads
  the registry file twice a second and records the gap between `idle` and any later status, for
  the quiet window.
  - Call 1, unattended. The task starts a background agent, not a shell, and ends its turn before
    the agent reports: the registry stays off `idle` until the report has been handled, and the
    rule waits. The client hangs up, and the headless `--resume` keeps the context: the contract
    turn names a fact only the task turn was given. The call commits.
  - Call 2, with a person attached read-write. A message the person queues mid-turn is followed by
    a silent tool call of 5 s or more, and the rule does not end before both. An Esc interrupt is
    followed by typing, and the rule waits for the typed turn. Detaching releases the hold. Then a
    typed `/compact`, if the cap leaves room, shows the registry during a compaction.
  - During the contract launches: whether the headless `claude -p` process registers as a peer (a
    registry file for its pid under `sessions/`).
  - At each hang-up: whether the real client exits on SIGHUP or on losing its terminal (how long
    it takes within the 5 s grace), and that the cleanup leaves no process of the client's group
    and no tmux server.
  - L2: both calls compare the contract launches' reported usage with the task turn's figures in
    `session.jsonl`.
- *Cap:* 3 `claude-haiku-5-5` calls at effort `low` (2, plus 1 on an infrastructure failure), USD
  0.50 priced. The registry probe drew 2 task turns and USD 0.012 from this approval; the ledger
  row before the first call states what remains. Claude's `--max-budget-usd` works only with
  `--print` (*Help*), so the tasks are kept short.

**The re-check of Claude's path after T3.0.** Approved at the cap below in the ledger's row of
2026-12-02; not run. It runs on the commit of T3.0, whose refactor
moves the reads that L1-Claude verified in their old place. It is also the first live call on
Claude Code 2.1.334 (L1-Claude ran on 2.1.333), and the first of the end path as it stands
since `ea8b87226`: the live-call registration, the turn's records and the reservation's removal.

- *The call.* One `orchestrator run --chat` of a one-call two-turn workflow on
  `claude_unrestricted_workspace` with `claude-haiku-5-5` at effort `low` and
  `:timeout-sec 600`, unattended, in a new scratch directory outside git, in a clean
  environment with `PYTHONPATH` set to the worktree of T3.0's commit, as for L1-Codex below.
  The task gives a word to remember, has the agent start `sleep 15` in the background, and has
  it end its turn without waiting.
- *It passes when* all of these hold: the console prints the interactive line; the registry
  reads `shell` after the turn's end marker while the command runs, and the client is hung up
  only after the registry has read `idle` for 3 seconds following the report's turn; the
  hang-up leaves no process, socket or registry file, and the reservation's directory is gone;
  the contract launch resumes the pinned session and commits the word; `session.jsonl` equals
  the transcript, and `interactive-turn.json` reads `ended` `idle` with the registry's last
  values; `usage.json` is `complete: false`.
- *If it fails,* T3.0 does not merge, and the difference from L1-Claude's record is found
  before anything is built on the seam.
- *Proposed cap:* 1 call, plus 1 on an infrastructure failure, of `claude-haiku-5-5` at effort
  `low` through the Claude subscription; at most 3 provider launches in a call, 6 in all; USD
  0.25 priced. L1-Claude's two calls were priced at USD 0.025.
- *Recorded,* untracked, under `.tmp/interactive-recheck-claude-<date>/` of the main checkout:
  the console lines, the registry's statuses with their times, the attempt's three files and
  the versions. The call leaves one transcript in the owner's `~/.claude`, and its scratch
  directory is removed.

**L1-Codex.** It has two stages, because everything in the Codex design rests on its first item,
which process holds the rollout under `--no-daemon`, and that could be answered before any Codex
code was written.

*Stage 1 has run* (2026-12-02, one TUI turn by hand as L0 was run; [ledger](#ledger)). It
answered the design's items 1 to 3 and 12 with no terminal answer, and found that Codex runs the
agent's shell commands outside the client's session (design N7). Its record is
`.tmp/codex-interactive-l1-2026-12-02/` of the main checkout.

*Stage 2: three calls through the orchestrator, on the T3 commit that completes T3.5.* Not
approved; the coordinator approves it in the ledger, with that commit, before its first call.

- *Before the first call,* with no spend:
  - `codex --version` is recorded. Stage 1 ran on 0.172.0; on another version the check goes on
    and is that version's check, items 1 to 3 included.
  - `codex login status` reports a ChatGPT login.
  - `~/.codex/config.toml` is copied aside and compared afterwards, as in L0 and stage 1.
  - Each call gets a new scratch directory outside git, where L0 and stage 1 saw no dialog.
- *The command,* from the call's scratch directory, which holds a one-call two-turn workflow
  `main.orc` on `codex_unrestricted_workspace` with `:model "gpt-6-luna" :effort "low"
  :timeout-sec 600` and its `providers.json`:

  ```text
  env -i HOME="$HOME" USER="$USER" LANG=C.UTF-8 TERM=xterm-256color \
    PATH="<the directories of codex, node and tmux>:/usr/bin:/bin" \
    PYTHONPATH=<the worktree of the commit under test> PYTHONDONTWRITEBYTECODE=1 \
    /home/ollie/miniconda3/bin/python -B -m orchestrator run main.orc --chat
  ```

  `env -i` drops `PYTHONPATH`, and this repository's editable install points at another
  worktree, so the line sets it. Before the first call the same environment runs
  `python -c "import orchestrator; print(orchestrator.__file__)"`, and the path must lie in the
  worktree under test.
- *The watcher,* a script of the check and not of the product, samples five times a second and
  writes kinds, key names, ids of its own sessions, pids and times, never content:
  - the client's session id, which is the `pgid` of `client.json` in the reservation directory
    (`/tmp/orc-peer-<token>/`, named in the console's interactive line), read as soon as it
    exists, because the cleanup removes the directory;
  - every process of that session, with its parent, process group, session and command name.
    Processes are told apart by pid and parent, not by name. In stage 1, started by hand, tmux
    ran the pane's command through the login shell of the password file, `bash`, because
    `env -i` leaves no `SHELL`; in the product the pane's leader is the adapter's helper and
    its `sh -c` wrapper, whose pid `client.json` records;
  - every process whose parent chain leads into that session, wherever it is. The agent's
    commands are found this way and not by session, since Codex runs them in sessions of their
    own (stage 1). For each: its parent, process group, session, whether it has a terminal,
    and whether its environment holds the result locator;
  - over every process of the user: which hold the new rollout open, and which hold
    `thread-writer-locks/<id>.lock`;
  - each line added to the rollout: its kind, its `turn_id`, and the time it is first seen
    less its `timestamp`;
  - after the hang-up, for two minutes: the processes found above that are still alive.
- *Typing and holding* is done by the person running the check through tmux, never by the
  product:
  - a hold exists only while a read-write client is attached, so the check attaches one
    through a pty (`script -qc "tmux -S <socket> attach -t <session>:provider-interactive"
    /dev/null`, or a pty opened by its script) and ends it to release the hold;
  - a line is sent with `tmux -S <socket> send-keys -t <target> -l "<text>"` and then
    `send-keys Enter`, and Esc with `send-keys Escape`;
  - a submission counts only once a new `UserMessage` item is in the rollout; a line the
    client took as something else is noted and sent again.
- *A usage limit* is recognised by any of these: a turn that ends with no `AgentMessage` item
  while the pane, which the person watches through a read-only client, shows the CLI's limit
  message; a `rate_limit_reached_type` or `spend_control_reached` that is not null in the
  turn's `token_count`; or a client that exits before any `task_started`. No local rollout
  records one (design, *Store*), so the pane decides. Such a call is not counted and ends the
  stage unanswered; a call cut off mid-turn counts. The ChatGPT login's limits are shared with
  the owner's own Codex sessions.
- *Call 1, unattended.* The task gives a word to remember, has the agent start
  `sleep 120; touch B` in the background, and has it end its turn without waiting. Nobody
  attaches, so the client is hung up about 3.5 seconds after the turn's end, with the command
  still running. It answers items 1 to 3 again through the product, and items 6, 7, 8, 10 and
  11:
  - the client's exit within the 5-second grace, and that it writes nothing as it exits;
  - which processes of the client's session are alive after the cleanup, which stage 1 saw to
    be none;
  - where the command sits from the turn's end to the hang-up, whether it is alive after the
    cleanup, and whether `B` appears two minutes later;
  - whether the command's environment holds the locator;
  - the contract launch naming the claimed id, appending to the same rollout and committing
    the word, from the store as the hang-up left it;
  - its reported usage beside the rollout's last `thread_token_usage` before it;
  - any rollout the pinned processes hold that is not the session's.
- *Call 2, held from the start by a read-write client.* The task has the agent start
  `sleep 20; touch A` in the background, run a foreground command for 8 seconds, and end its
  turn. The person submits a line while the foreground command runs; then waits, the call
  held, until 10 seconds after `A` has appeared, watching the rollout for any line or turn;
  then submits a line that starts a further turn, presses Esc in it and submits another line;
  then ends the client that holds the call. It answers item 4, which an unattended call cannot
  show, and item 5, and shows the contract launch after a held and typed turn.
- *Call 3, held by a read-write client.* After the task turn's end the person types `/new` and
  a one-line prompt, then ends the holding client. It answers item 9: what the pinned
  processes hold, and that the attempt fails `interactive_session_switched` with no contract
  launch.
- One more call only to repeat a call that an infrastructure failure cut short.
- *Proposed cap for stage 2,* for the ledger row: 3 calls, plus 1 on an infrastructure failure,
  of `gpt-6-luna` at effort `low` through the Codex CLI's ChatGPT login, and no other model: at
  most 4 calls of at most 3 provider launches each (the TUI's turn, the contract, one
  correction), 12 launches; USD 0.50 priced. Stage 1 used 1 call and 1 launch of its cap of 2
  and 2, priced at USD 0.0010; its second call, kept for an infrastructure failure, was not
  needed.
- *Why this model.* It is the cheapest Codex model in the price table (USD 0.10 a million
  input tokens, 0.50 output), and the catalog the CLI cached for this login lists it (design,
  *Measured*). It is also the repository's third experiment tier.
- *How the ceiling is kept.* A TUI turn takes no budget flag, and under `--max-cost-usd` the
  call would run headless. So the tasks are short, each call has its timeout, and after each
  call its priced usage is read: the larger of the contract launch's reported totals and the
  rollout's last `thread_token_usage`. The stage stops before a call when its sum has reached
  USD 0.30. Stage 1's turn, one command and a one-word reply, used 36,537 input tokens, 29,440
  of them cached, and 59 output.
- *What the check leaves behind,* as stage 1 showed for one call. In the owner's `~/.codex`:
  one rollout under `sessions/` for each call and one more for call 3's new thread; a lock
  file for each thread in `thread-writer-locks/`, with no holder; their entries in the thread
  history; a few more lines in `history.jsonl` and `session_index.jsonl`; `-shm` and `-wal`
  files beside the CLI's databases, which a client ended by a hang-up does not fold back; and
  lines in `codex resume`'s list for the scratch directories. They are not removed, since the
  store is the owner's and `codex delete` is theirs to run. The scratch directories and their
  run directories are removed once the evidence is copied, and a command that call 1 left
  running is ended by the check once it has been watched. A `config.toml` that differs from
  its copy is recorded and not restored.
- *Recorded,* untracked, under `.tmp/codex-interactive-l1-<date>/` of the main checkout, the
  name stage 1 used: the watcher's samples, the console lines, each attempt's
  `interactive.json` and `interactive-turn.json`, the line kinds of each rollout in order, the
  usage figures and the versions. The ledger row gives the answer to each item, the calls made
  and the priced spend.
- *What each answer leads to* is in the design's
  [Not Established](../design/provider_interactive_calls.md#not-established) and in the
  [terminal blockers](#terminal-blocker-conditions).

**L3-`agy`.** It establishes the facts of the design's
[tables](../design/provider_interactive_calls.md#what-l3-has-established-and-what-is-left), in
three stages. Stages A and B were run by hand before any T5 code was written; stage C ran the
built turn.

- *Where it stands.* Stages A and B ran on 2026-12-02, on three ledger rows of the coordinator:
  stage A (four launches, no model turn); step B1 with its two side starts, which stopped the
  stage on E15, the index row rewritten by another `agy` start; and, after the design's end rule
  was revised to the CLI's terminal status, the steps R1 to R7. No terminal answer is left. Their
  answers are in the design, marked *Live*, and in the [ledger](#ledger); their own write-ups are
  untracked under `.tmp/agy-interactive-l3-2026-12-02/` of the main checkout. One step was not
  run: R6c, a headless launch on a conversation with a timer pending, because with the timer
  pending the status read working and the rule would not have fired. Stage C then ran on its own
  ledger row, on the commit that completes T5.6 with the review's revision, through the built
  turn: both runs committed, with no terminal answer, and T5.8 is not built ([ledger](#ledger);
  its write-up under `stage-c/`).
- *What the stages spent.*

  | | `agy` launches | Model turns | Tokens |
  | --- | --- | --- | --- |
  | Stage A (cap 6, 0, 0) | 4 | 0 | 0 |
  | Stage B, step B1 and its two side starts (cap 11, 13, 500,000) | 3 | 2 | 37,959 |
  | Stage B, steps R1 to R7 (cap 10, 15, 400,000) | 8, and two starts of `agy conversations clean` | 13 | 301,408 |
  | Stage C, runs C1 and C2 (cap 9, 16, 400,000; C3 not needed) | 4 | 11 | 206,239 |

  The frozen price table has no Gemini row, so the caps are in launches, model turns and tokens,
  and no dollar figure is stated.
- *Stage C: the built turn.* On the commit that completes T5.6, through
  `python -m orchestrator run --chat` of a one-call two-turn workflow bound to `agy`, with
  `:timeout-sec`, in `T`. A run whose result does not validate is interrupted when its
  correction launch starts, and the check stops there.

  | # | Run | Establishes | Model turns |
  | --- | --- | --- | --- |
  | C1 | Unattended. The task gives a code word, starts a background subagent and a daemon task (a command that never ends), and ends its turn before the subagent reports | The built rule waits for the subagent and fires after the report's turn with the daemon running (E18, E21). The hang-up with a daemon running, and what carries the attempt's result locator after it, at once and 30 s later (E22). The contract turn commits the code word (E10). The record | up to 5 |
  | C2 | A read-write client attached. A line typed while the first turn runs a tool. After that turn the run holds; a line typed then starts a further turn; Esc during it, then another line. After that turn's end: a key typed at the prompt and deleted, a wait of 30 s, then the detach | E7: the gap before the queued line's turn. E13: the status and the row after the Esc. E23: the status after the key and through the wait, and that the built rule then ends the turn 3 s after the detach. The hold and its release; the typed count; that the attached terminal receives no status sequence | up to 6 |
  | C3 | Only after an infrastructure failure of C1 or C2: that run once more | The same | up to 5 |

  The proposal is 9 launches (each run is the TUI, the contract launch and at most one correction
  launch cut off), 16 model turns and 400,000 tokens, at the 23,000 tokens a turn that R1 to R7
  measured. R4's subagent took two turns of its own, which is why C1 allows five. Dropping the
  typed exit removes no launch and no model turn, so the proposal is unchanged by it.
- *Places.*
  - `T` is `/tmp/claude-1000/af/A`. It exists and is in the owner's `trustedWorkspaces`. The
    check works in a directory it makes there, `T/l3`, and removes it afterwards; it never
    removes `T`.
  - `R` is a new scratch root, `/tmp/claude-1000/ai-l3`, mode 0700, for the evidence until it is
    moved, untracked, under `.tmp/` of the main checkout.
  - `G` is `~/.gemini/antigravity-cli`.
- *The watch.* One script runs beside each run, twice a second, and writes to `R` with the time
  of each record:
  - the lines of the attempt's `interactive-status.jsonl`;
  - the index rows of each conversation that is new since the stage began, and of every row that
    names one of them as its parent: `status`, `not_fully_idle`, `killed`, `step_count`,
    `nesting_depth` and `parent_conversation_id`. It reads the index as the design's reader does:
    one `mode=ro` connection, with the file's inode compared at each read;
  - for the pane's wrapper, its child the CLI and each further descendant, the `presence` files
    it holds open (`/proc/<pid>/fd`), and the lines of `/proc/locks` on a `presence` file;
  - for each new conversation's transcript pair: the number of rows, the last row's `type`,
    `status`, `created_at` and whether it calls a tool;
  - the process tree below the pane, and every process whose environment carries the attempt's
    result locator: pid, parent, process group, session and command name.

  It never opens a conversation's own database, and it records no screen: a capture of the pane
  holds the TUI's start screen, which names the owner's account. The rule of AG3 is replayed
  over each run's trace afterwards.
- *Around the stage,* before its first run and after its last, these are recorded, and nothing
  among them is removed or restored:
  - the number of `database is locked` lines in `G/log/cli-*.log`, counted without printing any
    line. A command that prints lines of the owner's logs is not run;
  - the digests of `G/settings.json` and of the names under `~/.gemini/config`;
  - the number of lines in `G/history.jsonl`, the target of the `G/cli.log` link, the names under
    `G/log/` and under `G/crashes/`. Every start of the CLI may rotate its logs and may update
    the CLI; both are expected and recorded.
- *Limits.*
  - Model `gemini-4-hydrogen` at effort `low`. The TUI has no budget flag, so the tasks are kept
    short.
  - The owner's Google subscription login, never an API key.
  - Scratch only: never an owner's conversation, and no directory but those above.
  - The check types nothing into a pane but C2's lines and its one key, and those only on a
    screen it has just captured and matched as the prompt. The trust question anywhere on the screen means nothing
    is typed and the run is ended.
  - Processes are found by pid, by parent and by their environment, never with `pgrep -f` or
    `pkill -f`.
  - A call the vendor refuses for a usage limit is not counted and ends the check unanswered;
    going on needs the coordinator's word. A turn cut off mid-call counts. The login is shared
    with the owner's own `agy` sessions.
  - Tokens are input plus cache read plus output, every field: from the stream for a headless
    turn, from the transcript's rows for a TUI turn. They are added up after every run. A run
    does not start when fewer than 120,000 tokens of the cap are left.
- *Afterwards.*
  - The stage's conversations are those its runs' records and the watch named, with their
    subagents.
  - `agy conversations clean` is never run without ids: given none, it matches every
    conversation. The command is built from a list that is checked to be non-empty and to hold
    canonical UUIDs only.
  - Once no process of the check is left: `agy conversations clean --dry-run <ids>`. Its list
    must hold those conversations and their subagents and nothing else. Only then
    `agy conversations clean --yes <ids>`, which skips a conversation that is still open. Each
    start of `clean` counts as a start of the CLI in the ledger.
  - The removal is checked by file name (`G/conversations/<id>.db*`). `clean` leaves
    `G/brain/<id>/`; what is left there and of `G/presence/<id>.lock` is recorded, not removed by
    hand.
  - `T/l3` is removed. `R` is removed once its evidence has been moved. `T` stays.
  - The ledger row records: the runtime commit; `agy --version` before and after; the launches,
    model turns and tokens spent; the answer to each of E7, E13, E22 and E23, and what the runs
    confirmed; the counts taken around the stage; and what the check left in the owner's store.

## User-Input Conditions

- **The owner's decisions.** The
  [design's owner decisions](../design/provider_interactive_calls.md#owner-decisions) 1 to 7, each
  with its recommendation, which the review agreed with. This plan assumes the recommendations:
  - the contract runs headless, and the flag is `--chat`;
  - `agy` stays headless until T5 is built;
  - both attach lines are shown;
  - no `orchestrator message` for these calls;
  - T2 comes after T1 and L1;
  - interactive mode is off under a cap until L2.

  Another answer to 1 or 2 returns the design to review before T1.5. Another answer to 3 opens T5.
  Decision 6 was decided on 2026-12-02: yes ([ledger](#ledger)). Decision 3 was decided that day
  too: T5 is built, the hand stages of L3 having given no terminal answer ([ledger](#ledger)).
- **Claude's end rule** (design N5): ruled by the coordinator on 2026-11-30 after the registry
  probe ([ledger](#ledger)).
- **The live checks.** L0, the probe, L1-Claude, the re-check of Claude's path after T3.0 and
  both stages of L1-Codex have run. A further L1-Codex call for items 4, 5 and 10 needs the
  owner to sign in to Codex again and a ledger row of its own. L3's three stages
  have run on the coordinator's ledger rows, with no terminal answer.
- **The migration** (T6) is a change in the owner's repository, made by the owner or with their
  word.

## Terminal Blocker Conditions

- **L1-Claude:** the registry reads `idle` while the session still has work (a background agent,
  a queued message, a compaction). N5 returns to design, and the call stays headless.
- **L1:** the end rule does not fire on a live turn, or fires during one. Interactive mode is
  switched off for that CLI in the table, and N5 returns to design.
- **L1:** a headless resume does not continue a TUI session's context. Owner decision 1 is
  reopened with option (b), which needs its own design pass and checks.
- **The re-check of Claude's path after T3.0:** a condition of its check does not hold. T3.0
  does not merge, and nothing is built on the seam until the difference is found.
- **L1-Codex, stage 2:** after the hang-up and its cleanup, a process of the CLI itself that
  carries the attempt's result locator is alive outside the client's session, such as a shared
  server started in spite of `--no-daemon`. T3 does not merge, and N3 returns to design. A
  survivor inside the client's session is not a blocker: T3.6 ends it. A command of the
  agent's is not one either: Codex runs it in a session of its own, and what the runtime does
  about one that survives is the coordinator's decision after stage 2 (design N7).
- **L1-Codex, stage 2:** a turn starts by itself more than the quiet window after an end with
  nobody typing, for example when a background command finishes. T3 does not merge, and N5
  returns to design.
- **L1-Codex, stage 2:** lines reach the file more than 10 seconds after their `timestamp`.
  N5 returns to design. A smaller delay above 1 second lengthens the Codex reader's quiet
  window and is not a blocker (design, Not Established, item 12). Stage 1 saw a quarter of a
  second at most.
- **L1-Codex, stage 2:** on the version it runs on, the answers of stage 1 do not hold: the
  rollout is not held by a process of the client's session, a screen stands before the prompt,
  or the lines are not those the design's rule reads. T3 does not merge, and N3, N5 or N6
  returns to design.
- **L3, stage C:** the built `agy` turn ends before a turn's last step, or its contract turn
  does not know a word given only in the task turn. T5 does not merge, and the design's AG3 or
  AG7 returns to design. A process left after the client's end is not a blocker: T5.8 ends it.
  Nor is a status after a typed key that contradicts E23: the rule then falls back to `done`
  alone.
- **L2:** neither the resumed launch nor the store gives the task turn's usage. Interactive calls
  stay off under a cap, and the owner is told the figure is incomplete.
- **Any tranche:** a named invariant cannot be kept. The tranche stops and returns to design, and
  no test is disabled to pass. The invariants:
  - the program digest and a step's input digest are unchanged by `--chat`;
  - the memo gains no field;
  - a run without `--chat` is byte-identical in its records and in `report`;
  - phased delivery's suites are unchanged;
  - no tmux server of an attempt outlives it, except after a SIGKILL of the run.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Owner, about the Chat tab: "could we have a 'chat' tab where if the provider / agent is active we drop into chat/tui and are able to message the agent?". The Chat design recorded that no live call has a TUI. It left a terminal-backed launch mode as option (c) ([design](../design/dashboard_chat.md#not-chosen)). |
| 2026-11-30 | Owner: "what happened to using interactive mode+two turns(one just for output) with these workflows?", then "build the prerequisites for migrating these workflows to using interactive mode". The workflows are `/home/ollie/Documents/ptycho-2026/discuss/main.orc`, `referee/panel.orc` and `converge/main.orc`. |
| 2026-11-30 | Coordinator's reading, given to the design agent to test: "interactive mode" is the provider's own interactive client in tmux for the life of the call. A person can attach to it and type into it, the typed result is kept, and the contract is typed as a second turn into the same client. |
| 2026-11-30 | **What happened, as the design agent found it.** "Interactive mode plus two turns" was designed once, as phased delivery (`:delivery :phased`): one interactive client, the task as the first turn, the contract as the second. It is built but cannot serve these workflows:<br>• only the built-in `codex` template declares its client, and the three templates the owner binds do not;<br>• it queues the contract turn the moment the client starts, and a Claude message written during a running turn joins that turn (Chat G1a, G1b), so the contract would reach the model mid-task;<br>• it has no end-of-turn signal of its own, writes no usage and no readable stream, refuses parallel workers, and has never run against a real CLI at 2.39 or later.<br>When the owner asked on 2026-11-29 for the contract turn on the three templates, two-turn delivery was built without a client: every turn is a headless launch that resumes the session. Its design rejected interactive transports for Claude and `agy`, since nothing in that request needed a live client. |
| 2026-11-30 | **Design and plan written** by the design agent (documents only: no code, no provider CLI beyond `--help` and `--version`, no spend). The reading holds, with one correction: the client lives for the task turn, and the contract is two-turn's headless resume of the same session (owner decision 1). Evidence read without spend: the installed CLIs' help; key names and counts of the owner's local session files of the same CLI versions; the removed web UI proxy at `8a940a1d~1`; tmux 3.4 measured. Found while reading and carried as tasks: `prepare_interactive_invocation` does not apply a template's `env_unset` (T1.3); the agent-session reader reads most interactive transcripts as an open turn (T1.4). No spend approved. |
| 2026-11-30 | **Independent review** (Opus 5.5 high): ready after changes, with one critical finding. The Claude end rule could end an unfinished turn: in the reviewer's count over 38 interactive transcripts of 2.1.332, assistant rows followed a `turn_duration` with no non-meta user row between them 1,297 times (turns started by an `isMeta` row, beside `queue-operation` or `scheduled_task_fire` rows, as a message queued during a turn does). **Coordinator's rulings, applied to the design and this plan:**<br>• **C1:** invert the Claude rule, with an explicit allowlist and unknown kinds keeping the turn open; add a zero-spend replay (T1.0) requiring zero false ends; add a stand-in turn started by an `isMeta` row with 5 s or more of silence; scrutinize the Codex rule too.<br>• **I1:** a read-write client attached to the pane holds the turn; a read-only one does not; the timeout still bounds it.<br>• **I2:** at hang-up, copy the session file into the attempt (`session.jsonl`) and write `interactive-turn.json` (typed lines, models) in T1; state `/model` and `/clear` (a switched session fails the attempt); fold the old T3's record into T1 and delete its live tail.<br>• **I3:** the wait loop polls `cancellation_requested`, and the third signal also kills the tmux server.<br>• **I4:** an interactive attempt is `complete: false`, so a later `resume --max-cost-usd` is refused `spend_cap_unmetered`; asserted in T1.5.<br>• **I5:** Codex's rollouts are called legacy and a thread-history database exists; L1-Codex records which the TUI writes.<br>• **I6:** a client that exits with no store file is not taken (headless); L0 covers a new subdirectory of a trusted parent; T6 states trust per workflow.<br>• **I7:** the store home comes from the client's environment; L0 observes that no store file appears before the prompt is processed.<br>• **Minor:** the `sh -c` wrapper and SIGHUP to its child; the trust dialog skipped in `-p` mode and without a terminal; the environment claim measured; only `SESSION_UNSET`'s exact names stripped; sidechain and compact-summary rows excluded from the typed count; the panel has four calls in source and five at run time; the history moved here from the design.<br>• **Deletions and order:** N4's argument file deleted (a task over tmux's limit runs headless; the three workflows' tasks measured); one console line per call under `--chat`; order L0 → T1 with L1-Claude mid-tranche → browser link → Codex → the rest; L1-Claude gains a queued message followed by a 5 s tool call and an Esc interrupt followed by typing; the reviewer agreed with recommendations 1 to 7; decision 8 is "L0 first; L1 after C1's replay shows zero false ends". |
| 2026-11-30 | **Applying the rulings: measurements and deviations** (design agent, zero spend; counts only).<br>• **Preliminary replay** of T1.0's procedure over the 20 local transcripts that hold an interactive 2.1.332 row (whole-file selection, so fewer than the reviewer's 38; the reviewer's selection is not known here):<br>  – 3,896 `turn_duration` rows, 2,224 with a background agent pending; 1,683 end markers.<br>  – After an end: 1,090 reopened by a person's prompt or command and 34 by rows a prompt follows within 2 s; 34 self-started within 3 s; 14 files end on an end.<br>  – **511 false ends:** `queue-operation` `enqueue` 101 between 3 and 60 s and 335 after 60 s; compact summaries 41 after 60 s; `isMeta` rows 8 between 3 and 60 s and 26 after 60 s.<br>  – Of 4,959 enqueue rows, 2,705 are followed first by a `<task-notification>` row.<br>  – Not meeting the requirement as ruled; a ruling on background work is needed (design N5).<br>• **Allowlist** and the Codex counts are in the design's N5 and *Store* list. Codex: 8 TUI rollouts of 0.172.0, 25 ends, only `thread_settings_applied` between an end and the next `task_started`, no false end seen.<br>• **Found and used for N6:** Claude's per-process registry `~/.claude/sessions/<pid>.json` holds `sessionId` and `status` (`busy` 4, `idle` 10).<br>• **Trust state** for T6 was read as booleans.<br>• **tmux 3.4 measured:** a 16,324-byte argument beside about 40 bytes of other words is accepted and one more byte refused; a pane gets the server's start environment, not the creating client's; `kill-pane`'s SIGHUP reaches the `sh -c` wrapper's child, and no exit-status file is written.<br>• **The three workflows' task sizes** were measured from their sources: about 2 KB (`discuss`), under 1 KB (`referee`) and about 9 KB (`converge`), all under the limit.<br>• **Deviation:** `SESSION_UNSET` includes the result locator, which the call needs, so N11 strips its other names. |
| 2026-11-30 | **Coordinator's ruling on background work, and its result** (design agent, zero spend; counts, key names and enum values only).<br>• **Ruling:** test a transcript-only rule first, "the turn has not ended while background work started in the session is outstanding". If pairing brings the replay to zero false ends, or to a remainder each a person's action, adopt it (branch 2). Otherwise (branch 3): state in N5 and the cost section, with the measured rate, that a turn may be ended before its background work reports; ask in L1-Claude whether the registry's `status` stays `busy` while background work runs; T1.0 passes with "zero false ends other than those the design names and counts". Either way, record the unattended quiet window under Not Established. Also accepted: `SESSION_UNSET` minus the result locator, task sizes from the sources, the Codex `/new` limit, and the 20 transcripts by whole-file selection.<br>• **Pairing found.** Starts are tool result rows: `toolUseResult.backgroundTaskId` on `Bash` (444, 408 of them from calls with `run_in_background`), `status` `async_launched` with `agentId` on `Agent` (575), `taskId` on `Monitor` (6). Reports are `<task-notification>` rows naming the id in `<task-id>` (1,453 of 1,498) with a `<status>` (1,432), and `TaskStop` calls with `task_id` (22). Of 1,025 starts, 782 report in the same file, 20 are stopped and 223 never report there.<br>• **Replay** (a person's reopening is `turnOrigin` `human` or a slash command row; 3 s window). Before: 1,683 end markers; 1,119 person's reopenings, 34 self-started under 3 s, 14 files ending on an end, **516 false ends** (task notifications 273, peer messages 151, compactions 48, meta rows without `turnOrigin` 36, user rows without it 5, 3 others). The earlier 511 used row kinds and a 2-second person rule. After pairing: 1,535 markers held (46 by work that reports later, 1,489 by work that never reports in the file); of 148 ends, 116 person's, 1 self-started under 3 s, 10 ending a file, **21 false ends**: 16 peer messages (6 at 10 to 60 s, 10 later), 4 compactions and 1 repeated report (all 60 s or more). By `turnOrigin` alone it is 27; the other 6 are a person's slash commands.<br>• **Branch 3 taken.** The 16 peer messages and the repeated report are not a person's action, and the compactions are not attributable. N5 adds the pairing rule and states the rate; T1.0's pass names the three kinds; T1.1 gains `background_shell` and `background_silent`; L1-Claude's Call 1 gains a background command and the `busy` question.<br>• **What pairing costs.** The 1,489 held markers cannot be split into work still running and work lost with its process: the files mix processes, and cutting them at their 27 version changes still leaves 6 reports of work started before a cut. A call whose work never reports waits until its timeout.<br>• **Headless.** The 2.1.327 fixture's three `result` lines each follow a `background_tasks_changed` event, listing 2, 1 and 0 tasks.<br>• **Quiet window.** With pairing, 22 self-started reopenings: 0.1 s, then six from 13.8 to 52.6 s, then 15 later (median 264 s).<br>• **Selection.** Requiring both keys on one row, or anywhere in the file, selects the same 20 top-level files; 145 nested subagent files would also match and are excluded. The whole-file replay counts the end markers of every version in those files: 144 of the 1,683 were written by 2.1.332 (the rest by 2.1.311 to 2.1.330). Restricted to those 144, it gives 25 false ends without pairing (19 task notifications) and 1 with it, by `turnOrigin` alone. The reviewer's 38 is not reproduced. |
| 2026-11-30 | **L0 approved by the coordinator under the owner's word.** Asked whether to approve the zero-turn launch check, which starts the real Claude and Codex TUIs without a prompt and can touch the CLIs' config files, with the small live checks of this plan also listed as waiting, the owner answered "you decide". Coordinator's reading: L0 is approved now; L1-Claude and L1-Codex are approved at their caps, to run only after T1.0's replay passes its condition. L0's terms: no prompt and no model turn; at most 8 launches, each ended within 60 s; `claude` 2.1.332 and `codex-cli` 0.172.0 on the owner's logins; started by hand with tmux on a private socket in a clean environment (the T1 adapter does not exist yet; the launch is the one N3 gives, without `${PROMPT}`); `~/.claude.json` and `~/.codex/config.toml` copied aside first and compared after. |
| 2026-11-30 | **L0 run**, about 15:10 to 15:25 local, by the coordinator: 8 launches (4 Claude, 4 Codex), no prompt, no model turn, each ended within 20 s; tmux on a private socket, clean environment (`env -i`). The installed Claude Code had updated itself to **2.1.333** (the design and the replay read 2.1.332 files); `codex-cli` 0.172.0. Commands: N3's, without `${PROMPT}` (`claude --model claude-haiku-5-5 --effort low --permission-mode bypassPermissions --session-id <uuid>`; `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model gpt-6-luna --config model_reasoning_effort=low --config check_for_update_on_startup=false`). Observed. **Dialogs:** in a never-opened git repository under the home directory both TUIs stop at a trust dialog (Claude's default choice is "No, exit"; Codex's is "Trust and continue"); in a new directory outside git (one under `/tmp`, one shaped like the referee workflow's, `~/Documents/ptycho-referee/<new>/reviews/r1`) and in a new subdirectory of a trusted repository neither shows any dialog and both reach their prompt. So the referee panel's directories need no trust step on this machine. **Store before a prompt:** none: no Claude transcript for the pinned id and no new Codex rollout appeared in 12 s. **Claude's registry:** `~/.claude/sessions/<pid>.json` appears once the TUI is at its prompt, with `sessionId` equal to the pinned id and `status` `idle`; it does not appear while the trust dialog shows; a typed `/clear` changes its `sessionId`; the file is removed when the client ends. **Hang-up:** `kill-pane` ended Claude within 1 to 2.5 s and Codex within 1 s in every launch; `~/.claude.json` parsed after each and `~/.codex/config.toml` was byte-identical to its copy; Claude added one `projects` entry for a probe directory (trust not accepted) and refreshed cache fields. **Process tree at start:** the pane's shell, then `claude`; for Codex the pane's shell, `node`, then `codex`, all in the pane's session and process group; whether Codex's agent and its tools stay there during a turn is L1-Codex's to show. Also seen: Claude's status line reports one peer agent, so a TUI started by a run registers for messages from other Claude sessions on the machine (the replay's `peer` reopenings). Not checked by L0: the pane's exit-status file is not written on hang-up (as the design says); a client's exit status under SIGHUP was therefore not read. Evidence kept, untracked, under `.tmp/interactive-l0-2026-11-30/` of the main checkout. The probe's directories are removed. |
| 2026-11-30 | **Second review of the revised design** (Opus 5.5 high): ready after changes. Critical: N5's pairing rule misses a background report that is delivered while a turn runs (a `queue-operation` pair or a `queued_command` attachment; 211 of the 242 unpaired starts report that way), so a call whose background job finishes mid-turn would be held to its timeout; with the reports recognised the replay's false ends rise to 96 to 195, most of them messages from another session. Also: T1.0's file selection is nearly empty after the update to 2.1.333; N6 reads the registry after it is removed; peer messages cannot be turned off by a documented flag and are counted as typing. **Coordinator's ruling: before more rule-writing, measure the simpler signal.** Claude's own per-process registry file carries `status` (`busy`/`idle`); if it stays `busy` through a turn, through background work that is outstanding after a turn's end marker and through a queued turn, the end rule becomes "the task turn has an end marker and the registry has been `idle` for the quiet window", and the row pairing is dropped. **Registry probe approved** under the owner's "you decide" (above), drawn from L1-Claude's approval: at most 2 TUI task turns of `claude-haiku-5-5` at effort `low` (one more on an infrastructure failure), USD 0.25 priced, `claude` 2.1.333 on the subscription login, in a scratch directory, tmux on a private socket, clean environment, the prompt passed as N4's initial argument, the registry polled twice a second beside the transcript's rows; ended by hang-up. It also shows whether the initial prompt is submitted and whether the pinned id names the transcript. |
| 2026-11-30 | **Registry probe run**, about 15:55 local, by the coordinator: 2 TUI task turns, `claude` 2.1.333, `claude-haiku-5-5` at effort `low`, priced USD 0.0063 and 0.0059 (USD 0.012 of the 0.25), tmux on a private socket, clean environment, ended by hang-up. **The prompt given as the command's argument is submitted** (registry `idle` at 2.5 s, `busy` at 3 s), and **the pinned id names the transcript**, which appeared at 4 to 4.6 s. **Turn 1** (a background `sleep 20`, then the turn ends, then the notification): the registry reads `busy` during the turn, then **`shell`** from the turn's `turn_duration` row (7.7 s) for as long as the background command runs, `busy` again at 26.1 s when the notification is queued and dequeued and the session starts its next turn by itself, and `idle` at 28.7 s with that turn's `turn_duration`; it then stayed `idle` to the end of the watch (75 s). **Turn 2** (a background `sleep 3` finishing while a foreground `sleep 12` runs): the notification is enqueued at 8.6 s and removed at 18.2 s without a turn of its own; the registry reads `busy` throughout and `idle` at 19.2 s, with the one `turn_duration` at 19.3 s. So in both cases the registry was never `idle` while the session had work outstanding, including the case the pairing rule missed. Values seen: none (starting), `idle`, `busy`, `shell`. Not shown: the status while a background agent (not a shell) runs; a message from another session; a compaction. Evidence kept, untracked, under `.tmp/interactive-regprobe-2026-11-30/` of the main checkout. |
| 2026-11-30 | **Coordinator's ruling after the registry probe, applied** (design agent, documents only). **Ruling:** Claude's task turn has ended when the transcript of the pinned session has an end marker after the task's prompt row, the registry file of the client's process names the pinned session and has read `idle` for the quiet window, and no read-write client is attached. Any other status, an unknown value, or a missing or unreadable registry file while the client lives keeps the turn open. The row pairing, its counts and the sentences built on them are deleted, and so is the allowlist for Claude. The registry is read in the poll only; the `/clear` check uses the last `sessionId` seen. T1.0 is no longer a replay: the probe's two turns stand for it, and L1-Claude carries the cases the probe did not show. The stand-in moves its registry through `idle`, `busy`, `shell`, `busy`, `idle` and has modes for background work reporting after the end, during the turn and never, and for a missing registry. Peer messages are counted apart from typing, and N10 and the security text say that any Claude session of the owner can message the call's agent. L0's facts go into the design. Codex keeps its rollout rule with the quiet window, for L1-Codex to test with background work. Everything else stands as ruled.<br>**Applied.** Design: N5 rewritten and shorter; *Live* facts from L0 and the probe added and the pairing facts removed; N3, N6, N7, N9, N10, N11, the cost section, Not Established, owner decision 8, Spec Impact and the promotion evidence updated. Plan: T1.0 marked done; T1.1's modes, T1.4 (two reads, no rule state), T1.5, T1.7, T1.8 and T1.9 rewritten for the rule; T1.1 to T1.4 can start now; the replay procedure removed; L1-Claude's cases, L1-Codex's process-group and background cases, the terminal blockers, the prerequisites, the referee trust row and the owner table updated.<br>**Quiet window: 3 s, unchanged.** In the probe the registry went `idle` 0.1 s before the end marker's row and nothing followed in 46 and 41 s, so the window was not needed there. It stays for a turn the session starts at once after going idle, which a half-second poll can see as a short `idle`: in the local transcripts 34 turns that no person started began within 3 s of an end, 27 within 1 s. L1-Claude records the gap between `idle` and any later status.<br>**Not applied as worded.** The start grace keeps to the transcript rather than the registry: the registry appears before the prompt is submitted, so only the transcript shows that the task was taken. L1-Claude's cap: the probe was drawn from its approval, so the row before its first call must state what remains of the 3 calls and USD 0.50. |
| 2026-11-30 | **T1.1 to T1.5 built** on `interactive/t1` (T1.1 `5753dcec4`, T1.2 `380e768c2`, T1.3 `5b1c6f410`, T1.4 `b2e9840ee`, the merge of `main` `246e56e2b`, the rulings on the implementer's findings `e54f79723`, T1.5 `ea8b87226`): with stand-ins and real tmux; the sampled suite passed (seed 411140: 2,637 passed, 104 skipped). Found while building, against the design's notes: a tmux pane takes `PATH` from the client that creates the window; SIGHUP reaches the pane's CLI only about half the time on this kernel, so the cleanup, not the signal, ends the client. **L1-Claude runs now on `ea8b87226`**, approved above under the owner's "you decide". What remains of its approval after the registry probe (2 task turns, USD 0.012): 2 calls of `claude-haiku-5-5` at effort `low` (one more on an infrastructure failure), USD 0.48 priced, `claude` 2.1.333 on the subscription login, scratch workspaces outside git, clean environment. Call 1 unattended (a background agent started in the task turn); call 2 with a read-write client attached, a message queued mid-turn, an interrupt then typing, then detach. |
| 2026-11-30 | **L1-Claude run, passed with one case not shown**, 16:58 to 17:05 local, on `ea8b87226`, `claude` 2.1.333, `claude-haiku-5-5` at effort `low`, subscription login, clean environment, scratch workspaces outside git (no dialog); 2 runs, reported USD 0.0140 and 0.0112 (USD 0.025 of the 0.48). **Call 1, unattended, a background agent:** the console printed the interactive line with the attach command; the registry read `busy` from the prompt's submission through the first `turn_duration` and for as long as the background agent ran (never `idle`, never `shell`), then `idle` when the session had handled the agent's report in a turn of its own; the client was hung up 3.5 s later and was gone with its tmux socket; the headless contract launch resumed the pinned session and the step committed `{"word": "HERON"}`, a word given only in the task turn; 24 s in all. **Call 2, a read-write client attached throughout:** a line typed while the first turn ran a tool was queued and taken into that turn (one `enqueue`, one `remove`, no turn of its own); after the turn's end the registry read `idle` and the run held for the 8 s observed and beyond, the client alive; a line typed then started a further turn, in which the agent put its `sleep 30` in the background: the registry read `shell` for 29 s after that turn's end marker, `busy` when the report arrived, `idle` after it; on detach, with the registry `idle` for more than 3 s, the client was hung up within a second; the contract launch committed `{"word": "OSPREY"}`; 68 s in all. **Usage (L2):** the contract launch's reported totals are at least the sum of the transcript's rows for the TUI turn and the headless turn in both calls (cache read 293,691 against 214,640 in call 1, where a background agent's own tokens are not in the top-level transcript; 404,590 against 359,996 in call 2), so they cover the TUI turn; an exact reconciliation was not made, and `usage.json` stays `complete: false`. **Also established:** a headless `claude -p --resume` writes a registry file of its own for the session while it runs (so a headless call is visible to the machine's other Claude sessions as well; whether it accepts their messages was not tested); the hang-up left no process, no socket and no registry file. **Not shown:** an Esc interrupt of a running turn followed by typing: the key was sent after the turn had already ended, and the owner's editor mode in the TUI (vi keys) then took the typed line as commands, so nothing was submitted; a compaction; a message from another session. The vi-mode observation is a reason of its own for not typing the contract into the client. Evidence kept, untracked, under `.tmp/interactive-l1-2026-11-30/` of the main checkout. |
| 2026-11-30 | **T1 review, suite and rulings.** The whole suite on the merge `e1cda6803`: 26,676 passed, the 4 known nanobragg failures, and one failure of T1's (`test_source_free_report_reads_only_attempt_usage_files`: `report` opened `interactive-turn.json`). An independent review (Opus 5.5 high) returned "ready after fixes". The coordinator's rulings, applied test-first on `interactive/t1` after a merge of `main` (`aa5cad286`): **S1** `report` reads, beyond what it read before, only `interactive.json` (an in-flight row's terminal line) and `interactive-turn.json` (the typed count), never `activity.txt` (`bea46527e`). **R1** an interactive attempt that fails or is interrupted before a contract launch records unknown usage, not a not-dispatched zero (`6f02cd4a5`). **R2** the live-attempt refusal pairs each live attempt with its own directory (`59fbac355`). **R3** the quiet window starts again when a hold is released (`1d98cf3ad`). **R4, R5** the interactive console line comes before the adapter's start, a failed start whose client wrote the transcript fails `interactive_client_exited`, and three stand-in modes pin the end marker, the quiet window and the not-taken recheck, each test shown to fail under its mutation; the formerly flaky test passed 20 runs of 20 (`03e8a124b`). **R6** the Chat tab's sentence for an ended or untrusted interactive row (`83002ee73`). **R7** a run's signal during the client's start ends the server and client through the reservation's records (`35b5443d5`). Phased delivery has the same exposure on `main`: a signal during its adapter's start, before its client is registered, can leave its server and client running; not changed here. **R8** a failing or timed-out tmux listing reads as a hold (`a34d36200`). **R10** an interactive turn's reservation directory is removed once its cleanup is proved (`2c0559e24`); phased delivery's are kept. **R9** the specs, guide, matrix and design: every `ended` value; the socket's protection is its directory; any Claude session of the owner can message the agent; a cancelled map item stays pending; what L1 verified on `ea8b87226` and what later ran against stand-ins only, `CLAUDE_CONFIG_DIR` included (this row's change). |
| 2026-11-30 | **T1 second review and rulings.** The whole suite on the merge `a98d33857` (`docs/cqp-models` into `interactive/t1`): only the 4 known nanobragg failures. A second review (a reviewer distinct from the implementer) found S1, R1 to R5 and R7 to R10 done, and seven findings; the coordinator's rulings, applied test-first after a merge of `docs/cqp-models` (`95a8b9782`): **F1** the Chat tab reads an ended turn as ended before it checks the reservation, which a clean hang-up removes (R6 against R10; `cf3693e7f`). **F2** the hold lists the private server's clients without naming its session, so a renamed session still holds; a failing listing is noted once a turn (`[interactive_hold_unknown]`), and a failing notice to the attached client is ignored (`d9413dc0c`). A renamed session still makes the adapter's cleanup incomplete, since its ownership guard checks the reserved name; not changed here. **F3** a test pins the not-taken recheck (it fails when the recheck is removed); the pre-row test names the rule it pins (`18962b49a`). **F4** a start cut short after the client wrote its transcript leaves the turn's records, ended `signal`; before that, none (`f06a95fd4`). **F5** the interactive Usage bullet states the unknown usage of a failed or interrupted task turn (`56b871155`). **F6** an interactive launch that could not be prepared keeps the not-dispatched usage, so a capped resume is admitted (`aa5f170b0`). **F7** a reservation or adapter that cannot be set up runs the call headless with `interactive_tmux_unavailable`, since nothing has launched (N1), and leaves no reservation (`3642a1e79`). The end rule's quiet check left `_Watch.poll`, whose complexity R3 had raised above 12 (`0c7201a41`). |
| 2026-11-30 | Coordinator, before the merge: the Claude store tests of T1.4 moved, unchanged, from the end of `tests/test_provider_native_store.py` to their own module `tests/test_provider_native_store_interactive.py`. Reason: another session has uncommitted tests appended at the same place of that file in the main checkout, so a fast-forward of `main` would have left a conflict in its work; with the move this branch no longer changes that file. Whole suite on `e8e598f22` (this branch with `main` at `abca31d79`): 26,879 passed, 10 failed: the four nanoBragg reference-harness tests and six timing tests that each pass alone (load average about 50). After merging `main` at `0a4a9d59a`: the interactive, Chat tab, two-turn and compiler modules 458 passed, sampled suite 2,678 passed. |
| 2026-11-30 | **The switch is `--chat` given explicitly.** Open input became the default of `run` and `resume`; the owner ruled that a run with neither flag keeps its calls headless and only `--chat` given explicitly runs a two-turn Claude call's task turn in the TUI (design N1; ruling and what was built in the [chat plan's ledger](2026-11-29-dashboard-chat-plan.md#ledger)). |
| 2026-12-02 | **Owner decision 6 decided: yes; T2 designed and planned** (design agent, documents only, no spend). Offered the start of tranche T2 by the coordinator, the owner answered "draft a design / plan, then esxecute". **Coordinator's rulings**, applied to the [Chat design](../design/dashboard_chat.md#level-3-a-terminal-in-the-browser) (its Owner Decisions): the request keeps X4's three values, and the wrapper decides from the row's records; one read-write link, the type line built only from a reservation `trusted_reservation` accepts, with no read-only browser link; no question before an attach; leaving is closing the tab, which releases the hold, as ending the dashboard does; the link only under `--terminal` with `ttyd` alive, for a live `interactive` row with its attach lines; Codex and `agy` clients, a read-only link, the message box and the runtime's interactive turn are out of scope.<br>**Applied.** Chat design: the page's opening and its owner note, the reach table (a row for interactive calls), "What it reaches", X1, X5 (two row kinds, the attach, the refusal `no_terminal`), X6 (an attach asks nothing), X7 (leaving a live pane), X8 (the pane is the run's; two clients), X9 (the one place the terminal touches a run), X10 (the link, its lines, the cases without one), Who Can Do What, Not Chosen, Not Established (a connection that drops without closing), Security, Where It Lands, What This Makes Harder, Spec Impact, Evidence, Owner Decisions, Tranches. Interactive design: Status, N10's Dashboard bullet, owner decision 6, What This Makes Harder Later, Spec Impact. This plan: T2 rewritten (tasks, failing tests, stand-ins, selectors, documents, T2.3's steps, gate), the status lines, T3.4.<br>**Found while designing.**<br>• **`TMUX` is not unset, against the brief's ruling 2.** tmux refuses a nested attach only from inside a pane of the same server, and `ttyd`'s terminal is never one. Measured with tmux 3.4 on a private server: an attach from a pseudo-terminal succeeded with `TMUX` unset, naming another server, and naming the same server; from a pane of that server it was refused ("sessions should be nested with care"). The Chat design's own probe list already said that `TMUX` did not stop an attach on another server. T2.1 pins this with a test rather than a line that removes the variable.<br>• **Ruling 5 holds only while the call is live.** A link shown while the task turn ran is refused `no_terminal` once the turn has ended and the call goes on headless. Once the call has ended, the same three values name an ended row, so the link reaches the continued conversation, behind X6's question. Telling the two apart would need a request value, which ruling 1 excludes.<br>• **The link is CLI-agnostic.** It follows `chat_state`'s attach lines, so a Codex interactive row (T3) gets it with no change; T3.4 now repeats T2.1's hold tests for a Codex row.<br>• **An existing sentence is wrong.** `CHAT_REASONS["interactive"]` (`orchestrator/dashboard/commands.py`) says to watch with "the first command below", but a live row's first command is `tail -f`; T2.2 corrects it.<br>• **Measured on tmux 3.4:** a client hung up by SIGHUP leaves the server and the session stays; `window-size` defaults to `latest` and `update-environment` to eight display and login variables on a server started with `-f /dev/null`. *Help*, `ttyd` 1.7.4: websocket ping every 5 s by default; how soon an unanswered connection is hung up is not established.<br>**Spend:** none; T2 plans none. |
| 2026-12-02 | **Codex design and T3 revised after an independent review; T3 selected; first live checks approved** (design agent on Fable, documents only, zero spend; `fbe4d55aa`, then `347d60a58`). The owner asked for the Codex design and plan, then said "once the designs are complete kick off planning and execution": T3 is built. **Review** (Opus 5.5 high): ready to build after named changes, L1-Codex safe but not sufficient as written; all findings accepted and applied. **Coordinator's rulings:** (1) a one-word task runs headless for every row, Claude included, confirmed from both CLIs' help (a lone word can be read as a command); (2) a Codex call does not wait for a background shell command, and the guide says so; (3) T3.6 is built only if a process is left in the client's session, the agent's own command included; (4) L1-Codex runs in two stages, the first by hand before T3.1 to T3.3; (5) the Chat row of a Codex call that was not taken shows its template's reason; (6) the check before a headless run leaves out rollouts held by a live process with a controlling terminal and ids this run has claimed, as the design agent wrote it, not every live holder. **Design:** the claim scans the client's session and pins the holders; a sub-agent thread a parent names keeps the turn open; a switch is a root rollout of another id; the check before a headless run filters on `codex-tui`; a table of rollout line envelopes. **Plan:** T3.0 (Claude's reads behind one reader, no change in behaviour) lands first, before the rest of T3 and before T5. **Approved now** (coordinator, under the budget delegation and the owner's instruction above; subscription logins only, no API key): the Claude re-check for T3.0, on T3.0's commit, at most 2 calls (1 plus 1 on an infrastructure failure) and 6 launches of `claude-haiku-5-5` at `low`, priced ceiling USD 0.25; and L1-Codex stage 1, at most 2 calls (1 plus 1 on an infrastructure failure) and 2 launches of `gpt-6-luna` at `low` on the Codex CLI's ChatGPT login, priced ceiling USD 0.10. A call refused for a usage limit is not counted and ends the check until the coordinator says to go on. **Not approved:** L1-Codex stage 2, which gets its own row on the commit that completes T3.5. Spend to date for T3: 0. |
| 2026-12-02 | **`agy` client: drafted, reviewed, revised; owner decision 3 decided; L3 stages A and B approved** (documents only so far; spend to date 0). The owner asked for a design and plan of the `agy` client, then, with the draft under way, said "once the designs are complete kick off planning and execution". **Coordinator's reading:** decision 3 is decided as the design recommends: T5 is selected and is built only if stages A and B of L3 give no terminal answer. **Design** (Fable, `e690ffca9`): section "The `agy` Client", AG1 to AG12, facts E1 to E14; the old stub's end rule (a finished reply with no tool call) is dropped: in the owner's transcripts 117 such replies were followed by a turn the session started itself, 107 of them after a `schedule` call. **Independent review** (Opus 5.5 high): the check safe and the design buildable only after changes; one critical finding (two stage A steps could have typed Enter into the trust dialog, whose selected row accepts the folder) and three high (subagents tested only after the build; the index is rewritten by any `agy` start; the end rule could fire on a step the CLI writes itself). **Revision** (`c58f56caa`): all findings applied; facts E15 and E16 added; the per-CLI seam taken out of T5.5 and named as a prerequisite shared with T3. **Coordinator's rulings:** a timer the agent set that the index shows as fully idle is a stated limit, not a terminal answer (the call does not wait for it, as a Codex call does not wait for a background shell command), and B7 records what the index shows; the seam is placed once, as T3.0, before T3 and T5. **Incident, recorded:** the design agent's schema reads used SQLite `mode=ro` as the coordinator's brief prescribed, which left 330 zero-byte `-wal` and 330 `-shm` files beside the owner's conversation databases; no database was modified; they are left in place (deleting could race a conversation being reopened) and the owner was told. **Approval** (coordinator, under the budget delegation and the owner's instruction above; the owner's Google subscription login, no API key): stage A, at most 6 `agy` launches and no model turn; stage B, at most 11 launches, 13 model turns and 500,000 tokens (input plus cache read plus output), on `gemini-4-hydrogen` at effort `low`, no launch of a model turn with fewer than 60,000 tokens of the cap left; no priced ceiling, since the frozen price table has no Gemini row; a call refused for a usage limit is not counted and ends the check until the coordinator says to go on; scratch directories only (`/tmp/claude-1000/af/A` and `/tmp/claude-1000/ai-l3`), no trust dialog answered, no file under the `agy` home opened with SQLite except the index through one held read-only connection as the design prescribes. Stage C is not approved: it gets its own row on the commit that completes T5.6. |
| 2026-12-02 | **L3-`agy` stages A and B run; stopped after B1 on E15; design revised** (`5b3a3aaa6`). **Spend:** stage A 4 launches of 6, no model turn; stage B 3 launches of 11 (B1, B1a, B1b), 2 model turns of 13, 37,959 tokens of 500,000 (12,275 + 12,682 + 13,002); `gemini-4-hydrogen` at `low`; nothing refused for a usage limit. `agy` 1.5.21 at A1, whose start updated the CLI to 1.5.22 for the rest. **Terminal:** another `agy` start rewrote B1's index row from running to idle and fully idle within 0.25 s of its reconciliation, for one poll at B1a and about 2 s at B1b, until the owning process next wrote; nothing bounds it. **Held:** E1, E2, E3 for the plain case, E4, E5 for a background command (idle with `not_fully_idle` 1 for 57 s, running 0.5 s after the report), E6 on B1's trace, E9's `/exit` half at 80 by 24 on both versions, E12's transcript half, E14 (1 `database is locked` line before and after). The transcript led the index at every change, by about 1.0 s at turn ends. **Did not hold:** E8 for background commands (own session and group, child of the CLI). **Also:** `last_user_input_step_index` stayed -1; trust is not inherited by a subdirectory, and the session-only setting showed no dialog and left `settings.json` byte-identical; no dialog was answered; `workspace_uris` is the launch directory; the first user input contains the prompt after `<USER_REQUEST>`. **Not run:** B2 to B8. **Left in the owner's store:** `brain/d6045c77-…/` of the one cleaned conversation; 5 `/exit` lines in `history.jsonl`; the `cli.log` link moved; 7 log files added and 11 of 2026-11-24 removed by the CLI's rotation; the 660 leftover `-wal`/`-shm` files removed by the CLI at A1's start. **Incident:** one line of an owner conversation's input appeared in the check agent's tool output while it looked for its own log lines; it is in no evidence file; the owner was told. **Design after E15** (Fable): the end of a turn is taken from the status the CLI's own process writes to its terminal (OSC 7501, switched on by an environment variable of the pane, read through `tmux pipe-pane`), with the transcript and the index as witnesses that can only keep the turn open; the `Stop` hook is not used because it cannot be given for one session; stage B's unrun steps are replaced by R1 to R6. The status has not been seen live. **Not approved yet:** R1 to R6, which get their own row after an independent review of the revised rule and steps. Evidence, untracked: `.tmp/agy-interactive-l3-2026-12-02/` of the main checkout. |
| 2026-12-02 | **L1-Codex stage 1 run: no terminal answer, and one finding against the design** (a record of results; it approves nothing). Run by the coordinator, 15:12 to 15:14 local, under the row above. **Spend:** 1 call and 1 provider launch of the cap of 2 and 2 (`gpt-6-luna` at `low`, `codex-cli` 0.172.0 with `--no-daemon`, ChatGPT login); 36,537 input tokens, 29,440 of them cached, and 59 output; priced USD 0.0010, and at most USD 0.0040 if the cached tokens are not inside the input figure, of the ceiling of USD 0.10. No infrastructure failure, so no second call. **How:** one TUI turn by hand in a private tmux server, in a clean environment (`HOME`, `USER`, `LANG`, `TERM`, `TMUX_TMPDIR`, `PATH`) and a new directory under `/tmp` outside git, with the row of design N3 and the prompt last (one shell command of 5 s, then a one-word reply); no key sent; `kill-pane` 10 s after the turn's end; a watcher at five samples a second.<br>**Item 1 holds.** The tree is the pane's `bash` (session and group leader), `node`, then `codex`. The `codex` process, in the pane's session and process group and leading no group of its own, held `thread-writer-locks/<id>.lock` from 3.468 s, as an open file with a `FLOCK WRITE` lock, and the root rollout from the first sample after the file appeared (4.075 s) to the end. No process outside the session held either. The same process holds `thread_history_1.sqlite`.<br>**Item 2 holds.** The prompt given as the last argument was submitted with no key; no dialog; the rollout's first line and the claim at about 4.08 s, the task's `UserMessage` item at 5.4 s.<br>**Item 3 holds.** 24 lines; every kind and key of the design's envelope table; `turn_id` where the table says; the `thread_id` of each `item_completed` equal to the rollout's id; `turn_context` naming `gpt-6-luna` and `low`; nothing written after `task_complete`, also at the hang-up. One difference from the design's reading: `thread_settings_applied` also lies inside the first turn, after `turn_context`.<br>**Item 12 holds.** Every line was seen in the first sample after its timestamp, so the delay is under about 0.25 s.<br>**The finding.** The agent's shell command ran as a child of `codex` in a session and a process group of its own, with no terminal, outside the client's session. `codex-code-mode` started with the first tool call in a process group of its own inside the pane's session, and was gone with the client at the first sample after `kill-pane`, 0.2 s later. So a hang-up, its cleanup and a kill by session id do not reach the agent's commands. The command had finished before the hang-up, so what becomes of one that is still running was not seen. Stage 1's condition for building T3.6 at once, the rollout's writer leading a group of its own, is not met.<br>**Also seen.** With `env -i` and no `SHELL`, tmux ran the pane as `bash -c` from the password file, not `sh -c`. For about a second at start `codex` ran `git` children in the pane's group. The check kept its record in `.tmp/codex-interactive-l1-2026-12-02/`, not under the name this plan gave.<br>**Left in the owner's `~/.codex`:** one rollout, one lock file with no holder, slightly longer `history.jsonl` and `session_index.jsonl`, and `-shm` and `-wal` files beside four of the CLI's databases after the hang-up. `config.toml` is byte-identical.<br>**Applied** (design agent, documents only, zero spend). Design: items 1 to 3 and 12 are marked *Live*, and the reading of `thread_settings_applied` is corrected; N5, N7, N10 and N11 say that a Codex call neither waits for nor ends a shell command the agent left running, that P1 is not claimed for such a command, and that what P2 sees of it depends on the result locator (stage 2, item 10); T3.6 stays conditional on stage 2 finding a process in the client's session, and does not reach the agent's commands. Plan: stage 2 follows the agent's commands by their parent chain, tells processes apart by pid, uses the evidence directory's name as the check used it, and lists what a call leaves in the store. T3.1 to T3.5 build what they did before. Evidence, untracked: `.tmp/codex-interactive-l1-2026-12-02/` of the main checkout. Stage 2 is not approved. Spend to date for T3: USD 0.0010 priced. |
| 2026-12-02 | **T3.0 built, reviewed and revised; the re-check of Claude's path named for its commit before the first call.** T3.0 (`f457cb8bf`) moved Claude's reads behind one reader. An independent review (Opus 5.5 high) compared each call site and found one difference: the record read the transcript's facts before copying it, so a transcript the facts cannot read left no `session.jsonl`. The revision `7e0abf8bf` restores the order with a test, and adds tests for two rules the review's mutations found unpinned (a client that exits after its turn ended; the quiet window needing the registry present). Its modules: 372 passed; sampled suite 2,729 passed. **The re-check** runs on `7e0abf8bf` (the branch tip `a2367c67c` adds this plan's status only), under the approval of the row above: at most 2 calls and 6 launches of `claude-haiku-5-5` at `low`, the Claude subscription, priced ceiling USD 0.25. Left for T3.4: a launch row whose first word has no reader raises a plain `KeyError`. |
| 2026-12-02 | **The re-check of Claude's path, call 1: one condition does not hold as worded; a second, diagnostic call approved before its launch.** On `7e0abf8bf`, Claude Code 2.1.334, `claude-haiku-5-5` at `low`: 1 call, 2 launches (the task turn and one contract launch), priced about USD 0.014. Every condition held except one: while the background `sleep 15` ran, the registry read `waiting`, never `shell` (L1-Claude on 2.1.333 read `shell`). The turn was not ended in that time, the registry read `idle` after the report's turn, the client was hung up about 3 s later, nothing was left behind, the contract launch resumed the pinned session and committed the word, and the three record files read as required. The orchestrator only reads the registry, so the value is the CLI's; what the CLI was waiting for was not recorded. **Ruling:** T3.0 does not merge until the difference is named, as the plan says. **Approved** (coordinator, under the budget delegation): the row's second call is used as a diagnostic call, not an infrastructure repeat, inside the same caps (2 calls and 6 launches in all, `claude-haiku-5-5` at `low`, the Claude subscription, USD 0.25 priced): the same call, with the watch also recording every field of the client's own registry file at each sample and a read-only `capture-pane` of the client's pane while the status is not `busy`. Nothing is typed. Evidence, untracked: `.tmp/interactive-recheck-claude-2026-12-02/` of the main checkout. |
| 2026-12-02 | **The re-check of Claude's path, call 2: every condition holds; T3.0 merges.** The same call on the same code (`7e0abf8bf`) and CLI (2.1.334), with the client's registry file sampled every 0.1 s and its screen captured read-only: `shell` from the turn's end marker for the 14 s of the command, `busy` for the report's turn, then `idle` for 3.01 to 3.16 s before the hang-up; no `waitingFor` at any sample and no dialog on the screen; nothing left behind; the contract launch resumed the pinned session and committed the word; the three record files as required. **Spend, both calls:** 2 calls of 2, 4 launches of 6, `claude-haiku-5-5` at `low`, priced about USD 0.030 of 0.25, no refusal. **Ruling:** T3.0 merges. The two calls ran the same code with the same launch row and read different values, and the runtime only reads the registry, so call 1's `waiting` is the CLI's and not the refactor's; the end rule treated it as it must, by keeping the turn open. Its cause is not named: the CLI writes `waiting` while one of its dialogs is open, and call 1 did not record which. The design now lists `waiting` among the values seen and states the limit that follows (a dialog that needs an answer, left open after the last turn with nobody attached, holds the call to its timeout). The re-check's condition is read as "not `idle` while the command runs". Not built: a console notice when the registry has read `waiting` for some time; it is proposed for T3.7's documents pass to weigh, since a person can already attach and see the dialog. |
| 2026-12-02 | **T3.1, T3.2 and T3.3 built, each on its own branch, and merged into `interactive/t3`** (not on `main`: they land with T3.4). **T3.1** (`ee6cfae26`): the Codex-shaped stand-in TUI and the kit's `exec --json` stream, 27 tests, each named property shown to fail under its mutation; the kit's modules 968 passed. **T3.2** (`48877a380`): the two Codex rows and the row selected by `task_turn=True`; 17 interactive tests of `test_provider_execution.py` pass. One test outside the row's list fails on this commit, as the plan expects T3.4 to change it: `test_dashboard_chat_tab.py::test_reason_of_a_two_turn_codex_call_is_no_open_input` (a two-turn Codex call under `--chat` now finds a row and no reader). **T3.3** (`b44b635b0`): `codex_home`, `codex_held_rollouts`, `codex_thread_facts` and `codex_rollouts_created_since` in `native_store.py`, 27 Codex tests in `tests/test_provider_native_store_interactive.py`, eleven mutations of the rule each caught; the change applies beside the main checkout's uncommitted edits to the same module. Sampled suite on each branch: 2,738, 2,737 and 2,738 passed. **Rulings (coordinator):** (1) the stand-in writes no key the line table does not name, so its user lines carry no prompt text; T3.1's row asked for "a user-role `response_item` with the prompt", which is read as the line for the prompt, since nothing in N5, N6, N9 or N10 reads a Codex user message's text. (2) T3.2 gets no guard for a row without a reader; the branch reaches `main` only with T3.4, which adds Codex's reader. (3) `task_turn` still makes an id for every row; T3.4 stops passing and recording it for a row without `${SESSION_ID}`, as its row says. (4) T3.3's reads of a rollout with no complete line (`None`), of a descriptor closed during the listing (not held) and its screen by modification time in the created-since scan are accepted as built. |
| 2026-12-02 | **T3.4 and T3.5 built; independent review of T3.1 to T3.4; revision.** **T3.4** (`f507cb304`): Codex's reader beside Claude's in the seam, with no change to the loop; the one-word refusal for every row; a session id made and recorded only for a row with `${SESSION_ID}`. **T3.5** (`ef52ab1e8`): the Chat tab does not count an attempt whose record reads `not_taken`; T1's process, operator and record tests repeated for a Codex call, each group shown to fail under its mutation. **Review** (Opus 5.5 high, read-only, its own mutation pass: 29 of 31 mutants killed): ready for the live check after two changes; no way found to end a turn early beyond the design's stated limits; Claude's path unchanged apart from the two intended differences. **Accepted and applied** (`cdf6b9238`, `fa34a55c9`, `7ba679670`, `373121b7d`): R1 the check before a headless run reads only each recent rollout's first line and skips what is not a candidate, and a store error there fails `interactive_store_unreadable` (an unrelated rollout of the owner's could fail the call raw: reproduced by the reviewer); R2 a candidate counts from one second before the start; R3 the session's rollouts are read once more after the client has gone; R4 a rollout held before a claim counts as taken after the end; R5 tests for the two surviving mutants and a call timeout in two tests that could hang the suite; R6, the coordinator's ruling on a defect T3.5 found, which `main` has for Claude too: a store the facts cannot read still leaves `session.jsonl` and a record with `ended` and the session's identity, without `typed`, `peer` and `models` (design N9). **Rulings on T3.4's readings:** the `decoy` rollout is written by a process in a session of its own; the shared-directory test runs two runs in two workspaces. **Checks on `373121b7d`:** the ten modules and the dashboard modules 806 passed; the Codex tests five times under load, 114 passed each; sampled suite 2,744 passed. |
| 2026-12-02 | **L1-Codex stage 2: approved before the first call**, on `373121b7d` (the code of T3.0 to T3.5 with the review's revision). **Caps:** calls 1 to 3 as written, a fourth call added by the coordinator (below), and one repeat only after an infrastructure failure: at most 5 calls and 15 provider launches of `gpt-6-luna` at `low` through the Codex CLI's ChatGPT login, no other model, priced ceiling USD 0.60. A call refused for a usage limit is not counted and ends the stage unanswered. Before the row: `codex --version` and `codex login status` read by the coordinator (values in the result row). **Call 4, added:** unattended; the task asks the agent to start one sub-agent that waits 20 seconds and writes a file, and to end its own turn without waiting. It records whether a sub-agent's rollout is held open to its end by a process of the client's session and whether the parent's rollout names it, which the named-thread rule rests on (T3.4), and what the built rule does. If the model starts no sub-agent, the call is recorded as unanswered and is not repeated. **Also recorded in every call:** the raw `session_meta.payload.timestamp` string (R2), any `[interactive_rollout_ignored]` line, and the record files against T3.5's field list. Approved by the coordinating session under the budget delegation; the check agent's brief names this row. |
| 2026-12-02 | **L1-Codex stage 2, calls 1 to 4: no terminal answer; four questions still open; the fifth call kept for a repeat of call 2 on the final commit.** On `373121b7d`, `codex-cli` 0.172.0, ChatGPT login, `gpt-6-luna` at `low`. **Spend:** 4 calls of 5, 7 launches of 15, priced about USD 0.009 of 0.60 (0.027 with every input token at the full rate), no usage limit. **Hold:** item 1 (the pane's `codex` process holds the root rollout and its lock until the hang-up, and nothing else holds either); items 2, 3, 11 and 12 (no dialog; the first rollout line 1.3 to 1.7 s after the client; every line kind in the design's table; no rollout outside the session held; a line read at most 0.18 s after it was written); item 6 (the client gone within one 0.2 s sample of `kill-pane`, writing nothing as it exits; no process of the client's session alive after the cleanup in any call, so **T3.6 is not built**; no server or reservation directory left); item 7 (the contract launch names the claimed id, appends to the same rollout and commits the word); item 9 (after `/new` and a prompt the pinned process holds both root rollouts, and the attempt fails `interactive_session_switched` with no contract launch). **Item 8, for T4:** the contract launch's reported usage is the thread's running total over both turns (call 1: 87,982 input tokens of which 73,088 cached, 305 output, against 36,550, 29,440 and 91 in the rollout's last count before it). **Records:** `interactive.json` without `session_id`; `interactive-turn.json` with `ended`, `peer` 0, `models` `["gpt-6-luna"]`, no `registry`, and a `session_id` equal to the claimed rollout, the contract's argv and its first `thread.started`; `session.jsonl` mode 0600 and a byte prefix of the rollout after the run; `usage.json` `complete: false` (call 3, with no contract launch, records unknown usage). `session_meta.payload.timestamp` has milliseconds and a `Z`. No `[interactive_rollout_ignored]` line. **Not answered:** item 4 and item 5 (in call 2 the model ran neither command, and the lines the check typed stayed in the composer: in 0.172.0 an Enter sent at once after the text is taken as a newline; the check's own key sequence, fixed with a pause and used in call 3); item 10 (no command of the agent lived long enough to sample: in call 1 the background `sleep 120; touch B` was never seen at 0.2 s sampling and `B` never appeared, so the CLI appears to end such a command with the tool call that started it; inferred); call 4's sub-agent (the model started none; not repeated, as approved). **Rulings (coordinator):** (1) the typing fault is the check's and counts as an infrastructure failure of call 2, so the fifth call repeats call 2 with the corrected key sequence and a plainer task, on the commit that holds the second review's revision, which also puts one live call on that code; (2) the rule for sub-agent threads stays verified against the stand-in only, stated in the capability matrix by T3.7; (3) a Codex call's background command is not relied on to outlive its tool call; the guide says so (T3.7). **Left in the owner's `~/.codex`:** 5 rollouts, 5 lines each in `history.jsonl` and `session_index.jsonl`; `config.toml` byte-identical. Evidence, untracked: `.tmp/codex-interactive-l1-2026-12-02/stage2/` of the main checkout. |
| 2026-12-02 | **Second independent review, of T3.5 and the first revision; second revision; the repeat of call 2 named for its commit.** The second review (Opus 5.5 high, a reviewer distinct from the first, read-only, 14 mutants) returned ready after named changes: two regressions the first revision introduced, both reproduced, and three lower findings. **Applied** on `interactive/t3-rev2` and merged (`40415a560`, `d1501c526`, `05126e89c`, `30ebb1489`, `f09f5ca27`; merge `d1dc175c1`): S1 a store file gone or unreadable at the copy fails `interactive_store_unreadable` again, not a raw `OSError`, and still leaves the identity record; S2 a candidate rollout whose timestamp cannot be read counts as a candidate, so the call does not run headless on it (the first revision skipped it, which could run a task twice); S3, the coordinator's ruling: rollouts held by a live process with a terminal are dropped before any header is read, a file gone or without a complete first line is skipped, and any other recent file whose first line is not a `session_meta` of its own id fails the call closed with `interactive_store_unreadable` (design N5 unchanged; nothing past the first line is read); S4 only the claimed session's rollouts are read again once nobody holds them; S5 `_abandon_start` logs the store failure it takes as taken; S6 Claude's `taken_after_end` fails `interactive_store_unreadable` and not a raw error. Tests for the three surviving mutants and the written-time screen; 14 mutants shown failing. **Checks on the revision:** the ten modules and the dashboard modules 824 passed; the Codex tests five times under load, 132 passed each; sampled suite 2,744 passed; the change applies beside the main checkout's uncommitted edits. The coordinator read both revisions' production diffs. **The repeat of call 2** (approved in the row above, the fifth call of five, inside the caps of 15 launches and USD 0.60) runs on `d1dc175c1`. |
| 2026-12-02 | **L1-Codex stage 2, call 5: no turn ran (the CLI could not sign in); the stage ends with three items not verified live; T3 merges with that stated.** On `961e5d84c` (code as of `d1dc175c1`). The TUI showed the CLI's sign-in screen from 3 s on; no key was sent; no rollout was held, so at the 60 s start grace the product ended the client, found no candidate session and ran the task headless (`headless [interactive_task_not_taken]`), and that launch failed on the vendor's side: the refresh token had already been used, and the CLI asks for a new sign-in. `codex login status` still reports a ChatGPT login, and `auth.json` was not written by the check. Not a usage limit. The record of a turn not taken read as designed (`ended` `not_taken`, null `session_id`, no `session.jsonl`). **Spend, stage 2 in all:** 5 calls of 5, 9 launches of 15, priced about USD 0.009 of 0.60. **Observed:** the start grace ended the client although a read-write client was attached; the hold applies to the end of a turn, not to the start grace, for Claude too. Whether an attached person should be able to answer a dialog past the grace is left as an open design question. **Not verified against the real CLI,** covered by stand-in tests only: a line typed during a turn and after its end in a held call, and the typed count of the record (item 5; a typed `/new` and prompt were submitted and counted in call 3); a command left running while a person holds the call (item 4; a held, ended turn wrote nothing for 530 s in call 2); the result locator in the agent's own commands (item 10); sub-agent threads (call 4). **Rulings (coordinator):** the stage's caps are used up and no item gave a terminal answer, so T3 goes on to T3.7 and merges, with the capability matrix and the providers spec stating what the live check verified and what only stand-ins cover. One further call for items 4, 5 and 10 is not approved here: it needs the owner to sign in to Codex again, and gets its own row then. The owner is told that the Codex login needs a new sign-in. |
| 2026-12-02 | **T3.7 written; T3 merges to `main`.** The documents (`4c540fa1a`, `92eb208dd`, `a0afbb426`, `0a4f85309`): the providers, CLI, state and security specs, the capability matrix, the monitoring and drafting guides, the index and the design's status, following the code where the task row or the design differed (what "taken" means for Codex; the one second of allowance and the header-only read of the check before a headless run; the record a store that cannot be read still leaves, for both CLIs; a one-word Claude task falls back to its open-input launch, not headless). The coordinator corrected one claim: whether a command the Codex agent starts carries the result locator is not established, not covered by stand-ins. **Merge checks on the tip that contains `main`:** sampled suite 2,746 passed; the ten interactive, store, dashboard and report modules 804 passed in two of four runs, with 2 failures and 1 failure in the other two, all in tmux hang-up timing tests under 12 workers (one of them Claude's `test_hold_released_restarts_the_quiet_window`, older than T3), none repeating; the four tmux-heavy modules then passed five runs of five at 16 workers (499 each). Taken as the known load-sensitive class; the whole suite for the finished line follows the merge. **Not built:** T3.6. **Open:** one further live call for items 4, 5 and 10 after the owner signs in to Codex again; whether a hold should extend the start grace; a console notice for a Claude registry that reads `waiting` for a long time. |
| 2026-12-02 | **The whole suite for the finished T3 line.** On a clean checkout of `main` at `e9bbf1fad`, 16 workers: 27,559 passed, 1,021 skipped, none failed, in 21 minutes 40 seconds. The hang-up timing tests that failed singly in the merge checks all passed in it. |
| 2026-12-02 | **L3-`agy` stage B, steps R1 to R7: approved before the first launch** (design and steps at `296f1b401`, after a second independent review, Opus 5.5 high, and its revision). **Caps:** at most 10 `agy` launches, 15 model turns and 400,000 tokens (input plus cache read plus output), `gemini-4-hydrogen` at `low`, the owner's Google subscription login, no API key; one repeat among R1, R4, R6, R6b and R7 is inside the caps; no model-turn launch starts with fewer than 60,000 tokens left; a refusal for a usage limit ends the check unanswered. The frozen price table has no Gemini row, so the cap is in tokens and no dollar figure is stated. `agy --version` before the row: 1.5.22. Approved by the coordinating session under the budget delegation; the check agent's brief names this row. **Rulings so far:** E19, a process of the owner's account writing a done status, is a stated limit (the witnesses must still agree, and an agent that wants its turn over can end it anyway); if R1 shows ordinary tool output passing through the TUI, the coordinator rules again before T5 is built. A pending timer is a stated limit unless R6c shows the headless launch waiting for it or running its turn, in which case the design's third witness is adopted. An `agy` call with no `:timeout-sec` runs headless under `--chat`. **Stops:** the first terminal answer (E6, E10, E17, E18); the trust question or any unexpected screen means no key and `kill-server`. Stage C is not approved. |
| 2026-12-02 | **L3-`agy` steps R1 to R7 run: no terminal answer; T5 is built.** **Spend:** 8 launches of 10 (R6c not run, as its step directs; the repeat not used), 13 model turns of 15, 301,408 tokens of 400,000, `gemini-4-hydrogen` at `low`, no refusal; then two starts of `agy conversations clean` (the dry run and the removal, no model turn), which makes 10 starts. `agy --version` 1.5.22 before and after. **Status (E17):** written as OSC 7501 with BEL. `state=blocked:kind=auth` for about 1 s at the start, then `state=idle`; `state=working` while a turn runs; `state=done` with a `msg` field at the idle prompt after a finished turn, also under the brief setting, until a key is typed; `state=blocked:kind=question` while the agent asks a question, which differs from done. **E18 holds:** `working` through the reply, the 53 s of a background command and its report's turn, also for the 42.5 s in which another start had rewritten the index row to idle and fully idle; `working` for the 49 s a subagent was outstanding. **E6:** the rule's replay fired once in each of R1, R4, R6 and R6b, 3.0 s after its conditions first held and 6.5 to 9.3 s after the last step of the last turn, never during a turn, the rewrite or a pending timer. **E19:** the probe's sequence did not reach the pane: the TUI removed it from the tool's output. **E20:** with a timer pending the status read `working` (row idle, `not_fully_idle` 1), so the rule waited, and the timer's turn ran in the TUI; no headless launch met a pending timer. **E21:** with only a daemon running, done and fully idle for 90 s. **E3, E5, E9, E10, E12 hold:** the lock is held by the CLI as the wrapper's child, a subagent has no presence file, after `/fork` only the fork's lock is held; `kill-pane` alone ended the client in 0.31 s, the row unchanged and the lock released; a headless resume after `/exit` and after the hang-up named the conversation and knew the word; the stream's usage equals the transcript's rows. **Rulings (coordinator):** (1) E19's stated limit stands as written. (2) A call waits for a timer the agent set, because the CLI's own status says the session is working; the third witness is not adopted; the guide says that a long timer holds the call to its timeout. (3) A call does not wait for a daemon; whether one outlives the client was not shown (R6's `/exit` with a daemon gave tmux no exit status for 30 s, against 0.2 to 0.4 s without one), so stage C records what a hang-up leaves, and a step that ends the client's leftover processes is built only if something is left, as T3.6 is for Codex. (4) Done is matched on the `state` field, not on the sequence's bytes; a `blocked` status keeps the turn open and writes its notice. (5) Trust: until the owner chooses among (a), (b) and (b'), T5 is built with (a), the refusal: an untrusted directory runs headless with its reason, and nothing passes trust. (6) T5's reader lands after T3.4, which changes the same module. **Incidents:** the check agent ran one `pgrep -f`, read-only, against its brief; it ended nothing. After `kill-server` at R7 the transcript gained the question's result row `CANCELED`. **Left in the owner's store:** the seven scratch conversations (five, a subagent and a fork) were removed by the coordinator with `agy conversations clean` after a dry run that listed those seven and nothing else; their seven `brain` directories remain; 5 lines added to `history.jsonl`; 8 log files added, none rotated away; the index's `-wal` and `-shm` files remain from the watch's read-only connection; `settings.json`, the `database is locked` count (1) and `crashes/` unchanged. Evidence, untracked: `.tmp/agy-interactive-l3-2026-12-02/r1-r7/` of the main checkout. **Not approved:** stage C, which gets its own row on the commit that completes T5.6. |
| 2026-12-02 | **Coordinator's rulings on the `agy` design after the hand steps; T5's first tasks may start.** Applied to the design, this plan and the roadmap on `interactive/agy-design` by the design agent (documents only, nothing launched, no spend). (1) **`idle` after done:** the turn is over when the last state that is not `idle` is `done`, with every other condition unchanged (the witnesses, the lock, no hold, the 3 s). Stage C records it live (design E23); if stage C contradicts it, the rule falls back to `done` alone and the limit is stated. (2) **The typed `/exit` is dropped:** the client is ended by the hang-up alone, and T5.4 is not built. The hang-up was shown clean by R4 and the lock was shown to follow a `/fork`; the typed exit cost keys, a line in the owner's input history for each call and the fork step's screens as a dependency. Nothing replaces the exit line's second confirmation of the conversation: the id rests on the lock the CLI's process held and on the contract launch's stream naming it. (3) **The Codex section's sentence on a third CLI** is corrected: its reader answers the seven questions, and `agy` adds the further things T5.5 names. (4) **Roadmap decision 22** states the `agy` client's present state. **T5.1 and T5.3 may start now,** beside T3.1 to T3.5, whose files they do not touch. **T5.2 and T5.5 wait for T3.4 on `main`** and land in one change, since a launch row without a reader raises `KeyError`. Stage C's proposed caps are unchanged by the rulings, 9 launches, 16 model turns and 400,000 tokens, and stage C is not approved. |
| 2026-12-02 | **T5.1 and T5.3 built, each on its own branch, and merged into `interactive/t5`** (not on `main`). **T5.1** (`f462ac735`): the `agy` stand-in as the file `fake_agy.py`, its fork behaviour moved word for word, and a TUI mode that writes the six recorded status values, the transcript pair, the index row and the presence lock; 38 tests, five recorded behaviours each shown to fail when removed; the fork and `agy` modules 229 passed; sampled suite 2,742 passed. **T5.3** (`16a2d2add`, `b75b94e56`): `native_store_agy.py` with the home, the status filter run by `pipe-pane`, the status reader, the one read-only index reader, the lock read, the check before a headless run and the transcript's facts; 96 tests, 18 loosenings each caught; sampled suite 2,747 passed; the filter also run under a real tmux server. **Rulings (coordinator):** (1) the turn end on a `finish` call is built on the call shape measured in L3's own seven transcripts (17 calls: `name` and `args`, no id, the result the following `MODEL` `GENERIC` row); the implementer had stopped there because neither document gave the shape, and the coordinator first ruled the branch out and then reversed that on the design's count of 114 such turns. (2) "Holds a `USER_INPUT` row" is read as anywhere in the transcript. (3) The moved fork function of the stand-in keeps its complexity of 26: it moved unchanged out of a string, and it is fixture code. (4) What the stand-in invents where L3 recorded nothing (the unknown state's value, the row during a question reading running, the trust dialog after the first statuses) stands until stage C shows otherwise. |
| 2026-12-02 | **T5.2, T5.5 and T5.6 built on `interactive/t5`** (not on `main`). **T5.2 and T5.5** (`26d6b90fa` the kit, `b89e6ef7f`): the `agy` launch row, its reasons, the reader and the four additions to the seam, each answered with nothing by Claude's and Codex's readers; 45 turn tests, 13 mutations of the rule each caught; the ten modules 952 passed; sampled suite 2,769 passed. The runtime sends the client no key; every test in which the test itself typed nothing asserts it from the stand-in's log. **Rulings on the implementer's three stops** (`9cb9bff5c`): (1) a replaced index is read correctly only when its log files are replaced with it; the stand-in models that, and a replacement under another database's log may read the old row, a stated limit, since the index can only keep a turn open; (2) a transcript compacted to a checkpoint ends a turn when the rows after the checkpoint end one the ordinary way and the reader has already seen the task's input, as its own fact `ends_after_checkpoint`; (3) the CLI's version is recorded in `interactive-turn.json` only. Tests added for two conversations held at the claim, a claimed client that drops its lock, and a conversation that existed before the start. **T5.6** (`a8e75e240`), tests only: T1's process, operator and record cases for an `agy` call, eleven groups each shown to fail under the mutation of the code it pins; no production defect found. Twelve modules 998 passed; sampled suite 2,774 passed; the `agy` tests 8 runs under load, 7 clean and one run with 1 failure of 259 that was not identified (the review is asked to find it). **Observed, for T5.8:** after a timeout in the stand-in's `daemon` mode the client's group, server and status filter are gone and the daemon's child lives on carrying the attempt's result locator; `resume` does not refuse beside it, because the refusal covers an attempt still pending, not one that has failed. That is the same for Claude and Codex. Ruling: unchanged for now; stage C records what a real client leaves, and T5.8 is built only if it leaves something. **Not merged:** the `agy` row would make trusted directories' two-turn `agy` calls interactive under `--chat` before any built turn has run against the real CLI, so `interactive/t5` stays off `main` until stage C. Stage C is not approved: `agy usage` read 0% of the weekly Gemini limit on 2026-12-02 (reset 2026-12-08), so its calls would draw the owner's credits; it waits for the owner's word or the reset. |
| 2026-12-02 | **Independent review of the `agy` client (T5.1 to T5.6) and its revision.** Review (Opus 5.5 high, a reviewer distinct from the implementers, read-only, 22 mutants: 20 killed, one equivalent, one exposing a missing test): ready for the live check after three changes. The end rule matches AG3 condition by condition and no early end was found beyond the stated forging limit; Claude's and Codex's paths unchanged; no path sends a key to the `agy` pane. **Accepted and applied** (`bfe952edc`): F1 a claimed conversation counts as taken once the client has ended (before, a client that exited between the claim and the transcript's input row let the task run a second time headless; reproduced); F2 the check before a headless run reads the transcript first and fails closed (`interactive_store_unreadable`) on an index row or a listing it cannot read (before, a locked index read as not taken; reproduced); F3 the status filter runs as `python -P -m ...` and `#` is escaped for tmux (a working directory holding another checkout ran that checkout's filter and no status arrived; reproduced); F4 the trust dialog ends the turn through the shared hang-up, by a fifth question of the reader, `refused()`, answered false by Claude's and Codex's readers (the reader's own `kill-pane` made the hang-up skip its grace, the cause of the one unidentified test failure); F5 a status sequence after an oversized one in the same read is found. Also: the version probe before the reservation; a status line that is not JSON read as an unknown status; a test for `/fork` then a return while attached; a stand-in mode with the transcript and index rows late as the live steps saw them. **Recorded as limits:** before a claim, model output that quotes the trust sentence can end the pane (the attempt fails, nothing runs twice); a transcript rewritten in place past the cursor. **Checks:** the `agy` tests ten runs under load, 280 passed each; the trust tests 30 of 30; twelve modules 1,014 passed with 2 hang-up timing failures that passed alone; sampled suite 2,780 passed. |
| 2026-12-02 | **L3-`agy` stage C: approved before the first launch**, on `bfe952edc` (the code of T5.1 to T5.6 with the review's revision). The owner, told that stage C would draw credits while the weekly Gemini limit read 0%, answered "spend ok" (2026-12-02). `agy usage` read by the coordinator before this row: Gemini models 96% of the weekly limit and 90% of the five-hour limit remaining (reset shown as 2026-12-10), so the calls are expected to fall inside the allowance; `agy --version` 1.5.22. **Caps:** runs C1 and C2 as written and C3 only after an infrastructure failure of one of them: at most 9 `agy` launches, 16 model turns and 400,000 tokens (input plus cache read plus output), `gemini-4-hydrogen` at `low`, the owner's Google login, no API key; a run whose result does not validate is interrupted when its correction launch starts; a refusal for a usage limit ends the check unanswered. No key is ever sent to a trust dialog or to any screen the steps do not name; only conversations the check creates are touched, and they are removed afterwards by `agy conversations clean` with their ids after a dry run. Approved by the coordinating session; the check agent's brief names this row. |
| 2026-12-02 | **L3-`agy` stage C run: both runs committed, no terminal answer; T5.8 is not built; T5 goes on to its documents and merges.** On `089690036` (code as of `bfe952edc`), `agy` 1.5.22 before and after, `gemini-4-hydrogen` at `low`. **Spend:** 4 launches of 9 (each run its TUI and its contract launch; C3 not needed), 11 model turns of 16, 206,239 tokens of 400,000; `agy usage` read 98% of the weekly Gemini limit before and 97% after; no usage limit, no trust question, no correction launch. **C1, unattended** (committed the code word in 1:05): the status stayed `working` through the reply, the 34.5 s in which the transcript ended on a reply with a subagent outstanding, and the subagent's report turn; the rule's conditions first held together after that turn and the pane was gone 3.98 s later (E18). With a daemon (`sleep 100000`) running throughout, the status read `done` and the index idle and fully idle, and the rule ended the turn (E21). The daemon ran as the CLI's child in a session of its own, with a terminal, carrying the attempt's result locator; half a second after the hang-up the CLI and the daemon were both gone, and 30 s later nothing of the check was alive and nothing carried the locator (E22: nothing is left, so **T5.8 is not built**). The contract launch resumed the claimed conversation and committed the word (E10). **C2, held by a read-write client** (committed in 1:56): a line typed during a tool call became a turn of its own after the reply, with the status `working` throughout because the CLI had moved the command to the background (E7: under the 3 s window here, but with no `done` between the turns, so not a clean measurement of the gap); nothing ended while the client was attached; after an Esc in a turn the running tool row read `CANCELED` at once and the status `idle`, neither `done` nor `working` (E13); a key typed after a `done` turned the status `idle`, deleting it wrote nothing, the status stayed `idle` for 30 s, and the rule ended the turn about 3 s after the detach (E23 holds: the rule as built stands); the attached terminal received no status sequence. **Records:** `interactive.json` with `cli` `agy` and no `session_id`; `interactive-turn.json` with `ended` `idle`, the claimed conversation's id equal to the contract launch's, `typed` 0 and 3 against no line and three lines submitted, `peer` 0, the model, the last status, the index row idle and fully idle, and the version; `session.jsonl` byte-equal to `transcript_full.jsonl` at the hang-up, mode 0600; `interactive-status.jsonl` one line a sequence (in C1 the start's `blocked` for sign-in was written before the pipe attached and is missing; the rule does not need it); no stalled-rule notice; `usage.json` `complete: false`. **Against the stand-in:** the lock came first, the transcript pair existed empty at the claim and the input row about 0.5 s later, as the `late_rows` mode models; no compaction and no index replacement seen. New: the CLI moves a foreground command to the background after about 3 s, and its end starts a turn. **Stated limit from E13 (coordinator):** a turn interrupted with Esc never reaches `done`, and its transcript ends on a `CANCELED` row, so the call stays open until a further line's turn ends or the timeout; the guide says so (T5.7). **Left in the owner's store:** the two conversations and the subagent's removed with `agy conversations clean` after a dry run that listed those three and nothing else; three `brain` directories, 3 lines in `history.jsonl` and 5 log files remain. Evidence, untracked: `.tmp/agy-interactive-l3-2026-12-02/stage-c/` of the main checkout. |
| 2026-12-03 | **T5.7 written; a stand-in race found and fixed; the start check waits for a busy index; T5 merges to `main`.** The documents (`0b0511c43` to `03200a95b`): the four specs, the capability matrix, the two guides, the README, the index and the design's status and *Live* facts from stage C, following the code where the task row or the design differed (no platform check exists, so off Linux an `agy` attempt fails once its client has started, a stated limit; the version is in `interactive-turn.json`; five additions to the seam; `resume` refuses beside a survivor of a pending attempt, not of a failed one). **A test that failed under load** (`the stand-in lives`, the same message the review's F4 named): reproduced by the coordinator with 12 concurrent runs (2 failures of 36) and traced by the implementer with evidence to the stand-in, not the product: the pane's close made the stand-in start its exit, and the hang-up's SIGHUP, a fraction of a millisecond later, raised a second exit inside its cleanup, so its end row was never written; in the failing runs the hang-up took about 0.1 s with the cleanup proved and no signal escalation. Fixed in `fake_agy.py` (`e41a6d8f3`); 72 of 72 and 96 of 96 concurrent runs clean afterwards. **The start check** (`1e1cf3f26`), a ruling on what the same loop exposed: the check of the index's columns before the start tries a failed read again for up to one second, since several `agy` items of one map start together and one holding the index for a moment sent a sibling to its non-interactive launch with a false reason; a missing index or column still answers at once; the reason's sentence now names all three cases. **Merge checks on `1e1cf3f26`:** the twelve interactive, `agy`, dashboard and report modules 1,219 passed; sampled suite 2,787 passed; the map test 96 of 96 under 16 concurrent runs. The coordinator read the production diffs of T5.5 and of the review's revision. **Not built:** T5.4 (the typed exit) and T5.8 (nothing was left by a real client). **Open, for the owner:** the trust option (the client refuses an untrusted directory; passing session-only trust where the directory holds no `.agents/` is not built); whether an attached person should hold the start grace. The whole suite for the finished line follows the merge. |
| 2026-12-03 | **The whole suite for the finished T5 line.** On a clean checkout of `main` at `687703357`, 16 workers: 27,887 passed, 1,021 skipped, none failed, in 19 minutes 53 seconds. |
| 2026-12-03 | **Owner's answers; two changes selected; one more Codex live call approved.** The coordinator listed what was left for the owner: the Codex sign-in, the `agy` trust option, whether an attached person should hold the start grace, and `--chat` in the paper repository's launch scripts. The owner (2026-12-03): "codex login done. select agy trust use yolo mode. 3 you deciede. 6 add --chat yes". **Trust (the design's open decision 1), decided by the owner.** The coordinator reads "yolo mode" as option (b): the session-only trust setting for the launch directory is passed always, so the TUI shows no dialog and nothing is written to the owner's settings; a workspace's `.agents/hooks.json` and project agents are then loaded in the TUI without a question, which the owner accepts. The `agy` fork step's TUI is aligned in the same change (it passed nothing and refused the dialog). The refusal stays as the behaviour when a dialog is shown all the same. **The start grace, decided by the coordinator on the owner's word.** A read-write client attached to the pane holds the start grace as it holds the end of a turn: while it is attached the client is not ended as not taken, and when it is released the grace starts again, by the rule the quiet window already follows. A dialog the runtime refuses (`refused()`) still ends the turn at once. This is for all three CLIs. *What it makes harder:* a person who attaches to a client stuck at a dialog and walks away holds the call until its timeout, or for ever where the call has none; that is what a hold is. **`--chat` in the paper repository's five launch scripts:** added by the coordinator, outside this repository. **L1-Codex, one further call, approved before its launch:** the items stage 2 left unverified (4, 5 and 10), as call 2 was written, with the corrected key sequence and a plainer task, on `main`'s code: at most 2 calls (1 plus 1 only after an infrastructure failure) and 6 provider launches of `gpt-6-luna` at `low` through the Codex CLI's ChatGPT login, priced ceiling USD 0.20. `codex login status` read "Logged in using ChatGPT" before this row. |
| 2026-12-03 | **L1-Codex, the further call: items 4, 5 and 10 answered, none terminal.** On `main` at `d8f19097f`, `codex-cli` 0.172.0, ChatGPT login, `gpt-6-luna` at `low`: 1 call of 2, 2 launches of 6, priced about USD 0.003 of 0.20; no usage limit; no sign-in screen (the rollout was claimed at 3.2 s). Held by a read-write client from 1.8 s to 68.3 s; the client was gone 3.8 s after the release; the contract launch resumed the claimed session, appended to the same rollout and committed the word. **Item 5, typing, as N5 has it:** a line typed during a turn became a further `UserMessage` item of that turn; a line typed after an end wrote `thread_settings_applied` and `task_started` and then its `UserMessage`; Esc gave `turn_aborted`, which counts as an end; the record's `typed` read 3 for three lines submitted. **Item 10:** the agent's commands carry the result locator, naming this attempt's result file; each ran as a child of the pane's `codex`, in a session and process group of its own, with no terminal. **Item 4, in part:** a command still running after an interrupted turn (a `sleep 30`) wrote no line and started no turn for the 11 s it was watched, and was gone in the same sample as the client at the hang-up; a command started with `&` was again never seen after its tool call, and its file never appeared. Whether a command's finishing starts a turn was not seen. **Still covered by stand-ins only:** sub-agent threads; a goal's turns; `codex queue`; a home from `CODEX_HOME`. Evidence, untracked: `.tmp/codex-interactive-l1-2026-12-02/extra/` of the main checkout. The specs' and the matrix's "Verified" passages are corrected in the consistency pass of this date. |
