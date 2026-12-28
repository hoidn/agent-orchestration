"""Exercise release recovery through the CLI on copies of frozen prior-build runs."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic, sleep

import pytest

import orchestrator
from tests.agent_session_shims import closed_path


FIXTURES = Path(__file__).parent / "fixtures" / "release_recovery"
SEED = "workflow:recovery::run / seed"
FINISH = "workflow:recovery::run / finish"


def _restore(tmp_path: Path, scenario: str) -> tuple[Path, Path]:
    fixture = FIXTURES / scenario
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES / "source", workspace)
    if scenario.startswith("2."):
        source = workspace / "recovery.orc"
        text = source.read_text(encoding="utf-8")
        source.write_text(text.replace('(:target-dsl "2.40")', f'(:target-dsl "{scenario}")'), encoding="utf-8")
    runs = workspace / ".orchestrate" / "runs"
    shutil.copytree(fixture / "runs", runs)
    shutil.copyfile(fixture / "dispatches.txt", workspace / "dispatches.txt")
    (run,) = runs.iterdir()
    return workspace, run


def _environment(workspace: Path) -> dict[str, str]:
    guard_log = os.environ.get("ORC_TEST_PROVIDER_GUARD_LOG")
    return {
        "PATH": closed_path(Path(guard_log).parent / "bin") if guard_log else closed_path(),
        "HOME": str(workspace.parent),
        "PYTHONPATH": str(Path(orchestrator.__file__).resolve().parents[1]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_CURRENT_TEST": os.environ.get("PYTEST_CURRENT_TEST", ""),
    }


def _cli(workspace: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "orchestrator", *args],
        cwd=workspace,
        env=_environment(workspace),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=20,
    )


def _current_run(tmp_path: Path, scenario: str) -> tuple[Path, Path]:
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURES / "source", workspace)
    source = workspace / "recovery.orc"
    source.write_text(source.read_text().replace('(:target-dsl "2.40")', '(:target-dsl "2.41")'))
    args = ("run", "recovery.orc", "--command-boundaries-file", "commands.json",
            "--input", f"scenario={scenario}", "--no-chat")
    if scenario == "interrupted":
        with subprocess.Popen([sys.executable, "-m", "orchestrator", *args], cwd=workspace,
                              env=_environment(workspace), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            try:
                deadline = monotonic() + 15
                dispatches = workspace / "dispatches.txt"
                while not dispatches.exists() or "finish attempt-1" not in dispatches.read_text():
                    assert monotonic() < deadline and proc.poll() is None
                    sleep(.02)
            finally:
                proc.terminate()
                _, stderr = proc.communicate(timeout=20)
            assert proc.returncode == 143, stderr
    else:
        result = _cli(workspace, *args)
        assert result.returncode == (1 if scenario == "failed" else 0), result.stderr
    (run,) = (workspace / ".orchestrate/runs").iterdir()
    return workspace, run


def _snapshot(root: Path, *, ignore_workspace_locks: bool = False) -> dict[Path, tuple[bytes, int] | None]:
    locks = {root / ".orchestrate" / name for name in ("workspace.lock", "workspace.guard")}
    return {
        path.relative_to(root): (path.read_bytes(), path.stat().st_mtime_ns) if path.is_file() else None
        for path in root.rglob("*")
        if not ignore_workspace_locks or path not in locks
    }


def _read_report(workspace: Path, run: Path) -> dict:
    before = _snapshot(workspace)
    result = _cli(workspace, "report", "--run-id", run.name, "--format", "json")
    assert result.returncode == 0, result.stderr
    assert _snapshot(workspace) == before
    return json.loads(result.stdout)["run"]


@pytest.mark.parametrize("scenario", ["completed", "interrupted", "failed"])
def test_current_run_can_be_read_and_resumed(tmp_path: Path, scenario: str) -> None:
    workspace, run = _current_run(tmp_path, scenario)
    original_report = _read_report(workspace, run)
    assert original_report["run_id"] == run.name
    assert original_report["status"] == scenario
    if scenario == "failed":
        assert original_report["error"]["code"] == "command_exit_nonzero"

    dispatches = workspace / "dispatches.txt"
    memo = run / "memo.jsonl"
    original_run = _snapshot(run)
    original_dispatches = dispatches.read_text(encoding="utf-8")
    original_memo = memo.read_bytes()
    assert original_dispatches == "seed attempt-1\nfinish attempt-1\n"

    resumed = _cli(workspace, "resume", run.name, "--no-chat")
    assert resumed.returncode == 0, resumed.stderr
    assert json.loads(resumed.stdout) == 12
    if scenario == "completed":
        assert _snapshot(run) == original_run
        assert dispatches.read_text(encoding="utf-8") == original_dispatches
    else:
        assert dispatches.read_text(encoding="utf-8") == original_dispatches + "finish attempt-2\n"
        assert memo.read_bytes().startswith(original_memo)
        rows = [json.loads(line) for line in memo.read_bytes().splitlines()]
        commits = [row for row in rows if row["record"] == "committed"]
        assert [(row["identity"], row["attempt"]) for row in commits] == [(SEED, 1), (FINISH, 2)]
        assert commits[1]["depends_on"] == [SEED]
        assert (run / commits[0]["result_path"]).read_text(encoding="utf-8") == "7"

    final_report = _read_report(workspace, run)
    assert final_report["status"] == "completed"
    assert final_report["workflow_outputs"] == 12


@pytest.mark.parametrize("flags", [(), ("--accept-changes",)])
def test_changed_run_requires_explicit_migration_plan(tmp_path: Path, flags: tuple[str, ...]) -> None:
    workspace, run = _current_run(tmp_path, "interrupted")
    source = workspace / "recovery.orc"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace("      finish)))", "      (+ finish 1))))"), encoding="utf-8")
    before = _snapshot(workspace, ignore_workspace_locks=True)

    refused = _cli(workspace, "resume", run.name, "--no-chat", *flags)

    assert refused.returncode == 2, refused.stderr
    assert "[resume_program_changed]" in refused.stderr
    assert "--accept-changes=" in refused.stderr
    assert _snapshot(workspace, ignore_workspace_locks=True) == before


@pytest.mark.parametrize("target", ["2.35", "2.36", "2.37", "2.38", "2.39"])
def test_retired_target_is_read_only(tmp_path: Path, target: str) -> None:
    workspace, run = _restore(tmp_path, target)
    _check_retired(workspace, run, target, "completed", "v0.2.1")


@pytest.mark.parametrize("scenario", ["completed", "interrupted", "failed"])
def test_prior_release_run_is_read_only(tmp_path: Path, scenario: str) -> None:
    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.dashboard.server import DashboardApp
    from orchestrator.state import StateManager

    workspace, run = _restore(tmp_path, scenario)
    tag = "archive/last-2.40-b014f8486"
    _check_retired(workspace, run, "2.40", scenario, tag)
    before = _snapshot(workspace)
    assert StateManager(workspace, run.name).load().status == scenario
    dashboard = DashboardApp(RunScanner([workspace]))
    for path in ("/runs", f"/runs/w0/{run.name}"):
        response = dashboard.handle("GET", path)
        assert response.status == 200 and run.name.encode() in response.body
        assert scenario.encode() in response.body
        assert f"resume {run.name}".encode() not in response.body
        assert f"invalidate {run.name}".encode() not in response.body
    config = tmp_path / "monitor.json"
    config.write_text(json.dumps({
        "workspaces": [{"name": "repo", "path": str(workspace)}],
        "monitor": {"poll_interval_seconds": 1, "stale_after_seconds": 300},
        "email": {"backend": "smtp", "from": "monitor@example.com", "to": ["user@example.com"],
                  "smtp_host": "smtp.example.com"},
    }))
    monitor = _cli(workspace, "monitor", "--config", str(config), "--once", "--dry-run",
                   "--ledger", str(tmp_path / "ledger"))
    assert monitor.returncode == 0, monitor.stderr
    assert tag in monitor.stdout and f"resume {run.name}" not in monitor.stdout
    assert _snapshot(workspace) == before


def _check_retired(workspace: Path, run: Path, target: str, scenario: str, tag: str) -> None:
    report = _read_report(workspace, run)
    assert report["run_id"] == run.name
    assert report["status"] == scenario
    if scenario == "completed":
        assert report["workflow_outputs"] == 12
    if scenario == "failed":
        assert report["error"]["code"] == "command_exit_nonzero"
    before = _snapshot(workspace)
    commands = [
        ("resume", run.name),
        ("resume", run.name, "--force-restart"),
        ("resume", run.name, "--accept-changes"),
        ("resume", run.name, "--accept-changes=plan-00000000-00000000-00000000-00000000"),
        ("invalidate", run.name, SEED),
        ("input", "answer", run.name, "missing-request", "--by", "fixture", "--value", "true"),
        ("input", "cancel", run.name, "missing-request", "--by", "fixture"),
        ("repl", "--run-id", run.name),
        ("repl", "missing.orc", "--run-id", run.name),
    ]
    if target == "2.40":
        commands.extend([
            ("message", run.name, "ignored"),
            ("live", "steer", run.name, "ignored", "--stdin"),
            ("fork", run.name, "--at", SEED, "--snapshots", "../snapshots", "--into", "../fork", "--rerun"),
            ("tune", run.name, "--snapshots", "../snapshots", "--candidates", "missing.json", "--out", "../out"),
        ])
    for command in commands:
        refused = _cli(workspace, *command)
        assert refused.returncode == 2, (command, refused.stderr)
        assert "[run_target_retired]" in refused.stderr
        assert target in refused.stderr
        assert tag in refused.stderr
        assert _snapshot(workspace) == before


def test_old_active_writer_refuses_edits_and_messages(tmp_path, monkeypatch, capsys):
    from orchestrator.cli.commands import join, live_edit, repl
    from orchestrator.dashboard.commands import chat_state
    from orchestrator.workflow.evaluated import live_control, live_sessions, operator_messages, views
    from orchestrator.workflow.evaluated.authority import RunTargetRetiredError

    workspace, run = _restore(tmp_path, "interrupted")
    before = _snapshot(workspace)
    with (run / "run.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _check_active_writer(workspace, run, monkeypatch, live_control, live_sessions, live_edit)
        with pytest.raises(repl.ReplRefusal, match="archive/last-2.40-b014f8486"):
            repl._dispatch(repl.ReplSession(workspace, None), f":attach {run.name}")
        reason, commands = chat_state(workspace, run, {"managed": True, "selection": "sel-" + "a" * 64}, live=True)
        assert reason and not commands
        row = views.load_evaluated_view(run)["steps"][FINISH]
        messages = run / Path(row["result_path"]).parent / "messages"
        messages.mkdir()
        assert operator_messages.open_for_delivery(run, row) is None
        _check_message_post(workspace, run)
        messages.rmdir()
        monkeypatch.setattr(views, "attempt_terminal", lambda _: object())
        monkeypatch.setattr(views, "turn_ended", lambda _: False)
        assert views.live_terminal(run, dict(row, status="running")) == {}
        nav = join.Navigator(run, workspace, None, 0)
        nav.refresh(force=True)
        nav.dispatch("help")
        output = capsys.readouterr().out
        assert "exchange" in output
        assert all(action not in output for action in ("steer TEXT", "confirm TOKEN", "fork opens", "converse TEXT"))
        with pytest.raises(RunTargetRetiredError):
            with live_control.edit_client(run, "a" * 64, "hold"):
                pytest.fail("opened an edit socket")
    assert _snapshot(workspace) == before


def _check_message_post(workspace, run):
    from email.message import Message
    from io import BytesIO
    from urllib.parse import quote, urlencode

    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.dashboard.server import DashboardApp, WriteAccess

    app = DashboardApp(RunScanner([workspace]), write=WriteAccess("fixture", "127.0.0.1", 8701))
    path = f"/runs/w0/{run.name}"
    response = app.handle("GET", f"{path}?step={quote(FINISH, safe='')}&tab=chat")
    assert response.status == 200 and b"/chat/messages" not in response.body
    token = app.write.token("w0", run.name, FINISH, "1")
    data = urlencode(dict(step=FINISH, attempt="1", token=token, text="ignored")).encode()
    headers = Message()
    headers["Origin"] = "http://127.0.0.1:8701"
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    headers["Content-Length"] = str(len(data))
    response = app.post(f"{path}/chat/messages", headers, BytesIO(data).read)
    assert response.status == 303 and "refused=" in response.headers["Location"]


def _check_active_writer(workspace, run, monkeypatch, live_control, live_sessions, live_edit):
    from orchestrator.workflow.evaluated.authority import RunTargetRetiredError

    def unexpected(*args, **kwargs):
        pytest.fail("contacted the retired writer")
    monkeypatch.setattr(live_control, "_connected", unexpected)
    monkeypatch.setattr(live_control, "_exchange", unexpected)
    command = live_control.Control("a" * 64, "nonce", "steer", "old-key", "ignored")
    with pytest.raises(RunTargetRetiredError):
        live_control.submit(run, command, selection=True)
    monkeypatch.setattr(live_sessions, "_edit_sources", unexpected)
    with live_sessions._inspection(run, workspace, controls=True, edits=True) as (capture, view):
        assert capture.active and view.status == "running"
        assert all(node.actions == {"inspect"} for node in view.nodes)
        assert live_edit.generation(capture, workspace) is None
        assert live_control.selection_generation(capture, workspace) is None
    refused = _cli(workspace, "resume", run.name, "--accept-changes")
    assert refused.returncode == 2 and "[run_target_retired]" in refused.stderr


def test_retired_writer_grant_is_inspection_only(tmp_path, monkeypatch):
    from dataclasses import replace

    from orchestrator.cli.commands import live_edit
    from orchestrator.workflow.evaluated import live_control, live_sessions
    from orchestrator.workflow.evaluated.live_interaction import LiveMemo, RequestState, TurnKey
    from orchestrator.workflow.evaluated.memo_reducer import JournalEntry

    workspace, run = _restore(tmp_path, "interrupted")
    before = _snapshot(workspace)
    with live_sessions._inspection(run, workspace) as (capture, history):
        # Simulate a writer response at the projection boundary using the checked 2.40 authority.
        # No synthetic service rows are persisted or passed to the journal reader.
        live = LiveMemo()
        live.scopes["scope"] = JournalEntry(1, 2, {"agent": "lead"})
        lead = live_sessions.Node("key", "lead", history.revision, None, "lead", "running", identity="scope")
        turn = TurnKey("run", "revision", FINISH, FINISH, 1, 0, "native-turn")
        live.bindings[(FINISH, 1)] = turn
        live.routes[(FINISH, 1)] = ("codex",)
        question = {"id": "choice", "prompt": "Choose one.", "options": ["yes", "no"], "free_text": False}
        live.requests[(turn, "request")] = RequestState(JournalEntry(2, 3, {
            "version": 1, "questions": [question], "deadline": 999.0, "route": ["pi"],
        }))
        attempt = live_sessions.Node("attempt-key", "attempt", history.revision, None, "worker", "running",
                                     identity=FINISH, attempt=1)
        history = replace(history, nodes=(lead, attempt))
        snapshot = replace(capture.snapshot, live=live)
        capture = replace(capture, snapshot=snapshot, active=True,
                          authority=replace(capture.authority, source_bundle=object()))
        generation = "a" * 64
        targets = live_control._Targets(snapshot, history, generation)
        turn_key, = targets.turns
        request_key, = targets.requests
        scope_key, = targets.scopes
        rights = dict(generation=generation, allowed=[turn_key, request_key, scope_key], statuses={scope_key: "idle"},
                      chat=True, editable=True, workspace=live_control._digest(str(workspace)))
        monkeypatch.setattr(live_control, "_exchange", lambda files, **message: rights)
        report = live_control.report_live(capture, capture.files, history=history, workspace=workspace)
        turn_row, = report["turns"]
        request_row, = report["requests"]
        scope, = report["scopes"]
        assert turn_row["key"] == turn_key and turn_row["status"] == "running" and not turn_row["actions"]
        assert request_row["key"] == request_key and request_row["delivery"] == "open" and not request_row["actions"]
        assert request_row["questions"] == [question]
        assert scope["key"] == scope_key and scope["scope"] == "scope" and scope["status"] == "idle"
        assert not scope["actions"]
        assert {row["write_exclusion"] for row in (turn_row, request_row, scope)} == {
            "Inspection only for this retired target"
        }
        assert report["generation"] is None and "archive/last-2.40-b014f8486" in report["recovery"]
        assert live_edit.generation(capture, workspace) is None
        assert live_control.selection_generation(capture, workspace) is None
    assert _snapshot(workspace) == before


def test_retired_recovery_notices_and_review(tmp_path):
    from orchestrator.cli.earlier_run import earlier_run_lines
    from orchestrator.monitor.messages import render_event_email
    from orchestrator.monitor.models import EmailConfig, MonitorConfig, MonitorEvent, MonitorEventKind, MonitorRun
    from orchestrator.monitor.models import MonitorTiming, MonitorWorkspace
    from orchestrator.workflow.evaluated.views import load_evaluated_view

    workspace, run = _restore(tmp_path, "interrupted")
    (workspace / "review.json").write_text('{"prompts":true}')
    before = _snapshot(workspace)
    assert not earlier_run_lines(run.parent, run_id="new", workflow_file="recovery.orc", entry_workflow=None,
                                 program_digest="new", workspace=str(workspace), state_dir=None, launcher="orc")
    state = load_evaluated_view(run)
    state["pending_host_input"] = {"request_id": "approval"}
    monitor = MonitorWorkspace(name="repo", path=workspace)
    config = MonitorConfig((monitor,), MonitorTiming(), EmailConfig(
        backend="smtp", from_address="monitor@example.com", to=("user@example.com",), smtp_host="smtp.example.com"))
    event = MonitorEvent(MonitorEventKind.SUSPENDED, MonitorRun(monitor, run.name, run, run / "state.json", state),
                         "waiting", state["updated_at"])
    body = render_event_email(event, config).get_content()
    assert "input get" in body and "input answer" not in body and "input cancel" not in body
    assert "archive/last-2.40-b014f8486" in body
    refused = _cli(workspace, "review", "--resume", ".", "--no-prompts")
    assert refused.returncode == 2 and "[run_target_retired]" in refused.stderr
    assert _snapshot(workspace) == before


def test_retired_library_writers_refuse_before_replay(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from orchestrator.workflow.evaluated import memo, rebase, runtime
    from orchestrator.workflow.evaluated.authority import RunTargetRetiredError, load_run_authority
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.run_ref import confined_recovery

    workspace, run = _restore(tmp_path, "interrupted")
    before = _snapshot(workspace)
    authority = load_run_authority(run)
    sites = site_classes(authority.program)

    def unexpected(*args, **kwargs):
        pytest.fail("reached execution, replay, or the writer lock")

    monkeypatch.setattr(runtime, "site_classes", unexpected)
    monkeypatch.setattr(memo, "read_memo", unexpected)
    monkeypatch.setattr(rebase, "read_memo", unexpected)
    monkeypatch.setattr(confined_recovery, "run_writer_lock", unexpected)
    for execute in (runtime.execute_pure_run, runtime.execute_pure_resume):
        errors = []
        result = execute(authority, authority.header["bound_inputs"], run_id=run.name,
                         workspace=workspace, on_error=errors.append)
        assert result == (2, None) and isinstance(errors[0], RunTargetRetiredError)
    with pytest.raises(RunTargetRetiredError):
        memo.invalidate_suffix(authority.memo_path, SEED, sites, checked_authority=authority)
    with pytest.raises(RunTargetRetiredError):
        rebase.accept_plan(authority, authority.program, {}, "token", workspace=workspace, provider_io=None)
    with pytest.raises(RunTargetRetiredError):
        confined_recovery.repair_failed_terminal(None, SimpleNamespace(child_root=run), None, None)
    assert _snapshot(workspace) == before


@pytest.mark.parametrize("publication", ["view", "authority"])
def test_retired_publication_refuses_before_lock_or_write(tmp_path, monkeypatch, publication):
    from contextlib import closing

    from orchestrator.workflow.evaluated import authority, memo, views
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    workspace, run = _restore(tmp_path, "completed")
    before = _snapshot(tmp_path)
    with closing(WorkspaceFiles(run)) as files:
        checked = authority.load_run_authority(run, run_files=files)
        snapshot = memo.read_memo(checked.memo_path, site_classes(checked.program),
                                  run_files=files, authority=checked)
        assert snapshot.terminal is not None and snapshot.terminal.data["outcome"] == "completed"
        assert views.load_evaluated_view(run)["workflow_outputs"] == 12

        def unexpected_lock(*args, **kwargs):
            pytest.fail("retired publication requested a writer lock")

        monkeypatch.setattr(authority, "run_writer_lock", unexpected_lock)
        with pytest.raises(authority.RunTargetRetiredError, match="archive/last-2.40-b014f8486") as refused:
            if publication == "view":
                views.publish_evaluated_view(checked, snapshot.entries[-1])
            else:
                header = checked.header
                destination = workspace / "new" / "copied"
                with authority.publish_run_authority(
                        destination, checked.program, run_id=destination.name,
                        workflow_file=header["workflow_file"], workflow_checksum=header["workflow_checksum"],
                        bound_inputs=header["bound_inputs"], resume_request=header["resume_request"]):
                    pytest.fail("published a retired program")
    assert refused.value.code == "run_target_retired"
    assert _snapshot(tmp_path) == before
