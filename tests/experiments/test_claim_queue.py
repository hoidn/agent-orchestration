"""Standing assignment from a regenerated result to one focused review request."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.claim_check.batch import __main__ as batch
from experiments.claim_check.report import HERE, write_report
from tests.agent_session_shims import closed_path


def test_real_batch_reopens_only_when_the_scoped_count_changes(tmp_path):
    write_report(HERE / "e103.json", tmp_path / "study")
    pair = tmp_path / "study/evidence/all-start.json"
    doc = tmp_path / "results.md"
    queue = tmp_path / "queue"
    doc.write_text("F1. Better than the pixel fits AND the starting image on 7/9 scans.")
    original = pair.read_bytes()

    def step(action):
        result = subprocess.run(
            [sys.executable, "-m", "experiments.claim_check.batch", "--queue", str(queue),
             "--evidence", str(pair), "--anchor", "F1.", "--document", str(doc), "--claim", "both"],
            env={**os.environ, "PATH": closed_path(), "PYTHONPATH": str(HERE.parents[1])},
            cwd=tmp_path, text=True, capture_output=True, timeout=40,
        )
        assert result.returncode == (0 if action in {"QUIET", "CLOSED"} else 2), result.stderr
        value = json.loads(result.stdout)
        assert value["action"] == action
        assert (Path(value["event"]) / "skill-brief.md").exists() == (action == "REVIEW")
        return value

    review = step("REVIEW")
    assert review["expected"] == {"count": 5, "total": 9}
    assert Path(review["request"]).read_text().strip() == review["brief"].strip()
    state = (queue / "state.json").read_bytes()
    pair.unlink()
    step("INCOMPLETE")
    assert (queue / "state.json").read_bytes() == state
    pair.write_bytes(original)
    step("PENDING")
    assert "7/9" in doc.read_text()
    doc.write_text(doc.read_text().replace("7/9", "5/9"))
    step("CLOSED")
    step("QUIET")
    assert len(list(queue.glob("*/skill-brief.md"))) == 1
    assert pair.read_bytes() == original


def test_failed_workflow_cannot_acknowledge_the_issue(tmp_path, monkeypatch):
    doc = tmp_path / "claim"
    doc.write_text("A")
    queue = tmp_path / "queue"
    queue.mkdir()
    state = queue / "state.json"
    state.write_text("old checkpoint")
    args = SimpleNamespace(document=doc, evidence=doc, queue=queue, anchor="A", claim="both")

    def fail_after_observe(*args, cwd, **kwargs):
        (cwd / "state.json").write_text("tentative")
        raise subprocess.CalledProcessError(1, "workflow")

    monkeypatch.setattr(batch.subprocess, "run", fail_after_observe)
    with pytest.raises(subprocess.CalledProcessError):
        batch.run_once(args)
    assert state.read_text() == "old checkpoint"
