"""Pure validation and reduction of evaluated-run memo records."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import json
import math
import re
from typing import TYPE_CHECKING, Any

from orchestrator._common.retry_policy import LAST_TIME
from orchestrator.workflow.evaluated import memo_reducer_agents as agents
from orchestrator.workflow.evaluated.closure_evidence import validate_implementation_evidence
from orchestrator.workflow.run_ref.contracts import canonical_sha256

from .live_interaction import LiveMemo
from .prompts import TEXT_DELIVERY_NAME

if TYPE_CHECKING:
    from orchestrator.workflow.evaluated.memo_reducer_lineage import Lineage

_RECORDS = {"started", "committed", "failed", "suspended", "settled", "invalidated", "terminal", "rebased",
            "observer_open", "observer_frozen", "observer_input", "observer_closed",
            "timing_settled", "timing_woken", "timing_reserved", "timing_captured", "timing_decided",
            "timing_timer_opened", "timing_visit_started", "timing_visit_ready", "timing_visit_settled",
            "timing_timer_closed", "timing_timer_resumed"}

_CLASSES = {"command", "provider", "provider_phased", "run_ref", "agent", "agent_turn", "request_input"}

COORDINATOR_CLASSES = frozenset({"run_ref", "agent_turn", "provider_phased"})
EXCHANGE_BASE_OMISSIONS = frozenset({"contract", "interaction", "transport"})
EXCHANGE_OMISSIONS = EXCHANGE_BASE_OMISSIONS | {"prompt", "sanitized", "truncated"}

_TEXT_DELIVERY_DIGEST = canonical_sha256(TEXT_DELIVERY_NAME)

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")

_DYNAMIC_INDEX = re.compile(r"\[(?:0|[1-9][0-9]*)\]")


class MemoError(ValueError):
    """A memo refusal with the diagnostic code consumed by evaluated callers."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True, slots=True)
class JournalEntry:
    offset: int
    end: int
    data: dict[str, Any]


@dataclass(slots=True)
class Deadlines:
    settled: dict[str, JournalEntry] = field(default_factory=dict)
    pending: dict[str, JournalEntry] = field(default_factory=dict)
    woken: dict[str, JournalEntry] = field(default_factory=dict)
    reserved: dict[str, JournalEntry] = field(default_factory=dict)
    captured: dict[str, JournalEntry] = field(default_factory=dict)
    decided: dict[str, JournalEntry] = field(default_factory=dict)
    timers: dict = field(default_factory=dict)

    def copy(self):
        return Deadlines(self.settled.copy(), self.pending.copy(), self.woken.copy(),
                         self.reserved.copy(), self.captured.copy(), self.decided.copy(),
                         {site: timer.copy() for site, timer in self.timers.items()})


@dataclass(frozen=True, slots=True)
class MemoSnapshot:
    raw: bytes
    complete_bytes: int
    tail: bytes
    entries: tuple[JournalEntry, ...]
    active_commits: dict[str, JournalEntry]
    latest_starts: dict[str, JournalEntry]
    pending_starts: dict[str, JournalEntry]
    settlements: frozenset[tuple[str, int]]
    unsettled_coordinators: dict[tuple[str, int], JournalEntry]
    terminal: JournalEntry | None
    lineage: Lineage        # the class of any row, by the program that wrote it
    suspensions: dict[str, JournalEntry] = field(default_factory=dict)
    observer_opens: dict[str, JournalEntry] = field(default_factory=dict)
    observer_visits: dict[str, JournalEntry] = field(default_factory=dict)
    observer_closes: dict[str, JournalEntry] = field(default_factory=dict)
    live: LiveMemo = field(default_factory=LiveMemo)
    deadlines: Deadlines = field(default_factory=Deadlines)


def is_coordinator_class(name: str) -> bool:
    """Coordinator commits carry an inline proof and need a `settled` row before a terminal (K8)."""
    return name in COORDINATOR_CLASSES


def class_in(table: Mapping[str, str], identity: str) -> str | None:
    """An identity's class in a site table, a `[*]` site matching its instantiated indices."""
    return table.get(identity) or table.get(_DYNAMIC_INDEX.sub("[*]", identity))


def known_record(kind: Any) -> bool:
    if isinstance(kind, str) and kind.startswith("live_"):
        from .memo_reducer_live import RECORDS
        return kind in RECORDS
    return isinstance(kind, str) and kind in _RECORDS


def _inconsistent(detail: str) -> MemoError:
    return MemoError("memo_inconsistent", detail)


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for key, value in pairs:
        if key in row:
            raise ValueError(f"duplicate JSON key {key!r}")
        row[key] = value
    return row


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant {value}")


def _json_value(value: Any) -> bool:
    if value is None or type(value) in {str, bool, int}:
        return True
    if type(value) is float:
        return math.isfinite(value)
    if isinstance(value, list):
        return all(_json_value(item) for item in value)
    if isinstance(value, dict):
        return all(type(key) is str and _json_value(item) for key, item in value.items())
    return False


def _decode_line(raw: bytes, offset: int) -> dict[str, Any]:
    try:
        row = json.loads(
            raw[:-1].decode("utf-8"),
            object_pairs_hook=_reject_duplicates,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise _inconsistent(f"invalid JSON line at byte {offset}: {exc}") from exc
    if not isinstance(row, dict) or not _json_value(row):
        raise _inconsistent(f"record at byte {offset} is not a finite JSON object")
    return row


def _shape(row: dict[str, Any], required: set[str], optional: set[str] = frozenset()) -> None:
    keys = set(row)
    if not required <= keys or keys - required - optional:
        raise _inconsistent("record has missing or unknown fields")


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or "\0" in value:
        raise _inconsistent(f"{field} must be non-empty NUL-free text")
    return value


def _ordinal(value: Any) -> int:
    if type(value) is not int or value < 1:
        raise _inconsistent("attempt must be a positive integer")
    return value


def _digest(value: Any, field: str) -> str:
    if not isinstance(value, str) or _DIGEST.fullmatch(value) is None:
        raise _inconsistent(f"{field} must be a canonical sha256 digest")
    return value


def _finite_time(value: Any) -> None:
    if type(value) is int:
        return
    if type(value) is not float or not math.isfinite(value):
        raise _inconsistent("time must be a finite number")


def _retry_at(row: dict[str, Any]) -> None:
    """A `failed` row's optional `retry_at` (design run_retry RT16): a Unix time a reader can show (0 to
    `LAST_TIME`), a note for readers that the reducer keeps no state from."""
    value = row.get("retry_at", 0)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= LAST_TIME:
        raise _inconsistent(f"retry_at must be a Unix time from 0 to {LAST_TIME}")


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not _json_value(value):
        raise _inconsistent(f"{field} must be a finite JSON object with string keys")
    return value


def _implementation_files(value: Any) -> None:
    try:
        validate_implementation_evidence(value)
    except (TypeError, ValueError) as exc:
        raise _inconsistent(str(exc)) from exc


class _Reducer:
    inconsistent = staticmethod(_inconsistent)

    def __init__(self, site_classes: Mapping[str, str], earlier=(), *, run: str | None = None, authority=None) -> None:
        from .memo_reducer_lineage import checked_tables
        self.tables = checked_tables(site_classes, earlier)     # lineage order; the caller's table is the last
        checked = any(getattr(table, "authority", None) and (
            table.authority.scope_origins or table.authority.timing_sites or table.authority.timers)
            for table in self.tables)
        self.authority = authority if checked or getattr(authority, "source_bundle", None) is not None else None
        self.checked_header = None if self.authority is None else canonical_sha256(dict(self.authority.header))
        self.record_offsets: list[int] = []                    # offsets of the `rebased` records folded so far
        self.site_classes = self.tables[0]                     # the table in force at the fold's position
        self.entries: list[JournalEntry] = []
        self.active: dict[str, JournalEntry] = {}
        self.latest: dict[str, JournalEntry] = {}
        self.pending: dict[str, JournalEntry] = {}
        self.suspensions: dict[str, JournalEntry] = {}
        self.settlements: set[tuple[str, int]] = set()
        self.unsettled: dict[tuple[str, int], JournalEntry] = {}
        self.terminal: JournalEntry | None = None
        self.next_ordinal: dict[str, int] = {}
        self.live = LiveMemo(run=run)
        self.deadlines = Deadlines()
        self.observer_opens, self.observer_visits, self.observer_inputs, self.observer_closes = {}, {}, {}, {}

    def reduce(self, raw: bytes, start: int = 0, *, preview_offset=None) -> MemoSnapshot:
        """Fold the complete records after ``start``, the end of the prefix already folded."""
        complete_bytes = raw.rfind(b"\n") + 1
        complete, tail = raw[:complete_bytes], raw[complete_bytes:]
        offset = start
        for record in complete[start:].split(b"\n")[:-1]:
            line = record + b"\n"
            data = _decode_line(line, offset)
            entry = JournalEntry(offset, offset + len(line), data)
            preview = offset == preview_offset
            if preview and (data.get("record") != "rebased" or entry.end != complete_bytes):
                raise _inconsistent("preview requires a final rebase record")
            if preview:
                self.rebased(entry, raw, preview=preview)
            else:
                self.accept(entry, raw)
            self.entries.append(entry)
            offset = entry.end
            if self.authority is not None and self._requires_reachability(data):
                self._prove_reachability(raw, entry)
        return self._snapshot(raw, complete_bytes, tail)

    def _requires_reachability(self, row):
        if row["record"] == "live_scope_entered" or row["record"].startswith("timing_"):
            return True
        checked = getattr(self.site_classes, "authority", None)
        return bool(checked and (checked.timing_sites or checked.timers) and row["record"] == "terminal" and row["outcome"] == "completed")

    def _prove_reachability(self, raw, entry):
        from .replay import discover_prefix

        program = self.authority.program_at(entry.offset)
        if program.digest != self.site_classes.authority.revision:
            raise _inconsistent("control program differs from the verified journal revision")
        prefix = discover_prefix(replace(self.authority, program=program), self._snapshot(raw[:entry.end], entry.end, b""))
        if entry.data["record"] == "terminal" and (not prefix.halted or canonical_sha256(prefix.value) !=
                                                    canonical_sha256(entry.data["value"])):
            raise _inconsistent("terminal differs from checked timing replay")

    def _snapshot(self, raw, complete_bytes, tail):
        from .memo_reducer_lineage import Lineage

        return MemoSnapshot(
            raw,
            complete_bytes,
            tail,
            tuple(self.entries),
            dict(self.active),
            dict(self.latest),
            dict(self.pending),
            frozenset(self.settlements),
            dict(self.unsettled),
            self.terminal,
            Lineage(self.tables[:len(self.record_offsets) + 1], tuple(self.record_offsets)),
            dict(self.suspensions),
            dict(self.observer_opens),
            dict(self.observer_visits),
            dict(self.observer_closes),
            self.live.copy(),
            self.deadlines.copy(),
        )

    def accept(self, entry: JournalEntry, raw: bytes) -> None:
        row = entry.data
        kind = row.get("record")
        if not known_record(kind):
            raise _inconsistent("record kind is missing or unknown")
        self._terminal_boundary(kind)
        if kind == "rebased":
            self.rebased(entry, raw)
            return
        if kind.startswith("timing_"):
            from .memo_reducer_timing import accept
            accept(self, entry)
            return
        if kind.startswith("observer_"):
            from .memo_reducer_observer import accept
            accept(self, entry)
            return
        if kind.startswith("live_"):
            from .memo_reducer_live import accept
            accept(self, entry)
            return
        handlers = {
            "started": self.started,
            "committed": self.committed,
            "failed": self.failed,
            "suspended": self.suspended,
            "settled": self.settled,
            "invalidated": self.invalidated,
            "terminal": self.finish,
        }
        handlers[kind](entry)

    def _terminal_boundary(self, kind: str) -> None:
        if self.terminal is None or kind in {"started", "invalidated", "rebased"}:
            return
        if self.terminal.data["outcome"] == "failed" and (
            kind.startswith(("observer_", "timing_")) or kind in {"live_scope_entered", "live_turn_reserved"}
        ):
            return
        raise _inconsistent("record follows a terminal without reopening it")

    def identity_attempt(self, row: dict[str, Any]) -> tuple[str, int, str]:
        identity = _text(row.get("identity"), "identity")
        attempt = _ordinal(row.get("attempt"))
        return identity, attempt, self.site_class(identity)

    def site_class(self, identity: str) -> str:
        if "[*]" in identity:
            raise _inconsistent("identity contains an uninstantiated checked-site wildcard")
        kind = class_in(self.site_classes, identity)
        if kind not in _CLASSES:
            raise _inconsistent(f"identity does not resolve to a checked effect site: {identity}")
        return kind

    def started(self, entry: JournalEntry) -> None:
        row = entry.data
        identity, attempt, kind = self.identity_attempt(row)
        required = {"record", "identity", "attempt", "input_digest", "input_parts", "implementation_files", "result_path", "time"}
        _shape(row, required | ({'host_request'} if kind == 'request_input' else set()))
        if self.suspensions or any(self.site_class(i) == 'request_input' for i in self.pending):
            raise _inconsistent('cannot start another effect while a host request is pending')
        if kind == 'request_input':
            from .host_input import validate_request_start_binding
            try:
                request = validate_request_start_binding(row)
                if self.pending or row['implementation_files'] or request['created_at'] != row['time']:
                    raise ValueError('host start has inconsistent evidence')
                self._dependencies(identity, request['depends_on'])
            except (TypeError, ValueError, KeyError, OverflowError) as exc:
                raise _inconsistent(str(exc)) from exc
        expected = self.next_ordinal.get(identity, 1)
        if attempt != expected or identity in self.active:
            raise _inconsistent("started attempt ordinal is not the next available ordinal")
        if any(item.data["effect_class"] == "provider_phased" for item in self.unsettled.values()):
            raise _inconsistent("phased coordinator must settle before another effect starts")
        agents.check_started(self, identity, kind)
        if self.terminal is not None and self.terminal.data.get("outcome") != "failed":
            raise _inconsistent("a completed terminal cannot be reopened by started")
        _digest(row["input_digest"], "input_digest")
        self._parts(row["input_parts"])
        _implementation_files(row["implementation_files"])
        _text(row["result_path"], "result_path")
        _finite_time(row["time"])
        from .memo_reducer_live import check_start as check_live_start
        from .memo_reducer_observer import check_start
        from .memo_reducer_timing import check_start as check_deadline_start
        check_deadline_start(self, identity, row)
        check_live_start(self, row, kind)
        check_start(self, row)
        self.next_ordinal[identity] = attempt + 1
        self.latest[identity] = entry
        # A new ordinal is the durable retry boundary even if the last start tore
        # only after its complete row reached the journal.
        self.pending[identity] = entry
        self.terminal = None

    def _parts(self, value: Any) -> dict[str, str]:
        parts = _object(value, "input_parts")
        for name, digest in parts.items():
            _text(name, "input part name")
            _digest(digest, f"input_parts.{name}")
        return parts

    def committed(self, entry: JournalEntry) -> None:
        row = entry.data
        _shape(row, {"record", "identity", "attempt", "input_digest", "input_parts", "value", "result_path", "result_digest", "implementation_files", "depends_on", "effect_class", "time"},
               {"proof", "host_reply", "exchange_digest", "exchange_omissions", "timing_terminal"})
        identity, attempt, expected_class = self.identity_attempt(row)
        started = self.pending.get(identity)
        if started is None or started.data["attempt"] != attempt:
            raise _inconsistent("committed record has no matching started attempt")
        self._same_input(started.data, row)
        self._check_live_end(identity, attempt, committed=True)
        _digest(row["input_digest"], "input_digest")
        self._parts(row["input_parts"])
        _implementation_files(row["implementation_files"])
        _text(row["result_path"], "result_path")
        _digest(row["result_digest"], "result_digest")
        _finite_time(row["time"])
        if not _json_value(row["value"]):
            raise _inconsistent("committed value is not finite JSON")
        self._check_inline_text(row, expected_class)
        self._dependencies(identity, row["depends_on"])
        if row["effect_class"] != expected_class:
            raise _inconsistent("effect class disagrees with the checked site")
        if "timing_terminal" in row or identity in self.deadlines.reserved or self.deadlines.timers:
            from .memo_reducer_timing import check_terminal_result
            check_terminal_result(self, row, identity)
        self._check_exchange(row, (identity, attempt), expected_class)
        self._check_host_commit(row, started, identity, expected_class)
        if expected_class == "run_ref":
            self._run_ref_proof(row.get("proof"), identity)
            self.unsettled[(identity, attempt)] = entry
        elif expected_class == "provider_phased":
            self._phased_proof(row)
            self.unsettled[(identity, attempt)] = entry
        elif expected_class == "agent_turn":
            agents.check_committed_proof(self, row, identity)
            self.unsettled[(identity, attempt)] = entry
        elif "proof" in row:
            raise _inconsistent("ordinary effect cannot carry coordinator proof")
        if identity in self.active:
            raise _inconsistent("effect identity already has an active commit")
        self.active[identity] = entry
        self.pending.pop(identity)
        self._record_outcome((identity, attempt), entry)

    @staticmethod
    def _check_inline_text(row, effect_class):
        if row["input_parts"].get("delivery") != _TEXT_DELIVERY_DIGEST:
            return
        if effect_class not in {"provider", "agent_turn"} or not isinstance(row["value"], str):
            raise _inconsistent("inline provider result must be a String")
        if row["result_digest"] != canonical_sha256(row["value"]):
            raise _inconsistent("inline provider result digest disagrees with its value")

    def _check_exchange(self, row, key, expected_class):
        if "exchange_digest" not in row and "exchange_omissions" not in row:
            return
        _digest(row.get("exchange_digest"), "exchange_digest")
        if expected_class not in {"provider", "agent_turn"} or key not in self.live.turns:
            raise _inconsistent("exchange evidence requires an exact managed provider or agent turn")
        omissions = row.get("exchange_omissions")
        if (not isinstance(omissions, list)
                or any(not isinstance(item, str) for item in omissions)
                or omissions != sorted(set(omissions))
                or not EXCHANGE_BASE_OMISSIONS <= set(omissions) <= EXCHANGE_OMISSIONS):
            raise _inconsistent("exchange omissions are not canonical")

    def _record_outcome(self, key: tuple[str, int], entry: JournalEntry) -> None:
        if key in self.live.turns:
            self.live.outcomes[key] = entry
            self._record_service_outcome(key, entry)

    def _record_service_outcome(self, key: tuple[str, int], entry: JournalEntry) -> None:
        if self.live.services:
            from .memo_reducer_live import record_service_outcome
            record_service_outcome(self.live, key, entry)

    def _check_host_commit(self, row, started, identity, expected_class):
        if expected_class == 'request_input':
            from .host_input import validate_reply_payload
            try:
                if identity not in self.suspensions or 'proof' in row or row['depends_on'] != started.data['host_request']['depends_on']:
                    raise ValueError('host commit lacks suspension or has inconsistent dependencies')
                validate_reply_payload(started.data['host_request'], row)
            except (TypeError, ValueError, KeyError, OverflowError) as exc:
                raise _inconsistent(str(exc)) from exc
            self.suspensions.pop(identity)
        elif 'host_reply' in row:
            raise _inconsistent('non-host commit carries host provenance')

    def _check_live_end(self, identity: str, attempt: int, *, committed: bool) -> None:
        if self.live.turns:
            from .memo_reducer_live import check_end
            check_end(self, identity, attempt, committed=committed)

    def _phased_proof(self, row):
        try:
            from .phased_providers import validate_phased_commit_proof
            from orchestrator.workflow.run_ref.contracts import canonical_sha256
            if row["result_digest"] != canonical_sha256(row["value"]):
                raise ValueError("phased value digest differs from committed result")
            prompt = row["input_parts"].get("prompt")
            if prompt is None:
                raise ValueError("phased canonical prompt digest missing")
            validate_phased_commit_proof(row.get("proof"), identity=row["identity"],
                attempt=row["attempt"], input_digest=row["input_digest"],
                result_path=row["result_path"], result_digest=row["result_digest"],
                canonical_prompt_sha256=prompt)
        except (TypeError, ValueError, OSError) as exc:
            raise _inconsistent(f"invalid phased coordinator proof: {exc}") from exc

    def _same_input(self, started: dict[str, Any], committed: dict[str, Any]) -> None:
        fields = ("input_digest", "input_parts", "implementation_files", "result_path")
        if any(started[field] != committed[field] for field in fields):
            raise _inconsistent("committed evidence disagrees with its started reservation")

    def _dependencies(self, identity: str, value: Any) -> None:
        if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
            raise _inconsistent("depends_on must be an array of effect identities")
        if len(set(value)) != len(value) or identity in value:
            raise _inconsistent("depends_on contains a duplicate or self dependency")
        for dependency in value:
            self.site_class(dependency)
            if dependency not in self.active:
                raise _inconsistent("depends_on names an effect without an active commit")
            if any(key[0] == dependency and entry.data["effect_class"] == "provider_phased"
                    for key, entry in self.unsettled.items()):
                raise _inconsistent("dependency names an unsettled phased coordinator")

    def _run_ref_proof(self, value: Any, identity: str) -> None:
        proof = _object(value, "coordinator proof")
        if set(proof) != {"settled_result", "artifacts"}:
            raise _inconsistent("coordinator proof must contain settled_result and artifacts")
        artifacts = _object(proof["artifacts"], "coordinator artifacts")
        if not _json_value(artifacts):
            raise _inconsistent("coordinator artifacts are not finite JSON")
        try:
            from orchestrator.workflow.run_ref.contracts import canonical_sha256
            from orchestrator.workflow.run_ref.ledger import settled_result_binding_from_record

            settled = settled_result_binding_from_record(proof["settled_result"])
        except (TypeError, ValueError, OSError) as exc:
            raise _inconsistent(f"coordinator settled result is malformed: {exc}") from exc
        expected_step = f"root.{canonical_sha256(identity).removeprefix('sha256:')}"
        visit = settled.visit
        if (visit.execution_frame_id, visit.call_frame_id, visit.step_id, visit.visit_count) != (
            "root", None, expected_step, 1
        ):
            raise _inconsistent("coordinator proof is not bound to this checked effect identity")

    def failed(self, entry: JournalEntry) -> None:
        row = entry.data
        _shape(row, {"record", "identity", "attempt", "code", "exit_info"}, {"violations", "closure", "retry_at"})
        identity, attempt, kind = self.identity_attempt(row)
        self._pending_attempt(identity, attempt)
        self._check_live_end(identity, attempt, committed=False)
        _text(row["code"], "failure code")
        _object(row["exit_info"], "exit_info")
        _retry_at(row)
        if "violations" in row and not isinstance(row["violations"], list):
            raise _inconsistent("violations must be an array")
        if kind == 'request_input':
            raise _inconsistent('host requests cannot close with failed')
        if "closure" in row and (kind != "command" or row["closure"] not in ("unchanged", "changed")):
            raise _inconsistent("closure is `unchanged` or `changed`, on a command's failure only")
        self.pending.pop(identity)
        self._record_outcome((identity, attempt), entry)

    def suspended(self, entry: JournalEntry) -> None:
        row = entry.data
        _shape(row, {'record', 'identity', 'attempt', 'request_id'})
        identity, attempt, kind = self.identity_attempt(row)
        started = self._pending_attempt(identity, attempt)
        if kind != 'request_input' or self.suspensions or row['request_id'] != started.data['host_request']['request_id']:
            raise _inconsistent('suspension does not match one pending host request')
        self.suspensions[identity] = entry

    def _pending_attempt(self, identity: str, attempt: int) -> JournalEntry:
        started = self.pending.get(identity)
        if started is None or started.data["attempt"] != attempt:
            raise _inconsistent("record has no matching started attempt")
        return started

    def settled(self, entry: JournalEntry) -> None:
        row = entry.data
        _shape(row, {"record", "identity", "attempt", "by"})
        identity, attempt, kind = self.identity_attempt(row)
        key = (identity, attempt)
        commit = self.active.get(identity)
        if kind not in COORDINATOR_CLASSES or commit is None or commit.data["attempt"] != attempt or key not in self.unsettled:
            raise _inconsistent("settled record does not match one unsettled coordinator commit")
        if not isinstance(row["by"], str) or row["by"] not in {"settle", "reconcile"}:
            raise _inconsistent("settled.by must be settle or reconcile")
        self.unsettled.pop(key)
        self.settlements.add(key)
        self._record_service_outcome(key, entry)

    def invalidated(self, entry: JournalEntry) -> None:
        row = entry.data
        _shape(row, {"record", "from_commit", "time"})
        anchor = row["from_commit"]
        if type(anchor) is not int or anchor < 0:
            raise _inconsistent("from_commit must be a non-negative byte offset")
        _finite_time(row["time"])
        self._check_invalidation(anchor)
        self.active = {identity: item for identity, item in self.active.items() if item.offset < anchor}
        self.pending = {identity: item for identity, item in self.pending.items() if item.offset < anchor}
        self.suspensions = {identity: item for identity, item in self.suspensions.items() if identity in self.pending}
        self.terminal = None

    def _check_invalidation(self, anchor: int) -> None:
        if not any(item.offset == anchor for item in self.active.values()):
            raise _inconsistent("invalidation anchor is not an active commit")
        if any(item.offset >= anchor and is_coordinator_class(item.data["effect_class"]) for item in self.active.values()):
            raise _inconsistent("invalidation range contains a committed coordinator")
        from .memo_reducer_live import check_cut
        check_cut(self.live, self.active, anchor, self.unsettled)
        from .memo_reducer_timing import check_cut as check_deadline_cut
        check_deadline_cut(self.deadlines, anchor)
        agents.check_invalidation_cut(self, anchor)
        from .memo_reducer_observer import check_cut
        check_cut(self, anchor)

    def class_at(self, offset: int, identity: str) -> str:
        from .memo_reducer_lineage import class_at
        return class_at(self.tables, self.record_offsets, offset, identity)

    def rebased(self, entry: JournalEntry, raw, *, preview=False) -> None:
        from .memo_reducer_lineage import apply_rebased, source_switch
        from .memo_reducer_live import check_cut, check_switch
        live = source_switch(entry.data)
        pinned = getattr(self.authority, "source_bundle", None) is not None
        if not preview and live != pinned:
            raise _inconsistent("journal mixes ordinary rebases and pinned source authority")
        before = None
        if preview:
            if entry.data["from_offset"] is not None or not pinned or live:
                raise _inconsistent("source switch requires checked authority and full retention")
            check_switch(self)
        elif live:
            self._check_source_ancestor(entry)
            check_switch(self)
            before = self._snapshot(raw[:entry.offset], entry.offset, b"")
        else:
            check_cut(self.live, self.active, entry.data["from_offset"], self.unsettled)
        from .memo_reducer_timing import check_rebase
        old = self.site_classes
        apply_rebased(self, entry)
        check_rebase(self.deadlines, old, self.site_classes, entry.data["from_offset"])
        if before is not None:
            from .live_edit import prove_source_switch
            after = replace(self._snapshot(raw[:entry.end], entry.end, b""), entries=(*self.entries, entry))
            prove_source_switch(self.authority, entry, before, after)

    def _check_source_ancestor(self, entry):
        index = len(self.record_offsets)
        lineage = self.authority.source_lineage
        row = entry.data
        if (index >= min(len(lineage), len(self.authority.earlier))
                or lineage[index] != (entry.offset, row["parent_source_revision"], row["source_revision"])):
            raise _inconsistent("source switch differs from the verified source ancestry")

    def finish(self, entry: JournalEntry) -> None:
        row = entry.data
        outcome = row.get("outcome")
        if outcome == "completed":
            _shape(row, {"record", "outcome", "value"})
            if not _json_value(row["value"]):
                raise _inconsistent("terminal value is not finite JSON")
            from .memo_reducer_live import check_terminal as check_live_terminal
            from .memo_reducer_observer import check_terminal
            check_live_terminal(self)
            check_terminal(self)
        elif outcome == "failed":
            _shape(row, {"record", "outcome", "code", "message"})
            _text(row["code"], "terminal code")
            _text(row["message"], "terminal message")
        else:
            raise _inconsistent("terminal outcome must be completed or failed")
        if (self.pending or self.unsettled or self.deadlines.pending
                or any(timer.closed is None or timer.active for timer in self.deadlines.timers.values())):
            raise _inconsistent("terminal leaves an attempt or coordinator unsettled")
        if self.terminal is not None:
            raise _inconsistent("adjacent terminal records are inconsistent")
        self.terminal = entry


def reduce_memo(raw: bytes, site_classes: Mapping[str, str], earlier=(), *, run: str | None = None,
                authority=None, preview_offset=None) -> MemoSnapshot:
    """Reduce complete records without touching journal bytes; `earlier`: one site table per `rebased` record."""
    if not isinstance(raw, bytes):
        raise TypeError("raw memo must be bytes")
    reducer = _Reducer(site_classes, earlier, run=run, authority=authority)
    # Only the synthetic last record in a full-reuse plan can use the preview check.
    snapshot = reducer.reduce(raw, _resume_cached_prefix(reducer, raw), preview_offset=preview_offset)
    if len(reducer.record_offsets) != len(reducer.tables) - 1:
        raise _inconsistent("journal's rebased records do not end at the caller's program")
    if getattr(authority, "source_bundle", None) is not None:
        if len(reducer.record_offsets) != len(authority.source_lineage) + (preview_offset is not None):
            raise _inconsistent("journal does not contain the complete verified source ancestry")
    global _LAST
    # A synthetic rebase must never supply the cached fold for a durable journal.
    if preview_offset is None:
        _LAST = (reducer, raw[:snapshot.complete_bytes])
    return snapshot


# Reduction is a pure left fold over (checked site tables, complete record bytes): no
# validator reads files or clocks. The last reducer of this process therefore stands
# for every memo whose complete records start with the same bytes, and a later
# reduction folds only the records after them. Any other memo (replaced, truncated,
# another table at any position the fold used) is reduced in full, as before. The saved reducer is never
# mutated again; snapshots share its JournalEntry rows, which consumers only read.
_LAST: tuple[_Reducer, bytes] | None = None
_STATE = ("entries", "active", "latest", "pending", "suspensions", "settlements", "unsettled", "next_ordinal",
          "record_offsets", "observer_opens", "observer_visits", "observer_inputs", "observer_closes", "live", "deadlines")


def _resume_cached_prefix(reducer: _Reducer, raw: bytes) -> int:
    """Load the saved fold into ``reducer`` when ``raw`` extends its bytes; return where to continue."""
    from .memo_reducer_lineage import fold_continues
    cached = _LAST
    if cached is None or not raw.startswith(cached[1]) or not fold_continues(cached[0], reducer):
        return 0
    if cached[0].checked_header != reducer.checked_header:
        return 0
    used = len(cached[0].record_offsets)
    if (getattr(cached[0].authority, "source_lineage", ())[:used]
            != getattr(reducer.authority, "source_lineage", ())[:used]):
        return 0
    run = reducer.live.run
    journal_run = cached[0].live.journal_run
    if run is not None and journal_run is not None and run != journal_run:
        return 0
    for name in _STATE:
        setattr(reducer, name, getattr(cached[0], name).copy())
    reducer.live.run = run
    reducer.terminal = cached[0].terminal
    reducer.site_classes = reducer.tables[len(reducer.record_offsets)]
    return len(cached[1])
