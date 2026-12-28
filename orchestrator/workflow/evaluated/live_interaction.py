"""Checked identities and journal state shared by live interaction and replay."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from types import MappingProxyType
from threading import Event
from time import monotonic, time
from queue import Queue
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .memo_reducer import JournalEntry
    from .timing import DeadlineSite, TimerSite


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
    command: str | None = None


@dataclass(frozen=True, slots=True)
class Decision:
    nonce: str
    disposition: str


class LiveRouteError(RuntimeError):
    def __init__(self, code, message, *, keep_pending=False):
        super().__init__(message)
        self.code = code
        self.keep_pending = keep_pending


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
    profiles: dict[str, str] = field(default_factory=dict)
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

    timing_sites: Mapping[str, DeadlineSite] = field(default_factory=dict)
    timers: Mapping[str, TimerSite] = field(default_factory=dict)
    operator_generation: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "timers", MappingProxyType(dict(self.timers)))
        object.__setattr__(self, "timing_sites", MappingProxyType(dict(self.timing_sites)))
        object.__setattr__(self, "scope_origins", MappingProxyType(dict(self.scope_origins)))
        object.__setattr__(self, "scope_allocations", MappingProxyType(dict(self.scope_allocations)))

    def manages_site(self, identity: str) -> bool:
        return identity in self.managed or any(
            identity.startswith(f"{scope} / body / ") for scope in self.scope_origins)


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
        self.cancelled = Event()
        self.deliveries = Queue()
        self.closed = False
        self.native_closed = Event()
        self.key = None
        policy = getattr(attempt.resolved, 'provider', attempt.resolved).policy
        self.deadline = monotonic() + policy.get('timeout_sec', float('inf'))
        self.capabilities = frozenset(getattr(coordinator.adapter, 'capabilities', lambda attempt: ())(attempt))
        reservation = coordinator._snapshot().live.turns[(attempt.identity, attempt.ordinal)]
        self.profile = reservation.data.get('profile')

    def register(self, session_generation: int, native_turn: str) -> TurnKey:
        attempt = self._attempt
        key = TurnKey(attempt.authority.header['run_id'], attempt.authority.program.digest,
            checked_site(attempt.identity), attempt.identity, attempt.ordinal, session_generation, native_turn)
        self._coordinator.request('live_register', self, key)
        return key

    def open_question(self, question):
        return self._route("open_question", question)

    def selections(self):
        return self._route("selections")

    def steer(self, selection, payload):
        return self._route("steer_from", selection, payload)

    def next_delivery(self, *, timeout=None):
        return self.deliveries.get(timeout=timeout)

    def begin_delivery(self, delivery):
        if self.native_closed.is_set():
            return False
        return self._route("begin_delivery", delivery)

    def finish_delivery(self, delivery, disposition, evidence=None):
        return self._route("finish_delivery", delivery, disposition, evidence)

    def _route(self, operation, *args):
        return self._coordinator.request('live_route', self, operation, args)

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
        self.edit_frozen = False
        self.agent_workspaces = {}
        self.channels = {}
        self.controls = {}
        self.deadlines = []
        self.deadline_sequence = 0
        self.recovery_attempts = {}
        from .live_routing import Routes
        self.routes = Routes(self)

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
        snapshot = self.snapshot()
        binding = resolve_agent_reference(snapshot, reference.json_value(), run_id=self.coordinator.authority.header['run_id'])
        profile = self._check_profile(static, binding, binding.identity, restricted=True)
        row = dict(record='live_scope_entered', scope=scope, agent=binding.identity)
        if profile is not None:
            row['profile'] = profile
        saved = snapshot.live.scopes.get(scope)
        if saved is None:
            self.append(row)
        elif saved.data != row:
            raise MemoError('memo_inconsistent', 'saved scope differs from its checked allocation or profile')
        if scope in snapshot.live.scope_closes:
            self.closing.add(scope)
        self.scopes[scope] = reference

    def leave_scope(self, scope, completed):
        if completed and scope not in self.snapshot().live.scope_closes:
            self.append(dict(record='live_scope_closed', scope=scope))
        reference = self.scopes.pop(scope)
        self.routes.expire_queued_operator(scope, reference.json_value()['identity'])
        self.closing.discard(scope)

    def require_adapter(self):
        from .effect_inputs import _PreflightRefusal
        adapter = self.coordinator.adapter
        if adapter is None:
            raise _PreflightRefusal('live_runtime_unavailable', 'no qualified managed transport is available')
        return adapter

    def _check_profile(self, node, resolved, agent, *, restricted):
        from .effect_inputs import _PreflightRefusal
        adapter = self.require_adapter()
        adapter.preflight(node=node, resolved=resolved)
        select = getattr(adapter, 'checked_profile', None)
        if select is None:
            return None  # legacy in-process adapter fixtures
        snapshot = self.snapshot()
        pinned = snapshot.live.profiles.get(agent)
        allocations = self.coordinator.context["site_classes"].authority.scope_allocations
        lead = restricted or any(checked_site(agent) in candidates for candidates in allocations.values())
        profile = select(node, resolved, restricted=lead)
        if (restricted and profile is None) or (pinned is not None and pinned != profile):
            raise _PreflightRefusal('live_profile_unsupported', 'lead allocation requires its checked restricted profile')
        if profile is not None and pinned is None:
            self._check_profile_history(snapshot, agent, profile)
        return profile

    @staticmethod
    def _check_profile_history(snapshot, agent, profile):
        from .effect_inputs import _PreflightRefusal
        prior = [item for item in snapshot.active_commits.values() if item.data['effect_class'] == 'agent_turn'
                 and item.data['proof']['agent'] == agent]
        if any((row := snapshot.live.turns.get((item.data['identity'], item.data['attempt']))) is None
               or row.data.get('profile') != profile for item in prior):
            raise _PreflightRefusal('live_profile_unsupported', 'agent allocation has prior turns outside the profile')

    def effect_profile(self, node, resolved):
        if node["class"] == "provider":
            adapter = self.require_adapter()
            select = getattr(adapter, "checked_profile", None)
            if select is None:
                return None
            adapter.preflight(node=node, resolved=resolved)
            return select(node, resolved, restricted=False)
        agent = resolved.agent.identity
        return self._check_profile(node, resolved, agent, restricted=False)

    def reserve(self, node, identity, ordinal, resolved, anchor=None, service_input=None):
        agent = predecessor = None
        if node['class'] == 'agent_turn':
            agent = resolved.agent.identity
            if resolved.predecessor is not None:
                predecessor = resolved.predecessor.data['identity']
        profile = getattr(resolved, 'restricted_profile', None)
        if agent is None and profile is None:
            self.require_adapter().preflight(node=node, resolved=resolved)
        authority = self.coordinator.authority
        row = dict(record='live_turn_reserved', activation=identity, attempt=ordinal,
            run=authority.header['run_id'], revision=authority.program.digest, site=checked_site(identity),
            agent=agent, predecessor=predecessor, anchor=anchor)
        if service_input is not None:
            row['service_input'] = service_input
        if profile is not None:
            row['profile'] = profile
        saved = self.snapshot().live.turns.get((identity, ordinal))
        if saved is None:
            self.append(row)
        elif saved.data != row:
            from .memo import MemoError
            raise MemoError('memo_inconsistent', 'saved reservation differs from its reached turn')

    def register(self, target: TurnKey) -> None:
        self._require_owner()
        self.append(dict(record='live_turn_bound', turn=asdict(target)))
        channel = self.channels[(target.activation, target.attempt)]
        channel.key = target
        self.routes.grant_selection(target)

    def respond(self, target, request_id, generation, nonce, reply):
        """Submit an owner's answer after the command ingress authenticates its peer."""
        self._require_owner()
        return self.routes.respond(target, request_id, generation, nonce, reply)

    def reconcile(self, target: TurnKey, nonce: str) -> Decision:
        """Reconcile a durable action against read-only proof of that same native action."""
        from .live_recovery import reconcile_delivery
        self._require_owner()
        return reconcile_delivery(self, target, nonce)

    def offer_steer(self, target: TurnKey, payload: Steer, *, timer=None) -> Decision:
        self._require_owner()
        return self.routes.offer_steer(target, payload, timer=timer)

    def converse(self, scope, expected_predecessor, nonce, prompt):
        self._require_owner()
        return self.routes.converse(scope, expected_predecessor, nonce, prompt)

    def ready(self, attempt):
        """An early worker outcome waits for its own exchanges and service evidence."""
        from .memo_reducer_live import _invalid_service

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
            or any(target == turn and (service not in snapshot.live.outcomes or service in snapshot.unsettled_coordinators
                    or _invalid_service(snapshot.live, service))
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
        if (identity, ordinal) not in snapshot.live.closes:
            self.append(dict(record='live_turn_closed', activation=identity,
                attempt=ordinal, history_digest=snapshot.live.history_digest(identity, ordinal)))

    def schedule_service(self, scope, kind, anchor, prompt, result, done, *, contract=None, timeout_sec=None,
                         service_input=None):
        """Start one checked service turn if capacity and allocation allow it; call done on the writer."""
        self._require_owner()
        if scope not in self.scopes or scope in self.closing:
            return False
        return self.coordinator._schedule_service(scope, kind, anchor, prompt, result, done, contract, timeout_sec,
                                                  service_input)

    @staticmethod
    def wall_time():
        return time()

    def call_at(self, deadline, callback, *args):
        """Schedule a writer callback at an absolute monotonic deadline."""
        from heapq import heappush
        self._require_owner()
        self.deadline_sequence += 1
        heappush(self.deadlines, (deadline, self.deadline_sequence, callback, args))

    def poll_deadlines(self):
        from heapq import heappop
        while self.deadlines and self.deadlines[0][0] <= monotonic():
            _, _, callback, args = heappop(self.deadlines)
            callback(self, *args)
        return max(0, self.deadlines[0][0] - monotonic()) if self.deadlines else None


def service_turn(coordinator, scope, kind, prompt, result, contract, timeout_sec):
    """Instantiate the next checked service site for a new turn."""
    ordinal = coordinator._snapshot().live.ordinals.get((scope, kind), 0)
    identity = f'{scope} / {kind}[{ordinal}]'
    node, operands = service_effect(coordinator.checked_sites, identity,
        coordinator.live.scopes[scope], prompt, result, contract, timeout_sec)
    return node, operands, identity


def service_effect(sites, identity, reference, prompt, result, contract, timeout_sec):
    """Apply frozen service inputs to the checked site at its concrete activation."""
    from .memo import MemoError
    from .values import coerce_evaluated_value

    projected = sites.get(checked_site(identity))
    if projected is None or not projected.get('service'):
        raise MemoError('memo_inconsistent', 'service is outside the checked scope')
    if contract is None:
        if result != {'kind': 'primitive', 'name': 'String'}:
            raise ValueError('service result requires an explicit contract')
        contract = {'kind': 'output_bundle', 'payload': {
            'fields': [{'json_pointer': '', 'name': '__result__', 'type': 'string'}]}}
    text = prompt.replace('{', '{{').replace('}', '}}')
    operands = (reference,)
    policy = {}
    if timeout_sec is not None:
        timeout = {'kind': 'primitive', 'name': 'Int'}
        policy['timeout_sec'] = {'k': 'lit', 'v': timeout_sec}
        operands += (coerce_evaluated_value(timeout_sec, timeout),)
    node = {**projected, 'k': 'perform', 'contract': contract, 'result': result, 'policy': policy,
        'inputs': [], 'dependencies': None, 'prompt': {'template': text, 'fills': []}, 'repeat': 'never'}
    return node, operands


def requires_management(checked, profiles, node, identity, operands, lead_route, *, qualified):
    """Use the dispatch rule for both live attempts and retained ordinary turns."""
    if node["class"] not in {"provider", "agent_turn"}:
        return False
    if lead_route or checked_site(identity) in checked.managed:
        return True
    if node["class"] != "agent_turn":
        return False
    agent = operands[0].json_value()["identity"]
    if agent in profiles():
        return True
    return qualified and any(checked_site(agent) in candidates for candidates in checked.scope_allocations.values())


def preflight_managed(program, *, checked_classes, adapter, interactive, workspace=None):
    """Refuse unavailable managed modes before any effect can launch."""
    from .effect_inputs import _PreflightRefusal
    managed = checked_classes.authority.managed
    roles = checked_classes.authority.scope_origins
    if not roles and not any(checked_classes[site] in {'provider', 'agent_turn'} for site in managed):
        return False
    if adapter is None:
        raise _PreflightRefusal('live_runtime_unavailable', 'no qualified managed transport is available')
    if interactive:
        raise _PreflightRefusal('live_transport_unsupported', 'managed calls require a qualified headless transport')
    check = getattr(adapter, 'preflight_program', None)
    if checked_classes.authority.timers and (check is None or not hasattr(adapter, 'checked_profile')):
        raise _PreflightRefusal('live_profile_unsupported', 'timers require checked monitor and steering profiles')
    if check is not None:
        if any(timer.checker or timer.command for timer in checked_classes.authority.timers.values()):
            if not hasattr(adapter, "supports_skill_start") or not hasattr(adapter, "supports_skill_steer"):
                raise _PreflightRefusal("live_profile_unsupported", "skill actions require distinct native capabilities")
            check(program, checked_classes, workspace=workspace)
        else:
            check(program, checked_classes)
    return True
