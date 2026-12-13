"""Read-only position and completion evidence from provider-native session stores (D1, D7).

The checks are lifted from the native-session probe
(`scripts/experiments/native_session_cli_evidence.py`), adapted from nonce matching to
prompt-marker matching. Adapters read the provider's default home (or `CODEX_HOME` /
`CLAUDE_CONFIG_DIR` when the orchestrator's own environment sets them) and never write.

A position is the last completed turn's id and its terminal line. Anything the checks
cannot establish is reported as "incomplete" (`None` / `open_turn=True`), never guessed;
a file that is unreadable or structurally unsupported raises `NativeStoreError`.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Mapping, Protocol, Sequence

from .native_store_claude import (
    _claude_descendants,
    _claude_resume_padding,
    _claude_structured_result,
    _claude_tool_result,
    _identity,
)
from .types import ProviderSessionMetadataMode

Records = list[tuple[int, dict[str, Any]]]
Events = list[tuple[int, str, dict[str, Any]]]


@dataclass(frozen=True)
class NativePosition:
    turn_id: str
    end_line: int

    def record(self) -> dict[str, Any]:
        return {"turn_id": self.turn_id, "end_line": self.end_line}

    @classmethod
    def from_record(cls, row: Any) -> "NativePosition":
        if (
            not isinstance(row, dict) or set(row) != {"turn_id", "end_line"} or not isinstance(row["turn_id"], str)
            or type(row["end_line"]) is not int or row["end_line"] < 1
        ):
            raise ValueError("native position record is malformed")
        return cls(row["turn_id"], row["end_line"])


@dataclass(frozen=True)
class NativeHead:
    locator: str
    path: Path
    position: NativePosition | None
    open_turn: bool


@dataclass(frozen=True)
class NativeTurn:
    position: NativePosition
    user_line: int


@dataclass(frozen=True)
class NativeLocate:
    path: Path | None
    ambiguous: bool = False


class NativeStoreError(ValueError):
    """The store is unreadable or structurally unsupported; never a permission to append."""


class NativeStoreAdapter(Protocol):
    metadata_mode: str
    home: Path

    def locate(self, locator: str) -> NativeLocate: ...
    def head(self, path: Path) -> NativeHead: ...
    def completed_turn(self, path: Path, *, after: NativePosition | None, prompt_marker: str) -> NativeTurn | None: ...


# --- shared JSONL reading (probe `_read_jsonl`, `_has_nonce`) ------------------------------------------

def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate native JSON key")
        value[key] = item
    return value


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite native JSON number")
    return number


def _parse_row(path: Path, raw_line: bytes, where: str) -> dict[str, Any]:
    try:
        value = json.loads(raw_line, object_pairs_hook=_unique_object, parse_constant=_finite_float, parse_float=_finite_float)
    except (ValueError, UnicodeDecodeError) as error:
        raise NativeStoreError(f"native store {path} {where} is malformed JSONL") from error
    if not isinstance(value, dict):
        raise NativeStoreError(f"native store {path} {where} is not an object")
    return value


def _read_jsonl(path: Path) -> Records:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise NativeStoreError(f"native store {path} is unreadable: {error}") from error
    records: Records = [
        (line_number, _parse_row(path, raw_line, f"line {line_number}"))
        for line_number, raw_line in enumerate(raw.splitlines(), start=1)
    ]
    if not records:
        raise NativeStoreError(f"native store {path} is empty")
    return records


def _has_marker(text: str, marker: str) -> bool:
    return bool(marker) and re.search(r"(?<![\w-])" + re.escape(marker) + r"(?![\w-])", text) is not None


def _texts(content: Any) -> str:
    """Submitted text: a plain string, or `text` blocks (their `text` and string `text_elements`).

    Any other block type makes the whole content unreadable rather than guessed, as in the probe.
    """
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type", "text") != "text":
            return ""
        if isinstance(block.get("text"), str):
            parts.append(block["text"])
        parts.extend(t for t in block.get("text_elements") or () if isinstance(t, str))
    return "\n".join(parts)


def _plain_locator(locator: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", locator or ""):
        raise NativeStoreError(f"native locator {locator!r} is not a plain session id")
    return locator


def _unique_match(candidates: list[Path]) -> NativeLocate:
    if len(candidates) == 1:
        return NativeLocate(candidates[0])
    return NativeLocate(None, ambiguous=len(candidates) > 1)


def _successor(positions: list[NativePosition | None], after: NativePosition | None) -> NativePosition | None:
    """The head turn's position when it is complete and directly follows `after` (the first turn when None)."""
    if not positions or positions[-1] is None:
        return None
    if len(positions) == 1:
        return positions[0] if after is None else None
    return positions[-1] if after is not None and positions[-2] == after else None


# --- Codex (probe `_codex_session`, `_codex_events`, lifecycle walk) -------------------------------------------------

def _codex_session(records: Records) -> str:
    headers = [(line, row.get("payload")) for line, row in records if row.get("type") == "session_meta"]
    if len(headers) != 1 or headers[0][0] != 1 or not isinstance(headers[0][1], dict) or not _identity(headers[0][1].get("id")):
        raise NativeStoreError("native session identity is missing or ambiguous")
    return headers[0][1]["id"]


def _codex_events(records: Records) -> Events:
    events: Events = []
    for line, record in records:
        if record.get("type") != "event_msg":
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict):
            raise NativeStoreError("native event envelope is malformed")
        event_type = payload.get("type")
        if not isinstance(event_type, str):
            raise NativeStoreError("native event type is missing")
        events.append((line, event_type, payload))
    return events


def _codex_check_item(payload: dict[str, Any], session_id: str, item_ids: set[str]) -> None:
    item = payload.get("item")
    if payload.get("thread_id") != session_id or not isinstance(item, dict) or not _identity(item.get("id")):
        raise NativeStoreError("native item identity or session is unsupported")
    if item["id"] in item_ids:
        raise NativeStoreError("native item identity is duplicated")
    item_ids.add(item["id"])


def _codex_walk(path: Path) -> tuple[str, Events, list[NativePosition], str | None]:
    """Session id, events, completed positions in order, and the open turn id (if any)."""
    records = _read_jsonl(path)
    session_id = _codex_session(records)
    events = _codex_events(records)
    active: str | None = None
    started: set[str] = set()
    completed: list[NativePosition] = []
    item_ids: set[str] = set()
    for line, event_type, payload in events:
        if event_type not in {"task_started", "task_complete", "item_completed"}:
            continue
        event_turn = payload.get("turn_id")
        if not _identity(event_turn):
            raise NativeStoreError("native lifecycle identity is missing")
        if event_type == "task_started":
            if active is not None or event_turn in started:
                raise NativeStoreError("native lifecycle overlaps or repeats a turn")
            active = event_turn
            started.add(event_turn)
        elif active != event_turn:
            raise NativeStoreError("native append is outside its active turn")
        elif event_type == "task_complete":
            completed.append(NativePosition(event_turn, line))
            active = None
        else:
            _codex_check_item(payload, session_id, item_ids)
    return session_id, events, completed, active


def _codex_user_text(payload: dict[str, Any]) -> str | None:
    item = payload["item"]
    content = item.get("content")
    if item.get("type") != "UserMessage" or not isinstance(content, list):
        return None
    if not all(isinstance(block, dict) and isinstance(block.get("text_elements"), list) for block in content):
        return None
    return _texts(content)


def _codex_turn_event_key(kind: str, payload: dict[str, Any]) -> Any:
    """`task_started`, `task_complete`, `UserMessage`, `final_answer` or another (ignored) key."""
    if kind != "item_completed":
        return kind
    item = payload["item"]
    if item.get("type") == "AgentMessage" and item.get("phase") == "final_answer":
        return "final_answer"
    return item.get("type")


def _codex_turn_complete(events: Events, turn_id: str, user_line: int) -> bool:
    """Exactly one start, user message, final answer and completion, in that order."""
    seen: dict[str, list[int]] = {"task_started": [], "UserMessage": [], "final_answer": [], "task_complete": []}
    for line, kind, payload in events:
        key = _codex_turn_event_key(kind, payload) if payload.get("turn_id") == turn_id else None
        if key in seen:
            seen[key].append(line)
    starts, users, finals, completions = seen.values()
    if users != [user_line] or not len(starts) == len(finals) == len(completions) == 1:
        return False
    return starts[0] < user_line < finals[0] < completions[0]


class _Codex:
    metadata_mode = ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value

    def __init__(self) -> None:
        self.home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def locate(self, locator: str) -> NativeLocate:
        store = self.home / "sessions"
        if not store.is_dir():
            return NativeLocate(None)
        pattern = f"*{_plain_locator(locator)}.jsonl"
        return _unique_match([path for path in sorted(store.rglob(pattern)) if self._may_hold(path, locator)])

    @staticmethod
    def _may_hold(path: Path, locator: str) -> bool:
        """A file named for the locator counts unless its header names another session (unverifiable counts)."""
        try:
            return _codex_session(_read_jsonl(path)) == locator
        except NativeStoreError:
            return True

    def head(self, path: Path) -> NativeHead:
        session_id, _events, completed, active = _codex_walk(path)
        return NativeHead(session_id, path, completed[-1] if completed else None, active is not None)

    def completed_turn(self, path: Path, *, after: NativePosition | None, prompt_marker: str) -> NativeTurn | None:
        session_id, events, completed, active = _codex_walk(path)
        target = None if active is not None else _successor(list(completed), after)
        if target is None:
            return None
        users = []
        for line, kind, payload in events:
            text = _codex_user_text(payload) if kind == "item_completed" else None
            if text is not None and _has_marker(text, prompt_marker):
                users.append((line, payload["turn_id"]))
        if len(users) != 1 or users[0][1] != target.turn_id:
            return None
        if not _codex_turn_complete(events, target.turn_id, users[0][0]):
            return None
        return NativeTurn(target, users[0][0])


# --- Claude: per-turn walk of the probe's `inspect_claude_turn`, returning None per turn instead of INCONCLUSIVE ---

_UNLINKABLE = object()  # predecessor id after an incomplete turn: no later turn can descend from it


def _claude_row_in_lineage(line: int, row: dict[str, Any], submitted: dict[str, Any], by_id, session_id: str) -> bool:
    prompt_id = submitted["promptId"]
    return not (
        not _identity(row.get("uuid")) or not isinstance(row.get("message"), dict)
        or row.get("isSidechain", False) is not False
        or not _claude_descendants(
            row.get("parentUuid"), submitted["uuid"], by_id, child_line=line, session_id=session_id, prompt_id=prompt_id,
        )
        or ("promptId" in row and row["promptId"] != prompt_id)
        or (row.get("type") == "user" and not _claude_tool_result(row))
    )


def _claude_is_final(row: dict[str, Any]) -> bool:
    if row.get("type") == "assistant":
        return row["message"].get("stop_reason") == "end_turn"
    return row.get("type") == "user" and row.get("toolEndsTurn") is True


def _claude_message_id(row: dict[str, Any]) -> Any:
    return row["message"].get("id") if row.get("type") == "assistant" else None


def _claude_split_message_ok(rows: Records) -> bool:
    """Rows of one assistant message agree on `stop_reason` and `promptId`, each the parent of the next."""
    first = rows[0][1]
    return all(
        row["message"].get("stop_reason") == first["message"].get("stop_reason")
        and row.get("promptId") == first.get("promptId") and row.get("parentUuid") == previous["uuid"]
        for (_line, previous), (_next_line, row) in zip(rows, rows[1:])
    )


def _claude_logical_finals(turn: Records) -> Records | None:
    """Final rows, one per logical message; None when a final message split across rows is inconsistent.

    The CLI writes one row per content block of an assistant message (same `message.id`, observed with
    2.1.300 when a thinking block precedes the text); such a message ends at its last row.
    """
    groups: dict[str, Records] = {}
    for line, row in turn:
        if _identity(_claude_message_id(row)):
            groups.setdefault(row["message"]["id"], []).append((line, row))
    final_groups = [rows for rows in groups.values() if any(_claude_is_final(row) for _line, row in rows)]
    if not all(_claude_split_message_ok(rows) for rows in final_groups):
        return None
    singles = [(line, row) for line, row in turn if _claude_is_final(row) and not _identity(_claude_message_id(row))]
    return singles + [rows[-1] for rows in final_groups]


def _claude_next_parent(turn: Records, final_line: int, final_row: dict[str, Any], session_id: str, *, is_last: bool) -> str | None:
    """The id the next submitted turn must descend from: the final, or its one resume-padding row (never on the last turn)."""
    trailing = [row for line, row in turn if line > final_line]
    if not trailing:
        return final_row["uuid"]
    if is_last or len(trailing) != 1 or not _claude_resume_padding(trailing[0], final_row["uuid"], session_id):
        return None
    return trailing[0]["uuid"]


def _claude_turn_final(turn: Records, submitted: dict[str, Any], by_id, session_id: str, *, is_last: bool) -> tuple[int, str] | None:
    """(final line, id the next submitted turn must descend from) for a complete turn, else None."""
    if not all(_claude_row_in_lineage(line, row, submitted, by_id, session_id) for line, row in turn):
        return None
    finals = _claude_logical_finals(turn)
    if finals is None or len(finals) != 1:
        return None
    final_line, final_row = finals[0]
    if final_row.get("type") == "user" and _claude_structured_result(final_line, final_row, by_id) is None:
        return None
    next_parent = _claude_next_parent(turn, final_line, final_row, session_id, is_last=is_last)
    return None if next_parent is None else (final_line, next_parent)


def _claude_by_id(records: Records) -> dict[str, tuple[int, dict[str, Any]]]:
    by_id: dict[str, tuple[int, dict[str, Any]]] = {}
    for line, row in records:
        uuid = row.get("uuid")
        if _identity(uuid):
            if uuid in by_id:
                raise NativeStoreError("native message identity is duplicated")
            by_id[uuid] = (line, row)
    return by_id


def _claude_submitted(row: dict[str, Any]) -> bool:
    return row.get("type") == "user" and not _claude_tool_result(row)


def _claude_users(records: Records, expected_session_id: str) -> tuple[str, Records]:
    """The session id and its submitted (non-tool-result) user rows."""
    first = next((row for _line, row in records if _claude_submitted(row)), {})
    session_id = first.get("sessionId")
    if not _identity(session_id) or session_id != expected_session_id:
        raise NativeStoreError("native session identity does not match its store filename")
    session_rows = [(line, row) for line, row in records if row.get("sessionId") == session_id]
    users = [(line, row) for line, row in session_rows if _claude_submitted(row)]
    if any(row.get("type") == "assistant" for line, row in session_rows if line < users[0][0]):
        raise NativeStoreError("native assistant precedes the first submitted turn")
    return session_id, users


def _claude_follows(prior_final_id: object, line: int, submitted: dict[str, Any], by_id, session_id: str) -> bool:
    """The submitted row's parent is `prior_final_id` (None: a root), directly or via earlier promptless attachments.

    Session-start hooks and resumes write such a chain before the prompt (CLI 2.1.300); any other row breaks the link.
    """
    current = submitted.get("parentUuid")
    while _identity(current) and current != prior_final_id:
        parent = by_id.get(current)
        line, row = parent if parent is not None and parent[0] < line else (0, {})
        if (
            row.get("type") != "attachment" or not isinstance(row.get("attachment"), dict) or "promptId" in row
            or row.get("sessionId") != session_id or row.get("isSidechain", False) is not False
        ):
            return False
        current = row.get("parentUuid")
    return current == prior_final_id and (current is None or by_id[current][0] < line)


def _claude_links(line: int, submitted: dict[str, Any], prior_final_id: object, prompts: set[str], by_id, session_id: str) -> bool:
    """Fresh prompt and row identities, and the row follows the previous turn's final (or its padding)."""
    prompt_id = submitted.get("promptId")
    return (
        _identity(prompt_id) and _identity(submitted.get("uuid")) and prompt_id not in prompts
        and "parentUuid" in submitted and _claude_follows(prior_final_id, line, submitted, by_id, session_id)
    )


def _claude_turns(path: Path) -> tuple[str, Records, list[NativePosition | None]]:
    """Session id, submitted user rows, and per submitted turn its position (None: incomplete or unsupported)."""
    records = _read_jsonl(path)
    by_id = _claude_by_id(records)
    session_id, users = _claude_users(records, path.stem)
    positions: list[NativePosition | None] = []
    prior_final_id: object = None
    prompts: set[str] = set()
    for index, (start_line, submitted) in enumerate(users):
        final = None
        if _claude_links(start_line, submitted, prior_final_id, prompts, by_id, session_id):
            next_line = users[index + 1][0] if index + 1 < len(users) else len(records) + 1
            turn = [
                (line, row) for line, row in records
                if start_line < line < next_line and row.get("sessionId") == session_id and row.get("type") in {"assistant", "user"}
            ]
            final = _claude_turn_final(turn, submitted, by_id, session_id, is_last=index + 1 >= len(users))
            prompts.add(submitted["promptId"])
        positions.append(None if final is None else NativePosition(submitted["promptId"], final[0]))
        prior_final_id = _UNLINKABLE if final is None else final[1]
    return session_id, users, positions


def _claude_user_text(row: dict[str, Any]) -> str:
    message = row.get("message")
    return _texts(message.get("content")) if isinstance(message, dict) else ""


class _Claude:
    metadata_mode = ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value

    def __init__(self) -> None:
        self.home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")

    def locate(self, locator: str) -> NativeLocate:
        store = self.home / "projects"
        if not store.is_dir():
            return NativeLocate(None)
        return _unique_match(sorted(store.rglob(f"{_plain_locator(locator)}.jsonl")))

    def head(self, path: Path) -> NativeHead:
        session_id, _users, positions = _claude_turns(path)
        last = next((position for position in reversed(positions) if position is not None), None)
        return NativeHead(session_id, path, last, positions[-1] is None)

    def completed_turn(self, path: Path, *, after: NativePosition | None, prompt_marker: str) -> NativeTurn | None:
        _session_id, users, positions = _claude_turns(path)
        target = _successor(positions, after)
        if target is None:
            return None
        matching = [line for line, row in users if _has_marker(_claude_user_text(row), prompt_marker)]
        if matching != [users[-1][0]]:
            return None
        return NativeTurn(target, users[-1][0])


# --- Claude's interactive client: the two reads of a task turn (design provider_interactive_calls N5, N6, N9) ---

_INTERRUPT_MARKER = "[Request interrupted"


def claude_home(env: Mapping[str, str]) -> Path:
    """The config home of a client given `env`: its `CLAUDE_CONFIG_DIR`, else `.claude` under its `HOME`. Never the
    orchestrator's own environment."""
    if env.get("CLAUDE_CONFIG_DIR"):
        return Path(env["CLAUDE_CONFIG_DIR"])
    if not env.get("HOME"):
        raise NativeStoreError("the client's environment names neither CLAUDE_CONFIG_DIR nor HOME")
    return Path(env["HOME"]) / ".claude"


def claude_transcript(env: Mapping[str, str], session_id: str) -> Path | None:
    """The transcript `<home>/projects/*/<session id>.jsonl`; None while it does not exist (missing)."""
    found = _unique_match(sorted((claude_home(env) / "projects").glob(f"*/{_plain_locator(session_id)}.jsonl")))
    if found.ambiguous:
        raise NativeStoreError(f"two transcripts are named for session {session_id}")
    return found.path


def read_complete_lines(path: Path, cursor: int = 0) -> tuple[list[dict[str, Any]], int]:
    """The rows of the complete lines after byte `cursor`, and the cursor after the last of them. A line still being
    written is left for a later read; a line that is not a JSON object, or a file that cannot be read or has shrunk
    below the cursor, raises NativeStoreError."""
    try:
        with path.open("rb") as source:
            shrunk = os.fstat(source.fileno()).st_size < cursor
            source.seek(cursor)
            data = source.read()
    except OSError as error:
        raise NativeStoreError(f"native store {path} is unreadable: {error}") from error
    if shrunk:
        raise NativeStoreError(f"native store {path} is shorter than the bytes already read")
    complete = data[: data.rfind(b"\n") + 1]
    rows = [_parse_row(path, raw_line, f"line at byte {cursor}") for raw_line in complete.split(b"\n")[:-1]]
    return rows, cursor + len(complete)


@dataclass(frozen=True)
class ClaudeTurnFacts:
    """What the transcript rows say about the task turn: `ended`, whether an end marker (`turn_duration` or an
    interrupt marker) follows the task's prompt row; `typed_lines`, the texts of the lines a person submitted after
    it, in order (`typed` counts them); `peer`, the messages from other Claude sessions after it; `models`, the models
    the assistant rows name, in order of use."""

    ended: bool
    typed_lines: tuple[str, ...]
    peer: int
    models: tuple[str, ...]

    @property
    def typed(self) -> int:
        return len(self.typed_lines)


def _claude_interrupt(row: dict[str, Any]) -> bool:
    return _claude_submitted(row) and _claude_user_text(row).startswith(_INTERRUPT_MARKER)


def _claude_prompt(row: dict[str, Any]) -> bool:
    """A submitted user row that is not meta, sidechain, a compact summary or an interrupt marker."""
    flags = ("isMeta", "isSidechain", "isCompactSummary")
    return _claude_submitted(row) and not any(row.get(flag) for flag in flags) and not _claude_interrupt(row)


def _claude_end_marker(row: dict[str, Any]) -> bool:
    return (row.get("type"), row.get("subtype")) == ("system", "turn_duration") or _claude_interrupt(row)


def _claude_model(row: dict[str, Any]) -> str | None:
    message = row.get("message")
    model = message.get("model") if row.get("type") == "assistant" and isinstance(message, dict) else None
    return model if isinstance(model, str) else None


def _claude_absorbed_kind(row: dict[str, Any]) -> str | None:
    """The origin kind (`human`, `peer`, ...) of a prompt submitted while the turn ran and absorbed by it, None for
    any other row: Claude Code (seen from 2.1.302 to 2.1.336) writes such a prompt as a `queued_command` attachment
    row with `commandMode` `prompt`, not as a `user` row."""
    attachment = row.get("attachment") if row.get("type") == "attachment" else None
    if not isinstance(attachment, dict) or attachment.get("type") != "queued_command":
        return None
    origin = attachment.get("origin")
    kind = origin.get("kind") if isinstance(origin, dict) else None
    return kind if attachment.get("commandMode") == "prompt" and isinstance(kind, str) else None


def _claude_typed_text(content: Any) -> str:
    """A typed line's text: its `text` blocks as `_texts` reads them, any other block (a pasted image) left out."""
    if isinstance(content, list):
        content = [block for block in content if isinstance(block, dict) and block.get("type", "text") == "text"]
    return _texts(content)


def _claude_typed_line(row: dict[str, Any]) -> str | None:
    """The text of a row after the task's prompt row when it is a line a person submitted: a prompt that is no task
    notification and not from a peer, or a prompt absorbed mid-turn from a human; None for any other row."""
    if _claude_absorbed_kind(row) == "human":
        return _claude_typed_text(row["attachment"].get("prompt"))
    if _claude_prompt(row) and "<task-notification>" not in _claude_user_text(row) and row.get("turnOrigin") != "peer":
        message = row.get("message")
        return _claude_typed_text(message.get("content") if isinstance(message, dict) else None)
    return None


def claude_turn_facts(rows: Sequence[dict[str, Any]]) -> ClaudeTurnFacts:
    """The facts of the task turn over a transcript's rows in order; the task's prompt row is the first prompt."""
    start = next((index for index, row in enumerate(rows) if _claude_prompt(row)), len(rows))
    after = rows[start + 1:]
    prompts = [row for row in after if _claude_prompt(row) and "<task-notification>" not in _claude_user_text(row)]
    peer_rows = sum(row.get("turnOrigin") == "peer" for row in prompts)
    absorbed = [_claude_absorbed_kind(row) for row in after]
    typed = tuple(text for row in after if (text := _claude_typed_line(row)) is not None)
    models = tuple(dict.fromkeys(model for row in rows if (model := _claude_model(row)) is not None))
    return ClaudeTurnFacts(any(_claude_end_marker(row) for row in after), typed, peer_rows + absorbed.count("peer"),
                           models)


@dataclass(frozen=True)
class ClaudeRegistry:
    """Claude's per-process registry file of a client: `state` `present` (with its `sessionId` and `status`, which
    may be any value or None), `missing` or `unreadable`."""

    state: str
    session_id: str | None = None
    status: Any = None


def _in_group(pid: int, pgid: int) -> bool:
    try:
        return os.getpgid(pid) == pgid
    except (ProcessLookupError, PermissionError):
        return False


def read_claude_registry(env: Mapping[str, str], pgid: int) -> ClaudeRegistry:
    """The file of `<home>/sessions/` named for a pid in process group `pgid` (the client's), read once. Two such
    files, or one that is not a JSON object naming that pid and a string `sessionId`, are `unreadable`."""
    sessions = claude_home(env) / "sessions"
    try:
        names = os.listdir(sessions)
    except FileNotFoundError:
        return ClaudeRegistry("missing")
    pids = [int(name[:-5]) for name in names if name.endswith(".json") and name[:-5].isdigit()]
    ours = [pid for pid in pids if _in_group(pid, pgid)]
    if len(ours) != 1:
        return ClaudeRegistry("missing" if not ours else "unreadable")
    try:
        value = json.loads((sessions / f"{ours[0]}.json").read_bytes())
    except FileNotFoundError:
        return ClaudeRegistry("missing")
    except (OSError, ValueError):
        return ClaudeRegistry("unreadable")
    if not isinstance(value, dict) or value.get("pid") != ours[0] or not isinstance(value.get("sessionId"), str):
        return ClaudeRegistry("unreadable")
    return ClaudeRegistry("present", value["sessionId"], value.get("status"))


# --- Codex's interactive client: the rollout reads of a task turn (design provider_interactive_calls N5, N6, N9) ---

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
_CODEX_ENDS = ("task_complete", "turn_aborted")
_CODEX_AFTER_END_ITEMS = ("CommandExecution", "SubAgentActivity")


def codex_home(env: Mapping[str, str]) -> Path:
    """The Codex home of a client given `env`: its `CODEX_HOME`, else `.codex` under its `HOME`. Never the
    orchestrator's own environment."""
    if env.get("CODEX_HOME"):
        return Path(env["CODEX_HOME"])
    if not env.get("HOME"):
        raise NativeStoreError("the client's environment names neither CODEX_HOME nor HOME")
    return Path(env["HOME"]) / ".codex"


def _proc_session_tty(pid: str) -> tuple[int, int]:
    """The session id and `tty_nr` (0: no controlling terminal) of a process, from `/proc/<pid>/stat`."""
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[3]), int(fields[4])


def _fd_target(link: str) -> str:
    try:
        return os.readlink(link)
    except FileNotFoundError:  # the descriptor was closed after the listing: not held
        return ""


def _rollouts_held(sessions: str, session_id: int | None) -> dict[int, tuple[bool, frozenset[Path]]]:
    """By pid, whether the process has a controlling terminal and the `rollout-*.jsonl` files under the real path
    `sessions` it holds open; over the processes of session `session_id`, or of every process when None. A process
    whose `/proc` entries cannot be read (gone, or another user's) is skipped; a process holding none is left out."""
    held: dict[int, tuple[bool, frozenset[Path]]] = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            session, tty = _proc_session_tty(pid)
            descriptors = os.listdir(f"/proc/{pid}/fd") if session_id in (None, session) else []
            targets = [_fd_target(f"/proc/{pid}/fd/{fd}") for fd in descriptors]
        except OSError:
            continue
        rollouts = frozenset(
            Path(t) for t in targets if t.startswith(sessions + os.sep) and Path(t).match("rollout-*.jsonl"))
        if rollouts:
            held[int(pid)] = (tty != 0, rollouts)
    return held


def codex_held_rollouts(env: Mapping[str, str], session_id: int) -> dict[int, frozenset[Path]]:
    """By pid, the real paths of the rollouts under `<home>/sessions/` that each process of session `session_id` (the
    client's: its pane leader's pid) holds open, read from `/proc/<pid>/fd`. Pids holding none are left out."""
    held = _rollouts_held(os.path.realpath(codex_home(env) / "sessions"), session_id)
    return {pid: rollouts for pid, (_terminal, rollouts) in held.items()}


@dataclass(frozen=True)
class CodexThreadFacts:
    """What one rollout's rows say. Identity from its `session_meta` (`id`, `session_id`, `cwd`, `timestamp`,
    `originator`; `root` when `id` equals `session_id`); `task_ended`, whether a turn end (`task_complete` or
    `turn_aborted`) follows the first `UserMessage` item; `at_rest` (design N5): the last `task_started` has an end
    with its `turn_id`, and every line after the last such end is a `thread_settings_applied` or the `item_completed`
    of a `CommandExecution` or `SubAgentActivity`; `named_threads`, the `agent_thread_id` values of its
    `SubAgentActivity` items; `typed_lines`, the texts of its `UserMessage` items after the first (the task's), in
    order, `""` for an item with no text it can read; `models`, the `turn_context` models in order of use."""

    id: str
    session_id: Any
    cwd: Any
    timestamp: Any
    originator: Any
    root: bool
    task_ended: bool
    at_rest: bool
    named_threads: tuple[str, ...]
    typed_lines: tuple[str, ...]
    models: tuple[str, ...]


def _codex_header(path: Path, row: dict[str, Any]) -> dict[str, Any]:
    payload = row.get("payload")
    thread_id = payload.get("id") if row.get("type") == "session_meta" and isinstance(payload, dict) else None
    if not isinstance(thread_id, str) or not _UUID.fullmatch(thread_id) or not path.name.endswith(f"-{thread_id}.jsonl"):
        raise NativeStoreError(f"rollout {path} does not begin with a session_meta whose UUID id is its file name's")
    return payload


def _codex_item_type(kind: str, payload: dict[str, Any]) -> Any:
    item = payload.get("item")
    return item.get("type") if kind == "item_completed" and isinstance(item, dict) else None


def _codex_quiet_after_end(row: dict[str, Any]) -> bool:
    """A line that may follow a turn's end with the rollout still at rest (design N5's allowlist)."""
    payload = row.get("payload")
    if row.get("type") != "event_msg" or not isinstance(payload, dict):
        return False
    kind = payload.get("type")
    return kind == "thread_settings_applied" or _codex_item_type(kind, payload) in _CODEX_AFTER_END_ITEMS


def _codex_at_rest(rows: Sequence[dict[str, Any]], events: Events) -> bool:
    starts = [(line, payload["turn_id"]) for line, kind, payload in events if kind == "task_started"]
    if not starts:
        return False
    start, turn = starts[-1]
    ends = [line for line, kind, payload in events if kind in _CODEX_ENDS and line > start and payload["turn_id"] == turn]
    return bool(ends) and all(_codex_quiet_after_end(row) for row in rows[ends[-1]:])


def _strings(values: Any) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if isinstance(value, str)))


def codex_thread_facts(path: Path, rows: Sequence[dict[str, Any]]) -> CodexThreadFacts | None:
    """The facts of the rollout at `path` over its rows in order (`read_complete_lines` from byte 0 on); None while it
    has no complete line. A first line that is not a `session_meta` with a UUID `id` equal to the file name's, or a
    `task_started`, `task_complete` or `turn_aborted` with no string `turn_id`, raises NativeStoreError."""
    if not rows:
        return None
    header = _codex_header(path, rows[0])
    events = _codex_events(list(enumerate(rows, start=1)))
    if any(kind in ("task_started", *_CODEX_ENDS) and not isinstance(p.get("turn_id"), str) for _, kind, p in events):
        raise NativeStoreError(f"rollout {path} has a turn event with no string turn_id")
    messages = [(line, payload) for line, kind, payload in events if _codex_item_type(kind, payload) == "UserMessage"]
    users = [line for line, _payload in messages]
    agents = (p["item"].get("agent_thread_id") for _, kind, p in events if _codex_item_type(kind, p) == "SubAgentActivity")
    contexts = (row["payload"] for row in rows if row.get("type") == "turn_context" and isinstance(row.get("payload"), dict))
    models = (context.get("model") for context in contexts)
    return CodexThreadFacts(
        header["id"], header.get("session_id"), header.get("cwd"), header.get("timestamp"), header.get("originator"),
        root=header["id"] == header.get("session_id"),
        task_ended=bool(users) and any(kind in _CODEX_ENDS and line > users[0] for line, kind, _ in events),
        at_rest=_codex_at_rest(rows, events),
        named_threads=_strings(agents),
        typed_lines=tuple(_codex_user_text(payload) or "" for _line, payload in messages[1:]),
        models=_strings(models),
    )


def _codex_utc(stamp: Any) -> float:
    """A `session_meta.timestamp` as seconds since the epoch; a time with no zone is read as UTC."""
    try:
        moment = datetime.fromisoformat(stamp)
    except (TypeError, ValueError) as error:
        raise NativeStoreError(f"rollout timestamp {stamp!r} is not an ISO time") from error
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def _codex_recent_header(path: Path, since: float) -> dict[str, Any] | None:
    """The `session_meta` payload on the first complete line of a rollout last written since about `since`; None for
    an older file, a file gone since the listing and one with no complete first line yet. A first line that is not
    JSON, or not a `session_meta` of the file's own UUID id, raises NativeStoreError: a header of a changed format
    fails the check (design N5). Nothing past the first line is read, so a later line of another session's rollout
    cannot fail it."""
    # ponytail: the written-time screen spares parsing the whole store; a header stamped at or after `since - 1` was
    # written after `since - 2`, which also covers the file system's clock coarseness
    try:
        if path.stat().st_mtime < since - 2:
            return None
        with path.open("rb") as source:
            first = source.readline()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise NativeStoreError(f"native store {path} is unreadable: {error}") from error
    if not first.endswith(b"\n"):
        return None
    row = _parse_row(path, first, "first line")
    return _codex_header(path, row)


def _codex_candidate(header: dict[str, Any], directory: str, since: float, claimed: Collection[str]) -> bool:
    """A root TUI thread of `directory` stamped at or after `since - 1` (a timestamp of whole seconds reads up to a
    second early) whose id is not in `claimed`. A timestamp that cannot be read counts: the rollout may be the
    client's own, and the check fails closed."""
    cwd = header.get("cwd")
    if header["id"] != header.get("session_id") or header.get("originator") != "codex-tui" or header["id"] in claimed:
        return False
    if not isinstance(cwd, str) or os.path.realpath(cwd) != directory:
        return False
    try:
        return _codex_utc(header.get("timestamp")) >= since - 1
    except NativeStoreError:
        return True


def codex_rollouts_created_since(
    env: Mapping[str, str], cwd: Path, since: float, claimed: Collection[str],
) -> list[Path]:
    """The rollouts under `<home>/sessions/` that a TUI client may have started for a launch in `cwd` at wall-clock
    time `since` (design N5, the check before a headless run): roots with `originator` `codex-tui`, whose `cwd` is
    `cwd` (real paths compared) and whose `session_meta.timestamp`, read as UTC, is at or after `since - 1` or cannot
    be read; less those whose id is in `claimed`. Rollouts a live process with a controlling terminal holds open are
    left out before any is read, and of the rest only each recent file's header is read (`_codex_recent_header`,
    which raises NativeStoreError for a header it does not recognise)."""
    sessions = codex_home(env) / "sessions"
    from_terminal = {
        path for terminal, rollouts in _rollouts_held(os.path.realpath(sessions), None).values() if terminal
        for path in rollouts
    }
    directory = os.path.realpath(cwd)
    found = []
    for path in sorted(sessions.rglob("rollout-*.jsonl")):
        if Path(os.path.realpath(path)) in from_terminal:
            continue
        header = _codex_recent_header(path, since)
        if header is not None and _codex_candidate(header, directory, since, claimed):
            found.append(path)
    return found


def native_store_adapter(metadata_mode: str | None) -> NativeStoreAdapter | None:
    """Select the store reader structurally from the template's metadata mode."""
    from .native_store_pi import PiNativeStore

    for adapter in (_Codex, _Claude, PiNativeStore):
        if metadata_mode == adapter.metadata_mode:
            return adapter()
    return None
