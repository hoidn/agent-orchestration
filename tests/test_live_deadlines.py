"""Checked control deadlines, using the real writer and a virtual elapsed clock."""

from concurrent.futures import Future
from dataclasses import replace
import json
from threading import get_ident
from types import SimpleNamespace

import pytest

from orchestrator.cli.main import create_parser
from orchestrator.workflow.evaluated import machine, runtime, timing, views
from orchestrator.workflow.evaluated.live_interaction import LiveSiteClasses
from orchestrator.workflow.evaluated.memo import MemoError, read_memo, reduce_memo
from orchestrator.workflow.evaluated.parallel import ParallelCoordinator
from tests.test_workflow_evaluated_parallel import _install_launcher
from tests.workflow_evaluated_parallel_helpers import COMMAND, mapped, replay_case


def test_fixed_slots():
    assert [timing.future_slot(100, 40, t) for t in (100, 139, 140, 261)] == [1, 1, 2, 5]


def test_epoch_change(monkeypatch):
    monkeypatch.setattr(timing, 'clock', lambda: ('B', 100))
    with pytest.raises(MemoError):
        timing.resume_clock('A', 50)
    with pytest.raises(MemoError):
        timing.resume_clock('B', 101)


@pytest.mark.parametrize('command', [['run', 'work.orc'], ['resume', 'run-1']])
def test_invocation_limit(command):
    parser = create_parser()
    assert parser.parse_args(command).provider_slots == 3
    for n in range(1, 5):
        assert parser.parse_args([*command, '--provider-slots', str(n)]).provider_slots == n
    for invalid in ('0', '-1', '1.5', '5'):
        with pytest.raises(SystemExit):
            parser.parse_args([*command, '--provider-slots', invalid])


@pytest.mark.parametrize('service_first', [True, False])
def test_shared_pool(tmp_path, service_first):
    with replay_case(tmp_path) as authority:
        adapter = SimpleNamespace(capacity=4)
        writer = ParallelCoordinator(None, authority, {'site_classes': machine.site_classes(authority.program),
            'provider_capacity': 4}, managed=True, adapter=adapter)
        writer.live.scopes['lead'] = object()
        service = object()
        if service_first:
            writer.services[service] = 'lead'
            writer.active['service'] = service
            writer.provider_slots.add('service')
        for identity in 'abc':
            assert not writer._provider_should_wait({'class': 'provider'}, identity, ())
            writer.provider_slots.add(identity)
        assert writer._provider_should_wait({'class': 'provider'}, 'd', ())
        if not service_first:
            assert len(writer.provider_slots) < writer.capacity
            writer.services[service] = 'lead'
            writer.active['service'] = service
            writer.provider_slots.add('service')
        assert writer._provider_should_wait({'class': 'provider'}, 'd', ())
        assert ParallelCoordinator(None, authority, {}, adapter=adapter).capacity == 3
        assert ParallelCoordinator(None, authority, {'provider_capacity': 4},
            adapter=SimpleNamespace(capacity=2)).capacity == 2
        assert ParallelCoordinator(None, authority, {'provider_capacity': 1}, adapter=adapter).capacity == 1


LOOP = f'''(loop/recur ((state (loop-state (i Int 0)))) :max 3 :on-exhausted 0
    (let* ((v {COMMAND}))
      (if (= v 3) (done v) (continue (loop-state :like state :i v)))))'''


def _projection(monkeypatch, program):
    # Supply the checked projection and negative edge that the timing compiler will generate.
    original = machine.site_classes
    sites = original(program)
    predecessor, = [key for key, kind in sites.items() if kind == "command"]
    site = predecessor.rsplit(' / ', 1)[0] + ' / deadline'
    descriptor = timing.DeadlineSite(predecessor, 40, 3)

    def projected(checked):
        table = original(checked)
        return LiveSiteClasses(table, replace(table.authority, timing_sites={site: descriptor}))

    for module in (machine, runtime, views):
        monkeypatch.setattr(module, 'site_classes', projected)
    continuation = machine._Machine._continue
    bodies = [program.tree['body'], *(row['body'] for row in program.tree['definitions'].values())]
    ready = [node['name'] for body in bodies for node in machine._ast_nodes(body) if node['k'] == 'loop'][-1]

    def wait(self, node, environment, owner, activation, loops):
        if node['loop'] == ready:
            self._deadline(site, activation, loops)
        return continuation(self, node, environment, owner, activation, loops)

    monkeypatch.setattr(machine._Machine, '_continue', wait)
    return projected(program)


class VirtualClock:
    def __init__(self):
        self.now = 100
        self.boot = 'A'
        self.reads = []

    def __call__(self):
        self.reads.append(get_ident())
        return self.boot, self.now


def _run(authority, root, *, resume=False):
    fn = runtime.execute_pure_resume if resume else runtime.execute_pure_run
    errors = []
    result = fn(authority, {}, run_id='run-1', workspace=root, on_error=errors.append, provider_slots=1)
    assert not errors, errors
    return result


def test_pending_recovery(tmp_path, monkeypatch):
    clock = VirtualClock()
    monkeypatch.setattr(timing, 'clock', clock)
    calls = []
    _install_launcher(monkeypatch, lambda event: len(calls), calls)
    with replay_case(tmp_path, mapped(LOOP, source='(list "a")')) as authority:
        sites = _projection(monkeypatch, authority.program)

        def interrupt(row):
            if row['record'] == 'timing_settled':
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            _run(replace(authority, observer=interrupt), tmp_path)
        pending = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(pending.deadlines.pending) == 1
        assert len(calls) == 1
        with pytest.raises(MemoError):
            reduce_memo(pending.raw, LiveSiteClasses(sites, replace(sites.authority, timing_sites={})),
                        run='run-1')
        clock.now = 200
        clock.boot = 'B'
        errors = []
        assert runtime.execute_pure_resume(authority, {}, run_id='run-1', workspace=tmp_path,
            on_error=errors.append) == (2, None)
        assert isinstance(errors[0], MemoError)
        assert authority.memo_path.read_bytes() == pending.raw
        clock.boot = 'A'

        def advance(row):
            if row['record'] == 'timing_settled':
                clock.now += 40

        assert _run(replace(authority, observer=advance), tmp_path, resume=True) == (0, [3])
        clock.boot = 'C'
        assert _run(authority, tmp_path, resume=True) == (0, [3])
        assert len(calls) == 3
        assert set(clock.reads) == {get_ident()}
        completed = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert not completed.deadlines.pending
        assert [entry.data['at_ms'] for entry in completed.deadlines.woken.values()] == [200, 240]


@pytest.mark.parametrize('nested', [False, True])
def test_one_worker_shared_progress(tmp_path, monkeypatch, nested):
    from tests.workflow_evaluated_parallel_helpers import worker

    clock, calls = VirtualClock(), []
    monkeypatch.setattr(timing, 'clock', clock)
    _install_launcher(monkeypatch, lambda event: sum(a['item'] == event['item'] for a in calls), calls)
    body = mapped(LOOP, source='(list "a" "b")').replace(':parallel 2', ':parallel 1')
    definitions, result = '', 'List[Int]'
    if nested:
        inner = mapped(LOOP.replace('probe.py" repo', 'probe.py" child'),
                       source='(list "a" "b")', label='child').replace(':parallel 2', ':parallel 1')
        definitions = worker(inner.replace('child "/work"', 'repo "/child/" child "/work"'), result='List[Int]')
        body = mapped('(call worker :repo repo)', source='(list "a")').replace(':parallel 2', ':parallel 1')
        result = 'List[List[Int]]'
        for child in 'ab':
            directory = tmp_path / 'a' / 'child' / child / 'work'
            directory.mkdir(parents=True)
            (directory / 'probe.py').write_text('# immutable implementation\n')

    with replay_case(tmp_path, body, declarations=definitions, result=result) as authority:
        sites = _projection(monkeypatch, authority.program)
        register = ParallelCoordinator._register_wake
        seen = []

        def parked(writer, entry, token):
            register(writer, entry, token)
            assert not writer.steps[token].running
            assert not writer.provider_slots and not writer.active
            seen.append(entry.data['activation'])
            if len(writer.elapsed) == 2:
                clock.now += 40

        monkeypatch.setattr(ParallelCoordinator, '_register_wake', parked)
        assert _run(authority, tmp_path) == (0, [[3, 3]] if nested else [3, 3])
        assert [call['item'] for call in calls] == list('ababab')
        assert len(set(seen)) == 4
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(snapshot.deadlines.woken) == 4
        assert not snapshot.deadlines.pending


def test_serial_deadline(tmp_path, monkeypatch):
    clock, calls = VirtualClock(), []
    monkeypatch.setattr(timing, 'clock', clock)
    from orchestrator.workflow.evaluated import effect_execution

    def launch(node, argv, *, attempt_files, **kwargs):
        calls.append(argv)
        attempt_files.create("result.json", str(len(calls)).encode(), exclusive=True)
        return str(attempt_files.workspace / "result.json")

    monkeypatch.setattr(effect_execution, 'launch_command', launch)
    body = LOOP.replace('probe.py" repo', 'probe.py" "a"')
    with replay_case(tmp_path, body, result='Int') as authority:
        sites = _projection(monkeypatch, authority.program)

        def advance(row):
            if row['record'] == 'timing_settled':
                clock.now += 40

        assert _run(replace(authority, observer=advance), tmp_path) == (0, 3)
        assert len(calls) == 3
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(snapshot.deadlines.woken) == 2


def test_held_group_cancel(tmp_path, monkeypatch):
    clock, calls = VirtualClock(), []
    monkeypatch.setattr(timing, 'clock', clock)
    _install_launcher(monkeypatch, lambda event: 1, calls)
    body = mapped(LOOP, source='(list "a" "b")').replace(':parallel 2', ':parallel 1')
    with replay_case(tmp_path, body) as authority:
        sites = _projection(monkeypatch, authority.program)
        register = ParallelCoordinator._register_wake
        writers = []

        def interrupt(writer, entry, token):
            register(writer, entry, token)
            if len(writer.elapsed) == 2:
                clock.now += 40
                writers.append(writer)
                raise KeyboardInterrupt

        monkeypatch.setattr(ParallelCoordinator, '_register_wake', interrupt)
        with pytest.raises(KeyboardInterrupt):
            _run(authority, tmp_path)
        writer, = writers
        assert not writer.elapsed and not writer.steps and not writer.items
        assert not writer.provider_slots and not writer.active
        assert len(calls) == 2
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(snapshot.deadlines.pending) == 2
        assert not snapshot.deadlines.woken
        assert snapshot.terminal is None


def _raw(rows):
    return b''.join(json.dumps(row).encode() + b'\n' for row in rows)


def test_checked_timing_history(tmp_path, monkeypatch):
    clock, calls = VirtualClock(), []
    monkeypatch.setattr(timing, 'clock', clock)
    _install_launcher(monkeypatch, lambda event: len(calls), calls)
    with replay_case(tmp_path, mapped(LOOP, source='(list "a")')) as authority:
        sites = _projection(monkeypatch, authority.program)

        def advance(row):
            if row['record'] == 'timing_settled':
                clock.now += 40

        assert _run(replace(authority, observer=advance), tmp_path) == (0, [3])
        saved = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        rows = [entry.data for entry in saved.entries]
        first = next(i for i, row in enumerate(rows) if row['record'] == 'timing_settled')
        pending = rows[:first + 1]
        wake = rows[first + 1]
        forged = _raw([*rows[:first], rows[-1]])
        with pytest.raises(MemoError):
            reduce_memo(forged, sites, run='run-1', authority=authority)
        unaudited = reduce_memo(forged, sites, run='run-1')
        with pytest.raises(MemoError):
            runtime._checked_completed_run(authority, unaudited)
        clock.boot = 'B'
        for name, value in [('run', 'other'), ('revision', 'other'), ('site', 'other'), ('activation', 'other'),
                            ('predecessor', 0), ('interval_ms', 0), ('anchor_ms', True)]:
            with pytest.raises(MemoError):
                reduce_memo(_raw([*pending[:-1], dict(pending[-1], **{name: value})]), sites, run='run-1')
        for bad in [dict(wake, at_ms=139), dict(wake, settlement=0), pending[-1], rows[-1], rows[first + 2]]:
            with pytest.raises(MemoError):
                reduce_memo(_raw([*pending, bad]), sites, run='run-1')
        with pytest.raises(MemoError):
            reduce_memo(_raw([*pending, wake, wake]), sites, run='run-1')
        with pytest.raises(MemoError):
            reduce_memo(_raw([*pending, dict(record='invalidated', from_commit=pending[-1]['predecessor'], time=0)]),
                        sites, run='run-1')
        changed = LiveSiteClasses(sites, replace(sites.authority, revision='sha256:' + '0' * 64))
        with pytest.raises(MemoError):
            reduce_memo(_raw([*pending, dict(record='rebased', program_digest=changed.authority.revision,
                                             from_offset=None, time=0)]), changed, [sites], run='run-1')
        assert reduce_memo(saved.raw, sites, run='run-1').terminal == saved.terminal


def test_active_scope_reentry(tmp_path, monkeypatch):
    from tests.test_live_scheduler import _Adapter
    from tests.test_workflow_evaluated_command_lifecycle import _publish
    from tests.workflow_lisp_closed_program_helpers import build

    clock, calls = VirtualClock(), []
    monkeypatch.setattr(timing, 'clock', clock)
    monkeypatch.setattr(runtime, 'managed_adapter', lambda _: _Adapter(1))
    _install_launcher(monkeypatch, lambda event: len(calls), calls)
    (tmp_path / 'probe.py').write_text('# immutable implementation\n')
    (tmp_path / 'a' / 'work').mkdir(parents=True)
    body = mapped(f'(let* ((lead (agent provider))) (with-lead lead {LOOP}))',
                  source='(list "a")').replace(':parallel 2', ':parallel 1')
    program = build(tmp_path, f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
        (defmodule managed) (export run)
        (defworkflow run () -> List[Int] {body}))''', providers={'provider': 'codex'})
    with _publish(tmp_path, program) as authority:
        sites = _projection(monkeypatch, program)

        def advance(row):
            if row['record'] == 'timing_settled':
                clock.now += 40

        assert _run(replace(authority, observer=advance), tmp_path) == (0, [3])
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert len(snapshot.live.scopes) == len(snapshot.live.scope_closes) == 1
        assert len([v for v in snapshot.active_commits.values() if v.data['effect_class'] == 'agent']) == 1
        assert len(calls) == 3


def test_periodic_recovery_and_closure(tmp_path, monkeypatch):
    clock = VirtualClock()
    clock.now = 261
    monkeypatch.setattr(timing, 'clock', clock)
    fired = []
    with replay_case(tmp_path) as authority:
        writer = ParallelCoordinator(None, authority, {})
        first = timing.ElapsedWake.periodic('A', 100, 40, 140, lambda slot, now: fired.append((slot, now)))
        writer.schedule_elapsed('timer', first)
        assert writer._poll_elapsed() == 0.039
        clock.now = 300
        writer._pump(lambda: not writer.elapsed)
        assert fired == [(5, 300)]
        second = timing.ElapsedWake.periodic('A', 100, 40, clock.now, lambda slot, now: fired.append((slot, now)))
        writer.schedule_elapsed('timer', second)
        clock.now = 401
        assert writer._poll_elapsed() == 0.019
        assert fired == [(5, 300)]
        clock.now = 420
        writer.queue.put(('cancel_elapsed', ('timer',), Future()))
        writer._pump(lambda: not writer.elapsed)
        assert fired == [(5, 300)]


def test_cli_run_and_resume_limits(tmp_path, monkeypatch):
    from orchestrator.cli.main import main
    from orchestrator.cli.commands import evaluated
    from tests.test_cli_run_output import write_pipeline

    monkeypatch.chdir(tmp_path)
    write_pipeline(tmp_path)
    limits = []
    original = evaluated.execute_pure_run

    def interrupted(*args, **kwargs):
        limits.append(kwargs['provider_slots'])
        raise KeyboardInterrupt

    monkeypatch.setattr(evaluated, 'execute_pure_run', interrupted)
    with pytest.raises(KeyboardInterrupt):
        main(['run', 'main.orc', '--command-boundaries-file', 'commands.json', '--input', 'n=1',
              '--provider-slots', '4'])
    root, = (tmp_path / '.orchestrate' / 'runs').iterdir()
    assert 'provider_slots' not in json.loads((root / 'run.json').read_bytes())
    monkeypatch.setattr(evaluated, 'execute_pure_run', original)
    monkeypatch.setattr(evaluated, 'execute_pure_resume', interrupted)
    with pytest.raises(KeyboardInterrupt):
        main(['resume', root.name, '--provider-slots', '2'])
    assert limits == [4, 2]


@pytest.mark.parametrize('service_first', [True, False])
def test_four_concurrent_managed_calls(tmp_path, monkeypatch, service_first):
    from threading import Event
    from tests.agent_session_shims import install_agent_shims
    from tests.test_live_scheduler import _Adapter, _program
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    install_agent_shims(tmp_path / 'bin', monkeypatch, codex_home=tmp_path / 'codex-home',
                        claude_home=tmp_path / 'claude-home', plan={'codex': [{'result': 'answer'}]})
    for directory in 'abc':
        (tmp_path / directory).mkdir()
    branches = ' '.join(f'({d} :workspace "{d}" (provider (job)))' for d in 'abc')
    program = _program(tmp_path, f'(let* ((lead (agent provider))) (with-lead lead (parallel ({branches}) a)))')
    ready = Event()
    overlap, held = [], []

    class Adapter(_Adapter):
        def _opened(self, writer, key, receipt):
            if not self.receipts and (service_first or len(held) == 2):
                super()._opened(writer, key, receipt)
            else:
                held.append(receipt)
            if len(self.receipts) + len(held) == 3:
                ready.set()

        def _service(self, attempt, channel):
            assert ready.wait(5)
            result = super()._service(attempt, channel)
            channel.call(lambda writer: overlap.append(len(writer.coordinator.provider_slots)))
            for receipt in held:
                receipt.set()
            return result

    adapter = Adapter(4, open_questions=True)
    monkeypatch.setattr(runtime, 'managed_adapter', lambda _: adapter)
    wait = ParallelCoordinator._provider_should_wait
    if service_first:
        def admit_service_first(writer, node, identity, operands):
            if writer.provider_slots and not writer.services and not ready.is_set():
                return True
            return wait(writer, node, identity, operands)

        monkeypatch.setattr(ParallelCoordinator, '_provider_should_wait', admit_service_first)
    with _publish(tmp_path, program) as authority:
        errors = []
        assert runtime.execute_pure_run(authority, {}, run_id='run-1', workspace=tmp_path,
                                        provider_slots=4, on_error=errors.append) == (0, 'done'), errors
        assert overlap == [4]
        assert len(adapter.started) == 3


def _nested_body():
    inner = mapped(LOOP.replace('probe.py" repo', 'probe.py" child'), source='(list "b")', label='child')
    return mapped(inner, source='(list "a")').replace(':parallel 2', ':parallel 1')


def test_sequential_child_pools_close_on_settlement(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import parallel

    original = parallel.ThreadPoolExecutor
    open_pools, peak = set(), []

    class TrackedPool(original):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            open_pools.add(self)
            peak.append(len(open_pools))

        def shutdown(self, *args, **kwargs):
            super().shutdown(*args, **kwargs)
            open_pools.discard(self)

    monkeypatch.setattr(parallel, 'ThreadPoolExecutor', TrackedPool)
    calls = []
    _install_launcher(monkeypatch, lambda event: 3, calls)
    inner = _nested_body()
    body = mapped(f'''(loop/recur ((outer (loop-state (i Int 0)))) :max 4 :on-exhausted 0
        (let* ((values {inner}))
          (if (= outer.i 3) (done 3) (continue (loop-state :like outer :i (+ outer.i 1))))))''',
        source='(list "c")', label='outer_repo').replace(':parallel 2', ':parallel 1')
    with replay_case(tmp_path, body) as authority:
        _projection(monkeypatch, authority.program)
        assert _run(authority, tmp_path) == (0, [3])
        assert len(calls) == 4
        assert max(peak) <= 3
        assert not open_pools


@pytest.mark.parametrize('failure', ['initial', 'queued', 'wake', 'child_callback'])
def test_failed_submission_drains_without_a_phantom_worker(tmp_path, monkeypatch, failure):
    from orchestrator.workflow.evaluated import parallel

    clock = VirtualClock()
    monkeypatch.setattr(timing, 'clock', clock)
    calls = []
    _install_launcher(monkeypatch, lambda event: 1 if failure == 'wake' else 3, calls)
    body = _nested_body() if failure == 'child_callback' else mapped(LOOP, source='(list "a")')
    result = 'List[List[Int]]' if failure == 'child_callback' else 'List[Int]'
    fail_at = {'initial': 1, 'queued': 1, 'wake': 2, 'child_callback': 3}[failure]
    submissions = []
    error = RuntimeError('worker creation failed')
    original = parallel.ThreadPoolExecutor.submit

    def submit(pool, *args, **kwargs):
        submissions.append(pool)
        if len(submissions) == fail_at:
            if failure == 'queued':
                from threading import Event

                entered = Event()

                def enqueued():
                    entered.set()
                    return args[0](*args[1:], **kwargs)

                original(pool, enqueued)
                assert entered.wait(5)
            raise error
        return original(pool, *args, **kwargs)

    if failure == 'queued':
        monkeypatch.setattr(parallel, '_evaluate_item', lambda *args: calls.append('orphan'))
    monkeypatch.setattr(parallel.ThreadPoolExecutor, 'submit', submit)
    pump = ParallelCoordinator._pump

    def guard(writer, done):
        if len(submissions) == fail_at:
            assert not any(step.running for step in writer.steps.values())
        pump(writer, done)

    monkeypatch.setattr(ParallelCoordinator, '_pump', guard)

    def advance(row):
        if row['record'] == 'timing_settled':
            clock.now += 40

    with replay_case(tmp_path, body, result=result) as authority:
        sites = _projection(monkeypatch, authority.program)
        errors = []
        assert runtime.execute_pure_run(replace(authority, observer=advance), {}, run_id='run-1',
                                        workspace=tmp_path, on_error=errors.append) == (1, None)
        assert len(submissions) == fail_at
        assert isinstance(errors[0], parallel.ParallelPublicationError)
        assert str(errors[0]) == str(error)
        assert len(calls) == int(failure in {'wake', 'child_callback'})
        snapshot = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert snapshot.terminal is None
        assert all(not thread.is_alive() for pool in submissions for thread in pool._threads)


@pytest.mark.parametrize('stage', ['callback', 'running'])
def test_interrupted_admission_unblocks_and_drains(tmp_path, monkeypatch, stage):
    from orchestrator.workflow.evaluated import parallel

    calls, physical, stale = [], [], []
    complete = ParallelCoordinator._step_done

    def observe(writer, token, future):
        if token not in writer.steps:
            stale.append(token)
        complete(writer, token, future)

    monkeypatch.setattr(ParallelCoordinator, '_step_done', observe)
    _install_launcher(monkeypatch, lambda event: 3, calls)
    submit = parallel.ThreadPoolExecutor.submit

    def capture(pool, *args, **kwargs):
        future = submit(pool, *args, **kwargs)
        physical.append(future)
        if stage == 'callback':
            register = future.add_done_callback

            def interrupt(callback):
                register(callback)
                raise KeyboardInterrupt

            future.add_done_callback = interrupt
        return future

    monkeypatch.setattr(parallel.ThreadPoolExecutor, 'submit', capture)
    if stage == 'running':
        assign = parallel._Step.__setattr__

        def interrupt(step, name, value):
            assign(step, name, value)
            if name == 'running' and value:
                raise KeyboardInterrupt

        monkeypatch.setattr(parallel._Step, '__setattr__', interrupt)

    class BoundedFuture(Future):
        def result(self, timeout=None):
            return super().result(timeout=timeout or 2)

    class BoundedEvent(parallel.Event):
        def wait(self, timeout=None):
            if not super().wait(timeout=timeout or 2):
                raise TimeoutError
            return True

    monkeypatch.setattr(parallel, 'Future', BoundedFuture)
    monkeypatch.setattr(parallel, 'Event', BoundedEvent)
    with replay_case(tmp_path, mapped(LOOP, source='(list "a")')) as authority:
        sites = _projection(monkeypatch, authority.program)
        with pytest.raises(KeyboardInterrupt):
            _run(authority, tmp_path)
        assert len(physical) == 1 and physical[0].done()
        assert not isinstance(physical[0].exception(), TimeoutError)
        assert not stale and not calls
        assert not read_memo(authority.memo_path, sites, run_files=authority.run_files).entries
