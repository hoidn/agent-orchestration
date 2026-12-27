# Sequencing and periodic actions in live workflows

**Timing architecture, L3.** The [live workflow proposal](../superpowers/specs/2026-12-26-live-workflows-design.md)
describes two different needs. Publication can depend on a reviewer's
judgment. A reviewer can also act periodically while an author works.
Use an explicit guarded expression for the first and a named concurrent
branch for the second. Both share a durable deadline service under the
[interaction coordinator](live_workflow_interaction.md). The
[roadmap](../plans/2026-12-26-live-workflows-roadmap.md) and
[timing plan](../plans/2026-12-26-live-timing-plan.md) own selection and evidence.

See the [guarded workflow example](../lisp_workflow_drafting_guide.md#177-wait-for-evidence-before-starting-work)
and [admission rules](../../specs/dsl.md#checked-timing-forms-target-240).
The [periodic review example](../lisp_workflow_drafting_guide.md#178-review-a-named-branch-at-intervals) uses plain text.
For a skill result use a [dedicated Codex checker](../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument).
A skill steer requires separate provider support. Codex 0.180.0
acknowledged a steer without loading the skill body, so native skill
steering stays disabled. The [version 1 observation
group](../../specs/dsl.md#one-call-observation-target-240) remains separate.
Its `watch` reacts to new evidence and reserves a final review.

## Only the guarded body is delayed

In one parallel branch an author publishes a guide by atomic replacement.
In another branch the program has a dedicated reviewer and an authorized
path to that guide.

```lisp
(when-ready
  (reviewer "Does the guide explain recovery from a failed upgrade?"
            :show (guide-path) :every "3m" :max 10)
  (publish (build-docs)))
```

`(when-ready condition body)` is syntax exported by `std/timing`. The
first operand describes a bounded check. Its head names the reviewer
agent. The second operand is an expression in the caller's lexical scope.
Check the entire form at build time. While pending, the guard evaluates
only its condition. A positive decision selects the body once and the
form yields its value of type `T`. If the body itself returns `false`,
that is the final value. A body failure follows ordinary recovery and
cannot restart polling. Exhaustion or cancellation fails before entry.

The [conditional rule](workflow_lisp_frontend_specification.md#12-conditionals)
already delays an unselected branch. A normal procedure would force both
arguments on entry. Keep ordinary calls strict and left to right. There
is no first-class delayed argument, implicit suspension of a running
call or standalone Boolean wait to discard.

| Expression, with `c` standing for the check above | What can run before release |
| --- | --- |
| `(when-ready c (publish (build-docs)))` | Only the check. Both building and publishing are inside the guard. |
| `(let* ((b (build-docs))) (when-ready c (publish b)))` | Building finishes before the first check. |
| `(f (when-ready c (g)) (h))` | Evaluating the first argument holds up the second argument and the call. Reversing the arguments starts `h` first. |
| A guard in one branch of a parallel group | Independent siblings can run. Placing the group inside the body holds every child. |
| A guard in an unselected `if` arm | No snapshot, timer, reviewer or body starts. |

### Lowering and proof

Use a hygienic library expansion like `std/phase`. Validate the condition
descriptor in this position only. Bind its agent, prompt and ordered
`:show` path expressions once outside the generated
[bounded loop](workflow_lisp_frontend_specification.md#131-bounded-loop).
Keep the agent out of loop state. Resolve evidence against the read root
fixed on entry. Reading another branch's publication requires access to
that path. Naming a branch conveys no file rights.

Treat a literal as a fill for a library-owned `-> Bool` prompt. A named
prompt must declare `-> Bool`. Require the
[restricted result channel](live_workflow_interaction.md#one-writer-and-a-responsive-lead).
Ordinary prompt literals retain their normal meaning. Both timing forms
require positive literal limits and durations in `ms`, `s`, `m` or `h`.
Reject overflow and cycles in declared dependencies. Never infer who
will publish a file from a prompt or path. A missing guide exhausts the cap.

Generate a checked `if` in the loop. On success evaluate the body in the
selected arm and finish with `(done result)`. On a negative or missing
check, park before `continue` only if another check remains. Exhaustion
uses the loop failure path. Retain source locations for the condition,
snapshot, predicate, deadline and body. Preserve the body's lexical
bindings and ordinary value type subject to loop result rules. Reject
escaping agents and a body that transfers control to an outer loop.
Never move a body operand, allocation or workspace setup before the
decision during expansion, normalization or scheduling.

1. Check immediately. Reserve each ordinal before reading. Capture fresh
   up to 16 KiB in total from authorized regular files with the workspace path
   checks. Persist ordered paths, contracts, content digests and immutable
   bytes or missing markers before dispatch. A missing file consumes one
   check without a turn. Unsafe paths, unreadable or oversized evidence
   fail the wait.
2. Use a fresh exclusive agent pinned to a tool-free profile for this
   activation. Admit only the frozen instruction, snapshots and its own
   earlier checks. Refuse reused or aliased sessions, live input, delegation,
   ambient workspace reads and profiles unable to enforce these limits.
   Validate an explicit `Bool` contract. Malformed replies fail.
3. Commit the ordinal, snapshot reference and validated decision with the
   predicate turn's receipt and dependencies. Missing evidence has its own
   outcome without a receipt. On false or missing evidence, schedule the
   next check one interval after settlement. A final negative or missing
   check exhausts immediately. On true enter the body once. Finish the
   loop only when the body returns its value.

Key each check by run, revision, site, activation and ordinal. Recover a
reserved check in place. After capture, validate and reuse its exact bytes
even if the guide changed. Link each next deadline to the preceding
outcome, including across a crash before the wakeup was registered.
Reject inconsistent digests, ordinal gaps and release without a positive
receipt. Keep snapshot contents out of general reports.

The [machine](../../orchestrator/workflow/evaluated/machine.py) adds
condition dependencies to selected results after evaluation. That is
too late for effects inside the body. On entry to the checked success arm,
extend the machine's immutable set of active releases with this decision.
Include it in each body dispatch, even a zero-argument effect, through
helper calls and nested groups. Nested guards add to the set. Restore
the enclosing set on exit. Carry the decision on the returned value and
its ordinary consumers. Check the arm and its condition on artifact load.
Reconstruct the same dependencies for replay, reuse and live edits.

If a caller discards the result, ordinary sequencing still waits for the
body to finish. Later independent calls acquire no grant or dependency
from that discarded value. An outside sibling never inherits a branch's
guard. Inside a guarded group every child inherits it, even if the join
ignores that child's value. A judgment establishes readiness at capture
time only. Pass frozen evidence onward when exact bytes matter. Keep
human approvals and permissions separate.

Preserve [ordinary branch and loop behavior](../../tests/test_workflow_evaluated_control.py)
including the [absence of implicit inputs](../../tests/test_workflow_evaluated_loops.py)
on existing effects. The extra dependency belongs only to the verified
release of a guarded body.

## Periodic visits belong to a named branch

Inside `with-lead`, `expose` lets the nearest lead steer the author's call.
The timer has its own explicit destination. For a text steer use
`(steer draft focus)` below. In this proposed skill variant, `choose-focus` declares
`-> String`, so the reviewer can choose the argument to a fixed skill.
The author and tester are provider bindings with distinct writable roots.

```lisp
(parallel
  ((draft  :workspace draft-dir (expose (author (write-change))))
   (checks :workspace test-dir  (tester (test-change)))
   (passes
     (every (ctx draft) :interval "17m" :max 4
       (let* ((focus (reviewer (choose-focus) :context ctx)))
         (steer draft /skill:consistency-quality-pass focus)))))
  (summarize draft checks passes))
```

Resolve `draft` lexically in the same checked version 2 group. Each
activation, including repeated or nested bindings, gets a distinct timer.
The lifetime follows the named expression across retries. A compound
source allows observation only. For steering require a direct call and
the same named destination. Place the timer in the inner group to target
a child. Reject self-reference, timer sources, cross-group targets and
escaping references. To direct both author and tester, write two timers
with distinct destinations. The pure join sees finished values.

Freeze an immutable, visit-local `Observation` under the
[existing evidence limits](workflow_lisp_structured_concurrency.md#what-crosses-the-boundary),
including omissions and recovery gaps. Permit bounded sequential monitor
turns on exclusive read-only agents and one final action. Keep the
checker read-only, including during a skill invocation. A steer leaves
the target's existing permissions unchanged. To start a separate
checker turn replace the steer with
`(checker /skill:consistency-quality-pass focus)`. Keep the
[bare command token](workflow_lisp_frontend_specification.md#native-provider-commands)
and optional `String` argument separate through dispatch. Reject transports
that could reinterpret generated data as another command. Extend only
the new group positions. Leave the [existing reviewer](../../orchestrator/workflow_lisp/observer.py)
and its restrictions intact.

Check turn creation and steering independently at preflight and dispatch,
even when a headless provider accepts the same command. Require provable session append,
completion and `String` result for the checker, exact-turn acknowledgement
for steering. Refuse a command that cannot preserve the
[agent receipt](workflow_lisp_agent_sessions.md). Forbid simulated
keystrokes. A user item can preserve the command text and key even
when the model receives no skill instructions. Require evidence for the
command under the selected profile before advertising that action. See
the [independent start and steer checks](../plans/2026-12-26-live-provider-compatibility.md#installed-codex-01800-result).
Ordinary implicit prompt results
retain their contracts pending the independent [results migration](live_workflow_results.md).

## Scheduling, closure and restart

Extend the [single writer](../../orchestrator/workflow/evaluated/parallel.py)
to park an evaluation at a recorded deadline. Return worker and provider
capacity between checks. Keep servicing siblings and interactions even
with one execution slot. Re-enter by checked prefix replay, suppressing
already committed effects. Show the condition to authorized readers,
last decision, next deadline and remaining checks.

Persist the elapsed clock epoch, anchor and interval. Use a boot identity
and `CLOCK_BOOTTIME` on Linux. Refuse pending schedules if clock continuity
cannot be proved. An overdue wait wakes once. A timer begins one interval
after source entry and keeps fixed slots even without activity. Skip busy,
capacity-starved and missed slots. Resume at the next future slot. Allow
one active visit per timer. Freeze the observation, selected target and
visit identity together before dispatch. Every durable start consumes
budget, including failures. Reconcile an interrupted visit before admitting
another. Never reconstruct its inputs from a live transcript.
Meter every attempt and enforce finite timeouts and spend limits.

Bind each timer to run, revision, group activation, timer site and source
activation. Record slot and contiguous visit ordinal separately. When a
visit selects a steer target, pin the source site, attempt, session
generation and native turn **before** the reviewer runs. Expire a missing
or superseded target. Recheck at offer and journal intent before sending.
Never redirect a late action to a retry.

Return `List[VisitOutcome]` in start order. Each record carries integer
ordinal and slot, plus a closed outcome of `COMPLETED(text String)`,
`ACKNOWLEDGED`, `EXPIRED`, `FAILED(code String)` or `CANCELLED`.
Acknowledgement proves acceptance only.
Source closure wins over undispatched ticks. Revoke targets, cancel and
reap monitors, settle started visits and join without a final tick.
A failed monitor is advisory only with proven intact session history.
Preserve the source failure if it failed, and any saved sibling results.
Retain a valid late turn once without acting on it. Journal corruption,
uncertain ownership or unknown delivery blocks affected continuation and
join. Reconcile receipts before resuming. Never resend on uncertainty.

## Required evidence

Before admission update the DSL, state, provider, security and reader
contracts. Use a virtual clock and closed-path stand-ins. Count effects across
false, false, true with both operand orders, a discarded result, a progressing
sibling, a nested guard, an untaken branch, cancellation and exhaustion.
Verify that a false-valued body finishes once and a failed body cannot repoll. Restart before and after release.
Mutate evidence after capture and refuse a tool-enabled reviewer.
Exercise idle and overlapping slots, shadowed names, independent concurrent
targets, closure during review, and a crash between send and acknowledgement.
Reject forged proofs and command injection. Confirm completed replay
makes zero calls and version 1 observation fixtures remain unchanged.
