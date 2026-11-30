# Interactive Provider Calls: Implementation Plan

**Status: Plan, revised after its review; not started.** Nothing is built and no live check is
approved. This plan orders the prerequisites of the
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
| **T1** Claude client | **Under `run --chat`, attach to its TUI while it works.** The Chat tab and `report` show `tmux -S … attach -r` to watch and `tmux -S … attach` to type. While a person is attached to type, the call waits for them. When the agent stops and nobody holds it, the client closes and the contract turn runs headless in the same session. The result commits as without the flag, and the attempt keeps a copy of the session (`session.jsonl`) and a record of what was typed. Each call prints one line saying whether it runs interactive and why not. A dialog at start makes the call run headless, with a reason. Usage is marked incomplete: a run with an interactive attempt cannot be resumed under a cap, and under `--max-cost-usd` calls run headless | Headless, as today; the line gives the reason | Unchanged |
| **T2** browser link (owner decision 6) | Under `dashboard --terminal`, the Chat tab's live row links to the TUI in a browser tab | Unchanged | Unchanged |
| **T3** Codex client | Unchanged | **The same as T1, for Codex** | Unchanged |
| **T4** the rest | `activity.txt` shows each line typed in the terminal; if L2 requires it, usage includes the task turn | The same | Unchanged |
| **T5** `agy` (owner decision 3, after L3) | Unchanged | Unchanged | Its TUI, as in T1 |
| **T6** migration | The three workflows run their calls this way when launched with `--chat` | The same | `agy` calls stay headless unless T5 is built |

Not delivered by any tranche:

- the contract typed into the client (owner decision 1);
- messages to an interactive call through `orchestrator message` or the message box (owner
  decision 5);
- interactive composed (one-turn) calls and interactive agent turns;
- a live rendering of the task turn's text in `activity.txt` (the pane is the live view);
- a task over tmux's limit of about 16 KiB, which runs headless.

**Goal:** a person can watch, and type into, the agent of a live two-turn call of the owner's
workflows, and the workflow still receives its typed result.

**Approach:** L0 first, then six tranches, each mergeable alone. They reuse the interactive
adapter, the native-store module and two-turn's launches. There is one new production module,
`orchestrator/workflow/evaluated/interactive_turns.py`, which holds the task turn that replaces
two-turn's first launch. Everything else extends existing code:

- the adapter: a start without a turn queue, and `hang_up`;
- `native_store.py`: the end rules and the claim;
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
| L0, the zero-turn launch check | Not approved | Comes first. T1.5's start grace and T3's command depend on what it shows |
| T1.0's replay with no false ends other than those the design names and counts | Not run as a task; the design agent's runs found 516 without the pairing rule and 21 with it, all of named kinds ([ledger](#ledger)) | The reader (T1.4) and L1-Claude |
| L1-Claude, with L2 inside it | Not approved | T1.6 to T1.9, which run after it; T4's metering |
| L1-Codex | Not approved | Before the owner relies on T3 |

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

### L0 first

[L0](#gated-live-checks) runs before any tranche, once approved. It makes no model turn, and its
result goes into the ledger. Its findings can change T1.5 (the start grace and the reasons) and
T3.2 (the Codex command). If a finding changes a contract, that contract returns to the design
before the task is built.

### T1: The Claude client (design N1 to N12, Claude rows)

**Goal.** Under `run --chat`, a two-turn call of `claude_unrestricted_workspace` runs its task turn
in a stand-in Claude TUI, in a private tmux server. Then:

- The inverted end rule fires, unless a read-write client holds the turn.
- The client is hung up, its session is copied and its turn recorded.
- Two-turn's launches 2 and 3 resume the pinned session.

A person can attach, and processes, resume, the cap and the environment behave as N11 and N12
state. Every other call is unchanged.

**Order.**

1. T1.0 runs first and gates T1.4.
2. T1.1 to T1.3 can run in parallel with it.
3. T1.4, then T1.5.
4. L1-Claude runs on the commit that completes T1.4 and T1.5, once T1.0 passes.
5. Then T1.6 to T1.9.

**Files.**

- New:
  - `tests/fixtures/providers/fake_interactive_claude.py`;
  - `orchestrator/workflow/evaluated/interactive_turns.py`;
  - `tests/test_workflow_evaluated_interactive_turn.py`;
  - a replay script under `scripts/experiments/`, which writes nothing.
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
  `tests/test_provider_native_store.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T1.0 | **The replay, before the reader is built** (zero spend). The [procedure](#the-replay-t10) is below. It replays N5's inverted rule and pairing rule, with the allowlist it rebuilds, over every local transcript of the installed `claude` version with an interactive row. It prints counts only and records them in the ledger. It passes when there are no false ends other than those N5 names and counts | The script's own check on synthesized transcripts: it counts a false end, a person's reopening, an allowlisted row, and an end marker that background work holds open correctly | synthesized transcripts | the script's `--self-check` |
| T1.1 | **`fake_interactive_claude.py`, a Claude-shaped TUI.**<br>Arguments: it takes `--session-id <uuid>` and its last argument as the first prompt, records its argv in the kit, and prints a ready line.<br>Store: it writes `<CLAUDE_CONFIG_DIR>/projects/<dir>/<uuid>.jsonl` one line at a time. Each turn is a submitted `user` row, then assistant rows (one per content block, with equal `message.usage` and a `message.model`, `stop_reason` `end_turn` on the last), then allowlisted rows (`last-prompt`, `mode`, `api-request`), then `system`/`turn_duration`. It also writes `<CLAUDE_CONFIG_DIR>/sessions/<pid>.json` with `pid`, `sessionId` and `status`.<br>Terminal: each line typed into its terminal is a further turn. It stays alive until SIGHUP, then exits 0.<br>The kit's `claude` stand-in branches on `-p`: without it, it runs this TUI; with it, it keeps the kit's stream behavior, whose stream names the resumed id.<br>Modes (kit plan):<br>• `ok`; `block` (the first turn waits for `Kit.release`)<br>• `dialog` (prints a question and writes no store until a line is typed)<br>• `exit_unstarted` (exits 1 before writing any store)<br>• `interrupt` (an interrupt marker, no `turn_duration`)<br>• `meta_turn` (one second after its `turn_duration`, an `isMeta` user row and a `queue-operation` row start a turn whose assistant rows come 5 s or more later)<br>• `notify` (a `<task-notification>` turn 1 s after the end)<br>• `background` (a first `turn_duration` with `pendingBackgroundAgentCount` 1, then the agent's turn and a second with 0)<br>• `background_shell` (a turn's tool result row carries `toolUseResult.backgroundTaskId`, its `turn_duration` has nothing pending, and 5 s later an `enqueue` row and a `<task-notification>` row with that id and a `<status>` start a turn with a second `turn_duration`)<br>• `background_silent` (the same start, and no report ever)<br>• `unknown_kind` (a row of a kind on no list after its end)<br>• `switch` (on a typed `/clear`, a new session id in its registry file and a new transcript)<br>• `exit_early` (exits 3 before any `turn_duration`)<br>• `ignore_hup` (ignores SIGHUP)<br>• `torn` (writes its last line in two parts, a second apart) | Driven in a real private tmux server by a test, with no orchestrator, each mode shows in the store and registry files. Its row keys equal the design's *Store* shapes | itself | `tests/test_stand_in_kit.py -k interactive` |
| T1.2 | **The adapter (N7).** `InteractiveMemberInvocation` accepts a start with no declared turn queue, and `offer` and `offer_close` then refuse with a typed code. `hang_up(handle, grace, deadline)` sends `kill-pane`, waits for `group_empty` up to `grace`, then runs the existing cleanup, and returns the same proof type as `abort`. Phased delivery's paths do not change | An `offer` without a queue refuses. `hang_up` ends the CLI child of the `sh -c` wrapper within the grace, and an `ignore_hup` child by the cleanup; the server is absent in both cases and no exit-status file is read. A read-write client attached during `hang_up` does not stop the cleanup. The phased adapter and recovery tests pass unchanged | `fake_interactive_claude.py`; a `sh` pane command | `tests/test_provider_interactive_terminal.py tests/test_provider_interactive_terminal_recovery.py` |
| T1.3 | **The command table and the environment (N3, N11).** `INTERACTIVE_LAUNCH` in `registry.py` has one row, `claude_unrestricted_workspace`. `ProviderRegistry.interactive_call(name)` returns the row for a built-in and `None` otherwise, as M1 does. `prepare_interactive_invocation` removes the template's `env_unset`, and the exact names of `SESSION_UNSET` (`dashboard/terminal.py`) other than the result locator; no prefix is stripped | The argv for model `m`, effort `e` and id `u` equals the table with those values. A template a workflow registers under the name gets `None`. The invocation's environment holds no `env_unset` name and no name of `SESSION_UNSET` but the locator, while the parent's has them. Another `CLAUDE_CODE_` variable passes through. Template data and the program digest are unchanged | none | `tests/test_provider_execution.py -k interactive`, `tests/test_provider_agy.py -k env` |
| T1.4 | **The Claude reader (N5, N6)** in `native_store.py`, after T1.0 passes.<br>Reading: complete lines from a byte cursor; a torn last line is never parsed. The store home comes from the call's environment (`CLAUDE_CONFIG_DIR`, else `~/.claude` of its `HOME`).<br>The rule is inverted: ended only on `turn_duration` with nothing pending, or on an interrupt marker. Any later `user` row, `assistant`, `queue-operation`, `scheduled_task_fire` or unknown kind reopens. The allowlist is T1.0's constant.<br>Pairing: an end marker counts only when every background start before it (`toolUseResult` with `backgroundTaskId`, with `status` `async_launched` and `agentId`, or with `taskId`) has its report before it (a `<task-notification>` row naming the id in `<task-id>` with a `<status>`, or a `TaskStop` call naming it).<br>It also counts typed lines (N9's exclusions) and lists the models the assistant rows name.<br>Registry check: the file of `<home>/sessions/` whose `pid` is in a given process group, and its `sessionId` | Over synthesized files:<br>• each end marker ends; pending 1 does not, 0 does<br>• each kind of background start holds the end until its report or its `TaskStop`; a notification without `<status>` does not release it; a report naming another id does not<br>• each reopening kind reopens, an `isMeta` row included; each allowlisted kind does not; an unknown kind does<br>• a torn line is not read until complete; a line that is not JSON raises `NativeStoreError`<br>• a missing file reports `missing`<br>• a home set only in the orchestrator's own environment is not used<br>• the typed count excludes meta, sidechain, compact-summary, task-notification and interrupt rows<br>• a registry `sessionId` other than the pinned one reports `switched` | synthesized fixtures | `tests/test_provider_native_store.py -k interactive` |
| T1.5 | **The task turn** in `interactive_turns.py`. `launch_two_turn` calls it in place of its first launch when `chat` is set. Under `--chat` every two-turn call prints its one console line (N1).<br>The call runs headless, with its reason, when:<br>• the run has a cap, or the template has no row<br>• `T1` begins with `-`<br>• the tmux command it would send is 16,000 bytes or more<br>Otherwise:<br>• Start: write `interactive.json`, pin the id, start the client, add the attach line to `activity.txt`.<br>• Wait: poll the rule every 0.5 s with the 3-second window. The hold is on while `tmux list-clients -F '#{client_readonly}'` shows a 0; when it starts, a `display-message` notice goes to that client and an `activity.txt` line is written. Also watch the 60-second start grace, the deadline and the client's exit.<br>• A client that exits with no store file, or an expired grace, gives the headless run with `interactive_task_not_taken`.<br>• End: `hang_up` with 5 s, then return the id to launches 2 and 3.<br>Failures: `interactive_client_exited`, `interactive_store_unreadable`, `provider_timeout`.<br>`usage.json` is `complete: false` | Through `python -m orchestrator run --chat`, with the kit and one two-turn Claude call:<br>• the committed value, `prompt.txt` and the program digest equal a run without the flag<br>• the console prints one line per call with its code<br>• the interactive argv carries the pinned id and `T1`; launches 2 and 3 carry `--resume <id>` and the contract<br>• `dialog` and `exit_unstarted` give the headless run with `interactive_task_not_taken`, their client gone<br>• `meta_turn`, `notify`, `background` and `background_shell` wait for the later end<br>• `unknown_kind` and `background_silent` wait until their timeout<br>• a read-write client attached through `tmux attach` in a pty holds the turn until it detaches, and a read-only one does not<br>• `exit_early` fails `interactive_client_exited`<br>• a 2-second timeout over `block` fails `provider_timeout` with no process of the attempt left<br>• a task over the limit runs headless with `interactive_task_too_long`<br>• `--max-cost-usd` gives `interactive_capped_run`<br>• after one interactive attempt, `resume --max-cost-usd` of the run refuses `spend_cap_unmetered` (cause `attempt_unmetered`), and `report` prints the step's usage with `≥` and `cost_usd unknown`<br>• the Codex and `agy` items of a map launch as today | the kit with `fake_interactive_claude.py` | `tests/test_workflow_evaluated_interactive_turn.py -k "launch or headless or hold or timeout or cap"` |
| T1.6 | **Processes (N11).** The client's process group is registered with the run's live calls, and the wait loop polls the registration's `cancellation_requested`: the first signal hangs the client up and ends its server. The third signal SIGKILLs the group and the tmux server whose pid `server.json` records. A run killed by SIGKILL leaves the client and the server alive. `resume` and `invalidate` then refuse with `resume_attempt_process_alive`, and the message adds the attach line and the `kill-server` command built from `interactive.json` | • Ctrl-C (the kit's `interrupt` mode, in a serial call and in a map call) exits 130 with one `resume` line, and leaves no process carrying the locator and no tmux server.<br>• Three signals in a row leave no tmux server of the run and no process with the locator in its environment.<br>• After SIGKILL of the run, `call_processes` lists the client and the server, and `resume` and `invalidate` refuse with that message.<br>• After the printed `kill-server`, `resume` reruns the call with the next ordinal and commits.<br>• A forged `interactive.json` gives no command in the message | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "signal or kill or resume"`, `tests/test_resume_live_attempt.py` |
| T1.7 | **The operator (N10).** The Chat tab's live row gets the reason `interactive`, the watch and type lines (built only from a reservation `from_dict` accepts) and its state (running, held, ended). `report`'s "In Flight" entry prints the type line. `orchestrator message` refuses `no_open_input`. An ended row keeps its continue command. A line sent with `tmux send-keys` into the `block` client during its turn is a further turn, and the run waits for it. A `/clear` typed into a `switch` client fails the attempt with `interactive_session_switched` | Each assertion is read by code and argv. A forged reservation token shows no line. For a run without interactive rows, the headers and the other tabs are byte-identical to before. The typed turn delays the contract launch until its own end. The switched attempt is not resumed | the kit; `tmux send-keys` from the test | `tests/test_dashboard_chat_tab.py -k interactive`, `tests/test_workflow_evaluated_interactive_turn.py -k "typed or switch"` |
| T1.8 | **The record (N9).** At hang-up: `session.jsonl`, a byte copy of the transcript, created exclusively with mode 0600 and labelled as unmasked provider content wherever it is linked; and `interactive-turn.json` (session id, how the turn ended, `typed`, `models`, whether the registry check ran). `report` prints `typed in the terminal: <n> (attempt <k>)` for a row whose count is above 0, and its JSON form carries the count. A run without interactive rows reports byte-identically | Each ending (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`, `session_switched`) writes its value. The copy equals the store file at hang-up and has mode 0600. A model switched by the stand-in shows in `models`. The report line appears only with a count above 0 | the kit | `tests/test_cli_report_command.py -k interactive`, `tests/test_workflow_evaluated_interactive_turn.py -k record` |
| T1.9 | **The documents.**<br>• `specs/providers.md`: the subsection and the open-input sentence<br>• `specs/cli.md`: `--chat`'s line and reasons, the P2 message, the tab, `report`, the cap's refusal<br>• `specs/state.md`: the three files<br>• `specs/security.md`: the private server, the environment, the task in the process list, `session.jsonl`<br>• a capability matrix row ("Claude only; stand-ins and real tmux; L1 result")<br>• the drafting guide's two-turn recipe (a pointer and the advice to set `:timeout-sec`)<br>• the monitoring guide's attach lines | The end-to-end check below; `scripts/check_doc_links.py` on each changed file | the kit | none of its own |

**Decisions the tasks take as given.**

- The idle window is 3 s, the start grace 60 s, the poll 0.5 s, the hang-up grace 5 s and the tmux
  command limit 16,000 bytes. They are constants, not options (design N4, N5, N7). A test may pass
  shorter durations to the function, as Chat T2.3 passes a short quiet period.
- `interactive.json` is written before the adapter's first backend action, as phased delivery
  writes its receipt. Its reservation is the one the adapter is given.
- When a call runs headless for a reason, its launch 1 is two-turn's own, unchanged.

**What T1 makes harder.**

- A run with an interactive attempt cannot be resumed under a cap.
- A survivor of a killed run blocks `resume` until the owner stops it.
- A task turn whose background work never reports holds the call until its timeout, and the call
  fails (design N5).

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

#### The Replay (T1.0)

A script in `scripts/experiments/`, run by the implementer with the owner's local files. It makes
no provider call and writes nothing but its printed counts:

1. **Select the files.** Take every `<home>/projects/*/*.jsonl` that holds a row with `entrypoint`
   `cli` and the installed `claude` version, reading whole files. Print the number of files and of
   rows. The files also hold rows of older versions, and every row is replayed.
2. **Classify each row** as one of three:
   - an *end marker*: `turn_duration` with `pendingBackgroundAgentCount` absent or 0, or an
     interrupt marker;
   - a *turn kind*: every `user` row, every `assistant` row, `queue-operation`,
     `scheduled_task_fire`, and any `system` row whose subtype is not on the allowlist;
   - a *candidate allowlisted kind*: any other kind.

   Also mark each background start and each report, as N5's pairing rule defines them.
3. **Build the allowlist.** For each end marker, collect the kinds between it and the next row of a
   turn kind. Print each kind with its count. The allowlist is those kinds; the reader takes it as
   a constant.
4. **Replay the rule** with the 3-second window. An end marker with a start before it whose report
   is not before it is *held*; print the held markers, split by whether the work reports later in
   the file, with the delay. For every other end marker, take the next row of a turn kind (R) and
   the gap. R is a *person's reopening* when the first user row from R on has `turnOrigin`
   `human`, or begins with `<command-name>` or `<local-command-caveat>` (a slash command).
   Otherwise it is *self-started*.
5. **Count false ends.** A *false end* is a self-started R whose gap is 3 seconds or more, or whose
   time is unknown. The rule would have ended the turn before the session went on by itself. Print:
   - the ends, the held markers and the person's reopenings;
   - the self-started reopenings under 3 seconds;
   - the false ends by kind and gap bucket (3 to 60 s, 60 s or more, unknown). The kind is the
     first user row's `turnOrigin`; a compact summary (`isCompactSummary`); a report of work the
     rule had already seen report or stop; or, for a row with none of these, its row kind;
   - the gaps of all self-started reopenings, for the quiet window (design
     [Not Established](../design/provider_interactive_calls.md#not-established)).
6. **Pass or fail.** It passes when there are no false ends other than those the design names
   and counts. N5 names three kinds: a message from another session (`turnOrigin` `peer`), a
   compaction, and a repeated report. A false end of any other kind fails the replay. The counts
   go into the ledger beside N5's, with the commit, the version and the number of files.
7. **Self-check.** The script's `--self-check` runs steps 2 to 5 on synthesized transcripts with a
   known answer.

The design agent's runs of this procedure over the 20 local transcripts are in the
[ledger](#ledger): 516 false ends without the pairing rule, 21 with it, all of the three named
kinds.

### T2: A browser link to a live interactive pane (owner decision 6)

**Goal.** Under `dashboard --terminal`, the Chat tab's live interactive row links to a browser
terminal attached read-write to its pane. That client holds the turn as any read-write client does.

**Prerequisites.** T1 merged, L1-Claude passed, and the owner's decision. Chat T6 is on `main`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T2.1 | The wrapper resolves, for a live interactive row, `tmux -S <socket> attach -t <session>:provider-interactive` from `interactive.json`, only for a reservation `from_dict` accepts. `TMUX` is unset so that the attach is not refused as nested. The X rules on requests hold: no request chooses a command, a socket or a flag | A forged reservation, an ended row and a missing socket give no command. The resolved argv equals the attach line the tab prints. The attached browser client holds the turn | the kit; the real `ttyd` and tmux where installed (skipped otherwise) | `tests/test_dashboard_terminal.py -k interactive` |
| T2.2 | The tab's link above the attach lines for such a row (X5 gains one row kind), and the documents | The link appears only under `--terminal` and only for live interactive rows. Without the flag, no page differs | the kit | `tests/test_dashboard_chat_tab.py -k "interactive and terminal"` |
| T2.3 | A check in a browser by the owner, as Chat T6.7: open the link, type to the agent, close the tab, and see the call go on | The owner's account in the ledger | the stand-in TUI | none |

### T3: The Codex client (design N3, N5, N6, Codex rows)

**Goal.** The same as T1 for `codex_unrestricted_workspace` and
`codex_gpt55_unrestricted_workspace`.

**Prerequisites.** T1 merged; L0's Codex result in the ledger. L1-Codex runs on T3's commit that
completes T3.3 and T3.4.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T3.1 | **`fake_interactive_codex.py`, a Codex TUI.**<br>Store: it writes `<CODEX_HOME>/sessions/YYYY/MM/DD/rollout-<time>-<uuid>.jsonl`. First `session_meta` (`id`, `cwd`, `timestamp`) and two injected user-role `response_item` messages; then, per turn, `task_started`, the `UserMessage` item, `token_count` with a cumulative `total_token_usage`, and `task_complete`; then `thread_settings_applied`.<br>Terminal: lines typed into its terminal join the running turn as further `UserMessage` items, or start a turn when it is idle.<br>Modes: `ok`, `block`, `abort` (a `turn_aborted`), `exit_unstarted`, `exit_early`, `ignore_hup`, `unknown_kind`, and `twin` (two processes with the same prompt and directory) | As T1.1, against the design's *Store* shapes | itself | `tests/test_stand_in_kit.py -k interactive_codex` |
| T3.2 | The table's two Codex rows (N3), with L0's answer applied | As T1.3 for the two names. `--no-daemon` and the effort config are present. The built-in `codex` template's phased capability (`interactive_session_support`) is unchanged | none | `tests/test_provider_execution.py -k interactive` |
| T3.3 | **The Codex rule and the claim (N5, N6).**<br>Rule: ended when the last turn event is `task_complete` or `turn_aborted` of the open `turn_id`; reopened by any later `task_started`, `response_item` or `event_msg` but `thread_settings_applied`; an unknown type keeps it open. It reuses `_codex_events`.<br>Claim: a new rollout whose `session_meta.cwd` is the launch directory, whose first `UserMessage` `item_completed` equals `T1` (whitespace ignored; injected user-role items skipped), and whose id equals the file name's. The claim is held under a run-wide lock from start to claim.<br>The store home is the call's `CODEX_HOME`, else `~/.codex` | • Each rule over synthesized rollouts, including the injected items and a mid-turn `UserMessage`.<br>• No match within the grace gives `missing`; two matches give `interactive_session_ambiguous`.<br>• A rollout of another directory or text is never claimed | synthesized fixtures | `tests/test_provider_native_store.py -k interactive_codex` |
| T3.4 | Wiring and the end-to-end path for Codex: T1.5 to T1.8's tests repeated for a Codex call (the record copies the rollout). Also a parallel map of two Codex items with `:workspace` (two terminals, two claims), and the `twin` case | As T1.5 to T1.8, for Codex | the kit with `fake_interactive_codex.py` | `tests/test_workflow_evaluated_interactive_turn.py -k codex` |
| T3.5 | The documents: the Codex rows in the specs and the capability matrix ("L1-Codex result") | T1's end-to-end check with a Codex call | the kit | none of its own |

### T4: The rest (design N9, N12)

**Prerequisites.** T1, and T3 for the Codex half. T4.2 needs L2's answer.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T4.1 | Typed lines in the stream. When the end rule's poller sees a line a person submitted (N9's count), it appends `Operator (terminal): <text>` to `activity.txt`, sanitized as assistant text is | A line typed with `send-keys` shows once, in order. A task notification, a meta row and an injected Codex item show none | the T1 and T3 stand-ins | `tests/test_workflow_evaluated_interactive_turn.py -k typed_activity` |
| T4.2 | After L2:<br>• If the resumed launch's usage includes the task turn, `complete` follows the launches, the cap admits interactive calls (lifting `interactive_capped_run`), and a later capped resume is no longer refused for them.<br>• If not, the task turn's usage is read from `session.jsonl` and becomes the merge's first row (Claude: `message.usage` once per `message.id`; Codex: the last `total_token_usage` before the contract launch). The cap stays off for interactive calls until the owner decides | The branch L2 selects, over fixtures: the merged figures, `complete`, and the cap's admission | fixtures | `tests/test_workflow_evaluated_report_usage.py -k interactive` |
| T4.3 | The documents: the specs' records and usage rule, and the capability matrix row | T1's end-to-end check | the kit | none of its own |

### T5: `agy` (owner decision 3; a gated stub)

Not built until the owner selects it and L3 has passed. Then it needs:

- the table's `agy` row (N3, with `-i` and the `trustedWorkspaces` setting);
- a reader of `conversations/<id>.db`, opened read-only (`mode=ro`), with the step and status
  rules the proxy used, pinned to the version L3 checked;
- a version check that runs the call headless, with a reason, on any other version;
- the claim by the first step's text.

The design records why `agy` is not trusted now (N5).

### T6: The migration of the three workflows (no code in this repository)

**Prerequisites.** T1 merged and L1-Claude passed. The Codex calls also need T3 and L1-Codex;
without them they run headless under `--chat` with a reason, which is safe too. The changes belong
to the owner's repository (`/home/ollie/Documents/ptycho-2026`) and are made by the owner or with
their word. This plan makes none.

| File | Change |
| --- | --- |
| `discuss/main.orc` | None: every call already has `:delivery :two-turn` and `:timeout-sec 2400`. The two `gemini-4-carbon` calls (draft and revise) stay headless unless T5 is built. The one-item maps that give the reviewers their working directory stay; each item gets its own terminal |
| `discuss/run.sh` | `run` gains `--chat`: `… python -B -m orchestrator run --chat "$kit/main.orc" --input "out=$out"` |
| `referee/panel.orc` | Its four `provider-result` calls in source (three referee branches and the synthesis; five calls at run time) gain `:delivery :two-turn` and a `:timeout-sec`, for example 2400 as in `discuss` (recommended, design N5). The prompts already say what the result means ("your result is the path …"), which two-turn's task turn needs. In the parallel map each referee gets its own terminal; the two `agy` referees stay headless unless T5 is built |
| `referee/run.sh` | `run` gains `--chat`. The script runs `main.orc` by default; `ORC=panel.orc` selects this file |
| `converge/main.orc` | The three calls (`fable`, `carbon`, `mediator`) gain `:delivery :two-turn`; they already have `:timeout-sec 2400`. Two-turn admits the prompt externs with `:inputs` and `:returns`. `carbon` (`agy`) stays headless unless T5 is built |
| `converge/run.sh` | `run` gains `--chat` |

**Trust before a run**, read on this machine as booleans (design *Store*) and limited by what L0
can establish:

| Workflow | Where the Claude and Codex calls run | Trusted today | What to do |
| --- | --- | --- | --- |
| `discuss` | The reviewers in `/home/ollie/Documents/PtychoPINN` (`:workspace`) | Yes, by both CLIs | Nothing |
| `converge` | `/home/ollie/Documents/PtychoPINN` (`run.sh` changes into it) | Yes, by both CLIs | Nothing |
| `referee` | A new directory per run, `~/Documents/ptycho-referee/<time>/reviews/r<n>`, outside git | No | If L0 shows that a trusted parent covers a new subdirectory, trust `~/Documents/ptycho-referee` once per CLI: accept Claude's trust dialog there, and give Codex `trust_level = "trusted"` for it. Otherwise each referee's Claude and Codex call shows its dialog and runs headless after the 60-second grace (`interactive_task_not_taken`), unless a person attaches and answers it in time |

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
L0 (zero turns): first, once approved; its result in the ledger
T1: T1.0 (replay) | T1.1 | T1.2 | T1.3 in parallel → T1.4 (after T1.0 passes) → T1.5
    → L1-Claude (+ L2) on that commit → T1.6, T1.7, T1.8 → T1.9; merge after the whole suite
T2: after T1, L1-Claude and the owner's decision
T3: after T1 and L0; L1-Codex on its commit after T3.3 and T3.4
T4: after T1 (Claude half) and T3 (Codex half); T4.2 after L2
T5: only after the owner's decision and L3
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
- **Before a merge to `main`:** the whole suite, in tmux.
- **Reports and review:** an implementer's report quotes the command output. A reviewer who did not
  write the task reads the diff against the contract ids the task closes.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task: Opus 5.5
high, by an agent that did not write it. A task that turns out to need a new architectural
decision returns to design. The coordinator inspects each diff and its verification output before
merging. It runs T1.0's replay script and no live check without a ledger row that approves the
check and names the commit it runs on.

## Gated Live Checks

None is approved. Each needs its own approval, and a ledger row with the commit it runs on, before
its first call. The rules that apply to all of them:

- Each reports measure-free figures only.
- A call the vendor refuses for a usage limit is not counted and ends the check unanswered. An
  attempt cut off mid-call counts.
- Each runs in a scratch workspace through the subscription logins: Claude through the Claude
  subscription, Codex with `codex login status` reporting a ChatGPT login. Never an API key.
- Evidence that holds the owner's hook output or tool lists is kept untracked, as for Chat G1a.

**L0** comes first. It is not approved and launches provider CLIs on the owner's logins.

- *Establishes,* for `claude` and `codex` (design
  [Not Established](../design/provider_interactive_calls.md#not-established)), each started by the
  T1 adapter with no prompt in three directories (a new one, one outside git, and a new
  subdirectory of a trusted one):
  - the screen at start (dialogs) and whether a store file appears before any prompt;
  - the process tree, and whether `--no-daemon` keeps Codex inside the pane's group;
  - that SIGHUP ends the CLI with status 0 and leaves its store and config files valid
    (`~/.claude.json` parses);
  - for `claude`, that a typed `/clear` changes the registry file's `sessionId`.
- *Cap:* no prompt and no model turn, at most 8 launches, each ended within 60 s. If either CLI's
  usage page shows a model request, the check stops.

**L1-Claude (and L2).** It runs on the T1 commit that completes T1.4 and T1.5, after T1.0's replay
passes. It is not approved.

- *Establishes,* through `orchestrator run --chat` of a one-call two-turn workflow on
  `claude_unrestricted_workspace`:
  - Call 1, unattended: the prompt argument is the first turn, and the transcript is named by the
    pinned id. The end rule fires and the client hangs up. The headless `--resume` keeps the
    context: the contract turn names a fact only the task turn was given. The call commits.
  - Call 1 also starts a background shell command of about 20 s and ends its turn before the
    command reports. The rule waits for the report and the agent's turn after it. The check reads
    the registry file's `status` every half second and records whether it stays `busy` while the
    command runs. It also records every gap between an end marker and the next turn row, for the
    quiet window.
  - Call 2: four cases in one task of several short steps. A line sent with `tmux send-keys`
    mid-turn delays the contract launch until its own end. A message queued mid-turn is followed
    by a tool call of 5 s or more, and the rule does not end before both. An Esc interrupt is
    followed by typing, and the rule waits for the typed turn. A read-write attach holds the turn,
    and detaching releases it.
  - L2: both calls compare the contract launches' reported usage with the task turn's figures in
    `session.jsonl`.
- *Cap:* 3 `claude-haiku-5-5` calls at effort `low` (2, plus 1 on an infrastructure failure), USD
  0.50 priced. Claude's `--max-budget-usd` works only with `--print` (*Help*), so the tasks are
  kept short.

**L1-Codex.** It runs on T3's commit and is not approved.

- *Establishes* the same for `codex_unrestricted_workspace`, plus:
  - the claim by directory and text;
  - which store the TUI writes: a rollout, or only `thread_history_1.sqlite`;
  - whether a rollout's first `UserMessage` follows the injected messages.
- *Cap:* 3 `gpt-6-luna` calls at effort `low` (2, plus 1 on an infrastructure failure), USD 0.30
  priced, on the Codex CLI's ChatGPT login.

**L3-`agy`.** Only if the owner selects T5. It is not approved, and it needs the owner's word.

- *Establishes:* that `-i` takes the initial prompt; that the SQLite markers hold on the installed
  version; that `--conversation` resumes a TUI conversation headless; and whether a vendor hook
  exists (help and documentation first).
- *Cap:* 2 `gemini-3.8-flash` calls at effort `low`, 60,000 input tokens, on the owner's Google
  login.

## User-Input Conditions

- **The owner's decisions.** The
  [design's owner decisions](../design/provider_interactive_calls.md#owner-decisions) 1 to 7, each
  with its recommendation, which the review agreed with. This plan assumes the recommendations:
  - the contract runs headless, and the flag is `--chat`;
  - `agy` stays headless;
  - both attach lines are shown;
  - no `orchestrator message` for these calls;
  - T2 comes after T1 and L1;
  - interactive mode is off under a cap until L2.

  Another answer to 1 or 2 returns the design to review before T1.5. Another answer to 3 opens T5.
  Another answer to 6 drops T2.
- **Background work** (design N5). Ruled by the coordinator on 2026-11-30 ([ledger](#ledger)): the
  pairing rule, and the remaining early ends stated plainly in N5 for the owner to read. An owner
  who does not accept them can keep these calls headless.
- **The live checks.** Approval of each when its tranche is reached: L0 first, and L1 after T1.0
  passes. L3 also needs the owner's word for the Google login.
- **The migration** (T6) is a change in the owner's repository, made by the owner or with their
  word. So is trusting `~/Documents/ptycho-referee`.

## Terminal Blocker Conditions

- **T1.0:** the replay finds a false end of a kind N5 does not name. N5 returns to design, and no
  L1 runs.
- **L1:** the rule ends a live turn while a background command it started is still running.
  N5 returns to design.
- **L0:** a CLI does not exit on SIGHUP, or leaves its config file invalid. N7 returns to design,
  for example to a typed `/exit` with a key grammar and its own check.
- **L0:** Codex's agent runs outside the pane's process group even with `--no-daemon`. T3 does not
  merge, and N3 returns to design.
- **L0:** a store file appears before the prompt is processed. The start grace's headless run is
  no longer provably free of work, and N5 returns to design.
- **L1:** the end rule does not fire on a live turn, or fires during one. Interactive mode is
  switched off for that CLI in the table, and N5 returns to design.
- **L1:** a headless resume does not continue a TUI session's context. Owner decision 1 is
  reopened with option (b), which needs its own design pass and checks.
- **L1-Codex:** the TUI writes no rollout. T3 stops, and N5 and N6 return to design.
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
