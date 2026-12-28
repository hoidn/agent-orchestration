# A Chat Tab On The Run Page

**What this page is.** The design for a tab, Chat, on the dashboard's run page, in three
levels: a command to copy (level 1), a message box (level 2) and a link to a terminal in the
browser (level 3). It also designs the runtime change level 2 needs: a provider call whose input
stays open, so that a person can send it a message while it runs. Level 3 opens an ended call's
continued conversation, which level 1 gives as a command, and the live pane of an interactive
task turn ([Interactive Provider Calls](provider_interactive_calls.md) N10), which level 1 gives as
its type line; a live headless call still has no terminal
([its section](#level-3-a-terminal-in-the-browser)).

**Current Pi extension.** Only `pi` uses the common mailbox for default RPC operator
input. All three Pi bindings use the common tmux reservation for an eligible
two-turn task's native TUI under `--chat`. Ended persistent calls offer a fork of the exact checked native file;
ephemeral calls have no durable continuation command. The
[Pi contract](../../specs/providers.md#pi-transport-and-sessions) owns these
rules; stand-ins and synthetic SDK checks do not qualify browser UX or a live
model. The captured vendor probes below retain their original scope.

**Status.** `Implemented`: level 1 (the Chat tab with its one reason and the commands
to copy) is built and stated in [`specs/cli.md`](../../specs/cli.md#evaluated-readers); the
browser terminal of level 3 (X1 to X10) is built and stated in the same spec and in
[`specs/security.md`](../../specs/security.md), tested with stand-ins and with the real tmux and
`ttyd`, attack-reviewed (plan T6.6) and in the owner's use; the plan's twelve-step check in a browser (T6.7) is not recorded as done; its link to a live interactive pane (X5 to X10, decided by the owner on 2026-12-02) is built and stated in the same specs, tested with the TUI stand-in and with the real tmux and `ttyd`, and its check in a browser ([interactive calls plan](../plans/2026-11-30-interactive-provider-calls-plan.md) T2.3) is not recorded; open input
(I1 to I6) and operator messages (O1 to O6) are built, stated in the specs and verified once
against `claude` 2.1.332 (gate G1b); `agy` open input and the two-turn task turn are built after
gate G2 and confirmed live once, by a two-turn `agy` call messaged in its task turn; a plain `agy` call and a two-turn Claude call with open input are covered by stand-ins only; the message box (B1 to B4,
S1 to S9) is built (plan T4.1 to T4.3) and stated in `specs/cli.md` and `specs/security.md`, tested with
stand-ins, attack-reviewed (plan T4.4; its findings fixed) and checked in headless Chromium, whose observations
changed B3; that check, driven by a script, is recorded as T4.5, and no person's check in a browser is. The
[plan](../plans/2026-11-29-dashboard-chat-plan.md) orders the work and holds the ledger. The owner
asked on 2026-11-29: "could we have a 'chat' tab
where if the provider / agent is active we drop into chat/tui and are able to message the agent?
(if the step already completed this would be a noop or equiv to 'activity'". Statements about
today's code name the file and symbol they rest on. Statements about a provider CLI rest on its
`--help`, read on this machine (`claude` 2.1.332, `codex-cli` 0.172.0, `agy` 1.5.20). Statements
about Claude's stream input rest on two captured calls of that `claude`
([Claude Stream Input, As Captured](#claude-stream-input-as-captured)), and about `agy`'s on two
launches of that `agy` ([`agy` Stream Input, As Captured](#agy-stream-input-as-captured)). Statements about `ttyd`
and tmux rest on their help and manual pages and on probes run on this machine with a stand-in
command ([`ttyd` And tmux, As Probed](#ttyd-and-tmux-as-probed)). What none of these says is under
[Not Established](#not-established), and no contract assumes it. `codex` was not
called. How to use what is built: the monitoring guide's
[Watch a running run](../workflow_monitoring.md#watch-a-running-run). This page is
not copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts I, O, A, B, S and X below. It consumes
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

1. **Sending messages requires open input.** An eligible call launches with its CLI's
   streaming input format and keeps its standard input open. The runtime writes the
   prompt as the first message and can send later operator messages through the same pipe.
2. **A message is a file in the attempt, delivered by the run.** `orchestrator message` or the
   dashboard's form creates one file in the live attempt's directory. The run's own process,
   which holds the call's input, writes it to the call and records what it did.
3. **Level 1 shows commands and writes nothing. Level 2 lets the dashboard write one thing**, a
   message file, behind a flag, a per-launch credential and a loopback-only bind, with no script.
4. **Level 3 is a link, not a route.** Under `dashboard --terminal` the dashboard starts `ttyd`
   beside itself and the tab links to it. A small wrapper turns the link's run and step into the
   command the tab already displays and runs it in tmux. The dashboard's own routes still only
   read.

**What the owner should know first.**

- **No live call has a TUI but an interactive task turn.** The calls today's workflows make are
  headless on every provider, and this design keeps them so; only the task turn of a two-turn
  Claude, Codex, `agy` or Pi call in a run started with `--chat` runs in the CLI's TUI
  ([Interactive Provider Calls](provider_interactive_calls.md)). A headless call shows its
  readable stream. An eligible open-input call also shows a message box. The terminal of
  level 3 opens a continuation of an ended call or the live pane of an interactive task turn.
- **The terminal's password can be read by the machine's other accounts**, in the process list
  (X3). `--terminal` is for a machine only its owner uses.
- **Messages reach eligible calls of three built-ins.** An ordinary call of
  `claude_unrestricted_workspace`, `agy` or `pi` with open input can receive
  messages. In a two-turn call only the headless task can accept messages.
  `--no-chat` closes input. Type directly into an interactive task.
  [Native provider commands](../../specs/providers.md#native-provider-commands)
  are one-shot calls with closed input under every chat setting.
- **Agent turns cannot be messaged.** Their completion proof counts turns; lifting that is a
  change to Agent Sessions with its own design.
- **Codex plain calls cannot be messaged.** `codex exec` reads its prompt once.
  For a [managed Codex worker](../../specs/providers.md#managed-codex-workers),
  the tab offers a local navigator command. Use it to see which actions the
  workflow allows on that attempt.
- **`agy` messages: built after G2; confirmed live once, on a two-turn call.** A message to it always runs as
  a turn of its own after the running one, where Claude folds it into the running turn.

## What Is True Today

*Help* marks a statement taken from a CLI's `--help`.

**Some calls keep their input open; the rest are one-shot.**

- The templates today's workflows use launch `claude -p ...` and `codex exec ...` with the prompt
  on standard input, and `agy ... -p ${PROMPT}` with it in argv (`claude_unrestricted_workspace`,
  `codex_unrestricted_workspace`, `agy`; `ProviderRegistry._load_builtin_providers`,
  `orchestrator/providers/registry.py`).
- Under `run`, `py run` and `resume` without `--no-chat`, eligible ordinary
  calls of `claude_unrestricted_workspace`, `agy` and `pi` keep input open for
  operator messages. This includes an eligible headless two-turn task launch.
  [Open-input calls](../../specs/providers.md#open-input-calls-run---chat) owns
  eligibility. I1 to I6 below describe Claude and `agy` stream input.
- For one-shot calls with a prompt on stdin, a writer thread writes it and closes
  the pipe. An unexpected broken pipe cancels the call (`_write_controlled_stdin`, `orchestrator/providers/executor.py`). A composed call's
  `:timeout-sec` is optional
  ([Providers](../../specs/providers.md#evaluated-phased-provider-delivery-target-239)).
- A call whose stdout is a Claude, Codex or `agy` transport writes its readable stream to
  `activity.txt` (`launch_provider`, `orchestrator/workflow/evaluated/providers.py`), and its
  codec reads the native session id (`create_session_transport_accumulator`,
  `orchestrator/providers/session_transport.py`). A call bound to a built-in name launches its
  `<name>_metered` twin, which has the transport (`ProviderRegistry.plain_call`, run visibility's
  M1; `metered_templates`, `registry.py`). A call bound to `<name>_plain` has no transport, and
  so no `activity.txt` and no session id.

**The interactive tmux mode serves phased delivery and the interactive task turns.**

- `InteractiveTerminalTurnQueueAdapter` (`orchestrator/providers/interactive_terminal.py`) runs
  a provider's interactive client in a private tmux server and offers it text and keys. Besides
  the interactive task turns of [Interactive Provider Calls](provider_interactive_calls.md)
  (`interactive_turns.py`) and the `agy` fork step (`agy_fork.py`), its user is phased delivery (`EvaluatedPhasedBindings._compose`,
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
- The run page has six tabs (`TABS`, `orchestrator/dashboard/run_page.py`); the fifth, Chat, is
  level 1 of this design: one reason and the commands to copy, and it sends nothing. The page reloads a live
  run's page every 5 seconds (`page`, `orchestrator/dashboard/file_pages.py`), which would
  discard text being typed.
- Level 3 is built: `dashboard --terminal` starts `ttyd` beside the server and ends it
  (`start`, `stop`, `orchestrator/dashboard/terminal.py`; `serve_dashboard`), the Chat tab of an
  ended call with a continue command, and of a live interactive row with its attach lines, links
  to it (`_terminal_lines`, `run_page.py`), and the same
  module is the wrapper `ttyd` runs (`main`). Without the flag no page differs. A session's
  command runs under a fixed `sh -c` tail (X6) and not under tmux's `remain-on-exit failed`, which
  on tmux 3.4 often left the pane of a command that exited 0 dead, with no exit status, so that
  its session stayed (measured; [ledger](../plans/2026-11-29-dashboard-chat-plan.md#ledger)).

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

### `agy` Stream Input, As Captured

Two launches of `agy` 1.5.20 were captured under gate G2 (plan ledger, "G2 run, passed"):
`agy --dangerously-skip-permissions --model gemini-3.8-flash --effort low --input-format stream-json
--output-format stream-json -p ""`, under the owner's Google login. Launch 1 wrote a second line 3
seconds after the first `result` line; launch 2 wrote one while the first turn ran a 15-second tool.
The reduced captures are `tests/fixtures/providers/agy_stream_input/`.

- **Prompt.** With the input flags, print mode takes its prompt from the stream when `-p` is given
  the empty string. With no input line the CLI prints `init` and exits 0 at end of input.
- **Input line.** `{"event": "user", "message": {"content": "<text>"}}`, one JSON object per line.
  It carries no id.
- **Every line runs its own turn.** A line written while a turn runs is queued: the running turn
  ends with its own `result` line, then the line runs as the next turn, with another `result`.
  Each turn begins with a `step_update` whose step type is `user_input`.
- **Exit.** The process stays alive after a `result` line while its input is open, and exits 0
  within half a second of end of input.
- **Usage.** A `result` line's `num_turns` and `usage` are cumulative over the launch, so the last
  one covers the launch; the launch's `step_update` usages sum to it.

### Not Established

- **Claude input: a second `result` line in one stream-input process.** No captured
  stream-input call has one. A one-shot call does: the seed-set recording
  (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`, `claude` 2.1.327) has three `result` lines, with `result_index` 0, 1 and 2, from
  turns the session started on its own, and each later line's `modelUsage` and `total_cost_usd`
  are running totals (output tokens 10,922, 11,113, 11,204; cost USD 0.0305, 0.0314, 0.0323),
  while `model_usage_since_last_result` holds the increment. Established with `claude` 2.1.332
  through `run --chat` (gate G1b): a line written mid-turn joins the running turn, and the stream
  then has one `result` line that acknowledges both lines and whose usage covers the whole call.
  Not established: what a line written after a `result` line does (whether it runs as a turn of
  its own, with a second `result` line), and whether the totals then accumulate across it. I3.2
  and I6 hold either way. The input schema's
  optional `priority` (`now`, `next`, `later`), read from the binary's text, is not established
  and no contract uses it.
- **`agy` input beyond G2.** Whether `agy` starts turns on its own, and so prints a `result` with
  no `user_input` step (I3 counts such a turn as acknowledging no line); G2 saw none. Whether a line still
  queued at end of input runs before the process exits. Of what `run --chat` builds for `agy`, a
  two-turn call messaged in its task turn was run once against the real CLI (the message offered, its
  own turn, the input closed after it, the contract launch resuming the same conversation, complete
  usage); a plain `agy` call, an operator turn that ends in an error and a two-turn Claude call are
  covered by stand-ins only.
- **Codex** (G3): whether `codex queue` reaches a running `codex exec`.
- **Interactive forks.** The fork design's probes fork without a terminal. That
  `claude --resume ID --fork-session` and `codex fork ID` also leave the source file unchanged is
  checked by A4.
- **A tmux client attached to a phased attempt.** That it leaves the attempt's shutdown proof
  intact is inferred from `close_reserved_server`, not run.
- **`ttyd` in a browser.** The probes used a hand-written websocket client. Not established: that
  a browser sends its cached credential on the websocket handshake and on `/token` (the owner's
  prototype suggests it does), and what the page does when its connection closes (read in the
  script `ttyd` serves, not run: with `disableReconnect=true` it waits for Enter).
- **A browser connection that drops without closing** (a laptop asleep, an SSH forward cut). Its
  tmux client, and so a hold on a live interactive call, lasts until `ttyd` hangs it up. `ttyd`
  pings its websockets every 5 seconds by default (*Help*: `-P, --ping-interval`); how soon it
  hangs up an unanswered one is not established. The call's `:timeout-sec` bounds the wait.
- **What an interactive continue command does before the first typed line.** Whether
  `claude --resume <id> --fork-session`, `codex fork <id>` or `agy --conversation <id>` makes a
  model request, or runs hooks of the launch directory, when it starts. X6 starts none of them
  before the operator has answered.
- **The exit status of a CLI the operator quits.** Whether each CLI's own exit command, and
  Ctrl-C, end it with status 0. With another status its session shows that status until Enter, as
  X6 describes.
- **Other versions.** `ttyd` 1.7.4 and tmux 3.4 only. The manual page of `ttyd` on this machine
  names `-R` for a writable terminal where the program's help, and its behavior, say `-W`.

## The Prerequisite: A Call Whose Input Stays Open

**I1. `run` and `resume` open input by default for eligible calls.** The
[open-input contract](../../specs/providers.md#open-input-calls-run---chat)
selects ordinary checked calls and fresh headless two-turn tasks that can
receive messages. `--no-chat` closes input. With `--chat`, an
[interactive task](provider_interactive_calls.md) takes input in its terminal.

I2 through I6 describe the stream-JSON protocol for `claude_unrestricted_workspace`
and `agy`. For `pi`, use the [RPC rules](../../specs/providers.md#pi-transport-and-sessions)
for framing, settlement and usage.

- **M1 is a prerequisite.** Open input is one argument of M1's `ProviderRegistry.plain_call`,
  which already resolves a plain call to its metered command at the three places that read it.
  The input flags join the per-CLI table that holds the output flags (`_TRANSPORTS`).
- Template data does not change, so the program digest, a step's input digest and an agent's pin
  do not change. The choice belongs to the invocation, like `--quiet`: a run started under
  `--no-chat` can be resumed without it, and the reverse. An experiment launcher passes `--no-chat`,
  so its command lines launch what was calibrated; one that runs a frozen runtime whose `run`
  does not take the flag passes nothing, since that runtime launches with its input closed.
- Leaving out the Claude templates whose prompt is in argv (`claude`) is a choice of scope, not a
  limit of that CLI.

**I2. The prompt is the first input line.** The runtime writes the composed prompt as one user
message, then keeps the pipe. `prompt.txt` holds the same bytes as today. The line is the
captured input line of the call's CLI. Claude: one JSON object, `type` `user`, the text as
`message.content`, `parent_tool_use_id` null, and a `uuid` of its own. `agy`: one JSON object,
`event` `user`, the text as `message.content`, and no id.

**I3. The input closes at the end of a turn and never waits without limit.**

1. *No message was written.* The runtime closes the input at the first `result` event, whatever
   else the stream shows. The process does not end the call by itself: it stays alive while its
   input is open.
2. *Messages were written.* It closes the input at a `result` event once every written line has
   been acknowledged, after the last look for messages found nothing new. Claude: a line is
   acknowledged when its `uuid` is in a `result`'s `user_message_uuids`; a line written while a
   turn runs joins that turn, so one `result` can acknowledge several lines. `agy`: a line has no
   id and runs a turn of its own, which begins with a `user_input` step; at each `result` the first
   `k` lines written are acknowledged, `k` being the number of `user_input` steps seen in the
   launch, so a turn the CLI started by itself acknowledges nothing new. For Claude, if a `result`
   has been seen and no stream event arrives for 30 seconds, it closes the input anyway; lines not
   acknowledged keep the outcome `offered`. For `agy` this quiet close does not apply while a
   written line is unacknowledged: its own turn is still to end in a `result`, and a tool in it
   may be silent for longer than 30 seconds (G2 saw 15). The unreadable-stream close (I5),
   `:timeout-sec` and the process's own exit still bound such a call.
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
marker (O2). This is what lets open input be the default of an unattended run. What only this path
can add is a failure: a CLI still alive and silent 10 seconds after its input closed fails the call
(`provider_open_input_not_exited`, I3.3).

**I5. An unreadable stream closes the input at once.** The call then ends as a one-shot call, and
messages not yet written are `offer_failed`.

**I6. The limits of a call are unchanged.** One `:timeout-sec`, when the author set one, bounds
the whole call, operator turns included; a timeout or a signal ends the call's process tree; a
spend cap is checked before the call. `usage.json` is read as today, from the last `result`
line (`_claude`, `orchestrator/providers/usage.py`); for `agy` from the launch's `step_update`
usages (`_agy`), which in both G2 captures sum to the last `result` line's usage, the one that
covers the launch, and are recorded complete. A `result` line covers every model request
of its turn, a message that joined the turn included, so a call whose stream has one `result`
line reports its whole usage. A stream with more than one `result` line reports the last line's
usage, complete, as the reader does for any Claude stream: in a recorded one-shot call with three
`result` lines each later line's `modelUsage` and `total_cost_usd` are running totals over the
call (`tests/experiments/fixtures/seed_set/claude-2.1.327-direct-stream.jsonl`, pinned by
`tests/experiments/test_seed_set_real_cli.py`). A message written mid-turn joins the running
turn, whose one `result` line covers the whole call (gate G1b). That the totals also run across a
turn started by a line written after a `result` line is not established
([Not Established](#not-established)); if they do not, the reader is revised then.

**Why not the terminal mode.** An author can already select it; nothing is missing to reach it.
It cannot carry messages: its submit turn is offered at start, so a later message would run
after the result was submitted. What it lacks for ordinary calls is listed under
[level 3](#not-chosen), option (c). It is only *read* where it already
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
| `offered` | the runtime wrote it to the call's input. Nothing is named seen or understood. For `agy`, `offered` means the line was written to the input; it runs as a turn of its own after the running one. On a path that ends the launch first (an unreadable stream, an error `result` that ends the launch, the call's timeout) an offered line may never have run. |
| `offer_failed` | it was not written; `reason` is `input_closed`, `stream_unreadable`, `write_failed` or `call_ended`. A reader shows a message without an outcome as `offer_failed`, `call_ended`, when its attempt has a terminal record or its run is not live |

The text is data. It is JSON-encoded into one input line and cannot add a line, a flag or an
argument. Limits: UTF-8, no NUL, at most 8,000 bytes; at most 100 messages per attempt.

**O4. The readable stream shows a message where it was offered.** The runtime appends
`Operator (<by>): <text>` to `activity.txt` and, unless quiet, to the console, sanitized as
assistant text is. Re-emitted user messages are not printed a second time. For `agy` the entry
falls where the line was written, which for a line written mid-turn is before the rest of that
turn's text; the line's own reply follows that turn, as the next turn's text.
The [terminal activity rules](../../specs/providers.md#interactive-task-turns-run---chat)
cover text submitted in Claude, Codex and Pi and the submission count in `agy`.
Terminal input has no message file or delivery state.

**O5. The step's contract and the memo are unchanged.** The call must still write its typed
result; a call that was told to stop and writes none fails as today. The memo gains no field and
no record, and replay and the read model do not change. The messages are evidence beside the
attempt, like `usage.json`:

- **Input digest.** Messages are not part of it. `resume` reuses a committed step that was
  steered like any commit.
- **Resume.** An attempt that stopped before its commit is discarded and run again, as for any
  provider call. The new attempt receives none of the old attempt's messages.
- **Invalidate.** Unchanged: the step runs again without the messages.
- **A later turn.** An `agy` message runs a further turn after the turn that wrote the typed
  result, and that turn may rewrite the result bundle. The result is read after the process exits,
  so the last write is the one validated and committed.
- **A two-turn call's task launch** is judged by its last `result` (`is_error`). An operator's turn
  that ends in an error therefore fails the task launch, and the attempt, even when the first turn
  succeeded.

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
| Plain call, `claude_unrestricted_workspace`, launched with open input (the default) | follow and message commands | **yes** | fork command |
| The same, launched under `--no-chat` | follow command; reason `run_without_chat` | no | fork command |
| Plain call, other Claude templates | follow command; reason `prompt_in_argv` | no | fork command |
| Plain call, `agy`, launched with open input (the default) | follow and message commands | **yes** | `agy --conversation`, which appends |
| The same, launched under `--no-chat` | follow command; reason `run_without_chat` | no | `agy --conversation`, which appends |
| Plain call, `agy_metered` or `agy_plain` | follow command; reason `prompt_in_argv` | no | `agy --conversation`, which appends |
| Plain call, `pi` with default RPC input | follow and message commands | **yes** | none: ordinary calls are ephemeral |
| Plain call, `pi` under `--no-chat`, or explicit `pi_metered` / `pi_plain` | follow command; input closed | no | none: ordinary calls are ephemeral |
| Headless two-turn task on `pi` with default RPC input | follow and message commands; input closes for contract/correction | in its task turn | fork of the exact checked native file |
| Headless two-turn task on `pi` under `--no-chat`, or on `pi_metered` or `pi_plain` | follow command, input closed | no | fork of the exact checked native file |
| Pi two-turn task in its TUI under `--chat` (`pi`, `pi_metered` or `pi_plain`) | follow, watch and type commands | no; reason `interactive` | fork of the exact checked native file |
| Two-turn call of `claude_unrestricted_workspace` or `agy`, launched with open input (the default) | in its task turn as a plain call; reason `input_closed` from its contract turn on | in its task turn | as the plain call |
| Two-turn call of `claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace` or `agy` in a run started with `--chat`, its task turn in the TUI ([N10](provider_interactive_calls.md#n10-what-the-operator-gets-while-it-runs)) | follow command, then the watch and type lines; reason `interactive`, without the lines from its contract turn on | no; reason `interactive` (`orchestrator message` refuses `no_open_input`) | as the plain call |
| Ordinary prompt-driven call, Codex templates | follow command; reason `cli_reads_prompt_once` | no (*gate G3*, expected to fail) | fork command |
| [Native provider command](../../specs/providers.md#native-provider-commands) | follow command when the stream exists; reason `no_open_input` | no | ordinary A4 session checks |
| Agent turn (Claude or Codex adapter) | follow command; reason `agent_turn` | no | fork command, after the fork probes (A4) |
| Phased call (`:delivery :phased`) | `tmux ... attach -r` | no; reason `phased` | none; reason `no_session_id` |
| OMP call | follow command where it has a stream; reason `no_open_input` | no | none: `prompt resume` needs a link the evaluated runtime does not write |
| Command, run reference, host request, agent allocation | reason `not_a_provider_call` | | |

A plain call records a session id only when it ran with a transport: every call bound to a
built-in name does; a call bound to `<name>_plain`, or to a template the workflow registers,
does not. Without one, the ended row shows the reason `no_session_id`.

Level 3 adds a link wherever this table shows a fork command, `agy --conversation` or an
interactive call's type line, and nowhere else (X5).

## Level 1: The Command

**A1. The run page has a fifth tab, Chat.** `tab=chat` selects it; Activity stays the default.
For the selected row it shows, in order: one state line; the readable stream exactly as Activity
shows it; the messages the row's attempts received, each with its state (O3); and the commands
that apply. For a row that has ended and received no message, the tab is the Activity view plus
the continue command.

For a managed step the state is `managed`. Show only the
[navigator command](../workflow_monitoring.md#launch-and-rejoin-a-workflow)
for the exact selection. If the selection is missing or invalid, show
no command. This takes precedence over the ordinary message, follow,
terminal and continuation commands below, even after the step ends.

**A2. The state line gives one reason when an ordinary row cannot be messaged.** The reasons are:
`run_without_chat`, `prompt_in_argv`, `cli_reads_prompt_once`, `agent_turn`, `phased`,
`no_open_input`, `not_a_provider_call`, `input_closed`, `call_ended`, `no_session_id`. Each is
shown as one sentence that says what to do when something can be done (for `run_without_chat`,
a call that opens its input by default and whose attempt has no `messages/`: stop the run and
`resume` it, which opens the input of the calls still to run). No
control is shown that cannot work.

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
| `agy` | `agy --conversation <id>` | Appended to, unless the operator types `/fork` first to leave it as it was (`agy` forks only in its TUI; fork design, D9). The tab says so. A later step that names this conversation with `:continue-session` (fork design, D3) sees what the operator added |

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
every 3 seconds while the row is live. The stream's box is a reversed column that scrolls, which
a browser keeps anchored at its end, so the newest line is in view after every reload; the
addresses carry no fragment, since a fragment's navigation scrolls the page that holds the frame.
The reload address differs from the current one in its query (the stream's size and a value that
alternates with each load), so the browser fetches it even when the stream did not grow. The
reply to a message appears there, and so do the row's messages with their states, which the
page itself would show as of its loading. When the call has ended, the frame's last render says
so and links the tab in the top window. This needs no script.

**B4. Without `dashboard --write` the tab shows the `orchestrator message` line of A3 instead.**

## Level 3: A Terminal In The Browser

<a id="level-3-not-built-by-this-design"></a>
**Decided by the owner on 2026-11-30.** Shown level 1's sentence "This call has ended; continue
its conversation in your own terminal with the command below", the owner asked: "could we have a
link that takes you to an inbrowser tmux session", and after trying a prototype run by hand:
"terminal prototype go". That is option (b) of this section's earlier form, which recommended
stopping at the command to copy ([Not Chosen](#not-chosen)).

**What changed.** The earlier form costed a terminal as a vendored emulator script, a
pseudo-terminal per session and a live connection in the standard-library server. `ttyd` does all
three as a separate program, and it and tmux are installed on the owner's machine (`ttyd` 1.7.4,
tmux 3.4). What is left to design is what a request may cause and who owns which process.

**What it reaches.** Two things, both read-write:

- an ended plain call's continued conversation (A4), in a tmux session that outlives the browser
  tab;
- the live pane of an interactive task turn
  ([Interactive Provider Calls](provider_interactive_calls.md) N10), on the call's own tmux
  server, to which the browser only attaches. Decided by the owner on 2026-12-02 (that design's
  owner decision 6).

A live phased call's pane keeps level 1's attach line and gets no link
([Not Chosen](#not-chosen)). A live headless call still has no terminal: for it, "chat" stays
the readable stream and the message box. The command text of level 1 stays on the tab for a
person who prefers their own terminal.

*Observed* marks a statement from the probes [below](#ttyd-and-tmux-as-probed). *Help* and *Man*
mark one read from `ttyd --help`, `man ttyd` or `man tmux` and not run.

### The Shape

**X1. `dashboard --terminal` starts `ttyd` beside the dashboard, and the dashboard's routes do
not change.**

- Without the flag nothing in this section exists: the command starts no process, no page
  differs, and `ttyd` and tmux need not be installed.
- With it, the command starts `ttyd` once, before it serves, and ends it when it exits (X8).
- It refuses to serve, with the reason and exit status 2, when:
  - the address the dashboard bound is not a loopback address, the rule S2 states for `--write`;
  - `ttyd` or `tmux` is not on `PATH`;
  - `ttyd` has not started within 5 seconds. It counts as started when a GET of its base path
    answers 401 with `realm="ttyd"` and the child is alive.
- The dashboard's own routes stay GET-only and read-only and serve no script. No request to the
  dashboard starts anything. The terminal is another program on another port; a request to that
  port is what can start a process, or attach to a live call's pane, under X4 to X6.

**X2. `ttyd` is launched with one fixed argument list.**

```text
ttyd -d 1 -i lo -p <port> -b /<path> -c orc:<password> -O -a -W
     -t disableLeaveAlert=true -t disableReconnect=true -t titleFixed=<title>
     <python> -P -m orchestrator.dashboard.terminal <workspace roots>
```

| Part | Why |
| --- | --- |
| `-d 1` | `ttyd` logs errors only, and its standard error is the dashboard's, so a start that fails says why (*observed*: a taken port prints the bind error). At its default level it logs the credential when it starts; at this one it printed nothing in use, a wrong token included (*observed*). A test confirms that the output holds neither the credential nor the base path |
| `-i lo`, `-p <port>` | Loopback only, with no override (*observed*: it listens on 127.0.0.1). The port is a free loopback port the dashboard picks at startup. Remote use is an SSH forward of that port under the same number, because the tab's link names it |
| `-b`, `-c` | The path and the password of X3 |
| `-O` | `ttyd` compares the `Origin` header's host and port with the request's `Host` header, and refuses a websocket when they differ or when `Origin` is missing or `null` (*observed*) |
| `-a` | The page's query reaches the wrapper as arguments (X4) |
| `-W` | Keystrokes reach the terminal; without it `ttyd` drops them (*observed*) |
| The three `-t` | Options `ttyd` hands its page (*observed* that they arrive): no "leave page?" alert, because closing the tab is the way back and ends nothing; no reconnect by itself, so that a refused request is not retried in a loop; a fixed tab title that says how to leave (X7) |
| The command | The interpreter that runs the dashboard, with `-P`, the wrapper module, and the resolved workspace roots in the dashboard's order, as one JSON list. `ttyd` hands the words after the command to it untouched (*observed*) |

`ttyd`'s environment is the dashboard's, with three changes. `PYTHONPATH` is the parent directory
of the dashboard's own `orchestrator` package: with `-P`, the wrapper imports the code the
dashboard runs and never an `orchestrator/` package in the working directory (a worktree, a
workflow that edits this repository). `PYTHONPATH` precedes the standard library on the import
path, so a module planted in that parent directory (a `json.py` beside the package) is imported
by the wrapper too, and the wrapper loads the package's files fresh at each connection: a writer
of that checkout runs code in the next terminal session, as they already control the dashboard's
next start. The wrapper removes that variable before it starts tmux, so no session inherits it. `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` is absent, and so are the variables
of a Claude Code session the dashboard may have been started from (X9).

**X3. A password and a path, both new at every launch, guard the terminal. Neither is a secret
from the machine's other accounts.**

- *The password.* 256 random bits, for the user `orc`. The dashboard prints the terminal's host
  and port, the user and the password once, on its standard output, each on its own line under
  the dashboard's address. The browser asks for them once per launch: Basic credentials are
  scoped to the origin, port included. The dashboard writes the password nowhere else: not in a
  page, a link, a file, a log line, an environment variable or the wrapper's arguments.
- *The path.* `/` and 32 hexadecimal digits, 128 random bits. `ttyd` serves its page, its token
  and its websocket only under it. With the right password every other address answers 404 and
  a websocket elsewhere gets no answer; without the password every address answers 401 alike,
  so the path cannot be probed for (*observed*). A page that does not know the path cannot name
  the terminal at all.
- *Where the path shows.* In the links of the dashboard's own pages, which an account on the
  machine can read without a credential and another site's page cannot (`Host` check, no
  cross-origin access); in `ttyd`'s argument list; in the browser's history. It is in no
  `Referer`: the dashboard's own addresses do not hold it, the link carries `rel="noreferrer"`,
  and the terminal page requests nothing from another origin (*observed*: one page with no
  `src` or `href` that names another origin).
- **The exposure.** `ttyd` takes both only as arguments, and a process's argument list is
  readable by every account on the machine (*observed*: `/proc/<pid>/cmdline`, mode 0444).
  Another account that reads them can open the terminal and act as the owner. `--terminal` is
  therefore for a machine only its owner uses, or one whose `/proc` hides other accounts'
  processes (`hidepid`); the dashboard prints that sentence under the password. This is accepted
  ([Owner Decisions](#owner-decisions)). Keeping them out of the process list needs a relay
  ([Not Chosen](#not-chosen)).
- The password is not the write path's secret (S3), which stays in memory only. `--terminal` and
  `--write` are independent.

### What A Request Can Cause

**X4. A request carries three names and nothing else.** The tab's link is
`http://127.0.0.1:<port>/<path>/?arg=<workspace id>&arg=<run directory name>&arg=<step digest>`.
`ttyd` appends the three values, URL-decoded, to the wrapper's arguments and runs it without a
shell (*observed*).

- The wrapper parses no options. Its arguments are, by position: the roots, then exactly three
  from the request. Any other count is refused.
- Each of the three must match `[A-Za-z0-9._-]{1,128}` in full. The step travels as the first 32
  hexadecimal digits of the SHA-256 of its identity, because an identity can be longer than
  `ttyd` passes and can hold characters the decoding changes (*observed*: an argument over 250
  bytes is dropped with every argument after it; `+` arrives as a space).
- A refusal prints one line of fixed text with a code, repeats nothing from the request, starts
  nothing and exits 2. The wrapper also refuses when its input is not a terminal.

**X5. The wrapper runs the command the tab displays, resolved again from the run's records.**

- It scans the fixed roots as the dashboard does, finds the run by workspace id and directory
  name and the row by its digest, and asks the function the Chat tab asks (`chat_state`) for the
  row's reason and commands. It goes on for two row kinds only:
  - the reason `call_ended`, whose one command is the continue command of A4, which it starts in
    a session of its own (the rules below and X6);
  - the reason `interactive` when `chat_state` gives the row its two attach lines, that is, a
    live row whose `interactive.json` names a reservation `trusted_reservation` accepts and whose
    turn has no `interactive-turn.json` yet (N10). It attaches with the second, the type line
    (*The attach*, below).

  Any other row is refused with its reason code (`call_live` for a live call that accepts
  messages), and an `interactive` row without attach lines with `no_terminal`.
- One link serves both kinds, and the row's records decide which it is when the link is opened.
  A link shown while the task turn ran is refused with `no_terminal` once the turn has ended and
  the call goes on headless. Once the call has ended it is the ended row's link: it reaches the
  continued conversation, and X6's question stands before anything starts.
- No word of what it runs comes from the request. A request cannot choose a command, a flag, a
  directory, an environment variable or a session id; it can only name a row, and the row's
  records decide.
- The rules of level 1 hold because the code is the same: the session id only in its CLI's
  shape, no permission-bypass flag.
- Two rules are added because the command is now executed, not read:
  - the link of an ended row runs the displayed command in exactly the directory the tab displays: the call's
    recorded launch directory, accepted only when it is an absolute path that resolves to itself
    (no component is a symlink), is a directory and does not end in `;` (it is an argument of
    tmux, which reads a trailing `;` as the end of a command), and the wrapper enters it itself: tmux starts
    a session in a missing directory without an error (*observed*). The directory need not lie in
    the workspace root. An earlier form required that, and refused a legitimate row: the runtime
    launches a call in the `:workspace` its program chooses (a `list/map-effect ... :workspace
    dir` item may name a directory outside the run's workspace), and the record of that
    directory comes from the run's own journal, so containment added nothing: an agent that can
    rewrite the journal already acts as the operator. The Chat tab applies the same check and
    offers no link where the wrapper would refuse (X10). After
    entering it, the wrapper refuses unless the directory it is in is the one it checked, so a
    directory swapped for a symlink while the question waits is refused (*tested*). It resolves
    `tmux` to an absolute path among the absolute entries of `PATH` (an empty or relative entry is
    skipped) before it enters the directory, so a `tmux` planted there is not run. These checks are the wrapper's; the last one, against a swap after them, is the pane's
    own (X6). When the directory lies outside the run's workspace root, the question says so on
    its directory line, `in <directory> (outside the run's workspace)`;
  - the only values from the run's records among tmux's arguments have a checked shape: the
    session name of X6, the session id (A4) and the launch directory, which cannot end in `;`; for
    an attach, the socket path and the target, both built from the reservation's token, 32
    hexadecimal digits. tmux treats an argument that ends in `;` as the
    end of a command, even after `--` (*observed*).
- Text from the run's records that the wrapper prints has its control characters replaced.
- **The attach.** For an `interactive` row the wrapper checks that the reservation's
  `tmux.sock` is a socket, else it refuses `no_terminal`. It discards input that is already
  waiting (`termios.tcflush`), so that keys typed while the page connected do not reach the
  agent. Then it replaces itself with the type line, word for word, with `tmux` resolved to an
  absolute path among the absolute entries of `PATH`, as for an ended row:

  ```text
  tmux -S /tmp/orc-peer-<token>/tmux.sock attach -t orc-peer-<token>:provider-interactive
  ```

  - It asks nothing (X6).
  - It enters no directory and starts no session or pane, so the launch-directory checks above
    and X6's session name do not apply. It stays in `ttyd`'s directory, the dashboard's.
  - Its environment is `ttyd`'s (X2) without `PYTHONPATH`, and nothing in `ttyd_env` changes. The
    pane already has the attempt's environment (N11). An attaching client passes it nothing:
    tmux copies only the variables of its `update-environment` option into the session
    environment, which panes created later read (*Man*); on a server started with `-f /dev/null`
    that list is `DISPLAY`, `SSH_AUTH_SOCK` and six other display and login variables
    (*observed*).
  - `TMUX` stays as it is. tmux refuses a nested attach only from inside a pane of the same
    server, and `ttyd`'s terminal is never one (*observed*: from a pseudo-terminal the attach
    succeeded with `TMUX` unset, naming another server, and naming the same server; from a pane
    of that server it was refused).
  - Between the socket check and the attach the call may end its server. tmux then prints its
    own error and exits, and nothing is started.

*What this makes harder.* One link now has two meanings, chosen by the row's state. So a change
to the interactive design's attach lines (N10) is a change to an executed command, as a change
to A4's continue command already was. A read-only browser link would need a request value that
X4 does not have, or a second `ttyd` without `-W`.

**X6. A conversation runs in a tmux session, and the wrapper asks before it starts one.**

- The session is on the tmux server `orc-chat` (`tmux -L orc-chat`), apart from the operator's
  own sessions. Its name is `orc-chat-` and 16 hexadecimal digits of the SHA-256 of a JSON array
  of the resolved workspace root, the run directory name, the step identity and the native
  session id.
- *A session of that name exists* (asked by exact name, `-t =<name>`): the wrapper attaches at
  once.
- *None exists*: the wrapper discards input that is already waiting (`termios.tcflush`), prints
  the command, its directory and what it means (a new fork of the call's conversation; for
  `agy`, the call's own conversation, appended to), and asks. `y` and Enter go on. Any other
  input, the end of input or a hangup ends the wrapper with nothing started.
- In both cases it then replaces itself with tmux:

  ```text
  tmux -L orc-chat new-session -A -s <name> -- env -u ORCHESTRATOR_OUTPUT_BUNDLE_PATH -u <variable> ...
       sh -c 'cd -P -- "$1" && [ "$(pwd -P)" = "$1" ] || { printf "\n[the launch directory changed; nothing was started; press Enter to close] "; read -r _; exit 2; }; shift; "$@" || { s=$?; printf "\n[exited with status %s; press Enter to close] " "$s"; read -r _; }' sh <directory> <command>
  ```

  `new-session -A` attaches when the session exists. The launch directory and the command's
  words are separate arguments: the fixed script enters the first and runs the rest as `"$@"`,
  so no shell parses or joins them, and a word holding spaces, quotes or `$(...)` reaches the
  CLI unchanged and runs nothing (*tested*).
- **The pane checks its directory itself.** The tmux client hands the server its working
  directory as a string, and the server enters it again by path when it starts the pane, falling
  back to `$HOME`, so a directory swapped in the moment after the wrapper's last check could start
  the pane somewhere nobody displayed (the attack review produced 3 such starts in 150 racing
  trials). So the guarantee of X5 is enforced where the CLI starts: the script enters the
  directory with `cd -P` and goes on only when `pwd -P` equals it; otherwise it prints
  `[the launch directory changed; nothing was started; press Enter to close]`, starts nothing,
  and the session ends at Enter (*tested*, with a directory that is a symlink by the time the
  pane starts).
- **The question guards against a silent second fork.** Once the CLI has exited with status 0
  its session is gone (*tested*, 20 runs of 20), so a reconnect would fork the call's conversation a second
  time, and for `agy` append to it a second time. It does so only after the wrapper has said so
  and the operator has answered; keys typed ahead cannot answer. The earlier fork is a separate
  conversation in the provider's own store, and this link does not reopen it. The question is
  not what stops a hostile page: the path of X3 is.
- **A CLI that fails leaves its error readable.** A command that exits with another status than
  0 (a CLI that refuses a flag, a crash, an exit the operator forced, or 127 for a CLI that is not
  installed) keeps its session, with its last screen and the line
  `[exited with status N; press Enter to close]` (*tested*). The link attaches to that screen
  and starts nothing. Enter ends the session, and the link then asks again. No tmux option is
  set, and no session needs ending by hand in the ordinary case. tmux's own `remain-on-exit
  failed` is not used: on tmux 3.4 it often kept the dead pane of a command that exited 0, with
  no status, so the session stayed (measured, [ledger](../plans/2026-11-29-dashboard-chat-plan.md#ledger)).
- **An attach to a live interactive pane asks nothing.** The question guards against a silent
  second fork (or a second append to an `agy` conversation), and against starting a CLI whose
  first moments before a typed line are [not established](#not-established); a hostile page is
  stopped by the path of X3, not by it. An attach starts nothing, so neither applies.
  What an attach does at once is hold the call (N5): the call waits while the client is attached.
  Closing the tab undoes that, and the tab says so beside the link (X10), so a question would
  only add a step before every attach. Keys typed ahead are discarded, as before the question.

*What this makes harder.* Nothing confirms before a browser attach holds a live call; a person
who opens the link only to look holds it until they close the tab. Asking first later would add
a step to every attach.

**X7. Leaving is closing the browser tab.**

- The link opens the terminal in a new browser tab, so the run page stays where it was. The
  terminal page is `ttyd`'s and has no route back; its tab title, the same for every row, says
  to close it.
- Closing the tab, or detaching with Ctrl-b d, keeps the session and its CLI running
  (*observed*: `ttyd` hangs up the tmux client and the session stays). The link attaches to it
  again. The operator's `~/.tmux.conf` applies to the `orc-chat` server as to any tmux server
  they start (*Man*), so their prefix key and bindings replace the defaults named here.
- Quitting the CLI ends the session; a CLI that exits with another status than 0 first shows
  that status, and Enter ends it (X6). The page then shows `ttyd`'s "Press ⏎ to Reconnect", and a
  reconnect meets X6's question.
- **A live interactive pane is left the same way, but it is the call's.** Closing the tab, or
  Ctrl-b d, detaches the browser's client: `ttyd` hangs it up (X8), the client leaves the server
  and the pane runs on (*observed*: after SIGHUP no client is listed and the session stays).
  The hold ends, and the call goes on once the session has read idle for the quiet window (N5).
  Ending the dashboard hangs up every client of its `ttyd`, so it releases the hold too.
  Quitting the CLI in that pane (Ctrl-C twice, `/exit`) before the turn has ended fails the
  attempt, and `/clear` or `/resume` fails it once nobody holds it (N10). The call's server reads
  no configuration file, so its prefix is Ctrl-b whatever the operator's `~/.tmux.conf` says
  (N10). The runtime's notice that the call goes on once you detach shows in the client that
  started the hold.

*What this makes harder.* In the browser the two kinds look alike, but quitting the CLI ends an
ended row's own session and fails a live call. Only the tab's line, and the TUI the person
recognises, tell them apart; the tab title is the same for both.

### Who Owns What

**X8. The dashboard owns `ttyd`; the operator owns the sessions; the run owns a live call's pane.**

- *`ttyd`* is the dashboard's child, started from the main thread with the parent-death signal
  that `orchestrator/workflow/run_ref/holder_scope.py` uses, so the kernel ends it on every way
  the dashboard can die. On a normal exit and on Ctrl-C a `finally` ends it and prints the
  commands below. There is no signal handler.
- *A wrapper or tmux client* lives as long as its browser connection: it is hung up when the tab
  closes, when `ttyd` exits and when `ttyd` is killed (*observed*: SIGHUP in each case).
- *A session* is the operator's, like one started from the level 1 command. It survives the
  browser tab and the dashboard: the tmux server is not the dashboard's child. A later
  `dashboard --terminal` over the same workspace attaches to it, because its name depends on
  neither the dashboard nor its port. It ends when its CLI exits with status 0, after Enter when
  the CLI exited with another status, or when the operator ends it (X6). The dashboard never ends a session and never runs tmux. Sessions nobody
  quits accumulate, one idle CLI each.
- *Finding and ending them.* `tmux -L orc-chat ls` lists them;
  `tmux -L orc-chat attach -t =<name>` opens one in the operator's own terminal;
  `tmux -L orc-chat kill-session -t =<name>` ends one and `tmux -L orc-chat kill-server` all. The
  tab shows a row's session name.
- *No collisions.* Two steps, runs, workspaces or session ids get different names. Two
  dashboards over one workspace get the same name for the same call and so share its session,
  which is intended: one continued conversation per call. Their ports differ.
- *A live interactive pane* and its tmux server are the run's (N7, N11); the browser's client is
  only a client. A hold does not stop the run from ending the pane at the call's timeout or on a
  signal, and that ends the browser's client with it. The page then shows "Press ⏎ to
  Reconnect", and a reconnect is refused or, once the call has ended, meets X6's question (X5).
- *Two clients on one pane.* A second browser tab on the same row, or the type line in the
  operator's own terminal, attaches a second client; nothing refuses it. Both show the pane and
  type into it, and the window takes the size of the client used last (`window-size` `latest`,
  tmux's default on a server started with `-f /dev/null`, *observed*). Each read-write client
  holds the turn, so the call waits until the last one leaves.

**X9. Nothing here is the run's, except the pane an attach reaches.**

- **The one place the terminal touches a run** is the attach of X5: the browser's tmux client
  sits on a live call's own server, beside its agent. It can cause what the type line in the
  operator's own terminal can cause (N10), and nothing more:
  - what is typed reaches the agent, which runs with permission checks bypassed, and can change
    the result the call commits;
  - while the client is attached the turn is held (N5): the call waits, up to its `:timeout-sec`,
    after which it fails `provider_timeout`, or without limit when it has none.

  `interactive-turn.json` counts the lines submitted (`typed`) and does not say from which
  terminal. The client signals, locks and writes nothing of the run (the runtime itself writes
  the hold lines into `activity.txt`). Like every process of the terminal it carries no result
  locator and descends from no run (below); the run's signals reach it only by ending its
  server.
- No process of the terminal carries a result locator. `ttyd` is started without
  `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, and the session's command removes it again, because a tmux
  session's process gets the environment of the tmux server, not of the client that asked for
  the session (*observed*). So the scan of run visibility's P2 never counts a terminal as a live
  attempt, and `resume` is not refused because a terminal is open.
- No session carries the variables of the Claude Code session a dashboard may have been started
  from, which would tie the continued CLI to that session (its id, its messaging socket and
  token, its child-session marker). `ttyd` is started without `CLAUDECODE`, `CLAUDE_PID`,
  `CLAUDE_EFFORT` and every variable whose name starts with `CLAUDE_CODE_` (`CLAUDE_CONFIG_DIR`
  and the CLI's other settings stay), and the session's command unsets a fixed list of the known
  names (`SESSION_UNSET`, `orchestrator/dashboard/terminal.py`) with the result locator, so they
  are gone also from a session whose tmux server an earlier client started with them (*tested*).
  The limit: the tmux server keeps the environment of the client that started it, so a variable
  that is not on the list and that the server already holds reaches every later session until
  `tmux -L orc-chat kill-server`.
- The terminal's processes are not descendants of a run, so P1 does not end them with a call.
  Nothing here signals, locks or writes a run: the wrapper reads what the Chat tab reads. P1 to
  P3 are unchanged.
- The continued conversation is the operator's own, outside the run and not recorded there, as
  at level 1 (A4). It can change workspace files.

*What this makes harder.* The browser terminal is no longer outside every run, so a later
feature of it must say whether it reaches a live call. A browser tab left open holds a call, so a
call without `:timeout-sec` can wait on a forgotten tab.

### What The Tab Shows

**X10. A link above the command, and one line on how to leave.** For an ended row that has a
continue command, and for a live `interactive` row that has its attach lines (X5), on a
dashboard started with `--terminal` whose `ttyd` is running, the commands group shows, in order:

1. the link, a plain anchor with `target="_blank"` and `rel="noopener noreferrer"`: no script,
   no form and no frame, and the content policy does not change. Its text says what it opens:
   the continued conversation, or the call's terminal to type into;
2. one line: the terminal asks for a login, the user `orc`, with the password the dashboard
   printed once where it was started; the password is never on the page;
3. one line on how to leave:
   - for an ended row: the row's session name; closing the tab or Ctrl-b d keeps the session;
     quitting the CLI ends it; the link then asks before it starts again;
   - for an `interactive` row: while the browser tab is open the call waits, even after the
     agent has stopped, until the tab is closed or Ctrl-b d is pressed; quitting the CLI there
     fails the call;
4. the command text of level 1, unchanged: for an ended row the continue command, and under it
   `agy`'s note that it appends to the call's own conversation, which now applies to the link as
   well; for an `interactive` row the follow command and the watch and type lines.

Where the link shows, the state line names the link beside the commands; for an ended row it no
longer speaks only of "your own terminal". The `interactive` row's sentence, with or without a
link, names the tmux commands instead of counting them: a live row's follow command comes first,
so a sentence that counts them calls `tail -f` the watch line (as `CHAT_REASONS["interactive"]`,
`orchestrator/dashboard/commands.py`, does). The `data-reason` and `data-state`
attributes do not change. Otherwise:

| Case | The tab |
| --- | --- |
| The dashboard was started without `--terminal` | Byte-identical to level 1's |
| `ttyd` has ended since startup | No link; one line that the terminal has stopped and the dashboard must be restarted |
| The row has neither a continue command nor attach lines: an agent turn, a live call that is not `interactive`, a phased row, `no_session_id`, an `interactive` row whose turn has ended or whose record is not trusted | No link; what level 1 shows |
| The run directory's name does not match X4's pattern | No link; the command text stays |
| An ended row's launch directory is missing, is not a directory, is reached through a symlink, or ends in `;` (X5) | No link; one line that the terminal is unavailable for that reason; the command text stays below it |

The link of an `interactive` row needs no launch-directory line: the attach enters no directory.

*What this makes harder.* The tab now has two linked row kinds with different lines on how to
leave, and tests must tell them apart by attribute, not by wording.

**X11 is withdrawn.** It was a read-only link to a live phased call's pane
([Not Chosen](#not-chosen)).

### Who Can Do What

A terminal is the ability to run code as the operator. A person at it has a shell, through
tmux's prefix commands and the CLI's own shell escape: X4 to X6 bound what a request can start,
not what that person can do. Through the attach of X5 it is also the ability to steer a live
interactive call and hold it (X9).

| Who | What they can do | Why no more |
| --- | --- | --- |
| A page of another site, open in the owner's browser | Nothing: it cannot name the terminal | It does not know the path of X3, so whatever it makes the browser request answers 404 with the cached password and 401 without it, and starts no wrapper. It can therefore not navigate to the terminal, frame it or flood it with connections. It cannot read the path: the dashboard's pages are closed to another site, and the path is in no `Referer`. Behind the path stand the run directory's name, whose suffix is random, and for the websocket `-O` |
| A DNS-rebinding page, whose host name resolves to 127.0.0.1 | Nothing | It knows neither the path nor the password. `ttyd` checks no `Host` (*observed*), so these two are the guard, not `-O` |
| Another account on the machine | **Read the password and the path in the process list and use the terminal as the owner**, which includes typing into every live interactive call and holding it | Not prevented, and accepted with the printed warning (X3) |
| The run's own agent | Write the files the wrapper reads, the journal that records a call's launch directory among them. One confined to the workspace can also write project configuration in the launch directory, which the CLI runs on the host after the operator confirms. It can also write `interactive.json`, which names the pane a link attaches to | Level 1 shares all three: a session id of another shape gives no command, the level 1 command enters the same directory, and the type line is built from the same record. The launch directory is the one the runtime recorded, wherever the program's `:workspace` put it; the wrapper enters it only when it resolves to itself, and shows it in its question before anything starts. The wrapper attaches only to a reservation `trusted_reservation` accepts: a private directory of the operator's account under `/tmp`, with the recorded device, inode and boot. An agent that can rewrite the journal, or make such a directory, or is not confined, already acts as the operator |

### `ttyd` And tmux, As Probed

Probed on 2026-11-30 on the owner's machine: `ttyd` 1.7.4 (libwebsockets 4.3.3), started on
loopback with a stand-in command that records its arguments, environment and input, and driven
by a hand-written websocket client; tmux 3.4 on a private server. No provider CLI was started
and no browser was used.

`ttyd`:

- **Bind.** `-i lo` listens on 127.0.0.1 only. A port already in use makes it exit 1.
- **Credential.** With `-c`, a request without the credential gets 401 with
  `WWW-Authenticate: Basic realm="ttyd"`, and a websocket handshake without it gets no answer.
  `/token` returns the credential in base64, and the first websocket message must carry it: with
  a wrong one no process starts.
- **Base path.** With `-b /<path>` and the credential: `/<path>`, `/<path>/` and `/<path>/token`
  answer 200; `/`, `/token`, `/ws` and another path answer 404; a websocket handshake to
  `/<path>/ws` gets 101 and one to `/ws` no answer. Without the credential `/`, `/<path>` and
  `/<path>/` all answer 401. The three `arg` values arrive under the path as without it.
- **Where the credential shows.** In `/proc/<pid>/cmdline` (mode 0444) for as long as `ttyd`
  runs, and at the default log level in base64 in the `tty configuration` lines it logs at
  startup. With `-d 1` it printed nothing through page requests, a session and a wrong token,
  and printed the bind error for a taken port. It did not log the arguments of a request at
  either level.
- **Origin and host.** With `-O`, a handshake with another `Origin`, with `Origin: null` or with
  none gets no answer. `ttyd` checks no `Host`: a request with a foreign `Host` and a matching
  `Origin` is served when it carries the credential.
- **Arguments.** With `-a`, each `arg=` value of the query is appended to the command's
  arguments in order, URL-decoded (`%20`, `%26`, `%3B`, `%2F`; `+` as a space), as an argument of
  its own and with no shell (`$HOME` arrives as written). Other query keys are ignored. A value
  of 250 bytes arrives; one of 254 is dropped together with every `arg` after it. Words after
  the command, an `-m` among them, go to the command and are not read by `ttyd`.
- **Input.** Without `-W` a line the client types does not reach the command; with it, it does.
- **Signals.** When the client disconnects, when `ttyd` receives SIGTERM and when `ttyd` is
  killed with SIGKILL, the command receives SIGHUP. On SIGTERM `ttyd` exits 0.
- **The page.** One page of about 700 kB with no reference to another origin, served with no
  `X-Frame-Options` and no content policy. `-t` options reach it (`titleFixed`,
  `disableLeaveAlert`). Read in its script, not run: the page's path and query become the
  websocket's; after a close it reconnects by itself unless the close was a normal one or
  `disableReconnect` is set, and otherwise waits for Enter; leaving the page asks "Close
  terminal? this will also terminate the command." unless `disableLeaveAlert` is set.

tmux:

- `new-session -A -s <name> -- <words>` runs the words without a shell, in the client's
  directory when no `-c` is given. A second one with the same name attaches and runs nothing.
- A hangup of the client, like Ctrl-b d, leaves the session running. When its command exits
  with status 0 the session is gone.
- `start-server ; set-option -g remain-on-exit failed ; new-session -A ...`, as one command
  line: a command that exits with status 3, 127 (not found) or 130 leaves its session with
  "Pane is dead (status N, ...)"; the same line again attaches to it and runs nothing; one that
  exits 0 leaves no session. `kill-session -t =<name>`, and Ctrl-b x then `y` in the dead pane,
  end it. Measured again when T6 was built, the last of these does not hold reliably: a command
  that exits 0 often leaves a dead pane with no status (ledger, 2026-11-30); X6 uses an `sh -c`
  tail instead.
- A session's process has the environment of the client that started the server, not of the
  client that created the session.
- An argument that ends in `;` ends the tmux command, even after `--`:
  `-- sleep "5;" list-sessions` ran `sleep 5` and then `list-sessions`.
- `-c` with a directory that does not exist is accepted without an error.
- `has-session -t =<name>` matches the exact name only.
- `TMUX` in the client's environment did not stop `new-session` or `attach` on another server.
- For the attach of X5 (2026-12-02, a private server started with `-f /dev/null`, clients in
  pseudo-terminals): an `attach` succeeded with `TMUX` unset, naming another server and naming
  the same server; only an `attach` from inside a pane of that same server was refused
  ("sessions should be nested with care, unset $TMUX to force"). An attached client given SIGHUP
  left the server's client list, and the session stayed. `window-size` was `latest`, and
  `update-environment` listed `DISPLAY`, `KRB5CCNAME`, `SSH_ASKPASS`, `SSH_AUTH_SOCK`,
  `SSH_AGENT_PID`, `SSH_CONNECTION`, `WINDOWID` and `XAUTHORITY`.
- The socket directory is created with mode 0700. tmux resolves `TMUX_TMPDIR` to its real path,
  and a socket path of about 150 bytes fails with "File name too long": a test that sets it
  needs a short directory.

### Not Chosen

| Option | Why not |
| --- | --- |
| (a) Stop at the level 1 command | The recommendation while a terminal meant a vendored script, a pseudo-terminal per session and a live connection in the dashboard. The command text stays on the tab |
| (c) A terminal-backed launch mode for plain Claude and `agy` calls | Still the only option that gives a live call a TUI, and still a separate question with its own design. For an ordinary call the interactive mode lacks an end-of-turn signal (phased delivery has one only through its submit turn), usage (`no_transport`), a readable stream (it never reads pane text) and support per CLI (among the built-ins only `codex` declares it; submit keys and trust prompts differ by client and version). Claude's `--bg` and `claude attach` (help) may be a vendor route; help does not say how a background session reports completion or usage. Better decided once level 2 is in use and shows whether a message box is enough. Designed since 2026-11-30, for two-turn calls under `--chat`, in [Interactive Provider Calls](provider_interactive_calls.md) |
| A read-only browser link to a live interactive pane | Typing is what the owner asked the link for, and the tab's watch line opens the pane read-only in the operator's own terminal. A browser link would need a second `ttyd` without `-W`, or a request value that chooses `attach -r`, which X4 does not have |
| A question before an attach | It would guard nothing that closing the tab does not undo: an attach starts nothing (X6) |
| A request value that names the link's kind | The row's records decide (X5). A value would let a link shown for one kind choose a path the row no longer has |
| A link to a live phased call's pane, read-only (the withdrawn X11) | The owner asked for the ended call only. Level 1's attach line (A3) already opens the pane in the operator's own terminal. It would need a second `ttyd` without `-W`, and it rests on a check that has not been run: that a client attached to a phased attempt leaves the attempt's shutdown proof intact ([Not Established](#not-established)) |
| A dashboard route that starts one `ttyd` per click | It needs the write path's credential and `Origin` checks (S1 to S9), makes the dashboard start a process per request, and gives every session a port and a credential of its own. What it would add, that another site's page cannot start a session, the path of X3 gives |
| The operator's default tmux server | The sessions would sit among the operator's own, where other tools on the machine list panes and type into them. `-L orc-chat` is one flag, and one place to list and end them |
| The terminal in a frame inside the tab | A `frame-src` exception in the content policy, and a run page that reloads every 5 seconds while its run is live |
| A relay in the dashboard in front of a `ttyd` on a UNIX socket | The one way found to keep the password and the path out of the process list (X3). It puts a live connection and an authentication check into the standard-library server, which `ttyd` was chosen to avoid |
| A limit on connected terminals (`-m`) | It bounded what a page that knew a link could open. Without the path such a page opens nothing |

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
32 KiB (form encoding triples a non-ASCII byte or a line break, and a message may hold 8,000); an `Origin` header that names a loopback host with the dashboard's port (a missing one
is refused); a `Sec-Fetch-Site` header that, when present, is `same-origin` or `none`; today's
`Host` check; and a hidden token that is an HMAC, under the launch secret, of the route, the
run, the step and the attempt. A request that fails any check gets 403 and writes nothing.

**S5. A write does one thing.** It creates one message file through the function of O1. The step
is looked up among the run's rows. Nothing from a request becomes an argument, a path or an
environment variable; a message's text is data (O3).

**S6. What stays forbidden.** No dashboard route runs `resume`, `invalidate`, `report`,
`input answer`, tmux, a provider CLI, a shell or any other process, and the dashboard starts no
process but the terminal's `ttyd`, at startup and only under `--terminal` (X1). It writes no file
but a message file. It serves no script: `script-src 'none'` stays on every page. It makes no
external request and cannot be framed by another origin.

**S7. The content policy changes by one frame.** Under `--write` the run page adds
`frame-src 'self'` and `form-action 'self'`, and the frame route `chat/stream` sends
`frame-ancestors 'self'` in place of `'none'`. Every response adds
`Referrer-Policy: same-origin`, `Cache-Control: no-store` and
`Cross-Origin-Resource-Policy: same-origin`. The referrer policy must not be `no-referrer`: under
the Fetch standard a form post then carries `Origin: null`, which S4 refuses.

**S8. Provider credentials never enter a page.** The dashboard reads and passes none.

**S9. The session id on the tab authorizes nothing by itself.** It names a conversation in the
provider's home directory on this machine, and is shown only in its CLI's own shape (A4).

**The terminal has its own rules, X1 to X10.** It is another program on another port, with its
own flag and its own credential; S1 to S9 neither cover it nor depend on it, except that
`--terminal` refuses a bind that is not loopback as S2 does. What a hostile page, a rebinding
host name and another account on the machine can do to it is in
[Who Can Do What](#who-can-do-what). The last of these is not prevented (X3).

Whoever holds the terminal's password and path could already start an ended call's continued
conversation, and through it run code as the operator, outside any run. With the attach of X5
they can also type into a live interactive call's agent, which runs with permission checks
bypassed and whose result the run commits, and hold that call until they leave or its timeout
ends it (X9). That is what the call's own type line gives whoever can open its socket; the
terminal gives it to whoever holds the password and path. The guards of the path and the
password are unchanged.

*What this makes harder.* On a shared machine, another account that reads the process list can
now steer and stall live calls, not only start conversations of its own. That makes the relay
that keeps the password and path out of the process list ([Not Chosen](#not-chosen)) worth more.

## Where It Lands

| Work | Existing owner to extend |
| --- | --- |
| Input flags and the interactive continue command per CLI | The per-CLI tables of `orchestrator/providers/registry.py`; `plain_call` gains the open-input argument |
| Keeping the input open; writing a line; the close rule | `_execute_controlled_invocation` and the stdin writer, `orchestrator/providers/executor.py`. The launch passes the executor a callable that yields the next message, so `orchestrator/providers` does not import the message module |
| Framing a user line; reading an acknowledgment | The Claude transport codec, `session_transport_claude.py` |
| `--chat` / `--no-chat` on `run` and `resume` (open input by default); the `message` command | `orchestrator/cli/main.py`, carried like `stream_output` |
| Message files: send, scan, outcome, counts | One new module beside `attempts.py` in `orchestrator/workflow/evaluated/`, used by the launch, the command, `report` and the dashboard |
| The tab, the reasons, the commands | `run_page.py` and `commands.py` (`chat_state`); built |
| Credential, POST, the frame | `orchestrator/dashboard/server.py`, `preview.py` |
| The terminal: `ttyd`'s argument list, its start and end, the link, the session name, the wrapper | One new module, `orchestrator/dashboard/terminal.py`, which is also the wrapper (`python -m orchestrator.dashboard.terminal`). It takes the continue command, and a live interactive row's type line, from `chat_state` as that function returns them; `commands.py` changes only the `interactive` row's sentence (X10) |
| `--terminal`; `ttyd` started and ended around the server loop | `orchestrator/cli/main.py`, `orchestrator/cli/commands/dashboard.py`, `serve_dashboard` in `server.py` |
| The link and its line | `run_page.py` (`_chat`) |

## What This Makes Harder

- **The prerequisite.** A third command per CLI (plain, metered, open input), with its argv pins
  in tests. The close rule reads a vendor's stream and must follow it when it changes.
- **The record.** The mark that a step was steered lies beside the attempt, not in the memo; a
  run copied without its attempt directories loses it. Excluding steered runs by authority would
  need a digest of the messages in the commit, a memo format change.
- **Level 1.** The rule "never the locator" gains one exception to keep narrow.
- **Level 2.** The dashboard can no longer be described as read-only. Every later route must say
  whether it needs the credential.
- **Level 3.**
  - The `dashboard` command can no longer be described as starting nothing; a later feature
    must say whether it holds without `--terminal`.
  - Any change to the displayed continue command (A4) is now a change to an executed one, and
    `chat_state` has two consumers.
  - Two programs the package does not ship, used by the options of `ttyd` 1.7.4. A `ttyd` that
    changes `-W`, `-a`, `-b` or its page's options breaks the terminal, and only the tests on the
    real `ttyd` notice, where it is installed.
  - The password and the path in the process list rule out a shared machine until a relay
    exists. The path is also in every terminal link until the dashboard is restarted.
  - Nobody but the operator ends a session. Ending one from the tab would be a write, and so
    level 2's path.
  - Each of these needs more than this design: a link to a live phased pane, a tab title per
    row, a terminal inside the tab, a fixed terminal port for a standing SSH forward, returning
    to an earlier fork after its CLI has exited, a read-only browser link to a live interactive
    pane.
  - The link to a live interactive pane follows `chat_state`'s attach lines, which do not
    depend on the CLI. A Codex interactive row (interactive calls plan T3) gets the link with no
    change here, so T3 must give Codex the hold (N5) before its rows show attach lines.
  - A browser tab left open, or a connection that drops without closing, holds a live call
    (X9). The record does not tell typing in the browser from typing in the operator's own
    terminal.

## Spec Impact

| Contract | Spec text that changes |
| --- | --- |
| I1 to I6 | `specs/providers.md`: the open-input command of a template, when it is used, the prompt as first input line, when the input closes. `specs/cli.md`: `--chat` on `run` and `resume` |
| O1 | `specs/cli.md`: the `message` command, its refusals and exit statuses; the list of public commands |
| O2 to O5 | `specs/state.md` (attempt directories: `messages/`, written partly by a process that is not the run writer; what resume does with it) |
| O4, O6 | `specs/observability.md` (the operator entry in the readable stream; the report's counts) |
| A1 to A5 | `specs/cli.md` (evaluated readers: the fifth tab, the reasons, the commands, what the page reads under `effects/`) |
| B1 to B4, S1 to S9 | `specs/cli.md`: `dashboard --write` and the two `chat/` routes. `specs/security.md`, dashboard content isolation: the read-only rule holds without `--write`; with it, the one write of S5, the credential, the checks of S4 and the frame policy. The sentence that durable host input has no dashboard write endpoint stays true and is said to stay true |
| X1 to X10 | `specs/cli.md`: `dashboard --terminal`, its refusals with exit status 2 (a bind that is not loopback, `ttyd` or `tmux` missing, `ttyd` not started), the lines it prints at startup and at exit; under evaluated readers, the link and its line on the Chat tab and when they show. The sentence "Dashboard routes must not execute `resume`, `report`, tmux, provider CLIs, shell commands, or child processes" stays as written and stays true with the flag: no route executes anything. Added beside it: without `--terminal` the `dashboard` command starts no process either; with it, the command starts `ttyd` at startup, and a request to the terminal's port, which is not a dashboard route, can start tmux and, after the operator's answer, the provider CLI command the tab displays. "Copyable commands are rendered as inert text only" gains the link as its one exception. `specs/security.md`, dashboard content isolation: "Dashboard routes must be read-only" and the content policy stay true in both modes; one new paragraph for the terminal: loopback only, the password, the path and their exposure in the process list, the origin check, the wrapper's argument rule, that no request chooses a command, a directory or a flag, no permission-bypass flag, the question before a start. With the link to a live interactive pane: in `specs/cli.md`, the `--terminal` sentence (a request can also attach a tmux client to a live interactive call's pane), the wrapper's paragraph (the second row kind, which it now names beside `call_ended`, the attach command, the input it discards, no question, the refusal `no_terminal`) and the Chat tab's passage (the link and its two lines for a live `interactive` row, and the cases without one); in `specs/security.md`, the terminal paragraph (what the attach can cause: typing into the agent and holding its turn) and the interactive turns' readers bullet (the wrapper attaches with the type line built from the same record) |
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

| X1 to X10 | A stand-in `ttyd` on a closed `PATH` that records its arguments and environment and answers 401 with `realm="ttyd"` on the port it is given (variants: it exits at once; it answers 200); a stand-in `tmux` that records its arguments, directory and environment; the real tmux on a private server (`TMUX_TMPDIR`) with a stand-in `claude`, and the real `ttyd` with a stand-in command, each skipped where the program is missing | Without `--terminal` no process starts and every response is byte-identical. With it: a bind that is not loopback, a missing `ttyd` or `tmux` and a `ttyd` that does not start exit 2; the argument list and environment of X2; from a working directory that holds another `orchestrator/` package the wrapper imports the dashboard's; the password on standard output and in no page, log line, file or environment, and the path in terminal links only; `ttyd` gone after Ctrl-C, SIGTERM, SIGHUP and SIGKILL of the dashboard. The wrapper refuses every argument count but three, an argument outside the pattern, an unknown run or step and a row whose reason is not `call_ended`, and starts nothing; with no session it starts nothing before `y` and Enter, and input written before the question does not answer it; what it starts equals the displayed command word for word, in the launch directory, without the result locator and without the wrapper's `PYTHONPATH`; a session survives a hangup, is attached without a question, is gone when its CLI exits 0 and stays with its error when the CLI fails. The real `ttyd`: 401 without the password; 404 outside the path; no 101 for a missing, foreign or `null` `Origin`; the three `arg` values arrive decoded; its output holds neither the password nor the path. The tab shows the link only in the cases of X10. For a live interactive row (a `--chat` run with the TUI stand-in `tests/fixtures/providers/fake_interactive_claude.py` in the real tmux): the wrapper replaces itself with the type line word for word and asks nothing; it refuses `no_terminal` for a forged record, a turn with its `interactive-turn.json` and a reservation without a socket, and `no_tmux`, starting nothing; input written before the attach does not reach the pane; with `TMUX` set, naming the call's own server, it still attaches; its client holds the turn, a hang-up releases it and the call commits; two clients hold until both have left; through the real `ttyd`, a websocket opened with the link's values attaches and its close releases the hold |

The acceptance check of the whole, on a stand-in run: a person opens the Chat tab of a running
call, sends "stop after the first file", sees the entry and the reply in the stream, sees the
step commit, and finds the message in `report`. Level 2 adds one check by hand in a real browser:
a message sent from the form arrives. The tests post with a Python client, which does not
compute `Origin` as a browser does. Level 3 adds one more, with the real `ttyd` and tmux and a
stand-in CLI: the link opens a terminal after the password, the answer to the question starts
the session, closing the tab keeps it, and quitting the CLI ends it. Its link to a live
interactive pane adds one more, with the TUI stand-in: the link attaches with no question, typed
text reaches the agent, the call waits while the tab is open and goes on once it is closed
([interactive calls plan](../plans/2026-11-30-interactive-provider-calls-plan.md) T2.3). The
tests cannot show what a browser does.

## Gated Live Checks

Level 3 has none: no task of tranche 6 calls a provider. Each check below is provider spend on
a subscription login; no API key is used. Each needs its own approval
and a ledger entry in the plan before its first call. A check that fails stops its tranche and
returns the finding to design. What G1a's script showed for `claude` 2.1.332 is under
[Claude Stream Input, As Captured](#claude-stream-input-as-captured); running it again, for
another `claude` version, is spend like any other check.

| Gate | Establishes | Model, calls, cap, credential | Needed by |
| --- | --- | --- | --- |
| G1a | Claude stream input, by a direct scripted call (below) | `claude-haiku-5-5`, effort `low`; 2 calls; USD 0.50 priced; the owner's Claude subscription login | Any open-input code (I1 to I6) |
| G1b | The same through `orchestrator run --chat` and `orchestrator message`. **Run, passed** (2026-11-30): 3 calls, the third the one allowed for an infrastructure failure, USD 0.018 priced ([ledger](../plans/2026-11-29-dashboard-chat-plan.md#ledger)) | `claude-haiku-5-5`, effort `low`; 2 calls, one more on an infrastructure failure; USD 0.50 priced; the Claude subscription login | Calling I and O `Implemented` for Claude |
| G2 | `agy` stream input: how print mode takes the first prompt, the line shape, exit at end of input. **Run, passed** (2026-11-30): 2 launches ([captured](#agy-stream-input-as-captured)) | `gemini-3.8-flash`, effort `low`; 2 calls; 60,000 input tokens, since Gemini has no price row, and USD 0.25 if a priced model serves it; the owner's Google login of `agy`, key variables unset. The credential rule names the Claude and ChatGPT subscriptions only, so this needs the owner's word | Extending I1 to `agy` |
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

- **A TUI for a live headless call** ([level 3](#not-chosen), option (c)), a terminal inside
  the tab's own page, and ending a terminal session from the tab.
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
- **Level 3 is a terminal in the browser** (2026-11-30: "could we have a link that takes you to
  an inbrowser tmux session", then, after a prototype, "terminal prototype go"): for an ended
  call's continued conversation, behind `dashboard --terminal`, under X1 to X10.
- **Ruled by the coordinator on 2026-11-30**, on the points this page had left to the owner; the
  owner can say otherwise:
  - the password and the path in the process list are accepted, with the printed warning (X3);
  - the wrapper's question before a session starts stays (X6);
  - the sessions stay on a tmux server of their own (X6);
  - a live phased pane gets no link, and X11 is withdrawn ([Not Chosen](#not-chosen));
  - one tab title for every row is accepted (X7).
- **The browser terminal also reaches a live interactive call's pane** (2026-12-02: offered the
  start of tranche T2 of the
  [interactive calls plan](../plans/2026-11-30-interactive-provider-calls-plan.md), the owner
  answered "draft a design / plan, then esxecute"; owner decision 6 of
  [Interactive Provider Calls](provider_interactive_calls.md#owner-decisions)). **Ruled by the
  coordinator on 2026-12-02**, the owner can say otherwise:
  - the request keeps X4's three values, with no new value and no flag; the wrapper decides from
    the row's records (X5);
  - one link, read-write: the wrapper replaces itself with the type line the tab prints, built
    only from a reservation `trusted_reservation` accepts; no read-only link in the browser;
  - no question before an attach (X6);
  - leaving is closing the tab, which releases the hold, as ending the dashboard does (X7, X9);
  - the link shows only under `--terminal` with `ttyd` alive, for a live `interactive` row with
    its attach lines (X10);
  - Codex and `agy` interactive clients, a read-only browser link, the message box and any change
    to how the runtime runs the interactive turn are outside this decision.
- **Open input is the default of `run`, `py run` and `resume`; `--no-chat` turns it off**
  (2026-11-30, after the Chat tab told the owner that a call could not be messaged because its run
  was not started with `--chat`: "this should be the default"). Experiment launchers pass
  `--no-chat` (I1).
- **The default keeps calls headless; the interactive task turn needs `--chat` given explicitly**
  (2026-11-30, asked whether a run with no flag should also run every two-turn Claude call's task
  turn in Claude Code's TUI, the owner chose "Messages only"): with neither flag every supported
  call keeps its input open and stays headless; `--chat` adds the TUI for two-turn Claude calls;
  `--no-chat` closes input (I1).

**Open.**

1. **Level 3, option (c):** a terminal-backed launch mode for a live call, as its own design.
   Recommended: decide once level 2 is in use.
2. **Codex live messaging through `codex app-server`**, which its help marks experimental: a
   second transport for Codex calls, as its own design. Recommended: not now; decide after G3 and
   once level 2 is in use for Claude.
3. **Spend for G2 and G3**, each approved when its tranche is reached. G2 also needs the
   owner's word for the Google login. G1b was approved, run and passed.

## Open Questions

1. Should the tab list the messages of earlier attempts of a row, or only of the latest? This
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
   then *G1b*, run and passed.
4. **The web form and the write path (B1 to B4, S1 to S9).** Built. After tranche 3 has shown
   `orchestrator message` working from a terminal. *Gate:* the B and S tests against a real
   server; the check by hand in a browser; an independent security review of the diff.
5. **`agy` and Codex reach.** `agy` open input, and the task turn of two-turn calls, built after
   *G2* with stand-ins (I1 to I3 above); a Codex route only if *G3* shows one, returning to this
   page for its contract lines first.
6. **The browser terminal (X1 to X10).** Needs tranche 1 only: it is independent of tranches 2 to
   5 and of the write path, and makes no provider call. `--terminal`, `ttyd` started and ended,
   the wrapper, the link. *Gate:* the X tests with the stand-in `ttyd` and tmux; the tests on the
   real tmux and the real `ttyd`; the check by hand in a browser; an independent security review
   of the diff. Its link to a live interactive pane is tranche T2 of the
   [interactive calls plan](../plans/2026-11-30-interactive-provider-calls-plan.md).
