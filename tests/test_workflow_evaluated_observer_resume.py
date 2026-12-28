"""Observer inputs survive ordinary journal and native-session interruption cuts."""
import json
import threading

import pytest

from orchestrator.workflow.evaluated import agent_turns, attempts, memo_reducer, observer, parallel, runtime
from orchestrator.workflow.evaluated.machine import site_classes
from orchestrator.workflow.evaluated.memo import MemoError, read_memo, reduce_memo, _encode_record, invalidate_suffix
from orchestrator.workflow.evaluated.replay import discover_prefix
from tests.agent_session_shims import shim_requests
from tests.test_workflow_evaluated_observer import _publish, setup_case, ticking_clock
from tests.test_workflow_lisp_observer import source, SHORT


class Cut(BaseException):
    pass


def snapshot(authority):
    return read_memo(authority.memo_path, site_classes(authority.program))


def resume(authority, root):
    errors = []
    result = runtime.execute_pure_resume(authority, {}, run_id=authority.header['run_id'], workspace=root, on_error=errors.append)
    assert result[0] == 0, [(getattr(exc, 'code', ''), str(exc)) for exc in errors]
    return result


@pytest.mark.parametrize('kind, after', [
    ('observer_open', False), ('observer_open', True),
    ('observer_closed', False), ('observer_closed', True),
    ('observer_frozen', False), ('observer_frozen', True),
    ('observer_input', False), ('observer_input', True),
    ('started', True), ('committed', True), ('settled', True),
    ('source_committed', True),
])
def test_resume_observer_at_cut(tmp_path, monkeypatch, kind, after):
    program = setup_case(tmp_path, monkeypatch, early=True)
    append = runtime.append_record
    stopped = []
    def stop(path, row, **kwargs):
        wanted = row['record'] == kind
        if kind in {'started', 'committed', 'settled'}:
            wanted = wanted and 'watch[' in row.get('identity', '')
        if kind == 'source_committed':
            wanted = row['record'] == 'committed' and row.get('effect_class') == 'provider'
        hit = wanted and not stopped
        if hit:
            stopped.append(row)
            if not after:
                raise Cut()
        result = append(path, row, **kwargs)
        if hit:
            raise Cut()
        return result
    workers_before = set(threading.enumerate())
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            for module in (runtime, attempts, agent_turns):
                patch.setattr(module, 'append_record', stop)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        assert stopped
        assert not [thread for thread in threading.enumerate() if thread not in workers_before
            and thread.name.startswith('ThreadPoolExecutor-')]
        prior = snapshot(authority)
        requests = len(shim_requests(tmp_path))
        assert resume(authority, tmp_path) == (0, {'value': 'saved', 'reviews': ['defer']})
        complete = snapshot(authority)
        frozen = [entry.data for entry in complete.entries if entry.data['record'] == 'observer_frozen']
        assert len(frozen) == 1 and frozen[0]['ordinal'] == 1 and frozen[0]['final']
        if kind == 'source_committed' or kind == 'observer_closed' and not after:
            assert json.loads(frozen[0]['evidence'])['recovery_gap']
        if kind in {'committed', 'settled'}:
            assert len(shim_requests(tmp_path)) == requests == 1
        for row in prior.entries:
            if row.data['record'] == 'observer_frozen':
                assert row.data == frozen[0]
        raw = complete.raw
        assert resume(authority, tmp_path)[0] == 0
        assert snapshot(authority).raw == raw
        assert len(shim_requests(tmp_path)) == 1


def test_native_append_recovered_without_second_delivery(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True)
    write = agent_turns.write_receipt
    def stop(files, receipt):
        write(files, receipt)
        if receipt.completion == 'completed' and receipt.result_digest is None:
            raise Cut()
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            patch.setattr(agent_turns, 'write_receipt', stop)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        pending, = snapshot(authority).pending_starts.values()
        assert len(shim_requests(tmp_path)) == 1
        assert resume(authority, tmp_path)[1]['reviews'] == ['defer']
        commit = snapshot(authority).active_commits[pending.data['identity']]
        assert commit.data['attempt'] == pending.data['attempt'] == 1
        assert len(shim_requests(tmp_path)) == 1


def test_interim_pending_at_source_close_keeps_tail_and_session(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch)
    ticking_clock(monkeypatch)
    close = parallel.ParallelCoordinator.observer_close
    def cut(self, state, result):
        close(self, state, result)
        (tmp_path / 'review-release').touch()
        raise Cut()
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            patch.setattr(parallel.ParallelCoordinator, 'observer_close', cut)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        before = snapshot(authority)
        closed, = [entry.data for entry in before.entries if entry.data['record'] == 'observer_closed']
        assert [event['text'] for event in closed['events'] if event['kind'] == 'progress'] == ['a', 'b']
        assert resume(authority, tmp_path) == (0, {'value': 'saved', 'reviews': ['defer', 'finding']})
        visits = [entry.data for entry in snapshot(authority).entries if entry.data['record'] == 'observer_frozen']
        evidence = [json.loads(row['evidence']) for row in visits]
        assert [[event['text'] for event in row['events'] if event['kind'] == 'progress'] for row in evidence] == [['a'], ['b']]
        requests = shim_requests(tmp_path)
        assert len(requests) == 2 and requests[0]['session'] == requests[1]['session']


def test_writer_advances_reviewer_session(tmp_path, monkeypatch):
    from pathlib import Path
    from tests import test_workflow_evaluated_agent_consumer_smoke as consumer
    program = setup_case(tmp_path, monkeypatch)
    ticking_clock(monkeypatch)
    (tmp_path / 'review-release').touch()
    shim = tmp_path / 'bin' / 'codex'
    text = shim.read_text().replace('    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(',
        '    wait_file("review-session")\n    exec(Path("foreign.py").read_text())\n    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(', 1)
    shim.write_text(text)
    (tmp_path / 'foreign.py').write_text(
        f'import sys\nsys.path.insert(0, {str(Path(consumer.__file__).parents[1])!r})\n'
        'from tests.test_workflow_evaluated_agent_consumer_smoke import _foreign_append\n'
        '_foreign_append(Path.cwd(), Path("review-session").read_text(), "codex")\n')
    commit = parallel.ParallelCoordinator.observer_committed
    def release_writer(self, state, visit, result):
        commit(self, state, visit, result)
        turn, = [entry.data for entry in self._snapshot().active_commits.values()
            if entry.data['effect_class'] == 'agent_turn']
        (tmp_path / 'review-session').write_text(turn['proof']['locator'])
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_committed', release_writer)
    with _publish(tmp_path, program) as authority:
        errors = []
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        assert errors[0].code == 'agent_session_diverged'
        memo = snapshot(authority)
        assert [entry.data['value'] for entry in memo.active_commits.values()
            if entry.data['effect_class'] == 'provider'] == ['saved']
        assert len(shim_requests(tmp_path)) == 1
        assert not any('watch[1]' in identity for identity in memo.latest_starts)



def restrict_probe_to_source(root, program):
    from hashlib import sha256
    identity, = [identity for identity, kind in site_classes(program).items() if kind == 'provider']
    source_hash = sha256(identity.encode()).hexdigest()
    shim = root / 'bin' / 'codex'
    shim.write_text(shim.read_text().replace('if "--output-last-message" not in sys.argv:',
        f'if {source_hash!r} in os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]:', 1))


def test_existing_reviewer_session_continues_inside_group(tmp_path, monkeypatch):
    text = source(SHORT, '(defprompt prior (:fills) -> String "before")').replace('(observed ', '(previous (monitor (prior)))\n               (observed ', 1)
    program = setup_case(tmp_path, monkeypatch, early=True, text=text)
    restrict_probe_to_source(tmp_path, program)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (
            0, {'value': 'saved', 'reviews': ['finding']})
        turns = [entry.data for entry in snapshot(authority).active_commits.values()
            if entry.data['effect_class'] == 'agent_turn']
        assert turns[1]['proof']['predecessor'] == turns[0]['identity']
        assert turns[0]['identity'] in turns[1]['depends_on']
        assert resume(authority, tmp_path)[0] == 0
    requests = shim_requests(tmp_path)
    assert len(requests) == 2 and requests[0]['session'] == requests[1]['session']


def test_source_pending_reviewer_committed_discovers_both_branches(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch)
    ticking_clock(monkeypatch)
    (tmp_path / 'reverse').touch()
    commit = parallel.ParallelCoordinator.observer_committed
    def cut(self, state, visit, result):
        commit(self, state, visit, result)
        interrupted = Cut()
        self._stop(interrupted)
        (tmp_path / 'source-release').touch()
        raise interrupted
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            patch.setattr(parallel.ParallelCoordinator, 'observer_committed', cut)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        prior = snapshot(authority)
        assert len(prior.pending_starts) == 1
        prefix = discover_prefix(authority, prior)
        assert [item.node['class'] for item in prefix.frontiers] == ['provider']
        assert [item.node['class'] for item in prefix.commits] == ['agent', 'agent_turn']
        assert resume(authority, tmp_path) == (0, {'value': 'saved', 'reviews': ['defer', 'finding']})
        visits = [entry.data for entry in snapshot(authority).entries if entry.data['record'] == 'observer_frozen']
        assert json.loads(visits[-1]['evidence'])['recovery_gap']
        assert len(shim_requests(tmp_path)) == 2


@pytest.mark.parametrize('change', ['cap', 'watch', 'digest', 'prompt', 'orphan', 'repeated_events'])
def test_observer_journal_refuses_forged_links_and_inputs(tmp_path, monkeypatch, change):
    program = setup_case(tmp_path, monkeypatch, early=True)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)[0] == 0
        rows = [json.loads(json.dumps(entry.data)) for entry in snapshot(authority).entries]
        opened = next(row for row in rows if row['record'] == 'observer_open')
        if change == 'cap':
            opened['maximum'] += 1
        elif change == 'watch':
            opened['watch_site'] = opened['source_sites'][0]
        elif change == 'digest':
            next(row for row in rows if row['record'] == 'observer_input')['input_digest'] = 'sha256:' + '0' * 64
        elif change == 'prompt':
            next(row for row in rows if row['record'] == 'observer_input')['prompt'] += 'tampered'
        elif change == 'orphan':
            rows.remove(opened)
        else:
            frozen = next(row for row in rows if row['record'] == 'observer_frozen')
            frozen['cursor'] += 1
        with pytest.raises(MemoError):
            forged = reduce_memo(b''.join(_encode_record(row) for row in rows), site_classes(program))
            discover_prefix(authority, forged)


def test_observer_incremental_fold_and_suffix_guards(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated.rebase import compute_plan
    from tests.workflow_lisp_closed_program_helpers import build
    program = setup_case(tmp_path, monkeypatch, early=True)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)[0] == 0
        complete = snapshot(authority)
        memo_reducer._LAST = None
        for entry in complete.entries:
            raw = complete.raw[:entry.end]
            assert reduce_memo(raw, site_classes(program)) == memo_reducer._Reducer(site_classes(program)).reduce(raw)
        source_commit, = [entry for entry in complete.active_commits.values() if entry.data['effect_class'] == 'provider']
        with pytest.raises(MemoError, match='invalidate_coordinator_committed'):
            invalidate_suffix(authority.memo_path, source_commit.data['identity'], site_classes(program),
                run_files=authority.run_files, checked_authority=authority)
        edited = source(SHORT).replace(':value observed.value', ':value "changed"')
        candidate = build(tmp_path, edited, providers={'provider': 'codex', 'writer': 'codex'})
        plan = compute_plan(authority, candidate, {}, workspace=tmp_path, provider_io=None)
        assert plan.cut is None and not plan.cancelled
        removed = build(tmp_path, source('(record Observed :value "removed" :reviews (list))'),
            providers={'provider': 'codex', 'writer': 'codex'})
        with pytest.raises(ValueError, match='committed'):
            compute_plan(authority, removed, {}, workspace=tmp_path, provider_io=None)
        assert snapshot(authority).raw == complete.raw


def test_bootstrap_retry_reuses_frozen_visit_and_counts_budget_once(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True, maximum=1)
    monkeypatch.setenv('AGENT_SHIM_PLAN', json.dumps({'codex': [
        {'mode': 'interrupted', 'result': 'lost'}, {'result': 'recovered'}]}))
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (1, None)
        before = snapshot(authority)
        assert len(before.pending_starts) == 1
        assert resume(authority, tmp_path) == (0, {'value': 'saved', 'reviews': ['recovered']})
        after = snapshot(authority)
        visits = [entry.data for entry in after.entries if entry.data['record'] == 'observer_frozen']
        assert len(visits) == 1 and visits[0]['ordinal'] == 1
        turn, = [entry.data for entry in after.active_commits.values() if entry.data['effect_class'] == 'agent_turn']
        assert turn['attempt'] == 2
        starts = [entry.data for entry in after.entries if entry.data['record'] == 'started' and entry.data['identity'] == turn['identity']]
        assert starts[0]['input_parts']['observation'] == starts[1]['input_parts']['observation']
        assert starts[0]['result_path'] != starts[1]['result_path']
        assert len(shim_requests(tmp_path)) == 2


def test_uncertain_continuation_blocks_resume_and_preserves_source(tmp_path, monkeypatch):
    text = source(SHORT, '(defprompt prior (:fills) -> String "before")').replace('(observed ', '(previous (monitor (prior)))\n               (observed ', 1)
    program = setup_case(tmp_path, monkeypatch, early=True, text=text)
    restrict_probe_to_source(tmp_path, program)
    monkeypatch.setenv('AGENT_SHIM_PLAN', json.dumps({'codex': [
        {'result': 'prior'}, {'mode': 'interrupted', 'result': 'uncertain'}]}))
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (1, None)
        before = snapshot(authority)
        assert [entry.data['value'] for entry in before.active_commits.values()
            if entry.data['effect_class'] == 'provider'] == ['saved']
        assert len(before.pending_starts) == 1 and len(shim_requests(tmp_path)) == 2
        errors = []
        assert runtime.execute_pure_resume(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (2, None)
        assert errors[0].code == 'agent_turn_unresolved'
        assert snapshot(authority).raw == before.raw and len(shim_requests(tmp_path)) == 2


def test_invalidation_cannot_orphan_closed_source_without_started_review(tmp_path, monkeypatch):
    program = setup_case(tmp_path, monkeypatch, early=True)
    close = parallel.ParallelCoordinator.observer_close
    def stop(self, state, result):
        close(self, state, result)
        raise Cut()
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            patch.setattr(parallel.ParallelCoordinator, 'observer_close', stop)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        before = snapshot(authority)
        source_commit, = [entry for entry in before.active_commits.values() if entry.data['effect_class'] == 'provider']
        with pytest.raises(MemoError, match='observer'):
            invalidate_suffix(authority.memo_path, source_commit.data['identity'], site_classes(program),
                run_files=authority.run_files, checked_authority=authority)
        assert snapshot(authority).raw == before.raw


def test_internal_cli_observer_run_report_and_readonly_resume(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    import subprocess
    import sys
    from tests.test_workflow_evaluated_agent_turn_recovery import _FAKE_OBSERVATION
    setup_case(tmp_path, monkeypatch, early=True)
    (tmp_path / 'providers.json').write_text(json.dumps({'provider': 'codex', 'writer': 'codex'}))
    driver = (_FAKE_OBSERVATION + 'from orchestrator.workflow.evaluated import observer\nobserver.ENABLED = True\n'
        'from orchestrator.cli import main\nimport sys\nsys.exit(main())\n')
    def cli(*args):
        return subprocess.run([sys.executable, '-c', driver, *args], cwd=tmp_path, text=True, capture_output=True,
            env={**os.environ, 'PYTHONPATH': str(Path(__file__).parents[1])}, timeout=15)
    run = cli('run', '--no-chat', 'observer.orc', '--source-root', str(tmp_path),
        '--provider-externs-file', 'providers.json')
    assert run.returncode == 0, run.stderr
    run_root, = (tmp_path / '.orchestrate' / 'runs').iterdir()
    raw = (run_root / 'memo.jsonl').read_bytes()
    report = cli('report', '--run-id', run_root.name)
    assert report.returncode == 0, report.stderr
    continued = cli('resume', '--no-chat', run_root.name)
    assert continued.returncode == 0, continued.stderr
    assert (run_root / 'memo.jsonl').read_bytes() == raw
    assert len(shim_requests(tmp_path)) == 1
