"""A provider call's processes end with the call, on a timeout and when the run is interrupted or signalled; an
interrupt is reported as one (design P1, P3, E5). Everything runs through the public command line with the stand-in
kit; a call's processes are found by its result locator in `/proc/*/environ`."""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import time

import pytest

from orchestrator.cli.main import main
from tests.agent_session_shims import closed_path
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
    kit = build_kit(tmp_path, metered=metered, plain=not metered)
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
    process = start_cli(kit, *RUN, "--no-chat")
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
    process = start_cli(kit, *RUN, "--no-chat")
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
    process = start_cli(kit, *RUN, "--no-chat")
    kit.wait_started(*names, process=process)

    process.send_signal(signal.SIGINT)
    time.sleep(gap)
    process.send_signal(signal.SIGINT)
    stderr = finish(process)

    assert (process.returncode, wait_no_call_processes(kit, timeout=5), len(resume_lines(stderr)),
            "Traceback" in stderr) == (130, [], 1, False), stderr


@pytest.mark.parametrize("gap", [0.005, 0.02], ids=["5ms", "20ms"])
@pytest.mark.parametrize("where", ["map", "serial"])
def test_a_third_ctrl_c_kills_every_call_before_the_process_exits(tmp_path: Path, cleanup, where, gap) -> None:
    kit = build_kit(tmp_path)
    cleanup(kit)
    names = ALL_ITEMS if where == "map" else ("serial",)
    kit.plan({name: "stubborn" for name in names})
    process = start_cli(kit, *RUN, "--no-chat")
    kit.wait_started(*names, process=process)

    for _ in range(3):
        process.send_signal(signal.SIGINT)
        time.sleep(gap)
    finish(process)

    assert (process.returncode, wait_no_call_processes(kit, timeout=2)) == (130, [])


COMMAND_MAP = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Item (dir String) (cli String))
  (defworkflow run ((task String) (items List[Item])) -> List[Int]
    (list/map-effect ((r items)) :max 8 :parallel 4 :workspace r.dir
      (command-result hold :argv ("python" HOLD) :returns Int))))
'''
HOLD = '''import os, time
from pathlib import Path
Path(os.environ["STAND_IN_KIT"], "started-" + Path.cwd().name).write_text(str(os.getpid()))
time.sleep(60)
'''


def test_a_third_signal_ends_a_map_of_blocked_commands_at_once(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("claude", "codex"))
    cleanup(kit)
    hold = kit.root / "hold.py"
    hold.write_text(HOLD, encoding="utf-8")
    (kit.ws / "main.orc").write_text(COMMAND_MAP.replace("HOLD", json.dumps(str(hold))), encoding="utf-8")
    (kit.ws / "commands.json").write_text(json.dumps(
        {"hold": {"stable_command": ["python", str(hold)], "closure": []}}), encoding="utf-8")
    process = start_cli(kit, *RUN)
    kit.wait_started("item0", "item1", process=process)

    for _ in range(3):              # to the orchestrator only; the registry ends the commands
        process.send_signal(signal.SIGTERM)
        time.sleep(1)
    finish(process, timeout=10)

    assert process.returncode == 128 + signal.SIGTERM


def _dispositions() -> list:
    return [signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)]


@pytest.mark.parametrize("ending", ["completed", "interrupted"])
def test_an_in_process_main_restores_the_signals_and_the_next_run_is_not_cancelled(tmp_path: Path, cleanup,
                                                                                    monkeypatch, ending) -> None:
    kit = build_kit(tmp_path, ("claude",))
    cleanup(kit)
    monkeypatch.chdir(kit.ws)
    monkeypatch.setenv("PATH", closed_path(kit.bin))
    monkeypatch.setenv("STAND_IN_KIT", str(kit.control))
    kit.plan({"serial": "ok" if ending == "completed" else "interrupt"})
    before = _dispositions()

    first = main([*RUN, "--no-chat"])
    after = _dispositions()
    kit.plan({})
    second = main(list(RUN))

    assert (first, after == before, second) == (0 if ending == "completed" else 130, True, 0)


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
    finish(start_cli(kit, *RUN, "--no-chat", *flags))

    (stored,) = [path.read_bytes() for path in kit.ws.glob(".orchestrate/runs/*/effects/*/attempt-1/stdout.txt")
                 if b"item0" in path.read_bytes()]

    assert stored == b"item0: line one\nitem0: line two\n"


# The same process rules on the default, where the calls of `claude` and `agy` keep their input open.

@pytest.mark.parametrize(("name", "signum"), [("item0", signal.SIGTERM), ("item2", signal.SIGINT),
                                              ("serial", signal.SIGINT)], ids=["map-claude", "map-agy", "serial"])
def test_a_signal_ends_an_open_input_call_and_a_default_resume_commits_attempt_two(tmp_path: Path, cleanup, name,
                                                                                  signum) -> None:
    kit = build_kit(tmp_path)
    cleanup(kit)
    kit.plan({name: "converse_block"})
    process = start_cli(kit, *RUN)
    kit.wait_started(name, process=process)
    opened = (kit.attempt_dir(name) / "messages").is_dir()

    process.send_signal(signum)
    stderr = finish(process)
    survivors = wait_no_call_processes(kit, timeout=5)
    kit.plan({})
    kit.forget_starts()
    resumed = start_cli(kit, *resume_args(stderr))
    resumed_stderr = finish(resumed, timeout=120)

    assert (opened, process.returncode, "Traceback" in stderr, len(resume_lines(stderr)), survivors) == (
        True, 128 + signum, False, 1, []), stderr
    assert (resumed.returncode, "attempt 2" in resumed_stderr) == (0, True), resumed_stderr


@pytest.mark.parametrize("name", ["item0", "serial"], ids=["map", "serial"])
def test_a_default_run_killed_by_sigkill_resumes_attempt_two(tmp_path: Path, cleanup, name) -> None:
    """A crash: nothing of the run's cleanup runs; once the calls it left are ended, a default `resume` reruns the
    call with its input open again."""
    kit = build_kit(tmp_path)
    cleanup(kit)
    kit.plan({name: "converse_block"})
    process = start_cli(kit, *RUN)
    kit.wait_started(name, process=process)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    process.send_signal(signal.SIGKILL)
    finish(process)
    kill_call_processes(kit)
    kit.plan({})
    kit.forget_starts()

    resumed = start_cli(kit, "resume", run_root.name)
    resumed_stderr = finish(resumed, timeout=120)

    assert (resumed.returncode, "attempt 2" in resumed_stderr, (kit.attempt_dir(name) / "messages").is_dir()) == (
        0, True, True), resumed_stderr
