"""Create a local claim review and the exact paired inputs used for each decision."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from .e103 import CASES, FAILED_REGISTRATION, INPUTS, LABELS as SCAN_LABELS
from .inspect_claim import analyze, check_score, read_json

HERE = Path(__file__).parent
MEASURE = "E103 smooth refinement at step 16, phase MAE (rad)"
LABELS = {
    "pixel": "both per-pixel fits at step 16",
    "start": "the unrefined network canvas",
    "solver": "matched LSQ-ML at pass 16",
    "first": "the same refinement at step 1",
}

def validate(snapshot):
    """Refuse a partial or duplicated roster before selecting a subgroup."""
    if not isinstance(snapshot, dict) or snapshot.get("study") != "E103":
        raise ValueError("expected E103 evidence")
    sources = snapshot.get("sources")
    if not isinstance(sources, dict) or set(sources) != set(INPUTS):
        raise ValueError("expected all E103 source receipts")
    if any(not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h) for h in sources.values()):
        raise ValueError("invalid receipt digest")
    rows = snapshot.get("cases")
    if not isinstance(rows, list) or len(rows) != len(CASES):
        raise ValueError("expected nine measured scans")
    remaining = set(CASES)
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in remaining:
            raise ValueError("unexpected or duplicate scan")
        remaining.remove(row["id"])
        if row.get("label") != SCAN_LABELS[row["id"]]:
            raise ValueError("unexpected scan label")
        if row.get("flagged") is not (row["id"] in FAILED_REGISTRATION):
            raise ValueError("registration flag disagrees with protocol")
        for field in ("a0", "a2", "a3", "a5", "a5_first", "a1m"):
            check_score(row.get(field))


def paired(rows, comparison):
    def one(row):
        alternate = {"start": row["a0"], "first": row["a5_first"], "solver": row["a1m"]}
        return dict(id=row["id"], label=row["label"], value=row["a5"],
                    left=min(row["a2"], row["a3"]), right=alternate[comparison])

    return dict(metric=MEASURE, left=LABELS["pixel"], right=LABELS[comparison],
                rows=[one(row) for row in rows])


def build(snapshot):
    validate(snapshot)
    groups = {}
    packets = {}
    for scope in ("all", "registered"):
        cases = [r for r in snapshot["cases"] if scope == "all" or not r["flagged"]]
        results = {}
        for key in ("start", "solver", "first"):
            packet = paired(cases, key)
            results[key] = analyze(packet)
            packets[f"{scope}-{key}.json"] = packet
        common = [c["label"] for c in cases
                  if c["a5"] < min(c["a2"], c["a3"], c["a0"], c["a1m"])]
        groups[scope] = dict(common=common, results=results)
    return groups, packets


def write_report(source, output):
    snapshot = read_json(source)
    groups, packets = build(snapshot)
    encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()
    digest = hashlib.sha256(encoded).hexdigest()
    payload = json.dumps(dict(snapshot=snapshot, groups=groups, digest=digest), allow_nan=False)
    template = (HERE / "report.html").read_text(encoding="utf-8")
    page = template.replace("/*DATA*/", payload.replace("<", r"\u003c"))
    output.mkdir(parents=True, exist_ok=False)
    (output / "evidence").mkdir()
    for name, record in packets.items():
        (output / "evidence" / name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (output / "report.json").write_text(json.dumps(groups, indent=2) + "\n", encoding="utf-8")
    (output / "index.html").write_text(page, encoding="utf-8")
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=HERE / "e103.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    groups = write_report(args.snapshot, args.output)
    for scope, group in groups.items():
        print(scope, group["results"]["start"]["summary"])
    print(args.output / "index.html")
