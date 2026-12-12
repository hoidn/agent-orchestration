"""Offline contract checks for the capability-matrix reference repair."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from experiments.consistency_decisions.references import split_row

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "experiments/consistency_decisions/references.py"
MATRIX = "docs/capability_status_matrix.md"


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _commit(repo: Path, message: str) -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", message], cwd=repo, check=True, capture_output=True, text=True)
    return _git(repo, "rev-parse", "HEAD")


def _stage(stage: Path, repo: Path, revision: str) -> None:
    stage.mkdir()
    (stage / "binding.json").write_text(
        json.dumps({"repo": str(repo), "revision": revision}), encoding="utf-8"
    )


def _call(stage: Path, verb: str) -> dict:
    bundle = stage / "result.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), verb], cwd=stage, text=True, capture_output=True,
        env={**os.environ, "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(bundle)}, check=False,
    )
    assert result.returncode == 0, result.stderr
    printed = json.loads(result.stdout)
    assert json.loads(bundle.read_text(encoding="utf-8")) == printed
    return printed


def test_matrix_row_split_preserves_pipes_in_all_seven_cells():
    row = r"| a\|a `x|y` | b\|b `y|z` | c\|c `z|q` | d\|d `q|r` | e\|e `r|s` | f\|f `s|t` | g\|g `t|u` |"

    assert split_row(row) == [
        r"a\|a `x|y`", r"b\|b `y|z`", r"c\|c `z|q`", r"d\|d `q|r`",
        r"e\|e `r|s`", r"f\|f `s|t`", r"g\|g `t|u`",
    ]


def test_cli_waits_for_mixed_evidence_then_goes_quiet_after_patch(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _git(repo, "config", "user.name", "Reference Test")
    _git(repo, "config", "user.email", "reference-test@example.invalid")

    matrix = "\n".join([
        "| Surface / feature | Status | Normal for new authoring? | Authority lane | Evidence | Example / reference | Scope and limits |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        "| eligible | Implemented | Yes | authority | evidence | `tests/test_old_a.py`; `tests/test_old_b.py` | scope |",
        "| mixed | Implemented | Yes | authority | evidence | `tests/test_live.py` and prose with `tests/test_old_mixed.py` | scope |",
        "| absent | Implemented | Yes | authority | evidence | `tests/test_old_absent.py` no longer exists | scope |",
        "| retired | Retired | No | authority | evidence | `tests/test_old_retired.py` | scope |",
        "",
    ])
    matrix_path = repo / MATRIX
    matrix_path.parent.mkdir(parents=True)
    matrix_path.write_text(matrix, encoding="utf-8")
    test_files = (
        "tests/test_old_a.py", "tests/test_old_b.py", "tests/test_live.py",
        "tests/test_old_mixed.py", "tests/test_old_absent.py", "tests/test_old_retired.py",
    )
    for filename in test_files:
        path = repo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {filename}\n", encoding="utf-8")
    _commit(repo, "add matrix and tests")

    for filename in test_files:
        if filename != "tests/test_live.py":
            (repo / filename).unlink()
    removed = _commit(repo, "remove retired test examples")

    first_stage = tmp_path / "first-stage"
    _stage(first_stage, repo, removed)
    assert _call(first_stage, "reconcile") == {"action": "REVIEW"}
    audit = json.loads((first_stage / "audit.json").read_text(encoding="utf-8"))
    assert audit["counts"]["eligible_rows"] == 1
    assert audit["counts"]["unresolved_rows"] == 1
    assert audit["counts"]["test_module_references"] == 6

    assert _call(first_stage, "follow") == {"action": "WAIT"}
    patch = first_stage / "fix.patch"
    assert patch.is_file()
    checked = subprocess.run(["git", "apply", "--check", str(patch)], cwd=repo, text=True, capture_output=True)
    assert checked.returncode == 0, checked.stderr
    subprocess.run(["git", "apply", str(patch)], cwd=repo, check=True)
    patched_text = matrix_path.read_text(encoding="utf-8")
    match = re.search(r"git show ([0-9a-f]{7,}):tests/test_old_a\.py", patched_text)
    assert match
    assert _git(repo, "show", f"{match.group(1)}:tests/test_old_a.py") == "# tests/test_old_a.py"
    patched_text = patched_text.replace(
        "`tests/test_old_mixed.py` | scope |", "`tests/test_old_mixed.py` no longer exists | scope |"
    )
    matrix_path.write_text(patched_text, encoding="utf-8")
    patched = _commit(repo, "label retrieved history")

    second_stage = tmp_path / "second-stage"
    _stage(second_stage, repo, patched)
    assert _call(second_stage, "reconcile") == {"action": "QUIET"}
    second_audit = json.loads((second_stage / "audit.json").read_text(encoding="utf-8"))
    assert second_audit["counts"]["eligible_rows"] == 0
    assert second_audit["counts"]["unresolved_rows"] == 0
