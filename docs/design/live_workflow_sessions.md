# Joining a live workflow

**Partial · L2.** The [attempt reader](../../specs/observability.md#evaluated-occurrence-history)
projects verified history. Where a managed turn includes a
[recorded exchange](../../specs/state.md#recorded-exchanges), readers
can inspect it independently of the current session. This design expands
[Joining, leaving and returning](../superpowers/specs/2026-12-26-live-workflows-design.md#joining-leaving-and-returning).
See [launch and rejoin](../workflow_monitoring.md#launch-and-rejoin-a-workflow)
and the [CLI contract](../../specs/cli.md#launching-and-joining-a-run).
A [private Pi conversation](../../specs/providers.md#exploratory-pi-forks)
requires the exact verified closed head. Direct native viewing and
typing remain subject to [independent proof](#provider-evidence-and-safety).
The [roadmap](../plans/2026-12-26-live-workflows-roadmap.md)
and [session plan](../plans/2026-12-26-live-sessions-plan.md) own delivery.

## Select an occurrence first

Imagine two map items each running a call named `draft`. The second item
retries while an operator is composing a steer. Another turn of the first
item's agent begins. The operator must still see the failed attempt, and
sending the steer must fail. Neither a step label nor an agent's current
conversation identifies the intended turn.

Use one resolver in the evaluated runtime for the CLI, dashboard and
[editor](live_workflow_editing.md). It exposes two operations.

* `project(run)` captures one verified journal prefix and returns the
  revision, frontier, run status and a tree of nodes. Each node has an
  opaque selection key, parent, label, source origin when known, activation
  path including branch and iteration, attempt, status and result or
  failure reference. Include logical agent and predecessor, effective lead
  route, open requests with deadlines, delivery state and available actions
  with reasons for exclusions. Keep historical attempts and invalidated
  work distinguishable. A session view links the same nodes in turn order.
* `resolve(run, selection, action)` matches exactly one node. A selection
  identifies a kind and occurrence within the resolved workspace, runs
  root and scanned run directory. Check the header identity. For live
  actions use the [interaction writer's](live_workflow_interaction.md)
  complete key including revision, site, activation, attempt, session
  generation, native turn and applicable request or tick. The writer
  authenticates the client and resolves again on submission. A stale
  target, closed scope or superseded attempt refuses with a reason and a
  refresh action. Unrelated sibling progress leaves a valid target intact.
  Selection keys convey no authority. Derive stable keys from canonical
  node identities so independently loaded clients can match them. An
  invalid explicit selection leaves the current focus intact. If refresh
  shows that a focused key disappeared after a revision switch or lead
  closure, clear the display's authority, return to the index and keep
  polling any attached proposal. Select again before sending input.
  A draft keeps the binding it had when typing began and cannot retarget
  when the key disappears.

Derive parentage from checked expressions and activation paths. For live
runs use the writer's scope, route and interaction records at the same
frontier. Intersect offered controls with authenticated writer availability,
launch policy and the bound adapter's capabilities. Losing the writer
leaves a readable snapshot. Reconnecting requires fresh authority and
never retries a command whose delivery is unknown. Joining a run whose
current invocation closed input with `--no-chat` permits inspection only.
Recompute access on resume using the new invocation's policy.

Source selections can exist before execution. They bind a revision and
authored expression. The editor supplies the pinned file digest and exact
byte range and separately validates the apply frontier. Shared definitions
link to all uses. No inferred activation, turn or edit permission follows
from selecting a span.

Reuse the authority capture and reducer behind
[`load_evaluated_view`](../../orchestrator/workflow/evaluated/views.py).
Build attempt history from journal entries and their program lineage.
The view's `steps` keeps only the latest start per identity. Use the
[Source tab's site lookup](../../orchestrator/dashboard/source_view.py)
against the program that ran the attempt. A retired 2.40 run can supply this
read-only projection independently. Report inspection only for retired targets,
including open questions and idle leads. Suppress mutation and editor controls.
For 2.41 conversations bind queued submissions to the accepting writer
generation as well as scope, predecessor, nonce and text. A matching reservation
survives writer exit. A later generation cannot supply that proof. Mark missing relationships unknown
and group only proven paths. Preserve existing reader admission for
retired targets and refusals for unreadable authority. Never backfill a
run, execute its source or query a provider to browse it.

## Terminal lifetime

`orchestrator run … --join` starts the ordinary executor in its own OS
session. Require an interactive terminal and reject combinations with
`--dry-run`, `--chat` or `--no-chat` before launch. The child owns the
workspace and run locks, has disconnected stdin and sends console output
to owner-only logs independent of the terminal. A private startup channel
reports launch errors or the published run identity and log location.
Print the identity and rejoin command before entering the navigator.
Losing the client after publication cannot block output or stop the run.

Automatically follow only a unique outer lead declaration in the checked
entry workflow. Show the navigator until that lead's first program turn.
Never manufacture an opening message. Stay in the navigator for an
ambiguous, absent or unused lead, or after manual selection.
`orchestrator join RUN [--state-dir DIR] [--select KEY]` requires a terminal
and opens the navigator or the exact selection directly. Entering it
never starts or resumes work.

Detach, EOF, terminal loss and Ctrl-C in the navigator release the client's
input and restore terminal settings where possible. A clean detach exits
zero and makes no claim about workflow success. If still attached at
executor exit, `run --join` reports its exit status. An attachment failure
after launch reports the running identity for recovery. Plain `run` keeps
its foreground interrupt and output behavior.

## What the operator can do

| Selection | Permitted action |
| --- | --- |
| Running direct call | Watch bounded activity. Offer a mediated steer only for the identified live turn. A human answer selects an open request explicitly. Keep approvals and durable host input on their authorized paths. |
| Lead in scope | Show unopened, busy or idle. Enable conversation only once the first program turn commits. Bind the scope, agent generation and expected committed predecessor. Submit a new serialized operator turn through the writer with normal costs and restricted tools. Recheck before dispatch after any higher-priority questions. An advanced predecessor requires reselection. Later context changes while earlier results stay fixed. |
| Completed call | Open the recorded exchange through its completion. A separate, explicitly confirmed fork requires independent boundary evidence. |
| Interrupted, unresolved or closed run | Inspect history. Use normal recovery or a separate explicit rerun to change workflow outcomes. |

Keep the dashboard navigator read-only. Render a shell-quoted CLI join
command for the selected occurrence. Preserve existing `message`, Chat,
`--write` and `--terminal` behavior for ordinary calls. For writer-managed
sessions reject parallel input through those routes, including direct
requests to the terminal wrapper. Never expose a legacy continuation link.

## Provider evidence and safety

Joining takes no hold on completion. Offer a native CLI, TUI or tmux view
only with a verified binding to the running attempt and turn. Otherwise
show the transcript. Writable access additionally requires a
single revocable input owner and observable turn boundaries. Revoke on
disconnect, handoff, retry, turn end or writer restart. Discard buffered
input. An unrestricted TUI that can bypass writer sequencing gets only a
read-only view and mediated actions. The existing
[interactive terminal](../../specs/providers.md#interactive-task-turns-run---chat)
can hold a turn and accept further turns. That behavior cannot prove safe
coexistence. Never infer authority from console text, process ancestry,
socket names or a provider label.

Bind a bounded, sanitized exchange to the attempt at completion with a
digest in the committed evidence. Show omissions and missing or corrupt
attachments explicitly. Preserve the committed result independently.
Escape terminal and HTML controls, confine file reads, label sensitive
provider output and keep native locators and credentials out of selections
and links. The [agent proof](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
can establish a historical position without proving a restorable snapshot.
Require the adapter to clone that exact position into a distinct
conversation with isolated or disabled writes before accepting input.
Never append to the original or substitute today's head. An exploratory
fork has no workflow authority. For example, an `agy` continue command
appends to a live history, and a Pi fork of a checked closed file still
needs proof the file ends exactly at the selected turn. The
[Chat tab's](../../orchestrator/dashboard/commands.py) session identifier
from provider output alone cannot establish that boundary.

## Acceptance boundary

Use stand-ins on a closed PATH through the public CLI, a real pseudoterminal
and the dashboard. Disconnect the launching terminal, let one sibling
commit, rejoin the other and race its retry with a stale action. Verify
zero misdirected writes, no completion hold, identical selections across
clients and unchanged results after replay. Advance a shared session and
reopen the earlier exchange. Reject forged links and missing checkpoints.
Check old run bytes before and after inspection.

Qualify native viewing, exclusive input and exact-position forks separately
per adapter. Keep unsupported actions visibly unavailable. Acceptance
requires matching changes to the CLI, [state](../../specs/state.md),
[providers](../../specs/providers.md), [observability](../../specs/observability.md)
and [security](../../specs/security.md) contracts.
