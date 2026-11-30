"""A running call's attempt files grow while it runs and end with the bytes they held before the change (design V1).

Everything runs through the public command line with the stand-in kit (`tests/stand_in_kit.py`) on a closed PATH.
"""
from __future__ import annotations

import signal
import subprocess
import time
from pathlib import Path

import pytest

from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli

LINES = b"item0: line one\nitem0: line two\n"


@pytest.fixture
def cleanup():
    kits = []
    yield kits.append
    for kit in kits:
        kill_call_processes(kit)


def wait_for(path: Path, expected: bytes, process: subprocess.Popen, timeout: float = 30) -> bytes:
    """The bytes of `path` once they equal `expected`, or what it holds after `timeout` seconds."""
    deadline = time.monotonic() + timeout
    content = b""
    while time.monotonic() < deadline and process.poll() is None:
        content = path.read_bytes() if path.exists() else b""
        if content == expected:
            break
        time.sleep(0.05)
    return content


def finish(process: subprocess.Popen, timeout: float = 120) -> str:
    try:
        return process.communicate(timeout=timeout)[1]
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AssertionError(f"the run did not exit within {timeout} s") from None


MODES = [((), False), (("--quiet",), False), ((), True)]
MODE_IDS = ["streaming", "quiet", "metered"]


@pytest.mark.parametrize(("flags", "metered"), MODES, ids=MODE_IDS)
def test_a_blocked_call_s_stdout_already_holds_what_it_printed(tmp_path: Path, cleanup, flags, metered) -> None:
    kit = build_kit(tmp_path, ("agy",), metered=metered)
    cleanup(kit)
    kit.plan({"item0": "lines"})
    process = start_cli(kit, *RUN, *flags)
    kit.wait_started("item0", process=process)

    seen = wait_for(kit.attempt_dir("item0") / "stdout.txt", LINES, process)
    kit.release("item0")
    finish(process)

    assert seen == LINES


@pytest.mark.parametrize(("flags", "metered"), MODES, ids=MODE_IDS)
def test_a_finished_call_s_files_hold_exactly_what_it_printed(tmp_path: Path, cleanup, flags, metered) -> None:
    kit = build_kit(tmp_path, ("agy",), metered=metered)
    cleanup(kit)
    kit.plan({"item0": "lines"})
    kit.release("item0")
    finish(start_cli(kit, *RUN, *flags))
    attempt = kit.attempt_dir("item0")

    assert ((attempt / "stdout.txt").read_bytes(), (attempt / "stderr.txt").read_bytes()) == (LINES, b"")


def test_a_failed_call_s_stderr_holds_what_it_printed(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy",))
    cleanup(kit)
    kit.plan({"item0": "fail"})
    finish(start_cli(kit, *RUN))

    assert (kit.attempt_dir("item0") / "stderr.txt").read_bytes() == b"item0: stand-in failure\n"


def test_a_killed_attempt_keeps_its_partial_files_and_resume_commits_attempt_two(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy",))
    cleanup(kit)
    kit.plan({"item0": "lines"})
    process = start_cli(kit, *RUN)
    kit.wait_started("item0", process=process)
    first = kit.attempt_dir("item0")
    wait_for(first / "stdout.txt", LINES, process)
    process.send_signal(signal.SIGKILL)         # a crash: nothing of the run's cleanup runs
    finish(process)
    kill_call_processes(kit)
    kit.plan({})
    (run,) = kit.ws.glob(".orchestrate/runs/*")

    resumed = start_cli(kit, "resume", run.name)
    finish(resumed)

    assert ((first / "stdout.txt").read_bytes(), resumed.returncode, kit.attempt_dir("item0").name) == (
        LINES, 0, "attempt-2")
