"""Incremental codec for `agy --output-format stream-json` stdout.

One JSON object per line, keyed by `event` (`init`, `step_update`, `result`). Binds one conversation id
(every non-empty `conversation_id`: top level, in `step_update`, in `result`), the assistant text (the
`text_delta` strings of `agent_response` steps) and completion (the `result` line, whose `status` is the
`result_subtype`; any status but `SUCCESS` is an error). Stdout itself is never altered; this codec only
observes it.

For a call whose input is a stream (`--input-format stream-json`, design dashboard_chat I1 to I3),
`frame_input_line` frames one input line, which carries no id. Each input line runs a turn of its own, which
begins with a `user_input` step; the optional `acknowledgment_callback` receives at each `result` line the
ordinals `("1", ..., "k")` of the `k` `user_input` steps seen so far (the first `k` lines written have been taken
up; a turn the CLI started by itself adds none), or None, once, when the stream becomes unreadable (I5).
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
    tool_started_notice,
)

_TERMINAL_EVENT = "result"


def frame_input_line(text: str, _line_id: str) -> bytes:
    """One input line carrying `text` as a user message: one JSON object and a newline, whatever `text` holds (the
    shape gate G2 captured). The line has no id; `_line_id` is ignored."""
    return (json.dumps({"event": "user", "message": {"content": text}}) + "\n").encode("utf-8")


class AgyStreamJsonAccumulator:
    """Implements `SessionTransportAccumulator` for `agy` stream-json stdout."""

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
        self._tool_states: dict[int, str] = {}
        self._user_inputs: set[Any] = set()       # the step indices of `user_input` steps
        self._terminal: dict[str, Any] | None = None
        self._output_after_result = False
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
            if self._output_after_result or terminal.get("status") != "SUCCESS":
                return None
            if "response" in terminal:
                response = terminal["response"]
                return response if isinstance(response, str) else None
            return self.normalized_stdout if self._text_parts else None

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
                emitted.extend(self._consume(line))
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
                    emitted.extend(self._consume(tail))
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
        status = (self._terminal or {}).get("status")
        return {
            "session_id": session_id,
            "normalized_stdout": "".join(self._text_parts),
            "event_count": self._event_count,
            "result_subtype": status,
            "is_error": self._terminal is not None and status != "SUCCESS",
        }, None

    def _consume(self, raw: bytes) -> list[tuple[str, Any]]:
        """Parse one line; return its ordered callbacks."""
        if not raw.strip():
            return []
        self._line_number += 1
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            self._invalid = self._error(
                "Session transport is not valid stream-json",
                {"line": self._line_number, "error": str(exc)},
            )
            return [("acknowledgment", None)]
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            self._invalid = self._error(
                "Session transport event must be a JSON object with a string event",
                {"line": self._line_number},
            )
            return [("acknowledgment", None)]
        self._event_count += 1
        payload = event.get(event["event"])
        payload = payload if isinstance(payload, dict) else {}
        for candidate in (event.get("conversation_id"), payload.get("conversation_id")):
            if isinstance(candidate, str) and candidate:
                self._session_ids.add(candidate)
        if event["event"] == _TERMINAL_EVENT:
            self._output_after_result |= self._terminal is not None
            self._terminal = payload
            taken = tuple(str(ordinal) for ordinal in range(1, len(self._user_inputs) + 1))
            return [*_failure_events(payload), ("acknowledgment", taken)]
        if event["event"] != "step_update":
            return []
        self._note_user_input(payload)
        return self._step_events(payload)

    def _note_user_input(self, step: Mapping[str, Any]) -> None:
        """Count a `user_input` step once per step index: a turn the CLI began on an input line."""
        if step.get("step_type") == "user_input":
            self._user_inputs.add(step.get("step_index", len(self._user_inputs)))

    def _step_events(self, step: Mapping[str, Any]) -> list[tuple[str, str]]:
        kind = step.get("step_type")
        if kind == "agent_response":
            self._output_after_result |= self._terminal is not None
            text = step.get("text_delta")
            if isinstance(text, str):
                self._text_parts.append(text)
                return [("text", text)] if text else []
            return []
        index, name, state = step.get("step_index"), step.get("tool_name"), step.get("state")
        if kind != "tool" or type(index) is not int or not isinstance(name, str) or not name:
            return []
        label = {"ACTIVE": "started", "DONE": "completed"}.get(state)
        if label is None or self._tool_states.get(index) in (state, "DONE"):
            return []
        self._tool_states[index] = state
        if state == "DONE":
            return []
        info = step.get("tool_info")
        return [("activity", tool_started_notice(name[:64], info.get("parameters") if isinstance(info, Mapping) else None))]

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
    """A `result` whose `status` is not `SUCCESS`: one notice with its `error` text (none without one)."""
    notice = provider_error_notice(result.get("error")) if result.get("status") != "SUCCESS" else None
    return [("activity", notice)] if notice else []


__all__ = ["AgyStreamJsonAccumulator", "frame_input_line"]
