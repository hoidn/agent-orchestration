# What should ORC suggest doing next?

**Proposal for workflow authors.** At a point where someone usually has to
interpret a result and type the next request, offer one editable follow-up
or stay quiet. Start by showing what the workflow already knows. The useful
prediction is which action would change the outcome. Copying the operator's
usual request can perpetuate an unnecessary review.

For a working example, [inspect a reader's next action](../../experiments/consistency_decisions/README.md#check-a-change-without-supplying-a-question).
It can send a focused request to a read-only reviewer. The editable UI and
the benefit over an open list remain research questions.

## A suggestion that expires

Imagine reviewing the change that introduced live messaging. The CLI and
example agree, but the monitoring guide still says every surface is read-only.
A report could offer this draft.

> Fix the opening of “Watch a running run” so a reader can tell when they
> can send a message. Check the launch condition against the CLI contract.
> Keep the warning about typing directly into the terminal pane.

Show the conflicting passages, affected revision and proposed scope alongside
the draft. A new commit that leaves the same problem open refreshes the evidence
on that item. A verified correction removes the suggestion from the live list.
An old report can still contain it. Recheck the evidence before acting.
Dismissing an offer suppresses a duplicate under the same conditions. It cannot
close the underlying issue. An unresolved conflict between governing rules
calls for a question about the decision that separates them.

Try this with the [scripted replay](../../experiments/consistency_decisions/README.md#replay-seven-visits).
After checking coverage, run the following in the same shell.

```sh
python - "$out" <<'PY'
import json
import sys
from pathlib import Path
root = Path(sys.argv[1])
for row in json.loads((root / "report.json").read_text())["decisions"]:
    for group in row["new_correction_groups"]:
        print(row["head_commit"][:9], group, row["reason"])
groups = json.loads((root / "state.json").read_text())["correction_groups"]
print("Still open", [g["group_id"] for g in groups if g["status"] != "CLOSED"])
PY
```

Three visits say `CORRECTION_READY`. Only two create groups, one about
messaging and one about trust before launch. Both close. A live view at
the end should therefore offer neither correction. The replay supplies the
judgments. It demonstrates what a display could suppress, leaving the
usefulness of the drafts unmeasured.

## Who gets the next prompt?

| Situation | Recipient and action |
| --- | --- |
| A required step follows directly from a check | Take the authored branch within the agreed scope. A suggestion adds a click. |
| The evidence raises a specific question an authorized worker can settle | Fill the next worker's prompt with that question and the evidence. Check the result before taking further action. |
| A consequential choice belongs to the operator | Offer a draft with the reason, alternatives and what accepting would do. Preserve the question if the operator declines or the evidence is missing. |
| A decision still holds or no useful action is available | Suppress repeat prompts. Keep material unresolved risks visible with the evidence needed to settle them. |

For instance, [a changed figure](../superpowers/specs/2026-12-11-orc-research-direction-design.md#which-work-does-a-changed-question-invalidate)
can expose an unexpected improvement. An investigator could check whether
the renderer fitted the phase before requesting fresh reconstructions. If
two definitions of “uncorrected” remain plausible, show the operator exactly
which transformation differs and what work each choice invalidates.

[The replay program](../../experiments/consistency_decisions/decision.orc)
shows the boundary. The assessor can supply a new question through
`INVESTIGATE`. The program's `match` chooses the reader and checks the
finding. The question is dynamic. The program fixes the available effects.
The [authoring contract](../lisp_workflow_drafting_guide.md#2-availability-model)
excludes provider-produced executable references. A new workflow would
need its own authoring and admission step. The [progressive execution proposal](workflow_lisp_progressive_execution.md)
addresses a longer planning loop for an agreed goal.

An editable draft in a report carries no authority to launch anything.
Use [durable host input](../lisp_workflow_drafting_guide.md#durable-host-input)
for a required choice inside a serial workflow. Handle cancellation and
expiry, and resume explicitly. Optional suggestions should leave the run
free to finish. A changed scope needs a fresh decision before execution.

## Would it help?

On development work, first record what the existing dispositions would
suggest without displaying it or paying for a new planning call. Check
whether the proposed action was warranted while still useful, including
missed opportunities when the system stayed silent. Compare with a simple
list of open items. A second model is worth testing only where the list
fails to identify which issue matters or what evidence would resolve it.

For a user trial, compare the same underlying policy with and without the
draft. Count steering and review minutes, consequential omissions, wrong
actions, duplicate prompts and total compute. Record edits and dismissals
to diagnose failures. Acceptance alone can reward an obvious or misleading
default. Keep the plain list if drafting saves no net operator time at the
same acceptance standard or increases consequential misses.
Removing the recurring step requires
the ordinary cases to finish without a click. Keep this test separate from
the [comparison of discovery policies](../plans/2026-12-11-consistency-discovery-plan.md#task-4-check-fresh-work-and-actual-human-use)
and follow the [experiment rules](../../AGENTS.md) for any paid evaluation.
