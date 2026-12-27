"""One confirmed, tool-free RPC turn on a disposable copy of a closed Pi session."""

from contextlib import closing, contextmanager, suppress
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import tempfile
from time import monotonic
from uuid import uuid4

from ...workflow.run_ref.contracts import canonical_json_bytes
from ...workflow.workspace_files import WorkspaceFiles
from ..native_store import PI_CHECKPOINT_MAX_BYTES
from ..usage import usage_from_stdout
from .adapter import fork_rpc_command
from .store import PiNativeStore, _lineage, _reply_text, _submitted_text, _turns
from .transport import PiJsonAccumulator, parse_pi_event


def _require(condition):
    if not condition:
        raise ValueError("Pi clone verification failed")


def _check_message(messages, started, message, text, cwd):
    """Pi may report its new cwd once before consuming the fork prompt."""
    role = message["role"]
    if role == "system":
        _require(not messages and canonical_json_bytes(started) == canonical_json_bytes(message))
        _require(set(message) == {"role", "content", "timestamp", "sections"}
                 and message["content"] == "" and type(message["timestamp"]) is int
                 and message["sections"] == {"cwd": f"<cwd>\n{cwd}\n</cwd>"})
    elif role == "user":
        _require(not messages or messages[-1]["role"] == "system")
        _require(_submitted_text(dict(type="message", message=message)) == text)
    else:
        _require(role == "assistant" and messages and messages[-1]["role"] == "user" and _reply_text(message))
    messages.append(message)


def _environment(directory, sessions):
    # The trusted host CLI resolves its subscription login. No workflow environment crosses this boundary.
    path = os.environ["PATH"].split(os.pathsep)
    _require(all(Path(part).is_absolute() for part in path))
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi" / "agent")
    _require(agent.is_absolute())
    return {"HOME": str(Path.home()), "PATH": os.pathsep.join(path), "PI_CODING_AGENT_DIR": str(agent),
            "PI_CODING_AGENT_SESSION_DIR": str(sessions), "TMPDIR": str(directory), "LANG": "C.UTF-8"}


@contextmanager
def idle_clone(raw, policy, workspace, run):
    """No stdin other than the private RPC pipe. A clone does not survive detachment."""
    with tempfile.TemporaryDirectory(prefix="orc-fork-", dir="/tmp") as temporary:
        root = Path(temporary).resolve()
        _require(not root.is_relative_to(workspace) and not root.is_relative_to(run))
        cwd, sessions, source = root / "work", root / "sessions", root / "copy.jsonl"
        cwd.mkdir(mode=0o700)
        sessions.mkdir(mode=0o700)
        source.write_bytes(raw)
        source.chmod(0o400)
        argv = fork_rpc_command(policy, source, sessions)
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              cwd=cwd, env=_environment(root, sessions), start_new_session=True) as child:
            try:
                clone = _Clone(child, source, raw, sessions, policy)
                clone.verify_idle()
                yield clone
            finally:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)


class _Clone:
    def __init__(self, child, source, raw, sessions, policy):
        self.child = child
        self.source = source
        self.raw = raw
        self.policy = policy
        self.store = PiNativeStore()
        self.store.home = sessions
        self.original, self.records, _ = _lineage(source, raw=raw)
        self.sid = None
        self.buffer = bytearray()
        self.deadline = monotonic() + 15

    def _ready(self, stream, writing=False):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("Pi clone timed out")
        readers, writers = ([], [stream]) if writing else ([stream], [])
        ready = select.select(readers, writers, [], remaining)
        if not ready[0] and not ready[1]:
            raise TimeoutError("Pi clone timed out")

    def _send(self, command, identifier, **fields):
        body = json.dumps(dict(id=identifier, type=command, **fields), ensure_ascii=False).encode() + b"\n"
        stream = self.child.stdin
        os.set_blocking(stream.fileno(), False)
        while body:
            self._ready(stream, writing=True)
            body = body[os.write(stream.fileno(), body):]

    def _next(self):
        while b"\n" not in self.buffer:
            self._ready(self.child.stdout)
            chunk = os.read(self.child.stdout.fileno(), 65536)
            _require(chunk and len(self.buffer) + len(chunk) <= PI_CHECKPOINT_MAX_BYTES)
            self.buffer.extend(chunk)
        stop = self.buffer.index(b"\n") + 1
        raw = bytes(self.buffer[:stop])
        del self.buffer[:stop]
        return raw, parse_pi_event(raw)

    def _request(self, command, identifier=None):
        identifier = identifier or uuid4().hex
        self._send(command, identifier)
        raw, event = self._next()
        _require(event["type"] == "response" and event.get("success") is True
                 and event.get("command") == command and event.get("id") == identifier)
        return raw, event["data"]

    def _state(self, state):
        sid, name = state["sessionId"], state["sessionFile"]
        model = state["model"]
        _require(sid != self.original and sid == (self.sid or sid)
                 and state["isStreaming"] is False and state["isCompacting"] is False
                 and type(state["pendingMessageCount"]) is int and state["pendingMessageCount"] == 0
                 and model["provider"] == "openai-codex" and model["id"] == self.policy["model"]
                 and state["thinkingLevel"] == self.policy["effort"])
        path = self.store.locate(sid).path
        _require(path is not None and str(path) == name)
        self.sid = sid
        return path

    def _inspect(self, state):
        path = self._state(state)
        entries = self._request("get_entries")[1]
        messages = self._request("get_messages")[1]["messages"]
        _require(self._request("get_commands")[1]["commands"] == [])
        raw, _ = self.store._snapshot(path)
        sid, records, active = _lineage(path, raw=raw)
        header = records[0][1]
        _require(sid == self.sid and header["parentSession"] == str(self.source)
                 and header.get("cwd") == str(self.source.parent / "work"))
        with closing(WorkspaceFiles(self.source.parent)) as files:
            _require(files.read(self.source, max_bytes=PI_CHECKPOINT_MAX_BYTES) == self.raw)
        _require(raw.partition(b"\n")[2].startswith(self.raw.partition(b"\n")[2])
                 and len(active) == len(records) - 1)
        _require(entries["entries"] == [row for _, row in active] and entries["leafId"] == active[-1][1]["id"])
        _require(messages == [row["message"] for _, row in active if row["type"] == "message"]
                 and state["messageCount"] == len(messages) and not _turns(active)[2])
        return raw, active

    def verify_idle(self):
        raw, _ = self._inspect(self._request("get_state")[1])
        _require(raw.partition(b"\n")[2] == self.raw.partition(b"\n")[2])
        self.idle = raw

    def prompt(self, text, recheck):
        self.deadline = monotonic() + 120
        identifier = uuid4().hex
        state, data = self._request("get_state", identifier + "/state")
        idle, _ = self._inspect(data)
        _require(idle == self.idle and not self.buffer)
        recheck()
        _require(not select.select([self.child.stdout], [], [], 0)[0])
        self._send("prompt", identifier, message=text)
        messages, usage = self._completion(state, text, identifier)
        raw, active = self._inspect(self._request("get_state")[1])
        _require(raw.startswith(idle))
        added = [row for _, row in active[len(self.records) - 1:]]
        _require(all(row["type"] == "message" for row in added))
        _require(canonical_json_bytes([row["message"] for row in added]) == canonical_json_bytes(messages))
        assistant = messages[-1]
        _require(assistant["provider"] == "openai-codex" and assistant["model"] == self.policy["model"])
        return _reply_text(assistant), usage

    def _completion(self, state, text, identifier):
        codec = PiJsonAccumulator()
        stream = bytearray(state)
        codec.feed(state)
        messages = []
        started = None
        while not codec.snapshot().terminal_seen:
            raw, event = self._next()
            stream.extend(raw)
            _require(len(stream) <= PI_CHECKPOINT_MAX_BYTES)
            codec.feed(raw)
            _require(codec.snapshot().status == "unique")
            kind = event["type"]
            if kind == "response":
                _require(event.get("id") == identifier and event.get("command") == "prompt")
            elif kind == "message_start":
                started = event["message"]
            elif kind == "message_end":
                _check_message(messages, started, event["message"], text, self.source.parent / "work")
                started = None
            elif kind == "agent_settled":
                _require(event.get("aborted", False) is False)
            else:
                _require(kind in {"agent_start", "agent_end", "turn_start", "turn_end", "message_update"})
        result, error = codec.finalize(expected_session_id=self.sid, require_terminal=True)
        _require(error is None and result["turns_completed"] == 1 and result["last_assistant_text"])
        usage = usage_from_stdout(self.store.metadata_mode, bytes(stream), model=self.policy["model"])
        _require(usage.get("complete") is True and [r["model"] for r in usage["rows"]] == [self.policy["model"]])
        return messages, usage["rows"][0]["tokens"]
