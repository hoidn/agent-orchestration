"""Strict journal reduction and append-only invalidation for evaluated runs."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import time
from typing import Any, Iterator

from orchestrator.run_lock import RunAlreadyActiveError, run_writer_lock
from orchestrator.workflow.workspace_files import WorkspaceFiles
from .memo_reducer import (
    MemoError,
    JournalEntry,
    MemoSnapshot,
    _DYNAMIC_INDEX,  # noqa: F401 (compatibility re-export)
    known_record,
    _implementation_files,
    _inconsistent,
    _json_value,
    is_coordinator_class,
    reduce_memo,
)
from .memo_reducer_lineage import current_program_digest, lineage_digests, rebased_entries


def _read_bytes(path: Path, run_files: WorkspaceFiles | None = None) -> bytes:
    if run_files is not None:
        try:
            return run_files.read(path)
        except OSError as exc:
            raise _inconsistent(f"memo journal cannot be opened: {exc}") from exc
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise _inconsistent(f"memo journal cannot be opened: {exc}") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _inconsistent("memo journal is not a regular file")
        chunks: list[bytes] = []
        while chunk := os.read(fd, 1024 * 1024):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def read_memo(path: Path, site_classes: Mapping[str, str], *, run_files: WorkspaceFiles | None = None,
              authority=None) -> MemoSnapshot:
    """Read a journal snapshot without locking, repairing, or reconciling it.

    `site_classes` is the current program's table. A journal with `rebased` records is reduced with the tables of
    the earlier programs too, each from the artifact beside the journal, verified to its name (C10).
    A checked scope site requires the verified run authority even before the first scope record.
    """
    path = Path(path)
    raw = _read_bytes(path, run_files)
    records = rebased_entries(raw, _unscanned(raw))
    earlier = ()
    if records:
        *earlier, site_classes = _lineage_tables(path.parent, records, site_classes, run_files)
    source_switch = bool(records and "source_revision" in records[-1].data)
    if authority is None and (source_switch or any(
            getattr(table, "authority", None) and (table.authority.scope_origins or table.authority.timing_sites or table.authority.timers)
            for table in (site_classes, *earlier))):
        authority = _load_live_authority(path.parent, raw, site_classes, run_files)
    return reduce_memo(raw, site_classes, earlier, run=path.parent.name, authority=authority)


def _load_live_authority(root, raw, sites, files):
    from .authority import HEADER_FILENAME, PROGRAM_FILENAME, _read_file, load_run_authority_from_bytes

    def read(name):
        return _read_file(root / name, files)

    authority = load_run_authority_from_bytes(root, header_bytes=read(HEADER_FILENAME),
        program_bytes=read(PROGRAM_FILENAME), memo_bytes=raw, read_artifact=read)
    if authority.program.digest != sites.authority.revision:
        raise _inconsistent("live journal does not end at the caller's checked program")
    return authority


def _unscanned(raw: bytes) -> int:
    """Where a `rebased` record can begin: after the process's last fold, when that fold met none.

    `read_memo` runs at every effect start; without this, a run that never switched program would rescan its whole
    journal each time. The fold reduced exactly `cached[1]`, and any record there is in its `record_offsets`.
    """
    from . import memo_reducer
    cached = memo_reducer._LAST
    if cached is not None and not cached[0].record_offsets and raw.startswith(cached[1]):
        return len(cached[1])
    return 0


# A program's site table is a pure function of its verified digest. Each run root verifies its own copy once per
# process (key: run root, digest), so a second run root in the same process (the REPL) never borrows another's
# check. Process state like `memo_reducer._LAST`: tests reset both (tests/memo_fold_guard.py).
_TABLES: dict[tuple[str, str], dict[str, str]] = {}


def _site_table(root: Path, digest: str, load) -> dict[str, str]:
    key = (os.fspath(root), digest)
    if key not in _TABLES:
        from .machine import site_classes
        _TABLES[key] = site_classes(load())
    return _TABLES[key]


def _lineage_tables(root: Path, records, site_classes, run_files) -> tuple[dict[str, str], ...]:
    """Verified lineage tables through the current program, checked against the caller's mapping."""
    from .authority import PROGRAM_FILENAME, _read_file, load_run_header, verified_program

    header = load_run_header(root, run_files=run_files)
    editable = "source_revision" in header
    if any(("source_revision" in entry.data) != editable for entry in records):
        raise _inconsistent("journal mixes ordinary rebases and pinned source authority")
    digests = lineage_digests(header["program_digest"], [entry.data["program_digest"] for entry in records])
    read = lambda name: _read_file(root / name, run_files)  # noqa: E731
    first = lambda: verified_program(read, digests[0], PROGRAM_FILENAME)  # noqa: E731
    tables = [_site_table(root, digests[0], first),
              *(_site_table(root, digest, lambda d=digest: verified_program(read, d)) for digest in digests[1:])]
    supplied = getattr(site_classes, "authority", None)
    if tables[-1] != dict(site_classes) or _checked_revision_changed(header, tables, supplied):
        raise _inconsistent("journal's rebased records do not end at the caller's program")
    return tuple(tables)


def _checked_revision_changed(header, tables, supplied) -> bool:
    """A same-class ordinary reader can race a rebase when no checked control uses the revision."""
    if supplied is None or supplied == tables[-1].authority:
        return False
    if "source_revision" in header:
        return True
    authorities = (supplied, *(table.authority for table in tables))
    return any(any((row.exposed, row.scope_origins, row.managed, row.scope_allocations, row.timing_sites, row.timers))
               for row in authorities)


def remember_tables(authority) -> None:
    """Record the site table of every program a checked authority verified, so that `read_memo` of its run root
    never parses those artifacts again in this process (the loader already did)."""
    _site_table(authority.run_root, authority.program.digest, lambda: authority.program)
    earlier_tables(authority)


def current_digest(run_root: Path, header_digest: str, *, run_files: WorkspaceFiles | None = None) -> str:
    """Resume step 7: the run's current program, from the journal's complete `rebased` records only (C10)."""
    return current_program_digest(_read_bytes(Path(run_root) / "memo.jsonl", run_files), header_digest)


def earlier_tables(authority) -> tuple[dict[str, str], ...]:
    """Site tables of a checked authority's earlier programs, for a direct reduction of bytes it captured."""
    return tuple(_site_table(authority.run_root, program.digest, lambda p=program: p) for program, _end in authority.earlier)


@contextmanager
def memo_writer_lock(run_root: Path) -> Iterator[int]:
    """Hold the existing run writer lock, mapping contention to the memo code."""
    lock = run_writer_lock(Path(run_root))
    try:
        fd = lock.__enter__()
    except RunAlreadyActiveError as exc:
        raise MemoError("memo_busy", str(exc)) from exc
    try:
        yield fd
    finally:
        lock.__exit__(None, None, None)


def _open_append(path: Path, run_files: WorkspaceFiles | None = None) -> int:
    flags = os.O_RDWR | os.O_APPEND | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags) if run_files is None else run_files.open_journal(path)
    except OSError as exc:
        raise _inconsistent(f"memo journal cannot be opened for append: {exc}") from exc
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise _inconsistent("memo journal is not a regular file")
    return fd


def _encode_record(record: Mapping[str, Any]) -> bytes:
    if not isinstance(record, Mapping) or not _json_value(dict(record)):
        raise _inconsistent("record is not finite JSON with string keys")
    try:
        return json.dumps(dict(record), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise _inconsistent(f"record cannot be encoded as JSON: {exc}") from exc


def _checked_writer_context(path, run_files, authority):
    from orchestrator.workflow.evaluated.authority import RunAuthority

    if not isinstance(authority, RunAuthority) or run_files is None or authority.run_files is not run_files:
        raise _inconsistent("publication requires checked authority and its retained file owner")
    if path != authority.memo_path or run_files.workspace != authority.run_root:
        raise _inconsistent("publication authority and journal root disagree")
    if refusal := authority.retirement_error:
        raise refusal


def _preflight_live_append(authority, kind: str, encoded: bytes) -> None:
    sites = _site_table(authority.run_root, authority.program.digest, lambda: authority.program)
    earlier = earlier_tables(authority)
    if not kind.startswith(("live_", "timing_")) and not any(
            table.authority.managed or table.authority.scope_origins or table.authority.timing_sites or table.authority.timers
            for table in (sites, *earlier)):
        return
    raw = _read_bytes(authority.memo_path, authority.run_files)
    if raw and not raw.endswith(b"\n"):
        raise MemoError("memo_torn_tail", "writer must repair the tail after preflight")
    reduce_memo(raw + encoded, sites, earlier, run=authority.run_root.name, authority=authority)


def append_record(path: Path, record: Mapping[str, Any], *, run_files: WorkspaceFiles | None = None,
                  checked_authority=None, start_reached=False) -> JournalEntry:
    """Sync one row and publish its view when supplied the checked writer context.

    All production callers carry this context; raw synthetic journal tests do not.
    ``start_reached`` is passed to ``publish_evaluated_view``.
    """
    path = Path(path)
    if checked_authority is not None:
        _checked_writer_context(path, run_files, checked_authority)
    encoded = _encode_record(record)
    kind = record.get("record")
    if not known_record(kind):
        raise _inconsistent("record kind is missing or unknown")
    if kind in {"started", "committed"}:
        _implementation_files(record.get("implementation_files"))
    if checked_authority is not None:
        _preflight_live_append(checked_authority, kind, encoded)
    fd = _open_append(path, run_files)
    start = os.fstat(fd).st_size
    try:
        if start and os.pread(fd, 1, start - 1) != b"\n":
            raise MemoError("memo_torn_tail", "writer must repair the tail after preflight")
        try:
            written = os.write(fd, encoded)
        except OSError as exc:
            raise MemoError("memo_write_failed", str(exc)) from exc
        if written != len(encoded):
            raise MemoError("memo_write_failed", "journal append was shorter than one record")
        try:
            os.fsync(fd)
        except OSError as exc:
            # A complete row that survives a failed sync consumes its ordinal.
            raise MemoError("memo_sync_failed", str(exc)) from exc
    finally:
        os.close(fd)
    entry = JournalEntry(start, start + len(encoded), dict(record))
    if checked_authority is not None:
        from orchestrator.workflow.evaluated.views import publish_evaluated_view
        publish_evaluated_view(checked_authority, entry, start_reached=start_reached)
        if checked_authority.observer is not None:
            checked_authority.observer(entry.data)
    return entry


def repair_torn_tail(path: Path, snapshot: MemoSnapshot, *, run_files: WorkspaceFiles | None = None) -> None:
    """Discard only a previously read incomplete suffix; caller owns the lock and completed preflight."""
    if not snapshot.tail:
        return
    path = Path(path)
    fd = _open_append(path, run_files)
    try:
        size = os.fstat(fd).st_size
        current = os.pread(fd, size, 0)
        if current != snapshot.raw or size != len(snapshot.raw):
            raise MemoError("memo_changed", "journal differs from the preflight snapshot")
        os.ftruncate(fd, snapshot.complete_bytes)
        os.fsync(fd)
    except OSError as exc:
        raise MemoError("memo_write_failed", str(exc)) from exc
    finally:
        os.close(fd)


def _uncommitted_state(snapshot: MemoSnapshot, identity: str) -> str | None:
    """`pending`, `failed` (its latest attempt), `invalidated` (committed once, now cancelled) or None (unknown)."""
    if identity in snapshot.pending_starts:
        return "pending"
    latest = snapshot.latest_starts.get(identity)
    if latest is None:
        return None
    rows = [entry.data for entry in snapshot.entries if entry.data.get("identity") == identity]
    if any(row["record"] == "failed" and row.get("attempt") == latest.data["attempt"] for row in rows):
        return "failed"
    return "invalidated" if any(row["record"] == "committed" for row in rows) else None


def _refuse_never_repeat_suffix(authority, chosen: JournalEntry, suffix: list[JournalEntry]) -> None:
    """Design D8: the cancelled range may hold no `repeat: never` commit other than the chosen step's own (whose
    `invalidate` is the explicit consent to repeat it); its node is read in the program that wrote the commit."""
    from .rebase import declares_never

    tables: dict[str, dict] = {}
    steps = [item.data["identity"] for item in suffix
             if item is not chosen and declares_never(item, (authority.program_at(item.offset),), tables)]
    if steps:
        error = MemoError("invalidate_must_not_repeat_committed",
                          f"the steps from this one on include a committed step that must not be repeated: "
                          f"{', '.join(steps)}")
        error.steps, error.identity = steps, chosen.data["identity"]
        raise error


def validate_invalidation_snapshot(snapshot, identity: str, *, run_files: WorkspaceFiles | None = None,
                                   checked_authority=None, check_live_processes: bool = False) -> JournalEntry:
    """Read-only C8 checks for one active commit suffix; the caller may use the result as advice only."""
    chosen = snapshot.active_commits.get(identity)
    if chosen is None:
        error = MemoError("invalidate_not_committed", identity)
        error.identity, error.committed = identity, list(snapshot.active_commits)
        error.state = _uncommitted_state(snapshot, identity)
        raise error
    suffix = [item for item in snapshot.active_commits.values() if item.offset >= chosen.offset]
    coordinators = [item.data["identity"] for item in suffix if is_coordinator_class(item.data["effect_class"])]
    if coordinators:
        error = MemoError("invalidate_coordinator_committed", identity)
        error.coordinators = coordinators
        raise error
    if checked_authority is not None:
        _refuse_never_repeat_suffix(checked_authority, chosen, suffix)
        from .run_ref import guard_confined_invalidation
        guard_confined_invalidation(checked_authority, snapshot, chosen.offset)
    from .memo_reducer_live import check_cut
    check_cut(snapshot.live, snapshot.active_commits, chosen.offset, snapshot.unsettled_coordinators)
    from .memo_reducer_timing import check_cut as check_deadline_cut
    check_deadline_cut(snapshot.deadlines, chosen.offset)
    from .memo_reducer_observer import check_snapshot_cut
    check_snapshot_cut(snapshot, chosen.offset)
    from .agent_guards import check_invalidation_suffix
    check_invalidation_suffix(snapshot, chosen, run_files)     # receipt-aware agent history, before any write
    if check_live_processes and checked_authority is not None:
        from .resume_prefix import refuse_live_attempts
        refuse_live_attempts(checked_authority.run_root.name, snapshot, exempt=frozenset({"agent_turn"}),
                             since=chosen.offset, then=("invalidate", checked_authority.run_root.name, identity),
                             run_root=checked_authority.run_root)
    return chosen


def invalidate_suffix(path: Path, identity: str, site_classes: Mapping[str, str], *, run_files: WorkspaceFiles | None = None,
                      checked_authority=None) -> dict[str, Any]:
    """Append one C8 range after validating its active commit suffix; caller owns the lock."""
    from .authority import refuse_retired_run_target

    path = Path(path)
    refuse_retired_run_target(path.parent, run_files)
    snapshot = read_memo(path, site_classes, run_files=run_files)
    chosen = validate_invalidation_snapshot(snapshot, identity, run_files=run_files,
                                            checked_authority=checked_authority)
    from .resume_prefix import refuse_live_attempts
    run_id = path.parent.name           # design P2: the pending attempts the range retires, before any write
    refuse_live_attempts(run_id, snapshot, exempt=frozenset({"agent_turn"}), since=chosen.offset,
                         then=("invalidate", run_id, identity), run_root=path.parent)
    if snapshot.tail:
        repair_torn_tail(path, snapshot, run_files=run_files)
    row = {"record": "invalidated", "from_commit": chosen.offset, "time": time.time()}
    append_record(path, row, run_files=run_files, checked_authority=checked_authority)
    return row
