"""Native Pi TUI lifecycle and public two-turn handoff, using closed-path stand-ins."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.workflow.evaluated import interactive_turns as turns
from tests.test_provider_pi_sessions import (HEADER, SID, HEAD, CALL, assistant, install, requests, user, write_native)


def test_pi_interactive_launch_is_native_tty_with_pinned_history_and_optional_effort(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    invocation, error = executor.prepare_interactive_invocation(provider_name="pi", params={}, context={},
        prompt_content="perform this task", invocation_id="test", member_id="task", attempt_scope_key="test",
        attempt_ordinal=0, cwd=tmp_path, provider_call_policy={"model": "test-model", "effort": "high"},
        session_id=SID, task_turn=True)
    assert error is None
    command = invocation.resolved_command
    assert command[0] == "pi" and command[command.index("--session-id") + 1] == SID
    assert not ({"-p", "--mode", "--no-session"} & set(command))
    assert command[command.index("--thinking") + 1] == "high"
    assert "--no-extensions" in command
    assert "-e" in command and Path(command[command.index("-e") + 1]).is_file()


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    obj = turns._PiReader(dict(os.environ), SID, tmp_path, time.time())
    obj.prepare(tmp_path)
    return obj


def lifecycle(reader, event_kind, **values):
    path = Path(reader.tui_env["ORCHESTRATOR_PI_INTERACTIVE_EVENTS"])
    with path.open("a") as out:
        out.write(json.dumps({"version": 1, "kind": event_kind, "session_id": SID, "file": None, **values}) + "\n")


def transcript(reader, rows=None):
    return write_native(Path(reader.env["PI_CODING_AGENT_DIR"]) / "sessions",
        rows or [HEADER, user("u1", None, "task"), assistant("a1", "u1")])


def test_pi_reader_requires_start_and_settled_even_with_completed_native_file(reader):
    transcript(reader)
    lifecycle(reader, "session_start", reason="startup")
    reader.read(0)
    assert not reader.taken()
    lifecycle(reader, "start")
    reader.read(0)
    reader.read_live(0, 10)
    assert reader.taken() and not reader.quiet(100)
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 101)
    assert not reader.quiet(102)
    assert reader.quiet(105) and reader.ended_before_exit()


def test_pi_reader_task_start_before_lazy_session_file_prevents_fallback(reader):
    lifecycle(reader, "start")
    reader.read(0)
    assert reader.taken() and reader.taken_after_end()
    assert not reader.ended_before_exit()


def test_pi_reader_settled_does_not_finish_open_or_failed_native_head(reader):
    transcript(reader, [HEADER, user("u1", None), assistant("a1", "u1", "error")])
    lifecycle(reader, "start")
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 1)
    assert not reader.quiet(100) and not reader.ended_before_exit()


def test_pi_reader_followup_restarts_quiet_and_counts_only_user_text_and_models(reader):
    transcript(reader)
    lifecycle(reader, "start")
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 1)
    lifecycle(reader, "start")
    reader.read(0)
    reader.read_live(0, 10)
    assert not reader.quiet(20)
    rows = [HEADER, user("u1", None, "task"), assistant("a1", "u1"), user("u2", "a1", "operator text"),
            assistant("a2", "u2")]
    rows[-1]["message"]["model"] = "changed-model"
    transcript(reader, rows)
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 21)
    assert reader.quiet(25) and reader.typed_lines() == ("operator text",)
    assert reader.facts()["typed"] == 1 and reader.facts()["models"] == ["changed-model"]
    reader.restart_quiet()
    assert not reader.quiet(100)


@pytest.mark.parametrize("kind, values", [("session_start", {"session_id": "22222222-2222-4222-8222-222222222222"}),
    ("session_start", {"reason": "resume"}), ("session_tree", {})])
def test_pi_reader_latches_session_switch_even_if_operator_returns(reader, kind, values):
    transcript(reader)
    lifecycle(reader, "start")
    lifecycle(reader, kind, **values)
    lifecycle(reader, "session_start", reason="startup")
    reader.read(0)
    assert reader.switched()


TUI = r'''import json, os, sys, time, uuid
from pathlib import Path
if "-p" not in sys.argv and "--mode" not in sys.argv:
    argv = sys.argv[1:]
    assert sys.stdin.isatty() and sys.stdout.isatty()
    sid = argv[argv.index("--session-id") + 1]
    root = Path(argv[argv.index("--session-dir") + 1])
    path = root / ("2026-12-13T00-00-00Z_" + sid + ".jsonl")
    events = Path(os.environ["ORCHESTRATOR_PI_INTERACTIVE_EVENTS"])
    log = Path(os.environ["PI_LOG"])
    with log.open("a") as out:
        out.write(json.dumps({"argv": argv, "sid": sid, "path": str(path), "tty": True}) + "\n")
    mode = os.environ.get("PI_TUI_MODE", "ok")
    def event(kind, **values):
        with events.open("a") as out:
            out.write(json.dumps({"version": 1, "kind": kind, "session_id": sid, "file": str(path), **values}) + "\n")
    event("session_start", reason="startup")
    if mode == "not-taken":
        sys.exit(0)
    event("start")
    if mode == "exit-after-start":
        sys.exit(1)
    if mode == "block":
        time.sleep(120)
    if mode == "switch":
        event("session_start", session_id=str(uuid.uuid4()), reason="new")
        time.sleep(120)
    rows = [{"type": "session", "version": 3, "id": sid, "cwd": str(Path.cwd())}]
    def native(role, content):
        message = {"role": role, "content": content}
        if role == "assistant":
            message.update(stopReason="stop", model="test-model")
        rows.append({"id": str(uuid.uuid4())[:8], "parentId": rows[-1]["id"] if len(rows) > 1 else None,
                     "type": "message", "message": message})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    native("user", next(word for word in argv if "TASK-NONCE" in word))
    native("assistant", [{"type": "text", "text": "done"}])
    event("settled", idle=True, pending=False)
    for line in sys.stdin:
        event("start")
        native("user", line.strip())
        native("assistant", [{"type": "text", "text": "followup done"}])
        event("settled", idle=True, pending=False)
    sys.exit(0)
'''


@pytest.fixture
def tui(tmp_path, monkeypatch):
    from tests.test_provider_pi_sessions import STANDIN
    source = HEAD + '(defworkflow run ((task String)) -> Result ' + CALL.replace("OPTIONS", ":delivery :two-turn") + '))'
    argv = install(tmp_path, monkeypatch, source, [{}, {"result": {"ok": "bad"}}, {}])
    argv[-1] = "task=TASK-NONCE perform work"
    executable = tmp_path / "bin" / "pi"
    executable.write_text(f"#!{sys.executable}\n" + TUI + STANDIN)
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    processes = []
    def start(mode="ok", options=("--chat",)):
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1]), "PI_TUI_MODE": mode}
        process = subprocess.Popen([sys.executable, "-m", "orchestrator", "run", *options, *argv],
            cwd=tmp_path, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        processes.append(process)
        return process
    yield SimpleNamespace(root=tmp_path, start=start)
    for process in processes:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=30)
    for path in tmp_path.rglob("interactive.json"):
        terminal = turns.recorded_terminal(path.read_bytes())
        if terminal:
            subprocess.run(terminal.stop.split(), capture_output=True, timeout=10)


def wait_for(function, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = function()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError("timed out waiting for stand-in")


def attempt(root):
    return next(root.glob(".orchestrate/runs/*/effects/**/interactive.json")).parent


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_public_chat_tui_and_closed_contract_correction_use_same_uuid(tui):
    process = tui.start()
    stdout, stderr = process.communicate(timeout=45)
    assert process.returncode == 0, stderr
    task, contract, correction = requests(tui.root)
    assert task["tty"] and len({row["sid"] for row in (task, contract, correction)}) == 1
    assert all(row["argv"][row["argv"].index("--session") + 1] == task["path"] for row in (contract, correction))
    directory = attempt(tui.root)
    assert json.loads((directory / "interactive-turn.json").read_text())["ended"] == "idle"
    assert (directory / "session.jsonl").stat().st_mode & 0o777 == 0o600
    record = json.loads((directory / "interactive.json").read_text())
    socket = turns.TRANSPORT_ROOT / record["reservation"]["namespace"] / "tmux.sock"
    assert subprocess.run(["tmux", "-S", str(socket), "list-sessions"], capture_output=True).returncode != 0


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
@pytest.mark.parametrize("mode, expected", [("exit-after-start", "interactive_client_exited"),
    ("switch", "interactive_session_switched"), ("block", "provider_timeout")])
def test_public_taken_tui_failure_never_relaunches_task_and_cleans_tmux(tui, mode, expected):
    if mode == "block":
        source = tui.root / "main.orc"
        source.write_text(source.read_text().replace(":timeout-sec 60", ":timeout-sec 4"))
    process = tui.start(mode)
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 1, stderr
    assert len(requests(tui.root)) == 1
    directory = attempt(tui.root)
    root = next(tui.root.glob(".orchestrate/runs/*"))
    failures = [json.loads(line)["code"] for line in (root / "memo.jsonl").read_text().splitlines()
                if json.loads(line)["record"] == "failed"]
    assert failures == [expected]
    record = json.loads((directory / "interactive.json").read_text())
    socket = turns.TRANSPORT_ROOT / record["reservation"]["namespace"] / "tmux.sock"
    assert subprocess.run(["tmux", "-S", str(socket), "list-sessions"], capture_output=True).returncode != 0


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_public_not_taken_tui_falls_back_once_before_result_contract(tui):
    process = tui.start("not-taken", options=("--chat",))
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 0, stderr
    task, fallback, correction = requests(tui.root)
    assert task["tty"] and "--session" not in fallback["argv"]
    assert fallback["argv"][fallback["argv"].index("--mode") + 1] == "rpc"
    assert correction["argv"][correction["argv"].index("--mode") + 1] == "json"
    assert fallback["sid"] == correction["sid"] and task["sid"] != fallback["sid"]
    assert "interactive_task_not_taken" in stdout + stderr


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_public_tui_writable_hold_typed_activity_browser_discovery_and_cancellation(tui):
    from tests.test_workflow_evaluated_interactive_turn import _attach, _drained
    from tests.test_dashboard_chat_tab import _tab, chat
    from orchestrator.workflow.evaluated.views import load_evaluated_view
    process = tui.start()
    directory = wait_for(lambda: next(tui.root.glob(".orchestrate/runs/*/effects/**/interactive.json"), None)).parent
    record = json.loads((directory / "interactive.json").read_text())
    socket = turns.TRANSPORT_ROOT / record["reservation"]["namespace"] / "tmux.sock"
    wait_for(lambda: turns.WINDOW in subprocess.run(["tmux", "-S", str(socket), "list-windows", "-F", "#{window_name}"],
                                                   capture_output=True, text=True).stdout)
    client, primary = _attach(record, read_only=False)
    os.set_blocking(primary, False)
    try:
        wait_for(lambda: _drained(primary) and turns.HELD_NOTE in (directory / "activity.txt").read_text())
        root = next(tui.root.glob(".orchestrate/runs/*"))
        identity = next(iter(load_evaluated_view(root)["steps"]))
        panel = chat(_tab(tui.root, root, identity))
        assert panel["reasons"] == ["interactive"]
        assert any(command[:3] == ["tmux", "-S", str(socket)] for command in panel["commands"])
        subprocess.run(["tmux", "-S", str(socket), "send-keys", "-t", record["reservation"]["namespace"],
                        "-l", "--", "operator followup"], check=True)
        subprocess.run(["tmux", "-S", str(socket), "send-keys", "-t", record["reservation"]["namespace"], "Enter"], check=True)
        wait_for(lambda: _drained(primary) and "Operator (terminal): operator followup" in (directory / "activity.txt").read_text())
        until = time.monotonic() + 4
        while time.monotonic() < until:
            _drained(primary)
            time.sleep(.1)
        assert process.poll() is None and len(requests(tui.root)) == 1
    finally:
        client.terminate()
        client.wait(timeout=10)
        os.close(primary)
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 0, stderr
    assert json.loads((directory / "interactive-turn.json").read_text())["typed"] == 1
    assert turns.RELEASED_NOTE in (directory / "activity.txt").read_text()


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_public_signal_cancels_tui_and_keeps_resumable_failure(tui):
    process = tui.start("block")
    wait_for(lambda: len(requests(tui.root)) == 1)
    process.send_signal(signal.SIGINT)
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 130 and "resume" in stderr
    assert len(requests(tui.root)) == 1
    assert json.loads((attempt(tui.root) / "interactive-turn.json").read_text())["ended"] == "signal"


@pytest.mark.parametrize("mutation", [{"version": 99}, {"kind": "future-event"}])
def test_pi_reader_unknown_lifecycle_refuses_instead_of_assuming_idle(reader, mutation):
    lifecycle(reader, "start", **mutation)
    with pytest.raises(turns.InteractiveTurnError) as error:
        reader.read(0)
    assert error.value.code == "interactive_store_unreadable"


def test_pi_reader_ambiguous_native_uuid_refuses(reader):
    path = transcript(reader)
    second = path.parent / "other" / path.name
    second.parent.mkdir()
    second.write_bytes(path.read_bytes())
    lifecycle(reader, "start")
    with pytest.raises(turns.InteractiveTurnError) as error:
        reader.read(0)
    assert error.value.code == "interactive_store_unreadable"


def test_pi_interactive_invalid_effort_refuses_before_terminal_preparation(tmp_path):
    invocation, error = ProviderExecutor(tmp_path, ProviderRegistry()).prepare_interactive_invocation(
        provider_name="pi", params={}, context={}, prompt_content="perform this task", invocation_id="test",
        member_id="task", attempt_scope_key="test", attempt_ordinal=0, cwd=tmp_path,
        provider_call_policy={"model": "test-model", "effort": "unknown"}, session_id=SID, task_turn=True)
    assert invocation is None and error["type"] == "provider_policy_invalid"


def test_packaged_pi_extension_emits_only_bounded_lifecycle(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node unavailable")
    from importlib.resources import files

    extension = files("orchestrator.providers.pi") / "pi_interactive_extension.mjs"
    events = tmp_path / "events.jsonl"
    script = '''
      const {default: install} = await import(process.argv[1]);
      const handlers = {};
      install({on: (kind, handler) => handlers[kind] = handler});
      const ctx = {sessionManager: {getSessionId: () => process.argv[2], getSessionFile: () => "/native.jsonl"},
                   isIdle: () => true, hasPendingMessages: () => false};
      handlers.session_start({reason: "startup", secret: "PRIVATE"}, ctx);
      handlers.before_agent_start({prompt: "PRIVATE"}, ctx);
      handlers.agent_settled({messages: [{content: "PRIVATE"}]}, ctx);
      handlers.session_before_compact({preparation: "PRIVATE"}, ctx);
      handlers.session_compact({compactionEntry: "PRIVATE"}, ctx);
      handlers.session_shutdown({reason: "quit"}, ctx);
    '''
    from tests.agent_session_shims import closed_path
    result = subprocess.run([node, "--input-type=module", "-e", script, str(extension), SID],
        env={"PATH": closed_path(tmp_path), "ORCHESTRATOR_PI_INTERACTIVE_EVENTS": str(events)},
        text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert [row["kind"] for row in rows] == ["session_start", "start", "settled", "busy", "settled", "session_shutdown"]
    assert rows[2] == {"version": 1, "kind": "settled", "session_id": SID, "file": "/native.jsonl",
                       "idle": True, "pending": False}
    assert "PRIVATE" not in events.read_text() and events.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("field, command", [("resolved_command", ("", "arg")), ("resolved_command", ("pi", "bad\0arg")),
    ("resolved_command", ("pi", 1)), ("pre_prompt_command", ("", "${PROMPT}")),
    ("pre_prompt_command", ("pi", "\0", "${PROMPT}")), ("pre_prompt_command", ("pi", 1, "${PROMPT}"))])
def test_interactive_empty_arguments_preserve_executable_and_nul_validation(tmp_path, field, command):
    from orchestrator.providers.interactive_terminal import InteractiveMemberInvocation
    kwargs = {"invocation_id": "i", "member_id": "m", "attempt_scope_key": "s", "attempt_ordinal": 0,
              "resolved_command": ("pi", "--system-prompt", "", "task"), "cwd": tmp_path, "env": {}, "support": None}
    kwargs[field] = command
    with pytest.raises(ValueError):
        InteractiveMemberInvocation(**kwargs)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_pi_dashboard_closed_continue_forks_uuid_with_pinned_root(tui):
    from orchestrator.dashboard.commands import _continue
    from orchestrator.dashboard.terminal import session_id, MEANING
    from orchestrator.workflow.evaluated.views import load_evaluated_view
    process = tui.start()
    stdout, stderr = process.communicate(timeout=30)
    assert process.returncode == 0, stderr
    root = next(tui.root.glob(".orchestrate/runs/*"))
    payload = next(iter(load_evaluated_view(root, describe=True)["steps"].values()))
    command = _continue(tui.root, root, payload)
    assert command.argv[:3] == ["pi", "--fork", requests(tui.root)[0]["path"]]
    assert command.argv[-2:] == ["--session-dir", str(tui.root / "agent" / "sessions")]
    assert "--no-extensions" in command.argv and command.warnings == [] and "pi" in MEANING
    assert session_id(command.argv) == requests(tui.root)[0]["path"]
    stdout_file = root / Path(payload["result_path"]).with_name("stdout.txt")
    stdout_file.write_text(json.dumps({"type": "session", "id": "--unsafe"}) + "\n")
    assert _continue(tui.root, root, payload) is None


def test_pi_reader_partial_native_append_waits_for_next_complete_row(reader):
    path = transcript(reader)
    lifecycle(reader, "start")
    lifecycle(reader, "settled", idle=True, pending=False)
    with path.open("ab") as out:
        out.write(b'{"type":')
    reader.read(0)
    reader.read_live(0, 1)
    assert not reader.quiet(10)


def test_pi_reader_final_record_reads_typed_rows_written_during_hangup(reader):
    transcript(reader)
    lifecycle(reader, "start")
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    transcript(reader, [HEADER, user("u1", None), assistant("a1", "u1"), user("u2", "a1", "late user")])
    assert reader.session_file() is not None
    assert reader.facts()["typed"] == 1


def test_dashboard_pi_joined_launches_require_settlement_and_one_uuid():
    from orchestrator.dashboard.commands import _session_id
    message = {"role": "assistant", "content": [{"type": "text", "text": "done"}], "stopReason": "stop"}
    events = [HEADER, {"type": "agent_start"}, {"type": "message_start", "message": {"role": "assistant"}},
              {"type": "message_end", "message": message}, {"type": "agent_end"}, {"type": "agent_settled"}]
    frame = b"".join(json.dumps(row).encode() + b"\n" for row in events)
    assert _session_id(frame + frame, "pi_json_stdout") == SID
    assert _session_id(frame.replace(b'"agent_settled"', b'"agent_unknown"') + frame, "pi_json_stdout") is None
    assert _session_id(frame + frame.replace(SID.encode(), b"22222222-2222-4222-8222-222222222222"), "pi_json_stdout") is None


@pytest.fixture
def pi_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "agent"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    root = tmp_path / ".orchestrate" / "runs" / "run"
    attempt = root / "effects" / "call" / "attempt-1"
    attempt.mkdir(parents=True)
    (attempt / "stdout.txt").write_text(json.dumps(HEADER) + "\n")
    return SimpleNamespace(workspace=tmp_path, run=root, native=tmp_path / "agent" / "sessions",
        payload={"call": {"provider": "pi"}, "result_path": "effects/call/attempt-1/result.json"})


def test_dashboard_pi_ephemeral_session_header_offers_no_continue(pi_dashboard):
    from orchestrator.dashboard.commands import chat_state
    case = pi_dashboard
    payload = {**case.payload, "effect_class": "provider"}
    assert chat_state(case.workspace, case.run, payload, live=False) == ("no_session_id", [])


@pytest.mark.parametrize("state", ["nested", "ambiguous", "open", "wrong-id", "empty"])
def test_dashboard_pi_native_continue_requires_exact_checked_completed_head(pi_dashboard, state):
    from orchestrator.dashboard.commands import _continue
    case = pi_dashboard
    rows = [HEADER, user("u1", None), assistant("a1", "u1")]
    path = write_native(case.native / "nested" / "project", rows)
    if state == "ambiguous":
        write_native(case.native / "duplicate", rows)
    elif state == "open":
        write_native(path.parent, [*rows, user("u2", "a1")])
    elif state == "wrong-id":
        write_native(path.parent, [{**HEADER, "id": "22222222-2222-4222-8222-222222222222"}, *rows[1:]])
    elif state == "empty":
        write_native(path.parent, [HEADER])
    command = _continue(case.workspace, case.run, case.payload)
    if state == "nested":
        assert command.argv[:3] == ["pi", "--fork", str(path.absolute())]
        from orchestrator.dashboard.terminal import _continued
        browser_command, directory, name, outside = _continued(
            SimpleNamespace(workspace_root=case.workspace), case.run.name, "call", "call_ended", [command])
        assert browser_command.argv[:3] == ["pi", "--fork", str(path.absolute())]
        assert directory == case.workspace and name.startswith("orc-chat-") and not outside
    else:
        assert command is None


def test_pi_reader_manual_compaction_cannot_reuse_previous_settlement(reader):
    transcript(reader)
    lifecycle(reader, "start")
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 1)
    assert reader.quiet(5)
    lifecycle(reader, "busy")
    reader.read(0)
    reader.read_live(0, 10)
    assert not reader.quiet(100)
    lifecycle(reader, "settled", idle=True, pending=False)
    reader.read(0)
    reader.read_live(0, 101)
    assert reader.quiet(105)
