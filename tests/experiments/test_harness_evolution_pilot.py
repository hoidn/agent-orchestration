"""The harness-evolution pilot's kit (experiments/harness_evolution/pilot.py, run_pilot.sh): the task rule, the
programs' call maxima, the approval guard, the caps and ceiling, the read-out's arithmetic, and the pilot rehearsed
end to end on stand-ins through its launcher on the smallest eligible package. No provider is called."""

import json
import random
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.compare.repos import load
from experiments.ft1 import stage_a
from experiments.harness_evolution import pilot, world
from experiments.harness_evolution.pilot import H, L
from experiments.seed_set.spend import CLI
from tests.agent_session_shims import closed_path

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / "experiments" / "harness_evolution"


# --- the tasks ----------------------------------------------------------------------------------------------------

def test_the_rules_order_does_not_depend_on_the_order_of_the_task_rows():
    rows = stage_a.task_rows()
    random.Random(1).shuffle(rows)
    assert pilot.rule_order(rows) == pilot.rule_order()


def test_the_rules_first_tasks_are_one_of_t4_six_of_t2_and_five_of_t1():
    order = pilot.rule_order()
    first = {tier: order[tier][:n] for tier, n in pilot.QUOTAS.items()}
    assert {tier: [pilot.tier_of(t) for t in tasks] for tier, tasks in first.items()} == {
        "T3": ["T3"] * 2, "T2": ["T2"] * 6, "T1": ["T1"] * 4}


def test_no_task_of_the_rules_order_is_in_ft1s_order_or_in_a_draw():
    ordered = {task for tasks in pilot.rule_order().values() for task in tasks}
    taken = set(load(stage_a.ORACLE)["order"]) | {r["withheld_id"] for r in stage_a.task_rows() if r.get("draw")}
    assert ordered and not ordered & taken


def test_a_task_of_ft1s_order_is_refused():
    with pytest.raises(SystemExit, match="FT-1's or a study 2 draw's"):
        pilot.kept_apart([load(stage_a.ORACLE)["order"][0]])


# --- the programs -------------------------------------------------------------------------------------------------

NEVER = {"seed": 0, "skill": {H: 1.0, L: 1.0}, "effort": {"medium": 1.0},  # implement and repair never fix; review
         "tokens": {role: [1000, 100] for role in ("plan", "implement", "repair", "review")},  # always objects
         "families": {"x": {"plan_bonus": 0.0, "near_miss": 0.0, "fix": 0.0, "review_accuracy": 1.0}},
         "tasks": {"t": {"family": "x", "difficulty": 1.0}}}
RESET = "import json, os\nfrom pathlib import Path\nPath(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text('true')\n"


@pytest.mark.parametrize("program", sorted(pilot.CALLS))
def test_each_program_compiles_and_on_stand_ins_that_never_pass_makes_its_tables_calls_per_cli(tmp_path, program):
    root = tmp_path / "t"
    argv, env = world.prepare(root, (pilot.PROGRAMS / f"{program}.orc").read_text(), program, NEVER, "t", 0)
    for name in ("commands.json", "providers.json"):
        shutil.copy(pilot.PROGRAMS / name, root / "src" / name)
    (root / "ws" / "reset_clone.py").write_text(RESET)
    done = subprocess.run(argv, cwd=root / "ws", env=env, capture_output=True, text=True, timeout=300)
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
    assert (done.returncode, Counter((c["cli"], c["model"], c["effort"]) for c in calls)) == (
        0, Counter({(CLI[model], model, "medium"): n for model, n in pilot.CALLS[program].items()})), done.stderr


def test_the_pilot_caps_are_every_cell_at_its_most():
    per_task_trial = Counter()
    for calls in pilot.CALLS.values():
        per_task_trial.update(calls)
    first = pilot.CALLS[pilot.FIRST[1]]  # the first wiring cell ran under its own ledger and is not run again
    assert {m: n * 12 * pilot.TRIALS - first[m] for m, n in per_task_trial.items()} == pilot.CAPS["pilot"] == {
        H: 538, L: 215}


def test_the_second_wiring_cell_leads_the_cells_and_the_first_is_never_among_them():
    planned = pilot.cells(load(pilot.ORACLE)["selected"])
    assert (planned[0], pilot.FIRST in planned, len(planned), len(set(planned))) == (
        (pilot.WIRING_TASK, pilot.WIRING, 0), False, 287, 287)


def test_a_cell_that_calls_claude_is_held_unstarted_once_a_claude_call_reports_the_window_limit(tmp_path):
    calls = tmp_path / "units" / "records" / "single" / "run-1" / "calls" / "1"
    calls.mkdir(parents=True)
    (calls / "stdout.txt").write_text('{"type":"rate_limit_event","rate_limit_info":{"utilization":0.91}}\n')
    ctx = SimpleNamespace(units=tmp_path / "units", ledger=tmp_path / "ledger.jsonl", scope="pilot")
    pilot.run_cell(ctx, (pilot.WIRING_TASK, "single", 1))
    assert [row["event"] for row in pilot.rows(ctx.ledger)] == ["held"]


def test_the_readout_takes_the_first_wiring_cell_from_its_own_ledger_with_its_worst_case(tmp_path):
    first, ledger, name = tmp_path / "first.jsonl", tmp_path / "ledger.jsonl", pilot.cell_name(pilot.FIRST)
    pilot.record(first, "start", cell=name, calls=pilot.CALLS[pilot.WIRING], usd_reserved=1.5)
    pilot.record(first, "settle", cell=name, status="observed", passed=False, calls_by_cli={"claude": 1}, usd=0.5)
    pilot.record(first, "stop", reason="the wiring check failed")
    pilot.record(ledger, "settle", cell=f"{pilot.WIRING_TASK}/{pilot.WIRING}/0", status="observed", passed=True,
                 calls_by_cli={"claude": 2, "codex": 1}, usd=0.02)
    found = pilot.readout(ledger, [pilot.FIRST[0], pilot.WIRING_TASK], first)
    row = found["programs"][pilot.WIRING]
    assert (row["passed"], row["observed"], found["usd_committed"], found["closed"]) == (1, 2, 0.52, None)


# --- the approval, the launch checks, the caps and the ceiling ----------------------------------------------------

def row(scope="pilot", commit="abcdef1234", caps=None):
    return (f"| 2026-12-10 | APPROVE {pilot.STATE} scope={scope} runtime={commit} {caps or pilot.caps_text(scope)} "
            f"| owner |\n")


def test_the_committed_plan_approves_no_runtime_it_does_not_name():
    with pytest.raises(SystemExit, match="no `APPROVE hevo-e2b` row|another runtime|STOP hevo-e2b"):
        pilot.approval((REPO / pilot.PLAN).read_text(), "0" * 40)


def test_an_approval_row_naming_the_runtime_and_the_kits_caps_gives_its_scope():
    assert pilot.approval(row("wiring"), "abcdef1234" + "0" * 30)[0] == "wiring"


@pytest.mark.parametrize("text", [row(commit="fedcba9876"), row(caps="caps=haiku:540,luna:300 ceiling=USD180"),
                                  row() + f"| 2026-12-11 | STOP {pilot.STATE} | owner |\n",
                                  row().replace(pilot.STATE, pilot.FIRST_STATE), ""])
def test_an_approval_row_for_another_runtime_other_caps_after_a_stop_or_none_is_refused(text):
    with pytest.raises(SystemExit):
        pilot.approval(text, "abcdef1234" + "0" * 30)


def test_a_credential_like_variable_name_is_refused(monkeypatch):
    monkeypatch.setenv("SOME_PROVIDER_TOKEN", "x")
    with pytest.raises(SystemExit, match="credential-like"):
        stage_a.require_clean_environment()


def test_a_start_past_a_models_call_cap_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    pilot.reserve(ledger, "wiring", "a/review_luna/0", pilot.CALLS["review_luna"])
    with pytest.raises(stage_a.Refused, match="cap"):
        pilot.reserve(ledger, "wiring", "a/single_luna/0", pilot.CALLS["single_luna"])


def test_a_start_whose_worst_case_would_pass_the_ceiling_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    pilot.reserve(ledger, "pilot", "a/plan_check_repair/0", pilot.CALLS["plan_check_repair"])
    pilot.record(ledger, "settle", cell="a/plan_check_repair/0", usd=178.6)
    with pytest.raises(stage_a.Refused, match="ceiling"):
        pilot.reserve(ledger, "pilot", "a/check_repair/0", pilot.CALLS["check_repair"])


def test_a_cell_never_starts_twice(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    pilot.reserve(ledger, "pilot", "a/single/0", pilot.CALLS["single"])
    with pytest.raises(stage_a.Refused, match="no cell runs twice"):
        pilot.reserve(ledger, "pilot", "a/single/0", pilot.CALLS["single"])


def test_a_pause_closes_starts_until_a_resume(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    pilot.record(ledger, "pause", cell="a/single_luna/0", limit={})
    with pytest.raises(stage_a.Refused, match="paused"):
        pilot.reserve(ledger, "pilot", "b/single/0", pilot.CALLS["single"])
    pilot.record(ledger, "resume", reading="reset")
    assert pilot.reserve(ledger, "pilot", "b/single/0", pilot.CALLS["single"])["usd_reserved"] == 0.5


def test_the_launcher_refuses_a_paid_run_without_the_spend_switch(tmp_path):
    done = subprocess.run([str(KIT / "run_pilot.sh"), str(REPO), str(tmp_path / "work")], capture_output=True,
                          text=True, env={"PATH": closed_path(), "HOME": str(tmp_path)})
    assert (done.returncode, (tmp_path / "work").exists()) == (3, False)


# --- the read-out's arithmetic, on a hand-made ledger -------------------------------------------------------------

A, B = "0549625e53-withheld", "ef68af8963-withheld"  # two real packages: the cells' order reads their hidden lists
PASSES = {(A, "check_repair"): (True, True, True), (A, "single"): (True, False, False),
          (B, "check_repair"): (True, True, False), (B, "single"): (False, False, False)}


@pytest.fixture
def hand_made(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    for (task, program), passes in PASSES.items():
        for trial, passed in enumerate(passes):
            pilot.record(ledger, "settle", cell=f"{task}/{program}/{trial}", status="observed", passed=passed,
                         calls_by_cli={"claude": 1}, tokens=100, usd=0.01, wall_sec=10.0)
    pilot.record(ledger, "settle", cell=f"{A}/retry/0", status="incident", passed=None, usd=1.5, why="provider")
    return pilot.readout(ledger, [A, B])


def test_the_readout_gives_each_programs_pass_rate_over_its_observed_cells(hand_made):
    assert {p: (r["passed"], r["observed"], r["rate"]) for p, r in hand_made["programs"].items()
            if p in ("check_repair", "single")} == {"check_repair": (5, 6, 0.8333), "single": (1, 6, 0.1667)}


def test_the_readout_gives_the_wilson_interval_of_a_pass_rate(hand_made):
    assert hand_made["programs"]["check_repair"]["wilson95"] == [0.4365, 0.9699]


def test_the_readout_gives_the_unbiased_within_cell_trial_variance(hand_made):
    assert hand_made["programs"]["check_repair"]["trial_variance"] == 0.1667  # mean of 0 and 3/2 * 2/3 * 1/3


def test_the_task_variance_is_the_variance_of_task_rates_less_their_trial_noise():
    # rates 2/3 and 0: variance 2/9; noise mean((3/2 * 2/9) / 3, 0) = 1/18; 2/9 - 1/18 = 1/6
    assert pilot.task_variance({"a": (2, 3), "b": (0, 3), "one trial only": (1, 1)}) == 0.1667


def test_a_contrasts_difference_variances_and_trials_needed_follow_the_paired_arithmetic(hand_made):
    found = next(c for c in hand_made["contrasts"] if (c["a"], c["b"]) == ("check_repair", "single"))
    # differences 2/3 on both tasks; s2_trial = mean(0 + 1/3, 1/3 + 0); s2_task = max(0, 0 - 1/9);
    # trials = (z(0.95) + z(0.8))^2 * (1/3) / (2/3)^2 = 4.64 and (z(0.9) + z(0.8))^2 * 0.75 = 3.38
    assert {k: found[k] for k in ("tasks", "difference", "interval95", "s2_trial", "s2_task", "trials_needed")} == {
        "tasks": 2, "difference": 0.6667, "interval95": [0.6667, 0.6667], "s2_trial": 0.3333, "s2_task": 0.0,
        "trials_needed": {"0.05": 5, "0.1": 4}}


def test_void_cells_are_listed_and_left_out_of_the_rates(hand_made):
    assert (hand_made["programs"]["retry"]["void"], hand_made["programs"]["retry"]["rate"]) == ([f"{A}/retry/0"], None)


@pytest.mark.parametrize("delta", [0.0, -0.1])
def test_a_difference_that_is_zero_or_negative_is_not_resolvable(delta):
    assert pilot.trials_needed(delta, 0.3, 0.05) == "not resolvable"


def test_the_readout_fails_when_a_settled_cells_audit_named_a_fable_model(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    pilot.record(ledger, "settle", cell=f"{A}/single/0", status="incident", passed=None, usd=0.5,
                 policy="Fable model used in 1 model record(s): answering model violates the frozen run policy")
    with pytest.raises(SystemExit, match="Fable"):
        pilot.readout(ledger, [A])


# --- the pilot rehearsed on stand-ins -----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rehearsed(tmp_path_factory):
    from tests.experiments.compare_harness_support import skip_without_sandbox
    skip_without_sandbox()
    from experiments.harness_evolution import pilot_rehearsal
    ns = pilot_rehearsal.setup(tmp_path_factory.mktemp("hevo") / "rehearsal")
    try:
        found = pilot_rehearsal.rehearse(ns)
    finally:
        pilot_rehearsal.ft1_rehearsal.cleanup(ns)
    found["settled"] = stage_a.events(found["ledger"], "settle")
    return found


def settled(found, program, trial=0):
    from experiments.harness_evolution.pilot_rehearsal import TASK
    return found["settled"][f"{TASK}/{program}/{trial}"]


def figures(row):
    return row["status"], row["passed"], row["calls_by_cli"]


def test_the_wiring_cell_runs_both_clis_in_one_unit_and_settles_as_a_scored_observation(rehearsed):
    assert figures(settled(rehearsed, "review_luna")) == ("observed", True, {"claude": 2, "codex": 1})


def test_the_wiring_cell_is_completely_metered_and_passes_the_wiring_gate(rehearsed):
    row = settled(rehearsed, "review_luna")
    assert (row["tokens"] is not None, row["usd_missing"], [e["event"] for e in rehearsed["ledger"]
                                                            if e["event"] == "wiring_passed"]) == (True, [], ["wiring_passed"])


def test_both_session_audits_of_the_wiring_cell_are_clean(rehearsed):
    from experiments.harness_evolution.pilot_rehearsal import TASK
    facts = rehearsed["units"][f"{TASK}/review_luna/0"]  # each audit read at least one session of its own CLI
    assert (facts.get("incident"), facts["policy"], sorted(facts["sessions"]), min(facts["sessions"].values()) > 0) \
        == (None, None, ["claude", "codex"], True)


def test_a_one_cli_program_of_each_cli_settles_as_a_scored_observation(rehearsed):
    assert (figures(settled(rehearsed, "check_repair")), figures(settled(rehearsed, "check_repair_luna"))) == (
        ("observed", True, {"claude": 2}), ("observed", False, {"codex": 3}))


def test_each_call_of_a_two_cli_unit_is_priced_as_its_own_model(rehearsed):
    haiku_call = settled(rehearsed, "check_repair")["usd"] / 2
    luna_call = settled(rehearsed, "check_repair_luna")["usd"] / 3
    assert settled(rehearsed, "review_luna")["usd"] == pytest.approx(2 * haiku_call + luna_call, abs=1e-6)


def test_a_unit_over_its_call_cap_is_refused_by_the_shim_and_recorded(rehearsed):
    row = settled(rehearsed, "single")  # the rehearsal's single.orc makes check_repair's three calls
    assert (row["status"], row["calls"], "COMPARE_MAX_CALLS" in str(row["why"])) == ("incident", 1, True)


def test_a_stand_in_usage_limit_cuts_its_cell_and_pauses_the_launcher(rehearsed):
    pauses = [e for e in rehearsed["ledger"] if e["event"] == "pause"]
    assert (rehearsed["launches"][2]["exit"], settled(rehearsed, "single_luna")["status"], len(pauses)) == (4, "cut", 1)


def test_after_the_limit_the_next_launch_resumes_and_runs(rehearsed):
    assert (rehearsed["launches"][3]["exit"], figures(settled(rehearsed, "retry"))) == (
        0, ("observed", True, {"claude": 2}))


def test_a_stand_in_that_answers_as_another_model_makes_the_audit_stop_the_pilot(rehearsed):
    stops = [e["reason"] for e in rehearsed["ledger"] if e["event"] == "stop"]
    assert (rehearsed["launches"][4]["exit"], len(stops), "forbidden model" in stops[0] and "takeover" in stops[0]) \
        == (5, 1, True)


def test_the_first_launches_exit_cleanly(rehearsed):
    assert [run["exit"] for run in rehearsed["launches"][:2]] == [0, 0], rehearsed["launches"][0]["stderr"]


def test_no_credential_like_variable_reached_the_launcher(rehearsed):
    names = [name for e in rehearsed["ledger"] if e["event"] == "launch" for name in e["environment"]]
    assert names and not [name for name in names if stage_a.SECRET_NAMES.search(name)]
