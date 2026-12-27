"""Retry inside a run (design run_retry, RT1 to RT16): the stand-in kit through the public command line."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow.evaluated import retry
from orchestrator.workflow.evaluated.providers import ProviderPerformerError
from orchestrator.workflow.workspace_files import WorkspaceFiles
from tests.agent_session_shims import closed_path
from tests.stand_in_kit import REPO, RUN, build_kit, kill_call_processes, resume_lines, start_cli
from tests.test_cli_run_output import run_pipeline, write_pipeline
from tests.test_workflow_evaluated_provider_usage import _memo as _usage_memo
from tests.test_workflow_evaluated_spend_cap import _calls, _capped, _run as _capped_run


def _run(kit, *flags: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """The kit's run to its end; a run still going after `timeout` (a retry that never ends) is killed."""
    process = start_cli(kit, *RUN, "--no-chat", *flags)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)


def _resume(kit, *flags: str) -> subprocess.CompletedProcess:
    process = start_cli(kit, "resume", _run_root(kit).name, "--no-chat", *flags)
    stdout, stderr = process.communicate(timeout=120)
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)


def _run_root(kit) -> Path:
    (root,) = (kit.ws / ".orchestrate" / "runs").iterdir()
    return root


def _memo(run_root: Path) -> list[dict]:
    path = run_root / "memo.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.endswith("}")]


def _serial(run_root: Path) -> list[tuple]:
    """The serial call's rows and the terminal rows, in journal order: (record, attempt or outcome)."""
    return [(row["record"], row.get("attempt", row.get("outcome"))) for row in _memo(run_root)
            if row["record"] == "terminal" or (row.get("identity") and "par-map" not in row["identity"]
                                               and row["record"] in {"started", "failed", "committed"})]


def _wait_for(predicate, process: subprocess.Popen, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if process.poll() is not None:
            raise AssertionError(f"the run exited {process.returncode}: {process.communicate()[1]}")
        if time.monotonic() > deadline:
            raise AssertionError("the condition did not hold in time")
        time.sleep(0.05)


def _serial_failed(kit, attempt: int = 1):
    runs = kit.ws / ".orchestrate" / "runs"
    return lambda: runs.exists() and any(row[0] == "failed" and row[1] == attempt
                                         for root in runs.iterdir() for row in _serial(root))


@pytest.fixture
def kit(tmp_path):
    kit = build_kit(tmp_path)
    yield kit
    for attempt in kit.ws.glob(".orchestrate/runs/*/effects/*/attempt-*"):     # `fail_locked` took its mode
        attempt.chmod(0o700)
    kill_call_processes(kit)


SUCCEEDED = [("started", 1), ("failed", 1), ("started", 2), ("committed", 2), ("terminal", "completed")]


def test_a_call_that_fails_once_completes_without_a_person(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (0, 2), result.stderr


def test_the_journal_shows_two_attempts_of_one_effect(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    run_root = _run_root(kit)
    assert _serial(run_root) == SUCCEEDED, result.stderr
    attempts = {row["attempt"]: run_root / Path(row["result_path"]).parent
                for row in _memo(run_root) if row["record"] == "started" and "par-map" not in row["identity"]}
    assert b"stand-in failure" in (attempts[1] / "stderr.txt").read_bytes()
    assert not (attempts[1] / "result.json").exists()
    assert (attempts[2] / "result.json").is_file()
    assert b"stand-in failure" not in (attempts[2] / "stderr.txt").read_bytes()


def test_resume_of_a_run_killed_between_the_attempts_starts_the_next_attempt(kit) -> None:
    kit.plan({"serial": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_serial_failed(kit), process)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=60)

    resumed = _resume(kit)

    assert resumed.returncode == 0, resumed.stderr
    assert (_serial(_run_root(kit)), kit.launches("serial")) == (SUCCEEDED, 2)


def test_retries_used_up_end_the_run_as_today(kit) -> None:
    kit.plan({"serial": "fail"})

    result = _run(kit, "--max-retries", "2", "--retry-delay", "0")

    run_root = _run_root(kit)
    assert result.returncode == 1, result.stderr
    assert _serial(run_root) == [("started", 1), ("failed", 1), ("started", 2), ("failed", 2), ("started", 3),
                                 ("failed", 3), ("terminal", "failed")]
    (terminal,) = [row for row in _memo(run_root) if row["record"] == "terminal"]
    assert terminal["code"] == "provider_exit_nonzero"
    assert len(resume_lines(result.stderr)) == 1


def test_max_retries_zero_makes_one_attempt(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "0", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (1, 1), result.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]


# A prompt names its result path, which holds the run id; one fixed id lets two runs' input digests be compared.
FIXED_RUN_ID = ("import sys\nfrom orchestrator.state import StateManager\n"
                "StateManager._generate_run_id = staticmethod(lambda: '20261209T000000Z-fixed0')\n"
                "from orchestrator.cli.main import main\nsys.exit(main(sys.argv[1:]))")


def test_the_digests_do_not_depend_on_the_flags(tmp_path) -> None:
    def first_starts(max_retries: str) -> tuple:
        kit = build_kit(tmp_path / f"retries{max_retries}")
        env = {**os.environ, "PATH": closed_path(kit.bin), "PYTHONPATH": str(REPO), "STAND_IN_KIT": str(kit.control)}
        argv = [sys.executable, "-B", "-c", FIXED_RUN_ID, *RUN, "--no-chat", "--max-retries", max_retries,
                "--retry-delay", "0"]
        ran = subprocess.run(argv, cwd=kit.ws, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=120)
        assert ran.returncode == 0, ran.stderr
        run_root = _run_root(kit)
        header = json.loads((run_root / "run.json").read_text(encoding="utf-8"))
        return header["program_digest"], {row["identity"]: row["input_digest"] for row in _memo(run_root)
                                          if row["record"] == "started" and row["attempt"] == 1}

    none, three = first_starts("0"), first_starts("3")

    assert none == three and len(none[1]) == 4


def test_a_run_failed_without_retries_is_resumed_with_them(kit) -> None:
    kit.plan({"serial": "fail_first:2"})
    failed = _run(kit, "--max-retries", "0")
    assert (failed.returncode, kit.launches("serial")) == (1, 1), failed.stderr

    resumed = _resume(kit, "--max-retries", "1", "--retry-delay", "0")

    assert (resumed.returncode, kit.launches("serial")) == (0, 3), resumed.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed"), ("started", 2),
                                       ("failed", 2), ("started", 3), ("committed", 3), ("terminal", "completed")]


@pytest.mark.parametrize(("base_ms", "k", "expected"), [
    (30000, 1, 30000), (30000, 2, 60000), (30000, 3, 120000), (30000, 6, 600000), (900000, 2, 900000), (0, 1, 0)])
def test_the_delay_doubles_up_to_ten_minutes(base_ms: int, k: int, expected: int) -> None:
    assert retry.delay_ms(base_ms, k) == expected


# Task 2: what is never retried (RT4, RT6, RT7, RT9, RT13)

ATTEMPT = Path("effects/0123/attempt-1")


def _attempt(tmp_path: Path, node: dict | None = None):
    """A failed attempt of a provider call over a real attempt directory, as `retry.retry_time` reads it. The run id
    is unique, since the process scan matches any process whose locator names this run id and directory."""
    run_root = tmp_path / f"20261209T000000Z-{uuid.uuid4().hex[:8]}"
    (run_root / ATTEMPT).mkdir(parents=True)
    authority = SimpleNamespace(run_root=run_root, max_retries=2, retry_delay_ms=0, spend_cap_usd=None)
    return SimpleNamespace(authority=authority, node=node or {"class": "provider", "policy": {}}, managed=None,
                           attempt_files=WorkspaceFiles(run_root / ATTEMPT), result_path=str(ATTEMPT / "result.json"))


def _failure(code: str = "provider_exit_nonzero", error=None):
    return ProviderPerformerError(code, "failed", exit_info={"exit_code": 3, "error": error})


def _interactive(attempt) -> None:
    attempt.attempt_files.create("interactive.json", b"{}\n", exclusive=True)


def _message(attempt) -> None:
    (attempt.authority.run_root / ATTEMPT / "messages").mkdir()
    (attempt.authority.run_root / ATTEMPT / "messages" / "0001.json").write_text("{}")


NEVER = [
    *[(code, code, {}, None) for code in (
        "provider_result_missing", "provider_result_invalid", "provider_result_unreadable", "provider_result_contract",
        "provider_result_projection")],
    *[(f"refusal-{code}", code, {}, None) for code in (
        "provider_timeout_nonpositive", "provider_two_turn_unsupported", "spend_cap_reached", "spend_cap_unmetered",
        "effect_input_diverged")],
    ("provider_preparation_failed", "provider_preparation_failed", {}, None),
    *[(f"records-{code}", code, {}, None) for code in (
        "memo_inconsistent", "view_write_failed", "reserved_run_root_changed", "effect_attempt_path_exists",
        "effect_attempt_allocation_failed")],
    ("cleanup-not-shown-complete", "provider_exit_nonzero", {"error": {"type": "provider_process_cleanup_failed"}},
     None),
    ("repeat-never", "provider_exit_nonzero", {"node": {"class": "provider", "policy": {}, "repeat": "never"}}, None),
    *[(f"class-{kind}", "provider_exit_nonzero", {"node": {"class": kind, "policy": {}}}, None) for kind in (
        "command", "provider_phased", "agent", "agent_turn", "run_ref", "request_input")],
    ("interactive-turn", "provider_exit_nonzero", {}, _interactive),
    ("operator-message", "provider_exit_nonzero", {}, _message),
    ("retries-used-up", "provider_exit_nonzero", {"used": 2}, None),
]


@pytest.mark.parametrize(("code", "options", "setup"), [row[1:] for row in NEVER], ids=[row[0] for row in NEVER])
def test_never_retried(tmp_path: Path, code: str, options: dict, setup) -> None:
    attempt = _attempt(tmp_path, options.get("node"))
    if setup is not None:
        setup(attempt)

    assert retry.retry_time(attempt, _failure(code, options.get("error")), options.get("used", 0)) is None


@pytest.mark.parametrize("code", sorted(retry.TRANSIENT))
def test_a_failed_launch_is_retried(tmp_path: Path, code: str) -> None:
    attempt = _attempt(tmp_path)

    assert retry.retry_time(attempt, _failure(code), 1) is not None


def test_a_closed_message_box_without_a_message_is_retried(tmp_path: Path) -> None:
    attempt = _attempt(tmp_path)
    (attempt.authority.run_root / ATTEMPT / "messages").mkdir()
    (attempt.authority.run_root / ATTEMPT / "messages" / "closed").write_text("")

    assert retry.retry_time(attempt, _failure(), 0) is not None


def test_never_retried_beside_a_live_process_of_the_attempt(tmp_path: Path) -> None:
    attempt = _attempt(tmp_path)
    locator = str(attempt.authority.run_root / ATTEMPT / "result.json")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             env={**os.environ, "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": locator})
    try:
        assert retry.retry_time(attempt, _failure(), 0) is None
    finally:
        child.kill()
        child.wait()


def test_a_missing_result_is_not_retried(kit) -> None:
    kit.plan({"serial": "missing"})

    result = _run(kit, "--max-retries", "2", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (1, 1), result.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]


def test_no_retry_beside_a_live_process_of_the_failed_attempt(kit) -> None:
    kit.plan({"serial": "fail_escaped"})

    result = _run(kit, "--max-retries", "2", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (1, 1), result.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]


def test_a_command_failure_is_not_retried(tmp_path: Path) -> None:
    write_pipeline(tmp_path)
    (tmp_path / "fail-two").write_text("", encoding="utf-8")

    result = run_pipeline(tmp_path, "--max-retries", "2", "--retry-delay", "0")

    rows = [(row["record"], row.get("attempt")) for row in _memo(Path(result.stderr.splitlines()[0].split()[2]))
            if row["record"] in {"started", "failed", "terminal"}]
    assert result.returncode == 1, result.stderr
    assert rows == [("started", 1), ("started", 1), ("failed", 1), ("terminal", None)]


def test_a_capped_run_does_not_retry_an_attempt_without_usage(tmp_path: Path) -> None:
    root = _capped(tmp_path)

    stopped = _capped_run(root, "--max-cost-usd", "1", "--max-retries", "2", "--retry-delay", "0", mode="fail_bare")

    assert (stopped.returncode, _calls(root)) == (1, 1), stopped.stderr
    assert [row["record"] for row in _usage_memo(root)] == ["started", "failed", "terminal"]


def test_a_capped_run_retries_an_attempt_that_left_no_usage_file_and_the_cap_refuses_it(tmp_path: Path) -> None:
    root = _capped(tmp_path)

    stopped = _capped_run(root, "--max-cost-usd", "1", "--max-retries", "2", "--retry-delay", "0",
                          mode="fail_unrecorded")
    for attempt in root.glob(".orchestrate/runs/*/effects/*/attempt-*"):
        attempt.chmod(0o700)

    assert (stopped.returncode, _calls(root)) == (1, 1), stopped.stderr
    assert [row["record"] for row in _usage_memo(root)] == ["started", "failed"]
    assert "[spend_cap_unmetered]" in stopped.stderr


# Task 3: parallel maps and interrupts (RT10, RT11)

def _item(run_root: Path, index: int) -> list[tuple]:
    """Map item `index`'s rows: (record, attempt)."""
    return [(row["record"], row["attempt"]) for row in _memo(run_root)
            if f"par-map:r[{index}]" in row.get("identity", "") and row["record"] in {"started", "failed", "committed"}]


def _rows_hold(kit, check):
    runs = kit.ws / ".orchestrate" / "runs"
    return lambda: runs.exists() and any(check(root) for root in runs.iterdir())


def test_a_map_item_is_retried_while_its_siblings_run(kit) -> None:
    kit.plan({"item0": "block", "item1": "fail_first:1", "item2": "block"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "0")
    try:
        _wait_for(_rows_hold(kit, lambda root: ("committed", 2) in _item(root, 1)), process)
        run_root = _run_root(kit)
        assert _item(run_root, 1) == [("started", 1), ("failed", 1), ("started", 2), ("committed", 2)]
        assert _item(run_root, 0) == _item(run_root, 2) == [("started", 1)]
    finally:
        kit.release("item0")
        kit.release("item2")
    _, stderr = process.communicate(timeout=120)

    assert (process.returncode, kit.launches("item1")) == (0, 2), stderr


def test_an_item_out_of_retries_fails_the_map_after_its_siblings_commit(kit) -> None:
    kit.plan({"item0": "block", "item1": "fail", "item2": "block"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "0")
    try:
        _wait_for(_rows_hold(kit, lambda root: ("failed", 2) in _item(root, 1)), process)
    finally:
        kit.release("item0")
        kit.release("item2")
    _, stderr = process.communicate(timeout=120)

    run_root = _run_root(kit)
    records = [row["record"] for row in _memo(run_root)]
    assert process.returncode == 1, stderr
    assert _item(run_root, 0) == _item(run_root, 2) == [("started", 1), ("committed", 1)]
    assert _item(run_root, 1) == [("started", 1), ("failed", 1), ("started", 2), ("failed", 2)]
    assert records[-1] == "terminal" and records.count("terminal") == 1
    assert len(resume_lines(stderr)) == 1


def test_ctrl_c_during_a_wait_exits_130_with_one_resume_line(kit) -> None:
    kit.plan({"serial": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_serial_failed(kit), process)

    process.send_signal(signal.SIGINT)
    _, stderr = process.communicate(timeout=30)

    assert (process.returncode, len(resume_lines(stderr)), kit.launches("serial")) == (130, 1, 1), stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1)]


def _interrupted_map_wait(kit) -> tuple[subprocess.Popen, str, float]:
    """A map whose item 1 waits to retry while its siblings have committed; SIGINT during that wait."""
    kit.plan({"item1": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_rows_hold(kit, lambda root: ("failed", 1) in _item(root, 1)
                         and ("committed", 1) in _item(root, 0) and ("committed", 1) in _item(root, 2)), process)
    signalled = time.monotonic()
    process.send_signal(signal.SIGINT)
    _, stderr = process.communicate(timeout=60)
    return process, stderr, time.monotonic() - signalled


def test_ctrl_c_during_a_wait_in_a_map_does_not_wait_for_the_delay(kit) -> None:
    process, stderr, took = _interrupted_map_wait(kit)

    assert (process.returncode, len(resume_lines(stderr)), kit.launches("item1")) == (130, 1, 1), stderr
    assert took < 30
    run_root = _run_root(kit)
    assert _item(run_root, 1) == [("started", 1), ("failed", 1)]
    assert "terminal" not in [row["record"] for row in _memo(run_root)]


def test_resume_after_an_interrupted_wait_starts_the_next_attempt(kit) -> None:
    process, stderr, _ = _interrupted_map_wait(kit)
    assert process.returncode == 130, stderr

    resumed = _resume(kit)

    assert (resumed.returncode, kit.launches("item1")) == (0, 2), resumed.stderr
    assert _item(_run_root(kit), 1) == [("started", 1), ("failed", 1), ("started", 2), ("committed", 2)]


# Task 5: `retry_at` and what each surface shows (RT16)

def _failed_rows(run_root: Path, needle: str) -> list[dict]:
    return [row for row in _memo(run_root) if row["record"] == "failed" and needle in row["identity"]]


def test_the_failed_row_carries_retry_at_exactly_when_a_retry_was_admitted(kit) -> None:
    kit.plan({"serial": "fail"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    first, last = [row for row in _memo(_run_root(kit)) if row["record"] == "failed"]
    assert result.returncode == 1, result.stderr
    assert isinstance(first["retry_at"], float) and "retry_at" not in last


def test_a_map_items_failed_row_carries_retry_at_exactly_when_a_retry_was_admitted(kit) -> None:
    kit.plan({"item1": "fail"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    first, last = _failed_rows(_run_root(kit), "par-map:r[1]")
    assert result.returncode == 1, result.stderr
    assert isinstance(first["retry_at"], float) and "retry_at" not in last


def test_the_console_prints_the_retry_line_after_the_failed_block_also_under_quiet(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--quiet", "--max-retries", "1", "--retry-delay", "0")

    lines = result.stderr.splitlines()
    (failed,) = [index for index, line in enumerate(lines) if line.startswith("failed  ")]
    (retried,) = [index for index, line in enumerate(lines) if line.startswith("retry   ")]
    identity = lines[failed].split("  ")[1]
    assert result.returncode == 0, result.stderr
    assert retried > failed and lines[retried].startswith(f"retry   {identity}  attempt 2 in ")
    assert not resume_lines(result.stderr)


def test_a_waiting_call_is_shown_waiting_to_retry_on_every_surface(kit) -> None:
    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.dashboard.server import DashboardApp
    from orchestrator.monitor.classifier import classify_run
    from orchestrator.monitor.models import MonitorWorkspace
    from orchestrator.monitor.scanner import scan_monitor_runs
    from orchestrator.workflow.evaluated.views import load_evaluated_view
    from tests.test_monitor_messages_emailer import _config as _email_config
    from dataclasses import replace

    kit.plan({"serial": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_serial_failed(kit), process)
    run_root = _run_root(kit)
    (waiting,) = [row for row in load_evaluated_view(run_root)["steps"].values() if row["status"] == "failed"]
    report = start_cli(kit, "report", "--run-id", run_root.name).communicate(timeout=60)[0]
    page = DashboardApp(RunScanner([kit.ws])).handle("GET", f"/runs/w0/{run_root.name}").body.decode()
    (scanned,) = scan_monitor_runs(replace(_email_config(), workspaces=(MonitorWorkspace("kit", kit.ws),)))
    event = classify_run(scanned, stale_after_seconds=0)

    process.send_signal(signal.SIGINT)
    _, stderr = process.communicate(timeout=60)
    after = load_evaluated_view(run_root)

    assert scanned.state["status"] == "running" and "retry_at" in waiting
    shown = datetime.fromisoformat(waiting["retry_at"]).strftime("%Y-%m-%d %H:%M:%S UTC")
    assert f"failed, retry at {shown}" in report
    assert "last output" not in report.split("## Steps")[0]
    assert f'retry at <time datetime="{waiting["retry_at"]}"' in page
    assert event is None
    (retried,) = [line for line in stderr.splitlines() if line.startswith("retry   ")]
    assert retried.startswith(f"retry   {waiting['identity']}  attempt 2 in ")
    assert after["status"] == "interrupted" and "retry_at" not in after["steps"][waiting["identity"]]


def test_a_later_error_after_a_retried_failure_still_gets_its_recovery_lines(tmp_path: Path, monkeypatch) -> None:
    import io
    from orchestrator.cli.progress import TerminalReporter

    def printed(rows) -> list[str]:
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stderr", stream)
        reporter = TerminalReporter("r1", tmp_path, workspace=tmp_path, quiet=True, state_dir=None)
        for row in rows:
            reporter.record(row)
        reporter.error(RuntimeError("later"))
        return [line for line in stream.getvalue().splitlines() if not line.startswith(("failed  ", "retry   "))]

    failed = {"record": "failed", "identity": "workflow:main::run / #1", "attempt": 1, "code": "provider_exit_nonzero",
              "exit_info": {}}

    assert printed([{**failed, "retry_at": time.time()}]) == printed([]) != printed([failed])


# Review round 1

def test_a_failure_whose_retry_decision_cannot_be_made_is_recorded_as_without_retry(kit) -> None:
    kit.plan({"serial": "fail_locked"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    assert result.returncode == 1, result.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]
    assert "[provider_exit_nonzero]" in result.stderr


def test_a_map_items_undecidable_retry_does_not_cost_its_siblings_their_commits(kit) -> None:
    kit.plan({"item0": "block", "item1": "fail_locked"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "0")
    try:
        kit.wait_started("item0", "item1", process=process)
    finally:
        kit.release("item0")
    _, stderr = process.communicate(timeout=120)

    run_root = _run_root(kit)
    assert process.returncode == 1, stderr
    assert _item(run_root, 0) == _item(run_root, 2) == [("started", 1), ("committed", 1)]
    assert _item(run_root, 1) == [("started", 1), ("failed", 1)]


@pytest.mark.parametrize("mode", [0o300, 0o000])
def test_never_retried_when_the_message_box_cannot_be_opened(tmp_path, mode: int) -> None:
    attempt = _attempt(tmp_path)
    _message(attempt)
    box = attempt.authority.run_root / ATTEMPT / "messages"
    box.chmod(mode)
    try:
        assert retry.retry_time(attempt, _failure(), 0) is None
    finally:
        box.chmod(0o700)


@pytest.mark.parametrize("flags", [("--retry-delay", "86400001"), ("--retry-delay", "20000000000000"),
                                   ("--retry-delay", "10000000000000000"), ("--max-retries", "101")])
def test_a_delay_or_count_beyond_its_bound_is_a_usage_error(tmp_path, flags: tuple[str, ...]) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0", *flags)

    assert result.returncode == 2, result.stderr
    assert flags[0] in result.stderr and not (kit.ws / ".orchestrate" / "runs").exists()


def test_the_bounds_themselves_are_accepted(kit) -> None:
    from orchestrator.cli.main import create_parser

    parsed = create_parser().parse_args(["run", "w.orc", "--max-retries", "100", "--retry-delay", "86400000"])

    assert (parsed.max_retries, parsed.retry_delay) == (100, 86400000)


def test_a_later_invocation_does_not_show_an_earlier_invocations_retry_time(kit) -> None:
    from orchestrator.workflow.evaluated.views import load_evaluated_view

    kit.plan({"serial": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_serial_failed(kit), process)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=60)
    run_root = _run_root(kit)
    (first,) = [row["identity"] for row in _memo(run_root) if row["record"] == "started" and "r[0]" in row["identity"]]
    assert start_cli(kit, "invalidate", run_root.name, first).wait(timeout=60) == 0
    kit.plan({"item0": "block"})
    resumed = start_cli(kit, "resume", run_root.name, "--no-chat", "--max-retries", "0")
    try:
        _wait_for(lambda: ("started", 2) in _item(run_root, 0), resumed)
        view = load_evaluated_view(run_root)
        (serial,) = [row for identity, row in view["steps"].items() if "par-map" not in identity]
        assert (view["status"], serial["status"]) == ("running", "failed")
        assert "retry_at" not in serial
    finally:
        kit.release("item0")
        resumed.communicate(timeout=120)


def test_an_authority_loaded_from_a_run_root_carries_no_retry(kit) -> None:
    """The policy reaches a run only through the invocation; an authority read back from the run root (a run-reference
    child's, a library caller's) carries none (RT2, RT13)."""
    from orchestrator.workflow.evaluated.authority import load_run_authority

    assert _run(kit, "--max-retries", "3", "--retry-delay", "0").returncode == 0

    assert load_run_authority(_run_root(kit)).max_retries == 0


def _open_input_run(kit, *flags: str) -> subprocess.Popen:
    """The kit's run with its input open (no `--no-chat`)."""
    return start_cli(kit, *RUN, "--max-retries", "2", "--retry-delay", "0", *flags)


def test_an_open_input_call_whose_box_holds_only_its_close_marker_is_retried(kit) -> None:
    kit.plan({"serial": "fail_first:1"})
    process = _open_input_run(kit)
    _, stderr = process.communicate(timeout=120)

    run_root = _run_root(kit)
    first = run_root / Path(next(row["result_path"] for row in _memo(run_root)
                                 if row["record"] == "started" and "par-map" not in row["identity"])).parent
    assert (process.returncode, kit.launches("serial")) == (0, 2), stderr
    assert sorted(path.name for path in (first / "messages").iterdir()) == ["closed"]


def test_an_open_input_call_that_was_sent_a_message_is_not_retried(kit) -> None:
    kit.plan({"serial": "converse_block_fail"})
    process = _open_input_run(kit)
    try:
        kit.wait_started("serial", process=process)
        sent = start_cli(kit, "message", _run_root(kit).name, "a word from the operator")
        assert sent.wait(timeout=60) == 0, sent.communicate()[1]
    finally:
        kit.release("serial")
    _, stderr = process.communicate(timeout=120)

    assert (process.returncode, kit.launches("serial")) == (1, 1), stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]


def test_a_count_that_is_not_a_number_never_lifts_the_bound(tmp_path) -> None:
    """A library caller's `max_retries` of NaN is no bound in a comparison: it retries nothing, not without end."""
    attempt = _attempt(tmp_path)
    attempt.authority.max_retries = float("nan")
    assert retry.retry_time(attempt, _failure(), 0) is None
