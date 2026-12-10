"""Offline schedule assembly from canonical synthetic seed-selection receipts."""

import hashlib
import json
import subprocess
import sys

import pytest

from experiments.seed_select import allocation_sim, judge, run, schedule, selection_readout
from tests.experiments.seed_select_judge_support import git, repo, write_candidate, write_synthetic_gate


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rebind_gate(fixture, sides):
    family = json.loads(fixture["family_path"].read_text())
    family.update({"packages": {task: f"package:{task}" for task in family["tasks"]},
                   "tiers": dict.fromkeys(family["tasks"], "T1"), "sides": sides})
    family["identity"] = run.family_identity(family)
    fixture["family_path"].write_text(json.dumps(family))

    entries = [json.loads(line) for line in fixture["ledger_path"].read_text().splitlines()]
    for row in entries:
        if row.get("event") == "seed_identity":
            row["family"] = family["identity"]
    fixture["ledger_path"].write_text("".join(json.dumps(row) + "\n" for row in entries))

    ratings = json.loads(fixture["ratings_path"].read_text())
    ratings["family_identity"] = family["identity"]
    derived = judge._gate_decision(ratings, entries, family)
    ratings.update({"primary": derived["primary"], "selected_judge": derived["selected_judge"]})
    fixture["ratings_path"].write_text(json.dumps(ratings))
    raw_ledger = fixture["ledger_path"].read_bytes()
    gate = {"schema": judge.SCHEMA_GATE, "family_identity": family["identity"],
            "source_mode": "rehearsal", **derived,
            "ledger_prefix_bytes": len(raw_ledger),
            "ledger_sha256": hashlib.sha256(raw_ledger).hexdigest(),
            "ratings_file": str(fixture["ratings_path"]),
            "ratings_sha256": digest(fixture["ratings_path"])}
    fixture["gate_path"].write_text(json.dumps(judge._jsonable(gate)))
    fixture["family"] = family
    fixture["gate"] = judge.load_gate(fixture["gate_path"], family_path=fixture["family_path"],
                                      ledger_path=fixture["ledger_path"])
    return fixture


def make_s6_fixture(tmp_path):
    fixture = write_synthetic_gate(tmp_path)
    family = json.loads(fixture["family_path"].read_text())
    fixture = rebind_gate(fixture, dict.fromkeys(family["tasks"], "search"))
    sim = synthetic_simulation(fixture["family"])
    sim_path = tmp_path / "allocation.json"
    sim_path.write_text(json.dumps(sim))
    fixture["simulation_path"] = sim_path
    fixture["budget"] = sim["fixed_trial_budget"]
    return fixture


def synthetic_simulation(family):
    tasks = family["tasks"]
    ft1 = {"mode": "rehearsal", "selected": ["ft1-a", "ft1-b", "ft1-c"],
           "cells": [{"task": task, "arm": "haiku", "status": "observed", "passed": index != 1}
                     for index, task in enumerate(("ft1-a", "ft1-b", "ft1-c"))]}
    screen, cells = {}, []
    for index, task in enumerate(tasks):
        haiku, sonnet = [False, False], index < 4
        screen[task] = {"runs": [False, *haiku], "run_statuses": ["observed"] * 3,
                        "sonnet": sonnet, "sonnet_status": "observed", "screen_terminal": True,
                        "band": "in band" if sonnet else "too hard"}
        cells.extend({"cell": f"s4/{task}/direct_haiku/{trial}", "status": "observed", "passed": passed}
                     for trial, passed in enumerate(haiku))
        cells.append({"cell": f"s4/{task}/direct_sonnet/0", "status": "observed", "passed": sonnet})
    s4 = {"stage": "s4", "mode": "rehearsal", "family_identity": family["identity"],
          "runtime": "a" * 40, "wide_identity": "synthetic-wide", "screen": screen, "cells": cells}
    return allocation_sim.run_simulation(family, ft1, s4, seed=20261210, reps=2, synthetic=True)


def test_s6_builds_readout_compatible_equal_schedule_with_mode_and_call_receipt(tmp_path):
    fixture = make_s6_fixture(tmp_path)
    out = tmp_path / "s6-schedule.json"
    done = subprocess.run(
        [sys.executable, "-m", "experiments.seed_select.schedule", "--stage", "s6",
         "--family", str(fixture["family_path"]), "--gate", str(fixture["gate_path"]),
         "--ledger", str(fixture["ledger_path"]), "--simulation", str(fixture["simulation_path"]),
         "--allocation-rule", "equal_paired", "--budget-units", str(fixture["budget"]),
         "--out", str(out)], capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stderr
    found = json.loads(out.read_text())

    family = json.loads(fixture["family_path"].read_text())
    assert selection_readout.validate_schedule(family, found)
    observed = selection_readout.readout(fixture["family_path"], out, fixture["ledger_path"])
    assert observed["qualified"] is False
    assert observed["decision_ready"] is False
    assert observed["mode"] == "unrecorded"
    assert all(row["quality"] is None for row in observed["arms"].values())
    assert found["tasks"] == fixture["gate"]["in_band"]
    assert found["source_mode"] == "rehearsal"
    assert found["schedule_status"] == "draft"
    assert found["spend_authorized"] is False
    assert found["allocation"] == "equal_paired"
    assert found["allocation_decision"]["simulator_report"]["sha256"] == digest(fixture["simulation_path"])
    assert found["trials"] == dict.fromkeys(run.CANDIDATES, 4)
    assert len(found["worst_case_calls"]["program_cells"]) == 8 * len(found["tasks"]) * 4
    assert found["worst_case_calls"]["program_by_model"] == {
        run.H: 4 * len(found["tasks"]) * 16,
        run.L: 4 * len(found["tasks"]) * 3,
        run.S: 0,
    }
    assert found["worst_case_calls"]["total"] == found["worst_case_calls"]["program_total"]
    repair_cell = f"s6/{found['tasks'][0]}/check_repair/0"
    assert found["worst_case_calls"]["program_cells"][repair_cell] == {
        "by_model": {run.H: 3}, "total": 3,
    }
    repair = found["programs"]["check_repair"]["dimensions"]
    assert {row["role"]: row["calls"] for row in repair["roles"]}["repairer"] == [
        {"prompt": "repair-prompt", "model": run.H, "effort": run.EFFORT, "max_calls": 2}
    ]
    assert repair["placement_options"] == {
        "models": [run.H, run.L, run.S], "efforts": ["low", "medium", "high"],
        "named": [{"role": "repairer", "model": run.S, "effort": run.EFFORT}],
    }
    assert all(row["allowed_models"] == [run.H, run.L, run.S]
               and row["allowed_efforts"] == ["low", "medium", "high"] for row in repair["roles"])
    assert repair["structure"]["loop_maxima"] == [2]
    assert "wide-check" in repair["structure"]["local_steps"]
    assert len(repair["prompt_sentences"]["implement"]) == 3
    best_of_two = found["programs"]["best_of_2"]["dimensions"]["roles"]
    implementer = next(row for row in best_of_two if row["role"] == "implementer")
    assert {call["model"] for call in implementer["calls"]} == {run.H, run.L}
    assert out.is_file()


def test_s6_refuses_adaptive_choice_instead_of_rewriting_it_as_equal(tmp_path):
    fixture = make_s6_fixture(tmp_path)
    with pytest.raises(ValueError, match="adaptive.*only assembles equal_paired"):
        schedule.build_schedule(
            stage="s6", family_path=fixture["family_path"], gate_path=fixture["gate_path"],
            ledger_path=fixture["ledger_path"], simulation_path=fixture["simulation_path"],
            allocation_rule="ttts", budget_units=fixture["budget"],
        )


def test_s6_rejects_coordinator_budget_that_differs_from_equal_schedule(tmp_path):
    fixture = make_s6_fixture(tmp_path)
    with pytest.raises(ValueError, match="coordinator budget.*differs"):
        schedule.build_schedule(
            stage="s6", family_path=fixture["family_path"], gate_path=fixture["gate_path"],
            ledger_path=fixture["ledger_path"], simulation_path=fixture["simulation_path"],
            allocation_rule="equal_paired", budget_units=fixture["budget"] - 1,
        )


def test_s7_builds_confirmation_from_replayed_search_and_verified_second_screen(tmp_path, monkeypatch):
    fixture = make_s6_fixture(tmp_path)
    family = fixture["family"]
    sides = {task: ("held-out" if task in fixture["gate"]["in_band"][-2:] else "search")
             for task in family["tasks"]}
    fixture = rebind_gate(fixture, sides)
    family = fixture["family"]
    extra = {
        "schema": "seed-select-second-family-v1",
        "parent_family_identity": family["identity"],
        "frozen_at": run.FREEZE_AT + 7 * 86400,
        "tasks": ["task-withheld"],
        "packages": {"task-withheld": "oracle-task-hash"},
        "sides": {"task-withheld": "held-out"},
    }
    extra["identity"] = run.family_identity(extra)
    extra_path = tmp_path / "second_family.json"
    extra_path.write_text(json.dumps(extra))

    runtime, base, task_root = repo(tmp_path)
    monkeypatch.setattr(run, "oracle_entry", lambda task: {"sha256": extra["packages"][task]})
    slots = [("s7a/task-withheld/direct_luna/0", run.L, False),
             ("s7a/task-withheld/direct_haiku/0", run.H, True),
             ("s7a/task-withheld/direct_haiku/1", run.H, False)]
    recorded = []
    for slot, model, passed in slots:
        records, facts = write_candidate(tmp_path / "s7a-work", runtime, base, task_root, slot,
                                         "solution", model=model, passed=passed)
        facts.update({"calls": 1, "tokens": 10, "wall_sec": 1, "usd": 0,
                      "why": None, "scan_hits": [], "over_reserved": False,
                      "visible_node_passed": passed, "hidden_failing": [],
                      "usd_missing": [], "codex_weekly_used": None,
                      "claude_weekly_used": None, "wide_check_passed": passed})
        (records / "seed-select.json").write_text(json.dumps(facts))
        recorded.append((slot, records, facts))
    runtime_id = git(runtime, "rev-parse", "HEAD")
    entries = [json.loads(line) for line in fixture["ledger_path"].read_text().splitlines()]
    entries.append({"event": "seed_identity", "stage": "s7a", "family": family["identity"],
                    "second_family": extra["identity"], "mode": "rehearsal", "runtime": runtime_id})
    for slot, records, facts in recorded:
        arm = slot.split("/")[2]
        entries.append({"event": "start", "cell": slot, "calls": run.CALLS[arm],
                        "usd_reserved": run.worst_usd(arm)})
        entries.append({"event": "prepared", "cell": slot, "records": str(records)})
        entries.append({"event": "settle", "cell": slot, "records": str(records),
                        **run.summary(facts, arm)})
    fixture["ledger_path"].write_text("".join(json.dumps(row) + "\n" for row in entries))
    assert not any(row.get("event") == "seed_identity" and row.get("stage") == "s7" for row in entries)

    programs = schedule._programs(("direct_haiku", "direct_luna", "check_repair"), schedule.PROGRAMS)
    gate_sha = digest(fixture["gate_path"])
    source_path = tmp_path / "s6-readout.json"
    source_path.write_text(json.dumps({
        "stage": "s6", "family_identity": family["identity"], "mode": "rehearsal",
        "measure": fixture["gate"]["primary"], "decision_ready": True,
        "finalists": ["check_repair"], "sources": {"gate": {"sha256": gate_sha}},
    }))
    monkeypatch.setattr(selection_readout, "replay_search", lambda *_: {
        "decision_ready": True, "finalists": ["check_repair"],
        "mode": "rehearsal", "family_identity": family["identity"],
        "measure": fixture["gate"]["primary"],
        "artifacts": {arm: {"sha256": programs[arm]["sha256"]}
                      for arm in ("direct_haiku", "direct_luna", "check_repair")},
    })

    found = schedule.build_schedule(
        stage="s7", family_path=fixture["family_path"], gate_path=fixture["gate_path"],
        ledger_path=fixture["ledger_path"], second_family_path=extra_path,
        search_readout_path=source_path, out_path=tmp_path / "s7-schedule.json",
    )

    expected_first = [task for task in family["tasks"]
                      if task in fixture["gate"]["in_band"] and family["sides"][task] == "held-out"]
    assert found["tasks"] == expected_first + ["task-withheld"]
    assert found["finalists"] == ["check_repair"]
    assert found["trials"] == {"direct_haiku": 4, "direct_luna": 4,
                                "direct_sonnet": 1, "check_repair": 4}
    assert found["source_mode"] == "rehearsal"
    assert found["spend_authorized"] is False
    assert found["worst_case_calls"]["program_total"] == 21 * len(found["tasks"])
    assert found["worst_case_calls"]["total"] == found["worst_case_calls"]["program_total"]
    sonnet_cell = f"s7/{found['tasks'][0]}/direct_sonnet/0"
    assert found["worst_case_calls"]["program_cells"][sonnet_cell] == {
        "by_model": {run.S: 1}, "total": 1,
    }
    merged = family | {"tasks": family["tasks"] + extra["tasks"],
                       "sides": family["sides"] | extra["sides"]}
    assert selection_readout.validate_schedule(merged, found)

