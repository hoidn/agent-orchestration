"""Differential corpus for defect D22: every program of `tests/workflow_lisp_d22_differential_cases.py` against
its outcome on `main` at `c24fb97d`, before the fix (`d22_differential_main.json`, written by the cases module's
`__main__`, never by hand; its docstring gives the command).

A program that built on `main` builds with the same closed program digest; a refusal keeps its codes; a crash with
D22's signature is refused `loop_recur_contract_invalid`. There was no other crash. `MOVED` holds the digests a
later correction moved, each with the correction (`specs/versioning.md`); the program's run is unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.workflow_lisp_closed_program_helpers import for_240_pin
from tests.workflow_lisp_d22_differential_cases import CASES, observe

MAIN = json.loads((Path(__file__).parent / "fixtures" / "workflow_lisp" / "d22_differential_main.json").read_text())
D22 = ["crash", "AttributeError", "workflow_lisp/typecheck_structural_values.py:typecheck_structural_value_expr"]
# 2026-12-01, a loop written as a map body runs its body's effects inside the loop (`specs/versioning.md`): `main`
# ran the command that ends the inner loop before that loop, so also at zero rounds and before a spurious
# `:on-exhausted` (rows loop-body-effect-outside-loop*). These two run one round, so their log is unchanged.
MOVED = dict.fromkeys(("extra-binder-map-effect-body-inner-loop", "extra-fn-map-effect-body-inner-loop"),
                      ["builds", "sha256:b081f5a12aa277a0fd8cf00beb864312dcd69d40160e9e0d66da607239c4984e"])


def test_the_expectations_cover_every_case() -> None:
    assert sorted(MAIN) == sorted(CASES)


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_case_keeps_its_main_outcome_or_is_refused_where_it_crashed(tmp_path: Path, case_id: str) -> None:
    before = MOVED.get(case_id, MAIN[case_id])

    after = observe(case_id, tmp_path / "case", project=for_240_pin)
    assert after == (["refused", "loop_recur_contract_invalid"] if before == D22 else before)
