"""The reading rule of stage 0's power table: an interval that only includes zero is not a null."""
import pytest

from experiments.harness_evolution.stage0_power import Z, line, reading


@pytest.mark.parametrize("mean, se, kind", [
    (8.0, 2.3, "resolved, above"),      # +3.5 to +12.5
    (-4.3, 1.5, "resolved, below"),     # -7.2 to -1.4
    (2.3, 2.4, "inconclusive"),           # -2.4 to +7.0: includes zero and effects of 2 points and more
    (-0.4, 0.5, "null"),                # -1.4 to +0.6: excludes an effect of 2 points either way
])
def test_an_interval_is_read_as_resolved_inconclusive_or_null(mean, se, kind):
    assert reading(mean, se).startswith(kind)


def test_the_detectable_effect_is_two_point_eight_standard_errors():
    assert line("x", 2.3, 2.4, lambda size: 0).split(" | ")[5] == f"{Z * 2.4:.1f}" == "6.7"
