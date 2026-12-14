"""Synthetic Pi v3 persistence, context reuse and public lifecycle checks; no live providers."""
from __future__ import annotations

import json
from pathlib import Path
from dataclasses import replace
import sys

import pytest

from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.native_store import NativePosition, NativeStoreError, native_store_adapter
from orchestrator.providers.native_store_pi import PiNativeStore, pi_session_root
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal, continues_sessions, fork_store, forks_in_tui
from orchestrator.providers.types import ProviderParams, ProviderSessionMode, ProviderSessionRequest
from tests.agent_session_shims import closed_path
from tests.test_workflow_evaluated_agent_turn_recovery import STOP_AFTER_RECEIPT, STOP_AFTER_RECORD, _stopped
from tests.test_workflow_evaluated_agent_turns import memo_of
from tests.test_workflow_evaluated_invalidate import _cli

SID = "11111111-1111-4111-8111-111111111111"
HEADER = {"type": "session", "version": 3, "id": SID, "timestamp": "2026-12-13T00:00:00Z", "cwd": "/other"}


def entry(key, parent, kind="message", **fields):
    return {"id": key, "parentId": parent, "type": kind, "timestamp": "2026-12-13T00:00:00Z", **fields}


def user(key, parent, text="marker"):
    return entry(key, parent, message={"role": "user", "content": text})


def assistant(key, parent, stop="stop", content=None):
    return entry(key, parent, message={"role": "assistant", "stopReason": stop,
                                     "content": content if content is not None else [{"type": "text", "text": "done"}]})


def write_native(root, rows, name=None):
    path = root / (name or f"2026-12-13T00-00-00Z_{SID}.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    return PiNativeStore()


def test_pi_system_context_is_not_a_submitted_turn(store):
    context = entry("s", None, message={"role": "system", "content": "marker", "sections": []})
    path = write_native(store.home, [HEADER, context, user("u", "s"), assistant("a", "u")])
    assert store.completed_turn(path, after=None, prompt_marker="marker").position == NativePosition("a", 4)


def test_pi_context_edit_keeps_failed_turn_open_until_retry(store):
    rows = [HEADER, user("u", None, "marker"), assistant("a", "u", "error", []),
            entry("e", "a", "context_edit", targetId="a", replacement=None),
            {**entry("usage", "e", "usage", usage={"input": 1, "output": 0}), "kind": "cache_warm"}]
    path = write_native(store.home, rows)
    assert store.head(path).open_turn
    assert store.completed_turn(path, after=None, prompt_marker="marker") is None

    rows.append(assistant("retry", "usage", "stop"))
    write_native(path.parent, rows)
    turn = store.completed_turn(path, after=None, prompt_marker="marker")
    assert turn.position == NativePosition("retry", 6)
    assert turn.user_line == 2


@pytest.mark.parametrize("edit", [
    entry("e", "a", "context_edit", replacement=None),
    entry("e", "a", "context_edit", targetId="missing", replacement=None),
    entry("e", "a", "context_edit", targetId="a", replacement="bad"),
    entry("e", "u", "context_edit", targetId="a", replacement=None),
])
def test_pi_malformed_or_off_branch_context_edit_refuses(store, edit):
    path = write_native(store.home, [HEADER, user("u", None), assistant("a", "u", "error", []), edit])
    with pytest.raises(NativeStoreError):
        store.head(path)


def test_pi_context_edit_replacement_does_not_forge_submitted_user_marker(store):
    rows = [HEADER, user("u", None, "actual marker"), assistant("a", "u", "error", []),
            entry("e", "a", "context_edit", targetId="u", replacement={"content": "forged marker"}),
            assistant("retry", "e", "stop")]
    path = write_native(store.home, rows)
    assert store.completed_turn(path, after=None, prompt_marker="forged marker") is None
    assert store.completed_turn(path, after=None, prompt_marker="actual marker").position == NativePosition("retry", 5)


def test_native_fresh_append_and_metadata_positions(store):
    rows = [HEADER, user("u1", None), assistant("a1", "u1"), entry("meta", "a1", "session_info", name="work")]
    path = write_native(store.home / "cwd", rows)
    assert native_store_adapter("pi_json_stdout").home == store.home
    assert store.locate(SID).path == path
    first = store.completed_turn(path, after=None, prompt_marker="marker")
    assert first.position == NativePosition("meta", 4)
    rows += [user("u2", "meta", "second"), assistant("a2", "u2")]
    write_native(path.parent, rows)
    assert store.completed_turn(path, after=first.position, prompt_marker="second").position == NativePosition("a2", 6)
    assert store.completed_turn(path, after=None, prompt_marker="second") is None
    assert store.completed_turn(path, after=first.position, prompt_marker="marker") is None


@pytest.mark.parametrize("ending", [user("u2", "a1", "open"), assistant("error", "a1", "error"),
    assistant("aborted", "a1", "aborted"), assistant("length", "a1", "length"),
    assistant("pending", "a1", "pending"), assistant("deferred", "a1", "deferred"),
    assistant("tool", "a1", "toolUse", [{"type": "toolCall", "id": "tool-1", "name": "read"}])])
def test_open_or_failed_head_cannot_complete(store, ending):
    path = write_native(store.home, [HEADER, user("u1", None), assistant("a1", "u1"), ending])
    assert store.head(path).open_turn
    assert store.completed_turn(path, after=None, prompt_marker="marker") is None


def test_native_tool_loop_retry_compaction_and_active_branch(store):
    rows = [HEADER, user("u1", None), assistant("a-old", "u1"),
            user("abandoned", "a-old", "off-branch"), assistant("a-bad", "abandoned", "error"),
            user("u2", "a-old", "second"), assistant("retry", "u2", "error"),
            assistant("tools", "retry", "toolUse", [{"type": "toolCall", "id": "t", "name": "read"}]),
            entry("result", "tools", message={"role": "toolResult", "toolCallId": "t", "content": []}),
            assistant("a2", "result"), entry("compact", "a2", "compaction", firstKeptEntryId="u2", summary="summary")]
    path = write_native(store.home, rows)
    after = NativePosition("a-old", 3)
    assert store.completed_turn(path, after=after, prompt_marker="second").position == NativePosition("compact", 11)
    assert not store.head(path).open_turn
    assert store.completed_turn(path, after=after, prompt_marker="off-branch") is None


def test_native_root_branch_summary_allows_later_completed_turns(store):
    rows = [HEADER, user("old-user", None, "abandoned"), assistant("old-answer", "old-user"),
            entry("summary", None, "branch_summary", fromId="root", summary="root context"),
            user("u1", "summary", "first"), assistant("a1", "u1")]
    path = write_native(store.home, rows)
    first = store.completed_turn(path, after=None, prompt_marker="first")
    assert first.position == NativePosition("a1", 6)
    assert store.head(path).position == first.position
    rows += [user("u2", "a1", "second"), assistant("a2", "u2")]
    write_native(path.parent, rows)
    assert store.completed_turn(path, after=first.position, prompt_marker="second").position == NativePosition("a2", 8)
    assert not store.head(path).open_turn


@pytest.mark.parametrize("summary", [
    entry("summary", None, "compaction", firstKeptEntryId="root", summary="summary"),
    entry("summary", None, "branch_summary", fromId="missing", summary="summary"),
    entry("summary", None, "branch_summary", fromId="root", summary=None),
    entry("summary", None, "branch_summary", fromId=None, summary="summary"),
])
def test_root_summary_exception_preserves_other_reference_and_content_checks(store, summary):
    path = write_native(store.home, [HEADER, summary])
    with pytest.raises(NativeStoreError, match="summary reference or content"):
        store.head(path)


@pytest.mark.parametrize("mutate", [
    lambda rows: rows[0].update(version=2), lambda rows: rows[0].update(version=True),
    lambda rows: rows[0].update(id="22222222-2222-4222-8222-222222222222"),
    lambda rows: rows.append(dict(rows[-1])), lambda rows: rows[-1].update(parentId="missing"),
    lambda rows: rows[-1].update(parentId="a1"), lambda rows: rows[-1].pop("parentId"),
    lambda rows: rows.append(HEADER), lambda rows: rows[-1].update(type="future-entry"),
    lambda rows: rows[-1].update(type={"bad": "type"}),
    lambda rows: rows.append(entry("compact", "a1", "compaction", firstKeptEntryId="missing", summary="summary")),
])
def test_unsupported_native_identity_or_ancestry_refuses(store, mutate):
    rows = [dict(HEADER), user("u1", None), assistant("a1", "u1")]
    mutate(rows)
    path = write_native(store.home, rows)
    with pytest.raises(NativeStoreError):
        store.head(path)


def test_native_duplicate_marker_missing_file_ambiguity_and_strict_json(store):
    assert store.locate(SID).path is None
    path = write_native(store.home / "a", [HEADER, user("u1", None), assistant("a1", "u1"),
                                          user("u2", "a1"), assistant("a2", "u2")])
    assert store.completed_turn(path, after=NativePosition("a1", 3), prompt_marker="marker") is None
    write_native(store.home / "b", [HEADER])
    assert store.locate(SID).ambiguous
    path.write_text('{"type":"session","type":"session"}\n')
    with pytest.raises(NativeStoreError):
        store.head(path)


def test_session_commands_pin_root_and_resume_exact_path(store, tmp_path):
    path = write_native(store.home / "other-cwd", [HEADER, user("u1", None), assistant("a1", "u1")])
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    for mode in (ProviderSessionMode.FRESH, ProviderSessionMode.RESUME):
        request = ProviderSessionRequest(mode=mode, session_id=SID if mode == ProviderSessionMode.RESUME else None)
        invocation, error = executor.prepare_invocation("pi", ProviderParams(), {}, prompt_content="next",
            provider_call_policy={"model": "test-model"}, session_request=request)
        assert error is None
        assert "--no-session" not in invocation.command
        assert invocation.command[invocation.command.index("--session-dir") + 1] == str(store.home)
        if mode == ProviderSessionMode.RESUME:
            assert invocation.command[-2:] == ["--session", str(path)]
            assert executor._expected_session_id(invocation) == SID
    assert not forks_in_tui(executor.registry.get("pi"))
    assert fork_store(executor.registry.get("pi")) == "pi_json_stdout"


def test_root_override_is_shared_by_lookup_and_launch(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "sessions"))
    assert PiNativeStore().home == pi_session_root() == tmp_path / "sessions"
    command = ProviderRegistry().get("pi").session_support.fresh_command
    assert command[command.index("--session-dir") + 1] == str(tmp_path / "sessions")


STANDIN = r'''import json, os, sys, uuid
from pathlib import Path
argv = sys.argv[1:]
rpc = "--mode" in argv and argv[argv.index("--mode") + 1] == "rpc"
if rpc:
    # shortcut: one RPC prompt for session/TUI fallback tests; use fake_rpc_pi for operator queues.
    state, request = json.loads(sys.stdin.readline()), json.loads(sys.stdin.readline())
    prompt = request["message"]
else:
    prompt = sys.stdin.read()
log = Path(os.environ["PI_LOG"])
launches = [json.loads(row) for row in log.read_text().splitlines()] if log.exists() else []
plan = json.loads(os.environ.get("PI_PLAN", "[]"))
step = plan[len(launches)] if len(launches) < len(plan) else {}
root = Path(argv[argv.index("--session-dir") + 1]) if "--session-dir" in argv else Path(os.environ["PI_CODING_AGENT_DIR"]) / "sessions"
def read(path):
    return [json.loads(row) for row in path.read_text().splitlines()]
source = Path(argv[argv.index("--fork") + 1]) if "--fork" in argv else None
resumed = Path(argv[argv.index("--session") + 1]) if "--session" in argv else None
rows = read(resumed or source) if resumed or source else []
sid = rows[0]["id"] if resumed else str(uuid.uuid4())
header = {"type": "session", "version": 3, "id": sid, "timestamp": "2026-12-13T00:00:00Z", "cwd": str(Path.cwd())}
if source:
    header["parentSession"] = str(source)
if not resumed:
    rows = [header, *rows[1:]]
path = resumed or root / "cwd" / ("2026-12-13T00-00-00Z_" + sid + ".jsonl")
path.parent.mkdir(parents=True, exist_ok=True)
with log.open("a") as stream:
    stream.write(json.dumps({"argv": argv, "prompt": prompt, "sid": sid, "path": str(path)}) + "\n")
def native(message):
    row = {"type": "message", "id": str(uuid.uuid4())[:8], "parentId": rows[-1]["id"] if len(rows) > 1 else None,
           "timestamp": "2026-12-13T00:00:00Z", "message": message}
    rows.append(row)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
def emit(row):
    print(json.dumps(row), flush=True)
if rpc:
    emit({"type": "response", "id": state["id"], "command": "get_state", "success": True,
          "data": {"sessionId": sid, "sessionFile": str(path)}})
    emit({"type": "response", "id": request["id"], "command": "prompt", "success": True})
else:
    emit(header)
emit({"type": "agent_start"})
user_message = {"role": "user", "content": prompt}
if rpc:
    emit({"type": "message_start", "message": user_message})
    emit({"type": "message_end", "message": user_message})
native(user_message)
if step.get("interrupt"):
    sys.exit(1)
message = {"role": "assistant", "content": [{"type": "text", "text": "done"}], "stopReason": "stop",
           "model": "test-model", "usage": {"input": 3, "output": 1, "cacheRead": 0, "cacheWrite": 0}}
emit({"type": "message_start", "message": {"role": "assistant"}})
native(message)
emit({"type": "message_end", "message": message})
emit({"type": "agent_end", "messages": [message]})
emit({"type": "agent_settled"})
if rpc:
    assert not sys.stdin.read(), "unexpected additional RPC prompt"
if not step.get("no_result"):
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(step.get("result", {"ok": True})))
if step.get("fail"):
    sys.exit(1)
'''

HEAD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "{task}")
'''
CALL = '''(provider-result providers.review :prompt (work :task task) :model "test-model" :timeout-sec 60 OPTIONS)'''
AGENTS = HEAD + '''(defworkflow run ((task String)) -> Result
  (let* ((worker (agent providers.review :model "test-model"))
         (a1 (provider-result worker :prompt (work :task task) :timeout-sec 60))
         (a2 (provider-result worker :prompt (work :task task) :timeout-sec 60))) a2)))'''


def install(root, monkeypatch, source=None, plan=()):
    (root / "bin").mkdir()
    executable = root / "bin" / "pi"
    executable.write_text(f"#!{sys.executable}\n" + STANDIN)
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", closed_path(root / "bin"))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(root / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.setenv("PI_LOG", str(root / "requests.jsonl"))
    monkeypatch.setenv("PI_PLAN", json.dumps(plan))
    (root / "main.orc").write_text(source or AGENTS)
    (root / "providers.json").write_text(json.dumps({"providers.review": "pi"}))
    return ["main.orc", "--source-root", str(root), "--provider-externs-file", "providers.json", "--input", "task=TASK-NONCE"]


def requests(root):
    path = root / "requests.jsonl"
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def test_two_turn_typed_contract_correction_same_uuid_and_launch_usage(tmp_path, monkeypatch):
    source = HEAD + '(defworkflow run ((task String)) -> Result ' + CALL.replace("OPTIONS", ":delivery :two-turn") + '))'
    argv = install(tmp_path, monkeypatch, source, [{"no_result": True}, {"result": {"ok": "bad"}}, {}])
    run = _cli(tmp_path, "run", *argv)
    assert run.returncode == 0, run.stderr
    task, contract, correction = requests(tmp_path)
    assert len({row["sid"] for row in (task, contract, correction)}) == 1
    assert task["prompt"] != contract["prompt"]
    assert "TASK-NONCE" in task["prompt"] and "TASK-NONCE" not in contract["prompt"]
    assert "--session" not in task["argv"]
    assert all(row["argv"][row["argv"].index("--session") + 1] == task["path"] for row in (contract, correction))
    assert correction["prompt"].endswith(contract["prompt"])
    run_root, *_ = memo_of(tmp_path)
    usages = [json.loads(path.read_text()) for path in run_root.rglob("usage.json")]
    assert usages and sum(row["tokens"]["input"] for row in usages[-1]["rows"]) == 9
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert len(requests(tmp_path)) == 3


def test_consecutive_agent_turns_share_native_identity_and_completed_resume(tmp_path, monkeypatch):
    argv = install(tmp_path, monkeypatch)
    run = _cli(tmp_path, "run", *argv)
    assert run.returncode == 0, run.stderr
    first, second = requests(tmp_path)
    assert first["sid"] == second["sid"]
    assert second["argv"][-2:] == ["--session", first["path"]]
    run_root, _authority, _classes, memo = memo_of(tmp_path)
    committed = [entry.data for entry in memo.entries if entry.data["record"] == "committed" and "proof" in entry.data]
    assert len(committed) == 2
    assert committed[0]["proof"]["position"] != committed[1]["proof"]["position"]
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert len(requests(tmp_path)) == 2


@pytest.mark.parametrize("completion", ["completed", "proof"])
def test_agent_receipt_recovery_does_not_repeat_completed_append(tmp_path, monkeypatch, completion):
    argv = install(tmp_path, monkeypatch)
    _stopped(tmp_path, STOP_AFTER_RECEIPT, {"STOP_AT_COMPLETION": completion, "STOP_TURN": "/ a2"}, "run", "--no-chat", *argv)
    run_root, *_ = memo_of(tmp_path)
    assert len(requests(tmp_path)) == 2
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert len(requests(tmp_path)) == 2


def test_interrupted_agent_append_remains_unresolved_and_is_not_repeated(tmp_path, monkeypatch):
    argv = install(tmp_path, monkeypatch, plan=[{}, {"interrupt": True}])
    run = _cli(tmp_path, "run", *argv)
    assert run.returncode == 1 and "agent_turn_unresolved" in run.stderr, run.stderr
    run_root, *_ = memo_of(tmp_path)
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode != 0
    assert len(requests(tmp_path)) == 2


def test_external_advancement_refuses_before_another_agent_launch(tmp_path, monkeypatch):
    argv = install(tmp_path, monkeypatch)
    _stopped(tmp_path, STOP_AFTER_RECORD, {"STOP_RECORD": "committed", "STOP_TURN": "/ a1"}, "run", "--no-chat", *argv)
    first = requests(tmp_path)[0]
    path = Path(first["path"])
    rows = [json.loads(row) for row in path.read_text().splitlines()]
    write_native(path.parent, [*rows, user("foreign", rows[-1]["id"], "external"), assistant("foreign-final", "foreign")], path.name)
    run_root, *_ = memo_of(tmp_path)
    resumed = _cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode != 0 and "agent_session_diverged" in resumed.stderr, resumed.stderr
    assert len(requests(tmp_path)) == 1


@pytest.mark.parametrize("policy", ["fork", "continue"])
@pytest.mark.parametrize("template", ["pi", "pi_metered", "pi_plain"])
def test_context_reuse_exact_path_and_fork_source_preserved(tmp_path, monkeypatch, policy, template):
    source = HEAD + '(defworkflow run ((task String) (session String)) -> Result ' + CALL.replace("OPTIONS", f":{policy}-session session") + '))'
    argv = install(tmp_path, monkeypatch, source)
    (tmp_path / "providers.json").write_text(json.dumps({"providers.review": template}))
    path = write_native(pi_session_root() / "another-workspace", [HEADER, user("u1", None), assistant("a1", "u1")])
    before = path.read_bytes()
    run = _cli(tmp_path, "run", *argv, "--input", f"session={SID}")
    assert run.returncode == 0, run.stderr
    (request,) = requests(tmp_path)
    flag = "--fork" if policy == "fork" else "--session"
    assert request["argv"][request["argv"].index(flag) + 1] == str(path)
    assert "--no-session" not in request["argv"]
    assert (request["sid"] != SID) == (policy == "fork")
    assert (path.read_bytes() == before) == (policy == "fork")
    run_root, *_ = memo_of(tmp_path)
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert len(requests(tmp_path)) == 1


@pytest.mark.parametrize("policy", ["fork", "continue"])
@pytest.mark.parametrize("source_state", ["missing", "ambiguous", "open", "malformed"])
def test_unsafe_source_launches_nothing(tmp_path, monkeypatch, policy, source_state):
    source = HEAD + '(defworkflow run ((task String) (session String)) -> Result ' + CALL.replace("OPTIONS", f":{policy}-session session") + '))'
    argv = install(tmp_path, monkeypatch, source)
    rows = [HEADER, user("u1", None), assistant("a1", "u1")]
    if source_state == "open":
        rows.append(user("u2", "a1"))
    if source_state != "missing":
        path = write_native(pi_session_root() / "a", rows)
        if source_state == "ambiguous":
            write_native(pi_session_root() / "b", rows)
        if source_state == "malformed":
            path.write_text('bad-json\n')
    run = _cli(tmp_path, "run", *argv, "--input", f"session={SID}")
    assert run.returncode != 0 and "provider_session_" in run.stderr, run.stderr
    assert not requests(tmp_path)


def test_explicit_failed_append_cannot_be_repeated_by_retry_or_resume(tmp_path, monkeypatch):
    source = HEAD + '(defworkflow run ((task String) (session String)) -> Result ' + CALL.replace("OPTIONS", ":continue-session session") + '))'
    argv = install(tmp_path, monkeypatch, source, [{"fail": True}])
    write_native(pi_session_root(), [HEADER, user("u1", None), assistant("a1", "u1")])
    run = _cli(tmp_path, "run", *argv, "--input", f"session={SID}", "--max-retries", "2", "--retry-delay", "0")
    assert run.returncode == 1, run.stderr
    run_root, *_ = memo_of(tmp_path)
    assert _cli(tmp_path, "resume", run_root.name).returncode != 0
    assert len(requests(tmp_path)) == 1


@pytest.mark.parametrize("flag", ["--session", "--session-id", "--fork", "--continue", "--resume", "-c", "-r"])
def test_fork_refuses_conflicting_custom_session_options(flag):
    template = ProviderRegistry().get("pi")
    template = replace(template, command=[*template.command, flag, SID])
    with pytest.raises(ProviderSessionRefusal, match="already names"):
        fork_store(template)


def test_custom_pi_session_metadata_is_not_reinterpreted_as_native_pi(tmp_path, store):
    registry = ProviderRegistry()
    template = registry.get("pi")
    support = replace(template.session_support, metadata_mode="claude_stream_json_stdout")
    registry.register(replace(template, name="custom", session_support=support))
    executor = ProviderExecutor(tmp_path, registry)
    invocation, error = executor.prepare_invocation("custom", ProviderParams(), {}, prompt_content="next",
        provider_call_policy={"model": "test"},
        session_request=ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id=SID))
    assert error is None and invocation.command[-2:] == ["--session", SID]
    assert not continues_sessions(registry.get("custom"))
