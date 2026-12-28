# Installed provider checks for live workflows

The [live workflow roadmap](2026-12-26-live-workflows-roadmap.md#verification)
requires separate installed evidence. This ledger covers transport mechanics
only. It makes no quality comparison or release decision. Keep every pytest
process on a closed path with stand-ins. Run these checks separately.

## Scope and limit

The coordinator authorizes up to eight Codex turns with ChatGPT subscription
login on the host, model `gpt-6-luna` at low effort, up to 120 seconds each.
Count each attempted dispatch, including a timeout or cutoff. No subagent
may spend this allowance. Stop on a usage limit. No fallback model,
other vendor, API key or container. Use only short synthetic data in a
disposable directory, read-only model access and no human approvals.
Keep session locators, account state, raw events and credentials out of
the repository. Report actual counts and token cost using the
[packaged rates](../../orchestrator/providers/price_table.json).

## Checks

- Compare an ordinary terminal response to the exact decoded text. Confirm
  there is a unique successful completion for the original request.
- Submit a fresh turn and a continuation using the same prompt. Check
  whether the native store distinguishes their independent request keys,
  response bytes, predecessor and generation after the transport exits.
- For a dedicated ORC question tool, check whether an exact tool completion
  distinguishes a delivered answer from server request cleanup. Check
  steering separately against the active turn and an expired selection.
- Use remaining calls only to settle a specific integration uncertainty
  or check a real ORC adapter route. A low-level protocol event proves
  only that event. A shim cannot qualify an installed integration.

The [App Server reference](https://developers.openai.com/codex/app-server)
and schemas exported by the installed CLI describe the protocol. Keep
unproven combinations disabled.

## Evidence

Preflight found Codex 0.180.0 and a ChatGPT login. Exporting the local
schema and checking login status dispatched no model turns.

### Native protocol, Codex 0.180.0

Three of eight authorized turns were dispatched. All completed on
`gpt-6-luna`, effort `low`, with read-only sandbox and approvals disabled.
Counts subtract the prior thread total on resume. Input excludes cache
reads. The price column estimates compute at the packaged rates.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Isolated question and steer | 458 | 27 | 0 | 0 | 0.00005930 |
| Persistent fresh turn | 2,071 | 7 | 3,712 | 0 | 0.00024772 |
| Same prompt after restart | 39 | 7 | 5,780 | 0 | 0.00006520 |
| Total | 2,568 | 41 | 9,492 | 0 | 0.00037222 |

The isolated thread had explicit base and developer instructions, no
inherited environments or capability roots, and a single dynamic tool.
A matching `item/tool/call` received a synthetic answer. The subsequent
`item/completed` identified the same dynamic tool call, successful status
and matching result. A concurrent `turn/steer` with the active
`expectedTurnId` returned that turn ID. The turn completed with one
matching final answer. This does not demonstrate blocking of a stale steer.

For the persistent thread, stop the server after the first turn. Resume
the thread in a second process. Dispatch the same text with a different
`clientUserMessageId`. In each turn the completed user item carried its
own `clientId`. The native log retained it as `item.client_id` in the
completed `UserMessage` event. Each turn had one completed
`AgentMessage` in `final_answer` phase and one matching task completion.
The existing native walker found two successive positions and no open turn.
No request key appeared in the prompt. Check the message identifier,
not the separate `clientTurnId` field. An isolated ephemeral session
does not establish this persistence property.

These are protocol observations. Admission of a production ORC route still
requires adapter integration, negative tests and crash recovery.

### Ordinary terminal extraction

At `e6b97f26a`, a fourth Codex turn used ORC’s
`ProviderExecutor.prepare_invocation` with `require_final_text=True`,
then `execute` and `verified_final_text`. For this check only, the probe
removed the built-in sandbox bypass flag, required read-only ephemeral
execution with tools and user configuration disabled, and requested an
independent CLI final-message file. Installed Codex 0.180.0 emitted one
started turn, one completed assistant item with phase `final_answer` and
one completed turn. The five bytes from ORC, the expected string and
the CLI file agreed exactly. The run took 2,248 ms. This qualifies the
terminal event shape for that mode. It does not test native recovery.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 1,471 | 7 | 6,400 | 0 | 0.00021460 |
| Codex total, four of eight | 4,039 | 48 | 15,892 | 0 | 0.00058682 |

### Restricted checked turns

The installed Codex schema limits `isolatedDynamicTools` to a fresh
ephemeral thread. The isolated question and persistent receipt checks
above cannot jointly qualify a persistent restricted agent. A separate
local check on Linux Landlock ABI 8 let an owner connect to a private
abstract Unix socket and denied a restricted process and its descendant
with `EPERM`. The writer still needs an end-to-end check with the same
restriction in place. See the [kernel interface](https://docs.kernel.org/userspace-api/landlock.html).

The coordinator adds a separate cap of two checked Pi 1.10.0 turns
through the same OpenAI subscription provider `openai-codex`, with
`gpt-6-luna` and low effort. Require OAuth readiness without an API key
and the host’s ChatGPT login. Use a disposable work and session directory,
the built-in context exclusions, no tools, no MCP servers and no
extensions. Each attempt counts before launch. Apply the same timeout,
privacy, cutoff and coordinator-only rules. Check a fresh and a resumed
turn for a unique checked marker, a settled response matching the native
successor, no tool activity and metered usage. Keep the profile unavailable
if the adapter cannot enforce this restriction or recover the same result.
This check can support a checked answer or a predicate. It cannot establish
support for steering through an agent tool.

At `33ec0c862` both Pi turns passed. Before each launch, ChatGPT login
was present and `pi auth check --provider openai-codex --no-refresh --json`
reported ready with OAuth. ORC prepared a native session and a continuation
using its built-in Pi adapter. The probe added `--no-tools --no-mcp
--no-themes --offline` to the built-in exclusions and set a private
`PI_CODING_AGENT_SESSION_DIR`. Each turn produced one settled assistant
message, no tool event and the expected JSON Boolean (`false`, then
`true`). The store’s `completed_turn` accepted the correct marker only
at the immediate closed successor of the recorded predecessor. The
persisted text and the transport result agreed. Verify the profile and
the actual writer socket together before enabling these actions.
No instruction or steering tool was exercised through Pi.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pi fresh | 496 | 5 | 0 | 0 | 0.00005210 |
| Pi resumed | 550 | 5 | 0 | 0 | 0.00005750 |
| Pi total, two of two | 1,046 | 10 | 0 | 0 | 0.00010960 |

### Keyed Codex session, first ORC adapter check

With the bridge at `18aec8a9c` (native event-type validation tightened
in `6899ce659`), the coordinator exercised `ProviderExecutor`,
`AgentTurnControl`, closed-successor verification and prepared text on
Codex 0.180.0. Each invocation used the built-in command with sandbox set
to read-only and the probe feature exclusions. The launch checked the
selected OpenAI model, workspace, sandbox and disabled approvals. No
interactive access or general tool isolation was tested.

The fresh process finished in 1,762 ms. The stored locator was present
before the prompt was released. The user key, turn ID, five terminal
bytes and prepared digest agreed. A different key and generation failed
to resolve. The next process stopped after 725 ms. During resume, a
`thread/tokenUsage/updated` for the preceding turn arrived after the
`thread/resume` response. The bridge rejected the event as a mismatched
turn. An independent resume with no `turn/start` verified the same
predecessor ID and total of 9,293 tokens. The attempted successor was
open in the store. Do not resend or reuse this thread.

Both attempts count toward the eight-turn cap. The interrupted turn has
no new verified usage. Its cost is unknown. The subtotal includes only
observed usage. Use the remaining two attempts for a new matched pair
after the bridge handles the predecessor notification.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyed fresh | 1,990 | 7 | 7,296 | 0 | 0.00027546 |
| Interrupted resume | Unknown | Unknown | Unknown | Unknown | Unknown |
| Codex observed, six attempts | 6,029 | 55 | 23,188 | 0 | 0.00086228 |

### Keyed Codex session after correcting resume

At `37124d35f`, a closed-path replay reproduced the prior-turn usage
notification. The bridge ignores it only for the same resumed thread
before the new turn starts. The coordinator repeated the read-only
check on a fresh session and resumed it in another process. Each process
ran the same built-in adapter, using `--sandbox read-only` and
`--disable-probe-features`. The latter disables selected optional
features. This is insufficient to qualify an agent with restricted tools.

The fresh and resumed attempts took 2,417 ms and 2,048 ms. Both used
the same synthetic prompt. Each returned a single assistant message,
a terminal event with the matching native turn ID and the expected five
UTF-8 bytes. The prepared digests agreed. The continuation started at
the first receipt’s end position, used a different request key and turn
ID, and retained the same thread. Neither wrong-generation nor wrong-key
queries resolved. After the continuation, a query for a fresh append
using the first key correctly failed. The check uses the installed
adapter and a private text-mode attempt. Public source admission and
crash recovery have separate checks in the [results plan](2026-12-26-live-results-plan.md).

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 1,990 | 7 | 7,296 | 0 | 0.00027546 |
| Resumed, after subtracting the first total | 42 | 7 | 9,283 | 0 | 0.00010053 |
| Codex observed, eight of eight attempts | 8,061 | 69 | 39,767 | 0 | 0.00123827 |

The initial allocation is closed. Counting the two Pi turns, ten
attempts produced nine completed replies and USD 0.00134787 in
observed priced tokens, plus one unmetered interrupted attempt.

### Offline Pi clone boundary

At `16d1b5699` the coordinator checked the installed Pi 1.10.0 CLI with
a fresh disposable home, no credentials, no tools or commands, offline
mode and a private session directory. Input consisted of copies of the
two-turn synthetic file above and its first closed checkpoint. ORC's
`PiNativeStore.head` checked the selected terminal position before
`pi --mode rpc --fork FILE`. Both runs produced an idle session with
a new identity. `get_state`, `get_messages`, `get_entries` and
`get_commands` verified the five or three messages, the full selected
entry list and zero discoverable commands. Each native file preserved
the exact bytes of every non-header row and the same closed turn ID
and end line. Both source copies and the original stayed unchanged.
An initial probe used the unsupported `get_session_entries` name,
then repeated both copies with `get_entries`.

Four local launches used only inspection requests, with zero model
turns and zero token cost. This proves cloning a supplied closed file.
It grants no input authority, checkpoint for an advanced history or
interactive fork capability. L2 must still check an immutable boundary,
isolation, explicit confirmation and unchanged workflow replay through
the implemented path.

### Persistent managed interaction probe

The coordinator authorizes up to two new Codex 0.180.0 turns, each on
`gpt-6-luna` low with the ChatGPT subscription, for the managed worker
boundary. Keep the read-only, offline workspace sandbox, disabled
approvals, minimal tools, 120-second timeout, no fallback, host-only
credential and cutoff rules above. Count every attempted dispatch,
including incomplete turns. Do not retry an uncertain action. No agent
other than the coordinator may spend this allowance.

Check a dedicated ordinary question, reply completion and a keyed steer
on a persistent thread. Restart the server for a continuation. Send the
previous turn's stale target while the new turn is waiting and check
whether the old steer could enter that turn. Compare the app-server and
native events, with particular attention to the number, order and keys
of user items in each turn. These checks are protocol evidence, separate
from ORC adapter qualification.

Both turns completed on the requested model and effort. A separate
initialization check launched no turn. The worker used a persistent
`thread/start` with `dynamicTools` and an ordinary `thread/resume` after
restarting the app-server. Both issued the same synthetic `orc_ask`
request. Each `item/completed` matched the tool call ID, turn, successful
status and exact returned content. The native `DynamicToolCall` records
held the same arguments and result. The single final answer in each
turn matched that result.

- A steer with a distinct `clientUserMessageId` and the active
  `expectedTurnId` returned that exact turn ID. The live stream and
  stored turn both contained two user items with the respective request
  and steer IDs. The single-user successor proof correctly refused it.
  A managed verifier must prove every additional item against this
  turn's journal. Keep the ordinary single-user proof strict.
- The second turn refused a steer with the preceding turn's ID
  (RPC error `-32600`). Neither the stream nor the native history
  contained the stale input. The second turn had one matching user
  item and passed the ordinary successor proof.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh, active steer | 5,975 | 66 | 11,747 | 0 | 0.00074797 |
| Resume, stale steer | 105 | 35 | 11,977 | 0 | 0.00014777 |
| Two of two | 6,080 | 101 | 23,724 | 0 | 0.00089574 |

The probe is closed. The twelve model attempts so far have USD 0.00224361
in known priced tokens plus one earlier interrupted attempt without a
usable total. None of these probes establishes safe restricted Codex
leads or writable native terminal access.

### Pi tool allowlist on a closed input channel

Six local Pi 1.10.0 RPC launches ran without credentials or a model
request. Each used an empty configuration, the restricted context flags,
`--no-extensions --no-mcp --no-themes --offline` and one explicit,
trusted extension registering a synthetic `orc_steer` tool. The extension
reported the registered and active tool sets on session start. A local
project extension would have recorded a file if discovered. That file
remained absent. Each process answered only `get_state` and exited cleanly.
The private copy and source bytes were unchanged after each fork.

| Tool selection | Registered | Active | Checked on |
| --- | ---: | ---: | --- |
| `--no-tools` | 0 | 0 | Fresh and forked |
| `--no-builtin-tools` | 9 | 1 | Fresh and forked |
| `--tools orc_steer` | 1 | 1 | Fresh and forked |

Only the third configuration confined both sets to the selected tool.
The test established startup policy. Actual tool invocation, authority,
delivery, continuation and recovery still need independent checks.

### Restricted Pi through the evaluated writer

The coordinator authorizes at most two additional Pi 1.10.0 provider
invocations, one fresh and one continuation, with `openai-codex`,
`gpt-6-luna` and low reasoning effort. Use OAuth on the host after
checking both subscription logins, no API key, no other provider, no
tools or workspace extensions, one private working directory and one
private session root. Each guarded dispatch counts even on cutoff. Limit
each to 120 seconds, stop on any usage limit and allow no retries.
No subagent may use this allowance.

Exercise the checked `Bool` channel through the evaluated writer and
the code-owned socket restriction. Check exact marker and predecessor
binding for two different booleans, a private exchange for each turn
and stable replay with zero provider invocations. This covers the
restricted tool-free profile alone. It cannot prove the steering
extension, Codex worker transport or public multi-agent CLI.

This allocation closed on `3e4640113`. A closed-path stand-in first
exercised the entire probe. A second check stopped at the prepared
invocation before provider dispatch. On the installed route the guarded
executor then dispatched exactly twice. The first call returned `true`
and the continuation returned `false` in 3,479 ms and 3,411 ms
respectively. Both returned one terminal assistant message with zero tool
events. The writer checked the session predecessor, recorded two native
bindings and closes and committed the corresponding results. Reading both
distinct attempt selections after the second call returned the verified
private exchanges. Repeating evaluation returned `false`, left the
journal byte-identical and triggered no additional provider invocation.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restricted fresh | 546 | 5 | 0 | 0 | 0.00005710 |
| Restricted continuation | 647 | 5 | 0 | 0 | 0.00006720 |
| Two of two | 1,193 | 10 | 0 | 0 | 0.00012430 |

The fourteen model attempts to date have USD 0.00236791 in observed
priced tokens plus the interrupted attempt with missing usage. This
exercise bound `PiRestricted` directly. The actual operator socket,
scoped tool and public launch path require their own evidence.

### Managed Codex worker through the evaluated writer

The coordinator authorizes up to three new Codex 0.180.0 dispatches, one
direct worker followed by a fresh agent turn and a continuation. Use
`gpt-6-luna` low, ChatGPT login only and the read-only, no-approval
sandbox on the host. Isolate the synthetic work and allow only the
scoped ordinary question tool for interaction. Do not authorize a lead
or an interactive terminal. Limit each call to 120 seconds. Count every
attempt including a cutoff, allow no retries or model substitution, and
stop on a usage limit or an ambiguous offer. The coordinator alone may
use these calls.

Use the real managed adapter and a scripted in-process operator on the
writer thread. Require positive question provenance, verified receipt
of a checked response, acknowledgement of a steer to the exact open
turn and local rejection of a stale target on a later turn. Check
metering, native linkage for both agent turns, result carriage and
no-dispatch replay separately. This does not exercise the CLI listener,
Pi responder or concurrent model calls.

The allocation closed at `3410bc566`. The final dry invocation refused
to dispatch, and two closed-path rehearsals passed before the installed
exercise. A synthetic configuration check started a local marker process
with `mcp_servers={}` alone. An explicit per-server disable prevented
startup. The managed adapter now reads configuration before the thread,
disables configured servers by name and disables hooks. A thread setup
check verified absent configuration origins and layers. These setup
checks sent no model request.

All three model calls completed. On each turn the writer received the
ordered options from `orc_ask`, proposed a steer before the answer and
verified both acknowledgements. It rejected both prior targets while
a later turn was open. The direct, fresh and continued calls returned
`"yes"`, `"no"` and `"yes"` respectively. The continuation's predecessor
was the fresh agent commit. Three distinct selections reopened the
corresponding exchanges. Replaying the checked run returned the same
concatenated result and changed no journal bytes or dispatch count.

| Turn | Elapsed ms | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct | 5,400 | 9,709 | 101 | 28,612 | 0 | 0.00130752 |
| Fresh agent | 4,619 | 9,602 | 79 | 18,899 | 0 | 0.00118869 |
| Continued agent | 4,913 | 368 | 79 | 29,202 | 0 | 0.00036832 |
| Three of three | 14,932 | 19,679 | 259 | 76,713 | 0 | 0.00286453 |

The cumulative 17 dispatches include USD 0.00523244 in observed priced
tokens and one earlier interrupted attempt without a measured cost.
The result applies to the explicit managed profile, synthetic questions
and in-process operator only. Ambient configuration remains trusted.
The controlled checks establish neither general tool isolation nor safe
Codex lead privileges. Only the dedicated tool supplied a question.

### Pi scoped lead through the evaluated writer

The coordinator authorizes at most two additional Pi 1.10.0 dispatches
on `openai-codex`, `gpt-6-luna`, low effort. Use OAuth on the host,
no API key, no model substitution and no extensions other than the
packaged `orc_steer` proposal tool. Limit each invocation to 120 seconds,
including the tool cycle. Require one tool request and a final reply per
invocation, meter all assistant messages and report deviations. Stop on
a limit, an invalid first turn or unresolved delivery. Each dispatch
counts, with no automatic retries. Only the coordinator may use this
allowance. Use private scratch space and a closed-path stand-in worker.
No live Codex worker invocation is authorized by this check.

Run one fresh and one continued service turn under one lead, each
dispatched by a different exposed worker question. Check that the new
selection is valid for its turn, the prior selection is never reused,
steering and reply arrive separately, all tool cycles are metered,
and the result, session history and replay agree.

Two no-credential probes with Pi 1.10.0 showed that Pi sends extension
stdout writes to the diagnostic stream. The original stand-in would
have accepted an event that never reached the JSON reader. The packaged
extension now emits its startup record explicitly on stderr. In five
more offline launches the complete diagnostic stream matched the same
42-byte record, independently of the session header. These covered
fresh and forked RPC and fresh, forked and continued JSON sessions.
A project extension did not execute. Neither a private copy nor the
original session changed. Repeating all five checks after disabling
cache warming produced the same results. The twelve startup checks
sent no prompt and required no subscription.

The allocation closed at `33edf2925`. A stand-in rehearsal covered
the complete check. A forced pre-launch stop tested the budget guard.
The installed Pi adapter then ran one fresh service turn and one
continuation. Both used exactly one `orc_steer` and a final checked
answer. The writer bound two distinct exposed branches in succession,
observed a different selection key for each, and
verified both steers and both answers through the Codex stand-in.
It matched the native predecessor, recorded the results `yes` and `no`,
and left the journal byte-identical on replay with zero new launches.
The two usage records covered all four assistant messages.

| Invocation | Milliseconds | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pi lead fresh | 6,028 | 1,970 | 72 | 0 | 0 | 0.00023300 |
| Pi lead continuation | 5,000 | 1,433 | 73 | 1,354 | 0 | 0.00019334 |
| Two of two | 11,028 | 3,403 | 145 | 1,354 | 0 | 0.00042634 |

Cumulative usage covers 19 dispatches. The 18 metered dispatches total
USD 0.00565878. One earlier interrupted attempt has no usable price.
This check used one installed provider and a worker stand-in. It did
not test the operator socket or live cross-provider dispatch.

### Headless controls through the public CLI

The coordinator authorizes up to three more dispatches across two
disposable workspaces. Use installed Codex 0.180.0 and Pi 1.10.0 with
`gpt-6-luna` at low effort, subscription authentication on the host,
`--max-retries 0`, a USD 0.01 priced-token cap per run and at most
120 seconds per call. Repeat neither exercise. Count every attempted
launch. Allow no subagent spend, API key, untrusted provider setup,
permission approvals or other model. Stop on a limit, missed first
receipt or ambiguous operator action. Use the same private scratch,
closed tests and synthetic data policy as above.

1. Run one managed Codex worker with no lead. Use the real report and
   `live answer` from separate processes. Require a single decision,
   a verified delivered reply and a result matching the operator.
2. Run a fresh managed Codex worker under a Pi lead. Require one
   structured question and one Pi service invocation, checked answer,
   verified worker result and metering. A steer here is optional and
   counts as delivered only with the worker's proof.

Use the product CLI entry point with a process-local budget check that
can refuse a dispatch. Check the actual writer and reader. No alteration
of admission, grant or delivery logic. Verify dry-run, published
exchanges and unchanged no-dispatch resume on each successful run.

### Skill delivery protocol checks

The L3 plan requires separate proof of a checker turn and of a steer.
The installed Codex 0.180.0 schema permits a typed skill block alongside
a text block in each call. In a private Git workspace, a metadata-only
`skills/list` found exactly one enabled local fixture, with no plugin,
tool dependency or scan errors. This made no model request.

The coordinator authorizes at most five additional synthetic calls,
`gpt-6-luna` at low effort, on the same Codex installation and ChatGPT
subscription login. Limit each to 120 seconds. Count each dispatch,
including an interrupted turn. No retry of an ambiguous action. Stop
on a usage limit, a different policy, a contradictory native record
or a missing usage receipt. Use a read-only sandbox with network
disabled in the sandbox, no execution environment, no approvals, hooks,
MCP tools, external skills or API keys. No delegation of spend.

1. Test a keyed skill start. Inspect both the completed user item and
   the native record. Require an answer containing a marker available
   only from the body of the local skill. Reopen the same thread in a
   new process and replay the same input with a second key only after
   a successful match. Check the two terminal positions independently.
2. Hold a separate worker at a synthetic `orc_ask` callback. Steer
   with the skill and argument bound to that exact turn. Require RPC,
   completed user item and native evidence. Verify that a stale target
   cannot change the session.
3. If a typed skill input fails to preserve the command, test the
   existing Codex native mention representation separately within
   this cap. Reject ambiguous arguments. No fallback in the product.
   Leave unsupported modes disabled. Protocol evidence by itself does
   not qualify an ORC adapter.

#### Installed Codex 0.180.0 result

The five-call allowance is closed. At `9f1e094b8` all five used
`gpt-6-luna` at low effort. One local probe failed syntax checking before
any dispatch. Every model turn was metered. The resumed count subtracts
the previous thread total. Cache writes were zero.

| Protocol operation | Input | Output | Cache read | USD at packaged rates | Body-only marker returned |
| --- | ---: | ---: | ---: | ---: | --- |
| Fresh typed skill and text, ordinary lookup | 1,880 | 10 | 7,296 | 0.00026596 | No |
| Fresh native mention and argument, explicit root | 2,045 | 17 | 7,296 | 0.00028596 | Yes |
| Same mention, new key after process restart | 162 | 17 | 9,338 | 0.00011808 | Yes |
| Steer with native mention and argument | 9,470 | 412 | 9,348 | 0.00124648 | No |
| Steer with both typed skill and native mention | 9,455 | 295 | 9,348 | 0.00118648 | No |
| Total | 23,012 | 751 | 42,626 | 0.00310296 | |

Every live and stored user item matched the supplied content and key.
The first call preserved its skill block but the recorded model input
lacked the skill body. For the next four checks the local fixture root
was also registered through `skills/extraRoots/set` before lookup.
On both checker starts the saved model input included a separate skill
body, followed by the exact expected terminal reply. The keyed ORC
store reader matched each unique successor. Two setup choices changed
between the first two checks, so neither isolates which change mattered.

For both steer checks the server accepted the exact active turn and
rejected a subsequent steer to the closed turn. The live and native
records agreed on both user keys. Neither turn's recorded model input
contained the body. Keep live native skill steering disabled. For a
separate checker the positive candidate is the registered, confined
skill root and the provider's native mention. Still require the
restricted ORC adapter, exact command and argument, and independent
end-to-end verification. Do not generalize this result to arbitrary
workspace skills or a different provider.

Through this check there were 24 dispatches, 23 metered for
USD 0.00876174 in priced tokens, plus one earlier interrupted
dispatch with unknown cost.

### Public CLI compatibility outcomes

At `4b50d82e8` the closed-PATH rehearsal passed both routes.
The two installed checks then used all three authorized dispatches,
with no retry or limit. The worker used Codex 0.180.0. The lead used
Pi 1.10.0. Each turn used `gpt-6-luna` at low effort.

| Run and turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Owner route, worker | 9,543 | 62 | 9,408 | 0 | 0.00107938 |
| Lead route, worker | 9,512 | 60 | 9,413 | 0 | 0.00107533 |
| Lead route, responder | 1,950 | 72 | 0 | 0 | 0.00023100 |
| Three of three | 21,005 | 194 | 18,821 | 0 | 0.00238571 |

The owner route took 4,087 ms of provider time. From another process
the operator read the current request in `report` and used `live answer`.
The worker committed `no`. On the lead route the provider durations in
completion order were 5,055 and 8,291 ms. The worker committed `yes`.
The writer recorded one request per run, an acknowledged reply in each
and one acknowledged steer on the lead route. Both routes passed dry-run
before launch and published readable exchanges. Neither resume changed
the journal or dispatched a call. These checks exercise headless control.
Native input and attachment need separate evidence.

Through this check there were 27 dispatches, 26 metered for
USD 0.01114745 in priced tokens plus one interrupted dispatch of
unknown cost.

### Historical Codex forks

Codex 0.180.0 exported `thread/fork` with `lastTurnId`. On the host the
two earlier synthetic skill turns were complete. The pinned digest of the
first prefix and the digest of the entire rollout both matched. The first
seven checks allowed only inspection, configuration and fork messages.
None started a model turn.

Two requests that disabled `excludeTurns` were refused. With it, three
ephemeral forks were idle and named distinct IDs and the right parent.
The server refused `thread/turns/list` and `thread/read` with turns
(`-32600`). It did not expose `thread/items/list` (`-32601`). Two
additional checks used a fresh, signed-out store containing a byte copy
of the original rollout. The server found the correct file and ID and
reported zero turns, so the check stopped before forking. None changed
the original. An ID and an idle status alone do not prove the context.

An eighth check used [a saved fork](https://learn.chatgpt.com/docs/app-server)
of the same synthetic source under its original subscription. An
independent idle ID in a new file identified the right parent. Paging
its turns showed exactly the first completed ID, with equal items, and
no second turn. The page and the source read represented the enclosing
row differently. Neither item order nor content changed. The check
deleted only its own temporary copy and proved the original unchanged.
It never started or steered a turn. All eight checks together added
zero dispatches and USD 0. This establishes a local clone operation.
ORC still needs a completion-bound checkpoint, consent, isolation and a
live exercise before offering it to users.

### Launched navigator through Pi

After the closed-PATH launch and replay pass, the coordinator authorizes
one synthetic `run --join` on Pi 1.10.0 with the scoped lead profile.
Use only the existing OpenAI Codex subscription, `gpt-6-luna`, low
effort. Two dispatches maximum. The first is a checked program turn
with a 120 second timeout. The second is an explicit `converse`
request after terminal loss and reattachment, subject to the writer's
300 second service limit. Use `--max-retries 0 --max-cost-usd 0.01`.
The cost guard can stop later admission. It cannot bound an in-flight
reply. Count any cutoff as a dispatch. Stop on quota, an uncertain
outcome or missing proof. No model fallback or retries.

Hold the scope open with a local command. Check one native history,
the response to the second turn, the earlier verified exchange, the
original workflow output and byte-stable replay. Use private temporary
files and keep all source and output synthetic. Do not invoke a test
runner with a real provider. No quality comparison.

At `0074d33bb` on Linux the coordinator launched with a real
pseudoterminal and the installed profile above. The navigator
followed the lead, printed recovery instructions and exited zero on
loss of its controlling terminal. The writer survived with a single
session. A new `join RUN --select KEY` reached the idle predecessor.
The operator's turn recalled the synthetic word from the program
turn. After detach and release, the earlier exchange contained only
the original turn and the workflow output remained `archive`.
Replaying the completed run preserved the memo and native history
byte for byte. This demonstrates the ORC navigator and two scoped
turns. It grants no direct terminal access or historical fork.

Two dispatches used 752 input and 7 output tokens, then 863 input
and 9 output, no cache. Priced total USD 0.00016950. There were no
retries or quota cutoffs. The cumulative compatibility total is 29
dispatches, 28 metered for USD 0.01131695 plus one prior interruption
of unknown cost.

### Pi fork through the join terminal

The coordinator verified Pi 1.10.0 locally without a model request.
An idle clone of a synthetic completed exchange reported the fork
file, its new session ID, the exact original entries, no active turn,
a private working directory and the copied source as parent. Starting
it with a different working directory showed that Pi sets its own new
working directory in the header. The integrated idle check at
`479f0ef9d` accepted that private location. The closed-path terminal
exercise verified both decline and confirmation.

For a mechanical compatibility check at that revision the coordinator
authorizes up to two additional dispatches through the openai-codex
subscription with Pi 1.10.0, `gpt-6-luna` at low effort, synthetic
inputs and private temporary storage. Allow one managed program turn
with no retries and a USD 0.01 workflow cap, then one confirmed
tool-free fork turn outside the workflow budget. Bound each to 120 s.
Verify dry run, decline and replay make zero dispatches, confirm
idle clone history before input, check one reply and metering, and
compare source and run bytes. Stop on a limit, ambiguity or wrong
source, count interruptions and never retry automatically.

The first managed turn took 563 input and 8 output tokens, no cache,
USD 0.00006030. The completed head was withheld. Pi's stored user text
matched the first 323 of the 324 committed prompt bytes and omitted
only the terminal LF. The file and response digests otherwise agreed.
This ended the exercise at one dispatch with zero fork launches.
Cumulative usage is 30 dispatches, 29 metered for USD 0.01137725 plus
the earlier interruption of unknown cost.

At `822507dbc` the adapter verifies the original prompt file against
the full digest and allows just the observed difference of one final
LF. Closed-path terminal checks passed, including a second turn.
An offline clone of the actual synthetic first checkpoint verified
the whole native history before input and launched no model.

For this corrected path the coordinator authorizes one fresh managed
turn and one confirmed fork turn under the same models, subscription,
limits and stop rules above. The original was copied for diagnosis.
A copy cannot stand in for its original inode. Use a new temporary
workspace. Count both exercises together, up to three dispatches.
There are no retries within this check.

The controlled program turn at `822507dbc` used 565 input and 8
output tokens, no cache, USD 0.00006050. Declining made no call.
On confirmation the private clone passed inspection, the terminal
accepted input, then the adapter refused the completion. Count the
fork submission as one dispatch with unknown usage. The cumulative
compatibility total is 32 dispatches, 30 metered for USD 0.01143775
plus two unknowns. No workflow authority was granted to the clone.

The Pi 1.10.0 SDK reproduced the event mismatch offline in a clean
home with a local synthetic response stream, no login and no calls.
After cloning the saved synthetic session it emitted one system entry
before the new user and assistant messages. Its empty content and sole
`cwd` section described the private working directory. The open-input
validator rejected that extra entry. Preserve the original prefix and
accept only that precise, checked working-directory change.

At `b28883b23` a private offline SDK 1.10.0 test exercised the actual
RPC implementation over the saved synthetic history with an in-memory
reply stream. It reproduced rejection on the prior validator. The
corrected adapter verified the exact working-directory update, full
appended message sequence, identity, reply and metering. No subscription
or network was used. The closed-path terminal run also passed.

The coordinator authorizes one final pair of installed calls on this
correction under the same limits, isolated setup, subscription and
stop rules, one managed turn and one explicitly confirmed fork.
Maximum five dispatches across these three fork checks. Document any
remaining mismatch and keep an unproven action closed.

**Passed at `329a00e3d` with Pi 1.10.0.** A managed Pi agent in a
named branch remembered a synthetic word and returned a different
checked value. The navigator offered the exact eligible closed head.
Declining launched no fork. After confirmation the verified idle copy
recalled the word on one plain text question. Its displayed usage was
623 input and 6 output tokens (USD 0.00006530). The program turn used
562 input and 8 output (USD 0.00006020). No cache, retry or quota
cutoff. Total USD 0.00012550. The run tree, original native bytes,
historical exchange and value stayed unchanged. The program replayed
with no new launch.

This qualifies the separate confirmed fork of a verified completed
head only. An earlier position, a lead with tools, shared native
viewing and direct typing remain unqualified. For the three checks
combined, five dispatches, four metered for USD 0.00024630 and one
unknown. The compatibility cumulative total is 34 dispatches, 32
metered for USD 0.01156325 plus two of unknown cost.

### Predicate checks under the public writer

A closed-path CLI trial at `4ad947bac` committed a negative decision,
captured changed evidence on the next interval and released exactly
one local publishing command. It reused both decisions on replay with
the source evidence removed.

For the corresponding installed check, the coordinator authorizes at
most two Pi 1.10.0 subscription dispatches via openai-codex, model
`gpt-6-luna`, effort low, tool-free managed profile and one provider
slot. Run a synthetic two-check `when-ready` with a two-second interval
and no chat or retries. Cap the run at USD 0.01 in priced tokens and
bound the external harness to 135 s for the first decision and 140 s
for completion. Start with a pending marker and publish a ready marker
only after observing a negative first decision. Count interruptions,
stop on quota or mismatch, and use the saved history for replay.
No quality comparison or real publication.

**Passed at `4ad947bac` with Pi 1.10.0.** A negative Boolean
left the command unstarted. The second capture read the new ready
marker and the same session committed a positive Boolean. Publication
ran once after the release and included that decision in its
dependencies. Reporting showed zero remaining checks, no interactive
action and no private marker. After removing the source evidence,
completed replay preserved the journal and native bytes with no new
call. No dry-run dispatch, retry, cache use or interruption.

The two turns used 591 input and 5 output, then 736 input and 5 output
tokens. At frozen prices they total USD 0.00013770. Cumulative
compatibility traffic is 36 dispatches, 34 metered for USD 0.01170095
plus two unknowns. This checks the mechanism and grants no general
claim about predicate judgment.

### Periodic checker through the public CLI

The coordinator authorizes one synthetic CLI run of at most two
Codex 0.180.0 turns with ChatGPT subscription login. Use only
`gpt-6-luna` at low effort with the restricted skill profile on the
host. The bound is USD 0.01 in priced tokens, two provider slots,
no chat, no retries and 250 seconds for visits. One branch waits on
a local marker. The other uses `every` with a 300 ms interval, a
separate checker, one fixed skill and one short argument. Give the
model no tools, repository content or task data. Only the synthetic
skill body contains the expected reply. Check the new request key
and predecessor on the second turn. Remove the skill before replay.

A failed or incomplete attempt counts. Stop on mismatch or usage
limit. Keep raw records private. No active-turn skill steer, second
provider or quality comparison is authorized by this check. The
installed catalog check and readback of the two saved skill turns
required zero model calls. The readback used the original byte prefix
verified by its saved hash for the earlier turn. Both passed and
rejected a different path, argument or digest. The stand-in harness
initially waited for the wrong journal event. After correcting that
name it verified two visits and replay without the local skill or
native store.

At `2a03e37dc` both visits completed on the installed Codex 0.180.0
checker. Each returned the marker supplied only in the skill body.
Two distinct request keys, the exact predecessor and one native
thread with two closed turns agreed. The report and journal agreed
on both completed visits. After removal of the skill, replay retained
the journal, native bytes and output without a dispatch. The preceding
dry run made no calls. The separate stand-in replay also removed the
native history. The source was a local command. This demonstrates a
separate checker on the selected profile. No active-turn skill steer
or unrestricted command is qualified.

| Checker call | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 2,035 | 14 | 7,296 | 0 | 0.00028346 |
| Same checker, new request | 142 | 14 | 9,328 | 0 | 0.00011448 |
| Both | 2,177 | 28 | 16,624 | 0 | 0.00039794 |

This allowance is closed. Cumulative compatibility traffic is 38
dispatches, 36 metered for USD 0.01209889 plus two interruptions
of unknown cost.

### Codex start events after integration review

The coordinator authorized up to three calls on the corrected bridge
with installed Codex 0.180.0. Use `gpt-6-luna` with low effort and
the ChatGPT subscription on this host. Count a dispatch before
launch even on a timeout or quota cutoff. Stop at the first limit,
failed prerequisite or ambiguous result. Allow 120 seconds per turn
and no retries, subagent calls, model substitutions, API keys or
containers. Use read-only access in an isolated disposable workspace,
synthetic input, disabled optional tools and no human approvals.

Check fresh and continued keyed text replies with the same input
in separate processes. Require new request keys, one native
successor per call, the same thread, matching prior position, exact
assistant bytes and prepared digests. Check that a managed worker
still receives and acknowledges one operator answer through the
CLI, returns a matching checked value and replays without a call.
Use the earlier per-run USD 0.01 priced-token limit for this worker.
This is a transport check. The negative interruption cases remain
on closed-path stand-ins.

**Passed at `03c95e322`.** The two keyed calls used the
local adapter and the managed call used the public CLI. The first
two replies matched the same five bytes. A fresh process continued
the same thread. Request keys differed and the second proof matched
the first terminal position. Both replies matched the native records
and prepared digests. A changed key or generation failed lookup.
The managed worker received one operator answer. The writer recorded
one acknowledged reply and the checked result reflected that answer.
Replaying the run preserved its journal and made no new dispatch.
No attempt timed out or hit a quota limit.

The input column excludes cache hits. The resumed row subtracts
the first turn's cumulative counters.

| Call | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 2,000 | 7 | 7,296 | 0 | 0.00027646 |
| Resumed | 42 | 7 | 9,293 | 0 | 0.00010063 |
| Operator | 9,528 | 56 | 9,409 | 0 | 0.00107489 |
| All | 11,570 | 70 | 25,998 | 0 | 0.00145198 |

This allowance is closed. Cumulative traffic is 41 dispatches, 39
metered for USD 0.01355087 and two prior interruptions of unknown
cost. These three turns verify successful transport on this profile.
Installed overload, contradictory cleanup and interruption recovery
remain unverified.
