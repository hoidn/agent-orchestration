"""The `rebased` record (C10): a journal read row by row under the program that wrote each row.

A row's program is the number of complete `rebased` records before it. The reducer holds the site tables of the
run's programs in lineage order (the first program's, then one per record) and moves to the next table at each
record. `Lineage.class_at` answers for any historical row by the row's own offset, never by its identity's latest
row: an identity can change class across a record.

Depends on: `memo_reducer` (row validators) and `memo_reducer_agents` (the agent rule of C8). Pure: the loaders
(`authority.py`, `memo.read_memo`) find and verify the programs and pinned source ancestry.
"""

from __future__ import annotations

import bisect
from collections.abc import Mapping
from dataclasses import dataclass

from . import memo_reducer_agents as agents
from .live_interaction import LiveSiteClasses
from .memo_reducer import (
    _CLASSES, _DYNAMIC_INDEX, _decode_line, _digest, _finite_time, _inconsistent, _shape, JournalEntry, class_in,
    is_coordinator_class,
)

_SITE_CLASSES = _CLASSES | {"lead_scope"}

_FIELDS = {"record", "program_digest", "from_offset", "time"}
_SOURCE_FIELDS = {"parent_source_revision", "source_revision"}


def class_at(tables, record_offsets, offset: int, identity: str) -> str:
    """The class of the row at `offset`: its identity in the table of the program in force when it was written."""
    kind = class_in(tables[bisect.bisect_right(record_offsets, offset)], identity)
    if kind not in _CLASSES:
        raise _inconsistent(f"identity does not resolve to a checked effect site: {identity}")
    return kind


@dataclass(frozen=True, slots=True)
class Lineage:
    """Site tables in lineage order and the offsets of the `rebased` records between them."""

    tables: tuple[Mapping[str, str], ...]
    record_offsets: tuple[int, ...]

    def class_at(self, offset: int, identity: str) -> str:
        # `class_at` inlined, in one frame: views call this once per identity per published view.
        table = self.tables[bisect.bisect_right(self.record_offsets, offset)] if self.record_offsets else self.tables[0]
        kind = table.get(identity) or table.get(_DYNAMIC_INDEX.sub("[*]", identity))
        if kind not in _CLASSES:
            raise _inconsistent(f"identity does not resolve to a checked effect site: {identity}")
        return kind

    def keeps_class(self, offset: int, identity: str) -> bool:
        """Whether the row at `offset` has the class the last program gives its identity (none: False)."""
        return not self.record_offsets or self.class_at(offset, identity) == class_in(self.tables[-1], identity)


def checked_tables(site_classes: Mapping[str, str], earlier) -> tuple[dict[str, str], ...]:
    """The earlier programs' tables in order, then the caller's (the current program's), each well formed."""
    tables = (*earlier, site_classes)
    if any(not isinstance(table, Mapping) or any(
            not isinstance(site, str) or not site or not isinstance(kind, str) or kind not in _SITE_CLASSES
            for site, kind in table.items()) for table in tables):
        raise _inconsistent("checked site table is malformed")
    return tuple(table.copy() if isinstance(table, LiveSiteClasses) else dict(table) for table in tables)


def fold_continues(cached, reducer) -> bool:
    """A saved fold continues only under the very tables it was folded with, at the same positions."""
    used = len(cached.record_offsets) + 1
    tables = reducer.tables[:used]
    previous = cached.tables[:used]
    return tables == previous and all(
        getattr(one, "authority", None) == getattr(two, "authority", None) for one, two in zip(tables, previous)
    )


def source_switch(row) -> bool:
    """Validate the record shape before selecting the offline or pinned source rules."""
    source = bool(_SOURCE_FIELDS & row.keys())
    _shape(row, _FIELDS | _SOURCE_FIELDS if source else _FIELDS)
    _digest(row["program_digest"], "program_digest")
    _finite_time(row["time"])
    if source:
        for field in _SOURCE_FIELDS:
            _digest(row[field], field)
        if row["from_offset"] is not None or row["source_revision"] == row["parent_source_revision"]:
            raise _inconsistent("source switch requires a new pinned revision and full retention")
    return source


def apply_rebased(reducer, entry) -> None:
    """Apply a checked cut as a C8 range does, then switch tables."""
    row = entry.data
    index = len(reducer.record_offsets) + 1
    if index >= len(reducer.tables):
        raise _inconsistent("rebased record names a program whose site table was not supplied")
    cut = row["from_offset"]
    if cut is not None:
        _check_cut(reducer, cut)
        reducer.active = {identity: item for identity, item in reducer.active.items() if item.offset < cut}
        reducer.pending = {identity: item for identity, item in reducer.pending.items() if item.offset < cut}
        reducer.suspensions = {i: item for i, item in reducer.suspensions.items() if i in reducer.pending}
    reducer.record_offsets.append(entry.offset)
    reducer.site_classes = reducer.tables[index]
    for identity, kept in (*reducer.active.items(), *reducer.pending.items()):
        if class_in(reducer.site_classes, identity) != reducer.class_at(kept.offset, identity):
            error = _inconsistent(f"kept effect is not a site of the new program with the same class: {identity}")
            error.identity = identity
            raise error
    reducer.terminal = None


def _check_cut(reducer, cut) -> None:
    kept = (*reducer.active.values(), *reducer.pending.values())
    if type(cut) is not int or not any(item.offset == cut for item in kept):
        raise _inconsistent("rebased cut is neither an active commit nor a pending start")
    if any(item.offset >= cut and is_coordinator_class(item.data["effect_class"]) for item in reducer.active.values()):
        raise _inconsistent("rebased cut covers a committed coordinator")
    agents.check_invalidation_cut(reducer, cut)
    from .memo_reducer_observer import check_cut
    check_cut(reducer, cut)


def rebased_records(raw: bytes, start: int = 0) -> list[tuple[int, str]]:
    return [(entry.offset, entry.data["program_digest"]) for entry in rebased_entries(raw, start)]


def rebased_entries(raw: bytes, start: int = 0) -> list[JournalEntry]:
    """The complete `rebased` records from byte `start` onward, in journal order.

    Only lines holding the text `rebased` are decoded, so a journal without it costs one scan; a torn tail is not a
    record (M3). The digest is checked before any caller turns it into a file name. A caller passes `start` only
    when it knows the bytes before it hold no record.
    """
    records, at = [], raw.find(b"rebased", start)
    while at != -1:
        start, end = raw.rfind(b"\n", 0, at) + 1, raw.find(b"\n", at)
        if end == -1:
            break
        row = _decode_line(raw[start:end + 1], start)
        if row.get("record") == "rebased":
            source_switch(row)
            records.append(JournalEntry(start, end + 1, row))
        at = raw.find(b"rebased", end)
    return records


def lineage_digests(header_digest: str, named: list[str]) -> list[str]:
    """The first program's digest, then each record's; a record naming the program in force is refused."""
    digests = [header_digest]
    for digest in named:
        if digest == digests[-1]:
            raise _inconsistent("rebased record names the program already in force")
        digests.append(digest)
    return digests


def current_program_digest(raw: bytes, header_digest: str) -> str:
    """The run's current program: the one the last complete `rebased` record names, else the header's."""
    return lineage_digests(header_digest, [digest for _offset, digest in rebased_records(raw)])[-1]
