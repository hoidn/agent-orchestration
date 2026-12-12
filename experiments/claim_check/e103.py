"""Read-only adapter for the measured E103 same-start scores."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from .inspect_claim import check_score, unique_fields


STAGE1 = ("ic1", "microlfp-single", "ic2")
STAGE2 = ("als", "ncm1", "microlfp-double", "gold-tp2", "fly001-4mode", "cnm-scan39")
CASES = STAGE1 + STAGE2
FAILED_REGISTRATION = frozenset(("ncm1", "gold-tp2", "cnm-scan39"))
LABELS = {
    "ic1": "IC1",
    "microlfp-single": "microLFP single",
    "ic2": "IC2",
    "als": "Catalyst",
    "ncm1": "NCM1",
    "microlfp-double": "microLFP double",
    "gold-tp2": "Gold TP2",
    "fly001-4mode": "Fly001",
    "cnm-scan39": "CNM scan39",
}
STANDARD_TRAJECTORIES = (
    "a0", "a2", "a3", "a4-s1.5", "a4-s0", "a5-s1.5", "a5-s0", "a1", "a6", "a7"
)
MATCHED_TRAJECTORIES = ("a1m", "a6m", "a7m")
MATCHED_GROUP = frozenset(("a0", "a2", "a3", "a4-s1.5", "a4-s0", "a5-s1.5", "a5-s0"))

INPUTS = (
    "trajectories.csv",
    *(f"scores/{case}.json" for case in STAGE1),
    "stage2/trajectories.csv",
    *(f"stage2/scores/{case}.json" for case in STAGE2),
    "matched/trajectories.csv",
    *(f"matched/scores/{case}.json" for case in CASES),
    "matched/gate.md",
)


def _insert(table, key, value):
    check_score(value)
    if key in table:
        raise ValueError(f"duplicate trajectory checkpoint {key}")
    table[key] = value


def _trajectory(row, prefix):
    case, arm = row["case"], row["arm"]
    matched = prefix == "matched/"
    if prefix:
        flag = row["flagged" if matched else "registration_failed"]
        if flag != str(case in FAILED_REGISTRATION):
            raise ValueError(f"{case}: registration flag mismatch")
    if matched:
        if arm not in MATCHED_TRAJECTORIES:
            raise ValueError(f"{case}: unexpected control {arm}")
        return arm
    if row["filter"] != "none":
        sigma = row["filter"].removeprefix("sigma ")
        if row["filter"] != f"sigma {sigma}":
            raise ValueError(f"{case}: invalid filter")
        arm = f"{arm}-s{sigma}"
    if arm not in STANDARD_TRAJECTORIES:
        raise ValueError(f"{case}: invalid arm {arm}")
    group = "matched" if arm in MATCHED_GROUP else "workflow (solver settings)"
    if prefix and row["group"] != group:
        raise ValueError(f"{case}: trajectory group mismatch")
    return arm


def _table(raw, prefix, cases):
    filename = prefix + "trajectories.csv"
    reader = csv.DictReader(io.StringIO(raw[filename].decode(), newline=""))
    header = reader.fieldnames or []
    if not header or len(set(header)) != len(header):
        raise ValueError(f"{filename}: missing or duplicate header")
    table = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"{filename}: malformed record")
        if row["set"] == "measured":
            step = row["pass" if prefix == "matched/" else "iteration"]
            key = row["case"], _trajectory(row, prefix), step
            _insert(table, key, float(row["phase_mae"]))
    if {key[0] for key in table} != set(cases):
        raise ValueError(f"{filename}: measured case set mismatch")
    return table


def _scores(raw, prefix, cases):
    table = {}
    for case in cases:
        score = json.loads(raw[f"{prefix}scores/{case}.json"], object_pairs_hook=unique_fields)
        if score["case"] != case or score["set"] != "measured":
            raise ValueError(f"{case}: wrong case or set")
        series = score["trajectories"]
        arms = MATCHED_TRAJECTORIES if prefix == "matched/" else set(series) & set(STANDARD_TRAJECTORIES)
        for arm in arms:
            for step, reading in series[arm].items():
                if not step.isdecimal() or str(int(step)) != step:
                    raise ValueError(f"{case}: invalid checkpoint")
                _insert(table, (case, arm, step), reading["phase_mae"])
    return table


def _verified(raw, prefix, cases):
    table = _table(raw, prefix, cases)
    saved = _scores(raw, prefix, cases)
    if saved.keys() != table.keys():
        raise ValueError(f"{prefix}trajectory checkpoints differ from scores")
    for key in saved:
        if saved[key] != table[key]:
            raise ValueError(f"{prefix}phase_mae mismatch at {key}")
    return saved


def export(out: Path) -> dict:
    raw = {name: (out / name).read_bytes() for name in INPUTS}
    lines = raw["matched/gate.md"].decode().splitlines()
    if not lines or lines[-1].strip() not in ("GATE pass.", "GATE pass"):
        raise ValueError("matched/gate.md final line must be GATE pass")
    try:
        scores = _verified(raw, "", STAGE1) | _verified(raw, "stage2/", STAGE2)
        matched = _verified(raw, "matched/", CASES)
        rows = [dict(
            id=c, label=LABELS[c], flagged=c in FAILED_REGISTRATION,
            a0=scores[c, "a0", "0"], a2=scores[c, "a2", "16"], a3=scores[c, "a3", "16"],
            a5=scores[c, "a5-s1.5", "16"], a5_first=scores[c, "a5-s1.5", "1"],
            a1m=matched[c, "a1m", "16"],
        ) for c in CASES]
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"missing or malformed E103 score: {exc}") from exc
    sources = {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}
    return {"study": "E103", "sources": sources, "cases": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="read-only E103 out directory")
    parser.add_argument("--output", required=True, type=Path, help="new JSON output file")
    args = parser.parse_args(argv)
    try:
        payload = export(args.source)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, allow_nan=False)
            handle.write("\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
