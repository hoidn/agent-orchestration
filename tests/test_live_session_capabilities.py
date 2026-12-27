"""Evidence for optional native actions through closed-PATH managed sessions."""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo_reducer import MemoError
from tests.test_live_cli import cli, run_dir
from tests.test_live_pi import captures, install_live_pi
from tests.test_workflow_evaluated_memo_incremental import _fresh

PROGRAM = """(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule trial) (export run)
  (defprompt draft (:fills) -> String "Remember the word amethyst.")
  (defworkflow run () -> String
    (parallel
      ((drafting (let* ((author (agent reviewer :model "gpt-6-luna" :effort "low")))
                     (provider-result author :prompt (draft) :timeout-sec 120))))
      drafting)))"""


@pytest.fixture
def completed(tmp_path, monkeypatch):
    install_live_pi(tmp_path, monkeypatch)
    (tmp_path / "providers.json").write_text('{"reviewer":"pi"}')
    (tmp_path / "trial.orc").write_text(PROGRAM)
    (tmp_path / ".orc-live-pi.json").write_text('{"terminal":"violet"}')
    result = cli(tmp_path, "run", "trial.orc", "--source-root", ".", "--max-retries", "0",
                 "--max-cost-usd", "0.01")
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    launch, = captures(tmp_path)
    return run, Path(launch["path"])


def committed_turn(rows):
    turn, = [row for row in rows if row["record"] == "committed" and row["effect_class"] == "agent_turn"]
    return turn


def test_checked_completion_binds_whole_file(completed):
    run, path = completed
    memo = run / "memo.jsonl"
    before = memo.read_bytes()
    proof = committed_turn(map(json.loads, before.splitlines()))["proof"]
    raw = path.read_bytes()
    assert proof["checkpoint"]["digest"] == "sha256:" + sha256(raw).hexdigest()
    assert proof["checkpoint"]["size"] == len(raw)
    assert proof["position"]["end_line"] == len(raw.splitlines())
    assert str(path) not in json.dumps(proof)
    path.unlink()
    assert cli(run.parents[2], "resume", run.name).returncode == 0
    assert memo.read_bytes() == before and len(captures(run.parents[2])) == 1


@pytest.mark.parametrize("change", [{"size": True}, {"size": 0}, {"digest": "unverified"},
                                    {"location": "path"}, {"extra": 1}, None])
def test_checkpoint_requires_exact_schema(completed, change):
    run, _ = completed
    rows = list(map(json.loads, (run / "memo.jsonl").read_bytes().splitlines()))
    proof = committed_turn(rows)["proof"]
    if change is None:
        proof["checkpoint"] = None
    else:
        proof["checkpoint"].update(change)
    forged = "".join(json.dumps(row) + "\n" for row in rows).encode()
    with pytest.raises(MemoError):
        _fresh(forged, site_classes(load_run_authority(run).program))
