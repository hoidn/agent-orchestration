"""Incremental codec for `claude -p --output-format stream-json --verbose` stdout.

Binds one `session_id` (from `system/init` and later events), the assistant text
(from `assistant` events) and completion (from the terminal `result` event).
Stdout itself is never altered; this codec only observes it.

For a call whose input is a stream (`--input-format stream-json`, design dashboard_chat I2 and I3),
`frame_user_line` frames one input line, and the optional `acknowledgment_callback` receives each
`result` event's `user_message_uuids` (a tuple, empty without them), or None, once, when the stream
becomes unreadable (I5). A user line the CLI re-emits (`isReplay`) is neither text nor a tool notice.
"""

from __future__ import annotations

import copy
import json
import threading
from typing import Any, Callable, Mapping

from .session_transport import (
    _TRANSPORT_ERROR_TYPE,
    SessionIdentitySnapshot,
    _freeze_snapshot_error,
    provider_error_notice,
    tool_failed_notice,
    tool_started_notice,
)

_TERMINAL_TYPE = "result"


def frame_user_line(text: str, uuid: str) -> bytes:
    """One input line carrying `text` as a user message with its own `uuid`: one JSON object and a newline,
    whatever `text` holds (the shape G1a captured)."""
    line = {"type": "user", "message": {"role": "user", "content": text}, "parent_tool_use_id": None, "uuid": uuid}
    return (json.dumps(line) + "\n").encode("utf-8")


def _acknowledged(result: Mapping[str, Any]) -> tuple[str, ...]:
    uuids = result.get("user_message_uuids")
    return tuple(uuid for uuid in uuids if isinstance(uuid, str)) if isinstance(uuids, list) else ()


def _assistant_text(event: Mapping[str, Any]) -> str:
    """Join the text blocks of one `assistant` event ('' for any other shape)."""
    message = event.get("message")
    content = message.get("content") if isinstance(message, Mapping) else None
    if not isinstance(content, list):
        return ""
    return "".join(
        block["text"]
        for block in content
        if isinstance(block, Mapping)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    )


class ClaudeStreamJsonAccumulator:
    """Implements `SessionTransportAccumulator` for Claude stream-json stdout."""

    def __init__(
        self,
        *,
        assistant_text_callback: Callable[[str], None] | None = None,
        tool_activity_callback: Callable[[str], None] | None = None,
        acknowledgment_callback: Callable[[tuple[str, ...] | None], None] | None = None,
    ) -> None:
        self._callback = assistant_text_callback
        self._tool_activity_callback = tool_activity_callback
        self._acknowledgment_callback = acknowledgment_callback
        self._buffer = bytearray()
        self._session_ids: set[str] = set()
        self._text_parts: list[str] = []
        self._tool_uses: dict[str, str] = {}
        self._terminal: dict[str, Any] | None = None
        self._slash_commands: set[str] | None = None
        self._work_after_result = False
        self._event_count = 0
        self._line_number = 0
        self._invalid: dict[str, Any] | None = None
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

    @property
    def last_assistant_text(self) -> str | None:
        with self._lock:
            terminal = self._terminal or {}
            subtype = terminal.get("subtype")
            result = terminal.get("result")
            success = subtype == "success" or (subtype is None and terminal.get("is_error") is False)
            if self._work_after_result or not success:
                return None
            return result if isinstance(result, str) else None

    def supports_slash_command(self, command: str) -> bool:
        with self._lock:
            return self._slash_commands is None or command.removeprefix("/") in self._slash_commands

    def feed(self, chunk: bytes) -> None:
        if not isinstance(chunk, bytes):
            raise TypeError("session transport chunks must be bytes")
        emitted: list[tuple[str, Any]] = []
        with self._lock:
            if self._finalized:
                raise RuntimeError("session transport accumulator is finalized")
            if self._invalid is not None or not chunk:
                return
            self._buffer.extend(chunk)
            while self._invalid is None:
                offset = self._buffer.find(b"\n")
                if offset < 0:
                    break
                line = bytes(self._buffer[:offset])
                del self._buffer[: offset + 1]
                _text, events = self._consume(line)
                emitted.extend(events)
        self._emit_events(emitted)

    def snapshot(self) -> SessionIdentitySnapshot:
        with self._lock:
            ids = tuple(sorted(self._session_ids))
            terminal_seen = self._terminal is not None
            error = self._invalid or (self._conflict_error() if len(ids) > 1 else None)
            if error is not None:
                status = "invalid" if self._invalid is not None else "ambiguous"
                return SessionIdentitySnapshot(
                    status, ids, terminal_seen, _freeze_snapshot_error(error)
                )
            return SessionIdentitySnapshot(
                "unique" if ids else "missing", ids, terminal_seen, None
            )

    def finalize(
        self,
        *,
        expected_session_id: str | None,
        require_terminal: bool,
    ) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]:
        """Parse the EOF tail and return normalized metadata or an error."""
        emitted: list[tuple[str, Any]] = []
        with self._lock:
            if not self._finalized:
                self._finalized = True
                tail = bytes(self._buffer)
                self._buffer.clear()
                if self._invalid is None and tail.strip():
                    _text, events = self._consume(tail)
                    emitted.extend(events)
        self._emit_events(emitted)
        with self._lock:
            return self._settle(expected_session_id, require_terminal)

    def _settle(
        self, expected_session_id: str | None, require_terminal: bool
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if self._invalid is not None:
            return None, copy.deepcopy(self._invalid)
        if len(self._session_ids) > 1:
            return None, self._conflict_error()
        if require_terminal and self._terminal is None:
            return None, self._error(
                "Session transport is missing a terminal result event",
                {"events": self._event_count},
            )
        if not self._session_ids:
            return None, self._error(
                "Session transport did not expose a session_id",
                {"events": self._event_count},
            )
        (session_id,) = self._session_ids
        if expected_session_id is not None and session_id != expected_session_id:
            return None, self._error(
                "Session transport did not match the requested session_id",
                {
                    "expected_session_id": expected_session_id,
                    "observed_session_id": session_id,
                },
            )
        terminal = self._terminal or {}
        return {
            "session_id": session_id,
            "normalized_stdout": "".join(self._text_parts),
            "event_count": self._event_count,
            "result_subtype": terminal.get("subtype"),
            "is_error": bool(terminal.get("is_error", False)),
        }, None

    def _consume(self, raw: bytes) -> tuple[str, list[tuple[str, Any]]]:
        """Parse one line; return normalized text and ordered display callbacks."""
        if not raw.strip():
            return "", []
        self._line_number += 1
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            self._invalid = self._error(
                "Session transport is not valid stream-json",
                {"line": self._line_number, "error": str(exc)},
            )
            return "", [("acknowledgment", None)]
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            self._invalid = self._error(
                "Session transport event must be a JSON object with a string type",
                {"line": self._line_number},
            )
            return "", [("acknowledgment", None)]
        self._event_count += 1
        session_id = event.get("session_id")
        if isinstance(session_id, str) and session_id:
            self._session_ids.add(session_id)
        kind = event["type"]
        if self._terminal is not None and kind in ("assistant", "user", "stream_event", "tool_progress", _TERMINAL_TYPE):
            self._work_after_result = True
        if kind == "system" and event.get("subtype") == "init":
            commands = event.get("slash_commands")
            if self._slash_commands is None and isinstance(commands, list):
                self._slash_commands = {command for command in commands if isinstance(command, str)}
        if kind == _TERMINAL_TYPE:
            self._terminal = event
            self._tool_uses.clear()
            return "", [*_failure_events(event), ("acknowledgment", _acknowledged(event))]
        text = _assistant_text(event) if kind == "assistant" else ""
        if text:
            self._text_parts.append(text)
        return text, self._stream_events(event, text)

    def _stream_events(
        self, event: Mapping[str, Any], text: str
    ) -> list[tuple[str, str]]:
        events: list[tuple[str, str]] = []
        message = event.get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if not isinstance(content, list):
            return [("text", text)] if text else []
        if event.get("type") == "assistant":
            text_parts: list[str] = []

            def flush_text() -> None:
                if text_parts:
                    events.append(("text", "".join(text_parts)))
                    text_parts.clear()

            for block in content:
                if not isinstance(block, Mapping):
                    continue
                if block.get("type") == "text" and isinstance(block.get("text"), str):
                    text_parts.append(block["text"])
                    continue
                if block.get("type") != "tool_use":
                    continue
                flush_text()
                tool_id, name = block.get("id"), block.get("name")
                if (
                    isinstance(tool_id, str)
                    and tool_id
                    and len(tool_id) <= 256
                    and isinstance(name, str)
                    and name
                    and tool_id not in self._tool_uses
                ):
                    label = name[:64]
                    self._tool_uses[tool_id] = label
                    events.append(("activity", tool_started_notice(label, block.get("input"))))
            flush_text()
            return events
        if event.get("type") == "user":
            for block in content:
                if not isinstance(block, Mapping) or block.get("type") != "tool_result":
                    continue
                tool_id = block.get("tool_use_id")
                if not isinstance(tool_id, str):
                    continue
                is_error = block.get("is_error")
                if "is_error" in block and not isinstance(is_error, bool):
                    continue
                name = self._tool_uses.pop(tool_id, None)
                if name is not None and is_error is True:
                    events.append(("activity", tool_failed_notice(name)))
        if text and not any(kind == "text" for kind, _ in events):
            events.append(("text", text))
        return events

    def _emit_events(self, events: list[tuple[str, Any]]) -> None:
        callbacks = {"text": self._callback, "activity": self._tool_activity_callback,
                     "acknowledgment": self._acknowledgment_callback}
        for kind, text in events:
            callback = callbacks[kind]
            if callback is None or (kind != "acknowledgment" and not text):
                continue
            try:
                callback(text)
            except Exception:
                # Streaming display is best-effort; parse state remains authoritative.
                pass

    def _conflict_error(self) -> dict[str, Any]:
        return self._error(
            "Session transport exposed conflicting session identifiers",
            {"session_ids": sorted(self._session_ids)},
        )

    @staticmethod
    def _error(message: str, context: Mapping[str, Any]) -> dict[str, Any]:
        return {"type": _TRANSPORT_ERROR_TYPE, "message": message, "context": dict(context)}


def _failure_events(result: Mapping[str, Any]) -> list[tuple[str, str]]:
    """A `result` event with `is_error` true: one notice with its `result` text, else its `subtype`."""
    text = result.get("result")
    notice = provider_error_notice(text if isinstance(text, str) and text.strip() else result.get("subtype"))
    return [("activity", notice)] if result.get("is_error") is True and notice else []


__all__ = ["ClaudeStreamJsonAccumulator", "frame_user_line"]
