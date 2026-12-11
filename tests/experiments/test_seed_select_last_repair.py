"""The registered repair programs report the wide check on the final patch."""

import pytest

from tests.experiments.test_seed_select_programs import CHECK_TOKEN, TESTS, change, fix, run, world


@pytest.mark.parametrize("program", ["check_repair", "check_repair_luna", "test_first"])
@pytest.mark.parametrize("regresses", [False, True], ids=["passes", "fails-wide-check"])
def test_terminal_outcome_after_last_repair(world, program, regresses):
    first_two = [TESTS, change("bad")] if program == "test_first" else [change("bad"), fix("still bad")]
    last = fix("ok", summary="last repair")
    if regresses:
        last["write"]["regress.txt"] = "regression"

    value, calls = run(world, program, [*first_two, last])

    assert len(calls) == 3
    if regresses:
        assert value["variant"] == "BLOCKED"
        assert CHECK_TOKEN in value["reason"]
    else:
        assert value == {"variant": "DONE", "summary": "last repair"}
