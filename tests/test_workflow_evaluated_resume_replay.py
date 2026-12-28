from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

from orchestrator.contracts.closed_program.sites import _ast_nodes
from orchestrator.contracts.prompt_contract import render_output_bundle_contract_block
from orchestrator.contracts.prompt_json_shape import render_json_shape_contract_block
from orchestrator.workflow.evaluated.authority import load_run_authority
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from tests.test_workflow_evaluated_providers import (
    SOURCE,
    _cli as _provider_cli,
    _fixture as _provider_fixture,
    _requests,
)
from tests.test_workflow_evaluated_resume import _resume_cli, _snapshot
from tests.test_workflow_evaluated_resume_kills import (
    _cli as _env_cli,
    _env,
    _kill_after_first_commit,
)
from tests.test_workflow_evaluated_cli import _run_cli
from tests.agent_session_shims import closed_path


def _create_completed_three_command_run(tmp_path: Path) -> Path:
    source = tmp_path / "replay.orc"
    source.write_text(
        '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
          (defmodule replay) (export run)
          (defworkflow run () -> Int
            (let* ((first (command-result first :argv ("python" "first.py") :returns Int))
                   (second (command-result second :argv ("python" "second.py" first) :returns Int))
                   (third (command-result third :argv ("python" "third.py" second) :returns Int)))
              third)))''',
        encoding="utf-8",
    )
    scripts = {
        "first.py": ("first", "1"),
        "second.py": ("second", "2"),
        "third.py": ("third", "3"),
    }
    for filename, (name, value) in scripts.items():
        (tmp_path / filename).write_text(
            "import os, sys\nfrom pathlib import Path\n"
            f'Path("dispatches.txt").open("a", encoding="utf-8").write("{name}:" + ",".join(sys.argv[1:]) + "\\n")\n'
            f'Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("{value}", encoding="utf-8")\n',
            encoding="utf-8",
        )
    boundaries = tmp_path / "commands.json"
    boundaries.write_text(
        json.dumps({name: {"stable_command": ["python", f"{name}.py"], "closure": [f"{name}.py"]}
                    for name in ("first", "second", "third")}),
        encoding="utf-8",
    )

    result = _run_cli(tmp_path, str(source), "--command-boundaries-file", str(boundaries))
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "dispatches.txt").read_text(encoding="utf-8").splitlines() == [
        "first:", "second:1", "third:2"
    ]
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    return run_root


def _assert_completed_resume_is_readonly_with_torn_tail(tmp_path: Path, run_root: Path) -> None:
    (run_root / "state.json").write_text('{"status":"stale"}', encoding="utf-8")
    with (run_root / "memo.jsonl").open("ab") as stream:
        stream.write(b'{"record":"partial"')
    completed_snapshot = _snapshot(tmp_path / ".orchestrate")
    for _ in range(2):
        completed = _resume_cli(tmp_path, run_root.name)
        assert completed.returncode == 0, completed.stderr
        assert _snapshot(tmp_path / ".orchestrate") == completed_snapshot
    assert (run_root / "state.json").read_text(encoding="utf-8") == '{"status":"stale"}'
    assert (run_root / "memo.jsonl").read_bytes().endswith(b'{"record":"partial"')


def _assert_changed_completed_effect_refuses_without_dispatch(tmp_path: Path, run_root: Path) -> None:
    second = tmp_path / "second.py"
    second.write_text(second.read_text(encoding="utf-8") + "# changed closure\n", encoding="utf-8")
    before = _snapshot(tmp_path / ".orchestrate")
    resumed = _resume_cli(tmp_path, run_root.name)

    assert resumed.returncode == 2, resumed.stderr
    assert "effect_input_diverged" in resumed.stderr
    assert (tmp_path / "dispatches.txt").read_text(encoding="utf-8").splitlines() == [
        "first:", "second:1", "third:2"
    ]
    assert _snapshot(tmp_path / ".orchestrate") == before


def test_completed_resume_replays_ordered_commits_before_returning_terminal(tmp_path: Path) -> None:
    run_root = _create_completed_three_command_run(tmp_path)
    _assert_completed_resume_is_readonly_with_torn_tail(tmp_path, run_root)
    _assert_changed_completed_effect_refuses_without_dispatch(tmp_path, run_root)


def test_completed_terminal_halt_compares_bool_and_int_canonically(tmp_path: Path) -> None:
    source = tmp_path / "scalar.orc"
    source.write_text(
        '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
          (defmodule scalar) (export run) (defworkflow run () -> Int 1))''',
        encoding="utf-8",
    )
    result = _run_cli(tmp_path, str(source))
    assert result.returncode == 0, result.stderr
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    memo_path = run_root / "memo.jsonl"
    rows = [json.loads(line) for line in memo_path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["outcome"] == "completed" and rows[-1]["value"] == 1
    rows[-1]["value"] = True
    memo_path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows))
    before = _snapshot(tmp_path / ".orchestrate")

    resumed = _resume_cli(tmp_path, run_root.name)

    assert resumed.returncode == 2, resumed.stderr
    assert "memo_inconsistent" in resumed.stderr
    assert _snapshot(tmp_path / ".orchestrate") == before


def test_completed_resume_does_not_sweep_an_unreached_command_closure(tmp_path: Path) -> None:
    source = tmp_path / "dormant.orc"
    source.write_text(
        '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
          (defmodule dormant) (export run)
          (defworkflow run () -> Int
            (if false
                (command-result unused :argv ("python" "unused.py") :returns Int)
                0)))''',
        encoding="utf-8",
    )
    boundaries = tmp_path / "commands.json"
    boundaries.write_text(json.dumps({"unused": {
        "stable_command": ["python", "unused.py"], "closure": ["missing-helper.py"]
    }}), encoding="utf-8")

    result = _run_cli(tmp_path, str(source), "--command-boundaries-file", str(boundaries))

    assert result.returncode == 0, result.stderr
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    before = _snapshot(tmp_path / ".orchestrate")
    resumed = _resume_cli(tmp_path, run_root.name)

    assert resumed.returncode == 0, resumed.stderr
    assert _snapshot(tmp_path / ".orchestrate") == before
    assert not (tmp_path / "unused.py").exists()


def _create_failed_attempt_without_terminal(tmp_path: Path, monkeypatch):
    from tests.test_workflow_evaluated_command_lifecycle import _program, _publish
    from orchestrator.workflow.evaluated import runtime as runtime_module
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.memo import memo_writer_lock, read_memo
    from orchestrator.workflow.evaluated.machine import site_classes

    class Interrupted(BaseException):
        pass

    script = tmp_path / "probe.py"
    original_script = (
        "import os, sys\nfrom pathlib import Path\n"
        "target = Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH'])\n"
        "Path('dispatches.txt').open('a', encoding='utf-8').write(target.parent.name + '\\n')\n"
        "if target.parent.name == 'attempt-1':\n"
        "    Path(__file__).open('a', encoding='utf-8').write('# changed by its own attempt\\n'); sys.exit(9)\n"
        "target.write_text('5', encoding='utf-8')\n"
    )
    script.write_text(original_script, encoding="utf-8")
    _source, program = _program(
        tmp_path,
        '(command-result emit :argv ("python" "probe.py") :returns Int)',
        bindings={"emit": "probe.py"},
    )
    with _publish(tmp_path, program) as authority:
        real_append = runtime_module.append_record

        def stop_after_failed(path, record, **kwargs):
            entry = real_append(path, record, **kwargs)
            if record["record"] == "failed":
                raise Interrupted()
            return entry

        with monkeypatch.context() as patched:
            patched.setattr(runtime_module, "append_record", stop_after_failed)
            try:
                runtime_module.execute_pure_run(authority, {}, run_id="run-1", workspace=tmp_path)
            except Interrupted:
                pass
            else:
                raise AssertionError("failed attempt was not interrupted before terminal")

    run_root = tmp_path / ".state" / "runs" / "run-1"
    return run_root, load_run_authority(run_root), script, original_script


def _assert_failed_baseline_refusal(authority, workspace: Path, before: bytes) -> None:
    from orchestrator.workflow.evaluated import runtime as runtime_module
    from orchestrator.workflow.evaluated.memo import memo_writer_lock
    from tests.test_workflow_evaluated_resume import _snapshot

    with memo_writer_lock(authority.run_root):
        refused = runtime_module.execute_pure_resume(
            authority, {}, run_id="run-1", workspace=workspace
        )
    assert refused == (2, None)
    assert authority.memo_path.read_bytes().endswith(b'{"record":"partial"')
    assert _snapshot(workspace / ".state") == before


def _assert_failed_baseline_retries_once(authority, workspace: Path, script, original_script, attempt_one, old_attempt_evidence):
    from orchestrator.workflow.evaluated import runtime as runtime_module
    from orchestrator.workflow.evaluated.memo import memo_writer_lock
    from tests.test_workflow_evaluated_resume import _snapshot

    script.write_text(original_script, encoding="utf-8")
    with memo_writer_lock(authority.run_root):
        resumed = runtime_module.execute_pure_resume(
            authority, {}, run_id="run-1", workspace=workspace
        )
    assert resumed == (0, 5)
    rows = [json.loads(line) for line in authority.memo_path.read_text(encoding="utf-8").splitlines()]
    assert [row["attempt"] for row in rows if row["record"] == "started"] == [1, 2]
    assert {path.name: path.read_bytes() for path in attempt_one.iterdir()} == old_attempt_evidence
    assert (workspace / "dispatches.txt").read_text(encoding="utf-8").splitlines() == [
        "attempt-1", "attempt-2"
    ]


def test_resume_preflights_failed_attempt_baseline_before_tail_repair(tmp_path: Path, monkeypatch) -> None:
    from orchestrator.workflow.evaluated.memo import read_memo
    from orchestrator.workflow.evaluated.machine import site_classes

    run_root, authority, script, original_script = _create_failed_attempt_without_terminal(tmp_path, monkeypatch)
    snapshot = read_memo(authority.memo_path, site_classes(authority.program))
    assert snapshot.pending_starts == {} and snapshot.terminal is None
    assert [entry.data["record"] for entry in snapshot.entries] == ["started", "failed"]
    attempt_one = next(run_root.glob("effects/*/attempt-1"))
    old_attempt_evidence = {path.name: path.read_bytes() for path in attempt_one.iterdir()}
    with authority.memo_path.open("ab") as stream:
        stream.write(b'{"record":"partial"')
    before = _snapshot(tmp_path / ".state")
    script.write_text(original_script + "# changed implementation bytes\n", encoding="utf-8")

    _assert_failed_baseline_refusal(authority, tmp_path, before)
    _assert_failed_baseline_retries_once(
        authority, tmp_path, script, original_script, attempt_one, old_attempt_evidence
    )


def test_completed_provider_resume_reuses_deleted_must_exist_result_twice(tmp_path: Path, monkeypatch) -> None:
    source = SOURCE.replace(
        "(defrecord Result (ok Bool))",
        '(defpath Artifact :kind relpath :under "artifacts/work" :must-exist true)',
    ).replace("Result", "Artifact")
    fixture = _provider_fixture(tmp_path, source)
    artifact = tmp_path / "artifacts" / "work" / "saved.txt"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("committed output\n", encoding="utf-8")
    monkeypatch.setenv("PATH", closed_path(tmp_path / "bin"))
    result = _provider_cli(tmp_path, fixture, payload='"artifacts/work/saved.txt"')

    assert result.returncode == 0, result.stderr
    run_root = next((tmp_path / ".orchestrate" / "runs").iterdir())
    rows = [json.loads(line) for line in (run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()]
    committed = next(row for row in rows if row["record"] == "committed")
    assert committed["value"] == "artifacts/work/saved.txt"
    artifact.unlink()
    (run_root / "state.json").write_text('{"status":"stale"}', encoding="utf-8")
    with (run_root / "memo.jsonl").open("ab") as stream:
        stream.write(b'{"record":"partial"')
    before = _snapshot(tmp_path / ".orchestrate")

    for _ in range(2):
        resumed = _resume_cli(tmp_path, run_root.name)
        assert resumed.returncode == 0, resumed.stderr
        assert _snapshot(tmp_path / ".orchestrate") == before
    assert len(_requests(tmp_path)) == 1
    assert not artifact.exists()
    _assert_provider_replay_skips_result_validation(tmp_path, run_root, before, monkeypatch)


def _assert_provider_replay_skips_result_validation(tmp_path: Path, run_root: Path, before, monkeypatch) -> None:
    from orchestrator.workflow.evaluated import commands as command_module
    from orchestrator.cli.commands.resume import resume_workflow

    validations = []

    def forbidden_validation(*args, **kwargs):
        validations.append((args, kwargs))
        raise AssertionError("completed provider replay revalidated committed result bytes")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(command_module, "_validate_result_bytes", forbidden_validation)
    assert resume_workflow(run_root.name) == 0
    assert validations == []
    assert _snapshot(tmp_path / ".orchestrate") == before


def test_public_pure_failure_resume_twice_preserves_failed_terminal(tmp_path: Path) -> None:
    from orchestrator.workflow.evaluated.memo import read_memo

    source = tmp_path / "failure.orc"
    source.write_text(
        '(workflow-lisp (:language "0.1") (:target-dsl "2.41") '
        '(defmodule failure) (export run) '
        '(defworkflow run ((divisor Float)) -> Float (/ 1.0 divisor)))\n',
        encoding="utf-8",
    )
    run = _run_cli(tmp_path, str(source), "--input", "divisor=0")
    assert run.returncode == 1
    run_root = next((tmp_path / ".orchestrate" / "runs").iterdir())
    before = _snapshot(tmp_path / ".orchestrate")

    for _ in range(2):
        resumed = _resume_cli(tmp_path, run_root.name)
        assert resumed.returncode in {1, 2}, resumed.stderr
        assert "pure_expr_division_by_zero" in resumed.stderr
        assert _snapshot(tmp_path / ".orchestrate") == before
    terminal = read_memo(run_root / "memo.jsonl", {}).terminal
    assert terminal is not None
    assert terminal.data["outcome"] == "failed"
    assert terminal.data["code"] == "pure_expr_division_by_zero"


_TWO_PROVIDER_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Review (ok Bool))
  (defworkflow run ((message String)) -> Review
    (let* ((first (provider-result providers.review :prompt prompts.base
                    :inputs (message) :model "chosen-model" :effort "low" :returns Review))
           (second (provider-result providers.review :prompt prompts.base
                    :inputs (message first) :model "chosen-model" :effort "low" :returns Review)))
      second)))
'''


def _two_provider_case(root: Path) -> list[str]:
    root.mkdir(parents=True)
    source, providers, prompts, _request = _provider_fixture(root, _TWO_PROVIDER_SOURCE)
    return ["run", str(source), "--source-root", str(root), "--provider-externs-file", str(providers),
            "--prompt-externs-file", str(prompts), "--input", "message=typed input"]


def _memo_rows(run_root: Path) -> list[dict]:
    return [json.loads(line) for line in (run_root / "memo.jsonl").read_text(encoding="utf-8").splitlines()]


def _rewrite_input_parts(run_root: Path, identity: str, change) -> None:
    """Edit one effect's `started`/`committed` parts and keep each row's `input_digest` consistent."""
    rows = _memo_rows(run_root)
    for row in rows:
        if row.get("identity") == identity and row["record"] in {"started", "committed"}:
            change(row["input_parts"])
            row["input_digest"] = canonical_sha256(row["input_parts"])
    (run_root / "memo.jsonl").write_text("".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in rows
    ), encoding="utf-8")


def _record_as_pre_delivery_package(root: Path, run_root: Path, identity: str) -> None:
    """Make a committed provider effect look as the package before the `delivery` part recorded it:
    a `legacy` contract block in the prompt and its digest, and no `delivery` part."""
    (commit,) = [row for row in _memo_rows(run_root) if row["record"] == "committed" and row["identity"] == identity]
    provider = next(node for node in _ast_nodes(load_run_authority(run_root).program.tree["body"])
                    if node.get("class") == "provider")
    payload = {**provider["contract"]["payload"],
               "path": Path(os.path.relpath(run_root / commit["result_path"], root)).as_posix()}
    prompt_file = run_root / Path(commit["result_path"]).parent / "prompt.txt"
    prompt = prompt_file.read_text(encoding="utf-8")
    file_block = render_json_shape_contract_block(provider["contract"], provider["result"], payload["path"])
    assert prompt.count(file_block) == 1
    legacy_prompt = prompt.replace(file_block, render_output_bundle_contract_block(payload, delivery="legacy"))
    prompt_file.write_text(legacy_prompt, encoding="utf-8")

    def legacy_parts(parts):
        del parts["delivery"]
        parts["prompt"] = "sha256:" + hashlib.sha256(legacy_prompt.encode("utf-8")).hexdigest()

    _rewrite_input_parts(run_root, identity, legacy_parts)


def test_resume_reuses_a_provider_commit_recorded_before_the_delivery_part(tmp_path: Path) -> None:
    """Design scenario 1: the pre-change commit replays as `legacy` without dispatch; the pending effect runs `file/2`."""
    baseline, interrupted = tmp_path / "baseline", tmp_path / "interrupted"
    baseline_args, interrupted_args = _two_provider_case(baseline), _two_provider_case(interrupted)
    assert _env_cli(baseline, baseline_args, _env(baseline, provider=True)).returncode == 0
    (baseline_run,) = (baseline / ".orchestrate" / "runs").iterdir()
    expected = _memo_rows(baseline_run)[-1]["value"]
    env = _env(interrupted, provider=True)
    first = _kill_after_first_commit(interrupted, interrupted_args, env)
    (run_root,) = (interrupted / ".orchestrate" / "runs").iterdir()
    _record_as_pre_delivery_package(interrupted, run_root, first)
    first_rows = _memo_rows(run_root)
    assert [row["record"] for row in first_rows] == ["started", "committed"]
    assert len(_requests(interrupted)) == 1

    resumed = _env_cli(interrupted, ["resume", run_root.name], env)

    assert resumed.returncode == 0, resumed.stderr
    rows = _memo_rows(run_root)
    assert rows[:2] == first_rows
    second = [row for row in rows if row["record"] in {"started", "committed"} and row["identity"] != first]
    assert [row["record"] for row in second] == ["started", "committed"]
    assert {row["input_parts"]["delivery"] for row in second} == {canonical_sha256("file/2")}
    assert rows[-1]["record"] == "terminal" and rows[-1]["value"] == expected
    (_first_request, second_request) = _requests(interrupted)
    assert second_request["env"]["ORCHESTRATOR_PROVIDER_ATTEMPT_SITE_KEY"] == (
        "sha256:" + hashlib.sha256(second[0]["identity"].encode()).hexdigest())


def test_resume_refuses_a_provider_commit_with_an_unknown_delivery_rendering(tmp_path: Path) -> None:
    fixture = _provider_fixture(tmp_path, SOURCE)
    assert _provider_cli(tmp_path, fixture).returncode == 0
    (run_root,) = (tmp_path / ".orchestrate" / "runs").iterdir()
    (commit,) = [row for row in _memo_rows(run_root) if row["record"] == "committed"]
    _rewrite_input_parts(run_root, commit["identity"], lambda parts: parts.update(delivery=canonical_sha256("file/0")))
    before = _snapshot(tmp_path / ".orchestrate")
    requests_before = (tmp_path / "requests.jsonl").read_bytes()

    resumed = _env_cli(tmp_path, ["resume", run_root.name], _env(tmp_path, provider=True))

    assert resumed.returncode == 2, resumed.stderr
    assert any("[effect_input_diverged]" in line and "delivery" in line for line in resumed.stderr.splitlines())
    assert _snapshot(tmp_path / ".orchestrate") == before
    assert (tmp_path / "requests.jsonl").read_bytes() == requests_before


_PRE_CHANGE = Path(__file__).parent / "fixtures" / "provider_delivery_pre_change"


def _pre_change_workspace(root: Path, fixture: Path = _PRE_CHANGE) -> list[str]:
    """The fixture's sources and fake provider in `root`; returns the `run` arguments."""
    root.mkdir(parents=True)
    for name in ("main.orc", "providers.json", "prompts.json", "prompt.md"):
        shutil.copy2(fixture / name, root / name)
    shim = root / "bin" / "codex"
    shim.parent.mkdir()
    shim.write_text(f"#!{sys.executable}\n" + (fixture / "codex_shim.py").read_text(encoding="utf-8"),
                    encoding="utf-8")
    shim.chmod(0o700)
    return ["run", str(root / "main.orc"), "--source-root", str(root), "--provider-externs-file",
            str(root / "providers.json"), "--prompt-externs-file", str(root / "prompts.json"),
            "--input", "message=typed input"]


_RECORDED_235 = {"provider_delivery_pre_change": "20261013T200020Z-4ihtxh",
                 "provider_delivery_file1": "20261013T224630Z-j8nqd4"}


def _without_price_table(report: str) -> str:
    """The price table line names the runtime's current table, not anything the run recorded."""
    return "".join(line for line in report.splitlines(keepends=True) if not line.startswith("- price_table:"))


@pytest.mark.parametrize("fixture", sorted(_RECORDED_235))
def test_recorded_235_run_is_reported_and_refused_by_every_continuing_command(tmp_path, fixture):
    """Ruling R5 of the one-target cut: these runs were committed by packages that predate 2.40 (one before the
    `delivery` part, one with `file/1`) and are never regenerated. `report` reads them as Task 0 recorded; every
    command that continues or rewrites a run refuses with `run_target_retired` and changes no byte (ruling R3)."""
    from orchestrator.cli.commands import repl as repl_cli
    from tests.test_executor_retirement_cutoff import tree

    source = Path(__file__).parent / "fixtures" / fixture
    root, run_id = tmp_path / "workspace", _RECORDED_235[fixture]
    _pre_change_workspace(root, source)
    shutil.copytree(source / "runs", root / ".orchestrate" / "runs")
    identity = _memo_rows(root / ".orchestrate" / "runs" / run_id)[1]["identity"]
    before = tree(root)
    recorded = (Path(__file__).parent / "fixtures" / "one_target_cut" / f"report-{fixture}.md").read_text()

    report = _env_cli(root, ["report", "--run-id", run_id], _env(root, provider=True))
    assert report.returncode == 0, report.stderr
    assert _without_price_table(report.stdout) == _without_price_table(recorded)
    for argv in (["resume", run_id], ["resume", run_id, "--accept-changes"], ["invalidate", run_id, identity],
                 ["input", "answer", run_id, "request", "--value", "1", "--by", "operator"]):
        refused = _env_cli(root, argv, _env(root, provider=True))
        assert refused.returncode == 2 and "[run_target_retired]" in refused.stderr, (argv, refused.stderr)
        assert "v0.2.1" in refused.stderr
        assert tree(root) == before, argv
    with pytest.raises(repl_cli.ReplRefusal) as attach:
        repl_cli._dispatch(repl_cli.ReplSession(workspace=root, state_dir=None), f":attach {run_id}")
    assert attach.value.code == "run_target_retired"
    assert tree(root) == before
    assert not (tmp_path / "requests.jsonl").exists() and not (root / "requests.jsonl").exists()


@pytest.mark.parametrize("fixture", sorted(_RECORDED_235))
def test_recorded_235_run_is_read_by_the_monitor_and_the_dashboard_without_a_resume_suggestion(tmp_path, fixture):
    """The monitor and the dashboard read a run at a 2.35 label and offer `report`; in place of `resume` they say
    what `resume` would refuse with (ruling R3). Neither changes a byte."""
    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.dashboard.server import DashboardApp
    from orchestrator.monitor.classifier import classify_run
    from orchestrator.monitor.messages import render_event_email
    from orchestrator.monitor.scanner import scan_monitor_runs
    from tests.test_executor_retirement_cutoff import tree
    from tests.test_workflow_evaluated_monitor import _config

    source = Path(__file__).parent / "fixtures" / fixture
    root, run_id = tmp_path / "workspace", _RECORDED_235[fixture]
    _pre_change_workspace(root, source)
    shutil.copytree(source / "runs", root / ".orchestrate" / "runs")
    before = tree(root)

    (run,) = scan_monitor_runs(_config(root))
    body = render_event_email(classify_run(run, stale_after_seconds=1), _config(root)).get_content()
    commands = body.split("Suggested commands:\n", 1)[1]
    assert f"orchestrator report --run-id {run_id}" in commands
    assert "orchestrator resume" not in commands
    assert f"resume: [run_target_retired] run {run_id} was recorded at target DSL 2.35" in commands

    app = DashboardApp(RunScanner([root]))
    listing, page = app.handle("GET", "/runs"), app.handle("GET", f"/runs/w0/{run_id}")
    assert (listing.status, page.status) == (200, 200) and run_id in listing.body.decode()
    text = page.body.decode()
    assert f"report --run-id {run_id}" in text and "run_target_retired" in text and " resume " not in text
    assert tree(root) == before


_RECORDED_030 = Path(__file__).parent / "fixtures" / "bound_argument_v0_3_0"


@pytest.mark.parametrize("flags", [(), ("--accept-changes",)])
def test_run_recorded_by_v030_refuses_before_the_digest_check(tmp_path, flags):
    """Rule 3 of `specs/versioning.md`, "Targets and identity": a run of row bound-argument-loop-state recorded by
    the build `v0.3.0` names, never regenerated, is refused by `resume` with `run_target_retired` before
    the digest check, without taking a lock or writing to the workspace."""
    root = tmp_path / "workspace"
    shutil.copytree(_RECORDED_030, root, ignore=shutil.ignore_patterns("README.md", "runs"))
    shutil.copytree(_RECORDED_030 / "runs", root / ".orchestrate" / "runs")
    (run_id,) = [path.name for path in (root / ".orchestrate" / "runs").iterdir()]
    (root / "ok").write_text("", encoding="utf-8")  # the recorded gate would now pass
    from tests.test_release_recovery import _snapshot as workspace_snapshot

    before = workspace_snapshot(root)
    refused = _env_cli(root, ["resume", run_id, *flags], _env(root, provider=True))
    assert (refused.returncode, "[run_target_retired]" in refused.stderr) == (2, True), refused.stderr
    assert "archive/last-2.40-b014f8486" in refused.stderr
    assert workspace_snapshot(root) == before
