# When does a documentation change warrant a consistency pass?

Start with an offline example. The optional live reader uses a subscription login.

| Question | What to run |
| --- | --- |
| Can a reader still retrieve a test in the capability matrix? | [Check the example column](#check-the-example-column) and prepare a historical lookup patch offline. |
| Could an incoming change justify a pass? | [Check a change](#check-a-change-without-supplying-a-question) with a stand-in or opt into a live reader. |
| Can a reviewer follow a live writer? | [Observe one Codex call](#observe-a-live-writer) with a continuing reviewer. |
| Can one reviewer defer a question until handoff? | [Replay three checkpoints](#replay-a-consistency-observer) in one ORC agent session. |
| What does ORC do with an open question when the evidence changes? | [Replay seven visits](#replay-seven-visits) with scripted answers. |
| Could the judge distinguish known good answers from unsafe ones? | [Recheck the recorded ratings](#recheck-the-blind-evaluator-without-a-provider) on eight exposed controls. |
| What would a reviewer have seen without a list of questions? | [Export one historical range](#inspect-a-natural-change-range) for inspection. |

For an existing claim with an explicit source, [check a result after a batch](../claim_check/README.md#decide-whether-a-pass-is-needed). That example queues a focused consistency request when a scan count disagrees.

These checks leave open whether ORC can take over the decision to run a pass. The [discovery plan](../../docs/plans/2026-12-11-consistency-discovery-plan.md#spend-and-selection-ledger) records which comparisons have run.

## Check the example column

From this checkout with local Git history, run the inspector on a committed
revision. With no revision it uses `HEAD`. Each command prints a fresh
private event directory. The second runs the same check through the
[review branch](discovery.orc) on the revision where flat execution retired.

```sh
python -m experiments.consistency_decisions.matrix
python -m experiments.consistency_decisions.matrix 026f2fa47 --orc
```

Read `audit.json` for literal Python test paths in the capability matrix's
Example / reference column. A bare list of missing modules can become
historical lookup instructions if the row and files coexisted. Check any
`fix.patch` against the selected revision with `git apply --check` and
review outstanding cases before using it. A file's existence alone says
nothing about current behavior coverage. This check runs on demand, once
per invocation. The [study](../../docs/plans/2026-12-12-decision-evidence.md)
records what happened at retirement and after a later correction.

`QUIET` means this check found no work. `REVIEW` means a patch is ready.
`WAIT` means at least one row needs judgment. A patch for other rows can
still be ready. In `audit.json`, `unresolved_rows` counts the exceptions.
`missing_references` includes every mention absent from the selected tree,
even when a historical lookup or an absence notice explains it.

## Check a change without supplying a question

The [shadow run](../../docs/plans/2026-12-12-intervention.md#shadow-run)
takes a committed Git range and asks what a reader might do wrong. The
reader may miss a problem even when both passages are visible. Keep normal
review in place. A quiet run does not clear a change for release.

### Try the queue offline

From the repository root, use a private directory and a stand-in reader.
This requires the local history of the browser terminal change. It exercises
a real Git comparison and the [workflow](discovery.orc) with a supplied
answer. It makes no provider calls.

```sh
work=$(mktemp -d)
cat > "$work/reader" <<'PY'
#!/usr/bin/env python3
import json, sys
packet = json.load(sys.stdin)["packet"]
assert packet["head"].startswith("05c2ef009")
print(json.dumps(dict(
    action="REVIEW", key="browser-terminal",
    rule_path="specs/cli.md",
    rule_quote="the one exception is the browser terminal's link on the Chat tab",
    guide_path="docs/workflow_monitoring.md",
    guide_quote="Every surface below is a read-only view",
    reason="Can the terminal start an interactive program? Check the opening guidance."
)))
PY
chmod +x "$work/reader"
python -m experiments.consistency_decisions.shadow --queue "$work/q" \
  --reader "$work/reader" --base '05c2ef009^' --head 05c2ef009
python -m experiments.consistency_decisions.shadow --queue "$work/q" \
  --reader "$work/reader" --head 05c2ef009
```

The first result should be `REVIEW` with a draft in `request.md` under the
returned event directory. The repeat is `REUSED`. Neither edits the checkout.
Read `open` for outstanding questions. Historical requests can be obsolete.

### Connect a reader to a producing job

Run after a batch of commits. Set `--base` to the last reviewed commit on
the first invocation. Omit it thereafter. The head defaults to `HEAD`.
Use one queue per repository and line of work. If history diverges, inspect
open questions and reconstruct the range before starting a different queue.

The following **opt-in example spends subscription tokens**. It sends
committed code, documentation and outstanding questions to Claude Code.
Use only where that transfer is authorized. It requires a Claude subscription
login, the local consistency skill under `~/.agents/skills` for the reviewer
and a CLI supporting the [reader's flags](read_change.py). The study used
2.1.339. Each call uses Sonnet 5.5 high with no tools, 300 seconds and a
$0.75 priced-token limit. Record the experiment budget before starting.
A new head can spend one call on discovery, then one on a new review.
Omit `--reviewer` to prepare only a draft.

```sh
reader=experiments/consistency_decisions/read_change.py
python -m experiments.consistency_decisions.shadow --queue "$work/live" \
  --base HEAD^ --reader "$reader" --reviewer "$reader"
```

The [launcher](shadow.py) supplies a bounded first-parent diff, selected
current passages, open issues and omissions. Give it trusted executables.
Both receive JSON with `prompt` and `packet` on stdin. A reader returns
one JSON object following the [schema](read_change.py). A reviewer also
receives `role=reviewer` and writes a text report to stdout. Its working
directory is the private event. The launcher does not sandbox a custom
executable. Keep events private. They include evidence, outputs and, with
the supplied adapter, provider streams and usage receipts.

| Result | What follows |
| --- | --- |
| REVIEW | Exact citations located. Prepare one request. If configured, run the skill read-only and save `review.md`. The question stays open. |
| PENDING or REUSED | Existing evidence or the same revision. No additional reviewer. |
| WAIT | Evidence is missing. Keep the question for later changes. |
| CLOSED | A reader returned supporting evidence for resolution. Remove that question only. |
| QUIET | No new request. Preserve every open question. |
| INCOMPLETE | Invalid answer or citations. Exit 2 and keep the previous checkpoint. |

A process failure also leaves the previous checkpoint intact. Inspect the
event before retrying. For a failed workflow follow-up, rerun with the same
queue, repo, base if used, pinned head and reviewer, replacing `--reader PATH`
with `--resume EVENT_DIRECTORY`. This reuses the discovery answer. The
reviewer can run again. A reader that failed before ORC started needs a
fresh invocation. Stop on a subscription limit and account for cut attempts.

The [queue](followup.py) uses the reader's stable issue key. It checks the
full cited Git files, including the paragraph before an existing citation.
A wording change farther away or a different key for the same problem
can fool this check. The launcher checks one range per invocation and
returns advice for the writer. The [consistency observer proposal](../../docs/superpowers/specs/2026-12-12-intervention-design.md#a-consistency-observer-alongside-the-primary-agent)
describes how a second agent could revisit deferred questions during work
and at handoff.

## Observe a live writer

[`observer/live.orc`](observer/live.orc) runs one Codex writer and one continuing
Codex reviewer. From the repository root:

```sh
python -m orchestrator run experiments/consistency_decisions/observer/live.orc --no-chat --input 'brief=Write a guide explaining the current dashboard message flow.' --dry-run
```

For successive author calls, use [`observer/live-sequence.orc`](observer/live-sequence.orc)
with the same command and input. It binds a draft and a revision inside one
`with-observer`; the same reviewer and cap follow both. The one-call example
above remains the smallest form. Direct command bindings may also appear in the
sequence. A final visit follows the expression's return, including a pure suffix.

Use explicit `--input brief=...`: the sibling `inputs.json` belongs to the
sequential replay. The sibling `providers.json` binds `providers.codex` to the
built-in `codex` profile. Remove `--dry-run` to spend subscription calls, after
checking the disclosure. Codex and the local consistency skill must be available.
The unary callable writer uses the existing Codex launch defaults; use
`provider-result` to pin per-call model, effort or timeout. The writer can edit
files; the monitor uses native Codex read-only tools on the
trusted host. Shared progress can contain sensitive prose and files can change
while it reviews; this provides no confidentiality guarantee.

The monitor receives scoped assistant progress and tool type names, then remaining
updates and the saved string result at completion. It decides whether to run the
skill. Five-minute visits coalesce while it is busy; at most four visits includes
one reserved completion visit. A fast writer gets only completion. `report`
shows provisional reviews and distinguishes failure from an empty finding;
`resume RUN_ID` reuses completed turns without calling either provider again.
Both source spellings, overlap and recovery are checked with stand-ins, not live
providers. This makes no claim about review quality. Helper-driven whole-job observation remains
an [extension](../../docs/design/workflow_lisp_structured_concurrency.md).

## Replay a consistency observer

[observer.orc](observer/observer.orc) uses one agent and no command helpers.
From the repository root, check the workflow without calling a provider.

```sh
python -m orchestrator run experiments/consistency_decisions/observer/observer.orc --dry-run
```

The [inputs](observer/inputs.json) simulate two five-minute checks and
handoff. The author plans to fix a stale guide. An empty update skips the
second call. “Task finished.” gives the same reviewer a chance to revisit
the guide from memory. Try replacing the empty string with the author's
correction. The result lists one reply per update, with an empty string
where a check was skipped. The reviewer decides whether to run the skill.

Removing `--dry-run` spends subscription calls and requires Codex and the
local consistency skill. The prompt asks for read-only advice. The replay
needs no Git history, runs immediately
and starts no primary task.
The [live example](#observe-a-live-writer) supplies scoped events from one running Codex writer.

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
