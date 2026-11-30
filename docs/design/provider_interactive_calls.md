# Interactive Provider Calls

**What this page is.** The design for running a provider call's task turn in the provider's own
interactive client, in a terminal a person can attach to and type into while the agent works,
with the workflow still receiving its typed result. The output contract is a second turn of the
same session, which the runtime sends after the client has finished the task turn. It applies to
`:delivery :two-turn` calls of a run started with `--chat`. It is the "terminal-backed launch
mode" that the [Chat tab design](dashboard_chat.md#not-chosen) left as option (c) and as a
separate design.

**Status.** `Designed` on 2026-11-30 from the owner's requests of that day; not reviewed and not
built. The [plan](../plans/2026-11-30-interactive-provider-calls-plan.md) orders the
prerequisites and holds the ledger, the live checks and the owner's decisions. Until a tranche
lands, every call is headless, and [two-turn delivery](provider_two_turn_contract_delivery.md)
([Providers](../../specs/providers.md#two-turn-contract-delivery)) is what an author uses. This
page is not copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts N1 to N12 below. It consumes, without
changing what they promise: two-turn delivery's launch sequence, crash rule and usage merge (D3
to D6 of its design); the interactive tmux adapter and its durable reservation
(`orchestrator/providers/interactive_terminal.py`, `_interactive_terminal_lifecycle.py`); the
native-store readers (`orchestrator/providers/native_store.py`); process ownership, the readable
stream and metering by default of [run visibility](run_operator_visibility.md) (P1 to P3, V1 to
V3, M1 to M3); and open input, the Chat tab and the browser terminal of the
[Chat design](dashboard_chat.md) (I1, A1 to A5, X1 to X10). Each contract that changes specified
behavior names its spec under [Spec Impact](#spec-impact); the spec edit lands with the code.

**How statements are grounded.** Code statements name a file and a symbol, read at `8982d01b`.
*Help* marks a statement taken from `--help` of the installed CLIs (`claude` 2.1.332,
`codex-cli` 0.172.0, `agy` 1.5.20). *Store* marks a statement read on this machine from session
files these CLI versions wrote in the owner's earlier sessions: key names and counts only, by
scripts that print no content, run with the repository's own reader where one exists. *Proxy*
marks evidence from the agent web UI proxy, which drove the TUIs of the same three versions in
tmux and was removed from this repository at `8a940a1d` (read at `8a940a1d~1`). *Measured* marks
a check run here with tmux 3.4 and no provider. No provider CLI was launched for this design
beyond `--help` and `--version`, and nothing was spent. What none of these shows is under
[Not Established](#not-established), and no contract assumes it.

## The Answer In Short

**What happened to "interactive mode plus two turns, one just for output".** It was designed
once, as [phased delivery](workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration)
(`:delivery :phased`): one interactive client, the task as the first turn, the contract as the
second. It is built, but it cannot serve these workflows. Only the built-in `codex` template
declares the client it needs (`codex_provider(..., interactive_session=True)`,
`orchestrator/providers/registry.py`), and the three templates the owner binds do not. It queues
the contract turn into the client the moment the client starts, and a Claude message written
during a running turn joins that turn (Chat gates G1a and G1b), so the contract would reach the
model in the middle of the task. It has no end-of-turn signal of its own: its submit door ends
only the contract turn. It writes no usage and no readable stream, refuses parallel workers, and
has never run against a real CLI at 2.39 or later. When the owner asked on 2026-11-29 for the
contract turn on the three templates, [two-turn delivery](provider_two_turn_contract_delivery.md)
was built without a client: every turn is a headless launch that resumes the call's session. That
design rejected interactive transports for Claude and `agy`, since nothing in that request needed
a live client. The Chat tab then recorded that no live call has a TUI (option (c)).

**What interactive mode will be.**

- In a run started with `--chat`, a `:delivery :two-turn` call bound to a supported built-in
  runs its task turn in the CLI's own TUI, inside a private tmux server owned by the attempt. A
  person attaches with one `tmux` command to watch or type.
- When the session's own store shows that the task turn has ended and the session is idle, the
  runtime ends the client. It then sends the contract, and if the result does not validate one
  correction, as two-turn's existing headless launches that resume the same session.
- The program, its digests, the effect, the memo and the typed result are those of the same call
  run headless.
- Claude Code first, then Codex. `agy` stays headless: its only known end-of-turn signal is an
  undocumented protobuf in a SQLite file.

**Whether the coordinator's reading holds.**

- *It holds* that interactive mode is the provider's own interactive client in tmux, that a
  person can attach and type, and that the workflow still gets its typed result.
- *It needs one correction.* The client lives for the task turn, not for the whole call. The
  second turn is in the same session but not typed into the same client. Typing it would need a
  key grammar per CLI that only a removed tool exercised. It would need an end-of-turn signal for
  every turn, and metering from session files for every turn. It would also race a person typing
  in the same input box. Resuming the session headless reuses launches that were probed against
  all three CLIs. Typing the contract into the client is kept as an owner choice
  ([Owner Decisions](#owner-decisions), 1).

## What Exists Today

| Fact | Where |
| --- | --- |
| The adapter runs one interactive client in a private tmux server per attempt (socket `/tmp/orc-peer-<token>/tmux.sock`, mode 0700, owner uid), started with the attempt's environment and `-f /dev/null`. The pane runs a helper that records the client's pid, process group and start time in `client.json`, then execs the CLI. The adapter offers text by `load-buffer`/`paste-buffer -p` plus declared keys, and ends the client by a typed close text and natural exit (`join`) or by `abort` (SIGTERM, 0.2 s, SIGKILL, `kill-server`). Its backend "never reads or interprets pane text" | `InteractiveTerminalTurnQueueAdapter`, `_TmuxInteractiveTerminalBackend`, `lifecycle._pane`, `stop_group` |
| The adapter only knows that the process is alive or has exited (`pane_process_status`). It has no notion of a turn | same |
| Phased delivery starts the client with the task as the `${PROMPT}` argument, pastes the contract turn at once, and learns that the contract turn is done when the agent runs `orchestrator provider-materialization-submit` | `PhasedProviderAttemptCoordinator`, `provider_phased_delivery/coordinator.py`; `EvaluatedPhasedBindings._compose` |
| Only the built-in `codex` template declares `interactive_session_support`: `codex --model ${model} --config model_reasoning_effort=${reasoning_effort} --dangerously-bypass-approvals-and-sandbox ${PROMPT}`, submit keys `ENTER ENTER`, close text `/exit` | `registry.py` (`codex_provider`) |
| `prepare_interactive_invocation` builds the client's environment without the template's `env_unset`, the rule that keeps `agy` from seeing the parent's Google credentials. No built-in `agy` template declares a client today, so nothing leaks yet | `executor.py` (`prepare_interactive_invocation` passes `secrets_context.child_env`; only `_build_process_environment` applies `env_unset`) |
| Two-turn delivery: launch 1 is `fresh_command` with the task slice `T1`; launches 2 and 3 are `resume_command` with the session id launch 1 printed, carrying the contract slice `T2` and then the correction. There is one deadline, the streams are appended, and `usage.json` is merged (Claude and Codex `last`, `agy` `sum`). It was probed on the three CLIs on 2026-11-30 | `launch_two_turn`, `_timed_launch`, `workflow/evaluated/providers.py` |
| `--chat` belongs to the invocation and is not stored. It opens the input of plain `claude_unrestricted_workspace` calls. Two-turn calls ignore it (`launch_two_turn` takes no `chat`) | `specs/providers.md` "Open-input calls"; `effect_execution._dispatch_provider` |
| P2: `resume` and `invalidate` refuse beside a live process whose environment carries the attempt's result locator (`ORCHESTRATOR_OUTPUT_BUNDLE_PATH`). Phased attempts and agent turns are exempt and clean up themselves | `resume_prefix.refuse_live_attempts`, `RESUME_EXEMPT`, `attempt_processes.py` |
| The native-store readers find a Claude session file by id under `<CLAUDE_CONFIG_DIR or ~/.claude>/projects/*/<id>.jsonl`, and a Codex rollout under `<CODEX_HOME or ~/.codex>/sessions/**`. They prove an agent turn complete by strict lineage rules | `native_store._Claude`, `_Codex` |
| The browser terminal drops the variables of a surrounding Claude Code session (`CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT`, `CLAUDE_CODE_*`) before tmux | `ttyd_env`, `SESSION_UNSET`, `orchestrator/dashboard/terminal.py` |

**What the CLIs and their stores show.**

- *Help.* Claude Code starts interactive by default, and `[prompt]` is its initial prompt.
  `--model`, `--effort`, `--permission-mode` and `--session-id <uuid>` are general options, not
  print-only. The help says the workspace trust dialog is skipped only in `-p` mode. `--bg` and
  `claude attach` run a background session that Claude Code itself owns.
- *Help.* `codex [OPTIONS] [PROMPT]` starts the TUI with an initial prompt. `--no-daemon`: "Run
  without the shared background server, even if it is already running". `--skip-git-repo-check`
  appears only under `codex exec`, and there is no flag that fixes a session id.
- *Help.* `agy -i/--prompt-interactive`: "Run an initial prompt interactively and continue the
  session". `--settings` takes "Settings for this session only, never saved".
- *Store*, Claude, 20 interactive transcripts (`entrypoint` `cli`, version 2.1.332):
  - Of 3,937 submitted prompts, 3,527 turns end in a `system` row with subtype `turn_duration`.
    407 prompts arrived before the previous turn had ended.
  - The row before a `turn_duration` is an assistant row with `stop_reason` `end_turn` in 3,836
    cases. Some `turn_duration` rows carry `pendingBackgroundAgentCount`.
  - An interrupted turn (11 cases) has no `turn_duration` row: the user row
    `[Request interrupted …` is its end.
  - There are 1,491 `<task-notification>` user rows, which are turns a background task started,
    and 1,043 `isMeta` user rows.
  - The 40 print-mode transcripts (`sdk-cli`) have no `turn_duration` rows.
- *Store*, Claude usage: assistant rows that share a `message.id` carry equal `message.usage`
  (13,815 of 13,815 messages written as several rows). Summing per row would count a message
  more than once.
- *Store*, Claude, the existing reader: `_Claude().head()` reports 12 of 15 interactive
  transcripts as an open turn. Its lineage rules were built for print-mode agent turns and do not
  fit transcripts that people typed into.
- *Store*, Codex: 5 rollouts by `codex-tui` 0.172.0 use the event vocabulary of `codex_exec`:
  `task_started` 25, `task_complete` 23, `turn_aborted` 2, `token_count` 131. `session_meta`
  carries `id`, `cwd` and `timestamp`. `token_count.info.total_token_usage` holds the input,
  cached, output and reasoning tokens. `history.jsonl` rows are `{session_id, text, ts}`.
- *Proxy.*
  - End of turn: Claude, a `system/turn_duration` row with no later assistant row; Codex,
    `task_complete` or `turn_aborted`; `agy`, step status 3 in `conversations/<id>.db`, read as
    undocumented protobuf fields; a reply still being generated is stored with a status above 3
    (fix `085a7a49`).
  - Launch: Claude Code's trust dialog in a new directory defaults to "No, exit" (fix
    `7d89405a`). `agy`'s trust dialog is answered by
    `--settings '{"trustedWorkspaces": [cwd]}'`. Codex was launched with
    `-c check_for_update_on_startup=false`.
  - Input: a pasted message followed by one Enter reached all three TUIs.
  - Environment: API keys and `CLAUDECODE` and `CLAUDE_CODE_*` were removed before launch.
- *Measured.* tmux 3.4 refuses `new-window` with "command too long" when its arguments exceed
  about 16 KiB (15,000 bytes accepted, 17,000 refused). Linux refuses one argument of 131,072
  bytes or more (`E2BIG`). Phased delivery passes its task in that `new-window` argument list, so
  a phased task over about 15 KB fails to start. That is a latent defect of phased delivery,
  which has never run live.

## Decisions

### N1. How an author asks for it: `--chat`, no source change

`run --chat` and `resume --chat` already mean "let a person reach this run's live calls". Under
the flag:

- A plain call of `claude_unrestricted_workspace` opens its input. This is unchanged
  ([I1](dashboard_chat.md#the-prerequisite-a-call-whose-input-stays-open)).
- A `:delivery :two-turn` call runs its task turn in an interactive client (N2) when its
  provider is a built-in with a row in the interactive launch table (N3).

The two sets of calls are disjoint, so there is one flag and no conflict.

- **Unchanged:** the program, the program digest, every step's input digest (`delivery:
  "two-turn"` is already in the policy, and `--chat` is not stored), the effect class
  (`provider`), the memo record, `prompt.txt` (`C`, as for two-turn), the bytes of the task (`T1`)
  and of the contract (`T2`), the validation and commit of the typed result, and agent pins. A run
  started without `--chat` can be resumed with it, and the reverse.
- **A call interactive mode cannot carry runs headless,** as two-turn does today, with one console
  line and the reason on the Chat tab. The reasons are: the template has no row
  (`interactive_unsupported_template`); `T1` is 131,071 bytes or longer
  (`interactive_task_too_long`); `T1` begins with `-`, which the CLI could read as an option
  (`interactive_task_leading_dash`); the run has a spend cap (`interactive_capped_run`, N12); the
  client did not take the task (N5, start grace).

  This is not a fallback in delivery. The bytes, the session and the contract launches are the
  same, and only the transport of the task turn differs.
- **Why not the alternatives.**
  - A call keyword (`:interactive true`) or a delivery value would enter the policy. Switching a
    running workflow to interactive mode would then be an edit that reruns its calls.
    Interactivity concerns the operator, not the program.
  - A template binding (`<name>_interactive` in `providers.json`) changes the binding, and so the
    identity. It also multiplies the `_metered` and `_plain` twins, a choice two-turn's D1
    rejected for the same reason.
  - A second flag (`--interactive`) would duplicate `--chat`'s meaning.
  - An experiment launcher never passes `--chat`, so experiment calls stay headless and
    deterministic as before.

The cost of this choice is that one flag selects for a whole run, so it cannot make only some
calls interactive. A per-call selection can be added later as a keyword without moving an
existing identity, if a use asks for it ([Owner Decisions](#owner-decisions), 2).

### N2. The sequence inside one attempt

| Step | What runs | Ends when |
| --- | --- | --- |
| 1, task | The CLI's TUI in the attempt's private tmux server, with `T1` as its initial prompt (N3, N4) | The session's store shows the task turn ended and idle (N5), or the deadline, a signal or the client's exit |
| 2, end the client | Hang up the pane and wait for its process group to empty, then the adapter's cleanup (N7) | Process group empty, tmux server gone |
| 3, contract | Two-turn's launch 2: `resume_command` with the session id (N6) and `T2` | As in two-turn D3 |
| 4, correction | Two-turn's launch 3 when the result does not validate | As in two-turn D3 |

- Steps 3 and 4 are two-turn's code path unchanged (`launch_two_turn` after its first `launch`).
  The interactive turn replaces only `launch(task, FRESH)` and returns the session id that the
  resume launches need.
- The client is ended before the contract turn, so no two processes ever write one session.
- One attempt, one ordinal, one session, one deadline (N8) and one memo commit, as two-turn D4.
- Typing the contract into the client instead is not chosen ([Rejected Alternatives](#rejected-alternatives)).

### N3. Launching each client with flags equivalent to the headless template

Interactive commands live in one table in `registry.py`, keyed by built-in template name, beside
`_TRANSPORTS`, `_FORKS` and `INTERACTIVE_CONTINUE`. They are used only for built-ins: a template a
workflow registers under the same name has none, as with M1. The table is not
`interactive_session_support`. That field is phased delivery's admission, and declaring it on
these templates would admit them to phased delivery, which queues the contract into a running
turn.

| Template | Headless command (today) | Interactive command | State |
| --- | --- | --- | --- |
| `claude_unrestricted_workspace` | `claude -p --model ${model} --effort ${effort} --permission-mode bypassPermissions` (prompt on stdin) | `claude --model ${model} --effort ${effort} --permission-mode bypassPermissions --session-id ${SESSION_ID} ${PROMPT}` | Missing. Each flag is a general option (*Help*) |
| `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model ${model} --config model_reasoning_effort=${reasoning_effort}` | `codex --no-daemon --dangerously-bypass-approvals-and-sandbox --model ${model} --config model_reasoning_effort=${reasoning_effort} --config check_for_update_on_startup=false ${PROMPT}` | Missing. The built-in `codex` template's command is close, but it lacks `--no-daemon` and it is not this template |
| `agy` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions -p ${PROMPT}` | `agy --model ${model} --effort ${effort} --dangerously-skip-permissions --settings {"trustedWorkspaces":["<launch directory>"]} -i ${PROMPT}` | Not in the first tranches (N5) |

- **Working directory:** the launch directory, as tmux's `-c`, the same directory as every launch
  of the attempt (two-turn D3). Model and effort come from the call's policy, as for the headless
  launches.
- **`--no-daemon` is required for Codex.** Without it the TUI may hand the work to a shared
  background server (*Help*). That server's processes are outside the pane's process group and
  lack the attempt's environment, which would defeat P1 and P2. That `--no-daemon` keeps the
  agent and its tools inside the pane is checked by L0.
- **Missing in the interactive Codex command:** `--skip-git-repo-check` is an `exec` option, and
  what the TUI does in a directory outside git is not known (L0). The referee panel's directories
  are such directories.

### N4. Submitting the task

- `T1` is the client's initial prompt, passed as one argument: Claude `[prompt]`, Codex `[PROMPT]`,
  `agy` `-i`. No key is typed into the client, so no key grammar is needed for the task.
- **The pane's argument list goes to the pane through a file, not through tmux.** The helper
  `lifecycle._pane` reads the argument list from a private file in the reservation directory
  (mode 0600), deletes it, and execs the client. tmux receives only the helper's short command.
  This removes the measured limit of about 16 KiB and leaves the kernel's limit of 131,071 bytes
  per argument (N1 refuses longer tasks). Phased delivery's pane gets the same path, which fixes
  its latent defect.
- **Exposure:** an argument is readable by the machine's other accounts in
  `/proc/<pid>/cmdline`, so the task text is as visible as an `agy` call's prompt is today. The
  Claude and Codex templates send it on standard input. That is acceptable on a machine only its
  owner uses, and the guide says so.

### N5. Knowing that the task turn has ended

The runtime reads the session's own store, every half second, appending complete lines only from
a byte cursor, so a line being written is never parsed. It never reads pane text. Rules per CLI:

- **Claude.** The file is `<config home>/projects/*/<session id>.jsonl`, with the session id
  pinned by `--session-id` (N6).
  - *Submitted rows* are `user` rows that are not `isMeta` and are not tool results. A
    `<task-notification>` row is submitted: it starts a turn.
  - The task turn has ended when, after the last submitted row, there is either a `system` row
    with subtype `turn_duration` whose `pendingBackgroundAgentCount` is absent or 0, or the
    submitted row is an interrupt marker (`[Request interrupted`). An interrupt marker ends a
    turn and starts none.
  - *Store* and *Proxy* evidence.
- **Codex.** The file is the rollout whose `session_meta` the runtime claimed (N6). A turn opens
  with `task_started` and closes with `task_complete` or `turn_aborted` of the same `turn_id`.
  The task turn has ended when no turn is open and at least one has closed since the client
  started. The event extraction of `native_store._codex_events` is reused. Its strict
  `_codex_walk` is not, because it does not know `turn_aborted`. *Store* and *Proxy* evidence.
- **Idle.** The ending condition must hold for 3 seconds with no new line in the store. Within
  that window an operator's message, or a turn that a background task starts on its own, makes
  the session busy again, and the rule waits for the next end.
- **Start grace.** If no store file has appeared within 60 seconds of the client's start (Claude:
  no file for the pinned id; Codex: no rollout to claim), the client did not take the task. A
  dialog is the usual cause: Claude's trust dialog in a new directory, its bypass-permissions
  warning, a login or update screen. The runtime ends the client (N7), checks once more that
  there is no store file, and runs the call headless with the reason `interactive_task_not_taken`.
  No work is lost and none is done twice: the task was never submitted.
- **The client exits before the turn has ended:** the attempt fails with
  `interactive_client_exited`. It is rerun on `resume`, as two-turn D5 does for a failed launch.
  If it exits after the turn has ended, the runtime goes on to step 3.
- **A store that cannot be read** (a line that is not JSON, a file that disappears): the attempt
  fails with `interactive_store_unreadable` after it has ended the client. A format change that
  the rules do not recognize is never seen as an ending. The call then waits until its
  `:timeout-sec`, or, without one, until a person ends it. The guide therefore recommends
  `:timeout-sec` on interactive calls.
- **`agy` has no end-of-turn signal this design trusts.** The only one known reads protobuf field
  numbers that the proxy inferred from bytes, and status codes whose meaning one fix had to
  correct. A version change could break it silently. So `agy` calls run headless under `--chat`
  (`interactive_unsupported_template`). The ways forward are a vendor hook or `agy acp` (not a
  TUI), or that reader pinned to one version. Each needs a live check first
  ([Owner Decisions](#owner-decisions), 3).
- **Why not the existing agent-session reader.** `_Claude().head()` reads 12 of 15 interactive
  transcripts as an open turn (*Store*). Its lineage proof is right for agent turns and too strict
  here. The new rules sit beside it in `native_store.py` and reuse its JSON line parser and its
  home lookup.

### N6. The session id

- **Claude:** a fresh UUID per attempt, passed as `--session-id` and written to `interactive.json`
  before the client starts. It is known before the first byte is sent.
- **Codex:** the runtime claims the rollout that appeared under `sessions/` after the client
  started and whose `session_meta.cwd` is the launch directory and whose first user message is
  `T1`. The match ignores whitespace, as the proxy's did, because the TUI may normalize it. The
  claim's id must equal the id in the file name (`native_store._codex_session`).
  - Claims inside one run are serialized by a run-wide lock, held from the client's start to its
    claim.
  - Two matching rollouts, for example two items of one map with the same prompt in the same
    directory, fail the attempt with `interactive_session_ambiguous`, after its client is ended.
  - The owner's own sessions never match: their text differs.
- **Downstream:** the contract launch resumes that id, and the executor's existing check fails a
  resume whose stream names another session. The Chat tab's continue command and the browser
  terminal read the session id from the head of `stdout.txt`. The first resume launch writes it
  there, so an ended interactive row gets its continue command unchanged. A live row shows the
  attach lines instead (N10).

### N7. Ending the client

After the end rule (N5), on a timeout, and on a signal (N11), the runtime hangs up the pane:
`kill-pane`, which sends SIGHUP, the path a TUI takes when its terminal window is closed. It waits
up to 5 seconds for the client's process group to empty (`lifecycle.group_empty`), then runs the
adapter's cleanup (SIGTERM, SIGKILL, `kill-server`, proof of absence). Changes to the adapter:

- a start that declares no turn queue: no `offer` or `offer_close`, which refuse; ended only by
  hang-up or `abort`;
- `hang_up(handle, grace, deadline)`;
- the argument file of N4.

Phased delivery's paths do not change. The typed close command (`/exit`) is not used, because it
would need a key grammar. Whether each CLI exits on SIGHUP and leaves its store and its config
file intact is checked by L0.

### N8. Timeout and deadline

Two-turn's deadline is unchanged: `t0 + :timeout-sec`, taken before the task turn. The
interactive turn uses what remains of it, then the contract launches use what remains after that,
each in whole seconds. When the deadline passes during the task turn, the runtime ends the client
(N7) and the attempt fails `provider_timeout`. A call without `:timeout-sec` has no deadline, as a
headless call has none. The adapter's own operations (start, hang-up, cleanup) keep their short
bounds of their own. The literal-timeout rule of phased delivery comes from its deadline proof and
is not copied.

### N9. Records

| File | Written | Content |
| --- | --- | --- |
| `interactive.json` | Created exclusively before the client starts | `{"schema_version": "interactive_task_turn.v1", "cli", "reservation"}` (the adapter's reservation, as `phased-attempt.json` holds it), and for Claude `"session_id"` |
| `interactive-turn.json` | Created exclusively when the client has ended (tranche T3) | The session id, how the turn ended (`idle`, `timeout`, `signal`, `client_exited`, `not_taken`), the number of messages typed in the terminal |
| `activity.txt` | Appended | At start one line with the attach command, and one line when the turn ends. From tranche T3, the readable rendering of the store's new rows as they appear (V3: assistant text and one notice per tool call), with typed messages shown as `Operator (terminal): <text>` (as O4). Then the contract launches append their readable streams, as for two-turn |
| `stdout.txt`, `stderr.txt` | Appended by the contract launches | The client has no pipe. Its raw record is the session's store file, which `interactive.json` locates |
| `usage.json` | As two-turn D6 | N12 |
| `prompt.txt`, `result.json` | Unchanged | |

- No existing file is rewritten, and the memo gains no field. The files are evidence beside the
  attempt, not authority: the agent can write them, as it can write `phased-attempt.json`.
- *Typed messages* are submitted rows after `T1` that are neither task notifications nor interrupt
  markers. Claude counts submitted rows; Codex counts user messages after the first.

### N10. What the operator gets while it runs

- **Attach lines**, on the Chat tab's live row and in `report`'s "In Flight" entry. Each is built
  only from a reservation that `InteractiveTerminalReservation.from_dict` accepts, as A3 does for
  a phased pane:
  - watch: `tmux -S <socket> attach -r -t <session>:provider-interactive`;
  - type: `tmux -S <socket> attach -t <session>:provider-interactive`.

  `C-b d` detaches, since the server runs with `-f /dev/null` and so the default prefix.
  Detaching, or closing the terminal that attached, leaves the client running.
- **What typing does.** A message typed and submitted while the task turn runs reaches the
  session as the CLI handles any message typed during work. For Claude it joins the running turn
  or runs next (407 of 3,937 local prompts arrived before the previous turn had ended; G1a and
  G1b showed a written line joining a running turn).
  - The runtime waits for idle again (N5), and the contract turn then sees the whole conversation.
  - Interrupting the turn (Esc) ends it, and the runtime proceeds once the session is idle.
  - Text left in the input box unsubmitted is lost when the client ends.
  - A message typed after the turn has ended races the 3-second idle window. Typing into the
    contract turn is impossible: by then the client is gone.
  - The result is still the typed result, validated against the contract, so a steered result is
    committed like any other (O5).
  - The record counts the typed messages (N9), and `report` prints
    `typed in the terminal: <n> (attempt <k>)` for such a row, beside O6's line (tranche T3).
  - Quitting the client (Ctrl-C twice, `/exit`) before the turn has ended fails the attempt
    (N5).
- **Dashboard.** The Chat tab's reason for a live interactive row is `interactive`, a sentence
  that says to type in its terminal, followed by the two attach lines and the readable stream. An
  ended row is unchanged: the continue command (A4) once the contract launch has named the
  session. A link from the tab to the live pane in the browser terminal is tranche T4, an owner
  decision (6). It would be the "drop into the TUI of an active call" of the owner's first Chat
  request.
- **`orchestrator message` is not offered for an interactive turn.** It refuses with
  `no_open_input`, and the tab shows the attach lines in place of its line. Delivering a message
  file by pasting it into the client would race a person typing in the same input box, and it
  needs the key grammar this design avoids ([Owner Decisions](#owner-decisions), 5).
- **Relation to open input.** One flag, two transports, chosen by what the call already is. A plain
  Claude call takes messages through its open input and files (Chat level 2). A two-turn call
  takes them by a person typing in its terminal. Neither duplicates the other's mechanism.

### N11. What must not regress

- **P1, processes end with the call.**
  - The client's process group (from `client.json`) is registered with the run's live calls
    (`live_invocation`, `orchestrator/providers/control.py`). The first SIGINT, SIGTERM or SIGHUP
    hangs it up (N7) and closes its server. The third SIGKILLs its group, as for any call.
  - A timeout does the same.
  - The tmux server is a daemon, not a child of the run, and the adapter's cleanup ends it.
  - Processes that the CLI moves out of its group are missed, as they are for a headless call,
    and P2 finds them.
- **P2, `resume` and `invalidate` beside a surviving client.** After a SIGKILL of the run, the
  client and its tmux server live on. Both carry the attempt's result locator: the server is
  started with the attempt's environment and the pane inherits it (read from `start_server`, not
  yet run; plan task T1.6 tests it).
  - `resume` and `invalidate` refuse `resume_attempt_process_alive`, as for a surviving headless
    process. The message gains the attach line and the exact
    `tmux -S <socket> kill-server` command, built from `interactive.json`.
  - Interactive attempts are not added to `RESUME_EXEMPT`, and `resume` does not clean up by
    itself. The surviving client may hold a conversation the owner is having, and that is the
    owner's call.
  - After the processes are gone, `resume` reruns the call with the next ordinal (two-turn D5).
    The task done in the orphan is paid again, as after any crash between two-turn launches.
- **P3:** Ctrl-C exits 130 with one `resume` line, unchanged.
- **Attempt files and the readable stream:** N9. Until tranche T3, `activity.txt` holds the attach
  line and the turn boundaries for the task turn, and the attached terminal is the live view.
  That regresses V3 for the task turn of an interactive call only, and only until T3.
- **Session id:** N6. The ended row's continue command and the browser terminal work unchanged.
- **Usage and the spend cap:** N12.
- **Parallel maps:** each item's attempt has its own reservation, private server and socket, so a
  map of four referees has four terminals. Admission is two-turn's, and parallel calls are
  admitted. Codex claims are serialized (N6).
- **`:workspace` outside the run workspace:** the client runs in the launch directory. Claude's
  transcript lands in the project directory derived from it and is found by id. A directory the
  CLI has not trusted yet shows a dialog, which the start grace turns into a headless run (N5).
- **Environment and secrets.**
  - The client gets the environment its headless launch would get: the run's environment, the
    result locator, the site key and the workspace root.
  - Removed from it: the template's `env_unset` (closing today's gap in
    `prepare_interactive_invocation`), and the variables of a surrounding Claude Code session.
    For the latter, the terminal module's `CLAUDE_SESSION_EXACT` and `CLAUDE_SESSION_PREFIX` move
    to the providers package and are shared.
  - The server is new for each attempt and is started with exactly that environment. So the
    finding of the browser-terminal review, that a long-lived tmux server fixes its environment
    for later sessions, cannot apply: no server outlives its attempt. tmux adds `TMUX`,
    `TMUX_PANE` and `TERM`.
  - The CLIs read their own subscription logins from their homes, as headless calls do. No key is
    involved. The socket's directory is private to the owner's uid.

### N12. Usage and the spend cap

- **Under `--max-cost-usd`:** `--chat` does not make a two-turn call interactive
  (`interactive_capped_run`), and the call is metered as two-turn meters it today. This holds until
  L2 has shown how the task turn is metered.
- **Without a cap:** `usage.json` is two-turn's merge of the contract launches, with `complete`
  false, because the task turn ran without a stream. The merge rule for Claude and Codex is
  `last`, because a resumed launch reports the session's totals (two-turn probe, 2026-11-30). If
  that also holds when the earlier turn ran in a TUI ended by SIGHUP, the merge covers the task
  turn too, `complete` follows the launches, and the cap can admit interactive calls. L2 checks
  this.
- **Otherwise,** tranche T3 reads the task turn's usage from the store:
  - Claude: `message.usage` once per `message.id`, since rows of one message carry equal usage
    (*Store*).
  - Codex: the last `token_count.info.total_token_usage` before the contract launch.

  It records them as the first row of the merge.
- `agy` has no interactive turn here, and its Gemini models are unpriced, so a capped run refuses
  them already.

## Per CLI: What Is Built And What Is Missing

| Step | Claude Code | Codex | `agy` |
| --- | --- | --- | --- |
| Private tmux server, pane, process group record, cleanup | Built (adapter, CLI-agnostic) | Built | Built |
| Pane argument list beyond about 16 KiB | Missing (N4) | Missing | Missing |
| Interactive command with model, effort, directory, permissions | Missing (N3) | Partly: the `codex` built-in declares one without `--no-daemon`; missing for the unrestricted templates | Missing (help gives `-i`, `--settings`) |
| Environment: `env_unset`, Claude Code variables | Missing (N11) | Missing | Missing; matters most here |
| Submit the task | Missing: initial prompt `[prompt]` (*Help*) | Declared as `${PROMPT}` (`codex` built-in) | Missing: `-i` (*Help*) |
| End of the task turn | Missing: store rule (N5), *Store* and *Proxy* evidence | Missing: rollout rule, *Store* and *Proxy* evidence | Missing; no trusted signal (N5) |
| Session id | Missing: `--session-id` pin (*Help*) | Missing: claim from the rollout (N6) | Missing: undocumented |
| Contract turn and correction | Built: two-turn launches 2 and 3, probed; resuming a session made in a TUI is not established (L1) | Built, probed; the same open point | Built, probed |
| Contract typed into the client instead | Missing: submit keys undeclared; the proxy's paste and one Enter worked | Declared `ENTER ENTER`, never run live; the proxy's single Enter worked | Missing |
| Reading the result | Built (`provider_result`) | Built | Built |
| Timeout | Built pieces (two-turn deadline, adapter cleanup); wiring missing (N8) | Same | Same |
| Ending the client | Partly: `abort` built; hang-up and an adapter without a turn queue missing (N7) | Same; `/exit` declared, unused | Same |
| Readable stream of the task turn | Missing (T3); the transcript rows have the stream's `assistant` and `message` shape, so the existing codec may serve (to be checked on fixtures) | Missing: `response_item` rows need a mapping | Missing |
| Usage of the task turn | Missing; possibly covered by the resumed launch's totals (L2) | Same | Unpriced |

## What Interactive Mode Costs

Compared with headless two-turn, the owner should weigh these per workflow:

- **Determinism.**
  - A TUI session is not the print-mode session: its system prompt, its handling of hooks and
    background tasks, and a person's typing all change what the model does. A typed message
    changes the result by design.
  - A background task that the agent leaves running is ended with the client, where a headless
    Claude process would have waited for it and run the turns it starts.
  - Results from interactive runs are not comparable with headless ones, so experiments never
    use it.
- **Speed.**
  - A TUI takes longer to start than `-p`.
  - The end of the turn is seen up to half a second late, plus the 3-second idle window.
  - The contract launch then starts a new process and re-reads the session (mostly cached), as
    in two-turn. Each call costs a few seconds more. A dialog costs up to 60 seconds before the
    headless run.
- **Metering.** Incomplete until L2, and under a cap interactive mode is off (N12). If L2 fails,
  usage rests on the store's figures, which miss requests the transcript does not record (for
  example side requests the CLI makes for itself). Those figures undercount, the unsafe direction
  under a cap.
- **New failure modes.**
  - It depends on undocumented session-file formats, which the CLIs change without notice. A
    change fails closed (`interactive_store_unreadable`) or is never seen as an ending, and then
    only the timeout or a person ends the call.
  - Startup dialogs and login or update screens wait for a person instead of failing at once (the
    start grace bounds this).
  - An operator can end the client by mistake.
  - A run killed by SIGKILL leaves live clients behind, and `resume` refuses until they are
    stopped.
  - Each call holds a tmux server and a TUI. A wide map holds many.
- **Exposure.** The task text is in the process list (N4), and a typed message can carry anything.
  The readable stream is labelled as unmasked provider output, as today.
- **What it does not cost.** No language change, no change of identity, no new effect class, and
  no change to a run launched without `--chat`.

## Rejected Alternatives

- **Phased delivery for these calls.**
  - It queues the contract at start, into a running Claude turn.
  - It needs a declared key grammar per CLI and the in-session submit door.
  - It writes no usage or readable stream.
  - Only `codex` declares its client, and it is refused in parallel workers.
  - Declaring its capability on the three templates would route them into that path.
- **Typing the contract and the correction into the same client.** It would need submit keys and
  a paste rule per CLI (the proxy's paste, a delay and one Enter is the only live evidence), an
  end-of-turn signal for the contract turn too, store-based metering for every turn, and a rule
  for an operator typing at the same moment. It gains the operator a view of the contract turn,
  which is short and is "just for output". This is kept as owner decision 1.
- **Reading the screen** (pane quiescence, matching dialog text, as the proxy's fallback did). It
  is guesswork, breaks with a theme or a window size, and contradicts the adapter's rule that pane
  bytes are never authority.
- **Vendor hooks as the end-of-turn signal** (a Claude `Stop` hook passed through `--settings`,
  Codex's `notify` program). A second mechanism beside the store, which is still needed for the
  session id (Codex), usage and the readable stream. How `--settings` merges with the owner's own
  hooks is not established. A hook can also be forged by the agent, as the store can.
- **`claude --bg` and `claude attach`** (*Help*). The process belongs to Claude Code's own
  background supervisor, not to the run (P1, P2). The help does not say how a background session
  reports completion or usage. It exists for Claude only.
- **`codex app-server` or `--remote`, and `agy acp`.** Structured protocols with explicit turn
  ends, but no TUI for a person to attach to.
- **One long-lived tmux server for all calls.** It fixes its environment at its first start (the
  browser-terminal review, X9), puts every attempt behind one socket, and outlives runs.
- **Pasting the task after start instead of passing it as an argument.** It needs a readiness
  signal before the store exists, which means reading the screen.

## What This Makes Harder Later

- A provider attempt can hold a tmux server, a TUI and later processes. A stall signal (L1 and L2
  of run visibility) has to read the store's mtime for the task turn, since there is no
  `stdout.txt` then.
- The end-of-turn rules depend on each CLI's file format, and Claude Code updates itself. Every
  CLI update can need the rules re-checked. Stand-in fixtures pin the shapes read in this design,
  and they do not catch a vendor change.
- `--chat` now means two things. A later per-call selection has to say how it combines with the
  flag.
- Interactive and headless runs of one workflow commit results under the same identity. A later
  comparison must not pool them without looking at `interactive.json`.
- Session discovery for Codex is a claim by directory and text. A later Codex version that pins
  ids would replace it.
- Typing the contract into the client later would reuse the adapter's `offer`, but it needs the
  submit grammar and its own live check.

## Not Established

Each item names the live check of the [plan](../plans/2026-11-30-interactive-provider-calls-plan.md#gated-live-checks)
that settles it. None is approved.

- **What each TUI shows at start in a new directory, and in one outside git** (trust, bypass
  warning, update prompts), and whether `--no-daemon` keeps Codex's agent inside the pane's
  process group. *L0*: no prompt is given, so no model turn.
- **That each CLI exits on SIGHUP and leaves its store and its config file valid.** For Claude,
  `~/.claude.json` is shared with the owner's own sessions. *L0*.
- **That the initial prompt argument is submitted as the first turn,** and that `--session-id`
  names the transcript file in an interactive launch. *L1*.
- **That the end rules fire on a live task turn,** including a message typed mid-turn by
  `tmux send-keys` and a turn that ends with a background agent pending. *L1*.
- **That a headless `resume` continues a session made in a TUI** (`claude -p --resume`, `codex exec
  resume`) and keeps its context. *L1*.
- **Whether the resumed launch's reported usage includes the interactive turn.** *L2*, inside the
  L1 calls: compare it with the store's figures for the task turn.
- **`agy`:** whether `-i` takes the initial prompt, whether the SQLite store's markers hold on
  1.5.20, and whether a vendor hook exists. *L3*, only if the owner selects tranche T5.
- **A tmux client attached read-write leaves the adapter's cleanup intact** (inferred from
  `close_reserved_server`, which kills the server with clients attached). Stand-in test in
  tranche T1. No live check is needed.

## Owner Decisions

1. **Where the contract turn runs.** (a) Headless, resuming the same session after the client has
   ended. (b) Typed into the same client. *Recommended: (a).* It reuses probed launches and needs
   no key grammar or per-turn metering, and nobody can type into the contract turn. (b) can follow
   if watching the contract turn matters.
2. **How interactive mode is asked for.** `--chat` (N1), a separate `--interactive` flag, a call
   keyword, or a template binding. *Recommended: `--chat`.* It is the smallest surface, with no
   identity change and one meaning ("a person may reach the live calls").
3. **`agy`.** Stay headless under `--chat`, or build its store reader after L3. *Recommended: stay
   headless for now.* Its only signal is undocumented. In the discussion workflow it is the
   drafter, whose output the reviewers read anyway.
4. **The attach line for typing.** Show the read-write line beside the read-only one, or the
   read-only one only. *Recommended: both, read-only first.* Typing is the point of the request,
   and the record counts it.
5. **`orchestrator message` and the Chat tab's message box for interactive calls** (pasting a
   message file into the client). *Recommended: not now.* The terminal is the way to message such a
   call.
6. **A browser link from the Chat tab to a live interactive pane** (tranche T4, through the
   existing `dashboard --terminal`). *Recommended: yes, after T1 and L1.* It is what the first
   Chat request asked for.
7. **Interactive mode under a spend cap.** *Recommended: off until L2 (N12).*
8. **Approval of the live checks** L0, L1-Claude and L1-Codex, with the caps in the plan.

## Spec Impact

In the change that lands each tranche:

- [Providers](../../specs/providers.md): a subsection of two-turn contract delivery, "interactive
  task turn". It states when it applies, the command table, the end rules, the start grace, the
  reasons a call runs headless, hang-up, deadline, records and usage. The open-input section's
  sentence that two-turn calls ignore `--chat` changes.
- [CLI](../../specs/cli.md): `--chat`'s second effect, the reasons and failure codes, the P2
  message's attach and `kill-server` lines, the Chat tab's `interactive` reason and attach lines,
  and `report`'s "In Flight" line.
- [State](../../specs/state.md#attempt-directories): `interactive.json` and
  `interactive-turn.json`.
- [Security](../../specs/security.md): the private server, the environment rule and the task text
  in the process list.
- The capability matrix row, the drafting guide's two-turn recipe (a pointer and the timeout
  advice) and the monitoring guide's attach lines.

## Evidence Required Before Promotion

- Stand-in TUIs in real tmux, through `python -m orchestrator run --chat` on a closed `PATH`.
  The tests cover:
  - each end rule and its negative;
  - the start grace and its headless run;
  - a client that exits early;
  - a store line torn mid-write;
  - typing through `tmux send-keys`;
  - timeout, Ctrl-C and SIGKILL, then `resume` refusing and then rerunning;
  - a parallel map with and without `:workspace`, and a Codex ambiguity;
  - the committed value, the program digest and `prompt.txt` equal to the headless run's.
- The argument-file path with a 100,000-byte task, and the phased tests unchanged.
- L0 and L1 per CLI before the capability matrix calls the CLI's row run against the real CLI.
