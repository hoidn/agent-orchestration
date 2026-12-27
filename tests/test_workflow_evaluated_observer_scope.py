"""A single observer follows a direct sequence through failure and pure return."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import threading
import json

import pytest

from orchestrator.workflow.evaluated import observer, parallel, runtime
from orchestrator.workflow.evaluated.machine import _Machine, site_classes
from orchestrator.workflow.evaluated.memo import MemoError, read_memo, reduce_memo, _encode_record
from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
from tests.agent_session_shims import shim_requests
from tests.test_workflow_evaluated_observer import _publish, setup_case, ticking_clock
from tests.test_workflow_evaluated_observer_resume import Cut, resume
from tests.test_workflow_lisp_observer import source, SHORT
from tests.workflow_lisp_closed_program_helpers import build


SEQUENCE = '''(let* ((first (writer (write-guide)))
    (checked (command-result check :argv ("python" "check.py") :returns Int))
    (second (writer (write-guide)))) "scope complete")'''


def setup_scope(tmp_path, monkeypatch, *, maximum=1, unrelated=False):
    # Reuse the closed provider stand-ins, with immediate author completions.
    setup_case(tmp_path, monkeypatch, early=True)
    (tmp_path / 'check.py').write_text('''import json, os, sys
from pathlib import Path
marker = Path("checked")
prior = marker.exists() or len(sys.argv) > 1
marker.touch()
if not prior:
    sys.exit(7)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("1")
''')
    text = source(SHORT.replace('(writer (write-guide))', SEQUENCE).replace(':max 4', f':max {maximum}'))
    if unrelated:
        text = text.replace('(let* ((monitor', '(let* ((outside (command-result check :argv ("python" "check.py" "outside") :returns Int)) (monitor')
    return build(tmp_path, text, providers={'provider': 'codex', 'writer': 'codex'},
        boundaries={'check': ExternalToolBinding(name='check', stable_command=('python', 'check.py'), closure=('check.py',))})


def snap(authority):
    return read_memo(authority.memo_path, site_classes(authority.program))


def test_final_visit_follows_pure_return(tmp_path, monkeypatch):
    program = setup_scope(tmp_path, monkeypatch)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (1, None)
        before = snap(authority)
        assert not before.observer_closes and not before.observer_visits
        assert len(before.active_commits) == 2  # Agent and first author, no premature final.
        assert resume(authority, tmp_path) == (0, {'value': 'scope complete', 'reviews': ['defer']})
        after = snap(authority)
        close, = after.observer_closes.values()
        source_sites = next(iter(after.observer_opens.values())).data['source_sites']
        assert len(source_sites) == 3
        assert set(source_sites) <= set(close.data['depends_on'])
        command_site = next(site for site in source_sites if site_classes(program)[site] == 'command')
        command = [row.data for row in after.entries if row.data.get('identity') == command_site]
        assert [(row['record'], row['attempt']) for row in command] == [('started', 1), ('failed', 1), ('started', 2), ('committed', 2)]
        visit, = after.observer_visits.values()
        evidence = json.loads(visit.data['evidence'])
        assert evidence['final'] and evidence['result'] == 'scope complete'
        assert evidence['recovery_gap']
        assert any(event['kind'] == 'committed' for event in evidence['events'])
        assert len(shim_requests(tmp_path)) == 1
        raw = after.raw
        assert resume(authority, tmp_path)[0] == 0
        assert snap(authority).raw == raw
        assert len(shim_requests(tmp_path)) == 1


@pytest.mark.parametrize('boundary', ['pure-return', 'before-close', 'after-close'])
def test_scope_completion_cut_recovers_one_final(tmp_path, monkeypatch, boundary):
    program = setup_scope(tmp_path, monkeypatch)
    (tmp_path / 'checked').touch()
    append = runtime.append_record
    close = parallel.ParallelCoordinator.observer_close
    stopped = []
    def cut_close(self, state, result):
        if boundary == 'before-close':
            stopped.append(result)
            raise Cut()
        close(self, state, result)
        stopped.append(result)
        raise Cut()
    def cut_effect(path, row, **kwargs):
        result = append(path, row, **kwargs)
        if row['record'] == 'committed' and row.get('effect_class') == 'provider' and not stopped:
            providers = [entry for entry in snap(authority).active_commits.values() if entry.data['effect_class'] == 'provider']
            if len(providers) == 2:
                stopped.append(row)
                raise Cut()
        return result
    with _publish(tmp_path, program) as authority:
        with monkeypatch.context() as patch:
            if boundary == 'pure-return':
                patch.setattr(runtime, 'append_record', cut_effect)
            else:
                patch.setattr(parallel.ParallelCoordinator, 'observer_close', cut_close)
            with pytest.raises(Cut):
                runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        assert stopped and not snap(authority).observer_visits
        if boundary == 'after-close':
            assert next(iter(snap(authority).observer_closes.values())).data['value'] == 'scope complete'
        else:
            assert not snap(authority).observer_closes
        assert resume(authority, tmp_path) == (0, {'value': 'scope complete', 'reviews': ['defer']})
        visits = list(snap(authority).observer_visits.values())
        assert len(visits) == 1 and visits[0].data['final']
        assert len(shim_requests(tmp_path)) == 1


def test_stale_progress_is_tagged():
    state = observer.ObserverState(2, object(), object())
    state.started('author', 1)
    state.started('author', 2)
    state.progress('author', 1, 'progress', 'late')
    state.progress('author', 2, 'progress', 'current')
    assert [(row['attempt'], row['kind']) for row in state.events] == [
        (1, 'started'), (1, 'superseded'), (2, 'started'), (1, 'stale-progress'), (2, 'progress')]


def test_unrelated_activation_has_no_source_authority(tmp_path, monkeypatch):
    program = setup_scope(tmp_path, monkeypatch, unrelated=True)
    opened = parallel.ParallelCoordinator.observer_open
    checked = []
    def check_owner(self, state, *args):
        opened(self, state, *args)
        outside = next((site, node) for site, node in self.checked_sites.items()
            if node.get('class') == 'command' and site not in state.source_sites)
        with pytest.raises(MemoError, match='registered parallel item'):
            self._owned_identity(state.source_token, outside[1], outside[0])
        with pytest.raises(MemoError, match='observed source'):
            self._progress(state.source_token, outside[0], 1, 'progress', 'foreign')
        checked.append(outside[0])
    monkeypatch.setattr(parallel.ParallelCoordinator, 'observer_open', check_owner)
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)[0] == 0
        close, = snap(authority).observer_closes.values()
        assert checked[0] not in [event['effect'] for event in close.data['events']]
        assert len(next(iter(snap(authority).observer_opens.values())).data['source_sites']) == 3


@pytest.mark.parametrize('exhausted', [False, True])
def test_provider_retries_keep_scope_and_visit_cap(tmp_path, monkeypatch, exhausted):
    program = setup_scope(tmp_path, monkeypatch)
    (tmp_path / 'checked').touch()
    shim = tmp_path / 'bin' / 'codex'
    text = shim.read_text().replace('    sys.stdin.buffer.read()', '''    count_file = Path("author-count")
    count = int(count_file.read_text()) + 1 if count_file.exists() else 1
    count_file.write_text(str(count))
    if count <= int(Path("fail-count").read_text()):
        sys.stdin.buffer.read()
        print(json.dumps({"type": "thread.started", "thread_id": "failed-author"}), flush=True)
        print(json.dumps({"type": "turn.failed", "error": {"message": "temporary"}}), flush=True)
        sys.exit(9)
    sys.stdin.buffer.read()''', 1)
    shim.write_text(text)
    (tmp_path / 'fail-count').write_text('2' if exhausted else '1')
    with _publish(tmp_path, program) as published:
        authority = replace(published, max_retries=1, retry_delay_ms=0)
        result = runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        memo = snap(authority)
        source_site = next(iter(memo.observer_opens.values())).data['source_sites'][0]
        starts = [row.data for row in memo.entries if row.data['record'] == 'started' and row.data['identity'] == source_site]
        assert [row['attempt'] for row in starts] == [1, 2]
        assert len(memo.observer_opens) == 1
        if exhausted:
            assert result == (1, None)
            assert not memo.observer_closes and not memo.observer_visits
            assert not shim_requests(tmp_path)
        else:
            assert result == (0, {'value': 'scope complete', 'reviews': ['defer']})
            visit, = memo.observer_visits.values()
            evidence = json.loads(visit.data['evidence'])
            events = [(row['attempt'], row['kind']) for row in evidence['events'] if row['effect'] == source_site]
            assert events == [(1, 'started'), (1, 'failed'), (1, 'superseded'), (2, 'started'), (2, 'progress'), (2, 'committed')]
            assert visit.data['final'] and visit.data['ordinal'] == 1


def test_one_session_and_cursor_follow_two_authors_until_pure_return(tmp_path, monkeypatch):
    program = setup_scope(tmp_path, monkeypatch, maximum=4)
    (tmp_path / 'checked').touch()
    (tmp_path / 'early').unlink()
    ticking_clock(monkeypatch)
    reached, release = threading.Event(), threading.Event()
    halt = _Machine._halt
    def hold_return(self, node, *args):
        if node['value'].get('v') == 'scope complete':
            reached.set()
            assert release.wait(5)
        return halt(self, node, *args)
    monkeypatch.setattr(_Machine, '_halt', hold_return)
    with _publish(tmp_path, program) as authority, ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(runtime.execute_pure_run, authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)
        try:
            assert reached.wait(5)
            during = snap(authority)
            assert len([entry for entry in during.active_commits.values() if entry.data['effect_class'] == 'provider']) == 2
            assert not during.observer_closes
            first, = during.observer_visits.values()
            assert not first.data['final']
            release.set()
            (tmp_path / 'review-release').touch()
            assert run.result(timeout=5) == (0, {'value': 'scope complete', 'reviews': ['defer', 'finding']})
        finally:
            release.set()
            (tmp_path / 'review-started').touch()
            (tmp_path / 'review-release').touch()
        memo = snap(authority)
        visits = [json.loads(entry.data['evidence']) for entry in memo.observer_visits.values()]
        assert [visit['final'] for visit in visits] == [False, True]
        assert visits[1]['events'][0]['sequence'] > visits[0]['cursor']
        source_sites = next(iter(memo.observer_opens.values())).data['source_sites']
        assert set(source_sites) == {event['effect'] for visit in visits for event in visit['events']}
        requests = shim_requests(tmp_path)
        assert len(requests) == 2 and requests[0]['session'] == requests[1]['session']


def test_command_only_scope_and_launch_notice(tmp_path, monkeypatch):
    setup_scope(tmp_path, monkeypatch)
    (tmp_path / 'checked').touch()
    body = '(let* ((checked (command-result check :argv ("python" "check.py") :returns Int))) "checked")'
    program = build(tmp_path, source(SHORT.replace('(writer (write-guide))', body).replace(':max 4', ':max 1')),
        providers={'provider': 'codex', 'writer': 'codex'},
        boundaries={'check': ExternalToolBinding(name='check', stable_command=('python', 'check.py'), closure=('check.py',))})
    assert 'command at' in next(observer.launch_notices(program))
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path) == (
            0, {'value': 'checked', 'reviews': ['defer']})


def test_later_dependent_timeout_is_checked_when_reached(tmp_path, monkeypatch):
    setup_case(tmp_path, monkeypatch, early=True)
    body = '(let* ((first (writer (write-guide))) (second (provider-result writer :prompt (write-guide) :timeout-sec deadline))) second)'
    text = source(SHORT.replace('(writer (write-guide))', body)).replace('(defworkflow run ()', '(defworkflow run ((deadline Int))')
    program = build(tmp_path, text, providers={'provider': 'codex', 'writer': 'codex'})
    errors = []
    with _publish(tmp_path, program, inputs={'deadline': 0}) as authority:
        assert runtime.execute_pure_run(authority, {'deadline': 0}, run_id=authority.header['run_id'], workspace=tmp_path, on_error=errors.append) == (1, None)
        assert not snap(authority).observer_closes and not snap(authority).observer_visits
        assert len([entry for entry in snap(authority).active_commits.values() if entry.data.get('effect_class') == 'provider']) == 1
    assert errors[0].code == 'provider_timeout_nonpositive'
    assert not shim_requests(tmp_path)


def test_scope_close_retains_every_descendant_dependency(tmp_path, monkeypatch):
    program = setup_scope(tmp_path, monkeypatch)
    (tmp_path / 'checked').touch()
    with _publish(tmp_path, program) as authority:
        assert runtime.execute_pure_run(authority, {}, run_id=authority.header['run_id'], workspace=tmp_path)[0] == 0
        rows = [dict(entry.data) for entry in snap(authority).entries]
        close = next(row for row in rows if row['record'] == 'observer_closed')
        close['depends_on'] = close['depends_on'][-1:]
        with pytest.raises(MemoError, match='source dependency'):
            reduce_memo(b''.join(_encode_record(row) for row in rows), site_classes(program))
