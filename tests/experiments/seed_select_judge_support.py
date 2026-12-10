"""Synthetic, explicitly non-live gate receipts for offline selection integration tests."""

import hashlib
import json

from experiments.seed_select import judge, run


def write_synthetic_gate(root, *, sonnet_passes=4):
    tasks = [f"synthetic-{index:02d}" for index in range(20)]
    family = {"tasks": tasks, "calibration": tasks}
    family["identity"] = run.family_identity(family)
    family_path = root / "family.json"
    family_path.write_text(json.dumps(family))
    rows = []
    for stage in ("s2", "s4"):
        rows.append({"seq": len(rows) + 1, "event": "seed_identity", "stage": stage,
                     "runtime": "a" * 40, "family": family["identity"], "mode": "rehearsal"})
    for index, task in enumerate(tasks):
        slots = [(f"s2/{task}/direct_luna/0", False),
                 (f"s4/{task}/direct_haiku/0", False),
                 (f"s4/{task}/direct_haiku/1", False),
                 (f"s4/{task}/direct_sonnet/0", index < sonnet_passes)]
        for slot, passed in slots:
            rows.append({"seq": len(rows) + 1, "event": "start", "cell": slot})
            rows.append({"seq": len(rows) + 1, "event": "settle", "cell": slot,
                         "status": "observed", "passed": passed})
    ledger_path = root / "ledger.jsonl"
    ledger_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    ratings = {"schema": judge.SCHEMA_RATINGS, "source_mode": "rehearsal",
               "family_identity": family["identity"], "source": {"kind": "synthetic-fixture"},
               "judges": {model: {"records": [], "pools": []} for model in judge.JUDGES},
               "retest_tasks": tasks[:10],
               "judge_usage": {"calls": 0, "tokens": 0, "usd": 0, "complete": True}}
    derived = judge._gate_decision(ratings, rows, family)
    ratings.update({"primary": derived["primary"], "selected_judge": derived["selected_judge"],
                    "records": [], "pools": []})
    ratings_path = root / "ratings.json"
    ratings_path.write_text(json.dumps(ratings))
    raw_ledger = ledger_path.read_bytes()
    gate = {"schema": judge.SCHEMA_GATE, "family_identity": family["identity"], "source_mode": "rehearsal",
            **derived, "ledger_prefix_bytes": len(raw_ledger),
            "ledger_sha256": hashlib.sha256(raw_ledger).hexdigest(),
            "ratings_file": str(ratings_path),
            "ratings_sha256": hashlib.sha256(ratings_path.read_bytes()).hexdigest()}
    gate_path = root / "gate.json"
    gate_path.write_text(json.dumps(judge._jsonable(gate)))
    return {"family_path": family_path, "ledger_path": ledger_path, "ratings_path": ratings_path,
            "gate_path": gate_path, "gate": gate}
