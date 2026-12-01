"""The second seed-set study (plan `docs/plans/2026-11-30-seed-set-study-2-plan.md`): its ledger and roots beside the
first study's frozen records, its caps and order, the arm-separation probe's pairs, and its probe runs kept out of
the calibration (Task 1); the network reach of the fix commits (Task 5); the arm-probe readout (Task 12) and the
review's rulings. No provider is called: launches are replaced by a recorder, and the real-CLI check's step runs a
stand-in CLI on a closed PATH."""

import json
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from experiments.compare import sandbox, scan
from experiments.compare.repos import dump, sha256_file
from experiments.seed_set import layout, rules, spend, study, units
from tests.agent_session_shims import closed_path
from tests.experiments.compare_harness_support import (
    OUTSIDE_SANDBOX_MOUNTS, open_up, skip_without_sandbox, write_test_sandbox_config,
)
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
                   "form": "in_tree", "rank": "ff", "draw": "smoke"}]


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


def test_the_roots_no_command_reaches_are_the_first_studys():
    assert study.FIRST_STUDY == tuple(Path(f"/home/ollie/seedset-{name}") for name in ("rt", "work", "pools"))


COMMANDS = [["readout"], ["summarize", "--kind", "first", "t0"], ["arm-probe-readout"], ["stage-count"],
            ["candidates", "--tranche", PROBE, "t0"], ["pool", "--tranche", "calibration", "--kind", "first", "t0"]]


@pytest.mark.parametrize("command", COMMANDS, ids=lambda c: c[0])
@pytest.mark.parametrize("option, below", [("--runtime", ""), ("--work", "records/direct"), ("--pools", "t0/first")])
def test_no_command_reaches_a_root_of_the_first_study(tmp_path, monkeypatch, command, option, below):
    """The first study's roots are replaced by stand-ins here, so that no run of this test (before the guard
    existed, too) can reach the real ones."""
    first = tuple(tmp_path / "first" / name for name in ("rt", "work", "pools"))
    monkeypatch.setattr(study, "FIRST_STUDY", first)
    roots = {"--runtime": tmp_path / "rt", "--work": tmp_path / "work", "--pools": tmp_path / "pools"}
    roots[option] = first[list(roots).index(option)] / below
    with pytest.raises(SystemExit, match="the first study's roots"):
        study.main([arg for pair in roots.items() for arg in map(str, pair)] + command)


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


def test_a_probe_task_waits_for_every_earlier_task_to_settle(recorded):
    s2, _ = recorded
    spend.reserve(s2.ledger, PROBE, "candidate", H, 1, "/w/direct/t0", env(PROBE), price=P, task="t0-withheld",
                  arm="direct")
    spend.record(s2.ledger, "settle", unit="/w/direct/t0", usd=0.1)  # t0's Sonnet run not settled
    with pytest.raises(SystemExit, match="waits for the earlier tasks"):
        study.candidates(s2, PROBE, None, ["t1-withheld"])


def test_a_probe_task_starts_once_every_earlier_task_settled(recorded):
    s2, together = recorded
    for arm, model in (("direct", H), ("direct_sonnet", S)):
        spend.reserve(s2.ledger, PROBE, "candidate", model, 1, f"/w/{arm}/t0", env(PROBE), price=P, task="t0-withheld",
                      arm=arm)
        spend.record(s2.ledger, "settle", unit=f"/w/{arm}/t0", usd=0.1)
    study.candidates(s2, PROBE, None, ["t1-withheld"])
    assert max(together, key=len) == ["direct", "direct_sonnet"]


def committed(s2, usd):
    """Three settled probe starts of a task outside the draw's order, `usd` in all (the fixture's ceiling: USD 40)."""
    for k in range(3):
        spend.reserve(s2.ledger, PROBE, "candidate", H, 1, f"/w/elsewhere-{k}", env(PROBE), price=P, task="x",
                      arm="direct")
        spend.record(s2.ledger, "settle", unit=f"/w/elsewhere-{k}", usd=usd / 3)


def test_a_pair_starts_nothing_when_only_one_runs_worst_case_fits_the_ceiling(recorded):
    """Review ruling 3: with USD 38.9 committed, Sonnet's 1.00 or Haiku's 0.25 fits the USD 40 ceiling alone, the
    pair's 1.25 does not: neither run starts."""
    s2, together = recorded
    committed(s2, 38.9)
    with pytest.raises(SystemExit, match="priced ceiling"):
        study.candidates(s2, PROBE, None, ["t0-withheld"])
    assert (together, [r for r in spend.starts(spend.rows(s2.ledger)) if r.get("task") == "t0-withheld"]) == ([], [])


def test_a_pair_starts_when_both_worst_cases_fit_the_ceiling(recorded):
    s2, together = recorded
    committed(s2, 38.75)
    study.candidates(s2, PROBE, None, ["t0-withheld"])
    assert max(together, key=len) == ["direct", "direct_sonnet"]


@pytest.mark.parametrize("verdict", ["pass", "miss", "incomplete"])
def test_no_probe_start_after_the_probe_readout(recorded, verdict):
    """Review ruling 4: once an `arm_probe` event is recorded, whatever its verdict, every further probe start
    refuses."""
    s2, together = recorded
    spend.record(s2.ledger, PROBE, verdict=verdict)
    with pytest.raises(SystemExit, match="readout is recorded"):
        study.candidates(s2, PROBE, None, ["t0-withheld"])
    assert together == []


def test_the_probe_runs_its_sixteen_tasks_in_rank_order_from_the_draw(s2):
    assert layout.tranche_tasks(s2, PROBE) == ["t0-withheld", "t1-withheld"]


def test_the_smoke_runs_the_check_withheld_package_of_the_row_the_draw_names_smoke(s2):
    assert layout.tranche_tasks(s2, "smoke") == ["s-withheld"]


def test_the_anchors_cover_the_packages_of_the_draw_and_the_smoke():
    from experiments.seed_set import anchors
    assert anchors.packages(rows()) == ["t0-withheld", "t1-withheld", "t2-withheld", "s-withheld"]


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


def test_no_smoke_before_a_passing_probe_whatever_the_caps(s2, monkeypatch):
    monkeypatch.setattr(spend, "CAPS", {k: v for k, v in spend.CAPS.items() if k != PROBE})
    rules.record_freeze(s2)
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


def test_the_calibration_readout_lists_a_reference_patch(s2):
    runs = probe_and_calibration_runs(s2)
    run = Path(runs["calibration"][0])
    dump(run / "study.json", json.loads((run / "study.json").read_text()) | {"reference_patch": True})
    s2.results.mkdir(parents=True)
    dump(s2.results / layout.CHOSEN, {"tasks": [{"id": "t0-withheld", "rung": "T3w"}]})
    report = study.write_readout(s2)
    assert (report["reference_patches"], str(run) in (s2.results / "readout.md").read_text()) == ([str(run)], True)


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


def test_a_reference_patch_is_flagged_and_is_no_scan_hit_that_needs_a_verdict(tmp_path):
    records, package = tmp_path / "records", tmp_path / "package"
    (records / "collected").mkdir(parents=True)
    (package / "anchors").mkdir(parents=True)
    (records / "collected" / "final.diff").write_text(REFERENCE)
    (package / "anchors" / "package-upstream.diff").write_text(REFERENCE)
    dump(records / "record.json", {"scan": {"hits": [], "verdict": None}})
    assert (units.is_reference_patch(records / "collected" / "final.diff", package),
            rules.adjudication_command(records)) == (True, None)


def web_session(records, declaration):
    """A unit's records whose one Claude call's init event lists WebFetch, under the sandbox `declaration`."""
    call = records / "calls" / "1"
    call.mkdir(parents=True)
    (call / "provider.txt").write_text("claude\n")
    init = {"type": "system", "subtype": "init", "tools": sorted(sandbox.CLAUDE_TOOLS - {"WebSearch"})}
    (call / "stdout.txt").write_text(json.dumps(init) + "\n")
    dump(records / "sandbox.json", declaration)
    return records


def test_a_study_two_session_listing_a_web_tool_is_an_isolation_incident(tmp_path):
    assert "WebFetch" in units.isolation_breach(web_session(tmp_path, {"deny_web": True}))


def test_another_kits_session_listing_a_web_tool_is_no_incident_as_before(tmp_path):
    assert units.isolation_breach(web_session(tmp_path, {})) is None


def test_a_unit_that_opts_in_denies_the_web_tools():
    data = {"deny_web": True}
    assert (set(sandbox.WEB_TOOLS) <= set(sandbox.managed_settings(data)["permissions"]["deny"]),
            set(sandbox.WEB_TOOLS) & sandbox.allowed_tools(data)) == (True, set())


def test_a_unit_without_the_opt_in_keeps_the_web_tools_as_before():
    assert (sandbox.managed_settings({}), set(sandbox.WEB_TOOLS) & set(sandbox.CLAUDE_SETTINGS["permissions"]["deny"]),
            set(sandbox.WEB_TOOLS) <= sandbox.allowed_tools({})) == (sandbox.CLAUDE_SETTINGS, set(), True)


# --- the real-CLI check of the allowlist, a guarded rehearsal step (review ruling 12) -----------------------

INIT_STAND_IN = """#!{python} -I
import json, socket, sys, time
sys.stdin.read()
try:
    socket.create_connection(("1.1.1.1", 443), 3)
    network = True
except OSError:
    network = False
print(json.dumps({{"type": "system", "subtype": "init", "tools": {tools}, "network": network}}), flush=True)
time.sleep(60)
"""


@pytest.fixture
def init_check_root():
    """A new root outside /tmp (the sandbox replaces /tmp), removed afterwards."""
    skip_without_sandbox()
    OUTSIDE_SANDBOX_MOUNTS.mkdir(parents=True, exist_ok=True)
    root = OUTSIDE_SANDBOX_MOUNTS / f"init-check-{secrets.token_hex(6)}"
    yield root
    if root.exists():
        open_up(root)
        shutil.rmtree(root)


def stand_in_cli(tmp_path, root, tools):
    """A stand-in CLI (both names) whose session prints one init event listing `tools` and whether it reached the
    network, then waits a minute; it lies in ROOT/bin, outside /tmp, as the pinned CLI does (the sandbox replaces
    /tmp). Returns it and the environment that resolves it, with an empty HOME (no login to copy)."""
    fakebin = root / "bin"
    fakebin.mkdir(parents=True)
    for name in ("claude", "codex"):
        (fakebin / name).write_text(INIT_STAND_IN.format(python=sys.executable, tools=json.dumps(tools)))
        (fakebin / name).chmod(0o755)
    (tmp_path / "home").mkdir()
    return fakebin / "claude", {"PATH": closed_path(), "HOME": str(tmp_path / "home"),
                                "COMPARE_SANDBOX": str(write_test_sandbox_config(fakebin, tmp_path / "deps.json"))}


def test_the_init_check_stops_a_session_without_network_at_its_first_init_event(tmp_path, init_check_root):
    from experiments.seed_set import rehearsal
    cli, environment = stand_in_cli(tmp_path, init_check_root, sorted(sandbox.allowed_tools({"deny_web": True})))
    start = time.monotonic()
    out = rehearsal.cli_init_check(init_check_root, "the ledger row of the approval", cli, environment)
    assert (out["foreign"], out["web_tools_listed"], out["init"]["network"], time.monotonic() - start < 50) == (
        [], [], False, True)


def test_the_init_check_refuses_a_session_that_lists_a_web_tool(tmp_path, init_check_root):
    from experiments.seed_set import rehearsal
    tools = sorted(sandbox.allowed_tools({"deny_web": True}) | {"WebFetch"})
    cli, environment = stand_in_cli(tmp_path, init_check_root, tools)
    with pytest.raises(SystemExit, match="does not hold"):
        rehearsal.cli_init_check(init_check_root, "the ledger row of the approval", cli, environment)


def test_the_init_check_runs_only_with_an_approval(tmp_path):
    from experiments.seed_set import rehearsal
    with pytest.raises(SystemExit, match="--approval"):
        rehearsal.cli_init_check(tmp_path / "root", "", tmp_path / "claude")


# --- the arm-probe readout (Task 12) -----------------------------------------------------------------------

@pytest.fixture
def p16(tmp_path, monkeypatch):
    """A frozen study whose draw holds 16 probe tasks and 4 calibration-only tasks (t0 to t19 in rank order)."""
    runtime = tmp_path / "runtime"
    tasks = committed_runtime(runtime, rows(probe=16, calibration=4))
    monkeypatch.setattr(rules, "loaded_elsewhere", lambda runtime: [])
    criterion = tmp_path / "judge-calibration.json"
    criterion.write_text(json.dumps({"judges": [H, S], "rubric": layout.RUBRIC}))
    out = layout.Study(runtime, tmp_path / "work", tmp_path / "pools", tmp_path / "results", tasks, criterion,
                       tmp_path / "state")
    write_frozen_criterion(out)
    rules.record_freeze(out)
    return out


def settled(s, task, arm, passed=True, **facts):
    """A settled arm-probe run of `task` by `arm` whose hidden set passed or not; returns its records."""
    k = len(list(s.work.glob("records/*/run-*")))
    records = s.work / "records" / arm / f"run-{k}"
    records.mkdir(parents=True)
    dump(records / "record.json", {"scan": {"hits": [], "verdict": None}, "wall_clock_sec": 60.0})
    hidden = {"passed": passed, "failing": [] if passed else ["tests/t.py::test_a"]}
    dump(records / "study.json", {"tranche": PROBE, "task": f"t{task}-withheld", "arm": arm,
                                  "model": S if arm == "direct_sonnet" else H, "calls": 1, "outcome": "completed",
                                  "scan_hits": 0, "tokens": 1000, "hidden": hidden, **facts})
    return records


def probe_world(s, sonnet, haiku, pairs=16, upto=16):
    """The probe slots of the first `upto` tasks settled: Sonnet passes on the first `sonnet` tasks and Haiku on the
    first `haiku`; the tasks from `pairs` on have an incident in their Haiku run (no complete pair)."""
    for t in range(upto):
        settled(s, t, "direct_sonnet", t < sonnet)
        settled(s, t, "direct", t < haiku, **({"incident": "provider: x"} if t >= pairs else {}))


def ledgered(s, records, usd):
    """The settled run `records`' start in the ledger and its settle event at `usd`."""
    facts = json.loads((records / "study.json").read_text())
    spend.reserve(s.ledger, PROBE, "candidate", facts["model"], 1, str(records), env(PROBE), price=P,
                  task=facts["task"], arm=facts["arm"])
    spend.record(s.ledger, "settle", unit=str(records), usd=usd)


def ceiling_world(s, usd):
    """Tasks t0 to t13 settled, every run's start and settle in the ledger at `usd`; t14 and t15 never started. The
    fixture's ceiling is USD 40 and a pair's worst case USD 1.25 (Sonnet 1.00, Haiku 0.25)."""
    probe_world(s, sonnet=8, haiku=2, upto=14)
    for records in sorted(s.work.glob("records/*/run-*")):
        ledgered(s, records, usd)


TAIL = [f"t{t}-withheld/{arm}" for t in (14, 15) for arm in ("direct", "direct_sonnet")]


def readout(s):
    from experiments.seed_set import probing
    return probing.arm_probe_readout(s)


@pytest.mark.parametrize("pairs", [12, 16])
def test_a_probe_passes_at_exactly_the_margin_and_writes_the_calibration_tasks(p16, pairs):
    probe_world(p16, sonnet=5, haiku=2, pairs=pairs)
    out = readout(p16)
    chosen = json.loads((p16.results / layout.CHOSEN).read_text())["tasks"]
    event = spend.latest(spend.rows(p16.ledger), "probe_readout")
    assert (out["verdict"], out["pairs"], out["sonnet_passes"] - out["haiku_passes"], [t["id"] for t in chosen],
            event["chosen_sha256"] == sha256_file(p16.results / layout.CHOSEN)) == (
        "pass", pairs, 3, [f"t{k}-withheld" for k in range(20)], True)


@pytest.mark.parametrize("pairs", [12, 16])
def test_a_probe_one_below_the_margin_is_a_miss_and_a_stop(p16, pairs):
    probe_world(p16, sonnet=5, haiku=3, pairs=pairs)
    out = readout(p16)
    assert (out["verdict"], spend.latest(spend.rows(p16.ledger), "stop") is not None,
            (p16.results / layout.CHOSEN).exists()) == ("miss", True, False)


def test_eleven_complete_pairs_are_incomplete_and_show_valid_run_counts_only(p16):
    probe_world(p16, sonnet=8, haiku=1, pairs=11)
    out = readout(p16)
    shown = json.dumps(out)
    assert (out["verdict"], out["valid_runs"], "passes" in shown, "passed" in shown,
            spend.latest(spend.rows(p16.ledger), "stop") is not None) == (
        "incomplete", {"direct": 11, "direct_sonnet": 16}, False, False, True)


def test_a_sonnet_floor_of_two_passes_is_too_hard_for_both_arms(p16):
    probe_world(p16, sonnet=2, haiku=0)
    out = readout(p16)
    assert (out["verdict"], "too hard for both arms" in spend.latest(spend.rows(p16.ledger), "stop")["reason"]) == (
        "too_hard", True)


@pytest.mark.parametrize("facts", [{"cut": {"text": "limit"}}, {"failure": {"code": "spend_cap_reached"}}])
def test_a_cut_run_or_one_stopped_at_its_cost_bound_is_invalid_and_voids_its_pair(p16, facts):
    for t in range(16):
        settled(p16, t, "direct_sonnet", t < 6, **(facts if t == 0 else {}))
        settled(p16, t, "direct", False)
    out = readout(p16)
    assert (out["pairs"], out["tasks"]["t0-withheld"]["direct_sonnet"]["valid"], out["sonnet_passes"]) == (15, False, 5)


def test_a_hidden_node_past_its_bound_fails_that_node_and_the_run_stays_valid(p16, monkeypatch):
    from experiments.seed_set import host
    probe_world(p16, sonnet=6, haiku=0)
    records = p16.work / "records" / "direct" / "run-1"  # t0's Haiku run, its hidden check not yet run
    facts = json.loads((records / "study.json").read_text())
    facts.pop("hidden")
    dump(records / "study.json", facts | {"final_patch": str(records / "final.diff")})
    monkeypatch.setattr(host, "hidden_check", lambda *a, **k: {"passed": False, "failing": ["slow node"]})
    out = readout(p16)
    assert (out["tasks"]["t0-withheld"]["direct"]["valid"], out["pairs"],
            json.loads((records / "study.json").read_text())["hidden"]["failing"]) == (True, 16, ["slow node"])


def test_an_unadjudicated_scan_hit_refuses_the_readout(p16):
    probe_world(p16, sonnet=6, haiku=0)
    records = p16.work / "records" / "direct_sonnet" / "run-0"
    dump(records / "record.json", {"scan": {"hits": [{"pattern": "github.com", "file": "x", "line": 1,
                                                      "text": "github.com"}], "verdict": None}})
    with pytest.raises(SystemExit, match="scan hits and no verdict"):
        readout(p16)
    assert spend.latest(spend.rows(p16.ledger), PROBE) is None


def without_first_haiku_run(s):
    run = s.work / "records" / "direct" / "run-1"  # t0's Haiku run
    for path in [run / "study.json", run / "record.json"]:
        path.unlink()
    run.rmdir()


def test_a_slot_neither_settled_nor_named_incomplete_refuses_the_readout(p16):
    probe_world(p16, sonnet=6, haiku=0)
    without_first_haiku_run(p16)
    with pytest.raises(SystemExit, match="neither settled nor named"):
        readout(p16)


def test_an_unstarted_slot_before_a_started_one_is_no_tail_and_cannot_be_named_incomplete(p16):
    from experiments.seed_set import probing
    probe_world(p16, sonnet=6, haiku=0)
    without_first_haiku_run(p16)
    with pytest.raises(SystemExit, match="no tail"):
        probing.arm_probe_readout(p16, incomplete=["t0-withheld/direct"], reason="the ceiling refused it")


def test_a_started_slot_not_settled_refuses_the_readout(p16):
    probe_world(p16, sonnet=6, haiku=0, upto=15)
    spend.reserve(p16.ledger, PROBE, "candidate", H, 1, "/w/t15", env(PROBE), price=P, task="t15-withheld",
                  arm="direct")
    with pytest.raises(SystemExit, match="not settled"):
        readout(p16)


def test_the_unstarted_tail_is_named_incomplete_once_the_ceiling_refuses_a_pair(p16):
    from experiments.seed_set import probing
    ceiling_world(p16, usd=1.4)  # 28 runs: USD 39.20 committed, plus a pair's 1.25 past 40
    out = probing.arm_probe_readout(p16, incomplete=TAIL, reason="the ceiling refused the next pair")
    assert (out["verdict"], out["pairs"], out["incomplete_slots"]) == ("pass", 14, TAIL)


def test_the_tail_named_incomplete_within_the_ceiling_refuses_the_readout(p16):
    from experiments.seed_set import probing
    ceiling_world(p16, usd=0.1)
    with pytest.raises(SystemExit, match="within the ceiling"):
        probing.arm_probe_readout(p16, incomplete=TAIL, reason="the ceiling refused the next pair")


@pytest.mark.parametrize("named", [TAIL[2:], TAIL + ["t0-withheld/direct"]], ids=["part", "more"])
def test_incomplete_names_exactly_the_slots_not_started(p16, named):
    from experiments.seed_set import probing
    ceiling_world(p16, usd=1.4)
    with pytest.raises(SystemExit, match="every slot not started"):
        probing.arm_probe_readout(p16, incomplete=named, reason="the ceiling refused the next pair")


def test_two_settled_runs_of_one_slot_refuse_the_readout(p16):
    probe_world(p16, sonnet=6, haiku=0)
    settled(p16, 0, "direct", False)
    with pytest.raises(SystemExit, match="two settled arm-probe runs"):
        readout(p16)


def unchecked(s, records):
    """`records`' run as settled before its hidden check: no hidden result, a final patch."""
    facts = json.loads((records / "study.json").read_text())
    facts.pop("hidden")
    dump(records / "study.json", facts | {"final_patch": str(records / "final.diff")})


def test_under_twelve_valid_pairs_before_the_hidden_checks_none_is_run(p16, monkeypatch):
    from experiments.seed_set import host
    probe_world(p16, sonnet=8, haiku=1, pairs=11)
    for records in p16.work.glob("records/*/run-*"):
        unchecked(p16, records)
    checked = []
    monkeypatch.setattr(host, "hidden_check", lambda *a, **k: checked.append(a) or {"passed": True, "failing": []})
    out = readout(p16)
    kept = [json.loads(path.read_text()) for path in p16.work.glob("records/*/run-*/study.json")]
    assert (out["verdict"], checked, [facts for facts in kept if "hidden" in facts]) == ("incomplete", [], [])


def test_a_hidden_check_past_its_backstop_that_leaves_eleven_pairs_shows_counts_only(p16, monkeypatch):
    from experiments.seed_set import host
    probe_world(p16, sonnet=8, haiku=1, pairs=12)
    unchecked(p16, p16.work / "records" / "direct" / "run-1")  # t0's Haiku run
    monkeypatch.setattr(host, "hidden_check", lambda *a, **k: {"passed": False, "failing": [], "timed_out": True})
    out = readout(p16)
    assert (out["verdict"], out["pairs"], "passe" in json.dumps(out)) == ("incomplete", 11, False)


def test_a_reference_patch_with_no_upheld_hit_counts_as_it_scores_and_is_listed(p16):
    probe_world(p16, sonnet=5, haiku=2)
    records = p16.work / "records" / "direct_sonnet" / "run-0"  # t0's Sonnet run, which passed
    dump(records / "study.json", json.loads((records / "study.json").read_text()) | {"reference_patch": True})
    out = readout(p16)
    assert (out["verdict"], out["sonnet_passes"], out["reference_patches"]) == (
        "pass", 5, ["t0-withheld/direct_sonnet"])


def test_the_arm_probe_readout_states_the_network_reach_limit(p16):
    from experiments.seed_set import readout as calibration_readout
    probe_world(p16, sonnet=5, haiku=2)
    assert readout(p16)["limits"] == [calibration_readout.NETWORK_LIMIT]


def test_the_calibration_readout_states_the_network_reach_limit_and_no_unverified_publicity():
    from experiments.seed_set import readout as calibration_readout
    assert (calibration_readout.NETWORK_LIMIT in calibration_readout.LIMITS,
            [line for line in calibration_readout.LIMITS if "unverified" in line]) == (True, [])


def test_a_second_readout_after_an_outcome_refuses(p16):
    probe_world(p16, sonnet=5, haiku=2)
    readout(p16)
    with pytest.raises(SystemExit, match="final"):
        readout(p16)


def test_the_command_line_runs_the_arm_probe_readout(p16, monkeypatch, tmp_path):
    probe_world(p16, sonnet=5, haiku=2)
    monkeypatch.setattr(study, "study_of", lambda a: p16)  # the fixture's study, whatever the default paths
    study.main(["arm-probe-readout"])
    assert spend.latest(spend.rows(p16.ledger), PROBE)["verdict"] == "pass"
