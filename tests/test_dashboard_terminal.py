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

import orchestrator
from orchestrator.dashboard import terminal
from tests.test_dashboard_chat_tab import CLAUDE_ID, _names, _tab, ended  # noqa: F401 (a fixture)
from tests.dashboard_html import chat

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
