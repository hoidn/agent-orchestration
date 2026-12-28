# Live workflows in ORC

**Selected architecture.** The examples show how the features fit together.
Check the [capability matrix](../../capability_status_matrix.md) for availability
and the [current contracts](../../../specs/index.md) for runnable programs.
The [implementation roadmap](../../plans/2026-12-26-live-workflows-roadmap.md) links
the component designs and their implementation plans.

A workflow can have a conversation that outlives any one call. The person
running it should be able to join that conversation, answer or delegate a
question, direct work in progress and revise what happens next. The program
still decides which steps run. A completed result stays fixed until the
operator explicitly chooses a rerun or a branch with its own history.

## What changes in ORC

| Layer | Responsibility |
| --- | --- |
| Reader and compiler | Retain the exact [authored expression and all its uses](../../design/live_workflow_editing.md#from-a-source-token-to-its-uses). Check lead bindings and named destinations. The evaluator follows the enclosing handlers for each invocation. Keep the guarded body in the selected arm through normalization. |
| Checked program | Describe lead scopes, concurrent groups, service calls and timing effects. Validate them again when loading an artifact. Preserve the difference between an omitted and a checked return. |
| Evaluator and journal | Keep one writer responsive to questions, deadlines and operator commands during provider work. Bind each action to a particular activation, attempt and turn. Replay decisions and switch program revisions only at a verified boundary. |
| Provider adapters | Report what a turn can actually do and supply evidence of each delivery. A session identifier by itself cannot prove where a reply went. |
| Terminal and dashboard | Resolve the same execution history. The operator can attach and leave independently of the executor. An editor submits proposed source to the writer. |

Two paths meet at the writer. A steer names the current turn and expires
with it. An edit selects authored bytes, recompiles the whole candidate
and can change future execution only if the committed prefix still fits.
The program remains the source of execution order in both cases.

## Approaches

The owner chose **nearest enclosing handlers**. Passing a responder on
every call makes the route visible locally but forces intermediate helpers
to know about supervision. An enclosing handler lets an unchanged helper
work under different leads. The cost is that a reader needs the call path
to see who can answer. Show the effective route on each running call.

This choice solves *upward* routing. In the other direction there can be
many equally eligible descendants. Require a name for each destination.
Choosing a worker by focus, recency or process ancestry makes scheduling
affect which program gets an instruction. Giving a lead its own scheduler
would also move control flow out of the checked program. Keep one evaluator.

The same principle applies to waiting. The author identifies the exact
expression to delay. An agent decides when its condition holds. The
program still chooses what to evaluate. The syntax, defaults and recovery
policies below are design recommendations.

## Sequencing through a guarded expression

Only the **guarded body** gets delayed evaluation. Suppose one branch is
writing a migration guide. Another should build and publish documentation
only once the guide explains recovery. In that second branch, write

```lisp
(when-ready
  (reviewer "Does the guide explain how to recover from a failed upgrade?"
            :show (guide-path) :every "3m" :max 10)
  (publish (build-docs)))
```

`(when-ready condition body)` is strict in the condition and non-strict
in the body. Read the first operand as a review specification. Check it
immediately. After a negative judgment, wait and check again. On the first
committed positive judgment, evaluate the body once and return its value.
Even setup for `build-docs` stays inside the guard. Exhaustion, cancellation
or an invalid decision leaves both calls unstarted. A sibling can keep
writing the guide.

This is the selective evaluation already used by
[conditional branches](../../design/workflow_lisp_frontend_specification.md#12-conditionals).
Ordinary calls still evaluate their arguments before entry. A procedure
taking `(publish (build-docs))` as its second argument would start the
work too early. General normal-order evaluation could skip an unused
condition or repeat an effect. Give the guarded body one explicit place
in the syntax and leave ordinary bindings and calls alone.

Scope follows the source. Wrap just the publication to let a previously
bound build run early. Wrap the entire group to delay its children. Put
the guard inside a loop for a fresh decision each visit. Use an ordinary
`if` for a one-shot choice or an ordinary checked procedure for a lead
that actively works toward the goal.

The [timing design](../../design/live_workflow_timing.md#lowering-and-proof)
expands the form into a bounded loop. Each check uses a fresh snapshot
and an exact `Bool` from a dedicated tool-free reviewer. The form returns
the body's type. Capture the question and authorized paths once, and
release worker capacity between checks. Count missing evidence toward
the cap. A positive judgment establishes readiness at capture time only.
Pass a frozen artifact onward if the consumer must use those exact bytes.
Judgment never grants a permission or replaces a human approval.

Place the body, including every operand, solely in the success arm. Link
its effects and return value to the release decision. A crash after
release resumes the body with its original evidence. No check or body
effect that already committed runs again.

## A worked example

Suppose the author and the tester are working simultaneously. The operator
joins the lead. Every 17 minutes a reviewer can tailor a consistency check
to the author's progress. The tester can ask the lead a question, but the
timer cannot direct the tester.

```lisp
(let* ((lead     (agent responder :model "gpt-6-luna" :effort "low"))
       (reviewer (agent reviewer-pi :model "gpt-6-luna" :effort "low")))
  (with-lead lead
    (let* ((brief (lead (scope-change))))
      (parallel
        ((draft :workspace draft-dir
           (expose (provider-result author :model "gpt-6-luna" :effort "low"
                                    :prompt (write-change :brief brief))))
         (checks :workspace test-dir
           (provider-result tester :model "gpt-6-luna" :effort "low"
                            :prompt (test-change :brief brief)))
         (passes
           (every (ctx draft) :interval "17m" :max 4
             (let* ((focus (reviewer (choose-focus) :context ctx)))
               (steer draft focus)))))
        (summarize draft checks)))))
```

Import `VisitOutcome` from `std/timing`. This fragment assumes a Pi lead
and a separate tool-free Pi reviewer. The author and tester use Codex
bindings with distinct workspaces. Set `--provider-slots 4` on `run` and
again on `resume` to allow the review while both workers are busy. With
the default of three, the lead reserves the remaining slot and a review
due at that time is skipped.
Check [adapter support](../../capability_status_matrix.md) for each
action. For an example without a timer, see
[questions and steering](../../lisp_workflow_drafting_guide.md#175-questions-and-steering).
The prompts declare checked strings and `summarize` is pure.
The lead's first call produces the brief. The lead remains available after
that call commits. If the lead subsequently answers the tester, the brief
retains its original value. Inside the timer, `draft` identifies one executing
call. In the join, `draft` denotes its returned value. The join waits for
both ordinary branches and cleanup of the timer.

For a check in a dedicated conversation, replace the whole timer branch
with the following. Bind `checker` to a separate Codex Agent with an
explicit model and effort before the group. Install the named skill in
the invocation workspace. This call needs no reviewer.

```lisp
(passes
  (every (ctx draft) :interval "40s" :max 12
    (checker /skill:consistency-quality-pass
      "Check these two instructions for agreement. Guide A says save first. Guide B says quit without saving.")))
```

Each visit starts a turn in `checker`. The checker sees its skill,
argument and own session history. Give it the material to compare
in the argument. It has no tools or access to the author’s files.
A [reviewer can choose the argument](../../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument)
from the selected worker’s public progress.

## Names, lifetimes and authority

| What the author names | What an execution selects | What it permits |
| --- | --- | --- |
| Agent binding | One [conversation](../../design/workflow_lisp_agent_sessions.md), possibly still unopened | Sequential turns, with aliases sharing one writer |
| Sibling expression in a group | One activation of that branch, including its iteration path | Observe it for its lifetime |
| Direct call in that position | One attempt and native turn within that activation | Address a steer to that turn |
| Pending question | One request within that attempt | Settle it once |
| Source expression | One span in one source revision | Propose a change to the program |

These are different uses of existing identities. The only ordinary values
here are the existing agent and the results. A live call reference is
available only in checked target positions. It cannot be returned, captured
by an escaping function, serialized into a prompt or forged from a string.

Resolve names lexically, including shadowing. Instantiate bindings on entry.
A group inside a map gives each item its own `draft` and timer. A compound
branch may supply a lifetime and aggregate observation, but `steer` requires
a direct call. Put the timer inside the branch to select an individual
child. For multiple destinations write separate directed actions. An
unrelated completion never redirects a pending action. In the first version
a timer can steer only its own named source or call a separately bound
agent. Cross-group access requires an explicit change to the program.

Admit one writer per workspace. In this example the tester evaluates the
brief independently in its own directory. It cannot certify the author's
unfinished files. Run verification of the actual draft after the join
or pass an explicitly published snapshot. Require separate writable roots
for concurrent writers and read-only evidence access for observers.
Reject unsupported isolation or agent aliasing before dispatch. A lead's
conversational and answering turns use only scoped interaction tools and
permitted reads. They cannot write alongside a worker.

## Questions and the lead

`with-lead` preserves its body's type and result. It installs a responder
for the dynamic extent of that expression. The lead binding is resolved
where written. A helper inherits the handlers of its invocation, even if
defined elsewhere. A parallel child inherits the parent's route on entry.
An inner lead shadows the outer lead for its subtree. Leaving a scope
revokes its routes. A separate workflow run starts with its own routes.

1. Accept an explicitly delegable, structured question from an adapter or
   a dedicated ORC question tool. Freeze the request, allowed answers and
   authorized context. Expose only that material and the branch identity
   to the responder. Text ending in a question mark has no protocol effect.
2. Ask the nearest lead for a checked `Answer` or `Pass`. Validate the
   answer against the original request, including every choice identifier.
   A pass, invalid answer, timeout or unavailable responder moves outward.
   A responder's own questions start with the remaining outer handlers.
3. At the end of the route offer the question to the human. Show pending
   questions even in detached runs. Bound the wait by the call deadline
   or a finite configured interaction timeout, then cancel the unanswered
   call with a visible reason. Other branches may continue under the
   group's normal failure rules.

The human can explicitly answer at any point while a request is open.
The first valid answer accepted by the writer wins. A pass only advances
the route. Revoke the previous responder's authority on handoff and reject
late answers even if the request is still open. A valid turn that finishes
late stays in its session history with its answer marked unused.

Authorization, credential and permission requests, ambiguous native
requests and explicit human `request-input` stay human decisions. Never
infer delegation from the provider's input widget or option labels.
[Codex App Server](https://learn.chatgpt.com/docs/app-server) describes
request replies and turn steering as separate operations. An adapter must
prove it can positively distinguish ordinary questions before opting in.
A dedicated question tool can provide that distinction when native input
mixes several purposes. The existing [host input path](../../../orchestrator/workflow/evaluated/host_input.py)
suspends execution at a workflow boundary. A question inside a live turn
needs a pending request while the coordinator keeps processing other work.

`expose` preserves the direct call's result and grants the nearest lead
permission to steer that call while it is running. It exports the branch
name qualified by its activation path, never every call on the same
agent. When handling a question, the Pi responder can propose text for
one of the offered references through `orc_steer`. The writer checks the
scope, attempt and turn again on submission. A lead cannot launch steps,
approve access or edit code through this tool. An operator conversation
adds context to the lead. To direct a worker, select that worker and
use `steer`.

Serialize all turns on an agent, including human conversation, answers and
program calls. A lead already executing a program turn cannot start another
turn to answer itself. Skip self-dependencies and cycles immediately.
Queue competing questions in journal order ahead of new conversational
turns, with bounded waits for a busy lead. Reserve capacity for answering
or pass outward when capacity is exhausted. No worker waiting on an answer
may block the writer loop that would deliver it.

## Periodic actions

Extend [structured concurrency](../../design/workflow_lisp_structured_concurrency.md).
Keep `watch` for evidence-driven reviews with its existing final review
rules. `every` runs on elapsed time even when evidence is unchanged. Use
the existing duration grammar with a positive interval and a positive
finite visit cap. The first deadline is one interval after source entry.
Keep a fixed cadence, at most one visit in flight, skip missed slots and
never manufacture a final tick. Persist the schedule and count started
visits against the cap even on failure. Resume at the next future slot.

Each visit receives an immutable observation of its named source under
the existing evidence limits. Allow a checked sequence of monitor calls
and a directed action. Keep contexts local to the visit. Require exclusive
monitor conversations and bounded call time. The branch returns an ordered
list of visit outcomes for inspection, including failed or expired actions.
A monitor failure with a proven intact session is advisory. A journal or
ownership failure stops execution. At source closure prevent new visits,
revoke outstanding targets, cancel and reap unfinished monitor calls and
record their outcomes.
A slow reviewer cannot send to the author's next turn.

The [dedicated checker](../../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument)
uses the [final action of a visit](../../../specs/dsl.md#checked-timing-forms-target-240).
The [managed checker profile](../../../specs/providers.md#managed-restricted-turns-target-240)
admits a skill start. Codex skill steering is unavailable.
The bare `/skill:name` token pairs a fixed invocation with argument text. Resolve
the skill against the target adapter's declared capabilities. Render the
provider's supported invocation, such as a slash command, only at that
boundary. Treat generated suffixes as data. Reject a transport that could
interpret them as another command. Check support separately for starting
a turn and steering one. Never simulate delivery with terminal keystrokes.

## Joining, leaving and returning

[`orchestrator run … --join`](../../../specs/cli.md#launching-and-joining-a-run)
starts the ordinary run and opens the workflow navigator. Require an unambiguous
root declaration for automatic entry. Wait for its first program turn
without inventing a startup prompt. While waiting, or if that call never
occurs, show the navigator. Plain batch launches retain their behavior.
A later `orchestrator join RUN` opens the same navigator. Detaching
releases control and leaves execution running.

Use one resolver for CLI, dashboard and editor. Project the expression
tree with iteration, attempt, lead route, pending questions, delivery
state and available actions. A session can serve several nodes. Resolve
the node first, then its recorded session and generation.

| Selection | Experience |
| --- | --- |
| Running call | Join its native CLI, TUI or tmux session where supported. Otherwise show the transcript and available structured actions. |
| Idle lead in scope | Converse on that session through the serialized writer. Its new turns can affect later context. |
| Completed call | Open its recorded exchange at the completion boundary. Offer an explicit interactive fork there only with a proven snapshot or provider fork at that boundary. |
| Closed run | Inspect history. Require an explicit branch or rerun to produce new workflow results. |

The [current chat path](../../workflow_monitoring.md#type-into-a-live-call)
can hold completion during writable attachment. Joining should start
without a hold. Native writes require a single revocable input owner and
observable turn boundaries. If the TUI can bypass sequencing, use a
read-only view with mediated input. A remote client connection alone
does not establish safe coexistence with the executor. Never continue a
shared session at its latest turn while presenting it as an earlier step.

## Editing a running program

Use [source inspection](../../design/workflow_lisp_source_site_inspection.md)
and [edit and continue](../../design/workflow_lisp_edit_and_continue.md).
Steering affects one current attempt. Editing changes future evaluation.
The [editor design](../../design/live_workflow_editing.md) uses
[`run --editable`](../../workflow_monitoring.md#edit-a-future-expression)
to retain exact source bytes, independently of joining.
The [compiler's origin index](../../design/live_workflow_editing.md#from-a-source-token-to-its-uses)
connects each source expression to its uses through macro expansion,
inlining, specialization and normalization. Edit the source once and
rebuild. A generated node's display position alone cannot select bytes.

1. Select a literal or subexpression in the navigator. Extend the reader's
   source map to cover literal tokens, their owning file and exact byte
   range. Pin imported bytes too. Open a private copy of the expression
   in `$VISUAL` or `$EDITOR`, including vi and nvim. Show the enclosing
   binding and every use affected by changing a shared definition.
   Require an unambiguous source origin for generated expressions.
2. Splice one parsed expression into that snapshot and recompile the
   complete program with the same inputs and compile recipe. Work can
   continue during editing. On `propose`, hold new dispatch at the next
   safe boundary. Drain any running group first and show what the editor
   is waiting for. A join can make this slow.
3. Run the existing [rebase planner](../../../orchestrator/workflow/evaluated/rebase.py).
   Preview reuse and invalidation. Bind acceptance to both source bytes
   and journal frontier, rechecking both under the writer. A semantic
   digest alone misses source-only changes. Allow in-place application
   only with complete reuse of committed work, no ambiguous outstanding
   start and a nonterminal run. Reject stale previews and release the
   hold on cancellation.
4. Persist an immutable run-local revision before committing its reference
   in the rebase record. Resume by replaying the checked revision from the
   root. Discard old evaluator frames. The checkout stays unchanged.
   For a source-only change, `export` displays a diff to save separately.

For example, editing the next prompt during drafting can preserve the
draft. Changing a literal in a helper already used in iteration one may
invalidate that result even if the user selected iteration four. Show
the affected work and require an explicit branch or rerun in that case.
Offer a fresh rerun first. A branch preserving earlier conversations needs
both workspace and native session checkpoints beyond the current
[fork prototype](../../design/run_fork_and_tune.md). Hide that action
unless both can be restored independently. Replaying a program does not
undo writes to the workspace or external systems.

## Untyped calls return text

Choose transport from the author's declaration before lowering. Carry
that decision through prompt values, higher-order calls, checking,
dry-run, delivery identity and replay. [Target 2.41](../../design/live_workflow_results.md)
uses these rules for ordinary provider and agent results.

| Source | Result and transport |
| --- | --- |
| Literal prompt or prompt with omitted return declaration | `String` from the final assistant text of that turn |
| Explicit `-> String` or `:returns String` | Existing checked string contract |
| Explicit `Value`, record or other declared type | Existing checked contract for that type |

Omission spells the untyped case. There is no need to add an `Any` type.
Use `:returns` only where the call grammar already allows it. A named
prompt owns its arrow and cannot receive a second declaration at the call.
The [frontend](../../../orchestrator/workflow_lisp/prompts.py) preserves
this distinction even through a `Prompt[String]` parameter. When
[migrating](../../lisp_workflow_drafting_guide.md#migrating-from-an-older-target)
an earlier source, write `-> Value` to keep implicit JSON or use an
explicit zero-fill `-> String` prompt to keep a checked literal. Older
saved runs keep their original interpretation and require a compatible
build to continue.

Text mode adds no output instruction, result file, parsing turn or JSON
repair. Preserve the adapter's final assistant text verbatim, including
whitespace and JSON-looking prose. Exclude progress, tool output, reasoning
and terminal decoration. An explicitly empty final text succeeds. Missing
or ambiguous completion fails. Require reliable extraction for that exact
turn. Machine decisions such as `Answer` still require a checked contract.

## Executor and recovery

Lower handlers and timer bodies to checked effect sites in the existing
program. Keep scope and activation paths in the evaluated machine. Extend
the [parallel coordinator](../../../orchestrator/workflow/evaluated/parallel.py)
and [observation journal](../../../specs/state.md) with the same single
writer discipline for sequential calls. Workers submit events. The writer
records decisions and schedules effects without waiting for a provider
inside a journal transition. The UI is a client of this same path.

Key each interaction by run, revision, site, activation, attempt, session
generation and native turn, plus the request ID or timer ordinal. Journal
the winning answer or steer intent before offering it. Distinguish offer,
provider acknowledgement, expiry and unknown delivery. Resolve competing
answers once. Reject late actions after closure or retry. Reconcile
uncertain delivery against provider evidence on restart. If evidence is
insufficient, block affected continuation and join. An operator may
abandon the run and explicitly restart in a fresh run. They cannot mark
delivery successful by assertion. Never resend blindly. A cleared request
alone cannot prove acceptance.

Apply existing native session recovery to every role. A proven
non-dispatch permits fallback. A completed valid but superseded turn
advances the recorded conversation exactly once without acting on its
result. An invalid or uncertain continuation after a committed turn
blocks reuse and the enclosing join, even for a monitor or lead. Do not
silently reset an agent. Show any saved sibling results.

Record handler calls and monitor turns as effects with their own costs
and dependencies. Opening a parent attempt establishes ownership. Its
eventual result may depend on an already committed reply. Making the
handler await the parent's result would create a cycle. Replay reconstructs
routes and decisions without polling a live terminal or rerunning handlers.

## What must be demonstrated

The [roadmap](../../plans/2026-12-26-live-workflows-roadmap.md#order-and-dependencies)
links each acceptance check to the implementation evidence. Check
[adapter support](../../capability_status_matrix.md) separately. Native
terminal viewing, exclusive typing and earlier-position forks remain
unavailable for managed calls.

* **First vertical slice.** Run two simultaneous calls under a lead with
  stand-in providers. Ask from both, pass one question outward, race a
  human answer and finish one call during a delayed steer. Prove correct
  routing, bounded progress and unchanged results under replay. Repeat
  with a nested helper, a reused session and repeated map activations.
* **Provider boundary.** Independently demonstrate question classification,
  exact-turn steering, final text extraction and concurrent native attachment
  with one writer. Exercise a human approval among ordinary questions.
  Reconnect after a crash between send and acknowledgement. Prove an old
  exchange remains accessible after the session advances.
* **Sequencing.** Under a virtual clock return false twice and then true.
  Observe a sibling progress while no contingent operand starts. Restart
  during the wait and after release. Count calls with a discarded result,
  a false-valued body, an untaken arm, exhaustion and cancellation.
  Change the live guide after capture and verify the predicate can see
  only the snapshot. Refuse a previously used tool-enabled agent.
* **Time and source.** Use a virtual clock for idle, busy, missed and
  closing ticks. Use a Unicode literal in an import, concurrent progress
  during editing and a previously executed helper. Recover on either side
  of revision publication and verify no completed call repeats.
* **Compatibility.** Compare implicit text with explicit checked strings
  and structured values through the same helper. Exercise existing
  observer, batch, chat, dry-run and resume paths. Preserve checked
  behavior on migrated sources and read earlier runs unchanged.

The builder can choose concrete event encodings, terminal layout and
adapter plumbing. The design deliberately trades unrestricted access to
provider terminals and immediate replacement of executing frames for
deterministic targeting and preservation of completed work.
