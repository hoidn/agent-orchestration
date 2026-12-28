"""`dashboard --write` (design dashboard_chat B1 to B4, S1 to S9): the credential, the bind check and the response
headers of the write path, the one write (`POST .../chat/messages`) and its checks, and the Chat tab's form and frame.
Every test talks HTTP from the standard library to a real `make_dashboard_server` on a loopback port (in a thread),
or to `python -m orchestrator dashboard` in a subprocess. Reasons are read by their code, never by a sentence."""
from __future__ import annotations

import base64
import html
import http.client
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import pytest

from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import WriteRefused, make_dashboard_server
from orchestrator.workflow.evaluated import operator_messages as om
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests.dashboard_html import chat, messages, refreshes
from tests.stand_in_kit import REPO
from tests.test_dashboard_chat_tab import _names, chat_live, ended  # noqa: F401
from tests.test_dashboard_terminal import Dashboard as TerminalDashboard, _end_every_dashboard, dashboard_kit  # noqa: F401
from tests.test_workflow_evaluated_invalidate import _tree_bytes

WRITE_HEADERS = {"Referrer-Policy": "same-origin", "Cache-Control": "no-store",
                 "Cross-Origin-Resource-Policy": "same-origin"}
TABS = ("activity", "prompt", "result", "errors", "chat", "source")
LISTENING = re.compile(r"Dashboard listening on http://127\.0\.0\.1:(\d+)/runs")


@contextmanager
def serving(workspace: Path, *, write: bool):
    """A real dashboard on a free loopback port, served from a thread."""
    server = make_dashboard_server(scanner=RunScanner([workspace]), host="127.0.0.1", port=0, write=write)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def basic(secret: str, user: str = "orc") -> str:
    return "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()


def request(port: int, method: str, target: str, *, secret: str | None = None, headers=None, body: bytes | None = None,
            host: str | None = None, address: str = "127.0.0.1"):
    """One request to `address` with exactly the headers given (a `Host` naming the port unless `host`); returns the
    status, the headers as a list of pairs, and the body."""
    connection = http.client.HTTPConnection(address, port, timeout=30)
    try:
        connection.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", host or f"127.0.0.1:{port}")
        if secret is not None:
            connection.putheader("Authorization", basic(secret))
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        connection.endheaders(body)
        response = connection.getresponse()
        return response.status, response.getheaders(), response.read()
    finally:
        connection.close()


def _header(pairs, name: str):
    return next((value for key, value in pairs if key.lower() == name.lower()), None)


def _run_targets(run_root: Path) -> list[str]:
    """Every read route of the kit's run: the run page with each row and tab, the effect pages, the state page, a
    file page and its raw download."""
    base = f"/runs/w0/{quote(run_root.name)}"
    rows = list(_names(run_root).values())
    return ["/", "/runs", base, f"{base}/state", f"{base}/files/run/run.json", f"{base}/files/run/run.json?raw=1",
            *(f"{base}?step={quote(identity, safe='')}&tab={tab}" for identity in rows for tab in TABS),
            *(f"{base}/steps/{quote(identity)}" for identity in rows),
            f"{base}/chat/stream?step={quote(rows[0], safe='')}", f"{base}/no/such/route", "/nope"]


# T4.1: S1 to S3 and the headers of S7


def test_credential_is_required_on_every_route_under_write(ended):
    kit, run_root = ended
    with serving(kit.ws, write=True) as server:
        port, secret = server.server_address[1], server.app.write.secret
        targets = _run_targets(run_root)
        missing = {target: request(port, "GET", target)[:2] for target in targets}
        wrong = {target: request(port, "GET", target, secret=secret[:-1] + "x")[0] for target in targets}
        other_user = request(port, "GET", "/runs", headers={"Authorization": basic(secret, "root")})[0]
        posted = request(port, "POST", f"/runs/w0/{quote(run_root.name)}/chat/messages", body=b"")[0]
        good = {target: request(port, "GET", target, secret=secret)[0] for target in targets}
    assert {target: status for target, (status, _) in missing.items()} == dict.fromkeys(targets, 401)
    assert all((_header(pairs, "WWW-Authenticate") or "").startswith("Basic realm=") for _, pairs in missing.values())
    assert (wrong, other_user, posted) == (dict.fromkeys(targets, 401), 401, 401)
    assert 401 not in good.values() and good[f"/runs/w0/{quote(run_root.name)}/files/run/run.json?raw=1"] == 200


def test_credential_is_256_bits_drawn_at_each_launch(tmp_path):
    secrets = []
    for _ in range(2):
        with serving(tmp_path, write=True) as server:
            secrets.append(server.app.write.secret)
    assert (len(set(secrets)), all(re.fullmatch(r"[A-Za-z0-9_-]{43}", secret) for secret in secrets)) == (2, True)


def test_headers_of_s7_are_on_every_response_under_write(ended):
    kit, run_root = ended
    with serving(kit.ws, write=True) as server:
        port, secret = server.server_address[1], server.app.write.secret
        responses = [request(port, "GET", target, secret=secret) for target in _run_targets(run_root)]
        responses += [request(port, "GET", "/runs"), request(port, "GET", "/runs", secret=secret, host="evil.example"),
                      request(port, "PUT", "/runs", secret=secret), request(port, "HEAD", "/runs", secret=secret)]
    statuses = {status for status, _, _ in responses}
    missing = [(status, name) for status, pairs, _ in responses for name, value in WRITE_HEADERS.items()
               if _header(pairs, name) != value]
    assert ({200, 401, 404, 421} <= statuses, missing) == (True, [])


def test_headers_without_write_carry_none_of_the_write_path_s(ended):
    kit, run_root = ended
    with serving(kit.ws, write=False) as server:
        port = server.server_address[1]
        responses = [request(port, "GET", target) for target in _run_targets(run_root)]
    names = {name.lower() for _, pairs, _ in responses for name, _ in pairs}
    assert ({status for status, _, _ in responses} <= {200, 302, 404},
            names & {name.lower() for name in (*WRITE_HEADERS, "WWW-Authenticate")}) == (True, set())


def test_bind_to_an_address_that_is_not_loopback_is_refused(tmp_path):
    with pytest.raises(WriteRefused, match="0.0.0.0"):
        make_dashboard_server(scanner=RunScanner([tmp_path]), host="0.0.0.0", port=0, write=True)


def test_bind_to_another_loopback_address_or_name_is_served(tmp_path):
    for host, address in (("127.0.0.2", "127.0.0.2"), ("localhost", "127.0.0.1")):
        with serving_on(tmp_path, host) as (port, secret):
            assert request(port, "GET", "/runs", secret=secret, host=f"{host}:{port}", address=address)[0] == 200


@contextmanager
def serving_on(workspace: Path, host: str):
    server = make_dashboard_server(scanner=RunScanner([workspace]), host=host, port=0, write=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], server.app.write.secret
    finally:
        server.shutdown()
        server.server_close()


class Dashboard:
    """`python -P -m orchestrator dashboard --workspace W --port 0 ARGUMENTS` with `PYTHONPATH` the given tree; its
    standard output read line by line, its standard error kept in a file."""

    def __init__(self, workspace: Path, tree: Path, capture: Path, *arguments: str, now: str | None = None) -> None:
        self.err_path = capture / f"{os.getpid()}-{id(self)}.err"
        command = [sys.executable, "-P", "-m", "orchestrator", "dashboard", "--workspace", str(workspace), "--port",
                   "0", *arguments]
        if now is not None:
            command = [sys.executable, "-P", "-c",
                       "import sys; from functools import partial; from orchestrator.dashboard import server; "
                       "server.DashboardApp = partial(server.DashboardApp, now=sys.argv.pop(1)); "
                       "from orchestrator.cli.main import entry; entry()", now, *command[4:]]
        with self.err_path.open("wb") as err:
            self.process = subprocess.Popen(
                command, env={**os.environ, "PYTHONPATH": str(tree), "PYTHONUNBUFFERED": "1"}, cwd=capture,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, text=True)
        self.lines: list[str] = []

    def read_until(self, pattern: str) -> re.Match:
        """Lines of standard output until one matches `pattern` (the dashboard's start lines)."""
        while True:
            line = self.process.stdout.readline()
            assert line, (self.lines, self.err_path.read_text())
            self.lines.append(line)
            if found := re.search(pattern, line):
                return found

    def stop(self) -> tuple[int, str, str]:
        """SIGINT, then the exit status, the rest of standard output and standard error."""
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
        rest, _ = self.process.communicate(timeout=30)
        return self.process.returncode, "".join(self.lines) + rest, self.err_path.read_text()


@pytest.fixture
def dashboards(tmp_path):
    """Starts `Dashboard`s and kills any left running at the end."""
    started: list[Dashboard] = []

    def start(workspace: Path, *arguments: str, tree: Path = REPO, now: str | None = None) -> Dashboard:
        started.append(Dashboard(workspace, tree, tmp_path, *arguments, now=now))
        return started[-1]
    yield start
    for dashboard in started:
        if dashboard.process.poll() is None:
            dashboard.process.kill()
            dashboard.process.communicate(timeout=30)


def test_bind_refusal_through_the_command_exits_2_and_prints_no_secret(tmp_path, dashboards):
    dashboard = dashboards(tmp_path, "--host", "0.0.0.0", "--write")
    dashboard.process.wait(timeout=60)
    status, out, err = dashboard.stop()
    assert (status, out, "0.0.0.0" in err) == (2, "", True)


def test_credential_secret_is_printed_once_and_is_in_no_page_log_line_or_argument(ended, dashboards):
    kit, run_root = ended
    dashboard = dashboards(kit.ws, "--write")
    port = int(dashboard.read_until(LISTENING.pattern)[1])
    secret = dashboard.read_until(r"Dashboard secret: (\S+)")[1]
    pid = dashboard.process.pid
    process_text = Path(f"/proc/{pid}/cmdline").read_bytes() + Path(f"/proc/{pid}/environ").read_bytes()
    responses = [request(port, "GET", target, secret=secret) for target in _run_targets(run_root)]
    responses += [request(port, "GET", "/runs", secret=secret + "x"),
                  request(port, "POST", f"/runs/w0/{quote(run_root.name)}/chat/messages", secret=secret, body=b"x=1",
                          headers={"Content-Length": "3"})]
    status, out, err = dashboard.stop()
    shown = [body + repr(pairs).encode() for _, pairs, body in responses]
    tokens = (secret.encode(), basic(secret).split()[1].encode())
    assert (status, out.count(secret), "Dashboard user: orc" in out, [token for token in tokens if token in process_text],
            [token for token in tokens if token.decode() in err], [token for token in tokens for page in shown
                                                                     if token in page]) == (0, 1, True, [], [], [])


# The named invariant: without `--write` the dashboard serves what `main` serves (compared with `main`'s package)


def _base_tree(root: Path) -> Path:
    """The `orchestrator` package as `main` has it (the dashboard without this branch's write path); skipped where git
    or a `main` branch is not there."""
    archive = subprocess.run(["git", "-C", str(REPO), "archive", "main", "orchestrator"], capture_output=True,
                             check=False)
    if archive.returncode != 0:
        pytest.skip(f"no main branch to compare with: {archive.stderr.decode(errors='replace').strip()}")
    tree = root / "base"
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(tree, filter="data")
    return tree


def _target_version(tree: Path) -> str:
    source = (tree / "orchestrator" / "contracts" / "closed_program" / "targets.py").read_text(encoding="utf-8")
    match = re.search(r'^CURRENT_TARGET_DSL_VERSION = "([^"]+)"$', source, re.MULTILINE)
    assert match
    return match[1]


def _base_dashboard_with_current_reader(root: Path, base: Path) -> Path:
    """Use main whole when its reader target matches; otherwise keep its dashboard with this branch's reader."""
    if _target_version(base) == _target_version(REPO):
        return base
    tree = root / "base-dashboard-current-reader"
    tree.mkdir()
    shutil.copytree(REPO / "orchestrator", tree / "orchestrator",
                    ignore=shutil.ignore_patterns("__pycache__", "dashboard"))
    shutil.copytree(base / "orchestrator" / "dashboard", tree / "orchestrator" / "dashboard")
    assert ((tree / "orchestrator" / "dashboard" / "server.py").read_bytes()
            == (base / "orchestrator" / "dashboard" / "server.py").read_bytes())
    return tree


def _served(port: int, targets: list[str], run_root: Path) -> list:
    """Each GET of `targets`, then a POST, a HEAD and a PUT, as (status, headers but `Date`, body); then the bytes of
    the server's answers to `_malformed`'s requests, but their `Date`."""
    write = f"/runs/w0/{quote(run_root.name)}/chat/messages"
    responses = [request(port, "GET", target) for target in targets]
    responses += [request(port, "POST", write, body=b"text=x", headers={"Content-Length": "6"}),
                  request(port, "POST", targets[2]), request(port, "HEAD", "/runs"), request(port, "PUT", "/runs")]
    served = [(status, [pair for pair in pairs if pair[0].lower() != "date"], body) for status, pairs, body in responses]
    return served + [re.sub(rb"\r\nDate: [^\r]*", b"", _raw(port, data)) for data in _malformed(port).values()]


def _compare_with_base(tmp_path, dashboards, workspace: Path, run_root: Path, extra: list[str]):
    targets = _run_targets(run_root) + extra
    base = _base_dashboard_with_current_reader(tmp_path, _base_tree(tmp_path))
    now = datetime.now(timezone.utc).isoformat()
    seen = []
    for tree in (base, REPO):
        dashboard = dashboards(workspace, tree=tree, now=now)
        seen.append(_served(int(dashboard.read_until(LISTENING.pattern)[1]), targets, run_root))
        dashboard.stop()
    before, after = seen
    assert len(before) == len(after)
    assert [index for index, pair in enumerate(zip(before, after, strict=True)) if pair[0] != pair[1]] == []


def test_without_write_every_response_of_an_ended_run_is_byte_identical_to_main_s(ended, tmp_path, dashboards):
    kit, run_root = ended
    identity = quote(_names(run_root)["item0"], safe="")
    _compare_with_base(tmp_path, dashboards, kit.ws, run_root,
                       [f"/runs/w0/{quote(run_root.name)}?step={identity}&tab=chat&refused=call_ended"])


def test_without_write_every_response_of_a_live_chat_run_is_as_main_s(chat_live, tmp_path, dashboards):
    kit, run_root, _process = chat_live
    identity = quote(_names(run_root)["item0"], safe="")
    _compare_with_base(tmp_path, dashboards, kit.ws, run_root,
                       [f"/runs/w0/{quote(run_root.name)}?step={identity}&tab=chat&refused=call_ended"])


# T4.2: S4, S5, B2: `POST /runs/<workspace>/<run>/chat/messages`


FORM = "application/x-www-form-urlencoded"


@pytest.fixture
def live_write(chat_live):
    """`chat_live` (a `--chat` kit run whose `claude` item blocks in its first turn) under a `--write` dashboard."""
    kit, run_root, process = chat_live
    with serving(kit.ws, write=True) as server:
        yield kit, run_root, process, server, _names(run_root)["item0"]


def _fields(server, run_root: Path, identity: str, *, attempt: str = "1", text: str = "hello", run: str | None = None,
            workspace: str = "w0") -> dict[str, str]:
    """A message form's fields with the token the dashboard makes for that workspace, run, step and attempt."""
    token = server.app.write.token(workspace, run or run_root.name, identity, attempt)
    return {"step": identity, "attempt": attempt, "token": token, "text": text}


def _post(server, run_root: Path, fields, *, headers=None, body: bytes | None = None, path: str | None = None,
          secret: str | None = None, host: str | None = None):
    """A form post as a browser sends it from the dashboard's own page, `headers` overriding (None drops one)."""
    port = server.server_address[1]
    body = urlencode(fields).encode() if body is None else body
    sent = {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin", "Content-Type": FORM,
            "Content-Length": str(len(body)), **(headers or {})}
    return request(port, "POST", path or f"/runs/w0/{quote(run_root.name)}/chat/messages",
                   secret=secret or server.app.write.secret, body=body, host=host,
                   headers={name: value for name, value in sent.items() if value is not None})


def _messages_dir(run_root: Path, identity: str, attempt: int = 1) -> Path:
    row = load_evaluated_view(run_root)["steps"][identity]
    return run_root / om.attempt_directory(row["result_path"], attempt) / "messages"


def _message_files(run_root: Path, identity: str) -> list[str]:
    return sorted(path.name for path in _messages_dir(run_root, identity).glob("[0-9][0-9][0-9][0-9].json"))


def _location(pairs) -> tuple[str, dict[str, list[str]]]:
    parts = urlsplit(_header(pairs, "Location"))
    return parts.path, parse_qs(parts.query)


def test_post_good_creates_one_message_file_and_changes_nothing_else(live_write):
    kit, run_root, process, server, identity = live_write
    process.send_signal(signal.SIGSTOP)        # the run cannot answer, so only the dashboard's write can show
    try:
        before = _tree_bytes(kit.root)
        status, pairs, _ = _post(server, run_root, _fields(server, run_root, identity, text='a "line"\nand <b>'))
        after = _tree_bytes(kit.root)
    finally:
        process.send_signal(signal.SIGCONT)
    changed = sorted(name for name in {*before, *after} if before.get(name) != after.get(name))
    message = json.loads((_messages_dir(run_root, identity) / "0001.json").read_text())
    assert (status, _location(pairs), [Path(name).relative_to(Path(changed[0]).parent).as_posix() for name in changed],
            message["via"], message["text"]) == (
        303, (f"/runs/w0/{run_root.name}", {"step": [identity], "tab": ["chat"]}), ["0001.json"], "dashboard",
        'a "line"\nand <b>')


def test_post_reaches_the_call_and_reads_offered(live_write):
    kit, run_root, _process, server, identity = live_write
    assert _post(server, run_root, _fields(server, run_root, identity))[0] == 303
    outcome = _messages_dir(run_root, identity) / "0001.outcome.json"
    deadline = time.monotonic() + 10
    while not outcome.exists():
        assert time.monotonic() < deadline, "the run did not answer"
        time.sleep(0.05)
    assert json.loads(outcome.read_text())["status"] == "offered"


@pytest.mark.parametrize("origin", ["http://evil.example", "http://127.0.0.1:1", "null", None, "https://127.0.0.1:{port}",
                                    "http://127.0.0.1:{port}/", "http://localhost.evil.example:{port}"])
def test_post_with_a_foreign_null_or_missing_origin_is_403_and_writes_nothing(live_write, origin):
    _kit, run_root, _process, server, identity = live_write
    headers = {"Origin": None if origin is None else origin.format(port=server.server_address[1])}
    assert (_post(server, run_root, _fields(server, run_root, identity), headers=headers)[0],
            _message_files(run_root, identity)) == (403, [])


@pytest.mark.parametrize(("site", "status"), [("cross-site", 403), ("same-site", 403), ("same-origin", 303),
                                              ("none", 303), (None, 303)])
def test_post_sec_fetch_site_when_present_is_same_origin_or_none(live_write, site, status):
    _kit, run_root, _process, server, identity = live_write
    response = _post(server, run_root, _fields(server, run_root, identity), headers={"Sec-Fetch-Site": site})
    assert (response[0], len(_message_files(run_root, identity))) == (status, 1 if status == 303 else 0)


@pytest.mark.parametrize("other", ["step", "attempt", "run", "workspace", "launch"])
def test_post_with_a_token_made_for_another_step_attempt_run_or_launch_is_403(live_write, other):
    kit, run_root, _process, server, identity = live_write
    fields = _fields(server, run_root, identity)
    if other == "launch":       # the same values signed by an earlier launch's secret
        with serving(kit.ws, write=True) as earlier:
            fields["token"] = _fields(earlier, run_root, identity)["token"]
    else:
        made = {"step": {"identity": "root/other"}, "attempt": {"attempt": "2"}, "run": {"run": "20260101T000000Z-other"},
                "workspace": {"workspace": "w1"}}[other]
        fields["token"] = _fields(server, run_root, made.pop("identity", identity), **made)["token"]
    assert (_post(server, run_root, fields)[0], _message_files(run_root, identity)) == (403, [])


@pytest.mark.parametrize("case", ["over_limit", "no_length", "chunked", "text_plain", "multipart", "extra_field",
                                  "repeated_field", "missing_field", "not_ascii", "bad_token"])
def test_post_body_outside_s4_is_403_and_writes_nothing(live_write, case):
    _kit, run_root, _process, server, identity = live_write
    fields = _fields(server, run_root, identity)
    good = urlencode(fields)
    body, headers = {
        "over_limit": ((good + "&pad=" + "x" * 32_768).encode(), {}),
        "no_length": (good.encode(), {"Content-Length": None}),
        "chunked": (good.encode(), {"Content-Length": None, "Transfer-Encoding": "chunked"}),
        "text_plain": (good.encode(), {"Content-Type": "text/plain"}),
        "multipart": (good.encode(), {"Content-Type": "multipart/form-data; boundary=x"}),
        "extra_field": ((good + "&by=mallory").encode(), {}),
        "repeated_field": ((good + "&text=again").encode(), {}),
        "missing_field": (urlencode({k: v for k, v in fields.items() if k != "attempt"}).encode(), {}),
        "not_ascii": ((good + "é").encode(), {}),
        "bad_token": (urlencode({**fields, "token": fields["token"][:-1] + "0"}).encode(), {}),
    }[case]
    if case == "bad_token" and fields["token"].endswith("0"):
        body = urlencode({**fields, "token": fields["token"][:-1] + "1"}).encode()
    assert (_post(server, run_root, fields, body=body, headers=headers)[0], _message_files(run_root, identity)) == (
        403, [])


def test_post_to_another_route_or_with_a_foreign_host_writes_nothing(live_write):
    _kit, run_root, _process, server, identity = live_write
    fields = _fields(server, run_root, identity)
    statuses = [_post(server, run_root, fields, path=path)[0] for path in (
        f"/runs/w0/{quote(run_root.name)}", f"/runs/w0/{quote(run_root.name)}/chat/messages?x=1",
        f"/runs/w0/{quote(run_root.name)}/chat/stream")]
    foreign = _post(server, run_root, fields, host="evil.example")
    assert (statuses, foreign[0], _message_files(run_root, identity)) == ([405, 405, 405], 421, [])


def test_post_for_an_unknown_step_or_run_is_404(live_write):
    _kit, run_root, _process, server, identity = live_write
    unknown_step = _post(server, run_root, _fields(server, run_root, "root/no-such-step"))
    other = "20260101T000000Z-other"
    unknown_run = _post(server, run_root, _fields(server, run_root, identity, run=other),
                        path=f"/runs/w0/{other}/chat/messages")
    assert (unknown_step[0], unknown_run[0], _message_files(run_root, identity)) == (404, 404, [])


def test_post_for_an_ended_attempt_writes_nothing_and_answers_the_tab_with_call_ended(live_write):
    kit, run_root, process, server, identity = live_write
    fields = _fields(server, run_root, identity)
    kit.release("item0")
    kit.release("serial")
    process.communicate(timeout=120)
    before = _tree_bytes(kit.root)
    status, pairs, _ = _post(server, run_root, fields)
    path, query = _location(pairs)
    page = request(server.server_address[1], "GET", _header(pairs, "Location"), secret=server.app.write.secret)[2]
    assert (status, path, query, _tree_bytes(kit.root) == before,
            re.findall(r'data-refused="([^"]*)"', page.decode())) == (
        303, f"/runs/w0/{run_root.name}", {"step": [identity], "tab": ["chat"], "refused": ["call_ended"]}, True,
        ["call_ended"])


def test_post_for_a_later_attempt_than_the_row_s_is_call_ended(live_write):
    _kit, run_root, _process, server, identity = live_write
    _status, pairs, _ = _post(server, run_root, _fields(server, run_root, identity, attempt="2"))
    assert (_location(pairs)[1].get("refused"), _message_files(run_root, identity)) == (["call_ended"], [])


@pytest.mark.parametrize(("text", "code"), [("nul\0byte", "message_invalid"), ("x" * 8_001, "message_invalid")],
                         ids=["nul", "8001_bytes"])
def test_post_of_a_message_outside_o3_s_limits_answers_its_refusal_and_writes_nothing(live_write, text, code):
    _kit, run_root, _process, server, identity = live_write
    _status, pairs, _ = _post(server, run_root, _fields(server, run_root, identity, text=text))
    assert (_location(pairs)[1].get("refused"), _message_files(run_root, identity)) == ([code], [])


def test_post_after_the_input_closed_answers_input_closed(live_write):
    _kit, run_root, _process, server, identity = live_write
    (_messages_dir(run_root, identity) / "closed").touch()
    _status, pairs, _ = _post(server, run_root, _fields(server, run_root, identity))
    assert (_location(pairs)[1].get("refused"), _message_files(run_root, identity)) == (["input_closed"], [])


def test_post_without_write_is_refused_by_the_server_as_before(chat_live):
    kit, run_root, _process = chat_live
    with serving(kit.ws, write=False) as server:
        port = server.server_address[1]
        status = request(port, "POST", f"/runs/w0/{quote(run_root.name)}/chat/messages", body=b"text=x",
                         headers={"Content-Type": FORM, "Content-Length": "6", "Origin": f"http://127.0.0.1:{port}"})[0]
    assert (status, _message_files(run_root, _names(run_root)["item0"])) == (501, [])


# T4.3: B2 to B4 and the rest of S7: the form, the frame and the content policy

ATTRIBUTE = re.compile(r'([a-z-]+)="([^"]*)"')


def _forms(page: str) -> list[dict]:
    """Each `<form>` of a page: its attributes, its hidden fields, the names of its text areas and its buttons."""
    found = []
    for attributes, inner in re.findall(r"<form ([^>]*)>(.*?)</form>", page, re.S):
        hidden = {}
        for tag in re.findall(r'<input [^>]*type="hidden"[^>]*>', inner):
            fields = {name: html.unescape(value) for name, value in ATTRIBUTE.findall(tag)}
            hidden[fields["name"]] = fields["value"]
        found.append({"attributes": {name: html.unescape(value) for name, value in ATTRIBUTE.findall(attributes)},
                      "hidden": hidden, "textareas": re.findall(r'<textarea [^>]*name="([^"]*)"', inner),
                      "buttons": len(re.findall(r"<button\b", inner))})
    return found


def _get(server, target: str):
    """A GET as a browser makes it: without the address's fragment."""
    return request(server.server_address[1], "GET", target.split("#", 1)[0], secret=server.app.write.secret)


def _stream(server, run_root: Path, identity: str) -> Path:
    """The row's readable stream, once a message posted through the form has been offered and shown in it (the
    blocked stand-in writes nothing of its own until it is released)."""
    assert _post(server, run_root, _fields(server, run_root, identity, text="shown in the stream"))[0] == 303
    path = run_root / Path(load_evaluated_view(run_root)["steps"][identity]["result_path"]).parent / "activity.txt"
    deadline = time.monotonic() + 30
    while not (path.exists() and path.stat().st_size > 0):
        assert time.monotonic() < deadline, "the stream stayed empty"
        time.sleep(0.05)
    return path


def _chat_tab(run_root: Path, identity: str, tab: str = "chat") -> str:
    return f"/runs/w0/{quote(run_root.name)}?step={quote(identity, safe='')}&tab={tab}"


def _frame_src(page: str) -> str:
    (src,) = re.findall(r'<iframe [^>]*src="([^"]*)"', page)
    return html.unescape(src)


def _refresh(page: str):
    """The frame's reload: (seconds, the address it loads), or None."""
    found = re.findall(r'<meta http-equiv="refresh" content="([^"]*)">', page)
    if not found:
        return None
    seconds, _, address = html.unescape(found[0]).partition("; url=")
    return int(seconds), address


def test_form_on_the_chat_tab_of_a_row_that_accepts_messages_under_write(live_write):
    _kit, run_root, _process, server, identity = live_write
    status, pairs, body = _get(server, _chat_tab(run_root, identity))
    page = body.decode()
    (form,) = _forms(page)
    assert (status, form["attributes"]["method"], form["attributes"]["action"], form["hidden"], form["textareas"],
            form["buttons"], [command[3:5] for command in chat(page)["commands"]]) == (
        200, "post", f"/runs/w0/{run_root.name}/chat/messages",
        {"step": identity, "attempt": "1", "token": server.app.write.token("w0", run_root.name, identity, "1")},
        ["text"], 1, [[]])


def test_form_posted_as_the_page_gives_it_creates_the_message(live_write):
    _kit, run_root, _process, server, identity = live_write
    status, pairs, body = _get(server, _chat_tab(run_root, identity))
    (form,) = _forms(body.decode())
    posted = _post(server, run_root, {**form["hidden"], "text": "from the form"}, path=form["attributes"]["action"])
    message = json.loads((_messages_dir(run_root, identity) / "0001.json").read_text())
    assert (_header(pairs, "Referrer-Policy"), posted[0], message["text"], message["via"]) == (
        "same-origin", 303, "from the form", "dashboard")


def test_form_is_absent_without_write_and_the_message_line_is_shown(chat_live):
    kit, run_root, _process = chat_live
    identity = _names(run_root)["item0"]
    with serving(kit.ws, write=False) as server:
        page = request(server.server_address[1], "GET", _chat_tab(run_root, identity))[2].decode()
    assert (_forms(page), "<iframe" in page, chat(page)["commands"][-1][3:5]) == ([], False, ["orchestrator", "message"])


def test_form_is_absent_for_an_ended_row_another_tab_and_a_row_that_cannot_be_messaged(ended, live_write):
    kit, run_root = ended
    with serving(kit.ws, write=True) as server:
        ended_pages = [_get(server, _chat_tab(run_root, identity))[2].decode()
                       for identity in _names(run_root).values()]
    _kit, live_root, _process, live_server, identity = live_write
    other_tabs = [_get(live_server, _chat_tab(live_root, identity, tab))[2].decode()
                  for tab in ("activity", "prompt", "result", "errors", "source")]
    assert [page for page in ended_pages + other_tabs if "<form" in page or "<iframe" in page] == []


def test_form_page_does_not_reload_itself_and_its_frame_reloads_while_the_row_is_live(live_write):
    kit, run_root, process, server, identity = live_write
    stream = _stream(server, run_root, identity)
    page = _get(server, _chat_tab(run_root, identity))[2].decode()
    src = _frame_src(page)
    frames = [_get(server, src)]
    seconds, following = _refresh(frames[0][2].decode())
    frames.append(_get(server, following))
    later = _refresh(frames[1][2].decode())
    size = stream.stat().st_size
    kit.release("item0")
    kit.release("serial")
    process.communicate(timeout=120)
    ended_frame = _get(server, src)[2].decode()
    first, second = urlsplit(following), urlsplit(later[1])
    assert (refreshes(page), urlsplit(src).path, seconds, first.path, parse_qs(first.query)["step"],
            first.query != second.query, parse_qs(first.query)["size"], [status for status, _, _ in frames],
            _refresh(ended_frame)) == (
        False, f"/runs/w0/{run_root.name}/chat/stream", 3, f"/runs/w0/{run_root.name}/chat/stream", [identity], True,
        [str(size)], [200, 200], None)


def test_frame_addresses_carry_no_fragment_so_a_reload_moves_no_page(live_write):
    """B3 as built: neither the frame's address nor its reload address has a fragment, whose navigation scrolled the
    top page to the frame at every reload; the stream's end is shown by its box (`test_frame_box_...`)."""
    _kit, run_root, _process, server, identity = live_write
    _stream(server, run_root, identity)
    src = _frame_src(_get(server, _chat_tab(run_root, identity))[2].decode())
    following = _refresh(_get(server, src)[2].decode())[1]
    assert (urlsplit(src).fragment, urlsplit(following).fragment, "#" in src + following) == ("", "", False)


def test_frame_box_shows_the_stream_from_its_end_without_script(live_write):
    """B3 as built: the stream's text is the one child of a box laid out as a reversed column that scrolls, which a
    browser keeps anchored at its end; the stream's last line is the last line of that box."""
    _kit, run_root, _process, server, identity = live_write
    stream = _stream(server, run_root, identity)
    frame = _get(server, _frame_src(_get(server, _chat_tab(run_root, identity))[2].decode()))[2].decode()
    style = re.search(r"<style>(.*?)</style>", frame, re.S)[1]
    rule = re.search(r"\.stream\{([^}]*)\}", style)[1]
    (box,) = re.findall(r'<div class="stream"><div><pre>(.*?)</pre></div></div>', frame, re.S)
    assert ({"display:flex", "flex-direction:column-reverse", "overflow-y:auto"} <= set(rule.split(";")),
            html.unescape(box).splitlines()[-1], "<script" in frame) == (
        True, stream.read_text().splitlines()[-1], False)


def test_frame_of_an_unknown_step_is_404(live_write):
    _kit, run_root, _process, server, _identity = live_write
    target = f"/runs/w0/{quote(run_root.name)}/chat/stream?step=root%2Fno-such-step"
    assert [_get(server, target)[0], _get(server, f"/runs/w0/{quote(run_root.name)}/chat/stream")[0]] == [404, 404]


def test_frame_policy_lets_the_run_page_frame_and_post_and_only_the_dashboard_frame_the_stream(live_write):
    _kit, run_root, _process, server, identity = live_write
    run_page = _header(_get(server, _chat_tab(run_root, identity))[1], "Content-Security-Policy")
    frame = _header(_get(server, f"/runs/w0/{quote(run_root.name)}/chat/stream?step={quote(identity, safe='')}")[1],
                    "Content-Security-Policy")
    others = {_header(_get(server, target)[1], "Content-Security-Policy")
              for target in ("/runs", f"/runs/w0/{quote(run_root.name)}/state")}
    directives = lambda policy: {part.strip() for part in policy.split(";")}     # noqa: E731
    assert ({"frame-src 'self'", "form-action 'self'", "frame-ancestors 'none'", "script-src 'none'"}
            <= directives(run_page),
            {"frame-ancestors 'self'", "script-src 'none'"} <= directives(frame), "frame-ancestors 'none'" in frame,
            "frame-src 'self'" in frame, [policy for policy in others if "frame-src" in policy or "form-action" in policy
                                          or "frame-ancestors 'none'" not in policy]) == (True, True, False, False, [])


def test_form_no_response_under_write_holds_a_script(live_write):
    _kit, run_root, _process, server, identity = live_write
    targets = _run_targets(run_root) + [_frame_src(_get(server, _chat_tab(run_root, identity))[2].decode())]
    responses = [_get(server, target) for target in targets]
    html_policies = [_header(pairs, "Content-Security-Policy") for _, pairs, _ in responses
                     if (_header(pairs, "Content-Type") or "").startswith("text/html")]
    assert ([target for target, (_, _, body) in zip(targets, responses) if b"<script" in body.lower()],
            [policy for policy in html_policies if "script-src 'none'" not in policy]) == ([], [])


def test_credential_of_write_and_the_terminal_s_password_are_separate_under_both_flags(dashboard_kit):
    """`--write` with `--terminal`: each prints its own credential once; the dashboard's routes take only its own."""
    import signal as signals
    dashboard = TerminalDashboard(dashboard_kit, "--terminal", "--write")
    port = dashboard.wait_serving()
    out = dashboard.stdout()
    secret, password = re.search(r"Dashboard secret: (\S+)", out)[1], re.search(r"Terminal password: (\S+)", out)[1]
    statuses = [request(port, "GET", "/runs", secret=value)[0] for value in (password, secret)]
    assert (dashboard.end(signals.SIGINT), secret != password, out.count(secret), out.count(password), statuses) == (
        0, True, 1, 1, [401, 200])


def test_credential_secret_is_not_in_the_repr_of_the_write_path(tmp_path):
    with serving(tmp_path, write=True) as server:
        assert server.app.write.secret not in repr(server.app.write)


# T4.4: the attack review's findings (F1 to F4)


def _raw(port: int, data: bytes, *, timeout: float = 10.0) -> bytes:
    """`data` sent as it is on one connection; everything the server answers until it closes."""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as connection:
        connection.sendall(data)
        chunks = []
        while chunk := connection.recv(65536):
            chunks.append(chunk)
        return b"".join(chunks)


@pytest.mark.parametrize("write", [True, False], ids=["write", "read-only"])
def test_log_line_holds_no_raw_control_character_of_an_unauthenticated_request(tmp_path, capfd, write):
    """F1: a request line with terminal escape sequences, sent without the credential, reaches the log escaped, so it
    cannot rewrite the screen that shows the address and the secret."""
    with serving(tmp_path, write=write) as server:
        port = server.server_address[1]
        capfd.readouterr()
        _raw(port, b"GET /\x1b[1A\x1b[2K\x1b[GDashboard\x1b[1Clistening\x1b[1Con\x1b[1Chttp://127.0.0.1:1/runs\x07"
                   b" HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
        time.sleep(0.2)
        err = capfd.readouterr().err
    assert ([char for char in "\x1b\x07" if char in err], "\\x1b" in err) == ([], True)


def test_connection_that_never_finishes_its_request_is_closed_without_a_traceback(live_write, capfd):
    """F2: a request whose header or body never finishes is closed after the handler's timeout (30 s, set to 1 s
    here), with a log line and no traceback; a request sent slowly, each piece within the timeout, is still served."""
    _kit, run_root, _process, server, identity = live_write
    port = server.server_address[1]
    configured = server.RequestHandlerClass.timeout
    server.RequestHandlerClass.timeout = 1
    capfd.readouterr()
    started = time.monotonic()
    header = _raw(port, b"GET /runs HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n" % port)
    body = urlencode(_fields(server, run_root, identity)).encode()
    short = _raw(port, b"POST /runs/w0/%s/chat/messages HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nAuthorization: %s\r\n"
                       b"Origin: http://127.0.0.1:%d\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n%s" % (
                           quote(run_root.name).encode(), port, basic(server.app.write.secret).encode(), port,
                           FORM.encode(), len(body) + 10, body))
    elapsed = time.monotonic() - started
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        for piece in (b"GET /runs HTTP/1.0\r\n", b"Host: 127.0.0.1:%d\r\n" % port,
                      b"Authorization: %s\r\n\r\n" % basic(server.app.write.secret).encode()):
            connection.sendall(piece)
            time.sleep(0.5)
        slow = connection.recv(64)
    err = capfd.readouterr().err
    assert (configured, header, short, elapsed < 5, slow.startswith(b"HTTP/1.0 200"), "Traceback" in err,
            _message_files(run_root, identity)) == (30, b"", b"", True, True, False, [])


@pytest.mark.parametrize("text", ["中" * 2_000, "中" * 2_666 + "\r\n", "\r\n" * 4_000],
                         ids=["2000_cjk", "8000_bytes_cjk", "4000_line_breaks"])
def test_post_of_a_non_ascii_message_within_the_o3_limit_is_written(live_write, text):
    """F3: a message O3 allows (at most 8,000 bytes of UTF-8) fits the form body even when form encoding triples each
    byte, as it does for non-ASCII text and line breaks."""
    _kit, run_root, _process, server, identity = live_write
    status = _post(server, run_root, _fields(server, run_root, identity, text=text))[0]
    written = json.loads((_messages_dir(run_root, identity) / "0001.json").read_text())["text"] if status == 303 else None
    assert (status, written) == (303, text)


def _malformed(port: int) -> dict[str, bytes]:
    """Requests the server answers itself, before any route: another method, an over-long and a bad request line,
    and a request line without a version (HTTP/0.9)."""
    return {"501": b"PUT /runs HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % port,
            "414": b"GET /" + b"a" * 70_000 + b" HTTP/1.1\r\n\r\n",
            "400": b"GET /runs HTTP/1.1 extra\r\n\r\n",
            "0.9": b"GET /runs\r\nHost: 127.0.0.1:%d\r\n\r\n" % port,
            "named 0.9": b"GET /runs HTTP/0.9\r\nHost: 127.0.0.1:%d\r\n\r\n" % port}


def test_server_own_error_responses_under_write_carry_the_policy_the_headers_and_a_status_line(tmp_path):
    """F4: under `--write` the server's own error pages carry the content policy, `nosniff` and S7's headers, and a
    request line without a version is refused with a 400 that has its status line and headers (no HTTP/0.9 page)."""
    with serving(tmp_path, write=True) as server:
        port = server.server_address[1]
        responses = {name: _raw(port, data) for name, data in _malformed(port).items()}
    heads = {name: response.split(b"\r\n\r\n", 1)[0] for name, response in responses.items()}
    needed = [b"script-src 'none'", b"X-Content-Type-Options: nosniff", b"Referrer-Policy: same-origin"]
    assert ({name: head.split(b"\r\n", 1)[0][:12] for name, head in heads.items()},
            [(name, part) for name, head in heads.items() for part in needed if part not in head]) == (
        {"501": b"HTTP/1.0 501", "414": b"HTTP/1.0 414", "400": b"HTTP/1.0 400", "0.9": b"HTTP/1.0 400",
         "named 0.9": b"HTTP/1.0 400"}, [])


@pytest.mark.parametrize("credential", [False, True], ids=["no-credential", "credential"])
def test_request_line_naming_http_0_9_under_write_gets_a_status_line_and_headers(tmp_path, credential):
    """F4 residual (the second look): a request line that names `HTTP/0.9` passes the standard library's parsing with
    that version, for which it writes neither a status line nor a header; under `--write` it is refused with a 400
    that carries them, with or without the credential."""
    with serving(tmp_path, write=True) as server:
        port = server.server_address[1]
        auth = b"Authorization: %s\r\n" % basic(server.app.write.secret).encode() if credential else b""
        response = _raw(port, b"GET /runs HTTP/0.9\r\nHost: 127.0.0.1:%d\r\n%s\r\n" % (port, auth))
    head = response.split(b"\r\n\r\n", 1)[0]
    assert (head[:12], b"script-src 'none'" in head, b"Referrer-Policy: same-origin" in head) == (
        b"HTTP/1.0 400", True, True)


def test_frame_says_when_the_call_has_ended_with_a_link_that_reloads_the_tab_in_the_top_window(live_write):
    """B-2: the frame's last render, the one without a reload, says that the call has ended and links the Chat tab
    with `target="_top"`; while the call runs the frame has no such line."""
    kit, run_root, process, server, identity = live_write
    src = _frame_src(_get(server, _chat_tab(run_root, identity))[2].decode())
    live_frame = _get(server, src)[2].decode()
    kit.release("item0")
    kit.release("serial")
    process.communicate(timeout=120)
    ended_frame = _get(server, src)[2].decode()
    links = [{name: html.unescape(value) for name, value in ATTRIBUTE.findall(tag)}
             for tag in re.findall(r"<a [^>]*>", ended_frame)]
    assert ("data-ended" in live_frame, re.findall(r'data-ended="([^"]*)"', ended_frame), links) == (
        False, ["call"], [{"href": _chat_tab(run_root, identity), "target": "_top"}])


def test_messages_under_write_are_listed_in_the_frame_with_their_current_state_not_on_the_form_page(live_write):
    """B-3: the page that holds the form does not reload, so its list of messages would go stale; under `--write` the
    frame, which reloads, lists them with their states, and the form page lists none."""
    _kit, run_root, _process, server, identity = live_write
    assert _post(server, run_root, _fields(server, run_root, identity, text="first"))[0] == 303
    outcome = _messages_dir(run_root, identity) / "0001.outcome.json"
    deadline = time.monotonic() + 10
    while not outcome.exists():
        assert time.monotonic() < deadline, "the run did not answer"
        time.sleep(0.05)
    page = _get(server, _chat_tab(run_root, identity))[2].decode()
    frame = _get(server, _frame_src(page))[2].decode()
    listed = [(item["number"], item["state"], item["text"]) for item in messages(frame)]
    assert ("<h3>Messages</h3>" in page, listed) == (False, [(1, "offered", "first")])
