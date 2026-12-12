"""Offline contract tests for the E103 read-only data adapter."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from experiments.claim_check import e103


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _value(case_index: int, trajectory: str, checkpoint: int) -> float:
    offset = (case_index + 1) / 1000
    arm_offset = (sum(map(ord, trajectory)) % 100) / 10000
    return offset + arm_offset + checkpoint / 100000


def _write_score(path: Path, case: str, trajectories: dict[str, dict[str, float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "case": case,
        "set": "measured",
        "trajectories": {
            trajectory: {
                str(checkpoint): {"phase_mae": value}
                for checkpoint, value in checkpoints.items()
            }
            for trajectory, checkpoints in trajectories.items()
        },
    }
    path.write_text(json.dumps(document), encoding="utf-8")


def _fixture_out(root: Path) -> Path:
    out = root / "out"
    standard_fields = ["case", "set", "arm", "iteration", "phase_mae", "filter"]
    stage2_fields = standard_fields + ["registration_failed", "group"]
    matched_fields = ["case", "set", "flagged", "arm", "pass", "phase_mae"]
    standard_rows: dict[str, list[dict[str, str]]] = {"stage1": [], "stage2": []}
    matched_rows = []

    for index, case in enumerate(e103.CASES):
        standard_trajectories = {
            "a0": {0: _value(index, "a0", 0)},
            "a2": {16: _value(index, "a2", 16)},
            "a3": {16: _value(index, "a3", 16)},
            "a5-s1.5": {
                1: _value(index, "a5-s1.5", 1),
                16: _value(index, "a5-s1.5", 16),
            },
        }
        matched_trajectories = {
            arm: {16: _value(index, arm, 16)} for arm in e103.MATCHED_TRAJECTORIES
        }
        standard_json = "scores" if case in e103.STAGE1 else "stage2/scores"
        _write_score(out / standard_json / f"{case}.json", case, standard_trajectories)
        _write_score(out / "matched/scores" / f"{case}.json", case, matched_trajectories)

        section = "stage1" if case in e103.STAGE1 else "stage2"
        for trajectory, checkpoints in standard_trajectories.items():
            arm, sep, sigma = trajectory.partition("-s")
            for checkpoint, value in checkpoints.items():
                row = {
                    "case": case,
                    "set": "measured",
                    "arm": arm,
                    "iteration": str(checkpoint),
                    "phase_mae": str(value),
                    "filter": f"sigma {sigma}" if sep else "none",
                }
                if section == "stage2":
                    row.update({
                        "registration_failed": str(case in e103.FAILED_REGISTRATION),
                        "group": "matched" if trajectory in e103.MATCHED_GROUP else "workflow (solver settings)",
                    })
                standard_rows[section].append(row)

        for arm, checkpoints in matched_trajectories.items():
            for checkpoint, value in checkpoints.items():
                matched_rows.append({
                    "case": case,
                    "set": "measured",
                    "flagged": str(case in e103.FAILED_REGISTRATION),
                    "arm": arm,
                    "pass": str(checkpoint),
                    "phase_mae": str(value),
                })

    standard_rows["stage1"].append({
        "case": "test-0000", "set": "simulated", "arm": "a0", "iteration": "0",
        "phase_mae": "0.1", "filter": "none",
    })
    matched_rows.append({
        "case": "test-0000", "set": "simulated", "flagged": "False", "arm": "a1m",
        "pass": "16", "phase_mae": "0.1",
    })
    _write_csv(out / "trajectories.csv", standard_fields, standard_rows["stage1"])
    _write_csv(out / "stage2/trajectories.csv", stage2_fields, standard_rows["stage2"])
    _write_csv(out / "matched/trajectories.csv", matched_fields, matched_rows)
    (out / "matched/gate.md").write_text("Results\n\nGATE pass.\n", encoding="utf-8")
    return out


def _edit_csv(path: Path, edit) -> None:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = list(reader)
    edit(rows)
    _write_csv(path, fields, rows)


def test_export_contains_only_measured_cases_and_hashes_all_relative_inputs(tmp_path):
    out = _fixture_out(tmp_path)

    payload = e103.export(out)

    assert payload["study"] == "E103"
    assert len(payload["sources"]) == 22
    assert set(payload["sources"]) == set(e103.INPUTS)
    assert all(not Path(value).is_absolute() for value in payload["sources"])
    assert payload["sources"]["trajectories.csv"] == hashlib.sha256(
        (out / "trajectories.csv").read_bytes()
    ).hexdigest()
    assert [case["id"] for case in payload["cases"]] == list(e103.CASES)
    assert "test-0000" not in {case["id"] for case in payload["cases"]}
    assert set(payload["cases"][0]) == {
        "id", "label", "flagged", "a0", "a2", "a3", "a5", "a5_first", "a1m"
    }
    assert payload["cases"][0]["a0"] == _value(0, "a0", 0)
    assert payload["cases"][0]["a2"] == _value(0, "a2", 16)
    assert payload["cases"][0]["a3"] == _value(0, "a3", 16)
    assert payload["cases"][0]["a5"] == _value(0, "a5-s1.5", 16)
    assert payload["cases"][0]["a5_first"] == _value(0, "a5-s1.5", 1)
    assert payload["cases"][0]["a1m"] == _value(0, "a1m", 16)
    assert [case["flagged"] for case in payload["cases"]] == [
        case in e103.FAILED_REGISTRATION for case in e103.CASES
    ]


def test_export_rejects_csv_score_mismatch(tmp_path):
    out = _fixture_out(tmp_path)

    def corrupt(rows):
        next(row for row in rows if row["case"] == "als" and row["arm"] == "a2")["phase_mae"] = "0.9"

    _edit_csv(out / "stage2/trajectories.csv", corrupt)
    with pytest.raises(ValueError, match="phase_mae mismatch"):
        e103.export(out)


def test_export_rejects_duplicate_checkpoint_and_nonfinite_values(tmp_path):
    out = _fixture_out(tmp_path)
    _edit_csv(out / "trajectories.csv", lambda rows: rows.append(dict(rows[0])))
    with pytest.raises(ValueError, match="duplicate trajectory checkpoint"):
        e103.export(out)

    out = _fixture_out(tmp_path / "nonfinite")
    _edit_csv(out / "trajectories.csv", lambda rows: rows[0].update(phase_mae="nan"))
    with pytest.raises(ValueError, match="finite nonnegative"):
        e103.export(out)

    out = _fixture_out(tmp_path / "negative")
    score_path = out / "scores/ic1.json"
    score = json.loads(score_path.read_text(encoding="utf-8"))
    score["trajectories"]["a0"]["0"]["phase_mae"] = -0.1
    score_path.write_text(json.dumps(score), encoding="utf-8")
    with pytest.raises(ValueError, match="finite nonnegative"):
        e103.export(out)


def test_export_rejects_unexpected_measured_case(tmp_path):
    out = _fixture_out(tmp_path)

    def append_unexpected(rows):
        row = dict(rows[0])
        row["case"] = "unregistered-scan"
        rows.append(row)

    _edit_csv(out / "trajectories.csv", append_unexpected)
    with pytest.raises(ValueError, match="measured case set mismatch"):
        e103.export(out)


def test_export_rejects_registration_flag_and_missing_checkpoint(tmp_path):
    out = _fixture_out(tmp_path)
    _edit_csv(
        out / "stage2/trajectories.csv",
        lambda rows: next(row for row in rows if row["case"] == "ncm1").update(registration_failed="False"),
    )
    with pytest.raises(ValueError, match="registration flag mismatch"):
        e103.export(out)

    out = _fixture_out(tmp_path / "missing")
    _edit_csv(
        out / "trajectories.csv",
        lambda rows: rows.__setitem__(slice(None), [
            row for row in rows if not (row["case"] == "ic1" and row["arm"] == "a2")
        ]),
    )
    with pytest.raises(ValueError, match="trajectory checkpoints differ"):
        e103.export(out)


@pytest.mark.parametrize("gate_contents", ["GATE FAIL\n", ""])
def test_export_requires_matched_gate_pass(tmp_path, gate_contents):
    out = _fixture_out(tmp_path)
    (out / "matched/gate.md").write_text(gate_contents, encoding="utf-8")

    with pytest.raises(ValueError, match="final line must be GATE pass"):
        e103.export(out)


def test_cli_writes_new_file_and_refuses_overwrite(tmp_path):
    out = _fixture_out(tmp_path)
    target = tmp_path / "result.json"

    assert e103.main(["--source", str(out), "--output", str(target)]) == 0
    before = target.read_bytes()
    assert json.loads(before)["study"] == "E103"
    with pytest.raises(SystemExit) as raised:
        e103.main(["--source", str(out), "--output", str(target)])
    assert raised.value.code == 2
    assert target.read_bytes() == before
