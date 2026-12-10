"""Offline S5 allocation simulator for the frozen seed-selection family.

Inputs are the official FT-1 readout, the settled S4 screen readout, and the
persisted frozen family manifest. The simulator uses only search-side screen
outcomes, never confirmation results. It makes no provider calls and its output
is a recommendation, not an approval or a stage freeze.

Run with an explicit seed, for example:

    python -m experiments.seed_select.allocation_sim \
      --ft1-readout FT1/readout.json --s4-readout S4/readout-s4.json \
      --family experiments/seed_select/family.json --seed 20261210
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping
from pathlib import Path

import numpy as np

from experiments.harness_evolution import allocation as allocation_rules
from experiments.seed_select import run as seed_runner

ARMS = (
    "direct_haiku",
    "direct_luna",
    "plan_implement",
    "check_repair",
    "review_fix",
    "retry",
    "best_of_2",
    "test_first",
)
STRUCTURAL_ARMS = ARMS[2:]
TERMINAL_STATUSES = seed_runner.TERMINAL
EXPECTED_FT1_SELECTED = (
    "12ea8483f0-withheld",
    "c68c574e64-withheld",
    "4618696441-withheld",
    "30b990b4ca-withheld",
    "b18207f951-withheld",
    "47fa3b42f9-withheld",
    "23c53f56f7-withheld",
    "3523bab32e-withheld",
)
TRIALS_PER_CANDIDATE_TASK_TARGET = 22
MIN_TRIALS_PER_CANDIDATE_TASK = 2
MAX_TRIALS_PER_CANDIDATE_TASK = 4
EFFECT_SD = 0.10
FRESH_TASKS = 40
REDUCED_BUDGET_FRACTION = 0.80
CORE_PROFILES = {
    # Plan §5 stress cases mapped to fixed candidates: plan/implement,
    # check/repair, review/fix, retry, best-of-two and test-first (rows 3–8).
    "one_plus20_two_plus10_one_minus5": {
        "plan_implement": 0.20,
        "check_repair": 0.10,
        "review_fix": 0.10,
        "retry": -0.05,
    },
    "one_plus15": {"best_of_2": 0.15},
    "graded_plus20_to_minus5": {
        "plan_implement": 0.20,
        "check_repair": 0.15,
        "review_fix": 0.10,
        "retry": 0.05,
        "best_of_2": 0.0,
        "test_first": -0.05,
    },
}
STOPPING_RULES = {
    "equal": "fixed budget; no early stop; balance each arm on every search task",
    "ttts": "one balanced warmup per arm and search task, then paired top-two Thompson samples; no early stop",
    "elim": "one balanced warmup per arm and search task; protect direct Haiku as a control, eliminate structural arms to three, and spend leftover units equally among survivors until the fixed budget",
}


def _object(value, label):
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _bool_or_none(value, label):
    if value is not None and type(value) is not bool:
        raise ValueError(f"{label} must be true, false, or null")
    return value


def _identity(manifest):
    return seed_runner.family_identity(manifest)


def _frozen_family(manifest):
    manifest = _object(manifest, "frozen family")
    tasks = manifest.get("tasks")
    sides = manifest.get("sides")
    if (
        not isinstance(tasks, list)
        or not tasks
        or any(not isinstance(task, str) or not task for task in tasks)
    ):
        raise ValueError("frozen family tasks must be a nonempty list of task ids")
    if len(tasks) != len(set(tasks)):
        raise ValueError("frozen family task ids must be unique")
    if not isinstance(sides, Mapping) or set(sides) != set(tasks):
        raise ValueError("frozen family split/sides keys must match its tasks exactly")
    packages = manifest.get("packages")
    if not isinstance(packages, Mapping) or set(packages) != set(tasks):
        raise ValueError("frozen family package hashes must match its tasks exactly")
    if any(
        not isinstance(side, str) or side not in ("search", "held-out")
        for side in sides.values()
    ):
        raise ValueError("frozen family sides must be 'search' or 'held-out'")
    calibration = manifest.get("calibration")
    if (
        not isinstance(calibration, list)
        or any(not isinstance(task, str) for task in calibration)
        or len(calibration) != len(set(calibration))
        or not set(calibration).issubset(tasks)
    ):
        raise ValueError(
            "frozen family calibration list must contain unique family task ids"
        )
    if not isinstance(manifest.get("identity"), str) or manifest[
        "identity"
    ] != _identity(manifest):
        raise ValueError(
            "frozen family identity is missing or does not match its contents"
        )
    return tasks, sides, set(calibration)


def _require_family_provenance(readout, family, label):
    if readout.get("family_identity") != family.get("identity"):
        raise ValueError(f"{label} family_identity does not match the frozen family")


def canonical_ft1_reference():
    """Load the pinned FT-1 cohort and provenance recorded in this repository."""
    root = Path(__file__).resolve().parents[2]
    try:
        oracle = json.loads((root / "experiments/ft1/oracle.json").read_text())
        replay = json.loads(
            (root / "experiments/seed_select/ft1_wide_replay.json").read_text()
        )
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot load canonical FT-1 reference: {error}") from error
    selected = oracle.get("selected")
    if (
        selected != list(EXPECTED_FT1_SELECTED)
        or replay.get("scoring_path") != oracle.get("scoring_path")
        or not isinstance(replay.get("ft1_runtime"), str)
        or not isinstance(replay.get("ft1_readout_sha256"), str)
        or len(replay["ft1_readout_sha256"]) != 64
        or not isinstance(replay.get("driver_sha256"), str)
        or len(replay["driver_sha256"]) != 64
        or not isinstance(replay.get("check_sources"), Mapping)
    ):
        raise ValueError("canonical FT-1 cohort or replay provenance is invalid")
    return {
        "selected": selected,
        "readout_sha256": replay["ft1_readout_sha256"],
        "runtime": replay["ft1_runtime"],
        "scoring_path": replay["scoring_path"],
        "driver_sha256": replay["driver_sha256"],
        "check_sources": dict(replay["check_sources"]),
    }


def _ft1_haiku_observations(readout, *, synthetic=False, readout_sha256=None):
    readout = _object(readout, "FT-1 readout")
    selected = _ft1_selected(readout)
    _validate_ft1_provenance(readout, selected, synthetic, readout_sha256)
    cells = readout.get("cells")
    if not isinstance(cells, list):
        raise ValueError("FT-1 readout must contain a cells list")
    found, seen = {}, set()
    for raw_row in cells:
        row = _object(raw_row, "FT-1 cell")
        if row.get("arm") not in ("haiku", "direct_haiku"):
            continue
        task, passed = _ft1_haiku_cell(row, selected, seen)
        if row["status"] == "observed":
            found[task] = passed
    if seen != set(selected):
        missing = sorted(set(selected) - seen)
        raise ValueError(
            "FT-1 readout is not complete for selected cohort; "
            f"missing direct-Haiku cells: {missing}"
        )
    if not found:
        raise ValueError("FT-1 readout has no observed per-task direct-Haiku results")
    return list(found.values())


def _ft1_selected(readout):
    selected = readout.get("selected")
    if (
        not isinstance(selected, list)
        or not selected
        or any(not isinstance(task, str) or not task for task in selected)
        or len(selected) != len(set(selected))
    ):
        raise ValueError("FT-1 selected cohort must be a nonempty unique task list")
    return selected


def _validate_ft1_provenance(readout, selected, synthetic, readout_sha256):
    if synthetic:
        if readout.get("mode") not in ("rehearsal", "synthetic"):
            raise ValueError(
                "synthetic FT-1 input must be explicitly marked rehearsal or synthetic"
            )
    else:
        reference = canonical_ft1_reference()
        if readout_sha256 != reference["readout_sha256"]:
            raise ValueError(
                "real FT-1 readout SHA-256 does not match the canonical replay"
            )
        if selected != reference["selected"]:
            raise ValueError(
                "real FT-1 selected cohort does not match the canonical eight tasks"
            )
        for key, expected in (
            ("runtime", reference["runtime"]),
            ("ft1_runtime", reference["runtime"]),
            ("scoring_path", reference["scoring_path"]),
            ("driver_sha256", reference["driver_sha256"]),
            ("check_sources", reference["check_sources"]),
        ):
            if key in readout and readout[key] != expected:
                raise ValueError(f"real FT-1 {key} does not match canonical replay")


def _ft1_haiku_cell(row, selected, seen):
    task, status = row.get("task"), row.get("status")
    if not isinstance(task, str) or not task or not isinstance(status, str):
        raise ValueError("FT-1 direct-Haiku cells need a task id and status")
    if task not in selected:
        raise ValueError(
            f"FT-1 direct-Haiku task is outside selected cohort: {task}"
        )
    if task in seen:
        raise ValueError(f"FT-1 has more than one direct-Haiku cell for {task}")
    seen.add(task)
    if status not in TERMINAL_STATUSES:
        raise ValueError(
            f"FT-1 readout is unfinished at direct-Haiku cell for {task}: {status}"
        )
    passed = _bool_or_none(row.get("passed"), f"FT-1 {task} passed")
    if status == "observed" and passed is None:
        raise ValueError(
            f"FT-1 observed direct-Haiku cell for {task} has no pass result"
        )
    if status != "observed" and passed is not None:
        raise ValueError(
            f"FT-1 void direct-Haiku cell for {task} must have a null pass result"
        )
    return task, passed


def prior_from_ft1(readout, *, synthetic=False, readout_sha256=None):
    """Learn a weak Beta prior from FT-1 direct-Haiku cells.

    The pooled task-level pass fraction is Jeffreys-stabilized as
    ``(successes + 0.5) / (n + 1)``. It is rescaled to concentration 2, so each
    task contributes only two pseudo-observations when its three screen runs
    are shrunk. The fixed weak concentration avoids degenerate priors when the
    small FT-1 sample is all-pass or all-fail.
    """
    outcomes = _ft1_haiku_observations(
        readout, synthetic=synthetic, readout_sha256=readout_sha256
    )
    successes, observations = sum(outcomes), len(outcomes)
    mean = (successes + 0.5) / (observations + 1.0)
    concentration = 2.0
    alpha, beta = concentration * mean, concentration * (1.0 - mean)
    return {
        "successes": successes,
        "observations": observations,
        "mean": mean,
        "concentration": concentration,
        "alpha": alpha,
        "beta": beta,
        "method": "FT-1 per-task direct Haiku; Jeffreys-stabilized pooled mean, rescaled to a weak Beta prior with concentration 2",
    }


def _cell_rows(readout, tasks):
    rows = readout.get("cells")
    if not isinstance(rows, list):
        raise ValueError("S4 readout must contain a cells list")
    found = {}
    for row in rows:
        row = _object(row, "S4 cell")
        cell = row.get("cell")
        if not isinstance(cell, str):
            raise ValueError("S4 cell row is missing its cell id")
        parts = cell.split("/")
        if len(parts) != 4 or parts[0] != "s4":
            raise ValueError(f"unexpected cell in S4 readout: {cell}")
        _, task, program, trial_text = parts
        if task not in tasks or program not in ("direct_haiku", "direct_sonnet"):
            raise ValueError(f"unexpected task or program in S4 readout: {cell}")
        try:
            trial = int(trial_text)
        except ValueError:
            raise ValueError(f"invalid trial number in S4 cell: {cell}") from None
        expected_trial = (0, 1) if program == "direct_haiku" else (0,)
        if trial not in expected_trial:
            raise ValueError(f"unexpected trial number in S4 cell: {cell}")
        key = (task, program, trial)
        if key in found:
            raise ValueError(f"duplicate S4 cell: {cell}")
        status = row.get("status")
        if not isinstance(status, str) or status not in TERMINAL_STATUSES:
            raise ValueError(f"S4 readout is unfinished at {cell}: {status}")
        passed = _bool_or_none(row.get("passed"), f"S4 {cell} passed")
        if (status == "observed") != (passed is not None):
            raise ValueError(f"S4 cell status and pass result disagree at {cell}")
        found[key] = {"status": status, "passed": passed}
    return found


def _screen_rows(readout, tasks, calibration, cells):
    screen = readout.get("screen")
    if not isinstance(screen, Mapping) or set(screen) != set(tasks):
        raise ValueError(
            "S4 screen coverage must match the frozen family tasks exactly"
        )
    expected_haiku = {
        (task, "direct_haiku", trial) for task in tasks for trial in (0, 1)
    }
    if not expected_haiku.issubset(cells):
        raise ValueError("S4 readout is missing an expected direct-Haiku screen cell")
    normalized = {}
    expected_sonnet = {(task, "direct_sonnet", 0) for task in calibration}
    for task in tasks:
        row = _object(screen[task], f"S4 screen row for {task}")
        normalized[task], needs_sonnet = _validate_screen_entry(task, row, cells)
        if needs_sonnet:
            expected_sonnet.add((task, "direct_sonnet", 0))
    if set(cells) != expected_haiku | expected_sonnet:
        raise ValueError(
            "S4 readout cells do not match the expected settled screen cells"
        )
    return normalized


def _screen_observations(task, row):
    runs, statuses = row.get("runs"), row.get("run_statuses")
    if (
        not isinstance(runs, list)
        or len(runs) != 3
        or not isinstance(statuses, list)
        or len(statuses) != 3
    ):
        raise ValueError(
            f"S4 screen row for {task} must have Luna, Haiku, Haiku outcomes and statuses"
        )
    outcomes = [_bool_or_none(value, f"S4 {task} screen outcome") for value in runs]
    if any(
        not isinstance(status, str) or status not in TERMINAL_STATUSES
        for status in statuses
    ):
        raise ValueError(f"S4 screen is unfinished for {task}")
    if any(
        (status == "observed") != (outcome is not None)
        for status, outcome in zip(statuses, outcomes)
    ):
        raise ValueError(f"S4 screen statuses and outcomes disagree for {task}")
    if row.get("screen_terminal") is not True:
        raise ValueError(f"S4 screen is not terminal for {task}")
    return outcomes, statuses


def _validate_screen_entry(task, row, cells):
    outcomes, statuses = _screen_observations(task, row)
    for trial in (0, 1):
        cell = cells[(task, "direct_haiku", trial)]
        if (cell["status"], cell["passed"]) != (
            statuses[trial + 1],
            outcomes[trial + 1],
        ):
            raise ValueError(
                f"S4 direct-Haiku cell and screen readout disagree for {task}, trial {trial}"
            )
    sonnet_status = row.get("sonnet_status")
    sonnet = _bool_or_none(row.get("sonnet"), f"S4 {task} Sonnet result")
    if not isinstance(sonnet_status, str) or sonnet_status not in TERMINAL_STATUSES | {
        "not run"
    }:
        raise ValueError(f"S4 Sonnet screen status is unfinished for {task}")
    if (sonnet_status == "observed") != (sonnet is not None):
        raise ValueError(f"S4 Sonnet status and outcome disagree for {task}")
    sonnet_key = (task, "direct_sonnet", 0)
    if sonnet_key in cells and (
        cells[sonnet_key]["status"],
        cells[sonnet_key]["passed"],
    ) != (sonnet_status, sonnet):
        raise ValueError(f"S4 Sonnet cell and screen readout disagree for {task}")
    category = _screen_category(outcomes, statuses, sonnet, sonnet_status)
    if _band_category(row.get("band")) != category:
        raise ValueError(
            f"S4 band classification disagrees with its outcomes for {task}"
        )
    return {"runs": outcomes, "statuses": statuses, "band": category}, outcomes == [
        False,
        False,
        False,
    ]


def _screen_category(outcomes, statuses, sonnet, sonnet_status):
    category = seed_runner.screen_band(outcomes, statuses, sonnet, sonnet_status)
    return _band_category(category)


def _band_category(value):
    if not isinstance(value, str):
        raise ValueError("S4 band classification must be a string")
    if value.startswith("in band"):
        return "in band"
    if value.startswith("too easy"):
        return "too easy"
    if value.startswith("too hard"):
        return "too hard"
    if value.startswith("unresolved"):
        return "unresolved"
    raise ValueError(f"S4 readout contains an unfinished band classification: {value}")


def search_baselines(family, s4_readout, prior):
    """Return search-side in-band posterior means after the screen is shrunk to the prior."""
    tasks, sides, calibration = _frozen_family(family)
    s4_readout = _object(s4_readout, "S4 readout")
    if s4_readout.get("stage") != "s4":
        raise ValueError("S4 input must be the stage s4 readout")
    _require_family_provenance(s4_readout, family, "S4 readout")
    cells = _cell_rows(s4_readout, set(tasks))
    screens = _screen_rows(s4_readout, tasks, calibration, cells)
    return _shrink_search_baselines(tasks, sides, screens, prior)


def _shrink_search_baselines(tasks, sides, screens, prior):
    prior = _object(prior, "Beta prior")
    alpha, beta = prior.get("alpha"), prior.get("beta")
    if (
        type(alpha) not in (int, float)
        or type(beta) not in (int, float)
        or not math.isfinite(alpha)
        or not math.isfinite(beta)
        or alpha <= 0
        or beta <= 0
    ):
        raise ValueError("prior must contain positive Beta alpha and beta parameters")
    found = {}
    for task in tasks:
        if sides[task] != "search" or screens[task]["band"] != "in band":
            continue
        valid = [outcome for outcome in screens[task]["runs"] if outcome is not None]
        successes = sum(valid)
        posterior_alpha, posterior_beta = (
            alpha + successes,
            beta + len(valid) - successes,
        )
        found[task] = {
            "valid_screen_runs": len(valid),
            "screen_successes": successes,
            "alpha": posterior_alpha,
            "beta": posterior_beta,
            "mean": posterior_alpha / (posterior_alpha + posterior_beta),
        }
    if not found:
        raise ValueError("frozen family has no settled search-band task")
    return found


def _s2l_delta(readout, family, screens, baselines):
    if readout is None:
        return {
            "available": False,
            "pairs": 0,
            "delta": None,
            "reason": "no S2L readout supplied",
        }
    readout = _object(readout, "S2L readout")
    if readout.get("stage") != "s2l" or not isinstance(readout.get("cells"), list):
        raise ValueError("optional S2L input must be the stage s2l readout")
    tasks, sides, _ = _frozen_family(family)
    _require_family_provenance(readout, family, "S2L readout")
    luna_cells = _s2l_cells(readout["cells"], tasks, sides)
    return _paired_s2l_summary(luna_cells, screens, baselines)


def _s2l_cells(rows, tasks, sides):
    luna_cells = {}
    for row in rows:
        row = _object(row, "S2L cell")
        cell = row.get("cell")
        if not isinstance(cell, str):
            raise ValueError("S2L cell row is missing its cell id")
        parts = cell.split("/")
        if (
            len(parts) != 4
            or parts[0] != "s2l"
            or parts[2:] != ["check_repair_luna", "0"]
        ):
            raise ValueError(f"unexpected cell in S2L readout: {cell}")
        task = parts[1]
        if task not in tasks or sides[task] != "search":
            raise ValueError(f"S2L cell is outside the frozen search side: {cell}")
        if task in luna_cells:
            raise ValueError(f"duplicate S2L cell for {task}")
        status = row.get("status")
        if not isinstance(status, str) or status not in TERMINAL_STATUSES:
            raise ValueError(f"S2L readout is unfinished at {cell}: {status}")
        passed = _bool_or_none(row.get("passed"), f"S2L {cell} passed")
        if (status == "observed") != (passed is not None):
            raise ValueError(f"S2L cell status and pass result disagree at {cell}")
        luna_cells[task] = passed
    expected_search = {task for task in tasks if sides[task] == "search"}
    if set(luna_cells) != expected_search:
        missing = sorted(expected_search - set(luna_cells))
        raise ValueError(f"S2L readout is missing scheduled search cells: {missing}")
    return luna_cells


def _paired_s2l_summary(luna_cells, screens, baselines):
    paired = []
    for task, repair_pass in luna_cells.items():
        if task not in baselines or repair_pass is None:
            continue
        direct_luna = screens[task]["runs"][0]
        if direct_luna is not None:
            paired.append(int(repair_pass) - int(direct_luna))
    return {
        "available": True,
        "pairs": len(paired),
        "delta": float(np.mean(paired)) if paired else None,
        "reason": None
        if paired
        else "no valid paired S2L and direct-Luna screen outcomes on search-band tasks",
    }


def _probabilities(baselines, effects, rng):
    noise = rng.normal(0.0, EFFECT_SD, size=(len(ARMS), len(baselines)))
    noise[0, :] = 0.0  # direct Haiku is the zero-effect baseline.
    means = np.array([effects.get(arm, 0.0) for arm in ARMS], dtype=float)
    return np.clip(np.asarray(baselines)[None, :] + means[:, None] + noise, 0.0, 1.0)


def finalists_from_estimates(estimates, eligible_structures=None):
    """Apply the frozen finalist threshold to synthetic completion-adjusted scores.

    Completion is held at 100% by this binary-only simulator. Estimates are the
    mean of per-task sample means, and ties follow ``STRUCTURAL_ARMS`` order.
    """
    estimates = _object(estimates, "arm score estimates")
    if set(estimates) != set(ARMS):
        raise ValueError("arm score estimates must contain all eight declared arms")
    for arm, value in estimates.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float, np.number))
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError(f"score estimate for {arm} must be a finite rate in [0, 1]")
    eligible = set(STRUCTURAL_ARMS if eligible_structures is None else eligible_structures)
    ordered_eligible = [arm for arm in STRUCTURAL_ARMS if arm in eligible]
    if not ordered_eligible or not eligible.issubset(STRUCTURAL_ARMS):
        raise ValueError("eligible structures must be a nonempty structural-arm subset")
    threshold = estimates["direct_haiku"]
    ranked = sorted(ordered_eligible, key=lambda arm: -estimates[arm])
    above = [arm for arm in ranked if estimates[arm] > threshold]
    diagnostic = not above
    named = above[:3] if above else ranked[:1]
    return {
        "named": named,
        "diagnostic_fallback": diagnostic,
        "direct_haiku_estimate": threshold,
        "tie_policy": "stable declared structural-arm order",
        "completion_proxy": "all synthetic runs complete (100% completion)",
    }


def _empty_samples(probabilities):
    arms, tasks = probabilities.shape
    return np.zeros((arms, tasks)), np.zeros((arms, tasks))


def _sample_all_arms(probabilities, task, successes, counts, rng):
    outcomes = rng.random(len(ARMS)) < probabilities[:, task]
    successes[:, task] += outcomes
    counts[:, task] += 1


def _balanced_warmup(probabilities, rng):
    """Give all eight arms one paired observation on every search task."""
    successes, counts = _empty_samples(probabilities)
    for task in range(probabilities.shape[1]):
        _sample_all_arms(probabilities, task, successes, counts, rng)
    return successes, counts


def _task_uniform_estimates(successes, counts):
    if np.any(counts <= 0):
        raise ValueError("every arm needs a sample on every search task")
    return np.mean(successes / counts, axis=1)


def _allocation_result(successes, counts, eligible_structures=None):
    return {
        "estimates": _task_uniform_estimates(successes, counts),
        "counts": counts.sum(axis=1),
        "eligible_structures": eligible_structures or list(STRUCTURAL_ARMS),
    }


def _equal_allocation(probabilities, trials_per_task, rng):
    successes, counts = _empty_samples(probabilities)
    for task in range(probabilities.shape[1]):
        for _ in range(trials_per_task):
            _sample_all_arms(probabilities, task, successes, counts, rng)
    return _allocation_result(successes, counts)


def _ttts_allocation(probabilities, budget, rng):
    arms, tasks = probabilities.shape
    warmup_units = arms * tasks
    if budget < warmup_units or (budget - warmup_units) % 2:
        raise ValueError("paired top-two Thompson budget must fit warmup and pairs")
    successes, counts = _balanced_warmup(probabilities, rng)
    spent, cursor = warmup_units, 0
    while spent < budget:
        alpha = 1.0 + successes.sum(axis=1)
        beta = 1.0 + counts.sum(axis=1) - successes.sum(axis=1)
        leader = int(np.argmax(rng.beta(alpha, beta)))
        challenger = allocation_rules._challenger(alpha, beta, leader, rng)
        pair = np.array([leader, challenger])
        task = cursor % tasks
        outcomes = rng.random(2) < probabilities[pair, task]
        successes[pair, task] += outcomes
        counts[pair, task] += 1
        spent += 2
        cursor += 1
    return _allocation_result(successes, counts)


def _reduced_budget(budget):
    target = math.floor(budget * REDUCED_BUDGET_FRACTION)
    return target - target % 2


def _least_sampled_task(counts):
    return int(np.argmin(counts))


def _elim_allocation(probabilities, budget, rng):
    arms, tasks = probabilities.shape
    warmup_units = arms * tasks
    if budget < warmup_units:
        raise ValueError("elimination budget must fit the all-arm paired warmup")
    successes, counts = _balanced_warmup(probabilities, rng)
    alive = np.arange(2, arms)
    spent = warmup_units
    while len(alive) > 3 and spent + tasks * (len(alive) + 1) <= budget:
        for task in range(tasks):
            compared = np.concatenate(([0], alive))
            outcomes = rng.random(len(compared)) < probabilities[compared, task]
            successes[compared, task] += outcomes
            counts[compared, task] += 1
        spent += tasks * (len(alive) + 1)
        n = int(counts[alive[0]].sum())
        means = successes[alive].sum(axis=1) / counts[alive].sum(axis=1)
        half_width = math.sqrt(
            math.log(4 * arms * n * n / allocation_rules.DELTA) / (2 * n)
        )
        lower, upper = means - half_width, means + half_width
        threshold = np.sort(lower)[-3]
        survivors = alive[upper >= threshold]
        if len(survivors) < 3:
            survivors = alive[np.argsort(-lower, kind="stable")[:3]]
        alive = survivors
    # The declared leftover is shared across structural survivors; task choice
    # keeps each survivor's observed search-task counts as balanced as possible.
    cursor = 0
    while spent < budget:
        arm = int(alive[cursor % len(alive)])
        task = _least_sampled_task(counts[arm])
        outcome = rng.random() < probabilities[arm, task]
        successes[arm, task] += outcome
        counts[arm, task] += 1
        spent += 1
        cursor += 1
    return _allocation_result(successes, counts, [ARMS[index] for index in alive])


def _rule_draws(probabilities, budget, trials_per_task, rng):
    equal_result = _equal_allocation(probabilities, trials_per_task, rng)
    same_ttts = _ttts_allocation(probabilities, budget, rng)
    same_elim = _elim_allocation(probabilities, budget, rng)
    reduced = _reduced_budget(budget)
    reduced_ttts = _ttts_allocation(probabilities, reduced, rng)
    reduced_elim = _elim_allocation(probabilities, reduced, rng)
    return {
        "equal": {**equal_result, "units": budget},
        "ttts": {
            **same_ttts,
            "units": budget,
            "reduced": {**reduced_ttts, "units": reduced},
        },
        "elim": {
            **same_elim,
            "units": budget,
            "reduced": {**reduced_elim, "units": reduced},
        },
    }


def _effects_for_s2l(delta):
    return {"check_repair": delta}


def _input_provenance(
    ft1_readout, s4_readout, s2l_readout, *, synthetic, ft1_readout_sha256
):
    ft1_mode = ft1_readout.get("mode", "unrecorded")
    if not synthetic:
        ft1_mode = "official (canonical replay SHA-256)"
    modes = {
        "ft1": ft1_mode,
        "s4": s4_readout.get("mode", "unrecorded"),
        "s2l": s2l_readout.get("mode", "unrecorded")
        if s2l_readout is not None
        else None,
    }
    used_modes = [mode for mode in modes.values() if mode is not None]
    has_synthetic_inputs = synthetic or any(
        mode in ("rehearsal", "synthetic") for mode in used_modes
    )
    if has_synthetic_inputs:
        label = "synthetic rehearsal input records; Monte Carlo outcomes are simulated"
    elif modes["ft1"] == "official (canonical replay SHA-256)" and all(
        mode in ("live", None) for mode in (modes["s4"], modes["s2l"])
    ):
        label = "official FT-1 and live readout inputs; Monte Carlo outcomes are simulated"
    else:
        label = "official FT-1 artifact plus unrecorded or mixed readout modes; Monte Carlo outcomes are simulated"
    ft1_reference = None if synthetic else canonical_ft1_reference()
    return {
        "modes": modes,
        "label": label,
        "ft1": {
            "stage": ft1_readout.get("stage", "ft1"),
            "readout_sha256": ft1_readout_sha256,
            "canonical_replay": ft1_reference,
        },
        "s4": {
            "family_identity": s4_readout.get("family_identity"),
            "runtime": s4_readout.get("runtime"),
            "wide_identity": s4_readout.get("wide_identity"),
        },
        "s2l": None
        if s2l_readout is None
        else {
            "family_identity": s2l_readout.get("family_identity"),
            "runtime": s2l_readout.get("runtime"),
            "wide_identity": s2l_readout.get("wide_identity"),
        },
    }


def _scenario_result(name, effects, baselines, reps, seed, paired_s2l=None):
    rng = np.random.default_rng(seed)
    tasks = len(baselines)
    trials_per_task = min(
        MAX_TRIALS_PER_CANDIDATE_TASK,
        max(
            MIN_TRIALS_PER_CANDIDATE_TASK,
            math.ceil(TRIALS_PER_CANDIDATE_TASK_TARGET / tasks),
        ),
    )
    budget = len(ARMS) * tasks * trials_per_task
    reduced_budget = _reduced_budget(budget)
    keys = ("equal", "ttts", "elim", "ttts_reduced", "elim_reduced")
    stats = {
        key: {
            "hits": 0,
            "fallbacks": 0,
            "baseline_nominated": 0,
            "named_counts": {},
            "arm_trial_counts": np.zeros(len(ARMS)),
        }
        for key in keys
    }
    posterior = [(row["alpha"], row["beta"]) for row in baselines.values()]
    for _ in range(reps):
        search_base = np.array([rng.beta(alpha, beta) for alpha, beta in posterior])
        search_probabilities = _probabilities(search_base, effects, rng)
        fresh_indexes = rng.integers(tasks, size=FRESH_TASKS)
        fresh_base = np.array([rng.beta(*posterior[index]) for index in fresh_indexes])
        fresh_truth = _probabilities(fresh_base, effects, rng).mean(axis=1)
        structural_truth = fresh_truth[len(ARMS) - len(STRUCTURAL_ARMS) :]
        true_best = STRUCTURAL_ARMS[int(np.argmax(structural_truth))]
        draws = _rule_draws(search_probabilities, budget, trials_per_task, rng)
        for rule in ("equal", "ttts", "elim"):
            draw = draws[rule]
            estimates = dict(zip(ARMS, draw["estimates"]))
            finalists = finalists_from_estimates(
                estimates, draw["eligible_structures"]
            )
            key = rule
            found = stats[key]
            found["hits"] += true_best in finalists["named"]
            found["fallbacks"] += finalists["diagnostic_fallback"]
            found["baseline_nominated"] += sum(
                arm not in STRUCTURAL_ARMS for arm in finalists["named"]
            )
            named_count = len(finalists["named"])
            found["named_counts"][named_count] = (
                found["named_counts"].get(named_count, 0) + 1
            )
            found["arm_trial_counts"] += draw["counts"]
        for rule in ("ttts", "elim"):
            draw = draws[rule]["reduced"]
            estimates = dict(zip(ARMS, draw["estimates"]))
            finalists = finalists_from_estimates(
                estimates, draw["eligible_structures"]
            )
            key = f"{rule}_reduced"
            found = stats[key]
            found["hits"] += true_best in finalists["named"]
            found["fallbacks"] += finalists["diagnostic_fallback"]
            found["baseline_nominated"] += sum(
                arm not in STRUCTURAL_ARMS for arm in finalists["named"]
            )
            named_count = len(finalists["named"])
            found["named_counts"][named_count] = (
                found["named_counts"].get(named_count, 0) + 1
            )
            found["arm_trial_counts"] += draw["counts"]
    rules = {}
    for rule in ("equal", "ttts", "elim"):
        row = stats[rule]
        rules[rule] = {
            "units": budget,
            "named_count_distribution": {
                str(count): row["named_counts"].get(count, 0) for count in (1, 2, 3)
            },
            "diagnostic_fallbacks": row["fallbacks"],
            "baseline_nominated": row["baseline_nominated"],
            "mean_arm_trial_counts": {
                arm: float(row["arm_trial_counts"][index] / reps)
                for index, arm in enumerate(ARMS)
            },
            "stopping_rule": STOPPING_RULES[rule],
            "best_included": row["hits"],
            "best_included_probability": row["hits"] / reps,
        }
        if rule != "equal":
            reduced_row = stats[f"{rule}_reduced"]
            rules[rule]["reduced"] = {
                "units": reduced_budget,
                "named_count_distribution": {
                    str(count): reduced_row["named_counts"].get(count, 0)
                    for count in (1, 2, 3)
                },
                "diagnostic_fallbacks": reduced_row["fallbacks"],
                "baseline_nominated": reduced_row["baseline_nominated"],
                "mean_arm_trial_counts": {
                    arm: float(reduced_row["arm_trial_counts"][index] / reps)
                    for index, arm in enumerate(ARMS)
                },
                "best_included": reduced_row["hits"],
                "best_included_probability": reduced_row["hits"] / reps,
            }
    result = {
        "profile": name,
        "effects": {arm: float(effects.get(arm, 0.0)) for arm in ARMS},
        "effect_sd": EFFECT_SD,
        "fresh_tasks": FRESH_TASKS,
        "true_best_definition": "highest expected pass rate among the six structural arms on these 40 fresh simulated tasks; baseline arms cannot be named finalists",
        "finalist_rule": "up to three eligible nonbaseline structures strictly above the sampled direct-Haiku mean-of-task-means; if none exceeds it, name the highest eligible structure as one diagnostic finalist",
        "finalist_ties": "stable declared structural-arm order; binary-only simulator assumes all runs complete (100% completion proxy)",
        "rules": rules,
        "paired_s2l": paired_s2l,
        "criterion_uses_this_scenario": name in CORE_PROFILES,
    }
    return result


def _recommendation(scenarios, core_names, budget, reps):
    comparisons = {}
    eligible = []
    for rule in ("ttts", "elim"):
        same_budget = {}
        reduced_budget = {}
        exact_same_budget = True
        exact_reduced_budget = True
        for name in core_names:
            equal_hits = scenarios[name]["rules"]["equal"]["best_included"]
            same_hits = scenarios[name]["rules"][rule]["best_included"]
            reduced_hits = scenarios[name]["rules"][rule]["reduced"]["best_included"]
            same_budget[name] = (same_hits - equal_hits) / reps
            reduced_budget[name] = (reduced_hits - equal_hits) / reps
            exact_same_budget = (
                exact_same_budget and (same_hits - equal_hits) * 20 >= reps
            )
            exact_reduced_budget = exact_reduced_budget and reduced_hits >= equal_hits
        comparisons[rule] = {
            "same_budget_delta_by_scenario": same_budget,
            "same_budget_qualifies": exact_same_budget,
            "reduced_budget_delta_by_scenario": reduced_budget,
            "reduced_budget_units": _reduced_budget(budget),
            "reduced_budget_savings_fraction": 1.0 - _reduced_budget(budget) / budget,
            "reduced_budget_parity_qualifies": exact_reduced_budget,
        }
        if exact_same_budget:
            eligible.append(
                (
                    budget,
                    rule,
                    "same_budget",
                    "at the same budget, at least +0.05 across all three required scenarios",
                )
            )
        if exact_reduced_budget:
            eligible.append(
                (
                    _reduced_budget(budget),
                    rule,
                    "reduced_budget_parity",
                    "at parity with at least 20% fewer units across all three required scenarios",
                )
            )
    if eligible:
        units, selected, mode, reason = sorted(
            eligible, key=lambda item: (item[0], item[1])
        )[0]
        recommendation = (
            f"Consider {selected}: {reason}. This is simulation evidence only."
        )
    else:
        selected = "equal"
        mode = "equal_baseline"
        units = budget
        recommendation = "Retain equal paired allocation as the default; no adaptive rule met the declared criterion."
    return {
        "recommended_rule": selected,
        "recommended_units": units,
        "stopping_rule": STOPPING_RULES[selected],
        "recommendation_mode": mode,
        "recommendation": recommendation,
        "comparisons": comparisons,
        "criterion_scenarios": list(core_names),
        "stage_approved": False,
        "freeze_committed": False,
    }


def run_simulation(
    family,
    ft1_readout,
    s4_readout,
    *,
    seed,
    reps=400,
    fresh_tasks=FRESH_TASKS,
    s2l_readout=None,
    synthetic=False,
    ft1_readout_sha256=None,
):
    """Simulate the three frozen profiles and optional paired S2L sensitivity case."""
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be an explicit nonnegative integer")
    if type(reps) is not int or reps < 1:
        raise ValueError("reps must be a positive integer")
    if type(fresh_tasks) is not int or fresh_tasks != FRESH_TASKS:
        raise ValueError("the declared truth set is exactly 40 fresh simulated tasks")
    tasks, sides, calibration = _frozen_family(family)
    s4_readout = _object(s4_readout, "S4 readout")
    if s4_readout.get("stage") != "s4":
        raise ValueError("S4 input must be the stage s4 readout")
    _require_family_provenance(s4_readout, family, "S4 readout")
    if type(synthetic) is not bool:
        raise ValueError("synthetic mode must be an explicit boolean")
    prior = prior_from_ft1(
        ft1_readout,
        synthetic=synthetic,
        readout_sha256=ft1_readout_sha256,
    )
    cells = _cell_rows(s4_readout, set(tasks))
    screens = _screen_rows(s4_readout, tasks, calibration, cells)
    baselines = _shrink_search_baselines(tasks, sides, screens, prior)
    s2l = _s2l_delta(s2l_readout, family, screens, baselines)
    profiles = dict(CORE_PROFILES)
    if s2l["pairs"]:
        profiles["s2l_check_repair_luna_delta"] = _effects_for_s2l(s2l["delta"])
    seeds = np.random.SeedSequence(seed).spawn(len(profiles))
    scenarios = {}
    for (name, effects), child in zip(profiles.items(), seeds):
        paired = s2l if name == "s2l_check_repair_luna_delta" else None
        scenarios[name] = _scenario_result(
            name, effects, baselines, reps, child, paired
        )
    band_size = len(baselines)
    trials_per_task = min(
        MAX_TRIALS_PER_CANDIDATE_TASK,
        max(
            MIN_TRIALS_PER_CANDIDATE_TASK,
            math.ceil(TRIALS_PER_CANDIDATE_TASK_TARGET / band_size),
        ),
    )
    budget = len(ARMS) * band_size * trials_per_task
    recommendation = _recommendation(scenarios, tuple(CORE_PROFILES), budget, reps)
    return {
        "schema_version": 1,
        "seed": seed,
        "family_identity": family["identity"],
        "repetitions": reps,
        "fresh_tasks": FRESH_TASKS,
        "arms": list(ARMS),
        "prior": prior,
        "search_band": baselines,
        "B_s": band_size,
        "trials_per_candidate_task": trials_per_task,
        "fixed_trial_budget": budget,
        "adaptive_allocation_initialization": "Every rule samples all eight arms once on every search task before any adaptive allocation; these units count toward its fixed budget.",
        "equal_task_balance": {
            "paired": True,
            "trials_per_arm_per_task": trials_per_task,
            "units_per_search_task": len(ARMS) * trials_per_task,
        },
        "effect_sd": EFFECT_SD,
        "fresh_task_baseline": "For each replicate, draw 40 task baselines by sampling search-band tasks with replacement and drawing from their shrunken Beta posteriors.",
        "finalist_rule": "Up to three structural arms strictly above the direct-Haiku mean of per-task mean estimates; if none qualify, the highest-scoring eligible structure is one diagnostic finalist.",
        "finalist_tie_and_completion_policy": "Ties follow declared structural-arm order; binary-only simulation assumes all synthetic runs complete (100% completion proxy).",
        "s2l": s2l,
        "scenarios": scenarios,
        "recommendation": recommendation,
        "input_provenance": _input_provenance(
            ft1_readout,
            s4_readout,
            s2l_readout,
            synthetic=synthetic,
            ft1_readout_sha256=ft1_readout_sha256,
        ),
        "decision_scope": "recommendation only; no stage approval or freeze",
    }


def _markdown(result):
    lines = [
        "# S5 allocation simulation — recommendation only",
        "",
        f"Seed: `{result['seed']}`; repetitions: {result['repetitions']}; fresh simulated tasks per repetition: {result['fresh_tasks']}.",
        f"Input provenance: {result['input_provenance']['label']} (FT-1: {result['input_provenance']['modes']['ft1']}; S4: {result['input_provenance']['modes']['s4']}; S2L: {result['input_provenance']['modes']['s2l'] or 'not supplied'}).",
        f"Search band B_s: {result['B_s']}; trials per candidate and task: {result['trials_per_candidate_task']}; fixed trial budget: {result['fixed_trial_budget']} units.",
        result["fresh_task_baseline"],
        "Equal paired allocation gives every arm the same number of runs on every search task.",
        result["adaptive_allocation_initialization"],
        result["finalist_rule"],
        result["finalist_tie_and_completion_policy"],
        "",
        "## FT-1 weak Beta prior",
        "",
        f"Observed direct-Haiku tasks: {result['prior']['observations']}; passes: {result['prior']['successes']}; prior: Beta({result['prior']['alpha']:.3f}, {result['prior']['beta']:.3f}), mean {result['prior']['mean']:.3f}.",
        result["prior"]["method"] + ".",
        "",
        "## Search-side screen shrinkage",
        "",
        "| task | valid Luna/Haiku screen runs | passes | posterior mean |",
        "| --- | ---: | ---: | ---: |",
    ]
    for task, row in result["search_band"].items():
        lines.append(
            f"| {task} | {row['valid_screen_runs']} | {row['screen_successes']} | {row['mean']:.3f} |"
        )
    lines += ["", "## Three required profiles and optional S2L sensitivity", ""]
    for name, scenario in result["scenarios"].items():
        lines += [
            f"### {name}",
            "",
            "| rule | units | true best included among named structures | finalist counts (1 / 2 / 3) | at 20% fewer units |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for rule in ("equal", "ttts", "elim"):
            row = scenario["rules"][rule]
            reduced = row.get("reduced")
            reduced_cell = (
                "—"
                if reduced is None
                else f"{reduced['best_included_probability']:.3f} ({reduced['units']} units)"
            )
            lines.append(
                f"| {rule} | {row['units']} | {row['best_included_probability']:.3f} | "
                f"{row['named_count_distribution']['1']} / {row['named_count_distribution']['2']} / "
                f"{row['named_count_distribution']['3']} | {reduced_cell} |"
            )
        if scenario["paired_s2l"]:
            paired = scenario["paired_s2l"]
            lines += [
                "",
                f"Paired S2L direct-Luna contrast: {paired['delta']:+.3f} over {paired['pairs']} search-band pairs.",
            ]
        lines.append("")
    rec = result["recommendation"]
    lines += [
        "## Advisory",
        "",
        rec["recommendation"],
        "",
        "No stage approval or freeze is recorded by this simulation.",
        "",
    ]
    return "\n".join(lines)


def _read_json_with_digest(path, label):
    try:
        raw = Path(path).read_bytes()
        value = json.loads(raw)
    except OSError as error:
        raise ValueError(f"cannot read {label}: {error}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON in {label}: {error}") from error
    return _object(value, label), hashlib.sha256(raw).hexdigest()


def _read_json(path, label):
    return _read_json_with_digest(path, label)[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--ft1-readout", type=Path, required=True, help="official FT-1 readout.json"
    )
    parser.add_argument(
        "--s4-readout",
        type=Path,
        required=True,
        help="settled seed-selection S4 readout-s4.json",
    )
    parser.add_argument(
        "--family",
        type=Path,
        required=True,
        help="frozen family.json with its persisted sides and identity",
    )
    parser.add_argument(
        "--s2l-readout", type=Path, help="optional paired S2L readout-s2l.json"
    )
    parser.add_argument(
        "--seed",
        type=int,
        required=True,
        help="explicit nonnegative reproducibility seed",
    )
    parser.add_argument(
        "--reps", type=int, default=400, help="simulation repetitions (default: 400)"
    )
    parser.add_argument(
        "--json-out", type=Path, help="optional path for the full JSON results"
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="explicitly allow a rehearsal/synthetic FT-1 input instead of the pinned official artifact",
    )
    args = parser.parse_args(argv)
    try:
        ft1_readout, ft1_readout_sha256 = _read_json_with_digest(
            args.ft1_readout, "FT-1 readout"
        )
        result = run_simulation(
            _read_json(args.family, "frozen family"),
            ft1_readout,
            _read_json(args.s4_readout, "S4 readout"),
            seed=args.seed,
            reps=args.reps,
            synthetic=args.synthetic,
            ft1_readout_sha256=ft1_readout_sha256,
            s2l_readout=_read_json(args.s2l_readout, "S2L readout")
            if args.s2l_readout
            else None,
        )
    except ValueError as error:
        parser.error(str(error))
    result["input_provenance"]["paths"] = {
        "family": str(args.family),
        "ft1_readout": str(args.ft1_readout),
        "s4_readout": str(args.s4_readout),
        "s2l_readout": str(args.s2l_readout) if args.s2l_readout else None,
    }
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(_markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
