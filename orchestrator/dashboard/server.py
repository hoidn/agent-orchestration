"""Stdlib HTTP server for the local read-only workflow dashboard.

Routes: `/runs` (run list; `?status=running|attention|completed` or a run status), `/runs/<workspace>/<run>` (run
page; `?step=<identity>&tab=activity|prompt|result|errors|chat|source`), `.../steps/<effect>` (effect page), `.../state`
(derived `state.json` preview) and `.../files/<workspace|run>/<path>` (escaped preview or `?raw=1`
attachment). A retired run's routes below its run page return 404 with the refusal line. The run page
is rendered by `run_page`, the run list by `run_list`, the file and state pages by `file_pages`.

Under `dashboard --write` (design dashboard_chat B1, S1 to S9) the server refuses to serve unless it is bound to a
loopback address, every request must carry the per-launch secret as HTTP Basic credentials, and every response
carries the headers of S7. Its one write is `POST .../chat/messages` (S4, S5, B2): a same-origin form post whose
token, an HMAC under the secret, names the run, the step and the attempt it was shown for; it creates one message
file through `operator_messages.send` and answers `303` back to the Chat tab, naming the refusal when nothing was
written.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import shlex
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Mapping, Optional
from urllib.parse import parse_qs, quote, unquote, urlsplit

from orchestrator.dashboard.commands import CommandBuilder
from orchestrator.dashboard.file_pages import (
    DashboardResponse,
    e,
    error_response,
    file_route,
    html_headers,
    html_response,
    json_html,
    page,
    state_preview,
    workflow_name,
)
from orchestrator.dashboard.projection import RunProjector
from orchestrator.dashboard.run_list import STATUS_FILTERS, run_list
from orchestrator.dashboard.preview import DASHBOARD_CSP, FRAME_CSP, RUN_PAGE_WRITE_CSP
from orchestrator.dashboard.run_page import chat_stream, file_links, run_page
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.terminal import EXIT_LINES, USER, Terminal, TerminalError, start, startup_lines, stop
from orchestrator.workflow.evaluated.operator_messages import (MessageRefused, attempt_directory, attempt_ended,
                                                               open_messages, send, sender_name)

__all__ = ["DashboardApp", "DashboardResponse", "WriteAccess", "WriteRefused", "serve_dashboard"]

# S7: on every response under `--write`
WRITE_HEADERS = {"Referrer-Policy": "same-origin", "Cache-Control": "no-store",
                 "Cross-Origin-Resource-Policy": "same-origin"}
FORM_LIMIT = 32 * 1024      # S4: bytes of a message form's body; form encoding triples each byte of O3's 8,000
FORM_FIELDS = ("attempt", "step", "text", "token")
MESSAGE_ROUTE = "chat/messages"
_LENGTH = re.compile(r"[0-9]{1,5}")
_ATTEMPT = re.compile(r"[1-9][0-9]{0,8}")


class WriteRefused(Exception):
    """`--write` on an address that is not loopback (S2); the command prints the reason and exits 2."""


@dataclass(frozen=True)
class WriteAccess:
    """The write path of one launch (S3): its secret, drawn at startup and kept in memory only, and the host and port
    the dashboard is bound to."""

    secret: str = field(repr=False)        # never in a log line or a traceback's repr
    host: str
    port: int

    def authorized(self, header: Optional[str]) -> bool:
        """Whether an `Authorization` header carries the user `orc` and the secret as HTTP Basic credentials,
        compared in constant time."""
        expected = "Basic " + base64.b64encode(f"{USER}:{self.secret}".encode("utf-8")).decode("ascii")
        return header is not None and hmac.compare_digest(header.encode("utf-8", "replace"), expected.encode("ascii"))

    def token(self, workspace_id: str, run_dir: str, step: str, attempt: str) -> str:
        """S4: the form token, an HMAC-SHA256 under the secret of the route, the run, the step and the attempt."""
        data = json.dumps([MESSAGE_ROUTE, workspace_id, run_dir, step, attempt]).encode("utf-8")
        return hmac.new(self.secret.encode("ascii"), data, hashlib.sha256).hexdigest()

    def same_origin(self, headers) -> bool:
        """S4: exactly one `Origin`, naming a loopback host (or the bound one) with the dashboard's port, and a
        `Sec-Fetch-Site` that, when present, is `same-origin` or `none`. A missing or `null` `Origin` is refused."""
        origins, sites = headers.get_all("Origin") or [], headers.get_all("Sec-Fetch-Site") or []
        return (len(origins) == 1 and origins[0].startswith("http://")
                and host_allowed(origins[0][len("http://"):], self.host, self.port)
                and len(sites) <= 1 and all(site in ("same-origin", "none") for site in sites))


def form_length(headers) -> Optional[int]:
    """S4: the length of a form-encoded body of at most `FORM_LIMIT` bytes, given by exactly one `Content-Length`
    and no `Transfer-Encoding`; None for any other request."""
    lengths = headers.get_all("Content-Length") or []
    if (headers.get_content_type() != "application/x-www-form-urlencoded" or headers.get("Transfer-Encoding")
            or len(lengths) != 1 or not _LENGTH.fullmatch(lengths[0]) or int(lengths[0]) > FORM_LIMIT):
        return None
    return int(lengths[0])


def read_form(headers, read: Callable[[int], bytes]) -> Optional[dict[str, str]]:
    """S4: the fields of a body that passes `form_length`, holding exactly `FORM_FIELDS`, once each; None for any
    other request. The body is read only after its length has passed."""
    length = form_length(headers)
    if length is None:
        return None
    try:
        fields = parse_qs(read(length).decode("ascii"), keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=len(FORM_FIELDS))
    except (UnicodeDecodeError, ValueError):
        return None
    if sorted(fields) != list(FORM_FIELDS) or any(len(values) != 1 for values in fields.values()):
        return None
    return {name: values[0] for name, values in fields.items()}


def message_route(target: str) -> Optional[tuple[str, str]]:
    """The workspace id and run directory of `/runs/<workspace>/<run>/chat/messages` with no query; else None."""
    parsed = urlsplit(target)
    segments = [unquote(segment) for segment in parsed.path.split("/")]
    if parsed.query or len(segments) != 6 or segments[:2] != ["", "runs"] or "/".join(segments[4:]) != MESSAGE_ROUTE:
        return None
    return segments[2], segments[3]


def unauthorized() -> DashboardResponse:
    """401 with the challenge that makes a browser ask for the credentials (S3)."""
    response = error_response(401, "Unauthorized: sign in as orc with the secret the dashboard printed")
    return DashboardResponse(response.status, response.body,
                             {**response.headers, "WWW-Authenticate": 'Basic realm="orc dashboard", charset="UTF-8"'})


class DashboardApp:
    """Explicit route dispatcher for dashboard pages."""

    def __init__(
        self,
        scanner: RunScanner,
        *,
        now: str | datetime | Callable[[], str | datetime] | None = None,
        terminal: Optional[Terminal] = None,
        write: Optional[WriteAccess] = None,
    ) -> None:
        self.scanner = scanner
        self.terminal = terminal        # set by `serve_dashboard` under `--terminal` (design dashboard_chat X10)
        self.write = write              # set by `make_dashboard_server` under `--write` (design dashboard_chat S3)
        self._now_provider = self._coerce_now_provider(now)

    def handle(self, method: str, target: str) -> DashboardResponse:
        request_now = self._now()
        if method != "GET":
            return error_response(405, "Method not allowed")
        parsed = urlsplit(target)
        if parsed.path == "/":
            return DashboardResponse(status=302, headers={"Location": "/runs"})
        query = parse_qs(parsed.query)
        if parsed.path == "/runs":
            return self._runs_index(query, request_now)
        segments = [unquote(segment) for segment in parsed.path.strip("/").split("/") if segment]
        if len(segments) >= 3 and segments[0] == "runs":
            return self._run_route(segments, query, request_now)
        return error_response(404, "Not found")

    def post(self, target: str, headers, read: Callable[[int], bytes]) -> DashboardResponse:
        """The one write (S4, S5, B2), under `--write` only: a message form's post, checked by `same_origin`,
        `read_form` and its token before anything is looked up; then `_send_message`. 405 for another route."""
        route = message_route(target)
        if self.write is None or route is None:
            return error_response(405, "Method not allowed")
        form = read_form(headers, read) if self.write.same_origin(headers) else None
        if form is None or not hmac.compare_digest(
                form["token"].encode("utf-8"), self.write.token(*route, form["step"], form["attempt"]).encode("ascii")):
            return error_response(403, "Forbidden: not a message form of this dashboard")
        return self._send_message(*route, form)

    def _send_message(self, workspace_id: str, run_dir: str, form: Mapping[str, str]) -> DashboardResponse:
        """S5, B2: the step looked up among the run's rows (404 when the run or the step is unknown), one message file
        created by `_deliver`, and `303` to the Chat tab, with `refused=<code>` when nothing was written."""
        detail = self._find_detail(workspace_id, run_dir, self._now())
        steps = detail.state.get("steps") if detail is not None and isinstance(detail.state, Mapping) else None
        row = steps.get(form["step"]) if isinstance(steps, Mapping) else None
        if row is None:
            return error_response(404, "Run or step not found")
        try:
            refused = _deliver(detail, row, form)
        except OSError:
            return error_response(500, "The message file could not be written")
        location = (f"/runs/{quote(workspace_id)}/{quote(run_dir)}?step={quote(form['step'], safe='')}&tab=chat"
                    + ("" if refused is None else f"&refused={refused}"))
        return DashboardResponse(status=303, headers={"Location": location})

    def _run_route(self, segments: list[str], query: Mapping[str, list[str]], now: datetime) -> DashboardResponse:
        workspace_id, run_dir_id, rest = segments[1], segments[2], segments[3:]
        links_files = not rest or rest[0] in ("steps", "chat")
        detail = self._find_detail(workspace_id, run_dir_id, now, attempt_files=links_files)
        if detail is None:
            return error_response(404, "Run not found")
        if not rest:
            return self._run_page(detail, query, now)
        if detail.row.display_status == "retired":
            return error_response(404, detail.row.failure_summary)
        if rest == ["state"]:
            return state_preview(detail)
        if len(rest) >= 2 and rest[0] == "steps":
            commands = CommandBuilder().build(self._run_record_for_detail(detail))
            return self._step_detail(detail, "/".join(rest[1:]), commands)
        if len(rest) >= 3 and rest[0] == "files":
            return file_route(detail, scope=rest[1], route_path="/".join(rest[2:]),
                              raw=self._first(query, "raw") == "1")
        if rest[0] == "chat":
            return self._chat_stream(detail, rest, query)
        return error_response(404, "Not found")

    def _run_page(self, detail, query: Mapping[str, list[str]], now: datetime) -> DashboardResponse:
        """The run page; under `--write`, with the message form, the refusal a message post's redirect names (B2) and
        the content policy that lets it frame the stream and post the form (S7)."""
        commands = CommandBuilder().build(self._run_record_for_detail(detail))
        step = query.get("step", [None])[0]     # parse_qs has decoded it once; an identity may hold `%`
        refused = self._first(query, "refused") if self.write is not None else None
        response = html_response(run_page(detail, commands, now=now, step=step, tab=self._first(query, "tab"),
                                          terminal=self.terminal, write=self.write, refused=refused))
        if self.write is None:
            return response
        return DashboardResponse(response.status, response.body,
                                 {**response.headers, "Content-Security-Policy": RUN_PAGE_WRITE_CSP})

    def _chat_stream(self, detail, rest: list[str], query: Mapping[str, list[str]]) -> DashboardResponse:
        """B3, S7: the Chat tab's frame, `chat/stream?step=<identity>`, under `--write` only; any other `chat/`
        route, and this one without `--write`, is the 404 of an unknown route."""
        body = (chat_stream(detail, query.get("step", [None])[0], self._first(query, "n"))
                if self.write is not None and rest == ["chat", "stream"] else None)
        if body is None:
            return error_response(404, "Not found")
        return DashboardResponse(200, body.encode("utf-8"), {**html_headers(), "Content-Security-Policy": FRAME_CSP})

    def _runs_index(self, query: Mapping[str, list[str]], now: datetime) -> DashboardResponse:
        scan = self.scanner.scan()
        projector = RunProjector(now=now)
        every = [projector.project_detail(run, attempt_files=False) for run in scan.runs]
        shown = self._filter_rows(every, query, now)
        return html_response(run_list(shown, every, status=self._first(query, "status"),
                                      errors=_capped(scan.errors), now=now))

    def _find_detail(self, workspace_id: str, run_dir_id: str, now: datetime, *, attempt_files: bool = False):
        scan = self.scanner.scan()
        for run in scan.runs:
            if run.workspace.id == workspace_id and run.run_dir_id == run_dir_id:
                return RunProjector(now=now).project_detail(run, attempt_files=attempt_files)
        return None

    def _step_detail(self, detail, step_ref: str, commands) -> DashboardResponse:
        row = detail.row
        step = next(
            (
                candidate
                for candidate in detail.steps
                if step_ref in {candidate.ref, candidate.name, candidate.step_id}
            ),
            None,
        )
        if step is None:
            return error_response(404, "Step not found")
        lines = [
            f"<h1>{e(step.label or step.name)}</h1>",
            f"<p>Identity: <code>{e(step.ref)}</code></p>",
            f"<p>Source: {e(step.source or '')}</p>",
            *invalidate_line(commands.resume, step),
            f"<p>Status: {e(step.status)}</p>",
            f"<p>Kind: {e(step.kind)}</p>",
            f"<p>Duration: {e(step.time_text)}</p>",
            f"<p>Attempt: {e(step.attempt if step.attempt is not None else '')}</p>",
            f"<p>Started: {e(step.started_at or '')}</p>",
            f"<p>Completed: {e(step.completed_at or '')}</p>",
            "<h2>Output Preview</h2>",
            f"<pre>{e(step.output_preview)}</pre>",
            "<h2>Error</h2>",
            f"<pre>{json_html(step.error)}</pre>",
            "<h2>Outcome</h2>",
            f"<pre>{json_html(step.outcome)}</pre>",
        ]
        if step.file_refs:
            lines.append("<h2>Files</h2>")
            lines.extend(file_links(row, step.file_refs))
        lines.append(f"<p><a href=\"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}\">Back to run</a></p>")
        return html_response(page("Step Detail", lines, crumbs=(workflow_name(row), step.label or step.name)))

    def _run_record_for_detail(self, detail):
        scan = self.scanner.scan()
        for run in scan.runs:
            if (
                run.workspace.id == detail.row.workspace_id
                and run.run_dir_id == detail.row.run_dir_id
            ):
                return run
        raise LookupError("run disappeared during dashboard request")

    def _filter_rows(self, details, query: Mapping[str, list[str]], now: datetime):
        """The details whose rows match the query's filters, most recently updated first."""
        filters = {key: self._first(query, key) for key in ("workspace", "status", "workflow", "search")}
        recency = self._parse_recency(self._first(query, "recency"))
        filtered = [detail for detail in details if self._row_matches(detail.row, filters, recency, now)]
        filtered.sort(key=lambda detail: self._run_recency_sort_key(detail.row))
        return filtered

    def _row_matches(self, row, filters: Mapping[str, Optional[str]], recency: Optional[timedelta],
                     now: datetime) -> bool:
        workspace, status, workflow, search = (filters[key] for key in ("workspace", "status", "workflow", "search"))
        if workspace and workspace not in {row.workspace_id, row.workspace_label, str(row.workspace_root)}:
            return False
        if status and row.display_status not in STATUS_FILTERS.get(status, (status,)):
            return False
        if workflow and workflow.lower() not in (row.workflow_file or "").lower():
            return False
        if search and search.lower() not in self._search_text(row):
            return False
        return recency is None or self._updated_within(row, recency, now)

    def _search_text(self, row) -> str:
        return " ".join(
            [row.run_dir_id, row.state_run_id or "", row.workflow_file or "", row.failure_summary or ""]
        ).lower()

    def _updated_within(self, row, recency: timedelta, now: datetime) -> bool:
        updated_at = self._parse_datetime(row.updated_at)
        return updated_at is not None and now - updated_at <= recency

    def _run_recency_sort_key(self, row) -> tuple[float, str, str, str]:
        return (
            -self._run_recency_timestamp(row),
            row.workspace_label,
            row.workspace_id,
            row.run_dir_id,
        )

    def _run_recency_timestamp(self, row) -> float:
        updated_at = self._parse_datetime(row.updated_at)
        if updated_at is not None:
            return updated_at.timestamp()
        started_at = self._parse_datetime(row.started_at)
        if started_at is not None:
            return started_at.timestamp()
        return float("-inf")

    def _now(self) -> datetime:
        return self._now_provider()

    def _coerce_now_provider(
        self,
        value: str | datetime | Callable[[], str | datetime] | None,
    ) -> Callable[[], datetime]:
        if callable(value):
            return lambda: self._coerce_now_value(value())
        fixed = self._coerce_now_value(value) if value is not None else None
        if fixed is not None:
            return lambda: fixed
        return lambda: datetime.now(timezone.utc)

    def _coerce_now_value(self, value: str | datetime) -> datetime:
        if isinstance(value, datetime):
            return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
        if isinstance(value, str):
            parsed = self._parse_datetime(value)
            if parsed is not None:
                return parsed
        return datetime.now(timezone.utc)

    def _parse_datetime(self, value: object) -> Optional[datetime]:
        if not isinstance(value, str) or not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    def _parse_recency(self, value: Optional[str]) -> Optional[timedelta]:
        if not value:
            return None
        units = {"m": 60, "h": 3600, "d": 86400}
        try:
            if value[-1] in units:
                seconds = int(value[:-1]) * units[value[-1]]
            else:
                seconds = int(value)
        except (ValueError, IndexError):
            return None
        return timedelta(seconds=seconds)

    def _first(self, query: Mapping[str, list[str]], key: str) -> Optional[str]:
        values = query.get(key)
        if not values:
            return None
        return unquote(values[0])


def _deliver(detail, row: Mapping, form: Mapping[str, str]) -> Optional[str]:
    """B2: create the message file in the attempt the form was shown for, through `operator_messages.send` with `via:
    "dashboard"`; the refusal code when nothing was written: `call_ended` when that attempt is not the row's live one,
    `no_open_input`, or the code `send` refuses with."""
    attempt = int(form["attempt"]) if _ATTEMPT.fullmatch(form["attempt"]) else None
    if attempt is None or not row.get("result_path") or attempt_ended(detail.state.get("status", ""), row, attempt):
        return "call_ended"
    messages = open_messages(detail.row.run_root, attempt_directory(row["result_path"], attempt))
    if messages is None:
        return "no_open_input"
    try:
        send(messages, form["text"], by=sender_name(), via="dashboard")
    except MessageRefused as refused:
        return refused.code
    finally:
        messages.close()
    return None


def invalidate_line(resume, step) -> list[str]:
    """A copyable `invalidate` of a completed effect, built from the run's `resume` command (same program, run
    and state directory); none for another status (`invalidate` takes an active commit) or without `resume`."""
    if resume is None or step.status != "completed":
        return []
    program, _verb, run, *state_dir = resume.argv
    argv = [program, "invalidate", run, step.ref, *state_dir]
    text = f"cd {shlex.quote(str(resume.cwd))} && {shlex.join(argv)}"
    return [f"<p>Invalidate this effect and every later one:</p><pre>{e(text)}</pre>"]


SCAN_ERROR_LIMIT = 50


def _capped(errors: list[str]) -> list[str]:
    """The first `SCAN_ERROR_LIMIT` scan errors, then one line counting the rest."""
    rest = len(errors) - SCAN_ERROR_LIMIT
    return errors[:SCAN_ERROR_LIMIT] + ([f"and {rest} more scan errors"] if rest > 0 else [])


def host_allowed(host_header: Optional[str], bound_host: str, bound_port: int) -> bool:
    """DNS-rebinding guard: the `Host` header must name a loopback name or the bound host, with the bound port.

    A missing header is refused: every browser sends one, so only a non-browser client can omit it.
    """
    if not host_header:
        return False
    names = {"127.0.0.1", "localhost", "[::1]", f"[{bound_host}]" if ":" in bound_host else bound_host}
    allowed = {f"{name}:{bound_port}" for name in names} | (names if bound_port == 80 else set())
    return host_header.strip().lower() in {name.lower() for name in allowed}


def make_dashboard_server(*, scanner: RunScanner, host: str = "127.0.0.1", port: int = 8765,
                          write: bool = False) -> ThreadingHTTPServer:
    """Bind the dashboard; requests whose `Host` fails `host_allowed` get 421 before any route work. The server's
    `app` is the `DashboardApp` it serves. With `write` (S1 to S3, S7), raise `WriteRefused` unless the address bound
    is loopback; then every request without the credential gets 401, and every response the headers of S7."""
    app = DashboardApp(scanner)

    class Handler(BaseHTTPRequestHandler):
        timeout = 30        # seconds a socket read or write may wait: a request that never finishes ends its thread

        def do_GET(self) -> None:  # noqa: N802 - stdlib hook name
            self._send(self._refusal() or app.handle("GET", self.path))

        def _refusal(self) -> Optional[DashboardResponse]:
            """421 for a foreign `Host`; under `--write`, 401 without the credential; else None."""
            if not host_allowed(self.headers.get("Host"), host, self.server.server_address[1]):
                return error_response(421, "Misdirected request: Host header is not this dashboard")
            if app.write is not None and not app.write.authorized(self.headers.get("Authorization")):
                return unauthorized()
            return None

        def _send(self, response: DashboardResponse) -> None:
            self.send_response(response.status)
            for name, value in response.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(response.body)

        def log_message(self, format: str, *args: object) -> None:
            """One line on standard error, its control characters escaped as the standard library's own log does, so
            a request cannot write terminal sequences to the screen that shows the address and the secret."""
            print((format % args).translate(self._control_char_table), file=sys.stderr)

        if write:
            default_request_version = "HTTP/1.0"    # every answer, an error before the version is read too, has headers
            _server_page = False

            def do_POST(self) -> None:  # noqa: N802 - stdlib hook name
                self._send(self._refusal() or app.post(self.path, self.headers, self.rfile.read))

            def parse_request(self) -> bool:
                """The standard library's parsing, then a refusal (400) of a request line without a version or naming
                HTTP/0.9, which it would answer as HTTP/0.9: a body with no status line and none of the headers."""
                if not super().parse_request():
                    return False
                if len(self.requestline.split()) != 3 or self.request_version == "HTTP/0.9":
                    self.request_version = "HTTP/1.0"       # so that the refusal goes out with its status and headers
                    self.send_error(400, "HTTP/0.9 is not served")
                    return False
                return True

            def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
                """The server's own error page (400, 414, 501 and the like), marked so that `end_headers` gives it the
                content policy and `nosniff` of the dashboard's pages."""
                self._server_page = True
                super().send_error(code, message, explain)

            def end_headers(self) -> None:
                """S7's headers on every response; on the server's own error pages also the content policy and
                `nosniff`, which the dashboard's own responses carry already."""
                for name, value in WRITE_HEADERS.items():
                    self.send_header(name, value)
                if self._server_page:
                    self.send_header("Content-Security-Policy", DASHBOARD_CSP)
                    self.send_header("X-Content-Type-Options", "nosniff")
                super().end_headers()

    server = ThreadingHTTPServer((host, port), Handler)
    server.app = app
    if write:
        bound = server.server_address[0]
        if not ipaddress.ip_address(bound).is_loopback:
            server.server_close()
            raise WriteRefused(f"--write needs a loopback address; the dashboard is bound to {bound}")
        app.write = WriteAccess(secrets.token_urlsafe(32), host, server.server_address[1])
    return server


def serve_dashboard(*, scanner: RunScanner, host: str = "127.0.0.1", port: Optional[int] = None,
                    terminal: bool = False, write: bool = False) -> int:
    """Serve the dashboard until interrupted. With `terminal`, start `ttyd` first (design dashboard_chat X1) and end
    it in the `finally`; a dashboard killed by a signal ends it through the parent-death signal (X8). With `write`,
    print the user and the secret once under the address (S3)."""
    try:
        server = make_dashboard_server(scanner=scanner, host=host, port=8765 if port is None else port, write=write)
    except WriteRefused as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    actual_host, actual_port = server.server_address[:2]
    process = None
    try:
        if terminal:
            server.app.terminal, process, password = start(actual_host, [w.root for w in scanner.workspaces])
        print(f"Dashboard listening on http://{actual_host}:{actual_port}/runs")
        if server.app.write is not None:
            print(f"Dashboard user: {USER}\nDashboard secret: {server.app.write.secret}", flush=True)
        if process is not None:
            print("\n".join(startup_lines(server.app.terminal, password)), flush=True)
        server.serve_forever()
    except TerminalError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
        if process is not None:
            stop(process)
            print("\n".join(EXIT_LINES), flush=True)
    return 0
