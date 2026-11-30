"""Operator messages (design dashboard_chat O1 to O6): one file per message in an open-input attempt's `messages/`.

| File | Written by |
| --- | --- |
| `NNNN.json` | a sender (`send`), a process that is not the run's writer: atomically and exclusively, `0001` to `0100` |
| `NNNN.outcome.json` | the run's own process (`record_outcome`), exclusively: `offered` or `offer_failed` and its reason |
| `closed` | the run's own process (`create_closed`), exclusively and empty: the attempt accepts no more messages |

Everything read from `messages/` is untrusted, since the call's own agent can write there: a reader takes only regular
files (a symlink is never followed, in any component below the run root) whose name has one of the shapes above, of
at most 64 KiB, UTF-8 JSON of the schema, a text of at most 8,000 bytes without NUL. Any other entry is not a message.
"""

from __future__ import annotations

import errno
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.workflow.workspace_files import WorkspaceFiles

SCHEMA = "operator_message.v1"
TEXT_LIMIT = 8000           # bytes of UTF-8 text (O3)
BY_LIMIT = 200              # bytes of the sender's name
MESSAGE_LIMIT = 100         # messages per attempt (O3)
VIAS = ("cli", "dashboard")
REASONS = ("input_closed", "stream_unreadable", "write_failed", "call_ended")
_FILE_LIMIT = 64 * 1024
_OUTCOME_LIMIT = 4096
_MESSAGE = re.compile(r"(\d{4})\.json")


class MessageRefused(ValueError):
    """A sender's refusal: `code` is one of `message_invalid`, `too_many_messages`, `input_closed` and the codes of
    `addressed_row`."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def open_messages(run_root: Path, attempt: Path) -> WorkspaceFiles | None:
    """The `messages/` of the attempt directory `attempt` (relative to `run_root`), opened without following a
    symlink below the run root; None when there is none, or it is not a directory."""
    run = WorkspaceFiles(run_root)
    try:
        return run.subroot(Path(attempt) / "messages")
    except OSError as exc:
        if exc.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
            return None
        raise
    finally:
        run.close()


def _present(messages: WorkspaceFiles, name: str) -> bool:
    try:
        os.stat(name, dir_fd=messages.root_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def is_closed(messages: WorkspaceFiles) -> bool:
    """Whether `closed` exists (any entry of that name counts)."""
    return _present(messages, "closed")


def create_closed(messages: WorkspaceFiles) -> None:
    """`closed`, created exclusively; one that exists already is kept."""
    try:
        messages.create("closed", b"", exclusive=True)
    except FileExistsError:
        pass


def numbers(messages: WorkspaceFiles) -> list[int]:
    """The numbers of the entries named like a message file, `0001` to `0100`, in order (not yet read)."""
    found = (_MESSAGE.fullmatch(name) for name in os.listdir(messages.root_fd))
    return sorted(number for match in found if match and 1 <= (number := int(match[1])) <= MESSAGE_LIMIT)


def _valid_text(value: Any, limit: int) -> bool:
    if not isinstance(value, str) or "\0" in value:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:      # a lone surrogate
        return False


def send(messages: WorkspaceFiles, text: str, *, by: str, via: str) -> int:
    """Create the message file of `text` under the next free number and return the number (O2, O3). Refuses
    (`MessageRefused`) a text or name over its limit, not UTF-8 or holding NUL (`message_invalid`), a 101st
    message (`too_many_messages`) and an attempt whose `closed` exists (`input_closed`); a refusal writes nothing."""
    if not _valid_text(text, TEXT_LIMIT):
        raise MessageRefused("message_invalid", f"the text must be UTF-8 without NUL, at most {TEXT_LIMIT} bytes")
    if not _valid_text(by, BY_LIMIT) or via not in VIAS:
        raise MessageRefused("message_invalid", f"the sender's name must be UTF-8 without NUL, at most {BY_LIMIT} bytes")
    if is_closed(messages):
        raise MessageRefused("input_closed", "the call's input has closed; it accepts no more messages")
    body = json.dumps({"schema_version": SCHEMA, "text": text, "by": by, "via": via, "sent_at": _now()},
                      ensure_ascii=False).encode("utf-8") + b"\n"
    number = max(numbers(messages), default=0) + 1
    while number <= MESSAGE_LIMIT:
        try:
            messages.publish_new(f"{number:04d}.json", body)
            return number
        except FileExistsError:     # another sender took the number first
            number += 1
    raise MessageRefused("too_many_messages", f"the attempt has {MESSAGE_LIMIT} messages, its limit")


def read_message(messages: WorkspaceFiles, number: int) -> dict[str, Any] | None:
    """The message file `number` as `{"text", "by", "via", "sent_at"}`; None when it is not one a reader accepts."""
    try:
        value = json.loads(messages.read(f"{number:04d}.json", max_bytes=_FILE_LIMIT).decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not (isinstance(value, dict) and value.get("schema_version") == SCHEMA and value.get("via") in VIAS
            and _valid_text(value.get("text"), TEXT_LIMIT) and _valid_text(value.get("by"), BY_LIMIT)):
        return None
    sent_at = value.get("sent_at")
    return {"text": value["text"], "by": value["by"], "via": value["via"],
            "sent_at": sent_at if isinstance(sent_at, str) else None}


def record_outcome(messages: WorkspaceFiles, number: int, status: str, reason: str | None) -> None:
    """The outcome file of message `number`, created atomically and exclusively (`FileExistsError` when it exists)."""
    body = json.dumps({"status": status, "reason": reason, "at": _now()}).encode("utf-8") + b"\n"
    messages.publish_new(f"{number:04d}.outcome.json", body)


def read_outcome(messages: WorkspaceFiles, number: int) -> tuple[str, str | None] | None:
    """`(status, reason)` of message `number`'s outcome file; None when there is none a reader accepts."""
    try:
        value = json.loads(messages.read(f"{number:04d}.outcome.json", max_bytes=_OUTCOME_LIMIT).decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(value, dict):
        return None
    status, reason = value.get("status"), value.get("reason")
    if (status, reason) == ("offered", None) or (status == "offer_failed" and reason in REASONS):
        return status, reason
    return None


def state(messages: WorkspaceFiles, number: int, *, ended: bool) -> tuple[str, str | None]:
    """The reader's state of message `number` (O3): its outcome; without one `recorded`, or `offer_failed`,
    `call_ended` when its attempt has `ended` (a terminal record, or a run that is not live)."""
    outcome = read_outcome(messages, number)
    if outcome is not None:
        return outcome
    return ("offer_failed", "call_ended") if ended else ("recorded", None)


def states(messages: WorkspaceFiles, *, ended: bool) -> list[dict[str, Any]]:
    """Each message of the attempt, in number order, with its `number`, `state` and `reason`."""
    rows = []
    for number in numbers(messages):
        message = read_message(messages, number)
        if message is not None:
            status, reason = state(messages, number, ended=ended)
            rows.append({"number": number, **message, "state": status, "reason": reason})
    return rows
