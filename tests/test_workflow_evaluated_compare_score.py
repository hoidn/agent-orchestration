"""Comparison scoring workflows with a scripted judge on the evaluated route.

The judge is the consumer shim installed as `claude` (`claude_unrestricted_workspace`): it answers one
`List[Rating]` per batch from its plan and logs each request. Public compile, a run stopped after a batch's
commit, CLI resume to completion and a completed resume that changes nothing; an out-of-range `Score`
token fails the effect before anything after it runs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import pytest

from tests.experiments.orc_structural_search_support import world  # noqa: F401 (real-runtime fixture)
from tests.test_workflow_evaluated_invalidate import _cli
from tests.workflow_evaluated_consumer_sources import (
    Program, assert_request_lineage, current_route, install, install_shims, requests,
)
from tests.workflow_evaluated_totality_helpers import checked_run
from tests.agent_session_shims import closed_path


SCORE = Program("experiments/compare/score.orc", "score::score", "experiments/compare",
                {"providers": "experiments/compare/score.providers.json"})
SCORE_REF = Program("experiments/compare/score_ref.orc", "score_ref::score", "experiments/compare",
                    {"providers": "experiments/compare/score.providers.json"})

SCORE_ABSOLUTE = Program("experiments/compare/score_absolute.orc", "score_absolute::score", "experiments/compare",
                         {"providers": "experiments/compare/score.providers.json"})
SCORE_FUNCTIONAL = Program("experiments/compare/score_functional.orc", "score_functional::score",
                           "experiments/compare", {"providers": "experiments/compare/score.providers.json"})


@pytest.fixture(params=[SCORE, SCORE_REF, SCORE_ABSOLUTE, SCORE_FUNCTIONAL],
                ids=["historical", "reference", "absolute", "functional"])
def program(request):
    return request.param


JUDGE = "claude-opus-5-5"
CRITERION = "sha256:" + "c" * 64


def _inputs(tmp_path, program, *batches: tuple[str, ...]) -> dict:
    """Score inputs as `prepare.py pool` writes them: absolute clone paths per batch."""
    return {"batches": [{"clones": [str(tmp_path / "pool" / clone) for clone in batch],
                         **({"reference": str(tmp_path / "pool" / "ref1")} if program == SCORE_REF else {})}
                        for batch in batches],
            "intent": "add returns a + b for every pair of numbers", "criterion_sha256": CRITERION,
            "judge_model": JUDGE}


def _ratings(program: Program, batch: dict, *scores: str) -> list[dict]:
    """One deterministic `Rating` per clone of `batch`, in its order; `scores` cycle over the criteria."""
    if program == SCORE_FUNCTIONAL:
        return [{"clone": clone, "quality": scores[index % len(scores)], "reason": f"reason {index}"}
                for index, clone in enumerate(batch["clones"])]
    rows = [{"clone": clone, "root_cause": scores[index % len(scores)], "scope": "S2",
             "generality": scores[(index + 1) % len(scores)], "layering": "S1", "reason": f"reason {index}"}
            for index, clone in enumerate(batch["clones"])]
    if program != SCORE:
        for row in rows:
            row["completeness"] = row.pop("root_cause")
            row["correctness"] = row.pop("generality")
    return rows


def _plan(inputs: dict, *answers: list[dict]) -> dict:
    return {"repos": [clone for batch in inputs["batches"] for clone in batch["clones"]],
            "claude": [{"result": answer} for answer in answers]}


@pytest.mark.parametrize("marker,paused", [("loop:#1[1]", 1), ("loop:#1[2]", 2)],
                         ids=["after-first-batch", "after-second-batch"])
def test_score_returns_one_rating_per_clone_per_batch_in_order(tmp_path, monkeypatch, marker, paused, program):
    inputs = _inputs(tmp_path, program, ("k7q2", "m3x9", "p0d4"), ("r8n1", "t5w6"))
    answers = [_ratings(program, inputs["batches"][0], "S0", "S1", "S2"), _ratings(program, inputs["batches"][1], "S2")]
    install_shims(tmp_path / "bin", monkeypatch, _plan(inputs, *answers))
    root = tmp_path / "workspace"

    route = current_route(root, install(root, program, inputs), marker)

    run_header = json.loads((route.authority.run_root / "run.json").read_text(encoding="utf-8"))
    assert route.value == answers  # memo terminal value: Score tokens are the JSON strings "S0", "S1", "S2"
    assert [(request["tool"], request["repos"]) for request in route.requests] == [
        ("claude", batch["clones"]) for batch in inputs["batches"]]
    assert all(inputs["intent"] in request["prompt"] for request in route.requests)
    assert {tuple(request["argv"]) for request in route.requests} == {
        ("-p", "--output-format", "stream-json", "--verbose", "--model", JUDGE, "--effort", "high",
         "--permission-mode", "bypassPermissions")}     # the metered command the built-in name launches (design M1)
    assert run_header["bound_inputs"]["criterion_sha256"] == CRITERION
    assert (len(route.paused), set(route.started().values())) == (paused, {1})
    if program == SCORE_REF:
        reference = inputs["batches"][0]["reference"]
        assert all(reference not in request["repos"] and reference in request["prompt"] for request in route.requests)
        assert all(row["clone"] != reference for batch in route.value for row in batch)
    if program == SCORE_ABSOLUTE:
        assert all(set(batch) == {"clones"} for batch in run_header["bound_inputs"]["batches"])
    assert_request_lineage(route)


def test_out_of_range_score_fails_the_effect(tmp_path, monkeypatch, program):
    inputs = _inputs(tmp_path, program, ("k7q2", "m3x9"), ("r8n1",))
    bad = _ratings(program, inputs["batches"][0], "S2")
    score_field, invalid_score = ("quality", "S9") if program == SCORE_FUNCTIONAL else ("scope", "S3")
    bad[1][score_field] = invalid_score
    install_shims(tmp_path / "bin", monkeypatch, _plan(inputs, bad, _ratings(program, inputs["batches"][1], "S2")))
    root = tmp_path / "workspace"
    frontend = install(root, program, inputs)

    ran = _cli(root, "run", *frontend, "--input-file", "inputs.json")

    _, snapshot = checked_run(root)
    failed = [entry.data for entry in snapshot.entries if entry.data["record"] == "failed"]
    assert (ran.returncode != 0, len(requests(root)), snapshot.active_commits) == (True, 1, {})
    assert (snapshot.terminal.data["outcome"], snapshot.terminal.data["code"]) == ("failed", "provider_result_invalid")
    assert [(violation["type"], violation["context"]["error"].split()[0])
            for record in failed for violation in record["violations"]] == [
        ("invalid_transportable_value", f"$/1/{score_field}")]


def _scored_reason(tmp_path, monkeypatch, reason):
    """One functional rating whose reason is `reason`, run to its end: (exit status, terminal record, the attempt's
    repair records)."""
    inputs = _inputs(tmp_path, SCORE_FUNCTIONAL, ("k7q2",))
    answer = [{"clone": inputs["batches"][0]["clones"][0], "quality": "S4", "reason": reason}]
    install_shims(tmp_path / "bin", monkeypatch, _plan(inputs, answer))
    root = tmp_path / "workspace"
    ran = _cli(root, "run", *install(root, SCORE_FUNCTIONAL, inputs), "--input-file", "inputs.json")
    authority, snapshot = checked_run(root)
    repairs = [json.loads(path.read_text()) for path in authority.run_root.glob("effects/*/attempt-*/result-repair.json")]
    return ran.returncode, snapshot.terminal.data, repairs


def test_a_lone_surrogate_in_a_provider_result_is_replaced_and_counted(tmp_path, monkeypatch):
    status, terminal, repairs = _scored_reason(tmp_path, monkeypatch, "bad \ud800 key")
    assert (status, terminal["outcome"], terminal["value"][0][0]["reason"], repairs) == (
        0, "completed", "bad � key", [{"lone_surrogates_replaced": 1}])


def test_a_surrogate_pair_in_a_provider_result_is_kept_and_nothing_is_counted(tmp_path, monkeypatch):
    status, terminal, repairs = _scored_reason(tmp_path, monkeypatch, "fine \U0001F600 emoji")
    assert (status, terminal["value"][0][0]["reason"], repairs) == (0, "fine \U0001F600 emoji", [])


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _patch(repo: Path, body: str) -> str:
    source = repo / "pkg/calc.py"
    source.write_text(f"def add(a, b):\n{body}\n", encoding="utf-8")
    patch = _git(repo, "diff", "--binary", "--", "pkg/calc.py")
    _git(repo, "checkout", "--", "pkg/calc.py")
    return patch + "\n"


def _new_file_patch(name: str) -> str:
    return (f"diff --git a/pkg/{name}.py b/pkg/{name}.py\nnew file mode 100644\n"
            f"--- /dev/null\n+++ b/pkg/{name}.py\n@@ -0,0 +1 @@\n+VALUE = 1\n")


def _local_rating_provider(fakebin: Path) -> Path:
    fakebin.mkdir(parents=True, exist_ok=True)
    codex = fakebin / "codex"
    codex.write_text(f"#!{sys.executable}\n" + '''
import hashlib, json, os, re, subprocess, sys
from pathlib import Path
prompt = sys.stdin.read()
plan = json.loads(Path(os.environ["FAKE_SCORE_PLAN"]).read_text())
repos = sorted((path for path in plan["ratings"] if path in prompt), key=prompt.index)
match = re.search(r"(?m)^- path: ([^\\n]+)$", prompt)
if not repos or match is None:
    raise SystemExit("unrecognized scripted score request")
git_checks = {}
for repo, expected in plan.get("git_checks", {}).items():
    diff = subprocess.check_output(["git", "-C", repo, "diff", "--binary", "--no-ext-diff", "--no-color",
                                   "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", "HEAD"])
    status = subprocess.check_output(["git", "-C", repo, "status", "--porcelain"]).decode()
    masked = expected["masked"]
    actual = {"diff_sha256": hashlib.sha256(diff).hexdigest(), "status": status, "masked": masked}
    if actual != expected or Path(masked).exists():
        raise SystemExit("scripted judge did not receive the exact patch with the excluded path absent")
    git_checks[repo] = actual
result = Path(match.group(1))
result.parent.mkdir(parents=True, exist_ok=True)
result.write_text(json.dumps([plan["ratings"][path] for path in repos]), encoding="utf-8")
with Path(os.environ["FAKE_SCORE_CALLS"]).open("a", encoding="utf-8") as output:
    output.write(json.dumps({"argv": sys.argv[1:], "repos": repos,
                             "allowed_models": os.environ.get("ORC_ALLOWED_CODEX_MODELS"),
                             "effort": next((arg.split("=", 1)[1].strip('"') for arg in sys.argv[1:]
                                             if arg.startswith("model_reasoning_effort=")), None),
                             "git_checks": git_checks}) + chr(10))
''', encoding="utf-8")
    codex.chmod(0o755)
    return codex


def _local_task_provider(fakebin: Path, plan: Path) -> Path:
    """Write a correct, textually distinct solution and record the model actually allowed by the shim."""
    fakebin.mkdir(parents=True, exist_ok=True)
    codex = fakebin / "codex"
    codex.write_text(f"#!{sys.executable} -I\n" + '''
import json, os, re, sys
from pathlib import Path
model = None
for index, arg in enumerate(sys.argv[1:]):
    if arg == "--model" and index + 1 < len(sys.argv[1:]):
        model = sys.argv[index + 2]
    elif arg.startswith("--model="):
        model = arg.split("=", 1)[1]
if model is None:
    raise SystemExit("scripted task provider did not receive a model")
allowed = os.environ.get("ORC_ALLOWED_CODEX_MODELS")
if allowed != model:
    raise SystemExit(f"shim allowed {allowed!r}, expected only {model!r}")
effort = next((arg.split("=", 1)[1].strip('"') for arg in sys.argv[1:]
               if arg.startswith("model_reasoning_effort=")), None)
plan = json.loads(Path(os.environ["TASK_DIFFICULTY_PLAN"]).read_text())
events = Path(os.environ["TASK_DIFFICULTY_CALLS"])
attempt = int(os.environ["TASK_DIFFICULTY_ATTEMPT"])
expressions = plan["solutions"].get(model)
if expressions is None or attempt >= len(expressions):
    raise SystemExit("scripted task provider has no answer for this model attempt")
patch = Path.cwd() / "pkg" / "__init__.py"
patch.write_text("VALUE = " + expressions[attempt] + "\\n", encoding="utf-8")
outputs = re.findall(r"(?m)^- path: ([^\\n]+)$", sys.stdin.read())
if not outputs:
    raise SystemExit("scripted task provider did not find the workflow output path")
result = Path(outputs[-1])
if [model, attempt] not in plan.get("omit_delivery", []):
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text("true", encoding="utf-8")
with events.open("a", encoding="utf-8") as output:
    output.write(json.dumps({"model": model, "effort": effort, "allowed_models": allowed,
                             "argv": sys.argv[1:]}) + chr(10))
''', encoding="utf-8")
    codex.chmod(0o755)
    return codex


def test_control_means_runs_through_prepare_orchestrator_summary_and_c1(tmp_path, monkeypatch):
    """Three declared controls survive the public offline score path into C1's raw-rating join."""
    from experiments.orc_structural_search.qualification_io import package_digest
    from experiments.orc_structural_search.qualification_measure_v2 import pool_observation
    from tests.experiments.compare_harness_support import OUTSIDE_SANDBOX_MOUNTS, skip_without_sandbox
    from tests.experiments.qualification_support import qualified_v2, ref
    from tests.test_workflow_evaluated_invalidate import _cli

    skip_without_sandbox()
    controls = {"rule": "control-means-v1", "margin": 1, "error_rate": 0}
    evidence = tmp_path / "evidence"
    runtime = tmp_path / "runtime"
    task = evidence / "tasks" / "adaptive"
    (runtime / "pkg").mkdir(parents=True)
    (runtime / "pkg/calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(runtime, "init", "-q")
    _git(runtime, "add", "pkg/calc.py")
    subprocess.run(["git", "-C", str(runtime), "-c", "user.name=fixture", "-c",
                    "user.email=fixture@example.invalid", "commit", "-qm", "toy base"], check=True)
    base = _git(runtime, "rev-parse", "HEAD")
    (task / "anchors").mkdir(parents=True)
    (task / "seed").mkdir()
    (task / "task.txt").write_text("Make add return the sum.\n", encoding="utf-8")
    (task / "intent.txt").write_text("add returns a + b for every pair of numbers.\n", encoding="utf-8")
    (task / "base_commit").write_text(base + "\n", encoding="utf-8")
    for role, body in (
        ("upstream", "    return a + b"),
        ("stub", "    if (a, b) == (2, 3):\n        return 5\n    return a - b"),
        ("mutant", "    return a + b + 1"),
        ("partial", "    return a + b if a == b else a - b"),
    ):
        (task / "anchors" / f"adaptive-{role}.diff").write_text(_patch(runtime, body), encoding="utf-8")

    q = qualified_v2(evidence, runtime=runtime, tasks=[task], calibration=controls)
    judge = q.judges[0]
    OUTSIDE_SANDBOX_MOUNTS.mkdir(parents=True, exist_ok=True)
    outside = Path(tempfile.mkdtemp(dir=OUTSIDE_SANDBOX_MOUNTS))
    try:
        from experiments.compare import sandbox
        fakebin = outside / "fakebin"
        _local_rating_provider(fakebin)
        dependencies = sandbox.dependencies({"PATH": "", "HOME": str(outside)})
        dependencies["codex"] = str((fakebin / "codex").resolve())
        dependencies["environment"] = sorted(set(dependencies["environment"]) |
                                               {"FAKE_SCORE_PLAN", "FAKE_SCORE_CALLS"})
        sandbox_config = outside / "sandbox-dependencies.json"
        sandbox_config.write_text(json.dumps(dependencies), encoding="utf-8")
        monkeypatch.setenv("COMPARE_SANDBOX", str(sandbox_config))
        empty_home = outside / "empty-host-home"
        empty_home.mkdir()
        for name, value in (("HOME", empty_home), ("CODEX_HOME", empty_home / ".codex"),
                            ("CLAUDE_CONFIG_DIR", empty_home / ".claude")):
            monkeypatch.setenv(name, str(value))
        for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                     "CLAUDE_CODE_OAUTH_TOKEN_FILE"):
            monkeypatch.delenv(name, raising=False)
        pool = outside / "pool"
        fillers = [outside / "filler-1.diff", outside / "filler-2.diff"]
        for index, path in enumerate(fillers, 1):
            path.write_text(_new_file_patch(f"filler{index}"), encoding="utf-8")
        prepared = subprocess.run(
            [sys.executable, str(Path(__file__).parents[1] / "experiments/compare/prepare.py"), "calibrate",
             "--task", str(task), "--criterion", str(q.calibration), "--out", str(pool),
             "--runtime", str(runtime), "--judge", f"{judge}={q.bindings}",
             "--filler", str(fillers[0]), "--filler", str(fillers[1]),
             "--batches", "2", "--per-batch", "1", "--min-per-batch", "1", "--filler-seed", "1"],
            cwd=Path(__file__).parents[1], capture_output=True, text=True)
        assert prepared.returncode == 0, prepared.stderr
        mapping = json.loads((pool / "records/mapping.json").read_text(encoding="utf-8"))
        assert len(mapping["batches"]) == 2
        roles = json.loads(q.calibration.read_text(encoding="utf-8"))["anchors"][task.name]
        assert set(roles) == {"upstream", "stub", "mutant"}
        assert all({mapping["clones"][cid]["labels"][0] for cid in batch
                    if mapping["clones"][cid]["arm"] == "anchor"} == set(roles.values())
                   for batch in mapping["batches"])
        assert all("adaptive-partial" not in mapping["clones"][cid]["labels"]
                   for batch in mapping["batches"] for cid in batch)

        role_for_label = {label: role for role, label in roles.items()}
        total_by_role = ({"upstream": (4, 8), "stub": (4, 2), "mutant": (2, 4)})
        rating_by_path = {}
        for batch_index, batch in enumerate(mapping["batches"]):
            for cid in batch:
                clone = mapping["clones"][cid]
                label = clone["labels"][0]
                total = total_by_role[role_for_label[label]][batch_index] if clone["arm"] == "anchor" else 4
                scores = ["S2"] * (total // 2) + ["S1"] * (total % 2) + ["S0"] * (4 - (total + 1) // 2)
                rating_by_path[str(pool / "clones" / cid)] = {
                    "clone": str(pool / "clones" / cid), "completeness": scores[0], "correctness": scores[1],
                    "scope": scores[2], "layering": scores[3], "reason": "scripted fixture rating"}
        judge_home = pool / "judges" / mapping["judges"][judge]["dir"]
        plan = judge_home / "local-rating-plan.json"
        calls = judge_home / "tmp/local-provider-calls.jsonl"
        plan.write_text(json.dumps({"ratings": rating_by_path}), encoding="utf-8")
        inputs = json.loads((pool / f"records/score-inputs-{judge}.json").read_text(encoding="utf-8"))
        (judge_home / "inputs.json").write_text(json.dumps(inputs), encoding="utf-8")
        monkeypatch.setenv("PATH", closed_path(Path(__file__).parents[1] / 'experiments/compare/shim'))
        monkeypatch.setenv("FAKE_SCORE_PLAN", str(plan))
        monkeypatch.setenv("FAKE_SCORE_CALLS", "/tmp/local-provider-calls.jsonl")
        monkeypatch.setenv("COMPARE_ROOT", str(pool / "records/judges" / judge))
        monkeypatch.setenv("COMPARE_TREE", str(judge_home))
        monkeypatch.setenv("COMPARE_BASE", mapping["compare_base"])
        monkeypatch.setenv("COMPARE_SANDBOX", mapping["judges"][judge]["sandbox"]["declaration"])
        source = runtime / "experiments/compare/score_absolute.orc"
        provider_args = ["--entry-workflow", "score_absolute::score", "--source-root",
                         str(runtime / "experiments/compare"), "--provider-externs-file",
                         str(q.bindings)]
        compiled = _cli(judge_home, "compile", str(source), *provider_args)
        assert compiled.returncode == 0, compiled.stderr
        scored = _cli(judge_home, "run", str(source), *provider_args, "--input-file", "inputs.json",
                      "--state-dir", str(judge_home / "state"))
        assert scored.returncode == 0, scored.stderr
        assert len(calls.read_text(encoding="utf-8").splitlines()) == 2
        assert len(list((pool / "records/judges" / judge / "calls").glob("*"))) == 2

        state = judge_home / "state"
        run_root = next(path for path in state.iterdir() if path.is_dir())
        terminal = json.loads((run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()[-1])["value"]
        assert len(terminal) == len(mapping["batches"]) and all(
            row[component] in {"S0", "S1", "S2"}
            for batch in terminal for row in batch
            for component in ("completeness", "correctness", "scope", "layering"))
        scanned = subprocess.run(
            [sys.executable, str(Path(__file__).parents[1] / "experiments/compare/prepare.py"), "scan",
             "--pool", str(pool), "--judge", judge, "--hash", mapping["compare_base"]],
            cwd=Path(__file__).parents[1], capture_output=True, text=True)
        assert scanned.returncode == 0, scanned.stderr
        summarized = subprocess.run(
            [sys.executable, str(Path(__file__).parents[1] / "experiments/compare/summarize.py"),
             "--pool", str(pool), "--criterion", str(q.calibration)],
            cwd=Path(__file__).parents[1], capture_output=True, text=True)
        assert summarized.returncode == 0, summarized.stderr
        results = json.loads((pool / "records/results.json").read_text(encoding="utf-8"))
        assert results["calibration"]["passed"] is True
        entry = {"task_id": task.name, "stage": "A_prime", "criterion": ref(q.calibration),
                 "mapping": ref(pool / "records/mapping.json"), "results": ref(pool / "records/results.json"),
                 "patches": {cid: ref(pool / "records/patches" / f"{cid}.diff") for cid in mapping["clones"]}}
        study = json.loads(q.criterion.read_text(encoding="utf-8"))
        observation = pool_observation(entry, q.receipt.parent, study, q.criterion,
                                       {task.name: task}, {task.name: package_digest(task)})
        assert observation[1]["passed"] is True
        assert observation[2] == results["anchors"]
    finally:
        clones = outside / "pool/clones"
        if clones.exists():
            clones.chmod(0o755)
        shutil.rmtree(outside)


@pytest.mark.parametrize('functional,missing_delivery,review_environment,effort_contrast,sol_judge', [
    (False, False, False, False, False), (False, True, False, False, False),
    (False, False, True, False, False), (False, False, True, True, False),
    (False, False, True, True, True),
    (True, False, False, False, False), (True, True, False, False, False),
    (True, False, True, False, False), (True, True, True, False, False)],
    ids=['legacy-terra', 'legacy-missing', 'legacy-review', 'legacy-effort', 'legacy-sol-judge',
         'functional', 'functional-missing', 'functional-review', 'functional-missing-review'])
def test_task_difficulty_calibration_uses_four_natural_runs_and_canonical_gap(
        world, monkeypatch, functional, missing_delivery, review_environment, effort_contrast, sol_judge):
    """Historical and functional rubrics reach their public score paths with four natural runs."""
    import hashlib
    from experiments.compare import prepare, pool as pooling
    from tests.experiments.compare_harness_support import skip_without_sandbox

    skip_without_sandbox()
    archive = 'docs/plans/evidence'
    if review_environment:
        protected = world.task / 'seed' / archive / 'prior-result.txt'
        protected.parent.mkdir(parents=True)
        protected.write_text('protected archive must be absent from the review baseline\n')
    repo = Path(__file__).parents[1]
    judge = 'gpt-6.1-sol' if functional or sol_judge else 'gpt-5.6-terra'
    strong = 'sol_low' if functional else 'luna_high' if effort_contrast else 'terra_high'
    strong_model = judge if functional else 'gpt-5.6-luna' if effort_contrast else judge
    models = {"direct_task": "gpt-5.6-luna", strong: strong_model}
    efforts = ({"direct_task": "high", strong: "low"} if functional else
               {arm: 'low' if effort_contrast and arm == 'direct_task' else 'high' for arm in models})
    criterion = {
        "purpose": "calibration",
        "calibration_kind": "task_difficulty",
        "anchors": [],
        "arms": list(models),
        "runs_per_arm": {arm: 2 for arm in models},
        "arm_models": models,
        "judges": [judge],
        "rubric": ({"workflow": "score_functional.orc", "entry": "score_functional::score",
                    "criteria": ["quality"], "reference": None} if functional else
                   {"workflow": "score_absolute.orc", "entry": "score_absolute::score",
                    "criteria": ["completeness", "correctness", "scope", "layering"], "reference": None}),
        "primary": ([{"measure": f"{strong}.minus_control", "op": ">=", "value": 2},
                     {"measure": f"{strong}.mean", "op": ">", "value": 3},
                     {"measure": f"{strong}.mean", "op": "<", "value": 5}] if functional else
                    [{"measure": f"{strong}.minus_control", "op": ">=", "value": 2}]),
    }
    criterion_path = world.outside / "task-difficulty-criterion.json"
    if missing_delivery or effort_contrast or functional:
        criterion['natural_attempt_intake'] = 'terminal-single-call-patch-v1'
    if functional or effort_contrast:
        criterion['arm_efforts'] = efforts
    criterion_path.write_text(json.dumps(criterion), encoding="utf-8")
    root = world.outside / "task-difficulty-work"
    pool = root / "pool"
    plan = world.outside / "task-difficulty-plan.json"
    solutions = {"gpt-5.6-luna": ["2", "1 + 1", "int(2)", "3 - 1"] if effort_contrast else ["2", "1 + 1"]}
    if strong_model != "gpt-5.6-luna":
        solutions[strong_model] = ["int(2)", "3 - 1"]
    plan.write_text(json.dumps({"omit_delivery": [[judge, 1]] if missing_delivery else [], "solutions": solutions}),
                    encoding="utf-8")
    from tests.experiments.compare_harness_support import configure_test_sandbox
    _local_task_provider(world.fakebin, plan)
    configure_test_sandbox(world, monkeypatch, readonly_files=(plan,))

    # Freeze the current provider guard and scoring workflow into the committed fixture runtime.
    changed = []
    runtime_sources = ["experiments/compare/shim/claude", "experiments/compare/shim/codex",
                      "experiments/compare/shim/model-guard", "experiments/compare/sandbox.py",
                      "experiments/compare/codex-models-0.171.0.json"]
    if functional:
        runtime_sources.append("experiments/compare/score_functional.orc")
    for relative in runtime_sources:
        source, target = repo / relative, world.runtime / relative
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            changed.append(relative)
    if changed:
        _git(world.runtime, "add", *changed)
        subprocess.run(["git", "-C", str(world.runtime), "-c", "user.name=fixture", "-c",
                        "user.email=fixture@example.invalid", "commit", "-qm", "fixture functional scoring workflow"],
                       check=True)

    env = {**os.environ,
           "PATH": closed_path(world.runtime / 'experiments/compare/shim', world.fakebin),
           "TASK_DIFFICULTY_PLAN": str(plan), "TASK_DIFFICULTY_CALLS": "/tmp/task-difficulty-calls.jsonl"}
    records, captured_rows, views, events, attempts = [], {}, {}, [], {}
    for arm, model, number in (("direct_task", models["direct_task"], 1),
                               ("direct_task", models["direct_task"], 2),
                               (strong, models[strong], 1), (strong, models[strong], 2)):
        if arm == "direct_task":
            command = [sys.executable, str(repo / "experiments/compare/prepare.py"), "run",
                       "--task", str(world.task), "--arm", arm, "--root", str(root), "--runtime", str(world.runtime),
                       "--set", f"model={model}", "--set", f"effort={efforts[arm]}"]
            prepared = subprocess.run(command, cwd=repo, capture_output=True, text=True, check=False)
            assert prepared.returncode == 0, prepared.stderr
            run = root / "records" / arm / f"run-{number}"
        else:
            run = prepare.run_arm(world.task, arm, root, world.runtime,
                                  sets=(f"model={model}", f"effort={efforts[arm]}"),
                                  spec=prepare.arm_spec("direct_task", world.runtime))
        metadata = json.loads((run / "record.json").read_text(encoding="utf-8"))
        inputs = json.loads((run / "inputs.json").read_text(encoding="utf-8"))
        assert inputs["model"] == model and inputs["effort"] == efforts[arm]
        assert f"COMPARE_CODEX_MODELS={model}" in metadata["command"]
        attempt = attempts.get(model, 0)
        attempts[model] = attempt + 1
        run_env = {**env, "TASK_DIFFICULTY_ATTEMPT": str(attempt)}
        executed = subprocess.run(["bash", str(run / "command.sh")], cwd=metadata["cwd"], env=run_env,
                                  capture_output=True, text=True, timeout=120, check=False)
        omitted = missing_delivery and arm == strong and number == 2
        assert bool(executed.returncode) == omitted, executed.stderr
        collected = prepare.collect(run)
        assert collected['outcome'] == ('failed' if omitted else 'completed') and collected['calls'] == 1
        assert (run / 'collected/final.diff').exists() is not omitted
        assert prepare.scan(run, world.solution) == []
        event_log = Path(metadata["tree"]) / "tmp/task-difficulty-calls.jsonl"
        assert len(event_log.read_text(encoding="utf-8").splitlines()) == 1
        actual_event = json.loads(event_log.read_text(encoding="utf-8").splitlines()[0])
        events.append(actual_event)
        assert (actual_event['model'], actual_event['effort']) == (model, efforts[arm])
        if functional or missing_delivery or effort_contrast:
            # Scripted native evidence is deliberately synthetic; this smoke never contacts a provider.
            native = world.outside / f'native-{arm}-{number}.jsonl'
            native.write_text(json.dumps({'type': 'session_meta', 'payload': {'cwd': metadata['cwd']}}) + '\n' +
                              json.dumps({'type': 'turn_context', 'payload': {
                                  'model': actual_event['model'], 'effort': actual_event['effort']}}) + '\n')
            receipt = world.outside / f'receipt-{arm}-{number}.json'
            receipt.write_text(json.dumps({'provider_calls': 1, 'native_session_paths': [str(native)],
                'receipt_usage': [{'provider': 'codex', 'call_id': '1', 'status': 'complete', 'usage': [
                    {'model': model, 'charge_tokens': {'input': 1}, 'provenance': {
                        'model_source': 'turn_context.model', 'complete_native_transcript': True,
                        'session_sha256': 'sha256:' + hashlib.sha256(native.read_bytes()).hexdigest()}}]}]}))
            captured_rows[str(run)], views[str(run)] = pooling.natural_attempt(run, receipt, model, efforts[arm])
        records.append(run)

    assert len(events) == 4
    assert {model: sum(row["model"] == model for row in events) for model in models.values()} == {
        model: 2 * list(models.values()).count(model) for model in models.values()}
    if functional or effort_contrast:
        assert {effort: sum(row['effort'] == effort for row in events) for effort in ('low', 'high')} == {'low': 2, 'high': 2}
    assert all(row["allowed_models"] == row["model"] for row in events)
    assert len({(run / 'calls/1/patch-cand-1.diff').read_bytes() for run in records}) == 4
    assert not (world.task / "hidden").exists() and not (world.task / "anchors").exists()

    providers = world.outside / "codex-judge.providers.json"
    providers.write_text(json.dumps({"providers.judge": "codex_unrestricted_workspace"}), encoding="utf-8")
    if functional or missing_delivery or effort_contrast:
        usable = {arm: [(run, view) for run, view in views.items() if view['arm'] == arm] for arm in models}
        pooling.write_pool(world.task, criterion_path, pool, [f'{judge}={providers}'], next(iter(views.values())),
                           captured_rows, pooling.compose(usable), review_exclude=(archive,) if review_environment else ())
    elif review_environment:
        originals = {str(run): json.loads((run / 'record.json').read_text()) for run in records}
        rows, usable = pooling.pool_runs(originals)
        pooling.write_pool(world.task, criterion_path, pool, [f'{judge}={providers}'], next(iter(originals.values())),
                           rows, pooling.compose(usable), review_exclude=(archive,))
    else:
        pooled = subprocess.run(
            [sys.executable, str(repo / "experiments/compare/prepare.py"), "pool", "--task", str(world.task),
             "--criterion", str(criterion_path), "--out", str(pool), "--judge", f"{judge}={providers}",
             *(str(run) for run in records)],
            cwd=repo, capture_output=True, text=True, check=False)
        assert pooled.returncode == 0, pooled.stderr
    mapping = json.loads((pool / "records/mapping.json").read_text(encoding="utf-8"))
    assert len(mapping["clones"]) == 4 and len(mapping["batches"]) == 1
    assert len(mapping["batches"][0]) == 4 and set(mapping["batches"][0]) == set(mapping["clones"])
    assert "references" not in mapping
    assert all(clone["arm"] in models and clone["labels"] == ["final"]
               and clone["run"] in {str(run.resolve()) for run in records}
               for clone in mapping["clones"].values())
    assert {clone["arm"] for clone in mapping["clones"].values()} == set(models)

    ratings = {}
    for cid, clone in mapping["clones"].items():
        score = "S2" if clone["arm"] == "direct_task" else "S4"
        ratings[str(pool / "clones" / cid)] = ({
            "clone": str(pool / "clones" / cid), "quality": score, "reason": "scripted offline rating"}
            if functional else {
                "clone": str(pool / "clones" / cid), "completeness": "S2", "correctness": "S2",
                "scope": "S1" if clone["arm"] == "direct_task" else "S2",
                "layering": "S1" if clone["arm"] == "direct_task" else "S2",
                "reason": "scripted offline rating"})
    judge_home = pool / "judges" / mapping["judges"][judge]["dir"]
    rating_plan, rating_calls = judge_home / "rating-plan.json", judge_home / "tmp/rating-calls.jsonl"
    git_checks = {}
    if review_environment:
        for cid, clone in mapping['clones'].items():
            directory = pool / 'clones' / cid
            raw = (Path(clone['run']) / 'calls/1/patch-cand-1.diff').read_bytes()
            source = json.loads((Path(clone['run']) / 'record.json').read_text())['cwd']
            git_checks[str(directory)] = {'diff_sha256': hashlib.sha256(raw).hexdigest(),
                'status': subprocess.check_output(['git', '-C', source, 'status', '--porcelain']).decode(),
                'masked': str(directory / archive)}
    rating_plan.write_text(json.dumps({"ratings": ratings, 'git_checks': git_checks}), encoding="utf-8")
    _local_rating_provider(world.fakebin)
    score_inputs = json.loads((pool / f"records/score-inputs-{judge}.json").read_text(encoding="utf-8"))
    (judge_home / "inputs.json").write_text(json.dumps(score_inputs), encoding="utf-8")
    monkeypatch.setenv("PATH", closed_path(world.runtime / 'experiments/compare/shim', world.fakebin))
    monkeypatch.setenv("FAKE_SCORE_PLAN", str(rating_plan))
    monkeypatch.setenv("FAKE_SCORE_CALLS", "/tmp/rating-calls.jsonl")
    monkeypatch.setenv("COMPARE_ROOT", str(pool / "records/judges" / judge))
    monkeypatch.setenv("COMPARE_TREE", str(judge_home))
    monkeypatch.setenv("COMPARE_BASE", mapping["compare_base"])
    monkeypatch.setenv("COMPARE_CODEX_MODELS", judge)
    monkeypatch.setenv("COMPARE_SANDBOX", mapping["judges"][judge]["sandbox"]["declaration"])
    workflow = "score_functional" if functional else "score_absolute"
    source = world.runtime / f"experiments/compare/{workflow}.orc"
    provider_args = ["--entry-workflow", f"{workflow}::score", "--source-root",
                     str(world.runtime / "experiments/compare"), "--provider-externs-file", str(providers)]
    compiled = _cli(judge_home, "compile", str(source), *provider_args)
    assert compiled.returncode == 0, compiled.stderr
    scored = _cli(judge_home, "run", str(source), *provider_args, "--input-file", "inputs.json",
                  "--state-dir", str(judge_home / "state"))
    assert scored.returncode == 0, scored.stderr
    judge_events = [json.loads(line) for line in rating_calls.read_text(encoding="utf-8").splitlines()]
    assert len(judge_events) == 1 and judge_events[0]["allowed_models"] == judge
    assert judge_events[0]['effort'] == 'high'
    assert judge_events[0]['git_checks'] == git_checks
    assert "--model" in judge_events[0]["argv"] and judge in judge_events[0]["argv"]
    assert f"COMPARE_CODEX_MODELS={judge}" in (pool / f"records/score-{judge}.sh").read_text(encoding="utf-8")

    scan = subprocess.run(
        [sys.executable, str(repo / "experiments/compare/prepare.py"), "scan", "--pool", str(pool),
         "--judge", judge, "--hash", world.solution],
        cwd=repo, capture_output=True, text=True, check=False)
    assert scan.returncode == 0, scan.stderr
    assert "0 hits" in scan.stdout
    verified = subprocess.run([sys.executable, str(repo / "experiments/compare/prepare.py"), "verify-pool",
                               "--pool", str(pool)], cwd=repo, capture_output=True, text=True, check=False)
    assert verified.returncode == 0, verified.stderr
    summarized = subprocess.run(
        [sys.executable, str(repo / "experiments/compare/summarize.py"), "--pool", str(pool),
         "--criterion", str(criterion_path)],
        cwd=repo, capture_output=True, text=True, check=False)
    assert summarized.returncode == 0, summarized.stderr
    results = json.loads((pool / "records/results.json").read_text(encoding="utf-8"))
    assert len(results['runs']) == 4 and all(not row['excluded'] for row in results['runs'])
    failed = [row for row in results['runs'] if row['outcome'] == 'failed']
    assert len(failed) == int(missing_delivery)
    if missing_delivery:
        assert failed[0]['failure']['code'] == 'provider_result_missing'
        assert failed[0]['value'] == (4 if functional else 8)
        original = records[-1]
        assert json.loads((original / 'record.json').read_text())['patches'] == {}
        assert not list(Path(views[str(original)]['state_root']).rglob('result.json'))
    assert results["measures"]["direct_task.runs"] == 2
    assert results["measures"][f"{strong}.runs"] == 2
    assert results["measures"][f"{strong}.minus_control"] == 2
    assert results["verdict"]["primary"] == ([
        {"measure": f"{strong}.minus_control", "op": ">=", "value": 2, "observed": 2, "met": True},
        {"measure": f"{strong}.mean", "op": ">", "value": 3, "observed": 4, "met": True},
        {"measure": f"{strong}.mean", "op": "<", "value": 5, "observed": 4, "met": True},
    ] if functional else [
        {"measure": f"{strong}.minus_control", "op": ">=", "value": 2, "observed": 2, "met": True}])
    if functional:
        assert results["measures"][f"{strong}.mean"] == 4
    assert results["anchors"] == [] and "calibration" not in results
