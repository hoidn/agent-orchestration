"""Trusted-host Codex observer adapter: live scoped evidence and CLI-owned read-only turn results.

Linux stand-ins exercise real subprocess launch/continuation; they verify the native sandbox flags,
not a second implementation of Codex tool confinement. The installed CLI's sandbox is trusted.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from queue import Queue
import sys

import pytest

from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.native_store import native_store_adapter
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal
from orchestrator.providers.session_transport import CodexExecJsonlAccumulator
from orchestrator.providers.types import ProviderParams, ProviderSessionMode, ProviderSessionRequest, ProviderTemplate
from orchestrator.workflow.evaluated.providers import ProviderPerformerError, launch_provider, observer_reviewer_prompt, provider_result
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.test_workflow_evaluated_provider_session_request import NODE as _NODE, _resolved

NODE = {**_NODE, "contract": {"kind": "output_bundle", "payload": {"fields": [
    {"name": "ok", "json_pointer": "/ok", "type": "bool"}]}}}


def _line(event):
    return json.dumps(event).encode() + b"\n"


def test_progress_filters_private_data_and_wrong_identities():
    received = []
    accumulator = CodexExecJsonlAccumulator(on_progress=lambda *event: received.append(event), expected_session_id="ours")
    events = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "before identity"}},
        {"type": "thread.started", "thread_id": "ours"},
        {"type": "item.completed", "item": {"type": "reasoning", "text": "PRIVATE REASONING"}},
        {"type": "assistant.reasoning", "text": "PRIVATE REASONING"},
        {"role": "user", "text": "OPERATOR INPUT"},
        {"type": "item.started", "item": {"id": "t", "type": "command_execution", "command": "PRIVATE ARGUMENT"}},
        {"type": "item.started", "item": {"id": "t", "type": "command_execution", "command": "PRIVATE ARGUMENT"}},
        {"type": "item.completed", "item": {"id": "t", "type": "command_execution", "aggregated_output": "PRIVATE OUTPUT"}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "public progress"}},
    ]
    for event in events:
        raw = _line(event)
        for offset in range(0, len(raw), 7):
            accumulator.feed(raw[offset:offset + 7])
    assert received == [("tool", "command_execution"), ("progress", "public progress")]
    accumulator.feed(_line({"type": "thread.started", "thread_id": "foreign"}))
    accumulator.feed(_line({"type": "item.completed", "item": {"type": "agent_message", "text": "wrong session"}}))
    assert len(received) == 2
    assert accumulator.snapshot().status == "ambiguous"

    wrong = CodexExecJsonlAccumulator(on_progress=lambda *event: received.append(event), expected_session_id="ours")
    wrong.feed(_line({"type": "thread.started", "thread_id": "foreign"}))
    wrong.feed(_line(events[-1]))
    assert len(received) == 2


LIVE_CODEX = r'''
import json, os, sys, time
from pathlib import Path
assert "--json" in sys.argv
sys.stdin.buffer.read()
def emit(event):
    raw = (json.dumps(event) + "\n").encode()
    for offset in range(0, len(raw), 5):
        os.write(1, raw[offset:offset + 5])
emit({"type": "thread.started", "thread_id": "ours"})
emit({"type": "item.completed", "item": {"type": "agent_message", "text": "writer still working"}})
Path("ready").touch()
deadline = time.monotonic() + 15
while not Path("release").exists() and time.monotonic() < deadline:
    time.sleep(0.01)
assert Path("release").exists()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}')
emit({"type": "turn.completed"})
'''


def test_progress_before_exit_from_plain_builtin_source(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude", plan={})
    (tmp_path / "bin" / "codex").write_text(f"#!{sys.executable}\n" + LIVE_CODEX)
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    received = Queue()
    with closing(WorkspaceFiles(attempt)) as attempt_files, closing(WorkspaceFiles(tmp_path)) as workspace_files:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(launch_provider, NODE, _resolved(), "source", executor=ProviderExecutor(tmp_path, ProviderRegistry()),
                attempt_files=attempt_files, workspace_files=workspace_files, result_path="attempt/result.json",
                on_progress=lambda *event: received.put(event))
            try:
                assert received.get(timeout=10) == ("progress", "writer still working")
                assert not future.done()
            finally:
                (tmp_path / "release").touch()
            execution = future.result(timeout=15)
        assert execution.exit_code == 0
        assert provider_result(NODE, _resolved(), attempt_files, workspace_files, "attempt/result.json")[0].json_value() == {"ok": True}
    assert not (tmp_path / "codex" / "sessions").exists()  # ordinary source call, no session ownership required


REVIEWER_PROBE = r'''
import json, os, subprocess, sys
from pathlib import Path
argv = sys.argv[1:]
assert "--dangerously-bypass-approvals-and-sandbox" not in argv
assert argv[argv.index("--sandbox") + 1] == "read-only"
if "resume" in argv:
    assert argv.index("--sandbox") < argv.index("resume")
result = Path(argv[argv.index("--output-last-message") + 1])
assert result.is_absolute() and not result.exists()
assert str(result) == os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]
text = subprocess.check_output([sys.executable, "-c", "from pathlib import Path; print(Path('workspace.txt').read_text(), end='')"], text=True)
with Path("review-reads.jsonl").open("a") as out:
    out.write(json.dumps(text) + "\n")
'''


def test_reviewer_read_only_across_turns(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude",
        plan={"codex": [{"result": {"ok": True}}, {"result": {"ok": False}}]})
    shim = tmp_path / "bin" / "codex"
    header, body = shim.read_text().split("\n", 1)
    shim.write_text(header + "\n" + REVIEWER_PROBE + body)
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    executor.reviewer_preflight("codex")
    request = ProviderSessionRequest(mode=ProviderSessionMode.FRESH)
    adapter = native_store_adapter("codex_exec_jsonl_stdout")
    before = None
    positions = []
    with closing(WorkspaceFiles(tmp_path)) as workspace_files:
        for ordinal, text in enumerate(("first revision", "second revision"), 1):
            (tmp_path / "workspace.txt").write_text(text)
            attempt = tmp_path / f"attempt-{ordinal}"
            attempt.mkdir(mode=0o700)
            result_path = f"attempt-{ordinal}/result.json"
            resolved = replace(_resolved(), prompt=observer_reviewer_prompt(f"Inspect workspace. Result marker: {result_path}"))
            with closing(WorkspaceFiles(attempt)) as attempt_files:
                execution = launch_provider(NODE, resolved, f"review-{ordinal}", executor=executor,
                    attempt_files=attempt_files, workspace_files=workspace_files, result_path=result_path,
                    session_request=request, reviewer=True)
                value, _ = provider_result(NODE, resolved, attempt_files, workspace_files, result_path)
                assert value.json_value() == {"ok": ordinal == 1}
            session = execution.provider_session["session_id"]
            native = adapter.locate(session)
            rows = [json.loads(line) for line in native.path.read_text().splitlines()]
            assert rows[-1]["payload"]["last_agent_message"] == (attempt / "result.json").read_text()
            turn = adapter.completed_turn(native.path, after=before, prompt_marker=result_path)
            assert turn is not None
            positions.append(turn.position.end_line)
            before = turn.position
            request = ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id=session)
    requests = shim_requests(tmp_path)
    assert requests[0]["session"] == requests[1]["session"]
    assert [request["prompt_sha256"] for request in requests] == [
        sha256((tmp_path / f"attempt-{ordinal}" / "prompt.txt").read_bytes()).hexdigest() for ordinal in (1, 2)]
    assert positions[1] > positions[0]
    assert [json.loads(line) for line in (tmp_path / "review-reads.jsonl").read_text().splitlines()] == ["first revision", "second revision"]
    assert (tmp_path / "workspace.txt").read_text() == "second revision"


@pytest.mark.parametrize("provider", ["claude_unrestricted_workspace", "agy", "omp", "missing"])
def test_unsupported_reviewer_fails_preflight(tmp_path, provider):
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    with pytest.raises(ProviderSessionRefusal, match="built-in Codex") as error:
        executor.reviewer_preflight(provider)
    assert error.value.code == "observer_reviewer_unsupported"


def test_registered_codex_is_not_a_supported_reviewer(tmp_path):
    registry = ProviderRegistry()
    registry.register(ProviderTemplate(name="codex", command=["codex", "exec"]))
    assert not registry.supports_observer_reviewer("codex")


@pytest.mark.parametrize("mode", [ProviderSessionMode.FRESH, ProviderSessionMode.RESUME])
def test_nonobserver_codex_launch_retains_its_authority_and_exact_prompt(tmp_path, mode):
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    request = ProviderSessionRequest(mode=mode, session_id="ours" if mode == ProviderSessionMode.RESUME else None)
    invocation, error = executor.prepare_invocation("codex", ProviderParams(params={}), {},
        prompt_content="original prompt", session_request=request)
    assert error is None
    assert "--dangerously-bypass-approvals-and-sandbox" in invocation.command
    assert "--sandbox" not in invocation.command and "--output-last-message" not in invocation.command
    assert invocation.prompt == "original prompt"


def test_reviewer_result_still_requires_typed_validation(tmp_path, monkeypatch):
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude",
        plan={"codex": [{"mode": "invalid-result", "result": {"ok": True}}]})
    attempt = tmp_path / "attempt"
    attempt.mkdir(mode=0o700)
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    with closing(WorkspaceFiles(attempt)) as attempt_files, closing(WorkspaceFiles(tmp_path)) as workspace_files:
        launch_provider(NODE, _resolved(), "review", executor=executor, attempt_files=attempt_files,
            workspace_files=workspace_files, result_path="attempt/result.json", reviewer=True,
            session_request=ProviderSessionRequest(mode=ProviderSessionMode.FRESH))
        with pytest.raises(ProviderPerformerError, match="bool"):
            provider_result(NODE, _resolved(), attempt_files, workspace_files, "attempt/result.json")
