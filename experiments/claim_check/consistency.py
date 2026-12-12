"""Check one explicitly bound scan count. Remember only outstanding issues."""

import json
from pathlib import Path
import re

from orchestrator._common.io_atomic import durable_atomic_write

if __package__:
    from .inspect_claim import analyze, load_pair, read_json
else:  # The workflow stages both command files side by side.
    from inspect_claim import analyze, load_pair, read_json


COUNT = re.compile(r"(?<![\w.+/-])(\d+)\s*(?:of|/)\s*(\d+)\s+scans?\b", re.I)


def _count(text, anchor):
    if not anchor.strip() or text.count(anchor) != 1:
        raise ValueError("expected one matching anchor")
    line, = (line for line in text.splitlines() if anchor in line)
    matches = COUNT.findall(line)
    if len(matches) != 1:
        raise ValueError("expected one scan count on the anchored line")
    wins, total = map(int, matches[0])
    if not total or wins > total:
        raise ValueError("impossible scan count")
    return {"count": wins, "total": total}


def _read_open(path):
    if not path.exists():
        return {}
    issues = read_json(path)
    if not isinstance(issues, dict) or not all(isinstance(v, dict) for v in issues.values()):
        raise ValueError("invalid pending work")
    return issues


def _compare(data, claim):
    result = analyze(data)
    if claim not in ("left", "right", "both"):
        raise ValueError("expected left, right or both")
    sides = ("left", "right") if claim == "both" else (claim,)
    comparators = [data[s] for s in sides]
    failures = sorted(r["label"] for r in data["rows"]
                      if any(r["value"] >= r[s] for s in sides))
    return comparators, {"count": result[claim], "total": result["total"]}, failures


def _decide(issues, key, observation):
    prior = issues.get(key)
    if observation["observed"] == observation["expected"]:
        issues.pop(key, None)
        return "CLOSED" if prior else "QUIET"
    issues[key] = observation
    return "PENDING" if prior == observation else "REVIEW"


def check_consistency(evidence, document, anchor, state, claim, *, document_text=None):
    """Serialize calls sharing a state file. A workflow event uses a private copy."""
    evidence, document, state = (Path(p).resolve() for p in (evidence, document, state))
    scope = [str(document), anchor, claim]
    issues = {}
    try:
        if state in (document, evidence):
            raise ValueError("state cannot overwrite an input")
        issues = _read_open(state)
        data = load_pair(evidence)
        comparators, expected, failures = _compare(data, claim)
        text = document.read_text(encoding="utf-8") if document_text is None else document_text
        observed = _count(text, anchor)
        key = json.dumps([*scope, data["metric"], *comparators])
        change = dict(observed=observed, expected=expected, exceptions=failures)
        updated = issues.copy()
        action = _decide(updated, key, change)
        if updated != issues or not state.exists():
            durable_atomic_write(state, json.dumps(updated, indent=2).encode())
    except (ValueError, OSError) as exc:
        return dict(action="INCOMPLETE", reason=str(exc), open_issue=bool(issues), clearance=False)

    result = dict(action=action, clearance=key not in updated, open_issue=key in updated,
                  anchor=anchor, claim=claim, observed=observed, expected=expected)
    if action == "REVIEW":
        result["brief"] = (
            f"/consistency-quality-pass Check {anchor} in {document} against {evidence}. "
            f"{data['metric']} below {' and '.join(comparators)} holds for "
            f"{expected['count']}/{expected['total']} scans. The text says "
            f"{observed['count']}/{observed['total']}. Exceptions: {', '.join(failures) or 'none'}. "
            "Verify the comparison and its dependent claims before editing."
        )
    return result
