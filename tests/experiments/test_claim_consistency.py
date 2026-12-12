"""Behavioral checks for the recurring, read-only claim watcher."""

from __future__ import annotations

import json
from pathlib import Path

from experiments.claim_check.consistency import check_consistency


ANCHOR = "REFINEMENT-RESTRICTION-001"


def _pair(*, left_name="method A", right_name="method B", left=None, right=None):
    left_scores = left or [0.5, 0.2, 0.2]
    right_scores = right or [0.2, 0.3, 0.5]
    return {
        "metric": "phase MAE (rad)",
        "left": left_name,
        "right": right_name,
        "rows": [
            {"id": f"ic{index}", "label": label, "value": value,
             "left": left_score, "right": right_score}
            for index, (label, value, left_score, right_score) in enumerate(
                zip(("scan-a", "scan-b", "scan-c"), (0.3, 0.1, 0.4), left_scores, right_scores),
                start=1,
            )
        ],
    }


def _write_pair(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_document(path: Path, count: str, total: int = 3) -> None:
    path.write_text(
        f"| {ANCHOR} | 9 of 10 simulated objects and {count} of {total} scans; |\n",
        encoding="utf-8",
    )


def _check(evidence: Path, document: Path, state: Path, claim: str = "left"):
    return check_consistency(evidence, document, ANCHOR, state, claim)


def test_quiet_both_claim_accepts_slash_count_and_ignores_object_count(tmp_path):
    evidence = tmp_path / "pair.json"
    document = tmp_path / "findings.md"
    state = tmp_path / "state.json"
    _write_pair(evidence, _pair())
    document.write_text(
        f"| {ANCHOR} | 9 of 10 simulated objects and 1/3 scans; |\n",
        encoding="utf-8",
    )

    result = _check(evidence, document, state, "both")

    assert result["action"] == "QUIET"
    assert result["clearance"] is True
    assert result["expected"] == {"count": 1, "total": 3}
    assert result["observed"] == {"count": 1, "total": 3}


def test_left_claim_is_pending_until_its_scoped_discrepancy_changes_or_closes(tmp_path):
    evidence = tmp_path / "pair.json"
    document = tmp_path / "findings.md"
    state = tmp_path / "state.json"
    _write_pair(evidence, _pair())
    _write_document(document, "0")

    first = _check(evidence, document, state)
    assert first["action"] == "REVIEW"
    assert first["expected"] == {"count": 2, "total": 3}
    assert first["observed"] == {"count": 0, "total": 3}
    assert first["clearance"] is False

    # Decimal changes and changes to the unrelated right comparator keep the
    # left-side finding and its discrepancy the same.
    _write_pair(
        evidence,
        _pair(
            right_name="method B revised",
            left=[0.6, 0.25, 0.25],
            right=[0.4, 0.05, 0.6],
        ),
    )
    repeated = _check(evidence, document, state)
    assert repeated["action"] == "PENDING"
    assert repeated["open_issue"] is True

    # A changed left membership changes the unresolved finding and warrants a
    # fresh review; matching the revised evidence then closes that issue.
    _write_pair(
        evidence,
        _pair(
            right_name="method B revised",
            left=[0.2, 0.25, 0.25],
            right=[0.4, 0.05, 0.6],
        ),
    )
    changed = _check(evidence, document, state)
    assert changed["action"] == "REVIEW"
    assert changed["expected"] == {"count": 1, "total": 3}

    _write_document(document, "1")
    closed = _check(evidence, document, state)
    assert closed["action"] == "CLOSED"
    assert closed["clearance"] is True
    assert closed["open_issue"] is False


def test_incomplete_missing_evidence_preserves_pending_issue(tmp_path):
    evidence = tmp_path / "pair.json"
    document = tmp_path / "findings.md"
    state = tmp_path / "state.json"
    _write_pair(evidence, _pair())
    _write_document(document, "0")
    assert _check(evidence, document, state)["action"] == "REVIEW"

    evidence.unlink()
    incomplete = _check(evidence, document, state)
    assert incomplete["action"] == "INCOMPLETE"
    assert incomplete["clearance"] is False
    assert incomplete["open_issue"] is True

    _write_pair(evidence, _pair())
    assert _check(evidence, document, state)["action"] == "PENDING"


def test_state_does_not_transfer_to_another_document_claim_or_comparator(tmp_path):
    evidence = tmp_path / "pair.json"
    document = tmp_path / "findings.md"
    other_document = tmp_path / "other.md"
    state = tmp_path / "state.json"
    data = _pair()
    _write_pair(evidence, data)
    _write_document(document, "0")
    _write_document(other_document, "0")
    assert _check(evidence, document, state, "left")["action"] == "REVIEW"

    assert _check(evidence, other_document, state, "left")["action"] == "REVIEW"
    assert _check(evidence, document, state, "right")["action"] == "REVIEW"

    _write_pair(evidence, _pair(left_name="method A revised"))
    assert _check(evidence, document, state, "left")["action"] == "REVIEW"


def test_unknown_scope_and_ambiguous_counts_do_not_clear_work(tmp_path):
    evidence = tmp_path / "pair.json"
    document = tmp_path / "findings.md"
    state = tmp_path / "state.json"
    _write_pair(evidence, _pair())
    _write_document(document, "0")
    assert _check(evidence, document, state)["action"] == "REVIEW"
    saved = state.read_bytes()
    for text in ["missing", ANCHOR, f"{ANCHOR} 1/3 scans and 2/3 scans",
                 f"{ANCHOR} 2/3 scans\n{ANCHOR} 2/3 scans", f"{ANCHOR} 1.2/3 scans"]:
        document.write_text(text)
        assert _check(evidence, document, state)["action"] == "INCOMPLETE"
        assert state.read_bytes() == saved
