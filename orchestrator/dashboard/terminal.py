"""The browser terminal of `dashboard --terminal` (design dashboard_chat X1 to X10).

The dashboard starts one `ttyd` beside itself, on loopback, under a per-launch password and base path (X2, X3). The
Chat tab of an ended plain call, and of a live interactive task turn, links to it with three request values: the
workspace id, the run directory name and the digest of the step identity (X4). `ttyd` runs this module as the
wrapper, which resolves the row again from the run's records through `chat_state`. For an ended call it asks before
it starts a session of the continue command and replaces itself with tmux on the server `orc-chat` (X5, X6); for a
live interactive row it replaces itself with the row's type line, which attaches read-write to the call's own pane
and so holds its turn while attached (X5, X9). Nothing here writes, locks or signals a run.
"""

from __future__ import annotations

import ctypes
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import termios
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping, Optional, Sequence

import orchestrator
from orchestrator.dashboard.commands import CommandModel, chat_state
from orchestrator.dashboard.models import DashboardIndexRow
from orchestrator.dashboard.projection import RunProjector
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.providers.registry import CLAUDE_SESSION_EXACT, CLAUDE_SESSION_NAMES, INTERACTIVE_CONTINUE
from orchestrator.workflow.evaluated.views import IN_FLIGHT

USER = "orc"
SERVER = "orc-chat"
MODULE = "orchestrator.dashboard.terminal"
TITLE = "orc chat: close this tab to leave"
LOCATOR = "ORCHESTRATOR_OUTPUT_BUNDLE_PATH"
# The variables of a Claude Code session the dashboard may have been started from (X9). `ttyd_env` drops every
# variable these rules match; a session's command unsets the names listed, so they are gone also from a session
# whose tmux server was started earlier with them in its environment.
CLAUDE_SESSION_PREFIX = "CLAUDE_CODE_"
SESSION_UNSET = (LOCATOR, *CLAUDE_SESSION_NAMES)
REQUEST_VALUE = re.compile(r"[A-Za-z0-9._-]{1,128}")
DIGEST = re.compile(r"[0-9a-f]{32}")
MEANING = {"pi": "a new fork of the call's conversation; the call's own conversation stays as it was",
           "claude": "a new fork of the call's conversation; the call's own conversation stays as it was",
           "codex": "a new fork of the call's conversation; the call's own conversation stays as it was",
           "agy": "the call's own conversation, continued: what you send is appended to it"}


def step_digest(identity: str) -> str:
    """The step as a request carries it: the first 32 hexadecimal digits of the SHA-256 of its identity (X4)."""
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def session_id(argv: Sequence[str]) -> str:
    """The native session locator (Pi's checked file), at its CLI's `INTERACTIVE_CONTINUE` position."""
    return argv[INTERACTIVE_CONTINUE[argv[0]][2].index("${SESSION_ID}")]


def session_name(workspace_root: Path, run_dir: str, identity: str, argv: Sequence[str]) -> str:
    """X6: `orc-chat-` and 16 hexadecimal digits of the SHA-256 of a JSON array of the resolved workspace root, the
    run directory name, the step identity and the continue command's session id."""
    key = json.dumps([str(Path(workspace_root).resolve()), run_dir, identity, session_id(argv)])
    return f"{SERVER}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"


def link(port: int, path: str, workspace_id: str, run_dir: str, identity: str) -> Optional[str]:
    """X4: the terminal address of one row; None when the workspace id or run directory name is outside the pattern."""
    values = (workspace_id, run_dir, step_digest(identity))
    if not all(REQUEST_VALUE.fullmatch(value) for value in values):
        return None
    return f"http://127.0.0.1:{port}/{path}/?" + "&".join(f"arg={value}" for value in values)


def ttyd_argv(port: int, path: str, password: str, roots: Iterable[Path]) -> list[str]:
    """X2: `ttyd`'s one argument list; the command is this interpreter running the wrapper over the roots."""
    return ["ttyd", "-d", "1", "-i", "lo", "-p", str(port), "-b", f"/{path}", "-c", f"{USER}:{password}", "-O", "-a",
            "-W", "-t", "disableLeaveAlert=true", "-t", "disableReconnect=true", "-t", f"titleFixed={TITLE}",
            sys.executable, "-P", "-m", MODULE, json.dumps([str(root) for root in roots])]


def ttyd_env(environ: Mapping[str, str]) -> dict[str, str]:
    """X2, X9: the dashboard's environment without a result locator and without the variables of a Claude Code
    session, with `PYTHONPATH` the parent directory of the imported `orchestrator` package, so the wrapper (run with
    `-P`) imports the dashboard's own code."""
    env = {name: value for name, value in environ.items()
           if name != LOCATOR and name not in CLAUDE_SESSION_EXACT and not name.startswith(CLAUDE_SESSION_PREFIX)}
    env["PYTHONPATH"] = str(Path(orchestrator.__file__).parent.parent)
    return env


# `dashboard --terminal`: start `ttyd` beside the dashboard and end it with the dashboard (X1, X3, X8)

START_SECONDS = 5
SHARED_MACHINE = ("Every account on this machine can read the terminal's password and path in the process list: "
                  "use --terminal only on a machine nobody else uses.")
EXIT_LINES = ("Terminal stopped. Its tmux sessions keep running:",
              f"  list them:   tmux -L {SERVER} ls",
              f"  end one:     tmux -L {SERVER} kill-session -t =<name>",
              f"  end all:     tmux -L {SERVER} kill-server")


class TerminalError(Exception):
    """The terminal cannot be started; the dashboard prints the reason and exits 2."""


@dataclass(frozen=True)
class Terminal:
    """A started terminal as the Chat tab links it (X10): its port, its base path and whether `ttyd` still runs."""

    port: int
    path: str
    alive: Callable[[], bool]

    def link(self, workspace_id: str, run_dir: str, identity: str) -> Optional[str]:
        return link(self.port, self.path, workspace_id, run_dir, identity)


def start(bound_host: str, roots: Iterable[Path]) -> tuple[Terminal, subprocess.Popen, str]:
    """X1: start `ttyd` from the calling (main) thread with the parent-death signal, on a free loopback port, under a
    new password and base path; return once it answers 401 with `realm="ttyd"`, else raise `TerminalError` (and end
    it). Returns the terminal, its process and the password, which the caller prints once."""
    if not ipaddress.ip_address(bound_host).is_loopback:
        raise TerminalError(f"--terminal needs a loopback address; the dashboard is bound to {bound_host}")
    programs = {name: shutil.which(name) for name in ("ttyd", "tmux")}
    missing = [name for name, found in programs.items() if found is None]
    if missing:
        raise TerminalError(f"--terminal needs {' and '.join(missing)} on PATH")
    port, path, password = _free_port(), secrets.token_hex(16), secrets.token_urlsafe(32)
    parent = os.getpid()
    process = subprocess.Popen(ttyd_argv(port, path, password, roots), executable=programs["ttyd"],
                               env=ttyd_env(os.environ), stdin=subprocess.DEVNULL, stdout=2,
                               preexec_fn=lambda: _die_with(parent))
    try:
        _wait_started(process, port, path)
    except BaseException:
        stop(process)
        raise
    return Terminal(port, path, lambda: process.poll() is None), process, password


def startup_lines(started: Terminal, password: str) -> list[str]:
    """X3: the lines printed once under the dashboard's address."""
    return [f"Terminal listening on http://127.0.0.1:{started.port}/", f"Terminal user: {USER}",
            f"Terminal password: {password}", SHARED_MACHINE]


def stop(process: subprocess.Popen) -> None:
    """End `ttyd` (SIGTERM, then SIGKILL after 5 seconds); its wrappers and tmux clients get SIGHUP from it."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def _die_with(parent: int) -> None:
    """In the child before exec: ask the kernel to SIGKILL it when the dashboard dies (`PR_SET_PDEATHSIG`, as
    `orchestrator/workflow/run_ref/holder_scope.py` does), and refuse to go on when the dashboard is already gone."""
    if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
        raise OSError("the parent-death signal could not be set")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_started(process: subprocess.Popen, port: int, path: str) -> None:
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise TerminalError(f"ttyd exited with status {process.returncode} before it started")
        if _answers(port, path) and process.poll() is None:     # alive also after it answered
            return
        time.sleep(0.05)
    raise TerminalError(f"ttyd did not start within {START_SECONDS} seconds")


def _answers(port: int, path: str) -> bool:
    """Whether a GET of the base path answers 401 with `realm="ttyd"`, as `ttyd` answers a request without the
    password."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", f"/{path}/")
        response = connection.getresponse()
        return response.status == 401 and 'realm="ttyd"' in (response.getheader("WWW-Authenticate") or "")
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


# The wrapper: `python -P -m orchestrator.dashboard.terminal <roots as JSON> <workspace id> <run dir> <step digest>`


class Refused(Exception):
    """A request the wrapper does not serve; `code` is printed, nothing of the request is."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def main(argv: Sequence[str]) -> int:
    """X4 to X6: resolve the row; attach to a live interactive pane at once, or, for an ended call, ask before a new
    session of its continue command; then become tmux. A refusal prints one line with its code and returns 2; a
    declined question returns 1."""
    os.environ.pop("PYTHONPATH", None)          # no session inherits the dashboard's import path
    try:
        row, run_dir, identity, reason, commands = _resolve(argv)
        if reason == "interactive":
            _attach(commands)                   # replaces this process, or refuses
        command, directory, name, outside = _continued(row, run_dir, identity, reason, commands)
        tmux = _tmux()
        if not _has_session(tmux, name) and not _confirmed(command, directory, outside):
            return 1
        _enter(directory)
    except Refused as refused:
        print(f"orc-chat: refused: {refused.code}", file=sys.stderr, flush=True)
        return 2
    os.execv(tmux, session_argv(name, directory, command.argv))
    return 0        # not reached


# The session's command. Its first argument is the launch directory: the pane enters it and checks that it is still
# that directory before anything starts (tmux enters it again by path when it starts the pane, after the wrapper's
# checks), else it says so and starts nothing. The CLI's words follow and travel as "$@", never joined into a string.
# A CLI that exits 0 ends its session; one that exits otherwise (127 when it cannot be started) leaves its error and
# its status on screen until Enter, and then the session ends.
SESSION_TAIL = ('cd -P -- "$1" && [ "$(pwd -P)" = "$1" ] || { printf "\\n[the launch directory changed; nothing was '
                'started; press Enter to close] "; read -r _; exit 2; }; shift; '
                '"$@" || { s=$?; printf "\\n[exited with status %s; press Enter to close] " "$s"; read -r _; }')


def session_argv(name: str, directory: Path, words: Sequence[str]) -> list[str]:
    """X6, X9: the tmux command line that attaches to the session `name` or creates it running `words` in `directory`
    through the tail, without the result locator and the known variables of a Claude Code session
    (`SESSION_UNSET`)."""
    unset = [word for variable in SESSION_UNSET for word in ("-u", variable)]
    return ["tmux", "-L", SERVER, "new-session", "-A", "-s", name, "--", "env", *unset, "sh", "-c", SESSION_TAIL,
            "sh", str(directory), *words]


def type_line(reason: Optional[str], commands: Sequence[CommandModel]) -> Optional[CommandModel]:
    """N10's type line of a live `interactive` row, the last of the attach lines `chat_state` gives it while its
    terminal runs under a trusted reservation; None for another row (X5)."""
    if reason == "interactive" and commands and commands[-1].argv[0] == "tmux":
        return commands[-1]
    return None


def _attach(commands: Sequence[CommandModel]) -> None:
    """X5, the attach: refuse `no_terminal` unless the row has its type line and the reservation's `tmux.sock` is a
    socket; discard input typed ahead and replace this process with the type line, word for word, `tmux` resolved to
    an absolute path. It enters no directory and asks nothing."""
    line = type_line("interactive", commands)
    if line is None or not _is_socket(line.argv[2]):
        raise Refused("no_terminal")
    tmux = _tmux()
    termios.tcflush(0, termios.TCIFLUSH)
    os.execv(tmux, [tmux, *line.argv[1:]])


def _is_socket(path: str) -> bool:
    try:
        return stat.S_ISSOCK(os.lstat(path).st_mode)
    except OSError:
        return False


def _resolve(argv: Sequence[str]) -> tuple[DashboardIndexRow, str, str, Optional[str], list[CommandModel]]:
    """The run's row, its directory name and identity, and the Chat tab's reason and commands for the row the three
    request values name."""
    if len(argv) != 4:
        raise Refused("arguments")
    roots, workspace_id, run_dir, digest = argv
    if not all(REQUEST_VALUE.fullmatch(value) for value in (workspace_id, run_dir)) or not DIGEST.fullmatch(digest):
        raise Refused("arguments")
    if not os.isatty(0):
        raise Refused("not_a_terminal")
    detail = _detail(roots, workspace_id, run_dir)
    step = next((step for step in detail.steps if step_digest(step.ref) == digest), None)
    if step is None:
        raise Refused("unknown_step")
    row = detail.row
    payload = detail.state["steps"][step.ref]
    if payload.get("managed"):
        raise Refused("managed")
    reason, commands = chat_state(row.workspace_root, row.run_root, payload,
                                  live=step.status in IN_FLIGHT)
    return row, run_dir, step.ref, reason, commands


def _continued(row: DashboardIndexRow, run_dir: str, identity: str, reason: Optional[str],
               commands: Sequence[CommandModel]) -> tuple[CommandModel, Path, str, bool]:
    """The continue command of an ended row, its launch directory, its session name and whether that directory lies
    outside the run's workspace root; any other row is refused with its reason code."""
    if reason != "call_ended":
        raise Refused(reason or "call_live")
    (command,) = commands
    directory = _launch_directory(command.cwd)
    outside = not directory.is_relative_to(row.workspace_root)
    return command, directory, session_name(row.workspace_root, run_dir, identity, command.argv), outside


def _detail(roots: str, workspace_id: str, run_dir: str):
    """The run as `DashboardApp._find_detail` finds it, among the scanned roots."""
    try:
        listed = json.loads(roots)
        if not isinstance(listed, list) or not all(isinstance(root, str) for root in listed):
            raise ValueError("roots")
        scanner = RunScanner(listed)
    except ValueError:
        raise Refused("arguments") from None
    for run in scanner.scan().runs:
        if run.workspace.id == workspace_id and run.run_dir_id == run_dir:
            return RunProjector().project_detail(run, attempt_files=False)
    raise Refused("unknown_run")


def launch_directory(cwd: Path) -> Optional[Path]:
    """X5: the call's recorded launch directory when it is an absolute path that resolves to itself (no component is
    a symlink), is a directory and does not end in `;` (it is an argument of tmux, which reads a trailing `;` as the
    end of a command); else None. The Chat tab offers a link and the wrapper starts a session only for such a
    directory, wherever the call's `:workspace` put it."""
    path = Path(cwd)
    if not path.is_absolute() or str(path).endswith(";"):
        return None
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return resolved if resolved == Path(os.path.abspath(path)) and resolved.is_dir() else None


def _launch_directory(cwd: Path) -> Path:
    directory = launch_directory(cwd)
    if directory is None:
        raise Refused("launch_directory")
    return directory


def _tmux() -> str:
    """The absolute path of `tmux` in an absolute entry of `PATH`, resolved before the wrapper enters the launch
    directory: an empty or relative entry is skipped, so a `tmux` in the launch directory or in the wrapper's own
    working directory (the dashboard's) is never the one run."""
    entries = [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(entry)]
    found = shutil.which("tmux", path=os.pathsep.join(entries))
    if found is None:
        raise Refused("no_tmux")
    return found


def _enter(directory: Path) -> None:
    """Enter the checked launch directory and refuse when what was entered is not it (a directory swapped for a
    symlink after the check)."""
    try:
        os.chdir(directory)
    except OSError:
        raise Refused("launch_directory") from None
    if os.getcwd() != str(directory):
        raise Refused("launch_directory")


def _has_session(tmux: str, name: str) -> bool:
    """Whether the `orc-chat` server has a session of exactly this name (`-t =<name>`)."""
    return subprocess.run([tmux, "-L", SERVER, "has-session", "-t", f"={name}"], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0


def _confirmed(command: CommandModel, directory: Path, outside: bool) -> bool:
    """X6: discard input typed ahead, say what would start and where (and when that is outside the run's workspace),
    and read one line; only `y` goes on."""
    termios.tcflush(0, termios.TCIFLUSH)
    where = f"in {directory}" + (" (outside the run's workspace)" if outside else "")
    lines = [f"No session is open for this call. Starting one runs {MEANING[command.argv[0]]}:",
             f"  {shlex.join(command.argv)}", where, *command.warnings]
    print("\n".join(_printable(line) for line in lines))
    print("Start it? Type y and Enter: ", end="", flush=True)
    return sys.stdin.buffer.readline().rstrip(b"\r\n") == b"y"


def _printable(text: str) -> str:
    """`text` with every control or other non-printable character replaced by `?`."""
    return "".join(character if character.isprintable() else "?" for character in text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
