"""Bounded item evaluation with one parent publication coordinator."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from queue import Queue, Empty
import re
from threading import Event, get_ident, main_thread
from time import monotonic, time
from time import monotonic as _queue_clock

from orchestrator.contracts.closed_program.sites import _ast_nodes
from orchestrator.contracts.closed_program.check_live import LiveReach, is_live_control
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.types import RestrictedProfile

from . import effect_execution, effect_inputs, periodic, retry, run_ref, timing
from .attempts import attempt_paths
from .live_interaction import checked_site, requires_management
from .machine import site_nodes
from .memo import MemoError, read_memo
from .values import EvaluatedValue, coerce_evaluated_value
from .views import ViewPublicationError


class ParallelPublicationError(RuntimeError):
    preflight = True
    publication_failure = True

    def __init__(self, cause):
        super().__init__(str(cause))
        self.code = getattr(cause, 'code', 'evaluated_publication_failed')


@dataclass(frozen=True)
class _Item:
    machine: object
    node: object
    environment: object
    owner: str
    activation: tuple
    loops: tuple
    workspace: EvaluatedValue | None
    sites: tuple
    parent: object = None
    directory: Path | None = None
    named: bool = False


def has_parallel(program):
    bodies = [program.tree['body'], *(row['body'] for row in program.tree['definitions'].values())]
    return any(node.get('k') == 'par-map' or node.get('k') == 'par-group' or is_live_control(node)
               for body in bodies for node in _ast_nodes(body))


def has_managed(program):
    return LiveReach(program.tree).is_managed(program.tree['body'])


def _partial_identity(machine, path, loops):
    ordinals = iter(index for _, index in loops)
    return re.sub(r'\[\*\]', lambda match: f'[{next(ordinals)}]', path, count=len(loops)) if loops else path


def _item_sites(machine, body, activation, loops):
    sites = []
    for node in _ast_nodes(body):
        if node.get('k') == 'perform':
            path = machine._identity((*activation, *machine._segments(node['site'])))
            concrete = _partial_identity(machine, path, loops)
            pattern = re.escape(concrete).replace(r'\[\*\]', r'\[\d+\]')
            sites.append((re.compile(pattern), node))
        elif node.get('k') == 'call':
            frame = node.get('frame')
            child = activation if frame is None else (*activation, *machine._segments(frame))
            sites.extend(_item_sites(machine, machine.program.tree['definitions'][node['callee']]['body'], child, loops))
    return tuple(sites)


def _items(machine, node, environment, owner, activation, loops, root, parent=None, managed=False):
    source = machine._parallel_source(node, environment, owner, activation, loops)
    items, directories = [], {}
    for index, item in enumerate(source.value):
        local, workspace = machine._parallel_item(node, environment, owner, activation, loops,
            index, item, source)
        try:
            directory = effect_inputs.resolve_launch_cwd(root, workspace)
        except (OSError, RuntimeError, ValueError) as exc:  # missing, not a directory, or a symlink loop
            raise machine._error('parallel_workspace_missing',
                f'parallel item {index} names the working directory {Path(root) / workspace.json_value()}, '
                f'which is not an existing directory ({getattr(exc, "strerror", None) or exc})', node) from exc
        if directory in directories:
            raise machine._error('parallel_workspace_shared',
                f'parallel items {directories[directory]} and {index} resolve to {directory}', node)
        directories[directory] = index
        item_loops = (*loops, (node['label'], index))
        sites = _item_sites(machine, node['body'], activation, item_loops)
        items.append(_Item(machine, node, local, owner, activation, item_loops, workspace, sites,
            parent, directory if managed and _writes(sites) else None))
    return source, items


def _writes(sites):
    return any(node['class'] in {'provider', 'agent_turn', 'command'} and 'timing_role' not in node
               for _, node in sites)


def named_items(machine, node, environment, owner, activation, loops, root, parent=None):
    items = []
    for branch in node['branches']:
        workspace = machine._branch_workspace(branch, environment, owner, activation, loops)
        sites = _item_sites(machine, branch['body'], activation, loops)
        try:
            directory = effect_inputs.resolve_launch_cwd(root, workspace) or root
        except (OSError, RuntimeError, ValueError) as exc:
            raise effect_inputs._PreflightRefusal('parallel_workspace_missing',
                f"branch {branch['label']!r}: {exc}") from exc
        items.append(_Item(machine, branch, environment, owner, activation, loops, workspace, sites,
            parent, directory if _writes(sites) else None, True))
    return items


def _require_disjoint(directory, directories, ancestors):
    for token, other in directories.items():
        if token not in ancestors and (other.is_relative_to(directory) or directory.is_relative_to(other)):
            raise effect_inputs._PreflightRefusal('parallel_workspace_shared',
                f'concurrent branches resolve to overlapping directories {directory} and {other}')


class _Parked(BaseException):
    """An evaluation step yielded its worker, keeping the logical item registered."""

    def __init__(self, deadline=None, children=()):
        self.deadline, self.children = deadline, children


@dataclass
class _Step:
    pool: ThreadPoolExecutor
    result: Future
    running: bool = False


class _WorkspaceFrontier(Exception):
    pass


class _WorkspaceProbe:
    """Check roots reached through pure control before the first effect in each branch."""

    def __init__(self, root, directories, ancestors, verify):
        self.root, self.directories, self.ancestors, self.verify = root, directories, ancestors, verify

    def __call__(self, node, operands, identity, owner, reader, *, launch_workspace=None, lead_route=(), releases=frozenset()):
        self.verify(node['class'], identity, operands, launch_workspace, lead_route)
        raise _WorkspaceFrontier

    def lead_scope(self, machine, node, environment, owner, activation, loops):
        scope, reference = machine._lead_binding(node, environment, owner, activation, loops)
        route = (scope, *machine.lead_route)
        self.verify('lead_scope', scope, (reference,), machine.launch_workspace, route)
        return replace(machine, lead_route=route)._body(node['body'], environment, owner, activation, loops)

    def parallel_map(self, machine, node, environment, owner, activation, loops):
        source, items = _items(machine, node, environment, owner, activation, loops, self.root, managed=True)
        return _map_result(node, source, self.scan(items))

    def parallel_group(self, machine, node, environment, owner, activation, loops):
        if node['version'] == 1:
            raise _WorkspaceFrontier
        items = named_items(machine, node, environment, owner, activation, loops, self.root)
        if any("timer" in item.node for item in items):
            self.scan([item for item in items if "timer" not in item.node])
            raise _WorkspaceFrontier
        return machine._named_join(node, environment, owner, activation, loops, self.scan(items))

    def scan(self, items):
        from .values import EvaluatedValueError
        tokens = [object() for _ in items]
        for item, token in zip(items, tokens, strict=True):
            if item.directory is not None:
                _require_disjoint(item.directory, self.directories, self.ancestors)
                self.directories[token] = item.directory
        results = []
        for item, token in zip(items, tokens, strict=True):
            try:
                results.append(self._branch(item, token))
            except (_WorkspaceFrontier, EvaluatedValueError):
                pass
        if len(results) != len(items):
            raise _WorkspaceFrontier
        for token in tokens:
            self.directories.pop(token, None)
        return results

    def _branch(self, item, token):
        probe = _WorkspaceProbe(self.root, self.directories, self.ancestors | {token}, self.verify)
        local = replace(item.machine, effect_handler=probe, launch_workspace=item.workspace, provider_io=None, print_sink=None)
        environment = replace(item.environment, print_sink=None)
        loops = item.loops
        result = local._body(item.node['body'], environment, item.owner, item.activation, loops)
        descriptor = item.node['result'] if item.named else item.node['result']['item']
        return _item_result(local, item, result, descriptor)


class _Worker:
    def __init__(self, coordinator, token):
        self.coordinator, self.token = coordinator, token

    def __call__(self, node, operands, identity, owner, reader, **kwargs):
        """The item's effect; after a failure the coordinator admitted for retry (`retry_at`), wait on this thread
        and ask for the next attempt (design run_retry RT10). The wait ends at once when the coordinator stops."""
        if node.get('timing_role') == 'predicate':
            missing = self.coordinator.request('wait_check', self.token, node, operands, identity, kwargs)
            if missing:
                return coerce_evaluated_value(False, node['result'])
        used = 0
        while True:
            prepared = self.coordinator.request('prepare', self.token, node, operands, identity, owner, reader, kwargs)
            if isinstance(prepared, EvaluatedValue):
                return prepared
            try:
                return self._attempt(prepared, used)
            except Exception as exc:
                if getattr(exc, 'retry_at', None) is None or retry.wait_until(exc.retry_at, self.coordinator.stopping):
                    raise
                used += 1

    def _attempt(self, prepared, used):
        attempt, lifecycle = prepared
        try:
            try:
                outcome = self._perform(attempt, lifecycle)
            except Exception as exc:
                return self.coordinator.request('finish', self.token, attempt, None, exc, used)
            return self.coordinator.request('finish', self.token, attempt, outcome, None, used)
        finally:
            attempt.attempt_files.close()

    def _perform(self, attempt, lifecycle):
        if lifecycle is None:
            return effect_execution.perform_external(attempt)
        if attempt.managed is not None:
            return self._perform_managed(attempt, lifecycle)
        request, allocation, started = lifecycle
        from orchestrator.workflow.run_ref.runtime import drive_run_ref_lifecycle
        prepared = drive_run_ref_lifecycle(request, allocation=allocation, started_monotonic_ns=started,
            acknowledge=lambda event: self.coordinator.request('event', self.token, request, event))
        return effect_execution.ExternalOutcome(run_ref=prepared)

    def _perform_managed(self, attempt, channel):
        try:
            outcome = self.coordinator.adapter.perform(attempt, channel)
        except Exception as exc:
            channel.native_closed.set()
            error = self.coordinator.request('live_completed', channel, exc)
            if error is exc:
                raise
            raise error from exc
        channel.native_closed.set()
        error = self.coordinator.request('live_completed', channel, None)
        if error is not None:
            raise error
        return outcome

    def deadline(self, activation):
        pending = self.coordinator.request('deadline', self.token, activation)
        if pending is not None:
            raise _Parked(deadline=pending)

    def decision(self, identity, verdict):
        self.coordinator.request('decision', self.token, identity, verdict)

    def parallel_map(self, *args):
        return self.coordinator.parallel_map(*args, parent=self.token)

    def parallel_group(self, *args):
        return self.coordinator.parallel_group(*args, parent=self.token)

    def lead_scope(self, *args):
        return self.coordinator.lead_scope(*args)


def _evaluate_item(coordinator, token, item):
    machine = replace(item.machine, effect_handler=_Worker(coordinator, token), launch_workspace=item.workspace)
    if token in coordinator.timers:
        return coordinator.timers[token].evaluate(machine)
    if token in coordinator.sources:
        coordinator.request('source_entry', token)
    result = machine._body(item.node['body'], item.environment, item.owner, item.activation, item.loops)
    descriptor = item.node['result'] if item.named else item.node['result']['item']
    return _item_result(machine, item, result, descriptor)


def _item_result(machine, item, result, descriptor):
    result = machine._coerce_result(result, descriptor, item.node)
    return result if item.workspace is None else machine._add_dependencies(result, item.workspace.dependencies)


def _map_result(node, source, results):
    dependencies = source.dependencies | frozenset(d for result in results for d in result.dependencies)
    return coerce_evaluated_value([result.json_value() for result in results], node['result'], dependencies=dependencies)


def _durably_failed(snapshot, attempt):
    return (attempt.identity not in snapshot.pending_starts
        and attempt.identity not in snapshot.active_commits
        and (attempt.identity, attempt.ordinal) not in snapshot.unsettled_coordinators
        and any(row.data['record'] == 'failed' and row.data['identity'] == attempt.identity
            and row.data['attempt'] == attempt.ordinal for row in snapshot.entries))


class ParallelCoordinator:
    listener = None

    def __init__(self, serial, authority, context, *, frontiers=(), host_provider_warnings=None, managed=False, adapter=None):
        self.serial, self.authority, self.context = serial, authority, context
        self.host_provider_warnings = host_provider_warnings
        self.thread = get_ident()
        self.queue = Queue()
        self.items = {}
        self.observers = {}
        self.sources = {}
        self.timers = {}
        self.active = {}
        self.serial_active = None
        self.replay_edit = None
        self.frontiers = set(frontiers)
        self.e1_owner = None
        self.e1_lifecycle = None
        self.e1_sequence = 1
        self.e1_ack = None
        self.deferred = deque()
        self.granting_deferred = False
        self.fatal = None
        self.stopping = Event()     # set with `fatal`: a worker waiting to retry stops waiting
        self.checked_sites = site_nodes(authority.program)
        self.adapter = adapter
        self.managed = managed
        self.root_token = object()
        limit = context.get('provider_capacity', 3)
        if type(limit) is not int or not 1 <= limit <= 4:
            raise ValueError('provider capacity must be an integer from 1 to 4')
        self.capacity = min(limit, getattr(adapter, 'capacity', limit))
        checked = getattr(context.get('site_classes'), 'authority', None)
        self.timed = bool(checked and (checked.timing_sites or checked.timers))
        self.steps = {}
        self.groups = {}
        self.elapsed = {}
        self.scope_releases = {}
        self.provider_slots = set()
        self.services = {}
        self.service_pool = None
        if self.capacity < 1:
            raise ValueError('provider capacity must be positive')
        if managed:
            from .live_interaction import LiveWriter
            self.live = LiveWriter(self)

    def __call__(self, node, operands, identity, owner, reader, **kwargs):
        self._edit_boundary(('site', identity, ()))
        self._require_replayed_admission(identity)
        self.serial_active = identity
        try:
            return self._outer_effect(node, operands, identity, owner, reader, kwargs)
        finally:
            self.serial_active = None

    def _outer_effect(self, node, operands, identity, owner, reader, kwargs):
        if self.managed and (node['class'] == 'command' and self.live.scopes
                             or self._must_manage(node, identity, operands, kwargs)):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(_Worker(self, self.root_token), node, operands, identity, owner, reader, **kwargs)
                return self._wait_for([future])[0]
        kwargs.pop('lead_route', None)
        if self.listener is not None and self.listener.hold is not None:
            kwargs["edit_coordinator"] = self
        result = self.serial(node, operands, identity, owner, reader, **kwargs)
        if self.managed and node['class'] == 'agent':
            self.live.agent_workspaces[identity] = kwargs.get('launch_workspace')
        return result

    def serial_perform(self, perform, attempt):
        if attempt.node["class"] == "run_ref":
            from orchestrator.workflow.run_ref.blocking import service_waits

            with service_waits(self._service_serial_wait):
                return perform(attempt)
        phased = attempt.node["class"] == "provider_phased"
        options = {"phased_stop": self.stopping} if phased else {}
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(perform, attempt, **options)
            try:
                return self._wait_for([future])[0]
            except BaseException:
                if phased:
                    self._close_unpublished_phase(future)
                raise

    @staticmethod
    def _close_unpublished_phase(future):
        if not future.done() or future.cancelled() or future.exception() is not None:
            return
        prepared = future.result().phased
        if prepared is not None:
            with suppress(Exception):
                prepared.coordinator.close()
                prepared.bindings.candidates.close()

    def _service_serial_wait(self, delay):
        self._pump(lambda: False, limit=delay)
        if self.fatal is not None:
            raise self.fatal

    def serial_retry(self, when):
        due = monotonic() + max(0, when - time())
        while monotonic() < due and self.fatal is None:
            self._pump(lambda: monotonic() >= due, limit=max(0, due - monotonic()))
        if self.fatal is not None:
            raise self.fatal

    def edit_pending(self):
        return self.listener is not None and self.listener.hold is not None and self.listener.hold.pending()

    def _edit_boundary(self, admission):
        replay = self.replay_edit
        if replay is not None:
            if get_ident() != self.thread or admission != replay.admission:
                return
            from .live_edit import _verify_idle
            from .rebase import _in_force
            try:
                _verify_idle(self, self._snapshot(), replay)
            except (ValueError, OSError) as exc:
                raise _in_force(exc, "is") from exc
            self.replay_edit = None
        if self.listener is None or self.listener.hold is None or get_ident() != self.thread:
            return
        # Admit messages already queued before the next outer unit, with a finite batch.
        for _ in range(self.queue.qsize()):
            self._service(self.queue.get_nowait())
        if self.fatal is not None:
            raise self.fatal
        self.listener.hold.boundary()
        if self.fatal is not None:
            raise self.fatal

    def _require_replayed_admission(self, identity):
        if self.replay_edit is not None and identity not in self.replay_edit.retained:
            from .rebase import _in_force
            raise _in_force(MemoError('memo_inconsistent', 'edit replay has not reached its checked admission'), 'is')

    def request(self, kind, *args):
        reply = Future()
        request = (kind, args, reply)
        if get_ident() == self.thread:
            self._service(request)
        else:
            self.queue.put(request)
        return reply.result()

    def parallel_map(self, machine, node, environment, owner, activation, loops, *, parent=None):
        if parent is None:
            self._edit_boundary(machine._group_admission(node, activation, loops))
        source, items = _items(machine, node, environment, owner, activation, loops,
            self.context['workspace'], parent, self.managed)
        if not items:
            return coerce_evaluated_value([], node['result'], dependencies=source.dependencies)
        results = self._evaluate_items(items, node['parallel'], (parent, id(node), activation, loops))
        return _map_result(node, source, results)

    def parallel_group(self, machine, node, environment, owner, activation, loops, *, parent=None):
        if parent is None:
            self._edit_boundary(machine._group_admission(node, activation, loops))
        if node['version'] == 2:
            items = named_items(machine, node, environment, owner, activation, loops, self.context['workspace'], parent)
            results = self._evaluate_items(items, len(items), (parent, id(node), activation, loops))
            return machine._named_join(node, environment, owner, activation, loops, results)
        from .observer import run_group
        if parent is not None or machine.lead_route:
            raise effect_inputs._PreflightRefusal('observer_source_unsupported',
                'version 1 observation requires a separate sequential scope')
        return run_group(self, machine, node, environment, owner, activation, loops)

    def _evaluate_items(self, items, limit, key):
        if self.timed:
            return self._timed_items(items, limit, key)
        tokens = self.request('register', items)
        try:
            with ThreadPoolExecutor(max_workers=limit) as pool:
                futures = [pool.submit(_evaluate_item, self, token, item) for token, item in zip(tokens, items)]
                return self._wait_for(futures)
        finally:
            self.request('unregister', tokens)

    def _timed_items(self, items, limit, key):
        futures = self.request('group', items, limit, key)
        if key[0] is not None:
            if not all(future.done() for future in futures):
                raise _Parked(children=futures)
            return self._results(futures)
        try:
            return self._wait_for(futures)
        finally:
            self._release_groups()

    def _group(self, items, limit, key):
        if key in self.groups:
            return self.groups[key]
        tokens = self._register(items)
        pool = ThreadPoolExecutor(max_workers=limit)
        for token in tokens:
            self.steps[token] = _Step(pool, Future())
        futures = self.groups[key] = tuple(self.steps[token].result for token in tokens)
        for future in futures:
            future.add_done_callback(lambda _: self._group_done(tokens, futures))
        self._register_timers(tokens)
        for token in tokens:
            if token not in self.timers:
                self._submit_step(token)
        return futures

    def _register_timers(self, tokens):
        sources = {item.node['name']: token for token in tokens
                   if (item := self.items[token]).named and 'timer' not in item.node}
        for token in tokens:
            timer = self.items[token].node.get('timer')
            if timer:
                source = sources[timer['source']]
                visit = self.timers[token] = periodic.Periodic(self, token, source)
                self.sources.setdefault(source, []).append(visit)

    def _source_entry(self, token):
        for timer in self.sources[token]:
            timer.enter()

    def _group_done(self, tokens, futures):
        if all(future.done() for future in futures):
            pool = self.steps[tokens[0]].pool
            self._unregister(tokens)
            for token in tokens:
                del self.steps[token]
            pool.shutdown(wait=True, cancel_futures=True)

    def _submit_step(self, token):
        if self.fatal is not None:
            return
        step = self.steps[token]
        if step.running or step.result.done():
            return
        # An executor can enqueue work before raising on thread creation. Only acknowledged submissions may run.
        admitted = Event()

        def evaluate():
            admitted.wait()
            if step.running:
                return _evaluate_item(self, token, self.items[token])

        def completed(done):
            if step.running:
                self.queue.put(('step_done', (token, done), None))

        try:
            future = step.pool.submit(evaluate)
            future.add_done_callback(completed)
            step.running = True
            admitted.set()
        except BaseException as exc:
            # A released worker still owes its completion. Otherwise discard the step before waking it.
            if not admitted.is_set():
                step.running = False
            admitted.set()
            self._stop(exc)

    def _step_done(self, token, future):
        step = self.steps[token]
        step.running = False
        if self.fatal is not None:
            step.result.set_exception(self.fatal)
            return
        if token in self.timers:
            self.timers[token].finish(future)
            return
        if token in self.sources and not isinstance(future.exception(), _Parked):
            for timer in self.sources[token]:
                timer.close(future.exception() is not None)
        try:
            step.result.set_result(future.result())
        except _Parked as parked:
            if parked.deadline is not None:
                self._register_wake(parked.deadline, token)
            else:
                for child in parked.children:
                    child.add_done_callback(lambda _, group=parked.children: self._children_done(token, group))
        except BaseException as exc:
            step.result.set_exception(exc)

    def _children_done(self, token, futures):
        if all(child.done() for child in futures):
            self._submit_step(token)

    def _release_groups(self):
        for pool in {step.pool for step in self.steps.values()}:
            pool.shutdown(wait=True)
        self._unregister(self.steps)
        self.steps.clear()
        self.groups.clear()
        self.sources.clear()
        self.timers.clear()

    def deadline(self, activation):
        if self.replay_edit is not None:
            self._edit_boundary(('site', activation, ()))
        pending = self._deadline(self.root_token, activation)
        if pending is not None:
            self._register_wake(pending, None)
            while activation in self.elapsed and self.fatal is None:
                self._pump(lambda: activation not in self.elapsed)
            if self.fatal is not None:
                raise self.fatal

    def decision(self, identity, verdict):
        self._decision(self.root_token, identity, verdict)

    def _wait_check(self, token, node, operands, identity, kwargs):
        from . import wait_evidence
        from .live_profiles import IntegratedManagedAdapter
        from orchestrator.workflow.run_ref.contracts import canonical_sha256

        self._owned_identity(token, node, identity)
        if type(self.adapter) is not IntegratedManagedAdapter:
            raise effect_inputs._PreflightRefusal('live_profile_unsupported', 'guard needs its exclusive Pi adapter')
        snapshot = self._snapshot()
        checked = self.context['site_classes'].authority
        _, descriptor, _ = timing.predicate(checked, identity)
        files = self.context['workspace_files']
        binding = wait_evidence.binding(self.authority, snapshot, node, operands, kwargs.get('launch_workspace'),
                                        kwargs.get('releases', frozenset()))
        common = dict(run=self.authority.header['run_id'], revision=checked.revision,
                      activation=identity, site=descriptor.snapshot)
        reserved = snapshot.deadlines.reserved.get(identity)
        if reserved is None:
            reserved = self._append_timing(dict(record='timing_reserved', binding=binding,
                                                root=wait_evidence.root(files), **common))
        elif reserved.data['binding'] != binding or reserved.data['root'] != wait_evidence.root(files):
            raise MemoError('memo_inconsistent', 'guard input or read root changed')
        captured = snapshot.deadlines.captured.get(identity)
        if captured is None:
            contents = wait_evidence.frozen(reserved.data, files)
            captured = self._append_timing(dict(record='timing_captured', reservation=reserved.offset,
                contents=contents, digest=canonical_sha256([reserved.data, contents]), **common))
        return None in captured.data['contents']

    def _decision(self, token, identity, verdict):
        self._owned_identity(token, self.checked_sites[checked_site(identity)], identity)
        snapshot = self._snapshot()
        decision = snapshot.deadlines.decided.get(identity)
        if decision is None:
            row = timing.decision_record(snapshot, identity, self.context['site_classes'].authority)
            decision = self._append_timing(row)
        if (decision.data['value'] is True) != verdict.value:
            raise MemoError('memo_inconsistent', 'reached readiness verdict differs from its durable outcome')

    def _deadline(self, token, activation):
        checked = self.context['site_classes'].authority
        site, descriptor = timing.deadline(checked, activation)
        predecessor, _ = descriptor.bind(activation)
        if token is not self.root_token and not any(pattern.fullmatch(predecessor)
                                                      for pattern, _ in self.items[token].sites):
            raise MemoError('memo_inconsistent', 'deadline is outside its registered item')
        snapshot = self._snapshot()
        if activation in snapshot.deadlines.woken:
            return None
        if activation in snapshot.deadlines.pending:
            return snapshot.deadlines.pending[activation]
        if descriptor.snapshot is not None:
            raise MemoError('memo_inconsistent', 'guard lacks its recorded negative decision')
        commit = snapshot.active_commits.get(predecessor)
        if commit is None:
            raise MemoError('memo_inconsistent', 'deadline lacks its committed predecessor')
        boot, now = timing.clock()
        return self._append_timing(dict(record='timing_settled', run=self.authority.header['run_id'],
            revision=checked.revision, site=site, activation=activation, boot=boot, anchor_ms=now,
            interval_ms=descriptor.interval_ms, predecessor=commit.offset))

    def _append_timing(self, row):
        from .runtime import append_record
        self._require_replayed_admission(None)
        return append_record(self.authority.memo_path, row, run_files=self.authority.run_files,
                             checked_authority=self.authority)

    def _register_wake(self, pending, token):
        activation = pending.data['activation']
        row = pending.data
        self.schedule_elapsed(activation, timing.ElapsedWake(row['boot'], row['anchor_ms'], timing.due_ms(row),
            lambda now: self._wake(pending, token, now)))

    def schedule_elapsed(self, activation, wake):
        if get_ident() != self.thread or self.fatal is not None or activation in self.elapsed:
            raise MemoError('memo_inconsistent', 'elapsed deadline requires a free writer-owned activation')
        self.elapsed[activation] = wake

    def _cancel_elapsed(self, activation):
        if get_ident() != self.thread:
            raise MemoError('memo_inconsistent', 'only the writer can cancel an elapsed deadline')
        self.elapsed.pop(activation, None)

    def _wake(self, pending, token, now):
        row = pending.data
        self._append_timing(dict(record='timing_woken', run=row['run'], revision=row['revision'],
            site=row['site'], activation=row['activation'], at_ms=now, settlement=pending.offset))
        if token is not None:
            self._submit_step(token)

    def _poll_elapsed(self):
        delay = None
        for activation, wake in tuple(self.elapsed.items()):
            if self.elapsed.get(activation) is not wake:
                continue
            remaining = wake.remaining()
            if remaining > 0:
                delay = min(1 if delay is None else delay, remaining / 1000)
                continue
            del self.elapsed[activation]
            wake.fire()
            delay = 0
        return delay

    def _wait_for(self, futures):
        for future in futures:
            future.add_done_callback(lambda done: self.queue.put(('wake', (), None)))
        if get_ident() == self.thread:
            try:
                self._drain(futures)
            except BaseException as exc:
                self._stop(exc)
                self._drain(futures)
        return self._results(futures)

    def lead_scope(self, machine, node, environment, owner, activation, loops):
        scope, reference = machine._lead_binding(node, environment, owner, activation, loops)
        self._edit_boundary(('site', scope, ()))
        self.request('enter_scope', scope, reference, machine.lead_route, getattr(machine, 'releases', frozenset()))
        local = replace(machine, lead_route=(scope, *machine.lead_route))
        completed = parked = False
        try:
            result = local._body(node['body'], environment, owner, activation, loops)
            completed = True
            return result
        except _Parked:
            parked = True
            raise
        finally:
            if not parked:
                self._finish_scope(scope, completed)

    def _finish_scope(self, scope, completed):
        if completed and self.replay_edit is not None:
            self._edit_boundary(('close', scope, ()))
        if get_ident() == self.thread and self.fatal is None:
            self.live.closing.add(scope)
            while scope in self.services.values():
                self._pump(lambda: scope not in self.services.values())
        self.request('leave_scope', scope, completed)

    def _enter_scope(self, scope, reference, enclosing, releases=frozenset()):
        if self.replay_edit is not None and scope not in self._snapshot().live.scopes:
            self._require_replayed_admission(None)
        self.live.enter_scope(scope, reference, enclosing)
        self.scope_releases[scope] = releases

    def _leave_scope(self, scope, completed):
        if completed and self.replay_edit is not None and scope not in self._snapshot().live.scope_closes:
            self._require_replayed_admission(None)
        self.live.leave_scope(scope, completed)
        self.scope_releases.pop(scope, None)

    def close(self):
        if self.listener is not None:
            self.listener.close()
        try:
            if self.managed:
                self.live.closing.update(self.live.scopes)
            self._close_services()
        finally:
            if self.managed:
                for scope in reversed(tuple(self.live.scopes)):
                    self.live.leave_scope(scope, False)

    def _close_services(self):
        if self.service_pool is None:
            return
        try:
            if self.services:
                self._stop(ParallelPublicationError(RuntimeError('managed writer is closing')))
                self._drain(())
        finally:
            self.service_pool.shutdown(wait=True)

    def _operator(self, value, deadline, ready):
        return self.listener.handle(value, deadline, ready)

    def _live_register(self, channel, key):
        if self.live.channels.get((key.activation, key.attempt)) is not channel:
            raise MemoError('memo_inconsistent', 'native binding has no active checked channel')
        self.live.register(key)

    def _live_route(self, channel, operation, args):
        if channel not in self.live.channels.values() or channel.closed:
            from .live_interaction import Decision
            if operation == 'begin_delivery':
                return False
            if operation == 'selections':
                return {}
            return Decision('', 'stale')
        if operation not in {'open_question', 'selections', 'steer_from', 'begin_delivery', 'finish_delivery'}:
            raise ValueError('unknown managed channel operation')
        return getattr(self.live.routes, operation)(channel, *args)

    def _live_completed(self, channel, error):
        self._require_live_channel(channel)
        return self.live.routes.complete(channel, error)

    def _live_call(self, channel, callback, args):
        self._require_live_channel(channel)
        attempt = channel._attempt
        if (attempt.identity, attempt.ordinal) not in self._snapshot().live.bindings:
            raise MemoError('memo_inconsistent', 'adapter callback precedes native turn registration')
        return callback(self.live, *args)

    def _live_receipt(self, channel, write, args, kwargs):
        self._require_live_channel(channel)
        return write(channel._attempt.attempt_files, *args, **kwargs)

    def _live_control(self, channel, control):
        self._require_live_channel(channel)
        if channel in self.live.controls:
            raise MemoError('memo_inconsistent', 'managed turn already has an execution control')
        self.live.controls[channel] = control
        timer = self.timers.get(self.active.get(channel._attempt.identity))
        if timer and timer.closing:
            control.request_cancel(reason='periodic_source_closed')

    def _require_live_channel(self, channel):
        if channel not in self.live.channels.values():
            raise MemoError('memo_inconsistent', 'command has no active checked channel')

    def _schedule_service(self, scope, kind, anchor, prompt, result, done, contract, timeout_sec, service_input):
        from .live_interaction import service_turn
        agent = self.live.scopes[scope]
        if len(self.provider_slots) >= self.capacity or self._agent_busy(self._snapshot(), agent.json_value()):
            return False
        node, operands, identity = service_turn(self, scope, kind, prompt, result, contract, timeout_sec)
        if service_input is not None:
            service_input = dict(version=1, payload=service_input, prompt=prompt,
                                 result=node['result'], contract=node['contract'], timeout_sec=timeout_sec)
        token = object()
        self.services[token] = scope
        try:
            attempt = self._prepare(token, node, operands, identity, '', None, dict(
                launch_workspace=self.live.agent_workspaces[agent.json_value()['identity']], live_anchor=anchor,
                live_service_input=service_input, releases=self.scope_releases.get(scope, frozenset())))
        except BaseException:
            self.services.pop(token)
            raise
        if self.service_pool is None:
            self.service_pool = ThreadPoolExecutor(max_workers=self.capacity)
        future = self.service_pool.submit(_Worker(self, token)._attempt, attempt, 0)
        future.add_done_callback(lambda finished: self.queue.put(('service_done', (token, done, finished), None)))
        return True

    @staticmethod
    def _agent_busy(snapshot, agent, *, recovering=None):
        from orchestrator.workflow.run_ref.contracts import canonical_sha256
        agent_digest = canonical_sha256(agent)
        # The next ordinary start can reuse its own durable reservation after a cut.
        unstarted = None
        if recovering is not None and recovering not in snapshot.pending_starts:
            unstarted = recovering, attempt_paths(snapshot, recovering)[0]
        return any(identity != recovering and start.data['input_parts'].get('agent') == agent_digest
            for identity, start in snapshot.pending_starts.items()) or any(
            reservation.data['agent'] == agent['identity'] and (
                key in snapshot.unsettled_coordinators or (
                    key not in snapshot.live.outcomes and (key != unstarted or reservation.data['anchor'] is not None)))
            for key, reservation in snapshot.live.turns.items())

    def _service_done(self, token, callback, future):
        self.services.pop(token)
        if self.fatal is None:
            error = future.exception()
            if getattr(error, 'code', None) == 'agent_turn_result_invalid':
                self._stop(error)
            else:
                callback(future.result() if error is None else None, error)

    def observer_preflight(self, machine, node, environment, owner, activation, loops):
        from orchestrator.contracts.closed_program.sites import _effect_value_children
        from .agent_sessions import resolve_agent_reference
        from .effect_inputs import _PreflightRefusal
        from .observer import branch_effect
        capacity = min(self.context.get('provider_capacity', 2), self.capacity)
        if capacity < 1 or (capacity < 2 and node['watch']['max'] > 1):
            raise _PreflightRefusal('observer_capacity_insufficient', 'interim observation requires two provider slots')
        branch_effect(machine, node['source'], environment, owner, activation, loops)
        turn, environment = branch_effect(machine, node['watch'], environment, owner, activation, loops)
        agent_node = _effect_value_children(dict(turn))[0]
        reference = machine._value(agent_node, environment, owner, activation, loops)
        binding = resolve_agent_reference(self._snapshot(), reference.json_value(), run_id=machine.run_id)
        ProviderExecutor(self.context['workspace'], ProviderRegistry()).reviewer_preflight(binding.provider)

    # Durable observer transitions run on the ordinary publication owner thread.
    def observer_open(self, state, node, machine, activation, loops):
        from .observer import open_scope
        open_scope(self, state, node, machine, activation, loops)

    def observer_freeze(self, state, visit):
        from .observer import freeze_scope
        freeze_scope(self, state, visit)

    def observer_input(self, state, visit, identity, resolved, parts):
        from .observer import save_input
        save_input(self, state, visit, identity, resolved, parts)

    def observer_committed(self, state, visit, result):
        state.commit(visit)

    def observer_close(self, state, result):
        from .observer import close_scope
        close_scope(self, state, result)

    def observer_started(self, token, attempt):
        state = self.observers.get(token)
        if state is not None and token is state.source_token:
            state.started(attempt.identity, attempt.ordinal)

    def observer_outcome(self, token, attempt, snapshot, successful, error):
        state = self.observers.get(token)
        if state is not None and token is state.source_token:
            if successful:
                state.ingest(attempt.identity, attempt.ordinal, 'committed', '')
            elif _durably_failed(snapshot, attempt):
                state.ingest(attempt.identity, attempt.ordinal, 'failed', getattr(error, 'code', ''))

    def _observer_completed(self, state, source, review, reviews):
        if source.done() and not state.source_finished:
            state.source_finished = True
            try:
                self.observer_close(state, source.result())
            except BaseException as exc:
                state.source_error = exc
        if review is not None and review.done():
            try:
                result = review.result()
                self.observer_committed(state, state.active, result)
                reviews.append(result)
            except BaseException as exc:
                state.review_error = exc
            review = None
        if self.fatal is not None:
            state.source_error = self.fatal
        return review

    def _observer_finished(self, state, review):
        if not state.source_finished or review is not None:
            return False
        if state.source_error or state.review_error:
            raise state.source_error or state.review_error
        return state.final_committed

    def _observer_reason(self, state, tick):
        from .observer import next_visit
        if state.source_error or state.review_error or self.fatal:
            return None
        return next_visit(state, tick=tick)

    def _observe_group(self, state, node, pool, source, evaluate, watch_item, reviews, futures):
        interval = node['watch']['every_ms'] / 1000
        deadline = monotonic() + interval
        review = None
        if state.active is not None:
            review = pool.submit(evaluate, watch_item, state.watch_token, state.active)
            futures.append(review)
            review.add_done_callback(lambda done: self.queue.put(('wake', (), None)))
        while True:
            while not self.queue.empty():
                self._service(self.queue.get_nowait())
            review = self._observer_completed(state, source, review, reviews)
            if self._observer_finished(state, review):
                return
            now = monotonic()
            tick = now >= deadline
            if tick:
                deadline = now + interval
            reason = self._observer_reason(state, tick)
            if reason is not None:
                visit = state.freeze(reason == 'final')
                self.observer_freeze(state, visit)
                review = pool.submit(evaluate, watch_item, state.watch_token, visit)
                futures.append(review)
                review.add_done_callback(lambda done: self.queue.put(('wake', (), None)))
            try:
                self._service(self.queue.get(timeout=min(0.05, max(0, deadline - monotonic()))))
            except Empty:
                pass

    def _observing(self, identity):
        for token, timers in self.sources.items():
            if any(pattern.fullmatch(identity) for pattern, _ in self.items[token].sites):
                yield from timers

    def _progress(self, token, identity, attempt, kind, text):
        for timer in self._observing(identity):
            timer.state.progress(identity, attempt, kind, text)
        state = self.observers.get(token)
        if state is not None and token is state.source_token:
            if identity not in state.source_sites:
                raise MemoError('memo_inconsistent', 'progress does not belong to the observed source')
            state.progress(identity, attempt, kind, text)

    def _results(self, futures):
        results, failures = [], []
        for future in futures:
            try:
                results.append(future.result())
            except BaseException as exc:
                failures.append(exc)
        if self.fatal is not None:
            raise self.fatal
        if failures:
            raise failures[0]
        return results

    def _drain(self, futures):
        def done():
            return (not self.services and not self.elapsed and not any(step.running for step in self.steps.values())
                    and all(future.done() for future in futures))

        while not done():
            self._pump(done)
        while not self.queue.empty():
            self._service(self.queue.get_nowait())

    def _pump(self, done, *, limit=None):
        self._grant_deferred()
        if self.elapsed:
            # Service closures already queued before a due start. Bound the batch under continuous traffic.
            for _ in range(self.queue.qsize()):
                self._service(self.queue.get_nowait())
        timeout = self.live.poll_deadlines() if self.managed and self.fatal is None else None
        if self.elapsed:
            delay = self._poll_elapsed()
            if delay is None:
                return
            timeout = min(delay, timeout) if timeout is not None else delay
        if self.edit_pending():
            timeout = .1 if timeout is None else min(.1, timeout)
        if limit is not None:
            timeout = limit if timeout is None else min(limit, timeout)
        if done():
            return
        try:
            self._service(self._next_request(timeout))
        except Empty:
            self._grant_deferred()

    def _next_request(self, timeout):
        if get_ident() == main_thread().ident:
            deadline = None if timeout is None else _queue_clock() + timeout
            # Return to Python to handle signals delivered to another thread.
            while timeout is None or timeout > .1:
                try:
                    return self.queue.get(timeout=.1)
                except Empty:
                    if deadline is not None:
                        timeout = max(0, deadline - _queue_clock())
        return self.queue.get(timeout=timeout)

    def _service(self, request):
        kind, args, reply = request
        if kind == 'wake':
            return
        if kind == 'progress':
            if self.fatal is None:
                self._progress(*args)
            return
        if kind == 'step_done':
            self._step_done(*args)
            return
        if kind == 'service_done':
            self._service_done(*args)
            self._grant_deferred()
            return
        if self.fatal is not None and kind != 'live_receipt':
            reply.set_exception(self.fatal)
            return
        try:
            if self._should_defer(kind, args):
                self.deferred.append(request)
                return
            result = getattr(self, '_' + kind)(*args)
        except BaseException as exc:
            try:
                fatal = self._fatal_request(kind, args, exc)
            except BaseException as classification_error:
                exc, fatal = classification_error, True
            if fatal:
                self._stop(exc)
            reply.set_exception(self.fatal or exc)
        else:
            reply.set_result(result)
        self._grant_deferred()

    def _child_slot_taken(self, kind, args):
        return self.e1_owner is not None and kind == 'prepare' and args[1]['class'] == 'run_ref'

    def _should_defer(self, kind, args):
        if self._child_slot_taken(kind, args):
            return True
        if kind == 'prepare':
            token, node, operands, identity, *_ = args
            if token in self.timers:
                return False
            if self.managed and self._uses_slot(node['class']):
                return self._provider_should_wait(node, identity, operands)
        if kind == 'finish' and args[1].managed is not None:
            return not getattr(args[3], 'keep_pending', False) and not self.live.ready(args[1])
        if kind == 'leave_scope':
            self.live.closing.add(args[0])
            return args[0] in self.services.values()
        return False

    def _provider_should_wait(self, node, identity, operands):
        snapshot = self._snapshot()
        if identity in snapshot.active_commits:
            return False
        return self._capacity_full() or (
            node['class'] == 'agent_turn' and self._agent_busy(snapshot, operands[0].json_value(), recovering=identity))

    def _capacity_full(self):
        limit = self.capacity - int(self.capacity > 1 and bool(self.live.scopes))
        workers = sum(self.active.get(slot) not in self.services for slot in self.provider_slots)
        return len(self.provider_slots) >= self.capacity or workers >= limit

    @staticmethod
    def _uses_slot(effect):
        return effect in {'provider', 'agent_turn'}

    def _fatal_request(self, kind, args, exc):
        if not isinstance(exc, Exception):     # an interrupt or a run-ending signal: no new item may start
            return True
        if kind == 'event' or isinstance(exc, (ParallelPublicationError, ViewPublicationError)) or getattr(exc, 'code', '') == 'reserved_run_root_changed':
            return True
        if kind == 'finish':
            attempt = args[1]
            snapshot = self._snapshot()
            # An unresolved observer turn must not prevent its live source from saving its result.
            return not self._review_unresolved(args[0], attempt, exc, snapshot) and not _durably_failed(snapshot, attempt)
        if kind == 'prepare' and args[3] in self.active:
            return True
        if kind == 'prepare' and getattr(exc, 'code', '') in {'run_ref_ledger_invalid', 'run_ref_child_launch_failed'}:
            return True
        return isinstance(exc, (OSError, MemoError, ViewPublicationError))

    def _review_unresolved(self, token, attempt, exc, snapshot):
        state = self.observers.get(token)
        return (state is not None and token is state.watch_token and attempt.observer_reviewer
            and getattr(exc, 'code', None) == 'agent_turn_unresolved'
            and attempt.identity in snapshot.pending_starts)

    def _stop(self, exc):
        """Fail every later request; an interrupt stays an interrupt, so the run ends as interrupted (design P3)."""
        if self.fatal is not None:
            return
        kept = not isinstance(exc, Exception) or isinstance(exc, ParallelPublicationError)
        self.fatal = exc if kept else ParallelPublicationError(exc)
        self.stopping.set()
        self.elapsed.clear()
        for step in tuple(self.steps.values()):
            if not step.running and not step.result.done():
                step.result.set_exception(self.fatal)
        if self.managed:
            for control in self.live.controls.values():
                control.request_cancel(reason='managed_writer_stopped')
        while self.deferred:
            self.deferred.popleft()[2].set_exception(self.fatal)

    def _grant_deferred(self):
        if self.granting_deferred:
            return
        self.granting_deferred = True
        try:
            for _ in range(len(self.deferred)):
                if self.fatal is not None:
                    break
                request = self.deferred.popleft()
                if self._child_slot_taken(request[0], request[1]):
                    self.deferred.append(request)
                else:
                    self._service(request)
            retiring = self.listener is not None and self.listener.hold is not None and self.listener.hold.retiring
            if self.managed and self.fatal is None and self.replay_edit is None and not retiring:
                self.live.routes.poll()
        finally:
            self.granting_deferred = False

    def _register(self, items):
        if self.managed:
            self._validate_items(items)
        tokens = []
        for item in items:
            if item.machine.program is not self.authority.program:
                raise MemoError('memo_inconsistent', 'parallel item lacks checked program authority')
            token = object()
            self.items[token] = item
            tokens.append(token)
        return tokens

    def _validate_items(self, items):
        from .agent_sessions import require_agent_workspace, resolve_agent_reference
        root = self.context['workspace']
        snapshot = self._snapshot()
        directories = {token: item.directory for token, item in self.items.items() if item.directory is not None}

        def verify(effect, identity, operands, workspace, route):
            if effect == 'agent_turn':
                binding = resolve_agent_reference(snapshot, operands[0].json_value(), run_id=self.authority.header['run_id'])
                require_agent_workspace(snapshot, binding.identity, root,
                    effect_inputs.resolve_launch_cwd(root, workspace) or root)
            managed_sites = self.context['site_classes'].authority.managed
            if effect == 'lead_scope' or self._uses_slot(effect) and (route or checked_site(identity) in managed_sites):
                self.live.require_adapter()

        ancestors = self._ancestors(items[0].parent)
        try:
            _WorkspaceProbe(root, directories, ancestors, verify).scan([item for item in items if 'timer' not in item.node])
        except _WorkspaceFrontier:
            pass

    def _ancestors(self, parent):
        ancestors = set()
        while parent in self.items:
            ancestors.add(parent)
            parent = self.items[parent].parent
        return ancestors

    def _unregister(self, tokens):
        for token in tokens:
            self.items.pop(token, None)
            self.timers.pop(token, None)
            self.sources.pop(token, None)

    def _owned_identity(self, token, node, identity):
        item = self.items.get(token)
        if token in self.services:
            return self._owned_service(token, node, identity)
        if token is not self.root_token and (item is None or not any(
                pattern.fullmatch(identity) and checked is node for pattern, checked in item.sites)):
            raise MemoError('memo_inconsistent', 'effect does not belong to its registered parallel item')
        static = checked_site(identity)
        if self.checked_sites.get(static) is not node:
            raise MemoError('memo_inconsistent', 'parallel effect identity differs from checked site')
        return item

    def _owned_service(self, token, node, identity):
        projected = self.checked_sites.get(checked_site(identity), {})
        scope, _, _ordinal = identity.rpartition(' / ')
        if scope != self.services[token] or node.get('service') != projected.get('service') or not projected.get('service'):
            raise MemoError('memo_inconsistent', 'effect does not belong to its checked service site')

    def _sibling_frontiers(self, token):
        state = self.observers.get(token)
        candidates = self.frontiers | self.active.keys()
        if state is None:
            if self.managed:
                return frozenset(self.active) | self._reached_siblings(token)
            return frozenset(candidates)
        siblings = (self.items[state.source_token], self.items[state.watch_token])
        return frozenset(identity for identity in candidates if any(
            pattern.fullmatch(identity) for sibling in siblings for pattern, _node in sibling.sites))

    def _reached_siblings(self, token):
        if token not in self.items or not self.frontiers:
            return frozenset()
        # Prefix discovery proved reachability. Registration proves these items are in the current parallel extent.
        # Pending starts may span writer lifetimes. Only the current worker pool proves and enforces its item limit.
        return frozenset(identity for identity in self.frontiers if any(
            pattern.fullmatch(identity) for item in self.items.values() for pattern, _ in item.sites))

    def _prepare(self, token, node, operands, identity, owner, reader, kwargs):
        from . import runtime
        if node.get("class") == "provider_phased":
            raise MemoError('parallel_provider_boundary', 'phased provider cannot execute inside a parallel item')
        self._require_replayed_admission(identity)
        item = self._owned_identity(token, node, identity)
        if token in self.timers and self.timers[token].closing:
            raise periodic.SourceClosed()
        if identity in self.active:
            raise MemoError('memo_inconsistent', 'parallel identity is already active')
        context = self._effect_context(node, identity, owner, reader, item, kwargs,
                                       self.managed and self._must_manage(node, identity, operands, kwargs))
        context['provider_executor'] = (ProviderExecutor(context['workspace'], ProviderRegistry(),
            provider_observation_enabled=False, host_provider_warnings=self.host_provider_warnings)
            if node['class'] in {'provider', 'agent_turn'} else None)
        snapshot = self._snapshot()
        owned_unsettled = self.e1_owner is not None and all(
            self.active.get(identity) is self.e1_owner for identity, _attempt in snapshot.unsettled_coordinators)
        if token in self.observers and identity in snapshot.active_commits:
            owned_unsettled = owned_unsettled or all(
                pending_identity == identity for pending_identity, _attempt in snapshot.unsettled_coordinators)
        siblings = self._sibling_frontiers(token)
        effect_inputs._ensure_effect_can_start(snapshot, identity,
            reached_frontiers=siblings,
            allow_unsettled=owned_unsettled)
        state = self.observers.get(token)
        reviewer = state is not None and token is state.watch_token
        if state is not None:
            from .observer import DEFAULT_TIMEOUT_SEC
            context['observer_timeout'] = DEFAULT_TIMEOUT_SEC
        if reviewer:
            visit = state.active
            context.update(observation=visit.evidence,
                observer_input=lambda identity, resolved, parts: self.observer_input(state, visit, identity, resolved, parts))
        attempt = runtime.prepare_effect(self.authority, node, operands, identity,
            parallel_frontiers=siblings,
            parallel_unsettled=owned_unsettled, **context)
        if isinstance(attempt, EvaluatedValue):
            if self.managed and node['class'] == 'agent':
                self.live.agent_workspaces[identity] = context.get('launch_workspace')
            return attempt
        if state is not None:
            attempt = replace(attempt, observer_reviewer=reviewer,
                on_progress=None if reviewer else lambda kind, text: self.queue.put(
                    ('progress', (token, identity, attempt.ordinal, kind, text), None)))
        self.active[identity] = token
        self.observer_started(token, attempt)
        attempt = self._observe_periodic_source(token, attempt)
        attempt, lifecycle = self._dispatch_context(token, attempt, context)
        if self.managed and self._uses_slot(node['class']) and token not in self.timers:
            self.provider_slots.add(identity)
        return attempt, lifecycle

    def _observe_periodic_source(self, token, attempt):
        timers = tuple(self._observing(attempt.identity))
        for timer in timers:
            timer.state.started(attempt.identity, attempt.ordinal)
        if timers and getattr(attempt.resolved, 'restricted_profile', None) in (None, RestrictedProfile.CODEX_MANAGED_V1):
            return replace(attempt, on_progress=lambda kind, text: self.queue.put(
                ('progress', (token, attempt.identity, attempt.ordinal, kind, text), None)))
        return attempt

    def _dispatch_context(self, token, attempt, context):
        if 'reserve_live' in context:
            from .live_interaction import ManagedChannel
            lifecycle = ManagedChannel(self, attempt)
            self.live.channels[(attempt.identity, attempt.ordinal)] = lifecycle
            return replace(attempt, managed=lifecycle), lifecycle
        if attempt.node['class'] != 'run_ref':
            return attempt, None
        self.e1_owner = token
        try:
            lifecycle = run_ref.prepare_parallel_run_ref(attempt)
            self.e1_lifecycle, self.e1_sequence, self.e1_ack = lifecycle, 1, None
        except Exception as exc:
            if not run_ref.parallel_run_ref_preparation_failure_is_ordinary(exc):
                attempt.attempt_files.close()
                raise ParallelPublicationError(exc) from exc
            return self._finish(token, attempt, None, exc)
        return attempt, lifecycle

    def _must_manage(self, node, identity, operands, kwargs):
        return requires_management(
            self.context['site_classes'].authority, lambda: self._snapshot().live.profiles, node, identity,
            operands, kwargs.get('lead_route') or kwargs.get('live_anchor'),
            qualified=hasattr(self.adapter, 'checked_profile'))

    def _effect_context(self, node, identity, owner, reader, item, kwargs, managed):
        from functools import partial
        context = dict(self.context, owner=owner, reader=reader, **{
            key: value for key, value in kwargs.items() if key not in {'lead_route', 'live_anchor', 'live_service_input'}})
        context.pop('provider_capacity', None)
        if item is not None and item.directory is not None:
            effect_inputs.require_parallel_cwd(context['workspace'], context.get('launch_workspace'), item.directory)
        if managed:
            if context['interactive']:
                raise effect_inputs._PreflightRefusal('live_transport_unsupported',
                    'managed calls require their qualified headless transport')
            context.update(chat=False, interactive=False)
            context['reserve_live'] = partial(self.live.reserve, anchor=kwargs.get('live_anchor'),
                service_input=kwargs.get('live_service_input'))
            context['close_live_reservation'] = self.live.close_reserved
            context['profile_live'] = self.live.effect_profile
            context['live_service_input'] = kwargs.get('live_service_input')
        return context

    def _event(self, token, request, event):
        if token is not self.e1_owner or self.e1_lifecycle is None or request is not self.e1_lifecycle[0]:
            raise MemoError('memo_inconsistent', 'run-reference event has no active coordinator owner')
        acknowledgement = run_ref.persist_parallel_run_ref_event(self.e1_lifecycle, event,
            self.e1_sequence, self.e1_ack)
        self.e1_sequence += 1
        self.e1_ack = acknowledgement
        return acknowledgement

    def _finish(self, token, attempt, outcome, error, used=0):
        """Publish the attempt's outcome. A failure is first offered to `retry.decide` here, on the coordinator's
        thread, which alone reads the memo and `/proc`; `used` is the item's retries of this effect so far."""
        from . import runtime
        if self.active.get(attempt.identity) is not token:
            raise MemoError('memo_inconsistent', 'attempt has no registered item owner')
        successful = False
        try:
            if error is not None and run_ref.parallel_run_ref_authority_failure(error):
                raise ParallelPublicationError(error) from error
            when = None if error is None else retry.decide(attempt, error, used)
            if attempt.managed is not None and not getattr(error, 'keep_pending', False):
                self.live.close_turn(attempt, error)
            result = runtime.finish_effect(attempt, outcome, error=error, fatal_publication=True, retry_at=when)
            if self.managed and attempt.node['class'] == 'agent':
                item = self.items.get(token)
                self.live.agent_workspaces[attempt.identity] = None if item is None else item.workspace
            successful = True
            return result
        finally:
            self.provider_slots.discard(attempt.identity)
            snapshot = self._snapshot()
            self.observer_outcome(token, attempt, snapshot, successful, error)
            for timer in self._observing(attempt.identity):
                timer.state.ingest(attempt.identity, attempt.ordinal, 'completed' if successful else 'failed', '')
            if (successful or _durably_failed(snapshot, attempt)) and attempt.identity not in snapshot.pending_starts and (attempt.identity, attempt.ordinal) not in snapshot.unsettled_coordinators:
                self.active.pop(attempt.identity, None)
                self.frontiers.discard(attempt.identity)
                if self.e1_owner is token:
                    self.e1_owner = None
                    self.e1_lifecycle = None

    def _snapshot(self):
        return read_memo(self.authority.memo_path, self.context['site_classes'], run_files=self.authority.run_files,
                         authority=self.authority)
