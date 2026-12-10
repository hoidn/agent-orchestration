"""Build offline seed-selection S6/S7 schedules from frozen receipts.

This module writes a draft schedule only. It does not authorize a stage or run a
provider. The canonical gate, family, allocation report, readout and ledger are
bound into the output so a later dispatch can decide whether to use it. S6
assembly currently supports equal paired allocation only; an adaptive S5 choice
is refused until there is a rule-specific assembler.
"""

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from experiments.seed_select import judge, run, selection_readout
from orchestrator.workflow_lisp.reader import read_sexpr_file
from orchestrator.workflow_lisp.sexpr import IntAtom, KeywordAtom, ListExpr, StringAtom, SymbolAtom


SCHEMA = "seed-select-schedule-v1"
PROGRAMS = Path(__file__).resolve().parent / "programs"
PRICE_TABLE = Path(__file__).resolve().parents[2] / "orchestrator" / "providers" / "price_table.json"
MODEL_ORDER = (run.H, run.L, run.S)
ROLE_NAMES = {
    "implement": "implementer",
    "repair-prompt": "repairer",
    "review-prompt": "reviewer",
    "plan-prompt": "planner",
    "select-prompt": "selector",
    "tests-prompt": "test_designer",
}
JUDGE_BATCH_SIZE = judge.MAX_CANDIDATES
ALLOWED_MODELS = (run.H, run.L, run.S)
ALLOWED_EFFORTS = ("low", "medium", "high")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def binding(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f"missing input file: {path}")
    return {"path": str(path), "sha256": sha256(path)}


def read_json(path, label):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read {label}: {error}") from error


def _mode(gate):
    mode = gate.get("source_mode", "unrecorded")
    if mode not in ("live", "rehearsal", "unrecorded"):
        raise ValueError(f"unsupported calibration source mode: {mode!r}")
    return mode


def _canonical_inputs(family_path, gate_path, ledger_path):
    family_path, gate_path, ledger_path = map(Path, (family_path, gate_path, ledger_path))
    family = selection_readout.require_family(family_path)
    gate = judge.load_gate(gate_path, family_path=family_path, ledger_path=ledger_path)
    if gate.get("family_identity") != family.get("identity"):
        raise ValueError("canonical calibration gate belongs to another family")
    entries = run.rows(ledger_path)
    return family, gate, entries, {
        "family": binding(family_path),
        "gate": binding(gate_path),
        "ledger": binding(ledger_path),
    }


def _symbol(node):
    return node.value if isinstance(node, SymbolAtom) else None


def _forms(node):
    if isinstance(node, ListExpr):
        yield node
        for child in node.items:
            yield from _forms(child)


def _field(form, name):
    for index, item in enumerate(form.items[:-1]):
        if isinstance(item, KeywordAtom) and item.value == name:
            return form.items[index + 1]
    return None


def _prompt_texts(forms, program):
    prompts = {}
    for form in forms:
        if _symbol(form.items[0]) != "defprompt" or len(form.items) < 2:
            continue
        name = _symbol(form.items[1])
        body = next((item.value for item in form.items if isinstance(item, StringAtom)), None)
        if name is None or body is None:
            raise ValueError(f"{program}: malformed defprompt form")
        prompts[name] = body
    return prompts


def _loop_bounds(forms, program):
    loops = []
    for form in forms:
        if _symbol(form.items[0]) != "loop/recur":
            continue
        limit = _field(form, ":max")
        if not isinstance(limit, IntAtom):
            raise ValueError(f"{program}: loop/recur has no integer :max")
        loops.append((form.span.start.offset, form.span.end.offset, limit.value))
    return loops


def _provider_calls(forms, program, prompts, loops):
    calls = []
    by_model = {}
    for form in forms:
        if _symbol(form.items[0]) != "provider-result":
            continue
        prompt_form = _field(form, ":prompt")
        prompt = _symbol(prompt_form.items[0]) if isinstance(prompt_form, ListExpr) and prompt_form.items else None
        model_atom, effort_atom = _field(form, ":model"), _field(form, ":effort")
        if not isinstance(model_atom, StringAtom) or not isinstance(effort_atom, StringAtom):
            raise ValueError(f"{program}: provider-result has no literal model and effort")
        model, effort = model_atom.value, effort_atom.value
        if prompt not in prompts or prompt not in ROLE_NAMES:
            raise ValueError(f"{program}: provider prompt {prompt!r} is not a declared study role")
        multiplier = max((limit for start, end, limit in loops
                          if start < form.span.start.offset < end), default=1)
        calls.append({"prompt": prompt, "role": ROLE_NAMES[prompt], "model": model,
                      "effort": effort, "max_calls": multiplier})
        by_model[model] = by_model.get(model, 0) + multiplier
    if by_model != run.CALLS[program]:
        raise ValueError(f"{program}: parsed provider calls {by_model} differ from the frozen call table {run.CALLS[program]}")
    return calls


def _role_rows(calls):
    roles = []
    for role in dict.fromkeys(call["role"] for call in calls):
        role_calls = [call for call in calls if call["role"] == role]
        grouped = {}
        for call in role_calls:
            key = (call["prompt"], call["model"], call["effort"])
            grouped[key] = grouped.get(key, 0) + call["max_calls"]
        roles.append({"role": role, "calls": [
            {"prompt": prompt, "model": model, "effort": effort, "max_calls": count}
            for (prompt, model, effort), count in grouped.items()
        ], "allowed_models": list(ALLOWED_MODELS), "allowed_efforts": list(ALLOWED_EFFORTS)})
    return roles


def _local_dimensions(forms, loops, program):
    local_steps = [
        _symbol(form.items[1]) for form in forms
        if _symbol(form.items[0]) == "command-result" and len(form.items) > 1
        and _symbol(form.items[1]) is not None
    ]
    branch_count = sum(_symbol(form.items[0]) == "if" for form in forms)
    named_placements = ([{"role": "repairer", "model": run.S, "effort": run.EFFORT}]
                        if program == "check_repair" else [])
    return {
        "structure": {
            "local_steps": local_steps,
            "loop_maxima": [limit for _, _, limit in loops],
            "branch_count": branch_count,
        },
        "placement_options": {"models": list(ALLOWED_MODELS), "efforts": list(ALLOWED_EFFORTS),
                              "named": named_placements},
    }


def program_dimensions(program, path):
    """Describe each frozen provider role and the program's local control structure."""
    forms = list(_forms(read_sexpr_file(Path(path))))
    prompts = _prompt_texts(forms, program)
    loops = _loop_bounds(forms, program)
    calls = _provider_calls(forms, program, prompts, loops)
    prompt_dimensions = {
        name: re.split(r"(?<=[.!?])\s+", text.strip())
        for name, text in prompts.items()
    }
    local = _local_dimensions(forms, loops, program)
    return {
        "roles": _role_rows(calls),
        "prompt_sentences": prompt_dimensions,
        "structure": local["structure"] | {"provider_call_order": calls},
        "placement_options": local["placement_options"],
    }


def _programs(arms, program_root):
    root = Path(program_root).resolve()
    result = {}
    for arm in arms:
        path = root / f"{arm}.orc"
        if not path.is_file():
            raise ValueError(f"missing published program for {arm}: {path}")
        result[arm] = {"path": str(path), "sha256": sha256(path),
                       "dimensions": program_dimensions(arm, path)}
    return result


def _call_accounting(stage, tasks, trials, selected_judge=None):
    arms = list(trials)
    per_cell, by_model = {}, dict.fromkeys(MODEL_ORDER, 0)
    for task in tasks:
        for arm in arms:
            for trial in range(trials[arm]):
                cell = f"{stage}/{task}/{arm}/{trial}"
                calls = dict(run.CALLS[arm])
                per_cell[cell] = {"by_model": calls, "total": sum(calls.values())}
                for model, count in calls.items():
                    by_model[model] += count

    judge_by_task = {}
    if selected_judge:
        for task in tasks:
            run_count = sum(trials.values())
            judge_by_task[task] = math.ceil(run_count / JUDGE_BATCH_SIZE)
    judge_total = sum(judge_by_task.values())
    judge_by_model = {selected_judge: judge_total} if selected_judge else {}
    total_by_model = dict(by_model)
    for model, count in judge_by_model.items():
        total_by_model[model] = total_by_model.get(model, 0) + count
    return {
        "program_cells": per_cell,
        "program_by_model": by_model,
        "program_total": sum(by_model.values()),
        "judge_pool_calls_by_task": judge_by_task,
        "judge_by_model": judge_by_model,
        "judge_total": judge_total,
        "total_by_model": total_by_model,
        "total": sum(total_by_model.values()),
        "judge_pool_size": JUDGE_BATCH_SIZE,
    }


def _base_schedule(stage, family, gate, gate_path, family_path, ledger_path, tasks,
                   trials, arms, program_root, price_table):
    table = Path(price_table).resolve()
    schedule = {
        "schema": SCHEMA,
        "stage": stage,
        "family_identity": family["identity"],
        "tasks": list(tasks),
        "trials": dict(trials),
        "programs": _programs(arms, program_root),
        "price_table": binding(table),
        "gate_sha256": sha256(gate_path),
        "source_mode": _mode(gate),
        "schedule_status": "draft",
        "spend_authorized": False,
        "executable": False,
        "authoritative": False,
        "live_quality_eligible": gate.get("live_quality_eligible") is True,
        "sources": {
            "family": binding(family_path),
            "gate": binding(gate_path),
            "ledger": binding(ledger_path),
        },
    }
    return schedule


def _simulation_report(path, family, gate, search_tasks):
    report_path = Path(path).resolve()
    report = read_json(report_path, "S5 allocation simulator report")
    expected_n = len(search_tasks)
    if (report.get("schema_version") != 1 or report.get("family_identity") != family["identity"]
            or report.get("B_s") != expected_n or set(report.get("search_band", {})) != set(search_tasks)):
        raise ValueError("S5 allocation report is not bound to this frozen family and search band")
    provenance = report.get("input_provenance", {})
    s4 = provenance.get("s4", {})
    modes = provenance.get("modes", {})
    if s4.get("family_identity") != family["identity"] or modes.get("s4") != _mode(gate):
        raise ValueError("S5 allocation report mode/family differs from the canonical calibration gate")
    recommendation = report.get("recommendation")
    if (not isinstance(recommendation, dict) or recommendation.get("stage_approved") is not False
            or recommendation.get("freeze_committed") is not False):
        raise ValueError("S5 allocation report is missing its recommendation-only decision scope")
    return report, binding(report_path)


def _build_search(*, family_path, gate_path, ledger_path, simulation_path, allocation_rule,
                  budget_units, out_path=None, program_root=PROGRAMS, price_table=PRICE_TABLE):
    family, gate, entries, _ = _canonical_inputs(family_path, gate_path, ledger_path)
    search_tasks = [task for task in family["tasks"]
                    if family.get("sides", {}).get(task) == "search" and task in set(gate.get("in_band", []))]
    if not search_tasks:
        raise ValueError("canonical calibration gate has no retained search-side tasks")
    report, report_source = _simulation_report(simulation_path, family, gate, search_tasks)
    chosen = "equal_paired" if allocation_rule == "equal" else allocation_rule
    if chosen != "equal_paired":
        raise ValueError(f"allocation rule {allocation_rule!r} is adaptive; this builder only assembles equal_paired schedules")
    trials_per_arm = min(4, max(2, math.ceil(22 / len(search_tasks))))
    expected_budget = len(run.CANDIDATES) * len(search_tasks) * trials_per_arm
    if type(budget_units) is not int or budget_units != expected_budget:
        raise ValueError(f"coordinator budget {budget_units!r} differs from equal schedule budget {expected_budget}")
    if report.get("trials_per_candidate_task") != trials_per_arm or report.get("fixed_trial_budget") != expected_budget:
        raise ValueError("S5 allocation report's equal budget differs from the frozen family band")

    trials = dict.fromkeys(run.CANDIDATES, trials_per_arm)
    schedule = _base_schedule("s6", family, gate, gate_path, family_path, ledger_path,
                              search_tasks, trials, run.CANDIDATES, program_root, price_table)
    schedule.update({
        "allocation": "equal_paired",
        "allocation_scope": "equal_paired only; adaptive assembly waits for a rule-specific S5 implementation",
        "allocation_decision": {
            "chosen_rule": chosen,
            "budget_units": budget_units,
            "simulator_report": report_source,
            "simulator_recommendation": report["recommendation"],
            "decision_source": "coordinator input; match the existing S6 plan row before dispatch",
        },
        "sources": schedule["sources"] | {"allocation_simulation": report_source},
    })
    schedule["worst_case_calls"] = _call_accounting("s6", search_tasks, trials,
                                                     selected_judge=(gate.get("selected_judge")
                                                                     if gate.get("qualified")
                                                                     and gate.get("primary") == "judge" else None))
    selection_readout.validate_schedule(family, schedule)
    selection_readout.require_band_membership(family, schedule, gate, entries)
    if out_path is not None:
        write_schedule(out_path, schedule)
    return schedule


def _search_source(family, gate, gate_path, source_path):
    source_path = Path(source_path).resolve()
    source = read_json(source_path, "completed S6 readout")
    if (source.get("stage") != "s6" or source.get("family_identity") != family["identity"]
            or source.get("mode") != _mode(gate) or source.get("measure") != gate.get("primary")
            or not source.get("decision_ready") or not source.get("finalists")):
        raise ValueError("S7 requires a completed S6 readout from this family and source mode")
    finalists = source["finalists"]
    if (not 1 <= len(finalists) <= 3 or len(finalists) != len(set(finalists))
            or set(finalists) - set(run.CANDIDATES[2:])):
        raise ValueError("completed S6 readout has invalid structural finalists")
    if source.get("sources", {}).get("gate", {}).get("sha256") != sha256(gate_path):
        raise ValueError("S6 readout uses a different canonical calibration gate")
    return source, finalists, binding(source_path)


def _replay_search(source, schedule, gate, family, mode):
    checked = selection_readout.replay_search(source, schedule, gate)
    if (not checked.get("decision_ready") or checked.get("finalists") != schedule["finalists"]
            or checked.get("mode") != mode or checked.get("family_identity") != family["identity"]
            or checked.get("measure") != gate.get("primary")):
        raise ValueError("S6 readout finalists do not reproduce from its frozen ledger")
    for arm in ("direct_haiku", "direct_luna", *schedule["finalists"]):
        if checked["artifacts"][arm]["sha256"] != schedule["programs"][arm]["sha256"]:
            raise ValueError(f"program {arm} changed after the completed S6 readout")
    return checked


def _confirmation_band(family, gate, extra, entries, schedule, mode):
    screened = selection_readout.verified_second_screen_before_confirmation(
        family, extra, entries, schedule, source_mode=mode)
    if any(not row["screen_terminal"] for row in screened.values()):
        raise ValueError("S7 requires the complete S7a screen")
    added = [task for task, row in screened.items() if row["band"].startswith("in band")]
    merged = family | {"tasks": family["tasks"] + extra["tasks"],
                       "sides": family["sides"] | dict.fromkeys(extra["tasks"], "held-out")}
    held_out_tasks = [task for task in merged["tasks"]
                      if merged["sides"].get(task) == "held-out"
                      and (task in set(gate.get("in_band", [])) or task in set(added))]
    if not held_out_tasks:
        raise ValueError("canonical calibration and S7a screens have no held-out confirmation tasks")
    return merged, held_out_tasks, added


def _build_confirmation(*, family_path, gate_path, ledger_path, second_family_path,
                        search_readout_path, out_path=None, program_root=PROGRAMS,
                        price_table=PRICE_TABLE):
    family, gate, entries, _ = _canonical_inputs(family_path, gate_path, ledger_path)
    extra_path = Path(second_family_path).resolve()
    extra = selection_readout.require_family(extra_path)
    selection_readout.validate_second_family(family, extra)
    mode = _mode(gate)
    source, finalists, source_digest = _search_source(family, gate, gate_path, search_readout_path)

    arms = (*selection_readout.BASELINES, *finalists)
    trials = {arm: (1 if arm == "direct_sonnet" else 4) for arm in arms}
    schedule = _base_schedule("s7", family, gate, gate_path, family_path, ledger_path,
                              [], trials, arms, program_root, price_table)
    schedule.update({
        "finalists": list(finalists),
        "search_readout": source_digest,
        "second_family": binding(extra_path),
        "allocation": "equal_paired",
    })

    _replay_search(source, schedule, gate, family, mode)

    # The S7 identity is created only when the later stage is enabled. Validate the
    # existing S7a source identity and its real settlements without requiring that pin.
    merged, held_out_tasks, added = _confirmation_band(family, gate, extra, entries, schedule, mode)
    schedule["tasks"] = held_out_tasks
    schedule["sources"] = schedule["sources"] | {
        "search_readout": source_digest,
        "second_family": binding(extra_path),
    }
    schedule["worst_case_calls"] = _call_accounting("s7", held_out_tasks, trials,
                                                     selected_judge=gate.get("selected_judge"))
    selection_readout.validate_schedule(merged, schedule)
    confirmation_gate = gate | {"in_band": [task for task in family["tasks"]
                                             if task in gate.get("in_band", [])] + added}
    selection_readout.require_band_membership(merged, schedule, confirmation_gate, entries)
    if out_path is not None:
        write_schedule(out_path, schedule)
    return schedule


def build_schedule(*, stage, family_path, gate_path, ledger_path, out_path=None,
                   simulation_path=None, allocation_rule=None, budget_units=None,
                   second_family_path=None, search_readout_path=None,
                   program_root=PROGRAMS, price_table=PRICE_TABLE):
    """Construct one readout-compatible draft schedule. This function is offline."""
    if stage == "s6":
        if not simulation_path or allocation_rule is None or budget_units is None:
            raise ValueError("S6 requires the S5 simulator report, coordinator rule and budget")
        return _build_search(family_path=family_path, gate_path=gate_path, ledger_path=ledger_path,
                             simulation_path=simulation_path, allocation_rule=allocation_rule,
                             budget_units=budget_units, out_path=out_path,
                             program_root=program_root, price_table=price_table)
    if stage == "s7":
        if not second_family_path or not search_readout_path:
            raise ValueError("S7 requires the second frozen family and completed S6 readout")
        return _build_confirmation(family_path=family_path, gate_path=gate_path,
                                   ledger_path=ledger_path, second_family_path=second_family_path,
                                   search_readout_path=search_readout_path, out_path=out_path,
                                   program_root=program_root, price_table=price_table)
    raise ValueError("stage must be s6 or s7")


def write_schedule(path, schedule):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schedule, indent=2, sort_keys=True) + "\n")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage", required=True, choices=("s6", "s7"))
    parser.add_argument("--family", type=Path, required=True)
    parser.add_argument("--gate", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--program-root", type=Path, default=PROGRAMS)
    parser.add_argument("--price-table", type=Path, default=PRICE_TABLE)
    parser.add_argument("--simulation", type=Path, help="S5 allocation simulator JSON; S6 only")
    parser.add_argument("--allocation-rule", help="coordinator's S6 rule (equal_paired only here)")
    parser.add_argument("--budget-units", type=int, help="coordinator's S6 trial budget")
    parser.add_argument("--second-family", type=Path, help="published second_family.json; S7 only")
    parser.add_argument("--search-readout", type=Path, help="completed S6 readout JSON; S7 only")
    args = parser.parse_args(argv)
    try:
        schedule = build_schedule(
            stage=args.stage, family_path=args.family, gate_path=args.gate,
            ledger_path=args.ledger, out_path=args.out, simulation_path=args.simulation,
            allocation_rule=args.allocation_rule, budget_units=args.budget_units,
            second_family_path=args.second_family, search_readout_path=args.search_readout,
            program_root=args.program_root, price_table=args.price_table,
        )
    except (ValueError, KeyError, OSError, SystemExit) as error:
        parser.error(str(error))
    calls = schedule["worst_case_calls"]
    print(json.dumps({"schedule": str(args.out), "stage": args.stage,
                      "source_mode": schedule["source_mode"], "spend_authorized": False,
                      "tasks": len(schedule["tasks"]), "cells": len(calls["program_cells"]),
                      "worst_case_program_calls": calls["program_total"],
                      "worst_case_judge_calls": calls["judge_total"],
                      "worst_case_total_calls": calls["total"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
