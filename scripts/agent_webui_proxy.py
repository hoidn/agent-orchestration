#!/usr/bin/env python3
"""OpenAI-compatible proxy that puts Open WebUI in front of interactive agent CLIs.

The models are the entries of `MODELS`, each a model of one of the CLIs `claude`, `codex` and `agy`.
Each Open WebUI chat gets one interactive TUI in a tmux session on the socket
`tmux -L $AGENT_WEBUI_NAME`, started in the one workspace directory of the chat's Open WebUI user.
A request pastes the chat's last user message into that TUI and streams back what the CLI appends
to its own session store, until the store marks the turn ended or the terminal stops changing.

Depends on: `tmux` and the CLIs on PATH; each CLI's own login; the CLIs' session stores, read only
(`$CLAUDE_CONFIG_DIR/projects`, `$CODEX_HOME/sessions` and `history.jsonl`,
`~/.gemini/antigravity-cli/conversations`); Open WebUI's uploads directory, read only, for the paths
of attached files. The store shapes were read from claude 2.1.332,
codex-cli 0.172.0 and agy 1.5.20.
State: `$AGENT_WEBUI_STATE` maps a chat's key to the CLI's session id, so a chat whose tmux session
is gone resumes its conversation. Settings and their defaults are in `configure`.
Guide: docs/agent_webui_proxy.md.
"""
from __future__ import annotations

import glob
import hmac
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Generator, NamedTuple

Read = tuple[list[str], "int | None", bool]  # new reply texts, next cursor, turn ended
Pieces = Generator[str, None, None]  # a reply in pieces; "" marks a poll with nothing new

# Never handed to a CLI: API keys and cloud credentials (the CLIs use their subscription logins; the
# Google names are `AGY_ENV_UNSET` of orchestrator/providers/registry.py), this proxy's own secrets,
# and the markers of a parent Claude Code session.
STRIP = {
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY",
    "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE",
    "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
    "AGENT_WEBUI_TOKEN", "WEBUI_SECRET_KEY", "CLAUDECODE",
}
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")
_FILE_TAG = re.compile(r'<file [^>]*\bid="([0-9a-f-]{36})"')  # Open WebUI's tag for a file attached to a message
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # keeps \t and \n; drops ESC, so a paste cannot end early
CFG: dict = {}


def configure(env=os.environ) -> dict:
    """Read the settings; fail on a missing token."""
    name = env.get("AGENT_WEBUI_NAME", "agent-webui")
    if not env.get("AGENT_WEBUI_TOKEN"):
        raise SystemExit("AGENT_WEBUI_TOKEN is not set (scripts/agent_webui.sh creates one)")
    CFG.update(
        socket=name, token=env["AGENT_WEBUI_TOKEN"],
        uploads=env.get("AGENT_WEBUI_UPLOADS"),  # Open WebUI's uploads directory on this host; unset: no attachments
        root=Path(env.get("AGENT_WEBUI_WORKSPACE_ROOT", Path.home() / "agent-webui-workspaces")),  # one directory per user
        host=env.get("AGENT_WEBUI_HOST", "127.0.0.1"), port=int(env.get("AGENT_WEBUI_PORT", "8770")),
        state=Path(env.get("AGENT_WEBUI_STATE", Path.home() / ".local/state" / name / "sessions.json")),
        idle=float(env.get("AGENT_WEBUI_IDLE_SEC", "8")), poll=float(env.get("AGENT_WEBUI_POLL_SEC", "0.5")),
        cmd={b: env.get(f"AGENT_WEBUI_{b.split('-')[0].upper()}_CMD", BACKENDS[b].cmd) for b in BACKENDS},
        homes={var: env.get(var) for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")},  # as set for this proxy, or unset
        claude=Path(env.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")),
        codex=Path(env.get("CODEX_HOME", Path.home() / ".codex")),
        agy=Path(env.get("AGENT_WEBUI_AGY_HOME", Path.home() / ".gemini/antigravity-cli")),
    )
    return CFG


# --- session stores -------------------------------------------------------------------------------

def _tool(name: object, arg: object) -> str:
    return f"> `{name}` {' '.join(str(arg).split())[:160]}"


def _jsonl(path: str, pos: int | None) -> tuple[list[dict], int]:
    """Complete JSON lines after byte `pos`, and the byte position after them."""
    with open(path, "rb") as f:
        f.seek(pos or 0)
        data = f.read()
    end = data.rfind(b"\n") + 1
    return _rows(data[:end].split(b"\n"), path), (pos or 0) + end


def _rows(lines: list, path: object) -> list[dict]:
    """The JSON objects among `lines`; a line that is not one (a crash mid-write) is reported and skipped,
    because raising here would stop every later reply of the chat at the same line."""
    rows = []
    for line in lines:
        try:
            row = json.loads(line) if line.strip() else None
        except ValueError:
            print(f"agent-webui: skipped a line that is not JSON in {path}: {line[:80]!r}", file=sys.stderr, flush=True)
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def claude_read(path: str, pos: int | None) -> Read:
    """Assistant text and tool calls of the main thread; a turn ends at its `turn_duration` row."""
    out, done = [], False
    rows, pos = _jsonl(path, pos)
    for row in rows:
        if row.get("isSidechain"):
            continue
        if row.get("type") == "assistant":
            done = False
            for block in row["message"].get("content") or []:
                if block.get("type") == "text":
                    out.append(block["text"])
                elif block.get("type") == "tool_use":
                    out.append(_tool(block.get("name"), json.dumps(block.get("input"))))
        elif row.get("type") == "system" and row.get("subtype") == "turn_duration":
            done = True
    return out, pos, done


_CODEX_TURN = {"task_started": False, "task_complete": True, "turn_aborted": True}  # event -> turn ended


def _codex_item(payload: dict) -> list[str]:
    if payload.get("type") == "message" and payload.get("role") == "assistant":
        return [c["text"] for c in payload.get("content") or [] if c.get("type") == "output_text"]
    if str(payload.get("type")).endswith("_call"):
        return [_tool(payload.get("name"), payload.get("arguments") or payload.get("input") or "")]
    return []


def codex_read(path: str, pos: int | None) -> Read:
    """Assistant messages and tool calls of a rollout; a turn ends at `task_complete` or `turn_aborted`."""
    out, done = [], False
    rows, pos = _jsonl(path, pos)
    for row in rows:
        payload = row.get("payload") or {}
        if row.get("type") == "event_msg":
            done = _CODEX_TURN.get(payload.get("type"), done)
        elif row.get("type") == "response_item":
            out += _codex_item(payload)
    return out, pos, done


def _pb(data: bytes) -> list[tuple[int, int | bytes]]:
    """Top-level fields of a protobuf message as (number, varint or bytes); [] when `data` is not one."""
    i, out = 0, []

    def varint() -> int:
        nonlocal i
        value = shift = 0
        while True:
            byte = data[i]
            i += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return value

    try:
        while i < len(data):
            key = varint()
            if key & 7 == 0:
                out.append((key >> 3, varint()))
            elif key & 7 == 2:
                size = varint()
                out.append((key >> 3, data[i:i + size]))
                i += size
            elif key & 7 in (1, 5):
                i += 8 if key & 7 == 1 else 4
            else:
                return []
    except IndexError:
        return []
    return out


def _pb_sub(data: bytes, field: int) -> list[tuple[int, int | bytes]]:
    return _pb(next((v for n, v in _pb(data) if n == field and isinstance(v, bytes)), b""))


def _text(value: object) -> str:
    return value.decode(errors="replace") if isinstance(value, bytes) else ""


def agy_read(path: str, pos: int | None) -> Read:
    """Planner replies of an agy conversation database; a turn ends at a finished reply with no tool call.

    ponytail: reads agy's undocumented protobuf rows (steps.step_type 15, field 20: 1 text, 7 tool
    call). If a release changes them the reply still ends by the quiet-terminal rule; move to an agy
    hook or `agy acp` if that happens.
    """
    out, done = [], False
    pos = -1 if pos is None else pos
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
        try:
            rows = db.execute("select idx, step_type, status, step_payload from steps where idx > ? order by idx", (pos,)).fetchall()
        finally:
            db.close()
    except sqlite3.OperationalError:  # agy is writing, or has not created the table yet: read at the next poll
        return out, pos, False
    for idx, kind, status, payload in rows:
        # Status 3 is a finished step. A last row in another status is being written (a reply is stored
        # in a status above 3 while it is generated); one that later rows follow was abandoned.
        if status != 3 and idx == rows[-1][0]:
            return out, pos, False
        pos, done = idx, False
        if kind == 15:
            reply = _pb_sub(payload, 20)
            calls = [dict(_pb(v)) for n, v in reply if n == 7 and isinstance(v, bytes)]
            out += [_text(v) for n, v in reply if n == 1]
            out += [_tool(_text(c.get(2)), _text(c.get(3))) for c in calls]
            done = bool(reply) and not calls
    return out, pos, done


def _same(stored: str, sent: str) -> bool:
    """A TUI may change the whitespace of a pasted message before it stores it."""
    return stored.split() == sent.split()


def _first(pattern: str) -> str | None:
    return next(iter(glob.glob(pattern)), None)


def codex_find(text: str, since: float, known: set[str]) -> str | None:
    """The session id codex recorded for `text` in its prompt history after `since`."""
    history = CFG["codex"] / "history.jsonl"
    if not history.exists():
        return None
    for row in reversed(_rows(history.read_text(encoding="utf-8").splitlines()[-200:], history)):
        if row.get("ts", 0) >= since - 5 and _same(row.get("text", ""), text) and row.get("session_id") not in known:
            return row["session_id"]
    return None


def agy_find(text: str, since: float, known: set[str]) -> str | None:
    """The id of the agy conversation, written after `since`, whose first user step is `text`."""
    for path in glob.glob(str(CFG["agy"] / "conversations" / "*.db")):
        if os.path.getmtime(path) < since - 5 or Path(path).stem in known:
            continue
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
            try:
                row = db.execute("select step_payload from steps where step_type = 14 order by idx limit 1").fetchone()
            finally:
                db.close()
        except sqlite3.OperationalError:  # another agy session is mid-write on its own database
            continue
        if row and any(n == 2 and _same(_text(v), text) for n, v in _pb_sub(row[0], 19)):
            return Path(path).stem
    return None


class Backend(NamedTuple):
    cmd: str  # default launch command; AGENT_WEBUI_<CLAUDE|CODEX|AGY>_CMD replaces it
    own_id: bool  # the proxy chooses the session id at launch
    argv: Callable[[list[str], str, bool, str], list[str]]  # (cmd, session id, resume, cwd)
    locate: Callable[[str], "str | None"]  # session id -> store path
    find: Callable[[str, float, set], "str | None"]  # (message, sent at, known ids) -> session id
    read: Callable[[str, "int | None"], Read]


BACKENDS = {
    "claude-code": Backend(
        "claude --dangerously-skip-permissions", True,
        # editorMode: a user's vim mode would read a pasted message as editor commands after any Escape.
        lambda cmd, sid, resume, cwd: [*cmd, "--settings", '{"editorMode":"normal"}', "--resume" if resume else "--session-id", sid],
        lambda sid: _first(str(CFG["claude"] / "projects" / "*" / f"{sid}.jsonl")),
        lambda text, since, known: None, claude_read,
    ),
    "codex": Backend(
        "codex --dangerously-bypass-approvals-and-sandbox -c check_for_update_on_startup=false", False,
        lambda cmd, sid, resume, cwd: [cmd[0], "resume", sid, *cmd[1:]] if resume else cmd,
        lambda sid: _first(str(CFG["codex"] / "sessions" / "*" / "*" / "*" / f"rollout-*{sid}.jsonl")),
        codex_find, codex_read,
    ),
    "agy": Backend(
        "agy --dangerously-skip-permissions", False,
        # trustedWorkspaces, for this launch only, answers agy's trust dialog.
        lambda cmd, sid, resume, cwd: [*cmd, "--settings", json.dumps({"trustedWorkspaces": [cwd]}), *(["--conversation", sid] if resume else [])],
        lambda sid: _first(str(CFG["agy"] / "conversations" / f"{sid}.db")),
        agy_find, agy_read,
    ),
}

# What Open WebUI lists: id -> (shown name, backend, the model arguments of that backend's CLI).
MODELS = {
    "fable-5.2": ("Fable 5.2", "claude-code", ["--model", "claude-fable-5-2"]),
    "astra-6.2": ("Astra 6.2", "codex", ["-m", "gpt-6.2-astra"]),
    "carbon": ("Gemini Carbon", "agy", ["--model", "gemini-4-carbon-high"]),
    "neon": ("Gemini Neon", "agy", ["--model", "gemini-4-neon-high"]),
}


# --- tmux sessions --------------------------------------------------------------------------------

class Session:
    def __init__(self, sid: str | None) -> None:
        self.lock = threading.Lock()  # one turn at a time per chat
        self.sid = sid  # the CLI's session id, once known
        self.pos: int | None = None  # store cursor: what has been sent to the chat already
        self.seen = False  # this process has sent this chat a turn before


SESSIONS: dict[str, Session] = {}
_GUARD = threading.RLock()  # SESSIONS, the state file, and the claim of a newly found session id


def _tmux(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", "-L", CFG["socket"], *args], input=stdin, text=True, capture_output=True)


def _screen(key: str) -> str | None:
    """The visible terminal of a session, or None when the session is gone."""
    shown = _tmux("capture-pane", "-p", "-t", f"={key}:")
    return shown.stdout if shown.returncode == 0 else None


def _state() -> dict[str, str]:
    return json.loads(CFG["state"].read_text(encoding="utf-8")) if CFG["state"].exists() else {}


def _remember(key: str, session: Session, sid: str) -> None:
    if _UNSAFE.search(sid):
        raise RuntimeError(f"{key}: refusing a session id that is not a plain token: {sid!r}")
    session.sid = sid
    with _GUARD:
        state = {**_state(), key: sid}
        CFG["state"].parent.mkdir(parents=True, exist_ok=True)
        tmp = CFG["state"].with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        tmp.replace(CFG["state"])


def _settle(key: str, command: str) -> None:
    """Wait until the new TUI's screen has content and has stopped changing."""
    previous, deadline = None, time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(1)
        screen = _screen(key)
        if screen is None:
            raise RuntimeError(f"{key}: the CLI exited at startup; run it by hand to see why: {command}")
        if screen.strip() and screen == previous:
            return
        previous = screen
    raise RuntimeError(f"{key}: the terminal did not settle within 60 s")


def _ensure(key: str, name: str, model_args: list[str], cwd: str, session: Session) -> None:
    """Start the chat's TUI unless it is running; resume the CLI's conversation when its store exists."""
    if _tmux("has-session", "-t", f"={key}").returncode == 0:
        return
    backend = BACKENDS[name]
    resume = bool(session.sid and backend.locate(session.sid))
    if not resume:  # a new conversation; an id whose store is gone is dropped, so the new one can be found
        session.pos = session.sid = None
        if backend.own_id:
            _remember(key, session, str(uuid.uuid4()))
    argv = backend.argv([*shlex.split(CFG["cmd"][name]), *model_args], session.sid or "", resume, cwd)
    unset = [var for var in os.environ if var in STRIP or var.startswith("CLAUDE_CODE_")]
    # The CLI must write the stores this proxy reads, whatever the tmux server's environment holds.
    unset += [var for var, home in CFG["homes"].items() if not home]
    homes = [f"{var}={home}" for var, home in CFG["homes"].items() if home]
    command = shlex.join(["env", *(arg for var in unset for arg in ("-u", var)), *homes, *argv])
    started = _tmux("new-session", "-d", "-s", key, "-x", "200", "-y", "50", "-c", cwd, command)
    if started.returncode != 0:
        raise RuntimeError(f"tmux could not start {key}: {started.stderr.strip()}")
    _settle(key, command)
    if "trust this folder" in (_screen(key) or ""):
        # Claude Code asks once about a directory it has not seen, and Enter alone answers "No, exit".
        # The directory is the user's workspace, which this proxy made: choose the second option, yes.
        _tmux("send-keys", "-t", f"={key}:", "Down", "Enter")
        _settle(key, command)


def _send(key: str, text: str) -> None:
    pasted = _tmux("load-buffer", "-b", key, "-", stdin=text)
    pasted = pasted if pasted.returncode else _tmux("paste-buffer", "-p", "-d", "-b", key, "-t", f"={key}:")
    if pasted.returncode != 0:
        raise RuntimeError(f"{key}: tmux could not paste the message: {pasted.stderr.strip()}")
    time.sleep(0.5 + len(text) / 20000)  # the TUI must take the paste in before Enter submits it
    _tmux("send-keys", "-t", f"={key}:", "Enter")


def _unread(key: str, backend: Backend, session: Session, text: str, since: float) -> tuple[list[str], bool]:
    """What the store gained since the cursor, and whether the turn ended; finds the store of a new session."""
    if not session.sid:
        with _GUARD:  # two new chats with one first message must not claim the same session
            if sid := backend.find(text, since, set(_state().values())):
                _remember(key, session, sid)
    path = backend.locate(session.sid) if session.sid else None
    if not path:
        return [], False
    texts, session.pos, done = backend.read(path, session.pos)
    return texts, done


def _watch(key: str, backend: Backend, session: Session, text: str, since: float) -> Pieces:
    """Yield the reply as the store grows ("" on a poll with nothing new) until the turn ends."""
    quiet, last = time.monotonic(), None
    while True:
        time.sleep(CFG["poll"])
        texts, done = _unread(key, backend, session, text, since)
        yield from (t + "\n\n" for t in texts)
        if done:
            return
        screen = _screen(key)
        if screen is None:
            yield "*[agent-webui: the CLI session exited]*"
            return
        if texts or screen != last:
            quiet, last = time.monotonic(), screen
        elif time.monotonic() - quiet > CFG["idle"]:
            # No end-of-turn row and a still terminal: a dialog, a slash command, or an interrupted turn.
            tail = "\n".join(line for line in screen.splitlines() if line.strip())
            yield f"*[agent-webui: the terminal is waiting; it shows:]*\n```\n{tail}\n```"
            return
        yield ""


def turn(model: str, chat: str, user: str, text: str) -> Pieces:
    """Send `text` to the chat's TUI and yield the reply in pieces. The TUI's working directory is the
    one workspace of `user`, created on first use; it organises, it does not confine (see the guide).

    ponytail: a message sent while the previous turn still runs is queued by the TUI, and this
    reply then ends at the previous turn's end; the rest arrives with the next message, because
    whatever the agent wrote since the last reply is sent first. Track turn ids if that bites.
    """
    _, name, model_args = MODELS[model]
    cwd = CFG["root"] / (_UNSAFE.sub("_", user)[:80] or "default")
    cwd.mkdir(parents=True, exist_ok=True)
    backend = BACKENDS[name]
    key = _UNSAFE.sub("_", f"{model}-{chat}")[:120]
    with _GUARD:
        session = SESSIONS.get(key) or SESSIONS.setdefault(key, Session(_state().get(key)))
    with session.lock:
        _ensure(key, name, model_args, str(cwd), session)
        path = backend.locate(session.sid) if session.sid else None
        if path:
            unread, session.pos, _ = backend.read(path, session.pos)
            if session.seen:
                yield from (t + "\n\n" for t in unread)
        session.seen = True
        since = time.time()
        _send(key, text)
        yield from _watch(key, backend, session, text, since)


# --- HTTP -----------------------------------------------------------------------------------------

def last_user_text(body: dict) -> str:
    """The text of the last user message; the TUI holds the earlier ones."""
    for message in reversed(body.get("messages") or []):
        if message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, list):
                content = "\n".join(p.get("text", "") for p in content if p.get("type") == "text")
            return _CONTROL.sub("", content or "").strip()
    return ""


def with_attachments(text: str) -> str:
    """`text`, followed by the paths on this host of the files Open WebUI lists in it as attached.

    Open WebUI names an attached file, image or not, by id in an `<attached_files>` block of the message
    and stores it as `<uploads>/<id>_<name>`; the agent can open a path, not an id.
    """
    if not CFG["uploads"]:
        return text
    paths = [path for file_id in _FILE_TAG.findall(text) for path in sorted(glob.glob(f"{glob.escape(CFG['uploads'])}/{file_id}_*"))]
    return text + "".join(f"\nAttached file: {path}" for path in paths)


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        given = self.headers.get("Authorization", "").encode()
        if hmac.compare_digest(given, f"Bearer {CFG['token']}".encode()):
            return True
        self._json(401, {"error": {"message": "invalid token"}})
        return False

    def do_GET(self) -> None:
        if not self._authorized():
            return
        if self.path.rstrip("/") not in ("/v1/models", "/models"):
            return self._json(404, {"error": {"message": "not found"}})
        self._json(200, {"object": "list", "data": [{"id": m, "name": shown, "object": "model", "owned_by": "agent-webui"} for m, (shown, _, _) in MODELS.items()]})

    def do_POST(self) -> None:
        if not self._authorized():
            return
        length = int(self.headers.get("Content-Length") or 0)
        if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions") or not 0 < length <= 20_000_000:
            return self._json(404, {"error": {"message": "not found, or no body"}})
        try:
            body = json.loads(self.rfile.read(length))
            model, text = body.get("model"), with_attachments(last_user_text(body))
        except (ValueError, AttributeError):
            return self._json(400, {"error": {"message": "the body is not a chat completion request"}})
        if model not in MODELS or not text:
            return self._json(400, {"error": {"message": f"unknown model or no user message: {model!r}"}})
        chat = self.headers.get("X-OpenWebUI-Chat-Id") or "default"
        user = self.headers.get("X-OpenWebUI-User-Email") or "default"
        base = {"id": f"chatcmpl-{uuid.uuid4().hex}", "created": int(time.time()), "model": model}
        if body.get("stream"):
            return self._stream(base, turn(model, chat, user, text))
        message = {"role": "assistant", "content": "".join(self._guarded(turn(model, chat, user, text)))}
        self._json(200, {**base, "object": "chat.completion", "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]})

    def _guarded(self, pieces: Pieces) -> Pieces:
        """A failure of the turn is logged and shown in the chat, where the person can act on it."""
        try:
            yield from pieces
        except Exception as error:  # the response has started: the chat is the only place left to report
            traceback.print_exc()
            yield f"\n\n*[agent-webui error: {error}]*"
        finally:
            pieces.close()  # releases the chat's lock when the client has gone

    def _stream(self, base: dict, pieces: Pieces) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        def event(delta: dict, finish: str | None = None) -> bytes:
            chunk = {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            return f"data: {json.dumps(chunk)}\n\n".encode()

        guarded = self._guarded(pieces)
        try:
            self.wfile.write(event({"role": "assistant", "content": ""}))
            for piece in guarded:  # an empty piece becomes a comment line, which notices a closed client
                self.wfile.write(event({"content": piece}) if piece else b": waiting\n\n")
                self.wfile.flush()
            self.wfile.write(event({}, "stop") + b"data: [DONE]\n\n")
        except (BrokenPipeError, ConnectionResetError):
            # ponytail: Stop in the chat stops the watching, not the agent; attach to tmux and press
            # Escape to interrupt it. An Escape sent from here would hit an idle TUI too.
            pass
        finally:
            guarded.close()

    def log_message(self, format: str, *args: object) -> None:
        sys.stderr.write(f"{self.log_date_time_string()} {format % args}\n")


def main() -> None:
    configure()
    server = ThreadingHTTPServer((CFG["host"], CFG["port"]), Handler)
    server.daemon_threads = True
    print(f"agent-webui proxy on http://{CFG['host']}:{CFG['port']}/v1  models: {', '.join(MODELS)}  workspaces: {CFG['root']}/<user>", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
