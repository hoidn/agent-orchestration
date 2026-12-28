# Scoped questions and directed steering

**Scoped interaction · L1.** The [architecture](../superpowers/specs/2026-12-26-live-workflows-design.md)
sets the division of responsibility. A lead can answer and steer. The
program selects the work. This document owns the routing, concurrency
and delivery rules used by [sessions](live_workflow_sessions.md),
[timers](live_workflow_timing.md) and [editing](live_workflow_editing.md).
The [roadmap](../plans/2026-12-26-live-workflows-roadmap.md) and
[interaction plan](../plans/2026-12-26-live-interaction-plan.md) describe delivery.
The [checked forms](../../specs/dsl.md#scoped-leads-and-named-concurrent-work-target-240) and
[journal](../../specs/state.md#live-interaction-journal-target-240) define the scope and turn identities.
For a runnable example, see [questions and steering](../lisp_workflow_drafting_guide.md#175-questions-and-steering)
and check [adapter availability](../capability_status_matrix.md).
The fragment illustrates the lexical route.

```lisp
(let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
  (with-lead lead
    (let* ((brief (lead (scope-change))))
      (parallel
        ((draft :workspace draft-dir
           (expose (provider-result author :model "gpt-6-luna" :effort "low"
                                    :prompt (write-change :brief brief))))
         (checks :workspace test-dir
           (provider-result tester :model "gpt-6-luna" :effort "low"
                            :prompt (test-change :brief brief))))
        (summarize draft checks)))))
```

Here `author` and `tester` are provider bindings. Both can ask the lead.
Only the author is visible to the lead's steering tool. `brief` retains
its original result even as the lead's conversation advances. The join
is pure. A version with no timer, no TUI and no operator must work.

## Two directions, different authority

Resolve the agent name lexically at `with-lead`. Push its binding for
evaluation of the body, including helper invocations, and restore the
previous route on every exit. The expression returns the body's value.
An invocation receives its caller's route, independently of where the
helper was defined. Copy the route when entering each branch. A nested
lead handles only its subtree. A new run starts empty.

The nearest installed lead sees a question first. On pass, unavailability,
busy timeout or invalid answer, try the next distinct enclosing responder.
Ask a responder under the remaining route so a question it raises can move
outward. A lead executing its own program call skips itself. Skip an
edge that closes a wait cycle. No handler calls into another run.

`expose` wraps one direct provider or agent call in a named branch. Grant
only the nearest lead a reference for that attempt. Passing a question
outward never exports the target. Supply the lead a list of branch paths
and opaque selection keys. A responder on the [scoped Pi profile](../../specs/providers.md#managed-restricted-turns-target-240)
can propose plain text through `orc_steer` for one listed key. The writer
checks the grant again after the service turn. An operator conversation
does not receive the responder's selection keys. To direct a worker, the
operator selects that worker and uses `steer`.
A human can independently select a managed call. The program can authorize
a [timer](live_workflow_timing.md) without exposing that call to a lead.
Expire all references on closure. Reuse of a session grants no old rights.

## Checked representation

Preserve lexical callable precedence. Keep the exact [version 1 group](../../specs/dsl.md#one-call-observation-target-240)
for the two existing observation spellings. Other admitted named groups
lower to `par-group` version 2 with ordered ordinary branches, optional
timer branches and a pure join. A lead scope contains the checked body,
agent operand and statically assigned service sites for responder and
operator turns. Mark exposure on the checked direct call. Binder identities
survive specialization. References exist only in target positions and
cannot escape as values. Infer effects through procedures and reject
concealed use in pure contexts. Recheck every boundary on artifact load.

A branch may run a direct call, or a checked sequential body including
helpers and nested groups. To select a call behind a helper, bind the call
inside the helper. Branch values become ordinary join operands only after
completion. Reject effectful joins, cross-branch value dependencies, agent
escape, child runs, phased delivery, legacy interactive transports and
whole-run host suspension inside managed concurrent work. Preserve the
existing sequential [host input](workflow_lisp_durable_host_input.md) outside
managed work.

Evaluate workspace paths in the enclosing environment before launching.
Use existing parallel-map path validation and reject equal or nested
writable roots, including aliases. Require an explicit `:workspace` for
each of multiple writers. A sole writer may inherit the enclosing root.
An agent's [allocation](workflow_lisp_agent_sessions.md) pins its directory.
Allocate a worker agent in the branch when necessary. Permit a prebound
agent only with matching root and exclusive writer ownership, checking
aliases by allocation identity. Map items may create local agents and
groups. No shared mutable agent crosses a parallel map boundary. Inherited
routes refer to serialized services outside the workers. Directory choice
is coordination on a trusted host. Enforce separate access policy for
restricted roles and never claim filesystem containment from a cwd.

## One writer and a responsive lead

Managed program turns require checked results. Keep ordinary text outside
managed work and off shared managed allocations. At 2.41 the operator
reservation records the accepting writer generation with the prompt, nonce
and expected predecessor. The client can identify that reservation after
writer exit. A new writer cannot confirm an earlier queued message by
matching those three fields alone. See [the journal](../../specs/state.md#live-interaction-journal-target-240).

Extend the [evaluated coordinator](../../orchestrator/workflow/evaluated/parallel.py)
to service managed sequential calls and groups. The run writer validates
registrations, admits work and reduces journal transitions. Provider I/O
and waiting run outside it. Keep draining the queue during a pending
question. Use one bounded capacity pool across nested groups. Budget three provider
slots by default for managed work, respecting any lower run limit. When a
worker is waiting on a question, retain its process accounting. Reserve
answer capacity at admission or pass outward to the operator if unavailable.
Do not recursively block the writer on a future awaiting that writer.

One agent owns one native turn at a time. Service open requests in journal
order before new operator conversations. Preserve program order and recheck
the expected predecessor before any new turn. Limit queued service work
to the open request set and at most one pending operator turn per lead.
On scope exit reject new turns, revoke access, drain or reconcile started
turns, then return. All turns count against configured timeout, usage and
spend controls. A first ordinary call opens a lead for operator conversation.
A question may also initialize an unused lead on demand.

Keep answering and conversational turns on a profile restricted to allowed
reads and scoped interaction tools. Require the same ceiling on a lead's
ordinary turns if per-turn restriction cannot be established. Check the
profile before admitting the binding. If the lead has seen two branches,
its context includes both. Do not share a lead across confidentiality
boundaries. Send only the request and explicitly authorized evidence.

A restricted agent cannot be required to write a bundle through its own
tools. Generalize the [reviewer delivery path](../../orchestrator/workflow/evaluated/providers.py).
A trusted adapter captures the exact final response, binds it to the
session receipt and supplies the checked result to the writer. Apply
the declared validator to `Answer | Pass`, predicate `Bool` and monitor
`String`. Keep the checked recovery marker until an independent native
key is proven. A missing result channel makes that profile ineligible.
For example, a checked answer naming an unknown option leaves a valid
but unused native turn. Pass the question outward. A malformed native
continuation still follows the blocking agent recovery rules.

## Message boundaries

| Operation | Authority and data | Completion |
| --- | --- | --- |
| Ask | Adapter binds a verified delegable request, ordered questions, stable option IDs, permitted free text, evidence and deadline to a live turn | One validated reply to that request |
| Respond | Writer issues a checked `Answer` covering all question IDs exactly once or `Pass` from the current responder | Pass advances only the route. Human reply can win while open. |
| Steer | Human, exposed lead or checked timer names one turn and supplies bounded input | Acknowledgement of that turn. No answer or new turn is implied. |
| Converse | Operator selects an idle lead in scope and its expected predecessor | Separate metered agent turn, preserving earlier values |

Use the earlier of the owner call deadline and a finite interaction limit
(five minutes). Divide remaining time across the remaining
lead candidates and the human, reserving the last share for human input.
At the final deadline cancel the unanswered call with a reason. A human
may answer at any time before the first valid settlement. Validate the
sender, request and current route generation at the writer. Expire
superseded offers. Complete late valid turns as unused session history.

[Codex App Server](https://learn.chatgpt.com/docs/app-server) supports
`turn/steer` with `expectedTurnId`. Its tool input surface can also carry
app approvals, and `serverRequest/resolved` can indicate cleanup. Require
proven ordinary provenance or use a dedicated structured ORC question
tool. Never delegate an ambiguous request, authorization, credential or
human approval. Handle these on the provider's human path or refuse
visibly. No inference from text, screen content or button labels.
Treat request classification, reply delivery and steering as three
independent adapter capabilities. A CLI protocol feature alone proves
none of them in an ORC invocation.

Use a local owner-only socket per writer lifetime for live operator
commands. Bound each length-prefixed UTF-8 JSON command to 64 KiB on
the wire before allocating its body. Reject oversized or malformed
frames without action. Check peer credentials, run root, writer generation,
request nonce and action rights. Enforce the invocation's input policy
on every human submission, including headless answers. Only the writer decides. CLI and adapter
ingress are distinct. Never convert the untrusted [message mailbox](../../orchestrator/workflow/evaluated/operator_messages.py)
to authority. A same-user process can impersonate an operator on the
[trusted host](../../specs/security.md#provider-access-threat-model).
Keep privileged approvals separate and deny access to this channel from
restricted roles. When enforcement cannot be demonstrated disable the
affected action. Never put a credential into a prompt or a selection key.

## Replay and failure

Use a scope activation and a checked site plus dynamic ordinal for each
service turn. A turn key includes run, program revision, site, activation
path, attempt, session generation and native turn. Add a request ID or
action nonce. Request IDs are scoped to their turn. A question opens only
after the attempt and native binding exist. Freeze the request and route, record each handoff and commit the
winning decision before the external offer. Consume a nonce once and
return its recorded disposition on duplicate submission. Reject reuse with
different input. Invalidate outstanding commands when the writer changes.

Record proposed, offered, acknowledged, rejected, expired and uncertain
dispositions separately. Acknowledgement requires adapter evidence. Recheck
liveness immediately before offer. A retry gets a new target. The writer
uses the [existing retry policy](../../specs/providers.md#retry-inside-a-run)
only after a direct worker's failure and all interactions are settled.
An acknowledged human answer or steer prevents automatic retry. An
enclosing lead or periodic review has its own recorded scope and costs.
Reconcile a crash during delivery against the same native request and
action nonce.
An adapter must distinguish proven delivery, proven non-dispatch and
unknown delivery. A valid native session append alone proves neither a
reply nor a steer. Without conclusive
evidence, retain uncertainty and block affected continuation and join.
Neither an operator assertion nor a newly started turn clears this state.

Ownership points from an open attempt to its service work. Result
dependencies point only to already committed effects. Bind the settled
interaction history to the parent through a separate closing record,
preserving equality of original start and commit inputs. Keep native
predecessor checks and [agent recovery](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation).
An invalid continuation after a committed turn blocks the join even if
another lead can answer. No replay of committed requests or side effects.
Reject unmatched starts, unauthorized overlaps, cuts through active
interactions and terminal success with unclosed obligations.

## Evidence for adoption

The [current observer](workflow_lisp_structured_concurrency.md) proves
overlap in a narrower setting. Managed calls must separately demonstrate
two concurrent questions, a nested pass, human takeover, starvation
prevention, retry during steering, interruption before and after offer,
and full versus incremental replay agreement. Until proven, keep ordinary
batch execution, explicit human input and existing observation available.
The DSL, state, providers, security, observability and CLI contracts must
describe any admitted subset before it becomes copyable guidance.
