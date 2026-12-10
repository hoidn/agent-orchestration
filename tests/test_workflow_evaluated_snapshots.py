"""`run --snapshots DIR` and `resume --snapshots DIR`: a copy of the workspace before each provider attempt
(design run_fork_and_tune, S1 to S5), on the stand-ins of `tests/fork_tune_kit.py`."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from tests import fork_tune_kit
from tests.fork_tune_kit import SITE, build

# `orchestrator run` with a fixed run id (the command line draws one), so two runs can be compared byte for byte.
FIXED_ID_RUN = (
    "import sys\n"
    "from orchestrator.cli.main import create_parser\n"
    "from orchestrator.cli.defaults import apply_manifest_defaults\n"
    "from orchestrator.cli.commands.run import run_workflow\n"
    "args = create_parser().parse_args(sys.argv[2:])\n"
    "apply_manifest_defaults(args)\n"
    "sys.exit(run_workflow(args, run_id=sys.argv[1]).exit_code)\n")


CLOCKED = {"memo.jsonl", "run.json", "state.json"}     # the run root's files that hold clock readings


def _journal(workspace: Path) -> bytes:
    (memo,) = workspace.glob(".orchestrate/runs/*/memo.jsonl")
    return memo.read_bytes()


def _index(snapshots: Path) -> list[dict]:
    (index,) = snapshots.glob("*/index.jsonl")
    return [json.loads(line) for line in index.read_text().splitlines()]


def test_snapshots_precede_each_provider_attempt(tmp_path):
    kit = build(tmp_path / "k")
    snapshots = tmp_path / "snaps"
    result = kit.run("--snapshots", str(snapshots))
    assert result.returncode == 0, result.stderr
    rows = _index(snapshots)
    assert [(row["seq"], row["identity"]) for row in rows] == [
        (0, None), (1, SITE.format("plan")), (2, SITE.format("change")), (3, SITE.format("docs"))]
    journal = _journal(kit.ws)
    assert all(hashlib.sha256(journal[:row["journal_bytes"]]).hexdigest() == row["journal_sha256"] for row in rows)
    (run_dir,) = snapshots.iterdir()
    before_change, before_docs = run_dir / "2", run_dir / "3"
    assert ((before_change / "plan.md").exists(), (before_change / "src/app.txt").read_text(),
            (before_docs / "src/app.txt").read_text(), (before_change / ".orchestrate" / "runs").exists(),
            (before_change / "pipe.orc").read_text() == (kit.ws / "pipe.orc").read_text()) == (
        True, "todo\n", "correct\n", False, True)


def test_a_snapshot_root_inside_the_workspace_is_refused_before_any_run_state(tmp_path):
    kit = build(tmp_path / "k")
    result = kit.run("--snapshots", str(kit.ws / "snaps"))
    assert (result.returncode, "snapshot_root_inside_workspace" in result.stderr, kit.run_ids()) == (2, True, [])


def test_a_failed_copy_stops_before_the_attempt_and_resume_continues(tmp_path):
    kit = build(tmp_path / "k")
    (tmp_path / "file").write_text("")
    stopped = kit.run("--snapshots", str(tmp_path / "file" / "snaps"))
    (run_id,) = kit.run_ids()
    assert (stopped.returncode, "[snapshot_failed]" in stopped.stderr, _journal(kit.ws), kit.calls()) == (
        1, True, b"", []), stopped.stderr
    resumed = kit.orc("resume", run_id, "--no-chat", "--snapshots", str(tmp_path / "snaps"))
    assert (resumed.returncode, len(_index(tmp_path / "snaps")), len(kit.calls())) == (0, 4, 3), resumed.stderr


# The `change` launch exits non-zero once: with `--max-retries` the run tries it again as the effect's next attempt.
FAIL_ONCE = '''if role == "change" and not (kit / "failed-once").exists():
    (kit / "failed-once").write_text("")
    sys.exit(1)
if flaw != "nothing":'''


def test_a_retry_inside_the_run_takes_no_second_snapshot(tmp_path):
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw != "nothing":', FAIL_ONCE)
    result = kit.run("--snapshots", str(tmp_path / "snaps"), "--max-retries", "1", "--retry-delay", "1")
    assert (result.returncode, [call["role"] for call in kit.calls()],
            [row["identity"] for row in _index(tmp_path / "snaps")]) == (
        0, ["plan", "change", "change", "docs"],
        [None, SITE.format("plan"), SITE.format("change"), SITE.format("docs")]), result.stderr


# Clock readings two runs cannot share; `memo_offset` is the journal's length, which varies with the digits of the
# journal's own `time` readings.
CLOCK = {"time", "duration_ms", "memo_offset"}


def _unclocked(value):
    """`value` without the clock readings two runs cannot share: `CLOCK` and the keys ending in `_at`."""
    if isinstance(value, dict):
        return {key: _unclocked(item) for key, item in value.items() if key not in CLOCK and not key.endswith("_at")}
    return [_unclocked(item) for item in value] if isinstance(value, list) else value


def _fixed_run(kit, run_id: str, *extra: str) -> dict[str, bytes]:
    """Run the kit's pipeline under `run_id`; every file of the workspace afterwards, the run root's JSON files
    without their clock readings."""
    result = subprocess.run([sys.executable, "-B", "-c", FIXED_ID_RUN, run_id, "run", "pipe.orc", "--no-chat", *extra],
                            cwd=kit.ws, env=kit.env(), capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr
    files = {path.relative_to(kit.ws).as_posix(): path.read_bytes() for path in kit.ws.rglob("*") if path.is_file()}
    for name in [name for name in files if name in CLOCKED or name.rsplit("/", 1)[-1] in CLOCKED]:
        rows = [_unclocked(json.loads(line)) for line in files[name].splitlines()]
        files[name] = json.dumps(rows).encode()
    return files


def test_a_run_without_the_flag_writes_the_same_journal(tmp_path):
    """The same stand-in run, at the same path and run id, with and without the flag: every file of the workspace,
    the run root's journal, program, header, views and attempt files included, is the same."""
    without = _fixed_run(build(tmp_path / "k"), "20261209T000000Z-fixedd")
    shutil.rmtree(tmp_path / "k")
    flagged = _fixed_run(build(tmp_path / "k"), "20261209T000000Z-fixedd", "--snapshots", str(tmp_path / "snaps"))
    assert len(_index(tmp_path / "snaps")) == 4
    assert sorted(without) == sorted(flagged)
    assert [name for name in without if without[name] != flagged[name]] == []


def test_the_kit_runs_the_pipeline_to_done_on_the_parent_setting(tmp_path):
    kit = build(tmp_path / "k")
    result = kit.run()
    assert (result.returncode, fork_tune_kit.outcome(result, kit.ws),
            [(call["role"], call["model"]) for call in kit.calls()]) == (
        0, "DONE", [(role, fork_tune_kit.PARENT_MODEL) for role in ("plan", "change", "docs")]), result.stderr


def test_no_snapshot_is_taken_while_another_attempt_is_pending(tmp_path):
    """A parallel map's second item starts while the first is pending: the workspace is then being written, so it
    gets no snapshot (S1)."""
    kit = build(tmp_path / "k", fork_tune_kit.PARALLEL)
    snapshots = tmp_path / "snaps"
    assert kit.run("--snapshots", str(snapshots)).returncode == 0
    item = SITE.format("change / body / par-map:part[{}] / #1")
    records = [(row["record"], row.get("identity")) for row in map(json.loads, _journal(kit.ws).splitlines())]
    assert records.index(("started", item.format(1))) < records.index(("committed", item.format(0)))
    assert [row["identity"] for row in _index(snapshots)] == [
        None, SITE.format("plan"), item.format(0), SITE.format("docs")]
