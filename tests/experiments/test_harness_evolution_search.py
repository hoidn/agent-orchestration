"""The search loop's ledger, caps, gate and stop rules, on a problem that costs nothing to evaluate.

"""
import random
from concurrent.futures import ThreadPoolExecutor

import pytest

from experiments.harness_evolution.search import Ledger, Obs, Problem, search, sign_flip_p


def problem(step: float = 0.1, units: int = 64, refuse_above: float = 2.0) -> Problem:
    """A candidate is its own pass probability; a child moves it by `step` either way."""
    return Problem(seed=0.5, key=lambda c: f"{c:.3f}",
                   mutate=lambda c, rng: round(min(0.95, max(0.05, c + rng.choice([-step, step]))), 3),
                   sample=lambda rng: round(rng.uniform(0.05, 0.95), 3),
                   admit=lambda c: "too_good" if c > refuse_above else None,
                   evaluate=lambda c, unit: Obs(float(random.Random(f"{c}|{unit}").random() < c), 1.0),
                   units=list(range(units)))


def test_unit_cap_stops_the_search_at_exactly_the_cap():
    ledger = Ledger(max_units=100)
    result = search(problem(), ledger, random.Random(0), mode="random", generations=50, children=4, n0=8, n_max=64)
    assert (result["stopped"], ledger.units) == ("max_units", 100)


def test_cost_cap_stops_the_search_before_another_evaluation():
    ledger = Ledger(max_cost=30.0)
    result = search(problem(0.3), ledger, random.Random(0), generations=50, children=4, n0=8, n_max=64)
    assert result["stopped"] == "max_cost" and ledger.cost == 30.0


def test_no_candidate_is_evaluated_twice_on_one_unit():
    ledger = Ledger()
    search(problem(0.1), ledger, random.Random(0), generations=20, children=4, n0=8, n_max=64)
    paid = [(row["key"], row["unit"]) for row in ledger.rows if row["row"] == "eval" and not row["reused"]]
    assert len(paid) == len(set(paid)) == ledger.units


def test_a_clearly_better_child_is_promoted():
    result = search(problem(0.4), Ledger(), random.Random(1), generations=5, children=2, n0=16, n_max=64, alpha=0.05)
    assert result["incumbent"] > 0.5


def test_the_gate_promotes_a_no_better_child_at_most_at_its_level():
    """Children equal to the incumbent in truth: under alpha = 0.1 promotions stay near or below one in ten."""
    equal = problem(0.0)
    equal.mutate = lambda c, rng: 0.5 + rng.randrange(1, 10 ** 6) * 1e-9      # a new identity, the same pass rate
    equal.key = lambda c: f"{c:.9f}"
    ledger = Ledger()
    search(equal, ledger, random.Random(2), generations=300, children=1, n0=32, n_max=32, alpha=0.1)
    gates = [row for row in ledger.rows if row["row"] == "gate"]
    assert sum(row["promoted"] for row in gates) / len(gates) <= 0.15


def test_patience_stops_after_idle_generations():
    result = search(problem(0.0), Ledger(), random.Random(0), generations=50, children=2, n0=8, n_max=8, alpha=0.05,
                    patience=3)
    assert (result["stopped"], result["generations"]) in (("patience", 3), ("no_admissible_child", 1))


def test_refused_proposals_cost_nothing_and_are_logged():
    ledger = Ledger()
    search(problem(0.3, refuse_above=0.6), ledger, random.Random(0), generations=5, children=4, n0=8, n_max=16)
    refused = [row for row in ledger.rows if row["row"] == "refused"]
    assert refused and all(row["code"] == "too_good" for row in refused)
    assert all(float(row["key"]) <= 0.6 for row in ledger.rows if row["row"] == "eval")


def test_the_holdout_seals_the_ledger():
    case, ledger = problem(), Ledger()
    result = search(case, ledger, random.Random(0), generations=2, children=2, n0=8, n_max=8)
    ledger.holdout(case, result["incumbent"], [("held", i) for i in range(10)])
    with pytest.raises(RuntimeError):
        ledger.measure(case, 0.7, 0, 3)


def test_holdout_units_do_not_count_against_the_caps():
    case, ledger = problem(), Ledger(max_units=40)
    search(case, ledger, random.Random(0), generations=50, children=2, n0=8, n_max=8)
    spent = ledger.units
    ledger.holdout(case, case.seed, [("held", i) for i in range(10)])
    assert ledger.units == spent


def test_parallel_evaluation_gives_the_same_search():
    serial, parallel = Ledger(max_units=300), Ledger(max_units=300)
    a = search(problem(0.3), serial, random.Random(3), generations=30, children=4, n0=8, n_max=64)
    with ThreadPoolExecutor(4) as pool:
        case = problem(0.3)
        case.pmap = pool.map
        b = search(case, parallel, random.Random(3), generations=30, children=4, n0=8, n_max=64)
    assert a["incumbent"] == b["incumbent"] and serial.units == parallel.units


def test_an_outcome_taken_over_from_another_run_is_free():
    case, ledger = problem(), Ledger(max_units=5)
    case.evaluate = lambda c, unit: Obs(1.0, 2.0, spent=0.0, reuse="neutral")
    assert search(case, ledger, random.Random(0), generations=3, children=2, n0=8, n_max=8)["stopped"] != "max_units"
    assert (ledger.units, ledger.cost) == (0, 0.0)


def test_sign_flip_p_is_small_for_a_consistent_gain_and_one_for_none():
    rng = random.Random(0)
    assert sign_flip_p([1.0] * 12, rng) < 0.01 and sign_flip_p([0.0] * 12, rng) == 1.0


def test_random_mode_draws_candidates_without_a_parent():
    ledger = Ledger()
    search(problem(0.0001), ledger, random.Random(0), mode="random", generations=3, children=4, n0=8, n_max=8)
    keys = {float(row["key"]) for row in ledger.rows if row["row"] == "eval"}
    assert max(keys) - min(keys) > 0.2


def test_a_search_that_only_proposes_known_candidates_stops_as_exhausted():
    case = problem(0.3)
    case.mutate = lambda c, rng: 0.2                      # one neighbour only, never better
    result = search(case, Ledger(), random.Random(0), generations=10 ** 6, children=2, n0=8, n_max=8, alpha=0.05)
    assert result["stopped"] == "exhausted" and result["generations"] < 10


def test_outcomes_taken_over_are_replaced_by_whole_runs_before_a_gate():
    case, ledger = problem(), Ledger()
    case.evaluate = lambda c, unit: Obs(1.0, 2.0, spent=0.0, reuse="neutral")
    case.whole = lambda c, unit: Obs(float(random.Random(f"{c}|{unit}").random() < c), 1.0)
    search(case, ledger, random.Random(0), generations=2, children=2, n0=8, n_max=8)
    gate = next(row for row in ledger.rows if row["row"] == "gate")
    assert all(ledger.memo[key, unit].reuse is None for key in (gate["incumbent"], gate["finalist"]) for unit in range(8))
