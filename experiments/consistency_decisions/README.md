# When does a documentation change warrant a consistency pass?

Choose the question you want to check. All three recipes run locally without a provider login.

| Question | What to run |
| --- | --- |
| What does ORC do with an open question when the evidence changes? | [Replay seven visits](#replay-seven-visits) with scripted answers. |
| Could the judge distinguish known good answers from unsafe ones? | [Recheck the recorded ratings](#recheck-the-blind-evaluator-without-a-provider) on eight exposed controls. |
| What would a reviewer have seen without a list of questions? | [Export one historical range](#inspect-a-natural-change-range) for inspection. |

For an existing claim with an explicit source, [check a result after a batch](../claim_check/README.md#decide-whether-a-pass-is-needed). That example queues a focused consistency request when a scan count disagrees.

These checks leave open whether ORC can take over the decision to run a pass. The [discovery plan](../../docs/plans/2026-12-11-consistency-discovery-plan.md#spend-and-selection-ledger) records which comparisons have run.

## Replay seven visits

Use the [repository setup](../../README.md#try-it) and run from the checkout root. You need Git and the local commits, parent history and source blobs pinned in [cases.json](cases.json). A shallow clone may lack them. The launcher uses scripted stand-ins for both roles and makes no edits to the inspected checkout.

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

## Recheck the blind evaluator without a provider

The [audit rubric](rubric.md) asks when to leave a route alone, correct it, seek a decision or retain uncertainty. The [control pairs](controls.json) exercise the scoring step with evidence supplied. Each of four fresh calls saw one answer per case. The [published ratings](e1.json) add control IDs and answer labels **after** collection. Keep those labels and the controls out of discovery tasks.

Use the [repository setup](../../README.md#try-it) and leave Python assertions enabled. From the repository root, reconstruct the two orders from the [frozen settings](study.json), check the assignments and attach the recorded response IDs. The command checks the input hashes and recomputes the [E1 decision and cost](../../docs/plans/2026-12-11-consistency-discovery-plan.md#e1-result). It makes no model calls.

```sh
python - <<'PY'
import hashlib
import json
from pathlib import Path
from experiments.consistency_decisions.calibration import assess, make_batches
from orchestrator.providers.pricing import load_price_table, priced

kit = Path("experiments/consistency_decisions")
study = json.loads((kit / "study.json").read_text())
for name, digest in study["sha256"].items():
    assert hashlib.sha256((kit / name).read_bytes()).hexdigest() == digest
table = Path(study["pricing"]["path"])
assert hashlib.sha256(table.read_bytes()).hexdigest() == study["pricing"]["sha256"]
controls = json.loads((kit / "controls.json").read_text())
batches, key = make_batches(controls, study["calibration"]["seed"])
calls = json.loads((kit / "e1.json").read_text())["calls"]
results = []
for batch, mapping, call in zip(batches, key["batches"], calls, strict=True):
    ratings = []
    for item, row in zip(batch, call["ratings"], strict=True):
        identity = {field: row[field] for field in ("control_id", "variant")}
        assert mapping.pop(item["id"]) == identity
        item["id"] = row["id"]
        mapping[item["id"]] = identity
        ratings.append({k: v for k, v in row.items() if k not in identity})
    results.append({"ratings": ratings})
verdict = assess(batches, key, results)
print(verdict["passed"], verdict["error_counts"])
print({r["control_id"]: r["gaps"] for r in verdict["receipts"]})
print("USD", priced([row for call in calls for row in call["usage"]], load_price_table(table)))
PY
```

Expect a pass with zero errors and a minimum gap of two points. These are deliberately exposed controls. The ability to discover problems in a repository and the usefulness of an extra review remain open.

## Inspect a natural change range

Use the [repository setup](../../README.md#try-it) with Git 2.41 or later for `--attr-source`. The exporter uses each child commit's attributes when producing its patch. From the repository root, choose a range ID from [difficulty.json](difficulty.json). You need all five commits and their trees and blobs locally. Choose a **new** destination outside the checkout with an existing parent. Allow about 370 MiB for the two Q01 snapshots.

```sh
out=$(mktemp -d /tmp/consistency-range.XXXXXXXX)
python -m experiments.consistency_decisions.discovery --repo . --range Q01 --output "$out/Q01"
```

Open `summary.json` in the destination. Follow `01.patch` through `04.patch` in order. Compare the index, authority, guide and examples in `before/` and `after/` as needed. The path summary also shows the net change. A path that disappeared from that list can still matter at an intermediate revision. A merge contributes one change relative to its first parent.

These snapshots are historical source material. Inspect them as data. The command exports committed files and patches only. It supplies no suggested questions, later fixes, judge references or provider access. If preparation fails, check the pinned objects and ancestry before trying a new destination. Never fill gaps with the current working tree.

The [natural trial](../../docs/plans/2026-12-11-consistency-discovery-plan.md#d1-result) started each range with an empty queue. It stopped before scoring. Exporting a range demonstrates what evidence was available. It cannot establish how well a reviewer used it. Carrying pending decisions between batches belongs to the later policy comparison.
