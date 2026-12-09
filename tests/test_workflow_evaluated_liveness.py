"""Liveness (design L1, L2): a running attempt's last-output time in `report` and the dashboard, and `monitor`'s stall.

A parallel map of provider calls runs through the public command line against a `codex` stand-in on a closed `PATH`
(the fixture of the readable-rows tests). While the workspace holds `hold` each item waits; with `speak` it first
writes one line to stderr. Output times are set with `os.utime`; the monitor's clock is injected.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from orchestrator.monitor.classifier import classify_run
from orchestrator.monitor.ledger import NotificationLedger
from orchestrator.monitor.messages import render_event_email
from orchestrator.monitor.models import MonitorEventKind, MonitorWorkspace
from orchestrator.monitor.scanner import scan_monitor_runs
from orchestrator.workflow.evaluated.views import load_evaluated_view, report_snapshot
from tests.test_monitor_messages_emailer import _config as _email_config
from tests.test_workflow_evaluated_readable_rows import (
    DEADLINE, RUN, STANDIN, _env, _orchestrator, _page, _report, _run_root, _section, _workspace, identity,
)

SPEAKING = STANDIN.replace('while Path("../hold")',
                           'if Path("../speak").exists():\n    print("working", file=sys.stderr, flush=True)\n'
                           'while Path("../hold")')
STALE = 900


def _speaking_workspace(tmp_path: Path, count: int, *, speak: bool) -> Path:
    root = _workspace(tmp_path, count, count)
    (root / "bin" / "codex").write_text(f"#!{sys.executable}\n{SPEAKING}")
    if speak:
        (root / "speak").write_text("")
    (root / "hold").write_text("")
    return root


def _wait_started(root: Path, process: subprocess.Popen, count: int) -> None:
    deadline = time.monotonic() + DEADLINE
    while len(list((root / "started").glob("*")) if (root / "started").exists() else []) < count:
        assert process.poll() is None and time.monotonic() < deadline, process.communicate()
        time.sleep(0.05)


def _wait_spoken(attempt: Path) -> None:
    deadline = time.monotonic() + DEADLINE
    while not (attempt / "stderr.txt").exists() or not (attempt / "stderr.txt").stat().st_size:
        assert time.monotonic() < deadline, f"no stderr in {attempt}"
        time.sleep(0.05)


def _launch(root: Path, *arguments: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=root, env=_env(root),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@contextmanager
def _held(tmp_path: Path, count: int, *, speak: bool):
    """A run whose `count` items have started (and, with `speak`, written stderr) and wait; released on exit."""
    root = _speaking_workspace(tmp_path, count, speak=speak)
    process = _launch(root, *RUN)
    try:
        _wait_started(root, process, count)
        run_root = _run_root(root)
        if speak:
            for index in range(count):
                _wait_spoken(_attempt(run_root, identity(index)))
        yield root, run_root
    finally:
        (root / "hold").unlink(missing_ok=True)
        process.communicate(timeout=DEADLINE)


def _attempt(run_root: Path, step: str) -> Path:
    return run_root / Path(load_evaluated_view(run_root)["steps"][step]["result_path"]).parent


def _quiet_since(attempt: Path, when: float) -> None:
    for name in ("stdout.txt", "stderr.txt", "result.json"):
        if (attempt / name).exists():
            os.utime(attempt / name, (when, when))


def _monitor_run(root: Path):
    config = replace(_email_config(), workspaces=(MonitorWorkspace("repo", root),))
    run, = scan_monitor_runs(config)
    return run


def _classify(root: Path, now: datetime):
    return classify_run(_monitor_run(root), now=now, stale_after_seconds=STALE)


def _at(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, timezone.utc)


QUIET_FROM = 1_000_000_000.0


def test_a_running_step_gains_its_last_output_time(tmp_path):
    with _held(tmp_path, 1, speak=True) as (_root, run_root):
        _quiet_since(_attempt(run_root, identity(0)), QUIET_FROM)
        step, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
        assert step["last_output_at"] == _at(QUIET_FROM).isoformat()


def test_a_finished_step_has_no_last_output_time(tmp_path):
    root = _speaking_workspace(tmp_path, 1, speak=True)
    (root / "hold").unlink()
    assert _orchestrator(root, *RUN).returncode == 0
    run_root = _run_root(root)
    step, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
    assert step["status"] == "completed" and "last_output_at" not in step


def test_empty_output_files_are_no_output(tmp_path):
    with _held(tmp_path, 1, speak=False) as (_root, run_root):
        attempt = _attempt(run_root, identity(0))
        assert (attempt / "stdout.txt").stat().st_size == (attempt / "stderr.txt").stat().st_size == 0
        step, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
        assert step["last_output_at"] is None


def test_report_and_the_dashboard_show_the_last_output(tmp_path):
    with _held(tmp_path, 1, speak=True) as (root, run_root):
        _quiet_since(_attempt(run_root, identity(0)), time.time() - 120)
        entry = _section(_report(root, run_root, "md"), "## In Flight").strip()
        assert ("last output 2m" in entry, "last output 2m" in _page(root, run_root)) == (True, True)


def test_report_and_the_dashboard_say_when_a_running_step_has_no_output_yet(tmp_path):
    with _held(tmp_path, 1, speak=False) as (root, run_root):
        entry = _section(_report(root, run_root, "md"), "## In Flight").strip()
        assert ("no output yet" in entry, "no output yet" in _page(root, run_root)) == (True, True)


def test_quiet_after_output_is_stalled_naming_the_step(tmp_path):
    with _held(tmp_path, 2, speak=True) as (root, run_root):
        _quiet_since(_attempt(run_root, identity(0)), QUIET_FROM)
        _quiet_since(_attempt(run_root, identity(1)), QUIET_FROM + 600)
        event = _classify(root, _at(QUIET_FROM + 1000))
        assert (event.kind, event.step, event.attempt) == (MonitorEventKind.STALLED, identity(0), 1)
        assert "quiet for 16m 40s" in event.reason and "hung" not in event.reason


def test_fresh_output_is_not_stalled(tmp_path):
    with _held(tmp_path, 1, speak=True) as (root, run_root):
        _quiet_since(_attempt(run_root, identity(0)), QUIET_FROM)
        assert _classify(root, _at(QUIET_FROM + STALE)) is None


def test_no_output_is_never_stalled(tmp_path):
    with _held(tmp_path, 1, speak=False) as (root, _run_root):
        assert _classify(root, datetime.now(timezone.utc) + timedelta(days=1)) is None


def _stall_once(root: Path, arguments: tuple[str, ...]):
    """Launch `arguments`, let its one item speak and fall quiet, classify, then end the run with SIGTERM; on a failure
    the hold is released first, so the stand-in ends too."""
    process = _launch(root, *arguments)
    try:
        _wait_started(root, process, 1)
        attempt = _attempt(_run_root(root), identity(0))
        _wait_spoken(attempt)
        _quiet_since(attempt, QUIET_FROM)
        return _classify(root, _at(QUIET_FROM + 1000))
    except BaseException:
        (root / "hold").unlink(missing_ok=True)
        raise
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
        process.communicate(timeout=DEADLINE)
        shutil.rmtree(root / "started", ignore_errors=True)


def test_two_attempts_stall_in_turn_with_two_notification_keys(tmp_path):
    root = _speaking_workspace(tmp_path, 1, speak=True)
    ledger = NotificationLedger.load(tmp_path / "notifications.json")
    events, already_sent = [], []
    for arguments in (RUN, None):
        events.append(_stall_once(root, arguments or ("resume", _run_root(root).name)))
        already_sent.append(ledger.has_sent(events[-1]))
        ledger.mark_sent(events[-1], sent_at=_at(QUIET_FROM + 1000).isoformat())
    assert [(event.kind, event.step, event.attempt) for event in events] == [
        (MonitorEventKind.STALLED, identity(0), 1), (MonitorEventKind.STALLED, identity(0), 2)]
    assert (already_sent, len(ledger.sent), ledger.has_sent(events[0])) == ([False, False], 2, True)


def test_an_interrupted_run_shows_no_last_output(tmp_path):
    root = _speaking_workspace(tmp_path, 1, speak=True)
    assert _stall_once(root, RUN) is not None
    run_root = _run_root(root)
    step, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
    entry = _section(_report(root, run_root, "md"), "## In Flight")
    assert (step["status"], "last_output_at" in step, "last output" in entry) == ("running", False, False)


def test_a_symlink_in_place_of_an_output_file_is_no_output(tmp_path):
    with _held(tmp_path, 1, speak=False) as (_root, run_root):
        attempt = _attempt(run_root, identity(0))
        (tmp_path / "elsewhere.txt").write_text("output written elsewhere\n")
        (attempt / "stderr.txt").unlink()
        (attempt / "stderr.txt").symlink_to(tmp_path / "elsewhere.txt")
        step, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
        assert step["last_output_at"] is None


def test_the_stalled_email_names_the_stalled_step_not_the_current_one(tmp_path):
    with _held(tmp_path, 2, speak=True) as (root, run_root):
        view = load_evaluated_view(run_root)
        stalled, = set(view["steps"]) - {view["current_step"]["identity"]}
        for step in view["steps"]:
            _quiet_since(_attempt(run_root, step), QUIET_FROM if step == stalled else QUIET_FROM + STALE)
        event = _classify(root, _at(QUIET_FROM + 1000))
        config = replace(_email_config(), workspaces=(MonitorWorkspace("repo", root),))
        body = render_event_email(event, config).get_content()
        assert f"Current/failed step: {stalled}\n" in body
