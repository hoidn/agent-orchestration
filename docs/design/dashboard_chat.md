# A Chat Tab On The Run Page

**What this page is.** The design for a fifth tab, Chat, on the dashboard's run page, in two
levels: a command to copy (level 1) and a message box (level 2). It also designs the runtime
change level 2 needs: a provider call whose input stays open, so that a person can send it a
message while it runs. A terminal in the tab (level 3) is not built by this design;
[its section](#level-3-not-built-by-this-design) gives the reason and the owner's options.

**Status.** `Partially implemented`: level 1 (the Chat tab with its one reason and the commands
to copy) is built and stated in [`specs/cli.md`](../../specs/cli.md#evaluated-readers); the open
input, operator messages and the message box are designed, not built. The
[plan](../plans/2026-11-29-dashboard-chat-plan.md) orders the work and holds the ledger. The owner
asked on 2026-11-29: "could we have a 'chat' tab
where if the provider / agent is active we drop into chat/tui and are able to message the agent?
(if the step already completed this would be a noop or equiv to 'activity'". Statements about
today's code name the file and symbol they rest on. Statements about a provider CLI rest on its
`--help`, read on this machine (`claude` 2.1.332, `codex-cli` 0.172.0, `agy` 1.5.20). Statements
about Claude's stream input rest on two captured calls of that `claude`
([Claude Stream Input, As Captured](#claude-stream-input-as-captured)). What neither says is under
[Not Established](#not-established), and no contract assumes it. `codex` and `agy` were not
called. Until a tranche lands, the dashboard is read-only and a running call cannot
be sent anything; a person follows it with `tail -f` on the path `report` prints. This page is
not copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts I, O, A, B and S below. It consumes
without changing them: effect identity, the memo, resume and the read model of
[evaluated execution](workflow_lisp_evaluated_execution.md); the readable stream, the run page
and metering by default of [run visibility](run_operator_visibility.md) (V3, R1 to R3, D3, D4,
M1); the native-session rules of [Agent Sessions](workflow_lisp_agent_sessions.md); and the
session-id rule, the fork probes and the per-CLI fork table of
[Provider Calls From An Existing Session](provider_call_fork_session.md) ("the fork design"), to
whose table A4 adds one column. Each contract that
changes specified behavior names its spec section under [Spec Impact](#spec-impact); the spec
edit lands with the code.

## The Decision In Short

1. **The prerequisite is an open input, not a terminal.** A plain provider call is launched with
   its CLI's streaming input format and its standard input kept open. The runtime writes the
   prompt as the first message and may write more. The readable stream, usage, the process rules
   and the typed result stay as they are.
2. **A message is a file in the attempt, delivered by the run.** `orchestrator message` or the
   dashboard's form creates one file in the live attempt's directory. The run's own process,
   which holds the call's input, writes it to the call and records what it did.
3. **Level 1 shows commands and writes nothing. Level 2 lets the dashboard write one thing**, a
   message file, behind a flag, a per-launch credential and a loopback-only bind, with no script.

**What the owner should know first.**

- **No live call has a TUI.** The calls today's workflows make are headless on every provider,
  and this design keeps them so. For a live call, "chat" is the readable stream and a message
  box.
- **Messages reach one kind of call at first:** a plain call of `claude_unrestricted_workspace`
  in a run started with `--chat`.
- **Agent turns cannot be messaged.** Their completion proof counts turns; lifting that is a
  change to Agent Sessions with its own design.
- **Codex plain calls cannot be messaged.** `codex exec` reads its prompt once. The one candidate
  in its help, `codex queue`, speaks of resuming "the thread on the local daemon or selected
  --remote server", which points at app-server threads and not at `codex exec`: gate G3 will
  probably fail. What remains is `codex app-server`, an [owner decision](#owner-decisions).
- **`agy` waits for a live check** (gate G2).

## What Is True Today

*Help* marks a statement taken from a CLI's `--help`.

**Calls are one-shot.**

- The templates today's workflows use launch `claude -p ...` and `codex exec ...` with the prompt
  on standard input, and `agy ... -p ${PROMPT}` with it in argv (`claude_unrestricted_workspace`,
  `codex_unrestricted_workspace`, `agy`; `ProviderRegistry._load_builtin_providers`,
  `orchestrator/providers/registry.py`).
- A writer thread writes the prompt and closes the pipe, and an unexpected broken pipe cancels
  the call (`_write_controlled_stdin`, `orchestrator/providers/executor.py`). A composed call's
  `:timeout-sec` is optional
  ([Providers](../../specs/providers.md#evaluated-phased-provider-delivery-target-239)).
- A call whose stdout is a Claude, Codex or `agy` transport writes its readable stream to
  `activity.txt` (`launch_provider`, `orchestrator/workflow/evaluated/providers.py`), and its
  codec reads the native session id (`create_session_transport_accumulator`,
  `orchestrator/providers/session_transport.py`). A call bound to a built-in name launches its
  `<name>_metered` twin, which has the transport (`ProviderRegistry.plain_call`, run visibility's
  M1; `metered_templates`, `registry.py`). A call bound to `<name>_plain` has no transport, and
  so no `activity.txt` and no session id.

**The interactive tmux mode serves one consumer.**

- `InteractiveTerminalTurnQueueAdapter` (`orchestrator/providers/interactive_terminal.py`) runs
  a provider's interactive client in a private tmux server and offers it text and keys. Its only
  user is phased delivery (`EvaluatedPhasedBindings._compose`,
  `orchestrator/workflow/evaluated/phased_providers.py`), which an author selects with
  `:delivery :phased` on a `provider-result`
  ([recipe](../lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239)).
  That costs a fragment-backed prompt, a literal `:timeout-sec` and a template that declares
  `interactive_session_support`: among the built-ins only `codex`, though a template a workflow
  registers could (`register_from_workflow`, `registry.py`).
- It gives no usage (`no_transport`, `_preflight`) and no `activity.txt`
  ([State](../../specs/state.md#attempt-directories)); its backend "never reads or interprets
  pane text"; agent-valued calls and parallel workers are excluded. The result arrives in a
  second turn that the runtime offers as soon as the client has started
  (`PhasedProviderAttemptCoordinator._prepare_and_offer_initial`,
  `orchestrator/workflow/provider_phased_delivery/coordinator.py`). It has not run with a real
  provider at 2.39 or later ([capability matrix](../capability_status_matrix.md)).
- A live phased attempt records where its pane is: `phased-attempt.json` holds the reservation,
  and the socket is `/tmp/<namespace>/tmux.sock`, session `<namespace>`, window
  `provider-interactive` (`InteractiveTerminalReservation`,
  `orchestrator/providers/_interactive_terminal_lifecycle.py`; `start_pane`).

**Agent turns count turns.**

- Before a turn the native head must equal the predecessor's recorded position, else
  `agent_session_diverged` (`_head_or_refuse`, `orchestrator/workflow/evaluated/agent_turns.py`).
  A person who continues the same native session from a shell blocks the agent's next turn, and
  a committed turn cannot be invalidated
  ([Agent Sessions](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)).
- A turn completes only when the native store shows exactly one completed turn for the attempt
  (`_verify_completion`; `completed_turn`, `orchestrator/providers/native_store.py`). A second
  user message inside a turn fails that proof.
- The read model shows an agent turn's logical identities, "never the locator or position"
  (`orchestrator/workflow/evaluated/views.py`).

**The dashboard reads and nothing else.**

- `DashboardApp.handle` answers 405 to every method but GET and the server checks the `Host`
  header (`orchestrator/dashboard/server.py`); every page carries `DASHBOARD_CSP` with
  `script-src 'none'` and `frame-ancestors 'none'` (`orchestrator/dashboard/preview.py`).
  [CLI](../../specs/cli.md#evaluated-readers) says the routes "must not execute `resume`,
  `report`, tmux, provider CLIs, shell commands, or child processes".
- A run's command set holds `report` and `resume` (`CommandSet`); a step's Chat commands are
  built by `chat_state`, as inert text (both in `orchestrator/dashboard/commands.py`).
- The run page has five tabs (`TABS`, `orchestrator/dashboard/run_page.py`); the fifth, Chat, is
  level 1 of this design: one reason and the commands to copy, and it sends nothing. The page reloads a live
  run's page every 5 seconds (`page`, `orchestrator/dashboard/file_pages.py`), which would
  discard text being typed.

**Records.**

- The memo refuses a record with an unknown field (`_shape`,
  `orchestrator/workflow/evaluated/memo_reducer.py`).
- A running run holds the run writer lock (`status`,
  [State](../../specs/state.md#derived-view-statejson)), so a second process cannot take it to
  message a live call. For durable host input, "No remote approval service or dashboard write
  endpoint is introduced"
  ([Security](../../specs/security.md#durable-host-input-and-python-authoring-target-240)).
- `orchestrator prompt resume ID` continues only an OMP session that a run linked: its lookup
  requires `artifact_versions.omp_session` in the run's state (`_validate_state_artifact`,
  `orchestrator/prompt_session_lookup.py`), which the evaluated runtime does not write.

**What was learned before.** Two retired features sent text to running providers
([salvage record](live_provider_supervision_and_peers_salvage.md#reusable-design-decisions)).
Text typed into a running client did not reach the turn in progress, and "A provider-native
duplex protocol was out of scope and never probed". This design uses that unprobed route, and
their delivery states: `recorded`, `offered`, `offer_failed`.

### What The CLIs Offer

| CLI | A headless mode that keeps input open | Continue or fork a finished conversation |
| --- | --- | --- |
| `claude` | *Help:* `--input-format stream-json`, "realtime streaming input", only with `--print`; `--replay-user-messages` re-emits each message read from stdin on stdout "for acknowledgment" | *Help:* `-r, --resume [value]`; `--fork-session`: "create a new session ID instead of reusing the original" |
| `codex` | None in `codex exec --help`: the prompt is an argument or is "read from stdin". `codex queue --thread <id> --message <text>` queues "a message for an existing session" | *Help:* `codex resume`, `codex fork [SESSION_ID]`, `codex exec fork <SESSION_ID>` |
| `agy` | *Help:* `--input-format stream-json` "reads one NDJSON message per line from stdin and runs a turn for each; it requires --output-format stream-json" | *Help:* `--conversation`: "Resume a previous conversation by ID". No fork |

### Claude Stream Input, As Captured

Two calls of `claude` 2.1.332 were captured with the [G1a](#g1a-claude-stream-input-scripted)
script: `claude -p --output-format stream-json --verbose --input-format stream-json
--replay-user-messages`, with `--model claude-haiku-5-5 --effort low --permission-mode
bypassPermissions --max-budget-usd 0.25`, all of which the CLI accepted under a subscription
login. Call 1 sent one line. Call 2 sent a second line 3 seconds into a 20-second tool call of
its first turn. Each stream line was stored with its arrival time.

- **Input line.** `{"type":"user","message":{"role":"user","content":"<text>"},"parent_tool_use_id":null,"uuid":"<uuid>"}`,
  one JSON object per line, is accepted: each call ran its turn and ended with a `result` line
  with `"subtype":"success"` and an empty stderr.
- **Re-emission.** Every line sent, the prompt line included, comes back as a `user` line with
  the same `uuid`, the same `message`, `isReplay: true`, and `session_id` and `timestamp` added.
  It comes back when a turn takes the line up, not when the line is read: the prompt line just
  before the first reply, the second line 50 ms after the tool result. A `user` line that
  carries a tool result has another `uuid` and no `isReplay`.
- **Acknowledgment.** Each `result` line carries `user_message_uuids`, the uuids of the sent
  lines its turn consumed: one in call 1, both in call 2.
- **A line written while a tool runs joins the running turn.** Call 2 has one `result` line, with
  `num_turns` 2, and one reply that answers both lines. The second line did not wait for a turn
  of its own.
- **Exit.** The process does not exit while its input is open: after its `result` line it
  printed one more line and then nothing until its input was closed, 120 seconds later in call 1
  and 103 in call 2. It exits with status 0 about 0.3 seconds after the close.
- **Usage.** The `usage`, `modelUsage` and `total_cost_usd` of call 2's `result` line are the
  sums over both model requests of its turn, the request that consumed the second line included
  (`usage.iterations` lists the last request only).
- **Line syntax.** A line is a JSON object whose key order is not fixed: the first key of a
  `result` line is `duration_api_ms`, not `type`. A consumer parses each line; a match on a
  line's first bytes misses the `result` line.
- **Other lines.** The stream opens with `system` hook lines and a `system/init` line, 27 kB
  before the first reply in the captures, each carrying `session_id`. A `command_lifecycle` line
  with the sent line's uuid as `command_uuid` reports `queued` (26 ms after the second line was
  written), `started` and `completed`; the prompt line's `completed` follows the `result` line.
  No contract uses these lines.

### Not Established

- **Claude input: a second `result` line in one stream-input process.** No captured
  stream-input call has one. A one-shot call does: the seed-set recording
  (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`, `claude` 2.1.327) has three `result` lines, with `result_index` 0, 1 and 2, from
  turns the session started on its own, and each later line's `modelUsage` and `total_cost_usd`
  are running totals (output tokens 10,922, 11,113, 11,204; cost USD 0.0305, 0.0314, 0.0323),
  while `model_usage_since_last_result` holds the increment. Not established: what happens to a
  line written after the last tool round of a turn (whether it runs as a turn of its own, with
  its own `result` line), and whether the totals also accumulate across turns started by input
  lines in stream-input mode; gate G1b checks it. I3.2 and I6 hold either way. The input schema's
  optional `priority` (`now`, `next`, `later`), read from the binary's text, is not established
  and no contract uses it.
- **`agy` input** (G2): how `--print`, which takes the prompt as its value, combines with stream
  input; the line shape; exit at end of input.
- **Codex** (G3): whether `codex queue` reaches a running `codex exec`.
- **Interactive forks.** The fork design's probes fork without a terminal. That
  `claude --resume ID --fork-session` and `codex fork ID` also leave the source file unchanged is
  checked by A4.
- **A tmux client attached to a phased attempt.** That it leaves the attempt's shutdown proof
  intact is inferred from `close_reserved_server`, not run.

## The Prerequisite: A Call Whose Input Stays Open

**I1. `run` and `resume` take `--chat`.** In such an invocation, a plain provider call (effect
class `provider`) is launched as an *open-input call* when its template is a built-in whose
prompt already travels on standard input and whose CLI has a streaming input format. Today that
is `claude_unrestricted_workspace`: its metered command plus `--input-format stream-json
--replay-user-messages`, with standard input kept open. Every other call, and every call of an
invocation without `--chat`, launches as today.

- **M1 is a prerequisite.** Open input is one argument of M1's `ProviderRegistry.plain_call`,
  which already resolves a plain call to its metered command at the three places that read it.
  The input flags join the per-CLI table that holds the output flags (`_TRANSPORTS`).
- Template data does not change, so the program digest, a step's input digest and an agent's pin
  do not change. `--chat` belongs to the invocation, like `--quiet`: a run started without it can
  be resumed with it, and the reverse. An experiment launcher never passes it.
- Leaving out templates whose prompt is in argv (`claude`, `agy`) is a choice of scope, not a
  limit of those CLIs.

**I2. The prompt is the first input line.** The runtime writes the composed prompt as one user
message with a `uuid` of its own, then keeps the pipe. `prompt.txt` holds the same bytes as
today. The line is the captured input line: one JSON object, `type` `user`, the text as
`message.content`, `parent_tool_use_id` null, and the `uuid`.

**I3. The input closes at the end of a turn and never waits without limit.**

1. *No message was written.* The runtime closes the input at the first `result` event, whatever
   else the stream shows. The process does not end the call by itself: it stays alive while its
   input is open.
2. *Messages were written.* It closes the input at a `result` event once every written line has
   been acknowledged. A line is acknowledged when its `uuid` is in a `result`'s
   `user_message_uuids`. A line written while a turn runs joins that turn, so one `result` can
   acknowledge several lines. If a `result` has been seen and no stream event arrives for 30
   seconds, it closes the input anyway; lines not acknowledged keep the outcome `offered`.
3. *After the close.* The process exits by itself (in the captures, 0.3 seconds after the
   close, with status 0), and its exit code and `result.json` decide the outcome as today. A
   process may go on after the close: a recorded one-shot call ran two more turns of its own,
   woken by its background tasks (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`).
   The 10-second grace therefore counts from the later of the close and the last stream event:
   a process that is still alive and has printed nothing for 10 seconds after its input closed
   is ended as a timeout ends it (its process group), and the call fails
   (`provider_open_input_not_exited`). A process that keeps printing is bounded by
   `:timeout-sec` alone (I6).

**I4. A call nobody messages behaves as before.** By I3.1 its input closes when its first turn
ends, and it ends as a one-shot call would: when the CLI exits, after any turns it starts on its
own (I3.3). It commits the same value and leaves the same files, plus `messages/` and its `closed`
marker (O2).

**I5. An unreadable stream closes the input at once.** The call then ends as a one-shot call, and
messages not yet written are `offer_failed`.

**I6. The limits of a call are unchanged.** One `:timeout-sec`, when the author set one, bounds
the whole call, operator turns included; a timeout or a signal ends the call's process tree; a
spend cap is checked before the call. `usage.json` is read as today, from the last `result`
line (`_claude`, `orchestrator/providers/usage.py`). A `result` line covers every model request
of its turn, a message that joined the turn included, so a call whose stream has one `result`
line reports its whole usage. A stream with more than one `result` line reports the last line's
usage, complete, as the reader does for any Claude stream: in a recorded one-shot call with three
`result` lines each later line's `modelUsage` and `total_cost_usd` are running totals over the
call (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`, pinned by
`tests/experiments/test_seed_set_real_cli.py`). That the totals also run across turns started by
input lines is not established ([Not Established](#not-established)); G1b checks it, and if it
fails the reader is revised then.

**Why not the terminal mode.** An author can already select it; nothing is missing to reach it.
It cannot carry messages: its submit turn is offered at start, so a later message would run
after the result was submitted. What it lacks for ordinary calls is listed under
[level 3](#level-3-not-built-by-this-design), option (c). It is only *read* where it already
runs (A3).

## Operator Messages

An *operator message* is text a person sends to a live call.

**O1. One command sends a message.**
`orchestrator message RUN_ID TEXT [--step IDENTITY] [--by NAME] [--state-dir DIR]` sends `TEXT` to
the live attempt of the named step. Without `--step` it addresses the only in-flight call that
accepts messages, and refuses when there are none or several. It prints the outcome and exits 0
when the message was `offered`, 1 otherwise (it waits up to 10 seconds for the run to answer).
It takes no lock. Access is what the operating system gives: whoever may write in the run
directory may send, as with `input answer`. `by` and `via` are attribution, not proof: the
call's own agent can write into its attempt's `messages/`, and so keep its call open until the
limits of O3 or the timeout.

**O2. A message is a file in the attempt directory, and no file is rewritten.** An open-input
call's attempt directory has a subdirectory `messages/`, created by the runtime at launch, mode
`0700`. Its presence means "this attempt accepts, or accepted, messages".

| File | Written by | Content |
| --- | --- | --- |
| `messages/NNNN.json` | the sender, atomically and exclusively | `{"schema_version": "operator_message.v1", "text", "by", "via": "cli" or "dashboard", "sent_at"}`; `NNNN` is the next free number from `0001` |
| `messages/NNNN.outcome.json` | the runtime, exclusively | `{"status": "offered" or "offer_failed", "reason", "at"}` |
| `messages/closed` | the runtime, exclusively | empty. Created before the input closes and before every terminal record of the attempt: commit, failure, timeout and I5 |

**O3. Delivery is at most once, in number order, and claims only what was done.**

- The runtime looks for new message files twice a second. It decides from the numbers it has
  handled, kept in memory, never from outcome files: a failed outcome write cannot deliver twice.
- For each new file, in order, it writes the text to the call's input as one user message, then
  writes the outcome `offered`.
- A broken pipe or any other write error on an operator line never fails the call: the outcome is
  `offer_failed`, reason `write_failed`. Only the prompt line keeps today's rule.
- If the outcome cannot be written after the text was, the runtime cancels the call through the
  executor's existing path (`ProviderExecutionControl.request_cancel`). A steered result is never
  committed beside a record that denies the steering.
- After creating `closed` the runtime looks once more. A message that arrived before that look is
  still written, and the runtime waits for the next turn to end (I3).
- A sender refuses when `closed` exists (`input_closed`) and when the row is not in flight in a
  run whose writer holds the run lock (`call_not_running`).

| State | Meaning |
| --- | --- |
| `recorded` | the message file exists and has no outcome yet |
| `offered` | the runtime wrote it to the call's input. Nothing is named seen or understood |
| `offer_failed` | it was not written; `reason` is `input_closed`, `stream_unreadable`, `write_failed` or `call_ended`. A reader shows a message without an outcome as `offer_failed`, `call_ended`, when its attempt has a terminal record or its run is not live |

The text is data. It is JSON-encoded into one input line and cannot add a line, a flag or an
argument. Limits: UTF-8, no NUL, at most 8,000 bytes; at most 100 messages per attempt.

**O4. The readable stream shows a message where it was offered.** The runtime appends
`Operator (<by>): <text>` to `activity.txt` and, unless quiet, to the console, sanitized as
assistant text is. Re-emitted user messages are not printed a second time.

**O5. The step's contract and the memo are unchanged.** The call must still write its typed
result; a call that was told to stop and writes none fails as today. The memo gains no field and
no record, and replay and the read model do not change. The messages are evidence beside the
attempt, like `usage.json`:

- **Input digest.** Messages are not part of it. `resume` reuses a committed step that was
  steered like any commit.
- **Resume.** An attempt that stopped before its commit is discarded and run again, as for any
  provider call. The new attempt receives none of the old attempt's messages.
- **Invalidate.** Unchanged: the step runs again without the messages.

**O6. `report` and the dashboard say that a step was steered.** For a provider-class row with
message files, `report` prints `operator messages: 2 offered, 1 offer_failed (attempt 1)`, and
the JSON form carries the counts per step and for the run. A row without `messages/` prints
nothing, so the report of a run recorded before this design is byte-identical. The Chat tab
lists each message with its state.

## Which Calls Each Level Reaches

A reason is the text the tab shows instead of a control (A2). A cell marked *gate* opens when the
named live check passes.

| Call | Live: level 1 | Live: level 2 | Ended: level 1 |
| --- | --- | --- | --- |
| Plain call, `claude_unrestricted_workspace`, run with `--chat` | follow and message commands | **yes** | fork command |
| The same, run without `--chat` | follow command; reason `run_without_chat` | no | fork command |
| Plain call, other Claude templates | follow command; reason `prompt_in_argv` | no | fork command |
| Plain call, `agy` | follow command; reason `prompt_in_argv` | no (*gate G2*) | `agy --conversation`, which appends |
| Plain call, Codex templates | follow command; reason `cli_reads_prompt_once` | no (*gate G3*, expected to fail) | fork command |
| Agent turn (Claude or Codex adapter) | follow command; reason `agent_turn` | no | fork command, after the fork probes (A4) |
| Phased call (`:delivery :phased`) | `tmux ... attach -r` | no; reason `phased` | none; reason `no_session_id` |
| OMP call | follow command where it has a stream; reason `no_open_input` | no | none: `prompt resume` needs a link the evaluated runtime does not write |
| Command, run reference, host request, agent allocation | reason `not_a_provider_call` | | |

A plain call records a session id only when it ran with a transport: every call bound to a
built-in name does; a call bound to `<name>_plain`, or to a template the workflow registers,
does not. Without one, the ended row shows the reason `no_session_id`.

## Level 1: The Command

**A1. The run page has a fifth tab, Chat.** `tab=chat` selects it; Activity stays the default.
For the selected row it shows, in order: one state line; the readable stream exactly as Activity
shows it; the messages the row's attempts received, each with its state (O3); and the commands
that apply. For a row that has ended and received no message, the tab is the Activity view plus
the continue command.

**A2. The state line gives one reason when the row cannot be messaged.** The reasons are:
`run_without_chat`, `prompt_in_argv`, `cli_reads_prompt_once`, `agent_turn`, `phased`,
`no_open_input`, `not_a_provider_call`, `input_closed`, `call_ended`, `no_session_id`. Each is
shown as one sentence that says what to do when something can be done (for `run_without_chat`:
stop the run and `resume --chat`). No control is shown that cannot work.

**A3. A live row shows how to follow it, and how to reach it.**

- Every live row with a stream: `tail -f <path>`, the path `report` prints (R3).
- A row that accepts messages: the `orchestrator message` line of O1, with the run id and the
  step filled in and a placeholder for the text.
- A live phased row:
  `tmux -S /tmp/<namespace>/tmux.sock attach -r -t <namespace>:provider-interactive`. The path is
  built only from a reservation that `InteractiveTerminalReservation.from_dict` accepts, which
  checks the hex token, the namespace and the boot id; `phased-attempt.json` is a file the agent
  can write. The attach is read-only. A person who attaches read-write by hand types outside the
  run's record, as a person who edits workspace files during a run does.

**A4. An ended row shows how to continue its conversation.** When the attempt's stream names a
native session id, the tab prints `cd <launch directory> && <command>`. The command is the
interactive column of the fork design's per-CLI table (its D2), which this design adds:

| The call ran on | Interactive command | The original conversation |
| --- | --- | --- |
| Claude | `claude --resume <id> --fork-session` | Untouched: the fork gets a new session id |
| Codex | `codex fork <id>` | Untouched: the fork is a new session |
| `agy` | `agy --conversation <id>` | Appended to: `agy` cannot fork. The tab says so. A later step that names this conversation with `:continue-session` (fork design, D3) sees what the operator added |

- **The id must have its CLI's own shape**, by the fork design's rule (its D5): a canonical UUID
  for Claude and Codex, `[A-Za-z0-9][A-Za-z0-9_-]*` for `agy`. The id is read by the transport's
  codec from the head of the attempt's `stdout.txt`, which the agent can write; an id of another
  shape could be read as a flag, and shows the reason `no_session_id` instead of a command. The
  view does not change: it still carries no locator.
- **Agent turns wait for the fork probes.** If a fork touched the original's stored file, the
  agent's next turn would refuse with `agent_session_diverged`, and a committed turn cannot be
  invalidated. The command shows on an agent turn's row only after the fork design's probes P1
  and P2 pass, and after one check per CLI that makes no model request: open the interactive
  fork, leave it, and compare the source file's digest. Until then the row shows `agent_turn`.
- The command carries no permission-bypass flag. The continued conversation is the operator's
  own, outside the run and not recorded there; it can change workspace files.

**A5. Level 1 changes no posture.** No route is added except the query value. The dashboard
stays read-only, runs nothing and serves no script. It newly reads, under `effects/`: the head
of a selected attempt's `stdout.txt` (for the id only), its `phased-attempt.json` and its
`messages/`.

## Level 2: The Message Box

**B1. `dashboard --write` turns the write path on.** Without the flag the dashboard is exactly
what it is today. With it, the security rules S1 to S9 apply to every route. The flag has its own
name because `run --chat` means something else: that a run's calls accept messages.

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

**B4. Without `dashboard --write` the tab shows the `orchestrator message` line of A3 instead.**

## Level 3: Not Built By This Design

The owner asked to "drop into chat/tui" of an active call. No live call that a workflow makes has
a TUI: plain calls and agent turns are headless on every provider. A terminal in the tab could
therefore show only a live phased pane and the continued conversation of an ended call, and level
1 already opens both in the operator's own terminal. A dashboard that runs that terminal is a web
shell: a line typed into a provider TUI is arbitrary command execution, and the dashboard would
own processes it cannot be sure to end. Levels 1 and 2 do not depend on the choice below.

| Option | What it reaches | Cost |
| --- | --- | --- |
| (a) Stop at the level 1 command | The real TUI in the operator's own terminal: a phased pane, read-only, and an ended call's continued conversation | Nothing beyond level 1 |
| (b) A real terminal in the browser | The same two, inside the tab. No live headless call | A vendored terminal-emulator script served by the dashboard; a pseudo-terminal per session; a live connection, which the standard-library server does not have; `script-src 'self'` on that one page; and a dashboard that starts, owns and must end processes, started without `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` (a process carrying it blocks `resume`, and a fork could write the original attempt's result) |
| (c) A terminal-backed launch mode for plain Claude and `agy` calls | The request itself: a live call with a TUI to attach to | Its own design. For an ordinary call the interactive mode lacks an end-of-turn signal (phased delivery has one only through its submit turn), usage (`no_transport`), a readable stream (it never reads pane text) and support per CLI (among the built-ins only `codex` declares it; submit keys and trust prompts differ by client and version). Claude's `--bg` and `claude attach` (help) may be a vendor route; help does not say how a background session reports completion or usage |

**Recommended: (a).** (b) pays the whole security and process cost to move into the tab two
things level 1 already gives. (c) is the only option that answers the request; it is better
decided once level 2 is in use and shows whether a message box is enough.

## Security

A message steers an agent that runs with permission checks bypassed. The ability to send one is
the ability to run code as the operator. The write path is designed as if the network were
hostile.

**S1. Off by default.** No write route and no credential exist unless the dashboard was started
with `--write`.

**S2. Loopback only, with no override.** With `--write`, `make_dashboard_server` refuses to serve
unless the address it actually bound is a loopback address
(`ipaddress.ip_address(server.server_address[0]).is_loopback`); the command prints why and exits
2. The check is on the bound address, not on the argument. Remote use is an SSH port forward that
keeps the same port number, since `Host` and `Origin` name the bound port. The read-only
dashboard keeps today's `--host`.

**S3. A per-launch credential guards every route.** At startup the dashboard draws a 256-bit
secret, keeps it in memory only, and prints the address and the secret on separate lines. Under
`--write` every request must carry the secret as HTTP Basic credentials, compared in constant
time; any other request gets 401 with a challenge, and the browser asks for it. Basic
credentials are scoped to the origin, port included, and travel in a header.

**S4. A write must be a same-origin form post.** POST only; a form-encoded body of at most
16 KiB; an `Origin` header that names a loopback host with the dashboard's port (a missing one
is refused); a `Sec-Fetch-Site` header that, when present, is `same-origin` or `none`; today's
`Host` check; and a hidden token that is an HMAC, under the launch secret, of the route, the
run, the step and the attempt. A request that fails any check gets 403 and writes nothing.

**S5. A write does one thing.** It creates one message file through the function of O1. The step
is looked up among the run's rows. Nothing from a request becomes an argument, a path or an
environment variable; a message's text is data (O3).

**S6. What stays forbidden.** The dashboard never runs `resume`, `invalidate`, `report`,
`input answer`, tmux, a provider CLI, a shell or any other process. It writes no file but a
message file. It serves no script: `script-src 'none'` stays on every page. It makes no external
request and cannot be framed by another origin.

**S7. The content policy changes by one frame.** Under `--write` the run page adds
`frame-src 'self'` and `form-action 'self'`, and the frame route `chat/stream` sends
`frame-ancestors 'self'` in place of `'none'`. Every response adds
`Referrer-Policy: same-origin`, `Cache-Control: no-store` and
`Cross-Origin-Resource-Policy: same-origin`. The referrer policy must not be `no-referrer`: under
the Fetch standard a form post then carries `Origin: null`, which S4 refuses.

**S8. Provider credentials never enter a page.** The dashboard reads and passes none.

**S9. The session id on the tab authorizes nothing by itself.** It names a conversation in the
provider's home directory on this machine, and is shown only in its CLI's own shape (A4).

## Where It Lands

| Work | Existing owner to extend |
| --- | --- |
| Input flags and the interactive continue command per CLI | The per-CLI tables of `orchestrator/providers/registry.py`; `plain_call` gains the open-input argument |
| Keeping the input open; writing a line; the close rule | `_execute_controlled_invocation` and the stdin writer, `orchestrator/providers/executor.py`. The launch passes the executor a callable that yields the next message, so `orchestrator/providers` does not import the message module |
| Framing a user line; reading an acknowledgment | The Claude transport codec, `session_transport_claude.py` |
| `--chat` on `run` and `resume`; the `message` command | `orchestrator/cli/main.py`, carried like `stream_output` |
| Message files: send, scan, outcome, counts | One new module beside `attempts.py` in `orchestrator/workflow/evaluated/`, used by the launch, the command, `report` and the dashboard |
| The tab, the reasons, the commands | `run_page.py` and `commands.py` (`chat_state`); built |
| Credential, POST, the frame | `orchestrator/dashboard/server.py`, `preview.py` |

## What This Makes Harder

- **The prerequisite.** A third command per CLI (plain, metered, open input), with its argv pins
  in tests. The close rule reads a vendor's stream and must follow it when it changes.
- **The record.** The mark that a step was steered lies beside the attempt, not in the memo; a
  run copied without its attempt directories loses it. Excluding steered runs by authority would
  need a digest of the messages in the commit, a memo format change.
- **Level 1.** The rule "never the locator" gains one exception to keep narrow.
- **Level 2.** The dashboard can no longer be described as read-only. Every later route must say
  whether it needs the credential.

## Spec Impact

| Contract | Spec text that changes |
| --- | --- |
| I1 to I6 | `specs/providers.md`: the open-input command of a template, when it is used, the prompt as first input line, when the input closes. `specs/cli.md`: `--chat` on `run` and `resume` |
| O1 | `specs/cli.md`: the `message` command, its refusals and exit statuses; the list of public commands |
| O2 to O5 | `specs/state.md` (attempt directories: `messages/`, written partly by a process that is not the run writer; what resume does with it) |
| O4, O6 | `specs/observability.md` (the operator entry in the readable stream; the report's counts) |
| A1 to A5 | `specs/cli.md` (evaluated readers: the fifth tab, the reasons, the commands, what the page reads under `effects/`) |
| B1 to B4, S1 to S9 | `specs/cli.md`: `dashboard --write` and the two `chat/` routes. `specs/security.md`, dashboard content isolation: the read-only rule holds without `--write`; with it, the one write of S5, the credential, the checks of S4 and the frame policy. The sentence that durable host input has no dashboard write endpoint stays true and is said to stay true |
| all | `docs/capability_status_matrix.md`: the dashboard row; a row for open-input calls and operator messages |
| D3 of run visibility | The panel has five tabs |

## Evidence Required Before Promotion

Every contract becomes `Implemented` on tests that use stand-ins on a closed `PATH` and no real
provider.

| Contracts | Stand-in | What the test shows |
| --- | --- | --- |
| I1, I2, I4 | `tests/stand_in_kit.py`, a new mode `converse` installed as `claude`: it reads input lines, answers each from G1a's captured stream, and exits at end of input | With `--chat` the argv has the input flags and the first line carries the prompt; without it argv is unchanged; the committed value, the program digest and the attempt files (but for `messages/`) equal those of a run without the flag |
| I3, I5, I6 | the same, with modes that never acknowledge a line, emit an undecodable line, or ignore end of input | With no message the input closes at the first `result`; an unacknowledged line closes it after the quiet period; an undecodable stream closes it at once; a process that ignores end of input is ended after the grace and the call fails; a timeout ends the process tree |
| O1 to O4 | the same, through `main()` | A message sent while the stand-in blocks is `offered`, appears once in `activity.txt` and reaches the stand-in as one line; a message after `closed` is refused; two senders get two numbers; a killed run answers `call_not_running` and its message reads `offer_failed`, `call_ended`; a broken pipe on an operator line leaves the call's outcome unchanged; a failed outcome write cancels the call and never delivers twice; text with a newline, a quote or a control character arrives as data |
| O5, O6 | the same | Kill mid-call and `resume`: attempt 2 receives nothing from attempt 1 and commits; `invalidate` reruns without messages; `report` prints the counts, and the recorded runs' expected reports are unchanged |
| A1 to A5 | `DashboardApp.handle` over stand-in runs; `tests/agent_session_shims.py` for agent turns; `tests/fixtures/providers/fake_phased_interactive.py` for a phased row | Each row kind of the reach table shows its command or exactly one reason; an id that is not of its CLI's shape, and a reservation `from_dict` refuses, show no command; an agent turn shows none before the fork probes; no response carries a script or a write route |
| B1 to B4, S1 to S9 | a real `make_dashboard_server` on a loopback port and the `converse` stand-in | Without `--write` a POST is refused and pages are as today. With it: no credential 401; a wrong, missing or `null` `Origin` 403; a cross-site `Sec-Fetch-Site` 403; a token made for another route or attempt 403; a body over the limit 403; a good post creates one message file and nothing else; a post for an ended attempt writes nothing; a non-loopback bind exits 2; the page that holds the form is served with `Referrer-Policy: same-origin` |

The acceptance check of the whole, on a stand-in run: a person opens the Chat tab of a running
call, sends "stop after the first file", sees the entry and the reply in the stream, sees the
step commit, and finds the message in `report`. Level 2 adds one check by hand in a real browser:
a message sent from the form arrives. The tests post with a Python client, which does not
compute `Origin` as a browser does.

## Gated Live Checks

Each is provider spend on a subscription login; no API key is used. Each needs its own approval
and a ledger entry in the plan before its first call. A check that fails stops its tranche and
returns the finding to design. What G1a's script showed for `claude` 2.1.332 is under
[Claude Stream Input, As Captured](#claude-stream-input-as-captured); running it again, for
another `claude` version, is spend like any other check.

| Gate | Establishes | Model, calls, cap, credential | Needed by |
| --- | --- | --- | --- |
| G1a | Claude stream input, by a direct scripted call (below) | `claude-haiku-5-5`, effort `low`; 2 calls; USD 0.50 priced; the owner's Claude subscription login | Any open-input code (I1 to I6) |
| G1b | The same through `orchestrator run --chat` and `orchestrator message` | `claude-haiku-5-5`, effort `low`; 2 calls, one more on an infrastructure failure; USD 0.50 priced; the Claude subscription login | Calling I and O `Implemented` for Claude |
| G2 | `agy` stream input: how print mode takes the first prompt, the line shape, exit at end of input | `gemini-3.8-flash`, effort `low`; 2 calls; 60,000 input tokens, since Gemini has no price row, and USD 0.25 if a priced model serves it; the owner's Google login of `agy`, key variables unset. The credential rule names the Claude and ChatGPT subscriptions only, so this needs the owner's word | Extending I1 to `agy` |
| G3 | Whether `codex queue` reaches a running `codex exec` | `gpt-6-luna`, effort `low`; 2 calls; USD 0.10 priced; the Codex CLI's ChatGPT login (`codex login status` first) | Any level 2 reach for Codex |

The fork checks are not this page's: they are probes P1 and P2 of the fork design's plan
([Probe Tranche](../plans/2026-11-29-provider-session-context-plan.md#probe-tranche)), with A4's
check that makes no model request.

### G1a: Claude Stream Input, Scripted

It runs in `bash`, in a new directory outside any checkout. No retry. A start that the CLI
refuses for a flag, or that the vendor refuses for a usage limit, made no model request and is
not a call; a usage limit ends the gate unanswered. If `--max-budget-usd` is refused, drop it
and start again. Stop after call 1 if its last `result` line states a `total_cost_usd` above
0.25.

```sh
cd "$(mktemp -d /tmp/chat-g1a.XXXXXX)" && claude --version > version.txt
C=(env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN claude -p --model claude-haiku-5-5 --effort low
   --permission-mode bypassPermissions --output-format stream-json --verbose
   --input-format stream-json --replay-user-messages --max-budget-usd 0.25)
now() { date +%s.%N; }
stamp() { while IFS= read -r l; do printf '%s\t%s\n' "$(now)" "$l"; done; }
line() { python3 -c 'import json,sys,uuid; print(json.dumps({"type":"user","message":{"role":"user","content":sys.argv[1]},"parent_tool_use_id":None,"uuid":str(uuid.uuid4())}))' "$1"; }
start() { mkfifo in$1; ( "${C[@]}" < in$1 2> err$1.txt & echo $! > pid$1; wait $!; echo "$? $(now)" > exit$1 ) | stamp > out$1.tsv & exec 3> in$1; }
await() { for i in $(seq $(( $3 * 5 ))); do grep -q "$2" out$1.tsv && return; [ -e exit$1 ] && return; sleep 0.2; done; }
quiet() { while [ $(( $(date +%s) - $(stat -c %Y out$1.tsv) )) -lt $2 ] && [ ! -e exit$1 ]; do sleep 1; done; }
finish() { now > closed$1; exec 3>&-; for i in $(seq 150); do [ -e exit$1 ] && break; sleep 0.2; done
           [ -e exit$1 ] || { echo "no exit 30 s after end of input" > hung$1; kill "$(cat pid$1)"; }; wait; }
```

Call 1, the unattended case: one line, and the input closed at the first `result`.

```sh
start 1
line 'Reply with the single word FIRST. Use no tools.' | tee sent1.jsonl >&3
await 1 '"type":"result"' 120
finish 1
```

Call 2, a second line written while the first turn runs a tool; the input is closed once the
stream has been quiet for 20 seconds after a `result`.

```sh
start 2
line 'Run the shell command `sleep 20` with your Bash tool, then reply with the single word FIRST. Change no files.' | tee sent2.jsonl >&3
await 2 '"type":"tool_use"' 60; sleep 3; now > second2
line 'Also reply with the single word SECOND. Use no tools for this.' | tee -a sent2.jsonl >&3
await 2 '"type":"result"' 120; quiet 2 20
finish 2
```

`await` matches its pattern anywhere in a stream line, because a line's key order is not fixed;
`"type":"result"` occurs only in a `result` line (a tool result is `"type":"tool_result"`, and a
quoted occurrence inside message text is escaped).

Keep the whole directory. Per call `n` it holds `sent<n>.jsonl` (the lines written),
`out<n>.tsv` (each stream line after its arrival time), `err<n>.txt`, `exit<n>` (exit status and
time), `closed<n>` (when the input was closed), `second2` (when the second line was written) and
`hung<n>` if the process had to be killed.

| Question | Read from |
| --- | --- |
| Is the input line accepted? | Call 1: an `assistant` line and a `result` line with `"subtype":"success"`; exit status 0; `err1.txt` |
| What does a re-emitted line look like, and is the prompt line re-emitted too? | The `"type":"user"` lines of `out1.tsv` and `out2.tsv`, whole: their keys, `isReplay`, and whether `uuid` equals the one in `sent<n>.jsonl` |
| How is a line acknowledged? | Whether each `result` line carries `user_message_uuids`, and which sent uuids it lists |
| Does a line written during a turn join that turn or wait? | Call 2: the number of `result` lines; whether SECOND's re-emission and answer arrive before or after the first `result`; which `result` lists its uuid. If no `tool_use` line arrived before `second2`, the line was written between turns and the question stays open |
| Does the process exit at end of input, and only then? | `exit<n>` against `closed<n>`: the status, the delay, and whether the exit came before the close; `hung<n>` |
| Is usage cumulative across turns? | Call 2: `total_cost_usd`, `usage` and `modelUsage` of each `result` line, against the `usage` of the `assistant` lines of each turn |

The gate fails, and the finding returns to design, if call 1 runs no turn (the
line shape is wrong: do not run call 2), or if a process does not exit within 30 seconds of the
end of its input.

## Out Of Scope

- **A terminal in the tab**, and any TUI for a live headless call
  ([level 3](#level-3-not-built-by-this-design)).
- **Messages to agent turns.** Lifting the completion proof means an adapter rule that accepts
  the attempt's recorded operator turns, in the recovery code of Agent Sessions.
- **Messages to a phased call**, and **stopping a turn to redirect it** (the retired "steer"),
  which makes a second launch whose input is not the step's input.
- **Any control action from the dashboard** other than S5: no resume, no invalidate, no answer
  to a host request.
- **A chat client in the terminal.** `tail -f` and `orchestrator message` do it in two programs.

## Owner Decisions

**Decided.**

- **The dashboard may write, for level 2 only:** behind `dashboard --write`, under S1 to S9, and
  only after `orchestrator message` exists and works from a terminal.
- **A native session id is shown on the Chat tab**, inside the continue command, only when it
  has its CLI's own shape (A4, S9).

**Open.**

1. **Level 3:** option (a), (b) or (c). Recommended: (a).
2. **Codex live messaging through `codex app-server`**, which its help marks experimental: a
   second transport for Codex calls, as its own design. Recommended: not now; decide after G3 and
   once level 2 is in use for Claude.
3. **Spend for G1b, G2 and G3**, each approved when its tranche is reached. G2 also needs the
   owner's word for the Google login.

## Open Questions

1. Should open input become the default, with a `--no-chat` for unattended launches, once G1b has
   passed? This page assumes opt-in.
2. Should the tab list the messages of earlier attempts of a row, or only of the latest? This
   page assumes all, grouped by attempt.

## Alternatives Rejected

- **A socket owned by the run for messages.** The retired peer endpoint was a socket in `/tmp`
  that identified and did not authenticate, and a socket needs a lifecycle. Files in the attempt
  directory inherit the run's permissions and are their own record.
- **A second process inside one attempt** that resumes the session with the message. Attempt
  files are created exclusively per launch, and usage over two processes would need summing.
- **The mark in the memo.** The reducer refuses unknown fields; a new field is a format change
  for a fact that no replay needs.
- **A cookie, or the secret in the address.** A cookie on `127.0.0.1` reaches every port; a
  secret in the address reaches the request log and the history.

## Tranches

The [plan](../plans/2026-11-29-dashboard-chat-plan.md) splits each into tasks. Ordered. Each is
mergeable alone, with its spec text and matrix row in the same change, the
narrow selectors, the sampled suite and one end-to-end run through the public command line.

1. **Level 1 (A1 to A5).** The tab, the reasons, the commands. Built.
   - The tab and its reasons; the follow command of every live row; the phased attach command;
     the continue command of an ended call that ran with a transport, which is every call bound
     to a built-in name (M1).
   - *Not built; needs the fork probes:* the continue command on agent turns (A4).
   - The message list of A1 appears with tranche 3.
   - *Gate:* the A tests; no response differs in headers from today's.
2. **Open input (I1 to I6).** Builds on M1. One argument of `plain_call`, the kept-open input, the
   Claude line codec and close rule, `--chat`. *Gate:* the I tests with the `converse` stand-in,
   whose stream is the captured one; an unattended `--chat` run equals a plain one.
3. **Operator messages (O1 to O6).** The message module, delivery in the launch, the `message`
   command, the stream entry, `report`. *Gate:* the O tests through `main()`; kill and `resume`;
   then *G1b*.
4. **The web form and the write path (B1 to B4, S1 to S9).** After tranche 3 has shown
   `orchestrator message` working from a terminal. *Gate:* the B and S tests against a real
   server; the check by hand in a browser; an independent security review of the diff.
5. **`agy` and Codex reach.** `agy` open input after *G2*; a Codex route only if *G3* shows one.
   Each returns to this page for its contract lines first.
