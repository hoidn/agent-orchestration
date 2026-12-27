"""Durable allocation of one evaluated effect attempt."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from orchestrator.workflow.evaluated.attempt_processes import run_process_alive
from orchestrator.workflow.evaluated.closure import resolve_command_evidence
from orchestrator.workflow.evaluated.memo import (
    JournalEntry,
    MemoError,
    MemoSnapshot,
    append_record,
)
from orchestrator.workflow.workspace_files import WorkspaceFiles


def attempt_paths(snapshot: MemoSnapshot, identity: str) -> tuple[int, str, str]:
    """Return the next ordinal and its fixed directory/result paths."""
    latest = snapshot.latest_starts.get(identity)
    ordinal = 1 if latest is None else latest.data["attempt"] + 1
    result = attempt_result_path(identity, ordinal)
    return ordinal, result.rsplit("/", 1)[0], result


def attempt_result_path(identity: str, ordinal: int) -> str:
    """The durable run-relative result locator for this exact attempt."""
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"effects/{digest}/attempt-{ordinal}/result.json"


def allocate_attempt(
    run_files: WorkspaceFiles,
    memo_path: Path,
    started_record: Mapping[str, Any],
    *,
    checked_authority=None,
    before_failure=None,
    after_started=None,
    start_reached=False,
) -> WorkspaceFiles:
    """Synchronize ``started`` (then call ``after_started``) before creating and pinning its attempt directory.

    ``start_reached`` is passed to the ``started`` row's view publication (``publish_evaluated_view``).
    """
    attempt_dir = Path(started_record["result_path"]).parent
    append_record(memo_path, started_record, run_files=run_files, checked_authority=checked_authority,
                  start_reached=start_reached)
    if after_started is not None:
        after_started()
    try:
        return run_files.mkdir_exclusive(attempt_dir)
    except OSError as exc:
        code = (
            "effect_attempt_path_exists"
            if isinstance(exc, FileExistsError)
            else "effect_attempt_allocation_failed"
        )
        failure = MemoError(code, str(exc))
        failure.exit_info = {"errno": exc.errno}
        if before_failure is not None:
            before_failure(failure)
        append_record(
            memo_path,
            {
                "record": "failed",
                "identity": started_record["identity"],
                "attempt": started_record["attempt"],
                "code": code,
                "exit_info": {"errno": exc.errno},
            },
            run_files=run_files,
            checked_authority=checked_authority,
        )
        raise MemoError(code, str(exc)) from exc


def closure_after_failure(attempt) -> str | None:
    """`unchanged` when no process of any attempt of this run is alive and the failed host command's declared
    files still equal its `started` evidence, else `changed`.

    The liveness check comes first: once no process of the run is alive, none can write afterwards, so the
    rehash that follows (as the precommit check does, C4) is final. A rehash that cannot complete counts as
    `changed`, so its retry still needs the author's acceptance. None for every other effect and inside a
    confined child.
    """
    node = attempt.node
    if node["class"] != "command" or attempt.confined is not None:
        return None
    if run_process_alive(attempt.authority.run_root.name):
        return "changed"
    try:
        after = resolve_command_evidence(node["command"], node["closure"], workspace_root=attempt.workspace,
                                         prior=attempt.implementation_files, launch_cwd=attempt.launch_cwd)
    except Exception:  # noqa: BLE001 - any failure to prove the files unchanged is `changed`, never a lost `failed` row
        return "changed"
    return "unchanged" if after == attempt.implementation_files else "changed"


# The compiler's item segment `par-map:<label>[<n>]`; user labels escape `[` and `]` (sites.py `_escape_label`).
_PARALLEL_ITEM = re.compile(r"(?:^| / )par-map:(?P<item>(?P<binder>[^ ]*)\[\d+\])(?= / |$)")


def map_item(identity: str) -> str | None:
    """The item label of a row inside a parallel map, `r[3]` (each enclosing map's, outermost first), or None."""
    items = [match["item"] for match in _PARALLEL_ITEM.finditer(identity)]
    return " ".join(items) or None


def map_group(identity: str) -> str | None:
    """The outermost parallel map holding the row, as `<map site> / par-map:<binder>`, or None."""
    match = _PARALLEL_ITEM.search(identity)
    return None if match is None else identity[:match.end("binder")]


def proven_unchanged(snapshot: MemoSnapshot, start: JournalEntry) -> bool:
    """The start's attempt failed with `closure: unchanged`, outside a parallel map (§8.1)."""
    row = start.data
    # ponytail: every parallel-map item is unproven (Phase 3a decision 7), since a sibling may write the script
    # after the failure; relax to "no sibling record follows the failure" once a probe shows it is safe.
    if _PARALLEL_ITEM.search(row["identity"]):
        return False
    return any(entry.data["record"] == "failed" and entry.data.get("identity") == row["identity"]
               and entry.data.get("attempt") == row["attempt"] and entry.data.get("closure") == "unchanged"
               for entry in reversed(snapshot.entries))


def retry_change_admitted(snapshot: MemoSnapshot | None, baseline: JournalEntry, accept_changes: bool) -> bool:
    """§8.1: changed retry evidence is accepted after a proven-clean failure, or by `resume --accept-changes`."""
    return accept_changes or (snapshot is not None and proven_unchanged(snapshot, baseline))


def unproven_command_retries(snapshot: MemoSnapshot) -> list[str]:
    """Uncommitted host commands with a retry baseline that no clean failure covers: what the flag accepts.

    A start is a command by the program that wrote it (`snapshot.lineage`)."""
    return [identity for identity, start in snapshot.latest_starts.items()
            if identity not in snapshot.active_commits and snapshot.lineage.class_at(start.offset, identity) == "command"
            and _retry_baseline(snapshot, identity, start) is not None and not proven_unchanged(snapshot, start)]


_LISTED_ATTEMPTS = 20


def accepted_attempt_lines(snapshot: MemoSnapshot, identities: list[str]) -> list[str]:
    """`  <identity>: <why it is not proven clean>` per attempt, at most 20, then `  ... and N more`."""
    shown = identities[:_LISTED_ATTEMPTS]
    more = [f"  ... and {len(identities) - len(shown)} more"] if len(identities) > len(shown) else []
    return [*(f"  {identity}: {unproven_reason(snapshot, identity)}" for identity in shown), *more]


def unproven_reason(snapshot: MemoSnapshot, identity: str) -> str:
    """Why an uncommitted command attempt is not proven clean, from its latest `failed` row (or none)."""
    start = snapshot.latest_starts[identity]
    failure = next((entry.data for entry in reversed(snapshot.entries) if entry.data["record"] == "failed"
                    and entry.data.get("identity") == identity and entry.data.get("attempt") == start.data["attempt"]),
                   None)
    if failure is None:
        return "its last attempt was interrupted, so it may have changed them itself"
    closure = failure.get("closure")
    if closure == "changed":
        return "its last attempt changed its own declared files, or a process of the run was still running"
    if closure is None:
        return "its last attempt has no record of whether it changed them"
    return "it is an item of a parallel map, where another item may have changed them after the failure"


def changed_files_note(before: Mapping[str, Any], after: Mapping[str, Any]) -> str:
    """` changed_files=<names>` for the `[effect_rerun]` line of a retry whose declared files changed."""
    names = sorted({json.loads(key)[1] for key in set(before) | set(after) if before.get(key) != after.get(key)})
    return f" changed_files={','.join(names)}" if names else ""


def _retry_baseline(
    snapshot: MemoSnapshot,
    identity: str,
    latest_start: JournalEntry | None,
) -> JournalEntry | None:
    if latest_start is None or not snapshot.lineage.keeps_class(latest_start.offset, identity):
        return None     # an attempt of another class, by the program that wrote it, is no baseline (C10)
    row = latest_start.data
    commit = next(
        (
            entry
            for entry in reversed(snapshot.entries)
            if entry.data.get("record") == "committed"
            and entry.data.get("identity") == identity
            and entry.data.get("attempt") == row["attempt"]
        ),
        None,
    )
    if commit is not None and cancelled(snapshot, commit):
        return None
    return latest_start


_CUT_FIELDS = {"invalidated": "from_commit", "rebased": "from_offset"}


def cancelled(snapshot: MemoSnapshot, commit: JournalEntry) -> bool:
    """Whether a later `invalidated` range or `rebased` cut covers `commit` (C8, C10)."""
    return any(entry.offset > commit.offset and (cut := entry.data.get(_CUT_FIELDS.get(entry.data["record"]))) is not None
               and cut <= commit.offset for entry in snapshot.entries)


def retained_attempts(snapshot: MemoSnapshot) -> dict[str, list[int]]:
    """Group starts in the current execution of each site, in attempt order."""
    attempts: dict[str, list[int]] = {}
    retired = set()
    cutoff = snapshot.complete_bytes
    for entry in reversed(snapshot.entries):
        row = entry.data
        kind = row["record"]
        if (anchor := row.get(_CUT_FIELDS.get(kind))) is not None:
            cutoff = min(cutoff, anchor)
        elif kind in {"started", "committed"} and entry.offset >= cutoff:
            # A covered commit also retires the retries that led to it before the cut.
            retired.add(row["identity"])
        elif kind == "started" and row["identity"] not in retired:
            attempts.setdefault(row["identity"], []).append(row["attempt"])
    for ordinals in attempts.values():
        ordinals.reverse()
    return attempts
