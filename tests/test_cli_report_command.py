"""Tests for report CLI command."""

import json
from pathlib import Path

from orchestrator.cli.commands.report import report_workflow
from orchestrator.cli.main import create_parser
from tests.test_workflow_evaluated_cli import _run_cli
from tests.test_workflow_evaluated_invalidate import _cli, _completed_run, _tree_bytes
from tests.test_workflow_evaluated_readers import _pure_run


def test_parser_supports_report_subcommand():
    parser = create_parser()
    args = parser.parse_args(["report", "--run-id", "abc", "--format", "json"])

    assert args.command == "report"
    assert args.run_id == "abc"
    assert args.format == "json"


def test_report_prints_markdown_for_explicit_run(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run_root = _pure_run(tmp_path)

    result = report_workflow(
        run_id=run_root.name,
        runs_root=str(run_root.parent),
        format="md",
    )

    assert result == 0
    out = capsys.readouterr().out
    assert "# Workflow Status" in out
    assert run_root.name in out


def test_report_defaults_to_latest_run(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = _pure_run(tmp_path)
    result = _run_cli(tmp_path, str(tmp_path / "evaluated" / "inputs.orc"), "--input", "score=0.75")
    assert result.returncode == 0, result.stderr
    names = sorted(path.name for path in first.parent.iterdir())
    assert len(names) == 2

    result = report_workflow(runs_root=str(first.parent), format="md")

    assert result == 0
    out = capsys.readouterr().out
    assert names[-1] in out
    assert names[0] not in out


def test_report_supports_json_format(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run_root = _completed_run(tmp_path)

    result = report_workflow(
        run_id=run_root.name,
        runs_root=str(run_root.parent),
        format="json",
    )

    assert result == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run"]["run_id"] == run_root.name
    assert payload["steps"][0]["kind"] == "command"


def test_report_writes_output_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run_root = _pure_run(tmp_path)

    output_path = tmp_path / "report.md"
    result = report_workflow(
        run_id=run_root.name,
        runs_root=str(run_root.parent),
        format="md",
        output=str(output_path),
    )

    assert result == 0
    assert output_path.exists()
    assert "# Workflow Status" in output_path.read_text()


def _retired_run(runs_root: Path, run_id: str) -> Path:
    run_dir = runs_root / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text(
        json.dumps({"run_id": run_id, "status": "completed", "workflow_file": "RETIRED-MARKER.yaml"}),
        encoding="utf-8",
    )
    return run_dir


def test_report_refuses_retired_run_with_one_line(tmp_path):
    runs_root = tmp_path / ".orchestrate" / "runs"
    _retired_run(runs_root, "20250101T000000Z-retired")
    before = _tree_bytes(tmp_path)

    for format in ("md", "json"):
        result = _cli(tmp_path, "report", "--run-id", "20250101T000000Z-retired", "--format", format)

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr == (
            "Error: workflow_execution_profile_retired: run 20250101T000000Z-retired was written by the "
            "retired runtime; report and the dashboard read evaluated runs only "
            "(old readers: git tag archive/retired-run-readers-2026-11-11)\n"
        )
    assert _tree_bytes(tmp_path) == before


def test_report_latest_skips_retired_runs(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run_root = _pure_run(tmp_path)
    _retired_run(run_root.parent, "99991231T235959Z-retired")

    result = report_workflow(runs_root=str(run_root.parent), format="json")

    assert result == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run"]["run_id"] == run_root.name


# --- interactive: the typed-line count of an interactive attempt (interactive provider calls design N9, N10) -----

from tests.test_workflow_evaluated_interactive_turn import (_run as _kit_run, _run_dir, _send, _turn_running,  # noqa: E402
                                                            homes, kits)  # noqa: F401
import time  # noqa: E402

from tests.stand_in_kit import RUN, start_cli  # noqa: E402
from tests.test_dashboard_chat_tab import interactive_live_codex  # noqa: E402,F401


def test_report_of_an_interactive_attempt_with_a_typed_line_prints_its_count(kits, homes):
    kit = kits("block")
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _turn_running(kit, homes)
        _send(record, "go on", "Enter")
        time.sleep(1)
        kit.release("item0")
        process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    _code, text, _err = _kit_run(kit, "report", "--run-id", _run_dir(kit).name)
    _code, raw, _err = _kit_run(kit, "report", "--run-id", _run_dir(kit).name, "--format", "json")
    steps = json.loads(raw)["steps"]

    assert [line for line in text.splitlines() if "typed in the terminal" in line] == [
        "- typed in the terminal: `1 (attempt 1)`"]
    assert [step.get("typed_in_terminal") for step in steps if "typed_in_terminal" in step] == [
        [{"attempt": 1, "typed": 1}]]


def test_report_of_an_interactive_attempt_without_typing_prints_no_line(kits):
    kit = kits("ok")
    _kit_run(kit, *RUN, "--chat")
    _code, text, _err = _kit_run(kit, "report", "--run-id", _run_dir(kit).name)

    assert "typed in the terminal" not in text


# --- interactive, Codex (plan T3.5): the same lines for a Codex call ---------------------------------------------

def test_report_of_an_interactive_codex_attempt_with_a_typed_line_prints_its_count(kits, homes):
    from tests.test_workflow_evaluated_interactive_turn import _codex_turn_running, _codex_items, _roots
    codex = homes.parent / ".codex"
    kit = kits("block", clis=("codex",))
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _codex_turn_running(kit, codex)
        _send(record, "go on", "Enter")
        _wait_for(lambda: _codex_items(next(iter(_roots(codex).values())), "UserMessage") == 2)
        kit.release("item0")
        process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    _code, text, _err = _kit_run(kit, "report", "--run-id", _run_dir(kit).name)

    assert [line for line in text.splitlines() if "typed in the terminal" in line] == [
        "- typed in the terminal: `1 (attempt 1)`"]


def test_report_of_an_interactive_codex_row_in_flight_prints_the_type_line(interactive_live_codex):
    kit, run_root, record, _process = interactive_live_codex
    _code, text, _err = _kit_run(kit, "report", "--run-id", run_root.name)
    socket = f"/tmp/{record['reservation']['namespace']}/tmux.sock"
    flight = text.split("## In Flight", 1)[1].split("\n\n", 1)[0]

    assert f"tmux -S {socket} attach -t {record['reservation']['namespace']}:provider-interactive" in flight


def _wait_for(predicate, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.05)


# --- interactive, agy (plan T5.6): the same lines for an `agy` call ----------------------------------------------

from tests.test_dashboard_chat_tab import interactive_live_agy  # noqa: E402,F401


def test_report_of_an_interactive_agy_attempt_with_a_typed_line_prints_its_count(kits, homes):
    from tests.test_dashboard_chat_tab import _agy_home
    from tests.test_workflow_evaluated_interactive_turn import _agy_keys, _agy_turn_running
    _agy_home(homes)
    kit = kits("block", clis=("agy",), timeout=120)
    process = start_cli(kit, *RUN, "--chat")
    try:
        record = _agy_turn_running(kit)
        _send(record, "go on", "Enter")
        _wait_for(lambda: "\r" in _agy_keys(kit) or "\n" in _agy_keys(kit))
        kit.release("item0")
        process.communicate(timeout=120)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=30)
    _code, text, _err = _kit_run(kit, "report", "--run-id", _run_dir(kit).name)

    assert process.returncode == 0
    assert [line for line in text.splitlines() if "typed in the terminal" in line] == [
        "- typed in the terminal: `1 (attempt 1)`"]


def test_report_of_an_interactive_agy_row_in_flight_prints_the_type_line(interactive_live_agy):
    kit, run_root, record, _process = interactive_live_agy
    _code, text, _err = _kit_run(kit, "report", "--run-id", run_root.name)
    socket = f"/tmp/{record['reservation']['namespace']}/tmux.sock"
    flight = text.split("## In Flight", 1)[1].split("\n\n", 1)[0]

    assert f"tmux -S {socket} attach -t {record['reservation']['namespace']}:provider-interactive" in flight
