"""The proposer smoke's kit (experiments/harness_evolution/proposer): the mutator program, the frozen inputs, the
launcher's approval guard, caps, ceiling, pauses and stops, and the read-out, rehearsed through `run_proposer.sh` on
stand-in authors (`standin.py` installed as `claude`, `codex` and `agy` on `closed_path(...)`, by
`rehearsal.scenario`). No provider is called."""

import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.compare.repos import load
from experiments.ft1.stage_a import Refused, events, record, rows
from experiments.harness_evolution.proposer import rehearsal, smoke

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / "experiments" / "harness_evolution" / "proposer"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The rehearsal runtime (this checkout's HEAD with the working tree's kit committed), frozen inputs of two sets,
    and the first5 stand-in plan with the settle each job must reach."""
    root = tmp_path_factory.mktemp("hevo-proposer")
    runtime, commit = rehearsal.runtime_of(root)
    smoke.build_inputs(root / "inputs-src", sets=2)
    plan, expected = rehearsal.first5_plan()
    return SimpleNamespace(root=root, runtime=runtime, commit=commit, inputs=root / "inputs-src" / "inputs",
                           plan=plan, expected=expected)


def launched(built, root, jobs, *args, quota=90, plan_text=None):
    ns = rehearsal.scenario(root, built.runtime, built.inputs, {"jobs": jobs, "quota": quota},
                            rehearsal.approved(built.commit) if plan_text is None else plan_text)
    return ns, rehearsal.launch(ns, "--scope", "first5", *args)


def started(ns):
    return sorted(events(rows(ns.ledger), "start"))


def settled(ns):
    return events(rows(ns.ledger), "settle")


@pytest.fixture(scope="module")
def first5(built):
    ns = rehearsal.scenario(built.root / "first5", built.runtime, built.inputs, built.plan,
                            rehearsal.approved(built.commit))
    return ns, rehearsal.launch(ns, "--scope", "first5")


# --- the program and the inputs -----------------------------------------------------------------------------------

@pytest.mark.parametrize("cli", ["claude", "codex", "agy"])
def test_the_mutator_compiles_with_each_authors_provider_binding(tmp_path, cli):
    (tmp_path / "mutator.orc").write_bytes((KIT / "mutator.orc").read_bytes())
    (tmp_path / "providers.json").write_bytes((KIT / f"providers.{cli}.json").read_bytes())
    done = subprocess.run([sys.executable, "-m", "orchestrator", "compile", "mutator.orc", "--entry-workflow",
                           "mutator::run", "--source-root", ".", "--provider-externs-file", "providers.json"],
                          cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(REPO)})
    assert done.returncode == 0, done.stderr


def test_two_builds_of_the_inputs_give_the_same_files(built, tmp_path):
    smoke.build_inputs(tmp_path, sets=1)
    first = load(built.inputs / "manifest.json")["files"]
    assert load(tmp_path / "inputs" / "manifest.json")["files"] == {k: v for k, v in first.items() if "/0/" in k}


# --- the first5 rehearsal -----------------------------------------------------------------------------------------

def test_a_first5_rehearsal_settles_every_job_with_its_planned_status_compile_and_digest(built, first5):
    ns, done = first5
    found = {cell: {"status": row["status"], "compile": row.get("compile"), "digest": row.get("digest"),
                    "kind": built.expected[cell]["kind"]} for cell, row in settled(ns).items()}
    assert (done["exit"], found) == (0, built.expected), done["stderr"]


def test_every_rehearsed_job_has_a_positive_priced_cost(first5):
    ns, _ = first5
    assert all(row["metering"] == "complete" and row["usd"] > 0 for row in settled(ns).values())


def test_a_carbon_call_is_priced_by_its_declared_row_and_the_others_by_the_reported_model(first5):
    ns, _ = first5
    found = {row["author"]: (row["priced_by"], tuple(row["declared_for"])) for row in settled(ns).values()}
    assert found == {"opus": ("reported_model", ()), "astra": ("reported_model", ()),
                     "carbon": ("declared_row", ("gemini-4-carbon-high",)), "haiku": ("reported_model", ()),
                     "luna": ("reported_model", ())}


def test_no_credential_like_variable_reaches_the_launch(first5):
    ns, _ = first5
    launch = next(row for row in rows(ns.ledger) if row["event"] == "launch")
    assert not [name for name in launch["environment"] + launch["child_environment"] if smoke.SECRET.search(name)]


def test_the_readout_counts_parents_neighbourhood_and_novel_proposals(first5):
    ns, _ = first5
    found = smoke.readout(ns.work, ns.ledger)
    keys = ("compiled", "equal_to_parent", "in_neighbourhood", "novel", "novel_distinct", "novel_distinct_unique")
    counts = {author: tuple(row[key] for key in keys) for author, row in found["authors"].items()}
    # rehearsal.FIRST5: opus's and carbon's novel proposal is the same changed prompt of candidates_select
    assert (counts, found["novel_distinct_all"]) == ({"opus": (4, 2, 3, 1, 1, 0), "astra": (4, 1, 2, 2, 2, 2),
                                                      "carbon": (4, 2, 3, 1, 1, 0), "haiku": (2, 2, 2, 0, 0, 0),
                                                      "luna": (5, 2, 4, 1, 1, 1)}, 4)


def test_the_readout_names_what_a_novel_proposal_holds_that_its_parent_does_not(first5):
    ns, _ = first5
    found = {p["id"]: p["features"] for p in smoke.readout(ns.work, ns.ledger)["proposals"] if p.get("features")}
    assert (found["astra/01"]["new_forms"], found["astra/01"]["declarations_added"],
            found["astra/05"]["prompts_changed"]) == ([">"], ["defrecord Signal"], ["implement"])


# --- refusals before any start ------------------------------------------------------------------------------------

@pytest.mark.parametrize("variant", ["no approval row", "other caps", "a stop row"])
def test_a_launch_is_refused_before_any_start(built, tmp_path, variant):
    approved = rehearsal.approved(built.commit)
    plan_text = {"no approval row": (REPO / smoke.PLAN).read_text(),
                 "other caps": approved.replace(smoke.caps_text("first5"), smoke.caps_text("first5").replace(
                     "opus:5", "opus:6")),
                 "a stop row": approved + "| 2026-12-10 | STOP hevo-e1 | rehearsal |\n"}[variant]
    ns, done = launched(built, tmp_path / "s", {}, plan_text=plan_text)
    assert (done["exit"], started(ns)) == (5, []), done["stderr"]


def test_a_credential_like_variable_in_the_environment_refuses_the_run(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HEVO_REHEARSAL_API_TOKEN", "not-a-token")
    code = smoke.main(["run", "--runtime", str(REPO), "--work", str(tmp_path / "work"), "--scope", "first5",
                       "--mode", "rehearsal", "--plan", str(tmp_path / "plan.md")])
    assert (code, (tmp_path / ".local").exists()) == (5, False)


def test_the_launcher_refuses_a_paid_run_without_the_spend_switch(tmp_path):
    done = subprocess.run([str(KIT / "run_proposer.sh"), str(REPO), str(tmp_path / "work"), "--scope", "first5"],
                          capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "HEVO_PYTHON": sys.executable})
    assert (done.returncode, (tmp_path / "work").exists()) == (3, False)


# --- caps, ceiling, never twice -----------------------------------------------------------------------------------

def job(cell):
    return next(j for j in smoke.jobs() if j["id"] == cell)


def test_the_call_cap_refuses_the_start_that_would_pass_it(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    for n in range(1, 6):
        smoke.reserve(ledger, "first5", job(f"luna/{n:02d}"))
        record(ledger, "settle", cell=f"luna/{n:02d}", author="luna", status="ok", usd=0.01)
    with pytest.raises(Refused, match="cap"):
        smoke.reserve(ledger, "first5", job("luna/06"))


def test_the_ceiling_refuses_the_start_that_would_pass_it(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    smoke.reserve(ledger, "first5", job("opus/01"))
    record(ledger, "settle", cell="opus/01", author="opus", status="ok", usd=18.5)
    with pytest.raises(Refused, match="ceiling"):
        smoke.reserve(ledger, "first5", job("astra/01"))


def test_a_job_never_starts_twice(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    smoke.reserve(ledger, "first5", job("haiku/01"))
    with pytest.raises(Refused, match="no job runs twice"):
        smoke.reserve(ledger, "first5", job("haiku/01"))


# --- pauses and stops, rehearsed ----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def limited(built):
    """`--only opus`, opus/01's stand-in answering with a usage limit; then a launch with --after-limit."""
    ns, first = launched(built, built.root / "limited", {"opus/01": {"limit": True}}, "--only", "opus")
    first |= {"started": started(ns), "settled": {cell: row["status"] for cell, row in settled(ns).items()}}
    second = rehearsal.launch(ns, "--scope", "first5", "--only", "opus", "--after-limit", "rehearsal: lifted")
    return first, second, ns


def test_a_usage_limit_cuts_its_job_and_pauses_every_later_start(limited):
    first, _, _ = limited
    assert (first["exit"], first["started"], first["settled"]) == (4, ["opus/01"], {"opus/01": "cut"})


def test_after_the_limit_the_rest_runs_and_the_cut_job_never_runs_again(limited):
    _, second, ns = limited
    starts = [row["cell"] for row in rows(ns.ledger) if row["event"] == "start"]
    assert (second["exit"], sorted(starts)) == (0, [f"opus/{n:02d}" for n in range(1, 6)])


@pytest.fixture(scope="module")
def halted(built):
    """`--only carbon haiku luna`, the stand-in Gemini quota at 10%, haiku/01 to haiku/03 failing (metered), luna/05
    failing without any output (unmetered)."""
    jobs = {f"haiku/{n:02d}": {"exit": 3} for n in range(1, 4)} | {"luna/05": {"crash": True}}
    return launched(built, built.root / "halted", jobs, "--only", "carbon", "haiku", "luna", quota=10)


def author_stops(ns):
    return {row["author"]: row for row in rows(ns.ledger) if row["event"] == "stop_author"}


def test_three_errors_in_a_row_end_that_authors_part_only(halted):
    ns, done = halted
    others = [cell for cell in started(ns) if not cell.startswith("carbon")]
    assert (done["exit"], others, author_stops(ns)["haiku"]["reason"]) == (
        0, [f"haiku/{n:02d}" for n in range(1, 4)] + [f"luna/{n:02d}" for n in range(1, 6)],
        "3 error or timeout jobs in a row")


def test_a_failed_call_without_usage_counts_at_its_reservation_and_stops_nothing(halted):
    ns, _ = halted
    row = settled(ns)["luna/05"]
    stops = [entry for entry in rows(ns.ledger) if entry["event"] == "stop"]
    assert (row["status"], row["metering"], row["usd"], stops) == ("error", "unmetered", 0.3, [])


def test_a_call_that_ended_normally_without_usage_stops_the_tranche(built, tmp_path):
    ns, done = launched(built, tmp_path / "s", {"astra/01": {"silent": True}}, "--only", "astra")
    reasons = [row["reason"] for row in rows(ns.ledger) if row["event"] == "stop"]
    assert (done["exit"], started(ns), len(reasons), "without complete usage" in reasons[0]) == (
        5, ["astra/01"], 1, True)


def test_a_usage_record_naming_a_fable_model_stops_the_tranche(built, tmp_path):
    ns, done = launched(built, tmp_path / "s", {"opus/01": {"model": "claude-fable-5-2"}}, "--only", "opus")
    reasons = [row["reason"] for row in rows(ns.ledger) if row["event"] == "stop"]
    assert (done["exit"], started(ns), any("fable" in reason for reason in reasons)) == (5, ["opus/01"], True)


def test_the_readout_fails_when_a_record_holds_a_fable_model(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    record(ledger, "settle", cell="opus/01", author="opus", status="ok", usd=0.1,
           models={"served": ["claude-fable-5-2"], "requested": ["claude-opus-5-5"]})
    with pytest.raises(SystemExit, match="fable"):
        smoke.readout(tmp_path, ledger)


def test_a_gemini_quota_below_the_floor_ends_carbons_part_only(halted):
    ns, _ = halted
    carbon = [cell for cell in started(ns) if cell.startswith("carbon")]
    assert (carbon, author_stops(ns)["carbon"]["reading"]["remaining"]) == ([], {"Weekly": 10.0, "Five Hour": 10.0})


# --- the wall-clock guard -----------------------------------------------------------------------------------------

def alive(pid):
    stat = Path(f"/proc/{pid}/stat")
    try:
        return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def test_the_wall_clock_guard_kills_the_runs_whole_tree_including_a_child_in_its_own_session(tmp_path):
    (tmp_path / "ws").mkdir()
    script = ("import subprocess, sys, time\n"
              "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'],\n"
              "                         start_new_session=True)\n"
              "open('child.pid', 'w').write(str(child.pid))\ntime.sleep(120)\n")
    _, killed = smoke.launch([sys.executable, "-c", script], tmp_path, {"PATH": "/usr/bin:/bin"}, limit_sec=3)
    pid = int((tmp_path / "ws" / "child.pid").read_text())
    deadline = time.monotonic() + 10
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert (killed, alive(pid)) == (True, False)
