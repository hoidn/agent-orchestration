"""L3's read-out (experiments/plan_apply_check/run_l3.py) on stand-in run records; nothing is launched."""
from __future__ import annotations

import json

from experiments.plan_apply_check import run_l3


def record(directory, arm, order, **facts):
    path = directory / f"{arm}-{order}"
    path.mkdir()
    (path / "result.json").write_text(json.dumps({"arm": arm, "order": order, "task": f"t{order}", **facts}))


def test_a_run_with_a_scan_hit_is_an_incident_outside_the_pass_counts(tmp_path):
    record(tmp_path, "opus", 1, passed=True, usd_total=1.0)
    record(tmp_path, "opus", 2, passed=None, incident="scan hits: 1", scan_hits=["tool call names seed_set/tasks"],
           scored_passed=True, usd_total=1.0)
    record(tmp_path, "direct", 1, passed=False, why="run failed", usd_total=0.5)

    text = run_l3.readout(tmp_path)

    assert "| opus | claude-opus-5-5 | 1 of 1 |" in text
    assert "| direct | claude-opus-5-5 alone | 0 of 1 |" in text
    assert "haiku" not in text.split("By task")[0]
    incidents = text.split("Incidents")[1]
    assert "t2" in incidents and "opus" in incidents and "seed_set/tasks" in incidents
    assert "detected by scanning, not prevented" in text


def test_the_read_out_pairs_the_opus_plan_with_opus_alone_by_task(tmp_path):
    for order, (planned, alone) in enumerate([(True, False), (True, False), (True, True), (False, False)], start=1):
        record(tmp_path, "opus", order, passed=planned, usd_total=2.0)
        record(tmp_path, "direct", order, passed=alone, usd_total=1.0)

    text = run_l3.readout(tmp_path)

    assert "| direct | claude-opus-5-5 alone | 1 of 4 |" in text
    paired = text.split("Opus-planned against Opus alone")[1]
    assert "4 tasks" in paired and "2 only planned" in paired and "0 only alone" in paired
    assert "inconclusive" in paired
    assert "USD 8.0000 against USD 4.0000" in paired


def test_the_direct_program_compiles():
    from orchestrator.workflow_lisp.build import FrontendBuildRequest
    from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
    source = run_l3.KIT / "l3_direct" / "direct.orc"
    built = build_closed_program_bundle(FrontendBuildRequest(
        source_path=source, entry_workflow="direct::run", provider_externs_path=source.parent / "providers.json",
        workspace_root=source.parent))
    assert built.program.tree["entry"] == "workflow:direct::run"


def test_the_read_out_quotes_stage_a_by_task_beside_the_arms_never_pooled(tmp_path):
    records = tmp_path / "records"
    records.mkdir()
    record(records, "opus", 1, passed=True, usd_total=2.0)
    record(records, "direct", 1, passed=False, usd_total=1.0)
    stage_a = tmp_path / "readout.json"
    stage_a.write_text(json.dumps({"cells": [
        {"task": "t1", "arm": arm, "passed": passed} for arm, passed in
        (("pipeline", True), ("sonnet", True), ("haiku", False), ("luna", False))]}))

    text = run_l3.readout(records, stage_a)

    row = next(line for line in text.splitlines() if line.startswith("| t1 |"))
    assert row.split("|")[2:8] == [" pass ", " fail ", " pass ", " pass ", " fail ", " fail "]
    assert "not pooled" in text
    assert "| opus | claude-opus-5-5 | 1 of 1 |" in text


def test_no_task_separating_the_arms_gives_no_interval(tmp_path):
    record(tmp_path, "opus", 1, passed=True, usd_total=2.0)
    record(tmp_path, "direct", 1, passed=True, usd_total=1.0)
    paired = run_l3.readout(tmp_path).split("Opus-planned against Opus alone")[1]
    assert "no task separates" in paired and "inconclusive" in paired


def events(path, *names):
    path.write_text("".join(json.dumps({"seq": i, "event": name}) + "\n" for i, name in enumerate(names)))


def test_stage_a_counts_as_stopped_on_a_stop_or_when_every_started_cell_settled(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(run_l3, "FT1_LEDGER", ledger)
    assert not run_l3.ft1_stopped()
    events(ledger, "start", "prepared", "settle", "start", "prepared")
    assert not run_l3.ft1_stopped()
    events(ledger, "start", "prepared", "settle", "start", "prepared", "settle")
    assert run_l3.ft1_stopped()
    events(ledger, "start", "pause")
    assert not run_l3.ft1_stopped()
    events(ledger, "start", "stop")
    assert run_l3.ft1_stopped()


def test_the_task_list_comes_from_its_file_and_copies_shadow_study_2s_packages(tmp_path, monkeypatch):
    listed = tmp_path / "tasks.json"
    listed.write_text(json.dumps({"tasks": ["b-withheld", "a-withheld"]}))
    (tmp_path / "copies" / "a-withheld").mkdir(parents=True)
    monkeypatch.setattr(run_l3, "TASK_LIST", listed)
    monkeypatch.setattr(run_l3, "COPIES", tmp_path / "copies")
    assert run_l3.tasks() == ["b-withheld", "a-withheld"]
    assert run_l3.package("a-withheld") == tmp_path / "copies" / "a-withheld"
    assert run_l3.package("b-withheld") == run_l3.FT1_RT / "experiments/seed_set/tasks" / "b-withheld"


def test_package_paths_are_hits_only_where_the_workspace_tree_holds_no_packages(tmp_path):
    old = run_l3.named_patterns("c" * 40, tmp_path, tree_holds_packages=False)
    later = run_l3.named_patterns("c" * 40, tmp_path, tree_holds_packages=True)
    assert "seed_set/tasks" in old and "hidden_tests.txt" in old
    assert "seed_set/tasks" not in later and "hidden_tests.txt" not in later
    assert {"/home/ollie/Documents/agent-orchestration", "c" * 40, "c" * 10} <= set(later)


def test_a_mined_task_finds_its_fix_commit_in_the_l3_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(run_l3, "FT1_RT", run_l3.CHECKOUT)
    mined = tmp_path / "mined.jsonl"
    mined.write_text(json.dumps({"withheld_id": "dddddddddd-withheld", "commit": "d" * 40}) + "\n")
    monkeypatch.setattr(run_l3, "MINED_ROWS", mined)
    assert run_l3.fix_commit("dddddddddd-withheld") == "d" * 40
