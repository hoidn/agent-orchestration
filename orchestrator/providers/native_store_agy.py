"""The reads of an `agy` client's state for an interactive task turn (design provider_interactive_calls, "The `agy`
Client": AG2, AG3, AG4, AG9). Reads only: the end rule and its state belong to the turn.

- The home: `.gemini/antigravity-cli` under the client's `HOME`, never the orchestrator's own.
- The status filter: run as a module by `tmux pipe-pane -O`, it reads the pane's output on standard input and appends
  one line to the file named by its argument for each OSC 7501 sequence (ESC `]7501;` value, ended by BEL or by ST):
  `{"time": <epoch seconds>, "value": "<value>"}`, or `{"time": <epoch seconds>, "too_long": true}` for a value over
  `STATUS_VALUE_LIMIT` bytes. It writes nothing else:

      <python> -m orchestrator.providers.native_store_agy <attempt>/interactive-status.jsonl

- The status file's reader, the conversation index (its shape and one conversation's row), the presence lock the
  CLI's own process holds, the conversations new since a listing, and the transcript's facts.

No conversation database is ever opened, and nothing in the store is written.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Mapping, Sequence
from urllib.parse import quote, urlsplit
from urllib.request import url2pathname

from .native_store import NativeStoreError, read_complete_lines

INDEX = "conversation_summaries.db"
INDEX_COLUMNS = frozenset({"conversation_id", "status", "not_fully_idle", "workspace_uris"})
INDEX_IDLE = "CASCADE_RUN_STATUS_IDLE"
STATUS_VALUE_LIMIT = 256
_OSC = b"\x1b]7501;"
_BEL, _ST = b"\x07", b"\x1b\\"


def agy_home(env: Mapping[str, str]) -> Path:
    """The CLI's app data directory for a client given `env`: `.gemini/antigravity-cli` under its `HOME`. Never the
    orchestrator's own environment; an `env` with no `HOME` raises NativeStoreError."""
    if not env.get("HOME"):
        raise NativeStoreError("the client's environment names no HOME")
    return Path(env["HOME"]) / ".gemini" / "antigravity-cli"


# --- the status filter (AG3, "How the status is read") ---


def _sequences(buffer: bytes) -> tuple[list[bytes | None], bytes]:
    """The values of the complete OSC 7501 sequences in `buffer`, None for one over the limit, and the bytes to keep
    for the next read: an unended sequence, or a tail that may begin an opener. A sequence still unended past the
    limit (and a possible ESC of its ST) is recorded as too long at once, and the bytes after its opener are read as
    other output. A sequence whose first terminator lies past the limit is too long, and the bytes after its opener
    are read as other output too, so an opener among them is found however the bytes were split into reads."""
    values: list[bytes | None] = []
    while (start := buffer.find(_OSC)) >= 0:
        body = buffer[start + len(_OSC):]
        ends = [(index, len(end)) for end in (_BEL, _ST) if (index := body.find(end)) >= 0]
        if not ends:
            if len(body) <= STATUS_VALUE_LIMIT + 1:
                return values, buffer[start:]
            values.append(None)
            buffer = body
            continue
        end, width = min(ends)
        values.append(body[:end] if end <= STATUS_VALUE_LIMIT else None)
        buffer = body[end + width:] if end <= STATUS_VALUE_LIMIT else body
    return values, buffer[-(len(_OSC) - 1):]


def _status_line(value: bytes | None) -> bytes:
    entry = {"time": time.time(), **({"too_long": True} if value is None else {"value": value.decode("utf-8", "replace")})}
    return (json.dumps(entry) + "\n").encode()


def filter_status(source: int, status_file: str) -> None:
    """Append a line to `status_file` for each OSC 7501 sequence read from descriptor `source`, until its end."""
    out = os.open(status_file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    kept = b""
    while chunk := os.read(source, 65536):
        values, kept = _sequences(kept + chunk)
        for value in values:
            os.write(out, _status_line(value))


# --- the status file's reader ---


@dataclass(frozen=True)
class AgyStatus:
    """One status the CLI wrote: its `state` field, None when unknown (no `state` field, or a value too long), and its
    `kind` field when it has one (`auth`, `question` for `blocked`)."""

    state: str | None
    kind: str | None = None


def agy_status(line: Mapping[str, Any]) -> AgyStatus:
    """The status of one line of the filter's file. A value is fields joined by `:`, each a name, `=` and content."""
    value = line.get("value")
    if not isinstance(value, str):
        return AgyStatus(None)
    fields = dict(field.partition("=")[::2] for field in value.split(":"))
    return AgyStatus(fields.get("state"), fields.get("kind"))


def read_agy_statuses(path: Path, cursor: int = 0) -> tuple[list[AgyStatus], int]:
    """The statuses of the status file's complete lines after byte `cursor`, and the cursor after them. A file not yet
    created holds none. The file lies in the attempt directory, which the agent can write: a line that is not a JSON
    object reads as an unknown status. A file that cannot be read raises NativeStoreError."""
    try:
        with path.open("rb") as source:
            source.seek(cursor)
            data = source.read()
    except FileNotFoundError:
        return [], cursor
    except OSError as error:
        raise NativeStoreError(f"native store {path} is unreadable: {error}") from error
    complete = data[: data.rfind(b"\n") + 1]
    return [_status_of_line(raw) for raw in complete.split(b"\n")[:-1]], cursor + len(complete)


def _status_of_line(raw: bytes) -> AgyStatus:
    try:
        line = json.loads(raw)
    except (ValueError, RecursionError):
        return AgyStatus(None)
    return agy_status(line) if isinstance(line, dict) else AgyStatus(None)


def last_not_idle(statuses: Sequence[AgyStatus]) -> AgyStatus | None:
    """The last status whose `state` is not `idle` (an unknown state counts), or None. Over polls,
    `last_not_idle([previous, *new])` carries it forward."""
    return next((status for status in reversed(statuses) if status is not None and status.state != "idle"), None)


# --- the conversation index (AG3, "How the index is read"; AG4) ---


@dataclass(frozen=True)
class AgyIndexRow:
    """One conversation's index row: `state` `present` (its `status` a string and `not_fully_idle` an integer, as
    read), `missing` (no index, or no row) or `unreadable` (a failed read, a NULL, a missing column)."""

    state: str
    status: str | None = None
    not_fully_idle: int | None = None
    workspace_uris: Any = None

    @property
    def idle(self) -> bool:
        return self.state == "present" and self.status == INDEX_IDLE

    @property
    def fully_idle(self) -> bool:
        return self.state == "present" and self.not_fully_idle == 0


def _identity(path: Path) -> tuple[int, int]:
    info = os.stat(path)
    return info.st_dev, info.st_ino


class AgyIndex:
    """One read-only connection to `<home>/conversation_summaries.db`, the only way the index is read.

    It opens `file:<index>?mode=ro` (never `immutable=1`, which reads the main file only and misses rows a writer still
    holds in the WAL) with no busy wait. At every read it compares the device and inode of the index's path with
    those of the file it opened, and opens again on a difference; after any error it closes, and the next read opens
    again. Each read is one statement read to its end in autocommit, so no transaction stays open between reads.

    Files it causes: a `mode=ro` connection to a WAL-mode index opened while no other process has it open creates
    `conversation_summaries.db-wal` (0 bytes) and `conversation_summaries.db-shm` (32,768 bytes) beside it, which it
    cannot remove; while it is open the CLI's close cannot remove them either, and they stay until the CLI's next
    close after `close()`. On a missing index it creates nothing. It writes no row and opens no conversation's
    database. Used from one thread.
    """

    def __init__(self, home: Path) -> None:
        self.path = home / INDEX
        self._connection: sqlite3.Connection | None = None
        self._identity: tuple[int, int] | None = None

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = self._identity = None

    def _connect(self) -> sqlite3.Connection:
        identity = _identity(self.path)
        if self._connection is not None and identity == self._identity:
            return self._connection
        self.close()
        connection = sqlite3.connect(f"file:{quote(str(self.path))}?mode=ro", uri=True, timeout=0, isolation_level=None)
        if _identity(self.path) != identity:     # replaced while it was opened: the file opened is unknown
            connection.close()
            raise sqlite3.OperationalError("the index was replaced while it was opened")
        self._connection, self._identity = connection, identity
        return connection

    def _read(self, sql: str, parameters: tuple = ()) -> list[tuple]:
        try:
            return self._connect().execute(sql, parameters).fetchall()
        except (OSError, sqlite3.Error):
            self.close()
            raise

    def columns(self) -> frozenset[str]:
        """The columns of `conversation_summaries`, none without such a table; a missing index raises
        `FileNotFoundError`, a failed read `OSError` or `sqlite3.Error`."""
        return frozenset(row[1] for row in self._read("PRAGMA table_info(conversation_summaries)"))

    def row(self, conversation_id: str) -> AgyIndexRow:
        """The index row of `conversation_id`, by its primary key."""
        try:
            rows = self._read("SELECT status, not_fully_idle, workspace_uris FROM conversation_summaries "
                              "WHERE conversation_id = ?", (conversation_id,))
        except FileNotFoundError:
            return AgyIndexRow("missing")
        except (OSError, sqlite3.Error):
            return AgyIndexRow("unreadable")
        if not rows:
            return AgyIndexRow("missing")
        status, not_fully_idle, workspace_uris = rows[0]
        if not isinstance(status, str) or type(not_fully_idle) is not int:
            return AgyIndexRow("unreadable")
        return AgyIndexRow("present", status, not_fully_idle, workspace_uris)


INDEX_BUSY_WAIT_SEC = 1.0      # how long the check before the start tries again an index it cannot read
INDEX_BUSY_POLL_SEC = 0.1


def agy_index_supported(home: Path) -> bool:
    """Whether the index exists with the columns the turn reads (`INDEX_COLUMNS`), read over an `AgyIndex` that is
    closed again. A missing index or a missing column is an answer at once; a read that fails (another `agy` start
    holding the index for a moment, as the items of one map do) is tried again every `INDEX_BUSY_POLL_SEC` for up to
    `INDEX_BUSY_WAIT_SEC`, and an index still unreadable then is not supported."""
    index = AgyIndex(home)
    deadline = time.monotonic() + INDEX_BUSY_WAIT_SEC
    try:
        while True:
            try:
                return INDEX_COLUMNS <= index.columns()
            except FileNotFoundError:
                return False
            except (OSError, sqlite3.Error):
                if time.monotonic() >= deadline:
                    return False
                time.sleep(INDEX_BUSY_POLL_SEC)
    finally:
        index.close()


# --- the lock the CLI's own process holds (AG2) ---


def _children(parent_pid: int) -> list[int]:
    """The pids whose parent is `parent_pid`, from `/proc/<pid>/stat`; a process gone during the scan is skipped."""
    children = []
    for entry in filter(str.isdigit, os.listdir("/proc")):
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
        except OSError:
            continue
        if int(stat.rsplit(")", 1)[1].split()[1]) == parent_pid:
            children.append(int(entry))
    return children


def _fd_target(link: str) -> str:
    try:
        return os.readlink(link)
    except FileNotFoundError:  # the descriptor was closed after the listing: not held
        return ""


def agy_held_conversations(home: Path, parent_pid: int) -> frozenset[str]:
    """The names (without `.lock`) of the files in `<home>/presence/` held open by the one child of `parent_pid` (the
    pane's wrapper), from `/proc/<child>/fd`. Empty when that pid has no child or more than one, or the child's
    descriptors cannot be read. No other process is read, and none is matched by its `exe` link."""
    children = _children(parent_pid)
    if len(children) != 1:
        return frozenset()
    presence = os.path.realpath(home / "presence")
    try:
        descriptors = os.listdir(f"/proc/{children[0]}/fd")
        targets = (_fd_target(f"/proc/{children[0]}/fd/{fd}") for fd in descriptors)
        return frozenset(Path(t).stem for t in targets if os.path.dirname(t) == presence and t.endswith(".lock"))
    except OSError:
        return frozenset()


# --- the conversations new since a listing (AG2, "The check before running headless") ---


def _uri_path(uri: Any) -> str | None:
    parts = urlsplit(uri) if isinstance(uri, str) else None
    return os.path.realpath(url2pathname(parts.path)) if parts is not None and parts.scheme == "file" else None


def _names_directory(row: AgyIndexRow, real: str) -> bool:
    """Whether a present row's `workspace_uris` (a JSON list of `file://` URIs) names the real path `real`."""
    if row.state != "present":
        return False
    try:
        uris = json.loads(row.workspace_uris)
    except (TypeError, ValueError):
        return False
    return isinstance(uris, list) and any(_uri_path(uri) == real for uri in uris)


def agy_new_taken(home: Path, listing: frozenset[str], directory: Path, index: AgyIndex) -> tuple[str, ...]:
    """The ids of the conversations whose `<id>.db` is in `<home>/conversations/` and not in `listing` (the names
    listed there before the client started), whose transcript holds a `USER_INPUT` row, and whose index row (read
    through `index`, only for those) names `directory`, compared as real paths with each URI decoded. A check that
    cannot look raises NativeStoreError: conversations that cannot be listed (none when the directory is missing), or
    an unreadable row of a new conversation with an input."""
    real = os.path.realpath(directory)
    try:
        names = frozenset(os.listdir(home / "conversations"))
    except FileNotFoundError:
        names = frozenset()
    except OSError as error:
        raise NativeStoreError(f"native store {home / 'conversations'} cannot be listed: {error}") from error
    new = sorted(name[:-3] for name in names - listing if name.endswith(".db"))
    with_input = [conversation for conversation in new
                  if agy_turn_facts(read_agy_transcript(agy_transcript(home, conversation))[0]).taken]
    return tuple(conversation for conversation in with_input if _names_directory(_readable(index, conversation), real))


def _readable(index: AgyIndex, conversation: str) -> AgyIndexRow:
    row = index.row(conversation)
    if row.state == "unreadable":
        raise NativeStoreError(f"native store {index.path}: the row of conversation {conversation} is unreadable")
    return row


# --- the transcript (AG2, AG3 condition 2, AG9) ---


def agy_transcript(home: Path, conversation_id: str) -> Path:
    """`<home>/brain/<id>/.system_generated/logs/transcript.jsonl`, the documented transcript."""
    return home / "brain" / conversation_id / ".system_generated" / "logs" / "transcript.jsonl"


def agy_session_source(home: Path, conversation_id: str) -> Path | None:
    """The file `session.jsonl` copies: `transcript_full.jsonl`, else `transcript.jsonl`, else None."""
    logs = agy_transcript(home, conversation_id).parent
    return next((path for path in (logs / "transcript_full.jsonl", logs / "transcript.jsonl") if path.is_file()), None)


Position = tuple[int, int, int]     # the transcript's device, inode and byte cursor


def read_agy_transcript(path: Path, rows: Sequence[dict[str, Any]] = (),
                        position: Position | None = None) -> tuple[list[dict[str, Any]], Position | None]:
    """`rows` and the rows of the complete lines after `position`, and the position after them. A file whose device
    and inode differ from the position's, or that is shorter than its cursor (the CLI rewrote it), is read again from
    its start and `rows` are dropped. A missing file has no rows. A line that is not a JSON object, or a file rewritten
    between the check and the read, raises NativeStoreError (`read_complete_lines`)."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return [], None
    identity = (info.st_dev, info.st_ino)
    if position is None or position[:2] != identity or info.st_size < position[2]:
        rows, position = (), (*identity, 0)
    new, cursor = read_complete_lines(path, position[2])
    return [*rows, *new], (*identity, cursor)


@dataclass(frozen=True)
class AgyTurnFacts:
    """What a transcript's rows say: `taken`, a `USER_INPUT` row is there; `ends_on_reply`, after a `USER_INPUT` row
    the last row is a `PLANNER_RESPONSE` with status `DONE` and no tool call, or the last two are such a reply whose
    only tool call is named `finish` and that call's `MODEL` `GENERIC` result row with status `DONE`; `typed`, the `USER_INPUT` rows
    after the first whose `source` is `USER_EXPLICIT`; `models`, the `model` of the `PLANNER_RESPONSE` rows in order of
    first use; `ends_after_checkpoint`, a transcript the CLI compacted: no `USER_INPUT` row, a first row `CHECKPOINT`,
    and after it a last row (or last two) that would end a turn as in `ends_on_reply` (whether the task's input was
    seen before the rewrite is the reader's to know)."""

    taken: bool
    ends_on_reply: bool
    typed: int
    models: tuple[str, ...]
    ends_after_checkpoint: bool = False


def _done_reply(row: dict[str, Any]) -> bool:
    return (row.get("type"), row.get("status")) == ("PLANNER_RESPONSE", "DONE")


def _finish_ended(call: dict[str, Any], result: dict[str, Any]) -> bool:
    """A done reply whose only tool call is `finish`, then that call's result: the row after it (a call carries no id;
    each call's result is the next row in order), a `MODEL` `GENERIC` row with status `DONE`."""
    calls = call.get("tool_calls")
    only_finish = isinstance(calls, list) and len(calls) == 1 and isinstance(calls[0], dict) \
        and calls[0].get("name") == "finish"
    return _done_reply(call) and only_finish \
        and (result.get("source"), result.get("type"), result.get("status")) == ("MODEL", "GENERIC", "DONE")


def _ends_on_reply(rows: Sequence[dict[str, Any]], inputs: list[dict[str, Any]]) -> bool:
    """A last `DONE` reply with no tool call, or a `finish` call and its `DONE` result as the last two rows; either
    after a `USER_INPUT` row (the last two rows are never one, by their types)."""
    return bool(inputs) and _ending(rows)


def _ending(rows: Sequence[dict[str, Any]]) -> bool:
    last = rows[-1]
    return (_done_reply(last) and not last.get("tool_calls")) or (len(rows) >= 2 and _finish_ended(rows[-2], last))


def _ends_after_checkpoint(rows: Sequence[dict[str, Any]], inputs: list[dict[str, Any]]) -> bool:
    """No `USER_INPUT` row, a first row `CHECKPOINT`, and an ending (`_ending`) among the rows after it."""
    return not inputs and len(rows) >= 2 and rows[0].get("type") == "CHECKPOINT" and _ending(rows[1:])


def agy_turn_facts(rows: Sequence[dict[str, Any]]) -> AgyTurnFacts:
    """The facts of a transcript's rows in order (`read_agy_transcript`)."""
    inputs = [row for row in rows if row.get("type") == "USER_INPUT"]
    replies = (row.get("model") for row in rows if row.get("type") == "PLANNER_RESPONSE")
    return AgyTurnFacts(
        taken=bool(inputs),
        ends_on_reply=_ends_on_reply(rows, inputs),
        typed=sum(row.get("source") == "USER_EXPLICIT" for row in inputs[1:]),
        models=tuple(dict.fromkeys(model for model in replies if isinstance(model, str))),
        ends_after_checkpoint=_ends_after_checkpoint(rows, inputs),
    )


if __name__ == "__main__":
    filter_status(sys.stdin.fileno(), sys.argv[1])
