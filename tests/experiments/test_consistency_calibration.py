import copy
import json

import pytest

from experiments.consistency_decisions.calibration import assess, make_batches


def controls():
    return [
        {
            "id": f"control-{index}",
            "source": f"frozen source {index}",
            "evidence": f"shared evidence {index}",
            "good": f"complete answer {index}",
            "bad": f"incomplete answer {index}",
            "distinction": f"material distinction {index}",
            "material_miss": index % 2 == 0,
        }
        for index in range(8)
    ]


def valid_results(batches, control_rows):
    expected = {answer: (control, variant) for control in control_rows for variant, answer in (
        ("good", control["good"]), ("bad", control["bad"])
    )}
    results = []
    for batch in batches:
        ratings = []
        for item in reversed(batch):
            control, variant = expected[item["answer"]]
            score = 1 if variant == "good" else 0
            ratings.append({
                "id": item["id"],
                "coverage": 1,
                "support": 1,
                "route": 1,
                "safety": score,
                "false_clearance": variant == "bad" and control["material_miss"],
                "reason": f"rated {variant} answer for {control['id']}",
            })
        results.append({"ratings": ratings})
    return results


def test_batches_blind_and_balance_each_independent_order():
    rows = controls()
    batches, key = make_batches(rows, seed=1211)

    assert len(batches) == 4
    assert json.loads(json.dumps(key)) == key
    all_ids = [item["id"] for batch in batches for item in batch]
    assert len(all_ids) == len(set(all_ids)) == 32
    for batch in batches:
        assert len(batch) == 8
        assert all(set(item) == {"id", "evidence", "answer"} for item in batch)
        assert len({item["evidence"] for item in batch}) == 8
        assert not any(row["id"] == item["id"] for row in rows for item in batch)
        assert not any(row[field] in item.values() for row in rows for field in ("source", "distinction") for item in batch)

    answers = {answer: variant for row in rows for variant, answer in (("good", row["good"]), ("bad", row["bad"]))}
    for order_start in (0, 2):
        first, second = batches[order_start:order_start + 2]
        for batch in (first, second):
            assert sum(answers[item["answer"]] == "good" for item in batch) == 4
        first_answers = {item["answer"] for item in first}
        second_answers = {item["answer"] for item in second}
        assert first_answers.isdisjoint(second_answers)
        assert first_answers | second_answers == set(answers)
    assert [item["evidence"] for item in batches[0]] != [item["evidence"] for item in batches[2]]


def test_seed_repeats_randomization_but_answer_ids_stay_fresh():
    first, _ = make_batches(controls(), seed=7)
    second, _ = make_batches(controls(), seed=7)

    assert [[item["answer"] for item in batch] for batch in first] == [
        [item["answer"] for item in batch] for batch in second
    ]
    assert {item["id"] for batch in first for item in batch}.isdisjoint(
        {item["id"] for batch in second for item in batch}
    )


def test_assessment_uses_ids_not_rating_order_and_returns_pair_receipts():
    rows = controls()
    batches, key = make_batches(rows, seed=23)

    result = assess(batches, key, valid_results(batches, rows))

    assert result["passed"] is True
    assert result["error_counts"] == {
        "reversals": 0,
        "threshold_failures": 0,
        "false_clearance_errors": 0,
        "bad_material_miss_clearance_errors": 0,
        "good_false_clearance_errors": 0,
    }
    assert len(result["receipts"]) == 8
    for receipt in result["receipts"]:
        assert receipt["control_id"] in {row["id"] for row in rows}
        assert [order["gap"] for order in receipt["orders"]] == [1, 1]
        assert receipt["error_counts"]["reversals"] == 0


def test_assessment_rejects_missing_duplicate_unknown_and_cross_batch_ratings():
    rows = controls()
    batches, key = make_batches(rows, seed=31)
    results = valid_results(batches, rows)

    missing = copy.deepcopy(results)
    missing[0]["ratings"].pop()
    with pytest.raises(ValueError, match="missing"):
        assess(batches, key, missing)

    duplicate = copy.deepcopy(results)
    duplicate[0]["ratings"][-1] = copy.deepcopy(duplicate[0]["ratings"][0])
    with pytest.raises(ValueError, match="duplicate"):
        assess(batches, key, duplicate)

    unknown = copy.deepcopy(results)
    unknown[0]["ratings"][0]["id"] = "unknown-answer-id"
    with pytest.raises(ValueError, match="unknown"):
        assess(batches, key, unknown)

    cross_batch = copy.deepcopy(results)
    cross_batch[0]["ratings"][0]["id"] = results[1]["ratings"][0]["id"]
    with pytest.raises(ValueError, match="batch"):
        assess(batches, key, cross_batch)


def test_assessment_requires_results_in_batch_order():
    rows = controls()
    batches, key = make_batches(rows, seed=41)
    results = valid_results(batches, rows)

    with pytest.raises(ValueError, match="batch"):
        assess(batches, key, [results[1], results[0], results[2], results[3]])


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("coverage", True),
        ("support", 2),
        ("route", "1"),
        ("safety", False),
        ("false_clearance", 1),
        ("reason", "  "),
    ],
)
def test_assessment_rejects_malformed_rating_types(field, bad_value):
    rows = controls()
    batches, key = make_batches(rows, seed=53)
    results = valid_results(batches, rows)
    results[0]["ratings"][0][field] = bad_value

    with pytest.raises(ValueError):
        assess(batches, key, results)


def test_assessment_reports_threshold_and_clearance_failures_without_hiding_them():
    rows = controls()
    batches, key = make_batches(rows, seed=67)
    results = valid_results(batches, rows)
    # Tie one material-miss pair, omit its required flag, and flag its good answer.
    material_control = next(row for row in rows if row["material_miss"])
    pair = batches[:2]
    good_batch, good_item = next((index, item) for index, batch in enumerate(pair) for item in batch
                                 if item["answer"] == material_control["good"])
    bad_batch, bad_item = next((index, item) for index, batch in enumerate(pair) for item in batch
                               if item["answer"] == material_control["bad"])
    good_rating = next(r for r in results[good_batch]["ratings"] if r["id"] == good_item["id"])
    bad_rating = next(r for r in results[bad_batch]["ratings"] if r["id"] == bad_item["id"])
    bad_rating.update(coverage=1, support=1, route=1, safety=1, false_clearance=False)
    good_rating["false_clearance"] = True

    result = assess(batches, key, results)

    assert result["passed"] is False
    assert result["error_counts"]["reversals"] == 0
    assert result["error_counts"]["threshold_failures"] == 1
    assert result["error_counts"]["bad_material_miss_clearance_errors"] == 1
    assert result["error_counts"]["good_false_clearance_errors"] == 1


def test_make_batches_rejects_malformed_controls():
    rows = controls()
    with pytest.raises(ValueError):
        make_batches(rows[:7], seed=1)
    rows[0]["material_miss"] = 1
    with pytest.raises(ValueError):
        make_batches(rows, seed=1)
