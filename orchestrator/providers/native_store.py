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
import re
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .adapters import owner_for_mode
from .types import ProviderSessionMetadataMode

PI_CHECKPOINT_MAX_BYTES = 4 * 1024 * 1024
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
    session_id: str | None = None
    checkpoint: dict[str, str | int] | None = None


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


def _read_jsonl(path: Path, *, require_complete: bool = False, raw: bytes | None = None) -> Records:
    try:
        if raw is None:
            raw = path.read_bytes()
    except OSError as error:
        raise NativeStoreError(f"native store {path} is unreadable: {error}") from error
    if require_complete and not raw.endswith(b"\n"):
        raise NativeStoreError(f"native store {path} ends in an incomplete line")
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


def supports_correlated_turn(metadata_mode: str | None) -> bool:
    """Whether this store format retains a native request key for replayable text evidence."""
    return metadata_mode == ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value


def native_store_adapter(metadata_mode: str | None) -> NativeStoreAdapter | None:
    """Select the store reader structurally from the template's metadata mode."""
    if metadata_mode not in {ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
                             ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
                             ProviderSessionMetadataMode.PI_JSON_STDOUT.value}:
        return None
    return owner_for_mode(metadata_mode).require().native_store(metadata_mode)


def __getattr__(name: str):
    if name in {"ClaudeRegistry", "ClaudeTurnFacts", "CodexThreadFacts", "claude_home", "claude_transcript",
                "claude_turn_facts", "codex_held_rollouts", "codex_home", "codex_rollouts_created_since",
                "codex_thread_facts", "read_claude_registry"}:
        from .bundled import store

        return getattr(store, name)
    raise AttributeError(name)
