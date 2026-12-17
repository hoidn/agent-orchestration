"""Pi RPC queue settlement and public operator messaging, with closed-path peers only."""
from __future__ import annotations

import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import time

import pytest

from orchestrator.dashboard.commands import chat_state
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.providers import ProviderExecutor, ProviderParams, ProviderRegistry
from orchestrator.providers.session_transport import create_session_transport_accumulator
from orchestrator.providers.session_transport_pi import frame_rpc_prompt
from orchestrator.providers.types import OpenInput
from orchestrator.providers.usage import usage_from_stdout
from tests.test_provider_pi_sessions import HEAD, CALL, install
from tests.test_provider_pi_transport import SID, raw, turn


def _cli(root, *args):
    return subprocess.run([sys.executable, '-m', 'orchestrator', *args], cwd=root,
        env={**os.environ, 'PYTHONPATH': str(Path(__file__).parents[1])},
        capture_output=True, text=True, timeout=25)


@pytest.fixture
def peer(tmp_path, monkeypatch):
    # Interactive Popen calls start outside the checkout, just like _cli.
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1]))
    source = HEAD + '(defworkflow run ((task String)) -> Result ' + CALL.replace('OPTIONS', '') + '))'
    args = install(tmp_path, monkeypatch, source)
    shim = Path(__file__).parent / 'fixtures/providers/fake_rpc_pi.py'
    (tmp_path / 'bin/pi').write_text(f'#!{sys.executable}\n' + shim.read_text())
    monkeypatch.setenv('PI_RELEASE', str(tmp_path / 'release'))
    monkeypatch.setenv('ORCHESTRATOR_OUTPUT_BUNDLE_PATH', str(tmp_path / 'result.json'))
    return tmp_path, args


def events(root):
    path = root / 'requests.jsonl'
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def wait_for(predicate, process=None):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if predicate():
            return
        assert process is None or process.poll() is None, process.communicate()
        time.sleep(.02)
    raise AssertionError('stand-in did not reach expected state')


def execute(peer, *, messages=None, timeout=5):
    root, _ = peer
    executor = ProviderExecutor(root, ProviderRegistry())
    invocation, error = executor.prepare_invocation('pi', ProviderParams(), {}, prompt_content='TASK',
        provider_call_policy={'model': 'test-model'}, timeout_sec=timeout,
        open_input=OpenInput(frame_rpc_prompt, messages=messages, by_count=True, quiet_sec=.1, exit_grace_sec=.3))
    assert error is None
    return executor.execute(invocation, cwd=root)


def test_framing_and_registry_preserve_explicit_opt_outs():
    frames = [json.loads(row) for row in frame_rpc_prompt('hello\nworld', 'one').splitlines()]
    assert frames == [{'id': 'one/state', 'type': 'get_state'},
                      {'id': 'one', 'type': 'prompt', 'message': 'hello\nworld', 'streamingBehavior': 'followUp'}]
    registry = ProviderRegistry()
    assert registry.opens_input('pi')
    command = registry.plain_call('pi', open_input=True).command
    assert command[-2:] == ['--mode', 'rpc'] and '-p' not in command and '--no-session' in command
    for name in ('pi_plain', 'pi_metered'):
        assert not registry.opens_input(name)
    assert registry.plain_call('pi_metered').command.count('json') == 1


def state(cid='one', sid=SID):
    return {'type': 'response', 'id': cid + '/state', 'command': 'get_state', 'success': True,
            'data': {'sessionId': sid}}


def accepted(cid='one'):
    return {'type': 'response', 'id': cid, 'command': 'prompt', 'success': True}


def user_events():
    message = {'role': 'user', 'content': 'task'}
    return [{'type': 'message_start', 'message': message}, {'type': 'message_end', 'message': message}]


def cycle():
    result = turn()
    return [result[0], *user_events(), *result[1:], {'type': 'agent_settled'}]


def test_acknowledgments_match_consumed_prompts_and_allow_another_cycle():
    acks = []
    acc = create_session_transport_accumulator('pi_json_stdout', acknowledgment_callback=acks.append)
    first = cycle()
    acc.feed(raw([state(), accepted(), *first[:1], *user_events(), state('two'), accepted('two'), *first[3:]]))
    assert acks == [('one',)] and not acc.snapshot().terminal_seen
    acc.feed(raw(cycle()))
    assert acks == [('one',), ('one', 'two')]
    assert acc.finalize(expected_session_id=SID, require_terminal=True)[1] is None
    usage = usage_from_stdout('pi_json_stdout', raw([state(), accepted(), *cycle(), state('two'), accepted('two'), *cycle()]), model=None)
    assert usage['complete'] and usage['rows'][0]['tokens']['input'] == 20


def test_one_settlement_acknowledges_two_queued_prompts_only_after_both_user_turns():
    acks = []
    acc = create_session_transport_accumulator('pi_json_stdout', acknowledgment_callback=acks.append)
    acc.feed(raw([state(), accepted(), state('two'), accepted('two')]))
    assert not acks and not acc.snapshot().terminal_seen
    first = cycle()
    acc.feed(raw([*first[:-2], *user_events(), *turn()[1:-1], first[-2], first[-1], state('idle')]))
    assert acks == [('one', 'two')]
    assert acc.finalize(expected_session_id=SID, require_terminal=True)[1] is None


@pytest.mark.parametrize('bad', [
    {'type': 'response', 'id': 'one', 'command': 'prompt', 'success': False},
    accepted('missing'), state('two', '22222222-2222-4222-8222-222222222222'), state(),
])
def test_rpc_refusal_duplicate_unmatched_or_changed_identity_fails(bad):
    acks = []
    acc = create_session_transport_accumulator('pi_json_stdout', acknowledgment_callback=acks.append)
    acc.feed(raw([state(), bad]))
    assert acc.snapshot().status == 'invalid' and acks == [None]


def test_queued_message_waits_for_consumption_and_settlement(peer, monkeypatch):
    root, _ = peer
    monkeypatch.setenv('PI_RPC_TEST_MODE', 'hold')
    sent = False
    def source(send, closing):
        nonlocal sent
        if not sent and any(row.get('type') == 'prompt' for row in events(root)):
            send('queued operator')
            sent = True
            (root / 'release').touch()
    result = execute(peer, messages=source)
    assert result.exit_code == 0, result.error
    rows = events(root)
    assert [row['message'] for row in rows if row.get('type') == 'prompt'] == ['TASK', 'queued operator']
    assert rows[-1] == {'eof': True, 'settled': True}
    assert result.stdout == b'answer\nanswer\n'


def test_closing_look_message_runs_in_later_cycle(peer):
    root, _ = peer
    def source(send, closing):
        if closing:
            send('last chance')
    result = execute(peer, messages=source)
    assert result.exit_code == 0, result.error
    assert events(root)[-1] == {'eof': True, 'settled': True}
    assert result.stdout == b'answer\nanswer\n'


def test_late_silent_followup_cannot_close_on_the_previous_settlement(peer, monkeypatch):
    root, _ = peer
    monkeypatch.setenv('PI_RPC_TEST_MODE', 'silent-second')
    def source(send, closing):
        if closing:
            send('silent followup')
    result = execute(peer, messages=source, timeout=1)
    assert result.exit_code == 124 and result.error['type'] == 'timeout'
    assert not any(row.get('eof') for row in events(root))


@pytest.mark.parametrize('mode', ['refuse', 'eof', 'silent'])
def test_refusal_eof_and_timeout_finish_without_stdin_deadlock(peer, monkeypatch, mode):
    monkeypatch.setenv('PI_RPC_TEST_MODE', mode)
    closes = []
    result = execute(peer, messages=lambda send, closing: closes.append(closing), timeout=1)
    assert result.exit_code != 0 and closes[-1] is True


def test_public_operator_message_and_report_keep_one_attempt_and_usage(peer, monkeypatch):
    root, args = peer
    monkeypatch.setenv('PI_RPC_TEST_MODE', 'hold')
    process = subprocess.Popen([sys.executable, '-m', 'orchestrator', 'run', *args], cwd=root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: any(row.get('type') == 'prompt' for row in events(root)), process)
        run, = (root / '.orchestrate/runs').iterdir()
        scanned, = RunScanner([root]).scan().runs
        payload, = scanned.state['steps'].values()
        reason, commands = chat_state(root, run, payload, live=True)
        assert reason is None and commands[-1].argv[:3] == ['orchestrator', 'message', run.name]
        message = _cli(root, 'message', run.name, 'follow-up from operator', '--by', 'ollie')
        assert message.returncode == 0, message.stderr
        wait_for(lambda: len([row for row in events(root) if row.get('type') == 'prompt']) == 2, process)
        (root / 'release').touch()
        out, err = process.communicate(timeout=20)
        assert process.returncode == 0, err
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=10)
    run, = (root / '.orchestrate/runs').iterdir()
    attempt, = run.glob('effects/*/attempt-1')
    assert (attempt / 'messages/closed').is_file()
    assert json.loads((attempt / 'result.json').read_text()) == {'ok': False}
    assert not list(run.glob('effects/*/attempt-2'))
    assert 'follow-up from operator' in (attempt / 'activity.txt').read_text()
    usage = json.loads((attempt / 'usage.json').read_text())
    assert usage['complete'] and sum(row['tokens']['input'] for row in usage['rows']) == 6
    report = _cli(root, 'report', '--run-id', run.name)
    assert report.returncode == 0 and '1 offered, 0 offer_failed (attempt 1)' in report.stdout
    scanned, = RunScanner([root]).scan().runs
    payload, = scanned.state['steps'].values()
    assert chat_state(root, run, payload, live=False) == ('no_session_id', [])
    assert _cli(root, 'resume', run.name).returncode == 0
    assert len([row for row in events(root) if row.get('argv')]) == 1


def test_no_chat_uses_json_without_mailbox(peer):
    root, args = peer
    result = _cli(root, 'run', *args, '--no-chat')
    assert result.returncode == 0, result.stderr
    launch = events(root)[0]
    assert launch['argv'][launch['argv'].index('--mode') + 1] == 'json'
    assert not list(root.glob('.orchestrate/runs/*/effects/*/attempt-1/messages'))


def test_default_two_turn_rpc_task_then_json_contract_pins_native_path(peer):
    root, args = peer
    source = HEAD + '(defworkflow run ((task String)) -> Result ' + CALL.replace('OPTIONS', ':delivery :two-turn') + '))'
    (root / 'main.orc').write_text(source)
    result = _cli(root, 'run', *args)
    assert result.returncode == 0, result.stderr
    task, contract = [row for row in events(root) if row.get('argv')]
    assert task['argv'][task['argv'].index('--mode') + 1] == 'rpc' and '--no-session' not in task['argv']
    assert contract['argv'][contract['argv'].index('--mode') + 1] == 'json'
    assert contract['argv'][contract['argv'].index('--session') + 1] == task['path']
    assert task['sid'] == contract['sid']
    scanned, = RunScanner([root]).scan().runs
    payload, = scanned.state['steps'].values()
    reason, (command,) = chat_state(root, scanned.run_root, payload, live=False)
    assert reason == 'call_ended' and command.argv[:3] == ['pi', '--fork', task['path']]
    run, = (root / '.orchestrate/runs').iterdir()
    attempt, = run.glob('effects/*/attempt-1')
    assert (attempt / 'messages/closed').is_file()
    usage = json.loads((attempt / 'usage.json').read_text())
    assert usage['complete'] and sum(row['tokens']['input'] for row in usage['rows']) == 6


def test_cancellation_closes_mailbox_and_resume_starts_attempt_two(peer, monkeypatch):
    root, args = peer
    monkeypatch.setenv('PI_RPC_TEST_MODE', 'hold')
    process = subprocess.Popen([sys.executable, '-m', 'orchestrator', 'run', *args], cwd=root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: any(row.get('type') == 'prompt' for row in events(root)), process)
        process.send_signal(signal.SIGINT)
        _, err = process.communicate(timeout=15)
        assert process.returncode == 130, err
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=10)
    run, = (root / '.orchestrate/runs').iterdir()
    attempt, = run.glob('effects/*/attempt-1')
    assert (attempt / 'messages/closed').is_file()
    (root / 'release').touch()
    monkeypatch.delenv('PI_RPC_TEST_MODE')
    resumed = _cli(root, 'resume', run.name)
    assert resumed.returncode == 0, resumed.stderr
    assert list(run.glob('effects/*/attempt-2/messages/closed'))
    assert len([row for row in events(root) if row.get('argv')]) == 2
