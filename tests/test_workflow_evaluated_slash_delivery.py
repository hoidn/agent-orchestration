"""A slash call has no materialization instructions, including in a launch workspace."""

from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.types import ProviderSessionMetadataMode
from orchestrator.workflow.evaluated.effect_execution import PreparedAttempt, perform_external
from orchestrator.workflow.evaluated.effect_inputs import _EffectInputDiverged, _provider_delivery_name
from orchestrator.workflow.evaluated.providers import ProviderPerformerError, resolve_provider_input
from orchestrator.workflow.evaluated.runtime import _validate_attempt_outcome
from orchestrator.workflow.evaluated.values import EvaluatedValue
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from tests.test_workflow_evaluated_provider_delivery import _attempt_files, _execution, _fake_executor
from tests.test_workflow_lisp_provider_slash import compile_call, provider_nodes


@pytest.mark.parametrize("argument", [None, "", "  --model x\n{multi} \N{GREEK SMALL LETTER PI} "])
def test_slash_request_retains_argument_bytes_and_tracks_replay(tmp_path, argument):
    call = '(providers.codex /review' + (' focus' if argument is not None else '') + ' :effort "low")'
    (node,) = provider_nodes(compile_call(tmp_path, call).tree)
    expected = "/review" + (" " + argument if argument else "")
    values = [argument, "low"] if argument is not None else ["low"]
    operands = [EvaluatedValue(value, {"kind": "primitive", "name": "String"}) for value in values]
    delivery = _provider_delivery_name(node, None, "site")
    result = resolve_provider_input(node, operands, workspace=tmp_path, reader=None,
        result_path="attempt/result.json", delivery_name=delivery, logical_workspace=True)
    assert result.policy == {"effort": "low"}
    assert result.canonical_cut.task_slice == expected.encode()
    assert not result.canonical_cut.materialization_slice
    assert result.prompt == result.digested_prompt == expected
    assert result.input_parts["prompt"] == "sha256:" + sha256(expected.encode()).hexdigest()
    assert result.input_parts["values"] == canonical_sha256(values)
    assert result.input_parts["delivery"] == canonical_sha256("slash/1")
    commit = SimpleNamespace(data={"input_parts": result.input_parts})
    assert _provider_delivery_name(node, commit, "site") == delivery
    with pytest.raises(_EffectInputDiverged):
        _provider_delivery_name(dict(node, prompt={"template": expected, "fills": []}), commit, "site")
    for parts in ({}, {"delivery": canonical_sha256("file/2")}):
        with pytest.raises(_EffectInputDiverged):
            _provider_delivery_name(node, SimpleNamespace(data={"input_parts": parts}), "site")


def _attempt(root, session):
    (node,) = provider_nodes(compile_call(root, "(providers.codex /review)").tree)
    files, workspace_files, path = _attempt_files(root)
    execution = _execution(b"partial")
    execution.provider_session = session
    executor = _fake_executor(execution, metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value)
    executor.registry = ProviderRegistry()
    resolved = resolve_provider_input(node, [], workspace=root, reader=None,
        result_path=path, delivery_name=_provider_delivery_name(node, None, "site"))
    return PreparedAttempt(authority=SimpleNamespace(run_root=root, confined=False, header={"interpreters": {}}),
        node=node, identity="site", ordinal=1, result_path=path, input_digest="", parts=resolved.input_parts,
        implementation_files={}, dependencies=(), resolved=resolved, workspace=root, workspace_files=workspace_files,
        site_classes={}, provider_executor=executor, attempt_files=files)


@pytest.mark.parametrize("session", [None, {}, {"normalized_stdout": "partial"},
    {"is_error": True, "last_assistant_text": "denied"}, {"last_assistant_text": 17}])
def test_slash_never_promotes_partial_messages_or_errors(tmp_path, session):
    attempt = _attempt(tmp_path, session)
    with pytest.raises(ProviderPerformerError) as stopped:
        _validate_attempt_outcome(attempt, perform_external(attempt))
    assert stopped.value.code == "provider_slash_result_invalid"
    assert not list(tmp_path.rglob("result.json"))


@pytest.mark.parametrize("text", ["", '{"ok":true}\n'])
def test_coordinator_publishes_the_verified_string_and_digests_the_same_bytes(tmp_path, text):
    attempt = _attempt(tmp_path, {"last_assistant_text": text})
    outcome = perform_external(attempt)
    path = tmp_path / attempt.result_path
    assert not path.exists()
    value, digest, *_ = _validate_attempt_outcome(attempt, outcome)
    assert value.json_value() == json.loads(path.read_bytes()) == text
    assert digest == "sha256:" + sha256(path.read_bytes()).hexdigest()


def test_slash_does_not_reuse_or_overwrite_a_result_planted_after_the_worker_returns(tmp_path):
    attempt = _attempt(tmp_path, {"last_assistant_text": "done"})
    outcome = perform_external(attempt)
    planted = tmp_path / attempt.result_path
    planted.write_text('"planted"')
    with pytest.raises(ProviderPerformerError) as stopped:
        _validate_attempt_outcome(attempt, outcome)
    assert stopped.value.code == "provider_slash_result_invalid"
    assert planted.read_text() == '"planted"'
