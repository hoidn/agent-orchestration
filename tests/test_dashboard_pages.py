"""The dashboard's run list and run page as a person reads them (design D1 to D5), read through `DashboardApp.handle`."""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.workflow.evaluated.attempts import map_item
from orchestrator.workflow.evaluated.views import load_evaluated_view
from tests.dashboard_html import attempt_list, filters, list_rows, panel, refreshes, step_rows, summary
from tests.stand_in_kit import RUN, build_kit, kill_call_processes, start_cli
from tests.test_dashboard_server import _failing_run, _new_run, _run_names
from tests.test_workflow_evaluated_invalidate import _completed_run, _tree_bytes
from tests.workflow_inprocess_cli_helpers import cli_inprocess


def _get(workspace: Path, target: str) -> str:
    response = DashboardApp(RunScanner([workspace])).handle("GET", target)
    assert response.status == 200, response.body
    return response.body.decode()


def _local_start(run_root: Path) -> str:
    return datetime.fromisoformat(load_evaluated_view(run_root)["started_at"]).astimezone().strftime("%H:%M")


@pytest.fixture
def held(tmp_path):
    """A stand-in parallel run of three items whose `item1` prints two lines and waits; released on exit.
    Bound to `<template>_plain`, so that the printed lines are the call's readable stream."""
    kit = build_kit(tmp_path, plain=True)
    kit.plan({"item1": "lines"})
    process = start_cli(kit, *RUN)
    try:
        kit.wait_started("item0", "item1", "item2", process=process)
        (run_root,) = kit.ws.glob(".orchestrate/runs/*")
        _wait_committed(run_root, 2, process)
        yield kit, run_root
    finally:
        kit.release("item1")
        process.communicate(timeout=120)
        kill_call_processes(kit)


def _wait_committed(run_root, count, process):
    deadline = time.monotonic() + 60
    while sum(row["status"] == "completed" for row in load_evaluated_view(run_root)["steps"].values()) < count:
        assert process.poll() is None and time.monotonic() < deadline, "items did not commit"
        time.sleep(0.05)


# D1: the run list

def test_a_running_run_s_row_says_what_runs_now(held):
    kit, run_root = held
    row = list_rows(_get(kit.ws, "/runs"))[f"/runs/w0/{run_root.name}"]
    label = next(step["label"] for step in step_rows(_get(kit.ws, f"/runs/w0/{run_root.name}"))
                 if step["status"] == "running")
    assert (row["status"], row["workflow"], row["meta"], row["Now"], row["Steps"]) == (
        "Running", "ws/main.orc", f"ws · started {_local_start(run_root)}", label, "2 done · 1 running")


def test_a_failed_run_s_row_names_the_failing_row_and_its_code(tmp_path):
    run_root = _failing_run(tmp_path)
    row = list_rows(_get(tmp_path, "/runs"))[f"/runs/w0/{run_root.name}"]
    assert (row["status"], row["Failed at"], row["Steps"]) == ("Failed", "fail — command_exit_nonzero", "1 done · 1 failed")


def test_a_completed_run_s_row_shows_its_result(tmp_path):
    run_root = _completed_run(tmp_path)
    row = list_rows(_get(tmp_path, "/runs"))[f"/runs/w0/{run_root.name}"]
    assert (row["status"], row["Result"], row["Steps"]) == ("Completed", "20", "3 done")


def test_the_run_list_shows_no_raw_run_id_or_iso_time(tmp_path):
    run_root = _completed_run(tmp_path)
    body = _get(tmp_path, "/runs").replace(f'href="/runs/w0/{run_root.name}"', "")
    started = load_evaluated_view(run_root)["started_at"]
    assert (run_root.name in body, started in body, started[:10] in body) == (False, False, False)


def test_status_filters_count_and_narrow_the_list(tmp_path):
    _completed_run(tmp_path)
    failed = _failing_run(tmp_path)
    body = _get(tmp_path, "/runs?status=attention")
    assert (filters(body), list(list_rows(body))) == (
        {"All 2": "/runs", "Running 0": "/runs?status=running", "Needs attention 1": "/runs?status=attention",
         "Completed 1": "/runs?status=completed"}, [f"/runs/w0/{failed.name}"])


def test_the_run_list_refreshes_while_a_run_runs_and_not_after(held, tmp_path):
    kit, _run_root = held
    (tmp_path / "ended").mkdir()
    _completed_run(tmp_path / "ended")
    assert (refreshes(_get(kit.ws, "/runs")), refreshes(_get(tmp_path / "ended", "/runs"))) == (True, False)


# D2, D3: the run page

def test_the_summary_bar_names_status_run_steps_and_usage(tmp_path):
    run_root = _failing_run(tmp_path)
    facts = summary(_get(tmp_path, f"/runs/w0/{run_root.name}"))
    assert (facts["status"], facts["workflow"], facts["meta"], facts["Steps"], facts["Usage"]) == (
        "Failed", f"{tmp_path.name}/fresh_flow.orc",
        f"{tmp_path.name} · run {run_root.name} · started {_local_start(run_root)}", "1 of 2 done", "no provider calls")


def test_an_unmetered_provider_run_s_usage_is_unknown(held):
    kit, run_root = held
    assert summary(_get(kit.ws, f"/runs/w0/{run_root.name}"))["Usage"] == "unknown"


def test_a_parallel_map_is_one_card_with_its_counts_and_one_row_per_item(held):
    kit, run_root = held
    body = _get(kit.ws, f"/runs/w0/{run_root.name}")
    rows = step_rows(body)
    assert ("3 items — 2 completed, 1 running" in body, sorted(row["status"] for row in rows),
            [row["sub"].startswith("attempt 1 · last output ") for row in rows if row["status"] == "running"]) == (
        True, ["completed", "completed", "running"], [True])


def test_a_finished_item_s_row_links_its_produced_file(held):
    kit, run_root = held
    rows = step_rows(_get(kit.ws, f"/runs/w0/{run_root.name}"))
    finished = [row for row in rows if row["status"] == "completed"]
    assert all(row["files"] and row["files"][0].endswith(f"/files/workspace/reviews/item{map_item(row['name'])[2]}.md")
               for row in finished)


def test_the_running_page_selects_the_item_in_flight_and_shows_its_stream(held):
    kit, run_root = held
    page = _get(kit.ws, f"/runs/w0/{run_root.name}")
    running = next(row for row in step_rows(page) if row["status"] == "running")
    facts = panel(page)
    assert (facts["identity"], facts["selected"], "item1: line two" in facts["text"],
            "Unmasked provider output" in facts["text"], refreshes(page)) == (
        running["name"], "Activity", True, True, True)


def test_a_tab_link_keeps_the_step_and_the_tab_is_shown(held):
    kit, run_root = held
    page = _get(kit.ws, f"/runs/w0/{run_root.name}")
    prompt = _get(kit.ws, panel(page)["tabs"]["Prompt"])
    assert (panel(prompt)["selected"], panel(prompt)["identity"], refreshes(prompt)) == (
        "Prompt", panel(page)["identity"], True)


def test_the_next_effect_is_shown_waiting_when_the_view_knows_it(tmp_path):
    run_root = _failing_run(tmp_path)
    memo = run_root / "memo.jsonl"
    lines = memo.read_bytes().splitlines(keepends=True)
    first_commit = next(index for index, line in enumerate(lines) if json.loads(line).get("record") == "committed")
    memo.write_bytes(b"".join(lines[:first_commit + 1]))   # a crash after `shown` committed
    view = load_evaluated_view(run_root)
    rows = step_rows(_get(tmp_path, f"/runs/w0/{run_root.name}"))
    assert view["next_effect"] is not None and (rows[-1]["name"], rows[-1]["status"]) == (view["next_effect"], "waiting")


def test_a_failed_run_selects_the_failed_row_and_its_errors_tab_shows_stderr_and_code(tmp_path):
    run_root = _failing_run(tmp_path)
    page = _get(tmp_path, f"/runs/w0/{run_root.name}")
    errors = panel(_get(tmp_path, panel(page)["tabs"]["Errors"]))
    assert (panel(page)["identity"].endswith("/ fail"), "<script>boom</script>" in errors["text"],
            "command_exit_nonzero" in errors["text"], refreshes(page)) == (True, True, True, False)


def test_the_result_tab_shows_the_value_and_the_selection_comes_from_the_query(tmp_path):
    run_root = _failing_run(tmp_path)
    shown = next(row for row in step_rows(_get(tmp_path, f"/runs/w0/{run_root.name}")) if row["name"].endswith("/ shown"))
    result = panel(_get(tmp_path, f"/runs/w0/{run_root.name}?step={quote(shown['name'], safe='')}&tab=result"))
    assert (result["identity"], result["selected"], '"<b>bad</b><img src=x>"' in result["text"]) == (
        shown["name"], "Result", True)


def test_a_hostile_stream_line_and_hostile_values_are_escaped(tmp_path):
    run_root = _failing_run(tmp_path)
    shown = next(row for row in step_rows(_get(tmp_path, f"/runs/w0/{run_root.name}")) if row["name"].endswith("/ shown"))
    pages = [_get(tmp_path, f"/runs/w0/{run_root.name}?step={quote(shown['name'], safe='')}&tab={tab}")
             for tab in ("activity", "result")]
    pages.append(_get(tmp_path, f"/runs/w0/{run_root.name}?tab=errors"))
    assert ("&lt;svg&gt;&lt;script&gt;log" in pages[0], any("<script>" in page or "<img src=x>" in page for page in pages)) \
        == (True, False)


_HOSTILE_MAP = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule hostile_map) (export run)
  (defworkflow run () -> List[Int]
    (list/map-effect ((repo (list "<img src=x>"))) :max 1 :parallel 1 :workspace repo
      (command-result fetch :argv ("python" SCRIPT) :returns Int))))
'''


def test_a_hostile_label_is_escaped_on_both_pages(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text('import os\nopen(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w").write("1")\n')
    (tmp_path / "<img src=x>").mkdir()
    (tmp_path / "hostile_map.orc").write_text(_HOSTILE_MAP.replace("SCRIPT", json.dumps(str(probe))))
    (tmp_path / "commands.json").write_text(json.dumps({"fetch": {"stable_command": ["python", str(probe)], "closure": []}}))
    before = _run_names(tmp_path)
    assert cli_inprocess(tmp_path, "run", "hostile_map.orc", "--command-boundaries-file", "commands.json").returncode == 0
    run_root = _new_run(tmp_path, before)
    page, listing = _get(tmp_path, f"/runs/w0/{run_root.name}"), _get(tmp_path, "/runs")
    (row,) = step_rows(page)
    assert ("<img src=x>" in row["label"], "<img src=x>" in page or "<img src=x>" in listing) == (True, False)


def test_the_commands_block_holds_report_and_resume_lines(tmp_path):
    run_root = _failing_run(tmp_path)
    page = _get(tmp_path, f"/runs/w0/{run_root.name}")
    commands = page.split('aria-label="Commands">', 1)[1].split("</div>", 1)[0]
    assert (f"orchestrator report --run-id {run_root.name}" in commands,
            f"orchestrator resume {run_root.name}" in commands, "<button" in page) == (True, True, False)


def test_the_activity_tab_shows_the_last_sixty_lines(tmp_path):
    (tmp_path / "shown.py").write_text('import os\nfor n in range(1, 101): print(f"line {n:03}")\n'
                                       'open(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w").write("1")\n')
    (tmp_path / "one.orc").write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule one) (export run)
  (defworkflow run () -> Int (command-result shown :argv ("python" "shown.py") :returns Int)))
''')
    (tmp_path / "commands.json").write_text(json.dumps({"shown": {"stable_command": ["python", "shown.py"], "closure": []}}))
    assert cli_inprocess(tmp_path, "run", "one.orc", "--command-boundaries-file", "commands.json").returncode == 0
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    shown = panel(_get(tmp_path, f"/runs/w0/{run_root.name}"))["text"]
    assert ("line 100" in shown, "line 041" in shown, "line 040" in shown) == (True, True, False)


def test_pages_read_without_changing_the_run(tmp_path):
    run_root = _failing_run(tmp_path)
    before = _tree_bytes(tmp_path)
    for target in ("/runs", f"/runs/w0/{run_root.name}", f"/runs/w0/{run_root.name}?tab=prompt",
                   f"/runs/w0/{run_root.name}?tab=errors"):
        _get(tmp_path, target)
    assert _tree_bytes(tmp_path) == before


def test_an_interrupted_run_shows_its_unfinished_row_interrupted_and_no_elapsed_time(tmp_path):
    run_root = _completed_run(tmp_path)
    memo = run_root / "memo.jsonl"
    memo.write_bytes(b"".join(memo.read_bytes().splitlines(keepends=True)[:3]))   # killed while `writer` ran
    listing, page = _get(tmp_path, "/runs"), _get(tmp_path, f"/runs/w0/{run_root.name}")
    row = list_rows(listing)[f"/runs/w0/{run_root.name}"]
    step = step_rows(page)[-1]
    assert (row["status"], row["Steps"], row["Elapsed"], summary(page)["Elapsed"], step["status"], step["time"]) == (
        "Interrupted", "1 done · 1 interrupted", "unknown", "unknown", "interrupted", "")


_RECORD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule record_result) (export run)
  (defrecord Out (report String) (rounds Int) (ok Bool))
  (defworkflow run () -> Out (record Out :report "reviews/r1/review.md" :rounds 2 :ok true)))
'''


def test_a_completed_record_result_reads_as_its_fields_with_paths_by_file_name(tmp_path):
    (tmp_path / "record_result.orc").write_text(_RECORD)
    assert cli_inprocess(tmp_path, "run", "record_result.orc").returncode == 0
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    row = list_rows(_get(tmp_path, "/runs"))[f"/runs/w0/{run_root.name}"]
    assert row["Result"] == "ok: true · report: review.md · rounds: 2"


def test_attempt_files_are_listed_by_name_with_a_differing_label_and_the_locator_as_title(held):
    kit, run_root = held
    page = _get(kit.ws, f"/runs/w0/{run_root.name}")
    attempt = kit.attempt_dir("item1").relative_to(run_root).as_posix()
    assert attempt_list(page) == [(name, f"run:{attempt}/{name}", suffix) for name, suffix in (
        ("result.json", ""), ("prompt.txt", ""), ("stderr.txt", ""), ("stdout.txt", "unmasked provider output"))]
