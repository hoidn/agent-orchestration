"""Public call and sequential observation: real overlap, one continuing reviewer and read-only replay."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from tests.agent_session_shims import closed_path, install_agent_shims, shim_requests
from tests.test_workflow_evaluated_edit_resume_accept import TOKEN, accept_command
from tests.test_workflow_evaluated_observer import PROBE, wait_path
from tests.test_workflow_lisp_observer import source, SHORT, LONG

ROOT = Path(__file__).parents[1]
LIVE = ROOT / 'experiments/consistency_decisions/observer/live.orc'
OBSERVED_TEXT = source(SHORT.replace(':max 4', ':max 1')).replace('write-guide (:fills) -> String', 'write-guide (:fills)')
MANAGED_CHECKED = source('''(let* ((value (parallel
    ((work (expose (provider-result writer :prompt (write-guide) :model "gpt-6-luna" :effort "low")))) work)))
    (record Observed :value value :reviews (list)))''')


def fixture(root, monkeypatch, *, spelling='short', early=False, result='Unresolved contradiction at handoff.'):
    install_agent_shims(root / 'bin', monkeypatch, codex_home=root / 'codex', claude_home=root / 'claude',
        plan={'codex': [{'result': 'defer'}, {'result': result}]})
    shim = root / 'bin' / 'codex'
    header, body = shim.read_text().split('\n', 1)
    shim.write_text(header + '\n' + PROBE + body)
    text = LIVE.read_text().replace('(:target-dsl "2.40")', '(:target-dsl "2.41")')
    text = text.replace('"Run $consistency-quality-pass if warranted. Defer work in progress."', '(review-inline)')
    text = text.replace('(export run)', '(export run) (defprompt review-inline (:fills) -> String "Run $consistency-quality-pass if warranted. Defer work in progress.")')
    text = text.replace(':every "5m"', ':every "50ms"')
    if early:
        text = text.replace(':max 4', ':max 1')
    if spelling == 'explicit':
        start = text.index('(with-observer')
        end = text.index('))))\n', start)
        text = text[:start] + '''(parallel
          ((work (providers.codex (write-guide :brief brief)))
           (reviews (watch (ctx work) :every "50ms" :max 4 (monitor (review-inline) :context ctx))))
          (record Observed :value work :reviews reviews))''' + text[end + 2:]
    (root / 'live.orc').write_text(text)
    (root / 'providers.json').write_text(json.dumps({'providers.codex': 'codex'}))
    if early:
        (root / 'early').touch()
    return root


def command(root, *args):
    return [sys.executable, '-m', 'orchestrator', *args]


def environment(root):
    return {**os.environ, 'PATH': closed_path(root / 'bin'), 'PYTHONPATH': str(ROOT)}


def cli(root, *args):
    return subprocess.run(command(root, *args), cwd=root, env=environment(root), capture_output=True,
        text=True, timeout=15)


def launch_args(*args):
    return ('run', '--no-chat', 'live.orc', '--source-root', '.', '--input', 'brief=Write a guide.', *args)


def memo(root):
    run_root, = (root / '.orchestrate' / 'runs').iterdir()
    return run_root, [json.loads(line) for line in (run_root / 'memo.jsonl').read_text().splitlines()]


def wait_writer_commit(root):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        run_root, rows = memo(root)
        if any(row['record'] == 'committed' and row.get('effect_class') == 'provider' for row in rows):
            return run_root
        time.sleep(.01)
    pytest.fail('writer did not commit while reviewer was blocked')


@pytest.mark.parametrize('spelling', ['short', 'explicit'])
def test_live_observer_cli(tmp_path, monkeypatch, spelling):
    root = fixture(tmp_path, monkeypatch, spelling=spelling)
    providers = {'codex'}
    if spelling == 'explicit':
        # Use two names for the same CLI to distinguish the author's and the observer's warnings.
        source_file = root / 'live.orc'
        source_file.write_text(source_file.read_text().replace('(agent providers.codex', '(agent reviewer'))
        (root / 'providers.json').write_text(json.dumps({'providers.codex': 'codex', 'reviewer': 'codex_metered'}))
        providers.add('codex_metered')
    dry = cli(root, *launch_args('--dry-run'))
    assert dry.returncode == 0, dry.stderr
    assert not shim_requests(root) and not (root / '.orchestrate' / 'runs').exists()
    assert 'Observation:' in dry.stderr and 'cap 4' in dry.stderr and 'read-only' in dry.stderr
    dry_access, = [line for line in dry.stderr.splitlines() if line.startswith('[provider_dry_run_access]')]
    assert all(repr(provider) in dry_access for provider in providers)
    run = subprocess.Popen(command(root, *launch_args()), cwd=root, env=environment(root),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_path(root / 'review-started')
        run_root = wait_writer_commit(root)
        assert run.poll() is None
        during = cli(root, 'report', '--run-id', run_root.name, '--format', 'json')
        assert during.returncode == 0, during.stderr
        observed, = json.loads(during.stdout)['run']['observations']
        assert observed['source_result'] == 'saved' and observed['status'] == 'review_incomplete'
        assert observed['visits'][0]['provisional']
        (root / 'review-release').touch()
        stdout, stderr = run.communicate(timeout=10)
        assert run.returncode == 0, stderr
        warnings = [line for line in stderr.splitlines() if line.startswith('[provider_host_access]')]
        assert len(warnings) == len(providers) and '[provider_host_access]' not in stdout
        assert all(any(repr(provider) in line for line in warnings) for provider in providers)
    finally:
        (root / 'review-release').touch()
        (root / 'review-started').touch()
        if run.poll() is None:
            run.kill()
            run.communicate(timeout=5)
    report = cli(root, 'report', '--run-id', run_root.name, '--format', 'json')
    assert report.returncode == 0, report.stderr
    view = json.loads(report.stdout)
    observed, = view['run']['observations']
    assert observed['status'] == 'completed' and not any(v['provisional'] for v in observed['visits'])
    assert view['run']['workflow_outputs'] == {'value': 'saved',
        'reviews': ['defer', 'Unresolved contradiction at handoff.']}
    requests = shim_requests(root)
    assert len(requests) == 2 and requests[0]['session'] == requests[1]['session']
    for request in requests:
        assert request['argv'][request['argv'].index('--sandbox') + 1] == 'read-only'
        assert '--output-last-message' in request['argv']
    _, rows = memo(root)
    turns = [row for row in rows if row['record'] == 'committed' and row.get('effect_class') == 'agent_turn']
    assert len(turns) == 2 and turns[1]['proof']['predecessor'] == turns[0]['identity']
    visits = [json.loads(row['evidence']) for row in rows if row['record'] == 'observer_frozen']
    assert [[event['text'] for event in visit['events'] if event['kind'] == 'progress'] for visit in visits] == [['a'], ['b']]
    assert [visit['final'] for visit in visits] == [False, True]
    before = (run_root / 'memo.jsonl').read_bytes()
    continued = cli(root, 'resume', '--no-chat', run_root.name)
    assert continued.returncode == 0, continued.stderr
    assert (run_root / 'memo.jsonl').read_bytes() == before and shim_requests(root) == requests
    human = cli(root, 'report', '--run-id', run_root.name)
    assert human.returncode == 0 and 'Observations' in human.stdout


@pytest.mark.parametrize('dry', [False, True])
@pytest.mark.parametrize('provider', ['claude', 'codex_plain'])
def test_unsupported_profile_refuses_before_writer(tmp_path, monkeypatch, provider, dry):
    root = fixture(tmp_path, monkeypatch, early=True)
    (root / 'providers.json').write_text(json.dumps({'providers.codex': provider}))
    done = cli(root, *launch_args(*(['--dry-run'] if dry else [])))
    assert done.returncode == 2, done.stderr
    assert 'observer_source_unsupported' in done.stderr and not shim_requests(root)
    assert not (root / 'review-started').exists()


@pytest.mark.parametrize('side', ['source', 'reviewer'])
def test_timeout_refuses_before_writer(tmp_path, monkeypatch, side):
    root = fixture(tmp_path, monkeypatch, early=True)
    body = SHORT.replace(':every "5m"', ':every "50ms"')
    if side == 'source':
        body = body.replace('(writer (write-guide))', '(provider-result writer :prompt (write-guide) :timeout-sec limit)')
    else:
        body = LONG.replace(':every "5m"', ':every "50ms"').replace(
            '(monitor (consistency-check) :context ctx)', '(provider-result monitor :prompt (consistency-check) :context ctx :timeout-sec limit)')
    (root / 'live.orc').write_text(source(body).replace('run ()', 'run ((limit Int))').replace('(defmodule observer)', '(defmodule live)'))
    (root / 'providers.json').write_text(json.dumps({'provider': 'codex', 'writer': 'codex'}))
    done = cli(root, 'run', '--no-chat', 'live.orc', '--input', 'limit=0')
    assert done.returncode != 0 and 'provider_timeout_nonpositive' in done.stderr
    assert not shim_requests(root) and not (root / 'review-started').exists()
    _, rows = memo(root)
    assert not any(row['record'] == 'started' and '/ par-group:' in row['identity'] for row in rows)


@pytest.mark.parametrize('result', ['', 42])
def test_empty_finding_and_failed_review_are_distinct(tmp_path, monkeypatch, result):
    root = fixture(tmp_path, monkeypatch, early=True, result=result)
    monkeypatch.setenv('AGENT_SHIM_PLAN', json.dumps({'codex': [{'result': result}]}))
    done = cli(root, *launch_args())
    assert done.returncode == (0 if result == '' else 1), done.stderr
    run_root, _ = memo(root)
    report = cli(root, 'report', '--run-id', run_root.name, '--format', 'json')
    assert report.returncode == 0, report.stderr
    observed, = json.loads(report.stdout)['run']['observations']
    assert observed['source_result'] == 'saved'
    visit, = observed['visits']
    if result == '':
        assert observed['status'] == 'completed' and visit['value'] == '' and 'error' not in visit
    else:
        assert observed['status'] == 'failed' and 'error' in visit and 'value' not in visit


def test_committed_review_stays_provisional_until_join(tmp_path, monkeypatch):
    root = fixture(tmp_path, monkeypatch)
    workflow = root / 'live.orc'
    workflow.write_text(workflow.read_text().replace(':max 4', ':max 2'))
    (root / 'reverse').touch()
    run = subprocess.Popen(command(root, *launch_args()), cwd=root, env=environment(root),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_path(root / 'review-started')
        deadline = time.monotonic() + 8
        committed = []
        while time.monotonic() < deadline:
            run_root, rows = memo(root)
            committed = [row for row in rows if row['record'] == 'committed' and row.get('effect_class') == 'agent_turn']
            if committed:
                break
            time.sleep(.01)
        assert len(committed) == 1 and run.poll() is None
        report = cli(root, 'report', '--run-id', run_root.name, '--format', 'json')
        assert report.returncode == 0, report.stderr
        observed, = json.loads(report.stdout)['run']['observations']
        visit, = observed['visits']
        assert visit['status'] == 'completed' and visit['value'] == 'defer' and visit['provisional']
        assert observed['status'] == 'review_incomplete' and 'source_result' not in observed
        (root / 'source-release').touch()
        stdout, stderr = run.communicate(timeout=10)
        assert run.returncode == 0, stderr
    finally:
        (root / 'source-release').touch()
        (root / 'review-started').touch()
        if run.poll() is None:
            run.kill()
            run.communicate(timeout=5)


def test_unsupported_reviewer_refuses_with_supported_source(tmp_path, monkeypatch):
    root = fixture(tmp_path, monkeypatch, early=True)
    (root / 'live.orc').write_text(source(SHORT).replace('(defmodule observer)', '(defmodule live)'))
    (root / 'providers.json').write_text(json.dumps({'provider': 'claude', 'writer': 'codex'}))
    done = cli(root, 'run', '--no-chat', 'live.orc')
    assert done.returncode == 2 and 'observer_reviewer_unsupported' in done.stderr
    assert not shim_requests(root) and not (root / 'review-started').exists()


def test_interactive_source_refuses_before_writer(tmp_path, monkeypatch):
    root = fixture(tmp_path, monkeypatch, early=True)
    done = cli(root, 'run', '--chat', 'live.orc', '--input', 'brief=Write a guide.')
    assert done.returncode != 0 and 'observer_source_unsupported' in done.stderr
    assert not shim_requests(root) and not (root / 'review-started').exists()


def _start_edit(root, monkeypatch, candidate, *, writer='codex'):
    install_agent_shims(root / 'bin', monkeypatch, codex_home=root / 'codex', claude_home=root / 'claude',
        plan={'codex': [{'exec_text': 'saved'}, {'result': 'reviewed'}]})
    (root / 'providers.json').write_text(json.dumps({'provider': 'codex', 'writer': writer}))
    workflow = root / 'observer.orc'
    workflow.write_text(source('(record Observed :value "original" :reviews (list))'))
    done = cli(root, 'run', '--no-chat', 'observer.orc')
    assert done.returncode == 0, done.stderr
    run_root, _ = memo(root)
    workflow.write_text(candidate)
    return run_root


@pytest.mark.parametrize('accept', [False, True], ids=['preview', 'accept'])
@pytest.mark.parametrize(('candidate', 'diagnostic'), [
    (OBSERVED_TEXT, 'observer_source_unsupported'),
    (MANAGED_CHECKED, 'live_transport_unsupported'),
], ids=['observation', 'managed'])
def test_interactive_resume_edit_checks_launch_mode(tmp_path, monkeypatch, candidate, diagnostic, accept):
    run_root = _start_edit(tmp_path, monkeypatch, candidate)
    journal = run_root / 'memo.jsonl'
    before = journal.read_bytes()
    resume = ['resume', run_root.name]
    fresh = cli(tmp_path, 'run', '--chat', 'observer.orc', '--dry-run')
    assert fresh.returncode == 2 and f'[{diagnostic}]' in fresh.stderr, fresh.stderr
    headless = cli(tmp_path, *resume, '--no-chat')
    assert headless.returncode == 2 and '--accept-changes=plan-' in headless.stderr, headless.stderr
    command = accept_command(headless.stderr)

    refused = cli(tmp_path, *(command if accept else resume), '--chat')

    assert journal.read_bytes() == before, refused.stderr
    assert not list(run_root.glob('closed_program.*.json'))
    assert not list((tmp_path / 'bin').glob('.*.calls'))
    assert refused.returncode == 2 and f'[{diagnostic}]' in refused.stderr, refused.stderr
    assert '--accept-changes=plan-' not in refused.stderr
    if accept and candidate == OBSERVED_TEXT:
        invalid = cli(tmp_path, *resume, '--no-chat', '--accept-changes=invalid')
        assert invalid.returncode == 2 and journal.read_bytes() == before, invalid.stderr
        stale = cli(tmp_path, *resume, '--no-chat', f'--accept-changes={TOKEN}')
        assert stale.returncode == 2 and '[resume_program_changed]' in stale.stderr, stale.stderr
        assert journal.read_bytes() == before and not list(run_root.glob('closed_program.*.json'))
        done = cli(tmp_path, *command, '--no-chat')
        assert done.returncode == 0, done.stderr
        _, rows = memo(tmp_path)
        assert sum(row['record'] == 'rebased' for row in rows) == 1
        assert rows[-1]['value'] == {'value': 'saved', 'reviews': ['reviewed']}
        after = journal.read_bytes()
        again = cli(tmp_path, *resume, '--no-chat')
        assert again.returncode == 0 and journal.read_bytes() == after, again.stderr


def test_headless_observed_text_edit_reports_unsupported_text_route(tmp_path, monkeypatch):
    run_root = _start_edit(tmp_path, monkeypatch, OBSERVED_TEXT, writer='codex_plain')
    journal = run_root / 'memo.jsonl'
    before = journal.read_bytes()
    resume = ('resume', run_root.name, '--no-chat')
    for args in (('run', '--no-chat', 'observer.orc', '--dry-run'), resume, (*resume, f'--accept-changes={TOKEN}')):
        result = cli(tmp_path, *args)
        assert result.returncode == 2 and '[provider_final_text_unsupported]' in result.stderr, result.stderr
        assert "provider 'codex_plain' adapter 'codex' invocation mode 'plain+observation'" in result.stderr
        assert '--accept-changes=plan-' not in result.stderr
    assert journal.read_bytes() == before


def test_interactive_resume_cannot_accept_diverged_input_in_observed_program(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / 'bin', monkeypatch, codex_home=tmp_path / 'codex', claude_home=tmp_path / 'claude',
        plan={'codex': [{'result': 'first'}, {'result': 'second'}]})
    (tmp_path / 'providers.json').write_text(json.dumps({'provider': 'codex', 'writer': 'codex'}))
    program = source(f'(if defer (record Observed :value original :reviews (list)) {LONG})', '''
        (defpath Note :kind relpath :under "notes" :must-exist true)
        (defprompt read-note (:fills (file :doc Note)) -> String "Review.")''')
    program = program.replace('(defworkflow run ()', '(defworkflow run ((note Note) (defer Bool))')
    program = program.replace('((monitor', '((original (writer (read-note :file note))) (monitor')
    (tmp_path / 'observer.orc').write_text(program)
    note = tmp_path / 'notes' / 'doc.md'
    note.parent.mkdir()
    note.write_text('first')
    done = cli(tmp_path, 'run', '--no-chat', 'observer.orc', '--input', 'note=notes/doc.md', '--input', 'defer=true')
    assert done.returncode == 0, done.stderr
    run_root, _ = memo(tmp_path)
    journal = run_root / 'memo.jsonl'
    before = journal.read_bytes()
    resume = ['resume', run_root.name]
    no_change = cli(tmp_path, *resume, '--chat', f'--accept-changes={TOKEN}')
    assert no_change.returncode == 2 and '[resume_preflight_failed]' in no_change.stderr, no_change.stderr
    note.write_text('second')
    headless = cli(tmp_path, *resume, '--no-chat')
    assert headless.returncode == 2 and '--accept-changes=plan-' in headless.stderr, headless.stderr
    command = accept_command(headless.stderr)

    for args in (resume, command):
        refused = cli(tmp_path, *args, '--chat')
        assert refused.returncode == 2 and '[observer_source_unsupported]' in refused.stderr, refused.stderr
        assert '--accept-changes=plan-' not in refused.stderr
        assert journal.read_bytes() == before and len(shim_requests(tmp_path)) == 1, refused.stderr
    accepted = cli(tmp_path, *command, '--no-chat')
    assert accepted.returncode == 0, accepted.stderr
    _, rows = memo(tmp_path)
    assert sum(row['record'] == 'invalidated' for row in rows) == 1
    assert rows[-1]['value'] == {'value': 'second', 'reviews': []}
    assert len(shim_requests(tmp_path)) == 2


def test_sequential_scope_through_public_cli(tmp_path, monkeypatch):
    root = fixture(tmp_path, monkeypatch, early=True)
    source_file = root / 'live.orc'
    source_file.write_text(source_file.read_text().replace('(providers.codex (write-guide :brief brief))',
        '(let* ((first (providers.codex (write-guide :brief brief))) (second (providers.codex (write-guide :brief first)))) "scope complete")'))
    dry = cli(root, *launch_args('--dry-run'))
    assert dry.returncode == 0, dry.stderr
    launched = cli(root, *launch_args())
    assert launched.returncode == 0, launched.stderr
    run_root, rows = memo(root)
    assert len([row for row in rows if row['record'] == 'committed' and row.get('effect_class') == 'provider']) == 2
    final, = [json.loads(row['evidence']) for row in rows if row['record'] == 'observer_frozen']
    assert final['final'] and final['result'] == 'scope complete'
    report = cli(root, 'report', '--run-id', run_root.name, '--format', 'json')
    assert report.returncode == 0, report.stderr
    assert json.loads(report.stdout)['run']['workflow_outputs'] == {'value': 'scope complete', 'reviews': ['defer']}
    raw = (run_root / 'memo.jsonl').read_bytes()
    resumed = cli(root, 'resume', run_root.name, '--no-chat')
    assert resumed.returncode == 0, resumed.stderr
    assert (run_root / 'memo.jsonl').read_bytes() == raw
    assert len(shim_requests(root)) == 1
