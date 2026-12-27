"""Pi 0.84.2 JSON/RPC stdout: terminal messages own text; agent_settled owns finality."""
from __future__ import annotations

import copy
import json
import re
import threading
from typing import Any, Callable

from ..session_transport import (
    SessionIdentitySnapshot, _freeze_snapshot_error, provider_error_notice,
    tool_failed_notice, tool_started_notice,
)

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _nonfinite(_value):
    raise ValueError("nonfinite JSON number")


def parse_pi_event(raw: bytes) -> dict:
    """Strict protocol JSON, shared by the transport and usage reader."""
    event = json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=_object, parse_constant=_nonfinite)
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise ValueError("Pi event must be an object with a string type")
    return event


def stdout_before_turn(raw: bytes | None, session_id: str | None) -> bool:
    """Only a retained empty stream or the exact print-mode header proves no wire advance."""
    if raw is None:
        return False
    if not raw:
        return True
    if not raw.endswith(b"\n") or raw.count(b"\n") != 1:
        return False
    try:
        event = parse_pi_event(raw)
    except (ValueError, RecursionError):
        return False
    return (event["type"] == "session" and isinstance(session_id, str) and event.get("id") == session_id
            and type(event.get("version")) is int and event["version"] == 3)


def frame_rpc_prompt(text: str, command_id: str) -> bytes:
    """Read identity before each distinct prompt; follow-ups queue behind the active turn."""
    return (json.dumps({"id": command_id + "/state", "type": "get_state"}) + "\n" +
            json.dumps({"id": command_id, "type": "prompt", "message": text,
                        "streamingBehavior": "followUp"}) + "\n").encode("utf-8")


class PiJsonAccumulator:
    """Validate one Pi JSON/RPC launch, including all queued RPC cycles."""

    def __init__(self, *, assistant_text_callback: Callable[[str], None] | None = None,
                 tool_activity_callback: Callable[[str], None] | None = None,
                 on_progress: Callable[[str, str], None] | None = None,
                 expected_session_id: str | None = None,
                 acknowledgment_callback: Callable[[tuple[str, ...] | None], None] | None = None) -> None:
        self._on_progress = on_progress
        self._expected_session_id = expected_session_id
        self._callbacks = {"text": assistant_text_callback, "activity": tool_activity_callback,
                           "acknowledgment": acknowledgment_callback}
        self._rpc = False
        self._responses: set[str] = set()
        self._accepted: list[str] = []
        self._consumed = 0
        self._buffer = bytearray()
        self._session_ids: set[str] = set()
        self._text_parts: list[str] = []
        self._tools: dict[str, str] = {}
        self._pending_tool_calls: set[str] = set()
        self._terminal_seen = False
        self._agent_started = False
        self._message_role: str | None = None
        self._last_stop: str | None = None
        self._turns_completed = 0
        self._settled_turns = 0
        self._event_count = 0
        self._invalid: dict | None = None
        self._finalized = False
        self._lock = threading.RLock()

    @property
    def event_count(self) -> int:
        with self._lock:
            return self._event_count

    @property
    def normalized_stdout(self) -> str:
        with self._lock:
            return "".join(self._text_parts)

    def feed(self, chunk: bytes) -> None:
        if not isinstance(chunk, bytes):
            raise TypeError("session transport chunks must be bytes")
        events = []
        with self._lock:
            if self._finalized:
                raise RuntimeError("session transport accumulator is finalized")
            if self._invalid is not None:
                return
            self._buffer.extend(chunk)
            while self._invalid is None and b"\n" in self._buffer:
                offset = self._buffer.index(b"\n")
                raw = bytes(self._buffer[:offset])
                del self._buffer[:offset + 1]
                events.extend(self._consume(raw))
        self._emit(events)

    def snapshot(self) -> SessionIdentitySnapshot:
        with self._lock:
            ids = tuple(sorted(self._session_ids))
            return SessionIdentitySnapshot(
                "invalid" if self._invalid else "unique" if ids else "missing", ids,
                self._terminal_seen, _freeze_snapshot_error(self._invalid) if self._invalid else None)

    def finalize(self, *, expected_session_id: str | None, require_terminal: bool):
        events = []
        with self._lock:
            if not self._finalized:
                self._finalized = True
                tail = bytes(self._buffer)
                self._buffer.clear()
                if self._invalid is None and tail.strip():
                    events.extend(self._consume(tail))
        self._emit(events)
        with self._lock:
            if self._invalid:
                return None, copy.deepcopy(self._invalid)
            if not self._session_ids:
                return None, self._error("Session transport did not expose a session_id")
            session_id = next(iter(self._session_ids))
            if expected_session_id is not None and expected_session_id != session_id:
                return None, self._error("Session transport did not match the requested session_id")
            if require_terminal and not self._terminal_seen:
                return None, self._error("Pi transport is missing agent_settled")
            if self._terminal_seen and self._last_stop != "stop":
                return None, self._error("Pi transport reported an unsuccessful final assistant message")
            return {"session_id": session_id, "normalized_stdout": self.normalized_stdout,
                    "last_assistant_text": self._text_parts[-1] if self._text_parts else "",
                    "event_count": self._event_count, "turns_completed": self._turns_completed}, None

    def _consume(self, raw: bytes) -> list[tuple[str, Any]]:
        if not raw.strip():
            return []
        self._event_count += 1
        try:
            event = parse_pi_event(raw)
            return self._event(event)
        except (ValueError, RecursionError) as exc:
            self._invalid = self._error(str(exc))
            return [("acknowledgment", None)]

    def _event(self, event: dict) -> list[tuple[str, Any]]:
        kind = event["type"]
        if kind == "response":
            return self._response(event)
        if self._terminal_seen and not self._rpc:
            raise ValueError("Pi transport contains data after agent_settled")
        if kind == "session":
            self._header(event)
            return []
        if not self._session_ids:
            raise ValueError("Pi transport event precedes its session header")
        handlers = {
            "agent_start": self._start_agent, "agent_end": self._end_agent,
            "agent_settled": self._settled, "message_start": self._start_message,
            "message_end": self._end_message, "tool_execution_start": self._tool_event,
            "tool_execution_end": self._tool_event,
        }
        handler = handlers.get(kind)
        return (handler(event) or []) if handler else []

    def _response(self, event: dict) -> list[tuple[str, Any]]:
        command, cid = event.get("command"), event.get("id")
        if not isinstance(cid, str) or not cid or cid in self._responses:
            raise ValueError("Pi RPC response identity is missing or duplicated")
        self._responses.add(cid)
        if event.get("success") is not True:
            raise ValueError("Pi RPC command was refused")
        if command == "get_state":
            data = event.get("data")
            sid = data.get("sessionId") if isinstance(data, dict) else None
            if not isinstance(sid, str) or not _UUID.fullmatch(sid):
                raise ValueError("Pi RPC state has an invalid session identity")
            if self._session_ids and (not self._rpc or sid not in self._session_ids):
                raise ValueError("Pi RPC state changed its session identity")
            self._rpc = True
            self._session_ids.add(sid)
        elif command == "prompt" and self._rpc:
            if cid + "/state" not in self._responses:
                raise ValueError("Pi RPC prompt has no matching state response")
            self._accepted.append(cid)
            self._terminal_seen = False
        else:
            raise ValueError("Pi RPC response has an unexpected command")
        return []

    def _header(self, event: dict) -> None:
        sid = event.get("id")
        if self._session_ids or self._event_count != 1:
            raise ValueError("Pi transport repeats or changes its session header")
        if type(event.get("version")) is not int or event["version"] != 3 or not isinstance(sid, str) or not _UUID.fullmatch(sid):
            raise ValueError("Pi transport has an invalid version-3 session header")
        self._session_ids.add(sid)

    def _start_agent(self, _event: dict) -> None:
        if self._agent_started or self._message_role is not None:
            raise ValueError("Pi transport repeats an active agent start")
        self._agent_started = True
        self._terminal_seen = False

    def _end_agent(self, _event: dict) -> None:
        if not self._agent_started or self._message_role is not None:
            raise ValueError("Pi transport agent_end has no matching completed agent")
        self._agent_started = False

    def _settled(self, _event: dict) -> list[tuple[str, Any]]:
        if self._agent_started or self._message_role is not None or self._tools or self._pending_tool_calls or self._turns_completed == self._settled_turns:
            raise ValueError("Pi transport settled with unfinished work")
        self._settled_turns = self._turns_completed
        if self._rpc:
            if not self._consumed or self._consumed > len(self._accepted):
                raise ValueError("Pi RPC settlement has unmatched prompt consumption")
            self._terminal_seen = self._consumed == len(self._accepted)
            return [("acknowledgment", tuple(self._accepted[:self._consumed]))]
        self._terminal_seen = True
        return []

    def _start_message(self, event: dict) -> None:
        message = event.get("message")
        role = message.get("role") if isinstance(message, dict) else None
        if not self._agent_started or self._message_role is not None or not isinstance(role, str):
            raise ValueError("Pi transport message_start is out of order")
        self._message_role = role

    def _end_message(self, event: dict) -> list[tuple[str, Any]]:
        message = event.get("message")
        if not isinstance(message, dict) or self._message_role is None or message.get("role") != self._message_role:
            raise ValueError("Pi transport message_end has no matching start")
        self._message_role = None
        if message["role"] != "assistant":
            if self._rpc and message["role"] == "user":
                self._consumed += 1
            if message["role"] == "toolResult":
                sid = message.get("toolCallId")
                if not isinstance(sid, str) or not sid:
                    raise ValueError("Pi tool result identity is malformed")
                self._pending_tool_calls.discard(sid)
            return []
        content = message.get("content")
        if not isinstance(content, list) or not isinstance(message.get("stopReason"), str):
            raise ValueError("Pi assistant completion is malformed")
        text = self._assistant_content(content)
        self._text_parts.append(text)
        self._last_stop = message["stopReason"]
        self._turns_completed += 1
        notice = provider_error_notice(message.get("errorMessage")) if self._last_stop in {"error", "aborted"} else None
        return [("text", text), ("progress", text)] + ([("activity", notice)] if notice else [])

    def _assistant_content(self, content: list) -> str:
        parts = []
        for block in content:
            if not isinstance(block, dict):
                raise ValueError("Pi assistant content block is malformed")
            if block.get("type") == "toolCall":
                sid = block.get("id")
                if not isinstance(sid, str) or not sid or sid in self._pending_tool_calls:
                    raise ValueError("Pi assistant tool call identity is malformed or duplicated")
                self._pending_tool_calls.add(sid)
            if block.get("type") == "text":
                if not isinstance(block.get("text"), str):
                    raise ValueError("Pi assistant text is malformed")
                block["text"].encode("utf-8", errors="strict")
                parts.append(block["text"])
        return "".join(parts)

    def _tool_event(self, event: dict) -> list[tuple[str, Any]]:
        if not self._agent_started:
            raise ValueError("Pi tool execution precedes agent_start")
        sid, name = event.get("toolCallId"), event.get("toolName")
        if not isinstance(sid, str) or not sid or not isinstance(name, str) or not name:
            raise ValueError("Pi tool event is malformed")
        if event["type"] == "tool_execution_start":
            if sid in self._tools:
                raise ValueError("Pi tool start is duplicated")
            self._tools[sid] = name
            return [("activity", tool_started_notice(name[:64], None)), ("tool", name[:64])]
        if self._tools.pop(sid, None) != name or type(event.get("isError")) is not bool:
            raise ValueError("Pi tool end has no matching start or status")
        return [("activity", tool_failed_notice(name[:64]))] if event["isError"] else []

    def _emit(self, events: list[tuple[str, Any]]) -> None:
        for kind, value in events:
            if kind in {"progress", "tool"}:
                if self._on_progress is not None and value and self.snapshot().assistant_text_is_eligible(
                    expected_session_id=self._expected_session_id,
                ):
                    self._on_progress(kind, value)
                continue
            callback = self._callbacks[kind]
            if callback is not None and (kind == "acknowledgment" or value):
                try:
                    callback(value)
                except Exception:
                    pass  # Display is best-effort; parsing remains authoritative.

    def _error(self, message: str) -> dict[str, Any]:
        return {"type": "provider_session_transport_error", "message": message,
                "context": {"events": self._event_count}}
