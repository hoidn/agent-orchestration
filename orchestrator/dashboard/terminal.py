"""The browser terminal of `dashboard --terminal` (design dashboard_chat X1 to X10).

The dashboard starts one `ttyd` beside itself, on loopback, under a per-launch password and base path (X2, X3). The
Chat tab of an ended plain call links to it with three request values: the workspace id, the run directory name and
the digest of the step identity (X4). `ttyd` runs this module as the wrapper, which resolves the row's continue
command again from the run's records through `chat_state`, asks before it starts a session, and replaces itself with
tmux on the server `orc-chat` (X5, X6). Nothing here writes, locks or signals a run.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import termios
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

import orchestrator
from orchestrator.dashboard.commands import CommandModel, chat_state
from orchestrator.dashboard.projection import RunProjector
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.providers.registry import INTERACTIVE_CONTINUE
from orchestrator.workflow.evaluated.views import IN_FLIGHT

USER = "orc"
SERVER = "orc-chat"
MODULE = "orchestrator.dashboard.terminal"
TITLE = "orc chat: close this tab to leave"
LOCATOR = "ORCHESTRATOR_OUTPUT_BUNDLE_PATH"
REQUEST_VALUE = re.compile(r"[A-Za-z0-9._-]{1,128}")
DIGEST = re.compile(r"[0-9a-f]{32}")
MEANING = {"claude": "a new fork of the call's conversation; the call's own conversation stays as it was",
           "codex": "a new fork of the call's conversation; the call's own conversation stays as it was",
           "agy": "the call's own conversation, continued: what you send is appended to it"}


def step_digest(identity: str) -> str:
    """The step as a request carries it: the first 32 hexadecimal digits of the SHA-256 of its identity (X4)."""
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def session_id(argv: Sequence[str]) -> str:
    """The session id of a continue command, at the place its CLI's row of `INTERACTIVE_CONTINUE` puts it."""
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
    """X2, X9: the dashboard's environment without a result locator, with `PYTHONPATH` the parent directory of the
    imported `orchestrator` package, so the wrapper (run with `-P`) imports the dashboard's own code."""
    env = {name: value for name, value in environ.items() if name != LOCATOR}
    env["PYTHONPATH"] = str(Path(orchestrator.__file__).parent.parent)
    return env


# The wrapper: `python -P -m orchestrator.dashboard.terminal <roots as JSON> <workspace id> <run dir> <step digest>`


class Refused(Exception):
    """A request the wrapper does not serve; `code` is printed, nothing of the request is."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def main(argv: Sequence[str]) -> int:
    """X4 to X6: resolve the row's continue command, ask before a new session, then become tmux. A refusal prints one
    line with its code and returns 2; a declined question returns 1."""
    os.environ.pop("PYTHONPATH", None)          # no session inherits the dashboard's import path
    try:
        command, directory, name = _resolve(argv)
    except Refused as refused:
        print(f"orc-chat: refused: {refused.code}", file=sys.stderr, flush=True)
        return 2
    if not _has_session(name) and not _confirmed(command, directory):
        return 1
    os.chdir(directory)
    os.execvp("tmux", ["tmux", "-L", SERVER, "start-server", ";", "set-option", "-g", "remain-on-exit", "failed", ";",
                       "new-session", "-A", "-s", name, "--", "env", "-u", LOCATOR, *command.argv])
    return 0        # not reached


def _resolve(argv: Sequence[str]) -> tuple[CommandModel, Path, str]:
    """The continue command of the row the three request values name, its launch directory and its session name."""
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
    reason, commands = chat_state(row.workspace_root, row.run_root, detail.state["steps"][step.ref],
                                  live=step.status in IN_FLIGHT)
    if reason != "call_ended":
        raise Refused(reason or "call_live")
    (command,) = commands
    directory = _launch_directory(row.workspace_root, command.cwd)
    return command, directory, session_name(row.workspace_root, run_dir, step.ref, command.argv)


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


def _launch_directory(workspace_root: Path, cwd: Path) -> Path:
    """X5: the launch directory, resolved, when it is a directory inside the (resolved) workspace root."""
    try:
        resolved = Path(cwd).resolve(strict=True)
    except OSError:
        raise Refused("launch_directory") from None
    if not resolved.is_dir() or not resolved.is_relative_to(workspace_root):
        raise Refused("launch_directory")
    return resolved


def _has_session(name: str) -> bool:
    """Whether the `orc-chat` server has a session of exactly this name (`-t =<name>`)."""
    return subprocess.run(["tmux", "-L", SERVER, "has-session", "-t", f"={name}"], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode == 0


def _confirmed(command: CommandModel, directory: Path) -> bool:
    """X6: discard input typed ahead, say what would start and where, and read one line; only `y` goes on."""
    termios.tcflush(0, termios.TCIFLUSH)
    lines = [f"No session is open for this call. Starting one runs {MEANING[command.argv[0]]}:",
             f"  {shlex.join(command.argv)}", f"in {directory}", *command.warnings]
    print("\n".join(_printable(line) for line in lines))
    print("Start it? Type y and Enter: ", end="", flush=True)
    return sys.stdin.buffer.readline().rstrip(b"\r\n") == b"y"


def _printable(text: str) -> str:
    """`text` with every control or other non-printable character replaced by `?`."""
    return "".join(character if character.isprintable() else "?" for character in text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
