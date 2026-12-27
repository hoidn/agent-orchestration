"""A single keyed turn over the Codex app-server stdio protocol."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID


class AppServerError(ValueError):
    pass


class AppServerConflict(AppServerError):
    """The live transport carries contradictory terminal evidence."""


_USAGE_FIELDS = {
    "inputTokens": "input_tokens",
    "outputTokens": "output_tokens",
    "cachedInputTokens": "cached_input_tokens",
    "cacheWriteInputTokens": "cache_write_input_tokens",
}
_SANDBOX_TYPES = {"danger-full-access": "dangerFullAccess", "read-only": "readOnly"}
_TOOL_TYPES = {
    "commandExecution": "command_execution", "mcpToolCall": "mcp_tool_call",
    "collabAgentToolCall": "collab_tool_call", "webSearch": "web_search",
}


def keyed_command(command, policy, request):
    """Keep the selected built-in model, effort and sandbox policy on the keyed route."""
    if "--dangerously-bypass-approvals-and-sandbox" not in command or not policy.model or not policy.effort:
        raise AppServerError("keyed Codex requires a known sandbox, model and effort")
    _require_uuid(request.request_key)
    if request.session_id is not None:
        _require_uuid(request.session_id)
    argv = [sys.executable, str(Path(__file__).resolve()), command[0], "--model", policy.model,
            "--effort", policy.effort, "--key", request.request_key, "--sandbox", "danger-full-access"]
    return [*argv, "--thread", request.session_id] if request.session_id is not None else argv


def terminal_turn_id(stdout: bytes) -> str | None:
    """The final canonical frame of a successful keyed bridge invocation."""
    try:
        frame = _object(json.loads(stdout.rstrip(b"\n").rsplit(b"\n", 1)[-1]))
        return _identity(frame["turn_id"]) if frame.get("type") == "turn.completed" else None
    except (KeyError, ValueError):
        return None


def captured_reply(stdout: bytes, *, thread_id: str) -> tuple[str, str] | None:
    """Read already captured bridge evidence after the child has quiesced."""
    complete = stdout[:stdout.rfind(b"\n") + 1]
    sessions, finals, completed = _captured_frames(complete)
    if not finals and not completed:
        return None
    if sessions != [thread_id] or len(finals) != 1 or len(completed) > 1:
        raise AppServerConflict("live Codex completion is ambiguous")
    final = finals[0]
    final_id = final.get("turn_id")
    if completed:
        return _validated_captured_terminal(complete, thread_id, final_id)
    # The bridge emits a final frame only after native terminal success. A crash can cut its following usage frame.
    return None if final_id is None else (_identity(final_id), _string(final["item"].get("text")))


def _captured_frames(stdout):
    sessions, finals, completed = [], [], []
    for line in stdout.splitlines():
        row = _object(json.loads(line, object_pairs_hook=_unique_object))
        kind = row.get("type")
        if kind == "thread.started":
            sessions.append(row.get("thread_id"))
        elif kind == "turn.completed":
            completed.append(row)
        elif kind == "turn.failed" and row.get("contradiction") is True:
            raise AppServerConflict("live Codex completion reported conflicting protocol evidence")
        elif _is_final_frame(row):
            finals.append(row)
    return sessions, finals, completed


def _validated_captured_terminal(stdout, thread_id, final_id):
    from .codec import CodexExecJsonlAccumulator

    accumulator = CodexExecJsonlAccumulator(expected_session_id=thread_id)
    accumulator.feed(stdout)
    metadata, error = accumulator.finalize(expected_session_id=thread_id, require_terminal=True)
    completed_id, text = terminal_turn_id(stdout), accumulator.final_text
    if error is not None or metadata is None or text is None or completed_id is None:
        raise AppServerConflict("live Codex completion is malformed")
    if final_id is not None and final_id != completed_id:
        raise AppServerConflict("live Codex reply and completion identify different turns")
    return completed_id, text


def _is_final_frame(row):
    item = row.get("item")
    return (row.get("type") == "item.completed" and isinstance(item, dict)
            and item.get("type") == "agent_message" and item.get("phase") == "final_answer")


def _object(value):
    if not isinstance(value, dict):
        raise AppServerError("invalid Codex app-server object")
    return value


def _unique_object(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise AppServerError("duplicate Codex app-server field")
        row[key] = value
    return row


def _string(value):
    if not isinstance(value, str):
        raise AppServerError("invalid Codex app-server string")
    value.encode("utf-8")
    return value


def _identity(value):
    identity = _string(value)
    if not identity:
        raise AppServerError("missing Codex app-server identity")
    return identity


def _require_uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise AppServerError("Codex app-server requires a canonical UUID")
    return value


def _emit(kind, **fields):
    print(json.dumps({"type": kind, **fields}), flush=True)


class CodexAppServer:
    """JSON-RPC over a process owned by the caller's existing process group."""

    def __init__(self, process):
        self.process = process

    def send(self, method, params, *, request_id=None):
        frame = {"method": method, "params": params}
        if request_id is not None:
            frame["id"] = request_id
        self.process.stdin.write(json.dumps(frame).encode("ascii") + b"\n")
        self.process.stdin.flush()

    def events(self):
        for line in self.process.stdout:
            if not line.endswith(b"\n"):
                raise AppServerError("truncated Codex app-server frame")
            yield _object(json.loads(line, object_pairs_hook=_unique_object))

    def response(self, request_id):
        notices = []
        for event in self.events():
            if type(event.get("id")) is int and event["id"] == request_id and "method" not in event:
                if "result" in event and "error" in event:
                    raise AppServerConflict("Codex app-server RPC response carries both a result and an error")
                return _object(event.get("result")), notices
            notices.append(_notification(event))
        raise AppServerError("Codex app-server response is missing")


def _notification(event):
    if "id" in event or "error" in event:
        raise AppServerError("unexpected Codex app-server request or response")
    return _identity(event.get("method")), _object(event.get("params", {}))


class _Turn:
    def __init__(self, thread_id, turn_id, request_key, *, resumed):
        self.thread_id, self.turn_id, self.request_key = thread_id, turn_id, request_key
        self.resumed = resumed
        self.started = self.user_seen = self.complete = False
        self.final = self.usage = None
        self.item_ids = set()

    def observe(self, method, row):
        if method == "error":
            raise AppServerError("Codex app-server reported a turn error")
        if method in {"turn/started", "turn/completed"}:
            self._require_context(row, turn=False)
            self._boundary(method, _object(row.get("turn")))
        elif method == "thread/tokenUsage/updated":
            self._record_usage(row)
        elif method.startswith("item/"):
            self._require_context(row)
            if method in {"item/started", "item/completed"}:
                self._item(method, _object(row.get("item")))
            elif self.final is not None:
                raise AppServerError("Codex app-server emitted item activity after the final reply")

    def _require_context(self, row, *, turn=True):
        if row.get("threadId") != self.thread_id or (turn and row.get("turnId") != self.turn_id):
            raise AppServerError("Codex app-server event names another turn or thread")

    def _record_usage(self, row):
        self._require_context(row, turn=False)
        observed_turn = _identity(row.get("turnId"))
        # Resuming a thread can deliver its previous turn's counters before the new start.
        if self.resumed and not self.started and observed_turn != self.turn_id:
            return
        self._require_context(row)
        self.usage = _object(_object(row["tokenUsage"])["total"])

    def _boundary(self, method, turn):
        if turn.get("id") != self.turn_id or self.complete:
            raise AppServerError("unexpected Codex app-server turn boundary")
        if method == "turn/started":
            if self.started:
                raise AppServerError("duplicate Codex app-server turn start")
            self.started = True
            _emit("turn.started")
        elif turn.get("status") == "completed" and turn.get("error") is not None:
            raise AppServerConflict("Codex app-server completed turn carries an error")
        elif not self.started or not self.user_seen or self.final is None or turn.get("status") != "completed":
            raise AppServerError("Codex app-server turn lacks keyed successful final evidence")
        else:
            self.complete = True

    def _item(self, method, item):
        if not self.started or self.complete or self.final is not None:
            raise AppServerError("Codex app-server item outside the unsettled turn")
        kind, item_id = _string(item.get("type")), _identity(item.get("id"))
        if method == "item/completed":
            if item_id in self.item_ids:
                raise AppServerError("duplicate completed Codex app-server item")
            self.item_ids.add(item_id)
            if kind == "userMessage":
                if self.user_seen or item.get("clientId") != self.request_key:
                    raise AppServerError("Codex app-server user item does not bind the request")
                self.user_seen = True
            elif kind == "agentMessage":
                self._assistant(item, item_id)
        if kind in _TOOL_TYPES:
            _emit(method.replace("/", "."), item={"type": _TOOL_TYPES[kind], "id": item_id,
                                                   "status": item.get("status")})

    def _assistant(self, item, item_id):
        event = {"type": "agent_message", "id": item_id, "text": _string(item.get("text")), "phase": item.get("phase")}
        if event["phase"] == "final_answer":
            if not self.user_seen:
                raise AppServerError("Codex app-server final reply precedes the keyed user item")
            self.final = event
        else:
            _emit("item.completed", item=event)

    def finish(self):
        if not self.complete:
            raise AppServerError("Codex app-server closed before turn completion")
        _emit("item.completed", item=self.final, turn_id=self.turn_id)
        evidence = {"turn_id": self.turn_id}
        if self.usage is not None:
            total = self.usage
            evidence["usage"] = {name: total.get(key, 0 if key == "cacheWriteInputTokens" else None)
                                 for key, name in _USAGE_FIELDS.items()}
        _emit("turn.completed", **evidence)


def _open_thread(rpc, args):
    rpc.send("initialize", {"clientInfo": {"name": "orchestrator", "version": "1"},
                            "capabilities": {"experimentalApi": True}}, request_id=1)
    rpc.response(1)
    rpc.send("initialized", {})
    settings = {"model": args.model, "modelProvider": "openai", "cwd": os.getcwd(), "sandbox": args.sandbox,
                "approvalPolicy": "never", "config": {"model_reasoning_effort": args.effort}}
    if args.thread is None:
        rpc.send("thread/start", {**settings, "ephemeral": False, "allowProviderModelFallback": False}, request_id=2)
    else:
        rpc.send("thread/resume", {**settings, "threadId": args.thread, "excludeTurns": True}, request_id=2)
    result, _notices = rpc.response(2)
    _verify_thread_policy(result, settings)
    thread_id = _require_uuid(_object(result.get("thread")).get("id"))
    if args.thread is not None and thread_id != args.thread:
        raise AppServerError("Codex app-server resumed another thread")
    return thread_id


def _verify_thread_policy(result, settings):
    if any(result.get(field) != settings[field] for field in ("model", "modelProvider", "cwd", "approvalPolicy")):
        raise AppServerError("Codex app-server effective model, working directory or approval policy differs")
    sandbox = _object(result.get("sandbox"))
    if sandbox.get("type") != _SANDBOX_TYPES[settings["sandbox"]]:
        raise AppServerError("Codex app-server effective sandbox differs")
    if settings["sandbox"] == "read-only" and sandbox.get("networkAccess", False) is not False:
        raise AppServerError("Codex read-only app-server unexpectedly permits network access")


def _turn(rpc, args, thread_id):
    _emit("thread.started", thread_id=thread_id)
    # EOF without this frame means the coordinator never authorized the append.
    prompt = _string(json.load(sys.stdin))
    rpc.send("turn/start", {"threadId": thread_id, "clientUserMessageId": args.key, "model": args.model,
                            "effort": args.effort, "input": [{"type": "text", "text": prompt}]}, request_id=3)
    result, notices = rpc.response(3)
    turn = _Turn(thread_id, _identity(_object(result.get("turn")).get("id")), args.key,
                 resumed=args.thread is not None)
    for method, row in notices:
        turn.observe(method, row)
    if turn.complete:
        rpc.process.stdin.close()
    for event in rpc.events():
        turn.observe(*_notification(event))
        if turn.complete and not rpc.process.stdin.closed:
            rpc.process.stdin.close()
    return turn


def _run(args):
    command = [args.codex, "app-server", "--forced-login-method", "chatgpt", "--listen", "stdio://"]
    if args.disable_probe_features:
        for feature in ("apps", "plugins", "multi_agent", "multi_agent_v2", "shell_tool", "unified_exec", "memories", "shell_snapshot"):
            command.extend(["--disable", feature])
        command.extend(["-c", 'web_search="disabled"', "-c", "mcp_servers={}"])
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        thread_id = None
        try:
            rpc = CodexAppServer(process)
            thread_id = _open_thread(rpc, args)
            turn = _turn(rpc, args, thread_id)
            if process.wait() != 0:
                raise AppServerError("Codex app-server exited unsuccessfully")
            turn.finish()
        except AppServerConflict as exc:
            # Setup never releases prompt input. Later conflicts can accompany a native append.
            _emit("turn.failed", error={"message": str(exc)}, contradiction=thread_id is not None)
            raise
        finally:
            if not process.stdin.closed:
                process.stdin.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("codex")
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--sandbox", required=True, choices=("danger-full-access", "read-only"))
    parser.add_argument("--thread")
    parser.add_argument("--disable-probe-features", action="store_true")
    try:
        _run(parser.parse_args())
    except AppServerConflict:
        return 1
    except (KeyError, OSError, ValueError) as exc:
        # Do not echo RPC errors, arguments or payloads to logs.
        message = str(exc) if isinstance(exc, AppServerError) else "Codex app-server protocol or I/O failed"
        _emit("turn.failed", error={"message": message})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
