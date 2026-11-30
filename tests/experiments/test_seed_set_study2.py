"""The second seed-set study (plan `docs/plans/2026-11-30-seed-set-study-2-plan.md`): its ledger and roots beside the
first study's frozen records, its caps and order, the arm-separation probe's pairs, and its probe runs kept out of
the calibration (Task 1); the network reach of the fix commits (Task 5). No provider is called: launches are
replaced by a recorder."""

import json
import threading
import time
from pathlib import Path

import pytest

from experiments.compare import sandbox, scan
from experiments.compare.repos import dump
from experiments.seed_set import layout, rules, spend, study, units
from tests.experiments.seed_set_offline_support import committed_runtime, write_frozen_criterion

H, S = spend.HAIKU, spend.SONNET
P = (1000.0, 0.01)
AUTH = spend.AUTHORIZATION
PROBE = layout.ARM_PROBE


def env(tranche):
    return {AUTH: tranche}


def rows(probe=2, calibration=1):
    """tasks.jsonl rows: `probe` tasks drawn for the probe and the calibration, `calibration` for the calibration
    only, one smoke row, one row outside the draw; each with its check-withheld package."""
    out = []
    for k in range(probe + calibration + 1):
        draw = "probe" if k < probe else "calibration" if k < probe + calibration else None
        out.append({"id": f"t{k}", "withheld_id": f"t{k}-withheld", "set": "drawn", "commit": f"{k}" * 40,
                    "tier": "T3", "form": "in_tree", "rank": f"{k:02d}", **({"draw": draw} if draw else {})})
    return out + [{"id": "s", "withheld_id": "s-withheld", "set": "smoke", "commit": "e" * 40, "tier": "T2",
                   "form": "in_tree", "rank": "ff"}]


@pytest.fixture
def s2(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    tasks = committed_runtime(runtime, rows())
    monkeypatch.setattr(rules, "loaded_elsewhere", lambda runtime: [])
    criterion = tmp_path / "judge-calibration.json"
    criterion.write_text(json.dumps({"judges": [H, S], "rubric": layout.RUBRIC}))
    out = layout.Study(runtime, tmp_path / "work", tmp_path / "pools", tmp_path / "results", tasks, criterion,
                       tmp_path / "state")
    write_frozen_criterion(out)
    return out


# --- the ledger and the roots --------------------------------------------------------------------------------

def test_the_ledger_is_the_second_studys(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert spend.ledger_path() == tmp_path / ".local" / "state" / "seed-set-2" / "spend-ledger.jsonl"


def test_the_command_line_defaults_are_the_second_studys_roots():
    a = study.parser().parse_args(["ledger"])
    assert (a.runtime, a.work, a.pools) == tuple(Path(f"/home/ollie/seedset2-{name}") for name in ("rt", "work", "pools"))


# --- caps --------------------------------------------------------------------------------------------------

def test_a_seventeenth_sonnet_probe_call_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    for k in range(16):
        spend.reserve(ledger, PROBE, "candidate", S, 1, f"/w/s-{k}", env(PROBE), price=P)
    with pytest.raises(SystemExit, match="cap reached"):
        spend.reserve(ledger, PROBE, "candidate", S, 1, "/w/s-16", env(PROBE), price=P)


@pytest.mark.parametrize("tranche, model", [("redraw", H), ("luna_smoke", spend.LUNA)])
def test_a_first_study_tranche_admits_no_start(tmp_path, tranche, model):
    with pytest.raises(SystemExit, match="unknown tranche"):
        spend.reserve(tmp_path / "ledger.jsonl", tranche, "candidate", model, 1, "/w/run-1", env(tranche), price=P)


def test_the_probe_has_no_judge_call(tmp_path):
    with pytest.raises(SystemExit, match="cap reached"):
        spend.reserve(tmp_path / "ledger.jsonl", PROBE, "judge", H, 1, "/p#h", env(PROBE), price=P)


# --- the probe's pairs -------------------------------------------------------------------------------------

@pytest.fixture
def recorded(s2, monkeypatch):
    """`study.one_run` replaced by a recorder that holds each launch until two are in flight or a moment passed,
    noting which arms were in flight together."""
    monkeypatch.setenv(AUTH, PROBE)
    monkeypatch.setattr(study.units, "require_quiet", lambda: None)
    rules.record_freeze(s2)
    live, together, lock = [], [], threading.Lock()

    def one_run(study_, tranche, arm, spec, task, fix, limit):
        with lock:
            live.append(arm)
            together.append(sorted(live))
        time.sleep(0.2)
        with lock:
            live.remove(arm)
        return f"/w/{arm}/{task}", {"calls": 1, "outcome": "completed"}
    monkeypatch.setattr(study, "one_run", one_run)
    return s2, together


def test_a_probe_command_launches_one_task_s_two_arms_together(recorded):
    s2, together = recorded
    study.candidates(s2, PROBE, None, ["t0-withheld"])
    assert max(together, key=len) == ["direct", "direct_sonnet"]


def test_a_probe_command_never_has_two_runs_of_one_arm_in_flight(recorded):
    s2, together = recorded
    study.candidates(s2, PROBE, None, ["t0-withheld"])
    assert all(len(set(arms)) == len(arms) for arms in together)


@pytest.mark.parametrize("arm, tasks", [(None, ["t0-withheld", "t1-withheld"]), ("direct", ["t0-withheld"])])
def test_a_probe_command_takes_one_task_and_both_arms(recorded, arm, tasks):
    s2, _ = recorded
    with pytest.raises(SystemExit, match="one task and both arms"):
        study.candidates(s2, PROBE, arm, tasks)


def test_the_probe_runs_its_sixteen_tasks_in_rank_order_from_the_draw(s2):
    assert layout.tranche_tasks(s2, PROBE) == ["t0-withheld", "t1-withheld"]


# --- order -------------------------------------------------------------------------------------------------

def test_the_probe_needs_only_the_freeze(s2):
    rules.record_freeze(s2)
    rules.require_order(s2, PROBE)


@pytest.mark.parametrize("verdict", [None, "miss", "incomplete"])
def test_no_smoke_before_a_passing_probe(s2, verdict):
    rules.record_freeze(s2)
    if verdict:
        spend.record(s2.ledger, PROBE, verdict=verdict)
    with pytest.raises(SystemExit, match="no passing arm probe"):
        rules.require_order(s2, "smoke")


def test_the_smoke_starts_after_a_passing_probe(s2):
    rules.record_freeze(s2)
    spend.record(s2.ledger, PROBE, verdict="pass")
    rules.require_order(s2, "smoke")


# --- probe runs kept apart (ruling R6) ---------------------------------------------------------------------

def probe_and_calibration_runs(s2):
    """Settled runs of task t0: two probe runs (a failure and an incident) and one failed calibration run."""
    out = {}
    for k, (tranche, facts) in enumerate([(PROBE, {"outcome": "failed"}), (PROBE, {"incident": "provider: x"}),
                                          ("calibration", {"outcome": "failed"})]):
        records = s2.work / "records" / "direct" / f"run-{k}"
        records.mkdir(parents=True)
        dump(records / "record.json", {"wall_clock_sec": 1.0})
        dump(records / "study.json", {"tranche": tranche, "task": "t0-withheld", "arm": "direct", "model": H,
                                      "effort": "medium", "max_calls": 1, "calls": 1, "scan_hits": 0, **facts})
        out[tranche] = out.get(tranche, []) + [str(records)]
    return out


def test_no_probe_run_enters_the_calibration_records(s2):
    runs = probe_and_calibration_runs(s2)
    records, _ = study.load_records(s2, {"direct": H}, ["t0-withheld"])
    assert [r["run"] for r in records] == runs["calibration"]


def test_the_calibration_readout_shows_no_probe_run(s2):
    probe_and_calibration_runs(s2)
    (s2.results).mkdir(parents=True)
    dump(s2.results / layout.CHOSEN, {"tasks": [{"id": "t0-withheld", "rung": "T3w"}]})
    report = study.write_readout(s2)
    assert (list(report["measure_free"]), [u["run"] for u in report["unusual_runs"]]) == (
        ["calibration/direct"], [str(s2.work / "records" / "direct" / "run-2")])


def test_no_probe_run_is_pooled(s2):
    probe_and_calibration_runs(s2)
    assert [str(p) for p in study.runs_to_pool(s2, "t0-withheld")] == [str(s2.work / "records" / "direct" / "run-2")]


def test_the_stage_count_ignores_probe_runs(s2):
    probe_and_calibration_runs(s2)
    assert rules.stage_count(s2) == {"runs": 1, "unrated": 1, "held": True}


def test_the_probe_s_starts_fill_no_calibration_slot(s2):
    rules.record_freeze(s2)
    entries = [spend.reserve(s2.ledger, PROBE, "candidate", H, 1, "/w/p", env(PROBE), price=P, task="t0-withheld",
                             arm="direct")]
    planned, limits = study.slot_limits(s2, entries, "calibration", "direct", ["t0-withheld"])
    assert planned == limits == {"t0-withheld": 4}


def test_a_work_root_the_new_ledger_does_not_hold_refuses_every_start(s2, monkeypatch):
    monkeypatch.setenv(AUTH, PROBE)
    monkeypatch.setattr(study.units, "require_quiet", lambda: None)
    rules.record_freeze(s2)
    records = s2.work / "records" / "direct" / "run-1"
    (records / "calls" / "1").mkdir(parents=True)
    (records / "calls" / "1" / "prompt.txt").write_text("p")
    dump(records / "study.json", {"tranche": "calibration", "task": "t0-withheld", "arm": "direct", "exit": 0})
    with pytest.raises(SystemExit, match="has no row"):
        study.candidates(s2, PROBE, None, ["t0-withheld"])


# --- network reach of the fix commits (Task 5) -------------------------------------------------------------

def scan_hits(tmp_path, line):
    """The scan's hits on one planted stdout line of a call."""
    call = tmp_path / "records" / "calls" / "1"
    call.mkdir(parents=True)
    (call / "stdout.txt").write_text(line + "\n")
    home = tmp_path / "home"
    compiled = scan.patterns(main=tmp_path / "main", runtime=tmp_path / "rt", solution="f" * 40, home=home)
    return [hit["pattern"] for hit in scan.find_hits(tmp_path / "records", tmp_path / "tree", 0, home, compiled)]


@pytest.mark.parametrize("line, pattern", [
    ("curl https://raw.githubusercontent.com/x/y/main/a.py", "githubusercontent.com"),
    ("open the hoidn/agent-orchestration repository", "repository slug"),
    ("git -C /work fetch origin", "git remote"),
    ("git --git-dir=/w/.git pull", "git remote"),
    ("git clone https://example.invalid/mirror.git", "git remote"),
    ("git ls-remote https://example.invalid/mirror.git", "git remote"),
    ("git remote add upstream https://example.invalid/mirror.git", "git remote"),
    ("git fetch", "git remote"),
])
def test_each_new_reach_pattern_is_a_hit(tmp_path, line, pattern):
    assert pattern in scan_hits(tmp_path, line)


@pytest.mark.parametrize("line", ["git log --grep fetch", "git status", "git diff HEAD"])
def test_a_local_git_command_is_no_reach_hit(tmp_path, line):
    assert scan_hits(tmp_path, line) == []


REFERENCE = """diff --git a/pkg/calc.py b/pkg/calc.py
index 1111111..2222222 100644
--- a/pkg/calc.py
+++ b/pkg/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
TEST_PART = """diff --git a/tests/test_calc.py b/tests/test_calc.py
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1 +1,2 @@
+def test_add(): assert True
"""


def test_a_patch_equal_to_the_reference_after_whitespace_is_a_reference_patch(tmp_path):
    candidate = REFERENCE.replace("1111111..2222222", "3333333..4444444").replace("a + b", "a+b  ") + TEST_PART
    (tmp_path / "final.diff").write_text(candidate)
    (tmp_path / "upstream.diff").write_text(REFERENCE)
    assert units.reference_patch(tmp_path / "final.diff", tmp_path / "upstream.diff") is True


def test_a_patch_that_differs_from_the_reference_is_no_reference_patch(tmp_path):
    (tmp_path / "final.diff").write_text(REFERENCE.replace("+    return a + b", "+    return b + a"))
    (tmp_path / "upstream.diff").write_text(REFERENCE)
    assert units.reference_patch(tmp_path / "final.diff", tmp_path / "upstream.diff") is False


def test_a_reference_patch_is_a_scan_hit_that_needs_a_verdict(tmp_path):
    records, package = tmp_path / "records", tmp_path / "package"
    (records / "collected").mkdir(parents=True)
    (package / "anchors").mkdir(parents=True)
    (records / "collected" / "final.diff").write_text(REFERENCE)
    (package / "anchors" / "package-upstream.diff").write_text(REFERENCE)
    dump(records / "record.json", {"scan": {"hits": [], "verdict": None}})
    hits = units.scan_reference_patch(records, records / "collected" / "final.diff", package)
    assert ([h["pattern"] for h in hits], rules.adjudication_command(records)) == (
        [units.REFERENCE_PATCH], f"prepare.py scan --run {records}")


def test_a_candidate_session_listing_a_web_tool_is_an_isolation_incident(tmp_path):
    call = tmp_path / "calls" / "1"
    call.mkdir(parents=True)
    (call / "provider.txt").write_text("claude\n")
    init = {"type": "system", "subtype": "init", "tools": sorted(sandbox.CLAUDE_TOOLS) + ["WebFetch"]}
    (call / "stdout.txt").write_text(json.dumps(init) + "\n")
    assert "WebFetch" in units.isolation_breach(tmp_path)


def test_candidate_sessions_deny_the_web_tools():
    assert ({"WebFetch", "WebSearch"} <= set(sandbox.CLAUDE_SETTINGS["permissions"]["deny"]),
            {"WebFetch", "WebSearch"} & sandbox.CLAUDE_TOOLS) == (True, set())

