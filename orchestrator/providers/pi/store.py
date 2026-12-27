"""Read-only Pi v3 session lineage and completed-turn evidence."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import os
import re
from pathlib import Path

from ..._common.safe_tree import SafeTreeError, walk_regular_files
from ...workflow.workspace_files import WorkspaceFiles
from ..native_store import (PI_CHECKPOINT_MAX_BYTES, NativeHead, NativeLocate, NativePosition, NativeStoreError, NativeTurn,
                           _has_marker, _read_jsonl, _successor, _texts, _unique_match)
from ..types import ProviderSessionMetadataMode

_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_METADATA = {"thinking_level_change", "model_change", "compaction", "branch_summary", "custom", "label",
             "session_info", "context_edit", "usage"}


def pi_session_root() -> Path:
    """Pin launches and reads to the same root, overriding Pi's settings-file sessionDir."""
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi" / "agent")
    return Path(os.environ.get("PI_CODING_AGENT_SESSION_DIR") or agent / "sessions").absolute()


def _identity(value) -> bool:
    return isinstance(value, str) and bool(value) and not any(c.isspace() for c in value)


def _lineage(path: Path, *, require_complete=False, raw=None):
    records = _read_jsonl(path, require_complete=require_complete, raw=raw)
    header = records[0][1]
    if header.get("type") != "session" or type(header.get("version")) is not int or header["version"] != 3 \
            or not isinstance(header.get("id"), str) or not _UUID.fullmatch(header["id"]):
        raise NativeStoreError("Pi native session identity or version is unsupported")
    suffix = re.search(r"_([0-9a-f-]{36})$", path.stem)
    if suffix and suffix[1] != header["id"]:
        raise NativeStoreError("Pi native filename and session identity differ")
    by_id = _entries(records[1:])
    active = []
    key = records[-1][1]["id"] if len(records) > 1 else None
    while key is not None:
        line, row = by_id[key]
        active.append((line, row))
        key = row["parentId"]
    return header["id"], records, list(reversed(active))


def _entries(records):
    by_id = {}
    for line, row in records:
        key, parent = row.get("id"), row.get("parentId")
        if not _identity(key) or key in by_id or "parentId" not in row:
            raise NativeStoreError("Pi native entry identity or ancestry is unsupported")
        if parent is not None and (not _identity(parent) or parent not in by_id):
            raise NativeStoreError("Pi native entry parent is missing or out of order")
        kind = row.get("type")
        if not isinstance(kind, str) or kind not in _METADATA | {"message", "custom_message"}:
            name = kind[:64] if isinstance(kind, str) else type(kind).__name__
            raise NativeStoreError(f"Pi native entry type {name!r} is unsupported at line {line}")
        if kind == "context_edit":
            _check_context_edit(row, by_id)
        _check_summary(row, by_id)
        by_id[key] = (line, row)
    return by_id


def _check_context_edit(row, by_id):
    """Check the edit while preserving the original turn and tool evidence."""
    target = row.get("targetId")
    key = row["parentId"]
    while key is not None and key != target:
        key = by_id[key][1]["parentId"]
    if key is None:
        raise NativeStoreError("Pi context edit target is not on its branch")
    source = by_id[key][1]
    if source["type"] != "custom_message" and _message(source)["role"] not in ("user", "assistant", "toolResult"):
        raise NativeStoreError("Pi context edit target is not editable")
    if "replacement" in row and row["replacement"] is None:
        return
    replacement = row.get("replacement")
    if not isinstance(replacement, dict) or not isinstance(replacement.get("content"), (str, list)):
        raise NativeStoreError("Pi context edit replacement is missing or invalid")


def _check_summary(row, by_id):
    reference = {"compaction": "firstKeptEntryId", "branch_summary": "fromId"}.get(row["type"])
    if reference is None:
        return
    key = row.get(reference)
    root_branch = row["type"] == "branch_summary" and key == "root"
    if not _identity(key) or (key not in by_id and not root_branch) or not isinstance(row.get("summary"), str):
        raise NativeStoreError("Pi native summary reference or content is unsupported")


def _assistant(message, pending: set[str]) -> bool:
    content = message.get("content")
    if not isinstance(content, list) or not all(isinstance(block, dict) for block in content):
        raise NativeStoreError("Pi native assistant content is unsupported")
    for block in content:
        if block.get("type") == "toolCall":
            key = block.get("id")
            if not _identity(key) or key in pending:
                raise NativeStoreError("Pi native tool identity is unsupported")
            pending.add(key)
    return message.get("stopReason") == "stop" and not pending


def _message(row):
    message = row.get("message")
    if row["type"] != "message" or not isinstance(message, dict):
        raise NativeStoreError("Pi native message is unsupported")
    if message.get("role") not in ("system", "user", "assistant", "toolResult"):
        raise NativeStoreError("Pi native message role is unsupported")
    return message


def _completed(turn):
    pending = set()
    position = None
    for line, row in turn[1:]:
        if row["type"] in _METADATA:
            if position is not None:
                position = NativePosition(row["id"], line)
            continue
        message = _message(row)
        if message["role"] == "assistant":
            position = NativePosition(row["id"], line) if _assistant(message, pending) else None
        elif message["role"] == "toolResult":
            key = message.get("toolCallId")
            if not _identity(key) or key not in pending:
                raise NativeStoreError("Pi native tool result has no pending call")
            pending.remove(key)
            position = None
        else:
            raise NativeStoreError("Pi native turn contains another user")
    return position


def _turns(active):
    """One completed position per submitted user on the active branch, including metadata at its end."""
    turns = []
    for line, row in active:
        if row["type"] in _METADATA:
            if turns:
                turns[-1].append((line, row))
            continue
        message = _message(row)
        if message["role"] == "system":
            continue
        if message["role"] == "user":
            turns.append([])
        if not turns:
            raise NativeStoreError("Pi native response has no submitted user")
        turns[-1].append((line, row))
    completed = [_completed(turn) for turn in turns]
    users = [turn[0][0] for turn in turns]
    return completed, users, bool(active) and (not completed or completed[-1] is None)


def _submitted_text(row):
    message = row.get("message")
    if row.get("type") != "message" or not isinstance(message, dict) or message.get("role") != "user":
        return ""
    return _texts(message.get("content"))


class PiNativeStore:
    metadata_mode = ProviderSessionMetadataMode.PI_JSON_STDOUT.value

    def __init__(self):
        self.home = pi_session_root()

    def locate(self, locator: str) -> NativeLocate:
        if not isinstance(locator, str) or not _UUID.fullmatch(locator):
            raise NativeStoreError("Pi native locator is not a canonical session UUID")
        return _unique_match(sorted(self.home.rglob(f"*_{locator}.jsonl")))

    def head(self, path: Path) -> NativeHead:
        locator, _records, active = _lineage(path)
        completed, _users, opened = _turns(active)
        return NativeHead(locator, path, next((p for p in reversed(completed) if p is not None), None), opened)

    def completed_turn(self, path: Path, *, after: NativePosition | None, prompt_marker: str) -> NativeTurn | None:
        facts = self._completed_successor(path, after=after, prompt_marker=prompt_marker)
        return None if facts is None else facts[0]

    def _snapshot(self, path: Path):
        """Bind the complete bytes to the original store location and file identity."""
        with closing(WorkspaceFiles(self.home)) as files, files.open_read(path) as source:
            before = os.fstat(source.fileno())
            raw = source.read(PI_CHECKPOINT_MAX_BYTES + 1)
            after = os.fstat(source.fileno())
            if (before.st_nlink != 1 or before.st_size != len(raw) or len(raw) > PI_CHECKPOINT_MAX_BYTES
                    or before.st_ctime_ns != after.st_ctime_ns or not raw.endswith(b"\n")):
                raise NativeStoreError("Pi checkpoint lacks a stable, bounded regular file")
            location = os.fsencode(path) + f"\0{before.st_dev}:{before.st_ino}:{before.st_ctime_ns}".encode()
            return raw, {"size": len(raw), "digest": "sha256:" + sha256(raw).hexdigest(),
                         "location": "sha256:" + sha256(location).hexdigest()}

    def checked_checkpoint(self, proof, *, after, prior_checkpoint, marker, prompt, result_digest):
        """Recheck the whole current head. Never search for an earlier prefix."""
        locator = proof["locator"]
        if not _UUID.fullmatch(locator):
            raise NativeStoreError("Pi checkpoint has an invalid locator")
        with closing(WorkspaceFiles(self.home)) as files:
            matches = [self.home / row.relative_path for row in walk_regular_files(files.root_fd,
                       max_depth=8, max_entries=10000) if row.relative_path.endswith(f"_{locator}.jsonl")]
        if len(matches) != 1:
            raise NativeStoreError("Pi checkpoint is missing or ambiguous")
        path = matches[0]
        raw, checkpoint = self._snapshot(path)
        if checkpoint != proof["checkpoint"] or not _matches_predecessor(raw, after, prior_checkpoint):
            raise NativeStoreError("Pi checkpoint has changed")
        facts = self._completed_successor(path, after=after, prompt_marker=marker, raw=raw,
                                          checkpoint=checkpoint, expected_id=locator)
        if facts is None:
            raise NativeStoreError("Pi checkpoint has no matching successor")
        turn, messages = facts
        if (turn.checkpoint is None or turn.position.record() != proof["position"] or len(messages) != 2
                or not _matches_prompt(_texts(messages[0]["content"]), prompt)
                or _message_digest(_reply_text(messages[1])) != result_digest):
            raise NativeStoreError("Pi checkpoint disagrees with the committed turn")
        return raw

    def completed_reply(self, path: Path, *, after: NativePosition | None, prompt_marker: str,
                        session_id: str | None = None, prior_checkpoint=None):
        """Return the exact final text of one tool-free, closed successor."""
        raw = checkpoint = None
        if session_id is not None:
            try:
                raw, checkpoint = self._snapshot(path)
                if not _matches_predecessor(raw, after, prior_checkpoint):
                    checkpoint = None
            except (OSError, SafeTreeError, ValueError):
                # Missing optional evidence must not interrupt ordinary completion.
                pass
        facts = self._completed_successor(path, after=after, prompt_marker=prompt_marker, raw=raw,
                                          checkpoint=checkpoint, expected_id=session_id)
        if facts is None:
            return None
        turn, (_, *messages) = facts
        text = _reply_text(messages[0]) if len(messages) == 1 else None
        return None if text is None else (turn, text)

    def scoped_reply(self, path: Path, *, after, prompt_marker, raw, diagnostics, session_id):
        from .scoped_lead import checked_proposals

        facts = self._completed_successor(path, after=after, prompt_marker=prompt_marker,
                                          session_id=session_id)
        if facts is None:
            return None
        turn, messages = facts
        proposals = checked_proposals(raw, diagnostics, messages, session_id)
        text = _reply_text(messages[-1])
        return None if text is None or proposals is None else (turn, text, proposals)

    def _completed_successor(self, path, *, after, prompt_marker, session_id=None, raw=None,
                             checkpoint=None, expected_id=None):
        locator, records, active = _lineage(path, require_complete=session_id is not None, raw=raw)
        if (expected_id or session_id) and locator != (expected_id or session_id):
            return None
        completed, users, opened = _turns(active)
        target = None if opened else _successor(completed, after)
        matches = [line for line, row in records if _has_marker(_submitted_text(row), prompt_marker)]
        if target is None or len(matches) != 1 or matches[0] != users[-1]:
            return None
        start = matches[0] - 1
        if session_id is not None:
            start = 0 if after is None else after.end_line
        messages = [_message(row) for line, row in active if line > start and row["type"] == "message"]
        if checkpoint is not None and not _eligible_history(records, active, target):
            checkpoint = None
        return NativeTurn(target, matches[0], checkpoint=checkpoint), messages


def _matches_predecessor(raw, after, checkpoint):
    """Only certify a continuation when it preserves the prior closed bytes."""
    if after is None:
        return checkpoint is None
    if checkpoint is None:
        return False
    prefix = raw[:checkpoint["size"]]
    return (prefix.endswith(b"\n") and len(prefix.splitlines()) == after.end_line
            and "sha256:" + sha256(prefix).hexdigest() == checkpoint["digest"])


def _matches_prompt(submitted, prompt):
    # Pi 1.10.0 can omit one final LF from the submitted user message.
    return submitted == prompt or (prompt.endswith("\n") and submitted == prompt[:-1])


def _message_digest(text):
    return "sha256:" + sha256(text.encode()).hexdigest() if text else None


def _eligible_history(records, active, target):
    """Require the whole file to be the closed, linear, tool-free branch."""
    if len(active) != len(records) - 1 or target.end_line != len(records):
        return False
    for _, row in active:
        if row["type"] == "message":
            message = _message(row)
            if message["role"] == "assistant" and (message.get("stopReason") != "stop" or not _reply_text(message)):
                return False
            if message["role"] == "toolResult" or message.get("toolsAdded"):
                return False
        elif row["type"] not in {"model_change", "thinking_level_change", "session_info", "usage", "custom"}:
            return False
    return True


def _reply_text(message):
    if message["role"] != "assistant":
        return None
    content = message["content"]
    if not isinstance(content, list) or any(not isinstance(block, dict) or block.get("type") not in ("text", "thinking")
                                            for block in content):
        return None
    parts = [block.get("text") for block in content if block.get("type") == "text"]
    return "".join(parts) if parts and all(isinstance(part, str) for part in parts) else None
