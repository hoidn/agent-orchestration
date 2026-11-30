"""Failure messages and launching a run (design run_operator_visibility E1 to E4), through the public command line
with stand-in providers on a closed PATH."""
from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.contracts.output_contract import ContractViolation, OutputContractError
from tests.stand_in_kit import RUN, build_kit, start_cli


def _failed_missing_target_run(tmp_path: Path):
    kit = build_kit(tmp_path, ("claude",))
    kit.plan({"item0": "missing"})
    process = start_cli(kit, *RUN)
    _, stderr = process.communicate(timeout=120)
    assert process.returncode == 1, stderr
    return kit, stderr


def test_a_missing_relpath_target_names_the_value_on_the_console(tmp_path: Path) -> None:
    _, stderr = _failed_missing_target_run(tmp_path)

    assert "reviews/item0-missing.md" in stderr, stderr


def test_report_names_the_value_of_a_missing_relpath_target(tmp_path: Path) -> None:
    kit, _ = _failed_missing_target_run(tmp_path)

    report = start_cli(kit, "report", "--format", "md")
    stdout, stderr = report.communicate(timeout=120)

    assert "reviews/item0-missing.md" in stdout, (stdout, stderr)


def test_a_long_offending_value_is_shortened_to_one_line() -> None:
    value = "line\n" * 200
    message = str(OutputContractError([ContractViolation("missing_target", "relpath target does not exist",
                                                         {"value": value})]))

    assert ("line" in message, "\n" not in message, len(message) < 200) == (True, True, True), message


@pytest.mark.parametrize("cap", [-1, float("nan"), float("inf")])
def test_the_sdk_refuses_a_spend_cap_the_flag_refuses(tmp_path: Path, cap: float) -> None:
    from orchestrator.py import run

    with pytest.raises(ValueError, match="max_cost_usd"):
        run(tmp_path / "absent.py", max_cost_usd=cap)
