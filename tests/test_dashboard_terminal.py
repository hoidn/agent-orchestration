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
from urllib.parse import parse_qs, quote, urlsplit

import pytest

import orchestrator
from orchestrator.dashboard import terminal
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests.dashboard_html import chat
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli
from tests.test_dashboard_chat_tab import (BYPASS, CLAUDE_ID, CLAUDE_STREAM, _names, _state, _tab, ended,  # noqa: F401
                                           interactive_live, interactive_live_codex, live, phased_live)
from tests.test_workflow_evaluated_dashboard_previews import _agent_turn_run
from tests.test_workflow_evaluated_interactive_turn import homes  # noqa: F401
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


CLAUDE_SESSION = {name: f"value-of-{name}" for name in (
    "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_PID", "CLAUDE_EFFORT")}


def test_launch_environment_drops_the_variables_of_a_claude_code_session():
    environ = {**CLAUDE_SESSION, "CLAUDE_CODE_NOT_YET_KNOWN": "x", "CLAUDE_CONFIG_DIR": "/home/x/.claude", "HOME": "/h"}
    env = terminal.ttyd_env(environ)
    assert sorted(name for name in env if name != "PYTHONPATH") == ["CLAUDE_CONFIG_DIR", "HOME"]


def test_launch_session_command_unsets_the_locator_and_every_known_claude_code_variable():
    assert set(terminal.SESSION_UNSET) == {terminal.LOCATOR, *CLAUDE_SESSION}


def test_launch_environment_imports_this_package_and_carries_no_result_locator():
    environ = {"HOME": "/home/x", "PYTHONPATH": "/elsewhere", "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": "/run/out.json"}
    env = terminal.ttyd_env(environ)
    assert env == {"HOME": "/home/x", "PYTHONPATH": str(Path(orchestrator.__file__).parent.parent)}


# T6.2: the wrapper (X4 to X6), under a pseudo-terminal, with a stand-in `tmux` on a closed PATH

STAND_IN_TMUX = r'''import json, os, sys, time
from pathlib import Path
control = Path(os.environ["STAND_IN_TMUX"])
with (control / "calls.jsonl").open("a") as log:
    log.write(json.dumps({"argv0": sys.argv[0], "argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)})
              + "\n")
if "has-session" in sys.argv:
    (control / "asked").write_text("")
    deadline = time.monotonic() + 30
    while (control / "hold").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    sys.exit(0 if (control / "session").exists() else 1)
'''
REFUSAL = re.compile(rb"refused: ([a-z_]+)")


class Pty:
    """A process under a pseudo-terminal that is its controlling terminal; its output is drained by a thread. Every
    one is killed after its test (`_end_every_pty`)."""

    opened: list["Pty"] = []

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
        Pty.opened.append(self)
        self.output = b""
        self._closing = threading.Event()
        self._reader = threading.Thread(target=self._drain, daemon=True)
        self._reader.start()

    def _drain(self):
        import select
        master = self.master
        poll = select.poll()
        poll.register(master, select.POLLIN)
        while not self._closing.is_set():
            if not poll.poll(50):
                continue
            try:
                data = os.read(master, 4096)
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
            # A blocked read holds the master open even after another thread closes its descriptor.
            self._closing.set()
            self._reader.join(timeout=5)
            assert not self._reader.is_alive()
            os.close(self.master)
            self.master = None

    def kill(self) -> None:
        import signal
        self.close()
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=10)


@pytest.fixture(autouse=True)
def _end_every_pty():
    yield
    while Pty.opened:
        Pty.opened.pop().kill()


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


def _replace_launch_directory(directory: Path, change: str, tmp_path: Path) -> Path:
    """Move `directory` aside and leave in its place nothing, a symlink to an outside directory or a regular file;
    return where it went."""
    aside = directory.with_name(directory.name + "-aside")
    directory.rename(aside)
    if change == "symlink-outside":
        (tmp_path / "outside").mkdir()
        directory.symlink_to(tmp_path / "outside")
    if change == "regular-file":
        directory.write_text("not a directory\n")
    return aside


def _restore_launch_directory(directory: Path, aside: Path) -> None:
    if directory.is_symlink() or directory.is_file():
        directory.unlink()
    aside.rename(directory)


@pytest.mark.parametrize("change", ["missing", "symlink-outside", "regular-file"])
def test_wrapper_refuses_a_launch_directory_missing_or_reached_through_a_symlink(ended, tmux_stand_in, tmp_path,
                                                                                  change):
    kit, run_root = ended
    directory = kit.ws / "reviews" / "item0"
    aside = _replace_launch_directory(directory, change, tmp_path)
    try:
        process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
        result = (*_refusal(process), _calls(tmux_stand_in[1]))
    finally:
        _restore_launch_directory(directory, aside)
    assert result == (2, [b"launch_directory"], [])


def test_wrapper_refuses_a_launch_directory_swapped_for_a_symlink_after_its_check(ended, tmux_stand_in, tmp_path):
    kit, run_root = ended
    directory = kit.ws / "reviews" / "item0"
    aside = directory.with_name("item0-aside")
    (tmp_path / "outside").mkdir()
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    try:
        process.wait_for(CLAUDE_ID.encode())        # the question: the directory has been checked
        directory.rename(aside)
        directory.symlink_to(tmp_path / "outside")
        process.write(b"y\r")
        result = (*_refusal(process), _started(tmux_stand_in[1]))
    finally:
        if directory.is_symlink():
            directory.unlink()
        if aside.exists():
            aside.rename(directory)
    assert result == (2, [b"launch_directory"], [])


def test_wrapper_executes_the_tmux_found_before_it_enters_the_launch_directory(ended, tmux_stand_in):
    kit, run_root = ended
    bin_dir, control = tmux_stand_in
    planted = kit.ws / "reviews" / "item0" / "tmux"
    marker = control / "planted-tmux-ran"
    planted.write_text(f"#!/bin/sh\ntouch {marker}\n")
    planted.chmod(0o700)
    try:
        env_path = os.pathsep.join([".", _wrapper_env(bin_dir)["PATH"]])
        _process, call = _start_after_y(kit, run_root, "item0", tmux_stand_in, PATH=env_path)
    finally:
        planted.unlink()
    assert (marker.exists(), call["argv"][:2]) == (False, ["-L", "orc-chat"])


def test_wrapper_refuses_when_tmux_is_not_on_path(ended, tmux_stand_in):
    kit, run_root = ended
    python_only = os.path.dirname(sys.executable)
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws,
                     PATH=python_only)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"no_tmux"], [])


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
    unset = [word for name in terminal.SESSION_UNSET for word in ("-u", name)]
    expected = ["-L", "orc-chat", "new-session", "-A", "-s", session, "--", "env", *unset, "sh", "-c",
                terminal.SESSION_TAIL, "sh", shown[1], *shown[3:]]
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


# T6.3: the real programs (X2, X3, X6 to X9). No new behavior: what T6.1 and T6.2 build, against the real tmux on a
# private server and the real `ttyd` on a loopback port, each skipped where its program is missing.

STAND_IN_CLAUDE = r'''import json, os, sys
from pathlib import Path
control = Path(os.environ["STAND_IN_CLAUDE"])
with (control / "claude-calls.jsonl").open("a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}) + "\n")
print("stand-in ready", flush=True)
sys.stdin.readline()
if (control / "fail").exists():
    print("stand-in error: this CLI refused to continue", file=sys.stderr, flush=True)
    sys.exit(3)
'''


@pytest.fixture
def real_tmux(tmp_path):
    """The real tmux on a private server: `TMUX_TMPDIR` a short private directory, `HOME` an empty one; a stand-in
    `claude` that records its call and waits for a line (with `fail` in its control directory, it then prints an
    error and exits 3). Ends with `kill-server`, also when the test fails."""
    import shutil
    import subprocess
    import tempfile
    if shutil.which("tmux") is None:
        pytest.skip("tmux is not installed")
    socket_dir = Path(tempfile.mkdtemp(prefix="t", dir="/tmp/claude-1000" if Path("/tmp/claude-1000").is_dir()
                                       else None))
    socket_dir.chmod(0o700)
    bin_dir, control, home = tmp_path / "claude-bin", tmp_path / "claude-control", tmp_path / "home"
    for directory in (bin_dir, control, home):
        directory.mkdir()
    (bin_dir / "claude").write_text(f"#!{sys.executable}\n" + STAND_IN_CLAUDE)
    (bin_dir / "claude").chmod(0o700)
    env = {"TMUX_TMPDIR": str(socket_dir), "HOME": str(home), "XDG_CONFIG_HOME": str(home),
           "STAND_IN_CLAUDE": str(control)}
    tmux_env = {name: value for name, value in {**_wrapper_env(bin_dir), **env}.items() if name != "PYTHONPATH"}
    try:
        yield bin_dir, control, env, tmux_env
    finally:
        subprocess.run(["tmux", "-L", terminal.SERVER, "kill-server"], env=tmux_env, capture_output=True, check=False)
        shutil.rmtree(socket_dir, ignore_errors=True)


def _tmux(tmux_env, *args):
    import subprocess
    return subprocess.run(["tmux", "-L", terminal.SERVER, *args], env=tmux_env, capture_output=True, text=True,
                          check=False)


def _real_wrapper(kit, run_root, identity, real_tmux, **extra) -> Pty:
    bin_dir, _control, env, _tmux_env = real_tmux
    argv = [sys.executable, "-P", "-m", terminal.MODULE, json.dumps([str(kit.ws)]), *_request(run_root, identity)]
    return Pty(argv, env={**_wrapper_env(bin_dir), **env, **extra}, cwd=kit.ws)


def _until(predicate, what: str, timeout: float = 30):
    import time
    deadline = time.monotonic() + timeout
    while not (found := predicate()):
        assert time.monotonic() < deadline, f"{what} not reached"
        time.sleep(0.05)
    return found


def _launches(control: Path) -> list[dict]:
    path = control / "claude-calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _hang_up(process: Pty) -> None:
    """Close the client's terminal, as `ttyd` does when its browser tab closes, and wait for the client to go."""
    import subprocess
    process.close()
    try:
        process.process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        raise


def test_hang_up_an_idle_terminal_without_more_output(tmp_path):
    import signal
    child = "import pathlib, signal; pathlib.Path('ready').touch(); signal.pause()"
    process = Pty([sys.executable, "-c", child], env=_wrapper_env(tmp_path), cwd=tmp_path)
    _until((tmp_path / "ready").is_file, "silent child ready")
    _hang_up(process)
    assert process.process.returncode == -signal.SIGHUP


def _answer_yes(process: Pty, session: str) -> None:
    process.wait_for(session.encode())
    process.write(b"y\r")


def _row(kit, run_root):
    identity = _names(run_root)["item0"]
    (shown,) = chat(_tab(kit.ws, run_root, identity))["commands"]
    return identity, shown, terminal.session_name(kit.ws.resolve(), run_root.name, identity, shown[3:])


def test_session_survives_a_hangup_and_a_second_wrapper_attaches_without_a_launch(ended, real_tmux):
    from tests.test_workflow_evaluated_invalidate import _tree_bytes
    kit, run_root = ended
    _bin, control, _env, tmux_env = real_tmux
    identity, shown, session = _row(kit, run_root)
    before = _tree_bytes(run_root)
    first = _real_wrapper(kit, run_root, identity, real_tmux)
    _answer_yes(first, CLAUDE_ID)
    (launch,) = _until(lambda: _launches(control), "the stand-in's launch")
    _hang_up(first)
    alive_after_hangup = _tmux(tmux_env, "has-session", "-t", f"={session}").returncode
    second = _real_wrapper(kit, run_root, identity, real_tmux)
    second.wait_for(b"stand-in ready")
    assert ((launch["argv"], launch["cwd"]), alive_after_hangup, CLAUDE_ID.encode() in second.output,
            len(_launches(control)), _tree_bytes(run_root) == before) == ((shown[4:], shown[1]), 0, False, 1, True)


def test_session_is_gone_when_its_cli_exits_0_and_the_next_start_asks_again(ended, real_tmux):
    kit, run_root = ended
    _bin, control, _env, tmux_env = real_tmux
    identity, _shown, session = _row(kit, run_root)
    first = _real_wrapper(kit, run_root, identity, real_tmux)
    _answer_yes(first, CLAUDE_ID)
    _until(lambda: _launches(control), "the stand-in's launch")
    first.wait_for(b"stand-in ready")
    _tmux(tmux_env, "send-keys", "-t", f"={session}:", "Enter")
    _until(lambda: _tmux(tmux_env, "has-session", "-t", f"={session}").returncode != 0, "the session's end", 10)
    second = _real_wrapper(kit, run_root, identity, real_tmux)
    second.wait_for(CLAUDE_ID.encode())
    second.write(b"\x04")
    assert (second.finish(), len(_launches(control))) == (1, 1)


def _screen(tmux_env, session: str) -> str:
    return _tmux(tmux_env, "capture-pane", "-p", "-t", f"={session}:").stdout


def _closes_on_enter(tmux_env, session: str) -> bool:
    _tmux(tmux_env, "send-keys", "-t", f"={session}:", "Enter")
    return bool(_until(lambda: _tmux(tmux_env, "has-session", "-t", f"={session}").returncode != 0,
                       "the session's end", 10))


def test_session_of_a_failed_cli_keeps_its_error_and_status_until_enter(ended, real_tmux):
    kit, run_root = ended
    _bin, control, _env, tmux_env = real_tmux
    (control / "fail").write_text("")
    identity, _shown, session = _row(kit, run_root)
    first = _real_wrapper(kit, run_root, identity, real_tmux)
    _answer_yes(first, CLAUDE_ID)
    _until(lambda: _launches(control), "the stand-in's launch")
    first.wait_for(b"stand-in ready")
    _tmux(tmux_env, "send-keys", "-t", f"={session}:", "Enter")
    screen = _until(lambda: "exited with status 3" in (text := _screen(tmux_env, session)) and text, "the status")
    _hang_up(first)
    second = _real_wrapper(kit, run_root, identity, real_tmux)
    second.wait_for(b"exited with status 3")
    asked = CLAUDE_ID.encode() in second.output
    _hang_up(second)
    kept = _tmux(tmux_env, "has-session", "-t", f"={session}").returncode
    closed = _closes_on_enter(tmux_env, session)
    third = _real_wrapper(kit, run_root, identity, real_tmux)
    third.wait_for(CLAUDE_ID.encode())
    third.write(b"\x04")
    third.finish()
    assert ("stand-in error" in screen, asked, kept, closed, len(_launches(control))) == (True, False, 0, True, 1)


def test_session_of_a_cli_that_is_not_installed_shows_status_127_until_enter(ended, real_tmux):
    import shutil
    kit, run_root = ended
    bin_dir, control, env, tmux_env = real_tmux
    (bin_dir / "claude").unlink()
    assert shutil.which("claude", path=_wrapper_env(bin_dir)["PATH"]) is None     # no real CLI is reachable
    identity, _shown, session = _row(kit, run_root)
    first = _real_wrapper(kit, run_root, identity, real_tmux)
    _answer_yes(first, CLAUDE_ID)
    screen = _until(lambda: "exited with status 127" in (text := _screen(tmux_env, session)) and text, "the status")
    _hang_up(first)
    assert ("exited with status 127" in screen, _closes_on_enter(tmux_env, session)) == (True, True)


def test_session_tail_passes_a_hostile_word_as_one_argument_and_runs_nothing(real_tmux, tmp_path):
    bin_dir, control, env, tmux_env = real_tmux
    marker = tmp_path / "pwned"
    word = f'a b "c" \'d\' $(touch {marker}) `touch {marker}` ; touch {marker} $HOME'
    process = Pty(terminal.session_argv("orc-chat-0123456789abcdef", tmp_path, [str(bin_dir / "claude"), word]),
                  env={**_wrapper_env(bin_dir), **env}, cwd=tmp_path)
    (launch,) = _until(lambda: _launches(control), "the stand-in's launch")
    process.wait_for(b"stand-in ready")
    closed = _closes_on_enter(tmux_env, "orc-chat-0123456789abcdef")
    assert (launch["argv"], marker.exists(), closed) == ([word], False, True)


@pytest.mark.parametrize("holder", ["wrapper", "server"])
def test_session_command_carries_no_locator_no_claude_code_variable_and_no_wrapper_pythonpath(ended, real_tmux,
                                                                                               holder):
    kit, run_root = ended
    _bin, control, _env, tmux_env = real_tmux
    identity, _shown, session = _row(kit, run_root)
    inherited = {terminal.LOCATOR: "/run/out.json", **CLAUDE_SESSION}
    if holder == "server":      # an earlier client that had them starts the server
        _tmux({**tmux_env, **inherited}, "new-session", "-d", "-s", "other", "sleep", "600")
    process = _real_wrapper(kit, run_root, identity, real_tmux, **(inherited if holder == "wrapper" else {}))
    _answer_yes(process, CLAUDE_ID)
    (launch,) = _until(lambda: _launches(control), "the stand-in's launch")
    assert ([name for name in inherited if name in launch["env"]], "PYTHONPATH" in launch["env"]) == ([], False)


STAND_IN_COMMAND = r'''import json, os, sys, time
from pathlib import Path
control = Path(os.environ["STAND_IN_COMMAND"])
with (control / "command-calls.jsonl").open("a") as log:
    log.write(json.dumps({"argv": sys.argv[1:]}) + "\n")
print("stand-in command", flush=True)
time.sleep(30)
'''


def _free_port() -> int:
    import socket
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def real_ttyd(tmp_path):
    """The real `ttyd` started with T6.1's argument list on a free loopback port, the wrapper replaced by a stand-in
    command that records its arguments; its output in `ttyd.log`. Ended (and its port closed) after the test."""
    import secrets
    import shutil
    import subprocess
    import time
    if shutil.which("ttyd") is None:
        pytest.skip("ttyd is not installed")
    control = tmp_path / "command-control"
    control.mkdir()
    command = tmp_path / "stand-in-command"
    command.write_text(f"#!{sys.executable}\n" + STAND_IN_COMMAND)
    command.chmod(0o700)
    port, path, password = _free_port(), secrets.token_hex(16), secrets.token_urlsafe(32)
    argv = terminal.ttyd_argv(port, path, password, [tmp_path / "ws"])
    cut = argv.index(sys.executable)
    argv = [*argv[:cut], str(command), argv[-1]]
    log = (tmp_path / "ttyd.log").open("wb")
    process = subprocess.Popen(argv, env={**terminal.ttyd_env(os.environ), "STAND_IN_COMMAND": str(control)},
                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        _until(lambda: _http(port, f"/{path}/")[0] == 401 or process.poll() is not None, "ttyd's start", 10)
        assert process.poll() is None, (tmp_path / "ttyd.log").read_bytes()
        yield {"port": port, "path": path, "password": password, "control": control, "log": tmp_path / "ttyd.log",
               "roots": argv[-1]}
    finally:
        import signal
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=10)
        log.close()
        time.sleep(0.1)


def _basic(password: str) -> str:
    import base64
    return "Basic " + base64.b64encode(f"{terminal.USER}:{password}".encode()).decode()


def _http(port: int, target: str, authorization: str | None = None):
    import http.client
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", target, headers={"Authorization": authorization} if authorization else {})
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    except OSError:
        return None, {}, b""
    finally:
        connection.close()


def _handshake(port: int, target: str, *, origin: str | None, authorization: str | None):
    """A websocket handshake written by hand; the status of the answer (None for no answer) and the open socket."""
    import base64
    import socket
    connection = socket.create_connection(("127.0.0.1", port), timeout=3)
    lines = [f"GET {target} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Upgrade: websocket", "Connection: Upgrade",
             f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}", "Sec-WebSocket-Version: 13",
             "Sec-WebSocket-Protocol: tty"]
    lines += [f"Origin: {origin}"] if origin is not None else []
    lines += [f"Authorization: {authorization}"] if authorization is not None else []
    connection.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
    answer = b""
    try:
        while b"\r\n\r\n" not in answer:
            chunk = connection.recv(4096)
            if not chunk:
                break
            answer += chunk
    except OSError:
        pass
    match = re.match(rb"HTTP/1\.1 (\d{3})", answer)
    return (int(match[1]) if match else None), connection


def _send_frame(connection, payload: bytes) -> None:
    """One masked binary websocket frame (payload under 126 bytes)."""
    mask = os.urandom(4)
    connection.sendall(bytes([0x82, 0x80 | len(payload)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def test_ttyd_answers_401_without_the_password_and_404_outside_its_base_path(real_ttyd):
    port, path, auth = real_ttyd["port"], real_ttyd["path"], _basic(real_ttyd["password"])
    without = [_http(port, target) for target in (f"/{path}/", "/", f"/{path}")]
    assert ([status for status, _, _ in without], [headers.get("WWW-Authenticate") for _, headers, _ in without],
            _http(port, f"/{path}/", auth)[0], _http(port, "/", auth)[0], _http(port, "/token", auth)[0]) == (
        [401] * 3, ['Basic realm="ttyd"'] * 3, 200, 404, 404)


@pytest.mark.parametrize(("origin", "where", "expected"), [
    ("same", "base", 101), (None, "base", None), ("http://evil.example:80", "base", None), ("null", "base", None),
    ("same", "root", None)], ids=["same-origin", "missing", "foreign", "null", "outside-base-path"])
def test_ttyd_websocket_needs_the_base_path_and_its_own_origin(real_ttyd, origin, where, expected):
    port, path = real_ttyd["port"], real_ttyd["path"]
    target = f"/{path}/ws" if where == "base" else "/ws"
    status, connection = _handshake(port, target, origin=f"http://127.0.0.1:{port}" if origin == "same" else origin,
                                    authorization=_basic(real_ttyd["password"]))
    connection.close()
    assert (status == 101) == (expected == 101)


def test_ttyd_hands_the_link_s_three_values_to_the_command_decoded(real_ttyd):
    port, path, password = real_ttyd["port"], real_ttyd["path"], real_ttyd["password"]
    link = terminal.link(port, path, "w0", "20261130T000000Z-abc123", "root/step+&;%")
    query = urlsplit(link).query
    token = json.loads(_http(port, f"/{path}/token", _basic(password))[2])["token"]
    status, connection = _handshake(port, f"/{path}/ws?{query}", origin=f"http://127.0.0.1:{port}",
                                    authorization=_basic(password))
    try:
        _send_frame(connection, json.dumps({"AuthToken": token, "columns": 80, "rows": 24}).encode())
        calls = _until(lambda: _calls_of(real_ttyd["control"]), "the stand-in command")
    finally:
        connection.close()
    assert (status, calls) == (101, [[real_ttyd["roots"], *parse_qs(query)["arg"]]])


def _calls_of(control: Path) -> list[list[str]]:
    path = control / "command-calls.jsonl"
    return [json.loads(line)["argv"] for line in path.read_text().splitlines()] if path.exists() else []


def test_ttyd_output_holds_neither_the_password_nor_the_base_path(real_ttyd):
    import base64
    port, path, password = real_ttyd["port"], real_ttyd["path"], real_ttyd["password"]
    for target in (f"/{path}/", "/", f"/{path}/token"):
        _http(port, target, _basic(password))
        _http(port, target, _basic("wrong"))
    status, connection = _handshake(port, f"/{path}/ws?arg=w0", origin=f"http://127.0.0.1:{port}",
                                    authorization=_basic(password))
    _send_frame(connection, json.dumps({"AuthToken": "d3Jvbmc=", "columns": 80, "rows": 24}).encode())
    import time
    time.sleep(0.5)
    connection.close()
    time.sleep(0.2)
    output = real_ttyd["log"].read_bytes()
    secrets = [password.encode(), base64.b64encode(f"{terminal.USER}:{password}".encode()), path.encode()]
    assert (status, _calls_of(real_ttyd["control"]), [secret for secret in secrets if secret in output]) == (
        101, [], [])


def test_ttyd_on_a_taken_port_exits_and_names_the_bind_error(tmp_path):
    import shutil
    import socket
    import subprocess
    if shutil.which("ttyd") is None:
        pytest.skip("ttyd is not installed")
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]
        argv = terminal.ttyd_argv(port, PATH, "secret", [tmp_path])
        result = subprocess.run(argv, env=terminal.ttyd_env(os.environ), stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=30, check=False)
    output = result.stdout + result.stderr
    assert (result.returncode != 0, b"bind" in output.lower() or b"in use" in output.lower(), b"secret" in output) == (
        True, True, False)


# T6.4: `dashboard --terminal` (X1 to X3, X8, X9), through `python -m orchestrator dashboard`, with a stand-in `ttyd`

STAND_IN_TTYD = r'''import http.server, json, os, signal, sys, time
from pathlib import Path
control = Path(os.environ["STAND_IN_TTYD"])
mode = (control / "mode").read_text() if (control / "mode").exists() else "401"
(control / "ttyd-call.json").write_text(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(),
                                                    "pid": os.getpid()}))
print("stand-in ttyd: a line on standard error", file=sys.stderr, flush=True)
if mode == "exit":
    sys.exit(1)
port = int(sys.argv[sys.argv.index("-p") + 1])
parent = os.getpid()
if mode == "answer-then-die" and os.fork() != 0:     # the parent, the dashboard's child, waits to be killed
    time.sleep(60)
    sys.exit(0)
if mode == "answer-then-die":
    (control / "ttyd-child-pid").write_text(str(os.getpid()))
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if mode == "answer-then-die":       # the dashboard's child is gone before the answer arrives
            os.kill(parent, signal.SIGKILL)
            while os.getppid() == parent:
                time.sleep(0.01)
        self.send_response(200 if mode == "200" else 401)
        if mode != "200":
            self.send_header("WWW-Authenticate", 'Basic realm="ttyd"')
        self.send_header("Content-Length", "0")
        self.end_headers()
    def log_message(self, *args):
        pass
http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
'''
LISTENING = re.compile(r"Dashboard listening on http://127\.0\.0\.1:(\d+)/runs")


@pytest.fixture
def dashboard_kit(tmp_path):
    """`bin/` with a stand-in `ttyd` and a stand-in `tmux` (never run by the dashboard), the stand-in's records and
    the dashboard's output under `capture/`, and an empty workspace `ws/`."""
    bin_dir, capture, ws = tmp_path / "bin", tmp_path / "capture", tmp_path / "ws"
    for directory in (bin_dir, capture, ws):
        directory.mkdir()
    for name, body in (("ttyd", STAND_IN_TTYD), ("tmux", "import sys\nsys.exit(1)\n")):
        (bin_dir / name).write_text(f"#!{sys.executable}\n" + body)
        (bin_dir / name).chmod(0o700)
    return {"bin": bin_dir, "capture": capture, "ws": ws, "root": tmp_path}


class Dashboard:
    """`python -P -m orchestrator dashboard --port 0 ...` on a PATH of `path_dirs` and the interpreter's directory;
    its standard output and error in files under `capture/`."""

    def __init__(self, kit, *arguments, path_dirs=None, cwd=None, workspace=None, tag="d", extra=None):
        import subprocess
        from tests.stand_in_kit import REPO
        self.kit = kit
        self.out, self.err = kit["capture"] / f"{tag}.out", kit["capture"] / f"{tag}.err"
        dirs = [kit["bin"]] if path_dirs is None else path_dirs
        self.env = {**{name: value for name, value in os.environ.items() if name != terminal.LOCATOR},
                    "PATH": os.pathsep.join([*map(str, dirs), os.path.dirname(sys.executable)]),
                    "PYTHONPATH": str(REPO), "PYTHONUNBUFFERED": "1", "STAND_IN_TTYD": str(kit["capture"]),
                    terminal.LOCATOR: "/run/out.json", **(extra or {})}
        with self.out.open("wb") as out, self.err.open("wb") as err:
            self.process = subprocess.Popen(
                [sys.executable, "-P", "-m", "orchestrator", "dashboard", "--workspace", str(workspace or kit["ws"]),
                 "--port", "0", *arguments], env=self.env, cwd=cwd or kit["root"], stdin=subprocess.DEVNULL,
                stdout=out, stderr=err)
        Dashboard.opened.append(self)

    opened: list["Dashboard"] = []

    def stdout(self) -> str:
        return self.out.read_text()

    def stderr(self) -> str:
        return self.err.read_text()

    def wait_serving(self) -> int:
        """The dashboard's port, once it has printed its lines (all of them, under `--terminal`)."""
        def ready():
            text = self.stdout()
            assert self.process.poll() is None, (text, self.stderr())
            return LISTENING.search(text) and ("--terminal" not in self.process.args or "password" in text) and text
        return int(LISTENING.search(_until(ready, "the dashboard's lines", 30))[1])

    def end(self, signal_number) -> int:
        os.kill(self.process.pid, signal_number)
        return self.process.wait(timeout=30)


@pytest.fixture(autouse=True)
def _end_every_dashboard():
    yield
    import signal
    while Dashboard.opened:
        dashboard = Dashboard.opened.pop()
        if dashboard.process.poll() is None:
            dashboard.process.send_signal(signal.SIGKILL)
            dashboard.process.wait(timeout=10)
        call = _ttyd_call(dashboard.kit)      # a stand-in `ttyd` the dashboard failed to end
        child = dashboard.kit["capture"] / "ttyd-child-pid"
        for pid in ([call["pid"]] if call else []) + ([int(child.read_text())] if child.exists() else []):
            if not _gone(pid):
                os.kill(pid, signal.SIGKILL)


def _ttyd_call(kit) -> dict | None:
    path = kit["capture"] / "ttyd-call.json"
    return json.loads(path.read_text()) if path.exists() else None


def _password(text: str) -> str:
    return re.search(r"password: (\S+)", text)[1]


def _option(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


def _gone(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return True


def _port_closed(port: int) -> bool:
    import socket
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


@pytest.mark.parametrize("ttyd_on_path", [True, False], ids=["ttyd-on-path", "no-ttyd"])
def test_start_without_the_flag_starts_no_child_and_prints_as_before(dashboard_kit, ttyd_on_path):
    import signal
    dashboard = Dashboard(dashboard_kit, path_dirs=[dashboard_kit["bin"]] if ttyd_on_path else [])
    port = dashboard.wait_serving()
    status = _http(port, "/runs")[0]
    assert (status, dashboard.end(signal.SIGINT), dashboard.stdout(), _ttyd_call(dashboard_kit)) == (
        200, 0, f"Dashboard listening on http://127.0.0.1:{port}/runs\n", None)


def test_start_refuses_a_bind_that_is_not_loopback(dashboard_kit):
    dashboard = Dashboard(dashboard_kit, "--host", "0.0.0.0", "--terminal")
    assert (dashboard.process.wait(timeout=30), _ttyd_call(dashboard_kit), dashboard.stdout()) == (2, None, "")


@pytest.mark.parametrize("missing", ["ttyd", "tmux"])
def test_start_refuses_when_ttyd_or_tmux_is_missing_and_names_it(dashboard_kit, missing):
    (dashboard_kit["bin"] / missing).unlink()
    dashboard = Dashboard(dashboard_kit, "--terminal")
    assert (dashboard.process.wait(timeout=30), missing in dashboard.stderr(), _ttyd_call(dashboard_kit)) == (
        2, True, None)


@pytest.mark.parametrize("mode", ["exit", "200", "answer-then-die"])
def test_start_fails_with_exit_2_when_ttyd_does_not_start(dashboard_kit, mode):
    (dashboard_kit["capture"] / "mode").write_text(mode)
    dashboard = Dashboard(dashboard_kit, "--terminal")
    status = dashboard.process.wait(timeout=60)
    call = _ttyd_call(dashboard_kit)
    assert (status, call is not None, _until(lambda: _gone(call["pid"]), "the stand-in's end", 10)) == (2, True, True)


def test_start_launches_ttyd_with_the_argument_list_and_environment_of_t6_1(dashboard_kit):
    dashboard = Dashboard(dashboard_kit, "--terminal")
    dashboard.wait_serving()
    call = _ttyd_call(dashboard_kit)
    argv = call["argv"]
    port, path, password = int(_option(argv, "-p")), _option(argv, "-b")[1:], _option(argv, "-c").split(":", 1)[1]
    expected = terminal.ttyd_argv(port, path, password, [dashboard_kit["ws"].resolve()])[1:]
    expected_env = terminal.ttyd_env(dashboard.env)
    differing = sorted(name for name in {*call["env"], *expected_env} if call["env"].get(name) != expected_env.get(name))
    assert (argv, differing, f"http://127.0.0.1:{port}/" in dashboard.stdout(), _password(dashboard.stdout())) == (
        expected, [], True, password)


def test_start_from_a_directory_with_another_orchestrator_package_the_wrapper_imports_the_dashboard_s(dashboard_kit):
    import subprocess
    other = dashboard_kit["root"] / "elsewhere"
    package = other / "orchestrator" / "dashboard"
    package.mkdir(parents=True)
    marker = dashboard_kit["root"] / "imported-the-other-package"
    for init in (other / "orchestrator" / "__init__.py", package / "__init__.py"):
        init.write_text("")
    (package / "terminal.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    dashboard = Dashboard(dashboard_kit, "--terminal", cwd=other)
    dashboard.wait_serving()
    call = _ttyd_call(dashboard_kit)
    command = call["argv"][call["argv"].index(sys.executable):]
    result = subprocess.run(command, env=call["env"], cwd=call["cwd"], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=60, check=False)
    assert (call["cwd"], result.returncode, REFUSAL.findall(result.stderr.encode()), marker.exists()) == (
        str(other), 2, [b"arguments"], False)


def test_password_and_base_path_differ_at_every_launch(dashboard_kit):
    import signal
    seen = []
    for tag in ("one", "two"):
        dashboard = Dashboard(dashboard_kit, "--terminal", tag=tag)
        dashboard.wait_serving()
        argv = _ttyd_call(dashboard_kit)["argv"]
        seen.append((_password(dashboard.stdout()), _option(argv, "-b")))
        dashboard.end(signal.SIGINT)
    passwords = [password for password, _ in seen]
    assert (len(set(passwords)), len({path for _, path in seen}),
            all(re.fullmatch(r"[A-Za-z0-9_-]{43,}", password) for password in passwords)) == (2, 2, True)


def test_password_shows_once_on_standard_output_and_nowhere_else(ended, dashboard_kit):
    import base64
    import signal
    kit, run_root = ended
    dashboard = Dashboard(dashboard_kit, "--terminal", workspace=kit.ws)
    port = dashboard.wait_serving()
    call = _ttyd_call(dashboard_kit)
    password, path = _password(dashboard.stdout()), _option(call["argv"], "-b")[1:]
    pages = [_http(port, "/runs")[2].decode()]
    for identity in _names(run_root).values():
        for tab in ("activity", "prompt", "result", "errors", "chat"):
            pages.append(_http(port, f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab={tab}")[2].decode())
    dashboard.end(signal.SIGINT)
    secrets = (password, base64.b64encode(f"{terminal.USER}:{password}".encode()).decode())
    files = [path for path in (*kit.root.rglob("*"), *dashboard_kit["root"].rglob("*"))
             if path.is_file() and dashboard_kit["capture"] not in path.parents]
    in_files = [str(file) for file in files if any(secret.encode() in file.read_bytes() for secret in (*secrets, path))]
    outside_links = [page for page in pages if page.count(path) != len(re.findall(
        rf'href="http://127\.0\.0\.1:\d+/{path}/\?arg=[^"]*"', page))]
    assert (dashboard.stdout().count(password), [secret for secret in (*secrets, path) if secret in dashboard.stderr()],
            [secret for secret in secrets if secret in json.dumps(call["env"])], path in json.dumps(call["env"]),
            [secret for secret in secrets if any(secret in page for page in pages)], outside_links, in_files) == (
        1, [], [], False, [], [], [])


def test_start_passes_ttyd_s_standard_error_to_the_dashboard_s(dashboard_kit):
    import signal
    dashboard = Dashboard(dashboard_kit, "--terminal")
    dashboard.wait_serving()
    dashboard.end(signal.SIGINT)
    assert "stand-in ttyd: a line on standard error" in dashboard.stderr()


@pytest.mark.parametrize("signal_name", ["SIGINT", "SIGTERM", "SIGHUP", "SIGKILL"])
def test_stop_ends_ttyd_and_closes_its_port_on_every_way_the_dashboard_ends(dashboard_kit, signal_name):
    import signal
    dashboard = Dashboard(dashboard_kit, "--terminal")
    dashboard.wait_serving()
    call = _ttyd_call(dashboard_kit)
    port = int(_option(call["argv"], "-p"))
    dashboard.end(getattr(signal, signal_name))
    gone = _until(lambda: _gone(call["pid"]) and _port_closed(port), "the stand-in's end", 10)
    printed = all(command in dashboard.stdout() for command in ("tmux -L orc-chat ls", "tmux -L orc-chat kill-server"))
    assert (gone, printed) == (True, signal_name == "SIGINT")


# T6.5: the Chat tab's link and its line (X7, X10), through `DashboardApp.handle`

LINK = re.compile(r'<a href="([^"]*)"([^>]*)>')


def _app(workspace: Path, started=None):
    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.dashboard.server import DashboardApp
    return DashboardApp(RunScanner([workspace]), now="2026-12-01T00:00:00Z", terminal=started)


def _running(alive: bool = True):
    return terminal.Terminal(4321, PATH, lambda: alive)


def _chat_group(body: str) -> str:
    return body.split('aria-label="Chat commands">', 1)[1].split("</div>", 1)[0]


def _chat_page(workspace: Path, run_root: Path, identity: str, started) -> str:
    response = _app(workspace, started).handle("GET", f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab=chat")
    assert response.status == 200
    return response.body.decode()


def _terminal_facts(body: str) -> dict:
    """The links of the Chat commands group (href, attributes), the session its leave line names, and whether it says
    that the terminal has stopped."""
    import html
    group = _chat_group(body)
    return {"links": [(html.unescape(href), attributes) for href, attributes in LINK.findall(group)],
            "sessions": re.findall(r'data-session="([^"]*)"', group),
            "stopped": 'data-terminal="stopped"' in group,
            "unavailable": 'data-terminal="unavailable"' in group,
            "login": re.findall(r'<p class="login" data-user="([^"]*)"', group),
            "link_first": group.find("<a ") < group.find("<pre>") if "<a " in group else None}


@pytest.mark.parametrize("name", ["item0", "item1", "item2"])
def test_tab_of_an_ended_call_links_its_terminal_before_the_command(ended, name):
    kit, run_root = ended
    identity = _names(run_root)[name]
    with_terminal = _chat_page(kit.ws, run_root, identity, _running())
    facts = _terminal_facts(with_terminal)
    (href, attributes), = facts["links"]
    rel = re.search(r'rel="([^"]*)"', attributes)[1].split()
    (command,) = chat(with_terminal)["commands"]
    session = terminal.session_name(kit.ws.resolve(), run_root.name, identity, command[3:])
    assert (href, 'target="_blank"' in attributes, {"noopener", "noreferrer"} <= set(rel), facts["link_first"],
            facts["sessions"]) == (terminal.link(4321, PATH, "w0", run_root.name, identity), True, True, True, [session])


@pytest.mark.parametrize("name", ["item0", "item1", "item2"])
def test_tab_with_a_terminal_keeps_the_command_text_and_agy_s_note(ended, name):
    kit, run_root = ended
    identity = _names(run_root)[name]
    pages = [chat(_chat_page(kit.ws, run_root, identity, started)) for started in (None, _running())]
    assert pages[0] == pages[1]


def test_tab_with_a_link_changes_the_ended_row_s_state_sentence_and_keeps_its_reason(ended):
    kit, run_root = ended
    identity = _names(run_root)["item0"]
    states = [re.search(r'<p class="state"[^>]*>(.*?)</p>', _chat_page(kit.ws, run_root, identity, started))[0]
              for started in (None, _running())]
    assert (states[0] != states[1], [re.findall(r'data-reason="([^"]*)"', state) for state in states]) == (
        True, [["call_ended"], ["call_ended"]])


@pytest.mark.parametrize("name", ["item3", "item4", "item5", "item6", "item7", "serial"])
def test_tab_of_a_row_without_a_continue_command_has_no_link(ended, name):
    kit, run_root = ended
    facts = _terminal_facts(_chat_page(kit.ws, run_root, _names(run_root)[name], _running()))
    assert (facts["links"], facts["sessions"], facts["stopped"]) == ([], [], False)


def test_tab_of_a_live_phased_row_keeps_its_attach_line_and_has_no_link(phased_live):
    root, run_root, identity = phased_live
    body = _chat_page(root, run_root, identity, _running())
    assert (_terminal_facts(body)["links"], chat(body)["commands"][-1][:2], chat(body)["reasons"]) == (
        [], ["tmux", "-S"], ["phased"])


def test_tab_of_a_run_directory_outside_the_pattern_has_no_link_and_keeps_the_command(ended):
    """A run directory renamed outside the pattern is no longer a readable run, so the case is built on the run's
    real read model with only the row's directory name changed, and rendered by `run_page`."""
    from dataclasses import replace
    from datetime import datetime, timezone
    from orchestrator.dashboard.commands import CommandBuilder
    from orchestrator.dashboard.projection import RunProjector
    from orchestrator.dashboard.run_page import run_page
    from orchestrator.dashboard.scanner import RunScanner
    kit, run_root = ended
    identity = _names(run_root)["item0"]
    (run,) = RunScanner([kit.ws]).scan().runs
    detail = RunProjector().project_detail(run)
    detail = replace(detail, row=replace(detail.row, run_dir_id="run x"))
    body = run_page(detail, CommandBuilder().build(run), now=datetime.now(timezone.utc), step=identity, tab="chat",
                    terminal=_running())
    assert (_terminal_facts(body)["links"], [command[3] for command in chat(body)["commands"]]) == ([], ["claude"])


def test_tab_after_ttyd_has_ended_shows_no_link_and_says_the_terminal_stopped(ended):
    kit, run_root = ended
    facts = _terminal_facts(_chat_page(kit.ws, run_root, _names(run_root)["item0"], _running(alive=False)))
    assert (facts["links"], facts["sessions"], facts["stopped"]) == ([], [], True)


def _every_route(workspace: Path, run_root: Path) -> list[str]:
    routes = ["/", "/runs", f"/runs/w0/{run_root.name}", f"/runs/w0/{run_root.name}/state"]
    for identity in load_evaluated_view(run_root)["steps"]:
        routes += [f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab={tab}"
                   for tab in ("activity", "prompt", "result", "errors", "chat")]
        routes.append(f"/runs/w0/{run_root.name}/steps/{quote(identity, safe='')}")
    return routes


def test_tab_a_terminal_changes_only_the_chat_tab_of_rows_with_a_continue_command(ended):
    kit, run_root = ended
    plain, linked = _app(kit.ws), _app(kit.ws, _running())
    changed = [route for route in _every_route(kit.ws, run_root)
               if plain.handle("GET", route).body != linked.handle("GET", route).body]
    expected = [f"/runs/w0/{run_root.name}?step={quote(_names(run_root)[name], safe='')}&tab=chat"
                for name in ("item0", "item1", "item2")]
    assert sorted(changed) == sorted(expected)


def test_tab_posture_with_a_terminal_headers_are_unchanged_no_script_form_or_frame_and_post_is_405(ended):
    kit, run_root = ended
    plain, linked = _app(kit.ws), _app(kit.ws, _running())
    routes = _every_route(kit.ws, run_root)
    responses = [(plain.handle("GET", route), linked.handle("GET", route)) for route in routes]
    tags = [tag for _, response in responses for tag in ("<script", "<form", "<iframe")
            if tag in response.body.decode().lower()]
    assert ([route for route, (a, b) in zip(routes, responses) if (a.status, a.headers) != (b.status, b.headers)],
            tags, linked.handle("POST", routes[2]).status) == ([], [], 405)


# T6.6 F5: the whole path with the real programs: the dashboard starts the real `ttyd`, the link reaches the wrapper,
# `y` starts the stand-in CLI in a tmux session on a private server, and the dashboard's end ends `ttyd` and its
# wrapper and leaves the session.

def _children(pid: int) -> list[int]:
    found = []
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and int((entry / "stat").read_text().rsplit(")", 1)[1].split()[1]) == pid:
                found.append(int(entry.name))
        except OSError:
            continue
    return found


def _receive_until(connection, needle: bytes, timeout: float = 30) -> bytes:
    import socket
    import time
    seen, deadline = b"", time.monotonic() + timeout
    connection.settimeout(0.5)
    while needle not in seen:
        assert time.monotonic() < deadline, f"{needle!r} not seen"
        try:
            chunk = connection.recv(65536)
        except socket.timeout:
            continue
        assert chunk, "the terminal closed its websocket"
        seen += chunk
    return seen


def test_ttyd_end_to_end_the_link_starts_the_session_and_the_dashboard_s_end_leaves_it(ended, dashboard_kit,
                                                                                       real_tmux):
    import html
    import shutil
    import signal
    if shutil.which("ttyd") is None:
        pytest.skip("ttyd is not installed")
    kit, run_root = ended
    claude_bin, control, env, tmux_env = real_tmux
    dashboard = Dashboard(dashboard_kit, "--terminal", path_dirs=[claude_bin, "/usr/bin", "/bin"], workspace=kit.ws,
                          extra=env)
    port = dashboard.wait_serving()
    password = _password(dashboard.stdout())
    identity, _shown, session = _row(kit, run_root)
    page = _http(port, f"/runs/w0/{run_root.name}?step={quote(identity, safe='')}&tab=chat")[2].decode()
    link = html.unescape(re.search(r'href="(http://127\.0\.0\.1:\d+/[0-9a-f]{32}/\?arg=[^"]*)"', page)[1])
    parts = urlsplit(link)
    token = json.loads(_http(parts.port, f"{parts.path}token", _basic(password))[2])["token"]
    status, connection = _handshake(parts.port, f"{parts.path}ws?{parts.query}", origin=f"http://127.0.0.1:{parts.port}",
                                    authorization=_basic(password))
    try:
        _send_frame(connection, json.dumps({"AuthToken": token, "columns": 80, "rows": 24}).encode())
        _receive_until(connection, CLAUDE_ID.encode())          # the wrapper's question
        _send_frame(connection, b"0y\r")
        (launch,) = _until(lambda: _launches(control), "the stand-in CLI's launch")
        (ttyd,) = [pid for pid in _children(dashboard.process.pid)
                   if Path(f"/proc/{pid}/comm").read_text().strip() == "ttyd"]
        clients = _children(ttyd)
        dashboard.end(signal.SIGTERM)
        ended_all = _until(lambda: all(_gone(pid) for pid in (ttyd, *clients)) and _port_closed(parts.port),
                           "the end of ttyd and its wrapper", 10)
    finally:
        connection.close()
    assert (status, launch["argv"][0], len(clients), ended_all,
            _tmux(tmux_env, "has-session", "-t", f"={session}").returncode) == (101, "--resume", 1, True, 0)


# A call launched in a `:workspace` outside the run's workspace root (design X5): the link runs the displayed command
# in exactly the directory the tab displays; a recorded directory reached through a symlink gets no link.

@pytest.fixture(scope="module")
def outside(tmp_path_factory):
    """A metered kit run of three Claude items whose `:workspace` is an absolute directory outside the workspace root:
    `elsewhere`, a real directory; `linked`, a symlink to the real directory `linked-target`; and `semi;`, a real
    directory whose name ends in `;`. All replay the captured stream, so every row ends with the reason
    `call_ended`."""
    root = tmp_path_factory.mktemp("outside")
    kit = build_kit(root, ("claude", "claude", "claude"), metered=True)
    real, target, semicolon = root / "elsewhere", root / "linked-target", root / "semi;"
    for directory in (real, target, semicolon):
        directory.mkdir()
    (root / "linked").symlink_to(target)
    inputs = json.loads((kit.ws / "inputs.json").read_text())
    inputs["items"][0]["dir"], inputs["items"][1]["dir"] = str(real), str(root / "linked")
    inputs["items"][2]["dir"] = str(semicolon)
    (kit.ws / "inputs.json").write_text(json.dumps(inputs))
    kit.plan({"elsewhere": "replay", "linked-target": "replay", "semi;": "replay", "serial": "lines"})
    for name in ("elsewhere", "linked-target", "semi;"):
        kit.stream(name, CLAUDE_STREAM.encode())
    for name in ("elsewhere", "linked-target", "semi;", "serial"):
        kit.release(name)
    run = start_cli(kit, *RUN)
    try:
        _out, err = run.communicate(timeout=120)
        assert run.returncode == 0, err
    finally:
        kill_call_processes(kit)
    (run_root,) = kit.ws.glob(".orchestrate/runs/*")
    return kit, run_root, real, root / "linked"


def _outside_row(run_root: Path, index: int) -> str:
    from orchestrator.workflow.evaluated.attempts import map_item
    return next(identity for identity in load_evaluated_view(run_root)["steps"]
                if map_item(identity) is not None and str(map_item(identity)[2]) == str(index))


def test_outside_tab_links_a_call_launched_outside_the_workspace_root(outside):
    kit, run_root, real, _linked = outside
    identity = _outside_row(run_root, 0)
    body = _chat_page(kit.ws, run_root, identity, _running())
    facts = _terminal_facts(body)
    assert ([href for href, _ in facts["links"]], facts["unavailable"], chat(body)["commands"][0][:2]) == (
        [terminal.link(4321, PATH, "w0", run_root.name, identity)], False, ["cd", str(real)])


def test_outside_wrapper_starts_the_command_in_the_displayed_directory_outside_the_workspace(outside, tmux_stand_in):
    kit, run_root, real, _linked = outside
    identity = _outside_row(run_root, 0)
    process = _spawn([kit.ws], _request(run_root, identity), tmux_stand_in, cwd=kit.ws)
    process.wait_for(CLAUDE_ID.encode())
    process.write(b"y\r")
    status = process.finish()
    (call,) = [call for call in _calls(tmux_stand_in[1]) if "new-session" in call["argv"]]
    assert (status, call["cwd"], call["argv"][-4:]) == (0, str(real), ["claude", "--resume", CLAUDE_ID, "--fork-session"])


def test_outside_tab_of_a_launch_directory_reached_through_a_symlink_has_no_link_and_keeps_the_command(outside):
    kit, run_root, _real, linked = outside
    identity = _outside_row(run_root, 1)
    body = _chat_page(kit.ws, run_root, identity, _running())
    facts = _terminal_facts(body)
    assert (facts["links"], facts["login"], facts["unavailable"], chat(body)["commands"][0][:2],
            chat(body)["reasons"]) == ([], [], True, ["cd", str(linked)], ["call_ended"])


def test_outside_wrapper_refuses_a_launch_directory_reached_through_a_symlink(outside, tmux_stand_in):
    kit, run_root, _real, _linked = outside
    process = _spawn([kit.ws], _request(run_root, _outside_row(run_root, 1)), tmux_stand_in, cwd=kit.ws)
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"launch_directory"], [])


def test_tab_login_line_names_the_user_with_the_link_and_is_absent_without_a_terminal(ended):
    kit, run_root = ended
    identity = _names(run_root)["item0"]
    with_terminal = _terminal_facts(_chat_page(kit.ws, run_root, identity, _running()))
    without = _chat_page(kit.ws, run_root, identity, None)
    assert (with_terminal["login"], 'class="login"' in without) == ([terminal.USER], False)


@pytest.mark.parametrize("index", [1, 2], ids=["symlink", "trailing-semicolon"])
def test_outside_tab_and_wrapper_refuse_a_directory_tmux_could_misread(outside, tmux_stand_in, index):
    kit, run_root, _real, _linked = outside
    identity = _outside_row(run_root, index)
    facts = _terminal_facts(_chat_page(kit.ws, run_root, identity, _running()))
    process = _spawn([kit.ws], _request(run_root, identity), tmux_stand_in, cwd=kit.ws)
    assert ((facts["links"], facts["unavailable"]), *_refusal(process), _calls(tmux_stand_in[1])) == (
        ([], True), 2, [b"launch_directory"], [])


def test_tab_of_a_row_whose_launch_directory_is_a_regular_file_has_no_link(ended, tmp_path):
    kit, run_root = ended
    directory = kit.ws / "reviews" / "item0"
    aside = _replace_launch_directory(directory, "regular-file", tmp_path)
    try:
        facts = _terminal_facts(_chat_page(kit.ws, run_root, _names(run_root)["item0"], _running()))
    finally:
        _restore_launch_directory(directory, aside)
    assert (facts["links"], facts["unavailable"]) == ([], True)


def test_outside_wrapper_question_says_the_directory_is_outside_the_run_s_workspace(outside, ended, tmux_stand_in):
    shown = []
    for workspace, run_root, identity in ((outside[0].ws, outside[1], _outside_row(outside[1], 0)),
                                          (ended[0].ws, ended[1], _names(ended[1])["item0"])):
        process = _spawn([workspace], _request(run_root, identity), tmux_stand_in, cwd=workspace)
        process.wait_for(b"Start it?")
        process.write(b"\x04")
        process.finish()
        shown.append(b"(outside the run's workspace)" in process.output)
    assert shown == [True, False]


def test_session_pane_refuses_a_launch_directory_swapped_for_a_symlink_before_it_starts(real_tmux, tmp_path):
    """The wrapper's checks have passed and tmux has the directory; by the time the pane starts it is a symlink to a
    directory nobody displayed. The pane's own check refuses, and the stand-in never runs."""
    bin_dir, control, env, tmux_env = real_tmux
    displayed, elsewhere = tmp_path / "displayed", tmp_path / "elsewhere"
    elsewhere.mkdir()
    displayed.symlink_to(elsewhere)
    name = "orc-chat-00000000000000aa"
    process = Pty(terminal.session_argv(name, displayed, [str(bin_dir / "claude"), "--resume", CLAUDE_ID]),
                  env={**_wrapper_env(bin_dir), **env}, cwd=tmp_path)
    process.wait_for(b"launch directory changed")
    closed = _closes_on_enter(tmux_env, name)
    assert (_launches(control), closed) == ([], True)


# Interactive calls T2.1: the wrapper's attach to a live interactive pane (X5, X6, X9), over a `--chat` run whose
# two-turn Claude call waits in the TUI stand-in (`interactive_live`). The pane is the call's own tmux server; no
# test starts a provider CLI.

def _pane_tmux(record: dict, *args: str) -> str:
    import subprocess
    return subprocess.run(["tmux", "-S", f"/tmp/{record['reservation']['namespace']}/tmux.sock", *args],
                          capture_output=True, text=True, timeout=10).stdout


def _clients(record: dict) -> list[str]:
    """`client_readonly` of each client attached to the call's pane."""
    return _pane_tmux(record, "list-clients", "-F", "#{client_readonly}").split()


def _interactive_tab_state(kit, run_root) -> list[str]:
    return _state(_tab(kit.ws, run_root, _names(run_root)["item0"]))


def _attach_wrapper(kit, run_root, tmp_path: Path, **extra) -> Pty:
    """The wrapper in a pty, as `ttyd` runs it for the live row's link, with the real tmux on its closed PATH."""
    import shutil
    bin_dir = tmp_path / "attach-bin"
    if not bin_dir.exists():
        bin_dir.mkdir()
        (bin_dir / "tmux").symlink_to(shutil.which("tmux"))
    argv = [sys.executable, "-P", "-m", terminal.MODULE, json.dumps([str(kit.ws)]),
            *_request(run_root, _names(run_root)["item0"])]
    return Pty(argv, env={**_wrapper_env(bin_dir), **extra}, cwd=kit.ws)


def test_interactive_wrapper_runs_the_tab_s_type_line_with_tmux_resolved_and_asks_nothing(interactive_live,
                                                                                          tmux_stand_in):
    kit, run_root, _record, _process = interactive_live
    (*_, type_line) = chat(_tab(kit.ws, run_root, _names(run_root)["item0"]))["commands"]
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
    status = process.finish()
    (call,) = _calls(tmux_stand_in[1])
    assert (status, process.output, call["argv0"], call["argv"], "PYTHONPATH" in call["env"],
            terminal.LOCATOR in call["env"]) == (0, b"", str(tmux_stand_in[0] / "tmux"), type_line[1:], False, False)


@pytest.mark.parametrize("change", ["forged", "turn_record", "reserved"])
def test_interactive_wrapper_refuses_a_row_without_its_live_pane_with_no_terminal(interactive_live, tmux_stand_in,
                                                                                  change):
    """`forged`: a reservation token the dashboard does not trust; `turn_record`: the turn's record exists;
    `reserved`: a reservation `reserve` made, a trusted private directory that has no socket."""
    import shutil
    from orchestrator.providers._interactive_terminal_lifecycle import reserve
    kit, run_root, record, _process = interactive_live
    (path,) = run_root.glob("effects/**/interactive.json")
    turn, reserved = path.parent / "interactive-turn.json", None
    if change == "forged":
        path.write_text(json.dumps({**record, "reservation": {**record["reservation"], "adapter_token": "0" * 32}}))
    if change == "turn_record":
        turn.write_text("{}")
    if change == "reserved":
        reserved = reserve(Path("/tmp"))
        path.write_text(json.dumps({**record, "reservation": reserved.to_dict()}))
    try:
        process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws)
        result = (*_refusal(process), _calls(tmux_stand_in[1]))
    finally:
        path.write_text(json.dumps(record))
        turn.unlink(missing_ok=True)
        if reserved is not None:
            shutil.rmtree(reserved.path)
    assert result == (2, [b"no_terminal"], [])


def test_interactive_wrapper_refuses_no_tmux_when_tmux_is_not_on_path(interactive_live, tmux_stand_in):
    kit, run_root, _record, _process = interactive_live
    process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws,
                     PATH=os.path.dirname(sys.executable))
    assert (*_refusal(process), _calls(tmux_stand_in[1])) == (2, [b"no_tmux"], [])


@pytest.mark.parametrize(("path", "code"), [("{bin}", None), (".", b"no_tmux")], ids=["absolute-entry", "none"])
def test_interactive_wrapper_resolves_tmux_over_the_absolute_path_entries_only(interactive_live, tmux_stand_in, path,
                                                                                code):
    """`PATH` holds an empty entry and `path`; a `tmux` is planted in the wrapper's working directory (the
    dashboard's, for the attach). Only a `tmux` of an absolute entry is run; with none, the refusal is `no_tmux`."""
    kit, run_root, _record, _process = interactive_live
    bin_dir, control = tmux_stand_in
    planted, marker = kit.ws / "tmux", control / "planted-tmux-ran"
    planted.write_text(f"#!/bin/sh\n: > {marker}\n")
    planted.chmod(0o700)
    try:
        process = _spawn([kit.ws], _request(run_root, _names(run_root)["item0"]), tmux_stand_in, cwd=kit.ws,
                         PATH=os.pathsep + path.format(bin=bin_dir))
        status = process.finish()
    finally:
        planted.unlink()
    ran = [call["argv0"] for call in _calls(control)]
    assert (status, REFUSAL.findall(process.output), marker.exists(), ran) == (
        (0, [], False, [str(bin_dir / "tmux")]) if code is None else (2, [code], False, []))


def test_interactive_wrapper_s_client_is_read_write_and_holds_the_turn(interactive_live, tmp_path):
    from orchestrator.workflow.evaluated.interactive_turns import HELD_NOTE
    kit, run_root, record, _process = interactive_live
    (path,) = run_root.glob("effects/**/interactive.json")
    wrapper = _attach_wrapper(kit, run_root, tmp_path)
    try:
        clients = _until(lambda: _clients(record), "the wrapper's client")
        _until(lambda: _interactive_tab_state(kit, run_root) == ["held"], "the hold")
    finally:
        _hang_up(wrapper)                       # else the fixture's run waits on the hold
    assert (clients, HELD_NOTE in (path.parent / "activity.txt").read_text().splitlines()) == (["0"], True)


def test_interactive_wrapper_hung_up_leaves_no_client_and_the_call_commits(interactive_live, tmp_path):
    kit, run_root, record, process = interactive_live
    wrapper = _attach_wrapper(kit, run_root, tmp_path)
    try:
        _until(lambda: _interactive_tab_state(kit, run_root) == ["held"], "the hold")
    finally:
        _hang_up(wrapper)                       # what `ttyd` does when the browser tab closes
    _until(lambda: _clients(record) == [], "the client's end")
    _until(lambda: _interactive_tab_state(kit, run_root) == ["running"], "the release")
    kit.release("item0")
    _out, err = process.communicate(timeout=120)
    assert process.returncode == 0, err


def test_interactive_wrapper_s_client_is_read_write_and_holds_the_turn_of_a_codex_call(interactive_live_codex,
                                                                                         tmp_path):
    """T2.1's hold for a Codex row (plan T3.4): the browser terminal's wrapper attaches read-write to the Codex
    client's live pane and holds its turn."""
    from orchestrator.workflow.evaluated.interactive_turns import HELD_NOTE
    kit, run_root, record, _process = interactive_live_codex
    (path,) = run_root.glob("effects/**/interactive.json")
    wrapper = _attach_wrapper(kit, run_root, tmp_path)
    try:
        clients = _until(lambda: _clients(record), "the wrapper's client")
        _until(lambda: _interactive_tab_state(kit, run_root) == ["held"], "the hold")
    finally:
        _hang_up(wrapper)
    assert (clients, HELD_NOTE in (path.parent / "activity.txt").read_text().splitlines()) == (["0"], True)


def test_interactive_wrapper_hung_up_releases_a_codex_call_which_commits(interactive_live_codex, tmp_path):
    kit, run_root, record, process = interactive_live_codex
    wrapper = _attach_wrapper(kit, run_root, tmp_path)
    try:
        _until(lambda: _interactive_tab_state(kit, run_root) == ["held"], "the hold")
    finally:
        _hang_up(wrapper)
    _until(lambda: _clients(record) == [], "the client's end")
    _until(lambda: _interactive_tab_state(kit, run_root) == ["running"], "the release")
    kit.release("item0")
    _out, err = process.communicate(timeout=120)
    assert process.returncode == 0, err


def test_interactive_wrapper_attaches_with_tmux_naming_the_call_s_own_socket(interactive_live, tmp_path):
    kit, run_root, record, _process = interactive_live
    socket, pid = f"/tmp/{record['reservation']['namespace']}/tmux.sock", _pane_tmux(record, "display-message", "-p",
                                                                                     "#{pid}").strip()
    wrapper = _attach_wrapper(kit, run_root, tmp_path, TMUX=f"{socket},{pid},0")
    try:
        clients = _until(lambda: _clients(record), "the wrapper's client")
    finally:
        _hang_up(wrapper)
    assert clients == ["0"]


def test_interactive_wrapper_discards_bytes_typed_before_it_starts(interactive_live, tmp_path, homes):
    import time
    kit, run_root, record, process = interactive_live
    wrapper = _attach_wrapper(kit, run_root, tmp_path)
    try:
        wrapper.write(b"typed-ahead-line\r")
        _until(lambda: _clients(record) == ["0"], "the wrapper's client")
        time.sleep(1)
    finally:
        _hang_up(wrapper)
    _until(lambda: _clients(record) == [], "the client's end")
    kit.release("item0")
    process.communicate(timeout=120)
    (transcript,) = homes.glob(f"projects/*/{record['session_id']}.jsonl")
    assert (process.returncode, b"typed-ahead-line" in transcript.read_bytes()) == (0, False)


def test_interactive_wrappers_two_give_two_clients_and_the_hold_ends_with_the_last(interactive_live, tmp_path):
    import time
    kit, run_root, record, _process = interactive_live
    first, second = _attach_wrapper(kit, run_root, tmp_path), _attach_wrapper(kit, run_root, tmp_path)
    try:
        clients = _until(lambda: _clients(record) if len(_clients(record)) == 2 else None, "two clients")
        _until(lambda: _interactive_tab_state(kit, run_root) == ["held"], "the hold")
        _hang_up(first)
        _until(lambda: _clients(record) == ["0"], "one client")
        time.sleep(1.5)                         # three polls of the runtime
        after_one = _interactive_tab_state(kit, run_root)
    finally:
        _hang_up(first)                         # a second hang-up of one client is a no-op
        _hang_up(second)
    _until(lambda: _interactive_tab_state(kit, run_root) == ["running"], "the release")
    assert (clients, after_one) == (["0", "0"], ["held"])


def test_interactive_link_through_the_real_ttyd_attaches_a_read_write_client_until_its_websocket_closes(
        interactive_live):
    import shutil
    if shutil.which("ttyd") is None:
        pytest.skip("ttyd is not installed")
    kit, run_root, record, _process = interactive_live
    started, ttyd, password = terminal.start("127.0.0.1", [kit.ws.resolve()])
    try:
        parts = urlsplit(started.link("w0", run_root.name, _names(run_root)["item0"]))
        token = json.loads(_http(parts.port, f"{parts.path}token", _basic(password))[2])["token"]
        status, connection = _handshake(parts.port, f"{parts.path}ws?{parts.query}",
                                        origin=f"http://127.0.0.1:{parts.port}", authorization=_basic(password))
        try:
            _send_frame(connection, json.dumps({"AuthToken": token, "columns": 80, "rows": 24}).encode())
            clients = _until(lambda: _clients(record), "the browser's client")
        finally:
            connection.close()
        left = _until(lambda: _clients(record) == [], "the client's end")
    finally:
        terminal.stop(ttyd)
    assert (status, clients, left) == (101, ["0"], True)


# Interactive calls T2.2: the Chat tab's link to a live interactive pane (X10), through `DashboardApp.handle`

def test_interactive_tab_links_the_pane_before_its_lines_and_keeps_the_commands_and_the_state(interactive_live):
    kit, run_root, _record, _process = interactive_live
    identity = _names(run_root)["item0"]
    with_terminal, without = (_chat_page(kit.ws, run_root, identity, started) for started in (_running(), None))
    facts, group = _terminal_facts(with_terminal), _chat_group(with_terminal)
    (href, attributes), = facts["links"]
    rel = re.search(r'rel="([^"]*)"', attributes)[1].split()
    order = [group.find(marker) for marker in ("<a ", 'class="login"', 'data-holds="call"', "<pre>")]
    assert (href, 'target="_blank"' in attributes, {"noopener", "noreferrer"} <= set(rel), facts["login"],
            -1 not in order and order == sorted(order), chat(with_terminal)["commands"], chat(with_terminal)["reasons"],
            _state(with_terminal)) == (
        terminal.link(4321, PATH, "w0", run_root.name, identity), True, True, [terminal.USER], True,
        chat(without)["commands"], ["interactive"], _state(without))


@pytest.mark.parametrize("case", ["no_terminal", "stopped", "forged", "turn_record"])
def test_interactive_tab_has_no_link_without_a_running_terminal_or_a_live_trusted_pane(interactive_live, case):
    kit, run_root, record, _process = interactive_live
    (path,) = run_root.glob("effects/**/interactive.json")
    turn = path.parent / "interactive-turn.json"
    if case == "forged":
        path.write_text(json.dumps({**record, "reservation": {**record["reservation"], "adapter_token": "0" * 32}}))
    if case == "turn_record":
        turn.write_text("{}")
    started = None if case == "no_terminal" else _running(alive=case != "stopped")
    try:
        facts = _terminal_facts(_chat_page(kit.ws, run_root, _names(run_root)["item0"], started))
    finally:
        path.write_text(json.dumps(record))
        turn.unlink(missing_ok=True)
    assert (facts["links"], facts["login"], facts["stopped"]) == ([], [], case == "stopped")


def test_interactive_tab_of_a_run_directory_outside_the_pattern_has_no_link_and_keeps_the_lines(interactive_live):
    from dataclasses import replace
    from datetime import datetime, timezone
    from orchestrator.dashboard.commands import CommandBuilder
    from orchestrator.dashboard.projection import RunProjector
    from orchestrator.dashboard.run_page import run_page
    from orchestrator.dashboard.scanner import RunScanner
    kit, run_root, _record, _process = interactive_live
    (run,) = RunScanner([kit.ws]).scan().runs
    detail = RunProjector().project_detail(run)
    detail = replace(detail, row=replace(detail.row, run_dir_id="run x"))
    body = run_page(detail, CommandBuilder().build(run), now=datetime.now(timezone.utc),
                    step=_names(run_root)["item0"], tab="chat", terminal=_running())
    assert (_terminal_facts(body)["links"], [command[0] for command in chat(body)["commands"]][-2:]) == (
        [], ["tmux", "tmux"])


def test_interactive_tab_of_a_live_plain_row_has_no_link(live):
    kit, run_root = live
    facts = _terminal_facts(_chat_page(kit.ws, run_root, _names(run_root)["item0"], _running()))
    assert (facts["links"], facts["login"]) == ([], [])


def test_interactive_tab_a_terminal_changes_only_the_chat_tab_of_rows_with_attach_lines(interactive_live):
    kit, run_root, _record, _process = interactive_live
    plain, linked = _app(kit.ws), _app(kit.ws, _running())
    changed = [route for route in _every_route(kit.ws, run_root)
               if plain.handle("GET", route).body != linked.handle("GET", route).body]
    assert changed == [f"/runs/w0/{run_root.name}?step={quote(_names(run_root)['item0'], safe='')}&tab=chat"]
