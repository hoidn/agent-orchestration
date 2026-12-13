# Which change deserves a reader's attention?

A maintainer lands a change and moves on. Can someone following the guide
still take the right action? The outcome worth paying for is a recurring
decision the maintainer can safely stop making. The [research direction](2026-12-11-orc-research-direction-design.md)
defines the test against a capable agent and a script.

## One investigation, several uses

For a retrospective check, use the committed change and the relevant current text as a common brief.
Preserve source identities. A diff alone misses older instructions, while
a full review after every commit spends attention even on settled questions.
Start with a bounded brief. Show omissions. A quiet result means only that
this reader raised nothing in that view.

Give a reader the brief without a list of expected problems. Ask for one
consequential next action, the rule and instruction that support it, or an
explicit reason to wait or leave things alone. Keep the answer as data.
A separate check locates the cited passages in that exact snapshot. A
citation proves location only. A proposed correction still needs the
[consistency skill](../../../experiments/consistency_decisions/README.md)
to check meaning, exceptions and downstream readers before editing.

Use a small ORC branch to prepare a focused follow-up only for a new,
supported discrepancy. Keep a live list distinct from historical reports.
Unrelated work, silence and a failed read cannot close a question. A change
to the evidence retires the old draft and requests a fresh look. A verified
resolution needs current evidence. Keep questions about different choices
separate even on the same page. Suppress duplicates across launches.

## A consistency observer alongside the primary agent

**Proposal.** Give one inexpensive reviewer a conversation of its own.
It follows the primary agent and decides when to run a focused pass.
The [structured concurrency proposal](../../design/workflow_lisp_structured_concurrency.md#two-ways-to-work-together)
shows how to run the two branches together. The reviewer's instruction fits
in one prompt.

> Run $consistency-quality-pass read-only if warranted. Defer issues the author is fixing.

For example, the dashboard now accepts messages, but the guide still calls
it read-only. The author says the guide is next. The reviewer can wait.
At handoff, it can check the introduction against the worked example and
flag a remaining contradiction. The primary agent owns any edits.

The reviewer remembers unfinished work. ORC only needs to track which
updates it has delivered. Since ORC cannot tell what the reviewer deferred,
send one final update after an active task even if nothing else changed.
Add a typed decision only if another step needs it, for example to dispatch
a different reviewer.

### What needs runtime support?

The [ORC replay](../../../experiments/consistency_decisions/README.md#replay-a-consistency-observer)
already sends supplied updates to one persistent
[agent](../../lisp_workflow_drafting_guide.md#agent-sessions-target-238).
The [shadow reader](../../../experiments/consistency_decisions/README.md#check-a-change-without-supplying-a-question)
separately checks a committed range on demand.

The [live design](../../design/workflow_lisp_structured_concurrency.md#what-crosses-the-boundary)
uses selected activity from the author. A reviewer that needs to verify
an uncommitted edit also needs read-only access to current files.

Edits outside the session can go unseen. Check the current text before
reporting a problem and recheck before editing. Compare with a fresh
reader on the same activity to isolate the value of memory. Compare with
one review at handoff to isolate the value of concurrency. Count premature
passes, missed issues, operator interruptions and the cost of every turn.

### More than one observer

Research judgment and scope drift could use the same pattern if the first
trial shows value. The [next-action proposal](../../design/next_action_suggestions.md#who-gets-the-next-prompt)
discusses which decisions a worker can handle and which need the operator.

## Two ways to check the idea

For a research batch, share one verified table across investigations.
Ask which scans support an operational choice and which conclusion depends
on reference registration. Hold out the numbers until each question and
disproof condition is fixed. Recompute from the source rows. A changed
inclusion rule can change a conclusion without invalidating a single fit.
Distinguish sensitivity from a recommendation about an unseen scan.

For documentation, inspect previous changes and a fresh batch in shadow.
A reviewer may challenge an apparent contradiction with a concrete exception.
Check an objection before accepting it. Track what the reviewer could see,
what they did, and which downstream action changed. A second reader who
inherits an answer is not independent. The [shared research design](../../design/shared_research_context.md)
also describes native sessions. Start with a portable brief so the other
worker can audit exactly what was inherited.

## When a command can settle the question

Give a checkable claim to the smallest procedure that can disprove it.
A reader following a test example needs to retrieve the named file.
For a bare group of missing tests, find a revision where that same row
cited the group and all its files existed. Offer one historical lookup
patch for every such row. A sentence promising current coverage needs
an editor to establish what covers the behavior today. Carry it as an
exception even if the lookup patch is ready. An explicit retirement or
absence notice can explain why a path is missing.

For three-trial research decisions, share the individual scores and the
comparison rule. Reuse each measurement across all subsets that contain
it. Check both the per-trial tolerance and the selected solver pass.
One can be stable while the other changes. Two scores farther apart than
twice the tolerance rule out repairing the whole set by changing the
common comparison value alone. Bring the two repeat IDs to the owner.
The [batch study](../../plans/2026-12-12-decision-evidence.md) records
these checks and the limits of the evidence.

## How to improve the program

Compare a list of all observations with the same stream filtered for a new
unresolved consequence. Measure requests, repeated requests and dropped
work. A smaller queue can hide a mistake. Audit skips independently before
promoting a rule. Change one decision at a time and keep an example that
would reverse it. Use the [behavior ledger](../../plans/2026-12-11-model-behavior-ledger.md)
for role-specific observations. Avoid inferring personality from one answer.

The [execution plan](../../plans/2026-12-12-intervention.md) owns costs,
checks and results. Automatic detection of arbitrary dependencies, safe
automatic edits and operator savings remain open until demonstrated.
