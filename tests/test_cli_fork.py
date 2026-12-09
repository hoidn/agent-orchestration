"""`orchestrator fork`: a copy of a finished run continued from one provider site with one setting changed, in the
workspace as it was before that site, at the parent's path (design run_fork_and_tune, F1 to F4), on the stand-ins
of `tests/fork_tune_kit.py`."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.fork_tune_kit import PARENT_MODEL, SITE, build, outcome, tree_digest

CHEAP = "claude-haiku-5-5"
CHANGE = SITE.format("change")

if shutil.which("bwrap") is None or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"]).returncode:
    pytest.skip("a fork needs bubblewrap: `bwrap --dev-bind / / true` fails here", allow_module_level=True)


def _parent(tmp_path: Path):
    """A finished parent run with snapshots; the cheap model writes nothing at `change`."""
    kit = build(tmp_path / "k")
    kit.flaws({CHEAP: {"change": "nothing"}})
    snapshots = tmp_path / "snaps"
    result = kit.run("--snapshots", str(snapshots))
    assert (result.returncode, outcome(result, kit.ws)) == (0, "DONE"), result.stderr
    (run_id,) = kit.run_ids()
    return kit, snapshots, run_id


def _edited(source: str, site: str, model: str) -> str:
    """`source` with the model literal of the call form bound to `site` replaced."""
    head, tail = source.split(f"({site} (provider-result", 1)
    return head + f"({site} (provider-result" + tail.replace(f'"{PARENT_MODEL}"', f'"{model}"', 1)


def _accept_in_place(kit, run_id: str):
    """Edit the parent's source and accept the plan over the finished workspace, as `resume --accept-changes`."""
    from orchestrator.workflow.evaluated.rebase import plan_resume

    (kit.ws / "pipe.orc").write_text(_edited((kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    token = plan_resume(kit.ws / ".orchestrate" / "runs" / run_id, kit.ws).token
    return kit.orc("resume", run_id, f"--accept-changes={token}", "--no-chat")


def test_a_fork_gives_the_fresh_runs_verdict_where_accepting_in_place_does_not(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(snapshots),
                   "--into", str(tmp_path / "fork"))
    forked = outcome(fork, tmp_path / "fork" / "workspace")

    fresh_kit = build(tmp_path / "fresh")
    fresh_kit.flaws({CHEAP: {"change": "nothing"}})
    (fresh_kit.ws / "pipe.orc").write_text(_edited((fresh_kit.ws / "pipe.orc").read_text(), "change", CHEAP))
    fresh = fresh_kit.run()

    in_place = _accept_in_place(kit, run_id)
    assert (fork.returncode, fresh.returncode, in_place.returncode) == (0, 0, 0), (fork.stderr, in_place.stderr)
    assert {"accepted in place": outcome(in_place, kit.ws), "fork": forked, "fresh run": outcome(fresh, fresh_kit.ws)} == {
        "accepted in place": "DONE", "fork": "FAILED", "fresh run": "FAILED"}


def test_the_parent_is_unchanged_and_the_fork_ran_at_its_path(tmp_path):
    kit, snapshots, run_id = _parent(tmp_path)
    before = (tree_digest(kit.ws), tree_digest(snapshots))
    parent_calls = len(kit.calls())
    fork = kit.orc("fork", run_id, "--at", CHANGE, "--model", CHEAP, "--snapshots", str(snapshots),
                   "--into", str(tmp_path / "fork"))
    assert fork.returncode == 0, fork.stderr
    assert (tree_digest(kit.ws), tree_digest(snapshots)) == before
    assert [(call["role"], call["model"], call["cwd"]) for call in kit.calls()[parent_calls:]] == [
        ("change", CHEAP, str(kit.ws)), ("docs", PARENT_MODEL, str(kit.ws))]
    assert (tmp_path / "fork" / "workspace" / ".orchestrate" / "runs" / run_id / "memo.jsonl").exists()
