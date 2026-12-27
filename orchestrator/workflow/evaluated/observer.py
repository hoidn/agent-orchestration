"""Bounded coordinator-owned observation state; persistence is supplied by the coordinator hooks."""

from dataclasses import dataclass, field
import json
from typing import Literal

EVIDENCE_LIMIT = 16 * 1024
DEFAULT_TIMEOUT_SEC = 600
ENABLED = True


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
    changed_sequence: int = 0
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
    group: str = ""
    watch_site: str = ""
    source_sites: list[str] = field(default_factory=list)
    restored_visits: list[FrozenVisit] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)

    def started(self, identity, attempt):
        prior = self.attempts.get(identity)
        if prior is not None:
            self.ingest(identity, prior, 'superseded', '')
        self.attempts[identity] = attempt
        self.ingest(identity, attempt, 'started', '')

    def progress(self, identity, attempt, kind, text):
        if self.attempts.get(identity) != attempt:
            kind = 'stale-' + kind
        self.ingest(identity, attempt, kind, text)

    def ingest(self, identity, attempt, kind, text):
        self.sequence += 1
        if kind != 'started':
            self.changed_sequence = self.sequence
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
    if tick and state.changed_sequence > state.committed_cursor and state.visits < state.maximum - 1:
        return 'interim'
    return None


def groups(program):
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    bodies = [program.tree['body'], *(row['body'] for row in program.tree['definitions'].values())]
    return [node for body in bodies for node in _ast_nodes(body)
            if node.get('k') == 'par-group' and node['version'] == 1]


def require_enabled(program, *, interactive=False):
    observed = groups(program)
    if not observed:
        return
    if not ENABLED:
        from .effect_inputs import _PreflightRefusal
        raise _PreflightRefusal('observer_runtime_unavailable', 'observer execution awaits recovery and public preflight')
    if interactive:
        from .effect_inputs import _PreflightRefusal
        raise _PreflightRefusal('observer_source_unsupported', 'observed sources require a headless provider call; omit --chat')
    from orchestrator.providers.executor import ProviderExecutor
    from orchestrator.providers.registry import ProviderRegistry
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    registry = ProviderRegistry()
    for group in observed:
        for node in _ast_nodes(group['source']['body']):
            if node.get('class') == 'provider' and not registry.supports_observer_reviewer(node['provider']):
                from .effect_inputs import _PreflightRefusal
                raise _PreflightRefusal('observer_source_unsupported', 'observed progress requires a built-in Codex or Pi provider')
        for node in _ast_nodes(group['watch']['body']):
            if node.get('class') == 'agent_turn':
                for provider in node['origins']:
                    ProviderExecutor('.', registry).reviewer_preflight(provider)


def launch_notices(program):
    """Describe the checked sharing boundary without printing prompts or evidence."""
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    for group in groups(program):
        sources = [node for node in _ast_nodes(group['source']['body']) if node.get('class') in {'provider', 'command'}]
        source_description = ', '.join(f"{source.get('provider', 'command')} at {source['site']}" for source in sources)
        watch = next(node for node in _ast_nodes(group['watch']['body']) if node.get('class') == 'agent_turn')
        yield (f"Observation: source {source_description}; "
            f"recipient {', '.join(watch['origins'])} agent at {watch['site']}; "
            f"every {group['watch']['every_ms']}ms; cap {group['watch']['max']} visits (last reserved for completion).")
        yield ("Shares assistant progress, tool names, effect/attempt boundaries and validated completion; "
            "reviewer uses trusted local read-only tools (Codex sandbox or Pi read,grep,find,ls; Pi has no OS filesystem isolation). "
            "Progress may contain sensitive prose; "
            "files may change during review. No confidentiality guarantee.")


def branch_effect(machine, branch, environment, owner, activation, loops):
    """Resolve the first effect; later data-dependent policies are checked when reached."""
    body = branch['body']
    while body['value'].get('k') != 'perform':
        value = machine._bound(body['value'], environment, owner, activation, loops)
        environment = environment.extend(body['name'], value)
        body = body['body']
    effect = body['value']
    timeout = effect.get('policy', {}).get('timeout_sec')
    if timeout is not None:
        from .providers import ProviderTimeoutNonpositive
        value = machine._value(timeout, environment, owner, activation, loops).json_value()
        if value < 1:
            raise ProviderTimeoutNonpositive(value, [])
    return effect, environment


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
        pending = state.active
        for visit in state.restored_visits:
            state.active = visit
            reviews.append(evaluate(watch_item, tokens[1], visit))
            state.commit(visit)
        state.active = pending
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


def binding(machine, node, activation, loops):
    from .parallel import _partial_identity
    from .machine import site_nodes
    def path(site):
        return _partial_identity(machine, machine._identity((*activation, *machine._segments(site))), loops)
    group = path(node['source']['site'])
    watch_scope = path(node['watch']['site'])
    sites = site_nodes(machine.program)
    concrete = [_partial_identity(machine, site, loops) for site in sites]
    sources = [site for site in concrete if site.startswith(group + ' / ')]
    watch = [site for site in concrete if site.startswith(watch_scope + ' / ')]
    if len(watch) != 1:
        from .memo import MemoError
        raise MemoError('memo_inconsistent', 'observer must have one checked reviewer site')
    return dict(group=group, version=node['version'], maximum=node['watch']['max'],
        every_ms=node['watch']['every_ms'], source_sites=sources, watch_site=watch[0])


def records(snapshot, group):
    visits = [entry for entry in snapshot.observer_visits.values() if entry.data['group'] == group]
    return snapshot.observer_opens.get(group), visits, snapshot.observer_closes.get(group)


def frozen(entry):
    row = entry.data
    return FrozenVisit(row['ordinal'], row['final'], row['evidence'].encode('utf-8'), row['cursor'])


def input_context(snapshot, identity):
    """Re-resolve replay/recovery inputs from the same frozen bytes as fresh dispatch."""
    if snapshot is None:
        return {}
    visit = snapshot.observer_visits.get(identity)
    if visit is not None:
        return dict(observation=visit.data['evidence'].encode('utf-8'), observer_timeout=DEFAULT_TIMEOUT_SEC)
    if any(identity in entry.data['source_sites'] for entry in snapshot.observer_opens.values()):
        return dict(observer_timeout=DEFAULT_TIMEOUT_SEC)
    return {}


def _append(coordinator, row):
    from . import runtime
    return runtime.append_record(coordinator.authority.memo_path, row,
        run_files=coordinator.authority.run_files, checked_authority=coordinator.authority)


def open_scope(coordinator, state, node, machine, activation, loops):
    from .memo import MemoError
    description = binding(machine, node, activation, loops)
    state.group = description['group']
    state.watch_site = description['watch_site']
    state.source_sites = description['source_sites']
    snapshot = coordinator._snapshot()
    opened, visits, closed = records(snapshot, state.group)
    state.attempts = {site: snapshot.latest_starts[site].data['attempt']
        for site in state.source_sites if site in snapshot.latest_starts}
    if opened is None:
        _append(coordinator, dict(record='observer_open', **description))
        state.restored_visits = []
        return
    if opened.data != dict(record='observer_open', **description):
        raise MemoError('memo_inconsistent', 'observer activation differs from the checked group')
    state.restored_visits = [frozen(entry) for entry in visits if entry.data['identity'] in snapshot.active_commits]
    state.visits = len(visits)
    if visits:
        state.sequence = visits[-1].data['cursor']
        last = visits[-1]
        if last.data['identity'] not in snapshot.active_commits:
            state.active = frozen(last)
    if closed is not None:
        row = closed.data
        state.sequence, state.events, state.recovery_gap = row['cursor'], list(row['events']), row['recovery_gap']
    else:
        state.sequence += 1
        state.changed_sequence = state.sequence
        state.recovery_gap = True


def freeze_scope(coordinator, state, visit):
    from .memo_reducer_observer import digest
    identity = state.watch_site.replace('[*]', f'[{visit.ordinal - 1}]')
    _append(coordinator, dict(record='observer_frozen', group=state.group, identity=identity,
        ordinal=visit.ordinal, final=visit.final, evidence=visit.evidence.decode('utf-8'),
        evidence_digest=digest(visit.evidence.decode('utf-8')), cursor=visit.cursor))


def save_input(coordinator, state, visit, identity, resolved, parts):
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    from .attempts import attempt_paths
    snapshot = coordinator._snapshot()
    commit = snapshot.active_commits.get(identity)
    result_path = commit.data['result_path'] if commit is not None else attempt_paths(snapshot, identity)[2]
    row = dict(record='observer_input', group=state.group, identity=identity,
        result_path=result_path, prompt=resolved.provider.prompt,
        canonical_prompt=resolved.provider.digested_prompt, input_parts=parts,
        input_digest=canonical_sha256(parts),
        predecessor=None if resolved.predecessor is None else resolved.predecessor.data['identity'])
    # A committed/recovered attempt already owns its exact rendered input.
    existing = [entry.data for entry in coordinator._snapshot().entries if entry.data['record'] == 'observer_input'
        and entry.data['identity'] == identity and entry.data['result_path'] == row['result_path']]
    if existing:
        if existing[-1] != row:
            from .memo import MemoError
            raise MemoError('memo_inconsistent', 'observer rendered input differs from its frozen reservation')
        return
    _append(coordinator, row)


def close_scope(coordinator, state, result):
    from .memo import MemoError
    snapshot = coordinator._snapshot()
    result = source_result(result, snapshot, state.source_sites)
    _opened, _visits, closed = records(snapshot, state.group)
    if closed is not None:
        if closed.data['value'] != result.json_value() or closed.data['depends_on'] != sorted(result.dependencies):
            raise MemoError('memo_inconsistent', 'observer close differs from the validated source result')
    else:
        _append(coordinator, dict(record='observer_closed', group=state.group, value=result.json_value(),
            depends_on=sorted(result.dependencies), cursor=state.sequence, events=state.events,
            recovery_gap=state.recovery_gap))
    state.source_done, state.result = True, result


def source_result(result, snapshot, sites):
    """The whole source branch remains a barrier even when its final expression is pure."""
    from dataclasses import replace
    committed = frozenset(identity for identity in sites if identity in snapshot.active_commits)
    return replace(result, dependencies=result.dependencies | committed)
