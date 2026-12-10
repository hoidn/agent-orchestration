"""Runner gates and evidence, without provider calls or an actual family freeze."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.seed_select import run as kit


def observed(ledger, cell, passed=True, **kwargs):
    return kit.record(ledger, "settle", cell=cell, status="observed", passed=passed,
                      usd=0.01, tokens={"input": 1}, usd_missing=[], **kwargs)


L3_REF = "refs/heads/pivot/plan-apply-l3"
L3_TASKS = "experiments/plan_apply_check/l3/tasks.json"


def published_l3_repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    kit.git(repo, "init", "-q")
    kit.git(repo, "switch", "-qc", "pivot/plan-apply-l3")
    kit.git(repo, "config", "user.name", "seed select test")
    kit.git(repo, "config", "user.email", "seed-select@example.invalid")
    monkeypatch.setattr(kit, "CHECKOUT", repo)
    monkeypatch.setattr(kit, "L3", repo / "experiments/plan_apply_check/l3")
    monkeypatch.setattr(kit, "FAMILY", tmp_path / "family.json")
    monkeypatch.setattr(kit, "SECOND_FAMILY", tmp_path / "second_family.json", raising=False)
    return repo


def commit_published_tasks(repo, tasks, published_at, package_contents=None, ft1_oracle=None):
    l3 = repo / "experiments/plan_apply_check/l3"
    l3.mkdir(parents=True, exist_ok=True)
    (l3 / "tasks.json").write_text(json.dumps({"tasks": tasks}, indent=2) + "\n")
    rows = []
    oracle = {}
    for task in tasks:
        package = l3 / "tasks" / task
        package.mkdir(parents=True, exist_ok=True)
        content = (package_contents or {}).get(task, f"tests/test_{task}.py::test_hidden\n")
        (package / "hidden_tests.txt").write_text(content)
        package_digest = hashlib.sha256("".join(
            f"{path.relative_to(package).as_posix()}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n"
            for path in sorted(p for p in package.rglob("*") if p.is_file())
        ).encode()).hexdigest()
        oracle[task] = {"passed": True, "sha256": package_digest,
                        "expected_base_failing": [f"tests/test_{task}.py::test_hidden"]}
        rows.append({"withheld_id": task, "tier": "T1"})
    (l3 / "mined.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (l3 / "oracle.json").write_text(json.dumps(oracle, sort_keys=True) + "\n")
    ft1 = repo / "experiments/ft1/oracle.json"
    ft1.parent.mkdir(parents=True, exist_ok=True)
    ft1.write_text(json.dumps({"tasks": ft1_oracle or {}}, sort_keys=True) + "\n")
    kit.git(repo, "add", "-A")
    when = datetime.fromtimestamp(published_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
    kit.git(repo, "commit", "--allow-empty", "-qm", "publish L3 tasks",
            env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    return kit.git(repo, "rev-parse", L3_REF)


@pytest.mark.parametrize("passes", [(True, True, None), (False, False, None)])
def test_void_screen_does_not_establish_a_unanimous_extreme(tmp_path, passes):
    ledger = tmp_path / "ledger"
    for name, value in zip(("s2/t/direct_luna/0", "s4/t/direct_haiku/0", "s4/t/direct_haiku/1"), passes):
        if value is not None:
            observed(ledger, name, value)
        else:
            kit.record(ledger, "settle", cell=name, status="incident", passed=None, usd=0.5)
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["band"].startswith("in band")


def test_dynamic_sonnet_cell_remains_in_readout_after_it_settles(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit, "calibration", lambda tasks: [])
    for name in ("s2/t/direct_luna/0", "s4/t/direct_haiku/0", "s4/t/direct_haiku/1"):
        observed(ledger, name, False)
    observed(ledger, "s4/t/direct_sonnet/0")
    found = kit.readout(ledger, "s4", ["t"])
    assert found["programs"]["direct_sonnet"]["observed"] == 1


def test_s4_wide_failure_rate_counts_only_checked_haiku_finals_on_band_tasks(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit, "calibration", lambda tasks: [])
    tasks = ["mixed", "void", "easy", "unfinished"]
    for task in tasks:
        observed(ledger, f"s2/{task}/direct_luna/0", passed=task == "easy")
        observed(ledger, f"s4/{task}/direct_haiku/0", passed=True, wide_check_passed=True)
    observed(ledger, "s4/mixed/direct_haiku/1", passed=False, wide_check_passed=False)
    observed(ledger, "s4/easy/direct_haiku/1", passed=True, wide_check_passed=True)
    kit.record(ledger, "settle", cell="s4/void/direct_haiku/1", status="cut", passed=None, usd=0.5)
    report = kit.readout(ledger, "s4", tasks)
    assert report["band_wide_check"] == {"tasks": 2, "scheduled": 4, "checked": 3,
                                          "failed": 1, "failure_rate": 1 / 3}
    assert "1/3" in kit.markdown(report)
    assert kit.readout(ledger, "s4", ["easy"])["band_wide_check"]["failure_rate"] is None


@pytest.mark.parametrize("kind", ["empty", "partial", "cut", "missing_meter"])
def test_smoke_requires_every_observation_with_complete_metering(tmp_path, kind):
    ledger = tmp_path / "ledger"
    ctx = SimpleNamespace(ledger=ledger, tasks=[kit.SMOKE])
    names = ["s1/4618696441-withheld/direct_luna/0", "s1/4618696441-withheld/check_repair_luna/0"]
    if kind != "empty":
        observed(ledger, names[0])
    if kind == "cut":
        kit.record(ledger, "settle", cell=names[1], status="cut", passed=None, usd=1.5)
    if kind == "missing_meter":
        kit.record(ledger, "settle", cell=names[1], status="observed", passed=False, tokens=None, usd=0)
    assert kit.wiring_gate(ctx, "s1") is False


def test_stage_dependencies_require_complete_smoke(tmp_path):
    ledger = tmp_path / "ledger"
    with pytest.raises(SystemExit, match="s1"):
        kit.require_prior(ledger, "s2", ["t"])
    observed(ledger, "s1/4618696441-withheld/direct_luna/0")
    observed(ledger, "s1/4618696441-withheld/check_repair_luna/0")
    kit.require_prior(ledger, "s2", ["t"])


def test_s3_independent_smoke_needs_s1_but_no_family_freeze_or_luna_screen(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit, "family", lambda: pytest.fail("S3 must not read the unfrozen family"))
    observed(ledger, "s1/4618696441-withheld/direct_luna/0")
    observed(ledger, "s1/4618696441-withheld/check_repair_luna/0")
    kit.require_prior(ledger, "s3", [kit.SMOKE])


def test_s3_runs_every_candidate_and_the_sonnet_reference():
    programs = {p for _, p, _ in kit.cells("s3", [kit.SMOKE])}
    assert programs == {"direct_haiku", "direct_luna", "plan_implement", "check_repair", "review_fix",
                        "retry", "best_of_2", "test_first", "direct_sonnet"}

def test_sonnet_wiring_accepts_the_default_only_with_a_sonnet_record_and_environment(tmp_path):
    declaration = tmp_path / "sandbox.json"
    declaration.write_text(json.dumps({"providers": ["claude"]}))
    unit = {"claude_model": kit.S, "sandbox": {"declaration": str(declaration)}}
    (tmp_path / "command.sh").write_text("env orchestrator run")
    env = {"COMPARE_CLAUDE_MODELS": kit.S, "COMPARE_MAX_CALLS": "1"}
    expected = kit.expected_binding("direct_sonnet")
    assert kit.pilot.binding(tmp_path, unit, env) == expected
    assert kit.pilot.binding(tmp_path, unit | {"claude_model": kit.H}, env) != expected
    assert kit.pilot.binding(tmp_path, unit, env | {"COMPARE_CLAUDE_MODELS": kit.H}) != expected


def test_approval_parses_full_caps_and_rejects_judge_spend():
    commit = "a" * 40
    good = (f"| 2026-12-10 | APPROVE seed-select scope=s1 runtime={commit} "
            "caps=haiku:0,luna:4,sonnet:0,judge-haiku:0,judge-sonnet:0 ceiling=USD2 | approved |")
    assert kit.approval(good, "s1", commit, [kit.SMOKE])
    with pytest.raises(SystemExit, match="caps"):
        kit.approval(good.replace("judge-haiku:0", "judge-haiku:1"), "s1", commit, [kit.SMOKE])
    with pytest.raises(SystemExit, match="caps"):
        kit.approval(good.replace(",judge-haiku:0,judge-sonnet:0", ""), "s1", commit, [kit.SMOKE])


def test_authorized_luna_stage_bounds_do_not_expand_with_family(monkeypatch):
    tasks = [str(i) for i in range(50)]
    monkeypatch.setattr(kit, "split", lambda tasks: dict.fromkeys(tasks, "search"))
    assert kit.caps("s2", tasks)[kit.L] == 45
    assert kit.caps("s2l", tasks)[kit.L] == 54


def test_codex_weekly_reserve_is_monotone_until_a_verified_new_period(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit.time, "time", lambda: 1797520000)  # before 12-17 10:34 PST
    observed(ledger, "s1/t/direct_luna/0", codex_weekly_used=90)
    observed(ledger, "s1/t/direct_luna/1", codex_weekly_used=30)
    assert kit.codex_used(kit.rows(ledger)) == 90
    with pytest.raises(SystemExit, match="period"):
        kit.meter_reset(ledger, {"codex": 10})
    monkeypatch.setattr(kit.time, "time", lambda: 1797535000)  # after the reset
    kit.meter_reset(ledger, {"codex": 10})
    assert kit.codex_used(kit.rows(ledger)) == 10
    observed(ledger, "s2/t/direct_luna/0", codex_weekly_used=20)
    assert kit.codex_used(kit.rows(ledger)) == 20


def test_freeze_rejects_early_then_publishes_once_atomically(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["t"], kit.FREEZE_AT - 60)
    monkeypatch.setattr(kit.time, "time", lambda: 0)
    with pytest.raises(SystemExit, match="2026-12-15"):
        kit.freeze()
    monkeypatch.setattr(kit.time, "time", lambda: 2_000_000_000)

    def attempt(_):
        try:
            kit.freeze()
            return True
        except SystemExit:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1
    assert kit.family() == ["t"]


def test_late_first_freeze_uses_the_l3_publication_at_its_cutoff(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    cutoff_commit = commit_published_tasks(repo, ["at-cutoff"], kit.FREEZE_AT - 60)
    commit_published_tasks(repo, ["at-cutoff", "later-task"], kit.FREEZE_AT + 60)
    monkeypatch.setattr(kit.time, "time", lambda: kit.FREEZE_AT + 3600)

    kit.freeze()

    frozen = kit.load(kit.FAMILY)
    assert frozen["tasks"] == ["at-cutoff"]
    assert frozen["source_ref"] == L3_REF
    assert frozen["source_commit"] == cutoff_commit
    assert frozen["source"] == L3_TASKS
    source_bytes = kit.git(repo, "show", f"{cutoff_commit}:{L3_TASKS}", raw=True)
    assert frozen["sha256"] == hashlib.sha256(source_bytes).hexdigest()
    assert frozen["packages"] == {"at-cutoff": kit.build_tasks.package_hash(kit.L3 / "tasks/at-cutoff")}
    assert kit.family() == ["at-cutoff"]


def test_second_freeze_publishes_only_new_tasks_from_its_cutoff(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["first-task"], kit.FREEZE_AT - 60)
    second_cutoff = kit.FREEZE_AT + 7 * 86400
    second_commit = commit_published_tasks(repo, ["held-out-task"], second_cutoff - 60)
    commit_published_tasks(repo, ["held-out-task", "published-later"], second_cutoff + 60)
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff + 3600)
    kit.freeze()
    first_bytes = kit.FAMILY.read_bytes()
    first = kit.load(kit.FAMILY)

    kit.main(["freeze-second"])

    second = kit.load(kit.SECOND_FAMILY)
    assert kit.FAMILY.read_bytes() == first_bytes
    assert first["tasks"] == ["first-task"]
    assert second["schema"] == "seed-select-second-family-v1"
    assert second["parent_family_identity"] == first["identity"]
    assert second["source_ref"] == L3_REF
    assert second["source_commit"] == second_commit
    assert second["tasks"] == ["held-out-task"]
    assert second["omitted_parent_tasks"] == ["first-task"]
    assert second["sides"] == {"held-out-task": "held-out"}
    assert set(second["packages"]) == {"held-out-task"}
    assert second["identity"] == kit.family_identity(second)


def test_second_freeze_records_a_valid_empty_delta_and_refuses_rewrite(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["first-task"], kit.FREEZE_AT - 60)
    second_cutoff = kit.FREEZE_AT + 7 * 86400
    commit_published_tasks(repo, ["first-task"], second_cutoff + 60)
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff + 3600)
    kit.freeze()
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff - 1)
    with pytest.raises(SystemExit, match="2026-12-22"):
        kit.freeze_second()
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff + 3600)

    kit.freeze_second()

    saved = kit.SECOND_FAMILY.read_bytes()
    second = json.loads(saved)
    assert second["tasks"] == []
    assert second["packages"] == {}
    assert second["sides"] == {}
    assert second["parent_family_identity"] == kit.load(kit.FAMILY)["identity"]
    with pytest.raises(SystemExit, match="exists|once"):
        kit.freeze_second()
    assert kit.SECOND_FAMILY.read_bytes() == saved


def test_second_freeze_refuses_a_changed_first_cohort_package(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    first_commit = commit_published_tasks(repo, ["first-task"], kit.FREEZE_AT - 60)
    second_cutoff = kit.FREEZE_AT + 7 * 86400
    commit_published_tasks(repo, ["first-task", "new-task"], second_cutoff - 60,
                           package_contents={"first-task": "rewritten package\n"})
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff + 3600)
    kit.freeze()
    pinned = tmp_path / "pinned-first-task"
    pinned.mkdir()
    pinned_source = kit.git(
        repo, "show", f"{first_commit}:experiments/plan_apply_check/l3/tasks/first-task/hidden_tests.txt", raw=True)
    (pinned / "hidden_tests.txt").write_bytes(pinned_source)
    monkeypatch.setattr(kit, "package", lambda task: pinned if task == "first-task" else pytest.fail(task))

    with pytest.raises(SystemExit, match="first-family package.*changed|preserve"):
        kit.freeze_second()
    assert not kit.SECOND_FAMILY.exists()


def test_second_freeze_uses_pinned_parent_when_worktree_changes_after_cutoff(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["first-task"], kit.FREEZE_AT - 60)
    second_cutoff = kit.FREEZE_AT + 7 * 86400
    second_commit = commit_published_tasks(repo, ["first-task", "new-task"], second_cutoff - 60)
    commit_published_tasks(repo, ["first-task", "new-task", "published-later"], second_cutoff + 60,
                           package_contents={"first-task": "changed after the cutoff\n"})
    monkeypatch.setattr(kit.time, "time", lambda: second_cutoff + 3600)
    kit.freeze()

    kit.freeze_second()

    second = kit.load(kit.SECOND_FAMILY)
    assert second["source_commit"] == second_commit
    assert second["tasks"] == ["new-task"]
    assert second["omitted_parent_tasks"] == []


def test_freeze_uses_the_newest_ref_update_timestamped_at_the_cutoff(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["before-boundary"], kit.FREEZE_AT - 60)
    commit_published_tasks(repo, ["before-boundary", "boundary-first"], kit.FREEZE_AT)
    newest = commit_published_tasks(repo, ["before-boundary", "boundary-first", "boundary-latest"], kit.FREEZE_AT)
    monkeypatch.setattr(kit.time, "time", lambda: kit.FREEZE_AT + 3600)

    kit.freeze()

    frozen = kit.load(kit.FAMILY)
    assert frozen["tasks"] == ["before-boundary", "boundary-first", "boundary-latest"]
    assert frozen["source_commit"] == newest


def test_freeze_refuses_non_monotone_reflog_timestamps(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["before"], kit.FREEZE_AT - 100)
    commit_published_tasks(repo, ["before", "later"], kit.FREEZE_AT + 100)
    commit_published_tasks(repo, ["before", "reordered"], kit.FREEZE_AT - 50)
    monkeypatch.setattr(kit.time, "time", lambda: kit.FREEZE_AT + 3600)

    with pytest.raises(SystemExit, match="non-monotone"):
        kit.freeze()


def test_l3_oracle_entry_takes_precedence_over_stale_ft1_overlap(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, ["overlap"], kit.FREEZE_AT - 60,
                           ft1_oracle={"overlap": {"passed": False, "sha256": "stale"}})
    monkeypatch.setattr(kit, "FT1_ORACLE", repo / "experiments/ft1/oracle.json")
    monkeypatch.setattr(kit.time, "time", lambda: kit.FREEZE_AT + 3600)

    kit.freeze()

    assert kit.oracle_entry("overlap")["passed"] is True


def test_wide_tail_uses_approved_placement_and_refuses_unavailable_nodes(tmp_path, monkeypatch):
    pkg, repo = tmp_path / "pkg", tmp_path / "repo"
    pkg.mkdir()
    repo.mkdir()
    kit.git(repo, "init", "-q")
    kit.git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", "base")
    (pkg / "base_commit").write_text(kit.git(repo, "rev-parse", "HEAD"))
    (pkg / "hidden_tests.txt").write_text("tests/test_x.py::test_new\ntests/test_x.py::test_existing\n")
    for folder in ("hidden", "withheld"):
        dest = pkg / folder / "tests/test_x.py"
        dest.parent.mkdir(parents=True)
        dest.write_text("def test_new(): pass\ndef test_existing(): pass\n")
    monkeypatch.setattr(kit, "package", lambda t: pkg)
    monkeypatch.setattr(kit, "oracle_entry", lambda t: {"expected_base_failing": ["tests/test_x.py::test_new"]})
    assert kit.wide_nodes("t", repo) == (["tests/test_x.py::test_existing"], [])
    (pkg / "withheld/tests/test_x.py").unlink()
    with pytest.raises(SystemExit, match="test_existing"):
        kit.wide_nodes("t", repo)


def test_staging_the_reviewed_withheld_fixture_moves_only_the_collection_import(tmp_path):
    task = kit.AGENT_VIEWS_IMPORT_TASK
    source = kit.package(task) / "withheld" / kit.AGENT_VIEWS_IMPORT_PATH
    original = source.read_bytes()
    assert hashlib.sha256(original).hexdigest() == kit.AGENT_VIEWS_IMPORT_SHA256

    staged = kit.stage_task_withheld(task, tmp_path)

    expected = original.replace(kit.AGENT_VIEWS_IMPORT, b"", 1).replace(
        kit.AGENT_VIEWS_IMPORT_TEST,
        kit.AGENT_VIEWS_IMPORT_TEST + b"    " + kit.AGENT_VIEWS_IMPORT,
        1,
    )
    assert hashlib.sha256(expected).hexdigest() == (
        "dbccfd75133896ed5d849f0fdb22943ac265424a74cb70ac2b4a26836496ca48"
    )
    assert (staged / kit.AGENT_VIEWS_IMPORT_PATH).read_bytes() == expected
    assert source.read_bytes() == original


def test_staging_does_not_apply_the_relocation_to_another_package_or_new_file_bytes(tmp_path, monkeypatch):
    task = kit.AGENT_VIEWS_IMPORT_TASK
    package = kit.package(task)
    original = (package / "withheld" / kit.AGENT_VIEWS_IMPORT_PATH).read_bytes()

    monkeypatch.setattr(kit, "package", lambda _task: package)
    other_records = tmp_path / "other"
    other_records.mkdir()
    staged_other = kit.stage_task_withheld("other-package", other_records)
    assert (staged_other / kit.AGENT_VIEWS_IMPORT_PATH).read_bytes() == original

    changed_package = tmp_path / "changed-package"
    kit.shutil.copytree(package, changed_package)
    changed = changed_package / "withheld" / kit.AGENT_VIEWS_IMPORT_PATH
    changed.write_bytes(original + b"# a later fixture version\n")
    monkeypatch.setattr(kit, "package", lambda _task: changed_package)
    changed_records = tmp_path / "changed"
    changed_records.mkdir()
    staged_changed = kit.stage_task_withheld(task, changed_records)
    assert (staged_changed / kit.AGENT_VIEWS_IMPORT_PATH).read_bytes() == changed.read_bytes()


def test_candidate_preparation_uses_the_shared_withheld_stage(tmp_path, monkeypatch):
    task = kit.AGENT_VIEWS_IMPORT_TASK
    records, candidate = tmp_path / "records", tmp_path / "candidate"
    records.mkdir()
    candidate.mkdir()
    (records / "record.json").write_text(json.dumps({
        "candidates": [str(candidate)], "sandbox": {"home": str(tmp_path / "sandbox-home")},
    }))
    program = "direct_haiku"
    expected_binding = kit.expected_binding(program)
    monkeypatch.setattr(kit.prepare, "run_arm", lambda *args, **kwargs: records)
    monkeypatch.setattr(kit.units, "disable_resume", lambda *_args: None)
    monkeypatch.setattr(kit.stage_a, "deny_tools", lambda *_args: None)
    monkeypatch.setattr(kit, "install_boundaries", lambda *_args: None)
    monkeypatch.setattr(kit.stage_a, "tier_ratio", lambda *_args: 1)
    monkeypatch.setattr(kit.units, "cap_command", lambda *_args: None)
    monkeypatch.setattr(kit.pilot, "binding", lambda *_args: expected_binding)
    ctx = SimpleNamespace(
        providers={tuple(kit.clis_of(program)): tmp_path / "providers.json"}, units=tmp_path / "units",
        runtime=tmp_path / "runtime", wide={task: []}, table={}, work=tmp_path,
    )

    _records, env = kit.prepare_cell(ctx, task, program)

    staged = Path(env["SEED_SET_WITHHELD"]) / kit.AGENT_VIEWS_IMPORT_PATH
    assert hashlib.sha256(staged.read_bytes()).hexdigest() == (
        "dbccfd75133896ed5d849f0fdb22943ac265424a74cb70ac2b4a26836496ca48"
    )


@pytest.mark.parametrize("tamper", ["runtime", "package", "check", "nodes", "failed", "unqualified"])
def test_wide_evidence_is_bound_to_every_qualified_input(tmp_path, monkeypatch, tamper):
    record = tmp_path / "wide.json"
    monkeypatch.setattr(kit, "wide_nodes", lambda task, runtime: (["tests/test_x.py::test_existing"], []))
    monkeypatch.setattr(kit, "wide_binding", lambda task, runtime: {"runtime": "a", "package": "b", "check": "c"},
                        raising=False)
    entry = {"binding": {"runtime": "a", "package": "b", "check": "c"}, "wide": True,
             "nodes": ["tests/test_x.py::test_existing"], "left_out": [], "reference": True, "base": False,
             "reference_assertions": True, "base_assertions": True}
    if tamper in ("runtime", "package", "check"):
        entry["binding"][tamper] = "changed"
    elif tamper == "nodes":
        entry["nodes"] = []
    elif tamper == "failed":
        entry["wide"] = False
    else:
        entry["base_assertions"] = False
    record.write_text(json.dumps({"runtime": "a", "tasks": {"t": entry}}))
    with pytest.raises(SystemExit, match="wide"):
        kit.checked_nodes("t", record, tmp_path)


def test_pytest_setup_error_does_not_qualify_a_wide_oracle_failure():
    assertions = {"passed": False, "failing": ["pytest exited 1"],
                  "excerpt": "FAILED tests/test_x.py::test_new - AssertionError\n1 failed, 3 passed in 0.1s"}
    setup = assertions | {"excerpt": "ERROR tests/test_x.py::test_new - ImportError\n1 error in 0.1s"}
    assert kit.check_assertions(assertions)
    assert not kit.check_assertions(setup)


def test_tested_program_error_diagnostic_does_not_mimic_a_pytest_setup_error():
    report = {"passed": False, "failing": ["pytest exited 1"], "excerpt":
              "compiler: ERROR invalid input\nFAILED tests/test_x.py::test_new - AssertionError\n"
              "1 failed, 3 passed in 0.1s"}
    assert kit.check_assertions(report)


@pytest.mark.parametrize("state", ["held", "inflight", "missing"])
def test_normal_run_does_not_succeed_with_unfinished_cells(tmp_path, monkeypatch, state):
    ledger = tmp_path / "ledger"
    ctx = SimpleNamespace(ledger=ledger, state=tmp_path, work=tmp_path, tasks=[kit.SMOKE],
                          scope="s1", commit="a" * 40, row="approved", mode="rehearsal")
    monkeypatch.setattr(kit, "context", lambda *args: ctx)
    monkeypatch.setattr(kit, "providers_files", lambda work: {})
    monkeypatch.setattr(kit.stage_a, "opened", lambda *args: None)
    monkeypatch.setattr(kit, "write_readout", lambda *args: None)
    def cell(ctx, stage, selected):
        name = kit.cell_name(stage, selected)
        if state == "held":
            return kit.record(ledger, "held", cell=name, why="weekly reserve")
        if state == "inflight":
            return kit.record(ledger, "start", cell=name, usd_reserved=0.5)
    monkeypatch.setattr(kit, "run_cell", cell)
    assert kit.run(tmp_path, tmp_path, tmp_path, "rehearsal", "s1", tmp_path) != 0


def test_live_refuses_the_guest_credential_transport_before_opening_a_login(tmp_path):
    with pytest.raises(SystemExit, match="host.*credential|credential.*host"):
        kit.context(tmp_path, tmp_path, None, "live", "s1", tmp_path)


def test_screen_haiku_records_the_wide_check_separately(tmp_path, monkeypatch):
    ctx = SimpleNamespace(runtime=tmp_path, wide={"t": ["tests/test_x.py::test_existing"]})
    monkeypatch.setattr(kit.host, "hidden_check", lambda *args: {"passed": False, "failing": ["hidden"]})
    monkeypatch.setattr(kit, "hidden_nodes", lambda task: ["visible", "hidden"])
    monkeypatch.setattr(kit.units, "is_reference_patch", lambda *args: False)
    monkeypatch.setattr(kit, "wide_check", lambda *args: {"passed": False, "failing": ["existing"]})
    facts = kit.scored(ctx, "t", {"final_patch": str(tmp_path / "patch")}, screen_wide=True)
    assert facts["visible_node_passed"] is True
    assert facts["wide_check_passed"] is False


def test_rehearsal_requires_synthetic_home_and_declared_cli_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", kit.pwd.getpwuid(kit.os.getuid()).pw_dir)
    with pytest.raises(SystemExit, match="synthetic HOME"):
        kit.require_rehearsal()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("COMPARE_SANDBOX", raising=False)
    with pytest.raises(SystemExit, match="COMPARE_SANDBOX"):
        kit.require_rehearsal()
    config = tmp_path / "sandbox.json"
    config.write_text(json.dumps({"claude": str(tmp_path / "claude"), "codex": str(tmp_path / "codex")}))
    monkeypatch.setenv("COMPARE_SANDBOX", str(config))
    monkeypatch.setattr(kit.shutil, "which", lambda cli: "/a/different/" + cli)
    with pytest.raises(SystemExit, match="declared stand-in"):
        kit.require_rehearsal()


def test_stage_pin_rejects_changed_family_and_evidence(tmp_path):
    ctx = SimpleNamespace(ledger=tmp_path / "ledger", commit="a", mode="rehearsal",
                          family_identity="family-a", wide_identity="wide-a")
    kit.pin_run(ctx, "s2")
    kit.pin_run(ctx, "s2")
    ctx.family_identity = "family-b"
    with pytest.raises(SystemExit, match="identity"):
        kit.pin_run(ctx, "s2")
    ctx.family_identity, ctx.wide_identity = "family-a", "wide-b"
    with pytest.raises(SystemExit, match="identity"):
        kit.pin_run(ctx, "s2")


def test_approval_pins_runtime_per_stage_while_preserving_family_identity(tmp_path):
    ctx = SimpleNamespace(ledger=tmp_path / "ledger", commit="s1-runtime", mode="rehearsal",
                          family_identity=None, wide_identity="wide-a")
    kit.pin_run(ctx, "s1")
    ctx.commit, ctx.family_identity, ctx.wide_identity = "s2-runtime", "family-a", "wide-b"
    kit.pin_run(ctx, "s2")
    ctx.commit, ctx.wide_identity = "s4-runtime", "wide-c"
    kit.pin_run(ctx, "s4")
    ctx.commit = "changed-s4-runtime"
    with pytest.raises(SystemExit, match="identity"):
        kit.pin_run(ctx, "s4")


def test_rehearsal_evidence_is_labelled_and_cannot_seed_a_live_stage(tmp_path):
    ctx = SimpleNamespace(ledger=tmp_path / "ledger", commit="runtime", mode="rehearsal",
                          family_identity=None, wide_identity="wide")
    assert kit.readout(ctx.ledger, "s1", [kit.SMOKE])["mode"] == "unrecorded"
    kit.pin_run(ctx, "s1")
    report = kit.readout(ctx.ledger, "s1", [kit.SMOKE])
    assert report["mode"] == "rehearsal" and "synthetic" in kit.markdown(report).lower()
    ctx.family_identity = "family-digest"
    kit.pin_run(ctx, "s2")
    receipt = kit.readout(ctx.ledger, "s2", [])
    assert (receipt["runtime"], receipt["family_identity"], receipt["wide_identity"]) == (
        "runtime", "family-digest", "wide")
    ctx.mode = "live"
    with pytest.raises(SystemExit, match="mode"):
        kit.pin_run(ctx, "s2")


def test_wide_nodes_distinguish_same_named_class_methods(tmp_path, monkeypatch):
    pkg, repo = tmp_path / "pkg", tmp_path / "repo"
    repo.mkdir()
    kit.git(repo, "init", "-q")
    kit.git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-qm", "base")
    pkg.mkdir()
    (pkg / "base_commit").write_text(kit.git(repo, "rev-parse", "HEAD"))
    node = "tests/test_x.py::TestWanted::test_existing[p]"
    (pkg / "hidden_tests.txt").write_text(node)
    for folder in ("withheld", "hidden"):
        source = pkg / folder / "tests/test_x.py"
        source.parent.mkdir(parents=True)
        source.write_text("class TestWanted:\n def test_existing(self): assert True\nclass TestOther:\n "
                          f"def test_existing(self): assert {folder == 'hidden'}\n")
    monkeypatch.setattr(kit, "package", lambda task: pkg)
    monkeypatch.setattr(kit, "oracle_entry", lambda task: {"expected_base_failing": []})
    assert kit.wide_nodes("t", repo) == ([node], [])


def test_accepted_wide_evidence_returns_full_nodes(tmp_path, monkeypatch):
    record = tmp_path / "wide.json"
    monkeypatch.setattr(kit, "wide_nodes", lambda task, runtime: (["tests/test_x.py::test_existing"], []))
    monkeypatch.setattr(kit, "wide_binding", lambda task, runtime: {"runtime": "a", "package": "b", "check": "c"})
    record.write_text(json.dumps({"tasks": {"t": {
        "binding": {"runtime": "a", "package": "b", "check": "c"}, "wide": True,
        "nodes": ["tests/test_x.py::test_existing"], "left_out": [], "reference": True, "base": False,
        "reference_assertions": True, "base_assertions": True}}}))
    assert kit.checked_nodes("t", record, tmp_path) == ["tests/test_x.py::test_existing"]


def test_weekly_claude_reserve_sees_all_work_roots_then_resets(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit.time, "time", lambda: 1797430000)  # before 12-16 09:00 PST
    records = tmp_path / "another-work-root" / "records"
    stdout = records / "calls/1/stdout.txt"
    stdout.parent.mkdir(parents=True)
    stdout.write_text('{"type":"rate_limit_event","rate_limit_info":{"rateLimitType":"seven_day","utilization":0.9}}')
    kit.record(ledger, "prepared", cell="s3/t/direct_haiku/0", records=str(records))
    observed(ledger, "s3/t/direct_haiku/0", claude_weekly_used=0.2)
    assert kit.claude_used(kit.rows(ledger)) == 0.9
    monkeypatch.setattr(kit.time, "time", lambda: 1797445000)  # after reset
    kit.meter_reset(ledger, {"claude": 0.1})
    assert kit.claude_used(kit.rows(ledger)) == 0.1


def test_codex_reserve_observes_an_inflight_units_own_receipt(tmp_path):
    ledger, records, home = tmp_path / "ledger", tmp_path / "records", tmp_path / "home"
    records.mkdir()
    receipt = home / ".codex/sessions/rollout-own.jsonl"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
        "secondary": {"window_minutes": 10080, "used_percent": 90}}}}) + "\n")
    (records / "record.json").write_text(json.dumps({"sandbox": {"home": str(home)}}))
    kit.record(ledger, "prepared", cell="s2/t/direct_luna/0", records=str(records))
    assert kit.codex_used(kit.rows(ledger)) == 90


def test_rehearsal_rejects_real_config_overrides_before_login(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", "/outside/synthetic-home")
    with pytest.raises(SystemExit, match="CODEX_HOME"):
        kit.require_rehearsal()


def test_wide_oracle_runs_real_approved_fixture_and_reference_patch(tmp_path, monkeypatch):
    repo, pkg = tmp_path / "repo", tmp_path / "pkg"
    repo.mkdir()
    kit.git(repo, "init", "-q")
    (repo / "answer.py").write_text("VALUE = False\n")
    kit.git(repo, "add", ".")
    kit.git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "base")
    base = kit.git(repo, "rev-parse", "HEAD")
    (pkg / "seed").mkdir(parents=True)
    (pkg / "base_commit").write_text(base)
    visible, existing = "tests/test_answer.py::test_new", "tests/test_answer.py::test_existing"
    (pkg / "hidden_tests.txt").write_text(f"{visible}\n{existing}\n")
    (pkg / "seed/dev-check.json").write_text(json.dumps({"argv": [kit.sys.executable, "-m", "pytest", "-q", visible],
                                                        "timeout_sec": 30, "withheld": True}))
    for folder in ("hidden", "withheld"):
        path = pkg / folder / "tests/test_answer.py"
        path.parent.mkdir(parents=True)
        path.write_text("from answer import VALUE\ndef test_new(): assert VALUE\ndef test_existing(): assert 1 + 1 == 2\n")
    (pkg / "anchors").mkdir()
    (pkg / "anchors/t-base.diff").write_text("")
    (repo / "answer.py").write_text("VALUE = True\n")
    (pkg / "anchors/t-upstream.diff").write_text(kit.git(repo, "diff") + "\n")
    kit.git(repo, "checkout", "--", "answer.py")
    monkeypatch.setattr(kit, "package", lambda task: pkg)
    monkeypatch.setattr(kit, "oracle_entry", lambda task: {"expected_base_failing": [visible]})
    monkeypatch.setattr(kit, "wide_check", kit._wide_check)
    stage_calls = []
    stage = kit.stage_task_withheld
    monkeypatch.setattr(kit, "stage_task_withheld",
                        lambda task, records: (stage_calls.append(task), stage(task, records))[1])
    # The temporary repository supplies the task's base, not the installed runtime's scoring code.
    monkeypatch.setattr(kit.anchors, "scoring_path_hash", lambda runtime: "scoring")
    result = kit.wide_oracle(repo, ["t"], tmp_path / "wide.json", width=1)
    assert result["t"]["wide"] is True
    assert result["t"]["nodes"] == [existing]
    assert stage_calls == ["t", "t"]
    assert kit.checked_nodes("t", tmp_path / "wide.json", repo) == [existing]


def test_family_freezes_tiers_sides_and_calibration_before_external_metadata_changes(tmp_path, monkeypatch):
    repo = published_l3_repo(tmp_path, monkeypatch)
    commit_published_tasks(repo, list("abcde"), kit.FREEZE_AT - 60)
    monkeypatch.setattr(kit.time, "time", lambda: 2_000_000_000)
    kit.freeze()
    frozen = kit.load(kit.FAMILY)
    assert frozen["tiers"] == dict.fromkeys("abcde", "T1")
    assert frozen["sides"] == {"a": "search", "b": "search", "c": "held-out", "d": "held-out", "e": "held-out"}
    assert frozen["calibration"] == ["c", "b", "a", "d", "e"]
    monkeypatch.setattr(kit, "row_of", lambda task: pytest.fail("frozen consumers must not reread task tiers"))
    assert kit.split(list("abcde")) == frozen["sides"]
    assert kit.calibration(list("abcde")) == frozen["calibration"]
    assert {task for task, _, _ in kit.cells("s2l", list("abcde"))} == {"a", "b"}


def test_claude_weekly_meter_ignores_five_hour_and_non_rate_events(tmp_path):
    stdout = tmp_path / "calls/1/stdout.txt"
    stdout.parent.mkdir(parents=True)
    events = [
        {"type": "rate_limit_event", "rate_limit_info": {"rateLimitType": "five_hour", "utilization": 0.9,
         "unifiedWindows": {"five_hour": {"utilization": 0.9}, "seven_day": {"utilization": 0.2}}}},
        {"type": "assistant", "rate_limit_info": {"rateLimitType": "seven_day", "utilization": 1.0}},
        {"type": "rate_limit_event", "rate_limit_info": {"rateLimitType": "five_hour", "utilization": 0.95}},
    ]
    stdout.write_text("\n".join(json.dumps(event) for event in events))
    assert kit.record_claude_window(tmp_path) == 0.2


def test_all_fail_screen_with_void_sonnet_is_explicitly_unresolved(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    monkeypatch.setattr(kit, "calibration", lambda tasks: [])
    for name in ("s2/t/direct_luna/0", "s4/t/direct_haiku/0", "s4/t/direct_haiku/1"):
        observed(ledger, name, False)
    kit.record(ledger, "settle", cell="s4/t/direct_sonnet/0", status="incident", passed=None, usd=1.5)
    found = kit.readout(ledger, "s4", ["t"])
    assert found["screen"]["t"]["band"] == "unresolved: void Sonnet run"
    assert found["screen"]["t"]["sonnet_status"] == "incident"
    assert found["screen"]["t"]["screen_terminal"] is True


def test_unfinished_screen_is_pending_until_the_last_scheduled_cell_is_terminal(tmp_path):
    ledger = tmp_path / "ledger"
    observed(ledger, "s2/t/direct_luna/0", False)
    observed(ledger, "s4/t/direct_haiku/0", True)
    found = kit.screen(kit.rows(ledger), ["t"])["t"]
    assert found["band"] == "pending: unfinished screen"
    assert found["run_statuses"] == ["observed", "observed", "not run"]
    assert found["screen_terminal"] is False
    kit.record(ledger, "settle", cell="s4/t/direct_haiku/1", status="incident", passed=None, usd=0.5)
    found = kit.screen(kit.rows(ledger), ["t"])["t"]
    assert found["screen_terminal"] is True
    assert found["band"].startswith("in band")


def test_non_smoke_prior_stage_accepts_terminal_contaminated_void_but_not_pending_scan(tmp_path, monkeypatch):
    ledger, records = tmp_path / "ledger", tmp_path / "records"
    records.mkdir()
    (records / "record.json").write_text(json.dumps({"calls": 1, "scan": {"calls": 1, "hits": [],
        "verdict": {"verdict": "contaminated", "reason": "copied", "hits": 0}}}))
    observed(ledger, "s1/4618696441-withheld/direct_luna/0")
    observed(ledger, "s1/4618696441-withheld/check_repair_luna/0")
    observed(ledger, "s2/t/direct_luna/0", records=str(records))
    kit.require_prior(ledger, "s2l", ["t"])
    unit = kit.load(records / "record.json")
    unit["scan"]["hits"] = [{"pattern": "github.com", "text": "github.com/a/b"}]
    unit["scan"]["verdict"] = None
    kit.dump(records / "record.json", unit)
    with pytest.raises(SystemExit, match="complete s2"):
        kit.require_prior(ledger, "s2l", ["t"])


def test_held_only_weekly_reserve_can_resume_after_reset_without_usage_pause(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    ctx = SimpleNamespace(ledger=ledger, scope="s1", row="approved", commit="a", mode="rehearsal")
    monkeypatch.setattr(kit.stage_a, "cli_versions", lambda mode: {})
    monkeypatch.setattr(kit.time, "time", lambda: 1797520000)
    observed(ledger, "s1/t/direct_luna/0", codex_weekly_used=90)
    kit.record(ledger, "held", cell="s2/t/direct_luna/0", why="weekly reserve")
    monkeypatch.setattr(kit.time, "time", lambda: 1797535000)
    kit.opened(ctx, '{"codex":10}')
    assert kit.codex_used(kit.rows(ledger)) == 10
    assert kit.closed(kit.rows(ledger)) is None


def test_invalid_weekly_reset_cannot_clear_a_real_usage_limit_pause(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    ctx = SimpleNamespace(ledger=ledger, scope="s1", row="approved", commit="a", mode="rehearsal")
    monkeypatch.setattr(kit.stage_a, "cli_versions", lambda mode: {})
    monkeypatch.setattr(kit.time, "time", lambda: 1797520000)
    observed(ledger, "s1/t/direct_luna/0", codex_weekly_used=90)
    kit.record(ledger, "pause", cell="s1/t/direct_luna/0", limit={"rule": "usage limit"})
    with pytest.raises(SystemExit, match="weekly period"):
        kit.opened(ctx, '{"codex":10}')
    assert kit.closed(kit.rows(ledger)).startswith("paused")
    assert not any(row["event"] == "resume" for row in kit.rows(ledger))


def test_screen_and_smoke_await_scan_verdict_and_reread_it_without_rerun(tmp_path, monkeypatch):
    ledger, records = tmp_path / "ledger", tmp_path / "records"
    records.mkdir()
    record_file = records / "record.json"
    record_file.write_text(json.dumps({"calls": 1, "scan": {"calls": 1, "verdict": None,
        "hits": [{"file": "stdout", "line": 1, "pattern": "github.com", "text": "github.com/a/b"}]}}))
    for name in ("s2/t/direct_luna/0", "s4/t/direct_haiku/0", "s4/t/direct_haiku/1"):
        observed(ledger, name, records=str(records), scan_hits=1)
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["runs"] == [None, None, None]
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["band"] == "pending: scan adjudication"
    observed(ledger, "s1/4618696441-withheld/direct_luna/0", records=str(records), scan_hits=1)
    observed(ledger, "s1/4618696441-withheld/check_repair_luna/0", records=str(records), scan_hits=1)
    ctx = SimpleNamespace(ledger=ledger)
    assert not kit.wiring_gate(ctx, "s1")
    assert kit.closed(kit.rows(ledger)) is None
    kit.prepare.adjudicate(records, "cleared", "the occurrence is an inert quoted string")
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["band"] == "too easy"
    assert kit.wiring_gate(ctx, "s1")
    assert not kit.events(kit.rows(ledger), "start")


def test_contaminated_scan_is_excluded_from_screen(tmp_path):
    ledger, records = tmp_path / "ledger", tmp_path / "records"
    records.mkdir()
    (records / "record.json").write_text(json.dumps({"calls": 1, "scan": {"calls": 1,
        "hits": [], "verdict": {"verdict": "contaminated", "reason": "answer copied", "hits": 0}}}))
    observed(ledger, "s2/t/direct_luna/0", records=str(records))
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["runs"][0] is None


@pytest.mark.parametrize("audited", [True, False])
def test_expected_luna_model_echo_is_admitted_after_exact_session_audit(tmp_path, audited):
    ledger, records = tmp_path / "ledger", tmp_path / "records"
    records.mkdir()
    (records / "record.json").write_text(json.dumps({"calls": 1, "scan": {"calls": 1, "verdict": None,
        "hits": [{"file": "stdout", "line": 1, "pattern": "Forbidden model", "text": "model: gpt-6-luna"}]}}))
    observed(ledger, "s2/t/direct_luna/0", records=str(records), scan_hits=1, policy=None,
             sessions={"codex": 1} if audited else {}, calls_by_cli={"codex": 1})
    assert kit.screen(kit.rows(ledger), ["t"])["t"]["runs"][0] is (True if audited else None)
