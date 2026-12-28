"""Phase 3b T1 controls: read-only recorded histories and fresh edit acceptance checks.

Every test drives the public command line with local stand-ins on a closed PATH; no model is called. The
recorded run roots under `tests/fixtures/declaration_pre_change/` were written by the base before the
`declaration` digest changes (README there) and are never regenerated.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path

ROOT = Path(__file__).resolve().parents[1]
RECORDED = Path(__file__).parent / "fixtures" / "declaration_pre_change"


def _shim(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    path.chmod(0o700)


def _cli(root: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", *args], cwd=root, capture_output=True, text=True,
                          timeout=120, check=False,
                          env={**os.environ, **env, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"})


def _rows(run_root: Path) -> list[dict]:
    return [json.loads(line) for line in (run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()]


def _new_rows(run_root: Path, recorded: list[dict], record: str) -> list[dict]:
    rows = _rows(run_root)
    assert rows[:len(recorded)] == recorded
    return [row for row in rows[len(recorded):] if row["record"] == record]


@pytest.mark.parametrize("case", [
    "provider_committed", "agent_turns_committed", "agent_turn_pending", "phased_committed", "phased_pending",
])
def test_recorded_declarations_are_readable_but_cannot_resume(tmp_path, case):
    from tests.test_release_recovery import _snapshot

    source = RECORDED / case
    shutil.copytree(source, tmp_path, ignore=shutil.ignore_patterns("runs", "README.md"), dirs_exist_ok=True)
    shutil.copytree(source / "runs", tmp_path / ".orchestrate" / "runs")
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    for path in run_root.rglob("*"):
        if path.is_file():
            path.chmod(0o600)
    env = {"PATH": closed_path(tmp_path / "bin")}
    before = _snapshot(tmp_path)
    reported = _cli(tmp_path, env, "report", "--run-id", run_root.name, "--format", "json")
    assert reported.returncode == 0, reported.stderr
    assert json.loads(reported.stdout)["run"]["run_id"] == run_root.name
    for flags in ((), ("--accept-changes",)):
        result = _cli(tmp_path, env, "resume", run_root.name, *flags)
        assert result.returncode == 2 and "[run_target_retired]" in result.stderr, result.stderr
        assert "archive/last-2.40-b014f8486" in result.stderr
        assert _snapshot(tmp_path) == before


# Claim 4: the bare `--accept-changes` keeps its meaning. It accepts only unproven command attempts' changed files;
# never an edited program, never a committed step whose input changed, with or without an unproven attempt.

def _four_steps(root: Path, *, unproven: bool) -> None:
    """A completed four-step run, or one whose `s4` failed after writing its own script (an unproven attempt)."""
    from tests.test_workflow_evaluated_script_fix_retry import SELF_WRITE, fix, run_four, write_four_steps
    write_four_steps(root, {"s4": SELF_WRITE} if unproven else None)
    assert run_four(root).returncode == (1 if unproven else 0)
    if unproven:
        fix(root, "s4")


@pytest.mark.parametrize("unproven", [False, True], ids=["completed", "with_unproven_attempt"])
def test_bare_flag_never_accepts_an_edited_program(tmp_path: Path, unproven: bool) -> None:
    from tests.test_workflow_evaluated_script_fix_retry import refuses_without_writes
    _four_steps(tmp_path, unproven=unproven)
    source = tmp_path / "main.orc"
    source.write_text(source.read_text().replace('("python" "s2.py" a)', '("python" "s2.py" (+ a 1))'))

    refuses_without_writes(tmp_path, "resume_program_changed")
    refuses_without_writes(tmp_path, "resume_program_changed", "--accept-changes")


@pytest.mark.parametrize("unproven", [False, True], ids=["completed", "with_unproven_attempt"])
def test_bare_flag_never_accepts_a_committed_divergence(tmp_path: Path, unproven: bool) -> None:
    from tests.test_workflow_evaluated_script_fix_retry import IDENTITIES, refuses_without_writes
    _four_steps(tmp_path, unproven=unproven)
    (tmp_path / "s2.py").write_text((tmp_path / "s2.py").read_text() + "# a committed step's script changed\n")

    plain = refuses_without_writes(tmp_path, "effect_input_diverged")
    flagged = refuses_without_writes(tmp_path, "effect_input_diverged", "--accept-changes")

    assert IDENTITIES["s2"] in plain.stderr.splitlines()[0] and IDENTITIES["s2"] in flagged.stderr.splitlines()[0]


# Claim 9: cancelling commits refunds nothing. `report` sums every attempt of every row and the spend cap sums
# every attempt directory, also of attempts a C8 range cancelled.

def test_invalidated_provider_attempts_stay_counted_by_report_and_the_cap(tmp_path: Path) -> None:
    from tests.test_workflow_evaluated_report_usage import ONE_CALL, _report
    from tests.test_workflow_evaluated_spend_cap import BELOW_ONE_CALL, _calls, _capped, _run, _run_id
    from tests.test_workflow_evaluated_provider_usage import _orchestrator
    root = _capped(tmp_path)
    assert _run(root).returncode == 0 and _calls(root) == 2
    first = "workflow:main::run / first"
    assert _orchestrator(root, "invalidate", _run_id(root), first).returncode == 0

    cancelled = _report(root)
    assert {step["identity"]: step["status"] for step in cancelled["steps"]}[first] == "invalidated"
    assert (cancelled["run"]["usage"]["attempts"], cancelled["run"]["usage"]["cost_usd"]) == (2, pytest.approx(2 * ONE_CALL))
    capped = _orchestrator(root, "resume", _run_id(root), "--max-cost-usd", BELOW_ONE_CALL)
    assert capped.returncode == 1 and "[spend_cap_reached]" in capped.stderr and _calls(root) == 2

    resumed = _orchestrator(root, "resume", _run_id(root), "--max-cost-usd", "100")
    assert resumed.returncode == 0, resumed.stderr
    total = _report(root)["run"]["usage"]
    assert _calls(root) == 4 and (total["attempts"], total["cost_usd"]) == (4, pytest.approx(4 * ONE_CALL))
