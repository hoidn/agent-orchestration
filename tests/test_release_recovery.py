"""Exercise release recovery through the CLI on copies of frozen prior-build runs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import orchestrator
from tests.agent_session_shims import closed_path


FIXTURES = Path(__file__).parent / "fixtures" / "release_recovery"
SEED = "workflow:recovery::run / seed"
FINISH = "workflow:recovery::run / finish"


def _restore(tmp_path: Path, scenario: str) -> tuple[Path, Path]:
    fixture = FIXTURES / scenario
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES / "source", workspace)
    if scenario.startswith("2."):
        source = workspace / "recovery.orc"
        text = source.read_text(encoding="utf-8")
        source.write_text(text.replace('(:target-dsl "2.40")', f'(:target-dsl "{scenario}")'), encoding="utf-8")
    runs = workspace / ".orchestrate" / "runs"
    shutil.copytree(fixture / "runs", runs)
    shutil.copyfile(fixture / "dispatches.txt", workspace / "dispatches.txt")
    (run,) = runs.iterdir()
    return workspace, run


def _cli(workspace: Path, *args: str) -> subprocess.CompletedProcess[str]:
    guard_log = os.environ.get("ORC_TEST_PROVIDER_GUARD_LOG")
    env = {
        "PATH": closed_path(Path(guard_log).parent / "bin") if guard_log else closed_path(),
        "HOME": str(workspace.parent),
        "PYTHONPATH": str(Path(orchestrator.__file__).resolve().parents[1]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_CURRENT_TEST": os.environ.get("PYTEST_CURRENT_TEST", ""),
    }
    return subprocess.run(
        [sys.executable, "-m", "orchestrator", *args],
        cwd=workspace,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=20,
    )


def _snapshot(root: Path, *, ignore_workspace_locks: bool = False) -> dict[Path, tuple[bytes, int] | None]:
    locks = {root / ".orchestrate" / name for name in ("workspace.lock", "workspace.guard")}
    return {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns) if path.is_file() else None
        for path in root.rglob("*")
        if not ignore_workspace_locks or path not in locks
    }


def _read_report(workspace: Path, run: Path) -> dict:
    before = _snapshot(workspace)
    result = _cli(workspace, "report", "--run-id", run.name, "--format", "json")
    assert result.returncode == 0, result.stderr
    assert _snapshot(workspace) == before
    return json.loads(result.stdout)["run"]


@pytest.mark.parametrize("scenario", ["completed", "interrupted", "failed"])
def test_prior_release_run_can_be_read_and_resumed(tmp_path: Path, scenario: str) -> None:
    workspace, run = _restore(tmp_path, scenario)
    original_report = _read_report(workspace, run)
    assert original_report["run_id"] == run.name
    assert original_report["status"] == scenario
    if scenario == "failed":
        assert original_report["error"]["code"] == "command_exit_nonzero"

    dispatches = workspace / "dispatches.txt"
    memo = run / "memo.jsonl"
    original_run = _snapshot(run)
    original_dispatches = dispatches.read_text(encoding="utf-8")
    original_memo = memo.read_bytes()
    assert original_dispatches == "seed attempt-1\nfinish attempt-1\n"

    resumed = _cli(workspace, "resume", run.name, "--no-chat")
    assert resumed.returncode == 0, resumed.stderr
    assert json.loads(resumed.stdout) == 12
    if scenario == "completed":
        assert _snapshot(run) == original_run
        assert dispatches.read_text(encoding="utf-8") == original_dispatches
    else:
        assert dispatches.read_text(encoding="utf-8") == original_dispatches + "finish attempt-2\n"
        assert memo.read_bytes().startswith(original_memo)
        rows = [json.loads(line) for line in memo.read_bytes().splitlines()]
        commits = [row for row in rows if row["record"] == "committed"]
        assert [(row["identity"], row["attempt"]) for row in commits] == [(SEED, 1), (FINISH, 2)]
        assert commits[1]["depends_on"] == [SEED]
        assert (run / commits[0]["result_path"]).read_text(encoding="utf-8") == "7"

    final_report = _read_report(workspace, run)
    assert final_report["status"] == "completed"
    assert final_report["workflow_outputs"] == 12


@pytest.mark.parametrize("flags", [(), ("--accept-changes",)])
def test_changed_run_requires_explicit_migration_plan(tmp_path: Path, flags: tuple[str, ...]) -> None:
    workspace, run = _restore(tmp_path, "interrupted")
    source = workspace / "recovery.orc"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace("      finish)))", "      (+ finish 1))))"), encoding="utf-8")
    before = _snapshot(workspace, ignore_workspace_locks=True)

    refused = _cli(workspace, "resume", run.name, "--no-chat", *flags)

    assert refused.returncode == 2, refused.stderr
    assert "[resume_program_changed]" in refused.stderr
    assert "--accept-changes=" in refused.stderr
    assert _snapshot(workspace, ignore_workspace_locks=True) == before


@pytest.mark.parametrize("target", ["2.35", "2.36", "2.37", "2.38", "2.39"])
def test_retired_target_is_read_only(tmp_path: Path, target: str) -> None:
    workspace, run = _restore(tmp_path, target)
    report = _read_report(workspace, run)
    assert report["run_id"] == run.name
    assert report["status"] == "completed"
    assert report["workflow_outputs"] == 12
    before = _snapshot(workspace)
    commands = [
        ("resume", run.name),
        ("resume", run.name, "--accept-changes"),
        ("resume", run.name, "--accept-changes=plan-00000000-00000000-00000000-00000000"),
        ("invalidate", run.name, SEED),
        ("input", "answer", run.name, "missing-request", "--by", "fixture", "--value", "true"),
        ("input", "cancel", run.name, "missing-request", "--by", "fixture"),
        ("repl", "--run-id", run.name),
    ]
    for command in commands:
        refused = _cli(workspace, *command)
        assert refused.returncode == 2, (command, refused.stderr)
        assert "[run_target_retired]" in refused.stderr
        assert target in refused.stderr
        assert "v0.2.1" in refused.stderr
        assert _snapshot(workspace) == before
