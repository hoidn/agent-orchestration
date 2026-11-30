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
import re
import sys
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

import orchestrator
from orchestrator.providers.registry import INTERACTIVE_CONTINUE

USER = "orc"
SERVER = "orc-chat"
MODULE = "orchestrator.dashboard.terminal"
TITLE = "orc chat: close this tab to leave"
LOCATOR = "ORCHESTRATOR_OUTPUT_BUNDLE_PATH"
REQUEST_VALUE = re.compile(r"[A-Za-z0-9._-]{1,128}")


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
