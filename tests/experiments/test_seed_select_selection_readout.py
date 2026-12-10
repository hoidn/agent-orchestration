"""Offline selection contracts: whole-task pairing, frozen lineage, and actual failed-run costs."""
import hashlib
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from experiments.seed_select import selection_readout as selection


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True))
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def study(tmp_path, stage="s6", count=8):
    tasks = [f"task-{i}" for i in range(count)]
    family = {"tasks": tasks, "packages": {t: "oracle" for t in tasks},
              "sides": {t: "search" if stage == "s6" else "held-out" for t in tasks}}
    family["identity"] = hashlib.sha256(json.dumps(family, sort_keys=True).encode()).hexdigest()
    family_path = write(tmp_path / "family.json", family)
    table = write(tmp_path / "prices.json", {"models": {"claude-haiku-5-5": {"input": 1}}})
    arms = ("direct_haiku", "direct_luna", "direct_sonnet", "check_repair") if stage == "s7" else selection.CANDIDATES
    programs = {}
    for arm in arms:
        program = tmp_path / f"{arm}.orc"
        program.write_text("(defworkflow run () 1)\n")
        programs[arm] = {"path": str(program), "sha256": digest(program),
                         "dimensions": {"roles": ["implementer"], "models": ["claude-haiku-5-5"],
                                        "efforts": ["low", "medium", "high"], "prompts": [["Change.", "Check."]],
                                        "structure": ["rounds"]}}
    manifest = {"schema": "seed-select-schedule-v1", "stage": stage, "family_identity": family["identity"],
                "tasks": tasks, "trials": {a: (1 if a == "direct_sonnet" else (min(4, max(2, math.ceil(22/count))) if stage == "s6" else 4)) for a in arms},
                "programs": programs, "price_table": {"path": str(table), "sha256": digest(table)}}
    if stage == "s7":
        manifest["finalists"] = ["check_repair"]
    manifest_path = write(tmp_path / "schedule.json", manifest)
    entries = [{"event": "seed_identity", "stage": stage, "schedule": digest(manifest_path), "runtime": "synthetic", "mode": "rehearsal",
                "family": family["identity"]}]
    for task in tasks:
        for arm in arms:
            for trial in range(manifest["trials"][arm]):
                cell = f"{stage}/{task}/{arm}/{trial}"
                entries += [{"event": "start", "cell": cell, "stage": stage,
                             "calls": dict(selection.run.CALLS[arm]), "usd_reserved": selection.run.worst_usd(arm)},
                            {"event": "settle", "cell": cell, "status": "observed", "outcome": "completed",
                             "passed": arm == "check_repair", "calls": 1, "tokens": 20,
                             "usd": 0.1, "usd_metered": 0.1, "wall_sec": 2}]
    return family_path, manifest_path, entries


def test_search_uses_task_means_and_freezes_top_nonbaseline(tmp_path):
    family, schedule, entries = study(tmp_path)
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
    assert result["finalists"] == ["check_repair"]
    assert result["complete_tasks"] == 8
    assert result["arms"]["check_repair"]["quality"] == 1
    assert result["decision_ready"] is True


def test_partial_task_is_dropped_and_cannot_freeze_finalists(tmp_path):
    family, schedule, entries = study(tmp_path)
    entries.pop()
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
    assert result["complete_tasks"] == 7
    assert result["finalists"] == []
    assert result["decision_ready"] is False
    assert result["coverage"]["pending_cells"] == ["s6/task-7/test_first/2"]
    assert result["spend"]["stage_incurred_usd"] == pytest.approx(19.1)
    assert result["spend"]["in_flight_reserved_usd"] == 1.5


def test_failed_runs_keep_zero_quality_cost_and_completion(tmp_path):
    family, schedule, entries = study(tmp_path)
    row = next(r for r in entries if r.get("cell") == "s6/task-0/check_repair/0" and r["event"] == "settle")
    row.update(outcome="failed", passed=False, usd=.4)
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
    arm = result["arms"]["check_repair"]
    assert arm["quality"] == 23 / 24
    assert arm["completion"] == 23 / 24
    assert arm["cost"] == pytest.approx(2.7 / 24)


def test_void_task_is_explicit_and_does_not_create_confirmed_seed(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    row = next(r for r in entries if r.get("cell") == "s7/task-0/direct_haiku/0" and r["event"] == "settle")
    row.update(status="excluded", passed=None, why="contaminated")
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
    assert result["complete_tasks"] == 7
    assert result["coverage"]["dropped"]["task-0"] == [{"cell": "s7/task-0/direct_haiku/0", "reason": "excluded: contaminated"}]
    assert result["seeds"] == []
    assert result["decision_ready"] is False


def test_confirmation_exact_sign_flip_holm_bootstrap_and_seed_artifact(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
    assert result["seeds"] == ["check_repair"]
    assert result["primary_seed"] == "check_repair"
    contrast = result["contrasts"]["check_repair"]["direct_haiku"]
    assert contrast["p_one_sided_exact"] == "1/256"
    assert contrast["interval90"] == [1.0, 1.0]
    assert result["artifacts"]["check_repair"]["lines"] == 1
    assert result["artifacts"]["check_repair"]["dimensions"]["roles"] == ["implementer"]


def test_holm_uses_all_finalists_and_exact_boundaries():
    got = selection.holm({"a": Fraction(1, 60), "b": Fraction(1, 40), "c": Fraction(1, 20)})
    assert all(row["passed"] for row in got.values())
    assert got["a"]["adjusted_exact"] == "1/20"
    got = selection.holm({"a": Fraction(1, 59), "b": Fraction(1, 100), "c": Fraction(1, 10)})
    assert got["b"]["passed"] is True
    assert got["c"]["passed"] is False


def test_no_gate_or_unfrozen_schedule_never_emits_finalists(tmp_path):
    family, schedule, entries = study(tmp_path)
    for qualified, source in ((False, entries), (True, entries[1:])):
        result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), source,
                                   measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=qualified)
        assert result["decision_ready"] is False
        assert result["finalists"] == []
        assert result["arms"]["check_repair"]["quality"] == (1 if qualified else None)


def test_changed_program_and_wrong_task_side_are_rejected(tmp_path):
    family, schedule, entries = study(tmp_path)
    raw_family, raw_schedule = json.loads(family.read_text()), json.loads(schedule.read_text())
    Path(raw_schedule["programs"]["check_repair"]["path"]).write_text("changed\n")
    with pytest.raises(ValueError, match="program.*changed"):
        selection.analyze(raw_family, raw_schedule, entries, measure="fallback: hidden tests", qualified=True)
    raw_family["sides"]["task-0"] = "held-out"
    with pytest.raises(ValueError, match="membership"):
        selection.analyze(raw_family, raw_schedule, entries, measure="fallback: hidden tests", qualified=True)


def test_pareto_requires_strict_margin_with_exact_recorded_costs():
    target = {"quality": Fraction(1, 2), "cost": Fraction(1)}
    boundary = {"quality": Fraction(1, 2), "cost": Fraction(9, 10)}
    assert selection.strict_dominates(boundary, target, Fraction(1, 20)) is False
    boundary["cost"] = Fraction(899999, 1000000)
    assert selection.strict_dominates(boundary, target, Fraction(1, 20)) is True


def test_unrecorded_mode_cannot_confirm_and_rehearsal_is_labeled(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    for mode, ready, label in ((None, False, "unrecorded"), ("rehearsal", True, "rehearsal")):
        if mode:
            entries[0]["mode"] = mode
        else:
            entries[0].pop("mode", None)
        result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                                   measure="fallback: hidden tests", schedule_sha256=digest(schedule), qualified=True)
        assert result["decision_ready"] is ready
        assert result["mode"] == label
        assert result["authoritative"] is False


def test_search_without_qualification_has_no_quality_ranking(tmp_path):
    family, schedule, entries = study(tmp_path)
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", qualified=False)
    assert result["ranking"] == []
    assert result["arms"]["check_repair"]["quality"] is None


def test_screen_membership_cannot_select_a_favorable_subset(tmp_path):
    family, schedule, entries = study(tmp_path)
    family, schedule = json.loads(family.read_text()), json.loads(schedule.read_text())
    gate = {"in_band": family["tasks"]}
    schedule["tasks"].pop()
    with pytest.raises(ValueError, match="retained tasks"):
        selection.require_band_membership(family, schedule, gate, entries)


def test_readout_cli_is_offline_and_measure_free_without_gate(tmp_path):
    family, schedule, entries = study(tmp_path)
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text("".join(json.dumps(row) + "\n" for row in entries))
    out = tmp_path / "readout.json"
    done = subprocess.run([sys.executable, "-m", "experiments.seed_select.selection_readout",
                           "--family", str(family), "--schedule", str(schedule), "--ledger", str(ledger),
                           "--out", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    result = json.loads(out.read_text())
    assert result["qualified"] is False
    assert result["finalists"] == []
    assert result["arms"]["check_repair"]["quality"] is None
    assert result["spend"]["stage_incurred_usd"] == pytest.approx(19.2)
    assert out.with_suffix(".md").is_file()


def test_duplicate_or_mismatched_reservations_cannot_enter_readout(tmp_path):
    family, schedule, entries = study(tmp_path)
    entries.append(entries[2])
    with pytest.raises(ValueError, match="duplicate settle"):
        selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                          measure="fallback: hidden tests", qualified=True)


def test_program_fifty_physical_lines_is_not_selected(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    raw = json.loads(schedule.read_text())
    spec = raw["programs"]["check_repair"]
    Path(spec["path"]).write_text("line\n" * 50)
    spec["sha256"] = digest(Path(spec["path"]))
    write(schedule, raw)
    entries[0]["schedule"] = digest(schedule)
    result = selection.analyze(json.loads(family.read_text()), raw, entries, measure="fallback: hidden tests",
                               qualified=True, schedule_sha256=digest(schedule))
    assert result["seeds"] == []


def test_reservation_model_mismatch_and_negative_cost_are_rejected(tmp_path):
    family, schedule, entries = study(tmp_path)
    entries[1]["calls"] = {"unapproved-model": 1}
    with pytest.raises(ValueError, match="reservation"):
        selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                          measure="fallback: hidden tests", qualified=True)
    entries[1]["calls"] = dict(selection.run.CALLS["direct_haiku"])
    entries[2]["usd"] = -.1
    with pytest.raises(ValueError, match="negative"):
        selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                          measure="fallback: hidden tests", qualified=True)


def test_failed_unmetered_runs_are_charged_at_settled_worst_case(tmp_path):
    family, schedule, entries = study(tmp_path)
    row = next(r for r in entries if r.get("cell") == "s6/task-0/check_repair/0" and r["event"] == "settle")
    row.update(outcome="failed", passed=False, usd=1.5, usd_missing=["0"])
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", qualified=True, schedule_sha256=digest(schedule))
    assert result["complete_tasks"] == 8
    assert result["arms"]["check_repair"]["cost"] == pytest.approx(3.8 / 24)


def test_judge_join_rejects_a_changed_clone_patch_and_wrong_arm():
    row = {"run": "s6/task/check_repair/0", "task": "task", "arm": "direct_haiku", "role": "candidate",
           "scores": {"judge": 8}, "judged": {"judge": "hash"}, "status": "observed"}
    with pytest.raises(ValueError, match="task or arm"):
        selection.ratings_by_cell({"records": [row]}, "judge")
    row.update(arm="check_repair", unbound=True)
    assert selection.ratings_by_cell({"records": [row]}, "judge") == {}


def test_confirmation_requires_explicit_second_freeze_even_when_empty(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    family, schedule = json.loads(family.read_text()), json.loads(schedule.read_text())
    gate = {"in_band": []}
    with pytest.raises(ValueError, match="second freeze"):
        selection.second_freeze(family, schedule, entries, gate)
    delta = {"schema": "seed-select-second-family-v1", "tasks": [], "packages": {}, "sides": {},
             "frozen_at": 1797998400, "parent_family_identity": family["identity"]}
    # 2026-12-23 04:00 UTC, the frozen second inventory cutoff.
    delta["identity"] = hashlib.sha256(json.dumps(delta, sort_keys=True).encode()).hexdigest()
    path = write(tmp_path / "second-family.json", delta)
    schedule["second_family"] = {"path": str(path), "sha256": digest(path)}
    merged, found_gate = selection.second_freeze(family, schedule, entries, gate)
    assert merged["tasks"] == family["tasks"]
    assert found_gate["in_band"] == []


def test_search_cannot_advance_rehearsal_to_live(tmp_path):
    family, schedule, entries = study(tmp_path, "s7")
    family, schedule = json.loads(family.read_text()), json.loads(schedule.read_text())
    source = {"stage": "s6", "family_identity": family["identity"], "decision_ready": True,
              "finalists": ["check_repair"], "mode": "rehearsal", "measure": "fallback: hidden tests"}
    path = write(tmp_path / "search.json", source)
    schedule["search_readout"] = {"path": str(path), "sha256": digest(path)}
    entries[0]["mode"] = "live"
    with pytest.raises(ValueError, match="mode"):
        selection.require_search(schedule, family, entries, {"primary": "fallback: hidden tests"})


def test_evaluation_spend_keeps_judges_separate_and_deduplicates_gate_ratings():
    result = {"spend": {"stage_incurred_usd": 2, "other_evaluation_usd": 3}}
    gate = {"ratings_sha256": "same", "judge_usage": {"usd": .5, "calls": 2, "tokens": 10, "complete": True}}
    ratings = {"judge_usage": {"usd": .5, "calls": 2, "tokens": 10, "complete": True}}
    selection.add_evaluation_spend(result, gate, ratings, "same")
    assert result["spend"]["judge_usd"] == .5
    assert result["spend"]["evaluation_total_usd"] == 5.5
    assert result["spend"]["judge_calls"] == 2


def test_collected_metering_is_repriced_instead_of_trusting_settlement(tmp_path):
    schedule = metered_schedule(tmp_path)
    _, rows = collected_attempt(tmp_path)
    entries = [{"event": "seed_identity", "stage": "s6", "runtime": "a"*40, "mode": "rehearsal"}, *rows]
    checked = selection.verify_records(entries, schedule)
    assert checked[-1]["usd"] == .1
    rows[-1]["usd"] = .01
    with pytest.raises(ValueError, match="model-aware stream cost"):
        selection.verify_records(entries, schedule)


def test_search_diagnostic_fallback_prefers_a_completion_qualified_structure(tmp_path):
    family, schedule, entries = study(tmp_path)
    for row in entries:
        if row["event"] == "settle" and "/check_repair/" in row["cell"]:
            row["outcome"] = "failed" if row["cell"].endswith("/0") else "completed"
            row["passed"] = row["outcome"] == "completed"
    result = selection.analyze(json.loads(family.read_text()), json.loads(schedule.read_text()), entries,
                               measure="fallback: hidden tests", qualified=True, schedule_sha256=digest(schedule))
    assert result["finalists"] == ["best_of_2"]
    assert result["finalist_fallback"] is True
    assert result["fallback_reason"]["selected_completion"] == 1


def collected_attempt(tmp_path, *, stage="s6", task="task-0", arm="direct_haiku", trial=0, passed=True):
    """A metered, collected stand-in with the runner's start/prepared/settle lineage."""
    records = tmp_path / f"{stage}-{task}-{arm}-{trial}"
    call = records / "calls" / "1"
    call.mkdir(parents=True)
    (call / "prompt.txt").write_text("Synthetic usage only")
    (call / "provider.txt").write_text("codex\n" if arm == "direct_luna" else "claude\n")
    (call / "stdout.txt").write_text(json.dumps({"type": "result", "total_cost_usd": .1,
        "modelUsage": {selection.run.H: {"inputTokens": 10, "outputTokens": 1,
          "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}) + "\n")
    if arm == "direct_luna":
        (call / "stdout.txt").write_text(json.dumps({"type": "turn.completed", "usage": {
            "input_tokens": 10, "cached_input_tokens": 0, "cache_write_input_tokens": 0, "output_tokens": 1}}) + "\n")
    patch = records / "final.diff"
    patch.write_text("synthetic collected patch\n")
    unit = {"arm": arm, "task": str(tmp_path / "packages" / task), "records": str(records),
            "runtime_commit": "a" * 40, "patches": {"final": "final.diff"},
            "scan": {"calls": 1, "hits": [], "verdict": None}, "calls": 1}
    write(records / "record.json", unit)
    facts = {"status": "observed", "outcome": "completed", "passed": passed,
             "calls": 1, "tokens": 11, "usd": .000002 if arm == "direct_luna" else .1,
             "wall_sec": 1, "final_patch": str(patch)}
    write(records / "seed-select.json", facts)
    cell = f"{stage}/{task}/{arm}/{trial}"
    rows = [{"event": "start", "cell": cell, "calls": selection.run.CALLS[arm], "usd_reserved": selection.run.worst_usd(arm)},
            {"event": "prepared", "cell": cell, "records": str(records)},
            {"event": "settle", "cell": cell, "records": str(records), **{k:v for k,v in facts.items() if k != "final_patch"}}]
    return records, rows


def metered_schedule(tmp_path):
    price_path = write(tmp_path / "metered-prices.json", json.loads(Path("orchestrator/providers/price_table.json").read_text()))
    return {"stage": "s6", "price_table": {"path": str(price_path), "sha256": digest(price_path)}}


def test_canonical_rated_join_is_consumed_by_selection(tmp_path):
    from experiments.seed_select import judge
    from tests.experiments.test_seed_select_judge import repo, write_candidate, ledger_for
    runtime, base, task = repo(tmp_path)
    work = tmp_path / "work"
    slot = "s6/task-withheld/direct_haiku/0"
    records, facts = write_candidate(work, runtime, base, task, slot, "candidate")
    ledger = ledger_for(tmp_path, [(slot, records, facts)])
    out = tmp_path / "pool"
    mapping = judge.prepare_task_pool(work=work, ledger=ledger, task_id=task.name, task_root=task, out=out,
                                     pool_kind="first", slots=[slot], anchor_hidden={"base": 0, "reference": 1})
    inputs = json.loads((out / "records" / "score-inputs-haiku-first.json").read_text())
    ratings_path = write(tmp_path / "recorded-ratings.json", {
        "judge": selection.run.H, "batches": inputs["batches"],
        "value": [[{"clone": cid, "quality": "S6", "reason": "Synthetic functional result"}
                   for cid in batch["clones"]] for batch in inputs["batches"]],
        "judged_patches": {cid: row["patch_sha256"] for cid,row in mapping["clones"].items()},
        "usage": {"calls": 0, "tokens": 0, "usd": 0}})
    joined = judge.join_pool(out=out, task_id=task.name, pool_kind="first", judge=selection.run.H,
                             ratings_path=ratings_path)
    rated = selection.ratings_by_cell(joined, selection.run.H)
    value, reason = selection.score(facts, slot, "judge", rated)
    assert value == 6
    assert reason is None


@pytest.mark.parametrize("mutation", ["wrong_arm", "wrong_task", "wrong_runtime", "wrong_prepared", "duplicate_attempt", "wrong_patch"])
def test_collected_attempt_must_bind_its_preparation_and_slot(tmp_path, mutation):
    schedule = metered_schedule(tmp_path)
    records, rows = collected_attempt(tmp_path)
    identity = {"event": "seed_identity", "stage": "s6", "runtime": "a" * 40, "mode": "rehearsal"}
    entries = [identity, *rows]
    unit = json.loads((records / "record.json").read_text())
    if mutation == "wrong_arm":
        unit["arm"] = "retry"
    elif mutation == "wrong_task":
        unit["task"] = "/packages/other-task"
    elif mutation == "wrong_runtime":
        unit["runtime_commit"] = "b" * 40
    elif mutation == "wrong_prepared":
        entries[2]["records"] = str(tmp_path / "other-records")
    elif mutation == "wrong_patch":
        unit["patches"]["final"] = "missing.diff"
    else:
        entries += [r | {"cell": "s6/task-0/direct_haiku/1"} for r in rows]
    write(records / "record.json", unit)
    with pytest.raises(ValueError, match="binding|reused|patch"):
        selection.verify_records(entries, schedule)


def test_rating_must_match_the_current_settled_patch(tmp_path):
    records, rows = collected_attempt(tmp_path)
    row = rows[-1] | {"final_patch": str(records / "final.diff"), "final_patch_sha256": digest(records / "final.diff")}
    slot = row["cell"]
    rating = {"status": "rated", "score": 8, "record_path": str(records), "patch": "different-patch"}
    value, reason = selection.score(row, slot, "judge", {slot: rating})
    assert value is None
    assert "patch" in reason


def second_inventory(tmp_path, monkeypatch):
    family_path, schedule_path, entries = study(tmp_path, "s7")
    family, schedule = json.loads(family_path.read_text()), json.loads(schedule_path.read_text())
    entries[0]["runtime"] = "a" * 40
    delta = {"schema": "seed-select-second-family-v1", "tasks": ["new-task"],
             "packages": {"new-task": "qualified-package"}, "sides": {"new-task": "held-out"},
             "frozen_at": 1797998400, "parent_family_identity": family["identity"]}
    delta["identity"] = selection.run.family_identity(delta)
    path = write(tmp_path / "second-family.json", delta)
    schedule["second_family"] = {"path": str(path), "sha256": digest(path)}
    schedule["price_table"] = metered_schedule(tmp_path)["price_table"]
    monkeypatch.setattr(selection.run, "oracle_entry", lambda task: {"sha256": "qualified-package"})
    entries.append({"event": "seed_identity", "stage": "s7a", "family": family["identity"],
                    "second_family": delta["identity"], "runtime": "a" * 40, "mode": "rehearsal"})
    for arm, trial, passed in (("direct_luna", 0, False), ("direct_haiku", 0, True), ("direct_haiku", 1, False)):
        _, rows = collected_attempt(tmp_path, stage="s7a", task="new-task", arm=arm, trial=trial, passed=passed)
        entries.extend(rows)
    return family, schedule, entries


def test_nonempty_second_freeze_retains_fresh_in_band_task(tmp_path, monkeypatch):
    family, schedule, entries = second_inventory(tmp_path, monkeypatch)
    merged, gate = selection.second_freeze(family, schedule, entries, {"in_band": family["tasks"]})
    assert gate["in_band"][-1] == "new-task"
    assert merged["sides"]["new-task"] == "held-out"


@pytest.mark.parametrize("mutation", ["family", "mode", "runtime", "missing_start", "unscheduled"])
def test_second_freeze_rejects_unbound_screen_provenance(tmp_path, monkeypatch, mutation):
    family, schedule, entries = second_inventory(tmp_path, monkeypatch)
    identity = next(r for r in entries if r.get("stage") == "s7a")
    if mutation in ("family", "mode", "runtime"):
        identity[mutation] = "changed"
    elif mutation == "missing_start":
        entries.remove(next(r for r in entries if r.get("cell", "").startswith("s7a/") and r["event"] == "start"))
    else:
        entries.append({"event": "start", "cell": "s7a/other-task/direct_haiku/0"})
    with pytest.raises(ValueError, match="S7a|binding|screen"):
        selection.second_freeze(family, schedule, entries, {"in_band": family["tasks"]})


@pytest.mark.parametrize("changed_arm", ["direct_haiku", "direct_luna", "check_repair"])
def test_changed_stored_search_artifact_cannot_advance_a_different_program(tmp_path, changed_arm):
    family_path, schedule_path, _ = study(tmp_path, count=1)
    family, search_schedule = json.loads(family_path.read_text()), json.loads(schedule_path.read_text())
    search_schedule["price_table"] = metered_schedule(tmp_path)["price_table"]
    write(schedule_path, search_schedule)
    entries = [{"event": "seed_identity", "stage": "s6", "runtime": "a"*40, "mode": "rehearsal",
                "family": family["identity"], "schedule": digest(schedule_path)}]
    for arm, n in search_schedule["trials"].items():
        for trial in range(n):
            _, rows = collected_attempt(tmp_path, arm=arm, trial=trial, passed=arm == "check_repair")
            entries.extend(rows)
    ledger = tmp_path / "search-ledger.jsonl"
    ledger.write_text("".join(json.dumps(row) + "\n" for row in entries))
    source = selection.analyze(family, search_schedule, entries, measure="fallback: hidden tests",
                               qualified=True, schedule_sha256=digest(schedule_path))
    assert source["finalists"] == ["check_repair"]
    source["sources"] = {"family": {"path": str(family_path), "sha256": digest(family_path)},
                         "schedule": {"path": str(schedule_path), "sha256": digest(schedule_path)},
                         "ledger": {"path": str(ledger), "sha256": digest(ledger), "bytes": ledger.stat().st_size},
                         "gate": {"sha256": "qualified-gate"}}
    changed_program = tmp_path / "changed-check-repair.orc"
    changed_program.write_text("(defworkflow run () 2)\n")
    source["artifacts"][changed_arm]["sha256"] = digest(changed_program)
    report = write(tmp_path / "search-report.json", source)
    confirmation = search_schedule | {"stage": "s7", "finalists": ["check_repair"], "gate_sha256": "qualified-gate",
                                      "search_readout": {"path": str(report), "sha256": digest(report)}}
    confirmation["programs"] = {arm: dict(spec) for arm,spec in search_schedule["programs"].items()}
    confirmation["programs"][changed_arm].update(path=str(changed_program), sha256=digest(changed_program))
    target_entries = [{"event": "seed_identity", "stage": "s7", "mode": "rehearsal", "runtime": "a"*40}]
    gate = {"primary": "fallback: hidden tests", "qualified": True, "in_band": family["tasks"],
            "ledger_prefix_bytes": 0, "ledger_sha256": hashlib.sha256(b"").hexdigest()}
    with pytest.raises(ValueError, match="changed after search"):
        selection.require_search(confirmation, family, target_entries, gate)


def test_second_screen_rejects_unneeded_sonnet_and_wrong_model_reservation(tmp_path, monkeypatch):
    family, schedule, entries = second_inventory(tmp_path, monkeypatch)
    first = next(row for row in entries if row["event"] == "start" and row.get("cell", "").startswith("s7a/"))
    first["calls"] = {"unapproved-model": 1}
    with pytest.raises(ValueError, match="reservation"):
        selection.second_freeze(family, schedule, entries, {"in_band": family["tasks"]})
    first["calls"] = selection.run.CALLS["direct_luna"]
    _, rows = collected_attempt(tmp_path, stage="s7a", task="new-task", arm="direct_sonnet")
    entries.extend(rows)
    with pytest.raises(ValueError, match="Sonnet"):
        selection.second_freeze(family, schedule, entries, {"in_band": family["tasks"]})
