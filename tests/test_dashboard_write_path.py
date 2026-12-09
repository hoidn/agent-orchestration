"""`dashboard --write` (design dashboard_chat B1 to B4, S1 to S9): the credential, the bind check and the response
headers of the write path, the one write (`POST .../chat/messages`) and its checks, and the Chat tab's form and frame.
Every test talks HTTP from the standard library to a real `make_dashboard_server` on a loopback port (in a thread),
or to `python -m orchestrator dashboard` in a subprocess. Reasons are read by their code, never by a sentence."""
from __future__ import annotations

import base64
import http.client
import io
import os
import re
import signal
import subprocess
import sys
import tarfile
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import WriteRefused, make_dashboard_server
from tests.stand_in_kit import REPO
from tests.test_dashboard_chat_tab import _names, chat_live, ended  # noqa: F401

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
            f"{base}/chat/stream?step={quote(rows[0], safe='')}", f"{base}/no/such/route"]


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

    def __init__(self, workspace: Path, tree: Path, capture: Path, *arguments: str) -> None:
        self.err_path = capture / f"{os.getpid()}-{id(self)}.err"
        with self.err_path.open("wb") as err:
            self.process = subprocess.Popen(
                [sys.executable, "-P", "-m", "orchestrator", "dashboard", "--workspace", str(workspace), "--port", "0",
                 *arguments], env={**os.environ, "PYTHONPATH": str(tree), "PYTHONUNBUFFERED": "1"}, cwd=capture,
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

    def start(workspace: Path, *arguments: str, tree: Path = REPO) -> Dashboard:
        started.append(Dashboard(workspace, tree, tmp_path, *arguments))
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


# The named invariant: without `--write` the dashboard is what it was before T4 (compared with the base of `main`)


def _base_tree(root: Path) -> Path:
    """The `orchestrator` package as it is at the merge base of this checkout and `main` (the dashboard before this
    branch); skipped where git or `main` is not there."""
    base = subprocess.run(["git", "-C", str(REPO), "merge-base", "HEAD", "main"], capture_output=True, text=True,
                          check=False)
    if base.returncode != 0:
        pytest.skip(f"no merge base with main: {base.stderr.strip()}")
    archive = subprocess.run(["git", "-C", str(REPO), "archive", base.stdout.strip(), "orchestrator"],
                             capture_output=True, check=True).stdout
    tree = root / "base"
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tree, filter="data")
    return tree


def _served(port: int, targets: list[str], run_root: Path) -> list:
    """Each GET of `targets`, then a POST, a HEAD and a PUT, as (status, headers but `Date`, body)."""
    write = f"/runs/w0/{quote(run_root.name)}/chat/messages"
    responses = [request(port, "GET", target) for target in targets]
    responses += [request(port, "POST", write, body=b"text=x", headers={"Content-Length": "6"}),
                  request(port, "POST", targets[2]), request(port, "HEAD", "/runs"), request(port, "PUT", "/runs")]
    return [(status, [pair for pair in pairs if pair[0] != "Date"], body) for status, pairs, body in responses]


def _compare_with_base(tmp_path, dashboards, workspace: Path, run_root: Path, extra: list[str], normal=lambda b: b):
    targets = _run_targets(run_root) + extra
    seen = []
    for tree in (_base_tree(tmp_path), REPO):
        dashboard = dashboards(workspace, tree=tree)
        seen.append(_served(int(dashboard.read_until(LISTENING.pattern)[1]), targets, run_root))
        dashboard.stop()
    before, after = ([(status, pairs, normal(body)) for status, pairs, body in side] for side in seen)
    assert [index for index, pair in enumerate(zip(before, after)) if pair[0] != pair[1]] == []


def test_without_write_every_response_of_an_ended_run_is_byte_identical_to_the_base_s(ended, tmp_path, dashboards):
    kit, run_root = ended
    identity = quote(_names(run_root)["item0"], safe="")
    _compare_with_base(tmp_path, dashboards, kit.ws, run_root,
                       [f"/runs/w0/{quote(run_root.name)}?step={identity}&tab=chat&refused=call_ended"])


def test_without_write_every_response_of_a_live_chat_run_is_as_the_base_s(chat_live, tmp_path, dashboards):
    kit, run_root, _process = chat_live
    identity = quote(_names(run_root)["item0"], safe="")
    _compare_with_base(tmp_path, dashboards, kit.ws, run_root,
                       [f"/runs/w0/{quote(run_root.name)}?step={identity}&tab=chat&refused=call_ended"],
                       normal=lambda body: re.sub(rb"[0-9]+", b"0", body))     # elapsed times move between requests
