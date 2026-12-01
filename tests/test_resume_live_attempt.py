"""`resume` does not start an attempt beside a live one (design P2). The run is ended by SIGKILL, which it cannot
handle, while stand-in calls are blocked; their processes survive it and carry the attempt's result locator.
Everything runs through the public command line with the stand-in kit; the test kills only pids its run started."""
from __future__ import annotations

from pathlib import Path
import signal
import subprocess
import time

import json

import pytest

from orchestrator.workflow.evaluated import attempt_processes
from tests.stand_in_kit import RUN, Kit, build_kit, call_processes, kill_call_processes, kill_processes_under, start_cli

CODE = "[resume_attempt_process_alive]"
ITEMS = ("item0", "item1", "item2")


@pytest.fixture
def cleanup():
    kits = []
    yield kits.append
    for kit in kits:
        kill_call_processes(kit)


def finish(process: subprocess.Popen, timeout: float = 120) -> tuple[int, str]:
    try:
        stderr = process.communicate(timeout=timeout)[1]
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AssertionError(f"the process did not exit within {timeout} s") from None
    return process.returncode, stderr


def killed_run(tmp_path: Path, cleanup, modes: dict[str, str]):
    """The kit, its run root and the leader pids, after SIGKILL of a run whose `modes` calls were blocked, once
    every other item's call has ended (so nothing but the blocked calls writes afterwards)."""
    kit = build_kit(tmp_path)
    cleanup(kit)
    kit.plan(modes)
    process = start_cli(kit, *RUN, "--no-chat")
    names = tuple(dict.fromkeys((*ITEMS, *modes)))
    kit.wait_started(*names, process=process)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=30)
    (run_root,) = (kit.ws / ".orchestrate" / "runs").iterdir()
    pids = {name: int((kit.control / f"started-{name}").read_text()) for name in names}
    deadline = time.monotonic() + 30
    while any(running(pid) for name, pid in pids.items() if name not in modes):
        assert time.monotonic() < deadline, "an unblocked call did not end"
        time.sleep(0.05)
    leaders = [pids[name] for name in modes]
    kit.plan({})
    return kit, run_root, leaders


def running(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def resume(kit: Kit, run_root: Path) -> tuple[int, str]:
    return finish(start_cli(kit, "resume", run_root.name))


def tree(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def test_resume_beside_a_surviving_call_refuses_with_exit_2(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "descendant"})

    status, stderr = resume(kit, run_root)

    assert (status, CODE in stderr) == (2, True), stderr


def test_the_refusal_names_the_leader_and_its_descendant_in_a_kill_command(tmp_path: Path, cleanup) -> None:
    kit, run_root, (leader,) = killed_run(tmp_path, cleanup, {"item0": "descendant"})
    survivors = call_processes(kit)

    _, stderr = resume(kit, run_root)

    kill_line = next(line for line in stderr.splitlines() if " && kill " in line)
    assert (leader in survivors, sorted(map(int, kill_line.split(" && kill ")[1].split()))) == (True, sorted(survivors))


def test_the_refusal_prints_the_resume_command_after_the_kill_command(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "descendant"})

    _, stderr = resume(kit, run_root)

    lines = stderr.splitlines()
    after_kill = next(index for index, line in enumerate(lines) if " && kill " in line) + 1
    assert lines[after_kill].endswith(f" resume {run_root.name}"), stderr


def test_the_refusal_leaves_the_memo_and_the_effects_tree_unchanged(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "descendant"})
    before = (tree(run_root / "effects"), (run_root / "memo.jsonl").read_bytes())

    resume(kit, run_root)

    assert (tree(run_root / "effects"), (run_root / "memo.jsonl").read_bytes()) == before


def test_resume_proceeds_once_the_survivors_are_killed_and_attempt_two_commits(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "descendant"})
    resume(kit, run_root)
    assert kill_processes_under(kit.ws) == []

    status, stderr = resume(kit, run_root)

    assert (status, "commit  " in stderr and "attempt 2" in stderr) == (0, True), stderr


def test_a_pending_attempt_whose_processes_ended_resumes_as_today(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "block"})
    assert kill_processes_under(kit.ws) == []

    status, stderr = resume(kit, run_root)

    assert (status, CODE in stderr) == (0, False), stderr


def test_two_surviving_items_of_a_map_refuse_once_naming_both(tmp_path: Path, cleanup) -> None:
    kit, run_root, leaders = killed_run(tmp_path, cleanup, {"item0": "descendant", "item1": "descendant"})

    _, stderr = resume(kit, run_root)

    assert (stderr.count(CODE), all(str(pid) in stderr for pid in leaders),
            ["par-map:r[0]" in stderr, "par-map:r[1]" in stderr]) == (1, True, [True, True]), stderr


def test_the_scan_cannot_rule_out_a_process_where_environments_are_unreadable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(attempt_processes, "_PROC", tmp_path)

    assert attempt_processes.attempt_processes("run", ["effects/x/attempt-1"]) is None


def test_accepting_a_plan_beside_a_surviving_call_refuses_before_the_plan_is_written(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"item0": "descendant"})
    source = kit.ws / "main.orc"
    source.write_text(source.read_text().replace(':prompt prompts.serial :inputs (task reports)\n        :model "stand-in"',
                                                 ':prompt prompts.serial :inputs (task reports)\n        :model "edited"'))
    _, planned = resume(kit, run_root)
    (token,) = {word.split("=", 1)[1] for word in planned.split() if word.startswith("--accept-changes=")}
    memo = (run_root / "memo.jsonl").read_bytes()

    status, stderr = finish(start_cli(kit, "resume", run_root.name, f"--accept-changes={token}"))

    assert (status, CODE in stderr, (run_root / "memo.jsonl").read_bytes() == memo) == (2, True, True), stderr


def first_commit(run_root: Path) -> str:
    rows = [json.loads(line) for line in (run_root / "memo.jsonl").read_text().splitlines()]
    return next(row["identity"] for row in rows if row["record"] == "committed")


def invalidate(kit: Kit, run_root: Path, identity: str) -> tuple[int, str]:
    return finish(start_cli(kit, "invalidate", run_root.name, identity))


def test_invalidate_beside_a_surviving_call_it_would_retire_refuses_and_writes_nothing(tmp_path: Path,
                                                                                       cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"serial": "descendant"})
    before = tree(run_root)

    status, stderr = invalidate(kit, run_root, first_commit(run_root))

    assert (status, CODE in stderr, tree(run_root) == before) == (2, True, True), stderr


def test_the_invalidate_refusal_prints_the_same_invalidate_command_after_the_kill_command(tmp_path: Path,
                                                                                          cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"serial": "descendant"})

    _, stderr = invalidate(kit, run_root, first_commit(run_root))

    lines = stderr.splitlines()
    after_kill = next(index for index, line in enumerate(lines) if " && kill " in line) + 1
    assert f" invalidate {run_root.name} " in lines[after_kill], stderr


def test_invalidate_succeeds_once_the_survivor_is_killed(tmp_path: Path, cleanup) -> None:
    kit, run_root, _ = killed_run(tmp_path, cleanup, {"serial": "descendant"})
    invalidate(kit, run_root, first_commit(run_root))
    assert kill_processes_under(kit.ws) == []

    status, stderr = invalidate(kit, run_root, first_commit(run_root))

    assert status == 0, stderr
