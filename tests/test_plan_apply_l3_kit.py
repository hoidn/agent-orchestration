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
    record(tmp_path, "haiku", 1, passed=False, why="run failed", usd_total=0.5)

    text = run_l3.readout(tmp_path)

    assert "| opus | claude-opus-5-5 | 1 of 1 |" in text
    assert "| haiku | claude-haiku-5-5 | 0 of 1 |" in text
    incidents = text.split("Incidents")[1]
    assert "t2" in incidents and "opus" in incidents and "seed_set/tasks" in incidents
    assert "detected by scanning, not prevented" in text


def test_the_read_out_pairs_the_opus_plan_with_opus_alone_by_task(tmp_path):
    for order, (planned, alone) in enumerate([(True, False), (True, False), (True, True), (False, False)], start=1):
        record(tmp_path, "opus", order, passed=planned, usd_total=2.0)
        record(tmp_path, "direct", order, passed=alone, usd_total=1.0)
    record(tmp_path, "haiku", 1, passed=False, usd_total=0.5)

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
