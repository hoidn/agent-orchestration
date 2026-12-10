"""The accuracy a score of 75.7 needs is read where the score curve over the grid first reaches it."""
import numpy as np

from experiments.harness_evolution import stage0_measured as m


def test_the_needed_accuracy_is_the_linear_crossing_of_the_curve():
    curve = np.array([70.0 + 10 * (a - m.GRID[0]) / (m.GRID[-1] - m.GRID[0]) for a in m.GRID])  # 70 at 0.5, 80 at 0.95
    assert abs(m.crossing(curve) - (0.5 + 0.57 * 0.45)) < 1e-9


def test_a_curve_that_never_reaches_75_7_needs_more_than_the_grid():
    assert np.isinf(m.crossing(np.full(len(m.GRID), 70.0)))
