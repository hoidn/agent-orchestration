"""The allocation rules of stage 0's part 3 name a clearly best candidate, and the confirmation tests keep their level."""
import numpy as np
import pytest

from experiments.harness_evolution import allocation as al

P = np.array([[0.2] * 10, [0.8] * 10, [0.3] * 10, [0.25] * 10])     # candidate 1 is best on every task


@pytest.mark.parametrize("rule", ["equal", "ttts", "elim"])
def test_an_anytime_rule_names_the_clearly_best_candidate_at_a_large_budget(rule):
    picks = getattr(al, rule)(P, (al.GRID[-1],), np.random.default_rng(0))
    assert picks[al.GRID[-1]][0] == 1


def test_successive_halving_names_the_clearly_best_candidate():
    assert al.halving(P, 768, np.random.default_rng(0))[0] == 1


def test_the_betting_sequence_does_not_reject_on_differences_whose_mean_is_below_zero():
    assert al.betting_stop(np.array([0.0, -1.0, 0.0, 1.0, -1.0] * 400)) is None


def test_the_betting_sequence_rejects_on_differences_that_are_always_positive():
    assert al.betting_stop(np.ones(200)) is not None
