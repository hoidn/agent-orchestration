"""Checked identities and journal state shared by live interaction and replay."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .memo_reducer import JournalEntry


@dataclass(frozen=True, slots=True)
class TurnKey:
    run: str
    revision: str
    site: str
    activation: str
    attempt: int
    session_generation: int
    native_turn: str


@dataclass(frozen=True, slots=True)
class Steer:
    nonce: str
    text: str


@dataclass(frozen=True, slots=True)
class Decision:
    nonce: str
    disposition: str


Attempt = tuple[str, int]
RequestKey = tuple[TurnKey, str]


@dataclass(frozen=True, slots=True)
class RequestState:
    opened: JournalEntry
    generation: int = 0
    winner: str | None = None
    cancelled: bool = False

    @property
    def responder(self) -> str | None:
        route = self.opened.data["route"]
        return route[self.generation] if self.generation < len(route) else None


@dataclass(frozen=True, slots=True)
class ActionState:
    proposed: JournalEntry
    disposition: str = "proposed"
    decision: JournalEntry | None = None


@dataclass(slots=True)
class LiveMemo:
    run: str | None = field(default=None, compare=False, repr=False)
    journal_run: str | None = None
    scopes: dict[str, JournalEntry] = field(default_factory=dict)
    scope_closes: dict[str, JournalEntry] = field(default_factory=dict)
    turns: dict[Attempt, JournalEntry] = field(default_factory=dict)
    bindings: dict[Attempt, TurnKey] = field(default_factory=dict)
    routes: dict[Attempt, tuple[str, ...]] = field(default_factory=dict)
    requests: dict[RequestKey, RequestState] = field(default_factory=dict)
    services: dict[tuple[TurnKey, str, int], Attempt] = field(default_factory=dict)
    ordinals: dict[tuple[str, str], int] = field(default_factory=dict)
    actions: dict[str, ActionState] = field(default_factory=dict)
    histories: dict[Attempt, str] = field(default_factory=dict)
    closes: dict[Attempt, JournalEntry] = field(default_factory=dict)
    outcomes: dict[Attempt, JournalEntry] = field(default_factory=dict)

    def copy(self) -> LiveMemo:
        values = ((item.name, getattr(self, item.name)) for item in fields(self))
        return LiveMemo(**{name: value.copy() if isinstance(value, dict) else value for name, value in values})

    def history_digest(self, activation: str, attempt: int) -> str:
        return self.histories[(activation, attempt)]


@dataclass(frozen=True, slots=True)
class SiteAuthority:
    revision: str
    exposed: frozenset[str]
    scope_origins: Mapping[str, tuple[str, ...]]
    managed: frozenset[str] = frozenset()
    scope_allocations: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "scope_origins", MappingProxyType(dict(self.scope_origins)))
        object.__setattr__(self, "scope_allocations", MappingProxyType(dict(self.scope_allocations)))


class LiveSiteClasses(dict[str, str]):
    """The usual site classes plus checked metadata used only by live records."""

    def __init__(self, classes: dict[str, str], authority: SiteAuthority):
        super().__init__(classes)
        self.authority = authority

    def copy(self) -> LiveSiteClasses:
        return LiveSiteClasses(dict(self), self.authority)


class ManagedChannel:
    """One adapter worker's authenticated queue entry point."""

    def __init__(self, coordinator, attempt):
        self._coordinator = coordinator
        self._attempt = attempt
        self.stopping = coordinator.stopping

    def register(self, session_generation: int, native_turn: str) -> TurnKey:
        attempt = self._attempt
        key = TurnKey(attempt.authority.header['run_id'], attempt.authority.program.digest,
            checked_site(attempt.identity), attempt.identity, attempt.ordinal, session_generation, native_turn)
        self._coordinator.request('live_register', self, key)
        return key

    def call(self, callback, *args):
        return self._coordinator.request('live_call', self, callback, args)

    def receipt(self, write, *args, **kwargs):
        return self._coordinator.request('live_receipt', self, write, args, kwargs)

    def track_control(self, control):
        self._coordinator.request('live_control', self, control)


def checked_site(identity):
    import re
    return re.sub(r'\[\d+\]', '[*]', identity)


class LiveWriter:
    """Run-local owner of managed transitions and asynchronous service admission."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.scopes = {}
        self.closing = set()
        self.agent_workspaces = {}
        self.channels = {}
        self.controls = {}
        self.deadlines = []
        self.deadline_sequence = 0

    def _require_owner(self):
        from threading import get_ident
        if get_ident() != self.coordinator.thread:
            raise RuntimeError('managed journal access requires the run writer')

    def snapshot(self):
        self._require_owner()
        return self.coordinator._snapshot()

    def append(self, row):
        from .runtime import append_record
        self._require_owner()
        authority = self.coordinator.authority
        return append_record(authority.memo_path, row, run_files=authority.run_files, checked_authority=authority)

    def enter_scope(self, scope, reference, enclosing):
        from .agent_sessions import resolve_agent_reference
        from .memo import MemoError
        static = self.coordinator.checked_sites.get(checked_site(scope))
        if static is None or static['class'] != 'lead_scope' or any(parent not in self.scopes for parent in enclosing):
            raise MemoError('memo_inconsistent', 'scope is outside the current checked lead route')
        binding = resolve_agent_reference(self.snapshot(), reference.json_value(), run_id=self.coordinator.authority.header['run_id'])
        self.require_adapter().preflight(node=static, resolved=binding)
        self.append(dict(record='live_scope_entered', scope=scope, agent=binding.identity))
        self.scopes[scope] = reference

    def leave_scope(self, scope):
        self.append(dict(record='live_scope_closed', scope=scope))
        self.scopes.pop(scope)
        self.closing.discard(scope)

    def require_adapter(self):
        from .effect_inputs import _PreflightRefusal
        adapter = self.coordinator.adapter
        if adapter is None:
            raise _PreflightRefusal('live_runtime_unavailable', 'no qualified managed transport is available')
        return adapter

    def reserve(self, node, identity, ordinal, resolved, anchor=None):
        self.require_adapter().preflight(node=node, resolved=resolved)
        agent = predecessor = None
        if node['class'] == 'agent_turn':
            agent = resolved.agent.identity
            if resolved.predecessor is not None:
                predecessor = resolved.predecessor.data['identity']
        authority = self.coordinator.authority
        self.append(dict(record='live_turn_reserved', activation=identity, attempt=ordinal,
            run=authority.header['run_id'], revision=authority.program.digest, site=checked_site(identity),
            agent=agent, predecessor=predecessor, anchor=anchor))

    def register(self, target: TurnKey) -> None:
        self._require_owner()
        self.append(dict(record='live_turn_bound', turn=asdict(target)))

    def ready(self, attempt):
        """An early worker outcome waits for its own exchanges and service evidence."""
        snapshot = self.snapshot()
        key = attempt.identity, attempt.ordinal
        turn = snapshot.live.bindings.get(key)
        if turn is None:
            return True
        target_key = asdict(turn)
        return not (
            any(target == turn and not request.cancelled and (
                request.winner is None or snapshot.live.actions[request.winner].disposition != 'acknowledged')
                for (target, _), request in snapshot.live.requests.items())
            or any(action.proposed.data['turn'] == target_key and action.disposition not in
                {'acknowledged', 'expired', 'rejected'} for action in snapshot.live.actions.values())
            or any(target == turn and (service not in snapshot.live.outcomes or service in snapshot.unsettled_coordinators)
                for (target, _, _), service in snapshot.live.services.items()))

    def close_turn(self, attempt, error):
        from .memo import MemoError
        snapshot = self.snapshot()
        key = attempt.identity, attempt.ordinal
        if error is None and key not in snapshot.live.bindings:
            raise MemoError('memo_inconsistent', 'managed result lacks a native turn binding')
        self.close_reserved(*key, snapshot=snapshot)
        self.controls.pop(self.channels[key], None)
        self.channels.pop(key)

    def close_reserved(self, identity, ordinal, *, snapshot=None):
        snapshot = self.snapshot() if snapshot is None else snapshot
        self.append(dict(record='live_turn_closed', activation=identity,
            attempt=ordinal, history_digest=snapshot.live.history_digest(identity, ordinal)))

    def schedule_service(self, scope, kind, anchor, prompt, result, done, *, contract=None, timeout_sec=None):
        """Start one checked service turn if capacity and allocation allow it; call done on the writer."""
        self._require_owner()
        if scope not in self.scopes or scope in self.closing:
            return False
        return self.coordinator._schedule_service(scope, kind, anchor, prompt, result, done, contract, timeout_sec)

    def call_at(self, deadline, callback, *args):
        """Schedule a writer callback at an absolute monotonic deadline."""
        from heapq import heappush
        self._require_owner()
        self.deadline_sequence += 1
        heappush(self.deadlines, (deadline, self.deadline_sequence, callback, args))

    def poll_deadlines(self):
        from heapq import heappop
        from time import monotonic
        while self.deadlines and self.deadlines[0][0] <= monotonic():
            _, _, callback, args = heappop(self.deadlines)
            callback(self, *args)
        return max(0, self.deadlines[0][0] - monotonic()) if self.deadlines else None


def service_turn(coordinator, scope, kind, prompt, result, contract, timeout_sec):
    """Instantiate a checked service site with trusted, deterministically rendered input."""
    from .memo import MemoError
    from .values import coerce_evaluated_value

    projected = coordinator.checked_sites.get(f'{checked_site(scope)} / {kind}[*]')
    if projected is None or projected.get('service') != kind:
        raise MemoError('memo_inconsistent', 'service is outside the checked scope')
    if contract is None:
        if result != {'kind': 'primitive', 'name': 'String'}:
            raise ValueError('service result requires an explicit contract')
        contract = {'kind': 'output_bundle', 'payload': {
            'fields': [{'json_pointer': '', 'name': '__result__', 'type': 'string'}]}}
    text = prompt.replace('{', '{{').replace('}', '}}')
    operands = (coordinator.live.scopes[scope],)
    policy = {}
    if timeout_sec is not None:
        timeout = {'kind': 'primitive', 'name': 'Int'}
        policy['timeout_sec'] = {'k': 'lit', 'v': timeout_sec}
        operands += (coerce_evaluated_value(timeout_sec, timeout),)
    node = {**projected, 'k': 'perform', 'contract': contract, 'result': result, 'policy': policy,
        'inputs': [], 'dependencies': None, 'prompt': {'template': text, 'fills': []}, 'repeat': 'never'}
    ordinal = coordinator._snapshot().live.ordinals.get((scope, kind), 0)
    return node, operands, f'{scope} / {kind}[{ordinal}]'
