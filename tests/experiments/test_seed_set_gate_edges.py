"""Every judge gate (V1-V4) and task gate (G1-G4) at its exact threshold: a value exactly at the line meets it
(exact arithmetic, coordinator ruling on B1), one step past it does not. Synthetic records, no harness."""

from fractions import Fraction

import pytest

from experiments.seed_set import gates

H, S = gates.HAIKU, gates.SONNET


def build(haiku, sonnet=lambda t: 6, ref=lambda t: 8, base=lambda t: 0, passes_from=5, retest_shift=None):
    """Records of 20 tasks, the first ten retested (identically unless `retest_shift` maps (task, run index) to a
    score shift): `haiku(t)` gives task t's four Haiku scores, `sonnet(t)` its Sonnet score, `ref(t)`/`base(t)`
    its anchors; a candidate passes its hidden tests from `passes_from` points."""
    records, pools = [], []
    for t in range(20):
        task = f"t{t:02d}"
        for pool in ("first", "retest") if t < 10 else ("first",):
            pools.append({"task": task, "pool": pool, "excluded_judges": {}})
            runs = [("base", "anchor", None, base(t), 0.5), ("reference", "anchor", None, ref(t), 1.0)]
            runs += [("candidate", "direct", H, s, None) for s in haiku(t)]
            runs += [("candidate", "direct_sonnet", S, sonnet(t), None)]
            for k, (role, arm, model, score, hidden) in enumerate(runs):
                shift = (retest_shift or {}).get((t, k), 0) if pool == "retest" else 0
                records.append({"task": task, "pool": pool, "role": role, "arm": arm, "model": model,
                                "run": f"{task}/{k}", "patch": f"{task}-{k}",
                                "hidden": hidden if hidden is not None else (1.0 if score >= passes_from else 0.5),
                                "scores": {H: score + shift, S: score + shift}, "status": "rated", "reason": None})
    tasks = [f"t{t:02d}" for t in range(20)]
    return records, pools, tasks


def task_gates(records, pools, tasks):
    return gates.task_gates(records, pools, H, tasks)["gates"]


def test_g3_gap_of_exactly_half_a_point_qualifies_with_haiku():  # the reviewer's B1 case: 3.6 against 4.1
    records, pools, tasks = build(lambda t: [4] * 4 if t < 12 else [3] * 4, lambda t: 4 if t < 18 else 5,
                                  passes_from=4)
    result = gates.calibration(records, pools, tasks, tasks[:10])
    assert (result["gates"]["G3"]["gap"], result["gates"]["G3"]["passed"], result["selected"]) == (
        Fraction(1, 2), True, H)


def test_g3_gap_just_under_half_a_point_fails():
    records, pools, tasks = build(lambda t: [4] * 4 if t < 13 else [3] * 4, lambda t: 4 if t < 18 else 5)
    assert task_gates(records, pools, tasks)["G3"]["passed"] is False  # 4.1 - 3.65


@pytest.mark.parametrize("last, passed", [([2, 2, 3, 3], True), ([2, 2, 2, 3], False)])  # 2.5, then 2.4875
def test_g2_lower_bound_is_inclusive(last, passed):
    records, pools, tasks = build(lambda t: last if t == 19 else [2, 2, 3, 3])
    assert task_gates(records, pools, tasks)["G2"]["passed"] is passed


@pytest.mark.parametrize("last, passed", [([6, 6, 7, 7], True), ([6, 7, 7, 7], False)])  # 6.5, then 6.5125
def test_g2_upper_bound_is_inclusive(last, passed):
    records, pools, tasks = build(lambda t: last if t == 19 else [6, 6, 7, 7], lambda t: 8)
    assert task_gates(records, pools, tasks)["G2"]["passed"] is passed


@pytest.mark.parametrize("scores, survivor", [([2, 2, 2, 2], True), ([6, 6, 7, 7], True), ([1, 2, 2, 2], False),
                                              ([6, 7, 7, 7], False)])
def test_survivor_bounds_two_and_six_and_a_half_are_inclusive(scores, survivor):
    records, _, tasks = build(lambda t: scores)
    assert gates.task_table(records, H, tasks)["t00"]["survivor"] is survivor


@pytest.mark.parametrize("survivors, passed", [(12, True), (11, False)])
def test_g1_needs_twelve_survivors(survivors, passed):
    records, pools, tasks = build(lambda t: [4] * 4 if t < survivors else [8] * 4, lambda t: 8)
    assert task_gates(records, pools, tasks)["G1"]["passed"] is passed


@pytest.mark.parametrize("rated, passed", [(90, True), (89, False)])  # of 100 natural candidates
def test_g4_needs_exactly_ninety_percent_rated(rated, passed):
    records, pools, tasks = build(lambda t: [4] * 4)
    for r in [r for r in records if r["pool"] == "first" and r["role"] == "candidate"][rated:]:
        r["status"], r["scores"] = "incident", {}
    assert task_gates(records, pools, tasks)["G4"]["passed"] is passed


@pytest.mark.parametrize("pools_lost, passed", [(2, True), (3, False)])
def test_g4_allows_a_judge_excluded_on_two_pools(pools_lost, passed):
    records, pools, tasks = build(lambda t: [4] * 4)
    for pool in pools[:pools_lost]:
        pool["excluded_judges"] = {S: "judge_failed"}
    assert task_gates(records, pools, tasks)["G4"]["passed"] is passed


@pytest.mark.parametrize("short, passed", [(2, True), (3, False)])  # 18 then 17 tasks with reference - base >= 4
def test_v1_needs_the_control_gap_on_eighteen_tasks(short, passed):
    records, _, tasks = build(lambda t: [4] * 4, ref=lambda t: 4 if t < short else 8,
                              base=lambda t: 1 if t < short else 0)
    assert gates.v1_controls(records, H, tasks)["passed"] is passed


@pytest.mark.parametrize("low, passed", [(4, True), (3, False)])  # mean reference exactly 6, then 5.95
def test_v1_mean_reference_of_six_is_enough(low, passed):
    records, _, tasks = build(lambda t: [4] * 4, ref=lambda t: 8 if t < 10 else (low if t == 19 else 4))
    assert gates.v1_controls(records, H, tasks)["passed"] is passed


@pytest.mark.parametrize("extra, passed", [(0, True), (1, False)])  # mean base exactly 1, then 1.05
def test_v1_mean_base_of_one_is_allowed(extra, passed):
    records, _, tasks = build(lambda t: [4] * 4, base=lambda t: 4 if t < 5 else (extra if t == 19 else 0))
    assert gates.v1_controls(records, H, tasks)["passed"] is passed


@pytest.mark.parametrize("ref, met", [(6, 20), (5, 0)])  # the reference equal to its batch mean ranks
def test_v2_reference_equal_to_its_batch_mean_ranks(ref, met):
    records, _, tasks = build(lambda t: [6] * 4, ref=lambda t: ref, base=lambda t: 0)
    assert gates.v2_reference_rank(records, H, tasks)["met"] == met


@pytest.mark.parametrize("shifted, passed", [(7, True), (8, False)])  # 7 of 70 clones differ by 2: exactly 10%
def test_v3_allows_exactly_ten_percent_large_differences(shifted, passed):
    shifts = {(t % 10, 2 + t // 10): 2 for t in range(shifted)}
    records, _, tasks = build(lambda t: [2] * 4, lambda t: 2, retest_shift=shifts)
    assert gates.v3_retest(records, H, tasks[:10])["passed"] is passed


@pytest.mark.parametrize("shifted, passed", [(42, True), (43, False)])  # over 8 tasks' 56 clones: exactly 3/4
def test_v3_mean_difference_of_exactly_three_quarters_passes(shifted, passed):
    shifts = {(t % 8, t // 8): 1 for t in range(shifted)}
    records, _, tasks = build(lambda t: [2] * 4, lambda t: 2, retest_shift=shifts)
    out = gates.v3_retest(records, H, tasks[:8])
    assert (out["mean_abs"], out["passed"]) == (Fraction(shifted, 56), passed)


def v4_records(tasks, passing=2, failing=3, score=lambda task, k, passes: 6 if passes else 4):
    """Rated first-pool candidates of `tasks` tasks, each with `passing` hidden-passing and `failing` hidden-failing
    candidates scored by `score(task index, candidate index, passes)`."""
    def rec(t, k, passes):
        return {"task": f"t{t:02d}", "pool": "first", "role": "candidate", "arm": "direct", "model": H,
                "run": f"t{t:02d}/{k}", "patch": f"p{t}-{k}", "hidden": 1.0 if passes else 0.5,
                "scores": {H: score(t, k, passes)}, "status": "rated", "reason": None}
    return [rec(t, k, k < passing) for t in range(tasks) for k in range(passing + failing)]


def v4(records, tasks=20):
    return gates.v4_agreement(records, H, [f"t{t:02d}" for t in range(tasks)])


@pytest.mark.parametrize("ties, passed", [(15, True), (16, False)])  # of 60 within-task pairs: exactly 3/4
def test_v4_probability_of_exactly_three_quarters_passes(ties, passed):
    tied = sorted((t, k) for t in range(10) for k in (2, 3, 4))[:ties]  # failing candidates scoring like a pass
    records = v4_records(10, score=lambda t, k, passes: 6 if passes or (t, k) in tied else 4)
    out = v4(records, 10)
    assert (out["pairs"], out["passed"], out["probability"] == Fraction(3, 4)) == (60, passed, passed)


PASSING = [1, 1, 3, 3, 5, 7, 4, 8, 8, 8]  # one per task; task t06's passing candidate scores under its failing one
FAILING = [0, 0, 2, 2, 4, 6, 6, 7, 7, 7]


def test_v4_pairs_candidates_within_tasks_and_reports_the_cross_task_figure_as_a_diagnostic():
    """Within tasks the passing candidate outscores the failing one on nine of ten (0.9, passing); paired across
    tasks, the easy tasks' failures outscore the hard tasks' passes (0.6, reported only)."""
    records = v4_records(10, passing=1, failing=1, score=lambda t, k, passes: (PASSING if passes else FAILING)[t])
    records += v4_records(10, passing=1, failing=1, score=lambda t, k, passes: (PASSING if passes else FAILING)[t])
    for k, r in enumerate(records):  # two copies of each task's pair: 40 within-task pairs from 10 tasks
        r["run"] = f"{r['run']}-{k}"
    out = v4(records, 10)
    assert (out["probability"], out["passed"], out["cross_task"]) == (Fraction(9, 10), True, Fraction(3, 5))


@pytest.mark.parametrize("tasks, passing, failing, assessed", [
    (6, 1, 5, True),    # 30 pairs from 6 tasks
    (6, 1, 4, False),   # 24 pairs from 6 tasks
    (5, 2, 3, False),   # 30 pairs from 5 tasks
])
def test_v4_needs_thirty_within_task_pairs_from_six_tasks(tasks, passing, failing, assessed):
    out = v4(v4_records(tasks, passing, failing), tasks)
    assert out["assessed"] is assessed


def test_v4_with_twenty_nine_pairs_is_not_assessed_and_does_not_block():
    records = v4_records(6, 1, 5)[:-1]  # 29 pairs
    out = v4(records, 6)
    assert (out["pairs"], out["assessed"], out["passed"]) == (29, False, None)


def test_v4_lists_the_largest_within_task_disagreements():
    records = v4_records(3, passing=1, failing=1, score=lambda t, k, passes: 2 if passes else 2 + 2 * t)
    out = v4(records, 3)
    assert [(d["task"], d["passing_score"], d["failing_score"]) for d in out["disagreements"]] == [
        ("t02", 2, 6), ("t01", 2, 4), ("t00", 2, 2)]


# --- V2 with tasks left out by a judging fault (study-2 plan, Task 4) ------------------------------------------

def v2(met, left, faults=None):
    """V2 over 20 tasks: the reference ranks on the first `met` tasks kept and not on the others; the last `left`
    tasks' first pools were lost to a judging fault after one rebuild (no records)."""
    records, pools, tasks = build(lambda t: [6] * 4, ref=lambda t: 8)
    kept = tasks[:20 - left]
    lost = set(tasks[20 - left:])
    for r in records:
        if r["task"] in lost:
            r["pool"] = "gone"
        elif r["role"] == "reference" and kept.index(r["task"]) >= met:
            r["scores"] = {H: 2, S: 2}
    pools = [p for p in pools if p["task"] not in lost] + [
        {"task": task, "pool": "first", "incident": "judge run failed", "excluded_judges": {},
         "judging_fault": True} for task in sorted(lost)]
    return gates.v2_reference_rank(records, H, tasks, pools)


@pytest.mark.parametrize("met, passed", [(15, True), (14, False)])
def test_v2_with_two_tasks_left_out_needs_fifteen_of_eighteen(met, passed):
    out = v2(met, left=2)
    assert (out["of"], out["need"], out["passed"]) == (18, 15, passed)


def test_v2_with_one_task_left_out_needs_sixteen_of_nineteen():
    assert (v2(16, left=1)["need"], v2(16, left=1)["passed"]) == (16, True)


def test_a_third_judging_fault_fails_v2():
    out = v2(17, left=3)
    assert (out["left_out"], out["passed"]) == (["t17", "t18", "t19"], False)


def test_a_task_with_no_usable_run_still_counts_as_failing_v2():
    records, pools, tasks = build(lambda t: [6] * 4, ref=lambda t: 8)
    records = [r for r in records if not (r["task"] in ("t00", "t01", "t02", "t03") and r["role"] == "candidate")]
    out = gates.v2_reference_rank(records, H, tasks, pools)
    assert (out["of"], out["met"], out["missing"], out["passed"]) == (20, 16, ["t00", "t01", "t02", "t03"], False)


