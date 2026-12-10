"""Offline, clone-bound judge adapter for seed selection.

The adapter reads settled seed-selection records, builds blind comparison pools, and
joins already-produced ratings. It deliberately does not prepare a provider sandbox,
read a login, or launch a judge.

  python -m experiments.seed_select.judge prepare-pool ...
  python -m experiments.seed_select.judge join-pool ...
"""

import argparse
import hashlib
import json
import math
import random
import sys
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from experiments.compare import pool as compare_pool, summarize
from experiments.compare.repos import dump, load, runtime_commit, sha256_file
from experiments.ft1 import stage_a
from experiments.harness_evolution import pilot
from experiments.seed_select import run as seed_run
from experiments.seed_set import selection as seed_selection
from experiments.seed_set import blinding, gates, units


HAIKU, SONNET, LUNA = seed_run.H, seed_run.S, seed_run.L
JUDGES = (HAIKU, SONNET)
RUBRIC = {"workflow": "score_functional.orc", "entry": "score_functional::score",
          "criteria": ["quality"], "reference": None}
SCHEMA_POOL = "seed-select-pool-v1"
SCHEMA_RATINGS = "seed-select-ratings-v1"
SCHEMA_GATE = "seed-select-gate-v1"
MAX_CANDIDATES = 6
G3_GAP = Fraction(1, 2)
FALLBACK_G3_GAP = 10
G4_COVERAGE = Fraction(9, 10)


def _json(path):
    return json.loads(Path(path).read_text())


def _write(path, value):
    dump(Path(path), _jsonable(value))


def _jsonable(value):
    if isinstance(value, Fraction):
        return float(value)
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def _short_judge(judge):
    if judge == HAIKU:
        return "haiku"
    if judge == SONNET:
        return "sonnet"
    raise SystemExit(f"unsupported seed-selection judge {judge!r}")


def _slot(slot, task_id):
    parts = str(slot).split("/")
    if (len(parts) != 4 or parts[1] != task_id or not parts[0] or not parts[2]
            or not parts[3].isdigit() or parts[2] not in seed_run.CALLS):
        raise SystemExit(f"invalid seed-selection slot {slot!r}; expected stage/{task_id}/program/trial")
    return parts[0], parts[2], int(parts[3])


def _identity(entries, slots):
    stages = {str(slot).split("/", 1)[0] for slot in slots}
    rows = [row for row in entries if row.get("event") == "seed_identity" and row.get("stage") in stages]
    latest = {}
    for row in rows:
        latest[row["stage"]] = row
    missing = sorted(stages - set(latest))
    if missing:
        raise SystemExit(f"no seed_identity settlement provenance for stage(s) {missing}")
    identities = list(latest.values())
    family_ids = {row.get("family") for row in identities if row.get("family")}
    runtimes = {row.get("runtime") for row in identities if row.get("runtime")}
    modes = {row.get("mode") for row in identities if row.get("mode")}
    if len(family_ids) > 1 or len(runtimes) > 1 or len(modes) > 1:
        raise SystemExit("pool slots cross different family, runtime, or launch-mode identities")
    mode = next(iter(modes), "unrecorded")
    if mode not in ("live", "rehearsal"):
        mode = "unrecorded"
    return {"family_identity": next(iter(family_ids), None), "runtime_identity": next(iter(runtimes), None),
            "source_mode": mode, "identity_rows": latest}


def _within(root, path, field):
    root, path = Path(root).resolve(), Path(path).resolve()
    if not path.is_relative_to(root):
        raise SystemExit(f"{field} {path} is outside the supplied work root {root}")
    return path


def _settled_slot(work, ledger_entries, slot):
    stage = str(slot).split("/", 1)[0]
    entries = seed_run.stage_entries(ledger_entries, stage)
    if slot not in stage_a.events(entries, "start"):
        return {"slot": slot, "status": "not started", "records": None, "facts": None, "unit": None}
    settled = seed_run.observed_settlements(entries).get(slot)
    if not settled:
        return {"slot": slot, "status": "unsettled", "records": None, "facts": None, "unit": None}
    if settled.get("status") != "observed":
        return {"slot": slot, "status": settled.get("status", "unsettled"), "why": settled.get("why"),
                "policy": settled.get("policy"), "records": None, "facts": None, "unit": None}
    records = _within(work, settled.get("records", ""), f"{slot} records")
    unit_path, facts_path = records / "record.json", records / "seed-select.json"
    if not unit_path.is_file() or not facts_path.is_file():
        raise SystemExit(f"{slot}: observed settlement has no record.json and seed-select.json")
    unit, facts = _json(unit_path), _json(facts_path)
    if facts.get("status") != "observed" or facts.get("status") != settled.get("status"):
        raise SystemExit(f"{slot}: ledger status differs from the settled seed-select.json")
    if "passed" in settled and facts.get("passed") != settled["passed"]:
        raise SystemExit(f"{slot}: ledger hidden-test result differs from the settled seed-select.json")
    stage_, program, _ = _slot(slot, Path(unit.get("task", "")).name)
    if unit.get("arm") != program or Path(unit.get("task", "")).name != slot.split("/")[1]:
        raise SystemExit(f"{slot}: record.json task or arm does not match the ledger slot")
    if unit.get("records") and Path(unit["records"]).resolve() != records:
        raise SystemExit(f"{slot}: record.json names another records directory")
    if "passed" not in facts or type(facts["passed"]) not in (bool, type(None)):
        raise SystemExit(f"{slot}: settled hidden-test result is missing or invalid")
    return {"slot": slot, "stage": stage_, "program": program, "trial": int(slot.split("/")[-1]),
            "status": "observed", "policy": settled.get("policy") or facts.get("policy"),
            "records": records, "facts": facts, "unit": unit}


def _audit_luna(work, item):
    """Recheck the already-recorded Luna transcript echo; this reads unit logs only, never an auth file."""
    facts, unit, records = item["facts"], item["unit"], item["records"]
    expected = seed_run.CALLS[item["program"]].get(LUNA, 0)
    calls = facts.get("calls_by_cli", {}).get("codex", 0)
    sessions = facts.get("sessions", {}).get("codex", 0)
    if expected < 1 or calls != expected or sessions != calls:
        raise SystemExit(f"{item['slot']}: Luna audit echo does not match its settled call/session counts")
    if facts.get("policy"):
        raise SystemExit(f"{item['slot']}: Luna audit records a forbidden-model policy hit")
    echoed = pilot.codex_scan_hits(records)
    if facts.get("scan_codex_model_hits") != echoed or echoed < calls:
        raise SystemExit(f"{item['slot']}: Luna scan echo does not match its audited rollout evidence")
    home = unit.get("sandbox", {}).get("home")
    tree = unit.get("tree")
    if not home or not tree:
        raise SystemExit(f"{item['slot']}: Luna audit lacks the isolated unit home or tree")
    home = _within(work, home, f"{item['slot']} Luna private home")
    private_root = (Path(work) / ".private-homes").resolve()
    if not home.is_relative_to(private_root) or home == Path.home().resolve():
        raise SystemExit(f"{item['slot']}: Luna home is not an isolated unit home under the supplied work root")
    reason, policy, paths = units.audit_rollouts(home, tree, records, calls, LUNA, seed_run.EFFORT)
    if reason or policy or len(paths) != sessions:
        raise SystemExit(f"{item['slot']}: Luna audited rollout echo failed: {reason or policy or paths}")


def _model(program):
    declared = seed_run.CALLS[program]
    return next(iter(declared)) if len(declared) == 1 else "mixed"


def _run_row(item, slot):
    facts = item.get("facts") or {}
    if item["status"] != "observed":
        return {"run": slot, "arm": slot.split("/")[2], "outcome": None, "failure": None,
                "excluded": item.get("policy") or item.get("why") or item["status"], "slot": slot}
    failure = None if facts.get("outcome") == "completed" else {"code": "run_failed"}
    return {"run": slot, "arm": item["program"], "outcome": facts.get("outcome"), "failure": failure,
            "excluded": item.get("policy") or facts.get("policy"), "slot": slot}


def _candidate(item):
    if item["status"] != "observed":
        return None
    facts, unit = item["facts"], item["unit"]
    if facts.get("outcome") != "completed" or not facts.get("final_patch") or item.get("policy") or facts.get("policy"):
        return None
    if type(facts.get("passed")) is not bool:
        raise SystemExit(f"{item['slot']}: completed candidate has no settled hidden-test result")
    records = item["records"]
    patch = Path(facts["final_patch"]).resolve()
    if not patch.is_file() or not patch.is_relative_to(records):
        raise SystemExit(f"{item['slot']}: final patch is missing or outside its records directory")
    if unit.get("patches", {}).get("final"):
        recorded = (records / unit["patches"]["final"]).resolve()
        if recorded != patch or sha256_file(recorded) != sha256_file(patch):
            raise SystemExit(f"{item['slot']}: final patch differs from the collected run record")
    return item


def _screen_slots(task_id):
    return [f"s2/{task_id}/direct_luna/0", f"s4/{task_id}/direct_haiku/0",
            f"s4/{task_id}/direct_haiku/1"]


def _write_score_inputs(out, mapping, task_root, judges=(HAIKU,), *, pool_kind="first", include_retest=False):
    records = Path(out) / "records"
    existing = sorted(records.glob(f"score-inputs-*-{pool_kind}.json"))
    batches = load(existing[0])["batches"] if existing else [
        {"clones": [str((Path(out) / "clones" / cid).resolve())
                    for cid in random.SystemRandom().sample(ids, len(ids))]}
        for ids in mapping["batches"]]
    criterion_sha = mapping["criterion_sha256"]
    for judge in judges:
        short = _short_judge(judge)
        inputs = {"batches": batches, "intent": (Path(task_root) / "intent.txt").read_text(),
                  "criterion_sha256": criterion_sha, "judge_model": judge}
        _write(records / f"score-inputs-{short}-{pool_kind}.json", inputs)
        if include_retest:
            # A retest is the same clone ids in the same order. It is not a second sample.
            _write(records / f"score-inputs-{short}-retest.json", inputs)


def prepare_task_pool(*, work, ledger, task_id, task_root, out, pool_kind, slots, anchor_hidden,
                      judges=(HAIKU,), include_retest=False, family_identity=None, qualification=None):
    """Build a blind per-task pool from exact slot ids in the stage ledger, without judge/provider preparation."""
    work, ledger, task_root, out = map(Path, (work, ledger, task_root, out))
    work, ledger, task_root, out = work.resolve(), ledger.resolve(), task_root.resolve(), out.resolve()
    if Path(task_id).name != task_id or task_root.name != task_id:
        raise SystemExit("task id must equal the task package directory name")
    if not slots or len(slots) != len(set(slots)):
        raise SystemExit("a per-task pool needs a nonempty list of unique slots")
    if len(judges) != len(set(judges)) or any(judge not in JUDGES for judge in judges):
        raise SystemExit("pool judge list must contain unique Haiku/Sonnet model ids")
    parsed = [_slot(slot, task_id) for slot in slots]
    if any(slot.split("/")[1] != task_id for slot in slots):
        raise SystemExit("a pool cannot mix tasks")
    if not isinstance(anchor_hidden, dict) or not (0 <= anchor_hidden.get("base", -1) < 1) \
            or anchor_hidden.get("reference") != 1:
        raise SystemExit("oracle controls must bind a failing base fraction and a passing reference fraction")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out}: refusing to overwrite an existing offline pool")
    out.mkdir(parents=True, exist_ok=True)
    (out / "clones").mkdir(exist_ok=True)
    records_dir = out / "records"
    (records_dir / "patches").mkdir(parents=True, exist_ok=True)
    entries = stage_a.rows(ledger)
    provenance = _identity(entries, slots)
    if qualification:
        qualified = load_gate(qualification["gate_file"], family_path=qualification["family_file"], ledger_path=ledger)
        if not qualified.get("qualified") or qualified.get("primary") != "judge" \
                or judges != (qualified.get("selected_judge"),) \
                or qualified.get("source_mode") != provenance["source_mode"] \
                or qualified.get("family_identity") != provenance["family_identity"]:
            raise SystemExit("search/confirmation pool does not match its qualified judge, family, or source mode")
    if family_identity and provenance["family_identity"] and family_identity != provenance["family_identity"]:
        raise SystemExit("ledger family identity differs from the requested frozen family")
    family_identity = family_identity or provenance["family_identity"]
    source = ledger.read_bytes() if ledger.is_file() else b""
    settled = [_settled_slot(work, entries, slot) for slot in slots]
    for item, (_, program, _) in zip(settled, parsed):
        if item["status"] == "observed" and item["program"] != program:
            raise SystemExit(f"{item['slot']}: settled program differs from its slot id")
        if item["status"] == "observed" and seed_run.CALLS[program].get(LUNA):
            _audit_luna(work, item)
    live = [candidate for item in settled if (candidate := _candidate(item)) is not None]
    observed = [item for item in settled if item["status"] == "observed"]
    refs = {"runtime": next((item["unit"].get("runtime") for item in observed if item["unit"].get("runtime")), None),
            "main": next((item["unit"].get("main") for item in observed if item["unit"].get("main")), None),
            "base": next((item["unit"].get("base") for item in observed if item["unit"].get("base")), None),
            "compare_base": next((item["unit"].get("compare_base") for item in observed
                                   if item["unit"].get("compare_base")), None)}
    if any(value is None for value in refs.values()):
        if live:
            raise SystemExit("completed candidates do not bind runtime, task base and seeded compare base")
        raise SystemExit("a per-task pool needs at least one completed candidate with a bound runtime")
    for item in live:
        unit = item["unit"]
        if any(unit.get(field) != refs[field] for field in refs):
            raise SystemExit(f"{item['slot']}: candidate runtime or seeded baseline differs within the task pool")
    actual_runtime = runtime_commit(Path(refs["runtime"]))
    if qualification and qualified["ratings"].get("runtime_identity") != actual_runtime:
        raise SystemExit("pool runtime differs from the qualified calibration runtime")
    identity_runtime = provenance.get("runtime_identity")
    if identity_runtime and not actual_runtime.startswith(identity_runtime):
        raise SystemExit(f"pool runtime {actual_runtime} differs from ledger identity {identity_runtime}")
    refs["runtime_commit"] = actual_runtime
    refs["task"] = str(task_root)
    refs["family_identity"] = family_identity
    refs["source_mode"] = provenance["source_mode"]
    refs["ledger_prefix_bytes"] = len(source)
    refs["ledger_sha256"] = _sha_bytes(source)
    anchor_paths = compare_pool.anchor_paths(task_root, {"rubric": RUBRIC})
    if len(anchor_paths) != 2:
        raise SystemExit(f"{task_id}: the judge pool requires exactly the base and reference controls")
    chunks = [live[index:index + MAX_CANDIDATES] for index in range(0, len(live), MAX_CANDIDATES)] or [[]]
    batches = []
    for chunk in chunks:
        batch = []
        for item in chunk:
            unit = dict(item["unit"])
            facts = item["facts"]
            unit.update({"arm": item["program"], "hidden": int(facts["passed"]), "slot": item["slot"],
                         "model": _model(item["program"])})
            batch.append((str(item["records"]), unit, ["final"]))
        batches.append(batch)
    clones, members, _ = compare_pool.build_batches(out, task_root, refs, batches, compare_pool.rubric({"rubric": RUBRIC}),
                                                    {"rubric": RUBRIC})
    patch_shas = {}
    models = {program: _model(program) for _, program, _ in parsed}
    source_records = {}
    source_patch_shas = {}
    slots_by_clone = {}
    item_by_records = {str(item["records"]): item for item in live}
    for cid, entry in clones.items():
        patch_file = records_dir / "patches" / f"{cid}.diff"
        patch_shas[cid] = sha256_file(patch_file)
        entry["patch_sha256"] = patch_shas[cid]
        if entry["arm"] == "anchor":
            role = gates.anchor_role(entry["labels"][0])
            entry["hidden"] = anchor_hidden[role]
        else:
            item = item_by_records.get(entry["run"])
            if item is None:
                raise SystemExit(f"pool clone {cid} has no settled source slot")
            entry["hidden"] = int(item["facts"]["passed"])
            entry["slot"] = item["slot"]
            entry["model"] = _model(item["program"])
            source_records[cid] = entry["run"]
            source_patch_shas[cid] = sha256_file(Path(item["facts"]["final_patch"]))
            slots_by_clone[cid] = item["slot"]
            entry["record_path"] = entry["run"]
            entry["run"] = item["slot"]
    run_rows = [_run_row(item, slot) for item, slot in zip(settled, slots)]
    mapping = {"schema": SCHEMA_POOL, "task": str(task_root), "task_id": task_id, "pool": pool_kind,
               "compare_base": refs["compare_base"], "main": refs["main"], "runtime": refs["runtime"],
               "runtime_commit": actual_runtime, "criterion_sha256": _sha_bytes(json.dumps(RUBRIC, sort_keys=True).encode()),
               "rubric": RUBRIC, "runs": run_rows, "clones": clones, "batches": members,
               "models": models, "slots": list(slots), "screen_slots": _screen_slots(task_id),
               "slot_bindings": {item["slot"]: {"status": item["status"], "record_path": str(item["records"])
                                      if item["records"] else None,
                                      "passed": item["facts"].get("passed") if item["facts"] else None}
                                 for item in settled},
               "source_records": source_records, "source_patch_sha256": source_patch_shas,
               "slots_by_clone": slots_by_clone, "work_root": str(work),
               "source_mode": provenance["source_mode"], "family_identity": family_identity,
               "ledger_prefix_bytes": len(source), "ledger_sha256": _sha_bytes(source),
               "anchor_hidden": anchor_hidden, "judge_models_prepared": list(judges)}
    if qualification:
        mapping["qualification"] = qualification | {"gate_sha256": sha256_file(qualification["gate_file"]),
                                                      "ledger_file": str(ledger)}
    _write(records_dir / "mapping.json", mapping)
    arms = {program: {"source": f"experiments/seed_select/programs/{program}.orc",
                      "entry": f"{program}::run"} for _, program, _ in parsed}
    run_paths = sorted({Path(path) for path in source_records.values()})
    tokens = blinding.identity_tokens(SimpleNamespace(work=work, pools=out), arms, run_paths)
    hits = blinding.scan_pool(out, task_root, tokens)
    if hits:
        raise SystemExit(f"{task_id}: blind patch contains an arm/run identity token: {hits[0]}")
    _write(records_dir / "blinding.json", {"tokens_sha256": _sha_bytes("\n".join(tokens).encode()),
                                             "hits": hits, "candidate_clones": len(source_records)})
    _write_score_inputs(out, mapping, task_root, judges, pool_kind=pool_kind, include_retest=include_retest)
    return mapping


def prepare_calibration(*, work, ledger, family_path, out):
    """Prepare S5's 20 calibration pools and the first ten identical retest inputs, from the frozen family only."""
    work, ledger, family_path, out = map(Path, (work, ledger, family_path, out))
    family = load(family_path)
    tasks = list(family.get("calibration", []))
    if family.get("identity") != seed_run.family_identity(family) or len(tasks) != 20 or len(set(tasks)) != 20:
        raise SystemExit("calibration preparation needs the frozen family identity and its unique 20-task subset")
    retest_tasks = tasks[:10]
    found = []
    for task in tasks:
        package = seed_run.package(task)
        oracle = seed_run.oracle_entry(task)
        nodes = seed_run.hidden_nodes(task)
        failures = set(oracle.get("expected_base_failing", []))
        if not nodes or not failures or not failures <= set(nodes):
            raise SystemExit(f"{task}: oracle record does not bind base failures to its hidden node list")
        anchor_hidden = {"base": (len(nodes) - len(failures)) / len(nodes), "reference": 1}
        slots = [*_screen_slots(task), f"s4/{task}/direct_sonnet/0"]
        found.append(prepare_task_pool(work=work, ledger=ledger, task_id=task, task_root=package,
                                       out=out / task, pool_kind="first", slots=slots,
                                       anchor_hidden=anchor_hidden, include_retest=task in retest_tasks,
                                       family_identity=family["identity"]))
    return {"family_identity": family["identity"], "tasks": tasks, "retest_tasks": retest_tasks,
            "pools": found}


def enable_judge_inputs(*, out, tasks, judge):
    """Stage the spare judge only after the gate receipt says Haiku failed V1-V4."""
    if judge != SONNET:
        raise SystemExit("the staged spare judge is Sonnet")
    gate_path = Path(out) / "gate.json"
    if not gate_path.is_file():
        raise SystemExit("Haiku's gate receipt is required before staging the Sonnet fallback")
    gate = load(gate_path)
    if gate.get("next_judge") != SONNET \
            or gate.get("judge_gates", {}).get(HAIKU, {}).get("passed") is not False:
        raise SystemExit("Sonnet may be staged only after Haiku fails V1-V4")
    for task in tasks:
        directory = Path(out) / task
        mapping = load(directory / "records" / "mapping.json")
        _write_score_inputs(directory, mapping, mapping["task"], (SONNET,), pool_kind="first",
                            include_retest=task in gate.get("retest_tasks", tasks[:10]))


def prepare_topup_pools(*, work, ledger, family_path, out):
    """Prepare already-settled S5 top-ups for the selected judge, with no path to launch a run."""
    work, ledger, family_path, out = map(Path, (work, ledger, family_path, out))
    family = load(family_path)
    gate = load_gate(out / "gate.json", family_path=family_path, ledger_path=ledger)
    model = gate.get("selected_judge")
    pending = gate.get("topup_slots") or gate.get("topup_pending")
    if not model or gate.get("qualified") or not pending:
        raise SystemExit("a selected judge and pending calibration top-up are required")
    entries = stage_a.rows(ledger)
    settlements = seed_run.observed_settlements(entries)
    prepared = []
    for slot in pending:
        attempts = [row for row in entries if row.get("event") == "start" and row.get("cell") == slot]
        if len(attempts) != 1:
            raise SystemExit(f"{slot}: expected exactly one stage attempt for the declared top-up")
        if slot not in settlements or settlements[slot].get("status") != "observed":
            raise SystemExit(f"{slot}: top-up must have an observed stage settlement before offline judging")
        task = slot.split("/")[1]
        # Reuse the exact package and oracle-control fractions admitted in the canonical first pool.
        # Looking up a current package here would silently replace the frozen source at top-up time.
        original = load(out / task / "records" / "mapping.json")
        task_root, anchor_hidden = Path(original["task"]), original["anchor_hidden"]
        slots = [*_screen_slots(task), f"s4/{task}/direct_sonnet/0", slot]
        prepared.append(prepare_task_pool(work=work, ledger=ledger, task_id=task, task_root=task_root,
                                          out=out / "topup" / task, pool_kind="topup", slots=slots,
                                          anchor_hidden=anchor_hidden, judges=(model,),
                                          family_identity=family["identity"]))
    return {"judge": model, "tasks": [row["task_id"] for row in prepared], "pools": prepared}


def join_pool(*, out, task_id, pool_kind, judge, ratings_path):
    """Join an already-recorded rating batch through compare.summarize.join and bind it to the cloned patch."""
    if judge not in JUDGES:
        raise SystemExit(f"unsupported seed-selection judge {judge!r}")
    out, ratings_path = Path(out).resolve(), Path(ratings_path).resolve()
    records_dir = out / "records"
    mapping_path = records_dir / "mapping.json"
    mapping = load(mapping_path)
    if mapping.get("schema") != SCHEMA_POOL or mapping.get("task_id") != task_id:
        raise SystemExit(f"{mapping_path}: pool schema or task binding differs")
    short = _short_judge(judge)
    input_path = records_dir / f"score-inputs-{short}-{pool_kind}.json"
    if not input_path.is_file():
        raise SystemExit(f"{input_path}: these inputs were not staged for the judge and pool kind")
    qualification = mapping.get("qualification")
    if qualification:
        if sha256_file(qualification["gate_file"]) != qualification.get("gate_sha256"):
            raise SystemExit("pool qualification gate changed")
        selected = load(qualification["gate_file"]).get("selected_judge")
        if selected != judge:
            raise SystemExit("pool ratings do not use the qualified selected judge")
    elif judge == SONNET:
        gate_root = out.parent.parent if pool_kind == "topup" else out.parent
        gate_path = gate_root / "gate.json"
        if pool_kind == "topup":
            accepted = gate_path.is_file() and load(gate_path).get("selected_judge") == judge
        else:
            accepted = gate_path.is_file() and load(gate_path).get("next_judge") == SONNET
        if not accepted:
            raise SystemExit("Sonnet ratings are accepted only after Haiku failed or the selected judge is Sonnet")
    if pool_kind == "topup" and judge == HAIKU:
        gate_path = out.parent.parent / "gate.json"
        if not gate_path.is_file() or load(gate_path).get("selected_judge") != judge:
            raise SystemExit("top-up ratings require the selected judge's gate receipt")
    inputs, ratings = load(input_path), load(ratings_path)
    if ratings.get("judge") != judge or ratings.get("batches") != inputs["batches"]:
        raise SystemExit("rating evidence is bound to another judge or different clone batches")
    usage = _rating_usage(ratings, mapping["source_mode"])
    expected = blinding.judged_patches(out, mapping)
    supplied = ratings.get("judged_patches")
    if supplied != expected:
        raise SystemExit("judge clone ids or patch digests differ from the current blind pool")
    joined = summarize.join(str(ratings_path), ratings["batches"], ratings["value"], mapping["batches"],
                            criteria=("quality",))
    records, pool_row, patch_shas = _records_from_join(mapping, out, task_id, pool_kind, judge, joined, supplied)
    result = {"schema": SCHEMA_RATINGS, "task": task_id, "pool": pool_kind, "judge": judge,
              "source_mode": mapping["source_mode"], "family_identity": mapping["family_identity"],
              "runtime_identity": mapping["runtime_commit"],
              "ledger_prefix_bytes": mapping["ledger_prefix_bytes"], "ledger_sha256": mapping["ledger_sha256"],
              "mapping_file": str(mapping_path), "mapping_sha256": sha256_file(mapping_path),
              "ratings_file": str(ratings_path), "ratings_sha256": sha256_file(ratings_path),
              "input_file": str(input_path), "input_sha256": sha256_file(input_path),
              "records": records, "pool_record": pool_row, "patch_sha256": patch_shas,
              "judged_patches": {judge: supplied}, "judge_usage": usage}
    _write(records_dir / f"joined-{short}-{pool_kind}.json", result)
    return result


def _rating_usage(ratings, source_mode):
    """Raw rating receipts are the accounting source; derived joined totals are never authoritative."""
    usage = ratings.get("usage")
    if usage is None:
        if source_mode == "live":
            raise SystemExit("live judge ratings need their calls, tokens and priced USD receipt")
        usage = {"calls": 0, "tokens": 0, "usd": 0}
    if (not isinstance(usage, dict) or any(type(usage.get(key)) is not int and type(usage.get(key)) is not float
                                           for key in ("calls", "tokens", "usd"))
            or any(not math.isfinite(float(usage[key])) or usage[key] < 0 for key in ("calls", "tokens", "usd"))):
        raise SystemExit("judge usage receipt must contain nonnegative calls, tokens and priced USD")
    if any(type(usage[key]) is not int for key in ("calls", "tokens")):
        raise SystemExit("judge usage calls and tokens must be whole counts")
    return {key: usage[key] for key in ("calls", "tokens", "usd")} | {"complete": True}


def _records_from_join(mapping, pool_dir, task_id, pool_kind, judge, joined, judged_patches):
    pool_dir = Path(pool_dir)
    patch_shas = {cid: sha256_file(pool_dir / "records" / "patches" / f"{cid}.diff") for cid in mapping["clones"]}
    if any(mapping["clones"][cid].get("patch_sha256") != digest for cid, digest in patch_shas.items()):
        raise SystemExit("pool mapping patch digest differs from its recorded patch")
    clones = {}
    for cid, original in mapping["clones"].items():
        if cid not in joined:
            raise SystemExit(f"canonical judge join omitted clone {cid}")
        clones[cid] = {"arm": original["arm"], "labels": original["labels"], "run": original.get("run"),
                       "hidden": original["hidden"], "ratings": {judge: joined[cid]}}
    results = {"clones": clones, "runs": mapping["runs"], "excluded_judges": {}}
    records, pool_row = gates.pool_records(task_id, pool_kind, results, patch_shas, mapping["models"],
                                           {judge: judged_patches})
    for row in records:
        row["slot"] = row["run"]
        row["record_path"] = mapping["source_records"].get(row["clone"]) if row["clone"] else None
    return records, pool_row, patch_shas


def _canonical_join(path, value=None):
    """Rebuild a joined pool receipt from its raw rating and exact score-input batch."""
    path = Path(path).resolve()
    value = value or load(path)
    mapping_path, ratings_path, input_path = map(Path, (value.get("mapping_file", ""), value.get("ratings_file", ""),
                                                        value.get("input_file", "")))
    if not mapping_path.is_file() or sha256_file(mapping_path) != value.get("mapping_sha256"):
        raise SystemExit(f"{path}: source pool mapping digest changed")
    if not ratings_path.is_file() or sha256_file(ratings_path) != value.get("ratings_sha256"):
        raise SystemExit(f"{path}: raw rating evidence digest changed")
    if not input_path.is_file() or sha256_file(input_path) != value.get("input_sha256"):
        raise SystemExit(f"{path}: bound score-input digest changed")
    mapping, ratings, inputs = load(mapping_path), load(ratings_path), load(input_path)
    if mapping.get("schema") != SCHEMA_POOL or ratings.get("judge") != value.get("judge") \
            or ratings.get("batches") != inputs.get("batches"):
        raise SystemExit(f"{path}: source rating and pool identities differ")
    bindings = {"task": mapping.get("task_id"), "source_mode": mapping.get("source_mode"),
                "family_identity": mapping.get("family_identity"), "runtime_identity": mapping.get("runtime_commit"),
                "ledger_prefix_bytes": mapping.get("ledger_prefix_bytes"),
                "ledger_sha256": mapping.get("ledger_sha256")}
    if any(value.get(key) != expected for key, expected in bindings.items()) \
            or inputs.get("judge_model") != value.get("judge") \
            or value.get("pool") not in (mapping.get("pool"), "retest"):
        raise SystemExit(f"{path}: joined source identity differs from its pool mapping")
    usage = _rating_usage(ratings, mapping["source_mode"])
    if value.get("judge_usage") != usage:
        raise SystemExit(f"{path}: joined usage differs from the underlying raw rating receipt")
    pool_dir = mapping_path.parent.parent
    expected = blinding.judged_patches(pool_dir, mapping)
    if ratings.get("judged_patches") != expected or value.get("judged_patches") != {value["judge"]: expected}:
        raise SystemExit(f"{path}: source ratings do not bind the actual blind clone patches")
    joined = summarize.join(str(ratings_path), ratings["batches"], ratings["value"], mapping["batches"],
                            criteria=("quality",))
    records, pool_row, patch_shas = _records_from_join(mapping, pool_dir, value["task"], value["pool"],
                                                       value["judge"], joined, expected)
    if _jsonable(records) != _jsonable(value.get("records")) \
            or _jsonable(pool_row) != _jsonable(value.get("pool_record")) \
            or patch_shas != value.get("patch_sha256"):
        raise SystemExit(f"{path}: joined rows differ from compare.summarize's clone-id join")
    return value | {"records": records, "pool_record": pool_row, "patch_sha256": patch_shas,
                    "judge_usage": usage, "mapping": mapping, "input": inputs, "raw_ratings": ratings}


def load_ratings(path):
    """Load ratings only after redoing every source compare.summarize join and patch-digest check."""
    path = Path(path)
    value = load(path)
    if value.get("schema") != SCHEMA_RATINGS:
        raise SystemExit(f"{path}: unsupported seed-selection ratings schema")
    if value.get("source_mode") not in ("live", "rehearsal", "unrecorded"):
        raise SystemExit(f"{path}: invalid source mode")
    if "mapping_file" in value:
        return _canonical_join(path, value)
    sources = value.get("source_pools")
    if not isinstance(sources, list) or not sources:
        if value.get("source", {}).get("kind") == "synthetic-fixture" and value.get("source_mode") != "live":
            return value
        raise SystemExit(f"{path}: aggregate ratings lack canonical source pool receipts")
    joined_sources = {}
    source_rows = []
    for source in sources:
        source_path = Path(source["path"])
        if not source_path.is_file() or sha256_file(source_path) != source.get("sha256"):
            raise SystemExit(f"{path}: canonical source pool receipt changed: {source_path}")
        joined = _canonical_join(source_path)
        key = (joined["judge"], joined["pool"], joined["task"])
        if key in joined_sources:
            raise SystemExit(f"{path}: duplicate source pool receipt {key}")
        if any(source.get(field) != joined[field] for field in ("judge", "pool", "task")):
            raise SystemExit(f"{path}: source receipt index differs from its canonical join")
        joined_sources[key] = joined
        source_rows.append((source, joined))
    rebuilt = _aggregate_joined(source_rows, value.get("selected_judge"))
    fields = ("judges", "records", "pools", "judge_usage", "source_mode", "family_identity", "runtime_identity")
    if any(_jsonable(value.get(field)) != _jsonable(rebuilt[field]) for field in fields):
        raise SystemExit(f"{path}: aggregate rows, usage or source identities differ from canonical pool joins")
    result = value | rebuilt | {"canonical_sources": joined_sources}
    if value.get("ledger_file"):
        _validate_aggregate_lineage(result)
    return result


def _usage_total(usages):
    usages = list(usages)
    return {key: sum(part[key] for part in usages) for key in ("calls", "tokens", "usd")} | {
        "complete": bool(usages) and all(part["complete"] for part in usages)}


def _aggregate_joined(source_rows, selected_judge=None):
    identities = {(joined["source_mode"], joined["family_identity"], joined["runtime_identity"])
                  for _, joined in source_rows}
    if len(identities) != 1:
        raise SystemExit("aggregate pools cross different family, runtime, or source-mode identities")
    mode, family_id, runtime_id = identities.pop()
    groups = {}
    for source, joined in source_rows:
        group = groups.setdefault(joined["judge"], {"records": [], "pools": [], "source_pools": [], "usages": []})
        group["records"].extend(joined["records"])
        group["pools"].append(joined["pool_record"])
        group["source_pools"].append(source)
        group["usages"].append(joined["judge_usage"])
    for group in groups.values():
        group["judge_usage"] = _usage_total(group.pop("usages"))
    if selected_judge is not None and selected_judge not in groups:
        raise SystemExit("selected judge has no canonical source pool joins")
    primary_groups = [groups[selected_judge]] if selected_judge else list(groups.values())
    return {"schema": SCHEMA_RATINGS, "source_mode": mode, "family_identity": family_id,
            "runtime_identity": runtime_id, "judges": groups, "selected_judge": selected_judge,
            "records": [row for group in primary_groups for row in group["records"]],
            "pools": [row for group in primary_groups for row in group["pools"]],
            "source_pools": [source for source, _ in source_rows],
            "judge_usage": _usage_total(joined["judge_usage"] for _, joined in source_rows)}


def _aggregate_paths(paths, selected_judge=None):
    source_rows, seen = [], set()
    for path in paths:
        path = Path(path).resolve()
        joined = _canonical_join(path)
        key = (joined["judge"], joined["pool"], joined["task"])
        if key in seen:
            raise SystemExit(f"duplicate canonical pool join {key}")
        seen.add(key)
        source = {"judge": joined["judge"], "pool": joined["pool"], "task": joined["task"],
                  "path": str(path), "sha256": sha256_file(path)}
        source_rows.append((source, joined))
    return _aggregate_joined(source_rows, selected_judge)


def _bind_aggregate_lineage(ratings, ledger, family_path):
    ledger, family_path = Path(ledger).resolve(), Path(family_path).resolve()
    raw = ledger.read_bytes()
    return ratings | {"ledger_file": str(ledger), "ledger_prefix_bytes": len(raw),
                      "ledger_sha256": _sha_bytes(raw), "family_file": str(family_path),
                      "family_sha256": sha256_file(family_path)}


def _validate_aggregate_lineage(ratings):
    ledger_path, family_path = Path(ratings["ledger_file"]), Path(ratings["family_file"])
    if not family_path.is_file() or sha256_file(family_path) != ratings.get("family_sha256"):
        raise SystemExit("aggregate frozen family artifact changed")
    family, raw = load(family_path), ledger_path.read_bytes()
    size = ratings.get("ledger_prefix_bytes")
    if type(size) is not int or size < 0 or size > len(raw) or _sha_bytes(raw[:size]) != ratings.get("ledger_sha256"):
        raise SystemExit("aggregate ledger prefix changed")
    entries = [json.loads(line) for line in raw[:size].splitlines() if line.strip()]
    mode, family_id, runtime = _mode_from_entries(entries)
    if family.get("identity") != seed_run.family_identity(family) or family_id != family.get("identity") \
            or ratings.get("family_identity") != family_id or ratings.get("source_mode") != mode \
            or not runtime or not ratings.get("runtime_identity", "").startswith(runtime):
        raise SystemExit("aggregate family, runtime or source mode differs from stage receipts")
    _validate_rating_lineage(ratings, entries, raw[:size], family)


def aggregate_ratings(*, joins, judge, ledger, family_path, out):
    """Produce canonical multi-task, multi-batch S6/S7 ratings without launching any provider."""
    ratings = _bind_aggregate_lineage(_aggregate_paths(joins, judge), ledger, family_path)
    ratings["primary"] = "judge"
    _write(out, ratings)
    # Every produced artifact passes the same canonical loader used by the selection readout.
    load_ratings(out)
    return ratings


def _validate_rating_lineage(ratings, prefix_entries, ledger_prefix, family):
    """Tie every blind pool back to settled stage slots in the pinned ledger prefix."""
    sources = ratings.get("canonical_sources", {})
    if not sources and ratings.get("source", {}).get("kind") != "synthetic-fixture":
        raise SystemExit("gate ratings have no canonical source pool joins")
    for key, joined in sources.items():
        mapping = joined["mapping"]
        qualification = mapping.get("qualification")
        if qualification:
            if sha256_file(qualification["gate_file"]) != qualification.get("gate_sha256"):
                raise SystemExit(f"source pool {key}: qualification gate changed")
            gate = load_gate(qualification["gate_file"], family_path=qualification["family_file"],
                             ledger_path=qualification["ledger_file"])
            if not gate.get("qualified") or gate.get("selected_judge") != joined["judge"] \
                    or gate.get("family_identity") != family.get("identity") \
                    or gate.get("source_mode") != mapping.get("source_mode") \
                    or gate["ratings"].get("runtime_identity") != mapping.get("runtime_commit"):
                raise SystemExit(f"source pool {key}: judge or source identity differs from qualification")
        size = mapping.get("ledger_prefix_bytes")
        if type(size) is not int or size < 0 or size > len(ledger_prefix) \
                or _sha_bytes(ledger_prefix[:size]) != mapping.get("ledger_sha256"):
            raise SystemExit(f"source pool {key}: mapping is not bound to an actual ledger prefix")
        map_entries = [json.loads(line) for line in ledger_prefix[:size].splitlines() if line.strip()]
        mode, family_id, runtime = _mode_from_entries(map_entries)
        if mode != mapping.get("source_mode") or family_id != family.get("identity") \
                or mapping.get("family_identity") != family_id:
            raise SystemExit(f"source pool {key}: source mode or family differs from stage receipts")
        expected_runtime = mapping.get("runtime_commit")
        if runtime and expected_runtime and not expected_runtime.startswith(runtime):
            raise SystemExit(f"source pool {key}: runtime identity differs from stage receipts")
        work = mapping.get("work_root")
        if not work:
            raise SystemExit(f"source pool {key}: mapping omits its bounded source work root")
        candidates = {cid for cid, row in mapping.get("clones", {}).items() if row.get("arm") != "anchor"}
        if candidates != set(mapping.get("slots_by_clone", {})) \
                or candidates != set(mapping.get("source_records", {})) \
                or set(mapping.get("slots", [])) != set(mapping.get("slot_bindings", {})):
            raise SystemExit(f"source pool {key}: candidate clones lack complete settled-slot bindings")
        for slot, binding in mapping.get("slot_bindings", {}).items():
            item = _settled_slot(work, map_entries, slot)
            if binding.get("status") != item["status"]:
                raise SystemExit(f"source pool {key}: slot {slot} status differs from the ledger")
            record_path = str(item["records"]) if item["records"] else None
            if binding.get("record_path") != record_path:
                raise SystemExit(f"source pool {key}: slot {slot} record path differs from the ledger")
            passed = item["facts"].get("passed") if item["facts"] else None
            if binding.get("passed") != passed:
                raise SystemExit(f"source pool {key}: slot {slot} hidden result differs from the ledger")
        for cid, slot in mapping.get("slots_by_clone", {}).items():
            item = _settled_slot(work, map_entries, slot)
            if item["status"] != "observed" or str(item["records"]) != mapping["source_records"].get(cid):
                raise SystemExit(f"source pool {key}: clone {cid} is not bound to its settled source run")
            patch = Path(item["facts"]["final_patch"])
            source_digest = sha256_file(patch) if patch.is_file() else None
            clone = mapping.get("clones", {}).get(cid, {})
            if source_digest is None or mapping.get("source_patch_sha256", {}).get(cid) != source_digest \
                    or clone.get("patch_sha256") != source_digest or clone.get("run") != slot \
                    or clone.get("arm") != item["program"] or clone.get("hidden") != int(item["facts"]["passed"]):
                raise SystemExit(f"source pool {key}: clone {cid} differs from its settled source patch digest")
            runtime_path = Path(item["unit"].get("runtime", ""))
            if not runtime_path.is_dir() or runtime_commit(runtime_path) != mapping.get("runtime_commit"):
                raise SystemExit(f"source pool {key}: clone {cid} runtime differs from its settled run")


def _gate_for(records, pools, judge, tasks, retest_tasks):
    return gates.judge_gate(records, judge, tasks, retest_tasks, pools)


def _fallback_table(ledger_entries, tasks):
    expected = []
    slots = {task: {"luna": [], "haiku": [], "sonnet": []} for task in tasks}
    for task in tasks:
        slots[task]["luna"] = [f"s2/{task}/direct_luna/0"]
        slots[task]["haiku"] = [f"s4/{task}/direct_haiku/0", f"s4/{task}/direct_haiku/1"]
        slots[task]["sonnet"] = [f"s4/{task}/direct_sonnet/0"]
        expected.extend(slots[task]["luna"] + slots[task]["haiku"] + slots[task]["sonnet"])
    settled = seed_run.observed_settlements(ledger_entries)
    table, observed = {}, 0
    for task, models in slots.items():
        row = {"haiku_passes": 0, "haiku_runs": 0, "sonnet_passes": 0, "sonnet_runs": 0}
        for model, cell_ids in models.items():
            for cell in cell_ids:
                result = settled.get(cell)
                if result and result.get("status") == "observed" and type(result.get("passed")) is bool:
                    observed += 1
                    passed = result.get("passed")
                    if model != "luna":
                        row[f"{model}_runs"] += 1
                        row[f"{model}_passes"] += int(passed)
        extra = settled.get(f"s5/{task}/direct_sonnet/1")
        if extra and extra.get("status") == "observed" and type(extra.get("passed")) is bool:
            row["sonnet_runs"] += 1
            row["sonnet_passes"] += int(extra["passed"])
        table[task] = row
    scheduled = len(expected)
    coverage = {"observed": observed, "scheduled": scheduled,
                "fraction": Fraction(observed, scheduled) if scheduled else None}
    # Screen outcomes qualify the family; they do not enter the judge's stronger-arm contrast.
    judge_table = {task: {key: value for key, value in row.items() if key != "luna"} for task, row in table.items()}
    return gates.tests_primary(judge_table), coverage


def _paired_interval(records, judge, tasks, *, include_topup=False):
    by_task = {}
    seen = set()
    for row in records:
        if row.get("task") not in tasks or row.get("role") != "candidate" \
                or row.get("status") not in ("rated", "failed"):
            continue
        task, slot = row["task"], row.get("run")
        original = {f"s4/{task}/direct_haiku/0": HAIKU, f"s4/{task}/direct_haiku/1": HAIKU,
                    f"s4/{task}/direct_sonnet/0": SONNET}
        is_topup = include_topup and row.get("pool") == "topup" and slot == f"s5/{task}/direct_sonnet/1"
        expected_model = SONNET if is_topup else original.get(slot) if row.get("pool") == "first" else None
        if not expected_model:
            continue
        if slot in seen or row.get("model") != expected_model:
            raise SystemExit(f"calibration contrast has a duplicate slot or incorrect model: {slot}")
        seen.add(slot)
        score = gates.score(row, judge)
        if score is not None:
            by_task.setdefault(task, {HAIKU: [], SONNET: []})[expected_model].append(score)
    differences = [Fraction(sum(values[SONNET]), len(values[SONNET])) -
                   Fraction(sum(values[HAIKU]), len(values[HAIKU]))
                   for task, values in by_task.items() if values[SONNET] and values[HAIKU]]
    if not differences:
        return {"gap": None, "tasks": 0, "interval90": None, "unit": "functional judge score points"}
    return {"gap": gates.mean(differences), "tasks": len(differences),
            "interval90": list(seed_selection.bootstrap(differences)),
            "unit": "functional judge score points"}


def _mode_from_entries(entries):
    identity_rows = [row for row in entries if row.get("event") == "seed_identity"]
    modes = {row.get("mode", "unrecorded") for row in identity_rows}
    family_ids = {row.get("family") for row in identity_rows if row.get("family")}
    runtimes = {row.get("runtime") for row in identity_rows if row.get("runtime")}
    if len(modes) > 1 or len(family_ids) > 1 or len(runtimes) > 1:
        raise SystemExit("gate ledger prefix crosses seed family, runtime, or launch-mode identities")
    mode = next(iter(modes), "unrecorded")
    if mode not in ("live", "rehearsal"):
        mode = "unrecorded"
    return mode, next(iter(family_ids), None), next(iter(runtimes), None)


def _require_calibration_slots(records, tasks, judge):
    expected = {task: {f"s2/{task}/direct_luna/0", f"s4/{task}/direct_haiku/0",
                       f"s4/{task}/direct_haiku/1", f"s4/{task}/direct_sonnet/0"} for task in tasks}
    for task, slots in expected.items():
        rows = [row for row in records if row.get("task") == task and row.get("pool") == "first"
                and row.get("role") == "candidate"]
        actual = [row.get("run") for row in rows]
        if len(actual) != 4 or set(actual) != slots:
            raise SystemExit(f"{judge}/{task}: calibration first pool must bind exactly the four frozen screen slots")
        for row in rows:
            program = row["run"].split("/")[2]
            if row.get("arm") != program or row.get("model") != _model(program):
                raise SystemExit(f"{judge}/{task}: calibration slot arm or model differs from its frozen program")
    for task in {row.get("task") for row in records if row.get("pool") == "topup"}:
        rows = [row for row in records if row.get("task") == task and row.get("pool") == "topup"
                and row.get("role") == "candidate"]
        actual = [row.get("run") for row in rows]
        slots = expected.get(task, set()) | {f"s5/{task}/direct_sonnet/1"}
        if task not in tasks or len(actual) != 5 or set(actual) != slots:
            raise SystemExit(f"{judge}/{task}: top-up must bind the original four slots and the single new Sonnet slot")


def _ledger_policy_hits(entries, tasks):
    needed = {cell for task in tasks for cell in _screen_slots(task)} | {
        f"s4/{task}/direct_sonnet/0" for task in tasks
    } | set(_topup_slots(tasks))
    hits = []
    for row in entries:
        cell = row.get("cell")
        if row.get("event") == "settle" and cell in needed and row.get("policy"):
            hits.append({"slot": cell, "policy": row["policy"]})
    return hits


def _topup_settlement_state(entries, tasks, rated_slots=None):
    settlements = seed_run.observed_settlements(entries)
    require_ratings = rated_slots is not None
    rated_slots = rated_slots or set()
    completed = set()
    for slot in _topup_slots(tasks):
        starts = sum(row.get("event") == "start" and row.get("cell") == slot for row in entries)
        if starts > 1 or slot in settlements and starts != 1:
            raise SystemExit(f"{slot}: a calibration top-up permits exactly one start")
        row = settlements.get(slot)
        if row and row.get("status") == "observed" and type(row.get("passed")) is bool:
            if not require_ratings or slot in rated_slots:
                completed.add(slot)
    # A started but unsettled slot cannot be repeated. It remains an explicit pending item.
    pending = [slot for slot in _topup_slots(tasks) if slot not in completed]
    return not pending, pending


def _gate_decision(ratings, ledger_entries, family):
    """Pure decision derivation shared by writing and loading; artifact flags are never authoritative."""
    tasks = list(family.get("calibration", []))
    all_tasks = list(family.get("tasks", []))
    retest_tasks = list(ratings.get("retest_tasks", tasks[:10]))
    if len(tasks) != 20 or len(set(tasks)) != 20 or retest_tasks != tasks[:10]:
        raise SystemExit("ratings do not bind the frozen 20-task calibration subset and its ten retest tasks")
    screen = seed_run.screen(ledger_entries, all_tasks)
    in_band = [task for task in all_tasks if str(screen[task]["band"]).startswith("in band")]
    judges = ratings.get("judges", {})
    h_group = judges.get(HAIKU)
    if not h_group:
        raise SystemExit("canonical ratings are missing the staged Haiku judge group")
    h_records, h_pools = h_group.get("records", []), h_group.get("pools", [])
    if ratings.get("source", {}).get("kind") != "synthetic-fixture":
        _require_calibration_slots(h_records, tasks, HAIKU)
    haiku_gate = _gate_for(h_records, h_pools, HAIKU, tasks, retest_tasks)
    s_group = judges.get(SONNET)
    sonnet_gate = None
    if haiku_gate["passed"]:
        selected, next_judge = HAIKU, None
    elif s_group:
        if ratings.get("source", {}).get("kind") != "synthetic-fixture":
            _require_calibration_slots(s_group.get("records", []), tasks, SONNET)
        sonnet_gate = _gate_for(s_group.get("records", []), s_group.get("pools", []), SONNET,
                                tasks, retest_tasks)
        selected = SONNET if sonnet_gate["passed"] else None
        next_judge = None
    else:
        selected, next_judge = None, SONNET

    judge_gates = {HAIKU: haiku_gate}
    if sonnet_gate is not None:
        judge_gates[SONNET] = sonnet_gate
    out = {"judge_gates": judge_gates, "selected_judge": selected, "next_judge": next_judge,
           "screen": screen, "in_band": in_band, "calibration_tasks": tasks, "retest_tasks": retest_tasks}
    if selected is None and next_judge:
        out.update({"primary": None, "qualified": False, "decision": "awaiting Sonnet judge because Haiku failed V1-V4",
                    "G3": None, "G4": None, "topup_slots": [], "judge_usage": ratings.get("judge_usage", {})})
        return out

    if selected is None:
        fallback, coverage = _fallback_table(ledger_entries, tasks)
        interval = _fallback_interval(ledger_entries, tasks)
        gap = interval["gap"]
        fallback = fallback | {"sonnet_minus_haiku": gap, "gap_ok": gap is not None and gap >= FALLBACK_G3_GAP}
        g3 = {"gap": gap, "threshold": FALLBACK_G3_GAP,
              "passed": gap is not None and gap >= FALLBACK_G3_GAP,
              "measure": "hidden-test pass-rate percentage points",
              **interval}
        policy = _ledger_policy_hits(ledger_entries, tasks)
        g4 = {"coverage": coverage, "policy_hits": policy,
              "passed": coverage["fraction"] is not None and coverage["fraction"] >= G4_COVERAGE and not policy}
        wants_topup = gap is not None and 0 <= gap < FALLBACK_G3_GAP
        attempted = any(row.get("event") in ("start", "settle") and row.get("cell") in _topup_slots(tasks)
                        for row in ledger_entries)
        topup = _unattempted_topups(ledger_entries, tasks) if (wants_topup or attempted) else []
        topup_complete, pending_topup = _topup_settlement_state(ledger_entries, tasks) if attempted else (True, [])
        qualified = bool(g3["passed"] and g4["passed"] and not topup and topup_complete)
        decision = "qualified fallback" if qualified else "topup required" if topup else \
            "topup settlements incomplete" if attempted and not topup_complete else \
            "stop: hidden-test fallback gate failed"
        followup = ("claude-opus-5-5 calibration tranche required; no automatic starts"
                    if attempted and not topup and topup_complete and not g3["passed"] else None)
        out.update({"primary": "fallback: hidden tests", "qualified": qualified, "decision": decision,
                    "G3": g3, "G4": g4, "topup_slots": topup, "topup_attempted": attempted,
                    "topup_pending": pending_topup, "required_followup": followup, "fallback": fallback,
                    "judge_usage": ratings.get("judge_usage", {})})
        return out

    selected_group = judges[selected]
    records, pools = selected_group.get("records", []), selected_group.get("pools", [])
    initial = [row for row in records if row.get("pool") == "first"]
    # Top-up pools repeat the first four candidates for the blind batch, but those ratings are not new
    # observations. Only the unique S5 Sonnet slot enters the stronger-arm estimate.
    topup_records = [row for row in records if row.get("pool") == "topup"
                     and row.get("run") == f"s5/{row.get('task')}/direct_sonnet/1"]
    rated_count = sum(row.get("status") == "rated" and row.get("scores", {}).get(selected) is not None
                      for row in initial if row.get("role") == "candidate")
    g4_fraction = Fraction(rated_count, 80)
    policy_hits = gates.policy_hits(records, pools) + _ledger_policy_hits(ledger_entries, tasks)
    exclusions = {model: sum(model in pool["excluded_judges"] for pool in pools) for model in JUDGES}
    g4 = {"rated_fraction": g4_fraction, "scheduled_runs": 80, "policy_hits": policy_hits,
          "judge_exclusions": exclusions,
          "passed": g4_fraction >= G4_COVERAGE and not policy_hits
          and max(exclusions.values(), default=0) <= gates.G4_EXCLUSIONS}
    interval = _paired_interval(records, selected, tasks, include_topup=True)
    gap = interval["gap"]
    g3 = {"threshold": G3_GAP, "measure": "functional judge score points", **interval,
          "passed": gap is not None and gap >= G3_GAP}
    g4 = dict(g4) | {"coverage_threshold": G4_COVERAGE}
    gap = g3.get("gap")
    wants_topup = gap is not None and 0 <= gap < G3_GAP
    attempted = any(row.get("event") in ("start", "settle") and row.get("cell") in _topup_slots(tasks)
                    for row in ledger_entries)
    topup = _unattempted_topups(ledger_entries, tasks) if (wants_topup or attempted) else []
    rated_topups = {row["run"] for row in topup_records if row.get("status") in ("rated", "failed")}
    topup_complete, pending_topup = _topup_settlement_state(ledger_entries, tasks, rated_topups) if attempted else (True, [])
    qualified = bool(g3.get("passed") and g4.get("passed") and not topup and topup_complete)
    decision = "qualified" if qualified else "topup required" if topup else \
        "topup ratings or settlements incomplete" if attempted and not topup_complete else "stop: G3 or G4 failed"
    usage = ratings.get("judge_usage", {})
    followup = ("claude-opus-5-5 calibration tranche required; no automatic starts"
                if attempted and not topup and topup_complete and not g3.get("passed") else None)
    out.update({"primary": "judge", "qualified": qualified, "decision": decision, "G3": g3, "G4": g4,
                "topup_slots": topup, "topup_attempted": attempted, "topup_pending": pending_topup,
                "required_followup": followup,
                "judge_usage": usage})
    return out


def _topup_slots(tasks):
    return [f"s5/{task}/direct_sonnet/1" for task in tasks]


def _unattempted_topups(entries, tasks):
    started = set(stage_a.events(entries, "start"))
    return [slot for slot in _topup_slots(tasks) if slot not in started]


def _fallback_interval(entries, tasks):
    settled = seed_run.observed_settlements(entries)
    differences = []
    for task in tasks:
        h_slots = [f"s4/{task}/direct_haiku/{trial}" for trial in (0, 1)]
        s_slots = [f"s4/{task}/direct_sonnet/0", f"s5/{task}/direct_sonnet/1"]
        h = [int(settled[cell]["passed"]) for cell in h_slots if cell in settled and
             settled[cell].get("status") == "observed" and type(settled[cell].get("passed")) is bool]
        s = [int(settled[cell]["passed"]) for cell in s_slots if cell in settled and
             settled[cell].get("status") == "observed" and type(settled[cell].get("passed")) is bool]
        if h and s:
            differences.append(100 * (Fraction(sum(s), len(s)) - Fraction(sum(h), len(h))))
    return {"gap": gates.mean(differences) if differences else None,
            "tasks": len(differences), "interval90": list(seed_selection.bootstrap(differences)) if differences else None,
            "unit": "hidden-test pass-rate percentage points"}


def evaluate_calibration(*, out, ledger, family_path, tasks, retest_tasks=None):
    """Aggregate offline joins and derive the staged calibration decision from their canonical source pools."""
    out, ledger, family_path = map(Path, (out, ledger, family_path))
    out, ledger, family_path = out.resolve(), ledger.resolve(), family_path.resolve()
    family = load(family_path)
    tasks = list(tasks)
    retest_tasks = list(retest_tasks if retest_tasks is not None else tasks[:10])
    if tasks != list(family.get("calibration", [])) or len(tasks) != 20 or len(set(tasks)) != 20:
        raise SystemExit("calibration evaluation must use the frozen 20-task subset")
    if retest_tasks != tasks[:10]:
        raise SystemExit("calibration retest must use ten frozen calibration tasks")
    entries = stage_a.rows(ledger)
    mode, family_id, _ = _mode_from_entries(entries)
    if family_id != family.get("identity") or family_id != seed_run.family_identity(family):
        raise SystemExit("judge gate family identity differs from the frozen family and stage receipts")
    paths = []
    for model in JUDGES:
        if model == SONNET and not (out / tasks[0] / "records" / "joined-sonnet-first.json").is_file():
            continue
        short = _short_judge(model)
        paths.extend(out / task / "records" / f"joined-{short}-first.json" for task in tasks)
        paths.extend(out / task / "records" / f"joined-{short}-retest.json" for task in retest_tasks)
        paths.extend(path for task in tasks
                     if (path := out / "topup" / task / "records" / f"joined-{short}-topup.json").is_file())
    ratings = _bind_aggregate_lineage(_aggregate_paths(paths), ledger, family_path)
    ratings.update({"primary": None, "retest_tasks": retest_tasks})
    ratings_path = out / "ratings.json"
    _write(ratings_path, ratings)
    derived = _gate_decision(ratings, entries, family)
    ratings["primary"] = derived["primary"]
    ratings["selected_judge"] = derived["selected_judge"]
    if derived["selected_judge"]:
        primary_group = ratings["judges"][derived["selected_judge"]]
        ratings["records"] = primary_group["records"]
        ratings["pools"] = primary_group["pools"]
    else:
        ratings["records"] = [record for group in ratings["judges"].values() for record in group["records"]]
        ratings["pools"] = [pool for group in ratings["judges"].values() for pool in group["pools"]]
    # Validate every source against actual settled slots before admitting a gate decision.
    _write(ratings_path, ratings)
    load_ratings(ratings_path)
    gate = {"schema": SCHEMA_GATE, "family_identity": family_id, "source_mode": mode} | derived
    _bind_and_write_gate(gate, out, ledger, family_path, ratings_path)
    return gate


def _bind_and_write_gate(gate, out, ledger, family_path, ratings_path):
    family = load(family_path)
    if gate.get("family_identity") != family.get("identity"):
        raise SystemExit("gate family identity is not the frozen family")
    raw = Path(ledger).read_bytes() if Path(ledger).is_file() else b""
    gate["ledger_prefix_bytes"] = len(raw)
    gate["ledger_sha256"] = _sha_bytes(raw)
    if ratings_path is not None:
        gate["ratings_file"] = str(Path(ratings_path).resolve())
        gate["ratings_sha256"] = sha256_file(ratings_path)
    gate["live_quality_eligible"] = gate.get("source_mode") == "live" and bool(gate.get("qualified"))
    _write(Path(out) / "gate.json", gate)


def load_gate(path, *, family_path, ledger_path):
    """Validate gate lineage and canonically recompute its qualification from the bound ratings receipt."""
    path, family_path, ledger_path = map(Path, (path, family_path, ledger_path))
    gate = load(path)
    if gate.get("schema") != SCHEMA_GATE:
        raise SystemExit(f"{path}: unsupported seed-selection gate schema")
    family, ledger = load(family_path), ledger_path.read_bytes()
    if family.get("identity") != seed_run.family_identity(family) or gate.get("family_identity") != family.get("identity"):
        raise SystemExit("gate family identity differs from the current frozen family")
    size = gate.get("ledger_prefix_bytes")
    if type(size) is not int or size < 0 or len(ledger) < size or _sha_bytes(ledger[:size]) != gate.get("ledger_sha256"):
        raise SystemExit("gate ledger prefix no longer matches the append-only source ledger")
    prefix_entries = []
    try:
        prefix_entries = [json.loads(line) for line in ledger[:size].splitlines() if line.strip()]
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SystemExit("gate ledger prefix is not valid JSONL") from error
    source_mode, ledger_family, _ = _mode_from_entries(prefix_entries)
    if ledger_family != family.get("identity") or source_mode != gate.get("source_mode"):
        raise SystemExit("gate source mode or family identity differs from actual stage receipts")
    ratings_path = gate.get("ratings_file")
    if not ratings_path:
        if gate.get("qualified"):
            raise SystemExit("a qualified gate must bind canonical ratings")
        return gate | {"source_mode": source_mode, "live_quality_eligible": False}
    ratings_path = Path(ratings_path)
    if not ratings_path.is_file() or sha256_file(ratings_path) != gate.get("ratings_sha256"):
        raise SystemExit("gate ratings digest does not match the canonical ratings artifact")
    ratings = load_ratings(ratings_path)
    if ratings.get("family_identity") != gate.get("family_identity") or ratings.get("source_mode") != source_mode:
        raise SystemExit("gate and ratings source identities differ")
    _validate_rating_lineage(ratings, prefix_entries, ledger[:size], family)
    derived = _gate_decision(ratings, prefix_entries, family)
    if ratings.get("primary") != derived.get("primary") \
            or ratings.get("selected_judge") != derived.get("selected_judge"):
        raise SystemExit("ratings primary selection differs from canonical judge and hidden-test recomputation")
    compared = ("primary", "qualified", "selected_judge", "next_judge", "decision", "judge_gates", "G3", "G4",
                "topup_slots", "topup_attempted", "required_followup", "screen", "in_band", "calibration_tasks", "retest_tasks",
                "judge_usage")
    if any(_jsonable(gate.get(key)) != _jsonable(derived.get(key)) for key in compared):
        raise SystemExit("gate decision fields differ from canonical recomputation over bound ratings and stage receipts")
    live_eligible = source_mode == "live" and bool(derived["qualified"])
    return gate | derived | {"source_mode": source_mode, "live_quality_eligible": live_eligible,
                            "ratings": ratings}


def in_band_tasks(ledger, tasks):
    """Derive retained tasks from the runner's frozen three-slot screen."""
    entries = stage_a.rows(Path(ledger))
    screened = seed_run.screen(entries, tasks)
    return [task for task in tasks if str(screened[task]["band"]).startswith("in band")]


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare-pool", help="offline blind pool preparation from settled slots")
    prepare.add_argument("--work", type=Path, required=True)
    prepare.add_argument("--ledger", type=Path, required=True)
    prepare.add_argument("--task", required=True)
    prepare.add_argument("--task-root", type=Path, required=True)
    prepare.add_argument("--out", type=Path, required=True)
    prepare.add_argument("--pool", dest="pool_kind", required=True)
    prepare.add_argument("--slots", nargs="+", required=True)
    prepare.add_argument("--base-hidden", type=float, required=True)
    prepare.add_argument("--retest", action="store_true")
    prepare.add_argument("--judge", choices=JUDGES, default=HAIKU)
    prepare.add_argument("--gate", type=Path, help="qualified gate selecting the S6/S7 judge")
    prepare.add_argument("--family", type=Path, help="frozen family bound by --gate")
    join = commands.add_parser("join-pool", help="offline canonical clone-id rating join")
    join.add_argument("--out", type=Path, required=True)
    join.add_argument("--task", required=True)
    join.add_argument("--pool", dest="pool_kind", required=True)
    join.add_argument("--judge", choices=JUDGES, required=True)
    join.add_argument("--ratings", type=Path, required=True)
    aggregate = commands.add_parser("aggregate-ratings", help="canonical S6/S7 multi-task rating receipt")
    aggregate.add_argument("--joins", nargs="+", type=Path, required=True)
    aggregate.add_argument("--judge", choices=JUDGES, required=True)
    aggregate.add_argument("--ledger", type=Path, required=True)
    aggregate.add_argument("--family", type=Path, required=True)
    aggregate.add_argument("--out", type=Path, required=True)
    calibration = commands.add_parser("prepare-calibration", help="offline blind pools for the frozen S5 subset")
    calibration.add_argument("--work", type=Path, required=True)
    calibration.add_argument("--ledger", type=Path, required=True)
    calibration.add_argument("--family", type=Path, required=True)
    calibration.add_argument("--out", type=Path, required=True)
    evaluate = commands.add_parser("evaluate-calibration", help="derive and write the canonical offline gate")
    evaluate.add_argument("--ledger", type=Path, required=True)
    evaluate.add_argument("--family", type=Path, required=True)
    evaluate.add_argument("--out", type=Path, required=True)
    sonnet = commands.add_parser("enable-sonnet", help="stage spare-judge inputs after a failed Haiku gate")
    sonnet.add_argument("--out", type=Path, required=True)
    sonnet.add_argument("--family", type=Path, required=True)
    topup = commands.add_parser("prepare-topup", help="offline blind pools for already-settled S5 top-ups")
    topup.add_argument("--work", type=Path, required=True)
    topup.add_argument("--ledger", type=Path, required=True)
    topup.add_argument("--family", type=Path, required=True)
    topup.add_argument("--out", type=Path, required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "aggregate-ratings":
        result = aggregate_ratings(joins=args.joins, judge=args.judge, ledger=args.ledger,
                                   family_path=args.family, out=args.out)
        print(json.dumps({"judge": args.judge, "records": len(result["records"]),
                          "judge_usage": result["judge_usage"]}, indent=2))
        return 0
    if args.command == "prepare-pool":
        if args.gate and not args.family:
            raise SystemExit("--gate requires --family")
        if args.judge == SONNET and not args.gate:
            raise SystemExit("prepare-pool Sonnet inputs require a qualified --gate and --family")
        qualification = {"gate_file": str(args.gate.resolve()), "family_file": str(args.family.resolve())} \
            if args.gate else None
        mapping = prepare_task_pool(work=args.work, ledger=args.ledger, task_id=args.task, task_root=args.task_root,
                                    out=args.out, pool_kind=args.pool_kind, slots=args.slots,
                                    anchor_hidden={"base": args.base_hidden, "reference": 1},
                                    include_retest=args.retest, judges=(args.judge,), qualification=qualification)
        print(json.dumps({"task": args.task, "pool": args.pool_kind, "batches": len(mapping["batches"]),
                          "clones": len(mapping["clones"]), "source_mode": mapping["source_mode"]}, indent=2))
        return 0
    if args.command == "prepare-calibration":
        result = prepare_calibration(work=args.work, ledger=args.ledger, family_path=args.family, out=args.out)
        print(json.dumps({"family_identity": result["family_identity"], "tasks": result["tasks"],
                          "retest_tasks": result["retest_tasks"], "pools": len(result["pools"])}, indent=2))
        return 0
    if args.command == "evaluate-calibration":
        result = evaluate_calibration(out=args.out, ledger=args.ledger, family_path=args.family,
                                      tasks=load(args.family).get("calibration", []))
        print(json.dumps(_jsonable(result), indent=2))
        return 0
    if args.command == "enable-sonnet":
        family = load(args.family)
        enable_judge_inputs(out=args.out, tasks=family.get("calibration", []), judge=SONNET)
        print(json.dumps({"judge": SONNET, "tasks": len(family.get("calibration", [])), "staged": True}, indent=2))
        return 0
    if args.command == "prepare-topup":
        result = prepare_topup_pools(work=args.work, ledger=args.ledger, family_path=args.family, out=args.out)
        print(json.dumps(_jsonable({"judge": result["judge"], "tasks": result["tasks"],
                                    "pools": len(result["pools"])}), indent=2))
        return 0
    result = join_pool(out=args.out, task_id=args.task, pool_kind=args.pool_kind, judge=args.judge,
                       ratings_path=args.ratings)
    print(json.dumps({"task": args.task, "pool": args.pool_kind, "judge": args.judge,
                      "records": len(result["records"]), "judge_usage": result["judge_usage"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
