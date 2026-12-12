"""Compare support for two strict lower-error statements, paired by case."""

import json
import math
import sys
from pathlib import Path


def unique_fields(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON key: {key}")
        data[key] = value
    return data


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)


def _text(row, field):
    value = row.get(field)
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"expected nonempty printable text for {field}")
    return value


def check_score(value):
    if type(value) not in (int, float) or not 0 <= value < math.inf:
        raise ValueError("expected a finite nonnegative error")


def _validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list) or not data["rows"]:
        raise ValueError("a nonempty paired sample is required")
    for field in ("metric", "left", "right"):
        _text(data, field)
    ids, labels = set(), set()
    for row in data["rows"]:
        if not isinstance(row, dict):
            raise ValueError("expected one record per case")
        key, label = _text(row, "id"), _text(row, "label")
        if key in ids or label in labels:
            raise ValueError("duplicate case ID or label")
        ids.add(key)
        labels.add(label)
        for column in ("value", "left", "right"):
            check_score(row.get(column))


def load_pair(path: Path):
    data = read_json(path)
    _validate(data)
    return data


def analyze(data):
    """A tie is not a win. Never infer agreement from equal counts."""
    _validate(data)
    wins = {
        side: {row["label"] for row in data["rows"] if row["value"] < row[side]}
        for side in ("left", "right")
    }
    left, right = wins["left"], wins["right"]
    n = len(data["rows"])
    summary = (
        f"{data['metric']}, lower is better. "
        f"Below {data['left']} on {len(left)}/{n}, below {data['right']} on "
        f"{len(right)}/{n}, below both on {len(left & right)}/{n}."
    )
    for label, group in (("First only", left - right), ("Second only", right - left)):
        if group:
            summary += f" {label} — {', '.join(sorted(group))}."
    return dict(
        left=len(left), right=len(right), both=len(left & right), total=n,
        left_only=sorted(left - right), right_only=sorted(right - left),
        changed=left != right, summary=summary,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python inspect_claim.py PAIR.json")
    print(json.dumps(analyze(read_json(Path(sys.argv[1]))), ensure_ascii=False, indent=2))
