"""Managed evaluation with real publication and stand-in native processes."""

from dataclasses import asdict, replace
import os
import signal
import subprocess
import sys
from threading import Event, Lock, get_ident
from time import monotonic, time

import pytest

from orchestrator.workflow.evaluated import agent_turns, effect_execution, observer, parallel, runtime
from orchestrator.workflow.evaluated.attempts import attempt_result_path
from orchestrator.workflow.evaluated.commands import CommandPerformerError
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import append_record, read_memo
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests.agent_session_shims import closed_path, install_agent_shims
from tests.test_workflow_evaluated_command_lifecycle import _publish
from tests.workflow_lisp_closed_program_helpers import build


JOB = '(provider (job))'
STRING = {"kind": "primitive", "name": "String"}


def _program(root, body, declarations=''):
    source = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule managed) (export run)
      (defprompt job (:fills) -> String "Run the job.")
      {declarations}
      (defworkflow run () -> String {body}))'''
    return build(root, source, providers={'provider': 'codex'})


class _Adapter:
    def __init__(self, capacity, *, open_questions=False):
        self.capacity = capacity
        self.open_questions = open_questions
        self.running = {}
        self.lock = Lock()
        self.started = []
        self.peak = 0
        self.human = []
        self.human_pending = []
        self.receipts = {}

    def preflight(self, *, node, resolved):
        assert node['class'] in {'lead_scope', 'provider', 'agent_turn'}

    def perform(self, attempt, channel):
        if attempt.node['class'] == 'agent_turn':
            return self._service(attempt, channel)
        with subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE,
                env=dict(os.environ, PATH=closed_path()), start_new_session=True) as process:
            self._start(attempt, process)
            try:
                key = channel.register(1, f'turn-{process.pid}')
                if self.open_questions:
                    self._await_answer(attempt, channel, key)
                process.communicate(b'answered\n', timeout=5)
                attempt.attempt_files.write_atomic('result.json', b'"done"')
                path = attempt.authority.run_root / attempt.result_path
                return effect_execution.ExternalOutcome(result_path=path.relative_to(attempt.workspace).as_posix())
            finally:
                with self.lock:
                    self.running.pop(attempt.identity)
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def _start(self, attempt, process):
        with self.lock:
            self.started.append(attempt.identity)
            self.running[attempt.identity] = process
            self.peak = max(self.peak, len(self.running))

    def _service(self, attempt, channel):
        # The actual agent launch and its native completion evidence use the Codex stand-in.
        outcome = effect_execution.perform_external(attempt)
        channel.register(1, outcome.agent_turn.position.turn_id)
        return outcome

    def _await_answer(self, attempt, channel, key):
        receipt = Event()
        channel.call(self._opened, key, receipt)
        assert receipt.wait(8), f'writer did not answer {attempt.identity}'

    def _opened(self, writer, key, receipt):
        target = asdict(key)
        route = writer.snapshot().live.routes[(key.activation, key.attempt)]
        fields = dict(turn=target, request_id='q')
        writer.append(dict(record='live_request_opened', **fields, questions=[{'id': 'q'}],
            evidence={}, route=list(route), deadline=time() + 8))
        self.receipts[key] = receipt
        # In the three-slot case both workers stay paused before the responder is admitted.
        if self.capacity == 3 and len(self.receipts) == 1 and len(self.human) == 0:
            return
        for turn, completed in tuple(self.receipts.items()):
            self._schedule(writer, turn, completed)

    def _schedule(self, writer, key, receipt):
        turn = asdict(key)
        request = writer.snapshot().live.requests[(key, 'q')]
        assert request.responder is not None
        anchor = dict(scope=request.responder, turn=turn, request_id='q', generation=0)

        def done(result, error):
            assert error is None
            assert result.json_value() == 'answer'
            self._answer(writer, key, receipt, request.responder, 0)
            for target, release in self.human_pending:
                self._answer(writer, target, release, None, 1)
            self.human_pending.clear()

        if writer.schedule_service(request.responder, 'responder', anchor, 'Answer the question.', STRING, done):
            return
        writer.append(dict(record='live_handoff', turn=turn, request_id='q', generation=0, reason='unavailable'))
        self.human.append(key.activation)
        if self.capacity == 3:
            self.human_pending.append((key, receipt))
            return
        writer.call_at(monotonic() + .01, self._answer, key, receipt, None, 1)

    def _answer(self, writer, key, receipt, scope, generation):
        turn, nonce = asdict(key), f'reply-{key.native_turn}'
        writer.append(dict(record='live_proposed', turn=turn, nonce=nonce, action='reply', scope=scope,
            request_id='q', generation=generation, payload={'text': 'answer'}))
        for disposition in ('won', 'offered', 'acknowledged'):
            writer.append(dict(record='live_decision', turn=turn, nonce=nonce, disposition=disposition,
                evidence={'receipt': nonce} if disposition == 'acknowledged' else None))
        self.receipts.pop(key)
        receipt.set()


def _run(root, monkeypatch, program, adapter):
    monkeypatch.setattr(runtime, 'managed_adapter', lambda authority: adapter, raising=False)
    threads = set()

    def published(row):
        threads.add(get_ident())

    with _publish(root, program) as authority:
        authority = replace(authority, observer=published)
        failures = []
        result = runtime.execute_pure_run(authority, {}, run_id='run-1', workspace=root, on_error=failures.append)
        snapshot = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
    return result, failures, threads, snapshot


def test_reserved_capacity(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / 'bin', monkeypatch, codex_home=tmp_path / 'codex-home',
        claude_home=tmp_path / 'claude-home', plan={'codex': [{'result': 'answer'}, {'result': 'answer'}]})
    for name in ('draft', 'checks', 'more/a'):
        (tmp_path / name).mkdir(parents=True)
    program = _program(tmp_path, '''(let* ((lead (agent provider))) (with-lead lead
        (parallel ((draft :workspace "draft" (worker))
                   (checks :workspace "checks" (worker))
                   (more :workspace "more" (list/map-effect ((dir (list "more/a")))
                     :max 1 :parallel 1 :workspace dir (worker))))
          (string/concat draft checks))))''', f'(defproc worker () -> String {JOB})')
    adapter = _Adapter(3, open_questions=True)
    answered_while_both_open = []
    bind = agent_turns.AgentTurnControl.bind

    def bound(control, process, pgid):
        bind(control, process, pgid)
        with adapter.lock:
            adapter.peak = max(adapter.peak, len(adapter.running) + 1)
            answered_while_both_open.append(len(adapter.running) == 2 and process.poll() is None
                and all(worker.poll() is None for worker in adapter.running.values()))

    monkeypatch.setattr(agent_turns.AgentTurnControl, 'bind', bound)
    receipt_threads = set()
    write_receipt = agent_turns.write_receipt

    def observe_receipt(*args, **kwargs):
        receipt_threads.add(get_ident())
        return write_receipt(*args, **kwargs)

    monkeypatch.setattr(agent_turns, 'write_receipt', observe_receipt)
    result, failures, threads, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    assert result == (0, 'donedone'), failures
    assert adapter.peak == 3 and answered_while_both_open[0]
    assert threads == receipt_threads == {get_ident()}
    assert len(snapshot.live.services) == 2 and len(snapshot.live.closes) == 5
    first, second = [commit for commit in snapshot.active_commits.values()
                     if commit.data['effect_class'] == 'agent_turn']
    assert second.data['proof']['predecessor'] == first.data['identity']
    assert len(adapter.human) == 1


@pytest.mark.parametrize('other', ['draft', 'draft/nested', 'alias', 'mismatched-agent', 'nested-root', 'nested-root-reverse'])
def test_aliases(tmp_path, monkeypatch, other):
    (tmp_path / 'draft' / 'nested').mkdir(parents=True)
    (tmp_path / 'checks').mkdir()
    (tmp_path / 'alias').symlink_to(tmp_path / 'draft', target_is_directory=True)
    if other == 'mismatched-agent':
        body = '''(let* ((prebound (agent provider)) (alias prebound))
            (parallel ((draft :workspace "draft" (alias (job)))
                       (checks :workspace "checks" (provider (job)))) draft))'''
    elif other.startswith('nested-root'):
        nested = f'(draft :workspace "draft" (parallel ((inner :workspace "checks" {JOB})) inner))'
        peer = f'(checks :workspace "checks" {JOB})'
        branches = (peer, nested) if other.endswith('reverse') else (nested, peer)
        body = f'(parallel ({" ".join(branches)}) draft)'
    else:
        body = f'''(parallel ((draft :workspace "draft" {JOB})
                              (checks :workspace "{other}" {JOB})) draft)'''
    adapter = _Adapter(3)
    result, failures, _, _ = _run(tmp_path, monkeypatch, _program(tmp_path, body), adapter)
    assert result == (1, None)
    assert failures[0].code in {'parallel_workspace_shared', 'parallel_agent_workspace_mismatch'}
    assert adapter.started == []


def test_one_slot(tmp_path, monkeypatch):
    for name in ('draft', 'checks'):
        (tmp_path / name).mkdir()
    program = _program(tmp_path, f'''(let* ((lead (agent provider))) (with-lead lead
        (let* ((nested (parallel ((draft :workspace "draft" (parallel ((work {JOB})) work))
                                  (checks :workspace "checks" {JOB})) checks)))
          (string/concat nested {JOB}))))''')
    adapter = _Adapter(1, open_questions=True)
    result, failures, threads, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    assert result == (0, 'donedone'), failures
    assert adapter.peak == 1 and len(adapter.human) == 3
    assert threads == {get_ident()}
    assert len(snapshot.live.turns) == 3 and not snapshot.live.services


def test_unselected_nested_root_does_not_reserve_workspace(tmp_path, monkeypatch):
    for name in ('draft', 'checks'):
        (tmp_path / name).mkdir()
    body = f'''(parallel
        ((draft :workspace "draft" (if true {JOB}
           (parallel ((overlap :workspace "checks" {JOB})) overlap)))
         (checks :workspace "checks" {JOB}))
        (string/concat draft checks))'''
    result, failures, _, snapshot = _run(tmp_path, monkeypatch, _program(tmp_path, body), _Adapter(3))
    assert result == (0, 'donedone'), failures
    assert len(snapshot.live.closes) == 2


def test_sequential_nested_groups_release_their_probe_workspaces(tmp_path, monkeypatch):
    (tmp_path / 'shared').mkdir()
    body = f'''(parallel ((outer
      (let* ((first (parallel ((skipped :workspace "shared" (if false {JOB} "skip"))) skipped))
             (second (parallel ((work :workspace "shared" {JOB})) work)))
        (string/concat first second)))) outer)'''
    adapter = _Adapter(3)
    result, failures, _, _ = _run(tmp_path, monkeypatch, _program(tmp_path, body), adapter)
    assert result == (0, 'skipdone'), failures
    assert len(adapter.started) == 1


def test_interrupt_reaps_the_managed_worker(tmp_path, monkeypatch):
    def interrupt(writer):
        raise KeyboardInterrupt

    class InterruptingAdapter(_Adapter):
        def _await_answer(self, attempt, channel, key):
            channel.call(lambda writer: writer.call_at(monotonic(), interrupt))
            assert channel.stopping.wait(5)

    adapter = InterruptingAdapter(3, open_questions=True)
    program = _program(tmp_path, f'(parallel ((work {JOB})) work)')
    monkeypatch.setattr(runtime, 'managed_adapter', lambda authority: adapter)
    processes = []
    start = adapter._start

    def tracking(attempt, process):
        start(attempt, process)
        processes.append(process)

    monkeypatch.setattr(adapter, '_start', tracking)
    with _publish(tmp_path, program) as authority:
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_run(authority, {}, run_id='run-1', workspace=tmp_path)
        snapshot = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
        assert len(snapshot.pending_starts) == 1
        assert snapshot.terminal is None
    assert len(processes) == 1 and processes[0].poll() is not None


@pytest.mark.parametrize('unreached', [False, True])
def test_resume_recovers_only_reached_named_siblings(tmp_path, monkeypatch, unreached):
    for name in ('draft', 'checks'):
        (tmp_path / name).mkdir()
    (tmp_path / 'probe.py').write_text('pass\n')
    command = '(command-result fetch :argv ("python" "probe.py") :returns String)'
    program = _program(tmp_path, f'''(if true (parallel
        ((draft :workspace "draft" (parallel ((child {command})) child))
         (checks :workspace "checks" {command})) (string/concat draft checks)) {command})''')
    release = Event()
    started = []

    def cut_after_both_started(row):
        if row['record'] == 'started':
            started.append(row['identity'])
            if len(started) == 2:
                release.set()
                raise KeyboardInterrupt

    def launch(node, argv, *, attempt_files, launch_cwd, **kwargs):
        assert release.wait(5)
        attempt_files.write_atomic('result.json', ('"' + launch_cwd.name + '"').encode())
        return str(attempt_files.workspace / 'result.json')

    monkeypatch.setattr(effect_execution, 'launch_command', launch)
    with _publish(tmp_path, program) as authority:
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_run(replace(authority, observer=cut_after_both_started), {},
                run_id='run-1', workspace=tmp_path)
        sites = site_classes(program)
        cut = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert set(cut.pending_starts) == set(started) and len(started) == 2
        if unreached:
            unrelated, = sites.keys() - cut.pending_starts.keys()
            row = dict(cut.pending_starts[started[0]].data, identity=unrelated,
                result_path=attempt_result_path(unrelated, 1))
            append_record(authority.memo_path, row, run_files=authority.run_files)
            before = authority.run_files.read('memo.jsonl')
            assert runtime.execute_pure_resume(authority, {}, run_id='run-1', workspace=tmp_path) == (2, None)
            assert authority.run_files.read('memo.jsonl') == before
            return
        assert runtime.execute_pure_resume(authority, {}, run_id='run-1', workspace=tmp_path) == (0, 'draftchecks')
        resumed = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert {commit.data['attempt'] for commit in resumed.active_commits.values()} == {2}


def test_named_and_observed_groups_in_one_program(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer import setup_case
    from tests.test_workflow_lisp_observer import SHORT, source

    observed = SHORT.replace(':max 4', ':max 1')
    text = source(observed).replace(
        '(record Observed :value observed.value :reviews observed.reviews)',
        '''(parallel ((work (writer (write-guide))) (saved observed.value))
               (record Observed :value (string/concat saved work) :reviews observed.reviews))''')
    program = setup_case(tmp_path, monkeypatch, early=True, text=text)
    assert len(list(observer.launch_notices(program))) == 2
    result, failures, threads, snapshot = _run(tmp_path, monkeypatch, program, _Adapter(3))
    assert result == (0, {'value': 'saveddone', 'reviews': ['defer']}), failures
    assert len(snapshot.observer_opens) == len(snapshot.live.bindings) == 1
    assert threads == {get_ident()}
    run = tmp_path / '.state' / 'runs' / 'run-1'
    assert load_evaluated_view(run)['status'] == 'completed'


def test_pending_legacy_watch_resumes_before_a_named_group(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer import setup_case
    from tests.test_workflow_lisp_observer import SHORT, source

    text = source(SHORT.replace(':max 4', ':max 1')).replace(
        '(record Observed :value observed.value :reviews observed.reviews)',
        '(parallel ((saved observed.value)) (record Observed :value saved :reviews observed.reviews))')
    program = setup_case(tmp_path, monkeypatch, early=True, text=text)

    def cut(row):
        if row['record'] == 'started' and ' / watch[' in row['identity']:
            raise KeyboardInterrupt

    def timed_out(_signal, _frame):
        pytest.fail('watch resume stalled')

    with _publish(tmp_path, program) as authority:
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_run(replace(authority, observer=cut), {}, run_id='run-1', workspace=tmp_path)
        before = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
        pending, = before.pending_starts.values()
        assert not authority.run_files.exists(pending.data['result_path'].rsplit('/', 1)[0])
        previous = signal.signal(signal.SIGALRM, timed_out)
        try:
            signal.setitimer(signal.ITIMER_REAL, 5)
            status, value = runtime.execute_pure_resume(authority, {}, run_id='run-1', workspace=tmp_path)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    assert (status, value) == (0, {'value': 'saved', 'reviews': ['defer']})


@pytest.mark.parametrize('limit', [1, 2])
def test_managed_map_recovers_pending_siblings(tmp_path, monkeypatch, limit):
    release = Event()
    calls = []

    def wait_for_cut(_item):
        assert release.wait(5)

    program, launches = _managed_command_map(tmp_path, monkeypatch, limit, wait_for_cut)

    def cut(row):
        if row['record'] == 'started':
            calls.append(row)
            if len(calls) == limit:
                release.set()
                raise KeyboardInterrupt

    with _publish(tmp_path, program) as authority:
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_run(replace(authority, observer=cut), {}, run_id='run-1', workspace=tmp_path)
        launches.clear()
        snapshot = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
        assert len(snapshot.pending_starts) == limit
        assert runtime.execute_pure_resume(authority, {}, run_id='run-1', workspace=tmp_path) == (0, 'done')
        assert set(launches) == {'a', 'b', 'c'}


def test_managed_map_preserves_pending_work_across_earlier_item_retry(tmp_path, monkeypatch):
    failed = False

    def fail_once(item):
        nonlocal failed
        if item == 'a' and not failed:
            failed = True
            raise CommandPerformerError('command_exit_nonzero', 'first item failed before the next item started')

    program, launches = _managed_command_map(tmp_path, monkeypatch, 1, fail_once)

    def interrupt_at(index, attempt):
        def cut(row):
            if row['record'] == 'started' and row['attempt'] == attempt and f'dir[{index}]' in row['identity']:
                raise KeyboardInterrupt
        return cut

    with _publish(tmp_path, program) as authority:
        kwargs = dict(run_id='run-1', workspace=tmp_path)
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_run(replace(authority, observer=interrupt_at(1, 1)), {}, **kwargs)
        with pytest.raises(KeyboardInterrupt):
            runtime.execute_pure_resume(replace(authority, observer=interrupt_at(0, 2)), {}, **kwargs)
        cut = read_memo(authority.memo_path, site_classes(program), run_files=authority.run_files)
        pending = sorted(cut.pending_starts.values(), key=lambda row: row.offset)
        assert [row.data['attempt'] for row in pending] == [1, 2]
        assert runtime.execute_pure_resume(authority, {}, **kwargs) == (0, 'done')
        assert launches == ['a', 'a', 'b', 'c']


@pytest.mark.parametrize('missing_during_first', [False, True])
def test_managed_map_recovers_first_attempts_after_a_preflight_fault(tmp_path, monkeypatch, missing_during_first):
    program, launches = _managed_command_map(tmp_path, monkeypatch, 1, lambda _: None)
    register = parallel.ParallelCoordinator._register
    original, parked = tmp_path / 'a', tmp_path / 'parked'

    def workspace_disappears_after_registration(coordinator, items):
        tokens = register(coordinator, items)
        if items[0].node.get('k') == 'par-map':
            original.rename(parked)
        return tokens

    def interrupt_at(index):
        def cut(row):
            if row['record'] == 'started' and f'dir[{index}]' in row['identity']:
                raise KeyboardInterrupt
        return cut

    def cut_run(run, authority, index, missing):
        with monkeypatch.context() as patch:
            if missing:
                patch.setattr(parallel.ParallelCoordinator, '_register', workspace_disappears_after_registration)
            try:
                with pytest.raises(KeyboardInterrupt):
                    run(replace(authority, observer=interrupt_at(index)), {}, run_id='run-1', workspace=tmp_path)
            finally:
                if parked.exists():
                    parked.rename(original)

    kwargs = dict(run_id='run-1', workspace=tmp_path)
    before_index = int(missing_during_first)
    with _publish(tmp_path, program) as authority:
        cut_run(runtime.execute_pure_run, authority, before_index, missing_during_first)
        sites = site_classes(program)
        before = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        first, = before.entries
        assert first.data['record'] == 'started' and f'dir[{before_index}]' in first.data['identity']
        cut_run(runtime.execute_pure_resume, authority, 1 - before_index, not missing_during_first)
        cut = read_memo(authority.memo_path, sites, run_files=authority.run_files)
        assert [row.data['record'] for row in cut.entries] == ['started', 'started']
        assert ['dir[1]' in row.data['identity'] for row in cut.entries] == [missing_during_first, not missing_during_first]
        assert [row.data['attempt'] for row in cut.entries] == [1, 1]
        assert launches == []
        assert runtime.execute_pure_resume(authority, {}, **kwargs) == (0, 'done')
        assert launches == ['a', 'b', 'c']


def _managed_command_map(tmp_path, monkeypatch, limit, before_launch):
    (tmp_path / 'probe.py').write_text('pass\n')
    for item in 'abc':
        (tmp_path / item).mkdir()
    program = _program(tmp_path, f'''(parallel ((group
        (list/map-effect ((dir (list "a" "b" "c"))) :max 3 :parallel {limit} :workspace dir
          (command-result fetch :argv ("python" "probe.py") :returns String)))) "done")''')

    launches = []

    def launch(node, argv, *, attempt_files, launch_cwd, **kwargs):
        launches.append(launch_cwd.name)
        before_launch(launch_cwd.name)
        attempt_files.write_atomic('result.json', b'"completed"')
        return str(attempt_files.workspace / 'result.json')

    monkeypatch.setattr(effect_execution, 'launch_command', launch)
    return program, launches


def test_managed_keyed_receipts_share_the_writer(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import effect_inputs
    from tests.test_workflow_evaluated_agent_turn_recovery import _private_text_turns

    install_agent_shims(tmp_path / 'bin', monkeypatch, codex_home=tmp_path / 'codex-home',
        claude_home=tmp_path / 'claude-home', plan={'codex': [{'text': 'one'}, {'text': 'two'}]})
    program = _program(tmp_path, '''(let* ((a (agent provider :model "gpt-6-luna" :effort "low")))
        (with-lead a (let* ((text1 (a (job))) (text2 (a (job)))) text2)))''')
    monkeypatch.setattr(agent_turns, 'resolve_turn_input', agent_turns.resolve_turn_input)
    monkeypatch.setattr(effect_inputs, 'resolve_turn_input', effect_inputs.resolve_turn_input)
    _private_text_turns()

    def perform(attempt, channel):
        result = effect_execution.perform_external(attempt)
        turn, _text = result.agent_turn
        channel.register(1, turn.position.turn_id)
        return result

    adapter = _Adapter(2)
    adapter.perform = perform
    receipt_threads = set()
    write_receipt = agent_turns.write_receipt

    def observe_receipt(*args, **kwargs):
        receipt_threads.add(get_ident())
        return write_receipt(*args, **kwargs)

    monkeypatch.setattr(agent_turns, 'write_receipt', observe_receipt)
    result, failures, threads, snapshot = _run(tmp_path, monkeypatch, program, adapter)
    assert result == (0, 'two'), failures
    assert threads == receipt_threads == {get_ident()}
    proofs = [commit.data['proof'] for commit in snapshot.active_commits.values()
              if commit.data['effect_class'] == 'agent_turn']
    assert len({proof['request_key'] for proof in proofs}) == 2
    assert proofs[1]['position_before'] == proofs[0]['position']
