# Interactive Provider Calls

**What this page is.** The design for running a provider call's task turn in the provider's own
interactive client, in a terminal that a person can attach to and type into while the agent
works. The workflow still receives its typed result: the output contract is a second turn of the
same session, which the runtime sends after the client has finished the task turn. It applies to
`:delivery :two-turn` calls of a run started with `--chat`. It is the "terminal-backed launch
mode" that the [Chat tab design](dashboard_chat.md#not-chosen) left as option (c), for a separate
design.

**Status.** `Designed` on 2026-11-30 from the owner's requests of that day. One independent
review returned "ready after changes"; the coordinator's rulings on it, and its later ruling on
background work, are applied here and recorded in the
[plan](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger). Not built.
The plan orders the prerequisites and holds the ledger, the live checks and the owner's
decisions. Until a tranche lands, every call is headless, and an author uses
[two-turn delivery](provider_two_turn_contract_delivery.md)
([Providers](../../specs/providers.md#two-turn-contract-delivery)). This page is not copy-safe
guidance.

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

No provider CLI was launched for this design beyond `--help` and `--version`, and nothing was
spent. What none of these sources shows is under [Not Established](#not-established), and no
contract assumes it. How the earlier phased design and two-turn delivery led here is told in the
plan's [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger).

## The Answer In Short

**What interactive mode will be.**

- In a run started with `--chat`, a `:delivery :two-turn` call bound to a supported built-in
  runs its task turn in the CLI's own TUI. The TUI runs inside a private tmux server owned by the
  attempt. A person attaches with one `tmux` command, to watch it or to type into it.
- The runtime ends the client once the session's own store shows that the task turn has ended
  and the session has stayed idle. While a person is attached with a read-write client, the
  turn is held open.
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
- *Help*, Codex:
  - `codex [OPTIONS] [PROMPT]` starts the TUI with an initial prompt.
  - `--no-daemon`: "Run without the shared background server, even if it is already running".
  - `--skip-git-repo-check` is listed only under `codex exec`, and no flag fixes a session id.
  - `codex migrate-rollouts` reads "Inspect or migrate legacy local sessions to paginated thread
    history".
- *Help*, `agy`: `-i/--prompt-interactive` reads "Run an initial prompt interactively and
  continue the session"; `--settings` takes "Settings for this session only, never saved".
- *Store*, Claude: 20 transcripts hold a row with `entrypoint` `cli` and version 2.1.332.
  - They hold 3,896 `system`/`turn_duration` rows. 2,224 of them carry a nonzero
    `pendingBackgroundAgentCount`.
  - An interrupted turn has no `turn_duration` row; the user row `[Request interrupted …` is its
    end.
  - Of 4,959 `queue-operation` `enqueue` rows, the first user row after 2,705 of them is a
    `<task-notification>` row. After 1,147 it is a tool result, after 675 an `isMeta` row, after
    345 a person's prompt, and after 79 a compact summary.
  - Background work is recorded on the tool result row that starts it, in `toolUseResult`:
    `backgroundTaskId` for a `Bash` call (444 starts, 408 of them from calls with
    `run_in_background`); `status` `async_launched` with `agentId` for an `Agent` call (575);
    `taskId` for a `Monitor` call (6).
  - Its report is a later user row that begins `<task-notification>` and names the id in
    `<task-id>`. Of 1,498 such rows, 1,453 name an id and 1,432 carry a `<status>` (`completed`
    1,346, `failed` 61, `stopped` 25); a monitor's event rows carry none. A `TaskStop` call names
    an id in `task_id` (22 calls).
  - Of the 1,025 starts, 782 report later in the same file, 20 are stopped by `TaskStop`, and 223
    never report there (84 agents, 134 shell commands, 5 monitors with only event rows).
  - A user row that starts a turn names who started it in `turnOrigin`: `human` 2,147,
    `task_notification` 1,469, `peer` (a message from another Claude session) 362, and 13 others.
    Tool results, compact summaries, meta rows and some prompts carry no `turnOrigin`.
  - Transcripts hold no row that lists the running background tasks.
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
  `status` `busy` or `idle`.
- *Store*, Codex: 8 rollouts by `codex-tui` 0.172.0.
  - They hold 25 turn ends (`task_complete` or `turn_aborted`), each closing the turn that
    `task_started` opened.
  - Between an end and the next `task_started` they hold only `thread_settings_applied` events
    (17).
  - A message typed during a turn joins it as a further `UserMessage` item (20 turns hold one, 4
    hold two, 1 holds six), with no new `task_started`.
  - Before the first `UserMessage` `item_completed` event, each rollout holds two user-role
    `response_item` messages that the CLI injects, beside developer messages.
  - `session_meta` carries `id`, `cwd` and `timestamp`. `token_count.info.total_token_usage`
    holds input, cached, output and reasoning tokens.
  - `~/.codex/thread_history_1.sqlite` (5.4 GB) and `queue_1.sqlite` exist beside the rollouts.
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
  - A pane gets the environment its server was started with, not the environment of the client
    that created the window, and the server's own `/proc/<pid>/environ` holds the same variables.
  - `kill-pane` delivers SIGHUP to the CLI that the `sh -c` wrapper runs as a child, and the
    wrapper then writes no exit-status file.

## Decisions

### N1. How an author asks for it: `--chat`, no source change

`run --chat` and `resume --chat` already mean "let a person reach this run's live calls". Under
the flag:

- A plain call of `claude_unrestricted_workspace` opens its input, as it does today
  ([I1](dashboard_chat.md#the-prerequisite-a-call-whose-input-stays-open)).
- A `:delivery :two-turn` call runs its task turn in an interactive client (N2) when its
  provider is a built-in with a row in the interactive launch table (N3).

The two sets of calls are disjoint: one flag, no conflict.

- **One console line per call.** Under `--chat` each two-turn call prints, as it starts, one line
  saying whether its task turn runs interactive and, when not, why (the reason code and a
  sentence). The same reason shows on the Chat tab.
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
  - the run has a spend cap (`interactive_capped_run`, N12);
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
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}` | `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort} --config check_for_update_on_startup=false ${PROMPT}` | Missing. The built-in `codex` template's command is close, but it lacks `--no-daemon` and it is not this template |
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions --settings {"trustedWorkspaces":["<launch directory>"]} -i ${PROMPT}` | Not in the first tranches (N5) |

- **Working directory and policy.** The working directory is the launch directory, passed as
  tmux's `-c`; it is the same directory every launch of the attempt uses (two-turn D3). Model and
  effort come from the call's policy, as for the headless launches.
- **Codex needs `--no-daemon`.** Without it the TUI may hand the work to a shared background
  server (*Help*). That server's processes are outside the pane's process group and lack the
  attempt's environment, which would defeat P1 and P2. L0 checks that `--no-daemon` keeps the
  agent and its tools inside the pane.
- **What the interactive Codex command lacks.** `--skip-git-repo-check` is an `exec` option, and
  what the TUI does in a directory outside git is not known (L0). The referee panel's directories
  are outside git.

### N4. Submitting the task

- `T1` is the client's initial prompt, passed as one argument: Claude `[prompt]`, Codex
  `[PROMPT]`, `agy` `-i`. No key is typed into the client, so the task needs no key grammar.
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

The runtime reads the session's own store every half second. It appends only complete lines,
from a byte cursor, so a line still being written is never parsed, and it never reads pane text.
It locates the store from the client's environment: `CLAUDE_CONFIG_DIR` and `CODEX_HOME` as the
call will have them, else `~/.claude` and `~/.codex` of the client's `HOME`. Never from the
orchestrator's own environment.

**Claude.** The file is `<config home>/projects/*/<session id>.jsonl`, with the session id pinned
by `--session-id` (N6). The rule is inverted: a turn is open unless it is shown to have ended.

- *Ended* means that the last row of a turn kind is one of two end markers:
  - a `system` row with subtype `turn_duration` whose `pendingBackgroundAgentCount` is absent or
    0;
  - a `user` row that is an interrupt marker (`[Request interrupted`).

  And an end marker counts only when no background work started in the session lacks its report
  (the pairing rule, under *Background work* below).
- *Turn kinds* are rows that reopen a turn when they come after an end marker:
  - every `user` row, meta or not, tool result or not;
  - every `assistant` row;
  - `queue-operation`;
  - `system`/`scheduled_task_fire`;
  - a `system` row with another subtype not on the allowlist below;
  - every row of a kind not on the allowlist.

  So an unknown row kind keeps the turn open.
- *Allowlist.* These kinds may follow an end without reopening it. They are every kind that came
  between an end and the next turn-kind row in the 20 local transcripts, with their counts:
  - `file-history-snapshot` 802, `api-request` 703, `api-request-blob` 702, `last-prompt` 321;
  - `mode` 307, `permission-mode` 307, `atis-latch` 307, `ai-title` 304, `session-owner` 263;
  - `data-flow-records` 163, `system`/`away_summary` 145, `system`/`local_command` 74;
  - `artifact-autoreact-ledger` 51, `system`/`compact_boundary` 48, `frame-link` 35,
    `cost-state` 31, `tools-used` 12;
  - `attachment` 6, `derived-from` 6, `artifact-comment-monitor` 6, `pr-link` 5, `agent-name` 3,
    `system`/`informational` 3, `data-flow-incomplete` 1.

  Plan task T1.0 rebuilds this list from the files on the day the reader is built, and the list
  is a constant of the reader.
- *What a format change does.* An unknown kind, or a known kind in a new place, keeps the turn
  open. The call then waits for a later end marker, and without one until its timeout or until a
  person ends the client. A format change can therefore stall a call. It can end a turn early only
  in two ways: if it writes one of the two end markers while the turn goes on, or if it makes an
  allowlisted kind carry a turn's work.
- *Store* and *Proxy* evidence. The ruling that inverted the rule rests on 1,297 cases, found by
  the review, where assistant rows followed a `turn_duration` with no non-meta user row between
  them: turns that an `isMeta` row started, often beside `queue-operation` rows or a
  `scheduled_task_fire` row. A message queued during a turn, which this feature invites, does
  exactly that.

**Codex.** The file is the rollout the runtime claimed (N6). A turn opens with `task_started`. It
is *ended* when the last turn event is a `task_complete` or `turn_aborted` with that turn's
`turn_id`. Every later `task_started`, `response_item` or `event_msg` reopens it, except the one
kind seen after an end in the local rollouts: `thread_settings_applied` (17). An unknown line
type keeps it open. The event extraction of `native_store._codex_events` is reused. Its strict
`_codex_walk` is not, because it does not know `turn_aborted`.

- *Confirmed* from the 8 local rollouts: ends always close the open turn, nothing but settings
  events follows an end, and a message typed mid-turn joins the turn instead of opening a new one.
- *Not confirmed:*
  - what a background terminal session or a queued message does after an end;
  - whether every TUI session writes a rollout at all ([Not Established](#not-established));
  - whether queued and steered messages differ in the rollout.

**Idle, and the hold.**

- *The hold.* While a read-write tmux client is attached to the pane, the turn is not ended,
  whatever the store shows. The runtime asks tmux, which is tmux state and not pane text:
  `tmux -S <socket> list-clients -t <session> -F '#{client_readonly}'` holds when any line is
  `0`. A read-only client never holds. Detaching releases the hold. `:timeout-sec` still bounds
  the call.
- *What a person attached read-write sees.* When the turn ends, the agent waits at its prompt as
  in any TUI session, and the person can type again. tmux's status line shows a one-line notice
  (`display-message` to that client) that the call goes on once they detach (`C-b d`). The Chat
  tab's state line and `activity.txt` say the call is held by an attached terminal.
  - Of 8,075 local prompts that followed an end, 872 came within 3 seconds of it and 4,418 within
    60 seconds (the review's count). A person needs the hold, not a longer window.
- *The quiet window, for the unattended case.* With no read-write client attached, the end must
  hold for 3 seconds with no new non-allowlisted line.
  - With the pairing rule in, 22 turns that no person started reopened after an end in the local
    transcripts: 1 within a second, none between 1 and 13 seconds, 6 between 13 and 60 seconds,
    and 15 later. The window catches the first.
  - What the window must be is [not established](#not-established).

**Background work.** A turn can start work that goes on after its `turn_duration`: a shell
command run in the background, an agent launched asynchronously, or a monitor.
`pendingBackgroundAgentCount` counts agents only. When the work finishes, the CLI enqueues a
`<task-notification>` row and the session starts a turn by itself to read it. The recorded
headless `claude -p` run waited for such work (*Recorded*), so an interactive call waits too.

- *The pairing rule.* An end marker counts only when every background start before it has its
  report before it. A start is a tool result row whose `toolUseResult` carries `backgroundTaskId`
  (`Bash`), `status` `async_launched` with `agentId` (`Agent`), or `taskId` (`Monitor`). Its report
  is a later `<task-notification>` row that names the id in `<task-id>` and carries a `<status>`,
  or a `TaskStop` call that names it. A notification without `<status>`, such as a monitor's event,
  is not a report. All of it is read from the store, never from the screen. If a CLI update
  changes these shapes, a start the reader does not know lets an end count too early, and a
  report it does not know holds the turn until the timeout.
- *What the rule leaves.* **An interactive call can still end its task turn before the session
  goes on by itself.** The design agent ran the plan's replay procedure (T1.0) over the 1,683 end
  markers of the 20 local transcripts. After 516 of them the session went on 3 seconds or more
  later with no person's prompt or slash command. With the pairing rule, that happened after 21:
  - 16 times a message arrived from another Claude session (`turnOrigin` `peer`);
  - 4 times the context was compacted (a compact summary that no slash command started);
  - once background work reported again, after the rule had already seen it report or stop.

  Only the last was the turn's own work. So in these files the rule ends a turn before its
  background work reports once in 1,683 ends; without the rule it did so 273 times. The messages
  and compactions are not work the turn started, and a call that has ended does not take them.
  T1.0 names these three kinds and their counts, and fails on any other.
- *What the rule costs.* An end marker with work outstanding is no end, and the call waits. In the
  files, 1,535 of the 1,683 end markers had work outstanding.
  - At 46 the work reported later, 41 of them 60 seconds or more after the end marker.
  - At 1,489 it never reported in the file: 223 of the 1,025 starts never report there.
  - The files mix processes (27 version changes inside them, and resumed sessions), so they cannot
    say how much of that work was still running and how much ended with its process unreported.
    Cutting them at each version change does not settle it, because 6 reports then arrive for
    work started before the cut.

  In a call, a turn whose background work never reports stays open until the call's timeout and
  fails `provider_timeout`, as a turn with an unknown row kind does. Whether a headless call waits
  the same way for work that never reports, and whether the registry's `status` stays `busy` while
  background work runs, are [not established](#not-established) (L1-Claude).

**Start grace and early exit.**

- *Start grace.* If no store file has appeared within 60 seconds of the client's start, the client
  did not take the task. For Claude that means no file for the pinned id; for Codex, no rollout to
  claim. A dialog is the usual cause: Claude's trust dialog in a directory it has not trusted, an
  update or login screen. The runtime ends the client (N7), checks once more that no store file
  exists, and runs the call headless with `interactive_task_not_taken`. No work is lost and none
  is done twice: the task was never submitted. That no store file appears before the prompt is
  processed is checked by L0.
- *The client exits.* If no store file exists at that moment, the call is likewise not taken and
  runs headless. If a store file exists and the turn has not ended, the attempt fails with
  `interactive_client_exited`, and `resume` reruns it, as two-turn D5 does for a failed launch.
  After the turn has ended, the runtime goes on to step 3.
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
  `interactive.json` before the client starts. At hang-up the runtime reads Claude's per-process
  registry: the file of `<config home>/sessions/` whose `pid` is in the client's process group.
  - If its `sessionId` differs from the pinned id, the client switched sessions (`/clear`,
    `/resume`). The attempt fails with `interactive_session_switched` and does not resume the old
    session.
  - If no registry file is found, the check is skipped, and the record says so.
- **Codex.** The runtime claims the rollout that appeared under `sessions/` after the client
  started and meets two conditions:
  - its `session_meta.cwd` is the launch directory;
  - its first `UserMessage` `item_completed` event is `T1`, compared with whitespace ignored as
    the proxy compared it. The first user-role `response_item` messages are text the CLI injects
    (*Store*) and are skipped.

  The claim's id must equal the id in the file name (`native_store._codex_session`).
  - Claims inside one run are serialized by a run-wide lock, held from the client's start to its
    claim.
  - Two matching rollouts, for example two items of one map with the same prompt in the same
    directory, fail the attempt with `interactive_session_ambiguous` after its client is ended.
  - The owner's own sessions never match, because their text differs.
  - A new thread started inside the client (`/new`) is not detected. The contract turn then
    resumes the claimed session ([What This Makes Harder Later](#what-this-makes-harder-later)).
- **What reads the id.** The contract launch resumes it, and the executor's existing check fails a
  resume whose stream names another session. The Chat tab's continue command and the browser
  terminal read the id from the head of `stdout.txt`, where the first resume launch writes it, so
  an ended interactive row gets its continue command unchanged. A live row shows the attach lines
  instead (N10).

### N7. Ending the client

The client is ended after the end rule (N5), on a timeout and on a signal (N11), by hanging up the
pane. `kill-pane` closes the pane's terminal, and the CLI, which the `sh -c` wrapper runs as its
child, receives SIGHUP. This is the path a TUI takes when its terminal window is closed. The
wrapper then writes no exit-status file (*Measured*), so the runtime does not read one. The runtime
waits up to 5 seconds for the client's process group to empty (`lifecycle.group_empty`), then runs
the adapter's cleanup (SIGTERM, SIGKILL, `kill-server`, proof of absence).

The adapter gains two things:

- a start that declares no turn queue: `offer` and `offer_close` refuse, and the client is ended
  only by hang-up or `abort`;
- `hang_up(handle, grace, deadline)`.

Phased delivery's paths do not change. The typed close command (`/exit`) is not used, because it
would need a key grammar. L0 checks that each CLI exits on SIGHUP and leaves its store and its
config file intact.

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
| `interactive-turn.json` | Created exclusively when the client has ended | The session id; how the turn ended (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`, `session_switched`); `typed`, the number of lines a person submitted; `models`, the models the assistant rows name (Claude `message.model`, Codex `turn_context`); whether the registry check of N6 ran |
| `activity.txt` | Appended | At start, one line with the attach command. Then one line when the turn ends, one when a hold starts, and, with tranche T4, one `Operator (terminal): <text>` line per typed line, written by the end rule's poller. The contract launches then append their readable streams, as for two-turn |
| `stdout.txt`, `stderr.txt` | Appended by the contract launches | The client has no pipe |
| `usage.json` | As two-turn D6 | N12 |
| `prompt.txt`, `result.json` | Unchanged | |

- No existing file is rewritten, and the memo gains no field. The files are evidence beside the
  attempt, not authority: the agent can write them, as it can write `phased-attempt.json`.
- *Lines a person submitted* (`typed`) count only rows after `T1`, and exclude:
  - Claude submitted `user` rows that are `isMeta`, `isSidechain` or `isCompactSummary`, tool
    results, interrupt markers or `<task-notification>` rows;
  - Codex `UserMessage` items other than the first.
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
    session is idle.
  - Text left unsubmitted in the input box is lost when the client ends.
  - Nobody can type into the contract turn: by then the client is gone.
  - The result is still the typed result validated against the contract, so a steered result is
    committed as any other (O5).
  - `interactive-turn.json` counts the typed lines, and `report` prints
    `typed in the terminal: <n> (attempt <k>)` for the row.
  - Quitting the client (Ctrl-C twice, `/exit`) before the turn has ended fails the attempt (N5).
- **Changing the model or the session.**
  - A person at the pane can change the model or effort (`/model`). The commit is still accepted.
    `usage.json` reports the requested model, from the policy and the contract launches.
    `interactive-turn.json`'s `models` shows what the task turn used.
  - `/clear` (or `/resume`) moves the client to another session. The runtime then fails the
    attempt (`interactive_session_switched`, N6) and does not resume the old one.
- **Dashboard.**
  - A live interactive row: the Chat tab's reason is `interactive` (a sentence that says to type
    in its terminal), then the two attach lines and the state (running, held, ended).
  - An ended row is unchanged: the continue command (A4), once the contract launch has named the
    session.
  - A link from the tab to the live pane in the browser terminal is tranche T2, owner decision 6.
    It is the "drop into the TUI of an active call" of the owner's first Chat request.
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
  - The first SIGINT, SIGTERM or SIGHUP hangs up the client (N7) and ends its server.
  - The third SIGKILLs the client's group and the tmux server whose pid `server.json` records, so
    no server with the result locator in its environment survives the run.
  - A timeout does the same as the first signal.
  - Processes the CLI moves out of its group are missed, as for a headless call, and P2 finds them.
- **P2, `resume` and `invalidate` beside a surviving client.** After a SIGKILL of the run, the
  client and its tmux server live on. Both carry the attempt's result locator: the server was
  started with the attempt's environment, and the pane gets the server's environment
  (*Measured*).
  - `resume` and `invalidate` refuse `resume_attempt_process_alive`, as for a surviving headless
    process. The message adds the attach line and the exact `tmux -S <socket> kill-server`
    command, built from `interactive.json`.
  - Interactive attempts are not added to `RESUME_EXEMPT`, and `resume` does not clean up by
    itself: the surviving client may hold a conversation the owner is having.
  - Once the processes are gone, `resume` reruns the call with the next ordinal (two-turn D5). The
    task done in the orphan is paid again, as after any crash between two-turn launches.
- **P3.** Ctrl-C exits 130 with one `resume` line, unchanged.
- **Attempt files and the readable stream.** N9.
- **Session id.** N6. The ended row's continue command and the browser terminal work unchanged.
- **Usage and the spend cap.** N12.
- **Parallel maps.** Each item's attempt has its own reservation, private server and socket, so a
  map of four referees has four terminals. Admission is two-turn's, which admits parallel calls.
  Codex claims are serialized (N6).
- **`:workspace` outside the run workspace.** The client runs in the launch directory. Claude's
  transcript lands in the project directory derived from it and is found by id. A directory the
  CLI has not trusted shows a dialog, which the start grace turns into a headless run (N5).
- **Environment and secrets.**
  - The client gets the environment its headless launch would get: the run's environment, the
    result locator, the site key and the workspace root.
  - It drops the template's `env_unset`, closing the gap in `prepare_interactive_invocation`.
  - It drops the exact names of `SESSION_UNSET` (`orchestrator/dashboard/terminal.py`) other
    than the result locator, which the call needs. These are the variables a surrounding Claude
    Code session sets. No whole prefix is stripped, since headless launches strip none today.
  - The server is new for each attempt and started with exactly that environment, and a pane gets
    the server's start environment (*Measured*). So the browser-terminal review's finding, that a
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
- **After L2.** The merge rule for Claude and Codex is `last`, because a resumed launch reports the
  session's totals (two-turn probe, 2026-11-30). If that also holds when the earlier turn ran in a
  TUI ended by SIGHUP, the merge covers the task turn, `complete` follows the launches, and the cap
  can admit interactive calls. L2 checks this. The `cost-state` rows of the transcript (*Store*)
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
| Interactive command with model, effort, directory and permissions | Missing (N3) | Partly: the `codex` built-in declares one without `--no-daemon`; missing for the unrestricted templates | Missing (help gives `-i` and `--settings`) |
| Environment: `env_unset`, Claude Code session names | Missing (N11) | Missing | Missing; matters most here |
| Submitting the task | Missing: initial prompt `[prompt]` (*Help*) | Declared as `${PROMPT}` (`codex` built-in) | Missing: `-i` (*Help*) |
| End of the task turn | Missing: inverted store rule with allowlist and the pairing of background work (N5) | Missing: rollout rule (N5) | Missing; no trusted signal (N5) |
| Hold while a read-write client is attached | Missing (N5; tmux `list-clients`) | Same | n/a |
| Session id | Missing: `--session-id` pin and registry check (N6) | Missing: claim from the rollout (N6) | Missing; undocumented |
| Contract turn and correction | Built: two-turn launches 2 and 3, probed; resuming a TUI-made session is not established (L1) | Built, probed; same open point | Built, probed |
| Contract typed into the client instead | Missing: submit keys undeclared; the proxy's paste and one Enter worked | Declared `ENTER ENTER`, never run live; the proxy's single Enter worked | Missing |
| Reading the result | Built (`provider_result`) | Built | Built |
| Timeout | Pieces built (two-turn deadline, adapter cleanup); wiring missing (N8) | Same | Same |
| Ending the client | Partly: `abort` built; hang-up and a start without a turn queue missing (N7) | Same; `/exit` declared, unused | Same |
| Record of the task turn | Missing: `session.jsonl`, `interactive-turn.json` (N9) | Same | n/a |
| Usage of the task turn | Missing; possibly covered by the resumed launch's totals (L2) | Same | Unpriced |

## What Interactive Mode Costs

Compared with headless two-turn, the owner should weigh, per workflow:

- **Determinism.**
  - A TUI session is not the print-mode session. Its system prompt, its handling of hooks and
    background tasks, and a person's typing all change what the model does, and a typed message
    changes the result by design.
  - The task turn waits for background work it started, as a headless process does (N5). It can
    still be ended before the session goes on by itself. In the local transcripts that happened
    after 21 of 1,683 end markers with the rule, and after 516 without it. Of the 21, one was the
    turn's own background work reporting after the end; the other 20 were messages from another
    session and compactions.
  - Background work that never reports holds the call until its timeout, and the call fails.
  - Results of interactive runs are not comparable with headless ones, so experiments never use
    interactive mode.
- **Speed.** A TUI takes longer to start than `-p`. The end of the turn is seen up to half a second
  late, plus the 3-second window, and the contract launch then starts a new process and re-reads
  the session, mostly from cache, as in two-turn. Each call costs a few seconds more. A dialog
  costs up to 60 seconds before the headless run. A person attached read-write holds the call
  until they detach. A turn that leaves background work running waits for its report: in the
  local transcripts, 41 of 46 such reports came 60 seconds or more after the end marker.
- **Metering.** `complete: false` until L2. A run with an interactive attempt cannot be resumed
  under a cap, and under a cap interactive mode is off (N12). If L2 fails, usage rests on the
  store's figures, which miss requests the transcript does not record. That undercounts, the
  unsafe direction under a cap.
- **New failure modes.**
  - It depends on undocumented session-file formats, which the CLIs change without notice. A
    change fails closed (`interactive_store_unreadable`) or keeps the turn open until the timeout
    or a person (N5).
  - Startup dialogs and login or update screens wait for a person instead of failing at once; the
    start grace bounds this.
  - An operator can end the client by mistake, or switch its session.
  - A run killed by SIGKILL leaves live clients behind, and `resume` refuses until they are
    stopped.
  - Each call holds a tmux server and a TUI, so a wide map holds many.
- **Exposure.** The task text is in the process list (N4), and a typed message can carry anything.
  `session.jsonl` and the readable stream are labelled as unmasked provider output.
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

## What This Makes Harder Later

- A provider attempt can hold a tmux server, a TUI and later processes. A stall signal (run
  visibility's L1 and L2) would have to read the store's mtime during the task turn, which has no
  `stdout.txt`.
- The end rules, the allowlist and the claim depend on each CLI's files, and Claude Code updates
  itself. Each CLI update can need the replay of T1.0 run again. Stand-in fixtures pin today's
  shapes and do not catch a vendor change.
- Codex calls its rollouts legacy (`codex migrate-rollouts --help`), and a
  `thread_history_1.sqlite` exists beside them. If the TUI moves its sessions there, the Codex
  rule, the claim and the copy of N9 must move too.
- `--chat` now means two things. A later per-call selection must say how it combines with the flag.
- Interactive and headless runs of one workflow commit results under the same identity. A later
  comparison must not pool them without reading `interactive.json`.
- Codex session discovery is a claim by directory and text, and `/new` inside a Codex client is not
  detected. A Codex version that pins ids would replace both.
- Typing the contract into the client later would reuse the adapter's `offer`, but it needs the
  submit grammar and its own live check.

## Not Established

Each item names the live check of the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks)
that settles it. None is approved.

- **Startup behavior of each TUI** (L0, no prompt and so no model turn):
  - what it shows at start in a new directory, in one outside git, and in a new subdirectory of a
    directory it already trusts (trust, update prompts);
  - that no store file appears before a prompt is processed;
  - whether `--no-daemon` keeps Codex's agent inside the pane's process group.
- **SIGHUP and `/clear`** (L0):
  - that each CLI exits on SIGHUP and leaves its store and config file valid (for Claude,
    `~/.claude.json`, which the owner's own sessions share);
  - that `/clear` typed into a client changes its registry file's `sessionId`.
- **The initial prompt and the pinned id** (L1): that the prompt argument is submitted as the first
  turn, and that `--session-id` names the transcript file in an interactive launch.
- **The end rules on live turns** (L1), including four cases:
  - a message typed mid-turn by `tmux send-keys`;
  - a message queued mid-turn and followed by a tool call of 5 seconds or more;
  - an Esc interrupt followed by typing;
  - a turn that ends with a background agent pending.
- **Background work in a live call** (L1-Claude, N5):
  - that the pairing rule waits for a background shell command's report and for the agent's turn
    after it;
  - whether the registry's `status` stays `busy` while background work runs after an end marker;
  - what a headless `claude -p` does with background work that never reports. Only the opposite
    case is recorded.
- **The unattended quiet window with the pairing rule in** (L1-Claude records every gap between
  an end marker and the next turn row). It must cover the rows a session writes at once after an
  end, and nothing longer is useful. In the local transcripts, with the rule in, the 22 turns
  that no person started after an end came 0.1 s, 13.8 s, 16.4 s, 27.7 s, 31.3 s, 36.6 s and
  52.6 s after it, and 15 later (median 264 s, longest about 4.6 days). So 3 s catches the one
  quick reopening, and no window shorter than 13.8 s catches more. The later ones were messages
  from another session, compactions and one repeated report, which a window of seconds does not
  reach. Whether a live session writes a turn row between 3 and 13 seconds after an end, which
  the files do not show, is open.
- **Headless resume of a TUI-made session** (L1): that `claude -p --resume` and `codex exec resume`
  continue a session made in a TUI and keep its context.
- **Metering of the task turn** (L2, inside the L1 calls): whether the resumed launch's reported
  usage includes the interactive turn, compared with `session.jsonl`.
- **Where Codex's TUI writes** (L1-Codex): whether it writes a rollout or only its thread-history
  database, and whether a rollout's first `UserMessage` follows the injected messages as in the
  local files.
- **`agy`** (L3, only if the owner selects tranche T5): whether `-i` takes the initial prompt,
  whether the SQLite store's markers hold on 1.5.20, and whether a vendor hook exists.
- **Cleanup with a client attached.** Whether a tmux client attached read-write leaves the
  adapter's cleanup intact is inferred from `close_reserved_server`, which kills the server with
  clients attached. A stand-in test in tranche T1 settles it, so it needs no live check.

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
   `dashboard --terminal`). *Recommended: yes, after T1 and L1.* It is what the first Chat request
   asked for.
7. **Interactive mode under a spend cap.** *Recommended: off until L2 (N12).*
8. **The live checks.** L0 first; L1 after T1.0's replay passes: no false ends other than those N5
   names and counts.

## Spec Impact

In the change that lands each tranche:

- [Providers](../../specs/providers.md): a subsection of two-turn contract delivery, "interactive
  task turn", covering:
  - when it applies, the console line and the command table;
  - the end rules, the allowlist, the hold, the start grace, and the reasons a call runs headless;
  - hang-up, deadline, records and usage.

  The open-input section's sentence that two-turn calls ignore `--chat` changes.
- [CLI](../../specs/cli.md):
  - `--chat`'s second effect, its console line, and the reasons and failure codes;
  - the P2 message's attach and `kill-server` lines;
  - the Chat tab's `interactive` reason and attach lines;
  - `report`'s "In Flight" line and its typed count;
  - the cap's refusal after an interactive attempt.
- [State](../../specs/state.md#attempt-directories): `interactive.json`, `session.jsonl` and
  `interactive-turn.json`.
- [Security](../../specs/security.md): the private server, the environment rule, the task text in
  the process list and `session.jsonl`.
- Elsewhere: the capability matrix row, the drafting guide's two-turn recipe (a pointer and the
  advice to set `:timeout-sec`), and the monitoring guide's attach lines.

## Evidence Required Before Promotion

- **T1.0's replay** over the local transcripts: no false ends other than those N5 names and counts,
  counts only, with its result in the plan's ledger.
- **Stand-in TUIs in real tmux**, through `python -m orchestrator run --chat` on a closed `PATH`,
  covering:
  - each end rule and its negative, including a turn an `isMeta` row starts with 5 seconds or more
    of silence;
  - background work that reports after an end marker, and work that never reports;
  - the allowlist and an unknown kind;
  - the hold and its release;
  - the start grace and its headless run, and a client that exits with or without a store file;
  - a torn store line, typing through `tmux send-keys`, and a session switch;
  - timeout, Ctrl-C, a triple signal, and SIGKILL followed by `resume` refusing and then rerunning;
  - a parallel map with and without `:workspace`, and a Codex ambiguity;
  - the committed value, the program digest and `prompt.txt` equal to the headless run's;
  - `complete: false` and the cap's refusal on resume.
- **L0, then L1 per CLI**, before the capability matrix calls a CLI's row run against the real
  CLI.
