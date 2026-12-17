"""A running call's attempt files grow while it runs and end with the bytes they held before the change (design V1).

CLI tests run with the stand-in kit (`tests/stand_in_kit.py`) on a closed PATH.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from orchestrator.exec.step_executor import StepExecutor
from orchestrator.providers.control import RunSignal
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli

LINES = b"item0: line one\nitem0: line two\n"


@pytest.fixture
def cleanup():
    kits = []
    yield kits.append
    for kit in kits:
        kill_call_processes(kit)
        for name in ("serial", "item0", "item1", "item2"):     # a command test's held commands
            kit.release(name)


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
    kit = build_kit(tmp_path, ("agy",), metered=metered, plain=not metered)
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
    kit = build_kit(tmp_path, ("agy",), metered=metered, plain=not metered)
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
    finish(start_cli(kit, *RUN, "--no-chat"))

    assert (kit.attempt_dir("item0") / "stderr.txt").read_bytes() == b"item0: stand-in failure\n"


def test_a_killed_attempt_keeps_its_partial_files_and_resume_commits_attempt_two(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy",))
    cleanup(kit)
    kit.plan({"item0": "lines"})
    process = start_cli(kit, *RUN, "--no-chat")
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


# Commands: a command `hold` that prints one line to each stream, starts a descendant that keeps its pipes, then
# waits for the kit's release of its name (`serial`, or its item's directory name inside the map).
HOLD = r'''import os, subprocess, sys, time
from pathlib import Path
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
name = "serial" if Path.cwd() == root else Path.cwd().name
kit = Path(os.environ["STAND_IN_KIT"])
release = kit / f"release-{name}"
child = subprocess.Popen([sys.executable, "-c", "import sys, time\nfrom pathlib import Path\n"
    "deadline = time.monotonic() + 60\n"
    "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline: time.sleep(0.05)", str(release)])
print(f"{name}: out", flush=True)
print(f"{name}: err {os.environ.get('OMP_AUTH_BROKER_TOKEN', '')}", file=sys.stderr, flush=True)
(kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
(kit / f"started-{name}").write_text(f"{os.getpid()} {child.pid}")
deadline = time.monotonic() + 60
while not release.exists() and time.monotonic() < deadline:
    time.sleep(0.05)
child.wait()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("1")
'''
SERIAL_COMMAND = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Item (dir String) (cli String))
  (defworkflow run ((task String) (items List[Item])) -> Int
    (command-result hold :argv ("python" HOLD) :returns Int)))
'''
MAP_COMMAND = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Item (dir String) (cli String))
  (defworkflow run ((task String) (items List[Item])) -> List[Int]
    (list/map-effect ((r items)) :max 8 :parallel 4 :workspace r.dir
      (command-result hold :argv ("python" HOLD) :returns Int))))
'''


def command_kit(root: Path, workflow: str, cleanup, script: str = HOLD):
    kit = build_kit(root, ("claude", "codex"))
    cleanup(kit)
    hold = kit.root / "hold.py"
    hold.write_text(script, encoding="utf-8")
    (kit.ws / "main.orc").write_text(workflow.replace("HOLD", json.dumps(str(hold))), encoding="utf-8")
    (kit.ws / "commands.json").write_text(json.dumps(
        {"hold": {"stable_command": ["python", str(hold)], "closure": []}}), encoding="utf-8")
    return kit


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def command_pids(kit, *names: str) -> list[int]:
    return [int(pid) for name in names for pid in (kit.control / f"started-{name}").read_text().split()]


def test_a_blocked_command_s_files_already_hold_what_it_printed(tmp_path: Path, cleanup) -> None:
    kit = command_kit(tmp_path, SERIAL_COMMAND, cleanup)
    process = start_cli(kit, *RUN)
    kit.wait_started("serial", process=process)
    attempt = kit.attempt_dir("serial")

    seen = (wait_for(attempt / "stdout.txt", b"serial: out\n", process),
            wait_for(attempt / "stderr.txt", b"serial: err \n", process))
    kit.release("serial")
    finish(process)

    assert seen == (b"serial: out\n", b"serial: err \n")


def test_a_finished_command_s_files_hold_exactly_what_it_printed(tmp_path: Path, cleanup) -> None:
    kit = command_kit(tmp_path, SERIAL_COMMAND, cleanup)
    kit.release("serial")
    process = start_cli(kit, *RUN)
    finish(process)
    attempt = kit.attempt_dir("serial")

    assert (process.returncode, (attempt / "stdout.txt").read_bytes(), (attempt / "stderr.txt").read_bytes()) == (
        0, b"serial: out\n", b"serial: err \n")


def test_a_command_s_stderr_with_a_redaction_token_is_written_redacted_at_the_end(tmp_path: Path, cleanup,
                                                                                    monkeypatch) -> None:
    monkeypatch.setenv("OMP_AUTH_BROKER_TOKEN", "tok-123")
    kit = command_kit(tmp_path, SERIAL_COMMAND, cleanup)
    process = start_cli(kit, *RUN)
    kit.wait_started("serial", process=process)
    attempt = kit.attempt_dir("serial")
    wait_for(attempt / "stdout.txt", b"serial: out\n", process)
    running = (attempt / "stderr.txt").exists()
    kit.release("serial")
    finish(process)

    assert (running, (attempt / "stderr.txt").read_bytes()) == (False, b"serial: err [redacted]\n")


# A command that exits at once and leaves a descendant: one that keeps the pipes and prints later, or one with its
# output redirected that writes a marker file later. A command that exits on its own leaves its descendants alone.
LEAVES_A_CHILD = r'''import os, subprocess, sys
from pathlib import Path
kit = Path(os.environ["STAND_IN_KIT"])
print("early", flush=True)
delay = (kit / "delay").read_text() if (kit / "delay").exists() else "0.5"
late = f"import sys, time; time.sleep({delay}); print('late', flush=True)"
marker = "import sys, time; from pathlib import Path; time.sleep(0.5); Path(sys.argv[1]).write_text('written')"
subprocess.Popen([sys.executable, "-c", late], stderr=subprocess.DEVNULL)     # holds stdout only
subprocess.Popen([sys.executable, "-c", marker, str(kit / "marker")], stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
(kit / "attempt-serial").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("1")
'''


@pytest.mark.parametrize("delay", ["0.5", "5.5"])      # 5.5 s: past the 5 s bound of a reader's join
def test_output_a_command_s_descendant_prints_after_the_command_exits_is_kept(tmp_path: Path, cleanup,
                                                                               delay: str) -> None:
    kit = command_kit(tmp_path, SERIAL_COMMAND, cleanup, LEAVES_A_CHILD)
    (kit.control / "delay").write_text(delay)
    process = start_cli(kit, *RUN)
    finish(process)

    assert (process.returncode, (kit.attempt_dir("serial") / "stdout.txt").read_bytes()) == (0, b"early\nlate\n")


def test_a_command_s_background_descendant_outlives_the_command(tmp_path: Path, cleanup) -> None:
    kit = command_kit(tmp_path, SERIAL_COMMAND, cleanup, LEAVES_A_CHILD)
    finish(start_cli(kit, *RUN))
    deadline = time.monotonic() + 10
    while not (kit.control / "marker").exists() and time.monotonic() < deadline:
        time.sleep(0.05)

    assert (kit.control / "marker").exists()


# A command whose leader exits at once while its descendant keeps both pipes until the kit releases it: the
# runtime is draining the pipes when the signal arrives.
DRAINED = r'''import os, subprocess, sys
from pathlib import Path
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
name = "serial" if Path.cwd() == root else Path.cwd().name
kit = Path(os.environ["STAND_IN_KIT"])
child = subprocess.Popen([sys.executable, "-c", "import sys, time\nfrom pathlib import Path\n"
    "deadline = time.monotonic() + 60\n"
    "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline: time.sleep(0.05)",
    str(kit / f"release-{name}")])
print(f"{name}: out", flush=True)
print(f"{name}: err {os.environ.get('OMP_AUTH_BROKER_TOKEN', '')}", file=sys.stderr, flush=True)
(kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("1")
(kit / f"started-{name}").write_text(f"{os.getpid()} {child.pid}")
'''


@pytest.mark.parametrize("where", ["serial", "map"])
def test_sigint_while_a_descendant_holds_an_exited_command_s_pipes_ends_it_and_closes_the_files(
        tmp_path: Path, cleanup, monkeypatch, where) -> None:
    monkeypatch.setenv("OMP_AUTH_BROKER_TOKEN", "tok-123")      # stderr.txt is written when the files close
    kit = command_kit(tmp_path, SERIAL_COMMAND if where == "serial" else MAP_COMMAND, cleanup, DRAINED)
    names = ("serial",) if where == "serial" else ("item0", "item1")
    process = start_cli(kit, *RUN)
    kit.wait_started(*names, process=process)
    leaders, descendants = (command_pids(kit, *names)[index::2] for index in (0, 1))
    deadline = time.monotonic() + 10
    while any(map(alive, leaders)) and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.3)

    process.send_signal(signal.SIGINT)
    finish(process, timeout=30)
    deadline = time.monotonic() + 5
    while any(map(alive, descendants)) and time.monotonic() < deadline:
        time.sleep(0.05)

    assert (process.returncode, [pid for pid in descendants if alive(pid)],
            [(kit.attempt_dir(name) / "stderr.txt").read_bytes() for name in names]) == (
        130, [], [f"{name}: err [redacted]\n".encode() for name in names])


def test_a_drain_that_outlasts_the_timeout_returns_124_and_ends_the_descendant(tmp_path: Path) -> None:
    script = ("import subprocess, sys\n"
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
              "print(child.pid, flush=True)\n")
    started = time.monotonic()

    result = StepExecutor(tmp_path).execute_command("drain", [sys.executable, "-c", script], timeout_sec=1)
    descendant = int(result.capture_result.output.split()[0])
    deadline = time.monotonic() + 5
    while alive(descendant) and time.monotonic() < deadline:
        time.sleep(0.05)

    assert (result.exit_code, time.monotonic() - started < 10, alive(descendant)) == (124, True, False)


def test_command_reaps_child_when_popen_wait_is_interrupted(tmp_path: Path, monkeypatch) -> None:
    command = [sys.executable, "-c", "import time; time.sleep(2)"]
    original_wait = subprocess.Popen.wait
    children = []

    def interrupt_first_wait(process, *args, **kwargs):
        if process.args != command:
            return original_wait(process, *args, **kwargs)
        assert not children, "cleanup retried the interrupted Popen.wait"
        children.append(process)
        raise RunSignal(signal.SIGINT)

    monkeypatch.setattr(subprocess.Popen, "wait", interrupt_first_wait)
    with pytest.raises(RunSignal) as caught:
        StepExecutor(tmp_path).execute_command("interrupted", command)

    assert caught.value.signum == signal.SIGINT
    child, = children
    with pytest.raises(ChildProcessError):
        os.waitpid(child.pid, 0)


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM], ids=lambda s: s.name)
@pytest.mark.parametrize("where", ["serial", "map"])
def test_a_signal_ends_a_blocked_command_and_its_descendant(tmp_path: Path, cleanup, where, signum) -> None:
    kit = command_kit(tmp_path, SERIAL_COMMAND if where == "serial" else MAP_COMMAND, cleanup)
    names = ("serial",) if where == "serial" else ("item0", "item1")
    process = start_cli(kit, *RUN)
    kit.wait_started(*names, process=process)
    pids = command_pids(kit, *names)

    process.send_signal(signum)
    finish(process, timeout=30)
    deadline = time.monotonic() + 5
    while any(map(alive, pids)) and time.monotonic() < deadline:
        time.sleep(0.05)

    assert (process.returncode, [pid for pid in pids if alive(pid)]) == (128 + signum, [])

# V2: console lines of provider output inside a parallel map carry their item's label.

def test_each_console_line_of_a_map_item_carries_its_label(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy", "agy"), plain=True)
    cleanup(kit)
    kit.plan({"item0": "lines", "item1": "lines"})
    kit.release("item0")
    kit.release("item1")
    process = start_cli(kit, *RUN)
    stdout, _ = process.communicate(timeout=120)
    item_lines = sorted(line for line in stdout.splitlines() if ": line " in line and "serial" not in line)

    assert item_lines == ["r[0] | item0: line one", "r[0] | item0: line two",
                          "r[1] | item1: line one", "r[1] | item1: line two"]


def test_a_serial_call_s_console_lines_are_unchanged(tmp_path: Path, cleanup) -> None:
    kit = build_kit(tmp_path, ("agy",), plain=True)
    cleanup(kit)
    kit.plan({"serial": "lines"})
    kit.release("serial")
    process = start_cli(kit, *RUN)
    stdout, _ = process.communicate(timeout=120)

    assert "\nserial: line one\nserial: line two\n" in "\n" + stdout
