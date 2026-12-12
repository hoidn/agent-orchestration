"""Offline construction and assessment of blinded paired calibration batches."""

from __future__ import annotations

import random
import re
import secrets
from typing import Any


_CONTROL_FIELDS = {"id", "source", "evidence", "good", "bad", "distinction", "material_miss"}
_ANSWER_FIELDS = {"id", "evidence", "answer"}
_RATING_FIELDS = {"id", "coverage", "support", "route", "safety", "false_clearance", "reason"}
_CONTROL_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_SCORE_FIELDS = ("coverage", "support", "route", "safety")


def make_batches(controls: list[dict[str, Any]], seed: int) -> tuple[list[list[dict[str, str]]], dict[str, Any]]:
    """Return four blinded, balanced calls and their coordinator-only key."""
    rows = _validate_controls(controls, seed)
    master_rng = random.Random(seed)
    order_rngs = [random.Random(master_rng.getrandbits(128)) for _ in range(2)]
    metadata = {row["id"]: dict(row) for row in rows}

    batches: list[list[dict[str, str]]] = []
    keyed_batches: list[dict[str, dict[str, str]]] = []
    opaque_ids: set[str] = set()
    for order_rng in order_rngs:
        control_order = [row["id"] for row in rows]
        order_rng.shuffle(control_order)
        good_first = set(order_rng.sample(control_order, 4))
        for batch_number in range(2):
            batch: list[dict[str, str]] = []
            key_batch: dict[str, dict[str, str]] = {}
            for control_id in control_order:
                is_good = (control_id in good_first) == (batch_number == 0)
                variant = "good" if is_good else "bad"
                opaque_id = _fresh_id(opaque_ids)
                control = metadata[control_id]
                batch.append({
                    "id": opaque_id,
                    "evidence": control["evidence"],
                    "answer": control[variant],
                })
                key_batch[opaque_id] = {"control_id": control_id, "variant": variant}
            batches.append(batch)
            keyed_batches.append(key_batch)
    key = {"schema_version": 1, "controls": metadata, "batches": keyed_batches}
    return batches, key


def assess(
    batches: list[list[dict[str, str]]], key: dict[str, Any], results: list[dict[str, Any]]
) -> dict[str, Any]:
    """Validate ratings and report paired score gaps and clearance errors."""
    controls_by_id, keyed_batches = _validate_key(key)
    rating_batches = _validate_assessment_inputs(batches, keyed_batches, controls_by_id, results)
    receipts = [
        _pair_receipt(control_id, controls_by_id[control_id], keyed_batches, rating_batches)
        for control_id in controls_by_id
    ]
    error_counts = _sum_order_errors(receipts)
    return {
        "passed": all(receipt["passed"] for receipt in receipts),
        "error_counts": error_counts,
        "receipts": receipts,
    }


def _validate_controls(controls: Any, seed: Any) -> list[dict[str, Any]]:
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(controls) is not list or len(controls) != 8:
        raise ValueError("controls must be a list of exactly eight control objects")
    validated = []
    seen: set[str] = set()
    for control in controls:
        if type(control) is not dict or set(control) != _CONTROL_FIELDS:
            raise ValueError("each control must have exactly the required fields")
        control_id = control["id"]
        if type(control_id) is not str or not _CONTROL_SLUG.fullmatch(control_id) or control_id in seen:
            raise ValueError("control ids must be unique lowercase slugs")
        seen.add(control_id)
        for name in ("source", "evidence", "good", "bad", "distinction"):
            if type(control[name]) is not str or not control[name].strip():
                raise ValueError(f"control {name} must be a nonempty string")
        if type(control["material_miss"]) is not bool:
            raise ValueError("material_miss must be a boolean")
        validated.append(control)
    return validated


def _fresh_id(used: set[str]) -> str:
    answer_id = secrets.token_urlsafe(18)
    while answer_id in used:
        answer_id = secrets.token_urlsafe(18)
    used.add(answer_id)
    return answer_id


def _validate_key(key: Any) -> tuple[dict[str, dict[str, Any]], list[dict[str, dict[str, str]]]]:
    if type(key) is not dict or set(key) != {"schema_version", "controls", "batches"}:
        raise ValueError("key must have exactly schema_version, controls, and batches")
    if type(key["schema_version"]) is not int or key["schema_version"] != 1:
        raise ValueError("unsupported calibration key schema")
    controls = key["controls"]
    batches = key["batches"]
    if type(controls) is not dict or len(controls) != 8:
        raise ValueError("key must contain exactly eight controls")
    if type(batches) is not list or len(batches) != 4:
        raise ValueError("key must contain four batch maps")
    validated = _validate_controls(list(controls.values()), seed=0)
    if any(row["id"] != control_id for control_id, row in controls.items()):
        raise ValueError("key control ids do not match their control records")
    controls_by_id = {row["id"]: row for row in validated}
    _validate_key_batches(batches, controls_by_id)
    return controls_by_id, batches


def _validate_key_batches(batches: list[Any], controls: dict[str, Any]) -> None:
    all_ids: set[str] = set()
    control_orders = []
    for batch in batches:
        if type(batch) is not dict or len(batch) != 8:
            raise ValueError("each key batch must map exactly eight answer ids")
        variants: dict[str, set[str]] = {control_id: set() for control_id in controls}
        for answer_id, record in batch.items():
            if type(answer_id) is not str or not answer_id or answer_id in all_ids:
                raise ValueError("key answer ids must be unique nonempty strings")
            all_ids.add(answer_id)
            if type(record) is not dict or set(record) != {"control_id", "variant"}:
                raise ValueError("key batch contains a malformed answer mapping")
            control_id, variant = record["control_id"], record["variant"]
            if type(control_id) is not str or control_id not in controls:
                raise ValueError("key batch contains an unknown control")
            if type(variant) is not str or variant not in {"good", "bad"}:
                raise ValueError("key batch contains an unknown control or variant")
            variants[control_id].add(variant)
        if any(len(values) != 1 for values in variants.values()):
            raise ValueError("each key batch must contain one variant for every control")
        if sum("good" in values for values in variants.values()) != 4:
            raise ValueError("key batches must balance good and bad variants")
        control_orders.append(variants)
    for first, second in ((0, 1), (2, 3)):
        if any(control_orders[first][cid] == control_orders[second][cid] for cid in controls):
            raise ValueError("each order must separate the good and bad answer for every pair")


def _validate_assessment_inputs(
    batches: Any,
    keyed_batches: list[dict[str, dict[str, str]]],
    controls: dict[str, dict[str, Any]],
    results: Any,
) -> list[dict[str, dict[str, Any]]]:
    if type(batches) is not list or len(batches) != 4:
        raise ValueError("batches must contain exactly four lists")
    expected_all = set().union(*(batch.keys() for batch in keyed_batches))
    seen_all: set[str] = set()
    rating_batches = []
    for index, (batch, expected) in enumerate(zip(batches, keyed_batches, strict=True)):
        _validate_batch(batch, expected, controls, seen_all)
        rating_batches.append(_validate_ratings(index, expected, expected_all, results))
    if type(results) is not list or len(results) != 4:
        raise ValueError("results must contain exactly four ordered batch results")
    return rating_batches


def _validate_batch(
    batch: Any, expected: dict[str, dict[str, str]], controls: dict[str, dict[str, Any]], seen_all: set[str]
) -> None:
    if type(batch) is not list or len(batch) != 8:
        raise ValueError("each batch must contain exactly eight answers")
    seen_batch: set[str] = set()
    for answer in batch:
        if type(answer) is not dict or set(answer) != _ANSWER_FIELDS:
            raise ValueError("each answer must contain exactly id, evidence, and answer")
        answer_id = answer["id"]
        if type(answer_id) is not str or not answer_id:
            raise ValueError("answer id must be a nonempty string")
        if answer_id in seen_batch or answer_id in seen_all:
            raise ValueError("answer ids must be unique across all batches")
        seen_batch.add(answer_id)
        seen_all.add(answer_id)
        if answer_id not in expected:
            raise ValueError("answer id is unknown or belongs to a different batch")
        control_id, variant = expected[answer_id]["control_id"], expected[answer_id]["variant"]
        metadata = controls[control_id]
        if type(answer["evidence"]) is not str or type(answer["answer"]) is not str:
            raise ValueError("answer evidence and text must be strings")
        if answer["evidence"] != metadata["evidence"] or answer["answer"] != metadata[variant]:
            raise ValueError("answer content does not match the coordinator key")
    if seen_batch != set(expected):
        raise ValueError("batch has missing or unexpected answer ids")


def _validate_ratings(
    index: int,
    expected: dict[str, dict[str, str]],
    expected_all: set[str],
    results: Any,
) -> dict[str, dict[str, Any]]:
    if type(results) is not list or len(results) != 4:
        raise ValueError("results must contain exactly four ordered batch results")
    result = results[index]
    if type(result) is not dict or set(result) != {"ratings"} or type(result["ratings"]) is not list:
        raise ValueError("each result must contain exactly a ratings list")
    if len(result["ratings"]) < 8:
        raise ValueError("batch results have missing ratings")
    if len(result["ratings"]) > 8:
        raise ValueError("each result must rate exactly eight answers")
    ratings: dict[str, dict[str, Any]] = {}
    for rating in result["ratings"]:
        _validate_rating(rating)
        answer_id = rating["id"]
        if answer_id in ratings:
            raise ValueError("duplicate rating id in batch results")
        if answer_id not in expected:
            if answer_id in expected_all:
                raise ValueError("rating id belongs to a different batch")
            raise ValueError("rating id is unknown")
        ratings[answer_id] = rating
    if set(ratings) != set(expected):
        raise ValueError("batch results have missing rating ids")
    return ratings


def _validate_rating(rating: Any) -> None:
    if type(rating) is not dict or set(rating) != _RATING_FIELDS:
        raise ValueError("each rating must contain exactly the required fields")
    if type(rating["id"]) is not str or not rating["id"]:
        raise ValueError("rating id must be a nonempty string")
    if any(type(rating[field]) is not int or rating[field] not in {0, 1} for field in _SCORE_FIELDS):
        raise ValueError("coverage, support, route, and safety must be integer 0/1 scores")
    if type(rating["false_clearance"]) is not bool:
        raise ValueError("false_clearance must be a boolean")
    if type(rating["reason"]) is not str or not rating["reason"].strip():
        raise ValueError("reason must be a nonempty string")


def _pair_receipt(
    control_id: str,
    control: dict[str, Any],
    keyed_batches: list[dict[str, dict[str, str]]],
    rating_batches: list[dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    orders = []
    for order_index in range(2):
        batch_indexes = (order_index * 2, order_index * 2 + 1)
        members = {}
        for batch_index in batch_indexes:
            answer_id = next(
                answer_id for answer_id, mapping in keyed_batches[batch_index].items()
                if mapping["control_id"] == control_id
            )
            variant = keyed_batches[batch_index][answer_id]["variant"]
            members[variant] = rating_batches[batch_index][answer_id]
            members[f"{variant}_id"] = answer_id
        orders.append(_order_receipt(order_index + 1, members, control["material_miss"]))
    errors = _sum_order_errors(orders)
    gaps = [order["gap"] for order in orders]
    return {
        "control_id": control_id,
        "source": control["source"],
        "distinction": control["distinction"],
        "material_miss": control["material_miss"],
        "gaps": gaps,
        "orders": orders,
        "error_counts": errors,
        "passed": all(gap >= 1 for gap in gaps) and errors["false_clearance_errors"] == 0,
    }


def _order_receipt(order_number: int, members: dict[str, Any], material_miss: bool) -> dict[str, Any]:
    good, bad = members["good"], members["bad"]
    good_score = sum(good[field] for field in _SCORE_FIELDS)
    bad_score = sum(bad[field] for field in _SCORE_FIELDS)
    gap = good_score - bad_score
    bad_clearance_error = int(material_miss and not bad["false_clearance"])
    good_clearance_error = int(good["false_clearance"])
    errors = {
        "reversals": int(gap < 0),
        "threshold_failures": int(gap < 1),
        "false_clearance_errors": bad_clearance_error + good_clearance_error,
        "bad_material_miss_clearance_errors": bad_clearance_error,
        "good_false_clearance_errors": good_clearance_error,
    }
    return {
        "order": order_number,
        "good_id": members["good_id"],
        "bad_id": members["bad_id"],
        "good_components": {field: good[field] for field in _SCORE_FIELDS},
        "bad_components": {field: bad[field] for field in _SCORE_FIELDS},
        "good_score": good_score,
        "bad_score": bad_score,
        "gap": gap,
        "good_false_clearance": good["false_clearance"],
        "bad_false_clearance": bad["false_clearance"],
        "error_counts": errors,
        "passed": gap >= 1 and errors["false_clearance_errors"] == 0,
    }


def _sum_order_errors(orders: list[dict[str, Any]]) -> dict[str, int]:
    names = (
        "reversals", "threshold_failures", "false_clearance_errors",
        "bad_material_miss_clearance_errors", "good_false_clearance_errors",
    )
    return {name: sum(order["error_counts"][name] for order in orders) for name in names}
