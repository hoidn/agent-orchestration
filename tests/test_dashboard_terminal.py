"""The browser terminal of `dashboard --terminal` (design dashboard_chat X1 to X10): the names, the link and `ttyd`'s
launch, the wrapper, the real tmux and `ttyd`, the dashboard's start and end of `ttyd`, and the Chat tab's link.

No test starts a provider CLI: a session's command is a stand-in on `closed_path(...)`. The real tmux runs only on a
private server under a short `TMUX_TMPDIR`, and the real `ttyd` only on a loopback port the test picks; each test ends
what it started. Refusals and questions are read by their code or by what was started, never by their wording.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import orchestrator
from orchestrator.dashboard import terminal
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests.dashboard_html import chat
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli
from tests.test_dashboard_chat_tab import (BYPASS, CLAUDE_ID, CLAUDE_STREAM, _names, _tab, ended,  # noqa: F401
                                           live)
from tests.test_workflow_evaluated_dashboard_previews import _agent_turn_run
from tests.workflow_evaluated_phased_helpers import (public_case, public_cli, public_phased_cleanup,  # noqa: F401
                                                     public_run_root)

NAME = re.compile(r"orc-chat-[0-9a-f]{16}")
REQUEST = re.compile(r"[A-Za-z0-9._-]{1,128}")
PATH = "0123456789abcdef0123456789abcdef"
ROOTS = [Path("/work/one"), Path("/work/two")]


# T6.1: the names, the link and ttyd's launch (X2 to X4, X6)

def test_name_of_a_session_depends_on_root_run_step_and_session_id():
    base = (Path("/w"), "run-1", "step", ["claude", "--resume", CLAUDE_ID, "--fork-session"])
    other_id = ["claude", "--resume", CLAUDE_ID.replace("0", "1"), "--fork-session"]
    variants = [(Path("/v"), *base[1:]), (base[0], "run-2", *base[2:]), (*base[:2], "step2", base[3]),
                (*base[:3], other_id)]
    names = {terminal.session_name(*variant) for variant in [base, *variants]}
    assert (len(names), terminal.session_name(*base) == terminal.session_name(*base),
            all(NAME.fullmatch(name) for name in names)) == (5, True, True)


def test_name_of_a_session_reads_the_id_where_interactive_continue_puts_it():
    claude = terminal.session_name(Path("/w"), "r", "s", ["claude", "--resume", "A", "--fork-session"])
    codex = terminal.session_name(Path("/w"), "r", "s", ["codex", "fork", "A"])
    agy = terminal.session_name(Path("/w"), "r", "s", ["agy", "--conversation", "A"])
    assert claude == codex == agy


def test_name_of_the_ended_kit_call_uses_the_session_id_of_its_continue_command(ended):
    kit, run_root = ended
    identity = _names(run_root)["item0"]
    (command,) = chat(_tab(kit.ws, run_root, identity))["commands"]
    argv = command[3:]
    assert terminal.session_name(kit.ws.resolve(), run_root.name, identity, argv) == terminal.session_name(
        kit.ws.resolve(), run_root.name, identity, ["claude", "--resume", CLAUDE_ID, "--fork-session"])


def test_link_carries_three_request_values_inside_the_pattern():
    identity = ("step+&;%" * 50)[:400]
    link = terminal.link(4321, PATH, "w0", "20261130T000000Z-abc123", identity)
    parts = urlsplit(link)
    values = parse_qs(parts.query, keep_blank_values=True)
    assert (f"{parts.scheme}://{parts.netloc}{parts.path}", list(values), len(values["arg"]),
            all(REQUEST.fullmatch(value) for value in values["arg"]),
            values["arg"][2] == terminal.step_digest(identity)) == (
        f"http://127.0.0.1:4321/{PATH}/", ["arg"], 3, True, True)


def test_link_step_digest_is_32_hexadecimal_digits_of_the_identity_s_sha256():
    import hashlib
    identity = "root/step#1"
    assert terminal.step_digest(identity) == hashlib.sha256(identity.encode()).hexdigest()[:32]


def test_link_is_none_for_a_run_directory_outside_the_pattern():
    assert [terminal.link(1, PATH, "w0", run, "s") for run in ("a b", "x;", "", "r" * 129)] == [None] * 4


def test_launch_argument_list_is_x2_s_word_for_word():
    roots = json.dumps([str(root) for root in ROOTS])
    assert terminal.ttyd_argv(4321, PATH, "secret", ROOTS) == [
        "ttyd", "-d", "1", "-i", "lo", "-p", "4321", "-b", f"/{PATH}", "-c", "orc:secret", "-O", "-a", "-W",
        "-t", "disableLeaveAlert=true", "-t", "disableReconnect=true", "-t", f"titleFixed={terminal.TITLE}",
        sys.executable, "-P", "-m", "orchestrator.dashboard.terminal", roots]


def test_launch_environment_imports_this_package_and_carries_no_result_locator():
    environ = {"HOME": "/home/x", "PYTHONPATH": "/elsewhere", "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": "/run/out.json"}
    env = terminal.ttyd_env(environ)
    assert env == {"HOME": "/home/x", "PYTHONPATH": str(Path(orchestrator.__file__).parent.parent)}


# T6.2: the wrapper (X4 to X6), under a pseudo-terminal, with a stand-in `tmux` on a closed PATH

STAND_IN_TMUX = r'''import json, os, sys, time
from pathlib import Path
control = Path(os.environ["STAND_IN_TMUX"])
with (control / "calls.jsonl").open("a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}) + "\n")
if "has-session" in sys.argv:
    (control / "asked").write_text("")
    deadline = time.monotonic() + 30
    while (control / "hold").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    sys.exit(0 if (control / "session").exists() else 1)
'''
REFUSAL = re.compile(rb"refused: ([a-z_]+)")


class Pty:
    """A process under a pseudo-terminal that is its controlling terminal; its output is drained by a thread."""

    def __init__(self, argv, *, env, cwd, stdin=None):
        import fcntl
        import struct
        import subprocess
        import termios
        import threading
        self.master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        controlling = (lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) if stdin is None else None
        self.process = subprocess.Popen(argv, stdin=slave if stdin is None else stdin, stdout=slave, stderr=slave,
                                        env=env, cwd=cwd, start_new_session=True, preexec_fn=controlling)
        os.close(slave)
        self.output = b""
        self._reader = threading.Thread(target=self._drain, daemon=True)
        self._reader.start()

    def _drain(self):
        while True:
            try:
                data = os.read(self.master, 4096)
            except OSError:
                return
            if not data:
                return
            self.output += data

    def wait_for(self, needle: bytes, timeout: float = 30) -> None:
        import time
        deadline = time.monotonic() + timeout
        while needle not in self.output:
            assert time.monotonic() < deadline, f"{needle!r} not seen in {self.output[-2000:]!r}"
            time.sleep(0.02)

    def write(self, data: bytes) -> None:
        os.write(self.master, data)

    def finish(self, timeout: float = 30) -> int:
        """Wait for the process to exit; then close the terminal and return its status."""
        status = self.process.wait(timeout=timeout)
        self._reader.join(timeout=5)
        self.close()
        return status

    def close(self) -> None:
        if self.master is not None:
            os.close(self.master)
            self.master = None

    def kill(self) -> None:
        import signal
        self.close()
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=10)


def _wrapper_env(bin_dir: Path, **extra: str) -> dict[str, str]:
    from tests.agent_session_shims import closed_path
    from tests.stand_in_kit import REPO
    base = {name: value for name, value in os.environ.items()
            if name not in {"PYTHONPATH", "TMUX", "TMUX_PANE", terminal.LOCATOR}}
    return {**base, "PATH": closed_path(bin_dir), "PYTHONPATH": str(REPO), "TERM": "xterm", **extra}


@pytest.fixture
def tmux_stand_in(tmp_path):
    """A stand-in `tmux` first on a closed PATH: it records each call and answers `has-session` from its control
    directory (`session` present: exists; `hold` present: wait before answering)."""
    bin_dir, control = tmp_path / "tmux-bin", tmp_path / "tmux-control"
    for directory in (bin_dir, control):
        directory.mkdir()
    (bin_dir / "tmux").write_text(f"#!{sys.executable}\n" + STAND_IN_TMUX)
    (bin_dir / "tmux").chmod(0o700)
    return bin_dir, control


def _calls(control: Path) -> list[dict]:
    path = control / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _started(control: Path) -> list[list[str]]:
    return [call["argv"] for call in _calls(control) if "new-session" in call["argv"]]


def _spawn(roots, request, tmux_stand_in, *, cwd, stdin=None, **extra) -> Pty:
    bin_dir, control = tmux_stand_in
    argv = [sys.executable, "-P", "-m", terminal.MODULE, json.dumps([str(root) for root in roots]), *request]
    return Pty(argv, env=_wrapper_env(bin_dir, STAND_IN_TMUX=str(control), **extra), cwd=cwd, stdin=stdin)


def _request(run_root: Path, identity: str) -> list[str]:
    return ["w0", run_root.name, terminal.step_digest(identity)]


def _refusal(process: Pty) -> tuple[int, list[bytes]]:
    status = process.finish()
    return status, REFUSAL.findall(process.output)


@pytest.mark.parametrize("request_values", [
    [], ["w0", "RUN"], ["w0", "RUN", "DIGEST", "extra"], ["a;", "RUN", "DIGEST"], ["w0", "../x", "DIGEST"], ["", "RUN", "DIGEST"], ["w0", "r" * 129, "DIGEST"],
    ["w0", "RUN", "abc"], ["w0", "RUN", "g" * 32], ["w0", "RUN", "D" * 32]],
    ids=["zero", "two", "four", "semicolon", "traversal", "empty", "129-bytes", "short-digest",
         "not-hex", "upper-hex"])
def test_wrapper_refuses_a_request_outside_the_rule_and_starts_nothing(ended, tmux_stand_in, request_values):
    kit, run_root = ended
    digest = terminal.step_digest(_names(run_root)["item0"])
    request = [{"RUN": run_root.name, "DIGEST": digest}.get(value, value) for value in request_values]
    process = _spawn([kit.ws], request, tmux_stand_in, cwd=kit.ws)
    status, codes = _refusal(process)
    echoed = [value for value in request if len(value) > 2 and value.encode() in process.output]
    assert (status, codes, echoed, _calls(tmux_stand_in[1])) == (2, [b"arguments"], [], [])


@pytest.mark.parametrize(("request_values", "code"), [
    (["w9", "RUN", "DIGEST"], b"unknown_run"), (["w0", "no-such-run", "DIGEST"], b"unknown_run"),
    (["--help", "RUN", "DIGEST"], b"unknown_run"), (["w0", "-L", "DIGEST"], b"unknown_run"),
    (["w0", "RUN", "0" * 32], b"unknown_step")], ids=["workspace", "run", "help", "option", "step"])
def test_wrapper_refuses_an_unknown_workspace_run_or_step(ended, tmux_stand_in, request_values, code):
    kit, run_root = ended
    digest = terminal.step_digest(_names(run_root)["item0"])
    request = [{"RUN": run_root.name, "DIGEST": digest}.get(value, value) for value in request_values]
    status, codes = _refusal(_spawn([kit.ws], request, tmux_stand_in, cwd=kit.ws))
    assert (status, codes, _calls(tmux_stand_in[1])) == (2, [code], [])


@pytest.mark.parametrize("name", ["item3", "item4", "serial"])
def test_wrapper_refuses_an_ended_row_without_a_continue_command(ended, tmux_stand_in, name):
    kit, run_root = ended
    process = _spawn([kit.ws], _request(run_root, _names(run_root)[name]), tmux_stand_in, cwd=kit.ws)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"no_session_id"], [])


def test_wrapper_refuses_a_live_call(live, tmux_stand_in):
    kit, run_root = live
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"run_without_chat"], [])


def test_wrapper_refuses_an_agent_turn(tmp_path, monkeypatch, tmux_stand_in):
    run_root = _agent_turn_run(tmp_path, monkeypatch)
    identity = next(identity for identity, row in load_evaluated_view(run_root)["steps"].items()
                    if row["effect_class"] == "agent_turn")
    process = _spawn([tmp_path], _request(run_root, identity), tmux_stand_in, cwd=tmp_path)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"agent_turn"], [])


def test_wrapper_refuses_a_phased_row(tmp_path, tmux_stand_in):
    case = public_case(tmp_path)
    result = public_cli(case, case[0])
    assert result.returncode == 0, result.stdout + result.stderr
    run_root = public_run_root(tmp_path)
    identity = next(identity for identity, row in load_evaluated_view(run_root)["steps"].items()
                    if row["effect_class"] == "provider_phased")
    process = _spawn([tmp_path], _request(run_root, identity), tmux_stand_in, cwd=tmp_path)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"no_session_id"], [])


@pytest.mark.parametrize("change", ["missing", "symlink-outside"])
def test_wrapper_refuses_a_launch_directory_outside_the_workspace(ended, tmux_stand_in, tmp_path, change):
    kit, run_root = ended
    directory = kit.ws / "reviews" / "item0"
    aside = directory.with_name("item0-aside")
    directory.rename(aside)
    if change == "symlink-outside":
        (tmp_path / "outside").mkdir()
        directory.symlink_to(tmp_path / "outside")
    try:
        process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
        result = (*_refusal(process), _calls(tmux_stand_in[1]))
    finally:
        if directory.is_symlink():
            directory.unlink()
        aside.rename(directory)
    assert result == (2, [b"launch_directory"], [])


def test_wrapper_refuses_an_input_that_is_a_pipe(ended, tmux_stand_in):
    import subprocess
    kit, run_root = ended
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws,
                     stdin=subprocess.PIPE)
    process.process.stdin.close()
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"not_a_terminal"], [])


@pytest.mark.parametrize("answer", [b"\r", b"n\r", b"yes\r", b"Y\r", b"\x04"], ids=["enter", "n", "yes", "Y", "eof"])
def test_wrapper_without_a_session_starts_nothing_without_y_and_enter(ended, tmux_stand_in, answer):
    kit, run_root = ended
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    try:
        process.wait_for(CLAUDE_ID.encode())        # the question shows the command, which holds the session id
        process.write(answer)
        status = process.finish()
    finally:
        process.kill()
    assert (status, REFUSAL.findall(process.output), _started(tmux_stand_in[1])) == (1, [], [])


def test_wrapper_y_and_enter_typed_before_the_question_start_nothing(ended, tmux_stand_in):
    kit, run_root = ended
    control = tmux_stand_in[1]
    (control / "hold").write_text("")
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    try:
        import time
        deadline = time.monotonic() + 30
        while not (control / "asked").exists():
            assert time.monotonic() < deadline and process.process.poll() is None
            time.sleep(0.02)
        process.write(b"y\r")       # while the wrapper asks tmux whether the session exists
        time.sleep(0.2)
        (control / "hold").unlink()
        process.wait_for(CLAUDE_ID.encode())
        time.sleep(0.2)
        process.write(b"\x04")
        status = process.finish()
    finally:
        process.kill()
    assert (status, _started(control)) == (1, [])


def _start_after_y(kit, run_root, name, tmux_stand_in, **extra) -> tuple[Pty, dict]:
    identity = _names(run_root)[name]
    (shown,) = chat(_tab(kit.ws, run_root, identity))["commands"]
    process = _spawn([kit.ws], _request(run_root, identity), tmux_stand_in, cwd=kit.ws, **extra)
    try:
        process.wait_for(terminal.session_id(shown[3:]).encode())
        process.write(b"y\r")
        status = process.finish()
    finally:
        process.kill()
    assert status == 0, process.output
    (call,) = [call for call in _calls(tmux_stand_in[1]) if "new-session" in call["argv"]]
    return process, call


@pytest.mark.parametrize("name", ["item0", "item1", "item2"])
def test_wrapper_y_and_enter_start_the_displayed_command_in_its_directory(ended, tmux_stand_in, name):
    kit, run_root = ended
    identity = _names(run_root)[name]
    (shown,) = chat(_tab(kit.ws, run_root, identity))["commands"]
    _process, call = _start_after_y(kit, run_root, name, tmux_stand_in)
    session = terminal.session_name(kit.ws.resolve(), run_root.name, identity, shown[3:])
    expected = ["-L", "orc-chat", "start-server", ";", "set-option", "-g", "remain-on-exit", "failed", ";",
                "new-session", "-A", "-s", session, "--", "env", "-u", terminal.LOCATOR, *shown[3:]]
    bypass = [word for word in call["argv"] if any(flag in word.lower() for flag in BYPASS)]
    assert (call["argv"], call["cwd"], "PYTHONPATH" in call["env"], bypass) == (expected, shown[1], False, [])


def test_wrapper_with_a_session_attaches_without_a_question(ended, tmux_stand_in):
    kit, run_root = ended
    (tmux_stand_in[1] / "session").write_text("")
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    status = process.finish()
    assert (status, CLAUDE_ID.encode() in process.output, len(_started(tmux_stand_in[1]))) == (0, False, 1)


def test_wrapper_prints_a_directory_name_without_its_escape_character(tmp_path, tmux_stand_in):
    kit = build_kit(tmp_path / "e\x1b[31mx", ("claude",), metered=True)
    kit.plan({"item0": "replay", "serial": "lines"})
    kit.stream("item0", CLAUDE_STREAM.encode())
    for name in ("item0", "serial"):
        kit.release(name)
    run = start_cli(kit, *RUN)
    try:
        _out, err = run.communicate(timeout=120)
        assert run.returncode == 0, err
    finally:
        kill_call_processes(kit)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    try:
        process.wait_for(CLAUDE_ID.encode())
        process.write(b"\x04")
        process.finish()
    finally:
        process.kill()
    assert (b"[31mx" in process.output, b"\x1b[31m" in process.output) == (True, False)
