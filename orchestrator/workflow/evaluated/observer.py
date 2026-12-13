"""Bounded coordinator-owned observation state; persistence is supplied by the coordinator hooks."""

from dataclasses import dataclass, field
import json
from typing import Literal

EVIDENCE_LIMIT = 16 * 1024
DEFAULT_TIMEOUT_SEC = 600
ENABLED = False  # Task 6 opens public execution after recovery and preflight integrate.


@dataclass(frozen=True)
class FrozenVisit:
    ordinal: int
    final: bool
    evidence: bytes
    cursor: int


@dataclass
class ObserverState:
    maximum: int
    source_token: object
    watch_token: object
    sequence: int = 0
    committed_cursor: int = 0
    visits: int = 0
    active: FrozenVisit | None = None
    source_done: bool = False
    source_finished: bool = False
    source_error: BaseException | None = None
    review_error: BaseException | None = None
    final_committed: bool = False
    events: list = field(default_factory=list)
    result: object = None
    recovery_gap: bool = False

    def ingest(self, identity, attempt, kind, text):
        self.sequence += 1
        event = dict(sequence=self.sequence, effect=identity, attempt=attempt, kind=kind, text=text)
        if len(_bytes([event])) > EVIDENCE_LIMIT // 2:
            return
        self.events.append(event)
        # Reserve half the visit for completion metadata and the validated source result.
        while self.events and len(_bytes(self.events)) > EVIDENCE_LIMIT // 2:
            self.events.pop(0)

    def freeze(self, final):
        events = [event for event in self.events if event['sequence'] > self.committed_cursor]
        completion = self.result.json_value() if final else None
        payload = dict(events=events, final=final, cursor=self.sequence,
            omitted=max(0, self.sequence - self.committed_cursor - len(events)), recovery_gap=self.recovery_gap,
            result=completion, result_omitted=False)
        if len(_bytes(payload)) > EVIDENCE_LIMIT:
            payload.update(result=None, result_omitted=True)
        evidence = _bytes(payload)
        self.visits += 1
        self.active = FrozenVisit(self.visits, final, evidence, self.sequence)
        return self.active

    def commit(self, visit):
        self.committed_cursor = visit.cursor
        self.events[:] = [event for event in self.events if event['sequence'] > visit.cursor]
        self.final_committed = visit.final
        self.active = None


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def next_visit(state: ObserverState, *, tick: bool) -> Literal['interim', 'final'] | None:
    if state.active is not None or state.final_committed or state.visits >= state.maximum:
        return None
    if state.source_done:
        return 'final'
    if tick and state.sequence > state.committed_cursor and state.visits < state.maximum - 1:
        return 'interim'
    return None


def groups(program):
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    bodies = [program.tree['body'], *(row['body'] for row in program.tree['definitions'].values())]
    return [node for body in bodies for node in _ast_nodes(body) if node.get('k') == 'par-group']


def require_enabled(program):
    if not ENABLED and groups(program):
        from .effect_inputs import _PreflightRefusal
        raise _PreflightRefusal('observer_runtime_unavailable', 'observer execution awaits recovery and public preflight')


def run_group(coordinator, machine, node, environment, owner, activation, loops):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from .parallel import _Item, _Worker, _item_sites
    from .values import coerce_evaluated_value

    def item(branch):
        return _Item(machine, branch, environment, owner, activation, loops, machine.launch_workspace,
            _item_sites(machine, branch['body'], activation, loops))

    source_item, watch_item = item(node['source']), item(node['watch'])
    # Resolve the checked direct agent before launching either branch.
    coordinator.observer_preflight(machine, node, environment, owner, activation, loops)
    tokens = coordinator._register([source_item, watch_item])
    state = ObserverState(node['watch']['max'], *tokens)
    for token in tokens:
        coordinator.observers[token] = state
    reviews = []

    def evaluate(branch_item, token, visit=None):
        local_machine = replace(machine, effect_handler=_Worker(coordinator, token))
        active_loops = loops if visit is None else (*loops, (node['label'], visit.ordinal - 1))
        result = local_machine._body(branch_item.node['body'], environment, owner, activation, active_loops)
        return local_machine._coerce_result(result, branch_item.node['result'], node)

    try:
        coordinator.observer_open(state, node, machine, activation, loops)
        with ThreadPoolExecutor(max_workers=min(2, coordinator.context.get('provider_capacity', 2))) as pool:
            source = pool.submit(evaluate, source_item, tokens[0])
            source.add_done_callback(lambda done: coordinator.queue.put(('wake', (), None)))
            futures = [source]
            try:
                coordinator._observe_group(state, node, pool, source, evaluate, watch_item, reviews, futures)
            except BaseException as exc:
                coordinator._stop(exc)
                coordinator._drain(futures)
                raise
        dependencies = state.result.dependencies | frozenset(d for review in reviews for d in review.dependencies)
        review_value = coerce_evaluated_value([review.json_value() for review in reviews],
            {'kind': 'list', 'item': node['watch']['result']}, dependencies=dependencies)
        local = environment.extend(node['source']['name'], state.result).extend(node['watch']['name'], review_value)
        joined = machine._body(node['join'], local, owner, activation, loops)
        return machine._add_dependencies(joined, dependencies)
    finally:
        coordinator._unregister(tokens)
        for token in tokens:
            coordinator.observers.pop(token, None)


def bounded_input(resolved, parts, timeout):
    """Observer attempts require a finite deadline; ordinary calls retain their existing policy."""
    from dataclasses import replace
    from .agent_turns import ResolvedTurn
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    provider = resolved.provider if isinstance(resolved, ResolvedTurn) else resolved
    policy = {"timeout_sec": timeout, **provider.policy}
    parts = {**parts, "policy": canonical_sha256(policy)}
    provider = replace(provider, policy=policy, input_parts={**provider.input_parts, "policy": parts['policy']})
    resolved = replace(resolved, provider=provider, input_parts=parts) if isinstance(resolved, ResolvedTurn) else provider
    return resolved, parts
