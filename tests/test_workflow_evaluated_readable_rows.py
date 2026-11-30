"""Readable rows (design R1 to R6): the described view, one label, the in-flight set, map groups, produced files.

A parallel map of provider calls runs through the public command line against a `codex` stand-in on a closed
`PATH`. The stand-in writes `artifacts/<item>.md` and returns it as a path-typed field; while the workspace holds
`hold` it marks itself started and waits, so items are running when `report` and the dashboard read the run.
"""

from __future__ import annotations

from contextlib import contextmanager
import html
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from urllib.parse import quote

import pytest

from orchestrator.dashboard.projection import RunProjector
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.workflow.evaluated.views import duration_text, effect_label, load_evaluated_view, map_item
from tests.agent_session_shims import closed_path
from tests.dashboard_html import details_elements

REPO = Path(__file__).parents[1]
DEADLINE = 60
SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defpath Report :kind relpath :under "artifacts" :must-exist true)
  (defrecord Result (ok Bool) (report Report))
  (defworkflow run ((message String)) -> List[Result]
    (list/map-effect ((repo (list ITEMS))) :max COUNT :parallel PARALLEL :workspace repo
      (provider-result providers.review :prompt prompts.base
        :inputs (message) :model "chosen-model" :effort "low" :returns Result))))
'''
STANDIN = '''import json, os, sys, time
from pathlib import Path
sys.stdin.buffer.read()
name = Path.cwd().name
Path("../started").mkdir(exist_ok=True)
Path("../started/" + name).write_text("")
while Path("../hold").exists():
    time.sleep(0.05)
Path("../artifacts").mkdir(exist_ok=True)
Path("../artifacts/" + name + ".md").write_text("# report of " + name)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"ok": True, "report": "artifacts/" + name + ".md"}))
'''
RUN = ("run", "main.orc", "--provider-externs-file", "providers.json", "--prompt-externs-file", "prompts.json",
       "--input", "message=x")


def identity(index: int) -> str:
    return f"workflow:main::run / par-map:repo[{index}] / #1"


def _workspace(tmp_path: Path, count: int, parallel: int) -> Path:
    root = tmp_path / "ws"
    items = [f"i{index}" for index in range(count)]
    for item in items:
        (root / item).mkdir(parents=True)
    source = SOURCE.replace("ITEMS", " ".join(json.dumps(item) for item in items))
    (root / "main.orc").write_text(source.replace("COUNT", str(count)).replace("PARALLEL", str(parallel)))
    (root / "prompt.md").write_text("Review it.\n")
    (root / "providers.json").write_text(json.dumps({"providers.review": "codex"}))
    (root / "prompts.json").write_text(json.dumps({"prompts.base": {"asset_file": "prompt.md"}}))
    (root / "bin").mkdir()
    (root / "bin" / "codex").write_text(f"#!{sys.executable}\n{STANDIN}")
    (root / "bin" / "codex").chmod(0o700)
    return root


def _env(root: Path) -> dict[str, str]:
    return {**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}


def _orchestrator(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=root, env=_env(root),
                          capture_output=True, text=True, check=False, timeout=DEADLINE)


def _run_root(root: Path) -> Path:
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    return run_root


def _completed(tmp_path: Path, count: int = 2, parallel: int = 2) -> tuple[Path, Path]:
    root = _workspace(tmp_path, count, parallel)
    result = _orchestrator(root, *RUN)
    assert result.returncode == 0, result.stderr
    return root, _run_root(root)


@contextmanager
def _held(tmp_path: Path, count: int):
    """A run whose `count` items have all started and wait; released and finished on exit."""
    root = _workspace(tmp_path, count, count)
    (root / "hold").write_text("")
    process = subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", *RUN], cwd=root, env=_env(root),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + DEADLINE
        while len(list((root / "started").glob("*")) if (root / "started").exists() else []) < count:
            assert process.poll() is None and time.monotonic() < deadline, process.communicate()
            time.sleep(0.05)
        yield root, _run_root(root)
    finally:
        (root / "hold").unlink(missing_ok=True)
        process.communicate(timeout=DEADLINE)


def _report(root: Path, run_root: Path, fmt: str) -> str:
    result = _orchestrator(root, "report", "--run-id", run_root.name, "--format", fmt)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _section(text: str, heading: str) -> str:
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def _page(root: Path, run_root: Path) -> str:
    response = DashboardApp(RunScanner([root])).handle("GET", f"/runs/w0/{run_root.name}")
    assert response.status == 200
    return response.body.decode()


def test_a_described_row_carries_what_the_replay_knows(tmp_path):
    _root, run_root = _completed(tmp_path)
    call = load_evaluated_view(run_root, describe=True)["steps"][identity(0)]["call"]
    source = call.pop("source")
    assert (source.endswith("main.orc:7:7"), call) == (True, {
        "provider": "codex", "prompt": "prompt.md", "policy": {"model": "chosen-model", "effort": "low"},
        "workspace": "i0", "files": ["artifacts/i0.md"]})


def test_the_plain_view_and_the_published_state_carry_no_call(tmp_path):
    _root, run_root = _completed(tmp_path)
    published = json.loads((run_root / "state.json").read_bytes())
    rows = [*load_evaluated_view(run_root)["steps"].values(), *published["steps"].values()]
    assert [row for row in rows if "call" in row] == []


def test_report_json_only_gains_call(tmp_path):
    root, run_root = _completed(tmp_path)
    steps = json.loads(_report(root, run_root, "json"))["steps"]
    assert all(step["call"]["provider"] == "codex" for step in steps)


def test_a_label_names_the_item_its_directory_and_what_runs(tmp_path):
    _root, run_root = _completed(tmp_path)
    row = load_evaluated_view(run_root, describe=True)["steps"][identity(1)]
    assert effect_label(row) == "repo[1] i1 — codex · chosen-model · low"


_AGY = {"provider": "agy", "policy": {"model": "gemini-4-carbon", "effort": "high"}}


@pytest.mark.parametrize("identity,label", [
    ("workflow:main::run / loop:s[2] / carbon", "round 2 · carbon — agy · gemini-4-carbon · high"),
    ("workflow:main::run / loop:s[1] / else / #1", "round 1 — agy · gemini-4-carbon · high"),
    ("workflow:main::run / reviews / body / par-map:r[3] / then / #1", "reviews — r[3] — agy · gemini-4-carbon · high"),
    ("workflow:main::run / #2", "agy · gemini-4-carbon · high"),
    ("workflow:main::run / plan=draft / loop:l / exhausted / ok", "plan=draft · loop:l · exhausted · ok — agy · gemini-4-carbon · high"),
])
def test_a_label_starts_with_the_row_s_place_in_the_program(identity, label):
    assert effect_label({"identity": identity, "call": _AGY}) == label


@pytest.mark.parametrize("identity,label", [
    ("workflow:main::run / fail", "fail"),
    ("workflow:main::run / loop:s[1] / fail", "round 1 — fail"),
    ("workflow:main::run / fail / then / check", "fail · check — fail"),
])
def test_a_label_never_says_the_same_name_twice_in_a_row(identity, label):
    assert effect_label({"identity": identity, "call": {"command": "fail"}}) == label


def test_a_row_without_call_is_labelled_by_its_identity(tmp_path):
    _root, run_root = _completed(tmp_path)
    assert effect_label(load_evaluated_view(run_root)["steps"][identity(0)]) == identity(0)


@pytest.mark.parametrize("text,item", [
    ("workflow:main::run / par-map:repo[3] / #1", "repo[3]"),
    ("workflow:main::run / reviews / body / par-map:r[12]", "r[12]"),
    ("workflow:main::run / loop:l[2] / step", None),
    ("workflow:main::run / step", None),
])
def test_map_item_is_the_item_segment_of_a_parallel_map(text, item):
    assert map_item(text) == item


@pytest.mark.parametrize("seconds,text", [(0.061, "61 ms"), (45, "45s"), (512, "8m 32s"), (7500, "2h 5m")])
def test_durations_read_as_a_person_says_them(seconds, text):
    assert duration_text(seconds) == text


def test_every_running_item_is_in_flight_in_report_and_dashboard(tmp_path):
    with _held(tmp_path, 3) as (root, run_root):
        entries = _section(_report(root, run_root, "md"), "## In Flight").strip().splitlines()
        record = next(run for run in RunScanner([root]).scan().runs if run.run_root == run_root)
        nodes = RunProjector().project_detail(record).cursor.nodes
        assert ([any(f"repo[{index}]" in entry for entry in entries) for index in range(3)],
                sorted(node.step_id for node in nodes)) == ([True] * 3, sorted(identity(index) for index in range(3)))


def test_report_json_keeps_current_step_while_items_run(tmp_path):
    with _held(tmp_path, 2) as (root, run_root):
        run = json.loads(_report(root, run_root, "json"))["run"]
        assert run["current_step"]["identity"] in {identity(0), identity(1)}


def test_report_markdown_prints_inputs_as_json_and_one_table_row_per_effect(tmp_path):
    root, run_root = _completed(tmp_path)
    markdown = _report(root, run_root, "md")
    inputs = json.loads(_section(markdown, "## Inputs").strip().removeprefix("```json").removesuffix("```"))
    table = [line for line in _section(markdown, "## Steps").splitlines() if line.startswith("| ") and "codex" in line]
    assert (inputs, len(table), all("artifacts/i" in line for line in table)) == ({"message": "x"}, 2, True)


def test_report_markdown_details_keep_the_identity_and_the_source(tmp_path):
    root, run_root = _completed(tmp_path)
    steps = _section(_report(root, run_root, "md"), "## Steps")
    assert (steps.count(f"- identity: `{identity(0)}`"), steps.count("main.orc:7:7")) == (1, 2)


def test_report_markdown_introduces_a_map_with_its_counts(tmp_path):
    root, run_root = _completed(tmp_path)
    assert "map workflow:main::run over repo: 2 items — 2 completed" in _report(root, run_root, "md")


def test_a_map_is_one_open_group_and_its_produced_file_is_served(tmp_path):
    root, run_root = _completed(tmp_path)
    page = _page(root, run_root)
    (href,) = {link for link in re.findall(r'href="([^"]*/files/workspace/[^"]*)"', page) if "i0.md" in link}
    served = DashboardApp(RunScanner([root])).handle("GET", html.unescape(href))
    assert (details_elements(page), served.status, "report of i0" in served.body.decode()) == ([True], 200, True)


def test_a_map_of_thirty_items_is_folded_closed(tmp_path):
    root, run_root = _completed(tmp_path, count=30, parallel=8)
    page = _page(root, run_root)
    assert (details_elements(page), "30 items — 30 completed" in page) == ([False], True)


def test_the_effect_page_prints_the_identity_and_an_invalidate_command_that_works(tmp_path):
    root, run_root = _completed(tmp_path)
    app = DashboardApp(RunScanner([root]))
    page = app.handle("GET", f"/runs/w0/{run_root.name}/steps/{quote(identity(1), safe='')}").body.decode()
    (command,) = [html.unescape(text) for text in re.findall(r"<pre>(cd [^<]*invalidate[^<]*)</pre>", page)]
    words = shlex.split(command)
    assert words[:3] == ["cd", str(root.resolve()), "&&"] and words[5:] == [run_root.name, identity(1)]
    assert _orchestrator(root, *words[4:]).returncode == 0


def test_rows_without_a_provider_or_a_command_are_labelled_by_their_identities(tmp_path):
    from tests.test_workflow_evaluated_cli import _run_cli as run_cli
    from tests.test_workflow_evaluated_run_ref import _authority, _repeated_fixture
    parent, source, refs = _repeated_fixture(tmp_path, child_target="2.40", structure="nested", forwarding=True)
    assert run_cli(parent, str(source), "--run-ref-root", str(refs)).returncode == 0
    authority, _snapshot = _authority(parent)
    rows = [row for row in load_evaluated_view(authority.run_root, describe=True)["steps"].values()
            if "call" in row and "provider" not in row["call"] and "command" not in row["call"]]
    assert (len(rows), [effect_label(row) for row in rows]) == (2, [row["identity"] for row in rows])
