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

import getpass
import json
import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.providers.types import OpenInputRefused
from orchestrator.run_lock import run_writer_active
from orchestrator.workflow.workspace_files import WorkspaceFiles
from .authority import RunTargetRetiredError, refuse_retired_run_target

logger = logging.getLogger(__name__)

SCHEMA = "operator_message.v1"
TEXT_LIMIT = 8000           # bytes of UTF-8 text (O3)
BY_LIMIT = 200              # bytes of the sender's name
MESSAGE_LIMIT = 100         # messages per attempt (O3)
VIAS = ("cli", "dashboard")
REASONS = ("input_closed", "stream_unreadable", "write_failed", "call_ended")
_FILE_LIMIT = 64 * 1024
_OUTCOME_LIMIT = 4096
_MESSAGE = re.compile(r"([0-9]{4})\.json")       # ASCII digits only: `\d` takes every Unicode digit


class MessageRefused(ValueError):
    """A sender's refusal: `code` is one of `message_invalid`, `too_many_messages`, `input_closed` and the codes of
    `addressed_row`."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sender_name() -> str:
    """The default `by` of a message: the login of the process that sends it, else `operator`."""
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return "operator"


def open_messages(run_root: Path, attempt: Path) -> WorkspaceFiles | None:
    """The `messages/` of the attempt directory `attempt` (relative to `run_root`), opened without following a
    symlink below the run root; None when it cannot be opened: there is none, it is not a directory, or it is not
    readable (the call's own agent can change its mode), so a reader shows no message and a sender refuses."""
    run = WorkspaceFiles(run_root)
    try:
        return run.subroot(Path(attempt) / "messages")
    except OSError:
        return None
    finally:
        run.close()


def _present(messages: WorkspaceFiles, name: str) -> bool:
    """Whether an entry `name` exists; one that cannot be looked up (a directory without search permission) counts
    as present, so an attempt whose `closed` cannot be ruled out reads as closed."""
    try:
        os.stat(name, dir_fd=messages.root_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    except OSError:
        return True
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
    message (`too_many_messages`) and an attempt whose `closed` exists (`input_closed`); a refusal writes nothing. A
    number whose outcome file exists already is skipped."""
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
        if _present(messages, f"{number:04d}.outcome.json"):     # an outcome nobody but the run may write
            number += 1
            continue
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


def message_source(messages: WorkspaceFiles, show: Callable[[str, str], None]):
    """The source of an open-input call's further messages (`OpenInput.messages`, design O3, O4), over the attempt's
    `messages/`: asked with `closing`, it creates `closed` first and then looks once more. Each look offers every
    message file it has not handled, in number order, deciding from the numbers it keeps in memory (never from
    outcome files): one line per message, then its outcome, then `show(by, text)`. A line the call refused records
    the refusal's reason, a line that could not be written `write_failed`; an `offered` outcome that cannot be written
    raises, which cancels the call, since a steered result must not be committed beside a record that denies it."""
    handled: set[int] = set()

    def look(send: Callable[[str], None], closing: bool) -> None:
        if closing:
            create_closed(messages)
        for number in numbers(messages):
            if number not in handled:
                handled.add(number)
                _offer(messages, number, send, show)
    return look


def _offer(messages: WorkspaceFiles, number: int, send: Callable[[str], None], show: Callable[[str, str], None]) -> None:
    message = read_message(messages, number)
    if message is None:
        return
    try:
        send(message["text"])
        outcome: tuple[str, str | None] = ("offered", None)
    except OpenInputRefused as refused:
        outcome = ("offer_failed", refused.reason)
    except OSError:
        outcome = ("offer_failed", "write_failed")
    try:
        record_outcome(messages, number, *outcome)
    except OSError as exc:
        if outcome[0] == "offered":
            raise RuntimeError(f"operator message {number:04d} was offered and its outcome cannot be written: "
                               f"{exc}") from exc
        logger.warning("[operator_message_outcome_unwritten] %s/%04d: %s", messages.workspace, number, exc)
        return
    if outcome[0] == "offered":
        show(message["by"], message["text"])


# Readers and senders over a run's derived view: `report`, the dashboard and `orchestrator message`.

LIVE_RUN = ("running", "settling")      # a run whose writer holds the run lock (`views._status`)
OUTCOME_WAIT_SEC = 10.0                  # how long `orchestrator message` waits for the run's answer (O1)


def attempt_directory(result_path: str, attempt: int | None = None) -> Path:
    """The attempt directory of a view row's `result_path` (its latest attempt), or of its attempt `attempt`."""
    directory = Path(result_path).parent
    return directory if attempt is None else directory.with_name(f"attempt-{attempt}")


def attempt_ended(run_status: str, row: Mapping[str, Any], attempt: int) -> bool:
    """Whether attempt `attempt` of a view row has ended for a reader (O3): it is not the row's latest, the row has a
    terminal record, or the run is not live."""
    return not (attempt == row.get("attempt") and row.get("status") == "running" and run_status in LIVE_RUN)


def row_messages(run_root: Path, row: Mapping[str, Any], run_status: str) -> list[tuple[int, list[dict[str, Any]]]]:
    """`(attempt, states)` for each attempt of a view row that has `messages/`, in attempt order (O6, A1)."""
    if row.get("managed") or not row.get("result_path") or not isinstance(row.get("attempt"), int):
        return []
    found = []
    for attempt in range(1, row["attempt"] + 1):
        messages = open_messages(run_root, attempt_directory(row["result_path"], attempt))
        if messages is not None:
            try:
                found.append((attempt, states(messages, ended=attempt_ended(run_status, row, attempt))))
            finally:
                messages.close()
    return found


def counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    """The number of messages in each state."""
    return {name: sum(row["state"] == name for row in rows) for name in ("offered", "offer_failed", "recorded")}


def open_for_delivery(run_root: Path, row: Mapping[str, Any]) -> WorkspaceFiles | None:
    """Open only the latest ordinary attempt from a checked view, even if a managed call planted a mailbox."""
    if row.get("managed"):
        return None
    try:
        refuse_retired_run_target(run_root)
    except RunTargetRetiredError:
        return None
    return open_messages(run_root, attempt_directory(row["result_path"]))


def _accepts(run_root: Path, row: Mapping[str, Any], *, closed_too: bool = False) -> bool:
    """Whether the row's latest attempt has `messages/` and, unless `closed_too`, no `closed`."""
    messages = open_for_delivery(run_root, row)
    if messages is None:
        return False
    try:
        return closed_too or not is_closed(messages)
    finally:
        messages.close()


def addressed_row(view: Mapping[str, Any], run_root: Path, step: str | None) -> Mapping[str, Any]:
    """The row `orchestrator message` addresses (O1): the row `step` names, else the only in-flight call whose
    attempt has `messages/` and no `closed`. Refuses (`MessageRefused`) `call_not_running` when the run's writer does
    not hold the run lock or the row is not in flight, `unknown_step`, `no_open_input` for a row whose attempt has no
    `messages/`, and `no_call_accepts_messages` or `several_calls_accept_messages` (naming them) without `step`."""
    if view["status"] not in LIVE_RUN:
        raise MessageRefused("call_not_running", f"run {view['run_id']} is {view['status']}: its writer is not running")
    rows = view["steps"]
    if step is not None:
        row = rows.get(step)
        if row is None:
            raise MessageRefused("unknown_step", f"run {view['run_id']} has no step {step}")
        if row["status"] != "running":
            raise MessageRefused("call_not_running", f"step {step} is {row['status']}, not in flight")
        if not _accepts(run_root, row, closed_too=True):
            raise MessageRefused("no_open_input", f"step {step} was not launched with its input open (its template "
                                                  "keeps it closed, or the call ran under --no-chat)")
        return row
    accepting = [row for row in rows.values() if row["status"] == "running" and row.get("result_path")
                 and _accepts(run_root, row)]
    if not accepting:
        raise MessageRefused("no_call_accepts_messages", f"no call of run {view['run_id']} accepts messages")
    if len(accepting) > 1:
        raise MessageRefused("several_calls_accept_messages", "name one with --step: "
                             + ", ".join(row["identity"] for row in accepting))
    return accepting[0]


def send_and_wait(run_root: Path, row: Mapping[str, Any], text: str, *, by: str, via: str,
                  ended: Callable[[], bool], wait: float = OUTCOME_WAIT_SEC) -> tuple[int, str, str | None]:
    """Send `text` to the latest attempt of `row` and wait up to `wait` seconds for its outcome: `(number, state,
    reason)`. Without an outcome by then, or once the run's writer is gone, the reader's state, `ended()` saying
    whether the attempt has ended. Takes no lock."""
    messages = open_for_delivery(run_root, row)
    if messages is None:
        raise MessageRefused("no_open_input", f"step {row['identity']} was not launched with its input open")
    try:
        number = send(messages, text, by=by, via=via)
        deadline = time.monotonic() + wait
        while (outcome := read_outcome(messages, number)) is None:
            if time.monotonic() >= deadline or not run_writer_active(run_root):
                return (number, *state(messages, number, ended=ended()))
            time.sleep(0.1)
        return (number, *outcome)
    finally:
        messages.close()
