"""Readonly reconstruction of evaluated run views from checked authority."""

from __future__ import annotations

import bisect
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import re
import stat
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any
from orchestrator._common.safe_tree import SafeTreeRejectionError

from orchestrator.providers.pricing import load_price_table
from orchestrator.providers.usage import run_usage
from orchestrator.run_lock import ReservedRunRootError, run_writer_active
from orchestrator.workflow.evaluated.attempts import map_group, map_item
from orchestrator.workflow.evaluated.interactive_turns import attempt_terminal, recorded_turn, turn_ended
from orchestrator.workflow.evaluated.operator_messages import attempt_directory, counts, row_messages
from orchestrator.workflow.evaluated.authority import (
    HEADER_FILENAME, MEMO_FILENAME, PROGRAM_FILENAME, PROFILE, SCHEMA_VERSION, RunAuthority, RunAuthorityError,
    RunTargetRetiredError, load_run_authority_from_bytes, refuse_retired_run_target, _require_retained_root,
)
from orchestrator.workflow.evaluated.machine import evaluate_closed_program, site_classes
from orchestrator.workflow.evaluated.memo import JournalEntry, MemoError, MemoSnapshot, earlier_tables, reduce_memo
from orchestrator.workflow.evaluated.memo_reducer import TEXT_DELIVERY_DIGEST
from orchestrator.workflow.evaluated.prompts import TEXT_DELIVERY_NAME
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles
from .replay import MissingCommit as _MissingCommit, Prefix, discover_prefix
from .spend_cap import CAPPED_CLASSES as PROVIDER_CLASSES


RETIRED_READERS_TAG = "archive/retired-run-readers-2026-11-11"


def retired_run_refusal(run_id: str) -> str:
    """The one line `report` and the dashboard give for a run written by the retired runtime."""
    return (f"workflow_execution_profile_retired: run {run_id} was written by the retired runtime; "
            f"report and the dashboard read evaluated runs only (old readers: git tag {RETIRED_READERS_TAG})")


def has_evaluated_authority(run_root: Path, *, run_files: WorkspaceFiles | None = None) -> bool:
    """Select checked loading from authority or a view hint, never trust the view."""
    names = (HEADER_FILENAME, PROGRAM_FILENAME, MEMO_FILENAME)
    if run_files is not None:
        return any(_authority_sibling_present(run_files, name) for name in names) or _evaluated_view_hint(run_files)
    if any(os.path.lexists(Path(run_root) / name) for name in names):
        return True
    try:
        files = WorkspaceFiles(run_root)
    except (OSError, ValueError, SafeTreeRejectionError):
        return False
    try:
        return _evaluated_view_hint(files)
    finally:
        files.close()


def _authority_sibling_present(files, name):
    try:
        os.stat(name, dir_fd=files.root_fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def _evaluated_view_hint(files):
    try:
        state = json.loads(files.read("state.json"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(state, dict) and (
        state.get("schema_version") == SCHEMA_VERSION or state.get("result_persistence_profile") == PROFILE)


def _replay(authority, snapshot, *, evaluate=evaluate_closed_program):
    return _outcome(discover_prefix(authority, snapshot, evaluate=evaluate))


def _outcome(prefix):
    """`(value, next_effect, halted)` of a reached prefix."""
    next_effect = prefix.frontiers[0].identity if prefix.frontiers else None
    return prefix.value, next_effect, prefix.halted


def _checked_terminal(snapshot, value, halted):
    terminal = snapshot.terminal
    if terminal is not None and terminal.data["outcome"] == "completed":
        if not halted or canonical_sha256(value) != canonical_sha256(terminal.data["value"]):
            raise MemoError("memo_inconsistent", "completed terminal differs from evaluated halt")
    return terminal


def _timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _status(snapshot, halted, writer_active):
    if snapshot.suspensions:
        return "suspended"
    if snapshot.terminal is not None:
        return snapshot.terminal.data["outcome"]
    if not writer_active:
        return "interrupted"
    return "settling" if halted else "running"


class ViewPublicationError(OSError):
    """The memo is already durable; stop without publishing another failure."""

    code = "view_write_failed"


def publish_evaluated_view(authority, entry, *, start_reached=False):
    """Publish exactly the synchronized prefix using the writer's borrowed owner.

    ``start_reached`` is the writer's statement that ``entry`` is a ``started`` row its own
    evaluation of this program reached over these commits (``runtime.prepare_effect``). The
    replay could then only find that start pending: no value, no halt, and a ``next_effect``
    that ``_view`` clears for the in-flight start, so the view is published without it.
    """
    if refusal := authority.retirement_error:
        raise refusal
    try:
        files = authority.run_files
        snapshot = reduce_memo(files.read(MEMO_FILENAME)[:entry.end], site_classes(authority.program),
                               earlier_tables(authority), run=authority.run_root.name, authority=authority)
        if snapshot.complete_bytes != entry.end or snapshot.entries[-1] != entry:
            raise MemoError("memo_inconsistent", "published prefix differs from synchronized append")
        reached = start_reached and entry.data["record"] == "started"
        value, next_effect, halted = (None, None, False) if reached else _replay(authority, snapshot)
        terminal = _checked_terminal(snapshot, value, halted)
        publishing_host_reply = entry.data.get('effect_class') == 'request_input' and entry.data.get('host_reply', {}).get('origin') == 'host'
        view = _view(authority, snapshot, terminal, next_effect, halted, not publishing_host_reply)
        _require_retained_root(files)
        files.write_atomic("state.json", json.dumps(view, ensure_ascii=False, allow_nan=False).encode() + b"\n")
    except (OSError, OverflowError, TypeError, ValueError, ReservedRunRootError) as exc:
        raise ViewPublicationError(f"derived view publication failed at memo byte {entry.end}: {exc}") from exc


@dataclass(frozen=True)
class _ViewCapture:
    authority: RunAuthority
    snapshot: MemoSnapshot
    prefix: Prefix
    terminal: JournalEntry | None
    active: bool
    files: WorkspaceFiles

    @property
    def status(self) -> str:
        return _status(self.snapshot, self.prefix.halted, self.active)


@contextmanager
def _capture_evaluated_run(run_root: Path, *, run_files: WorkspaceFiles | None = None) -> Iterator[_ViewCapture]:
    """Share the verified reader prefix and keep its directory descriptor open while it is used."""
    root = Path(os.path.abspath(os.fspath(run_root)))
    files = run_files if run_files is not None else WorkspaceFiles(root)
    try:
        # One capture of the three files, in this order; the artifacts its records name are read after it.
        header, program, memo = files.read(HEADER_FILENAME), files.read(PROGRAM_FILENAME), files.read(MEMO_FILENAME)
        authority = load_run_authority_from_bytes(root, header_bytes=header, program_bytes=program,
                                                  memo_bytes=memo, read_artifact=files.read)
        snapshot = reduce_memo(memo, site_classes(authority.program), earlier_tables(authority),
                               run=root.name, authority=authority)
        prefix = discover_prefix(authority, snapshot)
        terminal = _checked_terminal(snapshot, prefix.value, prefix.halted)
        active = run_writer_active(root, root_fd=files.root_fd)
        yield _ViewCapture(authority, snapshot, prefix, terminal, active, files)
    except (OSError, OverflowError, TypeError, ValueError) as exc:
        if isinstance(exc, (MemoError, RunAuthorityError)):
            raise
        raise MemoError("memo_inconsistent", str(exc)) from exc
    finally:
        if run_files is None:
            files.close()


def load_evaluated_view(run_root: Path, *, run_files: WorkspaceFiles | None = None,
                        describe: bool = False, live: bool = False) -> dict[str, Any]:
    """Capture one prefix and reconstruct it without source IO or mutation.

    `describe=True` adds `call` to each row the replay reached (`_call`); the published view never has it.
    """
    with _capture_evaluated_run(run_root, run_files=run_files) as capture:
        prefix = capture.prefix
        _, next_effect, halted = _outcome(prefix)
        view = _view(capture.authority, capture.snapshot, capture.terminal, next_effect, halted, capture.active)
        if capture.snapshot.live.turns or (live and (capture.snapshot.live.scopes or capture.snapshot.deadlines.reserved)):
            from .live_control import report_live
            from .live_sessions import _project_history
            history = _project_history(capture.authority, capture.snapshot, None,
                                       active=capture.active, status=capture.status)
            for node in history.nodes:
                row = view["steps"].get(node.identity)
                if node.kind == "attempt" and row and row.get("managed") and row["attempt"] == node.attempt:
                    row["selection"] = node.key
            if live:
                view["live"] = report_live(capture, capture.files, history=history)
        if describe:
            for reached in (*prefix.commits, *prefix.frontiers):
                if reached.identity in view["steps"]:
                    view["steps"][reached.identity]["call"] = _call(reached)
        return view


def _view(authority, snapshot, terminal, next_effect, halted, active):
    header = authority.header
    view = {key: header[key] for key in (
        "schema_version", "result_persistence_profile", "run_id", "workflow_file",
        "workflow_checksum", "started_at", "bound_inputs",
    )}
    times = [entry.data["time"] for entry in snapshot.entries if "time" in entry.data]
    view.update(updated_at=_timestamp(times[-1]) if times else header["started_at"],
                status=_status(snapshot, halted, active), memo_offset=snapshot.complete_bytes,
                steps=_effect_rows(snapshot), next_effect=next_effect)
    if snapshot.observer_opens:
        view['observations'] = _observations(snapshot, view['steps'])
    if snapshot.deadlines.reserved:
        view['waits'] = _waits(snapshot)
    if snapshot.deadlines.timers:
        view['timers'] = _timers(snapshot)
    if view["status"] == "running":
        _retry_times(view["steps"], snapshot)
    if snapshot.lineage.record_offsets:
        view["programs"] = _programs(header, snapshot)
    in_flight = [*snapshot.pending_starts.values(), *snapshot.unsettled_coordinators.values()]
    view["current_step"] = None
    if in_flight:
        row = max(in_flight, key=lambda entry: entry.offset).data
        view["current_step"] = {"name": row["identity"], "identity": row["identity"],
                                "attempt": row["attempt"], "result_path": row["result_path"]}
        view["next_effect"] = None
    from .host_input import pending_projection
    pending_host_input = pending_projection(snapshot)
    if pending_host_input is not None:
        view['pending_host_input'] = pending_host_input
    view["error"] = None
    view["workflow_outputs"] = None
    if terminal is not None:
        if terminal.data["outcome"] == "completed":
            view["workflow_outputs"] = terminal.data["value"]
        else:
            view["error"] = {"type": terminal.data["code"], "code": terminal.data["code"],
                             "message": terminal.data["message"]}
    from orchestrator.workflow.run_ref.confined_cleanup import cleanup_projection
    cleanup = cleanup_projection(authority, snapshot)
    if cleanup:
        view['run_ref_cleanup'] = cleanup
    return view


def _timers(snapshot):
    rows = []
    for activation, timer in snapshot.deadlines.timers.items():
        opened = timer.opened.data
        visits = [dict(ordinal=ordinal, slot=start.data['slot'],
                       outcome=timer.results[ordinal].data['outcome']['variant'] if ordinal in timer.results else None)
                  for ordinal, start in timer.starts.items()]
        rows.append(dict(activation=activation, source=opened['source'], interval_ms=opened['interval_ms'],
                         remaining=opened['maximum'] - len(visits), closed=timer.closed is not None, visits=visits))
    return rows


def _waits(snapshot):
    from .timing import due_ms, predicate

    state = snapshot.deadlines
    checked = snapshot.lineage.tables[-1].authority
    waits = {}
    for identity, entry in state.reserved.items():
        site, descriptor, ordinal = predicate(checked, identity)
        key = site.rsplit('[', 1)[0]
        decision = state.decided.get(identity)
        last = waits.get(key, {}).get('last_decision')
        if decision is not None:
            last = decision.data['value'] if decision.data['value'] is not None else 'missing'
        pending = state.pending.get(site)
        remaining = descriptor.max_checks - ordinal if last is not True else 0
        waits[key] = dict(activation=identity, condition=entry.data['binding']['condition'], ordinal=ordinal,
                          remaining=remaining, last_decision=last,
                          deadline_ms=due_ms(pending.data) if pending else None,
                          boot=pending.data['boot'] if pending else None)
    return list(waits.values())


def _observations(snapshot, steps):
    """Only checked journal facts decide whether a review finished or remains provisional."""
    rows = []
    for group, opened in snapshot.observer_opens.items():
        visits = []
        for entry in snapshot.observer_visits.values():
            row = entry.data
            if row['group'] != group:
                continue
            visits.append(_observation_visit(row, steps.get(row['identity'], {})))
        complete = bool(visits and visits[-1]['final'] and all(v['status'] == 'completed' for v in visits))
        failed = any(v['status'] == 'failed' for v in visits)
        for visit in visits:
            visit['provisional'] = not complete
        closed = snapshot.observer_closes.get(group)
        row = dict(source=group, reviewer=opened.data['watch_site'], max_visits=opened.data['maximum'],
            status='completed' if complete else ('failed' if failed else 'review_incomplete'), visits=visits)
        if closed is not None:
            row['source_result'] = closed.data['value']
        rows.append(row)
    return rows


def _observation_visit(row, step):
    return dict(ordinal=row['ordinal'], final=row['final'], status=step.get('status', 'pending'),
        **{key: step[key] for key in ('value', 'error') if key in step})


# The call policy a row carries: what its label names, and what decides whether it opens its input (dashboard_chat I1).
_POLICY = ("model", "effort", "timeout_sec", "delivery", "fork_session", "continue_session")


def _call(reached) -> dict[str, Any]:
    """R1: what one reached effect is, from its checked node and the operands the replay evaluated; never argv."""
    node, call = reached.node, {}
    if "@" in node:
        call["source"] = node["@"]["span"]
    if "provider" in node:
        call["provider"] = node["provider"]
    prompt = node.get("prompt")
    if isinstance(prompt, Mapping) and "slash_command" in prompt:
        call["slash_command"] = prompt["slash_command"]
    elif isinstance(prompt, Mapping) and "path" in prompt:
        call["prompt"] = prompt["path"]
    names = list(node.get("policy") or ())      # the policy operands are the tail (providers.resolve_provider_input)
    values = [value.json_value() for value in reached.operands[len(reached.operands) - len(names):]]
    policy = {name: value for name, value in zip(names, values) if name in _POLICY}
    if policy:
        call["policy"] = policy
    if node["class"] == "command":
        call["command"] = node["boundary"]
    workspace = None if reached.launch_workspace is None else reached.launch_workspace.json_value()
    if workspace not in (None, "."):
        call["workspace"] = workspace
    files = [] if reached.commit is None else _path_leaves(reached.commit.data["value"], node["result"])
    if files:
        call["files"] = files
    return call


def _path_leaves(value, descriptor) -> list[str]:
    """The path-typed leaves of a committed value, in field and item order."""
    kind = descriptor.get("kind")
    if kind == "path":
        return [value]
    if kind == "optional":
        return [] if value is None else _path_leaves(value, descriptor["item"])
    if kind == "list":
        return [leaf for item in value for leaf in _path_leaves(item, descriptor["item"])]
    if kind == "map":
        return [leaf for item in value.values() for leaf in _path_leaves(item, descriptor["value"])]
    if kind in ("record", "union", "variant_case"):
        fields = descriptor["fields"] if kind != "union" else next(
            variant["fields"] for variant in descriptor["variants"] if variant["name"] == value["variant"])
        return [leaf for field in fields for leaf in _path_leaves(value[field["name"]], field["type"])]
    return []


def _effect_rows(snapshot):
    rows = {}
    for identity, start in snapshot.latest_starts.items():
        row = start.data
        kind = snapshot.lineage.class_at(start.offset, identity)     # by the program that wrote the latest start
        rows[identity] = {"name": identity, "identity": identity, "status": "running", "effect_class": kind,
                          "attempt": row["attempt"], "result_path": row["result_path"],
                          "started_at": _timestamp(row["time"])}
        if row["input_parts"].get("delivery") == TEXT_DELIVERY_DIGEST:
            rows[identity]["delivery"] = TEXT_DELIVERY_NAME
    for identity, target in rows.items():
        if (identity, target["attempt"]) in snapshot.live.turns:
            target["managed"] = True
    for entry in snapshot.entries:
        row = entry.data
        identity = row.get("identity")
        if identity not in rows or row.get("attempt") != rows[identity]["attempt"]:
            continue
        _update_effect_row(rows[identity], row, snapshot)
    for identity, target in rows.items():      # a latest start with no outcome that is not pending was retired
        if target["status"] == "running" and identity not in snapshot.pending_starts:
            target["status"] = "invalidated"
    if snapshot.lineage.record_offsets:
        _lineage_rows(rows, snapshot)
    return rows


def _retry_times(rows, snapshot):
    """RT16: a failed row whose `failed` record admitted a retry carries its `retry_at` (ISO time), while the run is
    running and the promise is the running invocation's: it is dropped once a later row shows that invocation gone
    (`_later_invocation`) or carries a time past it."""
    promised, pending = {}, set()
    for entry in snapshot.entries:
        row = entry.data
        if _later_invocation(row, pending):
            promised.clear()
        promised = {identity: kept for identity, kept in promised.items() if kept[1] >= row.get("time", 0)}
        if row["record"] == "started":
            pending.add(row["identity"])
        elif row["record"] in ("committed", "failed", "suspended"):
            pending.discard(row["identity"])
        if row["record"] == "failed" and "retry_at" in row:
            promised[row["identity"]] = (row["attempt"], row["retry_at"])
    for identity, (attempt, when) in promised.items():
        target = rows.get(identity)
        if target is not None and target["status"] == "failed" and target["attempt"] == attempt:
            target["retry_at"] = _timestamp(when)


def _later_invocation(row, pending) -> bool:
    """A row only an invocation after the one that admitted a retry writes: a terminal, an invalidation or an accepted
    edit (each needs that writer gone), or a `started` that replaces an attempt left pending (a resume)."""
    return row["record"] in ("terminal", "invalidated", "rebased") or (
        row["record"] == "started" and row["identity"] in pending)


def _programs(header, snapshot):
    """The run's programs in lineage order (C10): the first from the header, then one per `rebased` record."""
    records = [entry.data for entry in snapshot.entries if entry.data["record"] == "rebased"]
    programs = [{"digest": header["program_digest"], "time": header["started_at"], "cut": None},
                *({"digest": row["program_digest"], "time": _timestamp(row["time"]), "cut": row["from_offset"]}
                  for row in records)]
    if "source_revision" in header:
        for program, row in zip(programs, (header, *records), strict=True):
            program["source_revision"] = row["source_revision"]
    return programs


def _lineage_rows(rows, snapshot):
    """A run with several programs: each row's `program` (in force at its latest start); a row whose attempts have more than one class lists its provider-class ones."""
    lineage, metered = snapshot.lineage, {}
    for entry in snapshot.entries:
        row = entry.data
        if row["record"] == "started" and lineage.class_at(entry.offset, row["identity"]) in PROVIDER_CLASSES:
            metered.setdefault(row["identity"], []).append(row["attempt"])
    for identity, target in rows.items():
        target["program"] = bisect.bisect_right(lineage.record_offsets, snapshot.latest_starts[identity].offset)
        attempts = metered.get(identity, [])
        if attempts != (list(range(1, target["attempt"] + 1)) if target["effect_class"] in PROVIDER_CLASSES else []):
            target["metered_attempts"] = attempts


def _update_effect_row(target, row, snapshot):
    if row['record'] == 'suspended' and row['identity'] in snapshot.suspensions:
        target['status'] = 'suspended'
    if row['record'] == 'committed' and row.get('effect_class') == 'request_input':
        reply_value = row['value']
        provenance = row['host_reply']
        target['host_reply'] = provenance
        target['host_settlement'] = {
            'request_id': provenance['request_id'],
            'variant': reply_value['variant'],
            'by': reply_value.get('by'),
            'settled_at': _timestamp(row['time']),
        }
    kind = row["record"]
    if kind == "committed":
        active = snapshot.active_commits.get(row["identity"])
        target.update(status="completed" if active is not None else "invalidated",
                      effect_class=row["effect_class"])
        reservation = snapshot.live.turns.get((row["identity"], row["attempt"]))
        anchor = reservation.data["anchor"] if reservation is not None else None
        if anchor is None or "request_id" not in anchor:
            target.update(value=row["value"], output=row["value"])
        target.update(completed_at=_timestamp(row["time"]), result_digest=row["result_digest"])
        target["duration_ms"] = int((row["time"] - snapshot.latest_starts[row["identity"]].data["time"]) * 1000)
        if (row["identity"], row["attempt"]) in snapshot.unsettled_coordinators:
            target["status"] = "settling"
        if row["effect_class"] == "agent_turn":     # logical identities only: never the locator or position
            proof = row["proof"]
            target.update(agent=proof["agent"], predecessor=proof["predecessor"], locator_present=True,
                          continuation="initial" if proof["predecessor"] is None else "continued")
        elif row["effect_class"] == "agent":
            target["agent"] = row["identity"]
    elif kind == "failed":
        exit_info = row["exit_info"]
        if target["effect_class"] == "agent_turn" and isinstance(exit_info, dict):   # a bootstrap row's locator stays in the journal
            exit_info = {key: value for key, value in exit_info.items() if key != "locator"}
        target.update(status="failed", error={"type": row["code"], "code": row["code"], "exit_info": exit_info})


IN_FLIGHT = ("running", "settling", "suspended")


def effect_label(row: Mapping[str, Any]) -> str:
    """R2: `round 2 · carbon — r[3] reviews/r4 — agy · gemini-4-carbon · high` (`effect_place`, less its last segment
    when that is the next part's first name, then the map item and launch directory, then what runs); the identity when the row has no `call` or its `call` names neither a
    provider nor a command (an agent turn, a run reference, a host-input request)."""
    call = row.get("call") or {}
    runs = call.get("provider") or call.get("command")
    if runs is None:
        return row["identity"]
    policy = call.get("policy", {})
    what = " · ".join([runs, *(str(policy[key]) for key in ("model", "effort") if key in policy)])
    where = " ".join(part for part in (map_item(row["identity"]), call.get("workspace")) if part)
    place = effect_place(row["identity"]).split(" · ")
    if place[-1] == (where or what).split(" · ")[0]:    # a binding named like its command: say the name once
        place.pop()
    return " — ".join(part for part in (" · ".join(place), where, what) if part)


_STRUCTURAL = re.compile(r"then|else|body|#\d+")
_ROUND = re.compile(r"loop:.*\[(\d+)\]")


def effect_place(identity: str) -> str:
    """The row's place in the program: the identity's segments after its `workflow:` entry, without the structural
    ones (`then`, `else`, `body`, `#<n>`) and the parallel-map items `map_item` shows; `loop:<name>[N]` reads
    `round N`; every other segment (a binding name, a call frame `name=callee`, a case variant, `block`,
    `exhausted` and the `loop:<name>` before it) as written. Joined with ` · `; empty when none is left."""
    segments = identity.split(" / ")
    if segments[0].startswith("workflow:"):
        segments = segments[1:]
    parts = []
    for segment in segments:
        if _STRUCTURAL.fullmatch(segment) or segment.startswith("par-map:"):
            continue
        loop = _ROUND.fullmatch(segment)
        parts.append(f"round {loop[1]}" if loop else segment)
    return " · ".join(parts)


def duration_text(seconds: float) -> str:
    """`61 ms`, `45s`, `8m 32s`, `2h 5m`."""
    if seconds < 1:
        return f"{round(seconds * 1000)} ms"
    minutes, rest = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes}m {rest}s" if minutes else f"{rest}s"
    return "{}h {}m".format(*divmod(minutes, 60))


def row_time(row: Mapping[str, Any], now: datetime) -> str:
    """A committed row's duration, `12s so far` for a row in flight, else empty."""
    if row.get("duration_ms") is not None:
        return duration_text(row["duration_ms"] / 1000)
    if row["status"] in IN_FLIGHT:
        return duration_text((now - datetime.fromisoformat(row["started_at"])).total_seconds()) + " so far"
    return ""


def readable_stream(run_root: Path, row: Mapping[str, Any]) -> dict[str, str]:
    """`{"stream": path}` for a row in flight (design V3): its attempt's `activity.txt` when the call has one (a
    transport stream), else its `stdout.txt`; `{}` for any other row. Reads one file's existence, no content."""
    if row["status"] not in IN_FLIGHT or not row.get("result_path"):
        return {}
    attempt = Path(run_root).absolute() / Path(row["result_path"]).parent
    return {"stream": str(attempt / ("activity.txt" if (attempt / "activity.txt").exists() else "stdout.txt"))}


def live_terminal(run_root: Path, row: Mapping[str, Any]) -> dict[str, str]:
    """`{"terminal": command}` for a row in flight whose attempt's task turn runs in a terminal that is still up: the
    command that attaches to type into it (design provider_interactive_calls N10); `{}` for any other row."""
    if row.get("managed") or row["status"] not in IN_FLIGHT or not row.get("result_path"):
        return {}
    attempt = Path(run_root).absolute() / Path(row["result_path"]).parent
    if os.path.lexists(attempt / "messages"):
        return {}
    terminal = attempt_terminal(attempt)
    if terminal is None or turn_ended(attempt):
        return {}
    try:
        refuse_retired_run_target(run_root)
    except RunTargetRetiredError:
        return {}
    return {"terminal": terminal.type}


def last_output(run_root: Path, row: Mapping[str, Any]) -> dict[str, str | None]:
    """L1: `{"last_output_at": time}` for a running row: the newest modification time among its attempt's non-empty
    regular `stdout.txt`, `stderr.txt` and any bundle result, None while it has none; `{}` for any other row.
    Reads file metadata, no content."""
    if row["status"] != "running" or not row.get("result_path"):
        return {}
    path = Path(run_root).absolute() / row["result_path"]
    names = ("stdout.txt", "stderr.txt")
    if row.get("delivery") != TEXT_DELIVERY_NAME:
        names += ("result.json",)
    times = []
    for name in names:
        try:
            found = os.lstat(path.with_name(name))
        except FileNotFoundError:
            continue
        if stat.S_ISREG(found.st_mode) and found.st_size:
            times.append(found.st_mtime)
    return {"last_output_at": _timestamp(max(times)) if times else None}


def last_output_text(row: Mapping[str, Any], now: datetime) -> str:
    """`last output 12s ago`, or `no output yet`, for a row with `last_output_at` (`last_output`); else empty."""
    if "last_output_at" not in row:
        return ""
    if row["last_output_at"] is None:
        return "no output yet"
    quiet = (now - datetime.fromisoformat(row["last_output_at"])).total_seconds()
    return f"last output {duration_text(max(quiet, 0))} ago"


def in_flight(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """R3: every row running, settling or suspended, in start order."""
    return sorted((row for row in rows if row["status"] in IN_FLIGHT),
                  key=lambda row: datetime.fromisoformat(row["started_at"]))


def map_groups(items: Iterable[Any], identity: Callable[[Any], str]) -> dict[str, list[Any]]:
    """R4: the items of each parallel map (outermost), keyed by `map_group` of `identity(item)`, in order."""
    groups: dict[str, list[Any]] = {}
    for item in items:
        group = map_group(identity(item))
        if group is not None:
            groups.setdefault(group, []).append(item)
    return groups


def map_summary(group: str, statuses: list[str]) -> str:
    """`map reports over r: 4 items — 3 completed, 1 running` (`group` as `map_group` names it)."""
    site, _, binder = group.rpartition(" / par-map:")
    segments = site.split(" / ")
    name = segments[-2] if len(segments) > 1 and segments[-1] == "body" else segments[-1]
    return (f"map {name} over {binder}: {len(statuses)} items — "
            + ", ".join(f"{count} {status}" for status, count in Counter(statuses).items()))


def report_snapshot(view: dict[str, Any], run_root: Path, table: dict | None = None) -> dict[str, Any]:
    """Adapt real effect rows to the existing public report envelope.

    Provider-class steps gain `usage` and, when there is one, the run `run.usage`, read from the attempts' `usage.json`
    (`run_usage`) and priced with `table` (default: the packaged price table); a step in flight gains `stream`, the
    absolute path of its readable stream (`readable_stream`) and, when its task turn runs in a terminal, the command
    that attaches to it (`live_terminal`); a running step of a run that is not interrupted gains `last_output_at`
    (`last_output`); a provider-class step with operator message files gains
    their counts (`_operator_message_counts`); the view stays memo-only.
    """
    table = load_price_table() if table is None else table
    run = {key: value for key, value in view.items() if key != "steps"}
    run["run_root"] = str(run_root)
    steps = [{**row, "kind": row.get("effect_class", "unknown"),
              "output": {"output_preview": repr(row.get("output")),
                         "duration_ms": row.get("duration_ms")}, **readable_stream(run_root, row),
              **live_terminal(run_root, row),
              **(last_output(run_root, row) if view["status"] != "interrupted" else {})}
             for row in view["steps"].values()]
    metered = [step for step in steps if step["kind"] in PROVIDER_CLASSES or "metered_attempts" in step]
    per_step, total = run_usage(run_root, metered, table)
    for step in metered:
        step["usage"] = per_step[step["identity"]]
    if metered:     # a run without provider-class steps has no `run.usage`
        run["usage"] = {**total, "price_table": {"source": table["source"], "date": table["date"]}}
    ordinary = [step for step in metered if not step.get("managed")]
    _operator_message_counts(run, ordinary, run_root)
    _typed_in_terminal(ordinary, run_root)
    progress = {status: sum(row["status"] == status for row in steps)
                for status in ("completed", "running", "failed", "pending", "skipped", "settling", "suspended", "invalidated")}
    progress["total"] = len(steps)
    return {"run": run, "progress": progress, "steps": steps}


def _typed_in_terminal(steps: list[dict[str, Any]], run_root: Path) -> None:
    """`typed_in_terminal`, `[{"attempt", "typed"}]` for each attempt of a provider-class step whose interactive task
    turn left an `interactive-turn.json` with a count (design provider_interactive_calls N9); no key without one."""
    for step in steps:
        if not step.get("result_path") or not isinstance(step.get("attempt"), int):
            continue
        found = []
        for attempt in range(1, step["attempt"] + 1):
            record = recorded_turn(Path(run_root) / attempt_directory(step["result_path"], attempt))
            typed = None if record is None else record.get("typed")
            if type(typed) is int and typed >= 0:
                found.append({"attempt": attempt, "typed": typed})
        if found:
            step["typed_in_terminal"] = found


def _operator_message_counts(run: dict[str, Any], steps: list[dict[str, Any]], run_root: Path) -> None:
    """O6: `operator_messages`, `[{"attempt", "offered", "offer_failed", "recorded"}]` for each attempt with message
    files, on each provider-class step that has one, and the totals on `run`; neither key without a message file."""
    total = Counter()
    for step in steps:
        found = [{"attempt": attempt, **counts(rows)}
                 for attempt, rows in row_messages(run_root, step, run["status"]) if rows]
        if found:
            step["operator_messages"] = found
            total.update({key: value for entry in found for key, value in entry.items() if key != "attempt"})
    if total:
        run["operator_messages"] = {key: total[key] for key in ("offered", "offer_failed", "recorded")}
