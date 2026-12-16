"""FT-1 stage A's kit (experiments/ft1): the task rule, the approval guard, the caps and ceiling, the programs, and
the stage rehearsed end to end on stand-ins on the smallest task. No provider is called."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.compare.repos import dump, load
from experiments.ft1 import stage_a
from experiments.ft1.stage_a import H, L, S
from experiments.seed_set.anchors import scoring_path_hash
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import commit, skip_without_sandbox

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / "experiments" / "ft1"
# FT-1's stage A tasks as the fork-and-tune plan names them (its "FT-1" section)
FT1_TASKS = ["12ea8483f0", "c68c574e64", "4618696441", "30b990b4ca", "b18207f951", "47fa3b42f9", "23c53f56f7",
             "3523bab32e"]


def test_the_rule_reproduces_the_named_eight_tasks_from_the_draw_seed():
    assert [task.removesuffix("-withheld") for task in stage_a.rule_order()[:8]] == FT1_TASKS


def test_the_oracle_record_selects_the_rules_first_passing_tasks_with_the_first_three_as_screen():
    found = load(stage_a.ORACLE)
    passing = [task for task in found["order"] if found["tasks"].get(task, {}).get("passed")]
    assert (found["selected"], found["screen"]) == (passing[:8], passing[:3])


def test_the_oracle_refuses_a_different_scoring_path(tmp_path, monkeypatch):
    oracle = tmp_path / "oracle.json"
    dump(oracle, {"scoring_path": "0" * 64})
    monkeypatch.setattr(stage_a, "ORACLE", oracle)
    with pytest.raises(SystemExit, match="measured on another scoring path"):
        stage_a.require_oracle(REPO)


def test_the_plans_row_form_with_a_placeholder_date_is_no_approval():
    form = f"| YYYY-MM-DD | APPROVE ft1-stage-a scope=stage-a runtime=abcdef1234 {stage_a.caps_text('stage-a')} | x |\n"
    with pytest.raises(SystemExit, match="no `APPROVE ft1-stage-a` row"):
        stage_a.approval(form, "abcdef1234" + "0" * 30)


def last_approval():
    """The committed plan's text and the runtime commit its last approval row names."""
    text = (REPO / stage_a.PLAN).read_text()
    return text, re.search(r"runtime=([0-9a-f]+)", stage_a.APPROVAL.findall(text)[-1]).group(1)


def test_the_committed_plan_refuses_a_runtime_its_last_approval_row_does_not_name():
    text, named = last_approval()
    with pytest.raises(SystemExit, match="another runtime"):
        stage_a.approval(text, ("f" if named[0] != "f" else "e") + named[1:] + "0" * (40 - len(named)))


def test_the_launcher_takes_the_last_approval_row_of_the_committed_plan():
    text, named = last_approval()
    assert stage_a.approval(text, named + "0" * (40 - len(named)))[1] == stage_a.APPROVAL.findall(text)[-1].strip()


def row(scope="stage-a", commit="abcdef1234", caps=None):
    return f"| 2026-12-10 | APPROVE ft1-stage-a scope={scope} runtime={commit} {caps or stage_a.caps_text(scope)} | owner |\n"


def test_an_approval_row_naming_the_runtime_and_the_kits_caps_gives_its_scope():
    assert stage_a.approval(row("wiring"), "abcdef1234" + "0" * 30)[0] == "wiring"


@pytest.mark.parametrize("text", [row(commit="fedcba9876"), row(caps="caps=sonnet:40,haiku:8,luna:8 ceiling=USD40"),
                                  row() + "| 2026-12-11 | STOP ft1-stage-a | owner |\n"])
def test_an_approval_row_for_another_runtime_other_caps_or_after_a_stop_is_refused(text):
    with pytest.raises(SystemExit):
        stage_a.approval(text, "abcdef1234" + "0" * 30)


def test_a_start_past_a_models_call_cap_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stage_a.reserve(ledger, "wiring", "a/haiku", H, 1)
    with pytest.raises(stage_a.Refused, match="cap"):
        stage_a.reserve(ledger, "wiring", "b/haiku", H, 1)


def test_a_start_whose_worst_case_would_pass_the_ceiling_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stage_a.reserve(ledger, "wiring", "a/pipeline", S, 3)
    stage_a.record(ledger, "settle", cell="a/pipeline", usd=6.6)
    with pytest.raises(stage_a.Refused, match="ceiling"):
        stage_a.reserve(ledger, "wiring", "a/luna", L, 1)


def test_a_cell_never_starts_twice(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stage_a.reserve(ledger, "stage-a", "a/luna", L, 1)
    with pytest.raises(stage_a.Refused, match="no cell runs twice"):
        stage_a.reserve(ledger, "stage-a", "a/luna", L, 1)


def test_a_pause_closes_starts_until_a_resume(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stage_a.record(ledger, "pause", cell="a/luna", limit={})
    with pytest.raises(stage_a.Refused, match="paused"):
        stage_a.reserve(ledger, "stage-a", "b/luna", L, 1)
    stage_a.record(ledger, "resume", reading="reset")
    assert stage_a.reserve(ledger, "stage-a", "b/luna", L, 1)["usd_reserved"] == 0.5


def test_a_start_left_unsettled_by_a_dead_launcher_counts_at_its_worst_case(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    stage_a.reserve(ledger, "stage-a", "a/pipeline", S, 3)
    stage_a.recover(ledger)
    assert stage_a.events(stage_a.rows(ledger), "settle")["a/pipeline"]["usd"] == 4.5


def offered_breach(tmp_path, home):
    """The session audit's verdict on one call of the rehearsal's stand-in init event, run with `home` as HOME."""
    from experiments.ft1 import rehearsal
    from experiments.seed_set import units
    script = tmp_path / "init.py"
    script.write_text("import os\nfrom pathlib import Path\n" + rehearsal.INIT_EVENT)
    call = tmp_path / "records" / "calls" / "1"
    call.mkdir(parents=True, exist_ok=True)
    (call / "provider.txt").write_text("claude")
    (call / "prompt.txt").write_text("a prompt")
    (call / "stdout.txt").write_text(subprocess.run([sys.executable, str(script)], env={"HOME": str(home)},
                                                    capture_output=True, text=True, check=True).stdout)
    return units.isolation_breach(tmp_path / "records")


def test_a_session_offered_a_tool_outside_the_frozen_allowlist_is_an_isolation_breach(tmp_path):
    assert "McpTaskCheck" in offered_breach(tmp_path, tmp_path)


def test_a_unit_whose_settings_deny_the_added_tool_passes_the_audit(tmp_path):
    stage_a.deny_tools(tmp_path)
    assert offered_breach(tmp_path, tmp_path) is None


def test_the_launcher_refuses_a_paid_run_without_the_spend_switch(tmp_path):
    done = subprocess.run([str(KIT / "run_stage_a.sh"), str(REPO), str(tmp_path / "work")], capture_output=True,
                          text=True, env={"PATH": closed_path(), "HOME": str(tmp_path)})
    assert (done.returncode, (tmp_path / "work").exists()) == (3, False)


@pytest.mark.parametrize("arm", ["pipeline", "sonnet"])
def test_each_program_compiles_and_its_dry_run_reports_its_effect_sites(tmp_path, arm):
    spec = stage_a.ARMS[arm]
    inputs = {"task": "t", "repo": str(tmp_path), "model": spec["model"], "effort": "medium"}
    (tmp_path / "inputs.json").write_text(json.dumps({key: inputs[key] for key in spec["inputs"]}))
    programs, seed = KIT / "programs", REPO / "experiments" / "seed_set" / "programs"
    done = subprocess.run([sys.executable, "-m", "orchestrator", "run", str(programs / spec["source"]),
                           "--entry-workflow", spec["entry"], "--source-root", str(programs),
                           "--provider-externs-file", str(seed / "providers.json"),
                           "--command-boundaries-file", str(seed / "commands.json"),
                           "--input-file", str(tmp_path / "inputs.json"), "--dry-run"],
                          capture_output=True, text=True, cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(REPO)})
    sites = {"pipeline": 4, "sonnet": 1}[arm]  # the pipeline's three provider sites and its visible check
    assert f"{sites} effect sites" in done.stdout + done.stderr


def test_the_stage_rehearsed_on_stand_ins_scores_each_arm_by_the_real_hidden_set(tmp_path, monkeypatch):
    skip_without_sandbox()
    from experiments.ft1 import rehearsal

    runtime_of = rehearsal.runtime_of

    def runtime_with_oracle_fixture(root):
        runtime, _ = runtime_of(root)
        path = stage_a.ORACLE.relative_to(REPO)
        recorded = load(runtime / path)
        # Give the disposable runtime a local admission fixture. Keep the recorded
        # task identities and omit the historical scoring observations.
        fixture = {"fixture": "offline rehearsal admission", "scoring_path": scoring_path_hash(runtime),
                   "selected": recorded["selected"], "screen": recorded["screen"],
                   "tasks": {task: {field: recorded["tasks"][task][field] for field in ("sha256", "passed")}
                             for task in recorded["selected"]}}
        return runtime, commit(runtime, {path: json.dumps(fixture)}, "FT-1 offline admission fixture")

    monkeypatch.setattr(rehearsal, "runtime_of", runtime_with_oracle_fixture)
    task = "30b990b4ca-withheld"  # two hidden nodes; the stand-ins' fourth scenario: the pipeline repairs, Luna fixes
    ns = rehearsal.setup(tmp_path / "rehearsal", only=(task,))
    try:
        launched = rehearsal.launch(ns, "--only", task)
        assert launched["exit"] == 0, launched
        found = load(ns.work / "results" / "readout.json")
        entries = stage_a.rows(ns.ledger)
    finally:
        rehearsal.cleanup(ns)
    cells = {cell["arm"]: (cell["status"], cell["passed"], cell["calls"]) for cell in found["cells"]
             if cell["task"] == task}
    launch_event = next(entry for entry in entries if entry["event"] == "launch")
    assert cells == {"pipeline": ("observed", True, 3), "sonnet": ("observed", False, 1),
                     "haiku": ("observed", False, 1), "luna": ("observed", True, 1)}
    assert not [name for name in launch_event["environment"] if stage_a.SECRET_NAMES.search(name)]
