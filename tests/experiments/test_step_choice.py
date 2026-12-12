"""Offline checks for the E103 step 1 versus step 16 readout."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from experiments.claim_check import step_choice
from experiments.claim_check.inspect_claim import read_json


SNAPSHOT = Path(step_choice.HERE / "e103.json")


def _snapshot():
    return read_json(SNAPSHOT)


def test_cli_emits_one_validated_readout_for_both_populations(capsys):
    result = step_choice.main(["--snapshot", str(SNAPSHOT)])
    captured = capsys.readouterr()

    assert result == 0
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["input_digest_sha256"] == hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()
    assert payload["comparison"]["delta"] == "step16_phase_mae - step1_phase_mae"
    assert payload["comparison"]["interpretation"] == (
        "lower phase MAE is better; negative delta favors step 16"
    )

    all_scans = payload["populations"]["all"]
    assert (all_scans["n"], all_scans["strict_wins_step16"], all_scans["ties"],
            all_scans["regressions_step16"]) == (9, 6, 0, 3)
    assert not all_scans["always_improves_at_step16"]
    assert all_scans["majority_direction"] == "step16_improves"
    assert {scan["id"] for scan in all_scans["counterexamples_to_strict_improvement"]} == {
        "ic2", "ncm1", "microlfp-double"
    }
    ic2 = next(scan for scan in all_scans["scans"] if scan["id"] == "ic2")
    assert ic2["result"] == "regression"
    assert ic2["delta_step16_minus_step1"] == pytest.approx(
        ic2["step16_phase_mae"] - ic2["step1_phase_mae"]
    )

    registered = payload["populations"]["registered"]
    assert (registered["n"], registered["strict_wins_step16"], registered["ties"],
            registered["regressions_step16"]) == (6, 4, 0, 2)
    assert registered["mean_delta_step16_minus_step1"] == pytest.approx(-0.011922542626659075)
    comparison = payload["registration_exclusion_comparison"]
    assert comparison["result"] == "same_direction"
    assert comparison["reverses_majority_direction"] is False


def test_build_requires_a_majority_of_all_scans_and_does_not_count_ties():
    snapshot = _snapshot()
    for index, row in enumerate(snapshot["cases"]):
        row["a5_first"] = 0.2
        row["a5"] = 0.1 if index < 3 else 0.3 if index < 5 else 0.2

    result = step_choice.build(snapshot, "a" * 64)

    all_scans = result["populations"]["all"]
    assert (all_scans["strict_wins_step16"], all_scans["ties"],
            all_scans["regressions_step16"]) == (3, 4, 2)
    assert all_scans["majority_direction"] == "no_majority"
    assert all_scans["always_improves_at_step16"] is False
    assert len(all_scans["counterexamples_to_strict_improvement"]) == 6
    assert result["populations"]["registered"]["majority_direction"] == "no_majority"
    assert result["registration_exclusion_comparison"]["result"] == "indeterminate_no_majority"
    assert result["registration_exclusion_comparison"]["reverses_majority_direction"] is None


def test_build_detects_majority_reversal_after_registration_failures_are_excluded():
    snapshot = _snapshot()
    registered_seen = 0
    for row in snapshot["cases"]:
        row["a5_first"] = 0.2
        if row["flagged"]:
            row["a5"] = 0.3
        elif registered_seen < 4:
            row["a5"] = 0.1
            registered_seen += 1
        else:
            row["a5"] = 0.3

    result = step_choice.build(snapshot, "b" * 64)

    assert result["populations"]["all"]["majority_direction"] == "step1_improves"
    assert result["populations"]["registered"]["majority_direction"] == "step16_improves"
    assert result["registration_exclusion_comparison"]["result"] == "reversal"
    assert result["registration_exclusion_comparison"]["reverses_majority_direction"] is True


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ('{"study":"E103","study":"other"}', "duplicate JSON key"),
        ('{"study":"E103"}', "all E103 source receipts"),
    ],
)
def test_cli_rejects_bad_input_without_emitting_a_partial_json(tmp_path, capsys, contents, message):
    path = tmp_path / "bad.json"
    path.write_text(contents, encoding="utf-8")

    with pytest.raises(SystemExit) as raised:
        step_choice.main(["--snapshot", str(path)])

    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert captured.out == ""
    assert message in captured.err


def test_build_rejects_nonfinite_or_wrong_roster_scores():
    snapshot = _snapshot()
    snapshot["cases"][0]["a5"] = float("nan")

    with pytest.raises(ValueError, match="finite nonnegative"):
        step_choice.build(snapshot, "c" * 64)
