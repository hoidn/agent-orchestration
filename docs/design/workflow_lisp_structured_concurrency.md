# Structured concurrency in ORC

**Current sequential observation design and proposed extensions.** Let a persistent reviewer follow a task while it runs.
The caller chooses the work, the reviewer and the instruction. ORC delivers
new evidence and manages both lifetimes. The reviewer decides when to act.

```lisp
(with-observer (monitor :every "5m" :max 4)
  (consistency-check)
  (writer (write-guide :brief brief)))
```

Declare the reviewer prompt with an explicit result in both spellings.
For example, `(defprompt consistency-check (:fills) -> String "Review the evidence.")`
provides a checked string. A literal or omitted arrow there refuses with
`observer_result_mode`.

The implemented surface observes a direct sequential spine of noninteractive
built-in Codex or Pi provider calls and commands returning `String`, with one
preallocated continuing Codex or Pi agent. The direct sequential forms run through the public CLI with stand-ins.
This evidence covers wiring and recovery. See the [current DSL contract](../../specs/dsl.md#one-call-observation-target-240)
and [live example](../../experiments/consistency_decisions/README.md#observe-a-live-writer).

Observation of a helper-driven `execute-plan` body, effectful branches or
loops remains proposed. [Independent named branches](../../specs/dsl.md#scoped-leads-and-named-concurrent-work-target-240)
use a separate group version. The [command example](../lisp_workflow_drafting_guide.md#174-named-branches)
shows how to join different jobs. Observation keeps its sequential source restriction. The [observer replay](../../experiments/consistency_decisions/README.md#replay-a-consistency-observer)
stays runnable. Later sections describe the broader design where they exceed
the current contract. The [capability matrix](../capability_status_matrix.md)
tracks availability.

## Two ways to work together

<a id="which-expression-should-the-reviewer-follow"></a>

### Observe one expression

`monitor` names an agent with a conversation of its own. The **enclosed
expression** defines what it sees and when it stops. The smallest case is
one long call to a writer bound as a provider role.

```lisp
(with-observer (monitor :every "5m" :max 4)
  (consistency-check)
  (writer (write-guide :brief brief)))
```

The same monitor follows direct sequential calls and commands through retries
and the expression's pure return. Supported
[native provider commands](../../specs/providers.md#native-provider-commands)
on the admitted Codex or Pi profiles can appear in the source spine. Ordinary
text sources require the verified Codex JSONL stream. Run the
observation without `--chat`.

```lisp
(with-observer (monitor :every "5m" :max 4)
  (consistency-check)
  (let* ((brief (researcher (investigate :task task)))
         (draft (author (write-guide :brief brief)))
         (finished (author (revise-guide :draft draft))))
    finished))
```

Suppose the author adds dashboard messaging and plans to fix the guide next.
The monitor can wait. The author finishes, but the documented command fails.
The monitor sees the failed check and the retry, even though neither belongs
to the author's conversation. It gets a final look when the whole job ends.
No commit, progress report or helper script is required.

The body runs once. The current body returns `String`. The broader design considers any shareable `T`.
For a body returning `T` and a checked observer prompt returning
`R`, success yields a record with `value: T` and `reviews: List[R]` in visit
order. The checked `consistency-check` prompt gives `R = String`. Show each committed reply as
provisional advice in the run view. Workflow code receives the pair only
after both branches settle. The primary agent keeps editing throughout.
The observer cannot interrupt it, send it instructions or apply a fix.

### Name branches when the wiring matters

Use `parallel` when independent tasks produce different types or the caller
needs a custom join. Each branch sees the outer bindings. Only the pure
expression after the bindings can read their finished values.

```lisp
(parallel
  ((facts (check-sources brief))
   (gaps  (review-outline brief)))
  (record Review :sources facts :omissions gaps))
```

The observer shorthand has the same execution model as this explicit form.
Here `delivery` names the running branch and `ctx` is local to one visit.

```lisp
(parallel
  ((delivery (execute-plan plan))
   (notes (watch (ctx delivery) :every "5m" :max 4
            (monitor (consistency-check) :context ctx))))
  (record Handoff :value delivery :reviews notes))
```

`watch` binds an immutable `Observation` to `ctx` for this invocation.
The monitor consumes it once, separately from its instruction. With a
typed prompt the long form is equally explicit.

```lisp
(provider-result monitor :prompt (consistency-check) :context ctx)
```

Only the direct reviewer turn can consume this binding. It cannot escape
the visit, become a prompt fill or initialize a native session. The retired
portable `Context` and `:capture-context` remain unavailable.
In a version 1 observation group, only the source position of `watch`
can refer to a running sibling. Version 2 also supports
[`every` and `steer`](live_workflow_timing.md) for a named sibling.
Register the observer before starting the body. Reject self-observation, watching another observer and references
outside the group. No background work escapes the join.

Use `list/map-effect :parallel` for homogeneous batches. Each item owns its
workspace and may allocate a local agent for managed work. It cannot use
an agent shared with another item. See the [agent ownership rules](workflow_lisp_agent_sessions.md).

## Calls and context

Make agents and providers callable wherever a provider effect is legal.

```lisp
(reviewer (review :doc draft))
(reviewer "Check the worked example.")
(providers.codex (summarize :doc draft))
```

The frontend resolves the callee statically. A typed prompt `Prompt[R]`
returns `R`. Outside the reviewer position a callable string literal selects terminal text.
The first example lowers to `(provider-result reviewer :prompt (review :doc draft))`.
Ordinary lexical procedure names retain precedence. The provider's
[native command form](workflow_lisp_frontend_specification.md#native-provider-commands)
is also available in a legal source call.
An agent continues its conversation. A provider starts an independent call.
Keep ordinary procedure resolution, effect identity, result validation and
diagnostics. Use the long form for explicit options on prompt-driven calls.

| What the recipient needs | How to supply it |
| --- | --- |
| The trajectory of a running task | `with-observer` delivers selected updates to one continuing conversation. |
| The same facts for several independent workers | Compute a typed brief once and pass it to each prompt. |
| An exact copy of prior native history | Fork a pinned, provider-compatible checkpoint if the adapter can prove its identity. |

A session ID alone can refer to different histories on retry. The
[shared research design](shared_research_context.md#the-missing-handoff)
explains the missing checkpoint guarantee. Keep live observation independent
of native copying. The current monitor and author require built-in metered Codex
or Pi profiles, which can be combined across the two roles.

## What crosses the boundary

The observer clause explicitly authorizes one recipient for the activity
of one expression. At dry-run, show the recipient, source scope, shareable
data classes, file access and visit cap. Reject unsupported access or
ambiguous agent ownership before either branch runs.

- **First visit.** Supply the accumulated updates. To seed the monitor with
  a task brief, bind it explicitly in the observer prompt using an ordinary
  prompt fill. Never copy arbitrary outer bindings or session history.
- **Later visits.** Deliver only new activity. Use session-checked assistant
  progress messages and tool names from [decoded events](../../orchestrator/providers/session_transport.py).
  Add coordinator-reported step outcomes and retries. Keep source effect,
  attempt and sequence information. Exclude the monitor's own descendants.
- **Final visit.** Include the completion signal, remaining updates and any
  shareable validated result. The reviewer can revisit privately deferred
  issues even if no more edits arrived.

For `with-observer`, the frontend generates the binding and supplies
`:context` automatically. For both spellings, the runtime prepends one
labelled evidence block to the instruction on each turn. A typed prompt
keeps its declared result type. Keep
the newest complete events that fit and mark omissions, truncation and
recovery gaps. Exclude raw tool output, tool arguments, credentials, private
reasoning, operator input and unrelated sessions. Shared prose can still
contain sensitive material. Treat it as untrusted data. The
[display stream](../../specs/observability.md) cannot serve as execution input.

For a consistency pass, the current monitor uses Codex native `--sandbox read-only`
tools on the trusted host. The trusted installed CLI writes the typed final JSON
through `--output-last-message` to the private attempt result path. Pi instead
uses the trusted local `--tools read,grep,find,ls` allowlist with ambient extensions
disabled; there is no OS filesystem isolation. The host writes only its settled
last assistant text to the private result, preserving native recovery checks.
These profiles are not a
confidentiality or hostile-process boundary; no additional isolation backend or
credential/session segregation is supplied. Files can change during inspection.
Recheck cited text before editing. Other access profiles remain proposed.

## Scheduling and completion

`:every` sets a positive interval on a monotonic clock. `:max` is a positive
literal counting visits across retries and resume. Reserve one visit for
completion. With `:max 4`, at most three interim visits run. With `:max 1`,
the same program reviews only at handoff. A visit asks the monitor to
decide whether a pass is useful. The timer never launches the skill directly.

| Time | Work | Monitor |
| --- | --- | --- |
| 00:00 | Starts | Subscribed before launch |
| 00:05 | No activity | No call |
| 00:10 | Adds messaging and announces a guide update | Starts its first turn |
| 00:12 | Revises the guide while the monitor runs | Still reviewing |
| 00:15 | A check fails and retries | Busy, new events accumulate |
| 00:16 | Completes successfully | Final visit is due |
| 00:17 | Result saved | First turn ends, one final turn sees the accumulated changes |
| 00:18 | Both results available | Join returns |

Allow one active turn per monitor and one bounded buffer for new events.
On each tick, start a visit only if idle with new evidence and budget.
Missed ticks never queue calls. Completion wins over an undispatched tick.
Stop the clock, drain any active turn and deliver one final visit, including
for work that finishes before the first tick.

Use finite timeouts and meter every attempt. An idle observer occupies no
provider slot. Interim review requires capacity for actual overlap. A cost
stop takes precedence over the reserved visit and leaves review incomplete.

## Implementation boundaries

| Owner | Responsibility |
| --- | --- |
| Frontend | Resolve callable agents and providers. Expand `with-observer` to a checked group with a named source, one watch and a fixed result pair. Preserve source locations. |
| Evaluator | Own branch lifetimes, event attribution, timers, admission, bounded delivery, cancellation and the join. |
| Provider adapter | Supply eligible events, enforce the reviewer's access profile and recover native turns. |
| Standard library | Compose typed prompts and reusable review procedures. |
| Workflow author | Choose the reviewer, cadence, budget and domain instruction. |

Use a frontend form for the initial shorthand. A [template macro](workflow_lisp_frontend_specification.md#36-macro-outputs)
cannot introduce a hidden provider effect. A library expansion is viable
only if it reuses a visible checked call and preserves bindings and result
types. [Bound provider roles](../lisp_workflow_drafting_guide.md#roles-bind-a-provider-once)
already support call syntax. Today a generic procedure can take an agent
and a typed prompt, but `bind-proc` cannot capture that agent.

Keep subscriptions internal. A public event stream would require authors
to handle ownership and shutdown. An agent-level `:follow` loses command
failures and retries outside its conversation. The scoped form covers both
a single call and the full job with the same instruction.

## Execution and recovery

Extend the [evaluated executor](workflow_lisp_evaluated_execution.md) with a
versioned checked group. Keep [one journal writer](../../specs/state.md#memo-records).
The [coordinator](../../orchestrator/workflow/evaluated/parallel.py) services
both branches while their providers run on workers.

1. **Own the scope.** Give each activation and branch a stable identity.
   Track eligible descendants by activation, effect and attempt. Check
   aliases transitively in source and closed-program read-back. One branch
   owns each mutable agent until join. Check [per-item ownership](../../orchestrator/contracts/closed_program/check_agents.py) in maps.
   Allow overlapping pending starts only for registered siblings in
   [effect preflight](../../orchestrator/workflow/evaluated/effect_inputs.py).
2. **Freeze each visit.** Before dispatch, journal the rendered input,
   source ranges, gaps, reason and ordinal. Bind that evidence and the
   prior turn to the input digest. Advance the delivered cursor only on
   typed commit. Count a frozen ordinal once even if its attempt retries.
3. **Close once.** Persist body completion with the remaining batch before
   scheduling the last visit. A single call can use its commit. A sequence
   needs a durable scope completion record even when its last expression
   is pure. Step completion alone cannot close the scope.
4. **Resume from evidence.** Reuse committed effects and settled visits.
   Reconcile native receipts and finish any recoverable pending visit from
   its frozen input. If the scope is open, resume the body and observation
   with the remaining budget. If it closed successfully, run the final
   visit only if still owed. Downtime creates no ticks. Mark any loss of
   activity buffered before a crash.

| Failure | Outcome |
| --- | --- |
| Source retries | Mark the previous attempt stale, identify the retry and keep attempt boundaries explicit. |
| Source exhausts retries | Stop new visits, drain the active review and fail the group without a success visit. |
| Reviewer fails | Allow the author to finish. Preserve its result and fail the join visibly. Resume only an eligible visit. |
| Independent branch fails | Drain the sibling, preserve committed results and skip the pure join. |
| Interrupt or journal failure | Stop dispatch, quiesce both branches and reconcile pending work before continuing. |
| Edit or invalidate | Preserve whole-suffix rules. Refuse any cut that discards a committed agent turn or leaves a visit without its evidence. |

[Agent recovery](workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
allows first-turn bootstrap to repeat work. After a committed turn, an
uncertain or invalid continuation can permanently block the join. Keep the
author's saved result inspectable. Never silently reset the reviewer.

## How to prove it

**First implementation target.** One noninteractive provider call with a shareable
string result and one persistent reviewer. Check both spellings against the
same restrictions. Reject unsupported bodies before launch. Keep nested
observers, detached tasks, host input, child runs, automatic steering and
concurrent writers outside this first shape.

**Whole-job support.** Admit sequential calls, commands and retries only
after descendant attribution and durable scope completion work together.
The `execute-plan` example is the target for this broader capability.

| Check | Evidence required |
| --- | --- |
| Call syntax | Compare shorthand and explicit calls for types, effect identity, prompt inputs, diagnostics and resume. |
| Actual concurrency | Hold the first review open. Require the author to emit a second update before releasing the reviewer. Finish the author first. Assert one session, two ordered visits and a final batch containing the second update. |
| Scope | Change authors, fail a command, retry and end on a pure value. Verify one final visit for the entire job and no feedback from the monitor. |
| Scheduling | Cover idle and busy ticks, early finish, overflow, `:max 1`, budget exhaustion and reversed completion order. |
| Isolation | Reject aliased agents and unsupported profiles. Try writing through a review tool. Verify that unrelated events never reach the prompt. |
| Recovery | Interrupt around batch persistence, native append, body completion and settlement. Verify preserved inputs, no duplicate settled turn and no orphan process. |

Existing [overlap](../../tests/test_workflow_evaluated_parallel.py),
[activity](../../tests/test_attempt_activity_stream.py) and
[agent recovery](../../tests/test_workflow_evaluated_agent_turn_recovery.py)
tests cover separate components. [CLI integration](../../tests/test_workflow_evaluated_observer_cli.py) and
[Pi integration](../../tests/test_provider_pi_observer.py) check overlap, scoped evidence,
session continuity and completed resume with stand-ins. Live-provider qualification
and isolation beyond the trusted native tool profiles remain unproven.

**Usefulness.** In a [consistency trial](../superpowers/specs/2026-12-12-intervention-design.md#a-consistency-observer-alongside-the-primary-agent),
compare incremental review with the same reviewer at handoff on equivalent
evidence. Count remaining reader errors, premature passes, operator effort,
total compute and delay after the author finishes. Count an early finding
as prevention only when someone acted on it in time.
