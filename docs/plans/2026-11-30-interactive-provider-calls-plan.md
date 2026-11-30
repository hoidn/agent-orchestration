# Interactive Provider Calls: Implementation Plan

**Status: Plan; not started.** Nothing is built and no live check is approved. This plan orders
the prerequisites of the [design](../design/provider_interactive_calls.md). Under the design, in
a run started with `--chat`, a `:delivery :two-turn` call runs its task turn in the CLI's own TUI
inside a private tmux server that a person can attach to. When the session's store shows that
turn ended, the runtime sends the contract as two-turn's existing headless resume of the same
session. The last tranche is the migration of the owner's three workflows. This is a plan, not a
contract and not copy-safe guidance. Behavior is owned by `specs/` and by the design's contracts
N1 to N12. Read against `main` at `8982d01b`. No task makes a provider call: every run uses
stand-ins on a closed `PATH`, and tmux is the real one. The live checks are
[gated](#gated-live-checks).

## What The Owner Can Do After Each Tranche

"Two-turn call" is a `provider-result` with `:delivery :two-turn`. Under each heading, "Claude",
"Codex" and "`agy`" mean such calls bound to `claude_unrestricted_workspace`, to
`codex_unrestricted_workspace` (or its `gpt55` twin), and to `agy`.

| After | Claude two-turn call | Codex two-turn call | `agy` two-turn call, other calls |
| --- | --- | --- | --- |
| **T1** Claude client | **Under `run --chat`, attach to its TUI while it works**: the Chat tab and `report` show `tmux -S … attach -r` to watch and `tmux -S … attach` to type. When the agent stops, the client closes and the contract turn runs headless in the same session. The result commits as without the flag. A dialog at start makes the call run headless, with a reason. Usage is marked incomplete; under `--max-cost-usd` the call runs headless | Headless, as today; the tab gives the reason | Unchanged |
| **T2** Codex client | Unchanged | **The same as T1, for Codex** | Unchanged |
| **T3** stream and record | The Chat tab's readable stream shows the TUI turn's text and tool notices live. A message typed in the terminal shows as `Operator (terminal): …`, and `report` counts typed messages. If L2 so requires, usage includes the task turn | The same | Unchanged |
| **T4** browser link (owner decision 6) | Under `dashboard --terminal`, the Chat tab's live row links to the TUI in a browser tab | The same | Unchanged |
| **T5** `agy` (owner decision 3, after L3) | Unchanged | Unchanged | Its TUI, as T1 |
| **T6** migration | The three workflows run their calls this way when launched with `--chat` | The same | `agy` calls stay headless unless T5 is built |

Not delivered by any tranche: the contract typed into the client (owner decision 1); messages to
an interactive call through `orchestrator message` or the message box (owner decision 5);
interactive composed (one-turn) calls; interactive agent turns.

**Goal:** a person can watch and type into the agent of a live two-turn call of the owner's
workflows, and the workflow still receives its typed result.

**Approach:** six tranches, each mergeable alone. All of them reuse the interactive adapter, the
native-store module and two-turn's launches. The plan adds one production module,
`orchestrator/workflow/evaluated/interactive_turns.py`: the task turn, which replaces two-turn's
first launch. Everything else extends existing code:

- the adapter: a start without a turn queue, the argument file, `hang_up`;
- `native_store.py`: the end rules;
- `registry.py`: the command table and the environment rule;
- the Chat tab, `report` and `resume`'s message.

What this makes harder is listed in the
[design](../design/provider_interactive_calls.md#what-this-makes-harder-later).

**Not in this plan:** phased delivery's admission, which changes only by the argument-file fix
(T1.2); a call keyword or template binding for interactive mode; `codex app-server`, `agy acp`,
`claude --bg`; reading pane text; automatic cleanup of a surviving client on `resume`.

**Roadmap position.** A line outside the phases of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md), asked for by the owner on
2026-11-30 (roadmap owner decision 22). It displaces no phase.

## Prerequisites

| Prerequisite | State | Needed by |
| --- | --- | --- |
| Two-turn delivery (`launch_two_turn`, its session commands on the three templates, its probe) | On `main` | T1, T2 |
| `--chat` threaded to the launch (`attempt.chat`, Chat T2) | On `main` | T1.5 |
| The Chat tab, level 1 (A1 to A5), and its phased attach line built from a reservation | On `main` | T1.7 |
| The browser terminal (`dashboard --terminal`, Chat T6) | On `main` | T4 |
| tmux on the machine (3.4 here) | Installed; not a package dependency. Tests that need it skip where it is missing, as Chat T6.3 does | T1 to T5 |
| L0, the zero-turn launch check | Not approved | T2's merge (it may change the Codex command); T1's merge if the owner wants it first |
| L1-Claude, with L2 inside it | Not approved | Before the owner relies on T1; T3.4 |
| L1-Codex | Not approved | Before the owner relies on T2 |

## Rules For Every Task

A tranche brief repeats these; they are stated once here.

- Work in an own worktree on a branch, from its root. No `git stash`: set work aside with a WIP
  commit. Commit with pathspecs (`git commit -- <paths>`), with no assistant attribution and no
  `Co-Authored-By` line.
- Tests never reach a real provider CLI. A test that launches a provider installs a stand-in and
  gives its subprocesses `closed_path(...)` from `tests/agent_session_shims.py`, including the
  panes of a tmux server, which get the attempt's environment. No task sets
  `ORC_TEST_ALLOW_REAL_PROVIDERS`.
- A stand-in TUI writes only into a `CLAUDE_CONFIG_DIR` or `CODEX_HOME` under the test's own
  directory, never the owner's home. A test that reads the store sets those variables for the run.
- Run tests as `/home/ollie/miniconda3/bin/python -m pytest -n 6 --basetemp <dir>/t <selector>`,
  with `PYTHONPATH` set to the worktree root. `<dir>` is a short private directory made with
  `mkdir -m 700`: tmux socket paths are limited to 103 bytes. After the narrow selector, run
  `--dist=worksteal --sample 10` in the same form. For tests added or renamed, run
  `--collect-only` on their modules.
- Every task writes its failing test first and shows it failing for the stated reason.
- A function's cyclomatic complexity is at most 12. `launch_two_turn`, `_dispatch_provider` and
  `DashboardApp.handle` gain at most one branch each; new logic goes into helpers.
- No test asserts literal prompt text or a sentence's wording. A test reads a reason by its code,
  a command by its argv, and a record by its fields.
- Fixtures of store files are synthesized, with the key shapes the design's *Store* reads name.
  No line of the owner's own transcripts or rollouts is copied into the repository.
- A workflow launched from the main checkout must not be running when `main` is fast-forwarded.
- Spec text, the capability matrix row and the code land in the same change.

## Tranches

Task ids are `T<tranche>.<n>`. Every task has one implementer and one review. The selector is
what the task's own tests run under.

### T1: The Claude client (design N1 to N11, Claude rows)

**Goal.** Under `run --chat`, a two-turn call of `claude_unrestricted_workspace` runs its task turn
in a stand-in Claude TUI in a private tmux server. The end rule fires, the client is hung up, and
two-turn's launches 2 and 3 resume the pinned session. A person can attach, and processes, resume
and environment behave as N11 states. Every other call is unchanged.

**Prerequisites.** None beyond `main`. T1.1 to T1.4 touch disjoint files and can run in parallel.
T1.5 needs T1.2 to T1.4. T1.6 and T1.7 need T1.5.

**Files.**

- `tests/fixtures/providers/fake_interactive_claude.py` (new) and `tests/stand_in_kit.py`;
- `orchestrator/providers/interactive_terminal.py` and `_interactive_terminal_lifecycle.py`;
- `orchestrator/providers/registry.py` and `orchestrator/providers/executor.py`
  (`prepare_interactive_invocation`'s environment); `orchestrator/dashboard/terminal.py` (imports
  the moved constants);
- `orchestrator/providers/native_store.py`;
- `orchestrator/workflow/evaluated/interactive_turns.py` (new), `providers.py` (`launch_two_turn`)
  and `effect_execution.py` (passing `chat`);
- `orchestrator/workflow/evaluated/resume_prefix.py` (the message);
- `orchestrator/dashboard/commands.py` and `run_page.py` (the row's reason and lines), and the
  `report` renderer;
- tests in `tests/test_provider_interactive_terminal.py`, `tests/test_provider_native_store.py`
  and a new `tests/test_workflow_evaluated_interactive_turn.py`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T1.1 | `fake_interactive_claude.py`, a Claude-shaped TUI. **Arguments:** it takes `--session-id <uuid>` and a last argument as its first prompt, records its argv in the kit, and prints a ready line. **Store:** it writes `$CLAUDE_CONFIG_DIR/projects/<dir>/<uuid>.jsonl`, one line at a time: a submitted `user` row; assistant rows, one per content block, with equal `message.usage` and `stop_reason` `end_turn` on the last; then a `system` row with subtype `turn_duration`. **Terminal:** each line typed into its terminal is a further prompt and turn; it stays alive until SIGHUP, then exits 0. **Modes** (kit plan): `ok`; `block` (the first turn waits for `Kit.release`); `dialog` (prints a question and writes no store until a line is typed); `interrupt` (writes an interrupt marker and no `turn_duration`); `notify` (one second after its `turn_duration`, a `<task-notification>` turn); `background` (a first `turn_duration` with `pendingBackgroundAgentCount` 1, then the agent's turn and a second with 0); `exit_early` (exits 3 before any `turn_duration`); `ignore_hup` (ignores SIGHUP); `torn` (writes its last line in two parts, a second apart). The kit's `claude` stand-in branches on `-p`: without it, it runs this TUI; with it, it keeps the kit's stream behavior, whose stream must name the resumed id | Driven in a real private tmux server by a test, with no orchestrator, each mode shows in the store file; its row keys equal the design's *Store* shapes | itself | `tests/test_stand_in_kit.py -k interactive` |
| T1.2 | The adapter (N4, N7). **No turn queue:** `InteractiveMemberInvocation` accepts a start with no declared turn queue, and `offer` and `offer_close` then refuse with a typed code. **Argument file:** the pane's argument list travels in a private file of the reservation directory (0600, written exclusively, read and unlinked by `lifecycle._pane` before `execvp`), and tmux gets only the helper's command. **`hang_up(handle, grace, deadline)`:** `kill-pane`, wait for `group_empty` up to `grace`, then the existing cleanup; it returns the same proof type as `abort` | A 100,000-byte argument reaches a stand-in pane process intact (today: `pane_start_failed`, tmux "command too long"); the argument file is gone after start; an `offer` without a queue refuses; `hang_up` ends a SIGHUP-obeying stand-in within the grace and an `ignore_hup` one by the cleanup, server absent in both; a read-write client attached during `hang_up` does not stop the cleanup; the existing phased adapter and recovery tests pass unchanged | a `sh` pane command; `fake_interactive_claude.py` | `tests/test_provider_interactive_terminal.py tests/test_provider_interactive_terminal_recovery.py` |
| T1.3 | The command table and the environment (N3, N11). **Table:** `INTERACTIVE_LAUNCH` in `registry.py` holds one row, `claude_unrestricted_workspace`, and `ProviderRegistry.interactive_call(name)` returns the row for a built-in and `None` otherwise (M1's rule). **Environment:** `prepare_interactive_invocation` removes the template's `env_unset` and the variables of a Claude Code session. `CLAUDE_SESSION_EXACT` and `CLAUDE_SESSION_PREFIX` move from `dashboard/terminal.py` into `registry.py` beside `AGY_ENV_UNSET`, and the terminal imports them | The argv for model `m`, effort `e` and id `u` equals the table with those values; a template a workflow registers under the name gets `None`; an invocation environment holds no `env_unset` name and no `CLAUDECODE` or `CLAUDE_CODE_*` variable while the parent's has them; template data and the program digest are unchanged; the terminal module's tests pass | none | `tests/test_provider_execution.py -k interactive`, `tests/test_provider_agy.py -k env`, `tests/test_dashboard_terminal.py` |
| T1.4 | The Claude end rule (N5) in `native_store.py`. It reads complete lines from a byte cursor, never parses a torn last line, and reports `ended` or `open`, the submitted rows after the first, and whether the file exists. It reuses `_Claude.home` and the module's JSON object parser | Over synthesized files: `turn_duration` after `end_turn` ends; `pendingBackgroundAgentCount` 1 does not, 0 does; an interrupt marker ends; a later submitted row (typed or `<task-notification>`) reopens; `isMeta` rows and tool results are not submitted; a torn last line is not read until complete; a line that is not JSON raises `NativeStoreError`; a missing file reports `missing` | synthesized fixtures | `tests/test_provider_native_store.py -k interactive` |
| T1.5 | The task turn in `interactive_turns.py`, called by `launch_two_turn` in place of its first launch when `chat` is set, the run has no cap, the template has a table row, and `T1` is under 131,071 bytes and does not begin with `-`. **Start:** write `interactive.json` (N9), pin the id, start the client, add one `activity.txt` line with the attach command. **Wait:** poll the end rule every 0.5 s with the 3-second idle window (N5), the 60-second start grace, the deadline (N8) and the client's exit. **End:** `hang_up` with 5 s, then return the session id to launches 2 and 3. **Headless runs:** each case named in N1 and N5 prints one console line, records its reason and runs launch 1 headless. **Failures:** `interactive_client_exited`, `interactive_store_unreadable`, `provider_timeout` | Through `python -m orchestrator run --chat`, the kit with one two-turn Claude call: the committed value, `prompt.txt` and the program digest equal a run without the flag; the interactive argv carries the pinned id and `T1`; launches 2 and 3 carry `--resume <id>` and the contract; `interactive.json` matches the reservation the adapter used; `dialog` gives the headless run with `interactive_task_not_taken`, its client gone; `notify` and `background` wait for the later end; `exit_early` fails `interactive_client_exited`; a 2-second timeout over `block` fails `provider_timeout` with no process of the attempt left; `--max-cost-usd` gives `interactive_capped_run`; the codex and agy items of a map launch as today | the kit with `fake_interactive_claude.py` | `tests/test_workflow_evaluated_interactive_turn.py -k "launch or headless or timeout"` |
| T1.6 | Processes (N11): the client's process group is registered with the run's live calls; the first signal hangs it up and ends its server, the third SIGKILLs its group. A run killed by SIGKILL leaves the client and the server alive; `resume` and `invalidate` refuse with `resume_attempt_process_alive`, and the message adds the attach line and the `kill-server` command built from `interactive.json` | Ctrl-C (the kit's `interrupt` mode in a serial and in a map call) exits 130 with one `resume` line and leaves no process carrying the locator and no tmux server; after SIGKILL of the run, `call_processes` lists the client and the server, `resume` and `invalidate` refuse with that message; after the printed `kill-server`, `resume` reruns the call with the next ordinal and commits; a forged `interactive.json` gives no command in the message | the kit | `tests/test_workflow_evaluated_interactive_turn.py -k "signal or kill or resume"`, `tests/test_resume_live_attempt.py` |
| T1.7 | The operator (N10): the Chat tab's live row gets the reason `interactive` and the watch and type lines, built only from a reservation `from_dict` accepts; `report`'s "In Flight" entry prints the type line; `orchestrator message` refuses `no_open_input`; an ended row keeps its continue command. Typing: a line sent with `tmux send-keys` into the `block` client during its turn is a second turn, and the run waits for it | Each assertion by code and argv; a forged reservation token shows no line; the headers and the other tabs are byte-identical to before for a run without interactive rows; the typed turn delays the contract launch until its own `turn_duration` | the kit; `tmux send-keys` from the test | `tests/test_dashboard_chat_tab.py -k interactive`, `tests/test_workflow_evaluated_interactive_turn.py -k typed` |
| T1.8 | The documents: `specs/providers.md` (the subsection and the open-input sentence), `specs/cli.md`, `specs/state.md` (`interactive.json`), `specs/security.md` (the private server, the environment, the task in the process list), a capability matrix row ("Claude only; stand-ins and real tmux; not run against the real CLI: L1"), the drafting guide's two-turn recipe (a pointer and the advice to set `:timeout-sec`), and the monitoring guide's attach lines | The end-to-end check below; `scripts/check_doc_links.py` on each changed file | the kit | none of its own |

**Decisions the tasks take as given.**

- The idle window is 3 s, the start grace 60 s, the poll 0.5 s and the hang-up grace 5 s. They are
  constants, not options (design N5 and N7). A test may pass shorter ones to the function, as
  Chat T2.3 passes a short quiet period.
- `interactive.json` is written before the adapter's first backend action, as phased delivery
  writes its receipt. Its reservation is the one the adapter is given.
- When the start grace or a refusal sends a call headless, launch 1 is two-turn's own, unchanged.

**What T1 makes harder.** Usage of an interactive Claude call is incomplete until L2, and under a
cap the call runs headless. A survivor of a killed run blocks `resume` until the owner stops it.

**Closes.** N1 (Claude), N2, N3 (Claude row), N4, N5 (Claude), N6 (Claude), N7, N8, N9 (without
`interactive-turn.json` and the store tail), N10 (without the typed count and T4), N11, and N12
(the cap rule and `complete` false).

**End-to-end check.** In a scratch directory, the kit's two-turn workflow through `python -m
orchestrator` on a closed `PATH` with `fake_interactive_claude.py`:

1. `run --chat`; read the attach line from `report`, attach read-only with `tmux` and read the
   pane; type a line with the type line's socket; release the call; read the committed value.
2. Run the same without `--chat` and compare the values and the attempt directories (only
   `interactive.json` and the activity lines differ).
3. Repeat with `kill -9` of the run mid-turn: `resume` refuses with the lines; stop the server;
   `resume` commits.

**Gate.** The selectors, the sampled suite, the end-to-end check, the whole suite before the merge
(it changes what a launch does), and a review against N1 to N12.

### T2: The Codex client (design N3, N5, N6, Codex rows)

**Goal.** The same as T1 for `codex_unrestricted_workspace` and
`codex_gpt55_unrestricted_workspace`.

**Prerequisites.** T1 merged. L0's Codex result before the merge, because it may change the
command (dialogs outside git, `--no-daemon`).

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T2.1 | `fake_interactive_codex.py`: a TUI that writes `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<time>-<uuid>.jsonl` with `session_meta` (`id`, `cwd`, `timestamp`), then for each turn `task_started`, the user message item, `token_count` with a cumulative `total_token_usage`, and `task_complete`. Lines typed into its terminal are turns. Modes: `ok`, `block`, `abort` (a `turn_aborted`), `exit_early`, `ignore_hup`, `twin` (two processes with the same prompt and directory) | As T1.1, against the design's *Store* shapes | itself | `tests/test_stand_in_kit.py -k interactive_codex` |
| T2.2 | The table's two Codex rows (N3) | As T1.3 for the two names; `--no-daemon` and the effort config are present; the built-in `codex` template's phased capability (`interactive_session_support`) is unchanged | none | `tests/test_provider_execution.py -k interactive` |
| T2.3 | The Codex end rule and the claim (N5, N6): `task_started` against `task_complete` or `turn_aborted` by `turn_id`, reusing `_codex_events`. The claim: a new rollout whose `session_meta.cwd` is the launch directory and whose first user message equals `T1` with whitespace ignored, and whose id equals the file name's; held under a run-wide lock from start to claim | Each rule over synthesized rollouts; no match within the grace gives `missing`; two matches give `interactive_session_ambiguous`; a rollout of another directory or text is never claimed | synthesized fixtures | `tests/test_provider_native_store.py -k interactive_codex` |
| T2.4 | Wiring and the end-to-end path for Codex: T1.5 to T1.7's tests repeated for a Codex call, plus a parallel map of two Codex items with `:workspace` (two terminals, two claims) and the `twin` case | As T1.5 to T1.7 for Codex | the kit with `fake_interactive_codex.py` | `tests/test_workflow_evaluated_interactive_turn.py -k codex` |
| T2.5 | The documents: the Codex rows in the specs and the capability matrix ("not run against the real CLI: L1-Codex") | The end-to-end check of T1 with a Codex call | the kit | none of its own |

**Gate.** As T1's, with L0's Codex answer recorded in the ledger before the merge.

### T3: The readable stream, the record and the task turn's usage (design N9, N10, N12)

**Goal.** The task turn's text and tool notices reach `activity.txt` live, typed messages are
shown and counted, and the task turn's usage is counted as L2 requires.

**Prerequisites.** T1, and T2 for its Codex half. T3.4 needs L2's answer.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T3.1 | The store tail: new Claude transcript rows go through the existing Claude stream codec's text and tool callbacks into the attempt's `ActivityStream`, if fixtures show that the codec accepts transcript rows; otherwise a mapping of their `message` blocks. Codex `response_item` messages and calls are mapped to the same notices | For a fixture transcript and rollout, `activity.txt` equals the rendering the headless stream of the same turns produces (text, `→ <tool> <summary>`, `✗ <tool> failed`); sidechain rows are not rendered | the T1 and T2 stand-ins | `tests/test_workflow_evaluated_interactive_turn.py -k activity` |
| T3.2 | Typed messages: each submitted row after `T1` that is not a task notification or an interrupt marker appends `Operator (terminal): <text>` to the stream, sanitized as assistant text is | A line typed with `send-keys` shows once, in order, between the turn's text lines; a task notification shows none | the stand-ins | `… -k typed` |
| T3.3 | `interactive-turn.json` (N9), written exclusively once the client has ended; `report` prints `typed in the terminal: <n> (attempt <k>)` for a row that has it, and its JSON form carries the count. A run without interactive rows reports byte-identically | Each ending (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`) writes its value; the report line appears only with a count above 0 | the kit | `tests/test_cli_report_command.py -k interactive` |
| T3.4 | After L2. If the resumed launch's usage includes the task turn: `complete` follows the launches, and the cap admits interactive calls (lifting `interactive_capped_run`). If not: the task turn's usage is read from the store (Claude: `message.usage` once per `message.id`; Codex: the last `total_token_usage` before the contract launch) and becomes the merge's first row; the cap stays off for interactive calls until the owner decides | The branch L2 selects, over fixtures: the merged figures, `complete`, and the cap's admission | fixtures | `tests/test_workflow_evaluated_report_usage.py -k interactive` |
| T3.5 | The documents: the specs' records and usage rule, and the capability matrix row | The end-to-end check of T1 reading `activity.txt` live | the kit | none of its own |

### T4: A browser link to a live interactive pane (owner decision 6)

**Goal.** Under `dashboard --terminal`, the Chat tab's live interactive row links to a browser
terminal attached read-write to its pane.

**Prerequisites.** T1 and the owner's decision. Chat T6 is on `main`.

| Task | What | Failing test first | Stand-in | Selector |
| --- | --- | --- | --- | --- |
| T4.1 | The wrapper resolves, for a live interactive row, `tmux -S <socket> attach -t <session>:provider-interactive` from `interactive.json`, only for a reservation `from_dict` accepts, with `TMUX` unset so that the attach is not refused as nested. The X rules on requests (no request chooses a command, a socket or a flag) hold | A forged reservation, an ended row and a missing socket give no command; the resolved argv equals the attach line the tab prints | the kit, the real `ttyd` and tmux where installed (skipped otherwise) | `tests/test_dashboard_terminal.py -k interactive` |
| T4.2 | The tab's link above the attach lines for such a row (X5 gains one row kind); the documents | The link appears only under `--terminal` and only for live interactive rows; without the flag no page differs | the kit | `tests/test_dashboard_chat_tab.py -k "interactive and terminal"` |
| T4.3 | A check in a browser by the owner, as Chat T6.7: open the link, type to the agent, close the tab, and see that the call goes on | The owner's account in the ledger | the stand-in TUI | none |

### T5: `agy` (owner decision 3; a gated stub)

Not to be built until the owner selects it and L3 has passed. Then: the table's `agy` row (N3,
with `-i` and the `trustedWorkspaces` setting); a reader of `conversations/<id>.db` read-only
(`mode=ro`), with the step and status rules the proxy used, pinned to the version L3 checked; a
version check that runs the call headless with a reason on any other version; and the claim by
the first step's text. The design records why it is not trusted now (N5).

### T6: The migration of the three workflows (no code in this repository)

**Prerequisites.** T1 merged and L1-Claude passed. T2 and L1-Codex for the Codex calls. Without
them those calls run headless under `--chat` with a reason, which is also safe. The changes are the
owner's repository's (`/home/ollie/Documents/ptycho-2026`), made by the owner or with their word.
None is made by this plan.

| File | Change |
| --- | --- |
| `discuss/main.orc` | None: every call already has `:delivery :two-turn` and `:timeout-sec 2400`. The two `gemini-4-carbon` calls (draft and revise) stay headless unless T5 is built. The one-item maps that give the reviewers their working directory stay; each item gets its own terminal |
| `discuss/run.sh` | `run` gains `--chat`, so `… python -B -m orchestrator run --chat "$kit/main.orc" --input "out=$out"` |
| `referee/panel.orc` | The five `provider-result` calls (three referee branches, the synthesis) gain `:delivery :two-turn` and a `:timeout-sec` (recommended, design N5; for example 2400, as in `discuss`). The prompts already say what the result means ("your result is the path …"), which two-turn's task turn needs. In the parallel map each referee gets its own terminal; the two `agy` referees stay headless unless T5 is built |
| `referee/run.sh` | `run` gains `--chat` (it runs `main.orc` by default; `ORC=panel.orc` selects this file) |
| `converge/main.orc` | The three calls (`fable`, `carbon`, `mediator`) gain `:delivery :two-turn`; they already have `:timeout-sec 2400`. The prompt externs with `:inputs` and `:returns` are admitted by two-turn. `carbon` (`agy`) stays headless unless T5 is built |
| `converge/run.sh` | `run` gains `--chat` |

- Adding `:delivery :two-turn` changes those calls' identities. A run in progress resumed after the
  edit gets a plan and the command that accepts it (edited-program resume). The edits are best
  made between runs.
- `--chat` changes no identity, so a run in progress can be resumed with it.
- These three files bind no spend cap, so N12's cap rule does not affect them.

## Order And Dependencies

```text
T1: T1.1 | T1.2 | T1.3 | T1.4 in parallel → T1.5 → T1.6, T1.7 → T1.8; merge after the whole suite
L0 (zero turns): may run once approved, at any time; its result gates T2's merge
L1-Claude (+ L2): on merged T1
T2: after T1; merge after L0; L1-Codex on merged T2
T3: after T1 (Claude half) and T2 (Codex half); T3.4 after L2
T4: after T1 and the owner's decision
T5: only after the owner's decision and L3
T6: after T1 and L1-Claude (and T2 and L1-Codex for the Codex calls); the owner's repository
```

T1.2 edits the adapter and its lifecycle helper, which phased delivery shares. Its gate includes
the phased adapter, recovery and evaluated phased suites unchanged. T1.3 edits `registry.py` and
`executor.py`, which other lines also edit, in other functions: whichever lands second rebases.
T1.7 and T4 edit `commands.py` and `run_page.py`, which Chat T4 also edits: whichever lands second
rebases.

## Verification

Per task: its failing test, then its selector, then the sampled suite. Per tranche: the end-to-end
check through `python -m orchestrator` on a closed `PATH`, because every tranche changes the
runtime or a reader. Before a merge to `main`: the whole suite, in tmux. An implementer's report
quotes the command output. A reviewer who did not write the task reads the diff against the
contract ids the task closes.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task: Opus 5.5
high, by an agent that did not write it. A task that turns out to need a new architectural
decision returns to design. The coordinator inspects each diff and its verification output
before merging, and runs no live check without a ledger row that approves it and names the commit
it runs on.

## Gated Live Checks

None is approved. Each needs its own approval and a ledger row with the commit it runs on, before
its first call. Each reports measure-free figures only. A call the vendor refuses for a usage
limit is not counted and ends the check unanswered; an attempt cut off mid-call counts. Each runs
in a scratch workspace, through the subscription logins (Claude: the Claude subscription; Codex:
`codex login status` reports a ChatGPT login), never an API key. Evidence that holds the owner's
hook output or tool lists is kept untracked, as for Chat G1a.

| Check | Establishes (design [Not Established](../design/provider_interactive_calls.md#not-established)) | Cap | State |
| --- | --- | --- | --- |
| L0 | For `claude` and `codex`, each started by the T1 adapter in a new directory and in one outside git, with no prompt: the screen it shows at start (dialogs), its process tree (`--no-daemon` keeps Codex inside the pane's group), that SIGHUP ends it with status 0, and that its store and config files are valid afterwards (`~/.claude.json` parses) | No prompt and no model turn: 4 launches (2 per CLI), each ended within 60 s. If either CLI's usage page shows a model request, the check stops | Not approved. It launches provider CLIs on the owner's logins |
| L1-Claude (and L2) | On merged T1, `orchestrator run --chat` of a one-call two-turn workflow on `claude_unrestricted_workspace`, in three calls. **Call 1, unattended:** the prompt argument is the first turn, the transcript is named by the pinned id, the end rule fires, the client hangs up, and the headless `--resume` keeps the context (the contract turn names a fact only the task turn was given); it commits. **Call 2:** a line sent with `tmux send-keys` mid-turn delays the contract launch until its own end. **L2:** both calls compare the contract launches' reported usage with the transcript's task-turn figures | 3 `claude-haiku-5-5` calls at effort `low` (2, plus 1 on an infrastructure failure); USD 0.50 priced. Claude's `--max-budget-usd` works only with `--print` (*Help*), so the task is kept to one short tool call | Not approved |
| L1-Codex | The same on merged T2 for `codex_unrestricted_workspace`, with the claim by directory and text | 3 `gpt-6-luna` calls at effort `low` (2, plus 1 on an infrastructure failure); USD 0.30 priced; the Codex CLI's ChatGPT login | Not approved |
| L3-`agy` | Only if the owner selects T5: `-i` takes the initial prompt, the SQLite markers hold on the installed version, `--conversation` resumes a TUI conversation headless, and whether a vendor hook exists (help and docs first) | 2 `gemini-3.8-flash` calls at effort `low`; 60,000 input tokens; the owner's Google login | Not approved; needs the owner's word |

## User-Input Conditions

- The [design's owner decisions](../design/provider_interactive_calls.md#owner-decisions) 1 to 7,
  each with its recommendation. This plan assumes the recommendations: the contract runs headless;
  `--chat`; `agy` headless; both attach lines; no `orchestrator message` for these calls; T4
  after T1 and L1; interactive mode off under a cap until L2. Another answer to 1 or 2 returns
  the design to review before T1.5. Another answer to 3 opens T5. Another answer to 6 drops T4.
- Approval of each live check, when its tranche is reached. L3 also needs the owner's word for the
  Google login.
- The migration (T6) is a change in the owner's repository: made by the owner, or with their
  word.

## Terminal Blocker Conditions

- **T1.2:** the argument file cannot be made to pass a 100,000-byte argument through the pane
  helper, or the phased suites change. T1 stops and N4 returns to design.
- **L0:** a CLI does not exit on SIGHUP, or leaves its config file invalid. N7 returns to design:
  for example, the typed `/exit` with a key grammar and its own check.
- **L0:** Codex's agent runs outside the pane's process group even with `--no-daemon`. T2 does not
  merge and N3 returns to design.
- **L1:** the end rule does not fire on a live turn, or fires during one. Interactive mode is
  switched off for that CLI in the table, and N5 returns to design.
- **L1:** a headless resume does not continue a TUI session's context. Owner decision 1 is reopened
  with option (b), which needs its own design pass and checks.
- **L2:** neither the resumed launch nor the store gives the task turn's usage. Interactive calls
  stay off under a cap, and the owner is told the figure is incomplete.
- **Any tranche:** a named invariant cannot be kept. The invariants are: the program digest and a
  step's input digest unchanged by `--chat`; the memo without a new field; a run without `--chat`
  byte-identical in its records and in `report`; phased delivery's suites unchanged; no tmux
  server of an attempt outliving it except after a SIGKILL of the run. The tranche stops and
  returns to design. No test is disabled to pass.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-29 | Owner, about the Chat tab: "could we have a 'chat' tab where if the provider / agent is active we drop into chat/tui and are able to message the agent?". The Chat design recorded that no live call has a TUI and left a terminal-backed launch mode as option (c) ([design](../design/dashboard_chat.md#not-chosen)). |
| 2026-11-30 | Owner: "what happened to using interactive mode+two turns(one just for output) with these workflows?", then "build the prerequisites for migrating these workflows to using interactive mode". The workflows are `/home/ollie/Documents/ptycho-2026/discuss/main.orc`, `referee/panel.orc` and `converge/main.orc`. |
| 2026-11-30 | Coordinator's reading, given to the design agent to test: "interactive mode" is the provider's own interactive client in tmux for the life of the call, which a person can attach to and type into, with the typed result kept and the contract typed as a second turn into the same client. |
| 2026-11-30 | Design and this plan written (design agent; documents only: no code, no provider CLI beyond `--help` and `--version`, no spend). The reading holds but for one correction: the client lives for the task turn, and the contract is two-turn's headless resume of the same session (owner decision 1). Evidence read without spend: the installed CLIs' help; key names and counts of the owner's local session files of the same CLI versions (20 Claude interactive transcripts, 5 Codex TUI rollouts); the removed web UI proxy at `8a940a1d~1`; tmux 3.4 measured to refuse a command over about 16 KiB, a latent defect of phased delivery's task argument, fixed by T1.2. Found while reading and carried as tasks: `prepare_interactive_invocation` does not apply a template's `env_unset` (T1.3); the agent-session reader reads most interactive transcripts as an open turn, so the end rules are new (T1.4). No spend approved. |
