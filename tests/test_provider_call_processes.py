"""A provider call's processes end with the call, on a timeout and when the run is interrupted or signalled; an
interrupt is reported as one (design P1, P3, E5). Everything runs through the public command line with the stand-in
kit; a call's processes are found by its result locator in `/proc/*/environ`."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import time

import pytest

from tests.stand_in_kit import (RUN, build_kit, call_processes, kill_call_processes, resume_args, resume_lines,
                                start_cli, wait_no_call_processes)

ALL_ITEMS = ("item0", "item1", "item2")


@pytest.fixture
def cleanup():
    kits = []
    yield kits.append
    for kit in kits:
        kill_call_processes(kit)


def finish(process: subprocess.Popen, timeout: float = 30) -> str:
    """The run's stderr once it has exited; fails (after killing it) when it does not exit within `timeout`."""
    try:
        return process.communicate(timeout=timeout)[1]
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AssertionError(f"the run did not exit within {timeout} s") from None


@pytest.mark.parametrize("flags", [(), ("--quiet",)], ids=["streaming", "quiet"])
def test_a_timeout_ends_a_call_whose_descendant_holds_its_pipes(tmp_path: Path, cleanup, flags) -> None:
    kit = build_kit(tmp_path, ("claude",), timeout_sec=2)
    cleanup(kit)
    kit.plan({"item0": "descendant"})
    started = time.monotonic()

    finish(start_cli(kit, *RUN, *flags), timeout=90)

    assert (time.monotonic() - started < 15, call_processes(kit)) == (True, [])


@pytest.mark.parametrize("metered", [False, True], ids=["plain", "metered"])
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP], ids=lambda s: s.name)
def test_a_signal_ends_every_call_of_a_map_and_resume_starts_attempt_two(tmp_path: Path, cleanup, signum,
                                                                         metered) -> None:
    kit = build_kit(tmp_path, metered=metered)
    cleanup(kit)
    kit.plan({name: "descendant" for name in ALL_ITEMS})
    process = start_cli(kit, *RUN)
    kit.wait_started(*ALL_ITEMS, process=process)

    process.send_signal(signum)
    stderr = finish(process)
    survivors = wait_no_call_processes(kit, timeout=5)
    kit.plan({})
    resumed = start_cli(kit, *resume_args(stderr))
    resumed_stderr = finish(resumed, timeout=120)

    assert (survivors, resumed.returncode, "attempt 2" in resumed_stderr) == ([], 0, True), resumed_stderr


@pytest.mark.parametrize("blocked", ["item1", "serial"], ids=["map", "serial"])
def test_ctrl_c_exits_130_with_one_resume_line_and_no_traceback(tmp_path: Path, cleanup, blocked) -> None:
    kit = build_kit(tmp_path)
    cleanup(kit)
    kit.plan({blocked: "block"})
    process = start_cli(kit, *RUN)
    kit.wait_started(blocked, process=process)

    process.send_signal(signal.SIGINT)
    stderr = finish(process)

    assert (process.returncode, "Traceback" in stderr, len(resume_lines(stderr))) == (130, False, 1), stderr


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP], ids=lambda s: s.name)
def test_a_terminating_signal_exits_128_plus_its_number_and_ends_the_serial_call(tmp_path: Path, cleanup,
                                                                                signum) -> None:
    kit = build_kit(tmp_path)
    cleanup(kit)
    kit.plan({"serial": "descendant"})
    process = start_cli(kit, *RUN)
    kit.wait_started("serial", process=process)

    process.send_signal(signum)
    stderr = finish(process)

    assert (process.returncode, wait_no_call_processes(kit, timeout=5)) == (128 + signum, []), stderr


@pytest.mark.parametrize("gap", [0.005, 0.05], ids=["5ms", "50ms"])
@pytest.mark.parametrize("where", ["map", "serial"])
def test_a_second_ctrl_c_still_ends_the_run_with_130_and_no_survivor(tmp_path: Path, cleanup, where, gap) -> None:
    kit = build_kit(tmp_path)
    cleanup(kit)
    names = ALL_ITEMS if where == "map" else ("serial",)
    kit.plan({name: "descendant" if where == "map" else "stubborn" for name in names})
    process = start_cli(kit, *RUN)
    kit.wait_started(*names, process=process)

    process.send_signal(signal.SIGINT)
    time.sleep(gap)
    process.send_signal(signal.SIGINT)
    stderr = finish(process)

    assert (process.returncode, wait_no_call_processes(kit, timeout=5), len(resume_lines(stderr)),
            "Traceback" in stderr) == (130, [], 1, False), stderr


def test_ctrl_c_in_a_serial_call_is_resumed_as_attempt_two(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, metered=True)
    cleanup(kit)
    kit.plan({"serial": "descendant"})
    process = start_cli(kit, *RUN)
    kit.wait_started("serial", process=process)
    process.send_signal(signal.SIGINT)
    stderr = finish(process)
    survivors = wait_no_call_processes(kit, timeout=5)
    kit.plan({})

    resumed = start_cli(kit, *resume_args(stderr))
    resumed_stderr = finish(resumed, timeout=120)

    assert (survivors, resumed.returncode, "attempt 2" in resumed_stderr) == ([], 0, True), resumed_stderr


def test_a_quiet_argv_call_does_not_read_the_orchestrators_stdin(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy",))
    cleanup(kit)
    read_end, write_end = os.pipe()     # an open stdin that never ends, like `sleep 20 | orchestrator run ...`
    try:
        process = start_cli(kit, *RUN, "--quiet", stdin=read_end)
        os.close(read_end)
        finish(process)
    finally:
        os.close(write_end)

    assert process.returncode == 0


@pytest.mark.parametrize("flags", [(), ("--quiet",)], ids=["streaming", "quiet"])
def test_a_call_stores_what_it_printed_with_or_without_quiet(tmp_path: Path, cleanup, flags) -> None:
    kit = build_kit(tmp_path, ("agy",))
    cleanup(kit)
    kit.plan({"item0": "lines"})
    kit.release("item0")
    finish(start_cli(kit, *RUN, *flags))

    (stored,) = [path.read_bytes() for path in kit.ws.glob(".orchestrate/runs/*/effects/*/attempt-1/stdout.txt")
                 if b"item0" in path.read_bytes()]

    assert stored == b"item0: line one\nitem0: line two\n"
