# Interactive Provider Calls

**What this page is.** The design for running a provider call's task turn in the provider's own
interactive client, in a terminal that a person can attach to and type into while the agent
works. The workflow still receives its typed result: the output contract is a second turn of the
same session, which the runtime sends after the client has finished the task turn. It applies to
`:delivery :two-turn` calls of a run started with `--chat`. It is the "terminal-backed launch
mode" that the [Chat tab design](dashboard_chat.md#not-chosen) left as option (c), for a separate
design. [Native provider commands](../../specs/providers.md#native-provider-commands)
use closed headless print or exec requests even under `--chat`.

**Current Pi extension.** Built-in `pi`, `pi_metered` and `pi_plain` also run a
two-turn task in Pi's native TUI under `--chat`. The
[Pi contract](../../specs/providers.md#pi-transport-and-sessions) owns its checked
native-file handoff, lifecycle extension, settlement, timeout and uncapped-run
requirements. Evidence for this TUI is limited to stand-ins with real tmux.
The per-CLI decisions and captured probes below describe the
Claude, Codex and `agy` implementation; their restrictions do not select Pi's behavior.

**Status.** `Designed` on 2026-11-30 from the owner's requests of that day. Two independent
reviews returned "ready after changes". The coordinator's rulings on them are applied here, the
last one replacing Claude's end rule with the process registry after a live probe. They are
recorded in the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger). **Built
for Claude** (plan tranche T1). The browser link (T2, owner decision 6, decided 2026-12-02) is
built as the [Chat design](dashboard_chat.md#level-3-a-terminal-in-the-browser) states it (X5 to
X10), tested with the TUI stand-in and the real tmux and `ttyd`; the owner's check in a browser
(plan T2.3) is not recorded. **Built for Codex** (plan tranche T3, 2026-12-02: the Codex
statements of N3 to N12; T3.6 not needed). Its live check L1-Codex ran on 2026-12-02, stage 1
by hand and stage 2 through the product, and one further call on 2026-12-03, with no terminal
answer; what it did not show live is
covered by stand-ins only (*What is true today*). **Built for `agy`** (plan tranche T5,
2026-12-02: [The `agy` Client](#the-agy-client), AG1 to AG12; T5.8 not needed). Its live check L3
ran two hand stages and then stage C through the built turn on 2026-12-02, with no terminal
answer; what it did not show live is covered by stand-ins only (*What is true today*). By the
owner's choice of 2026-12-03 ([open decision 1](#open-decisions-for-the-owner-or-the-coordinator),
decided (b)), the launch directory is trusted for the TUI's session (AG1), in the interactive turn
and in the fork step; and by the coordinator's decision of the same day, a read-write client holds
the start grace (N5). Both are built. The session-only trust ran live through the built turn on
`agy` 1.5.23 (L3 stage D, 2026-12-03), and through the fork step on the same release (the fork
plan's L2); the hold of the start grace and a dialog shown all the same are covered by stand-ins
only. **Typed lines in `activity.txt`** (N9; plan T4.1) are built for Claude and Codex, tested
with stand-ins only; `agy` has none (N9). The usage rule after L2 (plan T4.2) is not built.
The plan orders the work and holds the ledger, the live checks and the owner's decisions. This
page is not copy-safe guidance; the [providers spec](../../specs/providers.md#interactive-task-turns-run---chat)
owns the built behavior.

**What is true today.**

- Under `run --chat`, a `:delivery :two-turn` call bound to `claude_unrestricted_workspace`,
  `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` or the built-in `agy` runs
  its task turn in its CLI's TUI in a private tmux server, as N1 to N12 and, for `agy`, AG1 to
  AG12 state; an `agy` call only with a `:timeout-sec`, in any directory, its launch directory
  trusted for the TUI's session (AG1). Every
  other non-Pi call runs as before: a two-turn `agy` call that cannot opens its task launch's input,
  other two-turn calls run headless, each with its console line and reason. A task of one word
  runs its task launch for those three CLIs (N4). Pi's `pi`, `pi_metered` and
  `pi_plain` rows follow the Pi contract above instead.
- Verified against the real `claude` 2.1.333 (*Live*: L0, the registry probe, and L1's two runs
  on 2026-11-30, on commit `ea8b87226`): the end rule with a background agent and a background
  shell command, the read-write hold, typing during and after a turn, the hang-up and its cleanup,
  and the headless resume of the TUI-made session keeping its context. The end path's later changes (the live-call registration, the turn's records, where the hang-up and the console line sit, the reservation's removal) have run against stand-ins only. A config home
  taken from `CLAUDE_CONFIG_DIR` is covered by stand-ins only (L1 used `HOME`'s `.claude`). The rest
  is covered by the stand-in TUI in real tmux ([Not Established](#not-established)).
- The installed Claude Code has since updated itself to 2.1.334. The re-check of plan T3.0 ran
  the end path, moved behind its reader, on it in two calls (2026-12-02): a background command
  held the turn (the registry read `shell` in one call and `waiting` in the other), nothing was
  left after the hang-up, the contract launch resumed the pinned session and committed, and the
  record files were as required. T3's later changes to the shared path (the one-word refusal,
  the record of a store that cannot be read) are covered by stand-ins only.
- For Codex, verified against the real `codex-cli` 0.172.0 with `gpt-6-luna` at `low` (L1-Codex,
  2026-12-02: one TUI turn by hand, then five calls through `run --chat` on the code as built):
  the claim (the pane's `codex` process holds the root rollout and its writer lock until the
  hang-up, and nothing outside the client's session holds either); no dialog in a new scratch
  directory outside git; the hang-up (the client gone within 0.2 second, nothing written as it
  exits, no process of its session, server or reservation left, so T3.6 is not built); the
  contract launch resuming the claimed session, appending to the same rollout and committing a
  word given only in the task turn; a switched session (`/new` and a prompt) failing
  `interactive_session_switched`; the fallback after the start grace, when the CLI showed its
  sign-in screen; and the record files. A further call (2026-12-03, on `main` at `d8f19097f`;
  plan ledger) verified, in a call held by a read-write client: a line typed during a turn
  joining it as a further `UserMessage` item, a line typed after an end starting a new turn, an
  Esc giving `turn_aborted`, which counts as an end, and the record's `typed` reading 3 for three
  lines submitted; the hold and its release with typed turns; and that the agent's own commands
  carry the result locator (each a child of the pane's `codex`, in a session and process group of
  its own, with no terminal).
- For Codex, answered in part: a command still running after an interrupted turn wrote no line
  and started no turn while it was watched (11 seconds), and was gone with the client at the
  hang-up; whether a command's finishing starts a turn was not seen.
- For Codex, covered by stand-ins only: sub-agent threads (the model started none), a goal's
  turns, `codex queue`, and a home taken from `CODEX_HOME`.
- Observed live and not acted on: the contract launch reports the thread's running total over
  both turns (N12); a background command the agent started with `&` was never seen running after
  its tool call and its file never appeared, in both checks, so such a command appears to end with
  its tool call (inferred, N5). The start grace ended a client that had not taken the task
  although a read-write client was attached (N5, *Start grace*); acted on since 2026-12-03: a
  hold now covers the start grace.
- For `agy`, verified against the real `agy` 1.5.22 with `gemini-4-hydrogen` at `low` (L3,
  2026-12-02). By hand, on the CLI alone: the terminal status and its values, the lock the CLI's
  own process holds and its move after `/fork`, the hang-up, and a headless resume after it.
  Through `run --chat` on the code as built (stage C), two calls: an unattended one whose task
  started a subagent and a daemon (the rule waited for the subagent's report turn and ended the
  turn with the daemon running; nothing of the client, the daemon included, was alive half a
  second after the hang-up, so T5.8 is not built), and one held by a read-write client with lines
  typed during and after a turn, an Esc and a key typed after the end (nothing ended while it was
  attached; the rule ended the turn about 3 seconds after the detach); in both the contract
  launch resumed the claimed conversation and committed a word given only in the task turn, and
  the records were as AG9 states. Stage D on 1.5.23 (2026-12-03), two unattended calls, one from a
  symlinked path: the launch directory trusted for the session through the built turn, with no
  dialog in a directory never trusted, the owner's `settings.json` byte-identical with the same
  mtime, the contract launch resuming and committing, nothing left at the hang-up.
- For `agy`, covered by stand-ins only: a trust dialog shown all the same and refused through the
  built turn (the hand steps saw the dialog with the CLI alone, without the setting), a workspace
  holding `.agents/hooks.json`, a hold of the
  start grace, the sign-in case, the notices of a stalled rule, a
  compacted transcript, the `finish` ending, a replaced index, signals and `resume` beside a
  client a killed run left, `/fork` through the built turn, two clients in one directory, and the
  fallbacks. Stated limits: an index replaced under another database's log, the agent's output
  quoting the trust sentence before the claim, a transcript rewritten in place.
- For `agy`, observed live and stated as a limit: a turn interrupted with Esc never reads `done`
  (the status read `idle` and the transcript ends on a `CANCELED` row), so the call stays open
  until a further line's turn ends or the timeout (E13).

**What it owns and what it consumes.** It owns the contracts N1 to N12 below. It consumes the
following without changing what they promise:

- two-turn delivery's launch sequence, crash rule and usage merge (D3 to D6 of its design);
- the interactive tmux adapter and its durable reservation
  (`orchestrator/providers/interactive_terminal.py`, `_interactive_terminal_lifecycle.py`);
- the native-store module (`orchestrator/providers/native_store.py`);
- process ownership, the readable stream and metering by default from
  [run visibility](run_operator_visibility.md) (P1 to P3, V1 to V3, M1 to M3);
- open input, the Chat tab and the browser terminal from the [Chat design](dashboard_chat.md)
  (I1, A1 to A5, X1 to X10).

Each contract that changes specified behavior names its spec under [Spec Impact](#spec-impact);
the spec edit lands with the code.

**How statements are grounded.** Code statements name a file and a symbol, read at `8982d01b`
and `main` as merged on 2026-11-30. The other sources are marked:

- *Help*: a statement taken from `--help` of the installed CLIs (`claude` 2.1.332, `codex-cli`
  0.172.0, `agy` 1.5.20).
- *Store*: read on this machine from files these CLI versions wrote in the owner's earlier
  sessions. The scripts print key names, enum values, booleans and counts only, never content.
- *Proxy*: evidence from the agent web UI proxy, which drove the TUIs of the same three versions
  in tmux. It was removed from this repository at `8a940a1d` (read at `8a940a1d~1`).
- *Measured*: a check run here with tmux 3.4 and no provider.
- *Live*: L0 (the two TUIs started without a prompt) and the registry probe (two Claude task
  turns, USD 0.012 priced), both run by the coordinator on 2026-11-30 with `claude` 2.1.333 and
  `codex-cli` 0.172.0. Their terms and results are in the plan's
  [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger).

The design agent launched no provider CLI beyond `--help` and `--version`. What none of these
sources shows is under [Not Established](#not-established), and no contract assumes it. How the earlier phased design and two-turn delivery led here is told in the
plan's [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger).

## The Answer In Short

**What interactive mode will be.**

- In a run started with `--chat`, a `:delivery :two-turn` call bound to a supported built-in
  runs its task turn in the CLI's own TUI. The TUI runs inside a private tmux server owned by the
  attempt. A person attaches with one `tmux` command, to watch it or to type into it.
- The runtime ends the client once the task turn has an end marker in the session's transcript
  and Claude's own process registry has read `idle` for a few seconds (for Codex, its rollout's
  turn end; for `agy`, the status the CLI writes to its terminal, with two witnesses). While a
  person is attached with a read-write client, the turn is held open.
- It then sends the contract, and one correction if the result does not validate. Both are two-turn's
  existing headless launches that resume the same session.
- The program, its digests, the effect, the memo and the typed result are those of the same call
  run headless.
- Claude Code first, then Codex, then `agy` ([The `agy` Client](#the-agy-client)), whose call
  also needs a `:timeout-sec`; its launch directory is trusted for the session (AG1).

**Whether the coordinator's reading holds.** It holds that interactive mode is the provider's own
interactive client in tmux, that a person can attach and type, and that the workflow still gets
its typed result. One correction: the client lives for the task turn, not for the whole call.
The second turn is in the same session but is not typed into the same client. Typing it would
need:

- a key grammar per CLI;
- an end signal for every turn;
- metering from the store for every turn.

It would also race a person typing into the same input box. Resuming the session headless
reuses launches that were already probed against all three CLIs. Typing the contract is kept as
an owner choice ([Owner Decisions](#owner-decisions), 1).

## What Exists Today

This table is the code as read at `8982d01b`, before tranche T1; the Status above and the per-CLI
table below say what T1 built.

| Fact | Where |
| --- | --- |
| The adapter runs one interactive client in a private tmux server per attempt (socket `/tmp/orc-peer-<token>/tmux.sock`, mode 0700, owner uid), started with the attempt's environment and `-f /dev/null`. The pane runs a helper that records its pid, process group and start time in `client.json`, then execs a `sh -c` wrapper that runs the CLI as its child and writes the child's exit status to `provider.exit-status`. The adapter offers text by `load-buffer` and `paste-buffer -p` plus declared keys. It ends the client either by a typed close text and natural exit (`join`) or by `abort` (SIGTERM, 0.2 s, SIGKILL, `kill-server`). Its backend "never reads or interprets pane text" | `InteractiveTerminalTurnQueueAdapter`, `_TmuxInteractiveTerminalBackend.start_pane`, `lifecycle._pane`, `stop_group` |
| The adapter knows only whether the process is alive or has exited (`pane_process_status`). It has no notion of a turn | same |
| Phased delivery starts the client with the task as its `${PROMPT}` argument and pastes the contract turn at once. It learns that the contract turn is done when the agent runs `orchestrator provider-materialization-submit` | `PhasedProviderAttemptCoordinator`, `provider_phased_delivery/coordinator.py`; `EvaluatedPhasedBindings._compose` |
| Only the built-in `codex` template declares `interactive_session_support`: `codex --model ${model} --config model_reasoning_effort=${reasoning_effort} --dangerously-bypass-approvals-and-sandbox ${PROMPT}`, submit keys `ENTER ENTER`, close text `/exit` | `registry.py` (`codex_provider`) |
| `prepare_interactive_invocation` passes `secrets_context.child_env` and does not apply the template's `env_unset`, the rule that keeps `agy` away from the parent's Google credentials. Only `_build_process_environment`, on the headless path, applies it. No built-in `agy` template declares a client today, so nothing leaks yet | `executor.py` |
| Two-turn delivery: launch 1 is `fresh_command` with the task slice `T1`. Launches 2 and 3 are `resume_command` with the session id launch 1 printed, carrying the contract slice `T2` and then the correction. One deadline; the streams are appended; `usage.json` is merged (Claude and Codex `last`, `agy` `sum`). Probed on the three CLIs on 2026-11-30 | `launch_two_turn`, `_timed_launch`, `workflow/evaluated/providers.py` |
| `--chat` belongs to the invocation and is not stored. It opens the input of plain `claude_unrestricted_workspace` calls. Two-turn calls ignore it (`launch_two_turn` takes no `chat`) | `specs/providers.md` "Open-input calls"; `effect_execution._dispatch_provider` |
| P2: `resume` and `invalidate` refuse while a live process's environment carries the attempt's result locator (`ORCHESTRATOR_OUTPUT_BUNDLE_PATH`). Phased attempts and agent turns are exempt and clean up after themselves | `resume_prefix.refuse_live_attempts`, `RESUME_EXEMPT`, `attempt_processes.py` |
| The spend cap refuses a capped call with `spend_cap_unmetered` (cause `attempt_unmetered`) when any earlier provider attempt of the run has no complete priced usage | `spend_cap.check_spend_cap`, `pricing.py` |
| The native-store readers find a Claude session file by id under `<CLAUDE_CONFIG_DIR or ~/.claude>/projects/*/<id>.jsonl`, and a Codex rollout under `<CODEX_HOME or ~/.codex>/sessions/**`, taking the home from the orchestrator's own environment. They prove an agent turn complete by strict lineage rules | `native_store._Claude`, `_Codex` |
| The browser terminal unsets the result locator and the names of a surrounding Claude Code session (`SESSION_UNSET`) in the command it runs | `orchestrator/dashboard/terminal.py` |

**What the CLIs and their stores show.**

- *Help*, Claude Code:
  - It starts interactive by default, and `[prompt]` is its initial prompt.
  - `--model`, `--effort`, `--permission-mode` and `--session-id <uuid>` are general options, not
    print-only.
  - The workspace trust dialog is skipped in `-p` mode and when stdout is not a terminal, so a
    TUI shows it.
  - `--bg` and `claude attach` run a background session that Claude Code itself owns.
- *Help*, Codex (`codex-cli` 0.172.0, read again on 2026-12-02):
  - `codex [OPTIONS] [PROMPT]` starts the TUI with an initial prompt. The same position takes a
    subcommand (`codex [OPTIONS] <COMMAND> [ARGS]`; 27 names and two aliases, among them `update`,
    `logout`, `apply` and `review`), so an argument that is exactly one of those words would be
    that subcommand and not a prompt. This is read from the usage lines and was not tried.
  - `--no-daemon`: "Run without the shared background server, even if it is already running".
    `--model`, `--config <key=value>` and `--dangerously-bypass-approvals-and-sandbox` are options
    of the TUI as well as of `codex exec`.
  - `--skip-git-repo-check` and `--trust` are listed only under `codex exec`. No flag fixes a
    session id or names a session.
  - `codex exec resume [SESSION_ID] [PROMPT]` reads the prompt from standard input when it is `-`.
    `codex fork [SESSION_ID]` forks a session in the TUI. `codex resume` has
    `--include-non-interactive`, so the CLI tells the sessions `exec` made from the TUI's.
  - `codex queue --thread <id> --message <text>` queues a message for an existing session from
    another process.
  - `codex migrate-rollouts` reads "Inspect or migrate legacy local sessions to paginated thread
    history".
- *Help*, `agy`: `-i/--prompt-interactive` reads "Run an initial prompt interactively and
  continue the session"; `--settings` takes "Settings for this session only, never saved".
- *Store*, Claude: 20 transcripts hold a row with `entrypoint` `cli` and version 2.1.332.
  - A turn ends with a `system`/`turn_duration` row. An interrupted turn has none; the user row
    `[Request interrupted …` is its end.
  - Row rules cannot tell from the transcript alone whether a session has work outstanding.
    Turns start with an `isMeta` row and no person's prompt (1,297 cases, first review), and a
    background report delivered during a turn arrives as `queue-operation` rows or a
    `queued_command` attachment (second review).
  - Within 3 seconds of an end, 34 turns started that no person started (27 within 1 second).
  - A user row that starts a turn names who started it in `turnOrigin`: `human` 2,147,
    `task_notification` 1,469, `peer` (a message from another Claude session) 362, and 13 others.
  - Assistant rows that share a `message.id` carry equal `message.usage` (13,815 of 13,815
    messages written as several rows), so summing per row would count a message more than once.
  - Every assistant row names `message.model` (36,955 rows).
  - Transcripts also hold `cost-state` rows (`totalCostUSD`, `modelUsage`; 78 rows).
  - The repository's agent-session reader (`_Claude().head()`) reads 12 of 15 of these
    transcripts as an open turn.
- *Recorded*, a headless Claude run: the one-shot stream of
  `tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl` has three `result`
  lines. Each follows a `system`/`background_tasks_changed` event whose `tasks` list holds 2, 1
  and 0 tasks, and the process ends after the third. So this headless call went on until no
  background task was left.
- *Store*, Claude's per-process registry: `~/.claude/sessions/<pid>.json` exists for interactive
  processes (14 files), with `pid`, `procStart`, `sessionId`, `cwd`, `kind` `interactive` and
  `status`.
- *Live*, L0 (no prompt, no model turn; 4 Claude and 4 Codex launches):
  - In a never-opened git repository under the home directory, both TUIs stop at a trust dialog.
    Claude's default choice is "No, exit"; Codex's is "Trust and continue".
  - In a new directory outside git, including one shaped like the referee workflow's
    (`~/Documents/ptycho-referee/<new>/reviews/r1`), and in a new subdirectory of a trusted
    repository, neither shows a dialog and both reach their prompt.
  - No Claude transcript for the pinned id and no new Codex rollout appeared in 12 seconds
    without a prompt.
  - Claude's registry file appears once the TUI is at its prompt, naming the pinned id with
    `status` `idle`. It does not appear while the trust dialog shows. A typed `/clear` changes its
    `sessionId`. It is removed when the client ends.
  - `kill-pane` ended Claude within 1 to 2.5 seconds and Codex within 1 second, every time.
    `~/.claude.json` still parsed, and `~/.codex/config.toml` was unchanged.
  - At start the pane holds its shell and `claude`, or its shell, `node` and `codex`, all in the
    pane's process group.
  - Claude's status line reports a peer agent: a TUI the run starts registers for messages from
    the owner's other Claude sessions.
- *Live*, the registry probe (two task turns of `claude-haiku-5-5` at effort `low`):
  - The prompt passed as the command's argument is submitted: `idle` at 2.5 seconds, `busy` at 3.
    The pinned id names the transcript, which appeared at 4 to 4.6 seconds.
  - Turn 1 starts a background `sleep 20` and ends. The registry reads `busy` during the turn,
    then `shell` from the turn's `turn_duration` (7.7 s) while the command runs. It reads `busy`
    again at 26.1 s, when the report is queued and the session starts its next turn by itself,
    and `idle` at 28.7 s with that turn's `turn_duration`. It stayed `idle` to 75 s.
  - Turn 2 starts a background `sleep 3` that finishes during a foreground `sleep 12`. The report
    is enqueued at 8.6 s and removed at 18.2 s without a turn of its own. The registry reads
    `busy` throughout, then `idle` at 19.2 s, 0.1 s before the one `turn_duration` row.
  - Values seen: none (starting), `idle`, `busy`, `shell`, and once `waiting` (below). The registry
    was never `idle` while the session had work outstanding.
- *Store*, Codex (read on 2026-12-02). The TUI's rollouts are those whose `session_meta`
  names `originator` `codex-tui`. Of 0.172.0 there are 8 with `source` `cli` (the terminal client;
  13 turns), 3 with `source` `vscode` (17 turns) and 6 written by sub-agent threads. Of 0.164 to
  0.170 there are 57 (`cli` 33, `vscode` 24; 1,097 turns). Counts below are over all 68 `cli` and
  `vscode` files (1,127 turns, 1,120 turn ends) unless a version is named.
  - *The file.* `<home>/sessions/YYYY/MM/DD/rollout-<local time>-<id>.jsonl`. Every line has
    `timestamp`, `ordinal`, `type` and `payload`. The first line is `session_meta` (19 to 28 KB
    in the 0.172.0 files), with `id` (the id in the file name), `session_id`, `cwd`,
    `timestamp`, `source`, `originator`, `thread_source`, `cli_version` and `history_mode`. A
    root thread has `id` equal to `session_id`. A sub-agent thread has its own `id`, the root's
    id in `session_id` and in `parent_thread_id`, and a `source` object.
  - *The format is the current one.* `history_mode` is `paginated`, with an `ordinal` on every
    line, in 2,651 rollouts, among them every one written by 0.150 or later (2,478). It is
    `legacy` in the other 1,158, all older. So `migrate-rollouts` concerns old sessions; this
    version writes paginated history as JSONL files. `~/.codex/thread_history_1.sqlite` (5.4 GB),
    `queue_1.sqlite` and `goals_1.sqlite` exist beside them.
  - *When the file appears.* `session_meta.timestamp` is the thread's creation. The line is
    written 0 to 12 seconds later, and the first `UserMessage` item 1 second after the line (8 of
    8). This agrees with L0, which saw no file before a prompt.
  - *A turn* is bracketed by `event_msg` lines: `task_started`, with a `turn_id` and
    `turn_attribution.turn_trigger`, and `task_complete` or `turn_aborted` with the same
    `turn_id`. All 9 aborts have the reason `interrupted`; the installed binary also names
    `replaced`, `review_ended` and `budget_limited`. Two files end inside a turn. In 5 places, all
    in `vscode` files, a `task_started` follows a turn that never got its end.
  - *What starts a turn.* `turn_trigger` is `user` in 716 turns, `goal` in 409 and
    `daemon_recovery` in 2, and has no other value: no turn was started by a sub-agent's message
    or by a command finishing. 300 of the `goal` turns and 1 of the `daemon_recovery` turns hold
    no `UserMessage` item. Of the 405 `goal` turns that follow an end, 397 start within 1 second
    of it with no line between. The other 8 follow a `thread_settings_applied`, a `response_item`
    message and a `thread_goal_updated`, written within the same second as the start, 0 to 1,604
    seconds after the end: a person resuming the goal.
  - *What follows an end.* Of the 1,054 gaps between an end and the next `task_started`, 399 hold
    no line, 640 hold only `thread_settings_applied`, 7 hold a late `item_completed` before the
    settings line (4 of a `CommandExecution`, 3 of `SubAgentActivity`), and 8 hold the goal
    sequence above. A `thread_settings_applied` that a start follows precedes it by at most 0.1
    second (655 of 655), so it belongs to the next submission. The line is not only written
    there: 647 lie inside turns, among them one in the first turn of a session, after its
    `turn_context` (*Live*, stage 1). Three files end after their last
    end with a `CommandExecution` item (2) or settings lines (1). Between an end and the next
    `task_started` there is no reasoning item, no tool call or tool output, no `token_count` and
    no `token_usage_record`; the only `response_item` there is the goal sequence's message.
  - *A message typed during a turn* joins it as a further `UserMessage` item with no new
    `task_started`: 273 turns hold two or more, 546 hold one.
  - *The first message.* Two user-role `response_item` messages precede the first `UserMessage`
    item. The first is text the CLI injects; the second has the item's text (8 of 8, 0.172.0
    `cli`). A `UserMessage` item has `id`, `type`, `client_id` and `content`, whose blocks have
    `type`, `text` and `text_elements`.
  - *Sub-agents.* All 6,963 `inter_agent_communication_metadata` lines lie inside an open turn of
    the receiving thread and have `trigger_turn` false. That line names no thread: its payload is
    `trigger_turn` alone, and the `agent_message` item beside it names agents by path.
  - *What names a sub-agent's thread.* The parent writes a `SubAgentActivity` item with the
    thread's id in `agent_thread_id` (a UUID, 45 of 45 in 0.172.0) and a `kind` of `started`,
    `interacted`, `completed` or `interrupted`. The store holds 209 sub-agent rollouts of 0.164
    or later. In 207 the `session_id` is the parent's id. The other 2 are sub-agents of
    sub-agents and carry their parent's `session_id`, the root's, as all 141 such rollouts of
    any version do.
  - *When a sub-agent's rollout appears.* Its first line is written within 0.06 second of the
    parent's first `SubAgentActivity` item for it: 0.00 to 0.02 second after in all 6 threads of
    0.172.0, and between 0.09 second before and 0.06 second after in 138 of the 139 of 0.164 to
    0.170 whose parent's rollout is in the store (the other is a resumed session). Its first
    `task_started` comes in the same hundredths. A root thread differs: its first line waits for
    the first prompt, as above.
  - *Lines reach the file as they are stamped.* In 269 TUI rollouts of 0.164 or later the file's
    modification time is within 2 milliseconds of its last line's `timestamp`, also in the 11
    that running processes hold while idle. That is measured for the last line of each file only.
  - *Lines that are not JSON.* 17 complete lines in 5 TUI rollouts begun by 0.160.0 to 0.164.0
    are not JSON. None is in the 46 begun by 0.165 or later (182,350 lines).
  - *A usage limit* is recorded nowhere: `rate_limit_reached_type` and `spend_control_reached`
    are null in all 98,381 `token_count` lines of the TUI rollouts of 0.164 or later.
  - *Usage and model.* `token_count.info` holds `total_token_usage` and `last_token_usage`, each
    with `input_tokens`, `cached_input_tokens`, `cache_write_input_tokens`, `output_tokens`,
    `reasoning_output_tokens` and `total_tokens`, beside `rate_limits`. 0.172.0 also writes one
    `token_usage_record` per response with `usage`, `turn_token_usage` and `thread_token_usage`. A
    sub-agent thread keeps its own. Each turn has a `turn_context` with `model`, `effort`, `cwd`,
    `approval_policy` and `sandbox_policy`.
- *Measured*, Codex processes (2026-12-02): the owner's four running TUI sessions of 0.172.0,
  none started with `--no-daemon`, and two `codex app-server` processes, read from `/proc` as
  counts and booleans.
  - Each TUI's `codex` process is in the process group of its parent `node` and holds its
    session's rollout open for appending, while idle too: in all four the session's last turn
    event was a `task_complete`. It holds `thread-writer-locks/<id>.lock` for the same id, so the
    CLI keeps one writer per thread. Its `/proc/<pid>/fd` is readable by the same user.
  - Two of them hold four rollouts each: the root and three sub-agent threads whose turns had
    completed.
  - Each has one child, `codex-code-mode-host`, which leads a process group of its own inside the
    TUI's session.
  - The two `codex app-server` processes run under systemd, one the child of the other, each
    leading its own session with no terminal. The child holds the rollout and the writer lock of
    a `vscode` session. This is the shared background server that `--no-daemon`'s help names.
  - The installed binary's strings hold the config key `check_for_update_on_startup`.
  - `~/.codex/models_cache.json`, fetched that day by 0.172.0, lists `gpt-6-luna` for the
    ChatGPT login with efforts `low` to `max`. It is the cheapest Codex model in the repository's
    price table. The catalog gives it sub-agents (`multi_agent_version` `v2`) and the
    `unified_exec` shell.
  - These processes were not started with `--no-daemon`, and none of them was in a turn when it
    was read. The stage 1 run below shows the same holder under that flag and during a turn.
- *Live*, L1-Codex stage 1 (2026-12-02, `codex-cli` 0.172.0 on the ChatGPT login): one TUI turn
  started by hand with the row of N3 and its prompt last, `gpt-6-luna` at effort `low`, in a
  private tmux server, a clean environment and a new directory outside git; a watcher sampled
  five times a second. The prompt asked for one shell command of 5 seconds and a one-word reply.
  Its terms and result are in the plan's
  [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger).
  - *The processes.* The pane's shell leads the session and its process group, and `node` and
    `codex` are in that group. The environment had no `SHELL`, so tmux ran the pane's command
    through the login shell of the password file, `bash`. For about a second at start `codex`
    ran `git` children in the same group.
  - *The holder.* The `codex` process held `thread-writer-locks/<id>.lock` from 3.5 seconds, as
    an open file with a write lock, and the root rollout from its first line at 4.1 seconds
    until the client ended. No process outside the session held either. The same process holds
    `thread_history_1.sqlite`.
  - *The launch.* The prompt given as the last argument was submitted with no key pressed, and
    no screen stood before it. The rollout's first line came 4.1 seconds after the start and
    the task's `UserMessage` item at 5.4 seconds.
  - *The lines.* The turn wrote 24 lines, each in the envelope of
    [Codex Rollout Lines](#codex-rollout-lines), with `turn_id` where the table says, the
    rollout's id in the `thread_id` of every `item_completed`, and the requested model and
    effort in `turn_context`. The first turn holds a `thread_settings_applied` after its
    `turn_context`. Nothing was written after `task_complete`, also not at the hang-up.
  - *When a line reaches the file.* Every line was in the file at the first sample after its
    `timestamp`, so within about a quarter of a second.
  - *The helper.* `codex-code-mode` appeared with the first tool call, at 8.2 seconds, as a
    child of `codex` in a process group of its own inside the pane's session.
  - *The agent's command.* The shell command the agent ran was a child of `codex` in a session
    and a process group of its own, with no terminal. It was outside the client's session.
  - *The hang-up.* `kill-pane` came 10 seconds after the turn's end. At the next sample, 0.2
    second later, no process of the session was left, `codex-code-mode` included, and none held
    the rollout or the lock. The command had finished 11 seconds earlier, so what a hang-up
    does to a command that is still running was not seen.
  - *What it left in the store.* The rollout, the lock file with no holder, a few more lines in
    `history.jsonl` and `session_index.jsonl`, and `-shm` and `-wal` files beside four of the
    CLI's databases. `config.toml` was byte-identical.
- *Store*, trust and dialogs, read as booleans:
  - Claude has accepted the trust dialog for `/home/ollie/Documents/PtychoPINN`, and Codex marks
    it `trusted`.
  - Neither CLI knows `/home/ollie/Documents/ptycho-2026`, `/home/ollie/Documents/ptycho-referee`
    or any directory under the latter.
  - The owner's Claude settings set `skipDangerousModePermissionPrompt`.
- *Proxy*:
  - End markers it used: Claude, a `system/turn_duration` row with no later assistant row; Codex,
    `task_complete` or `turn_aborted`; `agy`, step status 3 in `conversations/<id>.db`, read as
    undocumented protobuf fields, where a reply still being generated has a status above 3 (fix
    `085a7a49`).
  - Dialogs: Claude Code's trust dialog defaults to "No, exit" (fix `7d89405a`). `agy`'s trust
    dialog is answered by `--settings '{"trustedWorkspaces": [cwd]}'`.
  - Launch and input: Codex was launched with `-c check_for_update_on_startup=false`. A pasted
    message and one Enter reached all three TUIs.
- *Measured*, tmux 3.4:
  - `new-window` refuses a command whose words add up to about 16 KiB, with "command too long".
    One 16,324-byte argument beside about 40 bytes of other words is accepted; one more byte is
    refused. Phased delivery passes its task in that list, so a phased task near that size cannot
    start. That is a latent defect of phased delivery, which has never run live; this design does
    not change it.
  - A pane gets every variable of the environment its server was started with, except `PATH`,
    which comes from the client that creates the window (T1.2). The adapter therefore creates the
    pane with the server's environment, so the pane has exactly that environment.
  - `kill-pane` ends the `sh -c` wrapper, which then writes no exit-status file. The CLI it runs
    as a child loses its terminal, and on this machine (Linux 7.0) it is not reliably sent SIGHUP
    as well: the stand-in saw its terminal read fail with no SIGHUP in about half of the hang-ups
    (T1.2).

### Codex Rollout Lines

The envelope of each kind of line that the Codex rule reads or the Codex stand-in writes, read
from the 17 TUI rollouts of 0.172.0 (8 `cli`, 3 `vscode`, 6 sub-agent) as kinds and key names.
Every line is an object with `timestamp`, `ordinal`, `type` and `payload`; some also have
`metadata`. A kind is named either by the line's own `type`, or, when that is `event_msg`, by
`payload.type`. An item's kind is in `payload.item.type`.

| Kind | Where its name sits | `turn_id` | Other keys the rule or the stand-in uses |
| --- | --- | --- | --- |
| `session_meta` | `type` | no | `id`, `session_id`, `cwd`, `timestamp`, `source`, `originator`, `thread_source`, `cli_version`, `history_mode`. A sub-agent's also has `parent_thread_id`, in `payload` and again in `payload.source.subagent.thread_spawn` |
| `turn_context` | `type` | yes | `model`, `effort`, `cwd`, `approval_policy`, `sandbox_policy` |
| `response_item` | `type` | no | `payload.type`: `message` (with `role` and `phase`), `reasoning`, `function_call`, `function_call_output`, `custom_tool_call`, `custom_tool_call_output`, `agent_message`, `additional_tools` |
| `token_usage_record` | `type` | yes | `thread_id`, `session_id`, `usage`, `turn_token_usage`, `thread_token_usage` |
| `inter_agent_communication_metadata` | `type` | no | `trigger_turn` |
| `world_state` | `type` | no | `full`, `state`. Seen inside turns only: once with `full` true in a file's first turn, and later with `full` false |
| `task_started` | `payload.type` | yes | `turn_attribution` (with `turn_trigger`), `root_turn_id`, `started_at` |
| `task_complete` | `payload.type` | yes | `root_turn_id`, `completed_at`, `last_agent_message` |
| `turn_aborted` | `payload.type` | yes | `reason`, `root_turn_id`, `completed_at` |
| `item_completed` | `payload.type` | yes | `thread_id`, `item` (with `id` and `type`; a `UserMessage` item's `content`, *Store*) |
| `token_count` | `payload.type` | no | `info` (with `total_token_usage`, `last_token_usage`), `rate_limits` |
| `thread_settings_applied` | `payload.type` | no | `thread_id`, `thread_settings` |
| `thread_goal_updated` (0.164 to 0.170 only) | `payload.type` | no | `threadId`, `goal` (with `status`) |

- Item kinds seen: `UserMessage`, `AgentMessage` (with `phase`), `Reasoning`, `CommandExecution`,
  `SubAgentActivity` (with `agent_thread_id` and `kind`), `ImageView`, `Extension`.
- `thread_id` is the id of the thread the rollout belongs to: `session_meta.id`, which in a
  sub-agent's rollout is not the `session_id`. `native_store._codex_check_item` requires that
  equality of an `item_completed` line, and it holds in all 941.

## Decisions

### N1. How an author asks for it: `--chat`, no source change

`run --chat` and `resume --chat` already mean "let a person reach this run's live calls". Under
the flag:

- A plain call of `claude_unrestricted_workspace` opens its input, as it does today
  ([I1](dashboard_chat.md#the-prerequisite-a-call-whose-input-stays-open)).
- A `:delivery :two-turn` call runs its task turn in an interactive client (N2) when its
  provider is a built-in with a row in the interactive launch table (N3).

The two sets of calls are disjoint: one flag, no conflict.

**The switch is `--chat` given explicitly.** Open input is the default of `run` and `resume`, so the
first effect above needs no flag; the interactive task turn does, and a run with neither flag keeps
its two-turn calls headless with open input
([dashboard_chat, owner decisions](dashboard_chat.md#owner-decisions)).

- **One console line per call.** Under `--chat` each two-turn call prints, as it starts, one line
  saying whether its task turn runs interactive and, when not, why (the reason code and a
  sentence): `two-turn task turn: <interactive | open input | headless> [<code>] <sentence>`, the
  interactive one ending with the command that attaches to type. A call whose client did not take
  the task (`interactive_task_not_taken`) has printed its interactive line already, so it prints a
  second one for its fallback, with that reason. The Chat tab shows `interactive` for a live
  interactive row (N10); a call that is not interactive keeps its open-input reasons there.
- **Unchanged:**
  - the program and the program digest;
  - every step's input digest (`delivery: "two-turn"` is already in the policy, and `--chat` is
    not stored);
  - the effect class (`provider`) and the memo record;
  - `prompt.txt` (`C`, as for two-turn) and the bytes of the task (`T1`) and of the contract
    (`T2`);
  - the validation and commit of the typed result, and agent pins.

  A run started without `--chat` can be resumed with it, and the reverse.
- **A call interactive mode cannot carry runs headless,** as two-turn does today, with its
  reason:
  - the template has no row (`interactive_unsupported_template`);
  - the command tmux would receive is 16,000 bytes or longer (`interactive_task_too_long`, N4);
  - `T1` begins with `-`, which the CLI could read as an option
    (`interactive_task_leading_dash`);
  - `T1` is one word, which the CLI could read as one of its commands
    (`interactive_task_one_word`, N4);
  - the run has a spend cap (`interactive_capped_run`, N12);
  - `tmux` is not on `PATH`, or its private server's reservation or adapter cannot be set up,
    before anything has launched (`interactive_tmux_unavailable`);
  - the client did not take the task (`interactive_task_not_taken`, N5).

  This is not a fallback in delivery: the bytes, the session and the contract launches are the
  same. Only the transport of the task turn differs.
- **Why not the alternatives.**
  - A call keyword (`:interactive true`) or a new delivery value would enter the policy, so
    switching a running workflow to interactive mode would be an edit that reruns its calls.
    Interactivity concerns the operator, not the program.
  - A template binding (`<name>_interactive` in `providers.json`) changes the binding, and with it
    the identity. It also multiplies the `_metered` and `_plain` twins, for the reason two-turn's
    D1 rejected.
  - A second flag (`--interactive`) would duplicate `--chat`'s meaning.
- **Experiments are unaffected.** An experiment launcher never passes `--chat`, so experiment
  calls stay headless.
- **What it costs.** A run cannot make only some calls interactive. A per-call selection can be
  added later as a keyword without moving an existing identity
  ([Owner Decisions](#owner-decisions), 2).

### N2. The sequence inside one attempt

| Step | What runs | Ends when |
| --- | --- | --- |
| 1, task | The CLI's TUI in the attempt's private tmux server, with `T1` as its initial prompt (N3, N4) | The session's store shows the task turn ended and idle, and no read-write client is attached (N5). Or the deadline, a signal, or the client's exit |
| 2, end the client | Hang up the pane and wait for its process group to empty, then the adapter's cleanup (N7). Copy the session's store file and write the turn's record (N9) | Process group empty, tmux server gone |
| 3, contract | Two-turn's launch 2: `resume_command` with the session id (N6) and `T2` | As in two-turn D3 |
| 4, correction | Two-turn's launch 3 when the result does not validate | As in two-turn D3 |

- Steps 3 and 4 are two-turn's code path unchanged (`launch_two_turn` after its first `launch`).
  The interactive turn replaces only `launch(task, FRESH)`, and it returns the session id that the
  resume launches need.
- The client is ended before the contract turn, so two processes never write one session.
- One attempt, one ordinal, one session, one deadline (N8) and one memo commit, as two-turn D4.

### N3. Launching each client with flags equivalent to the headless template

Interactive commands live in one table in `registry.py`, keyed by built-in template name, beside
`_TRANSPORTS`, `_FORKS` and `INTERACTIVE_CONTINUE`. They apply to built-ins only: a template that
a workflow registers under the same name has none, as with M1. The table is not
`interactive_session_support`. That field is phased delivery's admission, and declaring it on
these templates would admit them to phased delivery, which queues the contract into a running
turn.

| Template | Headless command (today) | Interactive command | State |
| --- | --- | --- | --- |
| `claude_unrestricted_workspace` | `claude -p --model ${model} --effort ${effort} --permission-mode bypassPermissions` (prompt on stdin) | `claude --model ${model} --effort ${effort} --permission-mode bypassPermissions --session-id ${SESSION_ID} ${PROMPT}` | Missing. Each flag is a general option (*Help*) |
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}` | `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort} --config check_for_update_on_startup=false ${PROMPT}` | Built (T3). Each flag is an option of `codex [OPTIONS] [PROMPT]` (*Help*), and L0 started the TUI with this command without its prompt (*Live*); L1-Codex ran it with its prompt (*Live*). The row has no `${SESSION_ID}`: Codex pins no id (N6). The built-in `codex` template's phased command is close, but it lacks `--no-daemon` and it is not this template |
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -i ${PROMPT}` | Built (T5). L3 started the TUI with this command, and `-i` submitted the prompt (*Live*). The turn adds `--settings '{"trustedWorkspaces": ["<launch directory>"]}'` before `-i`: the directory is trusted for the session only; a dialog shown all the same is refused, not answered ([AG1](#ag1-the-launch-and-the-trust-dialog)). The row has no `${SESSION_ID}`: `agy` pins no id (AG2) |

- **Working directory and policy.** The working directory is the launch directory, passed as
  tmux's `-c`; it is the same directory every launch of the attempt uses (two-turn D3). Model and
  effort come from the call's policy, as for the headless launches.
- **Codex needs `--no-daemon`.** The shared background server is a process with a session of its
  own that writes a session's rollout itself (*Measured*: here it runs under systemd and holds an
  editor session's rollout). A client that handed its session to it would leave the rollout with
  a process outside the pane, which the claim of N6 cannot see and P1 cannot end. A client that
  started one would give it the attempt's environment, and P2 would refuse `resume` for as long
  as it lived. The flag rules both out by the help's wording (*Help*). The four TUIs measured
  here were started without it and still wrote their own rollouts (*Measured*), and L0 saw the
  whole client in the pane's process group at start (*Live*). Started with the flag, the pane's
  `codex` process held the rollout and its writer lock through a turn, and no process outside
  the session held either (*Live*, stage 1).
- **Codex's update check is switched off for the launch** by
  `--config check_for_update_on_startup=false`. The key is in the installed binary (*Measured*),
  the proxy launched with it (*Proxy*), and L0 saw no update screen with it (*Live*). A screen
  that appears anyway is a dialog like any other, and the start grace turns it into a headless
  run (N5).
- **The row is selected by what the call is, not by an id.** `prepare_interactive_invocation`
  takes the launch row when a session id is given (`executor._interactive_command`), which fits
  only a CLI that pins one. With T3 it takes the row on a keyword of its own, and a session id is
  passed only to a row that has `${SESSION_ID}`.
- **Outside git.** `--skip-git-repo-check` is an `exec` option, but neither TUI shows a dialog in
  a new directory outside git (*Live*, L0), so the interactive command needs no equivalent. The
  referee panel's directories are outside git and need no trust step on this machine.

### N4. Submitting the task

- `T1` is the client's initial prompt, passed as one argument: Claude `[prompt]`, Codex
  `[PROMPT]`, `agy` `-i`. No key is typed into the client, so the task needs no key grammar.
- **A task of one word runs headless,** for every row (built with T3). By their usage lines
  both CLIs read a lone argument that is a command's name as that command (*Help*:
  `codex [OPTIONS] <COMMAND>`, `claude [options] [command] [prompt]`; not tried). Codex's
  `logout`, `update` and `apply` change the owner's login, the installed CLI and the working
  tree, and Claude's commands include `update`, `install`, `purge` and `ultrareview`. The
  runtime does not keep a list of each CLI's commands: a task with no whitespace inside it,
  after its ends are trimmed, runs headless with `interactive_task_one_word`, where it travels
  on standard input. It costs a real task nothing. Nothing was started, so the task was not
  taken.
- **The size limit is tmux's.** The pane's command, which includes the CLI's argument list, goes
  to tmux in one message. tmux 3.4 refuses one whose words add up to about 16 KiB (*Measured*).
  Before starting, the runtime measures the command it would send. At 16,000 bytes or more the
  call runs headless with `interactive_task_too_long`; nothing was started, so the task was not
  taken. The adapter, and phased delivery with it, is not changed.
- **The owner's three workflows are under the limit.** Measured from their sources (templates and
  literal inputs; the paths filled in at run time add a few hundred bytes):
  - `discuss`: templates of 324 to 632 bytes, plus `rules` (443 bytes) and `reading` (212 bytes),
    so about 2 KB at most;
  - `referee/panel.orc`: templates of 394 and 411 bytes;
  - `converge`: templates of 4,399 (`critique.md`) and 4,070 bytes (`revise.md`), plus 3,384
    bytes of inputs as JSON, so about 9 KB, the closest to the limit.

  The helper's own words add about 1 KB.
- **Exposure.** An argument can be read by the machine's other accounts in `/proc/<pid>/cmdline`,
  so the task text is exactly as visible as an `agy` call's prompt is today; the Claude and Codex
  templates send it on standard input. That is acceptable on a machine only its owner uses, and
  the guide says so.

### N5. Knowing that the task turn has ended

The runtime polls every half second and never reads pane text. It finds the CLI's files from the
client's environment: `CLAUDE_CONFIG_DIR` and `CODEX_HOME` as the call will have them, else
`~/.claude` and `~/.codex` of the client's `HOME`, never from the orchestrator's own environment.
A store file is read as complete lines from a byte cursor, so a line still being written is never
parsed.

**Claude.** The task turn has ended when all three hold:

1. *An end marker.* The transcript of the pinned session (N6),
   `<config home>/projects/*/<session id>.jsonl`, holds a `system`/`turn_duration` row or an
   interrupt marker (`[Request interrupted`) after the task's prompt row. This keeps the
   registry's `idle` before the prompt is submitted (*Live*) from counting.
2. *The registry idle.* The registry file of the client's process, the file of
   `<config home>/sessions/` whose `pid` is in the client's process group, names the pinned
   session in `sessionId`, and its `status` has read `idle` for the quiet window. `busy`, `shell`,
   any other value, and a file that is missing or unreadable while the client's process is alive,
   keep the turn open.
3. *No hold.* No read-write tmux client is attached (below).

The registry is read in the poll only, never after the client has ended, because the CLI removes
the file then (*Live*). The transcript is read for the end marker, for the counts of N9 and for
the copy at hang-up. It does not decide whether work is outstanding; the registry does.

- *Why the registry.* In the probe it read `busy` during a turn, `shell` while a background
  command ran after the turn's end marker, `busy` again while the session read the command's
  report, and `idle` only when nothing was outstanding, also when a report arrived during the turn
  (*Live*). Rules over transcript rows missed turns that an `isMeta` row starts and reports
  delivered during a turn (*Store*).
- *Background work.* So the call waits for background work the turn started. Work that never
  ends holds the call until its timeout, and the call fails `provider_timeout` (N8). The recorded
  headless call also went on until no background task was left (*Recorded*). In L1 the registry
  read `busy` for as long as a background agent ran, never `idle` and never `shell`, and `idle`
  once the session had handled the agent's report in a turn of its own; a background shell
  command read `shell` for 29 s after the turn's end marker, then `busy`, then `idle` (*Live*).
- *A dialog of the CLI.* The CLI writes `waiting` while one of its own dialogs is open. In one of
  two identical calls on Claude Code 2.1.334 the registry read `waiting`, not `shell`, for the 14 s
  of a background command, and `idle` after the report's turn; no key was sent, and what the CLI
  waited for was not recorded. In the other call it read `shell` and the screen showed no dialog
  (*Live*). `waiting` keeps the turn open like any other value. Stated limit: a dialog that needs
  an answer and is still open after the last turn, with nobody attached, holds the call until its
  timeout, and the call fails `provider_timeout`; a person who attaches can answer it.
- *A message from another Claude session* that arrives before hang-up makes the session busy, so
  it keeps the turn open (N10).
- *What a format change does.* A registry file that moves, a renamed `status` value or a renamed
  end marker keeps the turn open until the timeout or a person ends it. The rule can end a turn
  early only if the registry reads `idle` while the session still has work.

**Codex.** Codex has no such registry. The runtime reads the rollout it claimed (N6) and the
rollouts of the session's other threads: the rollouts that the claim's processes hold open whose
`session_meta.session_id` is the claimed id (*Measured*). Each is read as complete lines from a
byte cursor of its own. The session's threads are known from two sides, and both must agree
before the turn can end:

- *held:* the rollouts just named;
- *named:* every `agent_thread_id` of a `SubAgentActivity` item in any rollout read for the
  session, which is how a parent's rollout names a sub-agent's thread (*Store*).

A rollout is *at rest* when both hold:

- its last `task_started` has its end: a later `task_complete` or `turn_aborted` with the same
  `turn_id`, whatever the abort's reason;
- every line after that end is of a kind on the allowlist. The allowlist is the two kinds that
  follow an end with no model work in the local rollouts (*Store*): `thread_settings_applied`,
  and an `item_completed` whose item is a `CommandExecution` or a `SubAgentActivity`. A line of
  any other kind, known or unknown, means the session is working again, and the rollout is not
  at rest until a further end.

The task turn has ended when all four hold:

1. *The task's turn has an end.* The claimed rollout holds a `UserMessage` item and a turn end
   after it. The first `UserMessage` item is the task, because the client was started with it as
   its first prompt.
2. *Every thread is at rest.* The claimed rollout and every other held rollout of the session
   are at rest, and the claim's processes still hold the claimed rollout. A rollout with no turn
   end yet is not at rest. A named thread with no held rollout is not at rest either: its
   rollout may not have been written yet, so the session is not at rest until that rollout is
   held and at rest.
3. *Quiet.* 1 and 2 have held for the quiet window, and no line has been added to any of those
   rollouts in it.
4. *No hold.* No read-write tmux client is attached (below).

- *Why the turn events.* Every piece of model work in the local rollouts lies between a
  `task_started` and its end, also the turns no person started (*Store*). The rule does not
  depend on that staying true: a line of the model's after an end is off the allowlist, so it
  keeps the turn open. A rule that trusted the end marker alone would end a turn that goes on
  with model rows and no row it knows as a start, which is what the first review found in
  Claude's transcripts (the plan's ledger); here such rows hold the turn.
- *Turns the session starts by itself.* A session with a goal starts its next turn at once: of
  the 405 goal turns that follow an end, 397 began within 1 second of it with no line between
  (*Store*). The quiet window covers them, and the turn's own `task_started` then holds the call
  until its end. The other 8 follow a person's submission, and a person who can submit is
  attached, which is a hold.
- *Sub-agents.* A parent's turn can end while a sub-agent still works: `SubAgentActivity` items
  follow an end in 3 places (*Store*). The sub-agent's own rollout then shows an open turn, and
  condition 2 waits for it. A sub-agent of a sub-agent has the root's id in its `session_id`
  (*Store*), so it is one of the session's threads as well.
  - *A thread whose rollout is not there yet.* Reading only the held rollouts would end a turn
    whose sub-agent had been started but had not written its first line. In the local store
    that gap is at most 0.06 second (*Store*), well inside the window, but the rule does not
    lean on it: the parent's item names the thread, and a named thread without a held rollout
    at rest keeps the turn open.
  - *A finished sub-agent.* The CLI keeps a finished sub-agent's rollout open (*Measured*), so
    it is read to its end. A version that closed it would leave the thread named and not held,
    and the call would wait until its timeout. That fails closed and shows on the first call
    with a sub-agent.
  - A sub-agent that never ends holds the call until its timeout (N8).
- *When a line reaches the file.* The window counts from what the runtime reads in the file, so
  a writer that kept lines back would hide a turn that had already started. The local files
  show no such delay for their last lines: each is in the file within 2 milliseconds of its
  `timestamp` (*Store*). In the stage 1 turn every line was in the file at the first sample
  after its `timestamp`, a quarter of a second at most, and in stage 2 a line was read at most
  0.18 second after it was written (*Live*), so the window stands at 3 seconds.
- *Background commands are not waited for.* The rollout's only item events are
  `item_completed`; for 6 commands that line came after their turn's end. A command's finishing
  starts no turn: no turn has such a trigger (*Store*). So the rollout does not show that a
  command is outstanding, and the call goes on to the contract turn once the turn has ended.
  Whether a real turn that leaves a command running writes anything more was not answered by
  L1-Codex: a held, ended turn wrote nothing for 530 seconds, but its model had started no
  command. This differs from Claude, whose registry holds the call while a background command
  runs.
  - *The hang-up does not end such a command either.* Codex 0.172.0 runs the agent's shell
    command as a child of `codex` in a session and a process group of its own (*Live*, stage
    1), outside everything the hang-up and its cleanup signal (N7). So a command the agent left
    running is neither waited for nor ended: it may go on after the call, and after the run.
    In stage 2 a command the agent started in the background (`nohup sh -c '...' &`) was never
    seen running at five samples a second, and the file it was to write never appeared, so it
    appears to end with the tool call that started it (*Live*; inferred). The further call of
    2026-12-03 saw the same of a command started with `&`; a command still running after an
    interrupted turn (`sleep 30`) wrote no line and started no turn for the 11 seconds it was
    watched, and was gone in the same sample as the client at the hang-up (*Live*). Whether a
    command's finishing starts a turn was not seen. The guide tells authors not to rely on one
    outliving its tool call.
- *A person typing.* A line submitted during a turn joins it as a further `UserMessage` item
  (*Store*). A line submitted after an end writes `thread_settings_applied` and, within 0.1
  second, a `task_started`, which the call then waits for (*Store*). While that person is
  attached read-write the turn is held in any case.
- *An interrupted turn* ends with `turn_aborted`, which is an end. The runtime goes on once
  nobody holds the turn and the window has passed, as after Claude's interrupt marker.
- *What a format change does.* A new kind of line after an end, a renamed end event, or a
  process that no longer holds its rollout keeps the turn open until the timeout or a person
  ends it. The rule can end a turn early only if the model works after an end in lines of the
  two allowlisted kinds alone, or if a turn the session starts by itself begins more than 3
  seconds after an end with nobody attached.
- *A line that is not JSON* fails the attempt `interactive_store_unreadable`, as for Claude.
  Rollouts begun by 0.160.0 to 0.164.0 hold such lines, and none begun by a later version does
  (*Store*). The failure is closed, but it can come after the agent has done its work, and
  `resume` then pays for the task again.
- *Code.* `native_store._codex_events` extracts the events and is reused. `_codex_walk` is not:
  it refuses a `task_started` while a turn is open and does not know `turn_aborted`.
- *Shown live* (stages 1 and 2): a `--no-daemon` TUI of the installed version writes these lines
  in this order, and the rule ended each unattended turn through the product. *Not shown live*
  ([Not Established](#not-established)): what follows the end of a turn that left a command
  running.

**The quiet window and the hold.**

- *The quiet window: 3 seconds.* With no read-write client attached, Claude's registry must read
  `idle` for 3 seconds in a row, and a Codex end must stand for 3 seconds. In the probe the
  registry went `idle` 0.1 s before the end marker's row, and nothing followed in 46 and 41
  seconds (*Live*), so there the window only cost 3 seconds. It is kept for a turn that the
  session starts at once after going idle, which a half-second poll can see as a short `idle`. In
  the local transcripts, 34 turns that no person started began within 3 seconds of an end, 27 of
  them within 1 second (*Store*). In L1 the registry never left `idle` again once it had read it
  with nothing outstanding; the unattended call was hung up 3.5 s after it (*Live*).
- *The hold.* While a read-write tmux client is attached to the pane, the turn is not ended,
  whatever the store shows. The runtime asks tmux, which is tmux state and not pane text:
  `tmux -S <socket> list-clients -F '#{client_readonly}'` holds when any line is `0` (the private
  server has one session, so a person who renames it still holds the turn). A read-only client
  never holds. Detaching releases the hold. A listing that fails or times out reads as held, and
  `activity.txt` gets one `[interactive_hold_unknown]` line for the turn; a failing notice to the
  attached client is ignored. While a hold is on, the quiet
  window's clock does not run, so after a detach the registry must read `idle` for the whole window
  again: a line typed just before the detach may reach the session a moment after it.
  `:timeout-sec` still bounds the call.
  - *Limit: a renamed session.* A person who renames the session still holds and releases the
    turn correctly, but the hang-up's cleanup is then reported incomplete
    (`interactive_cleanup_incomplete`, N7) until the name is restored, because the ownership check
    it shares with phased delivery names the reserved session.
- *What a person attached read-write sees.* When the turn ends, the agent waits at its prompt as
  in any TUI session, and the person can type again. tmux's status line shows a one-line notice
  (`display-message` to that client) that the call goes on once they detach (`C-b d`).
  `activity.txt` gets one line when a hold starts and one when it ends, and the Chat tab's state
  reads `held` from them (readers run no tmux). In L1 a run held for as long as a read-write client
  stayed attached and the session idle, and went on within a second of the detach (*Live*).
  - Of 8,075 local prompts that followed an end, 872 came within 3 seconds of it and 4,418 within
    60 seconds (the review's count). A person needs the hold, not a longer window.

**Start grace and early exit.**

- *Start grace.* If no store file has appeared within 60 seconds of the client's start, the client
  did not take the task. For Claude that means no file for the pinned id; for Codex, no rollout to
  claim. A dialog is the usual cause: the trust dialog in a git repository the CLI has never
  opened (*Live*), an update or login screen. The runtime ends the client (N7), checks once more
  that no store file exists, and runs the call headless with `interactive_task_not_taken`. No
  work is lost and none is done twice: the task was never submitted. L0 saw no store file appear
  without a prompt (*Live*). Claude's registry file also appears only after any dialog, but the
  grace keeps to the transcript, because only the transcript shows that the task was taken.
  The hold applies here too, by the coordinator's decision of 2026-12-03 for all three CLIs
  (L1-Codex had seen the grace end a client on a sign-in screen while a person was attached,
  *Live*): while a read-write client is attached the grace does not run out, and when the hold is
  released the grace starts again, as the quiet window does (`_Watch._before_taken`). A dialog the
  reader refuses (`agy`'s, AG1) still ends the turn at once, attached or not, and the call's
  timeout still bounds everything. *What it makes harder:* a person who attaches to a client stuck
  at a dialog and walks away holds the call until its timeout, or for ever when it has none; that
  is what a hold is. The hold writes its two notices for this case too.
- *The client exits.* If no store file exists at that moment, the call is likewise not taken and
  runs headless. Choosing the default of Claude's trust dialog, "No, exit", ends the client this
  way. If a store file exists and the turn has not ended, the attempt fails with
  `interactive_client_exited`, and `resume` reruns it, as two-turn D5 does for a failed launch.
  After the turn has ended, the runtime goes on to step 3.
- *Codex: the check before a headless run.* Claude's pinned id makes "no store file" certain.
  Codex has no id to look for, and once its client has ended none of its processes holds a
  rollout. So before a Codex call runs headless, the runtime looks in the store once for a
  session that the client may have started and the runtime could not tie to it. Such a session
  is a rollout that meets all of these:
  - it is a root thread written by the TUI: `id` equals `session_id`, and `originator` is
    `codex-tui`. A headless `codex exec` of another call writes `codex_exec` there (*Store*);
  - its `cwd` is the launch directory, real paths compared;
  - its `session_meta.timestamp` is at or after one second before the client's start. That
    field is UTC wall time, and the runtime takes the client's start from the same clock
    (`time.time()`) just before `adapter.start`; the second allows for a stamp of whole seconds.
    A timestamp that cannot be read counts, so the check fails closed;
  - it is not a session of another client: no live process with a controlling terminal holds
    it open, and this run has not claimed it for another attempt.

  How it is read: rollouts held by a live process with a terminal are left out before any is
  read; of the rest only files written since about two seconds before the start are opened, and
  only their first line is read. A file gone, or without a complete first line yet, is skipped.
  Any other whose first line is not a `session_meta` of its own UUID id fails the call
  `interactive_store_unreadable`, so a header of a changed format fails closed, and a later line
  of another session's rollout cannot fail it. A rollout the client's session was seen holding
  before any claim counts as taken without this check.

  If one is found, the attempt fails `interactive_client_exited` and nothing runs headless, so a
  task that may have been taken is not run a second time. This is the recheck the Claude client
  makes by id (`interactive_turns._started_turn`, `_failed_start`, `_abandon_start`), answered
  from the store.
  - *Why the last condition.* `discuss` and `converge` run several Codex calls in one
    directory, and the owner works there too. A sibling call's client and a person's own TUI
    each hold their rollout from a terminal, and a sibling that has already ended was claimed
    by this run; none of them is this attempt's session.
  - *Why not every live holder.* A rollout held by a process with no terminal is what a client
    that handed its session to a server would leave behind, which is the case the check exists
    for. It counts.
  - *What is left.* A person's TUI session that started in that directory in the same seconds
    and has already ended is taken for the attempt's, and so is a sibling call's session of
    another run. The attempt then fails where it could have run headless, and `resume` reruns
    it.
- *A store that cannot be read* (a line that is not JSON, a file that disappears): the attempt
  fails with `interactive_store_unreadable` after the runtime has ended the client. The guide
  recommends `:timeout-sec` on interactive calls, because a stalled rule waits for it.

**`agy` has a client of its own** (tranche T5). The proxy's reader is not adopted: it reads
protobuf field numbers inferred from bytes, and its end rule, a finished reply with no tool call,
is followed in the local store by turns the session started itself
([The `agy` Client](#the-agy-client), "What is known"). The client designed there takes the end
of a turn from the status the CLI's own process reports to its terminal, with the transcript and
the conversation index as witnesses that can only keep the turn open. L3 showed the index alone
unsafe, since another `agy` start rewrites its rows, and showed the status truthful about a
background command, a subagent and a timer (*Live*, in that section).

**Why not the existing agent-session reader.** `_Claude().head()` reads 12 of 15 interactive
transcripts as an open turn (*Store*). Its lineage proof is right for agent turns and too strict
here. The new rules sit beside it in `native_store.py` and reuse its JSON line parser.

### N6. The session id

- **Claude.** A fresh UUID per attempt is passed as `--session-id` and written to
  `interactive.json` before the client starts; it names the transcript (*Live*). The poll of N5
  reads the registry's `sessionId` and keeps the last value it saw. The registry is not read
  after the client has ended, because the file is removed then.
  - If that value differs from the pinned id, the client switched sessions (`/clear`, `/resume`).
    Once no read-write client is attached, the runtime ends the client, fails the attempt with
    `interactive_session_switched`, and does not resume the old session.
- **Codex.** No flag fixes an id (*Help*), and nothing in a rollout names the attempt. The
  runtime claims the rollout that the client's own processes hold open: among the processes of
  the client's session, the one root rollout under `<home>/sessions/` that any of them has open,
  read from `/proc/<pid>/fd`. The claim keeps the file, its id and the set of processes that
  hold it.
  - *Which processes.* The client's session is the pane's: its leader's pid is its session id
    and its process group id (`lifecycle._pane`), which `client.json` records as `pgid`. The
    scan takes every process of that session, not only of that process group, so the writer is
    found whether it is the `codex` the pane started or a child that `codex` started in a
    process group of its own. Under `--no-daemon` the writer is the `codex` process that the
    pane's shell starts through `node`, in the pane's session and process group (*Live*, stage
    1), as in the TUIs measured without the flag (*Measured*). A writer outside the session is
    not found, the task then counts as not taken, and the check before a headless run fails the
    attempt (N5).
  - *The claim pins.* After the claim only the processes that held the claimed file at that
    moment are read, so a `codex` that the agent later runs as a tool is left out. Codex
    0.172.0 runs the agent's commands in sessions of their own (*Live*, stage 1), which the scan
    would not reach in any case; the pin keeps the rule for a version that ran them inside the
    client's session. Before the claim no turn has run, so no such tool exists yet.
  - *Why the process.* A running TUI holds its session's rollout open for appending, with the
    thread's writer lock, also while idle (*Measured*). Which file a process has open is kernel
    state that the agent's text cannot change, and each attempt's client has a session of its
    own.
  - *The race it closes, and the lock.* Two Codex calls that start together, in one directory
    or with one prompt, each create a rollout, and so can the owner's own session in that
    directory. A claim by directory, time or text can take the wrong one. A claim by the
    client's processes cannot, so the items of a parallel map need no lock and never wait for
    one another.
  - *What is checked.* The first line must be a `session_meta` whose `id` is a UUID, equals the
    id in the file name and equals its `session_id` (a root thread). Anything else fails the
    attempt `interactive_store_unreadable`. `_codex_session` reads the header's id; the
    comparison with the file name is this rule's.
  - *Before the claim.* No rollout exists until the prompt is submitted (*Live*, L0); in stage
    1 its first line came 4.1 seconds after the start (*Live*). The first complete line may be
    a moment behind the file. Until one root rollout is held and
    readable, the task counts as not yet taken (N5's start grace).
  - *The id* is the claimed rollout's. The contract launch resumes it
    (`codex exec resume <id> - --json`), and the continue command of the ended row is
    `codex fork <id>` (`INTERACTIVE_CONTINUE`).
  - *A switched session.* The client has left the session when a pinned process holds a root
    rollout of another id, that is, one whose `id` equals its `session_id` and is not the
    claimed id: a new thread (`/new`), a resumed or a forked one. Two root rollouts held before
    any is claimed count the same. Once no read-write client is attached, the runtime ends the
    client, fails the attempt with `interactive_session_switched` and does not resume the old
    session, as for Claude.
  - *Other threads are not a switch.* A pinned process may hold a rollout that is neither of
    the claimed session nor a root: a thread the CLI keeps for its own purposes, such as a
    memory, review or guardian thread. No TUI rollout in the local store is of that kind
    (*Store*: every one is a root or a `thread_spawn` sub-agent), so its shape is not known
    here. Such a rollout is logged once and otherwise left alone: it neither fails the attempt
    nor counts for the end rule.
  - *What is not seen.* A `/new` with no prompt after it creates no rollout. If the processes
    then no longer hold the claimed rollout, the turn stays open until the timeout (N5).
  - *The model.* A model or effort changed inside the client shows in the next turn's
    `turn_context`. The commit is accepted as for Claude (N10), and the contract launch passes
    the call's own model again.
  - *Shown live* (stage 2): after `/new` and a prompt the pinned `codex` process holds the old
    root rollout and a new root, with both writer locks, and the attempt fails
    `interactive_session_switched` with no contract launch.
- **What reads the id.** The contract launch resumes it, and the executor's existing check fails a
  resume whose stream names another session. The Chat tab's continue command and the browser
  terminal read the id from the head of `stdout.txt`, where the first resume launch writes it, so
  an ended interactive row gets its continue command unchanged. A live row shows the attach lines
  instead (N10).

### N7. Ending the client

The client is ended after the end rule (N5), on a timeout and on a signal (N11), by hanging up the
pane. `kill-pane` closes the pane's terminal: the `sh -c` wrapper ends, and the CLI it runs as
its child loses its terminal, which a SIGHUP may or may not accompany (*Measured*). This is the
path a TUI takes when its terminal window is closed. The wrapper then writes no exit-status file
(*Measured*), so the runtime does not read one. The runtime waits up to 5 seconds for the client's
process group to empty (`lifecycle.group_empty`), then runs the adapter's cleanup (SIGTERM,
SIGKILL, `kill-server`, proof of absence). That grace and the cleanup are the rule; how the CLI
reacts to the hang-up decides only how much of the grace it takes.

The adapter gains two things:

- a start that declares no turn queue: `offer` and `offer_close` refuse, and the client is ended
  only by hang-up or `abort`;
- `hang_up(handle, grace, deadline)`.

Phased delivery's paths do not change. A `kill-pane` that fails because the server is already
gone leaves the decision to the cleanup's proof. A cleanup that cannot prove the client and its
server gone fails the attempt `interactive_cleanup_incomplete`, unless another failure is already
the attempt's. The typed close command (`/exit`) is not used, because it would need a key grammar. In L0 `kill-pane` ended both CLIs within 2.5 seconds and left their
config files intact (*Live*).

**Codex.** The Codex client is ended the same way, by the same code, and nothing in the adapter
is specific to a CLI (`InteractiveTerminalTurnQueueAdapter.hang_up`, `abort`). In L0 `kill-pane`
ended an idle Codex TUI within 1 second, four times of four. In stage 1 a client that had run a
turn was gone, with every process of its session, at the first sample 0.2 second after it, and
in stage 2's four calls the client was gone within 0.2 second and no process of its session,
server or reservation was left after the cleanup (*Live*).

- *What the hang-up ends.* The pane's shell, `node` and `codex` are the pane's process group,
  and `codex` is the rollout's writer (*Live*, stage 1). So the cleanup's proof of an empty
  group means the writer is gone and its lock released, and only then does the contract launch
  resume the session, as N2 requires. `codex-code-mode`, which leads a process group of its own
  inside the client's session, ended with the client in that run, with no signal of the
  runtime's.
- *What it does not end: the agent's shell commands.* Codex runs each as a child of `codex` in a
  session and a process group of its own, with no terminal (*Live*, stage 1). Neither
  `kill-pane`, nor the cleanup's signals to the client's group, nor a signal to the client's
  session reaches it. A headless call's cleanup also signals only its own launch's group
  (`executor.py`, the launch's `start_new_session`), so a headless `codex exec` that runs its
  commands the same way is in the same position; that was not observed here.
- *The limit that remains.* A command the agent left running when its turn ended is not ended
  by the runtime. If it did not end with its parent, it would run on after the call and after
  the run. In stage 2 a background command appeared to end with the tool call that started it
  (N5; inferred); in the further call of 2026-12-03 a command still running at the hang-up was
  gone in the same sample as the client, which does not show whether the client ended it. So the
  guide says
  that a Codex call neither waits for nor ends a background command and that an author must not
  rely on one outliving its tool call (N10), and P1 is not claimed for the agent's commands
  (N11).
- *Ending the client's session is not built* (plan T3.6). It was meant for a process that stays
  in the client's session outside its process group. The one such process seen,
  `codex-code-mode`, ended with the client in both stages, and stage 2 found no process of the
  client's session alive after the cleanup in any call, so the step's condition was not met.
- *Ending a surviving command would be a different step,* and it is not designed here: the
  runtime would have to note the sessions that the client's `codex` started, from its children
  just before the hang-up, and end those. That also cuts short work the agent meant to finish,
  which the runtime cannot wait for (N5). Should a command be seen to survive, the choice goes
  to the coordinator: leave it, as a headless call does, or end it.
- *What a hang-up leaves in the store.* The rollout, complete to its last line; the thread's
  lock file, with no holder; and `-shm` and `-wal` files beside the CLI's databases (*Live*,
  stage 1). The contract launch resumed the session from a store left this way, appended to the
  same rollout and committed a word given only in the task turn (*Live*, stage 2).
- *The copy.* `session.jsonl` is taken after the client has ended. In both stages the TUI wrote
  nothing to the rollout as it exited, and the copy was a byte prefix of the rollout after the
  contract launch (*Live*).

### N8. Timeout and deadline

Two-turn's deadline is unchanged: `t0 + :timeout-sec`, taken before the task turn.

- The interactive turn, including a hold, uses what remains of the deadline. The contract
  launches then use what remains after that, each in whole seconds.
- When the deadline passes during the task turn, the runtime ends the client (N7) and the attempt
  fails `provider_timeout`.
- A call without `:timeout-sec` has no deadline, as a headless call has none.
- The adapter's own operations (start, hang-up, cleanup) keep their own short bounds.
- The literal-timeout rule of phased delivery comes from its deadline proof and is not copied.

### N9. Records

| File | Written | Content |
| --- | --- | --- |
| `interactive.json` | Created exclusively before the client starts | `{"schema_version": "interactive_task_turn.v1", "cli", "reservation"}`: the adapter's reservation, as `phased-attempt.json` holds it. For Claude, also `"session_id"` |
| `session.jsonl` | Created exclusively, mode 0600, when the client has ended | A byte copy of the session's store file (Claude transcript, Codex rollout) as it stood at hang-up. It is unmasked provider content, as `stdout.txt` is, and is labelled so wherever it is linked |
| `interactive-turn.json` | Created exclusively when the client has ended, however the turn ended (`interactive_turn.v1`) | The session id; how the turn ended (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`, `session_switched`, or the failure code for any other failure); `typed`, the number of lines a person submitted; `peer`, the number of messages from other Claude sessions; `models`, the models the assistant rows name (Claude `message.model`, Codex `turn_context`); for Claude, the last registry `sessionId` and `status` the poll saw |
| `activity.txt` | Appended | At start, one line with the attach commands. Then one line when the turn ends, one when a hold starts and one when it ends, and, for Claude and Codex, one `Operator (terminal): <text>` line per typed line (`typed`'s rows, in order; Codex: a `UserMessage` item's `content` text), terminal-safe as an operator message's, written by the end rule's poller (a line stored after its last poll, before the hang-up, is counted but not shown; a line with no readable text, an image alone, shows nothing). `agy` gets none: a `USER_INPUT` row's `content` wraps the line in text the CLI adds, whose end is not established. The contract launches then append their readable streams, as for two-turn |
| `stdout.txt`, `stderr.txt` | Appended by the contract launches | The client has no pipe |
| `usage.json` | As two-turn D6 | N12 |
| `prompt.txt`, `result.json` | Unchanged | |

- No existing file is rewritten, and the memo gains no field. The files are evidence beside the
  attempt, not authority: the agent can write them, as it can write `phased-attempt.json`.
- *Lines a person submitted* (`typed`) count only rows after `T1`. For Claude they include each
  `queued_command` attachment row with `commandMode` `prompt` and `origin.kind` `human`: a line
  submitted while the turn runs and absorbed by it, which has no `user` row (Claude Code, seen
  from 2.1.302 to 2.1.336); such a row with `origin.kind` `peer` counts in `peer`. They exclude:
  - Claude submitted `user` rows that are `isMeta`, `isSidechain` or `isCompactSummary`, tool
    results, interrupt markers or `<task-notification>` rows, and rows with `turnOrigin` `peer`,
    which `peer` counts instead;
  - for Codex nothing: the count is the claimed rollout's `UserMessage` items other than the
    first, which is the task, in whatever turn they lie. A turn the session starts for a goal
    begins with none, so it adds nothing by itself; a line a person submits while it runs joins
    it and is counted (109 of the 409 goal turns hold one, *Store*). Sub-agent rollouts are not
    counted.
- *A Codex attempt's files.*
  - `interactive.json` has `cli` `codex` and the reservation, and no `session_id`: none is
    pinned.
  - `session.jsonl` is a byte copy of the claimed rollout. Sub-agent threads' rollouts are not
    copied; the copy names them in its `SubAgentActivity` items.
  - `interactive-turn.json` holds the claimed id in `session_id`, `ended` with the values the
    table lists, `typed`, `peer` 0, and `models`, the models the `turn_context` lines name in
    order of use. It has no `registry`: there is none to read.
  - A turn that ended before any rollout was claimed (`not_taken`, or a failure at start) has
    `session_id` null and no `session.jsonl`.
- *A store file that cannot be copied or read,* for both CLIs. The copy comes before anything
  parses the file. When the file is gone or unreadable at the copy, or its facts cannot be read
  from it, `interactive-turn.json` is still written, with `ended` and what the reader knows
  without reading the file (the session id, and Claude's `registry`) and without `typed`, `peer`
  and `models`, and the attempt fails `interactive_store_unreadable` unless another failure is
  already its own. `session.jsonl` exists only when the copy succeeded.
  - How a message that another process queues for the session (`codex queue`, *Help*) appears
    in the rollout is not established. If it is a `UserMessage` item it counts as typed.
- The pane is the task turn's live view. `activity.txt` does not render the store's assistant text
  live. That differs from V3 for the task turn of an interactive call only, and `session.jsonl`
  holds the turn in full afterwards.

### N10. What the operator gets while it runs

- **Attach lines**, on the Chat tab's live row and in `report`'s "In Flight" entry. Each is built
  only from a reservation that `InteractiveTerminalReservation.from_dict` accepts, as A3 does for a
  phased pane:
  - watch: `tmux -S <socket> attach -r -t <session>:provider-interactive`;
  - type: `tmux -S <socket> attach -t <session>:provider-interactive`.

  `C-b d` detaches: the server runs with `-f /dev/null`, so it has the default prefix. Detaching,
  or closing the terminal that attached, leaves the client running.
- **What typing does.** A message typed and submitted during the task turn reaches the session as
  the CLI handles any message typed during work. In Claude it joins the running turn or is queued
  for the next (*Store*; G1a and G1b showed a written line joining a running turn).
  - While the read-write client stays attached, the turn is held (N5), so the person can go on
    after the agent stops; before the task is taken the start grace is held too, so the person
    can answer a dialog (decided 2026-12-03).
  - Interrupting (Esc) ends the turn; the runtime proceeds once the person detaches and the
    session is idle. Not shown live: in L1 the key came after the turn had ended.
  - A line submitted after the turn has ended starts a further turn, which the call waits for
    (*Live*, L1).
  - The person's own TUI settings decide what keys do. In L1 the owner's vi-mode keys took a
    typed line as editor commands, so nothing was submitted: one more reason the runtime never
    types into the client.
  - Text left unsubmitted in the input box is lost when the client ends.
  - Nobody can type into the contract turn: by then the client is gone.
  - The result is still the typed result validated against the contract, so a steered result is
    committed as any other (O5).
  - `interactive-turn.json` counts the typed lines, and `report` prints
    `typed in the terminal: <n> (attempt <k>)` for the row.
  - Quitting the client (Ctrl-C twice, `/exit`) before the turn has ended fails the attempt (N5).
- **In a Codex client** the attach lines, the browser link, the hold, the notice, the states and
  the typed count are the same, since they come from tmux and from the runtime's own files.
  What differs:
  - A line submitted during a turn joins it; one submitted after an end starts a further turn
    (*Store*). Both are counted as typed.
  - Esc ends the turn with a `turn_aborted` (*Store*). The call goes on once the person has
    detached and the window has passed.
  - `/new`, a resumed or a forked session moves the client to another thread, and the attempt
    fails `interactive_session_switched` (N6). `/model` changes the model of the following
    turns, and `models` in the turn's record shows it.
  - A goal set in the client makes the session start turn after turn by itself, and the call
    waits for each (N5).
  - The call neither waits for a command the agent left running in the background nor ends
    it (N5, N7). In stage 2 such a command appeared to end with the tool call that started it
    (inferred), so an author must not rely on one outliving its tool call, nor on one being
    gone after the call. A task that needs the command's result, or that must leave nothing
    running, has to tell the agent to wait for it or to stop it.
  - No registry announces a Codex session to other sessions, so `peer` is 0. Another process of
    the owner can still queue a message for a session whose id it knows (`codex queue`, *Help*).
  - A Codex call whose client did not take the task runs its task launch headless with its
    input closed, since Codex has no open input, and its second console line reads `headless`.
    Its attempt has an `interactive.json` and no `messages/`, which is how the Chat tab knows an
    interactive row today (`commands._interactive_attempt`), and the tab would then say that the
    call goes on in the same session. That is wrong for this row. So the test gains one
    condition: an attempt whose turn record reads `ended` `not_taken` is not an interactive row.
    The row then shows its template's reason, which for Codex is `no_open_input`. A Claude call
    that was not taken has a `messages/` and is not an interactive row already.
- **Messages from other Claude sessions.** Any Claude session of the owner on the machine can
  send the call's agent a message: L0 saw the TUI register as a peer, and no documented flag turns
  this off. In L1 a headless `claude -p --resume` also wrote a registry file for the session while
  it ran, so a headless Claude call is equally visible to the machine's other sessions (whether it
  accepts their messages was not tested). The agent runs with permission checks bypassed, so such a message can make it do
  anything a typed one can. A message that arrives before hang-up keeps the turn open while the
  session handles it (N5). `interactive-turn.json` counts these rows as `peer`, apart from
  `typed`.
- **Changing the model or the session.**
  - A person at the pane can change the model or effort (`/model`). The commit is still accepted.
    `usage.json` reports the requested model, from the policy and the contract launches.
    `interactive-turn.json`'s `models` shows what the task turn used.
  - `/clear` (or `/resume`) moves the client to another session. The runtime then fails the
    attempt (`interactive_session_switched`, N6) and does not resume the old one.
- **Dashboard.**
  - A live interactive row (an `interactive.json` and no `messages/`): the Chat tab's reason is
    `interactive` (a sentence that says to type in its terminal), then the two attach lines while
    its state is not ended, and the state (running, held, ended) as `data-state`, read from
    `interactive-turn.json` and the hold lines of `activity.txt`. `report`'s "In Flight" entry
    prints the type line.
  - An ended row is unchanged: the continue command (A4), once the contract launch has named the
    session.
  - Under `dashboard --terminal`, while the row shows its attach lines, the tab also links to
    the live pane in the browser terminal, read-write: the terminal's wrapper runs the type line
    ([Chat design](dashboard_chat.md#level-3-a-terminal-in-the-browser) X5 to X10, owner
    decision 6). The browser's client holds the turn like any read-write client, until its tab
    is closed or the dashboard ends. The record does not tell its typing from typing in the
    operator's own terminal. It is the "drop into the TUI of an active call" of the owner's first
    Chat request.
- **`orchestrator message` is not offered for an interactive turn.** It refuses `no_open_input`,
  and the tab shows the attach lines instead of its line. Delivering a message file by pasting it
  into the client would race a person typing in the same box, and it needs the key grammar this
  design avoids ([Owner Decisions](#owner-decisions), 5).
- **Relation to open input.** One flag, two transports, chosen by what the call already is. A plain
  Claude call takes messages through its open input and message files (Chat level 2). A two-turn
  call takes them from a person typing in its terminal.

### N11. What must not regress

- **P1, processes end with the call.**
  - The client's process group (from `client.json`) is registered with the run's live calls
    (`live_invocation`, `orchestrator/providers/control.py`). The wait loop polls the registration's
    `cancellation_requested`.
  - The first SIGINT, SIGTERM or SIGHUP hangs up the client (N7) and ends its server. In the main
    thread the signal's exception does it as it passes; a map item's poll reads the latched
    cancellation and ends the turn. Its attempt stays pending, with no `failed` row, as every
    headless item of an interrupted map does, and `resume` reruns it (`specs/cli.md`).
  - The third SIGKILLs the client's group and the tmux server whose pid `server.json` records
    (the server leads its own process group), both registered as live calls through the
    hang-up, so no server with the result locator in its environment survives the run.
  - A timeout does the same as the first signal.
  - Processes the CLI moves out of its group are missed, as for a headless call, and P2 finds them.
- **P2, `resume` and `invalidate` beside a surviving client.** After a SIGKILL of the run, the
  client and its tmux server live on. Both carry the attempt's result locator: the server was
  started with the attempt's environment, and the pane is created with it (*Measured*).
  - `resume` and `invalidate` refuse `resume_attempt_process_alive`, as for a surviving headless
    process. The message adds the attach line and the exact `tmux -S <socket> kill-server`
    command, built from `interactive.json`.
  - Interactive attempts are not added to `RESUME_EXEMPT`, and `resume` does not clean up by
    itself: the surviving client may hold a conversation the owner is having.
  - Once the processes are gone, `resume` reruns the call with the next ordinal (two-turn D5). The
    task done in the orphan is paid again, as after any crash between two-turn launches.
- **P3.** Ctrl-C exits 130 with one `resume` line, unchanged.
- **P1 to P3 for a Codex client.** The registrations, the signals, the timeout, the refusal and
  its message are the code above, which reads `client.json`, `server.json` and
  `interactive.json` and nothing of the CLI's. What is Codex's own:
  - *P1.* The pane's shell, `node` and `codex` are the client's process group and end with it.
    `codex-code-mode`, in a group of its own inside the client's session, ended with the client
    in stage 1, with no signal of the runtime's (*Live*). The agent's shell commands run in
    sessions of their own (*Live*, stage 1), and the first signal, the timeout, the hang-up and
    the third signal do not reach them. So P1 holds for the client and is not claimed for a
    command the agent started: one that is running when the call ends, is interrupted or times
    out may go on (N7). A headless Codex call's cleanup has the same reach.
  - *P2.* The client and its tmux server carry the attempt's result locator, and so do
    `codex-code-mode` and the contract launch (*Live*, stage 2). Whether the agent's commands
    carry it is decided by Codex's `shell_environment_policy` (*Help* names the key); with the
    default they do (*Live*, the further call of 2026-12-03: each command named this attempt's
    result file). So a command that survives a killed run is found: `resume` and `invalidate`
    refuse `resume_attempt_process_alive` and list its pid, though the message's `kill-server`
    line ends only the client. While such a command lives, a failed command step of the run
    also counts as changed (`attempts.closure_after_failure`).
    - `--no-daemon` keeps a shared server from being started with that environment (N3); in
      stage 1 no process outside the session held the rollout or its lock (*Live*). A process
      of the CLI itself found alive outside the client's session after the client has ended is
      a terminal blocker of the plan: `resume` would refuse because of it after any crash.
  - *P3* is unchanged.
  - *Environment.* The rule above is applied by one function for every interactive launch
    (`executor._interactive_env`), so a Codex client gets it as built. Codex's templates declare
    no `env_unset`. No variable of a surrounding Codex session is dropped, since the headless
    Codex launch drops none.
- **Attempt files and the readable stream.** N9.
- **Session id.** N6. The ended row's continue command and the browser terminal work unchanged.
- **Usage and the spend cap.** N12.
- **Parallel maps.** Each item's attempt has its own reservation, private server and socket, so a
  map of four referees has four terminals. Admission is two-turn's, which admits parallel calls.
  Codex claims need no lock: each client's own process names its rollout (N6).
- **`:workspace` outside the run workspace.** The client runs in the launch directory. Claude's
  transcript lands in the project directory derived from it and is found by id. A git repository
  the CLI has never opened shows a trust dialog, which the start grace turns into a headless run
  (N5) unless a person attached read-write answers it. A new directory outside git, or a new subdirectory of a trusted repository, shows none
  (*Live*).
- **Environment and secrets.**
  - The client gets the environment its headless launch would get: the run's environment, the
    result locator, the site key and the workspace root.
  - It drops the template's `env_unset`, closing the gap in `prepare_interactive_invocation`.
  - It drops the exact names of `SESSION_UNSET` (`orchestrator/dashboard/terminal.py`) other
    than the result locator, which the call needs. These are the variables a surrounding Claude
    Code session sets. No whole prefix is stripped, since headless launches strip none today.
  - The server is new for each attempt and started with exactly that environment, and the pane is
    created with it too, since tmux takes a new window's `PATH` from the creating client
    (*Measured*). So the browser-terminal review's finding, that a
    long-lived tmux server fixes its environment for later sessions, cannot apply here: no server
    outlives its attempt. tmux adds `TMUX`, `TMUX_PANE` and `TERM`.
  - The CLIs read their own subscription logins from their homes, as headless calls do. No key is
    involved. The socket's directory is private to the owner's uid.

### N12. Usage and the spend cap

- **An interactive attempt's `usage.json` is `complete: false`.** It is two-turn's merge of the
  contract launches, and the task turn ran without a stream.
  - `report` prints that step's tokens as a lower bound, `≥ input …, output …`, with
    `cost_usd unknown`, as for any incomplete usage.
  - Every later capped call of that run refuses `spend_cap_unmetered` (cause `attempt_unmetered`),
    because an earlier attempt has no complete priced usage. That includes `resume --max-cost-usd`
    of a run that had interactive attempts. The fix the refusal prints is to start a new run with
    the cap.
- **Under `--max-cost-usd`,** `--chat` does not make a two-turn call interactive
  (`interactive_capped_run`), and the call is metered as two-turn meters it today.
- **A Codex attempt follows the same two rules, by the same code** (`record_usage` with its
  `incomplete` reason; `interactive_turns._refusal`). Its `usage.json` is the merge of its
  contract launches by Codex's rule, `last`, marked `complete: false`, and under a cap the call
  runs headless.
  - The rollout does record the task turn's usage: a cumulative `total_token_usage` in each
    `token_count`, and a `thread_token_usage` in each `token_usage_record` (*Store*). A sub-agent
    thread keeps its own in its own rollout, so the root's totals leave sub-agents out.
  - A resumed `codex exec` launch reports the thread's total when the earlier turn was headless
    (two-turn probe), and also when it ran in a TUI ended by a hang-up: in stage 2 the contract
    launch's reported totals equalled the rollout's last count after the contract turn, the
    running total over both turns (call 1: 87,982 input tokens, 73,088 of them cached, and 305
    output, against 36,550, 29,440 and 91 before the contract launch; *Live*). T3 keeps
    `complete: false`; T4 decides on the answer.
- **After L2.** The merge rule for Claude and Codex is `last`, because a resumed launch reports the
  session's totals (two-turn probe, 2026-11-30). If that also holds when the earlier turn ran in a
  TUI ended by a hang-up, the merge covers the task turn, `complete` follows the launches, and the
  cap can admit interactive calls. In L2 (inside L1's two calls) the contract launch's reported
  totals were at least the sum of the transcript's rows for both turns (cache reads 293,691
  against 214,640, where a background agent's own tokens are not in the top-level transcript, and
  404,590 against 359,996), so they cover the task turn; no exact reconciliation was made, and
  `usage.json` stays `complete: false` until one is. The `cost-state` rows of the transcript (*Store*)
  may be how a resumed launch restores the totals. If L2 shows it does not hold, tranche T4 reads
  the task turn from `session.jsonl`:
  - Claude: `message.usage` once per `message.id`;
  - Codex: the last `total_token_usage` before the contract launch.
- **`agy`**'s Gemini models are unpriced, so a capped run refuses them before the interactive
  turn is considered. What T5 records is in
  [AG8](#ag8-usage-and-the-spend-cap).

## The `agy` Client

**What this section is.** The design of an interactive task turn for a `:delivery :two-turn` call
bound to the built-in `agy`. It is built as plan tranche
[T5](../plans/2026-11-30-interactive-provider-calls-plan.md#t5-agy-owner-decision-3-gated); the
[providers spec](../../specs/providers.md#interactive-task-turns-run---chat) owns the built
behavior. Its live check L3 ran its two hand stages on 2026-12-02, with the real CLI driven by
hand in scratch directories. One answer was terminal for the end rule as first drafted, which
took the conversation index as its authority. The rule below (AG3) takes the status the CLI
reports to its terminal, and the hand steps that followed gave it no terminal answer. The client
is ended by the hang-up alone, as Claude's is (AG6). Stage C of L3 then ran the built turn through
`run --chat`, and gave no terminal answer either. N1 to N12 apply to `agy` except where this
section says otherwise; it states only what differs. "As built" means the Claude client's code,
`orchestrator/workflow/evaluated/interactive_turns.py`, with the reader seam of plan task T3.0.

**How its statements are grounded.**

- *Measured (fork)*: the ledger of the
  [agy fork plan](../plans/2026-11-30-agy-fork-session-plan.md#ledger), on `agy` 1.5.20.
- *Measured (store)*: read on this machine on 2026-12-02, with `agy` 1.5.21 installed, from the
  owner's `~/.gemini/antigravity-cli`: file names, table and column names, enumeration values and
  counts. No message text was read into any document.
- *Measured (scratch)*: a check with SQLite 3.46 and 3.50 on a scratch database, with no vendor
  file.
- *Read*: the code; `agy --help` of 1.5.21; the vendor's documentation at
  `antigravity.google/docs` as fetched on 2026-12-02; names found in the installed binary's
  strings, and the changelog embedded in the binary of 1.5.22; the proxy
  (`/home/ollie/Documents/agent-webui` at `de4dda3`).
- *Live*: L3's stages A and B, run by hand on 2026-12-02 in scratch directories: stage A and
  step B1 with `agy` 1.5.21 for the first launch and 1.5.22 for the others (the CLI updated
  itself during the first), and steps R1 to R7 with 1.5.22; then stage C, two calls through
  `run --chat` on the built turn, with 1.5.22; on 2026-12-03 stage D, of the session-only trust, by
  hand and through the built turn, with 1.5.23. The record is
  `.tmp/agy-interactive-l3-2026-12-02/` of the main checkout, untracked (stage C under `stage-c/`,
  stage D under `stage-d/`).
- *Read (review)*: what the independent review of this draft read on this machine and reported:
  the CLI's embedded changelog, its log lines, and scratch measurements with SQLite 3.46.
- *L3*: a fact only a live run can give, still open. Each is listed under
  [What L3 has established, and what is left](#what-l3-has-established-and-what-is-left).

The design agent started no `agy` process beyond `--version` and `--help`. L3's launches were
made under the plan's ledger rows.

**What the draft's own survey left in the owner's store.** The survey of 2026-12-02 opened each
of the 331 conversation databases with a `mode=ro` connection. That left 330 `-wal` files of 0
bytes and 330 `-shm` files of 32,768 bytes beside them, which a read-only connection cannot
remove. They were left in place: an empty write-ahead log is valid SQLite state, and deleting
the files by hand could race a conversation that is being reopened at that moment. The CLI
removed all 660 at its next start (*Live*). No database was modified. Since then no file under
`~/.gemini` has been opened with SQLite for this design; the later counts come from the
JSON-lines transcripts.

**What is known.**

- *The version moves.* The fork step's screens were verified on 1.5.20 on 2026-11-30
  (*Measured (fork)*). On 2026-12-02 the installed CLI was 1.5.21, and 9 of the 11 `agy`
  processes then running on this machine ran a binary that had since been replaced
  (*Measured (store)*): the CLI updates itself under running sessions. Its embedded changelog
  stops at 1.5.20 (*Read (review)*), so what 1.5.21 changed is not known, and stage A's first
  launch verifies the fork step's screens again on the installed version.
- *The command line* (*Read*, help): `-i`, `--prompt-interactive`, "Run an initial prompt
  interactively and continue the session"; `--settings`, "Settings for this session only, never
  saved: a JSON object of settings.json keys, inline or as a file path"; `--conversation`, "Resume
  a previous conversation by ID". No flag fixes the id of a new conversation, and there is no
  positional prompt.
- *The vendor's documentation* (*Read*):
  - Hooks: a `Stop` hook "fires when execution terminates". Its input carries `conversationId`,
    `terminationReason` (`NO_TOOL_CALL`, `USER_CANCELED`, `ERROR`), `fullyIdle` and
    `transcriptPath`. Hooks are configured in `hooks.json` files: `.agents/hooks.json` in the
    workspace, `~/.gemini/config/hooks.json`, or an installed plugin's. For the CLI, hooks in its
    `settings.json` "aren't loaded", so `--settings` cannot carry one.
  - `transcriptPath` is
    `<app data>/brain/<conversationId>/.system_generated/logs/transcript.jsonl`, the app data
    directory of the CLI being `~/.gemini/antigravity-cli`.
  - `trustedWorkspaces` is a settings key: the folders "you chose to trust when the CLI asked";
    the CLI adds entries itself.
  - `queuedMessages`: by default a message sent while the agent works is held until the current
    turn ends, and then runs as a turn of its own.
  - Esc cancels the running turn. Ctrl+C interrupts it and, pressed twice with nothing running,
    exits. Ctrl+D exits when the input box is empty.
  - "When you close the CLI, it automatically prints the exact command needed to resume that
    specific session."
  - `agy conversations list` shows a conversation as `active` when it is open in another CLI or
    App process; `clean` and `compact` skip such conversations. `/fork` switches the terminal to
    the new conversation; `/resume` opens another one.
- *The CLI's terminal status* (*Read*, the changelog embedded in the binary):
  - "Added terminal status reporting over OSC 7501: in terminals that support it, the tab or
    window shows whether the CLI is working, waiting for your input, done, or failed. The CLI
    checks for support first, so other terminals are unaffected. Set `AGY_CLI_OSC7501=off` to turn
    it off, `AGY_CLI_OSC7501=on` for a terminal that supports it but doesn't answer the check, or
    `AGY_CLI_OSC7501_MESSAGES=brief` to show only the status without details such as the pending
    command or question."
  - A later entry: "Fixed OSC 7501 terminal status showing the session as done while the agent
    was paused waiting for background subagents or tasks to finish; the terminal's tab or window
    now shows it as working until that work ends, and daemon tasks such as dev servers don't
    count."
  - The byte form of the sequence and of its values is not in the changelog. L3 recorded it
    (*Live*, below).
  - Anything that can open the pane's terminal can write the sequence (*Read (review)*, a scratch
    pane with tmux): a sequence written to the pane's `/dev/pts/N` from outside the pane, and one
    written by a `setsid` process in another session, both arrived in the `pipe-pane -O` pipe
    byte for byte. The CLI's background commands run in sessions of their own (*Live*) and can
    write there too.
  - The binary holds the text of print mode's notice, "root agent idle; waiting for %d
    background task(s) to finish", and an option named `RequireFinishTool` (*Read (review)*).
  - Hooks, in every entry that names where they come from, are read from `hooks.json` files.
    `settings.json` and "files passed to `--settings`" are named apart from them. Workspace-local
    hooks are reloaded when the workspaces change, and `--add-dir` adds a directory to the
    workspace (*Read (review)*; *Read*, help).
  - What a trusted workspace gives the CLI, by the same text (*Read (review)*): it loads the
    workspace's `.agents/hooks.json`, whose shell commands the CLI runs on events without the
    model choosing them, and since 1.5.21 a `PostToolUse` hook can replace the tool output the
    model sees; and it recognises project agents in `.agents/agents/`. Whether a headless `-p` run
    loads a workspace's hooks in a directory that is not trusted is not known.
  - The index is called "the shared SQLite summary store for background synchronization".
- *The store's layout* (*Measured (store)*):
  - `conversations/<id>.db`: one SQLite database per conversation, in WAL mode, all 331 with one
    schema. Its `steps` table has the integer columns `idx`, `step_type` and `status` and a
    protobuf `step_payload`.
  - `conversation_summaries.db`, called the conversation index below: one SQLite database, in WAL
    mode, whose table `conversation_summaries` has one row per conversation (331 of 331). Its
    columns are plain SQL values: `conversation_id`, `status` (text), `not_fully_idle`, `killed`,
    `step_count`, `last_user_input_step_index`, `workspace_uris` (a JSON list of one `file://`
    URI in every row), `parent_conversation_id`, `nesting_depth`, and others.
  - The index is a summary the CLI derives, not the conversations' source. Every `agy` start
    reconciles it: the owner's logs hold a reconciliation line per start (*Read (review)*). So a
    second `agy` process can write a conversation's row while the first one's turn runs.
  - A subagent runs in a conversation of its own. The index marks it with
    `parent_conversation_id` and `nesting_depth` (16 rows at depth 1), and
    `agy conversations clean` removes a conversation together with its subagents
    (*Read (review)*).
  - `presence/<id>.lock`: empty files, 146 of them, each named after a conversation.
  - `brain/<id>/.system_generated/logs/`: `transcript.jsonl` and `transcript_full.jsonl`, JSON
    lines, for 303 conversations, with the same 14,936 rows. A row has `step_index`, `type`
    (`USER_INPUT`, `PLANNER_RESPONSE`, `GENERIC`, `SYSTEM_MESSAGE`, `CHECKPOINT`,
    `ERROR_MESSAGE`), `status` (`DONE`, `RUNNING`, `ERROR`, `INVALID`), `source`
    (`USER_EXPLICIT`, `MODEL`, `SYSTEM`) and `created_at`. A `PLANNER_RESPONSE` row also has
    `model`, `input_tokens`, `output_tokens`, `cache_read_tokens` and, when it calls tools,
    `tool_calls`. `transcript.jsonl` shortens long fields and names them in `truncated_fields`
    (4,749 rows; 213 of the 829 `USER_INPUT` rows); `transcript_full.jsonl` shortens none.
- *The index's values* (*Measured (store)*; *Read*, binary):
  - Every row reads `status` `CASCADE_RUN_STATUS_IDLE` and `not_fully_idle` 0, with no
    conversation mid-turn at the time. The binary names five values: `UNSPECIFIED`, `IDLE`,
    `RUNNING`, `CANCELING` and `BUSY`. `not_fully_idle` and the hook's `fullyIdle` both occur in
    the binary.
  - `last_user_input_step_index` is -1 in the 34 rows of conversations that hold no step, and 0
    or more elsewhere. L3's `-i` conversation kept -1 with seven steps (*Live*, below), so the
    column says nothing reliable about a user input.
  - The index and one conversation database were modified in the same second while 11 `agy`
    processes were running, before and after: a running process writes both. None of the 11 held
    either file open, and the index's `-wal` file came and went while they ran. So the CLI opens
    a database to write and closes it again, and its close removes the `-wal` and `-shm` files.
- *The lock files* (*Measured (store)*): each of the 11 running `agy` processes held exactly one
  `presence/<id>.lock` open (`/proc/<pid>/fd`). The 11 ids were distinct, and each named a
  conversation database. The lock is an exclusive `flock` (*Read (review)*), so `/proc/locks`
  names its holder as well. The `exe` link of 9 of those processes read `agy.<n>.old (deleted)`,
  so a process cannot be recognized by that name.
- *What the proxy's reader would do here* (*Read*, proxy; *Measured (store)*). Its rule ends a
  turn at a finished reply that calls no tool.
  - Of the 771 such rows in the local transcripts, 116 are followed by a `SYSTEM_MESSAGE` row and
    then, in 115 cases, by a reply of the model with no input from a person: a turn the session
    started itself. The gap between the reply and that row is 5 seconds at the least, 17 seconds
    at the tenth percentile, 567 seconds at the median and 3,592 seconds at the most. This is the
    hole the first review found in Claude's row rule, measured for `agy`, and no quiet window
    covers it.
  - What starts them, by the tool names of the turns before (a later count of the same
    transcripts: 117 such turns, in 7 conversations, 91 of them in one). 107 have a call of the
    `schedule` tool in the turn before (6) or earlier in their conversation (101); its arguments
    name a duration, a timer condition and a cron expression. Of the 10 with none, 5 follow a
    turn that ran `run_command`, 3 follow `run_workflow` and 1 follows `invoke_subagent`, between
    5 and 328 seconds later. The vendor's changelog names the same causes: timers the agent
    sets, notifications that wake it, and quiet sessions that resume. It also says that a daemon
    task, such as a development server, does not count as work in progress (*Read (review)*).
  - 147 of the 303 transcripts end on a tool row, not on a reply. In 114 transcripts with a
    single input the last rows are a call of the `finish` tool and its result
    (*Read (review)*).
  - The step statuses do not mean what the proxy took them to mean. It read a status above 3 as
    "still being generated". Of the 2,031 step rows with a status above 3, every one is in a
    conversation that is idle and 2,019 are not their conversation's last row; the counts of
    statuses 4 and 7 (10 and 42) match the transcripts' `INVALID` and `ERROR` rows (10 and 44).
- *The first message's text* (*Measured (store)*). In the database it is inside the protobuf
  payload. In the transcript, the `content` of a `USER_INPUT` row is the typed text followed by
  text the CLI adds: of 482 lines of the CLI's input history whose conversation has a transcript,
  none equals a `USER_INPUT` row's content and 456 are contained in one. So a comparison of
  texts can only ask whether the prompt is contained in the content. The input history
  (`history.jsonl`) does not hold a conversation's first prompt in 7 of 10 cases.
- *Reading these databases from another process* (*Measured (scratch)*, and seen in the owner's
  store while this was drafted):
  - Opening a WAL-mode database with `mode=ro` while no process has it open creates its `-wal`
    (0 bytes) and `-shm` (32,768 bytes) files, and a read-only connection cannot remove them. The
    next writer's close does.
  - `mode=ro&immutable=1` creates nothing, but it reads the main file only: while a writer holds
    rows in the WAL it returns the older value. In the check it read `IDLE` where the committed
    value was `RUNNING`.
  - A connection opened for each read, twice a second, slowed a writer that has no busy timeout
    slightly and gave it no error. One `mode=ro` connection held open gave the writer no error and
    no delay and read fresh values (*Read (review)*). A held connection reads the file it opened:
    if the file is replaced, it goes on reading the old one.
- *Trust* (*Measured (fork)*; *Measured (store)*, as booleans). The TUI shows "Do you trust the
  contents of this project?" in a directory under `/tmp` it had not been opened in. The owner's
  `trustedWorkspaces` has six entries. `/home/ollie/Documents/PtychoPINN` and
  `/home/ollie/Documents/ptycho-2026` are listed. `/home/ollie/Documents/ptycho-referee` is not,
  but a parent of it is. A subdirectory does not inherit its parent's trust (*Live*, below).

**What L3 measured** (*Live*; the fact numbers are those of
[What L3 has established, and what is left](#what-l3-has-established-and-what-is-left)). First
stage A and step B1:

- *The launch* (E1). `-i` with the row's flags submitted its argument without a key, and the TUI
  stayed at its prompt until `/exit`.
- *Before a prompt* (E2). TUIs started with no prompt, and TUIs stopped at the trust dialog,
  created no conversation, no index row and no lock.
- *The lock* (E3). The CLI's process held `presence/<id>.lock` of its conversation from about
  half a second before the prompt was stored until it exited, and `/proc/locks` named the same
  pid as the holder of an exclusive `flock`. The launch script used `exec`, so that process was
  the pane's own. `/fork` and subagents were not run in this stage.
- *The index row* (E4). It appeared about a second after the database, read
  `CASCADE_RUN_STATUS_RUNNING` at its first read, stayed off `IDLE` through each turn but for the
  rewrites below, and read `IDLE` after. `last_user_input_step_index` stayed -1 through both
  turns and after the exit, although step 0 was the user input.
- *A background command* (E5). After the reply the row read `IDLE` with `not_fully_idle` 1 for
  the 57 seconds the command waited. Its report arrived as a `SYSTEM_MESSAGE` row and started a
  turn; the row read `RUNNING` half a second later, and `IDLE` with `not_fully_idle` 0 after that
  turn.
- *The transcript against the index* (E4). The transcript showed every change first: the reply
  about 1.0 second before the row's `IDLE` at both turn ends, the report half a second before
  `RUNNING`. Its rows appeared up to 3 seconds after their own `created_at`.
- *Another `agy` start rewrites the row* (E15). Each start reconciles the index (its log line:
  "summary store: reconciliation complete, synced 332 records"), and within a quarter of a second
  the running conversation's row read idle and fully idle:

  | The other start | The row before | The row after | Until the owning process next wrote |
  | --- | --- | --- | --- |
  | During the first model step | running, `not_fully_idle` 1, 0 steps | idle, 0, 0 steps | one poll, under half a second |
  | 1.4 s after the reply was created, with the background command waiting | running, 1, 4 steps | idle, 0, 4 steps | about 2 seconds |

  Nothing bounds a rewrite. It kept the step count, and each ended at a write of the owning
  process that raised that count: a step, or the turn's end. A start after the owner's own write
  at the turn's end would have left the row idle and fully idle until the report, 57 seconds
  later, with the transcript ending on a reply. For 1.5 to 2 seconds of the second rewrite both
  conditions of the first draft's rule held.
- *Processes* (E8). The TUI stayed in the pane's process group. The background command (`bash`,
  then `sleep`) ran as a child of the CLI in a session and process group of its own. An idle TUI
  had no child. No process carrying a launch's marker was left after any launch.
- *The screens* (E9). In a pane of 80 by 24, on 1.5.21 and on 1.5.22, the ready screen and the
  `/exit` row met the fork step's conditions. After a model turn `/exit` exited 0 and printed the
  pair naming the conversation; with no conversation it exited 0 and printed no pair. While a
  turn ran, the status line read `esc to cancel`; with the background command waiting it read
  `? for shortcuts` followed by `1 task(s) · /tasks`.
- *Trust* (E11). A directory four levels below a trusted one showed the dialog: trust is not
  inherited. A directory never trusted showed it, with the fork step's sentence. A launch with
  `--settings '{"trustedWorkspaces": ["<directory>"]}'` showed none, and `settings.json` kept its
  digest and its modification time.
- *The transcript* (E12, E16). `transcript_full.jsonl` held all seven rows after the exit. The
  first `USER_INPUT` row's content was `<USER_REQUEST>`, a newline, the prompt, and 406 further
  characters. `workspace_uris` was the launch directory.
- *The reader* (E14). The watch read the index through one held `mode=ro` connection, twice a
  second; the number of `database is locked` lines in the CLI's logs did not change.
- *What a start of the CLI does besides.* The first launch ran the CLI's updater, which replaced
  the binary; the later launches ran 1.5.22. The starts removed 11 of the owner's log files of
  2026-11-24 by the CLI's own rotation, and moved the `cli.log` link. The first start removed the
  660 `-wal` and `-shm` files the draft's survey had left. Each typed `/exit` added a line to the
  owner's `history.jsonl`; the `-i` prompt added none.
- *Usage.* The one conversation made three model requests of 12,275, 12,682 and 13,002 tokens.

Then steps R1 to R7, on 1.5.22, with the status variables set and the pane's output piped:

- *The status* (E17). The CLI wrote it as ESC `]7501;` value BEL; no sequence ended by ST was
  seen. The value is a list of fields joined by colons, `state` first:

  | When | The value | Its `msg`, decoded |
  | --- | --- | --- |
  | At the start, for about a second | `state=blocked:kind=auth:app=antigravity:msg=…` | "Sign in required" |
  | Then, at the prompt | `state=idle:app=antigravity` | |
  | While a turn ran, and while a background command, a subagent or a timer was outstanding | `state=working:app=antigravity` | |
  | At the idle prompt after a finished turn, and with only a daemon running | `state=done:app=antigravity:msg=…` | "Task complete" |
  | After a key was typed at that prompt (`/exit`, `/fork`) | `state=idle:app=antigravity` | |
  | While the agent asked a question | `state=blocked:kind=question:app=antigravity:msg=…` | "Answer question" |

  `msg` is base64 of a fixed phrase and was carried although `AGY_CLI_OSC7501_MESSAGES` was
  `brief`. Done stood until a key was typed. No failed value was seen.
- *The status through outstanding work* (E18). With a background command: working from the start
  through the reply, the 53 seconds the command waited and the report's turn, and done only after
  the report's reply. Another `agy` start in that wait left the index row idle and fully idle
  for 42.5 seconds, with the transcript ending on a reply; the status stayed working. With a
  subagent: working for the 49 seconds it was outstanding, done after the report's turn.
- *Timers* (E5, E20). With a one-shot timer of the `schedule` tool pending, 30 seconds in one
  step and 120 in another, the status read working and the row idle with `not_fully_idle` 1. When
  it fired, a `SYSTEM_MESSAGE` row started a turn in the TUI; after that turn the status read
  done and the row fully idle.
- *A daemon* (E21). A command started with `IsDaemon` true ran as a child of the CLI in a session
  of its own. With only it running, for 90 seconds, the status read done and the row idle and
  fully idle.
- *A subagent* (E3, E5). Its conversation has a database and an index row at depth 1 that names
  its parent, and no presence file. The CLI held the parent's lock only. The parent's row read
  idle with `not_fully_idle` 1 from its reply until the report.
- *The lock* (E3). In every step the CLI, as the one child of the launch script, held its
  conversation's lock, and `/proc/locks` named the same pid. After `/fork` it held the fork's
  lock and no longer the source's, and the exit pair named the fork.
- *The rule, replayed* (E6). Over the four traces with a turn the session started itself, the
  rule of AG3 fired once each: 3.0 seconds after its conditions first held, and 6.5 to 9.3
  seconds after the last row of the last turn. It did not fire during a turn, during the rewrite
  of the row, or while a timer was pending.
- *Tool output* (E19). A script printed a file holding a 7501 sequence. The TUI showed the
  script's text and not the sequence: it did not reach the pane's output.
- *The hang-up* (E9). `kill-pane` alone emptied the pane's process group within 0.31 seconds;
  SIGTERM and SIGKILL found no process. Afterwards the row was unchanged (idle, fully idle,
  `killed` 0), the lock was released, and no `-wal` file was left.
- *A headless launch on the conversation* (E10, E12), after `/exit` and after the hang-up: it
  exited 0, its stream named that conversation only, and it knew a word given only in the TUI
  turn. The stream's usage for each step equalled the transcript's row for it, field for field.
- *The exit with a daemon running.* The CLI left the process tree within half a second, the pane
  printed the pair and the launch script wrote exit status 0. tmux read the pane as dead from
  1.9 seconds on, but gave no exit status for the 30 seconds the step waited. Without a daemon
  the same exit took 0.22 and 0.43 seconds.
- *A question ended from outside.* After `kill-server` the transcript gained the ask call's
  result row, with status `CANCELED`, and the row read idle and fully idle.
- *At a start,* the CLI's own children included a short-lived `agy` in a session of its own and
  a tmux client.

Then stage C, on 1.5.22, through `python -m orchestrator run --chat` on the built turn, two
calls bound to `agy` with `:timeout-sec`, in a trusted scratch directory:

- *C1, unattended.* The task gave a code word, started a background subagent and a daemon
  (`sleep 100000`), and ended its turn. The status read `working` through the reply, the 34.5
  seconds in which the transcript ended on a reply with the subagent outstanding, and the
  subagent's report turn, then `done` (E18). With the daemon running the status read `done` and
  the record's last index read idle and fully idle, and the rule ended the turn; the pane was gone
  3.98 seconds after its conditions first held (E21). The daemon ran as the CLI's child in a
  session of its own, with a terminal, carrying the attempt's result locator. At the hang-up the
  wrapper ended first and the CLI lived about half a second more, its parent 1; half a second
  after the hang-up the CLI and the daemon were both gone, and 30 seconds later nothing of the
  check was alive and nothing carried the locator (E22). The contract launch resumed the claimed
  conversation, its stream named only that one, and it committed the word (E10). The start's
  `blocked` status was written before the pipe attached and is missing from the status file.
- *C2, held by a read-write client attached from the start.* The task ran `sleep 25` in the
  foreground; after about 3 seconds the CLI wrote the tool's result row as `RUNNING` and went on:
  it moves a foreground command to the background, and the command's end started a turn. A line
  typed during the tool call became a turn of its own about 2 seconds after the first turn's
  reply, with the status `working` throughout and no `done` between the turns (E7). Nothing ended
  while the client was attached; `done` stood for 8 seconds. A further line started a turn; Esc
  during it turned the running tool row `CANCELED` at once and the status `idle` within 0.05
  seconds, with no reply after the input (E13). After another line's turn and `done`, a key typed
  at the prompt turned the status `idle`, deleting it wrote nothing, the status stayed `idle` for
  30 seconds, and the rule ended the turn about 3 seconds after the detach (E23). The attached
  terminal received no status sequence. The record counted 3 typed lines.
- *Records, both runs.* `interactive.json` with `cli` `agy` and no `session_id`;
  `interactive-turn.json` `ended` `idle`, with the claimed id equal to the contract launch's,
  `peer` 0, the model, the last status, the index row idle and fully idle, and the version;
  `session.jsonl` byte-equal to `transcript_full.jsonl` at the hang-up, mode 0600;
  `interactive-status.jsonl` one line a sequence; no stalled-rule notice; `usage.json`
  `complete: false`.
- *Against the stand-in.* The lock came first, the transcript pair existed empty at the claim and
  the input row about half a second later, as the stand-in's `late_rows` mode models. No
  compaction and no replaced index were seen.

Then stage D, on 1.5.23 with `gemini-4-hydrogen` at `low`, on 2026-12-03, of the session-only trust
(AG1). The record is `.tmp/agy-interactive-l3-2026-12-02/stage-d/RESULT.md` of the main checkout,
untracked.

- *D0, by hand, no model turn, nothing typed.* Without `--settings` a directory never trusted showed
  "Do you trust the contents of this project?" at 0.5 seconds, as on 1.5.22; with
  `--settings '{"trustedWorkspaces": ["<dir>"]}'` it showed none and the prompt was ready at 0.5
  seconds. `settings.json` was unchanged. New on 1.5.23: 2.3 seconds after a start with no prompt, a
  notice above the prompt, "Auto is now the default agent mode … esc to dismiss". It did not appear
  in D1 or D2, which started with `-i`.
- *D1, through `run --chat`, unattended,* in a workspace root `agy` had never trusted: the console
  line `interactive`; no dialog in 20 captures 0.25 seconds apart; the TUI's argv `agy --model
  gemini-4-hydrogen --effort low --dangerously-skip-permissions --settings {"trustedWorkspaces":
  ["<the launch directory's real path>"]} -i <task>`; `settings.json` byte-identical with the same
  mtime, the directory not among its trusted entries afterwards; the contract launch resumed the
  claimed conversation (`--conversation <id>`) and committed a word given only in the task turn;
  `interactive-turn.json` with `agy_version` 1.5.23 and `ended` idle; nothing left at the hang-up
  or 30 seconds later. 19 seconds.
- *D2, the same run from a symlinked path:* the same result, the value naming the real path. The
  runtime's working directory was already the resolved path, so D2 does not show that the
  `realpath` in `agy_trust_settings` did the resolving; a unit test pins that.
- Not run live in stage D: the setting in the fork step's TUI (run since, on 1.5.23, by the fork
  plan's L2); a workspace holding `.agents/hooks.json`; a dialog shown although trusted; the hold of
  the start grace, for any CLI.

Not shown by any step:

- a headless launch on a conversation with a timer pending: the rule waited for the timer, so
  the step that would have made that launch was not run;
- done followed by a turn the session starts itself, or by a queued line's turn: in every run
  the status stayed working until the last turn had ended, so E7's gap with a done before it was
  not measured;
- a failed turn, and the index row after an Esc (stage C read no index but the product's).

### AG1. The launch and the trust dialog

- **The row.** `INTERACTIVE_LAUNCH` gains
  `"agy": ("agy", "--model", "${model}", "--effort", "${effort}", "--dangerously-skip-permissions", "-i", "${PROMPT}")`.
  The flags are the headless template's, with `-i` in place of `-p` (*Read*). The task is the
  argument of `-i` and comes last, because `-p` takes the next argument whatever it looks like and
  `-i` may do the same. Model and effort come from the call's policy. Nothing is typed into the
  pane to submit the task: `-i` submitted its argument, with these flags (*Live*).
- **What the row does not carry.** No `--conversation`, since the conversation is new. No
  `--output-format`, a print-mode flag. The row itself carries no `--settings`: its value depends
  on the launch directory, so the reader adds it (below).
- **Which calls.** The built-in `agy` only. `agy_metered`, `agy_plain` and a template a workflow
  registers as `agy` have no row, as Claude's twins have none. By the coordinator's ruling, an
  `agy` call with no `:timeout-sec` runs its open-input task launch under `--chat`, with
  `interactive_no_timeout` on its console line: a rule that stalls (AG3) would otherwise hold
  such a call for ever.
- **Environment.** `prepare_interactive_invocation` already drops the template's `env_unset` for
  any interactive row (*Read*), so no Google key or cloud variable reaches the TUI, and it signs in
  with the subscription login. The adapter creates the pane with the attempt's environment
  (N11, *Measured*), so the command's first word stays `agy` and the fork step's
  `env PATH=…` prefix is not needed. A test pins the pane's `PATH`. The turn adds two variables
  to the TUI's environment and to no other launch: `AGY_CLI_OSC7501=on` and
  `AGY_CLI_OSC7501_MESSAGES=brief` (AG3).
- **The executor.** Plan task T3.2 selects an interactive row by a keyword of its own and passes
  a session id only into a row that has `${SESSION_ID}`. The `agy` row has none: no id is made
  for the launch, and `interactive.json` holds none (AG9).
- **Trust is passed for the session, by the owner's choice** (open decision 1, decided (b) on
  2026-12-03). The reader adds `--settings '{"trustedWorkspaces": ["<D>"]}'` before `-i`
  (`tui_command`, a sixth addition to the seam, AG11; `agy_fork.agy_trust_settings`), `<D>` the
  launch directory as an absolute real path, JSON-encoded so any name survives: a call's
  `:workspace` (a map item's directory), else the workspace root. The task stays the last word.
  With it the CLI showed no dialog and left `settings.json` byte-identical (*Live*, E11, by hand),
  and through the built turn on 1.5.23 too, from a directory never trusted and from a symlinked
  path (*Live*, stage D). A directory below a trusted one does
  not inherit its trust (*Live*), so without the setting every `agy` item of the referee panel,
  each in a directory made for the run, would show the dialog. The fork step passes the same
  setting for its launch directory
  ([D9](provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork)).
- **A dialog shown all the same is refused, never answered.** A release that ignores the setting
  would show the dialog, and the TUI then takes no prompt (*Live*). From the client's start until a
  conversation is claimed (AG2), each poll looks at the pane for the dialog's text, by the fork
  step's `TRUST` condition, which the dialog met in L3. On sight the reader reports it (a fifth
  question of the seam, `refused`, AG11), the loop ends the turn as not taken, and the client is
  ended through the shared hang-up, as every ending is; the call runs its open-input task launch
  with `interactive_task_not_taken`; the
  console line names the directory and the remedy, which is to open `agy` there once and answer
  the dialog. Nothing was typed and no prompt was taken, so no work is lost or done twice.
  - Once a conversation is claimed, the pane is no longer searched for that text. The agent's
    own output can quote the sentence, and that must not end a turn that was taken.
  - If the dialog's text is not recognized and nobody is attached read-write, the start grace of
    N5 gives the same outcome after 60 seconds: the screen only shortens the wait. With a person
    attached read-write an unrecognized dialog is held like any other (N5), and that person can
    answer it, which writes the directory into the owner's `trustedWorkspaces`; the runtime still
    never answers it.
- **The runtime never writes the owner's settings, and never answers the dialog.**
  `trustedWorkspaces` is written by the CLI when a person answers. Answering from the runtime
  would add the directory to the owner's file for good; the session setting writes nothing.
- **A sign-in.** At every start the status reads `blocked` with `kind=auth` for about a second
  before it reads `idle` (*Live*). An `auth` block that still stands when the start grace ends
  means the CLI is waiting for a sign-in: the task was not taken, and the fallback's console line
  says that a sign-in is needed.

### AG2. Which conversation belongs to the call

No flag fixes a new conversation's id, so the runtime has to find it. It does so by the client's
own process, not by anything the agent writes:

- **Before the client starts,** the runtime lists the names in `<home>/conversations/`. `<home>`
  is `.gemini/antigravity-cli` under the client's `HOME`, never the orchestrator's own (N5).
- **The claim.** At each poll the runtime reads which files under `<home>/presence/` the CLI's
  own process holds open (`/proc/<pid>/fd`). The call's conversation `C` is the one id that is a
  canonical UUID, is held by that process, and whose `<C>.db` was not in the listing. Two such
  ids fail the attempt with `interactive_session_ambiguous` after the client is ended.
- **Which process.** The CLI is the one child of the pane's `sh -c` wrapper, found by its parent
  pid. The wrapper never replaces itself with the CLI: it stays to write the exit status. Its pid
  is the client's process group id, which the loop already gives a reader. The process is never
  matched by its `exe` link, which changes when the CLI updates itself, and no other process of
  the pane's group is read, so a command the agent runs cannot offer a lock. The CLI's own
  children, a short-lived `agy` at the start among them (*Live*), are not read either.
- **Why this.** A lock file held open by the TUI's own process is the kernel's record of what
  that process has open. The agent can create files in the store, but it cannot make the TUI's
  process hold one. The claim needs no text comparison, so two items of a map with the same
  prompt in the same directory get their own conversations, and no run-wide lock is needed. The
  same read shows, at every later poll, whether the client is still on `C` (AG7). L3 showed all
  of it (*Live*): the CLI held the lock from the conversation's creation to its exit, as the
  wrapper's one child, with the same pid in `/proc/locks`; a prompt-less TUI held none; and
  after `/fork` it held the fork's lock and no longer the source's.
- **Subagents need no rule.** A subagent's conversation has no presence file, and the CLI holds
  the parent's lock only (*Live*). So a subagent is never a second candidate and never a switch.
- **Taken.** The task was taken once `C`'s transcript holds a `USER_INPUT` row. The index's
  `last_user_input_step_index` cannot serve: it stayed -1 through a whole `-i` conversation
  (*Live*). In L3 the row was in the transcript within a second of the claim. With no taken
  conversation 60 seconds after the client's start, or when the client exits first, the task was
  not taken (N5).
- **The check before running headless.** After the client has ended, the runtime looks once more
  for a conversation that is new since the listing, names the launch directory in its index
  row's `workspace_uris`, and has a `USER_INPUT` row in its transcript. If there is one, the task
  may have been taken in the last moment: the attempt fails `interactive_client_exited` and
  nothing runs twice. Another `agy` call that created a conversation in the same directory in
  those seconds fails this attempt in the same way; `resume` reruns it. Directories are compared
  as real paths, the URI decoded and both sides resolved; the CLI stores the launch directory
  there (*Live*). A subagent's conversation does not match: its transcript begins with a system
  row, not a user input (*Measured (store)*).
  - *A claimed conversation counts as taken once the client has ended,* whether or not its input
    row was read: the lock comes before the prompt is stored, and the rows land late (*Live*,
    stage C: the input row about half a second after the claim). Without this, a client that
    exited between the claim and the input row would let the task run a second time headless
    (the review of T5, F1).
  - *The check fails closed.* It reads each new conversation's transcript first and its index row
    only for one with an input; a listing, a transcript line or an index row it cannot read fails
    the attempt `interactive_store_unreadable` and nothing runs headless (the review, F2).
- **No claim by directory or text is built.** The draft kept one in reserve for a lock that
  failed; the lock held in every step. The first input's text would not have served as an
  equality anyway: its stored content was `<USER_REQUEST>`, a newline, the prompt and 406 further
  characters (*Live*). The input history does not record the `-i` prompt at all (*Live*).

### AG3. When the task turn has ended

The authority is the status the CLI's own process reports to its terminal. The first draft took
the conversation index, as Claude's rule takes the process registry. L3 showed that this cannot
stand: any other `agy` start rewrites a running conversation's row to idle and fully idle, and
nothing bounds how long that reading lasts (*Live*, E15). The status does not pass through a
store that other `agy` processes reconcile: the CLI writes it to its own terminal, so another
start's work cannot change what it says, and in L3 it did not (*Live*, E18). It is not protected
from a writer that aims at this pane: any process of the owner's account can write the sequence
to the pane's terminal (below).

**The rule.** Every half second the runtime reads the last status the CLI wrote, the new lines
of `C`'s transcript and `C`'s row of the index. The task turn has ended when all five hold, at
every poll for the quiet window of 3 seconds:

1. *The CLI reports that it is done.* Among the statuses seen, the last one whose `state` is not
   `idle` has the state `done`. The match is on that field, not on the sequence's bytes: the done
   value also carries `app` and `msg`. An `idle` after a done leaves the turn over: it is what
   done turns into when a key is typed at the prompt. Every other last state keeps the turn open:
   `working`, `blocked` of any kind, and any state on no list, which is where a failed turn is
   expected to fall. So do an `idle` with no done before it, a value without a `state`, no status
   seen yet, and a status reader that has stopped.
2. *The transcript ends on a reply.* Its last row is a `PLANNER_RESPONSE` row with status `DONE`
   and no tool call, and it follows the last `USER_INPUT` row. Or its last two rows are a
   `PLANNER_RESPONSE` whose only tool call is `finish` and that call's result row with status
   `DONE`: the owner's transcripts hold 114 turns that end so. A call is an element of
   `tool_calls` with the keys `name` and `args`, and it has no id: its result is the row that
   follows, one for each call in order, with `source` `MODEL` and `type` `GENERIC` (*Live*: the
   17 tool calls of L3's seven transcripts, none of them a `finish`). So the result is matched
   by its place. A transcript that ends on any
   other tool row, a system row, an error row, a `CANCELED` row or the input itself keeps the
   turn open, and so does one that is missing.
3. *The index does not object.* `C`'s row reads `CASCADE_RUN_STATUS_IDLE` with `not_fully_idle`
   0. Every other value, a missing row, a NULL and a read that fails keep the turn open.
4. *The client is still on `C`* (AG7).
5. *No hold* (AG5).

Conditions 2 and 3 are witnesses. Each can only keep the turn open; neither can end it. L3's
traces show why neither is an authority: the transcript ended on a reply for 57 seconds while a
background command was outstanding, and the index read idle and fully idle while a turn ran.
Replayed over the four traces of L3 that hold a turn the session started itself, the rule fired
once in each, 3.0 seconds after its conditions first held and never before the last turn's last
step (*Live*, E6).

- *How the status is read.*
  - The CLI writes its status as a terminal control sequence, OSC 7501. In a terminal that does
    not answer its check, which a tmux pane does not, it writes it only when `AGY_CLI_OSC7501` is
    `on` (*Read*, changelog). The turn sets that variable, and `AGY_CLI_OSC7501_MESSAGES=brief`.
  - The sequence is ESC `]7501;`, a value, and BEL (*Live*). The value is a list of fields
    joined by colons, each a name, `=` and its content: `state` first, then `kind` for a blocked
    state, `app`, and for some states `msg`. `msg` was base64 of a fixed phrase ("Task complete",
    "Answer question", "Sign in required") and was carried although the setting was `brief`
    (*Live*); no value seen held a command's or a question's text.
  - Right after the pane starts, the runtime pipes the pane's output (`tmux pipe-pane -O`) into
    a small filter of its own. The filter keeps nothing of the screen. For each OSC 7501
    sequence, ended by BEL or by ST, it appends one line, the time and the sequence's value, to
    `interactive-status.jsonl` in the attempt's directory. A value longer than 256 bytes is
    recorded as too long and counts as unknown.
  - The runtime reads that file's complete lines. The last line is the status, and condition 1
    looks back from it past any `idle` lines. At each poll it also asks tmux whether the pane is
    still piped (`#{pane_pipe}`); when it is not, the status is unknown from then on.
  - With tmux 3.4 and a scratch program in the pane (*Measured (scratch)*): the pipe carried an
    OSC 7501 sequence byte for byte, ended by BEL or by ST; a sequence written before the pipe
    was attached was not in it; an attached client's terminal received the pane's text and no
    7501 sequence; `#{pane_pipe}` read 1 while the filter ran and 0 once it had exited.
  - So output from before the pipe is not seen. That can only delay the first status, and a turn
    is never ended on a status that was not seen. In stage C the start's `blocked` status was
    missing from one of the two status files (*Live*). A person who attaches sees nothing of the
    sequence; the attached terminal of stage C received none (*Live*).
  - The status file is in the attempt's directory, where the agent can append to it as it can
    write the other attempt files. That adds nothing to the limit below: the agent can write the
    sequence itself.
- *The states seen, and what the rule does with each* (*Live*):
  - `blocked` with `kind=auth`, for about a second at every start. It keeps the turn open like
    any blocked state. One that stands is the sign-in case (AG1).
  - `idle`, at the prompt before the task is taken. It is not done: no turn has run.
  - `working`, while a turn runs and while a background command, a subagent or a timer of the
    turn is outstanding.
  - `done`, at the prompt after a finished turn, and with only a daemon running. It stood until
    a key was typed.
  - `idle` again, once a key is typed at that prompt. By the coordinator's ruling the turn is
    still over then: the last state that is not `idle` is `done`. So a person who types at the
    prompt after the turn has ended, and submits nothing, does not hold the call. A line they do
    submit turns the status to `working`, and the rule waits for that turn.
    - *What it rests on.* In the hand steps a typed `/exit` and a typed `/fork` each turned done
      to `idle`, and each was followed at once by the exit or the fork. In stage C, with the
      built turn, a key typed after a done turned the status `idle`, deleting it wrote nothing,
      the status stayed `idle` for 30 seconds, and the rule ended the turn about 3 seconds after
      the detach (*Live*, E23). So the rule stands as built.
  - `blocked` with `kind=question`, while the agent asks a question. The call waits for a
    person to answer in the terminal, or for its timeout.
- *Why this is not the screen.* N5 rejects pane text as an authority because a screen depends on
  the theme, the window's size and what has scrolled. The status is none of that: it is a value
  the vendor writes for programs to read, on the same wire.
- *A stated limit: the status can be written by others.* Any process of the owner's account can
  write the sequence to the pane's terminal, the agent's own commands included, and a written
  done value is read as the CLI's. So a process can end the turn early. The runtime does not
  defend against it, by the coordinator's ruling: an agent that wants its turn over can end it
  anyway, by replying. The witnesses still have to agree, so a written done ends nothing while
  the transcript ends on a tool row or the index objects. The accidental case did not occur in
  L3: the TUI removed a 7501 sequence from a tool's output before it reached the pane (*Live*,
  E19).
- *Background work.* The call waits for a background command and for a subagent of the turn,
  because the status reads working until that work has ended and its report's turn is over
  (*Live*: 53 and 49 seconds). Work that never ends holds the call until its timeout (N8).
- *A timer the agent set.* The call waits for it too, by the coordinator's ruling: with a timer
  of the `schedule` tool pending, the CLI's own status reads working (*Live*, 30 and 120
  seconds), and the timer's turn runs in the TUI before the rule can fire. A long timer, or a
  recurring one, therefore holds the call to its timeout, and the guide says so. No witness for
  timers is added. A headless launch never meets a pending timer on the path where the rule
  fired.
- *A daemon is not waited for,* by the coordinator's ruling. With only a daemon running, the
  status read done and the index fully idle (*Live*, 90 seconds), so the rule ends the turn with
  the daemon running. A task must not rely on such a server being alive for the contract turn;
  AG12 says what is known of what becomes of it.
- *Another `agy` start's reconciliation* can make condition 3 hold when it should not. It does
  not reach conditions 1 and 2. So a rewrite of the row only takes one witness away for a while:
  in L3 it did so for 42.5 seconds, and the status kept the turn open (*Live*).
- *A cancelled turn, and a failed one.* A person attached read-write holds the turn while they
  are attached. After an Esc, or after a turn that ended in an error, the transcript does not end
  on a reply: the call waits for a further message or its timeout. After an Esc the running tool
  row read `CANCELED` at once and the status `idle`, neither `done` nor `working` (*Live*, E13),
  so condition 1 keeps the turn open as well. A stated limit, by the coordinator's ruling: a turn
  interrupted with Esc never reaches `done`, so the call stays open until a further line's turn
  ends or the timeout; the guide says so. No failed turn was seen in L3; whatever state it
  reads, it is not `done`, and condition 1 keeps the turn open.
- *A stalled rule tells the operator.* A rule that cannot fire holds the call to its
  `:timeout-sec`, which every interactive `agy` call has (AG1). Each of these writes one line to
  `activity.txt` and one to the console, once for the turn:
  - no status has been seen 30 seconds after the claim;
  - the pane is no longer piped, so the status is unknown;
  - a `blocked` status has stood for 30 seconds; the line names its kind. For `question` it says
    that the agent asks a question and where to answer it; for `auth`, that the CLI wants a
    sign-in; for any other kind, the kind as written;
  - a state that is none of `working`, `idle`, `done` and `blocked` has stood for 30 seconds; the
    line names it. A failed turn is expected to read so; none was seen in L3;
  - done has stood for 30 seconds while a witness objects; the line names the witness.
- *A person typing a further message.* With the CLI's default, a message sent during a turn runs
  as a turn of its own when the current one ends. The status reads working again when it starts,
  and the rule waits for it. While the person stays attached the hold covers the gap, and after a
  detach the window must pass in full (AG5).
- *A turn that ends and starts again* without a person: a queued message, or a report from
  background work. The second is covered by condition 1: the status stays on working until the
  report's turn has ended (*Live*). The first is covered by the quiet window. Stage C saw a line
  typed during a tool call start its turn about 2 seconds after the first turn's reply, under the
  window, but with no `done` between the turns, since a command the CLI had moved to the
  background kept the status working (*Live*, E7): not a clean measurement of the gap, and the
  window stays 3 seconds. L3 never saw done followed by a turn the session started itself.
- *A foreground command moved to the background.* The CLI moves a foreground command that runs
  longer than about 3 seconds to the background (its result row reads `RUNNING`), and the
  command's end starts a turn (*Live*, stage C). The status reads working meanwhile, so the call
  waits for it as for any background command.
- *The hole the first review found in Claude's rule,* rows of a new turn after an apparent end,
  cannot open here in the same way: no row shape is read as an end. Condition 2 is a witness
  only. The rule can end a turn early only if the CLI itself reports done while the conversation
  still has work, and both witnesses fail to object at the same time.
- *How the transcript is read.* `transcript.jsonl`, the documented file, as complete lines from a
  byte cursor (`read_complete_lines`); only each row's `type`, `status` and whether it has
  `tool_calls` are used. The CLI rewrites the file when it compacts a conversation (*Read*, the
  vendor's changelog for 1.1.13), so a file that is shorter than the cursor, or whose inode
  changed, is read again from its start. Its rows appeared up to 3 seconds after their own times
  and about a second before the index followed (*Live*). With the quiet window, the rule fired
  6.5 to 9.3 seconds after the last row's own time (*Live*): that is how late a turn's end is
  seen.
- *How the index is read.* One read-only connection for the turn: `file:<index>?mode=ro`, opened
  when the conversation is claimed and closed when the client has ended, with one `SELECT` by
  primary key at each poll and no transaction left open between polls.
  - *Why one connection.* In the review's measurement it gave a writer neither an error nor a
    delay, where a connection per read slowed the writer. L3's watch read the index this way
    through all its launches, and the CLI logged no further lock error (*Live*, E14).
  - *Its guard.* A held connection reads the file it opened. At every poll the runtime compares
    the device and inode of the index's path with those of the open file, and opens again on a
    difference or after any error. A read that cannot be made keeps the turn open.
  - *Never `immutable=1`,* which read a stale `IDLE` (*Measured (scratch)*). No conversation
    database is opened.
  - *What it leaves beside the index.* While the connection is open the CLI cannot remove the
    index's `-wal` and `-shm` files at its own close, so both stay through the turn. After the
    turn they remain until the CLI's next close. The runtime writes no row.
- *The screen is not part of the rule.* L3 saw the status line change with the turn and with a
  waiting task, but a person can leave text in the input box, and N5 rejects pane text as an
  authority for an end. The pane is looked at for one thing only, the trust dialog before a
  conversation is claimed (AG1).

### AG4. Versions

- **No refusal by version string.** The CLI went from 1.5.20 to 1.5.21 within two days of the
  fork's live check, ran under 9 of 11 sessions from a binary it had already replaced, and
  updated itself to 1.5.22 at the first launch of L3 (*Live*). A check that runs the call
  headless on any version but the one L3 saw would switch the client off at the next update, and
  the only remedy would be another paid live check and a code change. Claude's client has no
  such check either.
- **The store's shape is checked instead, before anything starts.** The call runs interactive
  only if the index exists and its table has the columns the turn reads (`conversation_id`,
  `status`, `not_fully_idle`, `workspace_uris`). Otherwise it runs headless with
  `interactive_store_unsupported`.
- **A release that stops reporting its status,** or that writes it in another form, needs no
  check of its own. No `state` is ever read, the turn is held to its timeout, the first notice of
  AG3 says so after 30 seconds, and the failure's message names the versions.
- **The version is recorded.** `agy --version`, run before the launch as the fork step runs it,
  goes into `interactive-turn.json` (`agy_version`, `null` when unknown), by the coordinator's
  ruling; `interactive.json` does not carry it. It is the version of the
  binary that starts; that start may replace the binary for the next. A constant beside
  `AGY_FORK_VERIFIED` (`AGY_INTERACTIVE_VERIFIED`) names the last version checked live, 1.5.23
  (L3's full checks on 1.5.22, stage D's unattended turn with the session trust on 1.5.23), and the
  messages of a turn that failed on the status or the store name both.
- **What no check catches:** a release in which the CLI reports done while work is outstanding,
  as the changelog says an earlier release did. Both witnesses would then have to fail too.

### AG5. The hold

Unchanged and shared. The hold asks tmux whether a read-write client is attached to the attempt's
private server (`_Watch._held`, `list-clients -F '#{client_readonly} #{client_name}'`), writes its
two notices, reads a failed listing as held, and starts the quiet window again when it is released
(*Read*). None of it reads a CLI's store, so the `agy` turn uses it as it is.

### AG6. Ending the client

The client is ended by the adapter's `hang_up` alone, as Claude's is (N7): after the end rule, on
a timeout, on a signal and on any failure. The runtime types nothing into the client.

- *What L3 showed of it* (*Live*, E9, E10). Closing the pane alone ended the client within 0.31
  seconds; SIGTERM and SIGKILL found no process. The index row was unchanged, the lock was
  released and no `-wal` file was left. A headless launch on that conversation then named it and
  knew a word given only in the TUI turn, as one did after a typed `/exit`.
- *Verified afterwards:* the cleanup's proof that the client's process group is empty and its
  server gone, as for Claude. A cleanup that cannot prove it fails the attempt
  `interactive_cleanup_incomplete`.
- *A typed `/exit` is not built,* by the coordinator's ruling. The draft chose it while the
  hang-up was not shown to be clean and the lock was not shown to follow a switch of
  conversation. Both are shown now, and the typed exit cost keys typed into the client, a line in
  the owner's input history for each call, and the fork step's screens as a dependency of the
  turn.
- *What the exit line gave, and what replaces it.* The line the TUI prints at `/exit` names the
  conversation it ended on, and the draft used it as a second confirmation of `C`. Nothing
  replaces it. `C` rests on the lock the CLI's own process held at the last poll before the end,
  which L3 saw move with a `/fork`, and on the executor's check that the contract launch's
  stream names `C` (AG7).
- *A daemon at the client's end.* In stage C the CLI and the daemon its task started were both
  gone half a second after the hang-up, and nothing carried the attempt's result locator 30
  seconds later (*Live*, E22). So plan task T5.8, a step that ends the client's leftover
  processes, is not built; AG12 says what a survivor would mean.

### AG7. The contract turn

- **It runs headless on `C`,** by two-turn's `resume_command` (`--conversation C`), after the
  client has ended, so two processes never write one conversation (N2). The executor's existing
  check fails a launch whose stream names another conversation. A headless launch on a
  conversation whose last turn ran in the TUI named that conversation only and knew a word given
  only in the TUI turn, after `/exit` and after a hang-up (*Live*, E10).
- **What is checked about the id:** it is a canonical UUID; `<C>.db` exists and was not in the
  listing; the client's process held its lock at the last poll before the end; and the contract
  launch's stream names it.
- **`/fork`, `/resume` or a new conversation inside the TUI.** The client's process then holds
  another conversation's lock; after `/fork` it held the fork's and no longer the source's
  (*Live*). Once no read-write client is attached, the runtime ends the client by `hang_up` and
  fails the attempt `interactive_session_switched`; `C` is not resumed. A poll that finds no lock
  held by a live client keeps the turn open and decides nothing. This is Claude's rule (N6), read
  from the lock instead of the registry.
- **`/rewind` and `/compact`** keep the conversation as far as the documentation says. The
  contract resumes what they left. If one of them changes the id, it is a switch.
- **A model or effort changed in the TUI.** The contract launch names the policy's model and
  effort again. `interactive-turn.json`'s `models` shows what the task turn used (N10).

### AG8. Usage and the spend cap

- `usage.json` is two-turn's merge of the contract launches, marked `complete: false` with
  `reason: interactive_task_turn`, by the code Claude's turn uses (`output.incomplete`). An
  attempt whose task turn failed has unknown usage (N12).
- `agy`'s merge rule is `sum`: each launch reports its own steps. So the contract launches never
  cover the task turn, and L2's route for Claude, a resumed launch that reports the session's
  totals, does not exist here.
- The task turn's tokens are in the transcript's `PLANNER_RESPONSE` rows. For a headless turn
  they equalled the stream's usage for the same steps, field for field (*Live*, E12), so a later
  tranche may meter the task turn from the copied transcript. T5 records the models and does not
  meter.
- Under `--max-cost-usd` the call does not run interactive (`interactive_capped_run`), and a
  Gemini model is refused by the cap as unpriced before that.

### AG9. Records

| File | For `agy` |
| --- | --- |
| `interactive.json` | As N9, with `"cli": "agy"`. No `session_id`: it is not known before the client starts. The version is in `interactive-turn.json` (AG4) |
| `session.jsonl` | A byte copy, mode 0600, of `transcript_full.jsonl` as it stands when the client has ended; `transcript.jsonl` when only that exists; no file when neither does. Never the database: it can be tens of megabytes (the largest here is 63 MB), it is protobuf, and a byte copy of a SQLite file with a WAL is not a consistent copy. The largest local transcript is 9.3 MB, the median 29 kB |
| `interactive-status.jsonl` | Appended by the status filter while the client lives: one line for each status the CLI wrote to its terminal, with its time and its value. In every value seen the `msg` field held a fixed phrase and no command or question text (*Live*). The filter writes nothing else of the pane's output. The pipe attaches after the client has started, so the start's first status can be missing (*Live*, stage C) |
| `interactive-turn.json` | `session_id` (`C`, or `null`), `ended` (N9's values), `typed` (the `USER_INPUT` rows with `source` `USER_EXPLICIT` after the first), `peer` 0, `models` (the `model` of the `PLANNER_RESPONSE` rows), `status` (the `state` and `kind` of the last terminal status seen), `index` (the last `status` and `not_fully_idle` the poll saw) and `agy_version`. It has no `registry` |
| `activity.txt`, `stdout.txt`, `stderr.txt`, `usage.json`, `prompt.txt`, `result.json` | As N9 |

The conversation stays in the owner's store, as every headless `agy` call's does.
`agy conversations clean <id>` removes it, with its subagents' conversations, and leaves their
`brain/<id>/` directories (*Live*). The command must always be given an id: with no id it matches
every conversation. A turn ended from outside while the agent asked a question leaves that call's
result row in the transcript with status `CANCELED` (*Live*); the copy holds it when the CLI wrote
it before the copy was made.

### AG10. Features that exist

- **`:fork-session` on an `agy` call: out.** Under `--chat` such a call keeps its fork step and
  its headless launches. An interactive task turn on a fork would need a second launch shape
  (`--conversation F -i T1`, not verified), a "taken" rule for a conversation that already has
  history, and two TUI sessions in one attempt. Its console line reads
  `headless [interactive_fork_session]`, a code of its own: `interactive_unsupported_template`,
  which it read before T5, would be untrue now that the template has a client.
- **`:continue-session`** never reaches the turn: with two-turn delivery it is refused at compile
  time.
- **A `:parallel` map with `:workspace` per item.** Each item has its own reservation, server and
  socket (N11). Each client's claim is its own process's lock, so items need no lock between them
  and cannot take each other's conversation, in one directory or in several. Each item's turn
  trusts its own directory for its session (AG1); an item that shows a dialog all the same runs
  headless, and the others are not affected.
- **The Chat tab** needs no change. A live row is an attempt with `interactive.json` and no
  `messages/`, whatever its CLI. An ended row's continue command is `INTERACTIVE_CONTINUE`'s `agy`
  row, read from the head of `stdout.txt`, where the contract launch names `C`.
- **The browser link of tranche T2** attaches to the pane that `interactive.json`'s reservation
  names, so it serves an `agy` pane as it serves Claude's, and its client holds the turn.
- **Open input.** A two-turn `agy` call opens its task launch's input today. Under `--chat` with
  T5 the task turn is the TUI, and every fallback returns to that open-input launch.
  `orchestrator message` refuses an interactive row (N10).

### AG11. What is shared and what is per CLI

- **Shared, unchanged:** the reservation and the adapter's start without a turn queue,
  `interactive.json`, the console line, the live-call registration, the deadline, the hold,
  `hang_up` and its proof, the writing of the records, and the readers of the attempt's files
  (Chat tab, `report`, `resume`'s refusal).
- **The reader seam is built** (plan T3.0). `_READERS` in `interactive_turns.py` maps a launch
  row's first word to a reader, and the loop, the start and the record ask it the seven questions
  listed under
  [The Codex Client](#the-codex-client-what-it-shares-with-claudes-and-what-is-its-own). `agy`'s
  reader answers them:
  - *read what is new:* the status file's lines, the transcript's lines, the index row, and the
    lock the CLI's process holds;
  - *taken:* while the client lives, a claimed conversation whose transcript holds a user input;
    once it has ended, AG2's check before running headless;
  - *the session's id:* `C`, and none before the claim;
  - *left the session:* the lock on another conversation;
  - *over and at rest for the quiet window:* AG3's rule, with the clock a hold restarts;
  - *a client that exited had ended its turn:* the rule's conditions at the last reads;
  - *the file to copy and the record's facts:* AG9.
- **What `agy` needs beyond the seven questions.** Its client is not only a store to read: it
  has a dialog to refuse, a status to switch on and pipe, and notices to write. T5 adds these to
  the seam, and Claude's and Codex's readers answer each with nothing, their tests unchanged:
  - reasons of its own to run headless, asked before the reservation: no timeout, the index's
    shape;
  - variables for the TUI's environment;
  - to be told the pane once it has started, with the attempt's directory and the two functions
    that write to `activity.txt` and to the console. With them the reader pipes the pane into the
    status filter, looks at the pane for the trust dialog until the claim, and writes the notices
    of a stalled rule;
  - whether the client shows something the runtime never answers (`refused`): the trust dialog,
    which ends the turn as not taken at once, through the shared hang-up;
  - a sentence for the console line when the task was not taken: the trust dialog, a sign-in;
  - words added to its launch row (`tui_command`): the session-only trust of the launch directory
    (AG1).

  The Codex section names this cost: a CLI that needs more than those questions changes the
  loop. Ending the client is not among them: it is the shared `hang_up`.
- **A row needs its reader.** `task_turn` looks the reader up by the row's first word, and a row
  with no reader raises a plain `KeyError` (the review of T3.0). So the `agy` row and the `agy`
  reader land in one change.
- **New for `agy`:** the row; the shape check; `orchestrator/providers/native_store_agy.py`
  (the home from the client's environment, the status filter and its reader, the index row, the
  lock the CLI's process holds, the transcript's facts), beside `native_store_claude.py`; the two
  environment variables and the `pipe-pane` of AG3.
- **Shared with the fork step, by import from `orchestrator/providers/agy_fork.py`:** the trust
  condition as it is (`TRUST` and `_rows`, over a `capture-pane` of the turn's own), and
  `_version`, which runs `agy --version`. Nothing in `agy_fork.py` changes. The fork step's
  typing, its `/exit` conditions and its exit pair stay the fork step's alone.

### AG12. What must not regress

- **P1.** The client's process group and its tmux server are in the run's live calls from the
  start through the hang-up, as built: a first signal hangs the client up, and a third kills the
  group and the server. The status filter is a child of the tmux server and ends with it.
- **A background command is outside the pane's process group** (*Live*): the CLI starts it, and a
  daemon, as its own child in a session of its own. Two things follow.
  - *What the call waits for* is decided by the CLI's status (AG3), not by the process group: a
    background command, a subagent or a timer holds the turn while the status says working; a
    daemon does not.
  - *What the hang-up reaches.* The hang-up and its proof cover the pane's group only. A command
    that is still running when the client is ended, a daemon after a normal end or any background
    command after a timeout or a signal, is not signalled and is not in the proof. If it lives
    on, it carries the attempt's result locator. After a SIGKILL of the run the attempt is
    pending, so P2 finds it: `resume` and `invalidate` refuse while it lives, and name its pid.
    After an attempt that failed, a timeout for one, the refusal as built does not cover it (it
    covers pending attempts only), as for Claude and Codex; the coordinator left that unchanged.
    This is the limit a headless call has.
  - *What does live on.* In stage C nothing did: half a second after the hang-up the CLI and the
    daemon its task started were gone, and 30 seconds later nothing carried the locator (*Live*,
    E22). So the step that would end the client's leftover processes (plan T5.8) is not built,
    by the coordinator's ruling, as T3.6 is not for Codex.
- **P2.** After a SIGKILL of the run the client and its server live on with the result locator,
  and `resume` and `invalidate` refuse with the attach and `kill-server` lines from
  `interactive.json`, as built. The conversation the orphan made is named by no record;
  `agy conversations list` shows it.
- **P3.** Unchanged.
- **Environment.** As N11; the test sets every name of `AGY_ENV_UNSET` in the parent and finds
  none in the TUI's environment. The two status variables are set for the TUI only.
- **What every start of the CLI does** (*Live*), the TUI's as a headless launch's: it may run the
  CLI's updater, which replaces the binary for later launches; it adds a log file and moves the
  `cli.log` link, and its rotation removed 11 of the owner's older log files during L3's first
  stage and none during its later steps; it reconciles the index, which rewrites the rows of conversations other processes
  are running; and it removes `-wal` and `-shm` files left beside closed databases. None of this
  is new with the interactive turn, and none of it is the runtime's writing.
- **The owner's files.** The runtime writes none of them: not `settings.json`, not a hook file,
  not a row of any database, and it types nothing that the CLI would record in its input
  history. One thing it causes is the CLI's own: the index's `-wal` and `-shm` files, which a
  reader keeps in place (AG3).
- **A run without `--chat`** is byte-identical, and so is one whose `agy` calls fall back.

### What L3 has established, and what is left

The stages are those of the plan's
[L3](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks). Stages A and B,
the hand stages, have run (*Live*), and no answer of theirs stops T5. Stage C ran the built
turn, and no answer of its stops it either.

**Answered by the hand stages.**

| # | Fact | Answer | What the design does with it |
| --- | --- | --- | --- |
| E1 | `-i` with the row's flags submits its argument, and the TUI stays at its prompt | Holds | AG1's row |
| E2 | A TUI given no prompt, or stopped at the trust dialog, creates no conversation, no index row and no lock | Holds | A claim means a prompt was given; "taken" still asks for the `USER_INPUT` row (AG2) |
| E3 | The CLI's own process holds its conversation's lock from its creation to the exit; `/proc/locks` names the same pid; after `/fork` it holds the fork's; what it holds with a subagent | Holds. The CLI is the wrapper's one child. After `/fork` it held the fork's lock only, and the exit pair named the fork. A subagent's conversation has no presence file | The lock claim and the live switch check (AG2, AG7). No claim by directory or text, and no rule for subagents |
| E4 | The index row appears within seconds, is off `IDLE` while a turn runs and `IDLE` after | Holds, but for E15. `last_user_input_step_index` stayed -1 | "Taken" reads the transcript, not that column (AG2) |
| E5 | What the index row reads with work outstanding | A background command: `not_fully_idle` 1 for 57 s, then running at the report. A subagent: the parent's row `not_fully_idle` 1 until the report; the child's own row at depth 1. A timer: `not_fully_idle` 1 while pending, running when it fires | The index is a witness (AG3) |
| E6 | The whole rule of AG3, with its 3 seconds, replayed over the traces, never fires before a turn's last step | Holds over four traces: it fired once in each, 3.0 s after its conditions first held and 6.5 to 9.3 s after the last row of the last turn | AG3 stands |
| E8 | The TUI's tools and background commands stay in the pane's process group | Does not hold: a background command and a daemon run in sessions of their own | A stated limit (AG12) |
| E9 | `/exit` under the fork step's conditions, in a pane of 80 by 24, exits 0 and prints the pair after a model turn. A hang-up at an idle prompt leaves the conversation as `/exit` does | Holds, on 1.5.21 and 1.5.22. Closing the pane alone ended the client in 0.31 s; the row was unchanged and the lock released | AG6: the hang-up alone. The typed exit is not built |
| E10 | A headless `--conversation C` launch after a TUI turn names `C` and knows a word given only in the task turn | Holds, after `/exit` and after a hang-up | AG7 |
| E11 | Trust: inherited by a subdirectory; shown where never trusted; passed for the session without a write | Not inherited. Shown. The session-only setting shows no dialog and leaves `settings.json` unchanged | AG1 passes it (open decision 1, decided (b)); a dialog shown all the same is refused. Through the built turn on 1.5.23 (stage D): no dialog, `settings.json` unchanged |
| E12 | `transcript_full.jsonl` holds the turn's rows once the client has exited, and its token fields equal the stream's usage | Holds, field for field | AG9; a later tranche may meter from the copy (AG8) |
| E14 | The index's reader does not disturb the CLI | Holds through both stages: no further `database is locked` line | AG3's held connection |
| E15 | Another `agy` start does not change a running conversation's row to idle | **Does not hold** | The index is not the authority (AG3) |
| E16 | `workspace_uris` is the launch directory; the first `USER_INPUT` content against the prompt | The launch directory. The content contains the prompt after `<USER_REQUEST>` and a newline | AG2's check before a headless run |
| E17 | The TUI in a tmux pane writes its status as OSC 7501 with the two variables set; its form; the values; done differs from a question | Holds: ESC `]7501;` value BEL, the value a list of fields. `state=blocked:kind=auth` for about a second at the start, `state=idle`, `state=working`, `state=done` with a `msg` also under the brief setting and standing until a key is typed, `state=blocked:kind=question` | Condition 1 matches the `state` field; a blocked state writes its notice (AG3) |
| E18 | The status is never done while a turn runs or while a background command or a subagent is outstanding, also while another start has rewritten the index row | Holds: working through 53 s of a command, 49 s of a subagent and 42.5 s of a rewritten row | AG3 stands |
| E19 | Ordinary tool output that holds a 7501 sequence does not pass through the TUI to the pane | Holds: the TUI removed the sequence | AG3's stated limit stands as written |
| E20 | A timer pending when the client is ended does not hold or enter the headless launch that follows | Not reached: with a timer pending the status read working, so the rule waited and the timer's turn ran in the TUI | The call waits for a timer; no third witness (AG3) |
| E21 | With only a daemon running: the status reads done, and the index row fully idle | Holds, for 90 s | The call does not wait for a daemon (AG3) |

**Answered by stage C,** through the built turn.

| # | Fact | Answer | What the design does with it |
| --- | --- | --- | --- |
| E7 | The gap between a turn's end and the start of a queued message's turn is under the quiet window | A line typed during a tool call started its turn about 2 s after the first turn's reply, under the window; but a command the CLI had moved to the background kept the status working, so no done stood between the turns. Not a clean measurement of the gap | The window stays 3 seconds |
| E13 | After an Esc on a running turn: the status, the row's statuses, and whether a reply follows the input | The running tool row read `CANCELED` at once, the status `idle` (neither `done` nor `working`), and no reply followed. The index after the Esc was not read | A stated limit: the call stays open until a further line's turn ends or the timeout (AG3) |
| E22 | When the task started a daemon: nothing of the client is left after the hang-up and its cleanup | Holds: the CLI and the daemon were gone half a second after the hang-up, and nothing carried the locator 30 s later | AG12 stands; plan task T5.8 is not built |
| E23 | After a key typed at the prompt of a finished turn and the input cleared, the status reads `idle` and stays so with nothing outstanding; with nobody attached, the built rule then ends the turn | Holds: `idle` at the key, nothing at its deletion, `idle` for 30 s, the end about 3 s after the detach | AG3's condition 1 stands |

Stage C also ran the built turn through what the hand stages showed by hand, and each held: the
rule waiting for a subagent's report turn (E18), the end with only a daemon running (E21), the
hang-up (E9), and the contract turn knowing the task turn's word (E10).

### Not chosen

Four ways to decide a turn's end were weighed again after E15.

- **The index as the authority,** the first draft's rule. Another `agy` start rewrites the row to
  idle and fully idle, and the reading stands until the owning process writes again (*Live*). A
  workflow's own parallel `agy` calls are such starts, and so are the owner's sessions.
- **The index made safe.** Two ways were considered, and neither is sound.
  - *Ignoring a rewrite that comes with another process's start.* The runtime cannot see every
    start: the owner's sessions, other runs, and headless launches all reconcile. A start it
    missed is a turn ended early.
  - *Trusting an idle reading only when the owning process wrote it.* The row does not say who
    wrote it. In the one trace the step count rose with the owner's writes and not with the
    rewrites, but that is a side effect seen twice. A rewrite that lands between the owner's
    write and the next poll reads as the owner's. And work that ends without a new step gives no
    write to trust, so such a turn would never end.
- **The transcript as the authority.** It is the conversation's own file and led the index at
  every change (*Live*). But its rows cannot say whether work is outstanding: it ended on a reply
  for the 57 seconds a background command waited, and the owner's transcripts hold 117 turns the
  session started after such a reply. It is a witness (AG3, condition 2).
- **The vendor's `Stop` hook,** with `terminationReason` and `fullyIdle`. It is the documented
  signal, and it comes from the owning process.
  - *Why it is not the choice.* No way to give it for one session has been shown. By the
    vendor's documentation hooks in the CLI's `settings.json` "aren't loaded", and the changelog
    names `hooks.json` files as their only source, so `--settings` alone cannot carry one as it
    carried trust. The plain file routes write where the runtime must not: `.agents/hooks.json`
    in the launch directory, which the owner's own sessions there would run too and a crash would
    leave behind; the owner's `~/.gemini/config/hooks.json`; or a plugin the owner installs once.
  - *One route not examined:* `--add-dir <a directory the attempt owns>` that holds an
    `.agents/hooks.json`, trusted for the session with `--settings`. The changelog says
    workspace-local hooks are reloaded when the workspaces change. Nothing would be written
    outside the attempt's own directory. Whether hooks of an added directory load, and fire, is
    not known.
  - *What it has in common with the status.* Both report changes, and what the runtime holds is
    the last report. The hook's last report says less: a `Stop` that is not fully idle is
    followed by nothing when the work ends quietly, so a second hook would have to mark each
    start.
  - *What would have to be shown live before relying on it:* that a hook from the chosen file
    fires in the TUI at every end of an execution, with `conversationId` and `fullyIdle`; what
    `fullyIdle` reads with a background command, a subagent and a timer outstanding, and whether
    a further `Stop` follows when that work ends; that a hook marking the start of an execution
    (`PreInvocation`) fires for turns the session starts itself; what a hook that fails or runs
    out of time does to the turn; and that the agent, which can write both the hook file and the
    marker the hook writes, does not do so in ordinary work.
  - E17 and E18 held, so it was not needed. It stays the route to check, by the `--add-dir`
    variant first, if a later release stops reporting its status.
- **The lock** shows which conversation the process has open, not whether a turn runs. It stays
  what it is: the claim and the switch check.
- **A third witness for timers,** a `schedule` call with no `SYSTEM_MESSAGE` row after it.
  Dropped by the coordinator's ruling: with a timer pending the status itself reads working
  (*Live*).
- **A claim by directory and contained text.** It was kept in reserve while the lock was not
  shown; the lock held in every step.
- **The CLI's child processes** (`/proc`). A running command showed as a child of the CLI, and an
  idle TUI had none (*Live*). But a model step, a subagent and a timer have no process, and a
  daemon is a child that is not work. It cannot say that a turn has ended, and as a witness it
  would hold every call that starts a server until its timeout.
- **The screen's status line.** It read `esc to cancel` while a turn ran and showed `1 task(s)`
  while the command waited (*Live*). It is pane text (N5), and the status of AG3 is the same
  information in the form the vendor made for programs.
- **The proxy's reader** of `conversations/<id>.db`: protobuf field numbers, a reading of the
  step statuses that the local store does not support, and an end rule that it contradicts.
- **A refusal by version string** (AG4).
- **Answering the trust dialog** (AG1).
- **Opening a conversation's database** during or after the turn, and `immutable=1` for the
  index (AG3).
- **A connection to the index for every read.** It needs no guard against a replaced file, but
  it slowed a writer in the review's measurement, and the owner's sessions are the writers.
- **A typed `/exit`, or Ctrl+D, to end the client.** Dropped by the coordinator's ruling: the
  hang-up is shown clean, and the lock is shown to follow a switch of conversation (AG6).
- **`agy acp`:** no TUI to attach to (Rejected Alternatives, above).
- **Fork plus interactive** (AG10).

### What these choices make harder later

- *The terminal status as the end signal.* The rule depends on an environment variable and on a
  form the vendor has not documented: the sequence, its fields and the word `done`. A release
  that changes any of them holds every `agy` call under `--chat` to its timeout, with a notice
  and a message naming the versions, until L3's status steps are run again. One that reports done too early, as an earlier release did, is caught only if a
  witness objects.
- *A status anyone can write.* A process of the owner's account that writes the done value to
  the pane ends the turn once the witnesses agree. Nothing in a record tells a written value from
  the CLI's.
- *Three things read for one decision.* The status, the transcript and the index can each stall
  a call when the vendor changes it. The lines of AG3 say which one objected, and
  `interactive-turn.json` records the last value of each.
- *No `agy` terminal without a timeout.* An author who leaves `:timeout-sec` off an `agy` call
  gets it headless under `--chat`, with a reason, and has to learn why.
- *A timer holds the call.* An agent that sets a long timer makes its call fail by timeout,
  where the same task run headless might have ended sooner. The guide has to say so.
- *`idle` after a done counts as done.* It rests on the hand steps' two observations and stage C's
  one through the built turn. A release in which `idle` follows a done while work is outstanding
  would end a turn early if both witnesses failed with it.
- *An Esc leaves the call open.* A turn interrupted with Esc never reports done, so the call waits
  for a further line's turn or its timeout. A person who interrupts the agent has to submit a
  line for the call to go on.
- *No second confirmation of the conversation.* The id rests on the lock alone until the
  contract launch names it. A CLI that held another conversation's lock would be resumed on that
  conversation.
- *One more attempt file and one more process.* `interactive-status.jsonl` and the filter that
  writes it exist for every interactive `agy` attempt.
- *One held connection to the index.* Its safety rests on the inode comparison: a reader that
  missed a replaced index would go on reading a frozen row. A test must keep that guard.
- *The lock claim.* It reads `/proc`, so it is Linux only, and it rests on the CLI's undocumented
  `presence` directory. A CLI that stops holding those files makes every call "not taken" after
  the start grace.
- *The trust condition is the fork step's.* A change to that sentence or to how the fork step
  reads rows must be run against the turn's tests too.
- *The shape check instead of a version check.* A release that keeps the columns and changes what
  they mean runs unnoticed until someone reads a wrongly ended turn's record.
- *Background commands outside the pane's group.* A daemon the task starts is not signalled by
  the hang-up. In stage C none outlived it, so plan task T5.8 is not built; a release whose
  daemon does outlive it leaves a process with the result locator, which blocks a `resume` after
  a SIGKILL of the run until someone stops it, and which a `resume` after a failed attempt does
  not see.
- *Fork out of scope.* An author who wants to steer an `agy` call that forks a session cannot,
  and adding it later means the second launch shape and its own live check.
- *The per-CLI seam.* `agy` adds six things to it that no other client uses (AG11). Each is one
  more method that every reader must answer, and one more place a fourth CLI has to consider.
- *No metering of the task turn.* A run with an interactive `agy` attempt cannot be resumed under
  a cap, and for `agy` no later answer of L2 lifts that: only a reader of the transcript's token
  fields would.

### Open decisions for the owner or the coordinator

1. **The trust dialog, for the owner: decided (b).** The owner, 2026-12-03 (plan ledger): "select
   agy trust use yolo mode", read by the coordinator as (b): the session-only setting for the launch
   directory is passed always, and the fork step's TUI is aligned in the same change. Built (AG1);
   a dialog shown all the same is still refused. T5 had been built with (a). Trust is not inherited
   by a subdirectory (*Live*), so under (a) every `agy` item of the referee panel, each in a
   directory made for the run, showed the dialog. The options as they were weighed:
   - *What trust gives the CLI,* by the vendor's text: a trusted workspace's `.agents/hooks.json`
     is loaded, and its hooks are shell commands the CLI runs on events without the model
     choosing them; since 1.5.21 a `PostToolUse` hook can replace the tool output the model sees;
     and project agents in `.agents/agents/` are recognised. Whether the headless `-p` launch of
     the same call loads a workspace's hooks without trust is not known.
   - *(a) Refuse, and pass nothing.* Such items always run headless, each with its line and its
     reason. The runtime makes no trust decision. *What it makes harder:* T5 gives the referee
     panel nothing for its `agy` referees, and any workflow that works in directories made per
     run has the same result; the remedy, a person opening `agy` in the directory, cannot be
     applied to a directory that does not exist yet.
   - *(b) Pass the session-only setting for the launch directory, always.* The TUI starts without
     a dialog, and nothing is written to the owner's settings (*Live*). *What it makes harder:*
     the runtime then trusts, for the TUI, whatever directory a workflow names, without the owner
     seeing a question. A workflow pointed at a repository from elsewhere would have that
     repository's hooks run in the TUI. The fork step would refuse a dialog that the interactive
     turn no longer shows, until it is aligned by a decision of its own.
   - *(b′) Pass it only when the launch directory holds no `.agents/` and no `.agent/` at
     launch; otherwise refuse, as in (a).* A directory with neither has no workspace hooks or
     project agents for trust to load, so the setting only removes the question. *What it makes
     harder:* one more check before the launch, on two directory names that are the vendor's to
     change; a workspace that does carry its own agents or hooks still gets no `agy` terminal
     until a person trusts it; and the check looks at the launch directory only, so whether the
     CLI also reads an `.agents/` of a repository root above it is one more thing not known.
   - *Recommended then: (b′).* It serves the referee panel, whose directories are new and empty of
     both, and it leaves the question with the owner wherever trust would load something. The owner
     chose (b); what it makes harder is (b)'s line above, and the spec states it
     ([security](../../specs/security.md)).
   - *Where it went:* the reader's `tui_command` adds the pair before `-i` (AG1); the row itself is
     unchanged, since a row word cannot name the launch directory.
2. **Built as recommended, unless the owner says otherwise:** the shape check with the version
   recorded, not a refusal by version (AG4); and no row for `agy_metered` (AG1).
3. **If a later release stops reporting its status:** stop, or check the `Stop` hook, by the
   `--add-dir` variant first ("Not chosen"). Nothing is to decide now.

Ruled by the coordinator on 2026-12-02 and written into the text above: an `idle` after a done
leaves the turn over (AG3), and the client is ended by the hang-up alone (AG6).

### Spec passages T5 changes

Written with the code (plan tasks T5.2, T5.5 and T5.6) and completed with stage C's result (plan
task T5.7); this design changes none.

- [Providers](../../specs/providers.md#interactive-task-turns-run---chat): "Which calls" (the
  `agy` row; that the `agy` turn is Linux only, since it reads `/proc`; a two-turn `agy` call no
  longer always keeps its open-input task launch; the fork call's line and code); the reasons
  list (`interactive_store_unsupported`, `interactive_fork_session`, `interactive_no_timeout`,
  and the trust dialog under `interactive_task_not_taken`); "The task
  turn" (the `agy` command, the two status variables, no pinned id, the claim); "The end rule"
  (the terminal status matched on its `state` field, the transcript and the index row; the
  states and what each does; the lines a stalled rule writes; that a call waits for a timer and
  not for a daemon; the stated limit that the status can be written by any process of the
  account); "Ending the client" (the hang-up, as for Claude); "Failures"; "Usage"; "Verified".
- The same file's [open-input section](../../specs/providers.md#open-input-calls-run---chat)
  (the sentence on a two-turn `agy` call's task launch) and its
  [agy fork](../../specs/providers.md#agy-fork) paragraphs that quote the fork call's console
  line.
- [CLI](../../specs/cli.md): `--chat`'s reasons and failure codes.
- [State](../../specs/state.md#attempt-directories): `interactive-turn.json`'s `agy_version`,
  `interactive-status.jsonl`, `session.jsonl`'s source for `agy`, and the `agy` keys of
  `interactive-turn.json`.
- [Security](../../specs/security.md): the runtime types nothing into the client; it pipes the
  pane's output through a filter that keeps the status only; it looks at the pane for the trust
  dialog until a conversation is claimed; it reads the conversation index and the process table;
  the conversation stays in
  the owner's store; a background command the agent starts is outside the client's process group;
  and, if the owner chooses it, the session-only trust setting.
- The capability matrix row; the drafting guide (the trust remedy; that an `agy` call needs
  `:timeout-sec` to run interactive; that a timer the agent sets holds the call, a long one to its
  timeout; that a daemon is not waited for); and the monitoring guide (the notices of a stalled
  rule; that a key typed at the prompt after the end does not hold the call, and a submitted line
  does until its turn ends).

## Per CLI: What Is Built And What Is Missing

Each column says what is built; the `agy` column's design is [The `agy` Client](#the-agy-client)
(T5).

| Step | Claude Code | Codex | `agy` |
| --- | --- | --- | --- |
| Private tmux server, pane, process group record, cleanup | Built (adapter, CLI-agnostic) | Built | Built |
| A task over tmux's limit (about 16 KiB) | Runs headless (`interactive_task_too_long`); the three workflows are under it | Same | Same |
| Interactive command with model, effort, directory and permissions | Built (N3, `INTERACTIVE_LAUNCH`) | Built (N3, `INTERACTIVE_LAUNCH`: both unrestricted templates, with `--no-daemon`); run live (L1-Codex) | Built (AG1, `INTERACTIVE_LAUNCH`): `-i` with the headless flags; run live (L3) |
| Environment: `env_unset`, Claude Code session names | Built (N11) | Built: one function applies the rule to every interactive launch (`executor._interactive_env`) | Built: the same function, and the two status variables of AG3 for the TUI only |
| Submitting the task | Built: initial prompt `[prompt]` (*Help*, *Live*); a one-word task runs its task launch (N4) | Built: initial prompt `[PROMPT]` (*Help*, *Live*); a one-word task runs headless (N4) | Built: `-i` submits the task (*Live*); a one-word task runs its task launch (N4) |
| End of the task turn | Built: end marker plus registry `idle` (N5); verified live (L1) | Built: the claimed rollout's turn end, every thread held and at rest, the quiet window (N5); verified live for an unattended turn and a held one (L1-Codex), and for typing during and after a turn in a held call (its further call); a command left running in part, and sub-agents by stand-ins only | Built (AG3): the CLI's terminal status with two witnesses; verified live for an unattended turn and a held one (L3 stage C); the stalled-rule notices by stand-ins only |
| Hold while a read-write client is attached | Built (N5; tmux `list-clients`); verified live (L1) | Built: the hold asks tmux and reads no store (`_Watch._held`); held and released live, also with typed turns (L1-Codex) | Built: the hold reads no store; held and released live (L3 stage C) |
| Session id | Built: `--session-id` pin, which names the transcript live, and the registry check (N6) | Built: the claim of the root rollout the client's session holds open (N6), and the switch check; verified live (L1-Codex) | Built (AG2): the lock the CLI's own process holds, and the switch check; the claim verified live (L3), `/fork` through the built turn by stand-ins only |
| Contract turn and correction | Built: two-turn launches 2 and 3, probed; resuming a TUI-made session verified (L1) | Built, probed; resuming a TUI-made session verified (L1-Codex) | Built, probed; resuming a TUI-made conversation verified (L3) |
| Contract typed into the client instead | Missing: submit keys undeclared; the proxy's paste and one Enter worked | Declared `ENTER ENTER` on the built-in `codex` template, never run live; the proxy's single Enter worked | Missing |
| Reading the result | Built (`provider_result`) | Built | Built |
| Timeout | Built (N8) | Built (N8) | Built (N8); a call with no timeout runs its task launch (AG1) |
| Ending the client | Built: hang-up and a start without a turn queue (N7) | Built: hang-up, as for Claude (N7); verified live (L1-Codex); `/exit` unused | Built: the hang-up alone, as for Claude (AG6); verified live (L3); T5.8 not needed |
| Record of the task turn | Built: `session.jsonl`, `interactive-turn.json` (N9) | Built: `session.jsonl`, `interactive-turn.json` (N9); verified live (L1-Codex) | Built: `session.jsonl`, `interactive-turn.json`, `interactive-status.jsonl` (AG9); verified live (L3 stage C) |
| Usage of the task turn | Missing; possibly covered by the resumed launch's totals (L2) | Missing; live, the contract launch reported the thread's running total over both turns (N12) | Unpriced, and not metered (AG8) |

### The Codex Client: What It Shares With Claude's And What Is Its Own

Read from the code as built before T3 (`interactive_turns.py`, `interactive_terminal.py`,
`_interactive_terminal_lifecycle.py`, `providers.py`, `executor.py`, `dashboard/commands.py`).
T3.0 and T3.4 built the seam described below: what the middle column lists now goes through the
reader of the launch row's first word (`_READERS`: `_ClaudeReader`, `_CodexReader`). Three
states are told apart: code that reads nothing of a CLI today; code that is shared in
purpose but calls Claude's readers today; and what each CLI must supply.

| Part | Reads nothing of a CLI, as built | Calls Claude's readers today | Per CLI after T3 |
| --- | --- | --- | --- |
| Whether a call runs interactive, its console line | `console_line`, `providers._task_session` | `_refusal` is CLI-agnostic but changes: it gains the one-word rule | The row in `INTERACTIVE_LAUNCH` |
| The command and its environment | `_interactive_env` | `prepare_interactive_invocation` takes the row only when a session id is given; `task_turn` always pins one and writes it to `interactive.json` | The row's words; whether it pins an id |
| The private server, the pane, the reservation | The adapter, `_transport`, `attach_lines`, `recorded_terminal` | | Nothing |
| The start, when it fails or is cut short | | `_failed_start` and `_abandon_start` ask `claude_transcript` whether the task was taken | Whether the task was taken, asked once the client has ended |
| The wait loop | In `_Watch.poll`: the cancellation, the deadline, the client's exit, the start grace, the order of the checks | `_Watch` reads the transcript and the registry (`_read_transcript`, `_read_registry`), and decides from them the quiet window (`_quiet`), an exit after the end (`_exited`) and the switched session | Taken; the session's id; left the session; over and at rest |
| The hold | `_Watch._held` and `_tmux`: they ask tmux for the server's clients and read no store | | Nothing |
| Ending the client, the proof, the reservation's removal | `_hang_up`, `adapter.hang_up`, `_remove_reservation` | `_started_turn` rechecks `claude_transcript` after a turn that was not taken | The same question as at a failed start |
| The live-call registrations and the signals | `_Live`, `control.live_invocation` | | Nothing |
| The records | `attempt_files.create` and the record's shape | `_record` copies Claude's transcript and reads `claude_turn_facts` and the registry's last values | The file to copy; the counts and the models; Claude's `registry` |
| The contract and correction launches, the deadline they share, usage | `launch_two_turn`, `record_usage` | | The template's resume command, as for two-turn |
| The Chat tab's row, the browser link, `report`, `resume`'s refusal | They read the attempt's three files | | The continue command's row in `INTERACTIVE_CONTINUE`, which exists |

- **The hold has nothing of Claude's in it.** `_held` lists the clients of the private server
  and writes the notices. Where the hold meets the end rule, the loop restarts one clock
  (`idle_since`): for Claude it counts how long the registry has read `idle`, for Codex how long
  the session has been at rest.
- **The seam is a reader for each CLI, and it comes first** (plan T3.0). The middle column is
  moved behind one small object, made for the call from its launch row's first word, with no
  change in what the Claude client does. The object answers what the loop, the start and the
  record ask of a store, and nothing else:
  - read what is new;
  - whether the task was taken, while the client lives and once it has ended;
  - the session's id;
  - whether the client has left the session;
  - whether the turn is over and the session has been at rest for the quiet window, with the
    clock that a hold restarts;
  - whether a client that has exited had ended its turn;
  - the file to copy and the record's facts.

  These are the questions Claude's code asks today and Codex's rule needs. There is no class
  above the readers, no registration and no hook that neither client uses. T3.0 builds Claude's
  reader only; T3.4 adds Codex's beside it.
- **A third CLI touches three places in the product:** its row in `INTERACTIVE_LAUNCH`, its
  store reads in `native_store.py`, and its reader in `interactive_turns.py`. Its tests need a
  stand-in TUI. The adapter, the hold, the hang-up, the records' writer, the dashboard, `report`
  and `resume` stay as they are, and so does the loop for a CLI whose reader answers the seven
  questions; `agy` adds the further things that plan task T5.5 names
  ([AG11](#ag11-what-is-shared-and-what-is-per-cli)).

## What Interactive Mode Costs

Compared with headless two-turn, the owner should weigh, per workflow:

- **Determinism.**
  - A TUI session is not the print-mode session. Its system prompt, its handling of hooks and
    background tasks, and a person's typing all change what the model does, and a typed message
    changes the result by design.
  - The task turn waits for background work it started, as the recorded headless call did (N5).
    Work that never ends holds the call until its timeout, and the call fails.
  - Any Claude session of the owner can message the call's agent, which runs with permission
    checks bypassed (N10).
  - Results of interactive runs are not comparable with headless ones, so experiments never use
    interactive mode.
- **Speed.** A TUI takes longer to start than `-p`. The end of the turn is seen up to half a second
  late, plus the 3-second window, and the contract launch then starts a new process and re-reads
  the session, mostly from cache, as in two-turn. Each call costs a few seconds more. A dialog
  costs up to 60 seconds before the headless run. A person attached read-write holds the call
  until they detach. A turn that leaves background work running waits for it.
- **Metering.** `complete: false` until L2. A run with an interactive attempt cannot be resumed
  under a cap, and under a cap interactive mode is off (N12). If L2 fails, usage rests on the
  store's figures, which miss requests the transcript does not record. That undercounts, the
  unsafe direction under a cap.
- **New failure modes.**
  - It depends on undocumented session files and Claude's undocumented process registry, which
    the CLIs change without notice. A change fails closed (`interactive_store_unreadable`) or
    keeps the turn open until the timeout or a person (N5).
  - Startup dialogs and login or update screens wait for a person instead of failing at once; the
    start grace bounds this.
  - An operator can end the client by mistake, or switch its session.
  - A run killed by SIGKILL leaves live clients behind, and `resume` refuses until they are
    stopped.
  - Each call holds a tmux server and a TUI, so a wide map holds many.
- **Exposure.** The task text is in the process list (N4), and a typed message can carry anything.
  `session.jsonl` and the readable stream are labelled as unmasked provider output.
- **For a Codex call, where it differs from the above.**
  - The call does not wait for a command the agent left running in the background, and does
    not end it: Codex runs the agent's commands outside the client's session, so one may go on
    after the call (N5, N7). It waits for sub-agents and for a goal's turns.
  - It depends on the rollout's undocumented lines and on the client's process keeping its
    rollout open, read from `/proc`. A change of either holds the call or fails it at start; it
    does not end a turn early (N5, N6).
  - A session the runtime cannot tie to its client fails the attempt; it does not fall back to
    a headless run of a task that may already have been taken (N5).
  - No other session can message the agent through a registry; a process that knows the
    session's id can queue a message for it (N10).
- **What it does not cost.** No language change, no change of identity, no new effect class, and no
  change to a run launched without `--chat`.

## Rejected Alternatives

- **Phased delivery for these calls.** It queues the contract at start, into a running Claude
  turn. It needs a declared key grammar per CLI and the in-session submit door, and it writes no
  usage or readable stream. Only `codex` declares its client, and parallel workers are refused.
  Declaring its capability on the three templates would route them into that path.
- **Typing the contract and the correction into the same client.** It would need submit keys and a
  paste rule per CLI; the proxy's paste, a delay and one Enter is the only live evidence. It would
  also need an end-of-turn signal for the contract turn, store-based metering for every turn, and
  a rule for an operator typing at the same moment. It gains the operator a view of the contract
  turn, which is short and "just for output". Kept as owner decision 1.
- **Passing a long task through a file to the pane helper.** It would lift tmux's limit for phased
  delivery as well. It is removed by ruling: a task over the limit runs headless, and the three
  workflows are under it (N4).
- **Reading the screen** (pane quiescence, or matching dialog text, as the proxy's fallback did).
  It is guesswork, breaks with a theme or a window size, and contradicts the adapter's rule that
  pane bytes are never authority. The hold asks tmux whether a client is attached, which is tmux
  state, not pane text.
- **Vendor hooks as the end-of-turn signal** (a Claude `Stop` hook passed through `--settings`, or
  Codex's `notify` program). That would be a second mechanism beside the store, which is still
  needed for the session id (Codex), the record and usage. How `--settings` merges with the
  owner's own hooks is not established, and the agent can forge a hook as it can forge the store.
- **`claude --bg` and `claude attach`** (*Help*). The process belongs to Claude Code's own
  background supervisor, not to the run (P1, P2). The help does not say how a background session
  reports completion or usage, and it covers Claude only.
- **`codex app-server` or `--remote`, and `agy acp`.** They are structured protocols with explicit
  turn ends, but they give a person no TUI to attach to.
- **One long-lived tmux server for all calls.** It fixes its environment at its first start (the
  browser-terminal review, X9), puts every attempt behind one socket, and outlives runs.
- **Pasting the task after start instead of passing it as an argument.** That needs a readiness
  signal before the store exists, which means reading the screen.
- **For Codex, claiming the rollout by its directory and the task's text, under a run-wide
  lock.** Both are things a session writes, the text needs a rule for whitespace, two items with
  one prompt in one directory are ambiguous, the lock makes the items of a map start one after
  another, and it does not reach the owner's own sessions or a second run. The client's own
  process names the file without any of that (N6).
- **For Codex, a `CODEX_HOME` of its own for each attempt,** so that the only rollout there is
  the attempt's. The home also holds the login, which would have to be copied or linked into
  every attempt's directory, and the contract launch and the owner's `codex fork` would need the
  same home to find the session.
- **For Codex, reading a named sub-agent's rollout by its file name when no process holds it.**
  It would keep a call going if a CLI version closed a finished sub-agent's file. None does
  today (*Measured*), so it is left out until one does; the call then waits and times out (N5).
- **For Codex, leaving out of the check before a headless run every rollout a live process
  holds.** It is simpler than asking for a terminal, but a rollout held by a server is what a
  client that handed its session away leaves behind, and the check exists for that case (N5).
- **For Codex, waiting until no child of the client is left** as the sign that background work
  is done. A helper process is always there (*Measured*), and which of the others is the agent's
  work is a guess. Stage 1 points to a narrower sign, a child of `codex` that leads a session of
  its own, but from one command of one turn (*Live*); it is not made a rule on that.
- **For Codex, naming each subcommand** in a refusal list instead of refusing a one-word task.
  The list would follow each release of each CLI (N4).

## What This Makes Harder Later

- A provider attempt can hold a tmux server, a TUI and later processes. A stall signal (run
  visibility's L1 and L2) would have to read the store's mtime during the task turn, which has no
  `stdout.txt`.
- The end rules and the claim depend on each CLI's files and on Claude's process registry, and
  Claude Code updates itself (2.1.332 to 2.1.333 during this design). Stand-in fixtures pin
  today's shapes and do not catch a vendor change; a change shows as a call held to its timeout.
- The rollouts this Codex version writes are its current format (*Store*), but a
  `thread_history_1.sqlite` exists beside them. If a later version keeps its sessions only
  there, the Codex rule, the claim and the copy of N9 must move too.
- `--chat` now means two things. A later per-call selection must say how it combines with the flag.
- Interactive and headless runs of one workflow commit results under the same identity. A later
  comparison must not pool them without reading `interactive.json`.
- What each choice for the Codex client makes harder:
  - *The claim by the client's open file* ties the Codex client to Linux `/proc` and to a CLI
    that keeps its rollout open. A version that opens the file for each write, or hands it to
    another process, leaves every interactive Codex call failing at its start grace until the
    claim is redesigned. A version that pins ids would replace it.
  - *The turn events and a two-kind allowlist* mean that a new kind of line after an end holds
    every Codex call to its timeout until the allowlist learns it, so the list has to be read
    again with each CLI version that matters.
  - *Waiting for sub-agent threads* makes the runtime read several rollouts in each poll, and a
    sub-agent that never ends holds the call. A thread that is named and never held does the
    same, so a CLI version that closes a finished sub-agent's rollout stops every call that
    used one. A later usage figure taken from `session.jsonl` (T4) would miss the sub-agents'
    tokens, since only the root rollout is copied.
  - *Not waiting for a background command, and not ending it,* makes a Codex call end where the
    same task in Claude would wait, and can leave the command running where Claude's would have
    ended with its client. A workflow that needs the command's result, or nothing left running,
    must tell the agent so. Ending such commands later means tracking the sessions `codex`
    starts, which no part of the runtime does today.
  - *The check before a headless run* reads a directory, a time and who holds a file. A
    person's session, or another run's, that starts in the same directory in the same seconds
    and has ended cannot be told from the attempt's own, and the call fails where it could
    have fallen back. It also keeps a set of the ids this run has claimed, which lives in the
    run's process and is lost with it.
  - *One reader for each CLI* fixes what the loop asks of a store: taken, which session, left
    it, over and at rest. A CLI whose store answers something else, such as `agy`'s status
    codes, has to be bent to those questions or the loop changed. Moving Claude's reads behind
    its reader (T3.0) changes code that was verified live in its old form, so that task ends
    with a live re-check.
  - *The one-word refusal* changes a Claude call with a one-word task from interactive to
    headless.
- Typing the contract into the client later would reuse the adapter's `offer`, but it needs the
  submit grammar and its own live check.
- The attach lines are also what the browser terminal runs (N10). A change to them is a change to
  an executed command, and a new CLI's interactive rows get the browser link as soon as they
  show the lines, so each must have the hold first.

## Not Established

Each item names the live check of the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks)
that settles it. L0, the registry probe and L1-Claude have run (*Live*); L1 settled the background
agent, the queued mid-turn line, the quiet window, the hold, the headless resume of a TUI-made
Claude session, and that a headless `claude -p` registers in the registry too. L1-Codex ran on
2026-12-02, stage 1 by hand and stage 2 in five calls through the product (*Live*), with no
terminal answer.

- **Claude, not shown in L1:**
  - an Esc interrupt of a running turn followed by typing (the key came after the turn's end, and
    the owner's vi-mode keys took the typed line as commands);
  - a compaction;
  - a message from another Claude session, to the TUI or to a headless call that registered;
  - an exact reconciliation of the contract launch's reported usage with the task turn's
    (`usage.json` stays `complete: false`).
- **Codex, answered by L1-Codex** (*Live*, 2026-12-02, `codex-cli` 0.172.0, `gpt-6-luna` at
  `low`; the plan's ledger holds the figures). The numbers are those the plan's check uses.
  - Item 1, *the claim:* in every call the pane's `codex` process, in the client's session and
    process group, held the root rollout and its writer lock until the client ended, and no
    process outside the session held either. The claim stands as designed.
  - Item 2, *the launch:* the prompt given as the argument is submitted with no key, no screen
    stands before it in a new directory outside git, and the rollout's first line comes 1.3 to 4.1
    seconds after the start, well inside the grace.
  - Item 3, *the rollout:* the lines, their envelopes, their order and the requested model and
    effort are as the rule reads them; the task's turns have `turn_trigger` `user` and the
    contract's `exec`.
  - Item 6, *the hang-up:* the client exits within 0.2 second and writes nothing as it exits; no
    process of its session, no server and no reservation is left. T3.6 is not built.
  - Item 7, *the resume:* the contract launch names the claimed id, appends to the same rollout
    and commits a word given only in the task turn, from a store the hang-up left.
  - Item 8, *usage:* the contract launch reports the thread's running total over both turns
    (N12). The answer goes to T4; T3 keeps `complete: false`.
  - Item 9, *a switched session:* after `/new` and a prompt the pinned process holds both roots,
    and the attempt fails `interactive_session_switched`.
  - Item 11, *other threads:* the pinned processes held no rollout that was neither of the
    claimed session nor a root.
  - Item 12, *when a line reaches the file:* at most 0.18 second, so the window stands at 3
    seconds.
- **Codex, answered by the further call** (*Live*, 2026-12-03, on `main` at `d8f19097f`, the
  same CLI and model; the plan's ledger holds the figures).
  - Item 5, *typing:* in a held call, a line submitted during a turn became a further
    `UserMessage` item of that turn; a line submitted after an end wrote
    `thread_settings_applied` and `task_started` and then its `UserMessage`; Esc gave
    `turn_aborted`, which counts as an end; the record's `typed` read 3 for three lines
    submitted. The hold and its release behaved as for Claude, here with typed turns.
  - Item 10, *the locator in the agent's commands:* the agent's commands carry the attempt's
    result locator (N11 P2). Each ran as a child of the pane's `codex`, in a session and process
    group of its own, with no terminal. So a command that outlives a killed run is one that
    `resume` sees and refuses beside until it has ended (P2).
- **Codex, answered in part.**
  - Item 4, *a command left running:* a command still running after an interrupted turn wrote no
    line and started no turn for the 11 seconds it was watched, and was gone with the client at
    the hang-up. Whether a turn starts when such a command finishes was not seen. If a turn
    starts by itself more than the window after an end, N5 returns to design.
  - *What a background command does:* in call 1 of stage 2 and again in the further call, a
    command started with `&` was never seen running after its tool call and its file never
    appeared, so it appears to end with its tool call; that is inferred.
- **Codex, covered by stand-in tests only.**
  - *Sub-agents:* the call that asked for one got none from the model. A sub-agent that outlives
    its parent's turn, the named-thread rule and a goal's turns rest on the *Store* and
    *Measured* reads and on stand-ins.
- **Codex, with no check planned.** These rest on the *Store* and *Measured* reads and on
  stand-ins:
  - a message queued by another process (`codex queue`);
  - the fallback after a trust or update screen against the real CLI (L0 saw the trust screen;
    stage 2 saw the fallback after a sign-in screen);
  - a store home taken from `CODEX_HOME` (L1-Codex used `HOME`'s `.codex`);
  - a usage limit reached inside a TUI turn: no local rollout records one (*Store*);
  - a task of one word reaching a command, which is read from the help and must not be tried
    with `logout`.
- **Decided: the start grace and an attached person.** The grace ended a client that had not
  taken the task even while a read-write client was attached (seen live in stage 2 on a sign-in
  screen). The coordinator decided on 2026-12-03 that a read-write client holds the start grace as
  it holds the end of a turn, for all three CLIs (N5, *Start grace*, with what it makes harder);
  built, and covered by stand-ins only (stage D did not run it).
- **Background work that never ends in a headless call.** The recorded headless run shows only
  work that ended. The interactive call holds such a turn until its timeout. No check is planned.
- **`agy`,** after L3's hand stages and stage C. Their answers are in
  [The `agy` Client](#the-agy-client), marked *Live*. Not shown by them, and stated there as
  limits:
  - a failed turn, and the gap before a queued message's turn with a done between the turns
    (E7);
  - done followed by a turn the session starts itself: in every step the status stayed on
    working until the last turn had ended;
  - a headless launch on a conversation with a timer pending: the rule waits for a timer, so the
    case does not arise on the path where the rule fired;
  - what trust gives the CLI in a headless launch, and whether a `Stop` hook can be given for
    one session.

## Owner Decisions

The review agreed with recommendations 1 to 7.

1. **Where the contract turn runs:** (a) headless, resuming the same session after the client has
   ended; (b) typed into the same client. *Recommended: (a).* It reuses probed launches, needs no
   key grammar or per-turn metering, and nobody can type into it. (b) can follow if watching the
   contract turn matters.
2. **How interactive mode is asked for:** `--chat` (N1), a separate `--interactive` flag, a call
   keyword or a template binding. *Recommended: `--chat`*, the smallest surface: no identity
   change, and one meaning, "a person may reach the live calls".
3. **`agy`:** stay headless under `--chat`, or build the client designed in
   [The `agy` Client](#the-agy-client) (plan tranche T5). *Recommended: run the hand stages of L3
   first, and build T5 only if they give no terminal answer.*
   **Decided 2026-12-02: build it.** Shown that the draft was under way, the owner said "once the
   designs are complete kick off planning and execution". The coordinator reads that as the
   recommendation taken. The hand stages ran that day. One answer was terminal for the first
   draft's end rule, which read the conversation index; the rule was revised to the CLI's own
   terminal status, and the steps that followed gave no terminal answer
   (plan [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger)). So T5 is
   built. The client reads no protobuf; the status's form, the index's columns and the lock files
   it relies on are undocumented. Stage C then ran the built turn with no terminal answer.
4. **The attach line for typing:** show the read-write line beside the read-only one, or only the
   read-only one. *Recommended: both, read-only first.* Typing is the point of the request, the
   record counts it, and a read-write client holds the turn.
5. **`orchestrator message` and the Chat tab's message box for interactive calls** (pasting a
   message file into the client). *Recommended: not now.* The terminal is the way to message such a
   call.
6. **A browser link from the Chat tab to a live interactive pane** (tranche T2, through the existing
   `dashboard --terminal`). **Decided on 2026-12-02: yes.** Offered the start of T2 after T1 and
   L1-Claude, the owner answered "draft a design / plan, then esxecute". One read-write link,
   under the Chat design's X4 to X10, with the coordinator's rulings recorded there (Owner
   Decisions).
7. **Interactive mode under a spend cap.** *Recommended: off until L2 (N12).*
8. **The live checks.** L0, the registry probe, L1-Claude and L1-Codex (stage 1 by hand, stage
   2 on T3's code) have run.

## Spec Impact

In the change that lands each tranche:

- [Providers](../../specs/providers.md): a subsection of two-turn contract delivery, "interactive
  task turn", covering:
  - when it applies, the console line and the command table;
  - the end rules, the registry, the hold, the start grace, and the reasons a call runs headless;
  - hang-up, deadline, records and usage.

  The open-input section's sentence that two-turn calls ignore `--chat` changes.
- [CLI](../../specs/cli.md):
  - `--chat`'s second effect, its console line, and the reasons and failure codes;
  - the P2 message's attach and `kill-server` lines;
  - the Chat tab's `interactive` reason and attach lines, and, with tranche T2, the browser link
    (the [Chat design's Spec Impact](dashboard_chat.md#spec-impact));
  - `report`'s "In Flight" line and its typed count;
  - the cap's refusal after an interactive attempt.
- [State](../../specs/state.md#attempt-directories): `interactive.json`, `session.jsonl` and
  `interactive-turn.json`.
- [Security](../../specs/security.md): the private server, the environment rule, the task text in
  the process list, `session.jsonl`, and that any Claude session of the owner on the machine can
  message the call's agent, which runs with permission checks bypassed.
- Elsewhere: the capability matrix row, the drafting guide's two-turn recipe (a pointer and the
  advice to set `:timeout-sec`), and the monitoring guide's attach lines.
- With the Codex client (T3), in the passages the Claude client wrote:
  - [Providers](../../specs/providers.md#interactive-task-turns-run---chat): which calls (the
    two Codex names); the reason `interactive_task_one_word`, and that a Codex call's fallback
    is headless with its input closed; the task turn's command and that it pins no id; the
    Codex end rule beside Claude's; the failures as they arise for Codex; typing; usage; what
    L1-Codex verified. The command table gains the Codex row.
  - [CLI](../../specs/cli.md): the calls `--chat` makes interactive, the new reason code, and
    the Chat tab's row for a Codex call (its continue command; a call whose client did not take
    the task shows its template's reason, not `interactive`).
  - [State](../../specs/state.md#attempt-directories): `session_id` in `interactive.json` is
    Claude's; `session.jsonl` copies a Codex rollout; a Codex `interactive-turn.json` has no
    `registry`, and its `session_id` is null when no session was claimed.
  - [Security](../../specs/security.md): the Codex task text in the process list, the copied
    rollout, that the runtime reads `/proc/<pid>/fd` of the processes of the client's session
    and, before a headless run, of the user's other processes, and that another process of
    the owner can queue a message for a Codex session.
- With the `agy` client (T5): the passages under
  [Spec passages T5 changes](#spec-passages-t5-changes).

## Evidence Required Before Promotion

- **Stand-in TUIs in real tmux**, through `python -m orchestrator run --chat` on a closed `PATH`,
  covering:
  - each end rule and its negative: the registry's `idle`, `busy`, `shell`, `busy`, `idle` as the
    real client moved through them, an unknown status, and a missing registry file;
  - background work that reports after the end marker, during the turn, and never;
  - the hold and its release;
  - the start grace and its headless run, and a client that exits with or without a store file;
  - a torn store line, typing through `tmux send-keys`, and a session switch;
  - timeout, Ctrl-C, a triple signal, and SIGKILL followed by `resume` refusing and then rerunning;
  - a parallel map with and without `:workspace`, and two Codex items with one prompt in one
    directory;
  - the committed value, the program digest and `prompt.txt` equal to the headless run's;
  - `complete: false` and the cap's refusal on resume.
- **L1 per CLI**, before the capability matrix calls a CLI's row run against the real CLI. L0 and
  the registry probe have run; so have L1-Claude, L1-Codex and, for `agy`, L3.
