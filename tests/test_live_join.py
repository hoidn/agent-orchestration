"""Terminal navigation and managed input through the public writer and dashboard."""

from contextlib import contextmanager
import ctypes
import html
import json
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import termios
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from orchestrator.cli.commands import join
from orchestrator.dashboard.commands import chat_state
from orchestrator.run_lock import run_writer_active
from orchestrator.workflow.evaluated import live_control
from orchestrator.workflow.evaluated.live_interaction import LiveMemo
from orchestrator.workflow.evaluated.live_sessions import Node, project, resolve
from orchestrator.workflow.evaluated.memo_reducer import JournalEntry
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests import test_dashboard_terminal as terminals
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import RUN, build_kit, kill_call_processes
from tests.test_dashboard_terminal import Pty, _calls, _refusal, _request, _spawn
from tests.test_dashboard_write_path import _fields, _post, request, serving
from tests.test_live_cli import (
    ARGS, DIRECT, LEAD, WORK, answer, finished, full_report, launch, poll, question,
    replay, rows, run_dir as _run_dir, send, setup, wait, worker,
)
from tests.test_live_codex import requests
from tests.test_live_pi import captures
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.test_workflow_evaluated_observer_cli import cli, command, environment

tmux_stand_in = terminals.tmux_stand_in


def has_granted_converse(output):
    lines = output.splitlines()
    return lines and lines[-1] == b"> " and b"converse TEXT" in lines[:-1]


def run_dir(root):
    run = _run_dir(root)
    wait((run / "run.json").is_file)
    return run


@contextmanager
def joined(root, run, selection=None, *, pause_refresh=False, pause_output=False, drop_response=False):
    args = ["join", run.name, "--state-dir", str(run.parent)]
    if selection is not None:
        args.extend(["--select", selection])
    argv = command(root, *args)
    if pause_refresh or pause_output or drop_response:
        # Pause the actual CLI at the requested capture or output boundary.
        argv = [sys.executable, "-c", """
from pathlib import Path
import json
from tests.test_live_cli import wait
from orchestrator.cli.commands import join
from orchestrator.cli.main import entry
from orchestrator.workflow.evaluated import live_control

exchange = live_control._exchange
def checked_exchange(files, **message):
    command = message.get("command", {})
    marker = Path("drop-response")
    mode = marker.read_text() if marker.exists() else None
    if command.get("action") == "converse" and mode in {"before", "after"}:
        Path("dropped-command.json").write_text(json.dumps(command))
        if mode == "before":
            Path("response-lost-before-writer").touch()
            raise ValueError("incomplete live control frame")
        exchange(files, **message)
        Path("response-lost-after-writer").touch()
        raise ValueError("incomplete live control frame")
    if command.get("request") == mode:
        Path("stale-sent").touch()
        raise ValueError("incomplete live control frame")
    return exchange(files, **message)
if Path("drop-response").exists():
    live_control._exchange = checked_exchange

inspect = join._inspection
def paused(*args, **kwargs):
    if Path("pause-refresh").exists():
        Path("refresh-started").touch()
        wait(Path("release-refresh").is_file)
    return inspect(*args, **kwargs)
join._inspection = paused
display = join._print
def paused_output(message):
    marker = Path("pause-output")
    if marker.exists() and "Predecessor" in message and marker.read_text() not in message:
        Path("output-started").touch()
        wait(Path("release-output").is_file)
    display(message)
join._print = paused_output
entry()
""", *args]
    operator = Pty(argv, cwd=root, env=environment(root))
    try:
        yield operator
    finally:
        operator.kill()


def test_terminal_only(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    result = cli(tmp_path, *ARGS)
    assert result.returncode == 0, result.stderr
    run = run_dir(tmp_path)
    before = _tree_bytes(run)
    assert cli(tmp_path, "join", run.name).returncode == 2
    with joined(tmp_path, run, "missing") as refused:
        assert refused.finish() == 2
    with joined(tmp_path, run) as operator:
        selection = next(n.key for n in project(run).nodes if n.kind == "attempt")
        operator.wait_for(selection.encode())
        operator.write(b"list\nselect " + selection.encode() + b"\nexchange\nquit\n")
        assert operator.finish() == 0
        assert b"Exchange verified" in operator.output
    assert _tree_bytes(run) == before


@contextmanager
def launching(root, *args, launcher=None, **extra):
    # Adopt the detached executor so this test can check its exit and reap it.
    libc = ctypes.CDLL(None)
    prior = ctypes.c_int()
    assert libc.prctl(37, ctypes.byref(prior), 0, 0, 0) == 0
    assert libc.prctl(36, 1, 0, 0, 0) == 0
    children = Path(f"/proc/self/task/{os.getpid()}/children")
    before = set(children.read_text().split())
    argv = [*(launcher or command(root)), *args, "--join"]
    operator = Pty(argv, cwd=root, env={**environment(root), **extra})
    try:
        yield operator
    finally:
        operator.kill()
        try:
            for pid in map(int, set(children.read_text().split()) - before):
                try:
                    if not os.waitpid(pid, os.WNOHANG)[0]:
                        os.kill(pid, signal.SIGTERM)
                        os.waitpid(pid, 0)
                except ChildProcessError:
                    pass
        finally:
            assert libc.prctl(36, prior.value, 0, 0, 0) == 0


def executor_pid(operator):
    pid = operator.process.pid
    children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    child, = map(int, children)
    assert os.getsid(child) == child
    assert os.readlink(f"/proc/{child}/fd/0") == "/dev/null"
    return child


TERMINAL_LOSS_HOOK = """
from pathlib import Path
import sys
from tests.test_live_cli import wait
from orchestrator.cli.commands import join
from orchestrator.cli.main import entry
import signal

mode = Path("loss-mode").read_text()
display = join._print
if mode == "setup":
    tcgetattr = join.termios.tcgetattr
    def pause_setup(fd):
        Path("terminal-boundary").touch()
        wait(Path("release-output").is_file)
        return tcgetattr(fd)
    join.termios.tcgetattr = pause_setup
elif mode == "teardown":
    close = join.Navigator.close
    def pause_teardown(self):
        Path("terminal-boundary").touch()
        try:
            wait(Path("release-output").is_file)
        finally:
            close(self)
    join.Navigator.close = pause_teardown
if mode == "failure":
    write_line = join.write_stderr_line
    def pause_diagnostic(line):
        write_line(line)
        Path("diagnostic-written").touch()
        wait(Path("release-output").is_file)
    def fail_attachment(*args, **kwargs):
        raise ValueError("attachment failure")
    join.write_stderr_line = pause_diagnostic
    join.navigate = fail_attachment
def pause_output(message):
    started = Path("output-started")
    if mode in {"startup", "navigation"} and not started.exists():
        sys.stdout.write("pending terminal output")
        started.touch()
        wait(Path("release-output").is_file)
    elif mode == "recovery" and " join " in message and not started.exists():
        started.touch()
        wait(Path("release-output").is_file)
    elif mode == "flush" and not started.exists():
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        sys.stdout.write("pending terminal output")
        started.touch()
        wait(Path("release-output").is_file)
        sys.stdout.flush()
    display(message)

join._print = pause_output
entry()
"""
EXECUTOR_STARTUP_HOOK = """
import sys
from pathlib import Path
if sys.flags.safe_path and sys.argv[0] == "-c":
    from tests.test_live_cli import wait
    Path("starting").touch()
    wait(Path("continue").is_file)
"""


def test_disconnect_then_rejoin(tmp_path):
    kit = build_kit(tmp_path / "quoted ' &", ("claude", "claude"))
    state = tmp_path / "outside ' state"
    kit.plan({"item0": "converse_block_fail", "item1": "converse_block"})
    with launching(kit.ws, *RUN, "--state-dir", str(state), "--max-retries", "1", "--retry-delay", "0",
                   STAND_IN_KIT=str(kit.control), PATH=closed_path(kit.bin)) as operator:
        try:
            operator.wait_for(b"> ")
            kit.wait_started("item0", "item1", process=operator.process)
            child = executor_pid(operator)
            run, = state.iterdir()
            lines = operator.output.decode().splitlines()
            argv, = [shlex.split(line) for line in lines if " join " in line]
            assert argv[:3] == ["cd", str(kit.ws), "&&"]
            assert argv[-4:] == ["join", run.name, "--state-dir", str(state)]
            for fd in (1, 2):
                log = Path(os.readlink(f"/proc/{child}/fd/{fd}"))
                assert log.stat().st_mode & 0o077 == 0 and str(log) in operator.output.decode()
            terminals._hang_up(operator)
            assert operator.process.returncode == 0
            assert run_writer_active(run) and kit.launches("item0") == 1
            assert cli(kit.ws, *RUN).returncode == 2
            kit.release("item1")
            wait(lambda: any(r.get("value") == "reviews/item1.md" for r in rows(run)))
            selected = next(n for n in project(run).nodes if n.kind == "attempt"
                            and (run / n.result_path).parent == kit.attempt_dir("item0"))
            with joined(kit.ws, run, selected.key) as rejoined:
                rejoined.wait_for(selected.key.encode())
                rejoined.write(b"steer old")
                rejoined.wait_for(b"steer old")
                kit.plan({})
                kit.release("item0")
                wait(lambda: kit.launches("item0") == 2)
                rejoined.write(b"\n")
                rejoined.wait_for(b"invalid")
                rejoined.write(b"\x03")
                assert rejoined.finish() == 0
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"
            assert resolve(run, selected.key, "inspect").outcome == "failed"
            assert kit.launches("item1") == 1
            assert b"steer old" not in (kit.control / "received-item0.jsonl").read_bytes()
        finally:
            kit.release("item0")
            kit.release("item1")
            kill_call_processes(kit)


@pytest.mark.parametrize("flag", ["--dry-run", "--chat", "--no-chat", None])
def test_joined_preflight(tmp_path, monkeypatch, flag):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    if flag is None:
        assert cli(tmp_path, *ARGS, "--join").returncode == 2
    else:
        with launching(tmp_path, *ARGS, flag) as operator:
            assert operator.finish() == 2
    assert not (tmp_path / ".orchestrate/runs").exists()
    assert not (tmp_path / "requests.jsonl").exists()


def test_joined_launch_error(tmp_path):
    with launching(tmp_path, "run", "missing.orc") as operator:
        assert operator.finish() == 1
    assert b"missing.orc" in operator.output
    assert not (tmp_path / ".orchestrate/runs").exists()


def test_joined_uses_uninstalled_checkout(tmp_path, monkeypatch):
    root = tmp_path / "checkout ' with spaces"
    package = root / "orchestrator"
    shutil.copytree(Path(live_control.__file__).parents[2], package, ignore=shutil.ignore_patterns("__pycache__"))
    with (package / "__init__.py").open("a") as stream:
        stream.write("""
import sys
if sys.flags.safe_path:
    from pathlib import Path
    Path("executor-import").write_text(__file__)
""")
    setup(root, monkeypatch, DIRECT)
    worker(root)
    with launching(root, *ARGS, launcher=["/usr/bin/env", "-u", "PYTHONPATH", *command(root)]) as operator:
        assert operator.finish() == 0, operator.output
    assert (root / "executor-import").read_text() == str(package / "__init__.py")
    assert project(run_dir(root)).status == "completed"


@pytest.mark.parametrize("failure", [True, False])
def test_joined_sigint_during_startup(tmp_path, monkeypatch, failure):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    (tmp_path / "sitecustomize.py").write_text(EXECUTOR_STARTUP_HOOK)
    args = ("run", "missing.orc") if failure else ARGS
    path = os.pathsep.join([environment(tmp_path)["PYTHONPATH"], str(tmp_path)])
    with launching(tmp_path, *args, PYTHONPATH=path) as operator:
        try:
            wait((tmp_path / "starting").is_file)
            child = executor_pid(operator)
            operator.process.send_signal(signal.SIGINT)
            (tmp_path / "continue").touch()
            assert operator.finish() == int(failure), operator.output
            assert b"Traceback" not in operator.output
            if failure:
                assert b"missing.orc" in operator.output
                return
            run = run_dir(tmp_path)
            assert run.name.encode() in operator.output and b" join " in operator.output
            for fd in (1, 2):
                assert os.readlink(f"/proc/{child}/fd/{fd}").encode() in operator.output
            assert run_writer_active(run)
            (tmp_path / "release").touch()
        finally:
            (tmp_path / "continue").touch()
            (tmp_path / "release").touch()
        if not failure:
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"


def test_joined_sigint_during_initial_recovery_display_keeps_rejoin(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    (tmp_path / "loss-mode").write_text("recovery")
    with launching(tmp_path, *ARGS, launcher=[sys.executable, "-c", TERMINAL_LOSS_HOOK]) as operator:
        try:
            wait((tmp_path / "output-started").is_file)
            run = run_dir(tmp_path)
            child = executor_pid(operator)
            logs = [os.readlink(f"/proc/{child}/fd/{fd}").encode() for fd in (1, 2)]
            operator.process.send_signal(signal.SIGINT)
            (tmp_path / "release-output").touch()
            assert operator.finish() == 0
            assert b" join " in operator.output and run.name.encode() in operator.output
            assert all(log in operator.output for log in logs)
            assert run_writer_active(run)
            (tmp_path / "release").touch()
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"
        finally:
            (tmp_path / "release-output").touch()
            (tmp_path / "release").touch()


@pytest.mark.parametrize(
    ("mode", "marker", "status"),
    [("startup", "output-started", 0), ("failure", "diagnostic-written", 2)],
    ids=["startup", "attach-failure"],
)
def test_joined_terminal_loss_at_launch_output_keeps_writer_running(tmp_path, monkeypatch, mode, marker, status):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    (tmp_path / "loss-mode").write_text(mode)
    with launching(tmp_path, *ARGS, launcher=[sys.executable, "-c", TERMINAL_LOSS_HOOK]) as operator:
        try:
            wait((tmp_path / marker).is_file)
            run = run_dir(tmp_path)
            child = executor_pid(operator)
            assert run_writer_active(run)
            operator.close()
            (tmp_path / "release-output").touch()
            assert operator.finish() == status
            if status == 2:
                assert run_writer_active(run)
            (tmp_path / "release").touch()
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"
            assert len([row for row in requests(tmp_path) if row["method"] == "turn/start"]) == 1
        finally:
            (tmp_path / "release-output").touch()
            (tmp_path / "release").touch()


@pytest.mark.parametrize("mode", ["navigation", "flush"])
def test_join_terminal_loss_during_navigation_keeps_writer_running(tmp_path, monkeypatch, mode):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    with launching(tmp_path, *ARGS) as operator:
        operator.wait_for(b"> ")
        child = executor_pid(operator)
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        operator.write(b"\x03")
        assert operator.finish() == 0
        assert run_writer_active(run)
        (tmp_path / "loss-mode").write_text(mode)
        client = Pty([sys.executable, "-c", TERMINAL_LOSS_HOOK, "join", run.name, "--state-dir", str(run.parent)],
                     cwd=tmp_path, env=environment(tmp_path))
        try:
            wait((tmp_path / "output-started").is_file)
            client.close()
            (tmp_path / "release-output").touch()
            assert client.finish() == 0
            assert run_writer_active(run)
            (tmp_path / "release").touch()
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"
            assert len([row for row in requests(tmp_path) if row["method"] == "turn/start"]) == 1
        finally:
            (tmp_path / "release-output").touch()
            (tmp_path / "release").touch()
            client.kill()


@pytest.mark.parametrize("mode", ["setup", "teardown"])
def test_standalone_join_terminal_loss_during_attach_lifecycle_detaches(tmp_path, monkeypatch, mode):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    assert cli(tmp_path, *ARGS).returncode == 0
    run = run_dir(tmp_path)
    (tmp_path / "loss-mode").write_text(mode)
    client = Pty([sys.executable, "-c", TERMINAL_LOSS_HOOK, "join", run.name, "--state-dir", str(run.parent)],
                 cwd=tmp_path, env=environment(tmp_path))
    try:
        if mode == "teardown":
            client.wait_for(b"> ")
            client.write(b"quit\n")
        wait((tmp_path / "terminal-boundary").is_file)
        client.close()
        (tmp_path / "release-output").touch()
        assert client.finish() == 0
    finally:
        (tmp_path / "release-output").touch()
        client.kill()


def test_edit_action_output_loss_escapes_its_oserror_handler(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path)
    assert cli(tmp_path, *ARGS).returncode == 0
    run = run_dir(tmp_path)
    input_fd, input_writer = os.pipe()
    output_reader, output_writer = os.pipe()
    os.close(output_reader)
    output = os.fdopen(output_writer, "w", buffering=1)
    monkeypatch.setattr(join.sys, "stdout", output)
    navigator = join.Navigator(run, tmp_path, None, input_fd)
    refreshed = []
    monkeypatch.setattr(navigator, "refresh", lambda **_: refreshed.append(True))
    monkeypatch.setattr(join.Navigator, "_edit", lambda self, action: join._print("draft"))
    try:
        with pytest.raises(join._TerminalDetached):
            navigator.dispatch("edit")
        assert not refreshed
    finally:
        output.close()
        os.close(input_fd)
        os.close(input_writer)


def test_joined_prepublication_terminal_loss_keeps_child_failure_status(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    (tmp_path / "sitecustomize.py").write_text(EXECUTOR_STARTUP_HOOK)
    path = os.pathsep.join([environment(tmp_path)["PYTHONPATH"], str(tmp_path)])
    with launching(tmp_path, "run", "missing.orc", PYTHONPATH=path) as operator:
        try:
            wait((tmp_path / "starting").is_file)
            operator.close()
            (tmp_path / "continue").touch()
            assert operator.finish() == 1
        finally:
            (tmp_path / "continue").touch()


@pytest.mark.parametrize("action", ["quit", "eof", "sigint", "hup", "sigterm", "finish"])
def test_joined_lifetime(tmp_path, monkeypatch, action):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    with launching(tmp_path, *ARGS, "--quiet") as operator:
        try:
            operator.wait_for(b"> ")
            run = run_dir(tmp_path)
            wait((tmp_path / "ready").is_file)
            child = executor_pid(operator)
            operator.write(b"steer unfinished")
            operator.wait_for(b"steer unfinished")
            if action == "finish":
                (tmp_path / "release").touch()
            elif action in {"sigint", "hup", "sigterm"}:
                operator.process.send_signal({"sigint": signal.SIGINT, "hup": signal.SIGHUP,
                                              "sigterm": signal.SIGTERM}[action])
            else:
                operator.write(b"\x04" if action == "eof" else b"\nquit\n")
            assert operator.finish() == 0
            if action != "finish":
                assert run_writer_active(run)
                (tmp_path / "release").touch()
                wait(lambda: not run_writer_active(run))
                assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert project(run).status == "completed"
            assert not any(row["method"] == "turn/steer" for row in requests(tmp_path))
        finally:
            (tmp_path / "release").touch()


def test_joined_propagates_failure(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True, result={"wrong": "type"})
    with launching(tmp_path, *ARGS) as operator:
        operator.wait_for(b"> ")
        wait((tmp_path / "ready").is_file)
        (tmp_path / "release").touch()
        assert operator.finish() == 1
    assert project(run_dir(tmp_path)).status == "failed"


@pytest.mark.parametrize("failed", [False, True])
def test_joined_auto_follow(tmp_path, monkeypatch, failed):
    body = f'''(let* ((lead {LEAD})) (with-lead lead
        (let* ((work {WORK}) (initial (lead (draft-work :brief work)))) initial)))'''
    setup(tmp_path, monkeypatch, body, wait_for="release-lead", terminal={"bad": "value"} if failed else "result")
    worker(tmp_path, pause=True)
    with launching(tmp_path, *ARGS) as operator:
        try:
            operator.wait_for(b"unopened")
            assert b"Agent " not in operator.output
            (tmp_path / "release").touch()
            wait((tmp_path / "pi-ready").is_file)
            operator.wait_for(b"Agent ")
            assert len(captures(tmp_path)) == 1
            run = run_dir(tmp_path)
            lead, = [n for n in project(run).nodes if n.kind == "lead"]
            turn, = [n for n in project(run).nodes if n.effect_class == "agent_turn"]
            assert turn.agent_key == lead.agent_key and turn.agent == lead.agent
            (tmp_path / "release-lead").touch()
            assert operator.finish() == int(failed)
            finished_turn = resolve(run, turn.key, "inspect")
            assert finished_turn.agent_key == lead.agent_key
            assert finished_turn.outcome == ("failed" if failed else "completed")
        finally:
            (tmp_path / "release").touch()
            (tmp_path / "release-lead").touch()


@pytest.mark.parametrize("native", [False, True])
def test_joined_does_not_follow_a_responder_turn(tmp_path, monkeypatch, native):
    work = DIRECT
    if native:
        work = '''(parallel ((work (let* ((target (agent worker :model "gpt-6-luna" :effort "low")))
                    (expose (target (draft-work :brief brief)))))) work)'''
    body = f"(let* ((lead {LEAD})) (with-lead lead {work}))"
    setup(tmp_path, monkeypatch, body, wait_for="release-lead")
    worker(tmp_path, requests=["ask"])
    with launching(tmp_path, *ARGS) as operator:
        try:
            wait((tmp_path / "pi-ready").is_file)
            operator.wait_for(b"busy")
            run = run_dir(tmp_path)
            view = project(run)
            lead, = [n for n in view.nodes if n.kind == "lead"]
            operator.write(b"refresh\n")
            wait(lambda: operator.output.count(lead.key.encode()) >= 2)
            assert b"Agent " not in operator.output
            assert b" source " in operator.output.rsplit(lead.key.encode(), 1)[-1]
            if native:
                turn, = [n for n in view.nodes if n.effect_class == "agent_turn" and " / body / " in n.identity]
                allocation, = [n for n in view.nodes if n.effect_class == "agent" and n.key != lead.agent_key]
                assert turn.agent_key == allocation.key and turn.agent == allocation.identity
                assert turn.agent_key != lead.agent_key
            (tmp_path / "release-lead").touch()
            assert operator.finish() == 0
            assert len(captures(tmp_path)) == 1
            assert b"Agent " not in operator.output
        finally:
            (tmp_path / "release-lead").touch()


@pytest.mark.parametrize("variant", ["absent", "unused", "ambiguous", "manual"])
def test_joined_index_without_automatic_focus(tmp_path, monkeypatch, variant):
    turn = "(lead (draft-work :brief brief))"
    body = f"(let* ((lead {LEAD})) (with-lead lead (let* ((work {WORK})) {turn})))"
    if variant == "absent":
        body = DIRECT
    elif variant == "unused":
        body = f"(let* ((lead {LEAD})) (with-lead lead {WORK}))"
    elif variant == "ambiguous":
        branch = f"(with-lead lead (let* ((work {WORK})) {turn}))"
        body = f'(let* ((lead {LEAD})) (if (= brief "other") {branch} {branch}))'
    setup(tmp_path, monkeypatch, body, wait_for="release-lead")
    worker(tmp_path, pause=True)
    with launching(tmp_path, *ARGS) as operator:
        try:
            operator.wait_for(b"> ")
            wait((tmp_path / "ready").is_file)
            run = run_dir(tmp_path)
            if variant == "manual":
                work = next(n for n in project(run).nodes if n.effect_class == "provider")
                operator.wait_for(work.key.encode())
                operator.write(b"select " + work.key.encode() + b"\n")
                operator.wait_for(b"Source ")
            (tmp_path / "release").touch()
            if variant in {"manual", "ambiguous"}:
                wait((tmp_path / "pi-ready").is_file)
                if variant == "ambiguous":
                    operator.wait_for(b"busy")
                assert len(captures(tmp_path)) == 1
            else:
                assert not (tmp_path / "pi-launches.jsonl").exists()
            assert b"Agent " not in operator.output
            (tmp_path / "release-lead").touch()
            assert operator.finish() == 0
        finally:
            (tmp_path / "release").touch()
            (tmp_path / "release-lead").touch()


def test_same_pty_queued_input_is_discarded(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], steers=1)
    with launching(tmp_path, *ARGS) as operator:
        operator.wait_for(b"> ")
        child = executor_pid(operator)
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["requests"] and state["turns"][0]["actions"])
        turn, = live["turns"]
        slave = os.open(f"/proc/{operator.process.pid}/fd/0", os.O_RDWR | os.O_NOCTTY)
        try:
            operator.write(b"quit\nsteer leaked\n")
            assert operator.process.wait(timeout=10) == 0
            assert termios.tcgetattr(slave)[3] & termios.ICANON
            assert not select.select([slave], [], [], 0)[0]
            argv = command(tmp_path, "join", run.name, "--select", turn["selection"])
            with subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave,
                                  cwd=tmp_path, env=environment(tmp_path)) as second:
                try:
                    operator.output = b""
                    operator.wait_for(b"steer TEXT")
                    operator.wait_for(b"> ")
                    operator.write(b"steer intentional\n")
                    operator.wait_for(b"acknowledged", timeout=7)
                    operator.write(b"quit\n")
                    assert second.wait(timeout=10) == 0
                finally:
                    second.kill()
            assert send(tmp_path, run, "answer", live["requests"][0]["key"], answer())["disposition"] == "won"
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert [r["input"][0]["text"] for r in requests(tmp_path) if r["method"] == "turn/steer"] == ["intentional"]
        finally:
            os.close(slave)


def test_detach_during_streaming_output(tmp_path):
    kit = build_kit(tmp_path, ("claude",), plain=True)
    kit.plan({"item0": "replay"})
    data = b"line of output\n" * 16000
    kit.stream("item0", data)
    with launching(kit.ws, *RUN, STAND_IN_KIT=str(kit.control), PATH=closed_path(kit.bin)) as operator:
        try:
            operator.wait_for(b"> ")
            kit.wait_started("item0", process=operator.process, timeout=12)
            run = run_dir(kit.ws)
            child = executor_pid(operator)
            log = Path(os.readlink(f"/proc/{child}/fd/1"))
            operator.write(b"\x03")
            assert operator.finish() == 0
            assert run_writer_active(run)
            kit.release("item0")
            wait(lambda: not run_writer_active(run))
            assert os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0
            assert log.read_bytes().count(b"line of output") == 16000
        finally:
            kit.release("item0")
            kill_call_processes(kit)


def test_attachment_error_prints_rejoin(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, pause=True)
    launcher = [sys.executable, "-c", """
from orchestrator.cli.commands import join
from orchestrator.cli.main import entry
def fail(*args, **kwargs):
    raise ValueError("attachment failure")
join.navigate = fail
entry()
"""]
    with launching(tmp_path, *ARGS, launcher=launcher) as operator:
        try:
            assert operator.finish() == 2
            run = run_dir(tmp_path)
            assert operator.output.count(f"join {run.name}".encode()) >= 2
            assert run_writer_active(run)
            (tmp_path / "release").touch()
            wait(lambda: not run_writer_active(run))
            assert project(run).status == "completed"
        finally:
            (tmp_path / "release").touch()


def dashboard_join(root, run, identity):
    with serving(root, write=True) as server:
        path = f"/runs/w0/{quote(run.name)}?step={quote(identity, safe='')}&tab=chat"
        status, _, body = request(server.server_address[1], "GET", path, secret=server.app.write.secret)
    assert status == 200
    assert b"<form " not in body and b"tmux " not in body
    lines = re.findall(r"<pre>(.*?)</pre>", body.decode(), re.S)
    command, = [shlex.split(html.unescape(line)) for line in lines if "orchestrator join " in line]
    assert command[:5] == ["cd", str(root), "&&", "orchestrator", "join"]
    return command[-1]


@contextmanager
def _first_attempt(root, detached):
    if not detached:
        with launch(root) as proc:
            yield proc.wait
        return
    with launching(root, *ARGS) as operator:
        operator.wait_for(b"> ")
        child = executor_pid(operator)
        terminals._hang_up(operator)
        assert operator.process.returncode == 0

        def completed(timeout):
            wait(lambda: not run_writer_active(run_dir(root)))
            return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])

        yield completed


@pytest.mark.parametrize("detached", [False, True])
def test_retry_during_steer(tmp_path, monkeypatch, detached):
    root = tmp_path / "quoted ' & <workspace>"
    root.mkdir()
    body = f'''(parallel ((draft :workspace "draft" (expose {WORK}))
                          (checks :workspace "checks" {WORK}))
                         (string/concat draft checks))'''
    setup(root, monkeypatch, body)
    draft, checks = root / "draft", root / "checks"
    worker(draft, requests=["ask"], steers=1, result={"wrong": "type"})
    worker(checks, wait_for="release", result="sibling")
    with _first_attempt(root, detached) as completed:
        run = run_dir(root)
        live = poll(root, run, lambda state: any(t["actions"] for t in state["turns"]) and state["requests"])
        request_row, = live["requests"]
        turn = next(t for t in live["turns"] if t["key"] == request_row["target"])
        selected = resolve(run, turn["selection"], "inspect")
        assert "steer" in selected.actions
        dashboard_key = dashboard_join(root, run, selected.identity)
        with joined(root, run, selected.key) as operator:
            operator.wait_for(selected.key.encode())
            operator.write(b"steer first\n")
            wait(lambda: any(r.get("disposition") == "acknowledged" for r in rows(run)))
            wait(lambda: b"steer TEXT" in operator.output.rsplit(selected.key.encode(), 1)[-1]
                 and b"acknowledged" in operator.output.rsplit(selected.key.encode(), 1)[-1])
            operator.write(b"steer second")
            operator.wait_for(b"steer second")
            (checks / "release").touch()
            wait(lambda: any(r.get("value") == "sibling" for r in rows(run)))
            sibling_progress_key = resolve(run, selected.key, "steer").key
            assert sibling_progress_key == selected.key == dashboard_key
            assert send(root, run, "answer", request_row["key"], answer())["disposition"] == "won"
            assert completed(timeout=12) != 0
            worker(draft, requests=["ask"], result="recovered")
            with launch(root, "resume", run.name) as retry:
                retry_live = poll(root, run, lambda state: any(t["attempt"] == 2 and t["actions"] for t in state["turns"]))
                retried = next(t for t in retry_live["turns"] if t["attempt"] == 2)
                assert retried["selection"] != selected.key
                operator.write(b"\n")
                operator.wait_for(b"stale", timeout=7)
                stale_refused = b"stale" in operator.output
                operator.write(b"quit\n")
                assert operator.finish() == 0
                # A bound turn can accept steering before its first question arrives.
                retry_live = poll(root, run, lambda state: any(
                    q["target"] == retried["key"] for q in state["requests"]))
                new_request = next(q for q in retry_live["requests"] if q["target"] == retried["key"])
                assert send(root, run, "answer", new_request["key"], answer())["disposition"] == "won"
                finished(retry)
    final = full_report(root, run)["run"]["live"]
    by_key = {t["key"]: t["selection"] for t in final["turns"]}
    acknowledgements = [by_key[d["target"]] for d in final["deliveries"]
                        if d["action"] == "steer" and d["disposition"] == "acknowledged"]
    sibling_inputs = [r for r in requests(checks) if r["method"] == "turn/steer"]
    writes_to_retry = [r for r in requests(draft) if r["method"] == "turn/steer" and r["input"][0]["text"] != "first"]
    assert acknowledgements == [selected.key] and sibling_inputs == []
    assert stale_refused and writes_to_retry == []
    replay(root, run, draft, checks)


def test_managed_routes(tmp_path, monkeypatch, tmux_stand_in):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["requests"] and state["generation"])
        turn, = live["turns"]
        identity = turn["activation"]
        payload = load_evaluated_view(run)["steps"][identity]
        attempt = run / Path(payload["result_path"]).parent
        mailbox = attempt / "messages"
        assert not mailbox.exists()
        mailbox.mkdir()
        with serving(tmp_path, write=True) as server:
            status, headers, _ = _post(server, run, _fields(server, run, identity))
        assert status == 303 and "refused=no_open_input" in dict(headers)["Location"]
        posted_messages = list(mailbox.iterdir())
        wrapper = _spawn([tmp_path], _request(run, identity), tmux_stand_in, cwd=tmp_path)
        assert _refusal(wrapper) == (2, [b"managed"])
        launched_terminals = _calls(tmux_stand_in[1])
        assert not posted_messages and not launched_terminals
        assert cli(tmp_path, "message", run.name, "forged", "--step", identity).returncode == 1
        assert dashboard_join(tmp_path, run, identity) == turn["selection"]
        step, = full_report(tmp_path, run)["steps"]
        assert "terminal" not in step and "operator_messages" not in step
        md = cli(tmp_path, "report", "--run-id", run.name, "--format", "md")
        assert md.returncode == 0 and "tmux" not in md.stdout
        assert send(tmp_path, run, "answer", live["requests"][0]["key"], answer())["disposition"] == "won"
        finished(proc)
    payload = load_evaluated_view(run)["steps"][identity]
    reason, commands = chat_state(tmp_path, run, payload, live=False)
    assert reason == "managed" and [c.argv[-1] for c in commands] == [turn["selection"]]
    assert dashboard_join(tmp_path, run, identity) == turn["selection"]


def test_external_state_and_literal_choices(tmp_path, monkeypatch):
    root = tmp_path / "work 'foo'"
    root.mkdir()
    setup(root, monkeypatch, DIRECT)
    data = question("a&b")
    data["questions"][0].update(options=["red&blue", "red&amp;blue", "<green>", "sk-secret"])
    worker(root, requests=["ask"], arguments=data)
    state_dir = tmp_path / "runs 'other'"
    with launch(root, *ARGS, "--state-dir", str(state_dir)) as proc:
        run = wait(lambda: next(state_dir.iterdir(), None) if state_dir.exists() else None)
        wait((run / "run.json").is_file)
        live = poll(root, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        state = load_evaluated_view(run, describe=True)
        step, = state["steps"].values()
        assert step["selection"] == turn["selection"]
        _, commands = chat_state(root, run, step, live=True)
        link, = [c for c in commands if c.argv[:2] == ["orchestrator", "join"]]
        assert shlex.split(link.shell_text) == ["cd", str(root), "&&", *link.argv]
        assert link.argv[-4:] == ["--state-dir", str(state_dir), "--select", turn["selection"]]
        with joined(root, run, step["selection"]) as operator:
            operator.wait_for(b"red&amp;blue")
            assert b"sk-secret" not in operator.output
            operator.write(b"answer 1 4\n")
            operator.wait_for(b"invalid")
            assert not any(row["record"] == "live_proposed" for row in rows(run))
            operator.write(b"answer 1 1\n")
            finished(proc)
            operator.write(b"\x03")
            assert operator.finish() == 0
    reply, = [r for r in requests(root) if r["method"] == "reply"]
    content = json.loads(reply["result"]["contentItems"][0]["text"])
    assert content["answers"] == answer("a&b", "red&blue")["answers"]


def test_closed_input_and_sensitive_activity(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path, *ARGS, "--no-chat") as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        selected = resolve(run, turn["selection"], "inspect")
        can_inspect = "inspect" in selected.actions
        can_write = bool(selected.actions & {"steer", "answer"})
        assert can_inspect and not can_write
        activity = run / Path(selected.result_path).with_name("activity.txt")
        with joined(tmp_path, run, selected.key) as operator:
            operator.wait_for(selected.key.encode())
            activity.write_bytes(b"x" * 20000 + b"\x1b[2J<safe>\n")
            operator.wait_for(b"<safe>")
            assert b"\x1b[2J" not in operator.output and b"x" * 10000 not in operator.output
            operator.write(b"steer blocked\n")
            operator.wait_for(b"refresh")
            operator.write(b"\x04")
            assert operator.finish() == 0
        assert not any(row["record"] == "live_proposed" for row in rows(run))
        assert proc.poll() is None


@pytest.mark.parametrize("question_id, options", [
    ("sk-private", ["yes", "no"]),
    ("pick", ["sk-private", "sk-other"]),
])
def test_omitted_answers_are_unavailable(tmp_path, monkeypatch, question_id, options):
    setup(tmp_path, monkeypatch, DIRECT)
    data = question(question_id)
    data["questions"][0]["options"] = options
    worker(tmp_path, requests=["ask"], arguments=data)
    with launch(tmp_path):
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        assert not live["requests"][0]["actions"]
        with joined(tmp_path, run, turn["selection"]) as operator:
            operator.wait_for(b"[omitted]")
            operator.write(b"answer 1 1\n")
            operator.wait_for(b"action_unavailable")
            assert b"sk-private" not in operator.output and b"sk-other" not in operator.output
            operator.write(b"quit\n")
            assert operator.finish() == 0
        assert not any(row["record"] == "live_proposed" for row in rows(run))


def test_writer_loss_preserves_inspection(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch, DIRECT)
    worker(tmp_path, requests=["ask"], pause_steer=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"])
        turn, = live["turns"]
        with joined(tmp_path, run, turn["selection"]) as operator:
            operator.wait_for(turn["selection"].encode())
            operator.write(b"steer first\n")
            wait((tmp_path / "ready").is_file)
            proc.kill()
            proc.wait(timeout=3)
            (tmp_path / "release").touch()
            operator.wait_for(b"interrupted")
            operator.write(b"quit\n")
            assert operator.finish() == 0
    before = _tree_bytes(run)
    with joined(tmp_path, run, turn["selection"]) as operator:
        operator.wait_for(b"offered")
        assert "steer" not in resolve(run, turn["selection"], "inspect").actions
        operator.write(b"steer second\n")
        operator.wait_for(b"action_unavailable")
        operator.write(b"quit\n")
        assert operator.finish() == 0
    assert _tree_bytes(run) == before
    assert len([r for r in requests(tmp_path) if r["method"] == "turn/steer"]) == 1


def test_lead_status(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD})) (with-lead lead (let* ((work {WORK})) (lead (draft-work :brief work)))))'''
    setup(tmp_path, monkeypatch, body, wait_for="release-lead")
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["generation"])
        scope, = live["scopes"]
        with joined(tmp_path, run, scope["selection"]) as operator:
            operator.wait_for(b"unopened")
            assert b"closed" not in operator.output
            (tmp_path / "release").touch()
            wait((tmp_path / "pi-ready").is_file)
            operator.wait_for(b"busy")
            assert b"closed" not in operator.output
            (tmp_path / "release-lead").touch()
            finished(proc)
            operator.wait_for(b"closed")
            operator.write(b"quit\n")
            assert operator.finish() == 0
    assert len(captures(tmp_path)) == 1


def test_closed_scope_keeps_own_predecessor(tmp_path, monkeypatch):
    turn = "(with-lead lead (lead (draft-work :brief brief)))"
    setup(tmp_path, monkeypatch, f"(let* ((lead {LEAD}) (first {turn}) (second {turn})) second)")
    result = cli(tmp_path, *ARGS)
    assert result.returncode == 0, result.stderr
    view = project(run_dir(tmp_path))
    scopes = [node for node in view.nodes if node.kind == "lead"]
    turns = [node for node in view.nodes if node.effect_class == "agent_turn"]
    assert len(scopes) == len(turns) == 2
    assert scopes[0].agent == scopes[1].agent
    assert [scope.predecessor for scope in scopes] == [turn.key for turn in turns]
    assert all(scope.status == "closed" and "converse" not in scope.actions for scope in scopes)


def test_rights_omit_closed_scopes_on_wire(monkeypatch):
    live = LiveMemo()
    leads = []
    for ordinal in range(901):
        scope = f"scope-{ordinal}"
        live.scopes[scope] = JournalEntry(ordinal, ordinal + 1, {"agent": "lead"})
        live.scope_closes[scope] = JournalEntry(ordinal + 1, ordinal + 2, {})
        leads.append(Node(scope, "lead", "revision", None, scope, "closed", identity=scope))
    snapshot = SimpleNamespace(live=live, active_commits={}, terminal=None)
    targets = live_control._Targets(snapshot, SimpleNamespace(nodes=leads), "generation")
    monkeypatch.setattr(live_control, "_history", lambda *_: targets)
    writer = SimpleNamespace(coordinator=SimpleNamespace(authority=None, context={"chat": True}), scopes={})
    listener = SimpleNamespace(generation="generation", workspace="workspace", hold=None,
                               coordinator=writer.coordinator)
    rights = live_control.Listener._rights(listener, writer, snapshot)
    sender, receiver = socket.socketpair()
    with sender, receiver:
        live_control._send(sender, rights)
        assert live_control._receive(receiver) == rights
    assert not rights["statuses"] and not rights["allowed"]
    report = targets.report(set(), True, True, rights["statuses"])
    assert len(report["scopes"]) == 901
    assert all(row["status"] == "closed" and not row["actions"] for row in report["scopes"])


@pytest.mark.parametrize("reply", ["unique operator reply /private/file", {"invalid": "result"}, None])
def test_joined_conversation_shows_exact_operator_outcome(tmp_path, monkeypatch, reply):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    path = environment(tmp_path)["PYTHONPATH"]
    if reply is None:
        # Expire the queued conversation before any service reservation exists.
        (tmp_path / "sitecustomize.py").write_text("""
from orchestrator.workflow.evaluated.live_routing import Routes
def expire(self, agent, scope, expected, nonce, prompt, writer_generation):
    self.expire_queued_operator(scope, agent)
Routes._offer_operator = expire
""")
        path = os.pathsep.join([path, str(tmp_path)])
    with launching(tmp_path, *ARGS, PYTHONPATH=path) as operator:
        try:
            operator.wait_for(b"\r\nconverse TEXT\r\n")
            wait(lambda: has_granted_converse(operator.output))
            run = run_dir(tmp_path)
            wait((tmp_path / "ready").is_file)
            (tmp_path / ".orc-live-pi.json").write_text(json.dumps({"terminal": reply}))
            operator.write(b"converse explain\n")
            operator.wait_for(b"queued")
            if reply is None:
                operator.wait_for(b"expired", timeout=5)
                assert len(captures(tmp_path)) == 1
                (tmp_path / "release").touch()
                assert operator.finish() == 0
                return
            wait(lambda: len(captures(tmp_path)) == 2)
            service, = [n for n in project(run).nodes if " / operator[" in (n.identity or "")
                        and n.kind == "attempt"]
            if isinstance(reply, str):
                operator.wait_for(b"unique operator reply [redacted]", timeout=5)
                assert b"Sensitive provider output" in operator.output
                assert b"/private/file" not in operator.output and b"lead result" not in operator.output
                wait(lambda: has_granted_converse(operator.output.rsplit(service.key.encode(), 1)[-1]))
            else:
                operator.wait_for(b"agent_turn_result_invalid", timeout=5)
                assert b"failed" in operator.output.rsplit(service.key.encode(), 1)[-1]
            (tmp_path / "release").touch()
            assert operator.finish() == int(not isinstance(reply, str))
        finally:
            (tmp_path / "release").touch()


@pytest.mark.parametrize("drop_phase", ["before", "after"])
def test_uncertain_conversation_follows_only_its_exact_nonce(tmp_path, monkeypatch, drop_phase):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    (tmp_path / "drop-response").write_text(drop_phase)
    with launching(tmp_path, *ARGS) as executor:
        try:
            executor.wait_for(b"\r\nconverse TEXT\r\n")
            wait(lambda: has_granted_converse(executor.output))
            run = run_dir(tmp_path)
            wait((tmp_path / "ready").is_file)
            live = poll(tmp_path, run, lambda state: state["generation"] and state["scopes"])
            scope, = live["scopes"]
            with joined(tmp_path, run, scope["selection"], drop_response=drop_phase) as operator:
                operator.wait_for(scope["selection"].encode())
                operator.write(b"converse exact follow-up\n")
                operator.wait_for(b"Delivery unknown. Inspect the report before any further action.", timeout=5)
                dropped = wait(lambda: json.loads((tmp_path / "dropped-command.json").read_text())
                                if (tmp_path / "dropped-command.json").is_file() else None)
                nonce = dropped["nonce"]
                assert dropped["action"] == "converse" and dropped["target"] == scope["key"]
                assert dropped["predecessor"] == scope["predecessor"]
                if drop_phase == "after":
                    wait(lambda: len(captures(tmp_path)) == 2)
                    service_row = wait(lambda: next((row for row in rows(run)
                        if row["record"] == "live_turn_reserved"
                        and (row.get("service_input") or {}).get("payload", {}).get("nonce") == nonce), None))
                    assert service_row["service_input"]["payload"]["writer_generation"] == dropped["generation"]
                    service = next(node for node in project(run).nodes
                                   if node.identity == service_row["activation"] and node.attempt == service_row["attempt"])
                    operator.wait_for(f"Operator turn {service.key}".encode(), timeout=5)
                    assert len([row for row in rows(run)
                                if (row.get("service_input") or {}).get("payload", {}).get("nonce") == nonce]) == 1
                    previous = operator.output.count(f"Operator turn {service.key}".encode())
                    operator.write(b"refresh\n")
                    wait(lambda: operator.output.count(f"Operator turn {service.key}".encode()) > previous)
                    assert len(captures(tmp_path)) == 2
                else:
                    operator.wait_for(f"Conversation {nonce} · unknown".encode(), timeout=5)
                    assert len(captures(tmp_path)) == 1
                    other = send(tmp_path, run, "converse", scope["key"], "different exact follow-up")
                    assert other["disposition"] == "queued" and other["nonce"] != nonce
                    wait(lambda: len(captures(tmp_path)) == 2)
                    service_row = wait(lambda: next((row for row in rows(run)
                        if row["record"] == "live_turn_reserved"
                        and (row.get("service_input") or {}).get("payload", {}).get("nonce") == other["nonce"]), None))
                    service = next(node for node in project(run).nodes
                                   if node.identity == service_row["activation"] and node.attempt == service_row["attempt"])
                    assert not any((row.get("service_input") or {}).get("payload", {}).get("nonce") == nonce
                                   for row in rows(run))
                    needle = f"Conversation {nonce} · unknown".encode()
                    previous = operator.output.count(needle)
                    operator.write(b"refresh\n")
                    wait(lambda: operator.output.count(needle) > previous)
                    assert f"Operator turn {service.key}".encode() not in operator.output
                    assert len(captures(tmp_path)) == 2
                    (tmp_path / "release").touch()
                    assert executor.finish() == 0
                    resumed = cli(tmp_path, "resume", run.name)
                    assert resumed.returncode == 0, resumed.stderr
                    previous = operator.output.count(needle)
                    operator.write(b"refresh\n")
                    wait(lambda: operator.output.count(needle) > previous)
                    assert f"Operator turn {service.key}".encode() not in operator.output
                    assert len(captures(tmp_path)) == 2
                operator.write(b"quit\n")
                assert operator.finish() == 0
            if drop_phase == "after":
                (tmp_path / "release").touch()
                assert executor.finish() == 0
        finally:
            (tmp_path / "release").touch()


def test_same_nonce_from_another_lead_does_not_change_followed_status(tmp_path, monkeypatch):
    body = f'''(let* ((first {LEAD}) (second {LEAD}))
        (with-lead first
          (let* ((first-turn (first (draft-work :brief brief)))
                 (result (with-lead second
                   (let* ((second-turn (second (draft-work :brief brief))) (work {WORK})) second-turn))))
            first-turn)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    (tmp_path / "drop-response").write_text("before")
    (tmp_path / "sitecustomize.py").write_text("""
from pathlib import Path
from orchestrator.workflow.evaluated.live_routing import Routes

offer = Routes._offer_operator
def hold(self, agent, scope, expected, nonce, prompt, writer_generation):
    marker = Path("hold-operator-nonce")
    if marker.exists() and nonce == marker.read_text() and not Path("release-operator").exists():
        Path("operator-held").touch()
        return
    return offer(self, agent, scope, expected, nonce, prompt, writer_generation)
Routes._offer_operator = hold
""")
    path = os.pathsep.join([environment(tmp_path)["PYTHONPATH"], str(tmp_path)])
    with launching(tmp_path, *ARGS, PYTHONPATH=path) as executor:
        try:
            executor.wait_for(b"> ")
            run = run_dir(tmp_path)
            wait((tmp_path / "ready").is_file)
            live = poll(tmp_path, run, lambda state: len(state["scopes"]) == 2
                        and all("converse" in scope["actions"] for scope in state["scopes"]))
            first, second = live["scopes"]
            wait(lambda: len(captures(tmp_path)) == 2)
            with joined(tmp_path, run, first["selection"], drop_response="before") as operator:
                operator.wait_for(b"\r\nconverse TEXT\r\n")
                wait(lambda: has_granted_converse(operator.output))
                operator.wait_for(first["selection"].encode())
                operator.write(b"converse first lead prompt\n")
                operator.wait_for(b"Delivery unknown. Inspect the report before any further action.", timeout=5)
                dropped = wait(lambda: json.loads((tmp_path / "dropped-command.json").read_text())
                                if (tmp_path / "dropped-command.json").is_file() else None)
                nonce = dropped["nonce"]
                assert dropped["target"] == first["key"]
                assert dropped["predecessor"] == first["predecessor"]
                (tmp_path / "hold-operator-nonce").write_text(nonce)
                before = len(operator.output)
                other = send(tmp_path, run, "converse", second["key"], "different second lead prompt", nonce)
                assert other == {"nonce": nonce, "disposition": "queued"}
                wait((tmp_path / "operator-held").is_file)
                needle = f"Conversation {nonce} · unknown".encode()
                operator.write(b"refresh\n")
                queued = f"Conversation {nonce} · queued".encode()
                wait(lambda: needle in operator.output[before:] or queued in operator.output[before:])
                assert needle in operator.output[before:] and queued not in operator.output[before:]
                (tmp_path / "release-operator").touch()
                wait(lambda: len(captures(tmp_path)) == 3)
                service_row = wait(lambda: next((row for row in rows(run)
                    if row["record"] == "live_turn_reserved"
                    and (row.get("service_input") or {}).get("payload", {}).get("nonce") == nonce), None))
                service = next(node for node in project(run).nodes
                               if node.identity == service_row["activation"] and node.attempt == service_row["attempt"])
                wait(lambda: resolve(run, service.key, "inspect").status == "completed")
                before = len(operator.output)
                operator.write(b"refresh\n")
                status = f"Conversation {nonce} · completed".encode()
                wait(lambda: needle in operator.output[before:] or status in operator.output[before:])
                assert f"Operator turn {service.key}".encode() not in operator.output[before:]
                assert needle in operator.output[before:] and status not in operator.output[before:]
                operator.write(b"quit\n")
                assert operator.finish() == 0
            (tmp_path / "release").touch()
            assert executor.finish() == 0
        finally:
            (tmp_path / "release-operator").touch()
            (tmp_path / "release").touch()


def test_operator_fingerprint_binds_all_route_fields():
    exact = ("scope", "predecessor", "nonce", "prompt", "a" * 64)
    expected = live_control.operator_fingerprint(*exact)
    for index in range(len(exact)):
        variant = (*exact[:index], "b" * 64, *exact[index + 1:])
        assert live_control.operator_fingerprint(*variant) != expected


@pytest.mark.parametrize("drop_response", [False, True])
def test_handoff_does_not_retarget_an_answer(tmp_path, monkeypatch, drop_response):
    body = f"(let* ((lead {LEAD})) (with-lead lead {DIRECT}))"
    setup(tmp_path, monkeypatch, body, terminal={"variant": "Pass"}, count=0, wait_for="pass")
    worker(tmp_path, requests=["ask"])
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "pi-ready").is_file)
        live = poll(tmp_path, run, lambda state: state["generation"] and state["requests"][0]["actions"])
        old, = live["requests"]
        turn, = live["turns"]
        if drop_response:
            (tmp_path / "drop-response").write_text(old["key"])
        with joined(tmp_path, run, turn["selection"], drop_response=drop_response) as operator:
            operator.wait_for(b"answer 1 CHOICE")
            operator.write(b"answer 1 2")
            operator.wait_for(b"answer 1 2")
            (tmp_path / "pass").touch()
            next_live = poll(tmp_path, run, lambda state: state["requests"][0]["generation"] == 1)
            assert next_live["requests"][0]["key"] != old["key"]
            operator.write(b"\n")
            operator.wait_for(b"stale", timeout=7)
            assert not (tmp_path / "stale-sent").exists()
            assert not any(row["record"] == "live_proposed" and row["scope"] is None for row in rows(run))
            operator.wait_for(b"generation 1")
            number = re.findall(rb"Request (\d+) .*?generation 1", operator.output)[-1]
            operator.write(b"answer " + number + b" 1\n")
            finished(proc)
            operator.write(b"quit\n")
            assert operator.finish() == 0
    reply, = [r for r in requests(tmp_path) if r["method"] == "reply"]
    assert json.loads(reply["result"]["contentItems"][0]["text"])["answers"] == answer()["answers"]


@pytest.mark.parametrize("queued", [b"", b"refresh\n", b"refresh\nconverse discarded\n"])
def test_draft_queued_during_refresh(tmp_path, monkeypatch, queued):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        with joined(tmp_path, run, scope["selection"], pause_refresh=True) as operator:
            operator.wait_for(scope["predecessor"].encode())
            (tmp_path / "pause-refresh").touch()
            operator.write(queued)
            wait((tmp_path / "refresh-started").is_file)
            if not queued.endswith(b"discarded\n"):
                operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            assert send(tmp_path, run, "converse", scope["key"], "advance")["disposition"] == "queued"
            advanced = poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != scope["predecessor"])
            (tmp_path / "release-refresh").touch()
            if not queued.endswith(b"discarded\n"):
                operator.write(b"\n")
            operator.wait_for(b"stale", timeout=5)
            operator.wait_for(advanced["scopes"][0]["predecessor"].encode())
            operator.write(b"quit\n")
            assert operator.finish() == 0
        (tmp_path / "release").touch()
        finished(proc)
    assert len(captures(tmp_path)) == 2


@pytest.mark.parametrize("first_render", [False, True])
def test_draft_queued_during_output(tmp_path, monkeypatch, first_render):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        marker = tmp_path / "pause-output"
        if first_render:
            marker.write_text("before first display")
        with joined(tmp_path, run, scope["selection"], pause_output=True, pause_refresh=not first_render) as operator:
            if not first_render:
                operator.wait_for(scope["predecessor"].encode())
                operator.wait_for(b"> ")
                marker.write_text(scope["predecessor"])
                (tmp_path / "pause-refresh").touch()
                wait((tmp_path / "refresh-started").is_file)
                assert send(tmp_path, run, "converse", scope["key"], "advance")["disposition"] == "queued"
                poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != scope["predecessor"])
                (tmp_path / "release-refresh").touch()
            wait((tmp_path / "output-started").is_file)
            operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            (tmp_path / "release-output").touch()
            operator.write(b"\n")
            operator.wait_for(b"invalid" if first_render else b"stale", timeout=5)
            operator.write(b"quit\n")
            assert operator.finish() == 0
        (tmp_path / "release").touch()
        finished(proc)
    assert len(captures(tmp_path)) == (1 if first_render else 2)


def test_lead_and_earlier_exchange(tmp_path, monkeypatch):
    body = f'''(let* ((lead {LEAD}))
        (with-lead lead (let* ((initial (lead (draft-work :brief brief))) (result {WORK})) initial)))'''
    setup(tmp_path, monkeypatch, body)
    worker(tmp_path, pause=True)
    with launch(tmp_path) as proc:
        run = run_dir(tmp_path)
        wait((tmp_path / "ready").is_file)
        live = poll(tmp_path, run, lambda state: state["scopes"] and state["scopes"][0]["actions"])
        scope, = live["scopes"]
        lead, = [n for n in project(run).nodes if n.kind == "lead"]
        assert lead.status == "idle" and lead.predecessor == scope["predecessor"]
        with joined(tmp_path, run, lead.key) as operator:
            operator.wait_for(lead.key.encode())
            operator.write(b"converse discarded")
            operator.wait_for(b"converse discarded")
            assert send(tmp_path, run, "converse", scope["key"], "follow up")["disposition"] == "queued"
            wait(lambda: len(captures(tmp_path)) == 2)
            advanced = poll(tmp_path, run, lambda state: state["scopes"][0]["predecessor"] != lead.predecessor)
            assert advanced["scopes"][0]["key"] != scope["key"]
            operator.write(b"\n")
            operator.wait_for(b"stale", timeout=7)
            operator.wait_for(advanced["scopes"][0]["predecessor"].encode())
            operator.write(b"converse final\n")
            wait(lambda: len(captures(tmp_path)) == 3)
            (tmp_path / "release").touch()
            finished(proc)
            operator.wait_for(b"closed")
            operator.write(b"converse closed\n")
            operator.write(b"quit\n")
            assert operator.finish() == 0
        assert len(captures(tmp_path)) == 3
    before = _tree_bytes(run)
    with joined(tmp_path, run, lead.predecessor) as operator:
        operator.wait_for(lead.predecessor.encode())
        operator.write(b"exchange\n")
        operator.wait_for(b"lead result")
        assert b"follow up" not in operator.output and b"final" not in operator.output
        operator.write(b"quit\n")
        assert operator.finish() == 0
    assert _tree_bytes(run) == before
    replay(tmp_path, run, tmp_path)
