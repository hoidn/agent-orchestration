"""Credential-free Pi JSON/RPC peer; native history is a minimal v3 transcript."""
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import uuid

argv = sys.argv[1:]
root = Path(os.environ['PI_CODING_AGENT_DIR']) / 'sessions'
path = Path(argv[argv.index('--session') + 1]) if '--session' in argv else None
rows = [json.loads(line) for line in path.read_text().splitlines()] if path else []
sid = rows[0]['id'] if rows else str(uuid.uuid4())
header = {'type': 'session', 'version': 3, 'id': sid, 'cwd': str(Path.cwd())}
rows = rows or [header]
path = path or root / ('synthetic_' + sid + '.jsonl')
lock = threading.Lock()
pending = queue.Queue()
log = Path(os.environ['PI_LOG'])
mode = os.environ.get('PI_RPC_TEST_MODE', '')


def emit(event):
    with lock:
        print(json.dumps(event), flush=True)


def record(event):
    with lock, log.open('a') as out:
        out.write(json.dumps(event) + '\n')


def message(value):
    emit({'type': 'message_start', 'message': value})
    emit({'type': 'message_end', 'message': value})
    rows.append({'type': 'message', 'id': str(uuid.uuid4())[:8],
                 'parentId': rows[-1]['id'] if len(rows) > 1 else None, 'message': value})
    if '--no-session' not in argv:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))


def answer(prompt):
    emit({'type': 'agent_start'})
    message({'role': 'user', 'content': prompt})
    if mode == 'hold' and not any(row.get('message', {}).get('role') == 'assistant' for row in rows):
        while not Path(os.environ['PI_RELEASE']).exists():
            time.sleep(.01)
    if mode == 'silent' or (mode == 'silent-second' and sum(row.get('message', {}).get('role') == 'user' for row in rows) == 2):
        time.sleep(60)
    message({'role': 'assistant', 'content': [{'type': 'text', 'text': 'answer\n'}],
             'stopReason': 'stop', 'model': 'test-model',
             'usage': {'input': 3, 'output': 1, 'cacheRead': 2, 'cacheWrite': 0}})
    emit({'type': 'agent_end', 'messages': []})


def work():
    while True:
        prompt = pending.get()
        if prompt is None:
            return
        answer(prompt)
        pending.task_done()
        emit({"type": "agent_settled"})


record({'argv': argv, 'sid': sid, 'path': str(path)})
if '--mode' in argv and argv[argv.index('--mode') + 1] == 'rpc':
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    for line in sys.stdin:
        event = json.loads(line)
        record(event)
        if mode == 'eof':
            sys.exit(3)
        if event['type'] == 'get_state':
            emit({'type': 'response', 'id': event['id'], 'command': 'get_state', 'success': True,
                  'data': {'sessionId': sid, 'sessionFile': str(path), 'pendingMessageCount': pending.qsize()}})
        else:
            if mode == 'refuse':
                emit({'type': 'response', 'id': event['id'], 'command': 'prompt', 'success': False, 'error': 'refused'})
                continue
            emit({'type': 'response', 'id': event['id'], 'command': 'prompt', 'success': True})
            pending.put(event['message'])
    record({'eof': True, 'settled': pending.unfinished_tasks == 0})
    pending.put(None)
    worker.join(timeout=1)
else:
    prompt = sys.stdin.read()
    record({'prompt': prompt})
    emit(header)
    answer(prompt)
    emit({"type": "agent_settled"})
Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text(json.dumps({'ok': sum(row.get('message', {}).get('role') == 'user' for row in rows) == 1}))
