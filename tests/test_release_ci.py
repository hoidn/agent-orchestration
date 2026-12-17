"""Exercise the release gate and the public evidence boundary without GitHub access."""

from pathlib import Path
import json
import re

import yaml

from scripts.ci import checks, release_tag


SHA = "a" * 40


def test_failed_sample_replays_and_keeps_the_original_failure(tmp_path, monkeypatch):
    attempts = []

    def run_sample(label, selectors, scratch):
        attempts.append((label, selectors))
        return 1 if len(attempts) == 1 else 0

    monkeypatch.setattr(checks, "tests", run_sample)
    monkeypatch.setattr(checks, "git", lambda *_args: SHA)
    monkeypatch.chdir(tmp_path)
    assert checks.sample(tmp_path, tmp_path / "evidence", seed=913) == 1
    assert [label for label, _ in attempts] == ["Sample", "Sample replay"]
    assert attempts[0][1] == attempts[1][1]
    assert attempts[1][1][-4:] == ["--sample", "10", "--sample-seed", "913"]
    assert json.loads((tmp_path / "evidence/sample.json").read_text()) == {
        "commit": SHA, "percent": 10, "seed": 913,
    }
    assert checks.choose_seed(tmp_path, 10) == (913, True)


def test_a_skip_cannot_qualify_a_backend_or_expose_private_output(tmp_path, monkeypatch, capsys):
    def write_skipped_test(command, _log, **_kwargs):
        argument = next(arg for arg in command if arg.startswith("--junitxml="))
        Path(argument.split("=", 1)[1]).write_text(
            '<testsuites><testsuite><testcase classname="private" name="probe">'
            '<skipped message="unfamiliar secret">sealed private inventory</skipped>'
            '</testcase></testsuite></testsuites>'
        )
        return 0

    monkeypatch.setattr(checks, "run", write_skipped_test)
    assert checks.tests("Backend", [], tmp_path, public=False, evidence={"private::probe"}) == 1
    report = capsys.readouterr().out
    assert "0/1" in report
    assert "prerequisite" in report
    assert "secret" not in report
    assert "inventory" not in report


def test_failure_output_only_shows_verified_module_and_function(tmp_path, monkeypatch, capsys):
    test_function = test_failed_sample_replays_and_keeps_the_original_failure.__name__

    def write_failures(command, _log, **_kwargs):
        argument = next(arg for arg in command if arg.startswith("--junitxml="))
        Path(argument.split("=", 1)[1]).write_text(
            '<testsuites><testsuite>'
            f'<testcase classname="tests.test_release_ci.PrivateClass" name="{test_function}[secret]">'
            '<failure message="private assertion">/private/worktree/file.py:41</failure></testcase>'
            '<testcase classname="/private/unknown" name="test_hidden[secret]">'
            '<error message="private error">traceback</error></testcase>'
            '</testsuite></testsuites>'
        )
        return 1

    monkeypatch.setattr(checks, "run", write_failures)
    assert checks.tests("Backend", [], tmp_path, public=False) == 1
    report = capsys.readouterr().out
    assert f"tests/test_release_ci.py ({test_function})" in report
    assert "PrivateClass" not in report
    assert "secret" not in report
    assert "private" not in report
    assert "test_hidden" not in report


def test_passed_backend_evidence_requires_every_selected_probe(tmp_path, monkeypatch):
    def write_passing_test(command, _log, **_kwargs):
        argument = next(arg for arg in command if arg.startswith("--junitxml="))
        Path(argument.split("=", 1)[1]).write_text(
            '<testsuites><testsuite><testcase classname="backend" name="probe"/>'
            '</testsuite></testsuites>'
        )
        return 0

    monkeypatch.setattr(checks, "run", write_passing_test)
    assert checks.tests("Backend", [], tmp_path, public=False, evidence={"backend::probe"}) == 0
    assert checks.tests("Backend", [], tmp_path, public=False, evidence={"backend::other"}) == 1


def test_tag_gate_uses_latest_before_tag_run_for_exact_commit():
    passed = {
        "headSha": SHA, "headBranch": "main", "displayTitle": f"Release verification (before-tag) for {SHA}",
        "status": "completed", "conclusion": "success", "createdAt": "2026-12-16T10:00:00Z", "databaseId": 1,
    }
    failed = {**passed, "conclusion": "failure", "createdAt": "2026-12-16T11:00:00Z", "databaseId": 2}
    queued = {**failed, "status": "queued", "conclusion": ""}
    assert release_tag.verified([passed], SHA)
    assert not release_tag.verified([passed], "b" * 40)
    assert not release_tag.verified([failed, passed], SHA)
    assert not release_tag.verified([passed, queued], SHA)
    assert not release_tag.verified([{**passed, "displayTitle": f"Release verification (phase-gate) for {SHA}"}], SHA)


def test_changed_modules_select_direct_and_owner_tests():
    tests = list(map(Path, ("tests/test_provider_call_policy.py", "tests/test_changed.py",
                            "tests/test_workflow_python_cli.py", "tests/test_unrelated.py")))
    assert checks.focused_modules([
        "orchestrator/providers/call_policy.py", "orchestrator/py/model.py", "tests/test_changed.py",
    ], tests) == ["tests/test_changed.py", "tests/test_provider_call_policy.py", "tests/test_workflow_python_cli.py"]


def test_public_jobs_have_read_only_tokens_and_ephemeral_hosts():
    workflow = yaml.load(Path(".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader)
    assert "pull_request_target" not in workflow["on"]
    assert workflow["permissions"] == {"contents": "read"}
    assert [*workflow["on"]["push"]["branches"]] == ["main"]
    for job in workflow["jobs"].values():
        assert job["runs-on"].startswith("ubuntu-")
        assert all(value == "read" for value in job.get("permissions", {}).values())
        assert "ORC_TEST_ALLOW_REAL_PROVIDERS" not in job.get("env", {})
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"actions/[a-z-]+@[a-f0-9]{40}", step["uses"])
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] == "false"
                assert step["with"]["fetch-depth"] == "0"  # historical fixtures and compiler baselines


def test_compiler_checks_share_paths_with_the_metadata_only_review():
    paths = checks.compiler_paths()
    assert all(path.startswith(paths) for path in (
        "orchestrator/workflow/type_descriptor.py", "orchestrator/workflow/pure_expr.py",
        "orchestrator/workflow/run_ref/contracts.py", "orchestrator/_common/safe_tree.py",
        "orchestrator/workflow/run_ref/confined_config.py", "orchestrator/workflow/agent_value.py",
        "orchestrator/workflow/workspace_files.py", "orchestrator/_common/io_text.py",
        ".github/workflows/ci.yml", "scripts/ci/checks.py",
    ))
    assert not "orchestrator/providers/omp.py".startswith(paths)
    workflow = yaml.load(checks.COMPILER_REVIEW_WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    assert workflow["permissions"] == {"pull-requests": "read"}
    assert all("uses" not in step for step in workflow["jobs"]["compiler-review"]["steps"])


def test_identity_differential_detects_changed_and_removed_base_outcomes(tmp_path):
    base = tmp_path / "base"
    head = tmp_path / "head"
    base.mkdir()
    head.mkdir()
    for name in ("generated.json", "compile.json", "digests.json"):
        (base / name).write_text(json.dumps({"unchanged": 0, "changed": 1, "removed": 1}))
        (head / name).write_text(json.dumps({"unchanged": 0, "changed": 2, "new": 0}))
    delta = checks.compiler_delta(base, head)
    assert set(delta["generated.json"]) == {"changed", "removed", "new"}
    assert set(delta["compile.json"]) == set(delta["digests.json"]) == {"changed", "removed"}
