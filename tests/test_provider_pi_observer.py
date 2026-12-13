"""Trusted local Pi observation with credential-free, closed-PATH stand-ins."""
import json
import subprocess
import sys

import pytest

from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.session_transport import create_session_transport_accumulator
from tests.agent_session_shims import closed_path
from tests.test_provider_pi_transport import HEADER, SID, assistant, raw, turn
from tests.test_workflow_evaluated_agent_turn_recovery import _stopped
from tests.test_workflow_evaluated_observer import wait_path
from tests.test_workflow_evaluated_observer_cli import cli, command, environment, memo, wait_writer_commit
from tests.test_workflow_lisp_observer import SHORT, source


def test_progress_is_public_and_identity_checked():
    events = []
    acc = create_session_transport_accumulator("pi_json_stdout", expected_session_id=SID,
        on_progress=lambda *event: events.append(event))
    stream = raw([HEADER, *turn(assistant("public"))[:-1],
        {"type": "tool_execution_start", "toolCallId": "t", "toolName": "read", "args": "PRIVATE ARGUMENT"},
        {"type": "tool_execution_end", "toolCallId": "t", "toolName": "read", "isError": False, "result": "PRIVATE RESULT"},
        {"type": "agent_end"}, {"type": "agent_settled"}])
    for offset in range(0, len(stream), 7):
        acc.feed(stream[offset:offset + 7])
    assert acc.finalize(expected_session_id=SID, require_terminal=True)[1] is None
    assert events == [("progress", "public"), ("tool", "read")]
    wrong = create_session_transport_accumulator("pi_json_stdout", expected_session_id="foreign",
        on_progress=lambda *event: events.append(event))
    wrong.feed(stream)
    assert wrong.finalize(expected_session_id="foreign", require_terminal=True)[1] is not None
    assert len(events) == 2
    acc = create_session_transport_accumulator("pi_json_stdout", on_progress=lambda *event: events.append(event))
    acc.feed(raw([HEADER, {**HEADER, "id": "00000000-0000-4000-8000-000000000002"}, *turn()]))
    assert acc.snapshot().status == "invalid" and len(events) == 2


PI = r'''import json, os, sys, time, uuid
from pathlib import Path
argv = sys.argv[1:]
prompt = sys.stdin.read()
review = "--tools" in argv
resumed = Path(argv[argv.index("--session") + 1]) if "--session" in argv else None
rows = [json.loads(line) for line in resumed.read_text().splitlines()] if resumed else []
sid = rows[0]["id"] if rows else str(uuid.uuid4())
header = {"type": "session", "version": 3, "id": sid, "cwd": str(Path.cwd())}
path = resumed
if review:
    assert argv[argv.index("--tools") + 1] == "read,grep,find,ls"
    assert "--no-extensions" in argv and "-e" not in argv
    assert not Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).exists()
    path = resumed or Path(argv[argv.index("--session-dir") + 1]) / ("synthetic_" + sid + ".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        rows.append(header)
with Path("requests.jsonl").open("a") as out:
    out.write(json.dumps({"argv": argv, "sid": sid, "review": review, "prompt": prompt}) + "\n")
def native(message):
    if review:
        rows.append({"type": "message", "id": str(uuid.uuid4())[:8],
                     "parentId": rows[-1]["id"] if len(rows) > 1 else None, "message": message})
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
def emit(event):
    print(json.dumps(event), flush=True)
def message(text):
    msg = {"role": "assistant", "content": [{"type": "text", "text": text}], "stopReason": "stop",
           "model": "test-model", "usage": {"input": 3, "output": 1, "cacheRead": 0, "cacheWrite": 0}}
    emit({"type": "message_start", "message": {"role": "assistant"}})
    native(msg)
    emit({"type": "message_end", "message": msg})
def wait(name):
    deadline = time.monotonic() + 10
    while not Path(name).exists() and time.monotonic() < deadline:
        time.sleep(.01)
    assert Path(name).exists(), name
emit(header)
emit({"type": "agent_start"})
native({"role": "user", "content": prompt})
if review:
    message("Earlier prose must not become the typed result.")
    if not resumed:
        Path("review-started").touch()
        wait("review-release")
    value = 42 if Path("malformed").exists() else ("final finding" if resumed else "defer")
    message(json.dumps(value))
else:
    message("writer still working")
    if not Path("completion-only").exists():
        wait("review-started")
    message("writer finished")
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps("saved"))
emit({"type": "agent_end"})
emit({"type": "agent_settled"})
'''


def fixture(root, monkeypatch, *, completion_only=False):
    (root / "bin").mkdir()
    executable = root / "bin" / "pi"
    executable.write_text(f"#!{sys.executable}\n" + PI)
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(root / "bin"))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(root / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    body = SHORT.replace(':every "5m"', ':every "50ms"').replace(':max 4', ':max 1' if completion_only else ':max 2')
    body = body.replace('(writer (write-guide))', '(provider-result writer :prompt (write-guide) :model "test-model")')
    (root / "observer.orc").write_text(source(body).replace('(agent provider)', '(agent provider :model "test-model")'))
    (root / "providers.json").write_text(json.dumps({"provider": "pi", "writer": "pi"}))
    if completion_only:
        (root / "completion-only").touch()
        (root / "review-release").touch()
    return ("run", "--no-chat", "observer.orc", "--provider-externs-file", "providers.json")


def requests(root):
    return [json.loads(line) for line in (root / "requests.jsonl").read_text().splitlines()]


def test_pi_writer_and_continuing_reviewer_overlap_and_resume(tmp_path, monkeypatch):
    args = fixture(tmp_path, monkeypatch)
    dry = cli(tmp_path, *args, "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert "Pi has no OS filesystem isolation" in dry.stderr
    run = subprocess.Popen(command(tmp_path, *args), cwd=tmp_path, env=environment(tmp_path),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        wait_path(tmp_path / "review-started")
        run_root = wait_writer_commit(tmp_path)
        assert run.poll() is None
        (tmp_path / "review-release").touch()
        _, stderr = run.communicate(timeout=15)
        assert run.returncode == 0, stderr
    finally:
        (tmp_path / "review-release").touch()
        if run.poll() is None:
            run.kill()
            run.communicate(timeout=5)
    report = cli(tmp_path, "report", "--run-id", run_root.name, "--format", "json")
    assert report.returncode == 0, report.stderr
    assert json.loads(report.stdout)["run"]["workflow_outputs"] == {
        "value": "saved", "reviews": ["defer", "final finding"]}
    launches = requests(tmp_path)
    reviews = [row for row in launches if row["review"]]
    assert len(launches) == 3 and reviews[0]["sid"] == reviews[1]["sid"]
    assert "--session" not in reviews[0]["argv"] and "--session" in reviews[1]["argv"]
    assert "--no-session" in launches[0]["argv"]
    _, rows = memo(tmp_path)
    visits = [json.loads(row["evidence"]) for row in rows if row["record"] == "observer_frozen"]
    assert "writer still working" in [event["text"] for visit in visits for event in visit["events"]]
    before = (run_root / "memo.jsonl").read_bytes()
    assert cli(tmp_path, "resume", "--no-chat", run_root.name).returncode == 0
    assert requests(tmp_path) == launches and (run_root / "memo.jsonl").read_bytes() == before


def test_pi_reviewer_malformed_final_fails_validation(tmp_path, monkeypatch):
    args = fixture(tmp_path, monkeypatch, completion_only=True)
    (tmp_path / "malformed").touch()
    run = cli(tmp_path, *args)
    assert run.returncode == 1, run.stderr
    run_root, _ = memo(tmp_path)
    assert any(result.read_text() == "42" for result in run_root.rglob("result.json"))
    assert len(requests(tmp_path)) == 2


def test_interrupted_pi_continuation_result_handoff_refuses_without_redispatch(tmp_path, monkeypatch):
    args = fixture(tmp_path, monkeypatch)
    (tmp_path / "review-release").touch()
    script = '''import os, sys
from orchestrator.workflow.workspace_files import WorkspaceFiles
create = WorkspaceFiles.create
def stop(self, path, data, **kwargs):
    if str(path) == "result.json" and data == b'"final finding"':
        os._exit(75)
    return create(self, path, data, **kwargs)
WorkspaceFiles.create = stop
from orchestrator.cli import main
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(main())
'''
    _stopped(tmp_path, script, {}, *args)
    run_root, _ = memo(tmp_path)
    launches = requests(tmp_path)
    assert len(launches) == 3
    resumed = cli(tmp_path, "resume", "--no-chat", run_root.name)
    assert resumed.returncode != 0 and "agent_turn_result_invalid" in resumed.stderr
    assert requests(tmp_path) == launches


@pytest.mark.parametrize("provider", ["pi", "pi_metered"])
def test_only_builtin_pi_has_reviewer_profile(provider):
    registry = ProviderRegistry()
    assert registry.supports_observer_reviewer(provider)
    assert not registry.supports_observer_reviewer("pi_plain")
    registry.register(registry.get(provider))
    assert not registry.supports_observer_reviewer(provider)
