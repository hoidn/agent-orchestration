"""Read reached effect prefixes using stored values and structured order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from orchestrator.workflow.pure_expr import PureExprEvaluationError

from .authority import workspace_result_locator
from .effect_inputs import effect_dependencies
from .live_interaction import service_effect
from .machine import evaluate_closed_program, site_nodes
from .memo import JournalEntry, MemoError
from .memo_reducer import is_coordinator_class
from .provider_io import WorkflowIOReader
from .values import EvaluatedValue, coerce_evaluated_value


class MissingCommit(Exception):
    def __init__(self, identity: str):
        self.identity = identity


@dataclass(frozen=True)
class ReachedEffect:
    node: Mapping[str, Any]
    operands: tuple[EvaluatedValue, ...]
    identity: str
    owner: str
    reader: WorkflowIOReader | None
    commit: JournalEntry | None = None
    launch_workspace: EvaluatedValue | None = None
    lead_route: tuple[str, ...] = ()
    releases: frozenset[str] = frozenset()


@dataclass
class _Order:
    predecessors: tuple[JournalEntry, ...] = ()
    parallel: bool = False
    map_barrier: int | float = -1


@dataclass
class Prefix:
    commits: list[ReachedEffect] = field(default_factory=list)
    frontiers: list[ReachedEffect] = field(default_factory=list)
    value: Any = None
    halted: bool = False
    fault: PureExprEvaluationError | None = None
    fault_in_parallel: bool = False
    deadlines: set[str] = field(default_factory=set)
    checks: set[str] = field(default_factory=set)
    timers: set[str] = field(default_factory=set)
    visit_text: dict[tuple[str, int], str] = field(default_factory=dict)
    pending_transition: bool = False


class _Discovery:
    def __init__(self, authority, snapshot, *, trace=None, forecast=False):
        self.trace = trace
        self.forecast = forecast
        self.authority = authority
        self.snapshot = snapshot
        self.prefix = Prefix()
        self.consumed = set()
        self.frontiers = set()
        self.item_faults = set()
        self.order = _Order()
        self.starts = {}
        self.settlements = {}
        self.agent_cursor = {}
        self.observer_groups = set()
        self.lead_scopes = {}
        self.scope_releases = {}
        self.agent_workspaces = {}
        self.agent_turns = []
        self.service_sites = {}
        self.service_turns = {key: row for key, row in snapshot.live.turns.items() if row.data['anchor'] is not None}
        for entry in snapshot.entries:
            row = entry.data
            if row['record'] in {'started', 'settled'}:
                key = row['identity'], row['attempt']
                target = self.starts if row['record'] == 'started' else self.settlements
                target[key] = entry

    def __call__(self, node, operands, identity, owner, reader, *, launch_workspace=None, lead_route=(),
                 releases=frozenset()):
        if self.trace is not None:
            self.trace.current = identity
        if identity in self.consumed or identity in self.frontiers:
            raise MemoError('memo_inconsistent', 'effect identity is reached more than once')
        commit = self.snapshot.active_commits.get(identity)
        reached = ReachedEffect(node, operands, identity, owner, reader, commit, launch_workspace, lead_route, releases)
        if self.trace is not None:
            self._check_retained_starts(reached)
        if node.get('timing_role') == 'predicate' and self._missing_check(reached):
            return coerce_evaluated_value(False, node['result'])
        if commit is None:
            self._frontier(reached)
            raise MissingCommit(identity)
        self._check_order(commit)
        dependencies = effect_dependencies(operands, launch_workspace, releases)
        if node['class'] == 'agent_turn':
            turn = commit, dependencies, operands[0].json_value()['identity']
            if self.service_turns:
                self.agent_turns.append(turn)
            else:
                self._advance_agent_cursor(*turn)
        elif dependencies != commit.data['depends_on']:
            raise MemoError('memo_inconsistent', 'committed dependencies differ from reached operands')
        if node['class'] == 'agent' and (self.service_turns or self.trace is not None):
            self.agent_workspaces[identity] = launch_workspace
        self.consumed.add(identity)
        self.prefix.commits.append(reached)
        if self.trace is not None:
            self.trace.effect(reached)
        self.order.predecessors = (commit,)
        started = self.starts[(identity, commit.data["attempt"])]
        self._check_release(reached, started)
        return committed_value(self.authority, node, commit, identity, started=started, operands=operands, releases=releases)

    def _check_release(self, reached, started):
        if reached.node['class'] == 'request_input':
            return
        from .effect_inputs import release_digest
        parts = started.data['input_parts']
        expected = release_digest(self.snapshot, reached.releases) if reached.releases else None
        if parts.get('wait_releases') != expected:
            raise MemoError('memo_inconsistent', 'started inputs differ from the reached guard releases')

    def _missing_check(self, reached):
        from .wait_evidence import binding

        identity = reached.identity
        state = self.snapshot.deadlines
        reserved = state.reserved.get(identity)
        if reserved is None:
            return False
        if identity in self.prefix.checks:
            raise MemoError('memo_inconsistent', 'predicate reached more than once')
        self.prefix.checks.add(identity)
        if self.trace is not None:
            self.trace.predicate(reached)
        expected = binding(self.authority, self.snapshot, reached.node, reached.operands,
                           reached.launch_workspace, reached.releases)
        if reserved.data['binding'] != expected:
            raise MemoError('memo_inconsistent', 'reservation differs from reached guard inputs')
        self._check_barrier(reserved)
        captured = state.captured.get(identity)
        if captured is None:
            return False
        self.order.map_barrier = max(self.order.map_barrier, captured.offset)
        return None in captured.data['contents']

    def _check_barrier(self, entry, subject='predicate'):
        if (entry.offset <= self.order.map_barrier or
                any(entry.offset <= self._settled_offset(commit) for commit in self.order.predecessors)):
            raise MemoError('memo_inconsistent', f'{subject} precedes its structured predecessor')

    def decision(self, identity, verdict):
        decision = self.snapshot.deadlines.decided.get(identity)
        if decision is None:
            self._transition(identity)
        if (decision.data['value'] is True) != verdict.value:
            raise MemoError('memo_inconsistent', 'decision differs from its reached predicate')
        if self.trace is not None:
            self.trace.record('decision', identity, verdict)
        self.order.map_barrier = max(self.order.map_barrier, decision.offset)

    def deadline(self, identity):
        from .timing import deadline

        checked = self.snapshot.lineage.tables[-1].authority
        deadline(checked, identity)
        if identity in self.prefix.deadlines:
            raise MemoError('memo_inconsistent', 'deadline is reached more than once')
        self.prefix.deadlines.add(identity)
        wake = self.snapshot.deadlines.woken.get(identity)
        if wake is None:
            self._transition(identity)
        if self.trace is not None:
            self.trace.record('deadline', identity)
        self.order.map_barrier = max(self.order.map_barrier, wake.offset)

    def _service_effect(self, reservation):
        row = reservation.data
        scope = row['anchor']['scope']
        if self.trace is not None:
            self.trace.current = row['activation']
        reference = self.lead_scopes.get(scope)
        if reference is None or reference.json_value()['identity'] != row['agent']:
            raise MemoError('memo_inconsistent', 'service evidence differs from its reached lead scope')
        data = row.get('service_input')
        if data is None:
            if self.trace is not None:
                self.trace.refuse(row['activation'], 'service lacks frozen inputs')
            return None
        program = self.authority.program_at(reservation.offset)
        if program.digest not in self.service_sites:
            self.service_sites[program.digest] = site_nodes(program)
        node, operands = service_effect(self.service_sites[program.digest], row['activation'], reference,
            data['prompt'], data['result'], data['contract'], data['timeout_sec'])
        key = row['activation'], row['attempt']
        commit = self.snapshot.active_commits.get(key[0])
        if self.snapshot.live.outcomes.get(key) != commit:
            commit = None
        return ReachedEffect(node, operands, key[0], '', None, commit,
            self.agent_workspaces[row['agent']], self.snapshot.live.routes[key], self.scope_releases[scope])

    def _collect_service_history(self):
        for key, reservation in self.service_turns.items():
            reached = self._service_effect(reservation)
            outcome = self.snapshot.live.outcomes.get(key)
            if outcome is None:
                if reached is not None:
                    self.prefix.frontiers.append(reached)
                continue
            if outcome != self.snapshot.active_commits.get(key[0]):
                if self.trace is not None and reached is not None:
                    self._retain_failure(key, reached, outcome)
                continue
            dependencies = outcome.data['depends_on']
            if reached is not None:
                committed_value(self.authority, reached.node, outcome, reached.identity)
                self._check_release(reached, self.starts[key])
                dependencies = effect_dependencies(reached.operands, reached.launch_workspace, reached.releases)
                self.prefix.commits.append(reached)
            self.consumed.add(key[0])
            self.agent_turns.append((outcome, dependencies, reservation.data['agent']))

    def _retain_failure(self, key, reached, outcome):
        start = self.starts[key]
        self._check_release(reached, start)
        self.trace.failed(key, reached, start, outcome)

    def _advance_agent_cursor(self, commit, dependencies, agent):
        """Use journal order for shared allocations even when sibling traversal interleaves."""
        proof = commit.data['proof']
        head = self.agent_cursor.get(agent)
        if proof['agent'] != agent or proof['predecessor'] != head:
            raise MemoError('memo_inconsistent', 'agent turn differs from the reached allocation or predecessor')
        self.agent_cursor[agent] = commit.data['identity']
        if sorted(set(dependencies) | ({head} if head else set())) != commit.data['depends_on']:
            raise MemoError('memo_inconsistent', 'committed dependencies differ from reached operands')

    def _transition(self, identity):
        self.prefix.pending_transition = True
        raise MissingCommit(identity)

    def _frontier(self, reached):
        self.frontiers.add(reached.identity)
        self.prefix.frontiers.append(reached)
        pending = self.snapshot.pending_starts.get(reached.identity)
        if pending is not None:
            if reached.node['class'] == 'request_input':
                from .host_input import validate_checked_request
                validate_checked_request(self.authority, reached.node, pending, operands=reached.operands, releases=reached.releases)
            self._check_release(reached, pending)
            self._check_order(pending, committed=False)

    def _check_retained_starts(self, reached):
        """The successful attempt can follow a barrier that an earlier attempt crossed."""
        current = None if reached.commit is None else reached.commit.data['attempt']
        for attempt in self.trace.attempts.get(reached.identity, ()):
            if attempt != current:
                start = self.starts[reached.identity, attempt]
                self._check_order(start, committed=False)
                self._check_release(reached, start)

    def _check_order(self, entry, *, committed=True):
        key = entry.data['identity'], entry.data['attempt']
        start = self.starts[key]
        for predecessor in self.order.predecessors:
            if committed and entry.offset <= predecessor.offset:
                raise MemoError('memo_inconsistent', 'active commits are not reachable in journal order')
            if self.order.parallel or self.trace is not None:
                barrier = self._settled_offset(predecessor)
                if start.offset <= barrier:
                    raise MemoError('memo_inconsistent', 'effect starts before its structured predecessor completes')
        if start.offset <= self.order.map_barrier:
            raise MemoError('memo_inconsistent', 'effect starts before its structured predecessor completes')

    def _settled_offset(self, commit):
        if not is_coordinator_class(commit.data['effect_class']):
            return commit.offset
        key = commit.data['identity'], commit.data['attempt']
        settlement = self.settlements.get(key)
        return float('inf') if settlement is None else settlement.offset

    def parallel_map(self, machine, node, environment, owner, activation, loops):
        if self.trace is not None:
            return self.trace.group(self._parallel_map, machine, node, environment, owner, activation, loops)
        return self._parallel_map(machine, node, environment, owner, activation, loops)

    def _parallel_map(self, machine, node, environment, owner, activation, loops):
        source = machine._parallel_source(node, environment, owner, activation, loops)
        outer = self.order
        barrier = outer.map_barrier
        commits_before = len(self.prefix.commits)
        tails, results, faults = [], [], []
        try:
            for index, item in enumerate(source.value):
                self.order = _Order(outer.predecessors, True, barrier)
                try:
                    result = self._item(machine, node, environment, owner, activation, loops, index, item, source)
                    results.append(result)
                except (MissingCommit, PureExprEvaluationError) as exc:
                    faults.append(exc)
                tails.extend(self.order.predecessors)
                outer.map_barrier = max(outer.map_barrier, self.order.map_barrier)
        finally:
            self.order = outer
        self._complete_map(outer, tails, commits_before)
        if faults:
            raise faults[0]
        dependencies = source.dependencies | frozenset(d for result in results for d in result.dependencies)
        return coerce_evaluated_value([result.json_value() for result in results],
            node['result'], dependencies=dependencies, context='parallel map result')

    def _complete_map(self, outer, tails, commits_before):
        if len(self.prefix.commits) == commits_before:
            return
        outer.predecessors = tuple({entry.offset: entry for entry in tails}.values())
        outer.map_barrier = max(outer.map_barrier, *(self._settled_offset(entry) for entry in tails))

    def _item(self, machine, node, environment, owner, activation, loops, index, item, source):
        local, workspace = machine._parallel_item(node, environment, owner, activation, loops,
            index, item, source)
        item_machine = replace(machine, launch_workspace=workspace)
        try:
            result = item_machine._body(node['body'], local, owner, activation, (*loops, (node['label'], index)))
        except PureExprEvaluationError as exc:
            self.item_faults.add(exc)
            raise
        result = machine._coerce_result(result, node['result']['item'], node)
        return machine._add_dependencies(result, workspace.dependencies | source.dependencies)

    def parallel_group(self, machine, node, environment, owner, activation, loops):
        if self.trace is not None:
            return self.trace.group(self._parallel_group, machine, node, environment, owner, activation, loops)
        return self._parallel_group(machine, node, environment, owner, activation, loops)

    def _parallel_group(self, machine, node, environment, owner, activation, loops):
        if node['version'] == 2:
            return self._named_group(machine, node, environment, owner, activation, loops)
        return self._observed_group(machine, node, environment, owner, activation, loops)

    def lead_scope(self, machine, node, environment, owner, activation, loops):
        scope, reference = machine._lead_binding(node, environment, owner, activation, loops)
        self.lead_scopes[scope] = reference
        self.scope_releases[scope] = machine.releases
        entry = self.snapshot.live.scopes.get(scope)
        if self.trace is not None:
            self.trace.current = scope
        if entry is not None:
            if entry.data['agent'] != reference.json_value()['identity']:
                raise MemoError('memo_inconsistent', 'recorded lead differs from the reached lexical Agent')
            self._check_barrier(entry, 'lead scope entry')
            self.order.map_barrier = entry.offset
        if self.trace is not None:
            if entry is None:
                self.trace.boundary_route = machine.lead_route
                self._transition(scope)
            self.trace.enter(scope, reference, owner, machine, self.agent_workspaces)
        local = replace(machine, lead_route=(scope, *machine.lead_route))
        result = local._body(node['body'], environment, owner, activation, loops)
        close = self.snapshot.live.scope_closes.get(scope)
        if entry is not None and close is None and (self.trace is not None or not self.forecast):
            if self.trace is not None:
                self.trace.boundary_route = local.lead_route
                self.trace.admission = ('close', scope, ())
                self.trace.record('close_due', scope)
            self._transition(scope)
        if close is not None:
            self._check_barrier(close, 'lead scope close')
            self.order.map_barrier = close.offset
        if self.trace is not None:
            self.trace.record('closed', scope, result)
        return result

    def _named_group(self, machine, node, environment, owner, activation, loops):
        outer, before = self.order, len(self.prefix.commits)
        barrier = outer.map_barrier
        tails, results, faults = [], [], []
        try:
            for branch in node['branches']:
                self.order = _Order(outer.predecessors, True, barrier)
                try:
                    results.append(self._named_branch(machine, branch, environment, owner, activation, loops))
                except (MissingCommit, PureExprEvaluationError) as exc:
                    faults.append(exc)
                tails.extend(self.order.predecessors)
                outer.map_barrier = max(outer.map_barrier, self.order.map_barrier)
        finally:
            self.order = outer
        self._complete_map(outer, tails, before)
        if faults:
            raise faults[0]
        return machine._named_join(node, environment, owner, activation, loops, results)

    def _named_branch(self, machine, branch, environment, owner, activation, loops):
        if 'timer' in branch:
            return self._periodic(machine, branch, environment, owner, activation, loops)
        workspace = machine._branch_workspace(branch, environment, owner, activation, loops)
        local = replace(machine, launch_workspace=workspace)
        try:
            result = local._body(branch['body'], environment, owner, activation, loops)
        except PureExprEvaluationError as exc:
            self.item_faults.add(exc)
            raise
        result = local._coerce_result(result, branch['result'], branch)
        return result if workspace is None else local._add_dependencies(result, workspace.dependencies)

    def _periodic(self, machine, branch, environment, owner, activation, loops):
        from . import periodic
        from .live_interaction import checked_site

        identity = periodic.activation(machine, branch, activation, loops)
        period = self.snapshot.deadlines.timers.get(identity)
        if period is None:
            self._transition(identity)
        self.prefix.timers.add(identity)
        if self.trace is not None:
            self.trace.record('timer', identity, self.trace.timing[checked_site(identity)])
        self._check_barrier(period.opened)
        self.order.map_barrier = period.opened.offset
        descriptor = self.snapshot.lineage.tables[-1].authority.timers[checked_site(identity)]
        for ordinal, started in period.starts.items():
            self._check_barrier(started)
            self.order.map_barrier = started.offset
            before = len(self.prefix.frontiers)
            pending_before = self.prefix.pending_transition
            try:
                result = machine._body(branch['body'], environment, owner, activation, (*loops, ('visit', ordinal)))
            except MissingCommit as exc:
                settled = period.results.get(ordinal)
                if settled is None:
                    raise
                self._finish_missing_visit(period, ordinal, settled, before, exc)
                self.prefix.pending_transition = pending_before
            else:
                self.prefix.visit_text[identity, ordinal] = result.json_value()
                ready = period.ready.get(ordinal)
                if ready and result.json_value() != ready.data['text']:
                    raise MemoError('memo_inconsistent', 'visit result differs from reached checked text')
            if ordinal in period.results:
                self.order.map_barrier = period.results[ordinal].offset
        if not period.closed or period.closed.data['failed'] or period.active:
            self._transition(identity)
        self.order.map_barrier = max(self.order.map_barrier, period.closed.offset)
        return periodic.aggregate(branch, period, self.snapshot, descriptor)

    def _finish_missing_visit(self, period, ordinal, settled, before, exc):
        if exc.identity in self.snapshot.pending_starts or ordinal in period.ready:
            raise MemoError('memo_inconsistent', 'settled visit lacks its monitor history') from exc
        if self.trace is not None:
            for reached in self.prefix.frontiers[before:]:
                self._retain_monitor_failures(reached, settled)
        del self.prefix.frontiers[before:]
        self.frontiers.discard(exc.identity)

    def _retain_monitor_failures(self, reached, settled):
        for key, outcome in self.snapshot.live.outcomes.items():
            if key[0] == reached.identity:
                if outcome.offset >= settled.offset:
                    self.trace.refuse(key[0], 'monitor failure follows its visit settlement')
                self._retain_failure(key, reached, outcome)

    def _observed_group(self, machine, node, environment, owner, activation, loops):
        from .observer import binding, records
        description = binding(machine, node, activation, loops)
        group = description['group']
        self.observer_groups.add(group)
        opened, visits, closed = records(self.snapshot, group)
        self._check_observer_activation(opened, description)
        outer, before = self.order, len(self.prefix.commits)
        tails, results, faults = [], {}, []
        try:
            for branch in ('source', 'watch'):
                self.order = _Order(outer.predecessors, True, outer.map_barrier)
                try:
                    results[branch] = self._observer_branch(machine, node, environment, owner, activation, loops,
                        branch, description, visits, closed)
                except (MissingCommit, PureExprEvaluationError) as exc:
                    faults.append(exc)
                tails.extend(self.order.predecessors)
        finally:
            self.order = outer
        self._complete_map(outer, tails, before)
        if faults:
            raise faults[0]
        # An unfrozen final visit is still owed even with no ordinary effect frontier.
        if closed is None or not visits or not visits[-1].data['final']:
            self._transition(group)
        result, reviews = results['source'], results['watch']
        dependencies = result.dependencies | frozenset(d for review in reviews for d in review.dependencies)
        review_value = coerce_evaluated_value([review.json_value() for review in reviews],
            {'kind': 'list', 'item': node['watch']['result']}, dependencies=dependencies)
        local = environment.extend(node['source']['name'], result).extend(node['watch']['name'], review_value)
        return machine._add_dependencies(machine._body(node['join'], local, owner, activation, loops), dependencies)

    def _check_observer_activation(self, opened, description):
        if opened is not None and opened.data != dict(record='observer_open', **description):
            raise MemoError('memo_inconsistent', 'observer activation differs from the checked group')
        if opened is None and any(identity in self.snapshot.latest_starts for identity in description['source_sites']):
            raise MemoError('memo_inconsistent', 'observer source lacks its activation')

    def _observer_branch(self, machine, node, environment, owner, activation, loops, branch, description, visits, closed):
        from .observer import source_result
        if branch == 'source':
            result = machine._body(node['source']['body'], environment, owner, activation, loops)
            result = machine._coerce_result(result, node['source']['result'], node)
            result = source_result(result, self.snapshot, description['source_sites'])
            if closed is not None and (closed.data['value'] != result.json_value()
                    or closed.data['depends_on'] != sorted(result.dependencies)):
                raise MemoError('memo_inconsistent', 'observer closed result differs from replayed source')
            return result
        reviews = []
        for entry in visits:
            ordinal = entry.data['ordinal']
            review = machine._body(node['watch']['body'], environment, owner, activation,
                (*loops, (node['label'], ordinal - 1)))
            reviews.append(machine._coerce_result(review, node['watch']['result'], node))
        return reviews

    def finish(self):
        if self.snapshot.deadlines.timers.keys() - self.prefix.timers:
            raise MemoError('memo_inconsistent', 'a periodic timer is unreachable from the checked program')
        if self.snapshot.deadlines.reserved.keys() - self.prefix.checks:
            raise MemoError('memo_inconsistent', 'a predicate reservation is unreachable from the checked program')
        if self.snapshot.deadlines.settled.keys() - self.prefix.deadlines:
            raise MemoError('memo_inconsistent', 'deadline is unreachable from the checked program')
        groups = set(self.snapshot.observer_opens)
        if groups - self.observer_groups:
            raise MemoError('memo_inconsistent', 'observer evidence is unreachable from the checked program')
        if self.trace is not None:
            self.trace.check_reach(self.prefix)
        if set(self.snapshot.live.scopes) - self.lead_scopes.keys():
            raise MemoError('memo_inconsistent', 'lead evidence is unreachable from the checked program')
        self._collect_service_history()
        for commit, dependencies, agent in sorted(self.agent_turns, key=lambda row: row[0].offset):
            self._advance_agent_cursor(commit, dependencies, agent)
        if self.trace is not None:
            self.trace.finish(self.prefix, self.agent_cursor)
        if self.consumed != set(self.snapshot.active_commits):
            raise MemoError('memo_inconsistent', 'an active commit is unreachable from the evaluated program')
        if set(self.snapshot.pending_starts) - self.frontiers - {identity for identity, _ in self.service_turns}:
            raise MemoError('memo_inconsistent', 'a pending start is unreachable from the evaluated program')


def committed_value(authority, node, commit, identity, *, started=None, operands=None, releases=frozenset()):
    if node['class'] == 'agent':
        descriptor = commit.data['value']
        if not isinstance(descriptor, dict) or (descriptor.get('identity'), descriptor.get('run_id')) != (
                identity, authority.header['run_id']):
            raise MemoError('memo_inconsistent', 'Agent descriptor differs from its reached allocation or run')
    if node['class'] == 'request_input':
        from .host_input import validate_checked_request
        if started is None:
            raise MemoError('memo_inconsistent', 'host replay requires its matching start')
        validate_checked_request(authority, node, started, commit, operands=operands, releases=releases)
    try:
        return coerce_evaluated_value(commit.data['value'], node['result'],
            dependencies=(*commit.data['depends_on'], identity),
            committed_result_path=workspace_result_locator(authority.header, commit.data['result_path']),
            context=f"committed {node['class']} result")
    except PureExprEvaluationError as exc:
        raise MemoError('memo_inconsistent', str(exc)) from exc


def discover_prefix(authority, snapshot, *, inputs=None, run_id=None, provider_io=None,
                    evaluate=evaluate_closed_program, trace=None, forecast=False):
    """Replay recorded effects. A display forecast may also pass deterministic lead transitions."""
    discovery = _Discovery(authority, snapshot, trace=trace, forecast=forecast)
    arguments = dict(effect_handler=discovery, run_id=run_id or authority.header['run_id'])
    if provider_io is not None:
        arguments['provider_io'] = provider_io
    try:
        result = evaluate(authority.program,
            authority.header['bound_inputs'] if inputs is None else inputs, **arguments)
        discovery.prefix.value = result.json_value()
        discovery.prefix.halted = True
    except MissingCommit as exc:
        if trace is not None:
            trace.boundary = exc.identity
            if trace.admission is None:
                trace.admission = ('site', exc.identity, ())
    except PureExprEvaluationError as exc:
        discovery.prefix.fault = exc
        discovery.prefix.fault_in_parallel = exc in discovery.item_faults
    discovery.finish()
    return discovery.prefix
