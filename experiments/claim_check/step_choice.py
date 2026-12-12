"""Compare E103 phase MAE at refinement steps 1 and 16."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from . import report
from .inspect_claim import unique_fields


HERE = Path(__file__).parent
METRIC = "phase MAE (rad)"


def read_snapshot(path: Path) -> tuple[dict[str, Any], str]:
    """Read once and hash the exact bytes; ``build`` validates the snapshot contract."""
    encoded = path.read_bytes()
    snapshot = json.loads(encoded.decode("utf-8"), object_pairs_hook=unique_fields)
    return snapshot, hashlib.sha256(encoded).hexdigest()


def _scan(row: dict[str, Any]) -> dict[str, Any]:
    step1 = row["a5_first"]
    step16 = row["a5"]
    delta = step16 - step1
    result = "strict_win" if delta < 0 else "regression" if delta > 0 else "tie"
    return {
        "id": row["id"],
        "label": row["label"],
        "registration_failed": row["flagged"],
        "step1_phase_mae": step1,
        "step16_phase_mae": step16,
        "delta_step16_minus_step1": delta,
        "result": result,
    }


def _population(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scans = [_scan(row) for row in rows]
    wins = sum(scan["result"] == "strict_win" for scan in scans)
    ties = sum(scan["result"] == "tie" for scan in scans)
    regressions = sum(scan["result"] == "regression" for scan in scans)
    mean_delta = sum(scan["delta_step16_minus_step1"] for scan in scans) / len(scans)
    direction = (
        "step16_improves" if wins * 2 > len(scans)
        else "step1_improves" if regressions * 2 > len(scans)
        else "no_majority"
    )
    counterexamples = [scan for scan in scans if scan["result"] != "strict_win"]
    return {
        "n": len(scans),
        "strict_wins_step16": wins,
        "ties": ties,
        "regressions_step16": regressions,
        "always_improves_at_step16": wins == len(scans),
        "mean_delta_step16_minus_step1": mean_delta,
        "majority_direction": direction,
        "scans": scans,
        "counterexamples_to_strict_improvement": counterexamples,
    }


def build(snapshot: dict[str, Any], input_digest: str) -> dict[str, Any]:
    """Answer the fixed step-choice questions for both protocol populations."""
    report.validate(snapshot)
    all_rows = snapshot["cases"]
    registered_rows = [row for row in all_rows if not row["flagged"]]
    populations = {
        "all": _population(all_rows),
        "registered": _population(registered_rows),
    }
    all_direction = populations["all"]["majority_direction"]
    registered_direction = populations["registered"]["majority_direction"]
    if "no_majority" in (all_direction, registered_direction):
        exclusion_result = "indeterminate_no_majority"
        reverses = None
    elif all_direction == registered_direction:
        exclusion_result = "same_direction"
        reverses = False
    else:
        exclusion_result = "reversal"
        reverses = True

    return {
        "study": "E103",
        "input_digest_sha256": input_digest,
        "comparison": {
            "metric": METRIC,
            "trajectory": "a5-s1.5",
            "step1_field": "a5_first",
            "step16_field": "a5",
            "delta": "step16_phase_mae - step1_phase_mae",
            "interpretation": "lower phase MAE is better; negative delta favors step 16",
            "majority_rule": "a direction needs strict wins or regressions on more than half of all scans; ties count toward neither; otherwise there is no majority",
        },
        "populations": populations,
        "registration_exclusion_comparison": {
            "all_majority_direction": all_direction,
            "registered_majority_direction": registered_direction,
            "result": exclusion_result,
            "reverses_majority_direction": reverses,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=HERE / "e103.json")
    args = parser.parse_args(argv)
    try:
        snapshot, digest = read_snapshot(args.snapshot)
        result = build(snapshot, digest)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
