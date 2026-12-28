"""Internal evaluator proof: the source commits while its continuing reviewer is blocked."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import threading
import time
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated import observer, parallel, runtime
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import read_memo
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.source_edits import replace_exact
from tests.test_workflow_evaluated_command_lifecycle import _publish as _publish_lifecycle
from tests.test_workflow_lisp_observer import source, SHORT
from tests.workflow_lisp_closed_program_helpers import build


PROBE = r'''
import json, os, sys, time
from pathlib import Path

def wait_file(name):
    deadline = time.monotonic() + 8
    while not Path(name).exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert Path(name).exists(), name

if "--output-last-message" not in sys.argv:
    sys.stdin.buffer.read()
    def emit(text):
        print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}), flush=True)
    print(json.dumps({"type": "thread.started", "thread_id": "writer"}), flush=True)
    emit("a")
    if not Path("early").exists():
        wait_file("review-started")
        emit("b")
        if Path("reverse").exists():
            wait_file("source-release")
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(42 if Path("source-fail").exists() else "saved"))
    print(json.dumps({"type": "turn.completed"}), flush=True)
    sys.exit(0)
if "resume" not in sys.argv:
    Path("review-started").touch()
    if not Path("early").exists() and not Path("reverse").exists():
        wait_file("review-release")
'''


def _publish(root, program, *, inputs=None, run_id=None):
    return _publish_lifecycle(root, program, inputs=inputs,
        run_id=run_id if run_id is not None else f'observer-{uuid4().hex}')


def setup_case(tmp_path, monkeypatch, *, maximum=4, early=False, provider="codex", text=None):
    install_agent_shims(tmp_path / 'bin', monkeypatch, codex_home=tmp_path / 'codex',
        claude_home=tmp_path / 'claude', plan={'codex': [{'result': 'defer'}, {'result': 'finding'}]})
    shim = tmp_path / 'bin' / 'codex'
    header, body = shim.read_text().split('\n', 1)
    shim.write_text(header + '\n' + PROBE + body)
    if early:
        (tmp_path / 'early').touch()
    monkeypatch.setattr(observer, 'ENABLED', True)
    return build(tmp_path, text or source(SHORT.replace(':max 4', f':max {maximum}')),
        providers={'provider': provider, 'writer': 'codex'})


def wait_path(path):
    deadline = time.monotonic() + 5
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(.01)
    assert path.exists(), path


def test_writer_finishes_during_review(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch)
    ticking_clock(monkeypatch)
    committed = threading.Event()
    append = runtime.append_record
    def observe_commit(path, row, **kwargs):
        result = append(path, row, **kwargs)
        if row.get('record') == 'committed' and row.get('effect_class') == 'provider':
            committed.set()
        return result
    monkeypatch.setattr(runtime, 'append_record', observe_commit)
    visits = []
    freeze = parallel.ParallelCoordinator.observer_freeze
    def record_visit(self, state, visit):
        visits.append(visit)
        freeze(self, state, visit)
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_freeze', record_visit)
    with _publish(tmp_path, program) as authority, ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runtime.execute_pure_run, authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        try:
            wait_path(tmp_path / 'review-started')
            assert committed.wait(5)
            assert not (tmp_path / 'review-release').exists()
            (tmp_path / 'review-release').touch()
            assert run.result(timeout=5) == (0, {'value': 'saved', 'reviews': ['defer', 'finding']})
        finally:
            (tmp_path / 'review-release').touch()
            (tmp_path / 'review-started').touch()
        evidence = [json.loads(visit.evidence) for visit in visits]
        assert [[event['text'] for event in visit['events'] if event['kind'] == 'progress'] for visit in evidence] == [['a'], ['b']]
        assert [visit['final'] for visit in evidence] == [False, True]
        assert evidence[1]['result'] == 'saved'
        requests = shim_requests(tmp_path)
        assert len(requests) == 2 and requests[0]['session'] == requests[1]['session']
        memo = read_memo(authority.memo_path, site_classes(program))
        turns = [row.data for row in memo.active_commits.values() if row.data['effect_class'] == 'agent_turn']
        assert turns[0]['identity'] in turns[1]['depends_on']
        for row, visit in zip(turns, visits):
            prompt = (authority.run_root / Path(row['result_path']).parent / 'prompt.txt').read_bytes()
            assert visit.evidence in prompt
            assert row['input_parts']['prompt'] == 'sha256:' + sha256(prompt).hexdigest()
            assert row['input_parts']['observation'] == 'sha256:' + sha256(visit.evidence).hexdigest()


@pytest.mark.parametrize('maximum', [1, 4])
def test_early_finish_has_one_final_visit(tmp_path, monkeypatch, maximum):
    program = setup_case(tmp_path, monkeypatch, maximum=maximum, early=True)
    visits = []
    freeze = parallel.ParallelCoordinator.observer_freeze
    def record_visit(self, state, visit):
        visits.append(visit)
        freeze(self, state, visit)
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_freeze', record_visit)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (
            0, {'value': 'saved', 'reviews': ['defer']})
    assert len(visits) == 1 and visits[0].final


def test_public_guard_precedes_agent_allocation(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True)
    monkeypatch.setattr(observer, 'ENABLED', False)
    errors = []
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        assert not read_memo(authority.memo_path, site_classes(program)).entries
    assert errors[0].code == 'observer_runtime_unavailable'
    assert not shim_requests(tmp_path)


def test_visit_priority_idle_ticks_capacity_and_overflow():
    state = observer.ObserverState(2, object(), object())
    assert observer.next_visit(state, tick=True) is None
    for n in range(100):
        state.ingest('source', 1, 'progress', str(n) + '🍌' * 500)
    visit = state.freeze(False)
    assert len(visit.evidence) <= observer.EVIDENCE_LIMIT
    payload = json.loads(visit.evidence)
    assert payload['omitted'] > 0 and payload['events'][-1]['text'].startswith('99')
    assert observer.next_visit(state, tick=True) is None
    state.commit(visit)
    assert observer.next_visit(state, tick=True) is None  # last visit reserved
    from orchestrator.workflow.evaluated.values import coerce_evaluated_value
    state.result = coerce_evaluated_value('x' * observer.EVIDENCE_LIMIT, {'kind': 'primitive', 'name': 'String'})
    state.source_done = True
    assert observer.next_visit(state, tick=True) == 'final'  # completion wins a simultaneous tick
    final = state.freeze(True)
    assert json.loads(final.evidence)['result_omitted']
    state.commit(final)
    assert observer.next_visit(state, tick=True) is None


def ticking_clock(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(parallel, 'monotonic', lambda: clock[0])
    progress = parallel.ParallelCoordinator._progress
    def tick(self, *args):
        progress(self, *args)
        if args[-1] == 'a':
            clock[0] = 301
    monkeypatch.setattr(parallel.ParallelCoordinator, '_progress', tick)


def test_reviewer_finishes_first_and_pure_join_retains_barrier(tmp_path, monkeypatch):
    text = source(SHORT).replace('(record Observed :value observed.value :reviews observed.reviews)',
        '(record Observed :value "constant" :reviews (list))')
    program = setup_case(tmp_path, monkeypatch, text=text)
    (tmp_path / 'reverse').touch()
    ticking_clock(monkeypatch)
    dependencies = []
    group = parallel.ParallelCoordinator.parallel_group
    def capture_join(self, *args):
        result = group(self, *args)
        dependencies.append(result.dependencies)
        return result
    monkeypatch.setattr(parallel.ParallelCoordinator, 'parallel_group', capture_join)
    first_review = threading.Event()
    commit = parallel.ParallelCoordinator.observer_committed
    def committed(self, state, visit, result):
        commit(self, state, visit, result)
        if visit.ordinal == 1:
            first_review.set()
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_committed', committed)
    with _publish(tmp_path, program) as authority, ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runtime.execute_pure_run, authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        try:
            assert first_review.wait(5)
            assert not run.done()
            memo = read_memo(authority.memo_path, site_classes(program))
            assert not any(row.data.get('effect_class') == 'provider' for row in memo.active_commits.values())
            (tmp_path / 'source-release').touch()
            assert run.result(timeout=5) == (0, {'value': 'constant', 'reviews': []})
        finally:
            (tmp_path / 'source-release').touch()
            (tmp_path / 'review-started').touch()
        assert len(shim_requests(tmp_path)) == 2
        memo = read_memo(authority.memo_path, site_classes(program))
        assert set(memo.active_commits) <= dependencies[0]


@pytest.mark.parametrize('reason', ['capacity', 'unsupported'])
def test_preflight_refuses_before_writer_launch(tmp_path, monkeypatch, reason):
    program = setup_case(tmp_path, monkeypatch, early=True,
        provider='claude_unrestricted_workspace' if reason == 'unsupported' else 'codex')
    if reason == 'capacity':
        preflight = parallel.ParallelCoordinator.observer_preflight
        def limited(self, *args):
            self.context['provider_capacity'] = 1
            preflight(self, *args)
        monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_preflight', limited)
    errors = []
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        memo = read_memo(authority.memo_path, site_classes(program))
        assert not any(row.data.get('effect_class') == 'provider' for row in memo.entries)
    assert errors[0].code == ('observer_capacity_insufficient' if reason == 'capacity' else 'observer_reviewer_unsupported')
    assert not shim_requests(tmp_path)


def test_spend_stop_preserves_source_and_skips_final(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import agent_turns
    from orchestrator.workflow.evaluated.spend_cap import SpendCapRefusal
    program = setup_case(tmp_path, monkeypatch, early=True)
    def stop(*args, **kwargs):
        raise SpendCapRefusal('spend_cap_reached', 'test cap', spent_usd=1, cap_usd=1)
    monkeypatch.setattr(agent_turns, 'check_spend_cap', stop)
    errors = []
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        memo = read_memo(authority.memo_path, site_classes(program))
        assert [row.data['value'] for row in memo.active_commits.values() if row.data['effect_class'] == 'provider'] == ['saved']
        assert not memo.pending_starts
        assert memo.terminal is None
    assert errors[0].code == 'spend_cap_reached'
    assert not shim_requests(tmp_path)


@pytest.mark.parametrize('failure', [OSError, KeyboardInterrupt])
def test_owner_failure_drains_waiting_worker(tmp_path, monkeypatch, failure):
    program = setup_case(tmp_path, monkeypatch)
    ticking_clock(monkeypatch)
    def fail(self, state, visit):
        (tmp_path / 'review-started').touch()
        raise failure('hook failure')
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_freeze', fail)
    with _publish(tmp_path, program) as authority, ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runtime.execute_pure_run, authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        try:
            if failure is KeyboardInterrupt:
                with pytest.raises(KeyboardInterrupt):
                    run.result(timeout=5)
            else:
                assert run.result(timeout=5) == (1, None)
        finally:
            (tmp_path / 'review-started').touch()
            (tmp_path / 'review-release').touch()


def test_observer_default_timeout_and_override(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True)
    inputs = []
    save_input = parallel.ParallelCoordinator.observer_input
    def record_input(self, state, visit, identity, resolved, parts):
        inputs.append(resolved.provider.policy)
        save_input(self, state, visit, identity, resolved, parts)
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_input', record_input)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)[0] == 0
    assert inputs[0]['timeout_sec'] == observer.DEFAULT_TIMEOUT_SEC
    from orchestrator.workflow.evaluated.providers import ResolvedProviderInput
    resolved, parts = observer.bounded_input(ResolvedProviderInput('', {'timeout_sec': 7}, {} , []), {}, 600)
    assert resolved.policy['timeout_sec'] == 7


@pytest.mark.parametrize('failed', ['source', 'reviewer'])
def test_branch_failure_preserves_source_outcome_and_skips_join(tmp_path, monkeypatch, failed):
    program = setup_case(tmp_path, monkeypatch, early=True)
    if failed == 'source':
        (tmp_path / 'source-fail').touch()
    else:
        monkeypatch.setenv('AGENT_SHIM_PLAN', json.dumps({'codex': [{'mode': 'invalid-result'}]}))
    errors = []
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        memo = read_memo(authority.memo_path, site_classes(program))
        values = [row.data['value'] for row in memo.active_commits.values() if row.data['effect_class'] == 'provider']
        assert values == ([] if failed == 'source' else ['saved'])
        assert memo.terminal.data['outcome'] == 'failed'
    assert errors
    assert len(shim_requests(tmp_path)) == (0 if failed == 'source' else 1)



def test_completion_only_observer_uses_one_slot(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True, maximum=1)
    preflight = parallel.ParallelCoordinator.observer_preflight
    def limited(self, *args):
        self.context['provider_capacity'] = 1
        preflight(self, *args)
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_preflight', limited)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (
            0, {'value': 'saved', 'reviews': ['defer']})


@pytest.mark.parametrize('mode', ['nonzero', 'timeout'])
def test_unresolved_interim_review_preserves_pending_turn_and_writer_commit(tmp_path, monkeypatch, mode):
    program = setup_case(tmp_path, monkeypatch)
    (tmp_path / 'reverse').touch()  # Hold the writer after its second progress event.
    ticking_clock(monkeypatch)
    if mode == 'nonzero':
        monkeypatch.setenv('AGENT_SHIM_PLAN', json.dumps({'codex': [{'mode': 'nonzero'}]}))
    else:
        # A real launched stand-in remains alive until the reviewer attempt deadline.
        shim = tmp_path / 'bin' / 'codex'
        header, body = shim.read_text().split('\n', 1)
        shim.write_text(header + '\n' + body.replace(
            'emit({"type": "thread.started", "thread_id": session})',
            'emit({"type": "thread.started", "thread_id": session})\ntime.sleep(8)', 1))
        # Use an authored deadline so the normal timeout/receipt path remains active.
        from tests.test_workflow_lisp_observer import LONG
        text = source(replace_exact(LONG, '(monitor (consistency-check) :context ctx)',
            '(provider-result monitor :prompt (consistency-check) :context ctx :timeout-sec 1)'))
        program = build(tmp_path, text, providers={'provider': 'codex', 'writer': 'codex'})
    from orchestrator.workflow.evaluated import agent_turns
    provider_errors = []
    classify = agent_turns._unresolved_or_failed
    def observed_error(attempt, exc):
        provider_errors.append((exc.code, exc.exit_info))
        return classify(attempt, exc)
    monkeypatch.setattr(agent_turns, '_unresolved_or_failed', observed_error)
    failed = threading.Event()
    completed = parallel.ParallelCoordinator._observer_completed
    def observe_failure(self, state, *args):
        result = completed(self, state, *args)
        if state.review_error is not None:
            failed.set()
        return result
    monkeypatch.setattr(parallel.ParallelCoordinator, '_observer_completed', observe_failure)
    errors = []
    with _publish(tmp_path, program) as authority, ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runtime.execute_pure_run, authority, {}, run_id=authority.header['run_id'], workspace=tmp_path,
            on_error=errors.append)
        try:
            assert failed.wait(5), 'reviewer did not reach its unresolved branch outcome'
            assert not run.done()
            memo = read_memo(authority.memo_path, site_classes(program))
            assert len(memo.pending_starts) == 2  # Reviewer recovery and the still-running writer.
            assert not any(row.data['effect_class'] == 'provider' for row in memo.active_commits.values())
            (tmp_path / 'source-release').touch()
            assert run.result(timeout=5) == (1, None)
        finally:
            (tmp_path / 'source-release').touch()
            (tmp_path / 'review-release').touch()
            (tmp_path / 'review-started').touch()
        memo = read_memo(authority.memo_path, site_classes(program))
        assert [row.data['value'] for row in memo.active_commits.values() if row.data['effect_class'] == 'provider'] == ['saved']
        assert len(memo.pending_starts) == 1
        pending, = memo.pending_starts.values()
        assert site_classes(program)[pending.data['identity'].replace('watch[0]', 'watch[*]')] == 'agent_turn'
        assert memo.terminal is None
    assert errors[0].code == 'agent_turn_unresolved'
    assert len(provider_errors) == 1
    code, exit_info = provider_errors[0]
    if mode == 'timeout':
        assert exit_info['exit_code'] == 124
        assert exit_info['error']['context']['timeout_sec'] == 1
    else:
        assert code == 'provider_exit_nonzero'
        assert exit_info['exit_code'] == 9


def test_oversized_event_preserves_earlier_fitting_evidence():
    state = observer.ObserverState(2, object(), object())
    state.ingest('source', 1, 'progress', 'small')
    state.ingest('source', 1, 'progress', 'x' * observer.EVIDENCE_LIMIT)
    visit = json.loads(state.freeze(False).evidence)
    assert [event['text'] for event in visit['events']] == ['small']
    assert visit['cursor'] == 2
    assert visit['omitted'] == 1


@pytest.mark.parametrize('after_visit', [False, True])
def test_started_boundary_does_not_spend_idle_visits(after_visit):
    state = observer.ObserverState(4, object(), object())
    if after_visit:
        state.ingest('earlier', 1, 'progress', 'delivered')
        state.commit(state.freeze(False))
    state.started('source', 1)
    for _ in range(5):
        assert observer.next_visit(state, tick=True) is None
    assert state.visits == int(after_visit)
    assert state.events[-1]['kind'] == 'started'
    state.progress('source', 1, 'progress', 'changed')
    assert observer.next_visit(state, tick=True) == 'interim'
    visit = state.freeze(False)
    assert [event['kind'] for event in json.loads(visit.evidence)['events']] == ['started', 'progress']
    state.commit(visit)
    state.started('next-source', 1)
    assert observer.next_visit(state, tick=True) is None
    from orchestrator.workflow.evaluated.values import coerce_evaluated_value
    state.result = coerce_evaluated_value('done', {'kind': 'primitive', 'name': 'String'})
    state.source_done = True
    assert observer.next_visit(state, tick=True) == 'final'


@pytest.mark.parametrize('kind,text', [
    ('progress', 'changed'), ('tool', 'command_execution'),
    ('committed', ''), ('failed', 'provider_exit_nonzero'),
    ('progress', 'x' * observer.EVIDENCE_LIMIT),
], ids=['progress', 'tool', 'commit', 'failure', 'omitted-progress'])
def test_meaningful_changes_and_omissions_still_enable_visits(kind, text):
    state = observer.ObserverState(3, object(), object())
    state.started('source', 1)
    state.ingest('source', 1, kind, text)
    assert observer.next_visit(state, tick=True) == 'interim'
    evidence = json.loads(state.freeze(False).evidence)
    assert evidence['cursor'] == 2
    assert evidence['omitted'] == (1 if len(text) > observer.EVIDENCE_LIMIT // 2 else 0)


def test_retry_boundary_is_a_meaningful_change():
    state = observer.ObserverState(3, object(), object())
    state.started('source', 1)
    assert observer.next_visit(state, tick=True) is None
    state.started('source', 2)
    assert observer.next_visit(state, tick=True) == 'interim'
    assert [event['kind'] for event in state.events] == ['started', 'superseded', 'started']
