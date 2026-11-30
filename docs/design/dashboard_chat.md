# A Chat Tab On The Run Page

**What this page is.** The design for a fifth tab, Chat, on the dashboard's run page, in three
levels: a command to copy (level 1), a message box (level 2) and a terminal in the tab (level 3).
It also designs the one runtime change the tab needs: a provider call whose input stays open, so
that a person can send it a message while it runs.

**Status.** `Designed`. Written on 2026-11-29 at the owner's request: "could we have a 'chat' tab
where if the provider / agent is active we drop into chat/tui and are able to message the agent?
(if the step already completed this would be a noop or equiv to 'activity'", and then "draft design
/ plan for levels 1-3; then dispatch. include the prerequisitite interactive mode infrastructure,
if needed". Not reviewed, not accepted, not implemented. No provider was called to write it: every
statement about today's behavior rests on the code named beside it, and every statement about a
provider CLI rests on its `--help` output, read on this machine on 2026-11-29 (`claude` 2.1.332,
`codex-cli` 0.172.0, `agy` 1.5.20). What `--help` does not say is listed under
[Not Established](#not-established) and is not assumed. Until a tranche lands, the dashboard is
read-only and a running call cannot be sent anything; a person follows it with `tail -f` on the
path `report` prints. This page is not copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts numbered below (I, O, A, B, W, S). It
consumes, and does not change, effect identity, the memo, resume and the read model of
[evaluated execution](workflow_lisp_evaluated_execution.md), the readable stream and the run page
of [run visibility](run_operator_visibility.md) (V3, R1 to R3, D3, D4), and the native-session
rules of [Agent Sessions](workflow_lisp_agent_sessions.md). Each contract that changes specified
behavior names its spec section under [Spec Impact](#spec-impact); the spec edit lands with the
code. A plan is written separately, after review of this page.

## The Decision In Short

1. **The prerequisite is an open input, not a terminal.** A plain provider call is launched with
   its CLI's streaming input format and its standard input kept open. The runtime writes the
   prompt as the first message and may write more. Everything the call has today stays: the
   readable stream, usage, the process rules, the typed result. One mechanism is built.
2. **A message is a file in the attempt, delivered by the run.** A person sends text with
   `orchestrator message` or the dashboard's form. Both create one file in the live attempt's
   directory. The run's own process, which holds the call's input, writes it to the call and
   records what it did. A message is one more user turn of the call's own conversation.
3. **Level 1 needs none of that.** It shows commands: how to follow a live call, and how to
   continue a finished call's conversation in the operator's own terminal, as a fork where a later
   step of the run could read the original.
4. **Level 2 turns the dashboard into a writer**, behind a flag, a per-launch credential and a
   loopback-only bind. It needs no script.
5. **Level 3 shows a terminal's screen as text that tmux renders**, with a form for input. It
   needs no script, no live connection and no new dependency. The dashboard starts processes.

**What the owner should know first.** No workflow call the owner runs today has a TUI. The calls
are headless, and the design keeps them headless, because a TUI gives the runtime no end-of-turn
signal, no usage and no readable stream ([why](#why-not-the-terminal-mode)). For a live call the
"chat" is therefore level 2: the readable stream and a message box. The actual TUI of a provider
CLI appears in two places only: a live phased call (Codex, read-only), and the continued
conversation of a call that has ended.

## What Is True Today

Each line names the file and symbol it rests on. *Help* marks a statement taken from a CLI's
`--help`.

**Calls are one-shot.**

- The templates today's workflows use launch `claude -p ...` (prompt on standard input),
  `codex exec ...` (prompt on standard input) and `agy ... -p ${PROMPT}` (prompt in argv):
  `claude_unrestricted_workspace`, `codex_unrestricted_workspace` and `agy` in
  `ProviderRegistry._load_builtin_providers`, `orchestrator/providers/registry.py`.
- Standard input is a pipe only when the prompt travels on it, else `/dev/null`; a writer thread
  writes the prompt and closes the pipe (`_execute_controlled_invocation` and
  `_write_controlled_stdin`, `orchestrator/providers/executor.py`). Nothing can be written to a
  call after that.
- A call whose stdout is a Claude, Codex or `agy` transport writes its readable stream to
  `activity.txt` as events arrive (`launch_provider` and `_activity_stream`,
  `orchestrator/workflow/evaluated/providers.py`). In this checkout a plain built-in template has
  no transport: only its `<name>_metered` twin does (`metered_templates`, `registry.py`).
  Run visibility's M1, which makes the twin the default, has not landed.
- Each transport's codec already reads the native session id from the stream: `session_id`
  (Claude), `thread_id` (Codex), `conversation_id` (`agy`); see
  `create_session_transport_accumulator`, `orchestrator/providers/session_transport.py`.

**The interactive tmux mode exists and serves one consumer.**

- `InteractiveTerminalTurnQueueAdapter` (`orchestrator/providers/interactive_terminal.py`) runs
  a provider's interactive client in a private tmux server and offers it text and submit keys.
  Its only user is phased delivery (`EvaluatedPhasedBindings._compose`,
  `orchestrator/workflow/evaluated/phased_providers.py`), dispatched for the effect class
  `provider_phased` (`orchestrator/workflow/evaluated/effect_execution.py`).
- An author selects it on an ordinary `provider-result` of a 2.40 source with
  `:delivery :phased` ([Providers](../../specs/providers.md#evaluated-phased-provider-delivery-target-239);
  [recipe](../lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239)).
  The cost to the author: a fragment-backed prompt with a generated result contract, a literal
  positive `:timeout-sec`, and a provider extern bound to a template that declares
  `interactive_session_support`. Among the built-ins only `codex` declares it
  (`codex_provider(..., interactive_session=True)`, `registry.py`).
- Its limits, from the same spec section and code: no agent-valued call, no parallel worker, no
  confinement; tmux required; the socket lives under `/tmp`; usage is `unknown` / `no_transport`
  (`_preflight`, `phased_providers.py`); no `activity.txt`
  ([State](../../specs/state.md#attempt-directories)); the result arrives through a submit
  protocol in a second turn that is queued when the client starts; a stopped attempt reruns
  whole after exact cleanup. The backend "never reads or interprets pane text"
  (`_TmuxInteractiveTerminalBackend`). It has not run with a real provider at 2.39 or later
  ([capability matrix](../capability_status_matrix.md)).
- A live phased attempt records where its pane is: `phased-attempt.json` holds the reservation
  (`_preflight`), and the socket is `/tmp/<namespace>/tmux.sock` with session name `<namespace>`
  (`InteractiveTerminalReservation.path` and `.session`,
  `orchestrator/providers/_interactive_terminal_lifecycle.py`).

**Agent turns count turns.**

- Before a turn the native head must equal the predecessor's recorded position, else
  `agent_session_diverged` (`_head_or_refuse`, `orchestrator/workflow/evaluated/agent_turns.py`).
  A person who continues the same native session from a shell therefore blocks the agent's next
  turn, and a committed turn cannot be invalidated
  ([Agent Sessions](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)).
- A turn completes only when the native store shows exactly one completed turn for the attempt,
  and for Claude the row that carries the prompt must be the last submitted user row
  (`_verify_completion`; `_Claude.completed_turn` and `_Codex.completed_turn`,
  `orchestrator/providers/native_store.py`). A second user message inside a turn fails that proof.
- The read model shows an agent turn's logical identities, "never the locator or position"
  (`orchestrator/workflow/evaluated/views.py`).

**The dashboard reads and nothing else.**

- `DashboardApp.handle` answers 405 to every method but GET; the server defines `do_GET` only
  and checks the `Host` header (`host_allowed`, `make_dashboard_server`,
  `orchestrator/dashboard/server.py`). Every HTML page carries `DASHBOARD_CSP` with
  `script-src 'none'` and `frame-ancestors 'none'` (`orchestrator/dashboard/preview.py`).
  [Security](../../specs/security.md) and [CLI](../../specs/cli.md#evaluated-readers) say the
  routes are read-only and "must not execute `resume`, `report`, tmux, provider CLIs, shell
  commands, or child processes".
- The command model has a `tmux` slot, `CommandSet.tmux`, and `CommandBuilder.build` always
  leaves it empty (`orchestrator/dashboard/commands.py`).
- The run page of branch `opvis/t7` has the tabs Activity, Prompt, Result and Errors (`TABS`,
  `orchestrator/dashboard/run_page.py`) and reloads a live run's page every 5 seconds (`page`,
  `orchestrator/dashboard/file_pages.py`). A reload would discard text being typed into a form.

**Records.**

- The memo refuses a record with an unknown field (`_shape`,
  `orchestrator/workflow/evaluated/memo_reducer.py`); a commit of a plain provider call may carry
  no `proof`.
- A person's answer to a durable host request is written by a separate command under the run
  writer's lock while the run is suspended; "No remote approval service or dashboard write
  endpoint is introduced"
  ([Security](../../specs/security.md#durable-host-input-and-python-authoring-target-240)).
  A running run holds that lock, so a second process cannot take it to message a live call.

**What was learned before.** Two retired features sent text to running providers
([salvage record](live_provider_supervision_and_peers_salvage.md#reusable-design-decisions)).
Their findings: text typed into a running client did not reach the turn in progress (Claude
handled it after the answer, Codex queued it); declared submit keys changed between client
versions; a client can stop at a trust prompt in a new directory; and "A provider-native duplex
protocol was out of scope and never probed". Their delivery vocabulary claims only what was
proved: `recorded`, `offered`, `offer_failed`. This design uses the unprobed route (the CLI's own
input stream) and keeps that vocabulary.

### What The CLIs Offer

| CLI | A headless mode that keeps input open | Continue a finished conversation | Fork it |
| --- | --- | --- | --- |
| `claude` | *Help:* `--input-format stream-json`, "realtime streaming input", only with `--print`; `--replay-user-messages` re-emits each message read from stdin on stdout "for acknowledgment" | *Help:* `-r, --resume [value]`. Print mode saves sessions unless `--no-session-persistence` is given (that flag's help) | *Help:* `--fork-session`: "create a new session ID instead of reusing the original" |
| `codex` | None in `codex exec --help`: the prompt is an argument or is "read from stdin"; there is no input-format option. `codex queue --thread <id> --message <text>` queues "a message for an existing session"; whether a running `codex exec` reads the queue is not stated | *Help:* `codex resume [SESSION_ID]`, `codex exec resume` | *Help:* `codex fork [SESSION_ID]`, `codex exec fork <SESSION_ID>` |
| `agy` | *Help:* `--input-format stream-json` "reads one NDJSON message per line from stdin and runs a turn for each; it requires --output-format stream-json" | *Help:* `--conversation`: "Resume a previous conversation by ID" | None in `agy --help` or `agy conversations` (list, clean, compact) |

All three also have an interactive client (the default command of `claude` and `codex`;
`agy --prompt-interactive`), which is what the tmux mode types into.

### Not Established

`--help` does not answer these. Each is settled by one bounded live check, listed under
[Gated Live Checks](#gated-live-checks); none is assumed by a contract.

- **Claude input.** The shape of an input line; the shape of a re-emitted message; whether a line
  written during a turn joins that turn or waits for it to end (the retired probe saw typed text
  wait); whether the process exits when its input reaches end of file; whether a later `result`
  line's usage is cumulative.
- **`agy` input.** How `--print`, which takes the prompt as its value, combines with stream
  input; the shape of an input line; exit at end of file.
- **Codex.** Whether `codex queue` reaches a running `codex exec`; whether `codex fork` accepts a
  session that `codex exec` made.
- **Forks.** Whether a fork leaves the original conversation's stored file unchanged (Claude,
  Codex), and whether a session can be forked while its call still runs.
- **An attached tmux client and a phased attempt.** That a read-only client attached to a phased
  call's server leaves the attempt's shutdown proof intact is inferred from reading
  `close_reserved_server`, not run.

## The Prerequisite: A Call Whose Input Stays Open

**I1. `run` and `resume` take `--chat`.** In such an invocation, a plain provider call (effect
class `provider`) is launched as an *open-input call* when its template is a built-in whose
prompt already travels on standard input and whose CLI has a streaming input format. Today that
is `claude_unrestricted_workspace`. Its command is the template's metered command plus the CLI's
input flags (`--input-format stream-json --replay-user-messages`), and its standard input stays
open. Every other call, and every call of an invocation without `--chat`, launches as today.

- The flags live in the per-CLI table that already holds each CLI's structured-output flags
  (`_TRANSPORTS`, `registry.py`). The registry resolves the call to this command at launch, the
  way run visibility's M1 resolves the metered twin. M1 need not have landed: open input uses
  the metered command whether or not it is the default.
- The spend cap and the usage reader treat the call as metered, which it is.
- Template data does not change, so the program digest, a step's input digest and an agent's pin
  do not change. `--chat` belongs to the invocation, like `--quiet`: a run started without it can
  be resumed with it, and the reverse.
- An experiment launcher never passes `--chat`; its calls cannot be messaged.

**I2. The prompt is the first input line.** The runtime writes the composed prompt as one user
message in the CLI's input format, then keeps the pipe. `prompt.txt` holds the same bytes as
today. The exact line format is pinned from a capture (gate G1), as the transport readers are.

**I3. The input closes when the conversation is idle and no message waits.** The runtime closes
the call's input when the stream shows that every line it wrote has been answered and no message
is waiting to be written. The process then exits by itself, and its exit code and `result.json`
decide the outcome exactly as today.

| Transport | "Every line answered" is read as | Rests on |
| --- | --- | --- |
| Claude | every written line has been re-emitted, and a `result` event follows the last re-emission | `--replay-user-messages` (help); shape from G1 |
| `agy` | as many `result` events as lines written | "runs a turn for each" (help) |

The rule does not depend on whether a line written during a turn joins that turn or starts the
next one.

**I4. A call nobody messages behaves as before.** It commits the same value and leaves the same
files, plus `messages/` and its `closed` marker (O2). It ends when its first turn ends; the
runtime does not wait for a person.

**I5. An unreadable stream closes the input at once.** If the transport cannot be decoded, the
runtime cannot know that the conversation is idle. It closes the input, the call ends as a
one-shot call, and messages not yet written are `not_delivered`.

**I6. The limits of a call are unchanged.** One `:timeout-sec` bounds the whole call, operator
turns included. A timeout or a signal ends the call's process tree (run visibility P1). A spend
cap is checked before the call, as today, and `usage.json` reports the call with its operator
turns.

What is missing today is exactly four things, the first four rows of
[Where It Lands](#where-it-lands): the input flags per CLI, an input that stays open after the
prompt, the line format and idle rule per transport, and the invocation flag.

### Why Not The Terminal Mode

An author can already select the interactive mode (see above); nothing is missing to reach it.
It still cannot be the prerequisite, and extending it is not the smallest design.

- **It reaches one CLI in one delivery mode.** Phased delivery, Codex, by author opt-in per call.
  A Claude or `agy` client has never been shown to meet `interactive_terminal_turn_queue.v1`.
- **A TUI does not say when a turn ends.** A headless call ends when its process exits. An
  interactive client stays open. Phased delivery solves this with a second turn in which the
  agent runs a submit command; that turn is queued when the client starts, so a message offered
  later would run after the result was submitted.
- **A TUI call has no usage and no readable stream.** The runtime never reads pane text. A
  terminal-backed call would lose `usage.json`, the spend cap, `activity.txt` and the stall
  signal that run visibility just added.
- **It is fragile where a workflow must not be.** Submit keys and trust prompts differ by client
  and version (salvage record).

Stream input alone, on the other hand, has no TUI to show. That is why two mechanisms appear in
this design, and why only one is built: stream input carries messages; the terminal mode is only
*read* where it already runs (A3, W1).

## Operator Messages

An *operator message* is text a person sends to a live call.

**O1. One command sends a message.**
`orchestrator message RUN_ID TEXT [--step IDENTITY] [--by NAME] [--state-dir DIR]` sends `TEXT` to
the live attempt of the named step. Without `--step` it addresses the only in-flight call that
accepts messages, and refuses when there are none or several. It prints the outcome and exits 0
when the message was `offered`, 1 otherwise (it waits up to 10 seconds for the run to answer).
It takes no lock. Access is what the operating system gives: whoever may write in the run
directory may send, as with `input answer`. The dashboard's form (B2) calls the same function.

**O2. A message is a file in the attempt directory, and no file is rewritten.** An open-input
call's attempt directory has a subdirectory `messages/`, created by the runtime at launch, mode
`0700`. Its presence means "this attempt accepts, or accepted, messages".

| File | Written by | Content |
| --- | --- | --- |
| `messages/NNNN.json` | the sender, atomically and exclusively | `{"schema_version": "operator_message.v1", "text", "by", "via": "cli" or "dashboard", "sent_at"}`; `NNNN` is the next free number from `0001` |
| `messages/NNNN.outcome.json` | the runtime, exclusively | `{"status": "offered" or "not_delivered", "reason", "at"}` |
| `messages/closed` | the runtime, exclusively, when it decides to close the input | empty |

**O3. Delivery is at most once, in number order, and claims only what was done.** The runtime
looks for new message files twice a second. For each, in order, it writes the text to the call's
input as one user message and then writes the outcome `offered`. When it decides to close the
input it first creates `closed`, then looks once more: a message that arrived before that look is
still written, and the runtime waits for the conversation to be idle again. A sender refuses when
`closed` exists (`input_closed`), and when the row is not in flight in a run whose writer holds
the run lock (`call_not_running`; the `run.lock` probe every reader uses for a run's status).

| State | Meaning |
| --- | --- |
| `recorded` | the message file exists and has no outcome yet |
| `offered` | the runtime wrote it to the call's input. Nothing is named seen or understood |
| `not_delivered` | it was not written; `reason` is `input_closed`, `stream_unreadable` or `write_failed`. A message with no outcome beside a `closed` marker reads the same way |

The text is data. It is JSON-encoded into one input line and cannot add a line, a flag or an
argument. Limits: UTF-8, no NUL, at most 8,000 bytes; at most 100 messages per attempt.

**O4. The readable stream shows a message where it was offered.** When a message is offered, the
runtime appends one entry to `activity.txt` and, unless quiet, to the console:
`Operator (<by>): <text>`, sanitized as assistant text is. Re-emitted user messages are not
printed a second time.

**O5. The step's contract and the memo are unchanged.** The call must still write its typed
result; a call that was told to stop and writes none fails as today. The memo gains no field and
no record. The messages are evidence beside the attempt, like `usage.json`:

- **Input digest.** Messages are not part of it. A committed step that was steered is reused by
  `resume` like any commit.
- **Resume.** An attempt that stopped before its commit is discarded and run again, as for any
  provider call. The new attempt receives none of the old attempt's messages; they stay with
  the old attempt, and workspace changes of the first try remain.
- **Invalidate.** Unchanged. A plain provider call can be invalidated; it then runs again
  without the messages.
- **Replay and the read model.** Unchanged; no row carries message text.

**O6. `report` and the dashboard say that a step was steered.** For each provider-class row,
`report` counts the message files of its attempts and prints
`operator messages: 2 offered, 1 not delivered (attempt 1)`; the JSON form carries the same
counts per step and for the run. The Chat tab lists each message with its state.

## Which Calls Each Level Reaches

"Reason" is the text the tab shows instead of a control; the reasons are a closed list
(A2). A cell marked *gate* opens when the named live check passes.

| Call | Live: level 1 | Live: level 2 | Live: level 3 | Ended: levels 1 and 3 |
| --- | --- | --- | --- | --- |
| Plain call, `claude_unrestricted_workspace`, run with `--chat` | follow and message commands | **yes** | no terminal exists; the tab is the level 2 chat | `claude --resume ID --fork-session` |
| The same, run without `--chat` | follow command; reason `run_without_chat` | no | no | as above, when the call had a transport |
| Plain call, other Claude templates (prompt in argv) | follow command; reason `prompt_in_argv` | no | no | as above |
| Plain call, `agy` | follow command; reason `prompt_in_argv` | no (*gate G2*) | no | `agy --conversation ID`, the same conversation |
| Plain call, Codex templates | follow command; reason `cli_reads_prompt_once` | no (*gate G3* may open it through `codex queue`) | no | `codex fork ID` |
| Agent turn (Claude or Codex adapter) | follow command; reason `agent_turn` | no | no | the fork command, after *gate G4* |
| Phased call (`:delivery :phased`, Codex) | `tmux ... attach -r` | no; reason `phased` | **its screen, read-only** | none; reason `no_session_id` |
| OMP call | follow command where it has a stream; reason `no_open_input` | no | no | none |
| Command, run reference, host request, agent allocation | reason `not_a_provider_call` | | | |

A call that ran without a transport (an unmetered plain template before M1) recorded no session
id: its ended state shows the reason `no_session_id`.

## Level 1: The Command

**A1. The run page has a fifth tab, Chat.** `tab=chat` selects it; Activity stays the default.
For the selected row it shows, in order: one state line; the readable stream exactly as Activity
shows it; the messages the row's attempts received, each with its state (O3); and the commands
that apply. For a row that has ended and received no message, the tab is the Activity view plus
the continue command, which is what the owner asked for.

**A2. The state line gives one reason when the row cannot be messaged.** The reasons are:
`run_without_chat`, `prompt_in_argv`, `cli_reads_prompt_once`, `agent_turn`, `phased`,
`no_open_input`, `not_a_provider_call`, `input_closed`, `call_ended`, `no_session_id`,
`no_tmux`. Each is shown as one sentence that says what to do when something can be done (for
`run_without_chat`: stop the run and `resume --chat`). No control is shown that cannot work.

**A3. A live row shows how to follow it, and how to reach it.**

- Every live row with a stream: `tail -f <path>`, the path `report` prints (R3).
- A row that accepts messages: the `orchestrator message` line of O1, with the run id and the
  step filled in and a placeholder for the text.
- A live phased row:
  `tmux -S /tmp/<namespace>/tmux.sock attach -r -t <namespace>:provider-interactive`, built from
  the reservation in its `phased-attempt.json` and the window name `start_pane` gives the
  client. The attach is read-only. A person who attaches read-write by hand types outside the
  run's record, as a person who edits workspace files during a run does.

**A4. An ended row shows how to continue its conversation without changing the run.** When the
attempt's stream names a native session id, the tab prints one command, to be run in the call's
launch directory:

| The call ran on | Command | A later step of the run can read the original? |
| --- | --- | --- |
| Claude, plain call or agent turn | `claude --resume <id> --fork-session` | An agent's next turn does; the fork gets a new session id |
| Codex, plain call or agent turn | `codex fork <id>` | An agent's next turn does; the fork is a new session |
| `agy`, plain call | `agy --conversation <id>` | No: `agy` calls cannot be agent turns, and the run never reads a plain call's conversation again. The tab says it continues the same conversation |

- The per-CLI command lives in the registry's per-CLI table, beside the transport flags. The
  command carries no permission-bypass flag: the operator's own defaults apply.
- The id is read by the transport's own codec from the head of the attempt's `stdout.txt`. It is
  shown only when it is a plain token, and the command is shell-quoted. The view does not change:
  it still carries no locator. Printing the id on this tab is
  [decision 3](#decisions-for-the-owner).
- **Agent turns wait for gate G4.** If a fork touched the original's stored file, the agent's
  next turn would refuse with `agent_session_diverged`, and a committed turn cannot be
  invalidated: the run could not continue. Until G4 shows that a fork leaves the original
  unchanged, an agent turn's row shows the reason `agent_turn` in place of the command.
- The continued conversation is the operator's own. It is not part of the run and is not
  recorded there. It runs in the same directory and can change workspace files.

**A5. Level 1 changes no posture.** No route is added except the query value. The dashboard
stays read-only, runs nothing and serves no script. It newly reads, under `effects/`: the head
of a selected attempt's `stdout.txt` (for the id only), its `phased-attempt.json` and its
`messages/`.

## Level 2: The Message Box

**B1. `dashboard --chat` turns the write path on.** Without the flag the dashboard is exactly
what it is today. With it, the security rules S1 to S8 apply to every route.

**B2. The Chat tab of a row that accepts messages has a form.** One text area and one button,
posting to `/runs/<workspace>/<run>/chat/messages` with the step, the attempt the page showed
and a form token. The server calls the function behind `orchestrator message` with
`via: "dashboard"` and answers `303` back to the tab. A message is never sent to another attempt
than the one the form was shown for: if that attempt has ended, the answer is the tab with the
reason `call_ended` and nothing is written.

**B3. Typing is not interrupted.** The page with `tab=chat` does not reload itself. The readable
stream sits in a frame, `/runs/<workspace>/<run>/chat/stream?step=<identity>`, which reloads
every 3 seconds while the row is live. Its reload address ends in a fragment that names the
stream's last line, so the browser shows the end. The reply to a message appears there. This
needs no script.

**B4. Without `dashboard --chat` the tab shows the command instead.** The `orchestrator message`
line of A3 does the same from a terminal, with no web write path at all.

## Level 3: The Terminal In The Tab

**W1. The tab shows a terminal where one exists.** With `dashboard --chat`:

- a live phased row shows its pane's screen, read-only;
- an ended row that has a continue command (A4) has a button, "Open terminal", which runs that
  command in a terminal the dashboard owns and shows its screen.

A live open-input call has no terminal; its tab is the level 2 chat, and says so.

**W2. tmux renders the screen; the browser shows text.** The screen is the pane's visible text as
tmux prints it (`capture-pane`), escaped, in a frame that reloads every second:
`/runs/<workspace>/<run>/chat/screen?step=<identity>`. tmux is the terminal emulator. The browser
runs no script and holds no connection open. The first form has no colors, about one second of
delay, no mouse, and shows what the pane shows; a link serves the pane's last 2,000 lines.

**W3. Input is a line or a named key.** For a terminal the dashboard owns, a form posts to
`/runs/<workspace>/<run>/chat/keys` either a line of text (pasted literally, then Enter) or one
key from a closed set: Enter, Escape, Tab, Up, Down, Left, Right, Ctrl-C. The paste and key
operations are the ones `_TmuxInteractiveTerminalBackend` already has (`offer_literal`,
`offer_keys`); its key map, which holds Enter and Tab, grows by the others. A phased call's pane
gets no input form.

**W4. The dashboard owns what it starts, and nothing outlives it.** "Open terminal" posts to
`/runs/<workspace>/<run>/chat/terminal`. The dashboard starts one tmux server per terminal on a
private socket in a new `0700` directory under `/tmp`, with one session running the continue
command's argv in the call's launch directory, with the environment a workflow call of that
template gets. At most two terminals exist at once. A terminal ends when the operator presses
End, when its command exits, after 30 minutes without a request for its screen, and within 5
seconds of the dashboard's exit however the dashboard ended. Nothing about a terminal is written
to the run.

**W5. The same session can be opened in a real terminal.** The tab prints
`tmux -S <socket> attach -t <session>` for a terminal the dashboard owns, for full fidelity.

**W6. Level 3 adds no dependency.** Without `tmux` the tab shows the reason and the level 1
command. What each added piece costs:

| Piece | Cost |
| --- | --- |
| What serves the screen | One GET route on the existing `http.server`, reloaded by its own page; no connection is held open |
| What renders the terminal | The `tmux` binary, which the interactive mode already needs and the dashboard did not; one `capture-pane` per reload |
| What takes input | Two POST routes (`chat/terminal`, `chat/keys`); pasted lines and eight named keys, not a key stream |
| What owns the processes | One dashboard module that starts and ends tmux servers; the dashboard was stateless before |
| Scripts, vendored files, Python packages | None |
| What the operator gives up | Colors, sub-second response, mouse; W5 gives them back in a real terminal |

## Security

A message steers an agent that runs with permission checks bypassed. The ability to send one is
the ability to run code as the operator, and a terminal is that directly. Both get one posture,
designed as if the network were hostile.

**S1. Off by default.** No write route, no credential and no child process exist unless the
dashboard was started with `--chat`.

**S2. Loopback only, with no override.** `dashboard --chat` with a host other than `127.0.0.1`,
`::1` or `localhost` prints why and exits 2 before binding. Remote use is an SSH port forward.
The read-only dashboard keeps today's `--host`.

**S3. A per-launch credential guards every route.** At startup the dashboard draws a 256-bit
secret, keeps it in memory only and prints it once, in the address to open. Under `--chat` every
request must carry it as HTTP Basic credentials, compared in constant time; any other request
gets 401. Basic credentials are scoped to the origin, port included, and travel in a header, so
they reach no other server on this machine and no log line. A cookie would do neither: browsers
send a `127.0.0.1` cookie to every port.

**S4. A write must be a same-origin form post.** POST only; a form-encoded body of at most
16 KiB; an `Origin` header that names a loopback host with the dashboard's port (a missing one
is refused); a hidden token that is an HMAC, under the launch secret, of the run, the step and
the attempt; and today's `Host` check. A request that fails any check gets 403 and writes and
starts nothing.

**S5. A write can do three things.** Create one message file through the function of O1; open
or end a terminal of W4; send a line or one named key to a terminal the dashboard owns. The step
is looked up among the run's rows. Nothing from a request becomes an argument, a path or an
environment variable: a terminal's command is built by the server from the run's records, and a
message's text is data (O3).

**S6. What stays forbidden.** The dashboard never runs `resume`, `invalidate`, `report` or
`input answer`, never a shell and never a command a request names. It writes no file but a
message file. It serves no script: `script-src 'none'` stays on every page. It makes no external
request and cannot be framed by another origin. If a script is ever admitted
([decision 4](#decisions-for-the-owner)), it is one file the dashboard serves itself, on the
terminal page only, under `script-src 'self'`: never inline and never from the network.

**S7. The content policy changes by two frames.** Under `--chat` the run page adds
`frame-src 'self'` and `form-action 'self'`; the two frame routes (`chat/stream`, `chat/screen`)
send `frame-ancestors 'self'` in place of `'none'`. Every response adds
`Referrer-Policy: no-referrer`, `Cache-Control: no-store` and
`Cross-Origin-Resource-Policy: same-origin`.

**S8. Provider credentials never enter a page.** The dashboard reads no credential and passes
none. A provider CLI started in a terminal finds its own login, as it would from the operator's
shell.

**S9. The session id on the tab authorizes nothing by itself.** It names a conversation in the
provider's home directory on this machine. Under `--chat` the page that shows it requires the
credential; without `--chat` it is shown to whoever can open the read-only dashboard, which is
[decision 3](#decisions-for-the-owner).

## Where It Lands

| Work | Existing owner to extend |
| --- | --- |
| Input flags and continue command per CLI | The per-CLI table of `orchestrator/providers/registry.py` |
| Keeping the input open; writing a line | `_execute_controlled_invocation` and the stdin writer, `orchestrator/providers/executor.py` |
| Framing a user line; the idle rule | The transport codecs: `session_transport_claude.py`, later `session_transport_agy.py` |
| `--chat` on `run` and `resume` | `orchestrator/cli/main.py`, carried like `stream_output` |
| Message files: send, scan, outcome, counts | One new module beside `attempts.py` in `orchestrator/workflow/evaluated/`, used by the launch, the command, `report` and the dashboard |
| The tab, the reasons, the commands | `run_page.py`, `commands.py` (the `tmux` slot) on the page of `opvis/t7` |
| Credential, POST, frames | `orchestrator/dashboard/server.py`, `preview.py` |
| Terminals the dashboard owns | One new module in `orchestrator/dashboard/` |

## What This Makes Harder

- **The prerequisite.** A third command per CLI (plain, metered, open input), with its argv pins
  in tests. The idle rule reads a vendor's stream and must follow it when it changes. Making
  open input the default later needs a live qualification per CLI.
- **The record.** The mark that a step was steered lies beside the attempt, not in the memo. A
  run that is copied without its attempt directories loses it. If steered runs must ever be
  excluded by authority, the commit needs a digest of the messages, which is a memo format
  change.
- **Level 1.** The rule "never the locator" gains one exception to keep narrow. The per-CLI
  continue command must follow each CLI.
- **Level 2.** The dashboard can no longer be described as read-only. Every later route must say
  whether it needs the credential.
- **Level 3.** The dashboard owns processes and must clean them up. tmux becomes a dependency of
  one dashboard feature. The text screen's limits will create pressure for a real terminal
  emulator.

## Spec Impact

| Contract | Spec text that changes |
| --- | --- |
| I1 to I6 | `specs/providers.md`: the open-input command of a template, when it is used, the prompt as first input line, when the input closes. `specs/cli.md`: `--chat` on `run` and `resume` |
| O1 | `specs/cli.md`: the `message` command, its refusals and exit statuses; the list of public commands |
| O2 to O5 | `specs/state.md` (attempt directories: `messages/`, written partly by a process that is not the run writer; what resume does with it) |
| O4, O6 | `specs/observability.md` (the operator entry in the readable stream; the report's counts) |
| A1 to A5 | `specs/cli.md` (evaluated readers: the fifth tab, the reasons, the commands, what the page reads under `effects/`) |
| B1 to B4, W1 to W6 | `specs/cli.md`: `dashboard --chat`, the five `chat/` routes; the rule that routes "must not execute ... tmux, provider CLIs ... or child processes" becomes a rule about the dashboard without `--chat` plus the closed list of S5 |
| S1 to S9 | `specs/security.md`, dashboard content isolation: the read-only rule holds without `--chat`; the credential, the write checks, the frame policy. The sentence that durable host input has no dashboard write endpoint stays true and is said to stay true |
| all | `docs/capability_status_matrix.md`: the dashboard row; a row for open-input calls and operator messages |
| D3 of run visibility | The panel has five tabs |

## Evidence Required Before Promotion

Every contract becomes `Implemented` on tests that use stand-ins on a closed `PATH` and no real
provider.

| Contracts | Stand-in | What the test shows |
| --- | --- | --- |
| I1, I2, I4 | `tests/stand_in_kit.py`, a new mode `converse` installed as `claude`: it reads input lines, answers each from a captured stream ending in `result`, and exits at end of file | With `--chat` the argv has the input flags and the first line carries the prompt; without it argv is unchanged; the committed value, the program digest and the attempt files (but for `messages/`) equal those of a run without the flag |
| I3, I5, I6 | the same, with modes that answer late, emit an undecodable line, or never exit | The input closes only when idle; an undecodable stream closes it at once; a timeout ends the process tree |
| O1 to O4 | the same, through `main()` | A message sent while the stand-in blocks is `offered`, appears once in `activity.txt` and reaches the stand-in as one line; a message after `closed` is refused; two senders get two numbers; a killed run answers `call_not_running`; text with a newline, a quote or a control character arrives as data |
| O5, O6 | the same | Kill mid-call and `resume`: attempt 2 receives nothing from attempt 1 and commits; `invalidate` reruns without messages; `report` prints the counts |
| A1 to A5 | `DashboardApp.handle` over stand-in runs; `tests/agent_session_shims.py` for agent turns; `tests/fixtures/providers/fake_phased_interactive.py` for a phased row | Each row kind of the reach table shows its command or exactly one reason; an agent turn shows no fork command before G4; the id is quoted; no response carries a script or a write route |
| B1 to B4, S1 to S7 | a real `make_dashboard_server` on a loopback port and the `converse` stand-in | Without `--chat`, a POST is refused and pages are as today. With it: no credential 401; wrong or missing `Origin` 403; wrong token 403; a body over the limit 403; a good post creates one message file and nothing else; a post for an ended attempt writes nothing; `--host 0.0.0.0` exits 2 |
| W1 to W6 | a stand-in interactive client installed as `claude` (prints a prompt, echoes each line), real `tmux` as the phased tests use it | "Open terminal" starts exactly the continue command in the launch directory; the screen frame shows its output; a posted line and each named key reach it; End, exit, idle expiry and a killed dashboard each leave no process and no socket; a third terminal is refused; a phased row's screen is shown and its pane gets no input |

The acceptance check of the whole, on a stand-in run: a person opens the Chat tab of a running
call, sends "stop after the first file", sees the entry and the reply in the stream, sees the
step commit, and finds the message in `report`.

### Gated Live Checks

Each is provider spend. None is approved by this page; each needs its approval, model, caps and
ledger entry in the plan before its first call. A check that fails stops its tranche and returns
the finding to design.

| Gate | Establishes | Calls (cap) | Needed by |
| --- | --- | --- | --- |
| G1 | Claude stream input through the public command line with `--chat`: line shapes, re-emission, a line written mid-turn, exit at end of file, usage over two turns | 2 `claude-haiku-5-5` calls at effort `low`, one more on an infrastructure failure; USD 0.50 priced | Calling I1 to I6 `Implemented` for Claude |
| G2 | `agy` stream input: how print mode takes the first prompt, line shape, exit at end of file | 2 `agy` calls on its default model at effort `low` | Extending I1 to `agy` |
| G3 | Whether `codex queue` reaches a running `codex exec` | 2 `gpt-6-luna` calls at effort `low` through the Codex CLI's ChatGPT login | Any level 2 reach for Codex |
| G4 | A fork leaves the original's stored file byte-identical, and `codex fork` accepts a session `codex exec` made | 2 `claude-haiku-5-5` and 2 `gpt-6-luna` calls at effort `low` | The fork command on agent turns (A4) |

## Out Of Scope

- **A TUI for a live headless call.** Not designed. Claude's `--bg` and `claude attach` (help)
  may give a vendor-native way to attach to a running session; help does not say how a
  background session reports completion or usage, or who owns its process.
- **Messages to agent turns.** The completion proof counts turns. Lifting it means an adapter
  rule that accepts the attempt's recorded operator turns, in the recovery code of Agent
  Sessions, with its own design.
- **Messages to a phased call**, for the reason under [the terminal mode](#why-not-the-terminal-mode).
- **Stopping a turn to redirect it** (the retired "steer": cancel at a proven boundary, resume
  with the guidance). Its executor pieces remain, but it makes a second launch whose input is
  not the step's input.
- **Any control action from the dashboard** other than the three of S5: no resume, no
  invalidate, no answer to a host request.
- **A chat client in the terminal** that follows the stream and sends typed lines in one
  program. `tail -f` and `orchestrator message` do it in two.
- **Colors, mouse and scrollback in the tab's terminal**, and a typed-key stream.
- **Operator identity.** `by` is attribution, as in durable host input, not authentication.

## Decisions For The Owner

Only what the coordinator cannot decide.

1. **A dashboard that can write (level 2).** Recommended: accept as designed in S1 to S7: off by
   default, loopback only with no override, a per-launch credential on every route.
   Alternative: keep the dashboard read-only for good; `orchestrator message` and the level 1 tab
   then give level 2's function from a terminal, with no web write path.
2. **A dashboard that starts processes (level 3)**, including a provider CLI on the owner's
   subscription when "Open terminal" is pressed. Recommended: accept under the same flag and
   rules. Alternatives: a second flag for terminals only; or stop at level 2, where the level 1
   command already continues a conversation in the operator's own terminal.
3. **A native session id shown on the Chat tab**, inside the continue command, including on the
   read-only dashboard. It is an exception to "never the locator" and to the reason given on
   2026-11-11 for not linking raw streams. Recommended: accept, for this tab only. Alternative:
   show the command only under `--chat`, behind the credential.
4. **No script and no vendored terminal emulator.** Recommended: ship level 3 as text screens.
   The alternative, for full fidelity, is `xterm.js` (one vendored file of roughly 300 KB under
   the MIT licence; the figure is from memory, not measured), a pseudo-terminal per session, a
   streaming route and `script-src 'self'` on one page. Decide after using the text form.
5. **Provider spend for gates G1 to G4**, at most 11 calls in all. Recommended: approve G1 with
   the prerequisite's tranche; the others when their tranche is reached.

## Open Questions

1. Should open input become the default, with a `--no-chat` for unattended launches, once G1 has
   passed? This page assumes opt-in.
2. Should the tab list the messages of earlier attempts of a row, or only of the latest? This
   page assumes all, grouped by attempt.
3. Should a failure message of a steered attempt say that it was steered? `report` already does.

## Alternatives Rejected

- **Terminal-backed ordinary calls.** See [Why Not The Terminal Mode](#why-not-the-terminal-mode).
- **A socket owned by the run for messages.** It gives a synchronous answer, but the retired
  peer endpoint was a socket in `/tmp` that identified and did not authenticate, and a socket
  needs a lifecycle. Files in the attempt directory inherit the run's permissions and are their
  own record.
- **A second process inside one attempt** that resumes the session with the message after the
  first exits. Attempt files are created exclusively per launch, and usage over two processes
  would need summing.
- **The mark in the memo.** The reducer refuses unknown fields; a new field is a format change
  for a fact that no replay needs.
- **A cookie, or a token in the address.** A cookie on `127.0.0.1` reaches every port; a token
  in the address reaches the request log and the history.
- **A WebSocket.** The standard library has none; hand-written framing or a dependency, for a
  connection the text screen does not need.
- **A CLI verb that looks the session id up and starts the fork.** It keeps the id off the page
  but hides the vendor command the operator runs.
- **Duplex agent protocols** (`codex app-server`, marked experimental in its help; `agy acp`).
  Each is a second transport to qualify per CLI.

## Tranches

Ordered. Each is mergeable alone, with its spec text and matrix row in the same change, the
narrow selectors, the sampled suite and one end-to-end run through the public command line.
Tranche 3 does not depend on tranches 1 and 2 and can land first.

1. **Open input (I1 to I6).** The registry table, the kept-open input, the Claude line codec and
   idle rule, `--chat`. *Gate:* the I tests with the `converse` stand-in; an unattended `--chat`
   run equals a plain one. *Live gate G1* before the capability is called implemented for
   Claude. Needs the metered Claude command, not M1's default.
2. **Operator messages (O1 to O6).** The message module, delivery in the launch, the `message`
   command, the stream entry, `report`. *Gate:* the O tests through `main()`; kill and `resume`.
3. **Level 1 (A1 to A5).** The tab, the reasons, the commands. After `opvis/t7` is merged.
   *Gate:* the A tests; no response differs in headers from today's. The fork command on agent
   turns stays off until *live gate G4*. The continue command of plain calls shows on few rows
   until M1 makes plain calls metered.
4. **Level 2 (B1 to B4, S1 to S7).** `dashboard --chat`, the credential, the form and the
   stream frame. After tranches 2 and 3 and owner decision 1. *Gate:* the B and S tests against
   a real server; an independent security review of the diff.
5. **Level 3 (W1 to W6).** The terminal module, the screen frame, the keys form. After tranche 4
   and owner decision 2. *Gate:* the W tests with real tmux; no process survives any ending.
6. **`agy` and Codex reach.** `agy` open input after *G2*; a Codex route only if *G3* shows one.
   Each returns to this page for its contract lines first.
