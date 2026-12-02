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
(plan T2.3) is not recorded. Codex (T3) and `agy` (T5) are not built.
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
- *Help*, Codex:
  - `codex [OPTIONS] [PROMPT]` starts the TUI with an initial prompt.
  - `--no-daemon`: "Run without the shared background server, even if it is already running".
  - `--skip-git-repo-check` is listed only under `codex exec`, and no flag fixes a session id.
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
  - Values seen: none (starting), `idle`, `busy`, `shell`. The registry was never `idle` while
    the session had work outstanding.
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
  - A pane gets every variable of the environment its server was started with, except `PATH`,
    which comes from the client that creates the window (T1.2). The adapter therefore creates the
    pane with the server's environment, so the pane has exactly that environment.
  - `kill-pane` ends the `sh -c` wrapper, which then writes no exit-status file. The CLI it runs
    as a child loses its terminal, and on this machine (Linux 7.0) it is not reliably sent SIGHUP
    as well: the stand-in saw its terminal read fail with no SIGHUP in about half of the hang-ups
    (T1.2).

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
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}` | `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort} --config check_for_update_on_startup=false ${PROMPT}` | Missing. The built-in `codex` template's command is close, but it lacks `--no-daemon` and it is not this template |
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions --settings {"trustedWorkspaces":["<launch directory>"]} -i ${PROMPT}` | Not in the first tranches (N5) |

- **Working directory and policy.** The working directory is the launch directory, passed as
  tmux's `-c`; it is the same directory every launch of the attempt uses (two-turn D3). Model and
  effort come from the call's policy, as for the headless launches.
- **Codex needs `--no-daemon`.** Without it the TUI may hand the work to a shared background
  server (*Help*). That server's processes are outside the pane's process group and lack the
  attempt's environment, which would defeat P1 and P2. At start, L0 saw the whole client in the
  pane's process group; whether the agent and its tools stay there during a turn is L1-Codex's.
- **Outside git.** `--skip-git-repo-check` is an `exec` option, but neither TUI shows a dialog in
  a new directory outside git (*Live*, L0), so the interactive command needs no equivalent. The
  referee panel's directories are outside git and need no trust step on this machine.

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
- *A message from another Claude session* that arrives before hang-up makes the session busy, so
  it keeps the turn open (N10).
- *What a format change does.* A registry file that moves, a renamed `status` value or a renamed
  end marker keeps the turn open until the timeout or a person ends it. The rule can end a turn
  early only if the registry reads `idle` while the session still has work.

**Codex.** Codex has no such registry. The file is the rollout the runtime claimed (N6). A turn
opens with `task_started`. It is *ended* when the last turn event is a `task_complete` or
`turn_aborted` with that turn's `turn_id`, and no line has reopened it for the quiet window. Every
later `task_started`, `response_item` or `event_msg` reopens it, except the one kind seen after an
end in the local rollouts: `thread_settings_applied` (17). An unknown line type keeps it open. The
event extraction of `native_store._codex_events` is reused. Its strict `_codex_walk` is not,
because it does not know `turn_aborted`.

- *Confirmed* from the 8 local rollouts: ends always close the open turn, nothing but settings
  events follows an end, and a message typed mid-turn joins the turn instead of opening a new one.
- *Not confirmed*, for L1-Codex:
  - what background work, a background terminal session or a queued message does after an end;
  - whether every TUI session writes a rollout at all ([Not Established](#not-established));
  - whether queued and steered messages differ in the rollout.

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
- **Attempt files and the readable stream.** N9.
- **Session id.** N6. The ended row's continue command and the browser terminal work unchanged.
- **Usage and the spend cap.** N12.
- **Parallel maps.** Each item's attempt has its own reservation, private server and socket, so a
  map of four referees has four terminals. Admission is two-turn's, which admits parallel calls.
  Codex claims are serialized (N6).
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
| Environment: `env_unset`, Claude Code session names | Built (N11) | Missing | Missing; matters most here |
| Submitting the task | Built: initial prompt `[prompt]` (*Help*, *Live*) | Declared as `${PROMPT}` (`codex` built-in) | Missing: `-i` (*Help*) |
| End of the task turn | Built: end marker plus registry `idle` (N5); verified live (L1) | Missing: rollout rule (N5) | Missing; no trusted signal (N5) |
| Hold while a read-write client is attached | Built (N5; tmux `list-clients`); verified live (L1) | Missing | n/a |
| Session id | Built: `--session-id` pin, which names the transcript live, and the registry check (N6) | Missing: claim from the rollout (N6) | Missing; undocumented |
| Contract turn and correction | Built: two-turn launches 2 and 3, probed; resuming a TUI-made session verified (L1) | Built, probed; resuming a TUI-made session not established (L1-Codex) | Built, probed |
| Contract typed into the client instead | Missing: submit keys undeclared; the proxy's paste and one Enter worked | Declared `ENTER ENTER`, never run live; the proxy's single Enter worked | Missing |
| Reading the result | Built (`provider_result`) | Built | Built |
| Timeout | Built (N8) | Pieces built (two-turn deadline, adapter cleanup); wiring missing | Same as Codex |
| Ending the client | Built: hang-up and a start without a turn queue (N7) | Built in the adapter, unwired; `/exit` declared, unused | Same as Codex |
| Record of the task turn | Built: `session.jsonl`, `interactive-turn.json` (N9) | Missing | n/a |
| Usage of the task turn | Missing; possibly covered by the resumed launch's totals (L2) | Same | Unpriced |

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
- The end rules and the claim depend on each CLI's files and on Claude's process registry, and
  Claude Code updates itself (2.1.332 to 2.1.333 during this design). Stand-in fixtures pin
  today's shapes and do not catch a vendor change; a change shows as a call held to its timeout.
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
- The attach lines are also what the browser terminal runs (N10). A change to them is a change to
  an executed command, and a new CLI's interactive rows get the browser link as soon as they
  show the lines, so each must have the hold first.

## Not Established

Each item names the live check of the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks)
that settles it. L0, the registry probe and L1-Claude have run (*Live*); L1 settled the background
agent, the queued mid-turn line, the quiet window, the hold, the headless resume of a TUI-made
Claude session, and that a headless `claude -p` registers in the registry too. L1-Codex is
approved at its cap and has not run.

- **Claude, not shown in L1:**
  - an Esc interrupt of a running turn followed by typing (the key came after the turn's end, and
    the owner's vi-mode keys took the typed line as commands);
  - a compaction;
  - a message from another Claude session, to the TUI or to a headless call that registered;
  - an exact reconciliation of the contract launch's reported usage with the task turn's
    (`usage.json` stays `complete: false`).
- **Headless resume of a TUI-made Codex session** (L1-Codex): that `codex exec resume` continues
  a session made in a TUI and keeps its context.
- **Codex** (L1-Codex):
  - whether the TUI writes a rollout or only its thread-history database, and whether a
    rollout's first `UserMessage` follows the injected messages as in the local files;
  - whether `--no-daemon` keeps the agent and its tools in the pane's process group during a turn;
  - what background work does to the rollout rule after an end.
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
  - a parallel map with and without `:workspace`, and a Codex ambiguity;
  - the committed value, the program digest and `prompt.txt` equal to the headless run's;
  - `complete: false` and the cap's refusal on resume.
- **L1 per CLI**, before the capability matrix calls a CLI's row run against the real CLI. L0 and
  the registry probe have run.
