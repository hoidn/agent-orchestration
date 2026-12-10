"""Synthetic contract checks for the offline seed-selection allocation simulator."""

import json
import subprocess
import sys

import pytest

from experiments.seed_select import allocation_sim
from experiments.seed_select import run as seed_select_run


def ft1_readout():
    return {
        "mode": "rehearsal",
        "selected": ["ft1-a", "ft1-b", "ft1-c", "ft1-void"],
        "cells": [
            {"task": "ft1-a", "arm": "haiku", "status": "observed", "passed": True},
            {"task": "ft1-b", "arm": "haiku", "status": "observed", "passed": False},
            {"task": "ft1-c", "arm": "haiku", "status": "observed", "passed": True},
            {"task": "ft1-void", "arm": "haiku", "status": "cut", "passed": None},
            {"task": "ft1-a", "arm": "pipeline", "status": "observed", "passed": True},
        ],
    }


def family_manifest():
    tasks = ["search-a", "search-b", "search-easy", "held-out"]
    manifest = {
        "tasks": tasks,
        "source": "synthetic/frozen-tasks.json",
        "sha256": "synthetic-source-digest",
        "frozen_at": 1.0,
        "packages": {task: f"package:{task}" for task in tasks},
        "tiers": {task: "T1" for task in tasks},
        "tier_groups": [["T1", "T2"], ["T3", "T4"]],
        "split_seed": "seed-select-2026-12-10",
        "calibration_seed": "seed-select-calibration",
        "calibration": tasks,
        "sides": {
            "search-a": "search",
            "search-b": "search",
            "search-easy": "search",
            "held-out": "held-out",
        },
    }
    manifest["identity"] = seed_select_run.family_identity(manifest)
    return manifest


def s4_readout(held_runs=None):
    found = {
        "stage": "s4",
        "mode": "rehearsal",
        "family_identity": family_manifest()["identity"],
        "runtime": "synthetic-runtime",
        "wide_identity": "synthetic-wide-record",
        "screen": {
            "search-a": {
                "runs": [True, False, None],
                "run_statuses": ["observed", "observed", "cut"],
                "screen_terminal": True,
                "sonnet": True,
                "sonnet_status": "observed",
                "band": "in band (a void screen run; extremes require all three)",
            },
            "search-b": {
                "runs": [False, False, False],
                "run_statuses": ["observed", "observed", "observed"],
                "screen_terminal": True,
                "sonnet": True,
                "sonnet_status": "observed",
                "band": "in band",
            },
            "search-easy": {
                "runs": [True, True, True],
                "run_statuses": ["observed", "observed", "observed"],
                "screen_terminal": True,
                "sonnet": False,
                "sonnet_status": "observed",
                "band": "too easy",
            },
            "held-out": {
                "runs": held_runs or [False, False, False],
                "run_statuses": ["observed", "observed", "observed"],
                "screen_terminal": True,
                "sonnet": False,
                "sonnet_status": "observed",
                "band": "too easy"
                if all(held_runs or [False, False, False])
                else "too hard",
            },
        },
    }
    found["cells"] = []
    for task, row in found["screen"].items():
        for trial, passed in enumerate(row["runs"][1:]):
            found["cells"].append(
                {
                    "cell": f"s4/{task}/direct_haiku/{trial}",
                    "status": row["run_statuses"][trial + 1],
                    "passed": passed,
                }
            )
        found["cells"].append(
            {
                "cell": f"s4/{task}/direct_sonnet/0",
                "status": row["sonnet_status"],
                "passed": row["sonnet"],
            }
        )
    return found


def test_ft1_direct_haiku_results_learn_a_weak_stabilized_beta_prior():
    prior = allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)

    assert prior["observations"] == 3
    assert prior["successes"] == 2
    assert prior["mean"] == pytest.approx(0.625)
    assert prior["alpha"] == pytest.approx(1.25)
    assert prior["beta"] == pytest.approx(0.75)
    assert prior["concentration"] == pytest.approx(2.0)
    assert "FT-1" in prior["method"]


def test_ft1_validation_requires_one_haiku_cell_for_every_selected_task_including_void():
    readout = ft1_readout()
    readout["cells"] = [cell for cell in readout["cells"] if cell["task"] != "ft1-void"]

    with pytest.raises(ValueError, match="complete.*selected cohort"):
        allocation_sim.prior_from_ft1(readout, synthetic=True)


def test_ft1_direct_haiku_duplicate_is_rejected_even_if_the_first_cell_is_void():
    readout = {
        "mode": "rehearsal",
        "selected": ["same-task"],
        "cells": [
            {"task": "same-task", "arm": "haiku", "status": "cut", "passed": None},
            {"task": "same-task", "arm": "haiku", "status": "observed", "passed": True},
        ]
    }

    with pytest.raises(ValueError, match="more than one direct-Haiku cell"):
        allocation_sim.prior_from_ft1(readout, synthetic=True)


def test_search_tasks_shrink_two_haiku_and_one_luna_outcomes_and_ignore_held_out():
    manifest = family_manifest()
    prior = allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)

    first = allocation_sim.search_baselines(manifest, s4_readout(), prior)
    changed_held = allocation_sim.search_baselines(
        manifest, s4_readout([True, True, True]), prior
    )

    assert first == changed_held
    assert list(first) == ["search-a", "search-b"]
    assert first["search-a"]["valid_screen_runs"] == 2
    assert first["search-a"]["screen_successes"] == 1
    assert first["search-a"]["alpha"] == pytest.approx(2.25)
    assert first["search-a"]["beta"] == pytest.approx(1.75)
    assert first["search-a"]["mean"] == pytest.approx(0.5625)
    assert first["search-b"]["valid_screen_runs"] == 3
    assert first["search-b"]["screen_successes"] == 0
    assert first["search-b"]["mean"] == pytest.approx(1.25 / 5.0)


def test_simulation_uses_declared_profiles_fixed_budget_and_optional_paired_s2l_delta():
    manifest = family_manifest()
    s2l = {
        "stage": "s2l",
        "mode": "rehearsal",
        "family_identity": manifest["identity"],
        "cells": [
            {
                "cell": "s2l/search-a/check_repair_luna/0",
                "status": "observed",
                "passed": True,
            },
            {
                "cell": "s2l/search-b/check_repair_luna/0",
                "status": "observed",
                "passed": True,
            },
            {
                "cell": "s2l/search-easy/check_repair_luna/0",
                "status": "observed",
                "passed": True,
            },
        ],
    }

    result = allocation_sim.run_simulation(
        manifest,
        ft1_readout(),
        s4_readout(),
        seed=73,
        reps=8,
        fresh_tasks=40,
        s2l_readout=s2l,
        synthetic=True,
    )

    assert result["B_s"] == 2
    assert result["trials_per_candidate_task"] == 4
    assert result["fixed_trial_budget"] == 8 * 2 * 4
    assert result["fresh_tasks"] == 40
    assert result["equal_task_balance"] == {
        "paired": True,
        "trials_per_arm_per_task": 4,
        "units_per_search_task": 8 * 4,
    }
    assert list(result["scenarios"]) == [
        "one_plus20_two_plus10_one_minus5",
        "one_plus15",
        "graded_plus20_to_minus5",
        "s2l_check_repair_luna_delta",
    ]
    profiles = result["scenarios"]
    assert profiles["one_plus20_two_plus10_one_minus5"]["effects"] == {
        "direct_haiku": 0.0,
        "direct_luna": 0.0,
        "plan_implement": 0.2,
        "check_repair": 0.1,
        "review_fix": 0.1,
        "retry": -0.05,
        "best_of_2": 0.0,
        "test_first": 0.0,
    }
    assert profiles["one_plus15"]["effects"]["best_of_2"] == 0.15
    assert profiles["graded_plus20_to_minus5"]["effects"]["test_first"] == -0.05
    assert profiles["s2l_check_repair_luna_delta"]["effects"][
        "check_repair"
    ] == pytest.approx(0.5)
    assert (
        result["scenarios"]["s2l_check_repair_luna_delta"]["paired_s2l"]["pairs"] == 2
    )
    assert result["scenarios"]["s2l_check_repair_luna_delta"]["paired_s2l"][
        "delta"
    ] == pytest.approx(0.5)
    assert result["recommendation"]["stage_approved"] is False
    assert result["recommendation"]["freeze_committed"] is False

    for scenario in result["scenarios"].values():
        for rule in ("equal", "ttts", "elim"):
            assert 0.0 <= scenario["rules"][rule]["best_included_probability"] <= 1.0
            assert sum(scenario["rules"][rule]["named_count_distribution"].values()) == 8
            assert scenario["rules"][rule]["baseline_nominated"] == 0
        assert sum(
            scenario["rules"][rule]["mean_arm_trial_counts"].values()
        ) == pytest.approx(result["fixed_trial_budget"])
        assert scenario["rules"][rule]["mean_arm_trial_counts"]["direct_haiku"] >= (
            result["B_s"]
        )
        assert scenario["rules"][rule]["mean_arm_trial_counts"]["direct_luna"] >= (
            result["B_s"]
        )
        assert scenario["rules"]["equal"]["units"] == result["fixed_trial_budget"]
        assert scenario["rules"]["ttts"]["reduced"]["units"] == 50
        assert scenario["rules"]["ttts"]["reduced"]["units"] % 2 == 0
        assert sum(
            scenario["rules"]["elim"]["reduced"]["mean_arm_trial_counts"].values()
        ) == pytest.approx(scenario["rules"]["elim"]["reduced"]["units"])


def test_simulation_is_reproducible_for_an_explicit_seed():
    args = (family_manifest(), ft1_readout(), s4_readout())

    one = allocation_sim.run_simulation(*args, seed=9182, reps=6, fresh_tasks=40, synthetic=True)
    two = allocation_sim.run_simulation(*args, seed=9182, reps=6, fresh_tasks=40, synthetic=True)

    assert one == two


def test_simulator_rejects_a_manifest_with_missing_or_extra_split_entries():
    manifest = family_manifest()
    manifest["sides"].pop("held-out")

    with pytest.raises(ValueError, match="split.*tasks"):
        allocation_sim.search_baselines(
            manifest, s4_readout(), allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
        )


def test_simulator_rejects_an_empty_search_band():
    manifest = family_manifest()
    readout = s4_readout()
    readout["screen"]["search-a"]["runs"] = [True, True, True]
    readout["screen"]["search-a"]["run_statuses"] = ["observed"] * 3
    readout["screen"]["search-a"]["sonnet"] = False
    readout["screen"]["search-a"]["band"] = "too easy"
    readout["screen"]["search-b"]["sonnet"] = False
    readout["screen"]["search-b"]["band"] = "too hard"
    for cell in readout["cells"]:
        if cell["cell"].startswith("s4/search-a/direct_haiku/"):
            cell["passed"] = True
            cell["status"] = "observed"
        elif cell["cell"] == "s4/search-a/direct_sonnet/0":
            cell["passed"] = False
            cell["status"] = "observed"
        elif cell["cell"] == "s4/search-b/direct_sonnet/0":
            cell["passed"] = False

    with pytest.raises(ValueError, match="search-band task"):
        allocation_sim.run_simulation(
            manifest, ft1_readout(), readout, seed=1, reps=1, synthetic=True
        )


def test_settled_all_fail_screen_with_void_sonnet_is_excluded_not_treated_as_unfinished():
    manifest = family_manifest()
    readout = s4_readout()
    row = readout["screen"]["search-a"]
    row.update(
        runs=[False, False, False],
        run_statuses=["observed"] * 3,
        sonnet=None,
        sonnet_status="cut",
        screen_terminal=True,
        band="unresolved: void Sonnet run",
    )
    for cell in readout["cells"]:
        if cell["cell"].startswith("s4/search-a/direct_haiku/"):
            cell.update(status="observed", passed=False)
        elif cell["cell"] == "s4/search-a/direct_sonnet/0":
            cell.update(status="cut", passed=None)

    baselines = allocation_sim.search_baselines(
        manifest, readout, allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
    )

    assert list(baselines) == ["search-b"]


def test_simulator_rejects_a_nonterminal_s4_screen_and_bad_family_identity():
    manifest = family_manifest()
    readout = s4_readout()
    readout["screen"]["search-a"]["screen_terminal"] = False

    with pytest.raises(ValueError, match="not terminal"):
        allocation_sim.search_baselines(
            manifest, readout, allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
        )

    manifest["sides"]["search-a"] = "held-out"
    with pytest.raises(ValueError, match="identity"):
        allocation_sim.search_baselines(
            manifest, s4_readout(), allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
        )


def test_simulator_rejects_s4_receipt_from_another_frozen_family():
    manifest = family_manifest()
    receipt = s4_readout()
    receipt["family_identity"] = "another-family"

    with pytest.raises(ValueError, match="family_identity"):
        allocation_sim.search_baselines(
            manifest, receipt, allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
        )


def test_simulator_rejects_missing_expected_s4_or_s2l_cells():
    manifest = family_manifest()
    s4 = s4_readout()
    s4["cells"] = [
        cell for cell in s4["cells"] if cell["cell"] != "s4/held-out/direct_haiku/1"
    ]
    with pytest.raises(ValueError, match="missing an expected direct-Haiku"):
        allocation_sim.search_baselines(
            manifest, s4, allocation_sim.prior_from_ft1(ft1_readout(), synthetic=True)
        )

    s2l = {
        "stage": "s2l",
        "mode": "rehearsal",
        "family_identity": manifest["identity"],
        "cells": [
            {
                "cell": "s2l/search-a/check_repair_luna/0",
                "status": "observed",
                "passed": True,
            },
            {
                "cell": "s2l/search-b/check_repair_luna/0",
                "status": "observed",
                "passed": True,
            },
        ],
    }
    with pytest.raises(ValueError, match="missing scheduled search cells"):
        allocation_sim.run_simulation(
            manifest,
            ft1_readout(),
            s4_readout(),
            seed=2,
            reps=1,
            s2l_readout=s2l,
            synthetic=True,
        )


def test_recommendation_uses_exact_five_point_boundary_and_returns_budget_and_stop():
    def scenario(equal_hits, ttts_hits, ttts_reduced, elim_reduced=9):
        return {
            "rules": {
                "equal": {
                    "best_included": equal_hits,
                    "best_included_probability": equal_hits / 20,
                },
                "ttts": {
                    "best_included": ttts_hits,
                    "best_included_probability": ttts_hits / 20,
                    "reduced": {
                        "best_included": ttts_reduced,
                        "best_included_probability": ttts_reduced / 20,
                    },
                },
                "elim": {
                    "best_included": equal_hits,
                    "best_included_probability": equal_hits / 20,
                    "reduced": {
                        "best_included": elim_reduced,
                        "best_included_probability": elim_reduced / 20,
                    },
                },
            }
        }

    core = ("profile-a", "profile-b", "profile-c")
    same_budget_scenarios = {name: scenario(10, 11, 9) for name in core}
    same_budget = allocation_sim._recommendation(same_budget_scenarios, core, 100, 20)
    assert same_budget["recommended_rule"] == "ttts"
    assert same_budget["recommended_units"] == 100
    assert same_budget["stopping_rule"] == allocation_sim.STOPPING_RULES["ttts"]

    reduced_scenarios = {name: scenario(10, 10, 10) for name in core}
    reduced = allocation_sim._recommendation(reduced_scenarios, core, 100, 20)
    assert reduced["recommended_rule"] == "ttts"
    assert reduced["recommended_units"] == 80
    assert reduced["recommendation_mode"] == "reduced_budget_parity"


def test_finalists_exclude_baselines_apply_strict_haiku_threshold_and_fallback():
    baseline_high = {
        "direct_haiku": 0.90,
        "direct_luna": 0.99,
        "plan_implement": 0.80,
        "check_repair": 0.75,
        "review_fix": 0.70,
        "retry": 0.65,
        "best_of_2": 0.60,
        "test_first": 0.55,
    }
    fallback = allocation_sim.finalists_from_estimates(baseline_high)
    assert fallback["named"] == ["plan_implement"]
    assert fallback["diagnostic_fallback"] is True
    assert "direct_haiku" not in fallback["named"]
    assert "direct_luna" not in fallback["named"]

    above_threshold = {
        "direct_haiku": 0.50,
        "direct_luna": 0.99,
        "plan_implement": 0.60,
        "check_repair": 0.50,
        "review_fix": 0.61,
        "retry": 0.51,
        "best_of_2": 0.40,
        "test_first": 0.39,
    }
    finalists = allocation_sim.finalists_from_estimates(above_threshold)
    assert finalists["named"] == ["review_fix", "plan_implement", "retry"]
    assert finalists["diagnostic_fallback"] is False


def test_real_ft1_validation_is_pinned_to_the_canonical_eight_task_readout():
    reference = allocation_sim.canonical_ft1_reference()

    assert len(reference["selected"]) == 8
    assert reference["selected"] == [
        "12ea8483f0-withheld",
        "c68c574e64-withheld",
        "4618696441-withheld",
        "30b990b4ca-withheld",
        "b18207f951-withheld",
        "47fa3b42f9-withheld",
        "23c53f56f7-withheld",
        "3523bab32e-withheld",
    ]
    assert len(reference["readout_sha256"]) == 64
    assert len(reference["driver_sha256"]) == 64

    with pytest.raises(ValueError, match="SHA-256.*canonical replay"):
        allocation_sim.prior_from_ft1(
            {"selected": reference["selected"], "cells": []},
            readout_sha256="0" * 64,
        )


def test_real_ft1_requires_explicit_digest_and_synthetic_mode_requires_rehearsal_tag():
    with pytest.raises(ValueError, match="SHA-256.*canonical replay"):
        allocation_sim.prior_from_ft1(ft1_readout())
    readout = ft1_readout()
    readout.pop("mode")
    with pytest.raises(ValueError, match="explicitly marked rehearsal or synthetic"):
        allocation_sim.prior_from_ft1(readout, synthetic=True)


def test_cli_runs_a_synthetic_offline_end_to_end(tmp_path):
    ft1_path = tmp_path / "ft1.json"
    s4_path = tmp_path / "s4.json"
    family_path = tmp_path / "family.json"
    output_path = tmp_path / "simulation.json"
    ft1_path.write_text(json.dumps(ft1_readout()))
    s4_path.write_text(json.dumps(s4_readout()))
    family_path.write_text(json.dumps(family_manifest()))

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "experiments.seed_select.allocation_sim",
            "--ft1-readout",
            str(ft1_path),
            "--s4-readout",
            str(s4_path),
            "--family",
            str(family_path),
            "--seed",
            "20261210",
            "--reps",
            "4",
            "--json-out",
            str(output_path),
            "--synthetic",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert "recommendation only" in completed.stdout.lower()
    assert "fixed trial budget" in completed.stdout.lower()
    saved = json.loads(output_path.read_text())
    assert saved["seed"] == 20261210
    assert saved["B_s"] == 2
    assert "synthetic rehearsal" in saved["input_provenance"]["label"]
    assert saved["recommendation"]["stage_approved"] is False
