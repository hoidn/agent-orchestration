"""The contract block a new evaluated provider attempt renders, and the missing-result reply excerpt
(docs/design/provider_result_delivery.md)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from orchestrator.cli.main import main as cli_main
from orchestrator.providers.executor import ProviderExecutionResult
from orchestrator.providers.types import (
    InputMode,
    ProviderInvocation,
    ProviderSessionMetadataMode,
)
from orchestrator.workflow.evaluated.providers import (
    ProviderPerformerError,
    ResolvedProviderInput,
    launch_provider,
    provider_result,
)
from orchestrator.workflow.workspace_files import WorkspaceFiles
from orchestrator.contracts.prompt_contract import _RELPATH_GUIDANCE
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.contracts.closed_program.sites import _ast_nodes
from orchestrator.providers.executor import ProviderExecutor
from tests.test_workflow_evaluated_providers import SOURCE, _cli, _fixture, _public_snapshot, _requests
from tests.test_workflow_evaluated_resume_kills import _cli as _env_cli, _env


_REPLY = json.dumps("Here is the move:\n\n   " + "e2e4 " * 80)
_ROOT_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defworkflow run ((message String)) -> String
    (provider-result providers.review :prompt prompts.base
      :inputs () :returns String)))'''


def _provider_node(root, source):
    fixture = _fixture(root, source)
    program = build_closed_program_bundle(fixture[3]).program
    return next(node for node in _ast_nodes(program.tree["body"])
        if node.get("k") == "perform" and node.get("class") == "provider")


def _attempt_files(root):
    attempt_root = root / "effects" / "site" / "attempt-1"
    attempt_root.mkdir(parents=True)
    attempt_files = WorkspaceFiles(attempt_root)
    workspace_files = WorkspaceFiles(root)
    return attempt_files, workspace_files, "effects/site/attempt-1/result.json"


def _fake_executor(execution, *, metadata_mode, before_return=None):
    invocation = ProviderInvocation(
        command=["fake-provider"], input_mode=InputMode.STDIN,
        metadata_mode=metadata_mode,
    )

    class FakeExecutor:
        def prepare_invocation(self, **_kwargs):
            return invocation, None

        def execute(self, *_args, **_kwargs):
            if before_return is not None:
                before_return()
            return execution

    return FakeExecutor()


def _execution(normalized, *, raw=b'{"transport":"frame"}', stderr=b"transport stderr\n",
    exit_code=0, error=None):
    return ProviderExecutionResult(
        exit_code=exit_code, stdout=normalized or b"", stderr=stderr, duration_ms=1,
        error=error, raw_stdout=raw, normalized_stdout=normalized,
    )


def _launch_and_read(root, node, normalized, *, metadata_mode=None, execution=None,
    before_return=None):
    attempt_files, workspace_files, result_path = _attempt_files(root)
    executor = _fake_executor(
        execution or _execution(normalized), metadata_mode=metadata_mode,
        before_return=before_return,
    )
    resolved = ResolvedProviderInput("request bytes\n", {}, {}, [])
    launch_provider(node, resolved, "site", executor=executor,
        attempt_files=attempt_files, workspace_files=workspace_files,
        result_path=result_path)
    return provider_result(node, resolved, attempt_files, workspace_files, result_path), (
        attempt_files, workspace_files, result_path
    )


def test_successful_omp_materializes_normalized_root_json_for_existing_reader(tmp_path):
    node = _provider_node(tmp_path, _ROOT_SOURCE)

    (result, _owners) = _launch_and_read(
        tmp_path, node, b'"normalized final answer"',
        metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
    )

    value, digest = result
    assert value.json_value() == "normalized final answer"
    assert digest == "sha256:" + hashlib.sha256(b'"normalized final answer"').hexdigest()


def test_successful_omp_materializes_normalized_record_and_keeps_raw_evidence(tmp_path):
    node = _provider_node(tmp_path, SOURCE)
    normalized = b'{"ok":true}'
    raw = b'{"response":{"text":"raw OMP frame"}}'

    (result, (attempt_files, workspace_files, result_path)) = _launch_and_read(
        tmp_path, node, normalized,
        metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
        execution=_execution(normalized, raw=raw),
    )

    value, _digest = result
    assert value.json_value() == {"ok": True}
    assert attempt_files.read("result.json") == normalized
    assert attempt_files.read("stdout.txt") == raw
    assert attempt_files.read("stderr.txt") == b"transport stderr\n"


@pytest.mark.parametrize("normalized", [b"{bad JSON", b'{"ok":"wrong type"}'])
def test_omp_invalid_normalized_json_is_rejected_by_the_existing_reader(tmp_path, normalized):
    node = _provider_node(tmp_path, SOURCE)
    attempt_files, workspace_files, result_path = _attempt_files(tmp_path)
    resolved = ResolvedProviderInput("request bytes\n", {}, {}, [])
    launch_provider(node, resolved, "site",
        executor=_fake_executor(_execution(normalized),
            metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value),
        attempt_files=attempt_files, workspace_files=workspace_files,
        result_path=result_path)

    with pytest.raises(ProviderPerformerError) as caught:
        provider_result(node, resolved, attempt_files, workspace_files, result_path)

    assert caught.value.code == "provider_result_invalid"
    assert attempt_files.read("result.json") == normalized


@pytest.mark.parametrize(("exit_code", "error"), [(9, None), (0, {"type": "transport"})])
def test_failed_omp_execution_never_materializes_result_and_keeps_evidence(
    tmp_path, exit_code, error
):
    node = _provider_node(tmp_path, SOURCE)
    attempt_files, workspace_files, _result_path = _attempt_files(tmp_path)
    raw, stderr = b"raw frame", b"transport failure\n"
    execution = _execution(b'{"ok":true}', raw=raw, stderr=stderr,
        exit_code=exit_code, error=error)

    with pytest.raises(ProviderPerformerError) as caught:
        launch_provider(node, ResolvedProviderInput("request", {}, {}, []), "site",
            executor=_fake_executor(execution,
                metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value),
            attempt_files=attempt_files, workspace_files=workspace_files,
            result_path="effects/site/attempt-1/result.json")

    assert caught.value.code == "provider_exit_nonzero"
    assert not attempt_files.exists("result.json")
    assert attempt_files.read("stdout.txt") == raw
    assert attempt_files.read("stderr.txt") == stderr


@pytest.mark.parametrize("normalized", [None, b""])
def test_omp_missing_normalized_stdout_uses_missing_result_diagnostic(tmp_path, normalized):
    node = _provider_node(tmp_path, SOURCE)
    raw = b'{"ok":true}'
    with pytest.raises(ProviderPerformerError) as caught:
        _launch_and_read(tmp_path, node, normalized,
            metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
            execution=_execution(normalized, raw=raw))

    assert caught.value.code == "provider_result_missing"
    assert "reply began:" in str(caught.value)
    assert raw.decode() in str(caught.value)


@pytest.mark.parametrize("planted_kind", ["file", "symlink"])
def test_omp_refuses_planted_result_leaf_without_changing_it(tmp_path, planted_kind):
    node = _provider_node(tmp_path, SOURCE)
    attempt_files, workspace_files, _result_path = _attempt_files(tmp_path)
    planted = attempt_files.workspace / "result.json"
    target = tmp_path / "outside.json"
    target.write_bytes(b"outside target")
    original = b'{"ok":false}'
    if planted_kind == "file":
        planted.write_bytes(original)
    else:
        planted.symlink_to(target)

    with pytest.raises(FileExistsError):
        launch_provider(node, ResolvedProviderInput("request", {}, {}, []), "site",
            executor=_fake_executor(_execution(b'{"ok":true}'),
                metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value),
            attempt_files=attempt_files, workspace_files=workspace_files,
            result_path="effects/site/attempt-1/result.json")

    if planted_kind == "file":
        assert planted.read_bytes() == original
    else:
        assert planted.is_symlink() and planted.resolve() == target
        assert target.read_bytes() == b"outside target"


def test_ordinary_provider_normalized_stdout_alone_does_not_create_result(tmp_path):
    node = _provider_node(tmp_path, SOURCE)
    attempt_files, workspace_files, result_path = _attempt_files(tmp_path)
    resolved = ResolvedProviderInput("request", {}, {}, [])
    launch_provider(node, resolved, "site",
        executor=_fake_executor(_execution(b'{"ok":true}', raw=b"ordinary stdout"),
            metadata_mode=None),
        attempt_files=attempt_files, workspace_files=workspace_files,
        result_path=result_path)

    with pytest.raises(ProviderPerformerError) as caught:
        provider_result(node, resolved, attempt_files, workspace_files, result_path)

    assert caught.value.code == "provider_result_missing"
    assert not attempt_files.exists("result.json")


def test_public_evaluated_omp_run_commits_normalized_result_from_fake_transport(
    tmp_path, monkeypatch
):
    fixture = _fixture(tmp_path)
    source, providers, prompts, _request = fixture
    providers.write_text(json.dumps({"providers.review": "omp"}), encoding="utf-8")
    raw = b'{"response":{"text":"transport frame"}}'
    normalized = b'{"ok":true}'
    invocation = ProviderInvocation(
        command=["fake-provider"], input_mode=InputMode.STDIN,
        metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
    )

    def prepare(_executor, **_kwargs):
        return invocation, None

    def execute(_executor, actual_invocation, **_kwargs):
        assert actual_invocation is invocation
        return _execution(normalized, raw=raw)

    monkeypatch.setattr(ProviderExecutor, "prepare_invocation", prepare)
    monkeypatch.setattr(ProviderExecutor, "execute", execute)
    monkeypatch.chdir(tmp_path)

    result = cli_main(["run", str(source), "--source-root", str(source.parent),
        "--provider-externs-file", str(providers), "--prompt-externs-file", str(prompts),
        "--input", "message=typed input", "--quiet"])

    assert result == 0
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    started, committed = [entry.data for entry in snapshot.entries
        if entry.data["record"] in {"started", "committed"}]
    attempt = run_root / Path(committed["result_path"]).parent
    assert committed["value"] == {"ok": True}
    assert started["input_parts"] == committed["input_parts"]
    assert started["input_parts"]["delivery"] == canonical_sha256("legacy")
    assert attempt.joinpath("result.json").read_bytes() == normalized
    assert attempt.joinpath("stdout.txt").read_bytes() == raw
    assert attempt.joinpath("stderr.txt").read_bytes() == b"transport stderr\n"
    prompt = attempt.joinpath("prompt.txt").read_bytes()
    assert started["input_parts"]["prompt"] == "sha256:" + hashlib.sha256(prompt).hexdigest()


def test_public_evaluated_omp_missing_normalized_rejects_planted_result_and_records_failure(
    tmp_path, monkeypatch
):
    fixture = _fixture(tmp_path)
    source, providers, prompts, _request = fixture
    providers.write_text(json.dumps({"providers.review": "omp"}), encoding="utf-8")
    raw = b'{"response":{"text":"transport frame"}}'
    planted = b'{"ok":true}'
    invocation = ProviderInvocation(
        command=["fake-provider"], input_mode=InputMode.STDIN,
        metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
    )

    def prepare(_executor, **kwargs):
        invocation.env.update(kwargs["env"])
        return invocation, None

    def execute(_executor, _actual_invocation, **_kwargs):
        Path(invocation.env["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_bytes(planted)
        return _execution(None, raw=raw)

    monkeypatch.setattr(ProviderExecutor, "prepare_invocation", prepare)
    monkeypatch.setattr(ProviderExecutor, "execute", execute)
    monkeypatch.chdir(tmp_path)

    result = cli_main(["run", str(source), "--source-root", str(source.parent),
        "--provider-externs-file", str(providers), "--prompt-externs-file", str(prompts),
        "--input", "message=typed input", "--quiet"])

    assert result == 1
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    started, failed, terminal = [entry.data for entry in snapshot.entries]
    attempt = run_root / Path(started["result_path"]).parent
    assert failed["code"] == terminal["code"] == "provider_result_missing"
    assert failed["exit_info"] == {} and not snapshot.active_commits
    assert terminal["outcome"] == "failed"
    assert attempt.joinpath("result.json").read_bytes() == planted
    assert attempt.joinpath("stdout.txt").read_bytes() == raw
    assert attempt.joinpath("stderr.txt").read_bytes() == b"transport stderr\n"


def _contract_lines(prompt, result_path):
    lines = prompt.splitlines()
    format_at = next(index for index, line in enumerate(lines) if line.startswith("  format: ") or line == "{")
    assert lines.count("## Output Contract") == 1
    assert lines.count(f"- path: {result_path}") == 1
    assert lines.index("## Output Contract") < lines.index(f"- path: {result_path}") < format_at
    return lines


def test_public_provider_prompt_renders_the_file_delivery_contract_once(tmp_path):
    fixture = _fixture(tmp_path)
    assert _cli(tmp_path, fixture).returncode == 0
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    (commit,) = snapshot.active_commits.values()
    prompt = (run_root / Path(commit.data["result_path"]).parent / "prompt.txt").read_text()
    lines = _contract_lines(prompt, os.path.relpath(run_root / commit.data["result_path"], tmp_path))
    assert _RELPATH_GUIDANCE not in lines
    assert commit.data["input_parts"]["delivery"] == canonical_sha256("file/2")


def test_public_omp_provider_records_the_legacy_delivery_rendering(tmp_path):
    """omp children never receive the bundle path, so their attempts keep `legacy`. Preparation refuses the
    `effort` policy for omp, and a failing `omp` shim heads PATH, so the real omp can never launch."""
    fixture = _fixture(tmp_path)
    fixture[1].write_text(json.dumps({"providers.review": "omp"}), encoding="utf-8")
    omp = tmp_path / "bin" / "omp"
    omp.write_text("#!/bin/sh\nexit 97\n", encoding="utf-8")
    omp.chmod(0o700)
    assert _cli(tmp_path, fixture).returncode == 1
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    started, failed = [entry.data for entry in snapshot.entries][:2]
    assert failed["code"] == "provider_preparation_failed" and not _requests(tmp_path)
    assert started["input_parts"]["delivery"] == canonical_sha256("legacy")
    prompt = (run_root / Path(started["result_path"]).parent / "prompt.txt").read_text()
    assert _RELPATH_GUIDANCE in _contract_lines(prompt, os.path.relpath(run_root / started["result_path"], tmp_path))


@pytest.mark.parametrize(("mode", "head"), [
    ("stdout-only", " ".join(f"complete stdout\n{_REPLY}".split())[:240]),
    ("nul", "I wrote it here [31mred [0m"),
    ("silent", None),
])
def test_public_missing_result_names_the_reply_head_and_resume_retries(tmp_path, mode, head):
    """Design scenario 2: the reply is diagnostic text only, with non-printable bytes (NUL, ANSI escapes)
    blanked; nothing commits, `report` reads the run and resume dispatches attempt 2."""
    fixture = _fixture(tmp_path)
    assert _cli(tmp_path, fixture, mode=mode, payload=_REPLY).returncode == 1
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    started, failed, terminal = [entry.data for entry in snapshot.entries]
    result_path = os.path.relpath(run_root / started["result_path"], tmp_path)
    assert failed["code"] == terminal["code"] == "provider_result_missing"
    assert failed["exit_info"] == {} and not snapshot.active_commits
    suffix = "" if head is None else f"; reply began: {head}"
    assert terminal["message"] == f"provider did not create {result_path}{suffix}"
    report = _env_cli(tmp_path, ["report", "--run-id", run_root.name, "--runs-root",
        str(run_root.parent), "--format", "json"], _env(tmp_path))
    assert report.returncode == 0, report.stderr
    assert json.loads(report.stdout)["run"]["error"]["message"] == terminal["message"]

    resumed = _env_cli(tmp_path, ["resume", run_root.name], _env(tmp_path, provider=True))

    assert resumed.returncode == 0, resumed.stderr
    after = _public_snapshot(tmp_path, fixture)[1]
    assert [entry.data["attempt"] for entry in after.entries if entry.data["record"] == "started"] == [1, 2]
    assert [commit.data["attempt"] for commit in after.active_commits.values()] == [2]
    assert len(_requests(tmp_path)) == 2


def test_public_file2_nested_guided_calls_compile_run_and_resume_without_dispatch(tmp_path):
    from tests.test_workflow_evaluated_resume import _snapshot

    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defpath Report :kind relpath :under "artifacts/review" :must-exist false)
      (defrecord Notes (notes String :description "call one leaf"))
      (defrecord Evidence (evidence Notes :description "call one ancestor") (report Report))
      (defunion Choice
        (YES (ok Bool :description "call two yes") (evidence Notes))
        (NO (ok Bool :description "call two no") (reason String)))
      (defworkflow run ((message String)) -> Choice
        (let* ((first (provider-result providers.review :prompt prompts.base :inputs ()
                       :returns (result Evidence :description "first own contract")))
               (second (provider-result providers.review :prompt prompts.base :inputs (first)
                        :returns (result Choice :description "second own contract"))))
          second)))'''
    fixture = _fixture(tmp_path, source)
    cli_source, providers, prompts, _request = fixture
    env = _env(tmp_path, provider=True)
    env['PROVIDER_SHIM_RESULTS'] = json.dumps([
        '{"evidence":{"notes":"observed"},"report":"artifacts/review/report.md"}',
        '{"variant":"NO","ok":false,"reason":"later"}',
    ])
    compiled = _env_cli(tmp_path, ['compile', str(cli_source), '--source-root', str(tmp_path),
        '--provider-externs-file', str(providers), '--prompt-externs-file', str(prompts)], env)
    assert compiled.returncode == 0, compiled.stderr
    completed = _env_cli(tmp_path, ['run', str(cli_source), '--source-root', str(tmp_path),
        '--provider-externs-file', str(providers), '--prompt-externs-file', str(prompts),
        '--input', 'message=typed input'], env)
    assert completed.returncode == 0, completed.stderr
    run_root, snapshot = _public_snapshot(tmp_path, fixture)
    commits = [entry.data for entry in snapshot.entries if entry.data['record'] == 'committed']
    assert len(commits) == 2
    assert {row['input_parts']['delivery'] for row in commits} == {canonical_sha256('file/2')}
    prompts = [(run_root / Path(row['result_path']).parent / 'prompt.txt').read_text() for row in commits]
    first, second = prompts
    assert '"evidence": {' in first and '"notes": <string>' in first and '"report": <relpath>' in first
    assert 'first own contract' in first and 'second own contract' not in first
    assert 'second own contract' in second and 'first own contract' not in second
    assert '"variant": "YES"' in second and '"variant": "NO"' in second
    assert commits[0]['value']['evidence'] == {'notes': 'observed'}
    assert commits[1]['value'] == {'variant': 'NO', 'ok': False, 'reason': 'later'}
    for row, prompt in zip(commits, prompts, strict=True):
        assert row['input_parts']['prompt'] == 'sha256:' + hashlib.sha256(prompt.encode()).hexdigest()
        assert prompt.count(os.path.relpath(run_root / row['result_path'], tmp_path)) == 1
    before = _snapshot(tmp_path / '.orchestrate')
    requests_before = (tmp_path / 'requests.jsonl').read_bytes()
    for _ in range(2):
        resumed = _env_cli(tmp_path, ['resume', run_root.name], env)
        assert resumed.returncode == 0, resumed.stderr
        assert _snapshot(tmp_path / '.orchestrate') == before
        assert (tmp_path / 'requests.jsonl').read_bytes() == requests_before


_TEXT_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt brief (:fills) "Draft a brief.")
  (defprompt check (:fills (answer :text)) -> String "Check {answer}")
  (defworkflow run ((task String)) -> String
    (let* ((text1 (provider-result providers.codex :prompt (brief) :model "gpt-6-luna" :effort "low"))
           (checked (provider-result providers.codex :prompt (check :answer text1)
                      :model "gpt-6-luna" :effort "low")))
      text1)))'''
_TEXT = '  "yes"\r\n⌘ \x00\x1b[31m\x9b32m\u202e\U000e0001  '
_TEXT_DRIVER = r"""
import json, os
from pathlib import Path
from orchestrator.workflow.evaluated import effect_inputs, replay, runtime
def watch(function, stage, identity_arg):
    def observed(*args, **kwargs):
        identity = identity_arg(args)
        text_finish = stage == "fresh" and identity.endswith("/ text1")
        if text_finish and os.environ.get("STOP_BEFORE_TEXT"):
            os._exit(75)
        value = function(*args, **kwargs)
        with Path("observed-values.jsonl").open("a") as stream:
            stream.write(json.dumps([stage, identity.rsplit("/ ", 1)[-1], value.committed_result_path]) + "\n")
        if text_finish and os.environ.get("STOP_AFTER_TEXT"):
            os._exit(75)
        return value
    return observed

runtime.finish_effect = watch(runtime.finish_effect, "fresh", lambda args: args[0].identity)
effect_inputs._reuse_effect_commit = watch(effect_inputs._reuse_effect_commit, "reuse", lambda args: args[3])
replay.committed_value = watch(replay.committed_value, "replay", lambda args: args[3])
from orchestrator.cli import main
raise SystemExit(main())
"""


def _text_cli(root, *args, **overrides):
    import subprocess
    import sys

    from tests.test_workflow_evaluated_agent_turn_recovery import _FAKE_OBSERVATION

    return subprocess.run([sys.executable, "-c", _FAKE_OBSERVATION + _TEXT_DRIVER, *args],
                          cwd=root, capture_output=True, text=True, env={**_env(root), **overrides})


@pytest.fixture
def text_run(tmp_path, monkeypatch):
    from tests.agent_session_shims import install_agent_shims
    from tests.test_workflow_evaluated_agent_turns import fixture

    def install(plan, source=_TEXT_SOURCE):
        install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                            claude_home=tmp_path / "claude", plan=plan)
        monkeypatch.setenv("ORCHESTRATOR_OUTPUT_BUNDLE_PATH", str(tmp_path / "inherited.json"))
        return fixture(tmp_path, source)

    return install


@pytest.mark.parametrize("terminal", [_TEXT, ""], ids=["literal-controls", "empty-after-progress"])
def test_text_publication(tmp_path, text_run, terminal):
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turns import memo_of

    usage = {"inputTokens": 50, "outputTokens": 4, "cachedInputTokens": 20}
    args = text_run({"codex": [{"exec_text": terminal, "tool_activity": True, "stray_bundle": True, "usage": usage},
                               {"result": "checked"}]})
    run = _text_cli(tmp_path, "run", *args)
    assert run.returncode == 0, run.stderr
    run_root, _authority, _classes, memo = memo_of(tmp_path)
    text, checked = [entry.data for entry in memo.active_commits.values()]
    assert (text["value"], text["result_digest"]) == (terminal, canonical_sha256(terminal))
    assert memo.terminal.data["value"] == terminal
    assert checked["depends_on"] == [text["identity"]]
    assert text["input_parts"]["delivery"] == canonical_sha256("text/1")
    assert checked["input_parts"]["delivery"] == canonical_sha256("file/2")
    request, _checked_request = shim_requests(tmp_path)
    assert request["argv"][0] == "exec" and "--json" in request["argv"]
    assert request["has_bundle"] is False
    locator = run_root / text["result_path"]
    prompt = locator.with_name("prompt.txt")
    assert Path(request["attempt_prompt"]) == prompt
    delivered = prompt.read_bytes()
    assert locator.name.encode() not in delivered and b"ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in delivered
    assert request["prompt_sha256"] == text["input_parts"]["prompt"].removeprefix("sha256:")
    assert json.loads(locator.read_bytes()) == "stray"
    assert not (tmp_path / "inherited.json").exists()
    assert json.loads(locator.with_name("usage.json").read_bytes())["complete"]
    view = run.stdout + run.stderr + locator.with_name("activity.txt").read_text()
    assert all(control not in view for control in ("\x1b", "\x9b", "\x00"))
    assert json.loads(run.stdout.strip().split("\n")[-1]) == terminal


@pytest.mark.parametrize("problem", [
    "progress", "item", "completion", "status", "error", "item-status", "item-error", "duplicate",
])
def test_text_publication_rejects_contradictory_final_evidence(tmp_path, text_run, problem):
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turns import memo_of

    start = {"type": "turn.started", "turn_id": "A"}
    progress = {"type": "item.completed", "turn_id": "A", "item": {"type": "reasoning", "id": "p"}}
    item = {"type": "agent_message", "id": "final", "phase": "final_answer", "text": "reply"}
    final = {"type": "item.completed", "turn_id": "A", "item": item}
    end = {"type": "turn.completed", "turn_id": "A"}
    if problem in {"progress", "item", "completion"}:
        {"progress": progress, "item": final, "completion": end}[problem]["turn_id"] = "B"
    elif problem == "duplicate":
        final = json.dumps(final).replace('"text": "reply"', '"text": "foreign", "text": "reply"')
    else:
        evidence = item if problem.startswith("item-") else end
        evidence.update({"status": "failed"} if problem.endswith("status") else {"error": {"message": "failed"}})
    args = text_run({"codex": [{"exec_frames": [start, progress, final, end]}, {"result": "checked"}]})
    run = _text_cli(tmp_path, "run", *args, "--max-retries", "0")
    assert run.returncode == 1 and "provider_final_text_missing" in run.stderr, run.stderr
    assert len(shim_requests(tmp_path)) == 1
    assert not memo_of(tmp_path)[3].active_commits


def test_text_publication_readers_ignore_stray_bundle(tmp_path, text_run):
    from orchestrator.dashboard.projection import RunProjector
    from orchestrator.dashboard.scanner import RunScanner

    args = text_run({"codex": [{"exec_text": _TEXT, "stray_bundle": True}, {"result": "checked"}]})
    run = _text_cli(tmp_path, "run", *args)
    assert run.returncode == 0, run.stderr
    scanned, = RunScanner([tmp_path]).scan().runs
    detail = RunProjector().project_detail(scanned)
    text, checked = detail.steps
    text_row = scanned.state["steps"][text.ref]
    locator = scanned.run_root / text_row["result_path"]
    assert text_row["value"] == detail.workflow_outputs == _TEXT
    assert json.loads(locator.read_bytes()) == "stray"
    assert "result.json" not in text.file_refs
    assert {"activity.txt", "prompt.txt"} <= text.file_refs.keys()
    assert checked.file_refs["result.json"].status == "ok"


def test_text_publication_result_summaries_escape_controls(tmp_path, text_run):
    from dataclasses import replace

    from orchestrator.dashboard.projection import RunProjector
    from orchestrator.dashboard.run_list import now_line
    from orchestrator.dashboard.scanner import RunScanner
    from orchestrator.monitor.classifier import classify_run
    from orchestrator.monitor.messages import render_event_email
    from orchestrator.observability.report import render_status_markdown
    from orchestrator.workflow.evaluated.views import report_snapshot
    from tests.test_monitor_messages_emailer import _config
    from tests.test_workflow_evaluated_liveness import _monitor_run

    args = text_run({"codex": [{"exec_text": _TEXT}, {"result": "checked"}]})
    run = _text_cli(tmp_path, "run", *args)
    assert run.returncode == 0, run.stderr
    scanned, = RunScanner([tmp_path]).scan().runs
    detail = RunProjector().project_detail(scanned)
    summary = now_line(detail)[1]
    text = detail.steps[0].output_preview
    event = classify_run(_monitor_run(tmp_path), stale_after_seconds=60)
    row = scanned.state["steps"][detail.steps[0].ref]
    stdout = (scanned.run_root / row["result_path"]).with_name("stdout.txt")
    with stdout.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"text": _TEXT}, ensure_ascii=False) + "\n")
    body = render_event_email(replace(event, step=row["identity"]), _config()).get_content()
    reported = body.split("Workflow outputs:\n", 1)[1].split("\n", 1)[0]
    markdown = render_status_markdown(report_snapshot(scanned.state, scanned.run_root))
    for display in (summary, text, body, run.stdout, markdown):
        assert all(character not in display for character in ("\x00", "\x1b", "\x9b", "\u202e", "\U000e0001"))
        assert "⌘" in display
    assert "\n" in summary and '"yes"' in summary
    assert json.loads(text) == json.loads(reported) == _TEXT


def test_inline_has_no_bundle_and_reuses_interrupted_prefix(tmp_path, text_run):
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turns import memo_of

    args = text_run({"codex": [{"exec_text": _TEXT, "stray_bundle": True}, {"result": "checked"}]})
    stopped = _text_cli(tmp_path, "run", *args, STOP_AFTER_TEXT="1")
    assert stopped.returncode == 75, stopped.stderr
    run_root, _authority, _classes, before = memo_of(tmp_path)
    text, = before.active_commits.values()
    assert not before.terminal
    assert len(shim_requests(tmp_path)) == 1

    resumed = _text_cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _run_root, _authority, _classes, after = memo_of(tmp_path)
    assert after.active_commits[text.data["identity"]].data == text.data
    observed = [json.loads(line) for line in (tmp_path / "observed-values.jsonl").read_text().splitlines()]
    assert {stage for stage, name, path in observed if name == "text1" and path is None} == {"fresh", "reuse", "replay"}
    assert all(path is None for _, name, path in observed if name == "text1")
    assert any(path for _, name, path in observed if name == "checked")
    assert len(shim_requests(tmp_path)) == 2


@pytest.mark.parametrize("provider", ["codex_plain", "claude_unrestricted_workspace", "agy", "pi"])
def test_text_publication_refuses_unproven_routes_before_start(tmp_path, text_run, provider):
    args = text_run({})
    (tmp_path / "providers.json").write_text(json.dumps({"providers.codex": provider}))
    run = _text_cli(tmp_path, "run", *args)
    assert run.returncode != 0 and "provider_final_text_unsupported" in run.stderr
    assert provider in run.stderr
    assert not (tmp_path / ".orchestrate" / "runs").exists()
    assert not list((tmp_path / "bin").glob(".*.calls"))


@pytest.mark.parametrize("pending", [False, True], ids=["missing-terminal", "writer-interrupted"])
def test_text_publication_retries_only_uncommitted_attempts(tmp_path, text_run, pending):
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turns import memo_of

    args = text_run({"codex": [
        {"exec_text": "discarded", "omit_final": not pending, "tool_activity": True, "stray_bundle": True},
        {"exec_text": _TEXT},
        {"result": "checked"},
    ]})
    run = _text_cli(tmp_path, "run", *args, **({"STOP_BEFORE_TEXT": "1"} if pending else {}))
    assert run.returncode == (75 if pending else 1), run.stderr
    run_root, _authority, _classes, before = memo_of(tmp_path)
    assert not before.active_commits
    assert bool(before.pending_starts) is pending
    resumed = _text_cli(tmp_path, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    _run_root, _authority, _classes, after = memo_of(tmp_path)
    text, _checked = [entry.data for entry in after.active_commits.values()]
    assert (text["attempt"], text["value"]) == (2, _TEXT)
    assert len(shim_requests(tmp_path)) == 3


def test_text_attempt_process_locator(tmp_path, text_run):
    import subprocess
    import sys
    import time
    from datetime import datetime, timezone

    from orchestrator.monitor.classifier import classify_run
    from orchestrator.monitor.models import MonitorEventKind
    from orchestrator.workflow.evaluated.attempt_processes import attempt_processes
    from orchestrator.workflow.evaluated.views import load_evaluated_view, report_snapshot
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turn_recovery import _FAKE_OBSERVATION
    from tests.test_workflow_evaluated_agent_turns import memo_of
    from tests.test_workflow_evaluated_liveness import _monitor_run

    args = text_run({"codex": [{"exec_text": "", "mode": "complete-then-hang", "stray_bundle": True}]})
    with subprocess.Popen([sys.executable, "-c", _FAKE_OBSERVATION + _TEXT_DRIVER, "run", *args],
                          cwd=tmp_path, env=_env(tmp_path), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
        try:
            deadline = time.monotonic() + 10
            while not shim_requests(tmp_path) and run.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert shim_requests(tmp_path), run.poll()
            request, = shim_requests(tmp_path)
            run_root, _authority, _classes, snapshot = memo_of(tmp_path)
            pending, = snapshot.pending_starts.values()
            directory = str(Path(pending.data["result_path"]).parent)
            assert request["attempt_prompt"] == str(run_root / directory / "prompt.txt")
            assert request["pid"] in attempt_processes(run_root.name, [directory])[directory]

            stdout = run_root / directory / "stdout.txt"
            while b'"type": "turn.completed"' not in stdout.read_bytes():
                assert run.poll() is None and time.monotonic() < deadline, "stand-in did not finish writing"
                time.sleep(0.02)
            stray = run_root / pending.data["result_path"]
            assert json.loads(stray.read_bytes()) == "stray"
            quiet_from = 1_000_000_000
            os.utime(stdout, (quiet_from, quiet_from))
            now = datetime.now(timezone.utc)
            event = classify_run(_monitor_run(tmp_path), now=now, stale_after_seconds=60)
            assert event is not None and event.kind is MonitorEventKind.STALLED
            assert event.step == pending.data["identity"]
            row, = report_snapshot(load_evaluated_view(run_root), run_root)["steps"]
            assert row["last_output_at"] == datetime.fromtimestamp(quiet_from, timezone.utc).isoformat()
            assert row["result_path"] == pending.data["result_path"]
        finally:
            run.terminate()
            run.communicate(timeout=10)


def test_text_publication_keeps_document_and_workspace_input(tmp_path):
    from orchestrator.workflow.evaluated.machine import evaluate_closed_program
    from orchestrator.workflow.evaluated.providers import resolve_provider_input, text_result
    from tests.test_workflow_evaluated_provider_reads import _direct_program

    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defpath Note :kind relpath :under "docs" :must-exist true)
      (defprompt brief (:fills (task :text) (note :doc Note)) "Draft {task}")
      (defworkflow run ((task String) (note Note)) -> String
        (provider-result provider :prompt (brief :task task :note note))))"""
    program, provider_io = _direct_program(tmp_path, {}, source)
    doc = tmp_path / "docs" / "note.md"
    doc.parent.mkdir()
    doc.write_text("Captured document Ω")
    captured = []

    def handle(node, operands, _identity, _owner, reader):
        captured.append(resolve_provider_input(node, operands, workspace=tmp_path, reader=reader,
            result_path="attempts/one/result.json", delivery_name="text/1", logical_workspace=True))
        return text_result("done")[0]

    evaluate_closed_program(program, {"task": "needle-task", "note": "docs/note.md"},
                            effect_handler=handle, provider_io=provider_io)
    resolved, = captured
    assert "Captured document Ω" in resolved.prompt and "needle-task" in resolved.prompt
    assert "ORCHESTRATOR_WORKSPACE_ROOT" in resolved.prompt
    assert "result.json" not in resolved.prompt and "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" not in resolved.prompt
    assert resolved.canonical_cut.materialization_slice == b""
    assert resolved.input_parts["dependency:docs/note.md"] == "sha256:" + hashlib.sha256(doc.read_bytes()).hexdigest()
    assert resolved.input_parts["prompt"] == "sha256:" + hashlib.sha256(resolved.prompt.encode()).hexdigest()


@pytest.mark.parametrize("change", [{"value": {"text": "different type"}}, {"result_digest": "sha256:" + "0" * 64}])
def test_text_publication_reducer_refuses_mismatched_inline_proof(tmp_path, text_run, change):
    from orchestrator.workflow.evaluated.memo import MemoError
    from tests.test_workflow_evaluated_agent_turns import memo_of

    args = text_run({"codex": [{"exec_text": "same"}, {"result": "checked"}]})
    stopped = _text_cli(tmp_path, "run", *args, STOP_AFTER_TEXT="1")
    assert stopped.returncode == 75, stopped.stderr
    run_root, _authority, _classes, _memo = memo_of(tmp_path)
    path = run_root / "memo.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    next(row for row in rows if row["record"] == "committed").update(change)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(MemoError, match="memo_inconsistent"):
        memo_of(tmp_path)


def test_parallel_text_dispatch_uses_logical_cwd_and_document(tmp_path, text_run):
    from tests.agent_session_shims import shim_requests
    from tests.test_workflow_evaluated_agent_turns import memo_of
    from orchestrator.workflow.run_ref.contracts import canonical_sha256

    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defpath Note :kind relpath :under "docs" :must-exist true)
      (defprompt brief (:fills (task :text) (note :doc Note)) "Draft {task}")
      (defworkflow run ((task String) (note Note)) -> List[String]
        (list/map-effect ((repo (list "one" "two"))) :max 2 :parallel 2 :workspace repo
          (provider-result providers.codex :prompt (brief :task task :note note)))))"""
    for child in ("one", "two", "docs"):
        (tmp_path / child).mkdir()
    doc = tmp_path / "docs" / "note.md"
    doc.write_text("Captured document Ω")
    args = text_run({"codex": [{"exec_text": "done"}, {"exec_text": "done"}]}, source)

    done = _text_cli(tmp_path, "run", *args, "--input", "note=docs/note.md")

    assert done.returncode == 0, done.stderr
    run_root, _, _, memo = memo_of(tmp_path)
    requests = [request for child in ("one", "two") for request in shim_requests(tmp_path / child)]
    assert {request["cwd"] for request in requests} == {str(tmp_path / "one"), str(tmp_path / "two")}
    assert all(request["workspace"] == str(tmp_path) and not request["has_bundle"] for request in requests)
    assert memo.terminal.data["value"] == ["done", "done"]
    assert len(memo.active_commits) == 2
    for entry in memo.active_commits.values():
        result = run_root / entry.data["result_path"]
        assert not result.exists() and "Captured document Ω" in result.with_name("prompt.txt").read_text()
        assert entry.data["input_parts"]["delivery"] == canonical_sha256("text/1")
        assert entry.data["input_parts"]["dependency:docs/note.md"] == "sha256:" + hashlib.sha256(doc.read_bytes()).hexdigest()
