# When does a documentation change warrant a consistency pass?

Run the seven pinned development cases from the repository root. Choose an empty directory outside the inspected checkout.

```sh
python -m experiments.consistency_decisions.replay --repo . --output /tmp/consistency-decisions-replay
```

Open `report.md`. The messaging example should justify one correction, refresh the same recommendation, skip a redundant investigation and close after the guide changes. The trust example should call a second reader to check whether the prerequisite appears before the first launch command.

If the replay is interrupted, repeat the same command with `--resume`. Use the same checkout, output directory, manifest and Git objects. The controller verifies the recorded inputs and resumes the existing run. An attempt interrupted before its result was committed can run again. A completed replay requires a new empty output directory.

## Reading the results

Each row in `report.md` and `report.json` describes one question at one revision. Follow its packet and run links to the evidence. Count the entries in `new_correction_groups` to distinguish a new recommendation from a refresh. `state.json` retains decisions, open questions, rejections, correction groups and the scoped ranges examined. These samples leave the intervening history unexamined.

| Action | Meaning |
| --- | --- |
| `INACTIVE` or `CLOSED` | The obligation does not apply, or the checked route supports the current answer. |
| `CORRECTION_READY` | A discrepancy supports a scoped correction. Overlapping routes governed by the same choice can share one recommendation. |
| `REUSED` | The evidence still applies. The earlier decision remains in force. |
| `NEEDS_DECISION` | The governing sources conflict. |
| `PENDING` or `WAITING` | A check is unresolved, or a named follow-up is in progress. |
| `INCOMPLETE` | Evidence or a valid result is missing. |
| `RECONSTRUCTION_REQUIRED` | The base is not an ancestor of the supplied head. Reconstruct the range before continuing. |

`controller.json` records replay identity and status. The controller reads scripted answers from [cases.json](cases.json) and keeps them outside the evidence packets. Under `events/`, each packet has its own directory with a `workspace/` and, when a stand-in ran, a `calls.jsonl` log. The launcher installs [decision.orc](decision.orc) as `consistency_decisions.orc` to match its exported module. Use the replay command above to install the local provider stand-ins.

Judgments are **scripted development control**. Provider calls are **0 real**. Correction output is **recommendation only**. Nothing edits the inspected repository. These cases check execution, evidence identity and recovery. Whether an agent can discover a real obligation, judge it correctly or reduce human effort requires the [separate evaluation](../../docs/plans/2026-12-11-consistency-decisions-plan.md#moving-from-replay-to-fresh-evaluation-and-human-use).
