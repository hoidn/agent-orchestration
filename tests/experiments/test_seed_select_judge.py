"""Offline seed-selection pools and gate lineage; fixtures use local git data only."""

import json
import subprocess
from pathlib import Path

import pytest

from experiments.compare.repos import build_candidate
from experiments.seed_select import judge
from tests.experiments.seed_select_judge_support import write_synthetic_gate


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, text=True, capture_output=True).stdout.strip()


def repo(tmp_path):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    git(runtime, "init", "-q")
    git(runtime, "config", "user.email", "seed-select@example.invalid")
    git(runtime, "config", "user.name", "Seed Select Test")
    (runtime / "answer.txt").write_text("base\n")
    git(runtime, "add", "answer.txt")
    git(runtime, "commit", "-qm", "base")
    base = git(runtime, "rev-parse", "HEAD")
    task = tmp_path / "task-withheld"
    (task / "seed").mkdir(parents=True)
    (task / "anchors").mkdir()
    (task / "intent.txt").write_text("Change the answer file.\n")
    (task / "anchors" / "task-withheld-base.diff").write_text("")
    (task / "anchors" / "task-withheld-upstream.diff").write_text(
        "diff --git a/answer.txt b/answer.txt\nindex df967b9..98ea6e4 100644\n"
        "--- a/answer.txt\n+++ b/answer.txt\n@@ -1 +1 @@\n-base\n+reference\n"
    )
    (task / "hidden_tests.txt").write_text("tests/test_answer.py::test_answer\n")
    return runtime, base, task


def write_candidate(work, runtime, base, task, slot, value, *, model="claude-haiku-5-5", passed=True):
    stage, _, program, trial = slot.split("/")
    records = work / "records" / stage / program / trial
    records.mkdir(parents=True)
    tree = work / "agents" / f"tree-{stage}-{program}-{trial}"
    tree.mkdir(parents=True)
    candidate = work / "patch-work" / f"{stage}-{program}-{trial}"
    candidate.mkdir(parents=True)
    git(candidate, "init", "-q")
    git(candidate, "fetch", "-q", "--depth", "1", str(runtime), base)
    git(candidate, "checkout", "-q", "FETCH_HEAD")
    (candidate / "answer.txt").write_text(f"{value}\n")
    (candidate / "answer.txt").write_bytes((candidate / "answer.txt").read_bytes())
    patch = subprocess.run(["git", "diff", base, "--", "answer.txt"], cwd=candidate, check=True,
                           capture_output=True).stdout
    collected = records / "collected"
    collected.mkdir()
    patch_path = collected / "final.diff"
    patch_path.write_bytes(patch)
    home = work / ".private-homes" / f"{stage}-{program}-{trial}"
    home.mkdir(parents=True)
    seeded = work / "seeded-base" / f"{stage}-{program}-{trial}"
    compare_base = build_candidate(runtime, base, task / "seed", seeded)
    unit = {"arm": program, "task": str(task), "runtime": str(runtime), "runtime_commit": git(runtime, "rev-parse", "HEAD"),
            "main": str(runtime), "base": base, "compare_base": compare_base, "records": str(records), "tree": str(tree),
            "candidates": [str(candidate)], "patches": {"final": "collected/final.diff"}, "calls": 1,
            "claude_model": model if model.startswith("claude-") else None,
            "sandbox": {"home": str(home)},
            "scan": {"calls": 1, "hits": [], "verdict": None}}
    calls_by_cli = {"codex": 1} if model == "gpt-6-luna" else {"claude": 1}
    sessions = {"codex": 1} if model == "gpt-6-luna" else {"claude": 1}
    scan_hits = []
    if model == "gpt-6-luna":
        session_id = f"thread-{stage}-{trial}"
        call = records / "calls" / "1"
        call.mkdir(parents=True)
        (call / "provider.txt").write_text("codex\n")
        (call / "stdout.txt").write_text(json.dumps({"type": "thread.started", "thread_id": session_id}) + "\n")
        rollout = home / f"rollout-{session_id}.jsonl"
        rollout.write_text("\n".join([
            json.dumps({"type": "session_meta", "payload": {"id": session_id, "cwd": str(tree)}}),
            json.dumps({"type": "turn_context", "payload": {"model": model, "effort": "medium"}}),
        ]) + "\n")
        scan_hits = [{"pattern": "Forbidden model", "text": f"model: {model}"}]
        unit["scan"]["hits"] = scan_hits
    (records / "record.json").write_text(json.dumps(unit))
    facts = {"status": "observed", "outcome": "completed", "passed": passed, "final_patch": str(patch_path),
             "calls_by_cli": calls_by_cli, "sessions": sessions, "policy": None,
             "scan_codex_model_hits": len(scan_hits)}
    (records / "seed-select.json").write_text(json.dumps(facts))
    return records, facts


def ledger_for(tmp_path, rows):
    ledger = tmp_path / "ledger.jsonl"
    entries = []
    for stage in sorted({row[0].split("/", 1)[0] for row in rows}):
        unit = json.loads((rows[0][1] / "record.json").read_text())
        entries.append({"seq": len(entries) + 1, "event": "seed_identity", "stage": stage,
                        "runtime": unit["runtime_commit"], "family": "f" * 64, "mode": "rehearsal"})
    for slot, records, facts in rows:
        entries.append({"seq": len(entries) + 1, "event": "start", "cell": slot})
        entries.append({"seq": len(entries) + 1, "event": "settle", "cell": slot,
                        "status": "observed", "records": str(records), "passed": facts["passed"]})
    ledger.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    return ledger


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
