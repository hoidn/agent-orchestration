# When does a documentation change warrant a consistency pass?

Use the [repository setup](../../README.md#try-it) and run from the checkout root. You need Git and the local commits, parent history and source blobs pinned in [cases.json](cases.json). A shallow clone may lack them. The launcher uses scripted stand-ins for both roles. It needs no provider login and makes no edits to the inspected checkout.

Choose a new or empty output directory outside that checkout. Keep its path for inspection and recovery.

```sh
out=$(mktemp -d /tmp/consistency-decisions.XXXXXXXX)
python -m experiments.consistency_decisions.replay --repo . --output "$out"
```

## Check evidence coverage

**Complete** means the controller finished processing events. Even a successful exit can leave every question `INCOMPLETE` when the Git objects are missing. Check the individual actions before using the result.

```sh
python - "$out" <<'PYTHON'
import json
import sys
from pathlib import Path

report = json.loads((Path(sys.argv[1]) / "report.json").read_text())
rows = report["decisions"]
for row in rows:
    print(row["event_id"], row["scope"], row["action"])
if report["status"] != "complete" or len(rows) != 7 or any(
    row["action"] in {"INCOMPLETE", "RECONSTRUCTION_REQUIRED"} for row in rows
):
    raise SystemExit("Check the controller status and evidence before interpreting the replay.")
PYTHON
```

Open `report.md` in the output directory. In the [expected seven visits](../../docs/plans/2026-12-11-consistency-decisions-plan.md#replay-evidence), messaging starts inactive. It opens one correction, refreshes it, reuses the decision without a call and closes after the guide changes. The trust example calls a second reader to check whether the prerequisite precedes the first launch command. It opens one correction and later closes it.

## Recover or start fresh

- If execution stopped with `controller.json` marked `incomplete`, keep the checkout, manifest, state and retained evidence unchanged. Run `python -m experiments.consistency_decisions.replay --repo . --output "$out" --resume`. Committed visits are reused. An attempt interrupted before commitment can run again.
- If a decision lacks Git evidence, inspect its packet for the missing object. Restore the pinned history and run again with a new output directory. The replay does not fetch it. Changed evidence cannot be substituted into a retained run.
- If the range needs reconstruction, check its base and ancestry before starting fresh. Keep the old report for comparison. A completed controller cannot resume.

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

Judgments are **scripted development control**. Provider calls are **0 real**. Correction output is **recommendation only**. Nothing edits the inspected repository. These cases check execution, evidence identity and recovery. Whether an agent can discover a real obligation, judge it correctly or reduce human effort requires the [discovery study](../../docs/plans/2026-12-11-consistency-discovery-plan.md).
