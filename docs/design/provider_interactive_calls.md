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
- Claude Code first, then Codex. `agy` stays headless until owner decision 3 is reversed; a client
  for it is drafted in [The `agy` Client](#the-agy-client-draft-for-owner-decision-3).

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
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -i ${PROMPT}` | Not built (tranche T5, owner decision 3). No `--settings`: a trust dialog is refused, not answered ([AG1](#ag1-the-launch-and-the-trust-dialog)). That `-i` submits the prompt is for L3 to show |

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

**`agy` runs headless until owner decision 3 is reversed.** Its calls run headless under `--chat`
(`interactive_unsupported_template`). The proxy's reader is not adopted: it reads protobuf field
numbers inferred from bytes, and its end rule, a finished reply with no tool call, is followed in
the local store by turns the session started itself
([The `agy` Client](#the-agy-client-draft-for-owner-decision-3), "What is known"). The client
drafted there takes the end of a turn from the status the CLI's own process reports to its
terminal, with the transcript and the conversation index as witnesses that can only keep the turn
open. L3 showed the index alone unsafe: another `agy` start rewrites its rows. The client is not
built before L3's remaining steps have shown that status truthful about background work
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
- **`agy`** has no interactive turn until tranche T5 is built, and its Gemini models are unpriced,
  so a capped run refuses them already. What T5 would record is in
  [AG8](#ag8-usage-and-the-spend-cap).

## The `agy` Client (Draft For Owner Decision 3)

**What this section is.** The design of an interactive task turn for a `:delivery :two-turn` call
bound to the built-in `agy`, drafted on 2026-12-02 at the owner's request. Nothing in it is
built. Its live check L3 has run in part: stage A, and stage B up to its first step, where one
answer was terminal for the end rule as first drafted, which took the conversation index as its
authority. The end rule below (AG3) is the revised one, and its own facts are for L3's remaining
steps. It is the contract of plan tranche
[T5](../plans/2026-11-30-interactive-provider-calls-plan.md#t5-agy-owner-decision-3-gated).
Whether T5 is built rests on owner decision 3 and on those steps, where a terminal answer stops
it. N1 to N12 apply to `agy` except where this section says otherwise; it states
only what differs. "As built" means the Claude client's code,
`orchestrator/workflow/evaluated/interactive_turns.py`, read at `4b4eafe02`.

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
- *Live*: L3's stage A and the first step of its stage B, run by hand on 2026-12-02 in scratch
  directories, with `agy` 1.5.21 for the first launch and 1.5.22 for the others (the CLI updated
  itself during the first). Its record is `.tmp/agy-interactive-l3-2026-12-02/` of the main
  checkout, untracked.
- *Read (review)*: what the independent review of this draft read on this machine and reported:
  the CLI's embedded changelog, its log lines, and scratch measurements with SQLite 3.46.
- *L3*: a fact only a live run can give. Each is listed under
  [What L3 has established, and what is left](#what-l3-has-established-and-what-is-left), with
  what follows from either answer.

The design agent started no `agy` process beyond `--version` and `--help`. L3's launches were
made under the plan's ledger rows.

**What the draft's own survey left in the owner's store.** The survey of 2026-12-02 opened each
of the 331 conversation databases with a `mode=ro` connection. That left 330 `-wal` files of 0
bytes and 330 `-shm` files of 32,768 bytes beside them, which a read-only connection cannot
remove. They are left in place. They are harmless: an empty write-ahead log is valid SQLite state,
and the CLI removes the pair the next time it closes that conversation. Deleting them by hand
could race a conversation that is being reopened at that moment. No database was modified. Since
then no file under `~/.gemini` has been opened with SQLite for this draft; the later counts come
from the JSON-lines transcripts.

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
  - The byte form of the sequence and of its values is not in the changelog. No run has
    recorded it: L3's watch did not capture the pane's output.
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
[What L3 has established, and what is left](#what-l3-has-established-and-what-is-left)).

- *The launch* (E1). `-i` with the row's flags submitted its argument without a key, and the TUI
  stayed at its prompt until `/exit`.
- *Before a prompt* (E2). TUIs started with no prompt, and TUIs stopped at the trust dialog,
  created no conversation, no index row and no lock.
- *The lock* (E3). The CLI's process held `presence/<id>.lock` of its conversation from about
  half a second before the prompt was stored until it exited, and `/proc/locks` named the same
  pid as the holder of an exclusive `flock`. The launch script used `exec`, so that process was
  the pane's own. `/fork` and subagents were not run.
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
- *Not run:* a headless resume, the hang-up, `/fork`, a subagent and a timer.

### AG1. The launch and the trust dialog

- **The row.** `INTERACTIVE_LAUNCH` gains
  `"agy": ("agy", "--model", "${model}", "--effort", "${effort}", "--dangerously-skip-permissions", "-i", "${PROMPT}")`.
  The flags are the headless template's, with `-i` in place of `-p` (*Read*). The task is the
  argument of `-i` and comes last, because `-p` takes the next argument whatever it looks like and
  `-i` may do the same. Model and effort come from the call's policy. Nothing is typed into the
  pane to submit the task: `-i` submitted its argument, with these flags (*Live*).
- **What the row does not carry.** No `--conversation`, since the conversation is new. No
  `--output-format`, a print-mode flag. No `--settings`.
- **Which calls.** The built-in `agy` only. `agy_metered` and `agy_plain` have no row, as
  Claude's twins have none. By the coordinator's ruling, an `agy` call with no `:timeout-sec`
  runs headless under `--chat`, with `interactive_no_timeout` on its console line: a rule that
  stalls (AG3) would otherwise hold such a call for ever.
- **Environment.** `prepare_interactive_invocation` already drops the template's `env_unset` for
  any interactive row (*Read*), so no Google key or cloud variable reaches the TUI, and it signs in
  with the subscription login. The adapter creates the pane with the attempt's environment
  (N11, *Measured*), so the command's first word stays `agy` and the fork step's
  `env PATH=…` prefix is not needed. A test pins the pane's `PATH`. The turn adds two variables
  to the TUI's environment and to no other launch: `AGY_CLI_OSC7501=on` and
  `AGY_CLI_OSC7501_MESSAGES=brief` (AG3).
- **The executor.** It selects an interactive row when it is given a session id (*Read*,
  `_interactive_command`). The turn passes the attempt's fresh UUID, as for Claude. The `agy` row
  has no `${SESSION_ID}`, so the id is not in the command.
- **The trust dialog is refused, never answered.** In a directory whose trust the CLI does not
  hold, the TUI shows its dialog and takes no prompt. From the client's start until a
  conversation is claimed (AG2), each poll looks at the pane for the dialog's text, by the fork
  step's `TRUST` condition. On sight the runtime ends the client, and the call runs its headless
  open-input task launch with `interactive_task_not_taken`; the console line names the directory
  and the remedy, which is to open `agy` there once and answer the dialog. Nothing was typed and
  no prompt was taken, so no work is lost or done twice.
  - Once a conversation is claimed, the pane is no longer searched for that text. The agent's
    own output can quote the sentence, and that must not end a turn that was taken.
  - If the dialog's text is not recognized, the start grace of N5 gives the same outcome after 60
    seconds: the screen only shortens the wait.
- **The runtime never writes the owner's settings, and never answers the dialog.**
  `trustedWorkspaces` is written by the CLI when a person answers. Answering from the runtime
  would add the directory to the owner's file for good.
- **Whether to pass trust for the session is the owner's to decide**
  ([Open decisions](#open-decisions-for-the-owner-or-the-coordinator), 2). A directory below a
  trusted one does not inherit its trust (*Live*). So a workflow that gives each item a new
  directory, as the referee panel does, shows the dialog in every `agy` item, and under the
  refusal above every such item runs headless. The other course is to add
  `--settings '{"trustedWorkspaces": ["<launch directory>"]}'` to the row, before `-i`, always
  or only for a directory that holds no `.agents/` or `.agent/`. It showed no dialog and left
  `settings.json` unchanged (*Live*). It is a trust decision the runtime makes for the directory
  the call names. The dialog stays refused on sight under every choice. The fork step refuses the
  same dialog and passes no setting
  ([D9](provider_call_fork_session.md#d9-agy-fork-through-the-tuis-fork-then-resume-the-fork));
  that is not changed here.

### AG2. Which conversation belongs to the call

No flag fixes a new conversation's id, so the runtime has to find it. It does so by the client's
own process, not by anything the agent writes:

- **Before the client starts,** the runtime lists the names in `<home>/conversations/`. `<home>`
  is `.gemini/antigravity-cli` under the client's `HOME`, never the orchestrator's own (N5).
- **The claim.** At each poll the runtime reads which files under `<home>/presence/` the CLI's
  own process holds open (`/proc/<pid>/fd`). The call's conversation `C` is the one id that is a
  canonical UUID, is held by that process, and whose `<C>.db` was not in the listing. Two such
  ids fail the attempt with `interactive_session_ambiguous` after the client is ended.
- **Which process.** In the built turn the CLI is the one child of the pane's `sh -c` wrapper,
  found by its parent pid (`client.json`'s `leader_pid`). The wrapper never replaces itself with
  the CLI: it stays to write the exit status. The process is never matched by its `exe` link,
  which changes when the CLI updates itself, and no other process of the pane's group is read, so
  a command the agent runs cannot offer a lock. In L3's first launches the script did replace
  itself with the CLI, so there the pane's own process was the CLI; the remaining hand launches
  keep a wrapper, as the adapter does.
- **Why this.** A lock file held open by the TUI's own process is the kernel's record of what
  that process has open. The agent can create files in the store, but it cannot make the TUI's
  process hold one. The claim needs no text comparison, so two items of a map with the same
  prompt in the same directory get their own conversations, and no run-wide lock is needed. The
  same read shows, at every later poll, whether the client is still on `C` (AG7). L3 showed the
  lock held from the conversation's creation to the exit, with the same pid in `/proc/locks`
  (*Live*); the lock after `/fork` and with a subagent is still for L3 (E3).
- **Subagents.** A subagent has a conversation of its own. Whether the CLI's process holds that
  conversation's lock as well is *L3* (E3). If it does, only a held conversation whose index row
  has `nesting_depth` 0 can be the claim, and a subagent's lock is neither a claim nor a switch.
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
  there (*Live*).
- **The exit line confirms the claim.** When the client is ended by `/exit` (AG6), the TUI prints
  the conversation it ended on. That id must equal `C`.
- **If L3 shows the lock unusable after `/fork` or with a subagent** (E3): the claim is N6's
  Codex claim, transposed. It is the one new conversation whose index row names the launch
  directory, whose `nesting_depth` is 0 and whose first `USER_INPUT` row contains `T1`,
  whitespace ignored. The content is not the prompt alone: it was `<USER_REQUEST>`, a newline,
  the prompt and 406 further characters (*Live*), so the comparison asks whether the prompt is
  contained, never whether the content begins with it or equals it. Claims of one run are
  serialized by a run-wide lock from the listing to the claim, and two matches fail
  `interactive_session_ambiguous`. A switch of conversation is then seen only at exit. It is built
  instead of the lock claim, not beside it.
- **Not used for the claim.** The database's protobuf. The input history, which did not record
  the `-i` prompt at all (*Live*).

### AG3. When the task turn has ended

The authority is the status the CLI's own process reports to its terminal. The first draft took
the conversation index, as Claude's rule takes the process registry. L3 showed that this cannot
stand: any other `agy` start rewrites a running conversation's row to idle and fully idle, and
nothing bounds how long that reading lasts (*Live*, E15). The status does not pass through a
store that other `agy` processes reconcile: the CLI writes it to its own terminal, so another
start's work cannot change what it says. It is not protected from a writer that aims at this
pane: any process of the owner's account can write the sequence to the pane's terminal (below).

**The rule.** Every half second the runtime reads the last status the CLI wrote, the new lines
of `C`'s transcript and `C`'s row of the index. The task turn has ended when all five hold, at
every poll for the quiet window of 3 seconds:

1. *The CLI reports that it is done.* The last status seen on the terminal is the done value:
   the one L3 records at the idle prompt after a finished turn, which must differ from the one
   it records while the agent asks a question (E17). Working, waiting for input, failed, a value
   on no list, no status seen yet and a status reader that has stopped all keep the turn open.
2. *The transcript ends on a reply.* Its last row is a `PLANNER_RESPONSE` row with status `DONE`
   and no tool call, and it follows the last `USER_INPUT` row. Or its last two rows are a
   `PLANNER_RESPONSE` whose only tool call is `finish` and that call's result row with status
   `DONE`: the owner's transcripts hold 114 turns that end so. A transcript that ends on any
   other tool row, a system row, an error row or the input itself keeps the turn open, and so
   does one that is missing.
3. *The index does not object.* `C`'s row reads `CASCADE_RUN_STATUS_IDLE` with `not_fully_idle`
   0. Every other value, a missing row, a NULL and a read that fails keep the turn open.
4. *The client is still on `C`* (AG7).
5. *No hold* (AG5).

Conditions 2 and 3 are witnesses. Each can only keep the turn open; neither can end it. L3's
trace shows why neither is an authority: the transcript ended on a reply for 57 seconds while a
background command was outstanding, and the index read idle and fully idle while a turn ran.

- *How the status is read.*
  - The CLI writes its status as a terminal control sequence, OSC 7501. In a terminal that does
    not answer its check, which a tmux pane does not, it writes it only when `AGY_CLI_OSC7501` is
    `on` (*Read*, changelog). The turn sets that variable, and `AGY_CLI_OSC7501_MESSAGES=brief`
    so that the sequence carries the status and no command or question text.
  - Right after the pane starts, the runtime pipes the pane's output (`tmux pipe-pane -O`) into
    a small filter of its own. The filter keeps nothing of the screen. For each OSC 7501 sequence
    it appends one line, the time and the sequence's value, to `interactive-status.jsonl` in the
    attempt's directory. A value longer than 256 bytes is recorded as too long and counts as
    unknown.
  - The runtime reads that file's complete lines. The last line is the status. At each poll it
    also asks tmux whether the pane is still piped (`#{pane_pipe}`); when it is not, the status is
    unknown from then on.
  - With tmux 3.4 and a scratch program in the pane (*Measured (scratch)*): the pipe carried an
    OSC 7501 sequence byte for byte, ended by BEL or by ST; a sequence written before the pipe
    was attached was not in it; an attached client's terminal received the pane's text and no
    7501 sequence; `#{pane_pipe}` read 1 while the filter ran and 0 once it had exited.
  - So output from before the pipe is not seen. That can only delay the first status, and a turn
    is never ended on a status that was not seen. A person who attaches sees nothing of the
    sequence.
  - The byte form of the values is not documented. L3 records them (E17), and the rule accepts
    the exact done value and no other.
  - The status file is in the attempt's directory, where the agent can append to it as it can
    write the other attempt files. That adds nothing to the limit below: the agent can write the
    sequence itself.
- *Why this is not the screen.* N5 rejects pane text as an authority because a screen depends on
  the theme, the window's size and what has scrolled. The status is none of that: it is a value
  the vendor writes for programs to read, on the same wire.
- *A stated limit: the status can be written by others.* Any process of the owner's account can
  write the sequence to the pane's terminal, the agent's own commands included, and a written
  done value is read as the CLI's. So a process can end the turn early. The runtime does not
  defend against it, by the coordinator's ruling: an agent that wants its turn over can end it
  anyway, by replying. The witnesses still have to agree, so a written done ends nothing while
  the transcript ends on a tool row or the index objects. What is left for L3 is the accidental
  case: whether ordinary tool output that holds the sequence, a `cat` of a raw terminal recording
  for one, passes through the TUI's rendering to the pane (E19). If it does, it is recorded and
  the coordinator rules before T5 is built.
- *Background work.* By the changelog the status stays working while the agent waits for
  background subagents or tasks, and until that work ends. That it does, for a background command
  and for a subagent, with the index rewritten by another start in the meantime, is *L3* (E18).
  If the status reads done while such work is outstanding, T5 is not built. Work that never ends,
  a recurring schedule for one, holds the call until its timeout (N8).
- *A timer the agent set* is a stated limit, by the coordinator's ruling: if the status and the
  index show the conversation as done and fully idle while a timer is pending, the call does not
  wait for the timer. L3 records what they show (E5). The ruling stands only if the pending
  timer leaves the contract launch alone. Print mode waits for background tasks, so a headless
  launch on that conversation might wait for the timer, or run the timer's turn inside the
  contract turn. L3 runs that case (E20):
  - If the headless launch neither waits nor runs the timer's turn, the limit stands as stated.
  - If it does either, the smallest rule that keeps the contract turn clean is a third witness:
    the turn stays open while its transcript holds a call of the `schedule` tool with no
    `SYSTEM_MESSAGE` row after it. A one-shot timer then holds the call until it has fired and
    its turn has ended; a recurring one holds it to the timeout. That rule is the coordinator's
    to adopt when the answer is in.
- *A daemon is not waited for.* By the changelog a daemon task, such as a development server the
  turn starts, does not count for the status. Whether it counts for the index's `not_fully_idle`
  is not known, and L3 records it (E21). If the index objects for as long as a daemon lives,
  condition 3 is dropped: it does not apply while the status reads done and the transcript ends
  on a reply, which is the only time it could matter, and the row is then only recorded. The rule
  then ends the turn with the daemon running. A task must not rely on such a server being alive
  for the contract turn (AG12 says what becomes of it).
- *Another `agy` start's reconciliation* can make condition 3 hold when it should not. It does
  not reach conditions 1 and 2. So a rewrite of the row only takes one witness away for a while.
- *A cancelled turn, and a failed one.* A person attached read-write holds the turn while they
  are attached. After an Esc, or after a turn that ended in an error, the transcript does not end
  on a reply, and the status may read failed: the call waits for a further message or its
  timeout. What the status and the row read after an Esc is *L3* (E13).
- *The agent asks a question.* The status then reads the waiting value, which is never taken
  for done, and the transcript ends on the call of the ask tool. The call waits for a person to
  answer in the terminal, or for its timeout, and says so (next item).
- *A stalled rule tells the operator.* A rule that cannot fire holds the call to its
  `:timeout-sec`, which every interactive `agy` call has (AG1). Each of these writes one line to
  `activity.txt` and one to the console, once for the turn:
  - no status has been seen 30 seconds after the claim;
  - the pane is no longer piped, so the status is unknown;
  - the status reads failed;
  - the status reads the waiting value: the agent asks a question;
  - done has stood for 30 seconds while a witness objects; the line names the witness.
- *A person typing a further message.* With the CLI's default, a message sent during a turn runs
  as a turn of its own when the current one ends. The status leaves done when it starts, and the
  rule waits for it. While the person stays attached the hold covers the gap, and after a detach
  the window must pass in full (AG5).
- *A turn that ends and starts again* without a person: a queued message, or a report from
  background work. The second is covered by condition 1, the status staying on working. The
  first is covered by the quiet window, whose size against the measured gap is *L3* (E7).
- *The hole the first review found in Claude's rule,* rows of a new turn after an apparent end,
  cannot open here in the same way: no row shape is read as an end. Condition 2 is a witness
  only. The rule can end a turn early only if the CLI itself reports done while the conversation
  still has work, and both witnesses fail to object at the same time.
- *How the transcript is read.* `transcript.jsonl`, the documented file, as complete lines from a
  byte cursor (`read_complete_lines`); only each row's `type`, `status` and whether it has
  `tool_calls` are used. The CLI rewrites the file when it compacts a conversation (*Read*, the
  vendor's changelog for 1.1.13), so a file that is shorter than the cursor, or whose inode
  changed, is read again from its start. Its rows appeared up to 3 seconds after their own times
  and about a second before the index followed (*Live*), so a turn's end is seen a few seconds
  late.
- *How the index is read.* One read-only connection for the turn: `file:<index>?mode=ro`, opened
  when the conversation is claimed and closed when the client has ended, with one `SELECT` by
  primary key at each poll and no transaction left open between polls.
  - *Why one connection.* In the review's measurement it gave a writer neither an error nor a
    delay, where a connection per read slowed the writer. L3's watch read the index this way
    through its launches, and the CLI logged no further lock error (*Live*).
  - *Its guard.* A held connection reads the file it opened. At every poll the runtime compares
    the device and inode of the index's path with those of the open file, and opens again on a
    difference or after any error. A read that cannot be made keeps the turn open.
  - *Never `immutable=1`,* which read a stale `IDLE` (*Measured (scratch)*). No conversation
    database is opened.
  - *What it leaves beside the index.* While the connection is open the CLI cannot remove the
    index's `-wal` and `-shm` files at its own close, so both stay through the turn. After the
    turn they remain until the CLI's next close. The runtime writes no row.
- *The whole rule is replayed before it is built.* Through every turn they run, L3's remaining
  steps record the status lines, the row and the transcript's rows with their times, twice a
  second. The rule, with its 3 seconds, is then run over each trace. If it would have fired
  before a turn's last step in any of them, T5 is not built (E6).
- *The screen is not part of the rule.* L3 saw the status line change with the turn and with a
  waiting task, but a person can leave text in the input box, and N5 rejects pane text as an
  authority for an end.

### AG4. Versions

- **No refusal by version string.** The CLI went from 1.5.20 to 1.5.21 within two days of the
  fork's live check, ran under 9 of 11 sessions from a binary it had already replaced, and
  updated itself to 1.5.22 at the first launch of L3 (*Live*). A check that runs the call
  headless on any version but the one L3 saw would switch the client off at the next update, and
  the only remedy would be another paid live check and a code change. Claude's client has no
  such check either.
- **The store's shape is checked instead, before anything starts.** The call runs interactive
  only if the index exists and its table has the columns the turn reads (`conversation_id`,
  `status`, `not_fully_idle`, `workspace_uris`, `nesting_depth`). Otherwise it runs headless with
  `interactive_store_unsupported`.
- **A release that stops reporting its status** needs no check of its own. No status is ever
  seen, the turn is held to its timeout, and the failure's message names the versions.
- **The version is recorded.** `agy --version`, run before the launch as the fork step runs it,
  goes into `interactive.json` (`agy_version`, `null` when unknown). It is the version of the
  binary that starts; that start may replace the binary for the next. A constant beside
  `AGY_FORK_VERIFIED` names the last version L3 checked, and the messages of a turn that failed
  on the status, the store or the screen name both.
- **What no check catches:** a release in which the CLI reports done while work is outstanding,
  as the changelog says an earlier release did. Both witnesses would then have to fail too.

### AG5. The hold

Unchanged and shared. The hold asks tmux whether a read-write client is attached to the attempt's
private server (`_Watch._held`, `list-clients -F '#{client_readonly} #{client_name}'`), writes its
two notices, reads a failed listing as held, and starts the quiet window again when it is released
(*Read*). None of it reads a CLI's store, so the `agy` turn uses it as it is.

### AG6. Ending the client

After the end rule, the runtime ends the TUI as a person would, by `/exit`, under the fork step's
conditions (*Measured (fork)*: its steps 6 and 7):

1. It checks once more that no read-write client is attached.
2. It waits up to 10 seconds for the fork step's *ready* screen: an empty input line and the
   status line.
3. It types `/exit` as literal keys, waits up to 5 seconds for the `/exit` screen the fork step
   accepts, and presses Enter.
4. It waits up to 30 seconds for the TUI to exit with status 0, then reads the last two rows of
   the dead pane: `Resume with -c (or command below):` and `agy --conversation=<id>`.
5. It runs the adapter's `hang_up` on the dead pane, whose cleanup gives the same proof of
   absence as for Claude (N7).

- *Verified afterwards:* the id of step 4 is a canonical UUID and equals `C`; the cleanup proved
  the client's process group empty and its server gone. An id other than `C` fails the attempt
  `interactive_session_switched` (AG7).
- *When a condition of steps 2 to 4 does not hold* (text left in the input box, a panel, a screen
  of a later release, no exit in time): nothing more is typed. The client is ended by `hang_up`,
  as Claude's is. The contract then resumes `C` on the lock claim alone, and
  `interactive-turn.json` records the exit as `hang_up`.
- *On a timeout, a signal or any failure* the client is ended by `hang_up` only. `/exit` is never
  typed on a path where the turn did not end by the rule.
- *Why `/exit` and not only the hang-up.* It is the CLI's own clean close of a store it writes
  through SQLite, and the fork's live check ran a headless launch on a conversation right after
  it. What the vendor does on the next open with a conversation whose process was killed is not
  established (the fork design lists it). The exit line is also the TUI's own statement of the
  conversation it ended on. After a model turn `/exit` exited 0 and printed the pair naming the
  conversation (*Live*). That a hang-up at an idle prompt is as clean is *L3* (E9).
- *Why typing is acceptable here.* N7 avoids a typed close because it needs a key grammar. For
  `agy` that grammar exists, with its refusals, in the fork step, and was run against the real
  TUI. It is used only after the turn has ended and with nobody attached to type.
- *The pane's size.* The exit's screens are read at the size the pane has. In a pane of 80 by
  24, the adapter's size, they met the fork step's conditions on 1.5.21 and on 1.5.22 (*Live*),
  so the window is not resized.
- *What the typed `/exit` leaves.* The CLI records it in the owner's input history: one line of
  `history.jsonl` for each interactive call (*Live*).
- *The typing goes around the adapter.* The client was started without a turn queue, so the
  adapter's `offer` and `offer_close` refuse (N7). The exit step types with its own `send-keys`
  on the attempt's socket, as the fork step does. Nothing else in the turn types.
- *The bounds* count against the call's deadline, as the hang-up's do.

### AG7. The contract turn

- **It runs headless on `C`,** by two-turn's `resume_command` (`--conversation C`), after the
  client has ended, so two processes never write one conversation (N2). The executor's existing
  check fails a launch whose stream names another conversation. That a headless launch continues
  a conversation whose last turn ran in the TUI is *L3* (E10).
- **What is checked about the id:** it is a canonical UUID; `<C>.db` exists and was not in the
  listing; the client's process held its lock at the last poll before the end; the exit line names
  it, when `/exit` was typed.
- **`/fork`, `/resume` or a new conversation inside the TUI.** The client's process then holds
  another top-level conversation's lock. Once no read-write client is attached, the runtime ends the client
  by `hang_up` and fails the attempt `interactive_session_switched`; `C` is not resumed. A poll
  that finds no lock held by a live client keeps the turn open and decides nothing. This is
  Claude's rule (N6), read from the lock instead of the registry.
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
- The task turn's tokens are in the transcript's `PLANNER_RESPONSE` rows. Whether they equal what
  a stream reports for the same steps is *L3* (E12). T5 records the models and does not meter.
- Under `--max-cost-usd` the call does not run interactive (`interactive_capped_run`), and a
  Gemini model is refused by the cap as unpriced before that.

### AG9. Records

| File | For `agy` |
| --- | --- |
| `interactive.json` | As N9, with `"cli": "agy"` and `"agy_version"`. No `session_id`: it is not known before the client starts |
| `session.jsonl` | A byte copy, mode 0600, of `transcript_full.jsonl` as it stands when the client has ended; `transcript.jsonl` when only that exists; no file when neither does. Never the database: it can be tens of megabytes (the largest here is 63 MB), it is protobuf, and a byte copy of a SQLite file with a WAL is not a consistent copy. The largest local transcript is 9.3 MB, the median 29 kB |
| `interactive-status.jsonl` | Appended by the status filter while the client lives: one line for each status the CLI wrote to its terminal, with its time and its value. With `AGY_CLI_OSC7501_MESSAGES=brief` the value holds no command or question text. The filter writes nothing else of the pane's output |
| `interactive-turn.json` | `session_id` (`C`, or `null`), `ended` (N9's values), `typed` (the `USER_INPUT` rows with `source` `USER_EXPLICIT` after the first), `peer` 0, `models` (the `model` of the `PLANNER_RESPONSE` rows), `status` (the last terminal status seen), `index` (the last `status` and `not_fully_idle` the poll saw), `exit` (`typed` or `hang_up`) and `agy_version`. It has no `registry` |
| `activity.txt`, `stdout.txt`, `stderr.txt`, `usage.json`, `prompt.txt`, `result.json` | As N9 |

The conversation stays in the owner's store, as every headless `agy` call's does.
`agy conversations clean <id>` removes it and leaves its `brain/<id>/` directory (*Live*). The
command must always be given an id: with no id it matches every conversation.

### AG10. Features that exist

- **`:fork-session` on an `agy` call: out.** Under `--chat` such a call keeps its fork step and
  its headless launches. An interactive task turn on a fork would need a second launch shape
  (`--conversation F -i T1`, not verified), a "taken" rule for a conversation that already has
  history, and two TUI sessions in one attempt. Its console line reads
  `headless [interactive_fork_session]`. Today it reads `interactive_unsupported_template`, whose
  sentence would be untrue once the template has a client.
- **`:continue-session`** never reaches the turn: with two-turn delivery it is refused at compile
  time.
- **A `:parallel` map with `:workspace` per item.** Each item has its own reservation, server and
  socket (N11). Each client's claim is its own process's lock, so items need no lock between them
  and cannot take each other's conversation, in one directory or in several. Trust is per
  directory: an item whose directory shows the dialog runs headless, and the others are not
  affected.
- **The Chat tab** needs no change. A live row is an attempt with `interactive.json` and no
  `messages/`, whatever its CLI. An ended row's continue command is `INTERACTIVE_CONTINUE`'s `agy`
  row, read from the head of `stdout.txt`, where the contract launch names `C`.
- **The browser link of tranche T2** attaches to the pane that `interactive.json`'s reservation
  names, so it serves an `agy` pane as it serves Claude's, and its client holds the turn.
- **Open input.** A two-turn `agy` call opens its task launch's input today. Under `--chat` with
  T5 the task turn is the TUI, and every fallback returns to that open-input launch.
  `orchestrator message` refuses an interactive row (N10).

### AG11. What is shared and what is per CLI

- **Shared, unchanged:** the refusals before a start, the reservation and the adapter's start
  without a turn queue, `interactive.json`, the console line, the live-call registration, the
  deadline, the hold, `hang_up` and its proof, the writing of the records, and the readers (Chat
  tab, `report`, `resume`'s refusal).
- **Per CLI today,** inside `task_turn`, `_Watch`, `_record`, `_failed_start` and
  `_abandon_start`: the Claude transcript and registry reads. Putting them behind one small
  object per CLI is a refactor of Claude's path with no change in behaviour and with Claude's
  tests unchanged. It is a task of its own, landed before the Codex client and before this one,
  and it is not part of T5. The plan names it as T5's prerequisite and says what T5 needs from
  it.
- **New for `agy`:** the row; the shape check; `orchestrator/providers/native_store_agy.py`
  (the home from the client's environment, the status filter and its reader, the index row, the
  lock the CLI's process holds, the transcript's facts), beside `native_store_claude.py`; the two
  environment variables and the `pipe-pane` of AG3; the exit of AG6.
- **Shared with the fork step, by import from `orchestrator/providers/agy_fork.py`:**
  - the screen conditions as they are: `TRUST`, `_rows`, `_Look`, and `_Screen`'s `guard`,
    `ready`, `exit_typed`, `exited` and `pair`, with `Bounds`; and `_version`, which runs
    `agy --version`;
  - the pane's reading and typing. `look`, `wait`, `type_literal` and `press_enter` are methods of
    `_Tui` today, tied to its own reservation. They move into one small class of the same module
    that takes a socket, a pane target and a function giving the pane's process status. `_Tui`
    passes its backend's `pane_process_status`; the turn passes the adapter's
    `probe_process_status`, through which a T1 pane's status comes;
  - steps 6 and 7 of `_dialogue` become one function that both callers use.

  No new module holds screen code, and there is no base class. The fork step's tests and real
  screen fixtures pass unchanged.

### AG12. What must not regress

- **P1.** The client's process group and its tmux server are in the run's live calls from the
  start through the exit and the hang-up, as built. The exit's waits poll the same cancellation:
  a first signal stops the typing and hangs the client up; a third kills the group and the
  server. The status filter is a child of the tmux server and ends with it.
- **A background command is outside the pane's process group** (*Live*): the CLI starts it in a
  session of its own. Two things follow.
  - *What the call waits for* is decided by the CLI's status (AG3), not by the process group: a
    background command or subagent holds the turn while the status says working; a daemon does
    not.
  - *What the hang-up reaches.* The hang-up and its proof cover the pane's group only. A command
    that is still running when the client is ended, a daemon after a normal end or any background
    command after a timeout or a signal, is not signalled and is not in the proof. It carries the
    attempt's result locator, so P2 finds it: `resume` and `invalidate` refuse while it lives,
    and name its pid. This is the limit a headless call has. The runtime does not hunt for such
    processes at the end of the turn.
- **P2.** After a SIGKILL of the run the client and its server live on with the result locator,
  and `resume` and `invalidate` refuse with the attach and `kill-server` lines from
  `interactive.json`, as built. The conversation the orphan made is named by no record;
  `agy conversations list` shows it.
- **P3.** Unchanged.
- **Environment.** As N11; the test sets every name of `AGY_ENV_UNSET` in the parent and finds
  none in the TUI's environment. The two status variables are set for the TUI only.
- **What every start of the CLI does** (*Live*), the TUI's as a headless launch's: it may run the
  CLI's updater, which replaces the binary for later launches; it rotates the CLI's logs, which
  removed 11 of the owner's older log files; it moves the `cli.log` link; it reconciles the
  index, which rewrites the rows of conversations other processes are running; and it removes
  `-wal` and `-shm` files left beside closed databases. None of this is new with the interactive
  turn, and none of it is the runtime's writing.
- **The owner's files.** The runtime writes none of them: not `settings.json`, not a hook file,
  not a row of any database. Two things it causes are written by the CLI: the line the typed
  `/exit` adds to the input history (AG6), and the index's `-wal` and `-shm` files that a reader
  keeps in place (AG3).
- **A run without `--chat`** is byte-identical, and so is one whose `agy` calls fall back.

### What L3 has established, and what is left

The stages are those of the plan's
[L3](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks). Stage A and the
first step of stage B have run (*Live*). Stage B's remaining steps, R1 to R7, are run by hand
before any code; stage C runs the built turn.

**Answered.**

| # | Fact | Answer | What the design does with it |
| --- | --- | --- | --- |
| E1 | `-i` with the row's flags submits its argument, and the TUI stays at its prompt | Holds | AG1's row stands |
| E2 | A TUI given no prompt, or stopped at the trust dialog, creates no conversation, no index row and no lock | Holds | A claim means a prompt was given; "taken" still asks for the `USER_INPUT` row (AG2) |
| E3, in part | The CLI's process holds its conversation's lock from its creation to the exit, and `/proc/locks` names the same pid | Holds | The lock claim (AG2) |
| E4 | The index row appears within seconds, is off `IDLE` while a turn runs and `IDLE` after | Holds, but for E15. `last_user_input_step_index` stayed -1 | "Taken" reads the transcript, not that column (AG2) |
| E5, in part | With a background command outstanding the row is not fully idle, and it leaves `IDLE` when the report starts a turn | Holds: `not_fully_idle` 1 for 57 s, then running | The index is a witness (AG3) |
| E8 | The TUI's tools and background commands stay in the pane's process group | Does not hold for a background command | A stated limit (AG12) |
| E9, in part | `/exit` under the fork step's conditions, in a pane of 80 by 24, exits 0 and prints the pair after a model turn | Holds, on 1.5.21 and 1.5.22 | AG6 stands; no resize |
| E11 | Trust: inherited by a subdirectory; shown where never trusted; passed for the session without a write | Not inherited. Shown. The session-only setting shows no dialog and leaves `settings.json` unchanged | Open decision 2 |
| E12, in part | `transcript_full.jsonl` holds the turn's rows once the client has exited | Holds | AG9 stands |
| E14 | The index's reader does not disturb the CLI | Holds for the launches run: no further `database is locked` line | AG3's held connection stands |
| E15 | Another `agy` start does not change a running conversation's row to idle | **Does not hold** | The index is not the authority; AG3 is revised |
| E16 | `workspace_uris` is the launch directory; the first `USER_INPUT` content against the prompt | The launch directory. The content contains the prompt and does not begin with it | AG2's last check and its fallback claim |

**Left.** An answer that stops T5 is called terminal: E6, E10, E17 and E18 can give one. E19,
E20 and E21 each end in a ruling or in a response the design already names.

| # | Fact | Step | If it holds | If it does not |
| --- | --- | --- | --- | --- |
| E3, the rest | After `/fork` the CLI's process holds the fork's lock and the exit pair names the fork. Whether it also holds the lock of a subagent's conversation | R6, R4 | The lock claim and the live switch check; with a subagent's lock held too, both read only rows of depth 0 | The claim by directory and contained text (AG2), built instead |
| E5, the rest | Recorded for a subagent: the rows of the conversation and of its child. Recorded for a timer: the status and the row while it is pending and when it fires | R4, R6 | The witness of AG3 is described from them | A timer that reads done and fully idle is the stated limit of AG3, not a terminal answer; E20 says whether the limit can stand |
| E6 | The whole rule of AG3, with its 3 seconds, replayed over the traces of R1 (with R2's rewrite), R4, R6 and R6b, never fires before a turn's last step, a timer's turn apart | R1, R2, R4, R6, R6b; again in C | AG3 stands | T5 stops |
| E7 | The gap between a turn's end and the start of a queued message's turn is under the quiet window | C | The window stays 3 seconds | The window is raised above the measured gap, by a ruling |
| E9, the rest | A hang-up at an idle prompt leaves the conversation as `/exit` does: a later headless turn on it behaves the same. Which step of the hang-up ends the client | R4, R5 | AG6's fallback stands | The fallback fails the attempt `interactive_client_exited` instead of resuming |
| E10 | A headless `--conversation C` launch after a TUI turn names `C` in its stream and knows a word given only in the task turn, after `/exit` and after a hang-up | R3, R5; again in C | AG7 stands | After `/exit`: T5 stops, and owner decision 1 is reopened. After a hang-up only: as E9 |
| E12, the rest | The token fields of the transcript's rows for a headless turn equal that turn's stream usage | R3 | A later tranche may meter from the copy | Recorded; nothing in T5 depends on it |
| E13 | After an Esc on a running turn: the status, the row's statuses, and whether a reply follows the input | C | Recorded in AG3 | Stated as not shown |
| E17 | With `AGY_CLI_OSC7501=on` and `AGY_CLI_OSC7501_MESSAGES=brief` in its environment, the TUI in a tmux pane writes its status as OSC 7501 sequences that `pipe-pane -O` carries. Their byte form. The values seen while a turn runs, at the idle prompt after a finished turn (the done value) and while the agent asks a question; the last two differ | R1, R7 | AG3's reader is written to those bytes, and done is the value of the idle prompt | T5 stops. With no status written, or with one value for a finished turn and for a question, the remaining route is the vendor's `Stop` hook (open decision 6) |
| E18 | The status is never done while a turn runs, nor while a background command or a subagent of the turn is outstanding, also while another `agy` start has rewritten the index row to idle; it is done once nothing is outstanding; and it leaves done when the session starts a turn | R1, R2, R4 | AG3 stands | T5 stops, as E17 |
| E19 | Ordinary tool output that holds a 7501 sequence, a `cat` of a raw terminal recording, does not pass through the TUI's rendering to the pane | R1 | Nothing to add to AG3's stated limit | Recorded, and the coordinator rules before T5 is built. A process that writes to the terminal on purpose is the stated limit either way |
| E20 | A one-shot timer still pending when the client is ended by `/exit` does not hold the headless launch that follows on that conversation, and does not run its turn inside it | R6b, R6c | The timer is the stated limit of AG3 | The coordinator rules on AG3's third witness: the turn stays open while a `schedule` call has no `SYSTEM_MESSAGE` row after it |
| E21 | With a daemon task running and nothing else outstanding: the status reads done, and the index row reads fully idle | R6 | AG3 stands | If the status does not read done, a turn that starts a daemon is held to its timeout, and that is stated. If only the index objects, condition 3 is dropped (AG3) |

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
  - It is the route to check if E17 or E18 fails, by the `--add-dir` variant first (open
    decision 6).
- **The lock** shows which conversation the process has open, not whether a turn runs. It stays
  what it is: the claim and the switch check.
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
- **Ctrl+D in place of `/exit`.** It is documented and is one key, but it has not been run here;
  `/exit` has.
- **`agy acp`:** no TUI to attach to (Rejected Alternatives, above).
- **Fork plus interactive** (AG10).

### What these choices make harder later

- *The terminal status as the end signal.* The rule depends on an environment variable and on a
  byte form the vendor has not documented. A release that changes either holds every `agy` call
  under `--chat` to its timeout, with a message naming the versions, until L3's status steps are
  run again. One that reports done too early, as an earlier release did, is caught only if a
  witness objects.
- *A status anyone can write.* A process of the owner's account that writes the done value to
  the pane ends the turn once the witnesses agree. Nothing in a record tells a written value from
  the CLI's.
- *Three things read for one decision.* The status, the transcript and the index can each stall
  a call when the vendor changes it. The lines of AG3 say which one objected, and
  `interactive-turn.json` records the last value of each.
- *No `agy` terminal without a timeout.* An author who leaves `:timeout-sec` off an `agy` call
  gets it headless under `--chat`, with a reason, and has to learn why.
- *One more attempt file and one more process.* `interactive-status.jsonl` and the filter that
  writes it exist for every interactive `agy` attempt.
- *One held connection to the index.* Its safety rests on the inode comparison: a reader that
  missed a replaced index would go on reading a frozen row. A test must keep that guard.
- *The lock claim.* It reads `/proc`, so it is Linux only, and it rests on the CLI's undocumented
  `presence` directory. A CLI that stops holding those files makes every call "not taken" after
  the start grace.
- *Typing `/exit`.* The interactive turn now depends on the fork step's screens. A change to
  those predicates for the fork must be checked against the turn, and the reverse. Each call adds
  a line to the owner's input history.
- *The shape check instead of a version check.* A release that keeps the columns and changes what
  they mean runs unnoticed until someone reads a wrongly ended turn's record.
- *Background commands outside the pane's group.* A daemon the task starts outlives the call and
  blocks a later `resume` of the run until someone stops it.
- *Fork out of scope.* An author who wants to steer an `agy` call that forks a session cannot,
  and adding it later means the second launch shape and its own live check.
- *The per-CLI seam.* It is a task of its own that both clients wait for. Its questions are drawn
  from Claude's code and from two designs, so the first client built on it may still have to
  widen it.
- *No metering of the task turn.* A run with an interactive `agy` attempt cannot be resumed under
  a cap, and for `agy` no later answer of L2 lifts that: only a reader of the transcript's token
  fields would.

### Open decisions for the owner or the coordinator

1. **Whether T5 is built** is decision 3, which the coordinator records. This draft assumes that
   it is built only if L3's remaining hand steps give no terminal answer.
2. **The trust dialog, for the owner.** Trust is not inherited by a subdirectory (*Live*), so
   every `agy` item of the referee panel, each in a directory made for the run, would show the
   dialog.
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
   - *Recommended: (b′).* It serves the referee panel, whose directories are new and empty of
     both, and it leaves the question with the owner wherever trust would load something.
3. **Versions:** the shape check with the version recorded, or a refusal on any version L3 did
   not see. *Recommended: the shape check* (AG4). The CLI updated itself twice in three days.
4. **`agy_metered`:** no row, as for Claude's twins, or a second row. *Recommended: no row.* The
   plain `agy` name is already launched through its metered twin when headless.
5. **L3's ceiling.** The frozen price table has no Gemini row, so the caps are in launches, model
   turns and tokens, as the fork's live check was. A dollar ceiling needs a price the coordinator
   names.
6. **If the status fails L3** (E17 or E18): stop, or check the `Stop` hook. The variant to check
   first is the one that writes nothing of the owner's: `--add-dir` with a directory the attempt
   owns, holding `.agents/hooks.json`, trusted for the session ("Not chosen"). If that does not
   load, the hook needs a file or a plugin the owner installs once. Either needs its own live
   check. *Recommended: decide it only then,* with what R1 and R7 showed.

### Spec passages T5 changes

The implementer changes these with the code; this draft changes none.

- [Providers](../../specs/providers.md#interactive-task-turns-run---chat): "Which calls" (the
  `agy` row; that the `agy` turn is Linux only, since it reads `/proc`; a two-turn `agy` call no
  longer always keeps its open-input task launch; the fork call's line and code); the reasons
  list (`interactive_store_unsupported`, `interactive_fork_session`, `interactive_no_timeout`,
  and the trust dialog under `interactive_task_not_taken`); "The task
  turn" (the `agy` command, the two status variables, no pinned id, the claim); "The end rule"
  (the terminal status, the transcript and the index row; the lines a stalled rule writes; the
  stated limit that the status can be written by any process of the account); "Ending the
  client" (`/exit`, its fallback, what is verified); "Failures"; "Usage"; "Verified".
- The same file's [open-input section](../../specs/providers.md#open-input-calls-run---chat)
  (the sentence on a two-turn `agy` call's task launch) and its
  [agy fork](../../specs/providers.md#agy-fork) paragraphs that quote the fork call's console
  line.
- [CLI](../../specs/cli.md): `--chat`'s reasons and failure codes.
- [State](../../specs/state.md#attempt-directories): `interactive.json`'s `agy_version`,
  `interactive-status.jsonl`, `session.jsonl`'s source for `agy`, and the `agy` keys of
  `interactive-turn.json`.
- [Security](../../specs/security.md): the runtime types `/exit` into the client, which adds a
  line to the owner's input history; it pipes the pane's output through a filter that keeps the
  status only; it reads the conversation index and the process table; the conversation stays in
  the owner's store; a background command the agent starts is outside the client's process group;
  and, if the owner chooses it, the session-only trust setting.
- The capability matrix row, the drafting guide (the trust remedy) and the monitoring guide.

## Per CLI: What Is Built And What Is Missing

This table's `agy` column is the state before the draft above and is unchanged by it; where the
two differ about what `agy` would need, the draft holds.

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
- **`agy`** (L3, only if the owner selects tranche T5): every fact marked *L3* in
  [The `agy` Client](#the-agy-client-draft-for-owner-decision-3), listed with what follows from
  each answer under
  [What L3 has established, and what is left](#what-l3-has-established-and-what-is-left). A vendor
  hook exists in the
  documentation (`Stop`, with `fullyIdle`); it is not used, for the reasons given there.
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
3. **`agy`:** stay headless under `--chat`, or build the client drafted in
   [The `agy` Client](#the-agy-client-draft-for-owner-decision-3) (plan tranche T5). *Recommended:
   stay headless until stages A and B of L3 have run, and build T5 only if they show the
   conversation index truthful about a turn that is running and about background work.*
   **Decided 2026-12-02.** Shown that this draft was under way, the owner said "once the designs
   are complete kick off planning and execution". The coordinator reads that as the recommendation
   taken: stages A and B of L3 run first, and T5 is built only if neither gives a terminal answer
   (plan [ledger](../plans/2026-11-30-interactive-provider-calls-plan.md#ledger)). The draft
   reads no protobuf, but the index's columns and the lock files it relies on are undocumented. In
   the discussion workflow `agy` is the drafter, whose output the reviewers read anyway, so
   waiting costs little.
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
