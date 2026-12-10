"""Offline seed-selection pools and gate lineage; fixtures use local git data only."""

import json
from fractions import Fraction

import pytest

from experiments.seed_select import judge
from tests.experiments.seed_select_judge_support import (
    canonical_calibration, cli, evaluate, join_calibration, ledger_for,
    prepare_calibration_pools, repo, write_candidate, write_ratings, write_synthetic_gate,
)


def test_offline_pool_uses_settled_cells_blinds_clones_and_reuses_exact_batches_for_retest(tmp_path):
    runtime, base, task = repo(tmp_path)
    work = tmp_path / "work"
    slots = [f"s6/task-withheld/direct_haiku/{trial}" for trial in range(7)]
    rows = []
    for trial, slot in enumerate(slots):
        records, facts = write_candidate(work, runtime, base, task, slot, f"candidate-{trial}")
        rows.append((slot, records, facts))
    ledger = ledger_for(tmp_path, rows)

    result = judge.prepare_task_pool(work=work, ledger=ledger, task_id=task.name, task_root=task,
                                     out=tmp_path / "pools" / task.name, pool_kind="search", slots=slots,
                                     anchor_hidden={"base": 0, "reference": 1}, include_retest=True)

    assert [len(batch) for batch in result["batches"]] == [8, 3]
    assert all(sum(result["clones"][cid]["arm"] != "anchor" for cid in batch) <= 6
               for batch in result["batches"])
    assert result["source_mode"] == "rehearsal"
    assert result["screen_slots"] == ["s2/task-withheld/direct_luna/0",
                                      "s4/task-withheld/direct_haiku/0",
                                      "s4/task-withheld/direct_haiku/1"]
    first = json.loads((tmp_path / "pools" / task.name / "records" / "score-inputs-haiku-search.json").read_text())
    retest = json.loads((tmp_path / "pools" / task.name / "records" / "score-inputs-haiku-retest.json").read_text())
    assert first["batches"] == retest["batches"]
    assert not (tmp_path / "pools" / task.name / "records" / "score-haiku.sh").exists()
    assert not (tmp_path / "pools" / task.name / ".private-homes").exists()


def test_luna_candidate_requires_the_settled_rollout_echo_to_match_the_audit(tmp_path):
    runtime, base, task = repo(tmp_path)
    work = tmp_path / "work"
    slot = "s2/task-withheld/direct_luna/0"
    records, facts = write_candidate(work, runtime, base, task, slot, "luna-candidate", model="gpt-6-luna")
    ledger = ledger_for(tmp_path, [(slot, records, facts)])
    unit = json.loads((records / "record.json").read_text())
    unit["scan"]["hits"] = []  # the settlement echo no longer matches the recorded scan
    (records / "record.json").write_text(json.dumps(unit))

    with pytest.raises(SystemExit, match="Luna.*scan echo"):
        judge.prepare_task_pool(work=work, ledger=ledger, task_id=task.name, task_root=task,
                                out=tmp_path / "pool", pool_kind="first", slots=[slot],
                                anchor_hidden={"base": 0, "reference": 1})


def test_canonical_join_binds_clone_id_to_judged_patch_digest(tmp_path):
    runtime, base, task = repo(tmp_path)
    work = tmp_path / "work"
    slot = "s4/task-withheld/direct_haiku/0"
    records, facts = write_candidate(work, runtime, base, task, slot, "candidate-one")
    ledger = ledger_for(tmp_path, [(slot, records, facts)])
    out = tmp_path / "pools" / task.name
    mapping = judge.prepare_task_pool(work=work, ledger=ledger, task_id=task.name, task_root=task, out=out,
                                     pool_kind="first", slots=[slot], anchor_hidden={"base": 0, "reference": 1})
    score_input = json.loads((out / "records" / "score-inputs-haiku-first.json").read_text())
    ratings = {"judge": "claude-haiku-5-5", "batches": score_input["batches"],
               "value": [[{"clone": clone, "quality": "S6", "reason": "Synthetic offline rating."}
                          for clone in batch["clones"]] for batch in score_input["batches"]],
               "judged_patches": {cid: entry["patch_sha256"] for cid, entry in mapping["clones"].items()},
               "usage": {"calls": 0, "tokens": 0, "usd": 0}}
    rating_file = tmp_path / "ratings.json"
    rating_file.write_text(json.dumps(ratings))

    joined = judge.join_pool(out=out, task_id=task.name, pool_kind="first", judge="claude-haiku-5-5",
                             ratings_path=rating_file)

    candidate = next(row for row in joined["records"] if row["role"] == "candidate")
    assert candidate["run"] == slot
    assert candidate["scores"] == {"claude-haiku-5-5": 6}
    assert candidate["judged"]["claude-haiku-5-5"] == candidate["patch"]
    assert joined["judge_usage"] == {"calls": 0, "tokens": 0, "usd": 0, "complete": True}


def test_gate_loader_recomputes_qualified_and_never_promotes_rehearsal_to_live(tmp_path):
    fixture = write_synthetic_gate(tmp_path)

    loaded = judge.load_gate(fixture["gate_path"], family_path=fixture["family_path"],
                             ledger_path=fixture["ledger_path"])

    assert loaded["source_mode"] == "rehearsal"
    assert loaded["qualified"] is True
    assert loaded["live_quality_eligible"] is False
    assert len(loaded["in_band"]) == 4
    fixture["ledger_path"].write_bytes(b'{"event":"inserted before prefix"}\n' + fixture["ledger_path"].read_bytes())
    with pytest.raises(SystemExit, match="ledger prefix"):
        judge.load_gate(fixture["gate_path"], family_path=fixture["family_path"],
                        ledger_path=fixture["ledger_path"])


def test_gate_loader_rejects_qualified_flag_edited_on_failed_synthetic_receipt(tmp_path):
    fixture = write_synthetic_gate(tmp_path, sonnet_passes=1)
    assert fixture["gate"]["qualified"] is False
    fixture["gate"]["qualified"] = True
    fixture["gate_path"].write_text(json.dumps(judge._jsonable(fixture["gate"])))

    with pytest.raises(SystemExit, match="canonical recomputation"):
        judge.load_gate(fixture["gate_path"], family_path=fixture["family_path"],
                        ledger_path=fixture["ledger_path"])


def test_topup_is_single_use_and_failed_topup_names_opus_followup(tmp_path):
    fixture = write_synthetic_gate(tmp_path, sonnet_passes=1)
    family = json.loads(fixture["family_path"].read_text())
    ratings = json.loads(fixture["ratings_path"].read_text())
    entries = [json.loads(line) for line in fixture["ledger_path"].read_text().splitlines()]
    assert len(judge._gate_decision(ratings, entries, family)["topup_slots"]) == 20
    for task in family["calibration"]:
        cell = f"s5/{task}/direct_sonnet/1"
        entries.extend([{"seq": len(entries) + 1, "event": "start", "cell": cell},
                        {"seq": len(entries) + 1, "event": "settle", "cell": cell,
                         "status": "observed", "passed": False}])

    gate = judge._gate_decision(ratings, entries, family)

    assert gate["topup_slots"] == []
    assert gate["topup_attempted"] is True
    assert gate["required_followup"] == "claude-opus-5-5 calibration tranche required; no automatic starts"
    assert gate["qualified"] is False


def test_in_band_includes_terminal_void_screen_rows(tmp_path):
    task = "screen-void"
    entries = []
    for stage in ("s2", "s4"):
        entries.append({"seq": len(entries) + 1, "event": "seed_identity", "stage": stage,
                        "family": "f" * 64, "runtime": "a" * 40, "mode": "rehearsal"})
    for cell in (f"s2/{task}/direct_luna/0", f"s4/{task}/direct_haiku/0",
                 f"s4/{task}/direct_haiku/1", f"s4/{task}/direct_sonnet/0"):
        entries.extend([{"seq": len(entries) + 1, "event": "start", "cell": cell},
                        {"seq": len(entries) + 1, "event": "settle", "cell": cell, "status": "incident"}])
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text("".join(json.dumps(row) + "\n" for row in entries))

    assert judge.in_band_tasks(ledger, [task]) == [task]


def test_public_calibration_stages_haiku_then_sonnet_on_identical_batches(tmp_path):
    kit = canonical_calibration(tmp_path)
    prepare_calibration_pools(kit)
    join_calibration(kit)
    gate = evaluate(kit)
    assert gate["qualified"] and gate["selected_judge"] == judge.HAIKU
    assert gate["G3"]["gap"] == 1
    assert gate["G3"]["interval90"] == [1, 1]
    assert gate["G4"]["rated_fraction"] == 1
    assert "G1" not in gate and "G2" not in gate
    assert not any(kit["out"].glob("*/records/score-inputs-sonnet-*.json"))
    # No models are called: the fixture now supplies a failing Haiku control evaluation.
    join_calibration(kit, bad_controls=True)
    gate = evaluate(kit)
    assert not gate["qualified"] and gate["next_judge"] == judge.SONNET
    cli("enable-sonnet", "--out", kit["out"], "--family", kit["family_path"])
    for task in kit["family"]["calibration"]:
        records = kit["out"] / task / "records"
        first = json.loads((records / "score-inputs-haiku-first.json").read_text())
        spare = json.loads((records / "score-inputs-sonnet-first.json").read_text())
        assert spare["batches"] == first["batches"]
    join_calibration(kit, judge.SONNET)
    gate = evaluate(kit)
    assert gate["qualified"] and gate["selected_judge"] == judge.SONNET
    assert gate["judge_usage"]["calls"] == 60
    # A selected Sonnet judge must also work through public S6 preparation/join/aggregation.
    task = kit["family"]["calibration"][0]
    slot = f"s6/{task}/direct_haiku/0"
    records, facts = write_candidate(kit["work"], kit["runtime"], kit["base"], tmp_path / task, slot, "solution")
    identity = kit["entries"][0] | {"stage": "s6"}
    with kit["ledger_path"].open("a") as stream:
        for row in [identity, {"event": "start", "cell": slot},
                    {"event": "settle", "cell": slot, "status": "observed", "passed": facts["passed"],
                     "records": str(records), "sessions": facts["sessions"]}]:
            stream.write(json.dumps(row) + "\n")
    directory = tmp_path / "search" / task
    cli("prepare-pool", "--work", kit["work"], "--ledger", kit["ledger_path"], "--task", task,
        "--task-root", tmp_path / task, "--out", directory, "--pool", "search", "--slots", slot,
        "--base-hidden", 0, "--judge", judge.SONNET, "--gate", kit["out"] / "gate.json",
        "--family", kit["family_path"])
    raw = write_ratings(directory, judge.SONNET, "search")
    cli("join-pool", "--out", directory, "--task", task, "--pool", "search",
        "--judge", judge.SONNET, "--ratings", raw)
    aggregate = tmp_path / "search-ratings.json"
    cli("aggregate-ratings", "--joins", directory / "records" / "joined-sonnet-search.json",
        "--judge", judge.SONNET, "--ledger", kit["ledger_path"], "--family", kit["family_path"],
        "--out", aggregate)
    assert judge.load_ratings(aggregate)["selected_judge"] == judge.SONNET
    # G4 must see a forbidden upstream settlement on a non-retest task.
    entries = [json.loads(line) for line in kit["ledger_path"].read_text().splitlines()]
    cell = f"s4/{kit['family']['calibration'][-1]}/direct_haiku/0"
    settled = next(row for row in entries if row.get("event") == "settle" and row.get("cell") == cell)
    entries.append(settled | {"policy": "Forbidden model"})
    ratings = judge.load_ratings(kit["out"] / "ratings.json")
    assert judge._gate_decision(ratings, entries, kit["family"])["G4"]["passed"] is False
    with pytest.raises(SystemExit, match="ten retest"):
        judge._gate_decision(ratings | {"retest_tasks": kit["family"]["calibration"][-10:]},
                             entries, kit["family"])


def test_public_topup_preserves_original_ratings_and_requires_all_new_ratings(tmp_path):
    kit = canonical_calibration(tmp_path)
    prepare_calibration_pools(kit)
    # The declared top-up adds only new S5 Sonnet observations. Rejudging the original
    # scores as 3/3/3 must not turn their original 4/4/4 into an apparent advantage.
    scores = {f"s4/{task}/{program}/{trial}": 4
              for task in kit["family"]["calibration"]
              for program, trial in [("direct_haiku", 0), ("direct_haiku", 1), ("direct_sonnet", 0)]}
    join_calibration(kit, scores=scores)
    gate = evaluate(kit)
    assert not gate["qualified"] and len(gate["topup_slots"]) == 20
    entries = [json.loads(line) for line in kit["ledger_path"].read_text().splitlines()]
    entries.append(entries[0] | {"stage": "s5"})
    for task in kit["family"]["calibration"]:
        slot = f"s5/{task}/direct_sonnet/1"
        records, facts = write_candidate(kit["work"], kit["runtime"], kit["base"], tmp_path / task,
                                         slot, "solution", model=judge.SONNET, passed=False)
        entries.extend([{"event": "start", "cell": slot},
                        {"event": "settle", "cell": slot, "status": "observed", "records": str(records),
                         "passed": False, "sessions": facts["sessions"]}])
    kit["ledger_path"].write_text("".join(json.dumps(row) + "\n" for row in entries))
    cli("prepare-topup", "--work", kit["work"], "--ledger", kit["ledger_path"],
        "--family", kit["family_path"], "--out", kit["out"])
    # Settled top-ups alone, without their ratings, cannot qualify.
    gate = evaluate(kit)
    assert not gate["qualified"] and len(gate["topup_pending"]) == 20
    for task in kit["family"]["calibration"]:
        directory = kit["out"] / "topup" / task
        rerated = {slot: 3 for slot in scores}
        rerated[f"s5/{task}/direct_sonnet/1"] = 4
        raw = write_ratings(directory, judge.HAIKU, "topup", scores=rerated)
        cli("join-pool", "--out", directory, "--task", task, "--pool", "topup",
            "--judge", judge.HAIKU, "--ratings", raw)
    gate = evaluate(kit)
    assert gate["G3"]["gap"] == 0 and gate["G3"]["interval90"] == [0, 0]
    assert gate["topup_pending"] == [] and gate["topup_slots"] == []
    assert gate["required_followup"] and not gate["qualified"]


@pytest.mark.parametrize(("failed", "qualified"), [(8, True), (9, False)])
def test_public_calibration_coverage_is_exactly_original_80_slots(tmp_path, failed, qualified):
    kit = canonical_calibration(tmp_path, failed=failed)
    prepare_calibration_pools(kit)
    join_calibration(kit)
    gate = evaluate(kit)
    assert gate["G4"]["scheduled_runs"] == 80
    assert gate["G4"]["rated_fraction"] == Fraction(80 - failed, 80)
    assert gate["qualified"] is qualified
    ratings = judge.load_ratings(kit["out"] / "ratings.json")
    row = next(row for row in ratings["judges"][judge.HAIKU]["records"] if row["role"] == "candidate")
    row["run"] = row["run"].rsplit("/", 1)[0] + "/99"
    with pytest.raises(SystemExit, match="exactly the four"):
        judge._gate_decision(ratings, kit["entries"], kit["family"])


def test_topup_empty_ratings_and_duplicate_starts_cannot_qualify():
    tasks = ["one", "two"]
    entries = []
    for slot in judge._topup_slots(tasks):
        entries.extend([{"event": "start", "cell": slot},
                        {"event": "settle", "cell": slot, "status": "observed", "passed": True}])
    assert judge._topup_settlement_state(entries, tasks, set()) == (False, judge._topup_slots(tasks))
    assert judge._topup_settlement_state(entries, tasks, None) == (True, [])
    entries.append({"event": "start", "cell": judge._topup_slots(tasks)[0]})
    with pytest.raises(SystemExit, match="exactly one"):
        judge._topup_settlement_state(entries, tasks, set(judge._topup_slots(tasks)))


def test_public_fallback_requires_ten_percentage_points_without_g1_g2(tmp_path):
    kit = canonical_calibration(tmp_path, sonnet_passes=2)
    prepare_calibration_pools(kit)
    join_calibration(kit, bad_controls=True)
    assert evaluate(kit)["next_judge"] == judge.SONNET
    cli("enable-sonnet", "--out", kit["out"], "--family", kit["family_path"])
    join_calibration(kit, judge.SONNET, bad_controls=True)
    gate = evaluate(kit)
    assert gate["qualified"] and gate["primary"] == "fallback: hidden tests"
    assert gate["G3"]["gap"] == 10 and gate["G3"]["threshold"] == 10
    assert gate["G3"]["tasks"] == 20 and gate["G3"]["interval90"] is not None
    assert "G1" not in gate and "G2" not in gate


def test_paired_calibration_gap_uses_only_original_slots_and_new_topup():
    model = judge.HAIKU
    records = []
    for pool, slot, arm, score in [
        ("first", "s4/one/direct_haiku/0", judge.HAIKU, 4),
        ("first", "s4/one/direct_haiku/1", judge.HAIKU, 4),
        ("first", "s4/one/direct_sonnet/0", judge.SONNET, 4),
        ("topup", "s4/one/direct_haiku/0", judge.HAIKU, 3),
        ("topup", "s4/one/direct_haiku/1", judge.HAIKU, 3),
        ("topup", "s4/one/direct_sonnet/0", judge.SONNET, 3),
        ("topup", "s5/one/direct_sonnet/1", judge.SONNET, 4),
        ("first", "s4/one/direct_sonnet/99", judge.SONNET, 8),
    ]:
        records.append({"task": "one", "pool": pool, "run": slot, "model": arm,
                        "role": "candidate", "status": "rated", "scores": {model: score}})
    result = judge._paired_interval(records, model, ["one"], include_topup=True)
    assert result["gap"] == 0
    assert result["interval90"] == [0, 0]


def test_partial_topup_reaching_gap_threshold_waits_for_all_twenty_slots():
    tasks = [f"partial-{index:02d}" for index in range(20)]
    records, entries = [], []
    for index, task in enumerate(tasks):
        cells = [*judge._screen_slots(task), f"s4/{task}/direct_sonnet/0"]
        values = [7, 4 if index < 19 else 5, 5, 5]
        first = []
        for cell, value in zip(cells, values):
            arm = cell.split("/")[2]
            first.append({"task": task, "pool": "first", "role": "candidate", "arm": arm,
                          "run": cell, "model": judge._model(arm), "status": "rated", "reason": None,
                          "patch": cell, "scores": {judge.HAIKU: value}, "hidden": int(arm == "direct_luna")})
            entries.extend([{"event": "start", "cell": cell},
                            {"event": "settle", "cell": cell, "status": "observed", "passed": arm == "direct_luna"}])
        first += [{"task": task, "pool": "first", "role": role, "arm": "anchor", "model": None,
                   "run": None, "patch": f"{task}-{role}", "status": "rated", "reason": None,
                   "hidden": int(value == 8), "scores": {judge.HAIKU: value}}
                  for role, value in [("base", 0), ("reference", 8)]]
        records.extend(first)
        if index < 10:
            records.extend(row | {"pool": "retest"} for row in first)
    ratings = {"judges": {judge.HAIKU: {"records": records, "pools": []}}, "retest_tasks": tasks[:10]}
    family = {"tasks": tasks, "calibration": tasks}
    assert judge._gate_decision(ratings, entries, family)["G3"]["gap"] == Fraction(19, 40)
    task = tasks[0]
    topup = f"s5/{task}/direct_sonnet/1"
    entries.extend([{"event": "start", "cell": topup},
                    {"event": "settle", "cell": topup, "status": "observed", "passed": False}])
    original = [row for row in records if row["pool"] == "first" and row["task"] == task]
    records.extend(row | {"pool": "topup"} for row in original)
    records.append(original[3] | {"run": topup, "pool": "topup", "scores": {judge.HAIKU: 6}})
    gate = judge._gate_decision(ratings, entries, family)
    assert gate["G3"]["passed"] and gate["G3"]["gap"] == Fraction(1, 2)
    assert not gate["qualified"] and len(gate["topup_slots"]) == 19
    # Starting the remaining slots consumes their single attempt; they still need terminal ratings.
    entries.extend({"event": "start", "cell": slot} for slot in judge._topup_slots(tasks)[1:])
    gate = judge._gate_decision(ratings, entries, family)
    assert not gate["qualified"] and gate["topup_slots"] == [] and len(gate["topup_pending"]) == 19


def test_public_aggregate_multitask_multibatch_recomputes_usage_and_rejects_edits(tmp_path):
    from experiments.seed_select import selection_readout
    import shutil
    runtime, base, first_task = repo(tmp_path)
    tasks = [first_task]
    second = tmp_path / "second-task"
    shutil.copytree(first_task, second)
    for path in (second / "anchors").glob("*.diff"):
        path.rename(path.with_name(path.name.replace(first_task.name, second.name)))
    tasks.append(second)
    family = {"tasks": [task.name for task in tasks]}
    family["identity"] = judge.seed_run.family_identity(family)
    family_path = tmp_path / "family.json"
    family_path.write_text(json.dumps(family))
    work, rows = tmp_path / "work", []
    for task in tasks:
        for trial in range(7):
            slot = f"s6/{task.name}/direct_haiku/{trial}"
            records, facts = write_candidate(work, runtime, base, task, slot, "solution")
            rows.append((slot, records, facts))
    ledger = ledger_for(tmp_path, rows)
    ledger.write_text(ledger.read_text().replace("f" * 64, family["identity"]))
    joins = []
    for task in tasks:
        directory = tmp_path / "pools" / task.name
        slots = [row[0] for row in rows if row[0].split("/")[1] == task.name]
        cli("prepare-pool", "--work", work, "--ledger", ledger, "--task", task.name,
            "--task-root", task, "--out", directory, "--pool", "search", "--slots", *slots,
            "--base-hidden", 0)
        raw = write_ratings(directory, judge.HAIKU, "search")
        cli("join-pool", "--out", directory, "--task", task.name, "--pool", "search",
            "--judge", judge.HAIKU, "--ratings", raw)
        joins.append(directory / "records" / "joined-haiku-search.json")
    aggregate = tmp_path / "aggregate.json"
    cli("aggregate-ratings", "--joins", *joins, "--judge", judge.HAIKU,
        "--ledger", ledger, "--family", family_path, "--out", aggregate)
    found = judge.load_ratings(aggregate)
    assert found["judge_usage"] == {"calls": 4, "tokens": 40, "usd": 0.04, "complete": True}
    assert found["selected_judge"] == judge.HAIKU
    cells = selection_readout.ratings_by_cell(found, judge.HAIKU)
    assert set(cells) == {row[0] for row in rows}
    assert all(row["status"] == "rated" and row["score"] == 4 for row in cells.values())
    assert all(selection_readout.score(facts | {"records": str(records)}, cell, "judge", cells) == (4, None)
               for cell, records, facts in rows)
    original = json.loads(aggregate.read_text())
    for edit in ("row", "usage", "mode", "family", "runtime", "detached"):
        value = json.loads(json.dumps(original))
        if edit == "row":
            value["records"][0]["scores"][judge.HAIKU] = 0
        elif edit == "usage":
            value["judge_usage"]["calls"] = 0
        elif edit in ("mode", "family", "runtime"):
            value[{"mode": "source_mode", "family": "family_identity", "runtime": "runtime_identity"}[edit]] = "edited"
        else:
            value["selected_judge"] = None
            value["records"] = []
        aggregate.write_text(json.dumps(value))
        with pytest.raises(SystemExit):
            judge.load_ratings(aggregate)
    aggregate.write_text(json.dumps(original))
    joined = json.loads(joins[0].read_text())
    joined["judge_usage"]["usd"] = 0
    joins[0].write_text(json.dumps(joined))
    with pytest.raises(SystemExit, match="usage"):
        judge.load_ratings(joins[0])
