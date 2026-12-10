"""Offline S6/S7 selection from frozen schedules and seed-select ledger rows.

No providers are launched. ``python -m experiments.seed_select.selection_readout --family F --schedule S --ledger L --gate G --out O``
rechecks the judge adapter's gate and rating receipts before allowing a quality claim.
A schedule has schema ``seed-select-schedule-v1``, stage, family_identity, tasks,
trials (arm -> count), programs (arm -> path/sha256/dimensions), and price_table
(path/sha256). S7 also names finalists and binds the frozen S6 readout in
``search_readout`` (path/sha256). S7 requires second_family (path/sha256), a dated empty-or-nonempty
held-out inventory delta. Its seed_identity ledger row must bind ``schedule`` to the file's
SHA before any start of that stage. Pending or unusable tasks are descriptive only.
"""

import argparse
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from experiments.long_horizon_tasks.readout import sign_flip_p
from experiments.seed_select import run
from experiments.seed_set.selection import bootstrap

CANDIDATES = run.CANDIDATES
BASELINES = ("direct_haiku", "direct_luna", "direct_sonnet")
MEASURES = ("judge", "fallback: hidden tests")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def bound_file(binding, label):
    path = Path(binding["path"])
    if not path.is_file() or sha256(path) != binding["sha256"]:
        raise ValueError(f"{label} changed or is missing: {path}")
    return path


def exact(value):
    return Fraction(str(value))


def average(values):
    values = list(values)
    return sum(values, Fraction()) / len(values) if values else None


def holm(pvalues):
    """Exact Holm step-down, including the stopping rule and monotone adjusted p."""
    out, maximum, stopped = {}, Fraction(), False
    ordered = sorted(pvalues, key=lambda name: (pvalues[name], name))
    for i, name in enumerate(ordered):
        p = pvalues[name]
        maximum = max(maximum, min(Fraction(1), (len(ordered) - i) * p))
        stopped = stopped or maximum > Fraction(1, 20)
        out[name] = {"passed": not stopped, "adjusted": float(maximum),
                     "adjusted_exact": str(maximum), "p_one_sided_exact": str(p)}
    return out


def validate_schedule(family, schedule):
    stage, tasks = schedule["stage"], schedule["tasks"]
    if stage not in ("s6", "s7") or schedule.get("schema") != "seed-select-schedule-v1":
        raise ValueError("expected an S6/S7 seed-select-schedule-v1")
    if schedule["family_identity"] != family["identity"] or not tasks or len(tasks) != len(set(tasks)):
        raise ValueError("schedule family identity or unique task membership is invalid")
    side = "search" if stage == "s6" else "held-out"
    if any(family.get("sides", {}).get(t) != side for t in tasks):
        raise ValueError(f"schedule task membership must be {side}")
    validate_arms(schedule)
    bound_file(schedule["price_table"], "price table")
    return program_artifacts(schedule)


def validate_arms(schedule):
    stage, trials = schedule["stage"], schedule["trials"]
    arms = CANDIDATES if stage == "s6" else (*BASELINES, *schedule.get("finalists", []))
    if len(arms) != len(set(arms)) or set(trials) != set(arms):
        raise ValueError("schedule arms differ from the frozen study arms")
    if stage == "s7" and (not 1 <= len(schedule.get("finalists", [])) <= 3
                         or set(schedule["finalists"]) - set(CANDIDATES[2:])):
        raise ValueError("confirmation requires one to three non-baseline finalists")
    expected = min(4, max(2, math.ceil(22 / len(schedule["tasks"])))) if stage == "s6" else 4
    if any(type(n) is not int or n != (1 if arm == "direct_sonnet" else expected) for arm, n in trials.items()):
        raise ValueError("trial counts differ from the frozen equal paired allocation")


def program_artifacts(schedule):
    artifacts = {}
    for arm in schedule["trials"]:
        spec = schedule["programs"][arm]
        path = bound_file(spec, f"program {arm}")
        if not spec.get("dimensions"):
            raise ValueError(f"program {arm} lacks search dimensions")
        artifacts[arm] = {"path": str(path), "sha256": spec["sha256"],
                          "lines": len(path.read_bytes().splitlines()), "dimensions": spec["dimensions"]}
    return artifacts


def indexed(entries, event):
    out = {}
    for row in entries:
        if row.get("event") == event:
            cell = row["cell"]
            if cell in out:
                raise ValueError(f"duplicate {event}: {cell}")
            out[cell] = row
    return out


def schedule_frozen(entries, schedule, digest):
    identities = [(i, r) for i, r in enumerate(entries) if r.get("event") == "seed_identity"
                  and r.get("stage") == schedule["stage"]]
    if len(identities) != 1:
        return False
    i, receipt = identities[0]
    first = next((j for j, r in enumerate(entries) if r.get("event") == "start"
                  and r.get("cell", "").startswith(schedule["stage"] + "/")), len(entries))
    return bool(digest and receipt.get("schedule") == digest and receipt.get("family") == schedule["family_identity"]
                and receipt.get("runtime") and i < first)


def rating_patch_matches(row, rated):
    if not row.get("final_patch") or not rated.get("record_path"):
        return False
    patch = Path(row["final_patch"]).resolve()
    records = Path(rated["record_path"]).resolve()
    if row.get("records") and Path(row["records"]).resolve() != records:
        return False
    return patch.is_relative_to(records) and patch.is_file() and sha256(patch) == rated.get("patch")


def score(row, name, measure, ratings):
    if row.get("outcome") == "failed":
        return Fraction(0), None
    if row.get("outcome") != "completed":
        return None, "outcome unavailable"
    if measure == "fallback: hidden tests":
        return (Fraction(int(row["passed"])), None) if type(row.get("passed")) is bool else (None, "hidden unavailable")
    rated = ratings.get(name)
    if not rated or rated.get("status") != "rated" or rated.get("score") is None:
        return None, "canonical judge rating unavailable"
    if not rating_patch_matches(row, rated):
        return None, "canonical judge rating patch differs from settled attempt"
    value = exact(rated["score"])
    if not 0 <= value <= 8:
        raise ValueError(f"out of range score: {name}")
    return value, None


def cell_reason(name, row, started):
    if row is None:
        return "in flight" if name in started else "not run"
    if name not in started:
        return "settlement without reservation"
    if row.get("status") not in run.TERMINAL:
        return row.get("status", "status unavailable")
    if row["status"] != "observed":
        return f"{row['status']}: {row.get('why') or 'void'}"
    if row.get("usd") is None or (row.get("usd_missing") and row.get("outcome") == "completed"):
        return "deployed cost incomplete"
    return None


def validate_accounting(name, arm, row, started):
    if name in started and started[name].get("calls") != run.CALLS[arm]:
        raise ValueError(f"{name}: reservation differs from program model table")
    if row and row.get("usd") is not None and exact(row["usd"]) < 0:
        raise ValueError(f"{name}: negative deployed cost")


def task_blocks(schedule, entries, measure, ratings, qualified):
    started, settled = indexed(entries, "start"), run.observed_settlements(entries)
    # Reject duplicate settlements rather than silently retaining the last retry.
    indexed(entries, "settle")
    good, dropped, pending, expected = {}, {}, [], []
    for task in schedule["tasks"]:
        block, problems = {}, []
        for arm, n in schedule["trials"].items():
            block[arm] = []
            for trial in range(n):
                name = f"{schedule['stage']}/{task}/{arm}/{trial}"
                expected.append(name)
                row = settled.get(name)
                reason = cell_reason(name, row, started)
                if row is None or row.get("status") not in run.TERMINAL:
                    pending.append(name)
                validate_accounting(name, arm, row, started)
                if reason is None:
                    value, reason = score(row, name, measure, ratings) if qualified else (None, None)
                    block[arm].append(row | {"quality": value})
                if reason:
                    problems.append({"cell": name, "reason": reason})
        if problems:
            dropped[task] = problems
        else:
            good[task] = block
    extra = unscheduled_cells(started, settled, expected, schedule["stage"])
    if extra:
        raise ValueError(f"unscheduled cells: {sorted(extra)}")
    return good, {"scheduled_tasks": len(schedule["tasks"]), "complete_tasks": len(good),
                  "dropped": dropped, "pending_cells": pending}


def unscheduled_cells(started, settled, expected, stage):
    return [name for name in set(started) | set(settled) if name.startswith(stage + "/") and name not in expected]


def cost_sum(rows, key="usd"):
    return float(sum(exact(r.get(key) or 0) for r in rows))


def spend(entries, stage):
    settled, started = indexed(entries, "settle"), indexed(entries, "start")
    own = [r for name, r in settled.items() if name.startswith(stage + "/")]
    other = [r for name, r in settled.items() if not name.startswith(stage + "/")]
    return {"stage_incurred_usd": cost_sum(own),
            "other_evaluation_usd": cost_sum(other),
            "stage_metered_usd": cost_sum([r | {"metered": r.get("usd_metered", r.get("usd"))} for r in own], "metered"),
            "in_flight_reserved_usd": cost_sum([r for name, r in started.items() if name not in settled], "usd_reserved"),
            "unpriced_settlements": [name for name, r in settled.items() if r.get("usd") is None]}


def totals(runs):
    return {"calls": sum(r.get("calls") or 0 for r in runs),
            "tokens": sum(r["tokens"] for r in runs) if all(r.get("tokens") is not None for r in runs) else None,
            "wall_sec": sum(r.get("wall_sec") or 0 for r in runs)}


def arm_summary(blocks, arm, qualified):
    tasks = {t: average(r["quality"] for r in block[arm]) if qualified else None for t, block in blocks.items()}
    runs = [row for block in blocks.values() for row in block[arm]]
    n = len(runs)
    return {"tasks": tasks, "quality": average(tasks.values()) if n and qualified else None,
            "cost": average(exact(r["usd"]) for r in runs),
            "completion": Fraction(sum(r.get("outcome") == "completed" for r in runs), n) if n else None,
            "runs": n, **totals(runs)}


def summarize(blocks, arms, qualified):
    return {arm: arm_summary(blocks, arm, qualified) for arm in arms}


def search_result(arms, ready):
    if arms["direct_haiku"]["quality"] is None:
        return {"ranking": [], "finalists": [], "finalist_fallback": False}
    ranked = sorted(CANDIDATES[2:], key=lambda a: (-arms[a]["quality"], arms[a]["cost"], a))
    complete = [a for a in ranked if arms[a]["completion"] >= Fraction(95, 100)]
    eligible = [a for a in complete if arms[a]["quality"] > arms["direct_haiku"]["quality"]]
    finalists = (eligible[:3] or (complete or ranked)[:1]) if ready else []
    fallback = bool(finalists and not eligible)
    return {"ranking": ranked, "finalists": finalists, "finalist_fallback": fallback,
            "fallback_reason": {"reason": "no completion-qualified structure exceeds direct_haiku",
                                "selected_completion": arms[finalists[0]]["completion"]} if fallback else None}


def contrast(arm, baseline):
    ds = [arm["tasks"][t] - baseline["tasks"][t] for t in arm["tasks"]]
    return {"difference": average(ds), "interval90": list(bootstrap(ds)),
            "p_one_sided_exact": str(sign_flip_p(ds)[1])}


def strict_dominates(a, b, tau_q):
    """Driver dominance at exact recorded decimal costs; equality at a margin is not strict.

    The driver's float-only tolerance validator cannot accept these exact Fractions.
    """
    q_a, q_b, c_a, c_b = a["quality"], b["quality"], a["cost"], b["cost"]
    return (q_a >= q_b - tau_q and c_a <= c_b * Fraction(11, 10)
            and (q_a > q_b + tau_q or c_a < c_b * Fraction(9, 10)))


def finalist_contrasts(arms, finalists, qualified):
    if not qualified or not any(arms[a]["runs"] for a in finalists):
        return {}
    return {a: {b: contrast(arms[a], arms[b]) for b in BASELINES} for a in finalists}


def dominators(arms, tau_q):
    return {a: [b for b in arms if b != a and arms[a]["quality"] is not None
                and strict_dominates(arms[b], arms[a], tau_q)] for a in arms}


def selection_rules(arms, finalists, artifacts, tests, dominated):
    return {a: {"holm": tests.get(a, {}).get("passed", False),
                "completion": arms[a]["completion"] is not None and arms[a]["completion"] >= Fraction(95, 100),
                "undominated": not dominated[a], "under_50_lines": artifacts[a]["lines"] < 50} for a in finalists}


def handoff(order, arms, dominated, qualified, selected):
    if qualified and not selected and any(r["runs"] for r in arms.values()):
        return next((a for a in order if not dominated[a]), None)
    return None


def confirmation_result(arms, schedule, artifacts, ready, qualified):
    finalists = schedule["finalists"]
    contrasts = finalist_contrasts(arms, finalists, qualified)
    tests = holm({a: Fraction(contrasts[a]["direct_haiku"]["p_one_sided_exact"]) for a in contrasts})
    tau_q = Fraction(1, 20) if schedule.get("measure") == "fallback: hidden tests" else Fraction(1, 2)
    dominated = dominators(arms, tau_q)
    rules = selection_rules(arms, finalists, artifacts, tests, dominated)
    order = sorted(arms, key=lambda a: (-(arms[a]["quality"] or 0), arms[a]["cost"] or 0, a))
    selected = [a for a in order if a in rules and ready and all(rules[a].values())]
    return {"contrasts": contrasts, "holm": tests, "dominated_by": dominated, "rules": rules, "seeds": selected,
            "primary_seed": selected[0] if selected else None,
            "unconfirmed": handoff(order, arms, dominated, qualified, selected),
            "verdict": "seed selected" if selected else "no seed confirmed at this size" if ready else "descriptive prefix",
            "power_note": "At 80% power a 15-point hidden-pass effect needs about 40 band tasks; "
                          "the frozen plan reports 25-point power about 0.8 at 18 tasks. Judge-score power differs."}


def plain(value):
    if isinstance(value, Fraction):
        return float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def source_mode(entries, stage):
    identities = [r for r in entries if r.get("event") == "seed_identity" and r.get("stage") == stage]
    return identities[0].get("mode", "unrecorded") if len(identities) == 1 else "unrecorded"


def analyze(family, schedule, entries, *, measure, qualified=False, ratings=None, schedule_sha256=None):
    """Pure readout core; only the CLI's canonical gate/ratings loader supplies qualification."""
    if measure not in MEASURES:
        raise ValueError("unknown primary measure")
    artifacts = validate_schedule(family, schedule)
    frozen = schedule_frozen(entries, schedule, schedule_sha256)
    blocks, coverage = task_blocks(schedule, entries, measure, ratings or {}, qualified)
    arms = summarize(blocks, schedule["trials"], qualified)
    mode = source_mode(entries, schedule["stage"])
    ready = qualified and frozen and mode in ("live", "rehearsal") and not coverage["dropped"] and bool(blocks)
    out = {"schema": "seed-select-readout-v1", "stage": schedule["stage"], "family_identity": family["identity"],
           "measure": measure, "qualified": qualified, "mode": mode, "authoritative": ready and mode == "live", "schedule_sha256": schedule_sha256,
           "schedule_frozen": frozen, "decision_ready": ready, "coverage": coverage, "complete_tasks": len(blocks),
           "arms": arms, "artifacts": artifacts, "spend": spend(entries, schedule["stage"])}
    if schedule["stage"] == "s6":
        out.update(search_result(arms, ready))
    else:
        out.update(confirmation_result(arms, schedule | {"measure": measure}, artifacts, ready, qualified))
    return plain(out)


def require_band_membership(family, schedule, gate, entries):
    """The schedule includes every retained task on its side; the manifest cannot choose a subset."""
    side = "search" if schedule["stage"] == "s6" else "held-out"
    expected = {t for t in gate["in_band"] if family["sides"].get(t) == side}
    if set(schedule["tasks"]) != expected:
        raise ValueError("schedule differs from all frozen retained tasks on its side")
    if schedule.get("allocation", "equal_paired") != "equal_paired":
        raise ValueError("this readout supports frozen equal_paired allocation; adaptive schedules need their own receipt")


def ratings_by_cell(found, selected_judge):
    out = {}
    for row in found["records"]:
        name = row.get("run")
        if not name or row.get("role") not in ("candidate", "run"):
            continue
        if name in out:
            raise ValueError(f"duplicate canonical rating: {name}")
        pieces = name.split("/")
        if len(pieces) != 4 or pieces[1:3] != [row["task"], row["arm"]]:
            raise ValueError(f"canonical rating has a different task or arm: {name}")
        if row.get("unbound") or not row.get("judged", {}).get(selected_judge):
            continue
        out[name] = row | {"score": row.get("scores", {}).get(selected_judge)}
    return out


def require_family(path):
    family = load(path)
    if family.get("identity") != run.family_identity(family):
        raise ValueError("frozen family identity changed")
    return family


def validate_second_family(family, extra):
    if (extra.get("schema") != "seed-select-second-family-v1"
            or extra.get("parent_family_identity") != family["identity"]
            or extra.get("frozen_at", 0) < run.FREEZE_AT + 7 * 86400):
        raise ValueError("second freeze must bind the parent family at the second inventory cutoff")
    if set(extra["tasks"]) & set(family["tasks"]):
        raise ValueError("second freeze overlaps the first freeze")
    for task in extra["tasks"]:
        if extra.get("sides", {}).get(task) != "held-out":
            raise ValueError("second-freeze task membership must be held-out")
        if run.oracle_entry(task)["sha256"] != extra["packages"].get(task):
            raise ValueError(f"{task}: second-freeze oracle package changed")


def second_screen_rows(entries):
    # S7a uses the same screen rule; its single Luna and two Haiku cells are mapped to S2/S4 names.
    translated = []
    for row in entries:
        name = row.get("cell", "")
        if name.startswith("s7a/"):
            stage = "s2" if name.split("/")[2] == "direct_luna" else "s4"
            translated.append(row | {"cell": stage + "/" + name[4:]})
    return translated


def stage_identities(entries, stage):
    return [r for r in entries if r.get("event") == "seed_identity" and r.get("stage") == stage]


def require_s7a_identity(entries, family, extra):
    identities = stage_identities(entries, "s7a")
    confirmation = stage_identities(entries, "s7")
    if len(identities) != 1 or len(confirmation) != 1:
        raise ValueError("S7a screen requires unique source and confirmation identities")
    target = confirmation[0]
    if target.get("mode") not in ("live", "rehearsal") or not target.get("runtime"):
        raise ValueError("S7a confirmation source mode/runtime unavailable")
    require_s7a_source_identity(entries, family, extra, mode=target["mode"], runtime=target["runtime"])


def require_s7a_source_identity(entries, family, extra, *, mode, runtime=None):
    """Validate the pre-confirmation S7a identity without requiring a later S7 pin."""
    identities = stage_identities(entries, "s7a")
    if len(identities) != 1:
        raise ValueError("S7a screen requires one source identity")
    source = identities[0]
    if (mode not in ("live", "rehearsal") or source.get("family") != family["identity"]
            or source.get("second_family") != extra["identity"] or source.get("mode") != mode
            or not source.get("runtime") or (runtime is not None and source.get("runtime") != runtime)):
        raise ValueError("S7a source family/mode/runtime binding differs from confirmation")
    require_s7a_order(entries, source)
    return source


def require_s7a_order(entries, source):
    start = next((r for r in entries if r.get("event") == "start" and r.get("cell", "").startswith("s7a/")), None)
    if start and entries.index(source) >= entries.index(start):
        raise ValueError("S7a source identity must precede screen starts")


def require_screen_slots(entries, tasks):
    starts, settlements = indexed(entries, "start"), indexed(entries, "settle")
    required = {f"s7a/{task}/{arm}/{trial}" for task in tasks for arm, trial in
                (("direct_luna", 0), ("direct_haiku", 0), ("direct_haiku", 1))}
    optional = {f"s7a/{task}/direct_sonnet/0" for task in tasks}
    actual = {name for name in set(starts) | set(settlements) if name.startswith("s7a/")}
    if actual - required - optional or required - actual or actual - set(starts) or actual - set(settlements):
        raise ValueError("S7a screen slots differ from the frozen second inventory")
    for name in actual:
        validate_accounting(name, name.split("/")[2], settlements[name], starts)


def require_sonnet_slots(entries, screened):
    required = {f"s7a/{task}/direct_sonnet/0" for task, row in screened.items() if row["runs"] == [False, False, False]}
    actual = {row["cell"] for row in entries if row.get("event") == "start"
              and row.get("cell", "").startswith("s7a/") and "/direct_sonnet/" in row["cell"]}
    if actual != required:
        raise ValueError("S7a Sonnet starts differ from the all-fail screen rule")


def verified_second_screen(family, extra, entries, schedule):
    require_screen_slots(entries, extra["tasks"])
    if extra["tasks"]:
        require_s7a_identity(entries, family, extra)
    checked = verify_records(entries, schedule | {"stage": "s7a"})
    screened = run.screen(second_screen_rows(checked), extra["tasks"])
    require_sonnet_slots(entries, screened)
    return screened


def verified_second_screen_before_confirmation(family, extra, entries, schedule, *, source_mode):
    """Verify the complete S7a screen before S7 has a schedule-bound identity."""
    require_screen_slots(entries, extra["tasks"])
    if extra["tasks"]:
        require_s7a_source_identity(entries, family, extra, mode=source_mode)
    checked = verify_records(entries, schedule | {"stage": "s7a"})
    screened = run.screen(second_screen_rows(checked), extra["tasks"])
    require_sonnet_slots(entries, screened)
    return screened


def second_freeze(family, schedule, entries, gate):
    if schedule["stage"] == "s7" and "second_family" not in schedule:
        raise ValueError("confirmation requires a dated second freeze, even if empty")
    if "second_family" not in schedule:
        return family, gate
    if schedule["stage"] != "s7":
        raise ValueError("second-freeze tasks can enter held-out confirmation only")
    extra = require_family(bound_file(schedule["second_family"], "second family"))
    validate_second_family(family, extra)
    screened = verified_second_screen(family, extra, entries, schedule)
    if any(not row["screen_terminal"] for row in screened.values()):
        raise ValueError("second freeze requires the complete S7a screen")
    added = [t for t, row in screened.items() if row["band"].startswith("in band")]
    merged = family | {"tasks": family["tasks"] + extra["tasks"],
                       "sides": family["sides"] | {t: "held-out" for t in extra["tasks"]}}
    return merged, gate | {"in_band": gate["in_band"] + added}


def require_search_mode(source, entries, gate):
    mode = source_mode(entries, "s7")
    if source.get("mode") != mode or mode not in ("live", "rehearsal"):
        raise ValueError("search and confirmation mode provenance differs")
    if source.get("measure") != gate["primary"]:
        raise ValueError("search and confirmation primary measures differ")


def require_search(schedule, family, entries, gate):
    if schedule["stage"] != "s7":
        return
    source = load(bound_file(schedule["search_readout"], "frozen search readout"))
    require_search_mode(source, entries, gate)
    if (source.get("stage") != "s6" or source.get("family_identity") != family["identity"]
            or not source.get("decision_ready") or source.get("finalists") != schedule["finalists"]):
        raise ValueError("confirmation finalists differ from the completed frozen search")
    checked = replay_search(source, schedule, gate)
    require_search_mode(checked, entries, gate)
    if checked["family_identity"] != family["identity"]:
        raise ValueError("recomputed search belongs to another family")
    for arm in ("direct_haiku", "direct_luna", *schedule["finalists"]):
        if checked["artifacts"][arm]["sha256"] != schedule["programs"][arm]["sha256"]:
            raise ValueError(f"program {arm} changed after search")


def replay_search(source, schedule, gate):
    """Replay the frozen S6 ledger prefix, rather than trusting a self-declared finalist list."""
    sources = source["sources"]
    if sources["gate"]["sha256"] != schedule["gate_sha256"]:
        raise ValueError("search and confirmation qualification gates differ")
    ledger_source = sources["ledger"]
    prefix = Path(ledger_source["path"]).read_bytes()[:ledger_source["bytes"]]
    if hashlib.sha256(prefix).hexdigest() != ledger_source["sha256"]:
        raise ValueError("frozen search ledger prefix changed")
    qualification_prefix = prefix[:gate["ledger_prefix_bytes"]]
    if hashlib.sha256(qualification_prefix).hexdigest() != gate["ledger_sha256"]:
        raise ValueError("search ledger does not extend the qualified calibration prefix")
    entries = [json.loads(line) for line in prefix.splitlines()]
    family_path = bound_file(sources["family"], "search family")
    schedule_path = bound_file(sources["schedule"], "search schedule")
    search_schedule = load(schedule_path)
    rated = {}
    if gate["primary"] == "judge":
        from experiments.seed_select import judge
        ratings_path = bound_file(sources["ratings"], "search ratings")
        rated = ratings_by_cell(judge.load_ratings(ratings_path), gate["selected_judge"])
    search_family = require_family(family_path)
    require_band_membership(search_family, search_schedule, gate, entries)
    checked = analyze(search_family, search_schedule, verify_records(entries, search_schedule),
                      measure=gate["primary"], qualified=gate["qualified"], ratings=rated,
                      schedule_sha256=sha256(schedule_path))
    if not checked["decision_ready"] or checked["finalists"] != source["finalists"]:
        raise ValueError("frozen search result does not reproduce from its ledger prefix")
    return checked


def record_owners(entries):
    owners = {}
    for row in entries:
        if row.get("event") != "prepared" or not row.get("records"):
            continue
        records = str(Path(row["records"]).resolve())
        if records in owners and owners[records] != row["cell"]:
            raise ValueError(f"records directory reused across cells: {records}")
        owners[records] = row["cell"]
    return owners


def prepared_binding(entries, row, prepared, starts, owners):
    name = row["cell"]
    records = Path(row["records"]).resolve()
    preparation, start = prepared.get(name), starts.get(name)
    if not preparation or not start or Path(preparation["records"]).resolve() != records:
        raise ValueError(f"{name}: records binding differs from its start/prepared chain")
    positions = {id(entry): i for i, entry in enumerate(entries)}
    if not positions[id(start)] < positions[id(preparation)] < positions[id(row)]:
        raise ValueError(f"{name}: start/prepared/settlement binding is out of order")
    if owners.get(str(records)) != name:
        raise ValueError(f"{name}: collected records binding is not unique")
    return records


def unit_binding(name, records, unit, identity):
    _, task, arm, _ = name.split("/")
    if (unit.get("arm") != arm or Path(unit.get("task", "")).name != task
            or unit.get("runtime_commit") != identity.get("runtime")
            or not identity.get("runtime") or Path(unit.get("records", "")).resolve() != records):
        raise ValueError(f"{name}: record task/arm/runtime/directory binding differs")


def patch_binding(name, records, unit, facts):
    patch_name = facts.get("final_patch")
    recorded = unit.get("patches", {}).get("final")
    if not patch_name and not recorded:
        return {}
    if not patch_name or not recorded:
        raise ValueError(f"{name}: collected final patch binding is missing")
    patch = Path(patch_name).resolve()
    if (not patch.is_relative_to(records) or not patch.is_file()
            or (records / recorded).resolve() != patch):
        raise ValueError(f"{name}: collected final patch binding differs")
    return {"final_patch": str(patch), "final_patch_sha256": sha256(patch)}


def verify_settlement(row, records, identity, table):
    name, arm = row["cell"], row["cell"].split("/")[2]
    unit, facts = load(records / "record.json"), load(records / "seed-select.json")
    unit_binding(name, records, unit, identity)
    for key in run.SUMMARY_KEYS:
        if facts.get(key) != row.get(key):
            raise ValueError(f"{name}: settlement differs from collected {key}")
    cost = run.units.priced(records, table, max(run.PER_CALL_USD[m] for m in run.CALLS[arm]), run.L)
    expected = run.worst_usd(arm) if row["status"] == "cut" else cost["usd"]
    if exact(row["usd"]) != exact(expected):
        raise ValueError(f"{name}: settlement differs from model-aware stream cost")
    return row | patch_binding(name, records, unit, facts)


def verify_records(entries, schedule):
    """Bind unique start/prepared/settled attempts and reprice their streams offline."""
    table = load(bound_file(schedule["price_table"], "price table"))
    starts, prepared, owners = indexed(entries, "start"), indexed(entries, "prepared"), record_owners(entries)
    identities = {r["stage"]: r for r in entries if r.get("event") == "seed_identity"}
    found = []
    for row in entries:
        if row.get("event") != "settle" or not row.get("cell", "").startswith(schedule["stage"] + "/"):
            found.append(row)
            continue
        records = Path(row.get("records") or "/nonexistent-seed-select-record").resolve()
        if not (records / "seed-select.json").is_file() or not (records / "record.json").is_file():
            found.append(row | {"status": "scan pending" if row.get("status") == "observed" else row.get("status"),
                                "why": "collected run provenance unavailable"})
            continue
        records = prepared_binding(entries, row, prepared, starts, owners)
        found.append(verify_settlement(row, records, identities.get(schedule["stage"], {}), table))
    return found


def contrast_markdown(found):
    if "contrasts" not in found:
        return []
    lines = ["", "| finalist | baseline | difference | 90% task interval | one-sided exact p |",
             "| --- | --- | --- | --- | --- |"]
    for arm, contrasts in found["contrasts"].items():
        for baseline, row in contrasts.items():
            lines.append(f"| {arm} | {baseline} | {row['difference']} | {row['interval90']} | "
                         f"{row['p_one_sided_exact']} |")
    lines += ["", "Holm tests: " + json.dumps(found["holm"], sort_keys=True),
              "Selection rules: " + json.dumps(found["rules"], sort_keys=True),
              "", found["power_note"]]
    return lines


def markdown(found):
    lines = [f"# Seed selection {found['stage']} ({found['mode']})", "",
             f"Measure: {found['measure'] if found['qualified'] else 'unqualified; measure-free only'}. "
             f"Complete task blocks: {found['complete_tasks']}/{found['coverage']['scheduled_tasks']}. "
             f"Decision ready: {found['decision_ready']}.", "",
             "| arm | quality | USD/run | completion | runs |", "| --- | --- | --- | --- | --- |"]
    for arm, row in found["arms"].items():
        lines.append(f"| {arm} | {row['quality']} | {row['cost']} | {row['completion']} | {row['runs']} |")
    lines += ["", f"Finalists: {found.get('finalists', [])}. Seeds: {found.get('seeds', [])}.",
              f"All stage incurred spend: USD {found['spend']['stage_incurred_usd']}. "
              f"Other evaluation: USD {found['spend']['other_evaluation_usd']}.", "",
              "Dropped tasks: " + json.dumps(found["coverage"]["dropped"], sort_keys=True), ""]
    lines += contrast_markdown(found)
    lines += ["", "Program artifacts: " + json.dumps(found["artifacts"], sort_keys=True), ""]
    return "\n".join(lines)


def add_evaluation_spend(found, gate, ratings, ratings_digest):
    """Candidate-stage and judge evaluation spend stay separate from deployed arm costs."""
    usage = [gate.get("judge_usage", {})] if gate else []
    if ratings and (not gate or ratings_digest != gate.get("ratings_sha256")):
        usage.append(ratings.get("judge_usage", {}))
    judged_usd = exact(cost_sum(usage))
    spend_row = found["spend"]
    candidates = exact(spend_row["other_evaluation_usd"])
    if found.get("stage") != "s7":
        candidates += exact(spend_row["stage_incurred_usd"])
    spend_row.update(judge_usd=float(judged_usd), judge_calls=sum(row.get("calls") or 0 for row in usage),
                     judge_tokens=sum(row.get("tokens") or 0 for row in usage),
                     judge_usage_complete=all(row.get("complete") is True for row in usage),
                     evaluation_total_usd=float(candidates + judged_usd))


def readout(family_path, schedule_path, ledger_path, gate_path=None, ratings_path=None):
    family, schedule = require_family(family_path), load(schedule_path)
    entries = run.rows(Path(ledger_path))
    qualified, measure, rated, gate, rating_receipt = False, "fallback: hidden tests", {}, None, None
    if gate_path:
        from experiments.seed_select import judge
        if sha256(gate_path) != schedule.get("gate_sha256"):
            raise ValueError("schedule does not bind this qualification gate")
        gate = judge.load_gate(gate_path, family_path=family_path, ledger_path=ledger_path)
        qualified = gate["qualified"]
        measure = gate["primary"] if qualified else "fallback: hidden tests"
        if qualified:
            family, gate = second_freeze(family, schedule, entries, gate)
            require_band_membership(family, schedule, gate, entries)
            require_search(schedule, family, entries, gate)
            entries = verify_records(entries, schedule)
        if measure == "judge":
            if not ratings_path:
                raise ValueError("judge measure requires canonical ratings")
            rating_receipt = judge.load_ratings(ratings_path)
            rated = ratings_by_cell(rating_receipt, gate["selected_judge"])
    found = analyze(family, schedule, entries, measure=measure, qualified=qualified,
                    ratings=rated, schedule_sha256=sha256(schedule_path))
    if gate and found["mode"] != gate.get("source_mode"):
        raise ValueError("stage and qualification gate modes differ")
    add_evaluation_spend(found, gate, rating_receipt, sha256(ratings_path) if ratings_path else None)
    found["sources"] = {"family": {"path": str(family_path), "sha256": sha256(family_path)},
                        "schedule": {"path": str(schedule_path), "sha256": sha256(schedule_path)},
                        "ledger": {"path": str(ledger_path), "sha256": sha256(ledger_path),
                                   "bytes": Path(ledger_path).stat().st_size},
                        "gate": {"path": str(gate_path), "sha256": sha256(gate_path)} if gate_path else None,
                        "ratings": {"path": str(ratings_path), "sha256": sha256(ratings_path)} if ratings_path else None}
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("family", "schedule", "ledger", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--gate", type=Path)
    parser.add_argument("--ratings", type=Path)
    args = parser.parse_args(argv)
    try:
        found = readout(args.family, args.schedule, args.ledger, args.gate, args.ratings)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(found, indent=2, sort_keys=True) + "\n")
    args.out.with_suffix(".md").write_text(markdown(found))
    print(markdown(found))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
