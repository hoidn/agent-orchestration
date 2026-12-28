"""A single keyed turn over the Codex app-server stdio protocol."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import re
import stat
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
from threading import Thread
from uuid import UUID


class AppServerError(ValueError):
    pass


def skill_name(command):
    if not isinstance(command, str) or not re.fullmatch(r"/skill:[A-Za-z0-9_][A-Za-z0-9_-]{0,62}", command):
        raise AppServerError("unsupported checker skill token")
    name = command.removeprefix("/skill:")
    if name.upper() in {"PATH", "HOME", "USER", "SHELL", "PWD", "TMPDIR", "TEMP", "TMP", "LANG", "TERM", "XDG_CONFIG_HOME"}:
        raise AppServerError("reserved checker skill token")
    return name


def safe_skill_argument(argument):
    return (isinstance(argument, str) and argument.isprintable() and len(argument.encode()) <= 8192
            and "$" not in argument and "/" not in argument and argument == argument.strip())


def skill_file(workspace, command):
    """Read only the declared skill beneath a trusted workspace, without following links."""
    name = skill_name(command)
    path = Path(workspace) / ".agents" / "skills" / name / "SKILL.md"
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with ExitStack() as stack:
        parent = None
        for component in (workspace, ".agents", "skills", name):
            parent = os.open(component, flags | os.O_DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open("SKILL.md", flags, dir_fd=parent)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 65536:
            raise AppServerError("checker skill must be a bounded regular file")
        data = os.read(fd, 65537)
    if len(data) != info.st_size or b"\x00" in data:
        raise AppServerError("checker skill file changed or contains invalid bytes")
    body = data.decode("utf-8")
    header, sep, instructions = body.partition("\n---\n")
    if (not sep or not instructions.strip()
            or not re.fullmatch(rf"---\nname: {re.escape(name)}\ndescription: [^\r\n]+", header)):
        raise AppServerError("checker skill requires a matching name and description only")
    return path, body, "sha256:" + sha256(data).hexdigest()


class AppServerConflict(AppServerError):
    """The live transport carries contradictory terminal evidence."""


_USAGE_FIELDS = {
    "inputTokens": "input_tokens",
    "outputTokens": "output_tokens",
    "cachedInputTokens": "cached_input_tokens",
    "cacheWriteInputTokens": "cache_write_input_tokens",
}
_SANDBOX_TYPES = {"danger-full-access": "dangerFullAccess", "read-only": "readOnly"}
OVERLOAD_EXIT = 65
OVERLOAD_CODE = "serverOverloaded"
_TOOL_TYPES = {
    "commandExecution": "command_execution", "mcpToolCall": "mcp_tool_call",
    "collabAgentToolCall": "collab_tool_call", "webSearch": "web_search",
}


def keyed_command(command, policy, request):
    """Keep the selected built-in model, effort and sandbox policy on the keyed route."""
    if "--dangerously-bypass-approvals-and-sandbox" not in command or not policy.model or not policy.effort:
        raise AppServerError("keyed Codex requires a known sandbox, model and effort")
    return _bridge_command(command[0], policy, request, managed=False)


def managed_command(executable, policy, request):
    return _bridge_command(executable, policy, request, managed=True)


def _bridge_command(executable, policy, request, *, managed):
    if policy is None or not policy.model or not policy.effort:
        raise AppServerError("keyed Codex requires a model and effort")
    _require_uuid(request.request_key)
    if request.session_id is not None:
        _require_uuid(request.session_id)
    argv = [sys.executable]
    if managed:
        argv.extend(["-I", "-S"])
    argv.extend([str(Path(__file__).resolve()), executable])
    if managed:
        argv.extend(["--managed", f"--model={policy.model}", f"--effort={policy.effort}"])
        if request.skill_command is not None:
            argv.extend(["--checker", request.skill_command, "--skill-digest", request.skill_digest])
    else:
        argv.extend(["--model", policy.model, "--effort", policy.effort])
    argv.extend(["--key", request.request_key, "--sandbox", "read-only" if managed else "danger-full-access"])
    return [*argv, "--thread", request.session_id] if request.session_id is not None else argv


def terminal_turn_id(stdout: bytes) -> str | None:
    """The final canonical frame of a successful keyed bridge invocation."""
    try:
        frame = _object(json.loads(stdout.rstrip(b"\n").rsplit(b"\n", 1)[-1]))
        return _identity(frame["turn_id"]) if frame.get("type") == "turn.completed" else None
    except (KeyError, ValueError):
        return None


def _reply_digest(text):
    return sha256(_string(text).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CapturedReply:
    turn_id: str | None
    digest: str | None

    def agrees(self, turn_id, text):
        return ((self.turn_id is None or self.turn_id == turn_id)
                and (self.digest is None or self.digest == _reply_digest(text)))


def captured_reply(stdout: bytes, *, thread_id: str) -> CapturedReply | None:
    """Read already captured bridge evidence after the child has quiesced."""
    complete = stdout[:stdout.rfind(b"\n") + 1]
    sessions, finals, completed, ids, digests = _captured_frames(complete)
    if not finals and not completed and not ids and not digests:
        return None
    if sessions != [thread_id] or len(finals) > 1 or len(completed) > 1:
        raise AppServerConflict("live Codex completion is ambiguous")
    if completed:
        turn_id, text = _validated_captured_terminal(complete, thread_id)
        ids.add(turn_id)
        digests.add(_reply_digest(text))
    elif finals:
        # A crash can cut the completion frame following a previously emitted final.
        digests.add(_reply_digest(finals[0]["item"].get("text")))
    if len(ids) > 1 or len(digests) > 1:
        raise AppServerConflict("captured Codex turn or reply evidence differs")
    return CapturedReply(next(iter(ids), None), next(iter(digests), None))


def _captured_frames(stdout):
    sessions, finals, completed = [], [], []
    ids, digests = set(), set()
    for line in stdout.splitlines():
        row = _object(json.loads(line, object_pairs_hook=_unique_object))
        kind = row.get("type")
        if "turn_id" in row:
            ids.add(_identity(row["turn_id"]))
        if kind == "thread.started":
            sessions.append(row.get("thread_id"))
        elif kind == "orc.turn":
            ids.add(_identity(row.get("native_turn")))
        elif kind == "reply.observed":
            digest = _string(row.get("digest"))
            if not re.fullmatch("[a-f0-9]{64}", digest) or digests:
                raise AppServerConflict("invalid captured Codex reply evidence")
            digests.add(digest)
        elif kind == "turn.completed":
            completed.append(row)
        elif kind == "turn.failed" and row.get("contradiction") is True:
            raise AppServerConflict("live Codex completion reported conflicting protocol evidence")
        elif _is_final_frame(row):
            finals.append(row)
    return sessions, finals, completed, ids, digests


def _validated_captured_terminal(stdout, thread_id):
    from .codec import CodexExecJsonlAccumulator

    accumulator = CodexExecJsonlAccumulator(expected_session_id=thread_id)
    accumulator.feed(stdout)
    metadata, error = accumulator.finalize(expected_session_id=thread_id, require_terminal=True)
    completed_id, text = terminal_turn_id(stdout), accumulator.final_text
    if error is not None or metadata is None or text is None or completed_id is None:
        raise AppServerConflict("live Codex completion is malformed")
    return completed_id, text


def captured_delivery_frames(stdout):
    """Private bridge evidence for complete frames only; exclude the torn tail."""
    complete = stdout[:stdout.rfind(b"\n") + 1]
    return tuple(row for line in complete.splitlines()
                 if (row := _object(json.loads(line, object_pairs_hook=_unique_object))).get("type") == "orc.delivery")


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
            try:
                event = _object(json.loads(line, object_pairs_hook=_unique_object))
            except (ValueError, RecursionError) as exc:
                raise AppServerConflict("malformed complete Codex app-server frame") from exc
            yield event

    def response(self, request_id, *, on_notice=None):
        notices = []
        for event in self.events():
            if type(event.get("id")) is int and event["id"] == request_id and "method" not in event:
                if "error" in event:
                    raise AppServerConflict("Codex app-server RPC response carries an error")
                return _object(event.get("result")), notices
            notice = _notification(event)
            if on_notice is None:
                notices.append(notice)
            else:
                on_notice(*notice)
        raise AppServerError("Codex app-server response is missing")


def _notification(event):
    if event.keys() & {"id", "error", "result"}:
        raise AppServerConflict("unexpected Codex app-server request or response")
    return _identity(event.get("method")), _object(event.get("params", {}))


def _require_success(row):
    if (row.get("status", "completed") != "completed" or row.get("error") is not None
            or row.get("success", True) is not True):
        raise AppServerConflict("Codex app-server completion carries a failure")


def _check_start_status(row):
    if (row.get("success", True) is not True or row.get("error") is not None
            or row.get("status") in ("failed", "interrupted", "cancelled")):
        raise AppServerConflict("Codex app-server turn start reports failure")


class _Turn:
    def __init__(self, thread_id, turn_id, request_key, *, resumed):
        self.thread_id, self.turn_id, self.request_key = thread_id, turn_id, request_key
        self.resumed = resumed
        self.started = self.user_seen = self.complete = False
        self.user_start = None
        self.final = self.usage = None
        self.item_ids = set()
        self.early_usage = []

    def bind_response(self, result):
        _check_start_status(result)
        self.bind_start(_object(result.get("turn")))
        self._check_identity(result)

    def bind_start(self, turn):
        # A start notice can arrive before the RPC response, which may never arrive.
        if self.turn_id is None:
            self.turn_id = _identity(turn.get("id"))
            # This private evidence carries no authority to publish a result or accept input.
            _emit("turn.observed", turn_id=self.turn_id)
            for row in self.early_usage:
                self._record_usage(row)
            self.early_usage.clear()
        self._check_identity(turn)
        _check_start_status(turn)
        if turn.get("id") != self.turn_id or turn.get("status", "inProgress") != "inProgress":
            raise AppServerConflict("unexpected Codex app-server turn start")

    def observe(self, method, row):
        if method == "error":
            raise AppServerConflict("Codex app-server reported a turn error")
        if method in {"turn/started", "turn/completed"}:
            turn = _object(row.get("turn"))
            if method == "turn/started":
                _check_start_status(row)
                self.bind_start(turn)
            self._require_context(row, turn=False)
            if method == "turn/completed":
                _require_success(row)
            self._boundary(method, turn)
        elif method == "thread/tokenUsage/updated":
            self._record_usage(row)
        elif method.startswith("item/"):
            self._require_context(row)
            if method in {"item/started", "item/completed"}:
                item = _object(row.get("item"))
                self._check_identity(item)
                if method == "item/completed" and item.get("phase") == "final_answer":
                    _require_success(row)
                self._item(method, item)
            elif self.final is not None:
                raise AppServerConflict("Codex app-server emitted item activity after the final reply")

    def _require_context(self, row, *, turn=True):
        if row.get("threadId") != self.thread_id or (turn and row.get("turnId") != self.turn_id):
            raise AppServerConflict("Codex app-server event names another turn or thread")
        self._check_identity(row, turn=turn or "turn" in row)

    def _check_identity(self, row, *, turn=True):
        if any(row.get(key, self.thread_id) != self.thread_id for key in ("threadId", "thread_id")):
            raise AppServerConflict("Codex app-server event names another thread")
        if turn and any(row.get(key, self.turn_id) != self.turn_id for key in ("turnId", "turn_id")):
            raise AppServerConflict("Codex app-server event names another turn")
        if "turn" in row and _object(row["turn"]).get("id") != self.turn_id:
            raise AppServerConflict("Codex app-server event names another nested turn")

    def _record_usage(self, row):
        self._require_context(row, turn=False)
        if self.turn_id is None:
            self.early_usage.append(row)
            return
        observed_turn = _identity(row.get("turnId"))
        # Resuming a thread can deliver its previous turn's counters before the new start.
        if self.resumed and not self.started and observed_turn != self.turn_id:
            return
        self._require_context(row)
        self.usage = _object(_object(row["tokenUsage"])["total"])

    def _boundary(self, method, turn):
        self._check_identity(turn)
        if turn.get("id") != self.turn_id or self.complete:
            raise AppServerConflict("unexpected Codex app-server turn boundary")
        if method == "turn/started":
            if self.started:
                raise AppServerConflict("duplicate Codex app-server turn start")
            self.started = True
            _emit("turn.started")
        else:
            _require_success(turn)
            if not self.started or not self.user_seen or self.final is None or "status" not in turn:
                raise AppServerConflict("Codex app-server turn lacks keyed successful final evidence")
            self.complete = True

    def _item(self, method, item):
        if not self.started or self.complete or self.final is not None:
            raise AppServerConflict("Codex app-server item outside the unsettled turn")
        kind, item_id = _string(item.get("type")), _identity(item.get("id"))
        if kind == "userMessage":
            self._user(method, item)
        if hasattr(self, "checker_prompt"):
            if kind not in {"userMessage", "agentMessage", "reasoning"}:
                raise AppServerConflict("checker received unexpected tool activity")
            if kind == "userMessage" and plain_user_text(item.get("content")) != self.checker_prompt:
                raise AppServerConflict("checker user input differs from the authorized mention")
        if method == "item/completed":
            if item_id in self.item_ids:
                raise AppServerConflict("duplicate completed Codex app-server item")
            self.item_ids.add(item_id)
            if kind == "agentMessage":
                self._assistant(item, item_id)
        if kind in _TOOL_TYPES:
            _emit(method.replace("/", "."), item={"type": _TOOL_TYPES[kind], "id": item_id,
                                                   "status": item.get("status")})

    def _check_user_key(self, method, item):
        if self.user_seen or any(item.get(key, self.request_key) != self.request_key
                                 for key in ("clientId", "client_id")):
            raise AppServerConflict("Codex app-server user item does not bind the request")
        if method == "item/completed":
            if item.get("clientId") != self.request_key:
                raise AppServerConflict("Codex app-server user item does not bind the request")
            self.user_seen = True

    def _user(self, method, item):
        self._check_user_key(method, item)
        if "content" in item and plain_user_text(item["content"]) != self.prompt:
            raise AppServerConflict("Codex app-server user text differs from the authorized input")
        if method == "item/started":
            if self.user_start is not None:
                raise AppServerConflict("duplicate Codex app-server user start")
            self.user_start = item["id"]
        elif self.user_start is not None and self.user_start != item["id"]:
            raise AppServerConflict("Codex app-server user completion differs from its start")

    def _assistant(self, item, item_id):
        event = {"type": "agent_message", "id": item_id, "text": _string(item.get("text")), "phase": item.get("phase")}
        if event["phase"] == "final_answer":
            if not self.user_seen:
                raise AppServerConflict("Codex app-server final reply precedes the keyed user item")
            _require_success(item)
            self.final = event
            _emit("reply.observed", turn_id=self.turn_id, digest=_reply_digest(event["text"]))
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
    cwd = os.getcwd()
    managed = getattr(args, "managed", False)
    config = _managed_thread_config(rpc, cwd, args.effort) if managed else {"model_reasoning_effort": args.effort}
    settings = {"model": args.model, "modelProvider": "openai", "cwd": cwd, "sandbox": args.sandbox,
                "approvalPolicy": "never", "config": config}
    checker = getattr(args, "checker", None)
    if checker:
        _register_skill(rpc, cwd, args)
    if args.thread is None:
        tools = {"dynamicTools": [] if checker else [QUESTION_TOOL], "selectedCapabilityRoots": [], "environments": []} if managed else {}
        rpc.send("thread/start", {**settings, "ephemeral": False, "allowProviderModelFallback": False, **tools},
                 request_id=2)
    else:
        rpc.send("thread/resume", {**settings, "threadId": args.thread, "excludeTurns": True}, request_id=2)
    result, _notices = rpc.response(2)
    _verify_thread_policy(result, settings)
    if managed and result.get("reasoningEffort") not in (None, args.effort):
        raise AppServerError("managed Codex effective reasoning effort differs")
    thread_id = _require_uuid(_object(result.get("thread")).get("id"))
    if args.thread is not None and thread_id != args.thread:
        raise AppServerError("Codex app-server resumed another thread")
    return thread_id


def _register_skill(rpc, cwd, args):
    path, _, digest = skill_file(cwd, args.checker)
    if digest != args.skill_digest:
        raise AppServerError("checker skill changed before registration")
    rpc.send("skills/extraRoots/set", {"extraRoots": [str(path.parent.parent)]}, request_id=4)
    rpc.response(4)
    rpc.send("skills/list", {"cwds": [cwd], "forceReload": True}, request_id=5)
    result, _ = rpc.response(5)
    rows = result["data"]
    if len(rows) != 1 or rows[0]["cwd"] != cwd or rows[0].get("errors") != []:
        raise AppServerError("checker skill catalog was incomplete")
    name = skill_name(args.checker)
    matches = [row for row in rows[0]["skills"] if row["name"] == name or row["path"] == str(path)]
    if len(matches) != 1:
        raise AppServerError("checker skill catalog was ambiguous")
    skill = matches[0]
    if (skill["name"] != name or skill["path"] != str(path) or skill["enabled"] is not True
            or skill.get("pluginId") is not None or skill.get("dependencies") not in (None, {"tools": []})):
        raise AppServerError("checker skill catalog did not confirm the confined resource")


def _managed_thread_config(rpc, cwd, effort):
    rpc.send("config/read", {"cwd": cwd, "includeLayers": False, "excludeOrigins": True}, request_id=0)
    response, _notices = rpc.response(0)
    config = response.get("config")
    if not isinstance(config, dict) or response.get("origins") != {} or response.get("layers") not in (None, []):
        raise AppServerError("managed Codex configuration response is malformed")
    if config.get("notify") not in (None, []):
        raise AppServerError("managed Codex refuses an ambient notify command")
    servers = config.get("mcp_servers", {})
    if (not isinstance(servers, dict) or len(servers) > 128
            or not all(_wire_text(name, 1024) and isinstance(row, dict) for name, row in servers.items())):
        raise AppServerError("managed Codex MCP configuration is malformed")
    return {"model_reasoning_effort": effort, "mcp_servers": {name: {"enabled": False} for name in servers}}


def _verify_thread_policy(result, settings):
    if any(result.get(field) != settings[field] for field in ("model", "modelProvider", "cwd", "approvalPolicy")):
        raise AppServerError("Codex app-server effective model, working directory or approval policy differs")
    sandbox = _object(result.get("sandbox"))
    if sandbox.get("type") != _SANDBOX_TYPES[settings["sandbox"]]:
        raise AppServerError("Codex app-server effective sandbox differs")
    if settings["sandbox"] == "read-only" and sandbox.get("networkAccess", False) is not False:
        raise AppServerError("Codex read-only app-server unexpectedly permits network access")


def _checker_input(args, value):
    if (set(value) != {"command", "argument"} or value["command"] != args.checker
            or not safe_skill_argument(value["argument"])
            or skill_file(os.getcwd(), args.checker)[2] != args.skill_digest):
        raise AppServerError("checker input differs from the registered skill")
    argument = value["argument"]
    return "$" + skill_name(args.checker) + (" " + argument if argument else "")


def _turn(rpc, args, thread_id):
    _emit("thread.started", thread_id=thread_id)
    # EOF without this frame means the coordinator never authorized the append.
    prompt = json.load(sys.stdin)
    settings = {}
    if getattr(args, "checker", None):
        prompt = _checker_input(args, _object(json.loads(_string(prompt), object_pairs_hook=_unique_object)))
        settings["environments"] = []
    rpc.send("turn/start", {"threadId": thread_id, "clientUserMessageId": args.key, "model": args.model,
                            "effort": args.effort, "input": [{"type": "text", "text": _string(prompt)}],
                            **settings}, request_id=3)
    turn = _Turn(thread_id, None, args.key, resumed=args.thread is not None)
    turn.prompt = prompt
    if settings:
        turn.checker_prompt = prompt
    result, _ = rpc.response(3, on_notice=turn.observe)
    turn.bind_response(result)
    if turn.complete:
        rpc.process.stdin.close()
    for event in rpc.events():
        turn.observe(*_notification(event))
        if turn.complete and not rpc.process.stdin.closed:
            rpc.process.stdin.close()
    return turn


_MAX_FRAME = 2 * 1024 * 1024
_MAX_MANAGED_BYTES = 65_536
_QUESTION_FIELDS = {
    "id": {"type": "string", "minLength": 1, "maxLength": 128},
    "prompt": {"type": "string", "minLength": 1, "maxLength": 8192},
    "options": {"type": "array", "maxItems": 64, "items": {"type": "string", "minLength": 1, "maxLength": 128}},
    "free_text": {"type": "boolean"},
}
QUESTION_TOOL = {
    "type": "function", "name": "orc_ask",
    "description": "Ask ordinary task questions. Give each question an ID and prompt, and list option IDs in order. "
                   "Set free_text to allow a custom answer. Never ask for approvals or credentials.",
    "inputSchema": {"type": "object", "additionalProperties": False, "required": ["questions"], "properties": {
        "questions": {"type": "array", "minItems": 1, "maxItems": 32, "items": {
            "type": "object", "required": list(_QUESTION_FIELDS), "additionalProperties": False,
            "properties": _QUESTION_FIELDS,
        }},
    }},
}


def _wire_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit and "\x00" not in value
            and len(value.encode("utf-8")) <= limit)


def _question_row(row):
    return (isinstance(row, dict) and row.keys() == _QUESTION_FIELDS.keys()
            and _wire_text(row["id"], 128) and _wire_text(row["prompt"], 8192)
            and type(row["free_text"]) is bool and isinstance(row["options"], list) and len(row["options"]) <= 64
            and all(_wire_text(option, 128) for option in row["options"])
            and len(set(row["options"])) == len(row["options"]) and (row["free_text"] or bool(row["options"])))


def question_arguments(args):
    if not isinstance(args, dict) or args.keys() != {"questions"}:
        return None
    rows = args["questions"]
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 32 or not all(map(_question_row, rows))
            or len({row["id"] for row in rows}) != len(rows)
            or len(json.dumps(args, ensure_ascii=False).encode()) > _MAX_MANAGED_BYTES):
        return None
    return rows


def reply_content(payload, key):
    text = json.dumps({**payload, "orc_action": key}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return [{"type": "inputText", "text": text}]


def write_frame(pipe, frame):
    raw = json.dumps(frame, ensure_ascii=True, allow_nan=False).encode("ascii") + b"\n"
    if len(raw) > _MAX_FRAME or pipe.write(raw) != len(raw):
        raise AppServerError("managed Codex frame could not be written in full")
    pipe.flush()


def _invalid_constant(value):
    raise AppServerError("non-JSON constant in managed Codex frame")


def read_frame(pipe):
    raw = pipe.readline(_MAX_FRAME + 1)
    if not raw:
        return None
    if len(raw) > _MAX_FRAME or not raw.endswith(b"\n"):
        raise AppServerError("truncated or oversized managed Codex frame")
    try:
        return _object(json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant))
    except (ValueError, RecursionError) as exc:
        raise AppServerConflict("malformed complete managed Codex frame") from exc


def _read_to_queue(source, events, name):
    try:
        while (frame := read_frame(source)) is not None:
            events.put((name, frame))
    except AppServerConflict:
        events.put((name, "contradiction"))
    except (OSError, ValueError):
        events.put((name, "invalid"))
    finally:
        events.put((name, None))


class ManagedAppServer(CodexAppServer):
    def send(self, method, params, *, request_id=None):
        envelope = {"method": method, "params": params}
        if request_id is not None:
            envelope["id"] = request_id
        write_frame(self.process.stdin, envelope)

    def events(self):
        for _ in range(65):
            event = read_frame(self.process.stdout)
            if event is None:
                return
            yield event
        raise AppServerError("excess managed Codex setup notices")


def _reply_error(rpc, request_id):
    write_frame(rpc.process.stdin, {"id": request_id, "error": {
        "code": -32601, "message": "Request unavailable in the managed ORC worker"}})


def _rpc_id(value):
    if type(value) not in {int, str}:
        raise AppServerError("invalid managed Codex request identity")
    return type(value), value


def plain_user_text(content):
    """Decode the one plain text block submitted by the managed bridge."""
    if not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict):
        return None
    block = content[0]
    if (block.keys() <= {"type", "text", "text_elements"} and block.get("type") == "text"
            and block.get("text_elements", []) == [] and isinstance(block.get("text"), str)):
        return block["text"]
    return None


@dataclass
class _QuestionCall:
    rpc_id: int | str
    args: dict
    closed: bool = False
    delivered: dict | None = None


@dataclass
class _SteerCall:
    sent: dict
    rpc_ok: bool = False
    item_ok: bool = False
    proved: bool = False


class _ManagedTurn(_Turn):
    def __init__(self, rpc, args, thread_id, turn_id, opening, *, confirm_overload=False):
        super().__init__(thread_id, turn_id, args.key, resumed=args.thread is not None)
        self.rpc, self.opening = rpc, opening
        self.questions, self.server_calls = {}, {}
        self.steers, self.steer_responses = {}, {}
        self.client_request_id = 3
        self.confirm_overload = confirm_overload
        self.deferred = [] if turn_id is None else None
        self.user_starts = {}
        self.overload = None
        self.server_eof = False

    def bind_response(self, result):
        super().bind_response(result)
        self.confirm_overload &= _empty_started_turn(result["turn"], self.turn_id)
        if self.overload is not None and not self.confirm_overload:
            raise AppServerConflict("managed Codex response cannot establish a confirmed overload")
        # Observe notices immediately, but release operator controls only after the RPC succeeds.
        for kind, fields in self.deferred:
            _emit(kind, **fields)
        self.deferred = None

    def _publish(self, kind, **fields):
        if self.deferred is None:
            _emit(kind, **fields)
        else:
            self.deferred.append((kind, fields))

    def server(self, frame):
        try:
            if self.overload is not None and (self.complete or "id" in frame or frame.get("method") != "turn/completed"):
                raise AppServerConflict("unexpected managed Codex frame after an overload")
            if "method" not in frame:
                return self.steer_response(frame)
            method = _identity(frame["method"])
            if frame.keys() & {"result", "error"}:
                raise AppServerConflict("managed Codex request or notification carries a response field")
            if "id" not in frame:
                return self.notice(method, _object(frame.get("params", {})))
            rpc_id = _rpc_id(frame["id"])
            params = _object(frame.get("params"))
        except AppServerConflict:
            raise
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise AppServerConflict("managed Codex received contradictory turn evidence") from exc
        # A failed refusal write is transport loss after a well-formed request.
        return self.question(method, rpc_id, params)

    def notice(self, method, row):
        if self.overload is not None:
            return self._failed_completion(row)
        if self.confirm_overload and method == "error":
            return self._overload_notice(row)
        self.observe(method, row)
        if self.confirm_overload:
            # Bind a start first, then check even cleanup notices that return early.
            self._check_overload_context(method, row)
        if method == "serverRequest/resolved":
            self._require_context(row, turn=False)
            call_id = self.server_calls.get(_rpc_id(row.get("requestId")))
            if call_id is not None:
                call = self.questions[call_id]
                call.closed = True
                if call.delivered is None:
                    self._publish("orc.question_closed", request_id=call_id, native_turn=self.turn_id)
            return
        if method == "turn/started":
            self._publish("orc.turn", native_turn=self.turn_id)
        elif method == "turn/completed":
            self._publish("orc.closed")

    def _check_overload_context(self, method, row):
        if row.get("threadId", self.thread_id) != self.thread_id or row.get("turnId", self.turn_id) != self.turn_id:
            self.confirm_overload = False
            return
        if method == "turn/started":
            self.confirm_overload = _empty_started_turn(_object(row.get("turn")), self.turn_id)
        elif method.startswith("turn/"):
            self.confirm_overload = (method in {"turn/diff/updated", "turn/plan/updated"}
                                     and row.get("threadId") == self.thread_id and row.get("turnId") == self.turn_id)

    def _overload_notice(self, row):
        self._require_context(row)
        error = _object(row.get("error"))
        message = error.get("message")
        if (not self.started or not self.user_seen or self.user_starts or self.final is not None or self.complete
                or row.get("willRetry") is not False or error.get("codexErrorInfo") != OVERLOAD_CODE
                or not _wire_text(message, _MAX_FRAME) or not message.strip()
                or error.get("misalignment") is not None
                or error.keys() - {"message", "codexErrorInfo", "additionalDetails", "misalignment"}
                or not isinstance(error.get("additionalDetails"), (str, type(None)))):
            raise AppServerConflict("managed Codex overload is not a settled turn error")
        self.overload = error

    def _failed_completion(self, row):
        self._require_context(row, turn="turnId" in row)
        turn = _object(row.get("turn"))
        if (not _fresh_turn_identity(turn, self.turn_id) or turn.get("status") != "failed"
                or turn.get("error") != self.overload or turn.get("items") != []
                or turn.get("itemsView") != "notLoaded"):
            raise AppServerConflict("managed Codex failed completion differs from the overload")
        self.complete = True

    def finish(self):
        if self.overload is None:
            return super().finish()
        if not self.complete or not self.server_eof:
            raise AppServerError("managed Codex overload lacks a drained failed completion")
        _emit("orc.failed", request_key=self.request_key, thread=self.thread_id,
              native_turn=self.turn_id, code=OVERLOAD_CODE)
        return OVERLOAD_EXIT

    def question(self, method, rpc_id, row):
        if rpc_id in self.server_calls or len(self.server_calls) >= 128:
            raise AppServerConflict("ambiguous or excessive managed Codex callbacks")
        self.server_calls[rpc_id] = None
        if not self._ordinary_question(method, row):
            _reply_error(self.rpc, rpc_id[1])
            return
        call_id = row["callId"]
        if call_id in self.questions or len(self.questions) >= 64:
            raise AppServerConflict("repeated or excessive managed Codex question")
        self.server_calls[rpc_id] = call_id
        self.questions[call_id] = _QuestionCall(rpc_id[1], row["arguments"])
        self._publish("orc.question", native_turn=self.turn_id, request_id=call_id, arguments=row["arguments"])

    def _ordinary_question(self, method, row):
        return (self.opening["questions"] is True and self.started and not self.complete and self.final is None
                and method == "item/tool/call" and row.get("threadId") == self.thread_id
                and row.get("turnId") == self.turn_id and row.get("tool") == QUESTION_TOOL["name"]
                and row.get("namespace") is None and row.get("supportedResultFormat") in (None, "structuredContent")
                and _wire_text(row.get("callId"), 128) and question_arguments(row.get("arguments")) is not None)

    def action(self, frame):
        if (set(frame) != {"native_turn", "key", "action", "request_id", "payload"}
                or frame["native_turn"] != self.turn_id or not self.started):
            raise AppServerConflict("managed input targets another native turn")
        _require_uuid(frame["key"])
        if self.final is not None or self.complete or self.overload is not None:
            self.proof(frame, "rejected")
        elif frame["action"] == "reply":
            self.reply(frame)
        elif frame["action"] == "steer":
            self.steer(frame)
        else:
            raise AppServerConflict("unknown managed Codex action")

    def reply(self, frame):
        call = self.questions.get(frame["request_id"])
        if call is None or call.closed:
            self.proof(frame, "rejected")
            return
        if call.delivered is not None:
            raise AppServerConflict("a managed Codex callback was already offered input")
        call.delivered = frame
        content = reply_content(frame["payload"], frame["key"])
        write_frame(self.rpc.process.stdin, {"id": call.rpc_id, "result": {"success": True, "contentItems": content}})

    def steer(self, frame):
        key = frame["key"]
        if key in self.steers or len(self.steers) >= 64 or not _wire_text(frame["payload"], 8192):
            raise AppServerConflict("invalid managed Codex steer")
        self.client_request_id += 1
        steer = self.steers[key] = _SteerCall(frame)
        self.steer_responses[self.client_request_id] = steer
        self.rpc.send("turn/steer", {
            "threadId": self.thread_id, "expectedTurnId": self.turn_id, "clientUserMessageId": key,
            "input": [{"type": "text", "text": frame["payload"]}],
        }, request_id=self.client_request_id)

    def steer_response(self, frame):
        kind, request_id = _rpc_id(frame["id"])
        steer = self.steer_responses.pop(request_id, None) if kind is int else None
        if steer is None or "error" in frame or "result" not in frame:
            raise AppServerConflict("managed Codex steer response was malformed or refused")
        if _object(frame["result"]).get("turnId") != self.turn_id:
            raise AppServerConflict("managed Codex steer acknowledged a different turn")
        steer.rpc_ok = True
        self._prove_steer(steer)

    def _item(self, method, item):
        kind = item.get("type")
        completed_user = method == "item/completed" and kind == "userMessage"
        if completed_user and self.user_seen:
            self._manage_user(item)
        else:
            if completed_user and plain_user_text(item.get("content")) != self.opening["prompt"]:
                raise AppServerConflict("managed Codex initial user text differs")
            super()._item(method, item)
        if self.confirm_overload and kind == "userMessage":
            self._track_overload_user_item(item, completed=completed_user)
        if method == "item/completed" and kind == "dynamicToolCall":
            self._tool_completed(item)

    def _user(self, method, item):
        # Managed steer starts use the existing overload checks and keyed completion proof.
        if method != "item/started" or not self.user_seen:
            self._check_user_key(method, item)

    def _track_overload_user_item(self, item, *, completed):
        key, item_id = item.get("clientId"), item["id"]
        if completed:
            started_id = self.user_starts.get(key)
            if started_id == item_id:
                del self.user_starts[key]
            elif started_id is not None:
                self.confirm_overload = False
            return
        if (not isinstance(key, str) or key in self.user_starts
                or item_id in self.item_ids or item_id in self.user_starts.values()):
            self.confirm_overload = False
            return
        steer = self.steers.get(key)
        if key == self.request_key and not self.user_seen:
            expected = self.opening["prompt"]
        else:
            expected = None if steer is None or steer.item_ok else steer.sent["payload"]
        if expected is None or plain_user_text(item.get("content")) != expected:
            self.confirm_overload = False
            return
        self.user_starts[key] = item_id

    def _manage_user(self, item):
        steer = self.steers.get(item.get("clientId"))
        item_id = _identity(item.get("id"))
        if (self.complete or self.final is not None or steer is None or steer.item_ok or item_id in self.item_ids
                or plain_user_text(item.get("content")) != steer.sent["payload"]):
            raise AppServerConflict("unbound managed Codex user message")
        self.item_ids.add(item_id)
        steer.item_ok = True
        self._prove_steer(steer)

    def _prove_steer(self, steer):
        if steer.rpc_ok and steer.item_ok and not steer.proved:
            self.proof(steer.sent, "acknowledged")
            steer.proved = True

    def _tool_completed(self, item):
        call = self.questions.get(item.get("id"))
        if call is None or call.delivered is None:
            if item.get("success") is True:
                raise AppServerConflict("unbound managed Codex dynamic tool result")
            return
        expected = call.delivered
        if (item.get("tool") != QUESTION_TOOL["name"] or item.get("namespace") is not None
                or question_arguments(item.get("arguments")) != call.args["questions"] or item.get("status") != "completed"
                or item.get("success") is not True
                or item.get("contentItems") != reply_content(expected["payload"], expected["key"])):
            raise AppServerConflict("managed Codex reply completion differs from its offered action")
        self.proof(expected, "acknowledged")

    def proof(self, frame, disposition):
        _emit("orc.delivery", **frame, thread=self.thread_id, disposition=disposition)

    def _record_usage(self, row):
        super()._record_usage(row)
        if row.get("turnId") == self.turn_id:
            _emit("orc.usage", usage={name: self.usage.get(key, 0 if key == "cacheWriteInputTokens" else None)
                                    for key, name in _USAGE_FIELDS.items()})


def _fresh_turn_identity(turn, turn_id):
    return (turn.get("id") == turn_id and turn.get("clientTurnId") is None
            and turn.get("rootTurnId", turn_id) == turn_id)


def _empty_started_turn(turn, turn_id):
    return (_fresh_turn_identity(turn, turn_id) and turn.get("status") == "inProgress"
            and turn.get("error") is None and turn.get("items") == []
            and turn.get("itemsView", "full") in ("full", "notLoaded", "summary"))


def _managed_start(rpc, args, thread_id, opening):
    rpc.send("turn/start", {"threadId": thread_id, "clientUserMessageId": args.key, "model": args.model,
                            "effort": args.effort, "environments": [],
                            "input": [{"type": "text", "text": opening["prompt"]}]}, request_id=3)
    turn = _ManagedTurn(rpc, args, thread_id, None, opening,
                        confirm_overload=opening["direct"] and args.thread is None)
    for event in rpc.events():
        if type(event.get("id")) is int and event["id"] == 3 and "method" not in event:
            if "error" in event:
                raise AppServerConflict("managed Codex turn start was refused")
            turn.bind_response(_object(event.get("result")))
            return turn
        turn.server(event)
    raise AppServerError("managed Codex turn response is missing")


def _managed_turn(rpc, args, thread_id):
    _emit("thread.started", thread_id=thread_id)
    parent_input = sys.stdin.buffer.raw
    opening = read_frame(parent_input)
    if (opening is None or set(opening) != {"prompt", "questions", "direct"}
            or type(opening["questions"]) is not bool or type(opening["direct"]) is not bool):
        raise AppServerError("managed Codex launch lacks its checked prompt")
    _string(opening["prompt"])
    turn = _managed_start(rpc, args, thread_id, opening)
    events = Queue(maxsize=64)
    for name, source in (("server", rpc.process.stdout), ("parent", parent_input)):
        Thread(target=_read_to_queue, args=(source, events, name), daemon=True).start()
    try:
        if turn.complete:
            rpc.process.stdin.close()
        _managed_dispatch(turn, events)
    finally:
        _emit("orc.closed")
    return turn


def _managed_dispatch(turn, events):
    while True:
        source, event = events.get()
        if event == "contradiction":
            raise AppServerConflict("malformed complete managed Codex transport frame")
        if event == "invalid":
            raise AppServerError("truncated managed Codex transport frame")
        if source == "server":
            if event is None:
                turn.server_eof = True
                return
            turn.server(event)
            if turn.complete and not turn.rpc.process.stdin.closed:
                turn.rpc.process.stdin.close()
        elif event is None:
            return
        elif not turn.complete:
            turn.action(event)


def _run(args):
    command = [args.codex, "app-server", "--forced-login-method", "chatgpt", "--listen", "stdio://"]
    if args.disable_probe_features or args.managed:
        for feature in ("apps", "plugins", "multi_agent", "multi_agent_v2", "shell_tool", "unified_exec", "memories", "shell_snapshot"):
            command.extend(["--disable", feature])
        command.extend(["-c", 'web_search="disabled"'])
        if not args.managed:
            command.extend(["-c", "mcp_servers={}"])
    if args.managed:
        if args.sandbox != "read-only":
            raise AppServerError("managed Codex requires the read-only sandbox")
        command.extend(["--disable", "hooks", "-c", "model_reasoning_effort=" + json.dumps(args.effort)])
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0 if args.managed else -1) as process:
        thread_id = None
        try:
            rpc = (ManagedAppServer if args.managed else CodexAppServer)(process)
            thread_id = _open_thread(rpc, args)
            turn = (_managed_turn if args.managed and not args.checker else _turn)(rpc, args, thread_id)
            if process.wait() != 0:
                raise AppServerError("Codex app-server exited unsuccessfully")
            return turn.finish() or 0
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
    parser.add_argument("--managed", action="store_true")
    parser.add_argument("--checker")
    parser.add_argument("--skill-digest")
    try:
        args = parser.parse_args()
        if bool(args.checker) != bool(args.skill_digest) or (args.checker and not args.managed):
            raise AppServerError("checker requires a managed profile and pinned resource")
        return _run(args)
    except AppServerConflict:
        return 1
    except (KeyError, OSError, TypeError, ValueError, RecursionError) as exc:
        # Do not echo RPC errors, arguments or payloads to logs.
        message = str(exc) if isinstance(exc, AppServerError) else "Codex app-server protocol or I/O failed"
        _emit("turn.failed", error={"message": message})
        return 1


if __name__ == "__main__":
    sys.exit(main())
