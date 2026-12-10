"""Synthetic, explicitly non-live gate receipts for offline selection integration tests."""

import hashlib
import json
import subprocess
import shutil
from pathlib import Path

from experiments.compare.repos import build_candidate

from experiments.seed_select import judge, run


def write_synthetic_gate(root, *, sonnet_passes=4):
    tasks = [f"synthetic-{index:02d}" for index in range(20)]
    family = {"tasks": tasks, "calibration": tasks}
    family["identity"] = run.family_identity(family)
    family_path = root / "family.json"
    family_path.write_text(json.dumps(family))
    rows = []
    for stage in ("s2", "s4"):
        rows.append({"seq": len(rows) + 1, "event": "seed_identity", "stage": stage,
                     "runtime": "a" * 40, "family": family["identity"], "mode": "rehearsal"})
    for index, task in enumerate(tasks):
        slots = [(f"s2/{task}/direct_luna/0", False),
                 (f"s4/{task}/direct_haiku/0", False),
                 (f"s4/{task}/direct_haiku/1", False),
                 (f"s4/{task}/direct_sonnet/0", index < sonnet_passes)]
        for slot, passed in slots:
            rows.append({"seq": len(rows) + 1, "event": "start", "cell": slot})
            rows.append({"seq": len(rows) + 1, "event": "settle", "cell": slot,
                         "status": "observed", "passed": passed})
    ledger_path = root / "ledger.jsonl"
    ledger_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    ratings = {"schema": judge.SCHEMA_RATINGS, "source_mode": "rehearsal",
               "family_identity": family["identity"], "source": {"kind": "synthetic-fixture"},
               "judges": {model: {"records": [], "pools": []} for model in judge.JUDGES},
               "retest_tasks": tasks[:10],
               "judge_usage": {"calls": 0, "tokens": 0, "usd": 0, "complete": True}}
    derived = judge._gate_decision(ratings, rows, family)
    ratings.update({"primary": derived["primary"], "selected_judge": derived["selected_judge"],
                    "records": [], "pools": []})
    ratings_path = root / "ratings.json"
    ratings_path.write_text(json.dumps(ratings))
    raw_ledger = ledger_path.read_bytes()
    gate = {"schema": judge.SCHEMA_GATE, "family_identity": family["identity"], "source_mode": "rehearsal",
            **derived, "ledger_prefix_bytes": len(raw_ledger),
            "ledger_sha256": hashlib.sha256(raw_ledger).hexdigest(),
            "ratings_file": str(ratings_path),
            "ratings_sha256": hashlib.sha256(ratings_path.read_bytes()).hexdigest()}
    gate_path = root / "gate.json"
    gate_path.write_text(json.dumps(judge._jsonable(gate)))
    return {"family_path": family_path, "ledger_path": ledger_path, "ratings_path": ratings_path,
            "gate_path": gate_path, "gate": gate}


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
    records = work / "records" / task.name / stage / program / trial
    records.mkdir(parents=True)
    tree = work / "agents" / f"tree-{task.name}-{stage}-{program}-{trial}"
    tree.mkdir(parents=True)
    candidate = work / "patch-work" / f"{task.name}-{stage}-{program}-{trial}"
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
    home = work / ".private-homes" / f"{task.name}-{stage}-{program}-{trial}"
    home.mkdir(parents=True)
    seeded = work / "seeded-base" / f"{task.name}-{stage}-{program}-{trial}"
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
                        "status": "observed", "records": str(records), "passed": facts["passed"],
                        "sessions": facts["sessions"], "policy": facts["policy"]})
    ledger.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    return ledger


def canonical_calibration(root, *, failed=0, sonnet_passes=0):
    """Local git-backed pools with real settlement records, never provider/session-owner data."""
    runtime, base, template = repo(root)
    tasks = [f"fixture-{index:02d}" for index in range(20)]
    family = {"tasks": tasks, "calibration": tasks}
    family["identity"] = run.family_identity(family)
    family_path = root / "family.json"
    family_path.write_text(json.dumps(family))
    work, out = root / "work", root / "pools"
    rows = []
    for task_id in tasks:
        task = root / task_id
        shutil.copytree(template, task)
        for path in (task / "anchors").glob("*.diff"):
            path.rename(path.with_name(path.name.replace(template.name, task_id)))
        slots = [*judge._screen_slots(task_id), f"s4/{task_id}/direct_sonnet/0"]
        for slot in slots:
            model = judge._model(slot.split("/")[2])
            records, facts = write_candidate(work, runtime, base, task, slot, "solution", model=model,
                                             passed=model == judge.LUNA or model == judge.SONNET and tasks.index(task_id) < sonnet_passes)
            rows.append((slot, records, facts))
    # Fail the last slots, including tasks outside the retest subset, before canonical preparation.
    for _, records, facts in rows[-failed:] if failed else []:
        facts["outcome"] = "failed"
        (records / "seed-select.json").write_text(json.dumps(facts))
    ledger_path = ledger_for(root, rows)
    entries = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    for row in entries:
        if row["event"] == "seed_identity":
            row["family"] = family["identity"]
    ledger_path.write_text("".join(json.dumps(row) + "\n" for row in entries))
    return {"runtime": runtime, "base": base, "work": work, "out": out, "family": family,
            "family_path": family_path, "ledger_path": ledger_path, "entries": entries, "root": root}


def cli(*args):
    """Exercise the real public argparse/dispatch surface, with no subprocess/provider bypass."""
    assert judge.main([str(arg) for arg in args]) == 0


def prepare_calibration_pools(kit):
    for index, task in enumerate(kit["family"]["calibration"]):
        args = ["prepare-pool", "--work", kit["work"], "--ledger", kit["ledger_path"],
                "--task", task, "--task-root", kit["root"] / task, "--out", kit["out"] / task,
                "--pool", "first", "--slots", *judge._screen_slots(task),
                f"s4/{task}/direct_sonnet/0", "--base-hidden", 0]
        cli(*args, *(["--retest"] if index < 10 else []))


def write_ratings(directory, model, kind, *, scores=None, bad_controls=False):
    mapping = json.loads((directory / "records" / "mapping.json").read_text())
    inputs = json.loads((directory / "records" / f"score-inputs-{judge._short_judge(model)}-{kind}.json").read_text())
    def score(cid):
        row = mapping["clones"][cid]
        if row["arm"] == "anchor":
            return 0 if bad_controls or judge.gates.anchor_role(row["labels"][0]) == "base" else 8
        return (scores or {}).get(row["run"], {"direct_luna": 7, "direct_haiku": 4,
                                               "direct_sonnet": 5}.get(row["arm"], 6))
    value = [[{"clone": path, "quality": f"S{score(Path(path).name)}", "reason": "Offline fixture."}
              for path in batch["clones"]] for batch in inputs["batches"]]
    ratings = {"judge": model, "batches": inputs["batches"], "value": value,
               "judged_patches": {cid: row["patch_sha256"] for cid, row in mapping["clones"].items()},
               "usage": {"calls": len(value), "tokens": 10 * len(value), "usd": 0.01 * len(value)}}
    path = directory / "records" / f"raw-{judge._short_judge(model)}-{kind}.json"
    path.write_text(json.dumps(ratings))
    return path


def join_calibration(kit, model=judge.HAIKU, *, scores=None, bad_controls=False):
    for index, task in enumerate(kit["family"]["calibration"]):
        directory = kit["out"] / task
        for kind in ["first", *(["retest"] if index < 10 else [])]:
            raw = write_ratings(directory, model, kind, scores=scores, bad_controls=bad_controls)
            cli("join-pool", "--out", directory, "--task", task, "--pool", kind,
                "--judge", model, "--ratings", raw)


def evaluate(kit):
    cli("evaluate-calibration", "--out", kit["out"], "--ledger", kit["ledger_path"],
        "--family", kit["family_path"])
    return judge.load_gate(kit["out"] / "gate.json", family_path=kit["family_path"],
                           ledger_path=kit["ledger_path"])
