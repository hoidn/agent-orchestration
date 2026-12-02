# Interactive Provider Calls

**What this page is.** The design for running a provider call's task turn in the provider's own
interactive client, in a terminal that a person can attach to and type into while the agent
works. The workflow still receives its typed result: the output contract is a second turn of the
same session, which the runtime sends after the client has finished the task turn. It applies to
`:delivery :two-turn` calls of a run started with `--chat`. It is the "terminal-backed launch
mode" that the [Chat tab design](dashboard_chat.md#not-chosen) left as option (c), for a separate
design.

**Status.** `Designed` on 2026-11-30 from the owner's requests of that day. Two independent
reviews returned "ready after changes". The coordinator's rulings on them are applied here, the
last one replacing Claude's end rule with the process registry after a live probe. They are
recorded in the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger). **Built
for Claude** (plan tranche T1). The browser link (T2, owner decision 6, decided 2026-12-02) is
built as the [Chat design](dashboard_chat.md#level-3-a-terminal-in-the-browser) states it (X5 to
X10), tested with the TUI stand-in and the real tmux and `ttyd`; the owner's check in a browser
(plan T2.3) is not recorded. Codex (T3) and `agy` (T5) are not built. Codex's client is designed
here (the Codex statements of N3 to N12) and selected for building on 2026-12-02 as plan
tranche T3, whose T3.0 lands first; its live check L1-Codex ran stage 1 on 2026-12-02 and its
stage 2 is not approved.
The plan orders the work and holds the ledger, the live checks and the owner's decisions. This
page is not copy-safe guidance; the [providers spec](../../specs/providers.md#interactive-task-turns-run---chat)
owns the built behavior.

**What is true today.**

- Under `run --chat`, a `:delivery :two-turn` call bound to `claude_unrestricted_workspace` runs its
  task turn in Claude Code's TUI in a private tmux server, as N1 to N12 state for Claude. Every
  other call runs as before: a two-turn `agy` call opens its task launch's input, other two-turn
  calls run headless, each with its console line and reason.
- Verified against the real `claude` 2.1.333 (*Live*: L0, the registry probe, and L1's two runs
  on 2026-11-30, on commit `ea8b87226`): the end rule with a background agent and a background
  shell command, the read-write hold, typing during and after a turn, the hang-up and its cleanup,
  and the headless resume of the TUI-made session keeping its context. The end path's later changes (the live-call registration, the turn's records, where the hang-up and the console line sit, the reservation's removal) have run against stand-ins only. A config home
  taken from `CLAUDE_CONFIG_DIR` is covered by stand-ins only (L1 used `HOME`'s `.claude`). The rest
  is covered by the stand-in TUI in real tmux ([Not Established](#not-established)).
- The installed Claude Code has since updated itself to 2.1.334, on which no live check has run.
  The re-check of plan T3.0 is the first.
- For Codex nothing is built. One live TUI turn (L1-Codex stage 1, 2026-12-02, `codex-cli`
  0.172.0) showed the claim, the launch and the rollout's lines that the Codex design rests on,
  and showed that the agent's shell commands run outside the client's session, so a hang-up
  does not end them (N7).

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
  turn end). While a person is attached with a read-write client, the turn is held open.
- It then sends the contract, and one correction if the result does not validate. Both are two-turn's
  existing headless launches that resume the same session.
- The program, its digests, the effect, the memo and the typed result are those of the same call
  run headless.
- Claude Code first, then Codex. `agy` stays headless: its only known end-of-turn signal is an
  undocumented protobuf in a SQLite file.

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
| `item_completed` | `payload.type` | yes | `thread_id`, `item` (with `id` and `type`) |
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
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}` | `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort} --config check_for_update_on_startup=false ${PROMPT}` | Not built (T3). Each flag is an option of `codex [OPTIONS] [PROMPT]` (*Help*), and L0 started the TUI with this command without its prompt (*Live*). The row has no `${SESSION_ID}`: Codex pins no id (N6). The built-in `codex` template's phased command is close, but it lacks `--no-daemon` and it is not this template |
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions --settings {"trustedWorkspaces":["<launch directory>"]} -i ${PROMPT}` | Not in the first tranches (N5) |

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
  after its `timestamp`, a quarter of a second at most (*Live*). Stage 2 measures it again
  ([Not Established](#not-established)).
- *Background commands are not waited for.* The rollout's only item events are
  `item_completed`; for 6 commands that line came after their turn's end. A command's finishing
  starts no turn: no turn has such a trigger (*Store*). So the rollout does not show that a
  command is outstanding, and the call goes on to the contract turn once the turn has ended.
  Whether a real turn that leaves a command running writes anything more is L1-Codex's fourth
  item. This differs from Claude, whose registry holds the call while a background command
  runs.
  - *The hang-up does not end such a command either.* Codex 0.172.0 runs the agent's shell
    command as a child of `codex` in a session and a process group of its own (*Live*, stage
    1), outside everything the hang-up and its cleanup signal (N7). So a command the agent left
    running is neither waited for nor ended: it may go on after the call, and after the run.
    Whether it does, or ends with its parent, is stage 2's sixth item.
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
- *Shown live* (stage 1): a `--no-daemon` TUI of the installed version writes these lines in
  this order. *For stage 2* ([Not Established](#not-established)): what follows the end of a
  turn that left a command running, and how long the window had to wait.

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
  - its `session_meta.timestamp` is at or after the client's start. That field is UTC wall
    time, and the runtime takes the client's start from the same clock (`time.time()`) just
    before `adapter.start`;
  - it is not a session of another client: no live process with a controlling terminal holds
    it open, and this run has not claimed it for another attempt.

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

**`agy` has no end-of-turn signal this design trusts.** The only one known reads protobuf field
numbers that the proxy inferred from bytes, and status codes whose meaning one fix had to correct;
a version change could break it without notice. `agy` calls run headless under `--chat`
(`interactive_unsupported_template`). The ways forward are a vendor hook, `agy acp` (not a TUI),
or that reader pinned to one version, each after a live check
([Owner Decisions](#owner-decisions), 3).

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
  - *For stage 2 of L1-Codex:* what the pinned processes hold after `/new` and a prompt.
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
turn was gone, with every process of its session, at the first sample 0.2 second after it
(*Live*).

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
  by the runtime. If it does not end with its parent, it runs on after the call and after the
  run, and goes on changing whatever it was changing. Stage 1 did not show which: its command
  had finished before the hang-up. Stage 2's sixth item shows it with a command still running.
  Until then the guide says that a Codex call may leave a background command behind (N10), and
  P1 is not claimed for the agent's commands (N11).
- *Ending the client's session stays a conditional step, with less to do* (plan T3.6). It was
  meant for a process that stays in the client's session outside its process group. The one
  such process seen, `codex-code-mode`, ended with the client, and the agent's commands are not
  in the session, so the step would have ended nothing in stage 1 and is no answer to a
  surviving command. It is built only if stage 2 finds a process alive in the client's session
  after the cleanup. The pane's leader leads its session (`lifecycle._pane`), so that session's
  id is the process group id in `client.json`.
- *Ending a surviving command would be a different step,* and it is not designed here: the
  runtime would have to note the sessions that the client's `codex` started, from its children
  just before the hang-up, and end those. That also cuts short work the agent meant to finish,
  which the runtime cannot wait for (N5). If stage 2 finds that such a command survives, the
  choice goes to the coordinator: leave it, as a headless call does, or end it.
- *What a hang-up leaves in the store.* The rollout, complete to its last line; the thread's
  lock file, with no holder; and `-shm` and `-wal` files beside the CLI's databases (*Live*,
  stage 1). That the contract launch resumes the session from a store left this way is stage
  2's seventh item.
- *The copy.* `session.jsonl` is taken after the client has ended. In stage 1 the TUI wrote
  nothing to the rollout as it exited (*Live*).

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
| `activity.txt` | Appended | At start, one line with the attach commands. Then one line when the turn ends, one when a hold starts and one when it ends, and, with tranche T4, one `Operator (terminal): <text>` line per typed line, written by the end rule's poller. The contract launches then append their readable streams, as for two-turn |
| `stdout.txt`, `stderr.txt` | Appended by the contract launches | The client has no pipe |
| `usage.json` | As two-turn D6 | N12 |
| `prompt.txt`, `result.json` | Unchanged | |

- No existing file is rewritten, and the memo gains no field. The files are evidence beside the
  attempt, not authority: the agent can write them, as it can write `phased-attempt.json`.
- *Lines a person submitted* (`typed`) count only rows after `T1`, and exclude:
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
    after the agent stops.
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
    it, so such a command may go on after the call (N5, N7). A task that needs the command's
    result, or that must leave nothing running, has to tell the agent to wait for it or to stop
    it.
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
  - *P2.* The client and its tmux server carry the attempt's result locator. Whether the
    agent's commands carry it is decided by Codex's `shell_environment_policy` (*Help* names
    the key) and is stage 2's tenth item.
    - If they do, a command that survives a killed run is found: `resume` and `invalidate`
      refuse `resume_attempt_process_alive` and list its pid, though the message's
      `kill-server` line ends only the client. While such a command lives, a failed command
      step of the run also counts as changed (`attempts.closure_after_failure`).
    - If they do not, P2 does not see such a command at all, and N11, the security spec and
      the guide say so.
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
  (N5). A new directory outside git, or a new subdirectory of a trusted repository, shows none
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
    (two-turn probe). L1-Codex compares that figure with the rollout's last
    `thread_token_usage` before the contract launch, which is L2's question for Codex. Whatever
    it finds, T3 keeps `complete: false`; T4 decides on the answer.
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
- **`agy`** has no interactive turn here, and its Gemini models are unpriced, so a capped run
  refuses them already.

## Per CLI: What Is Built And What Is Missing

| Step | Claude Code | Codex | `agy` |
| --- | --- | --- | --- |
| Private tmux server, pane, process group record, cleanup | Built (adapter, CLI-agnostic) | Built | Built |
| A task over tmux's limit (about 16 KiB) | Runs headless (`interactive_task_too_long`); the three workflows are under it | Same | Same |
| Interactive command with model, effort, directory and permissions | Built (N3, `INTERACTIVE_LAUNCH`) | Partly: the `codex` built-in declares one without `--no-daemon`; missing for the unrestricted templates | Missing (help gives `-i` and `--settings`) |
| Environment: `env_unset`, Claude Code session names | Built (N11) | Built: one function applies the rule to every interactive launch (`executor._interactive_env`); reached once Codex has a row | Missing; matters most here |
| Submitting the task | Built: initial prompt `[prompt]` (*Help*, *Live*) | Declared as `${PROMPT}` (`codex` built-in) | Missing: `-i` (*Help*) |
| End of the task turn | Built: end marker plus registry `idle` (N5); verified live (L1) | Missing: rollout rule (N5) | Missing; no trusted signal (N5) |
| Hold while a read-write client is attached | Built (N5; tmux `list-clients`); verified live (L1) | Built: the hold asks tmux and reads no store (`_Watch._held`); reached once Codex has a row | n/a |
| Session id | Built: `--session-id` pin, which names the transcript live, and the registry check (N6) | Missing: claim from the rollout (N6) | Missing; undocumented |
| Contract turn and correction | Built: two-turn launches 2 and 3, probed; resuming a TUI-made session verified (L1) | Built, probed; resuming a TUI-made session not established (L1-Codex) | Built, probed |
| Contract typed into the client instead | Missing: submit keys undeclared; the proxy's paste and one Enter worked | Declared `ENTER ENTER`, never run live; the proxy's single Enter worked | Missing |
| Reading the result | Built (`provider_result`) | Built | Built |
| Timeout | Built (N8) | Pieces built (two-turn deadline, adapter cleanup); wiring missing | Same as Codex |
| Ending the client | Built: hang-up and a start without a turn queue (N7) | Built in the adapter, unwired; `/exit` declared, unused | Same as Codex |
| Record of the task turn | Built: `session.jsonl`, `interactive-turn.json` (N9) | Missing | n/a |
| Usage of the task turn | Missing; possibly covered by the resumed launch's totals (L2) | Same | Unpriced |

### The Codex Client: What It Shares With Claude's And What Is Its Own

Read from the code as built (`interactive_turns.py`, `interactive_terminal.py`,
`_interactive_terminal_lifecycle.py`, `providers.py`, `executor.py`, `dashboard/commands.py`).
Three states are told apart: code that reads nothing of a CLI today; code that is shared in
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
  stand-in TUI. The adapter, the loop, the hold, the hang-up, the records' writer, the
  dashboard, `report` and `resume` stay as they are.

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
Claude session, and that a headless `claude -p` registers in the registry too. L1-Codex stage 1
ran on 2026-12-02 (*Live*). Stage 2 has not run and is not approved; the coordinator approves it
in the ledger before its first call.

- **Claude, not shown in L1:**
  - an Esc interrupt of a running turn followed by typing (the key came after the turn's end, and
    the owner's vi-mode keys took the typed line as commands);
  - a compaction;
  - a message from another Claude session, to the TUI or to a headless call that registered;
  - an exact reconciliation of the contract launch's reported usage with the task turn's
    (`usage.json` stays `complete: false`).
- **Headless resume of a TUI-made Codex session** (L1-Codex): that `codex exec resume` continues
  a session made in a TUI and keeps its context.
- **Codex, answered by stage 1 of L1-Codex** (*Live*, 2026-12-02, `codex-cli` 0.172.0; the
  facts are in the evidence list above). The numbers are those the plan's check uses.
  - Item 1, *the claim:* the pane's `codex` process, in the client's session and process group,
    holds the root rollout and its writer lock until the client ends, and no process outside
    the session holds either. The claim stands as designed.
  - Item 2, *the launch:* the prompt given as the argument is submitted with no key, no screen
    stands before it in a new directory outside git, and the rollout's first line comes about 4
    seconds after the start, well inside the grace.
  - Item 3, *the rollout:* the lines, their envelopes, their order and the requested model and
    effort are as the rule reads them.
  - Item 12, *when a line reaches the file:* within about a quarter of a second, so the window
    stands at 3 seconds. Stage 2 measures it again over longer turns; if any line is more than
    1 second late, the Codex reader's quiet window becomes 3 seconds plus the largest delay
    seen, and beyond 10 seconds N5 returns to design.
- **Codex, for stage 2 of L1-Codex to establish.** Each item says what is done if it comes out
  the other way; the plan's
  [check](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks) has the
  steps. Stage 2 runs through the orchestrator on the commit that completes T3.5, and sees
  items 1 to 3 again through the product.
  - Item 4, *a command left running:* which lines follow the end of a turn that left a shell
    command in the background, and whether any turn starts when the command finishes. This is
    watched in a call that a read-write client holds until 10 seconds after the command has
    finished, because an unattended call is hung up about 3.5 seconds after its end. If a turn
    starts by itself more than the window after an end, N5 returns to design, because the rule
    would cut that work short.
  - Item 5, *typing:* that a line submitted during a turn, a line submitted after an end and an
    Esc write what the *Store* reads show, and that the hold and its release behave as for
    Claude. A difference returns N5 to design.
  - Item 6, *what is left after the hang-up,* with a command of the agent's still running at
    that moment. Three things are recorded.
    - How long the client takes to exit, and that it writes nothing to the rollout as it
      exits, as in stage 1.
    - Which processes of the client's session are alive after the cleanup. Stage 1 saw none.
      One found there adds the step of N7 (plan T3.6).
    - Whether the command, which runs in a session of its own, is alive after the cleanup and
      whether it then finishes its work. If it ends with its parent, N7's limit is struck and
      the guide's warning with it. If it goes on, the limit stands as written, and the
      coordinator decides whether the runtime should end such commands (N7).

    A process of the CLI itself alive outside the client's session is the plan's terminal
    blocker.
  - Item 7, *the resume:* that the contract launch names the claimed id, appends to the same
    rollout and knows a fact given only in the task turn, from a store the hang-up left with
    its lock file and `-wal` files. If not, owner decision 1 is reopened.
  - Item 8, *usage:* how the contract launch's reported totals compare with the rollout's last
    `thread_token_usage` before it. The answer goes to T4; T3 keeps `complete: false` either
    way.
  - Item 9, *a switched session:* what the pinned processes hold after `/new` and a prompt. If
    the new thread is not a second root rollout held by one of them, a `/new` is not detected,
    and N6, N10 and the guide say so.
  - Item 10, *the locator in the agent's commands:* whether a command the agent runs carries
    the attempt's result locator in its environment (N11 P2). The command is read as a child
    of `codex`, since it is not in the client's session. If it carries it, a command that
    outlives a killed run makes `resume` refuse until it has ended, and the guide says how to
    find and end it. If it does not, P2 cannot see such a command at all, and N11, the
    security spec and the guide say so. The headless Codex call is in the same position either
    way.
  - Item 11, *other threads:* whether the pinned processes hold a rollout that is neither of
    the claimed session nor a root (N6). Stage 1's one-command turn held none. If one appears,
    its `session_meta` keys are recorded, and N6 says what it is.
- **Codex, with no check planned.** These rest on the *Store* and *Measured* reads and on
  stand-ins:
  - a sub-agent that outlives its parent's turn, and a goal's turns, against the real CLI.
    Item 1 answers the one question they share with the root thread, which process writes;
  - a message queued by another process (`codex queue`);
  - the fallback after a trust or update screen, against the real CLI (L0 saw the trust screen);
  - a store home taken from `CODEX_HOME` (L1-Codex uses `HOME`'s `.codex`);
  - a usage limit reached inside a TUI turn: no local rollout records one (*Store*);
  - a task of one word reaching a command, which is read from the help and must not be tried
    with `logout`.
- **Background work that never ends in a headless call.** The recorded headless run shows only
  work that ended. The interactive call holds such a turn until its timeout. No check is planned.
- **`agy`** (L3, only if the owner selects tranche T5): whether `-i` takes the initial prompt,
  whether the SQLite store's markers hold on 1.5.20, and whether a vendor hook exists.
- **Cleanup with a client attached.** Settled by a stand-in test in tranche T1: a read-write
  client attached during `hang_up` does not stop the cleanup.

## Owner Decisions

The review agreed with recommendations 1 to 7.

1. **Where the contract turn runs:** (a) headless, resuming the same session after the client has
   ended; (b) typed into the same client. *Recommended: (a).* It reuses probed launches, needs no
   key grammar or per-turn metering, and nobody can type into it. (b) can follow if watching the
   contract turn matters.
2. **How interactive mode is asked for:** `--chat` (N1), a separate `--interactive` flag, a call
   keyword or a template binding. *Recommended: `--chat`*, the smallest surface: no identity
   change, and one meaning, "a person may reach the live calls".
3. **`agy`:** stay headless under `--chat`, or build its store reader after L3. *Recommended: stay
   headless for now.* Its only signal is undocumented, and in the discussion workflow it is the
   drafter, whose output the reviewers read anyway.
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
8. **The live checks.** L0, the registry probe and L1-Claude have run. L1-Codex runs on T3's
   commit.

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
  the registry probe have run.
