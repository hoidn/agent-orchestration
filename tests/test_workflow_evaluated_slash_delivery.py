"""A slash call has no materialization instructions, including in a launch workspace."""

from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from orchestrator.providers.types import ProviderSessionMetadataMode
from orchestrator.workflow.evaluated.effect_inputs import _EffectInputDiverged, _provider_delivery_name
from orchestrator.workflow.evaluated.providers import ProviderPerformerError, resolve_provider_input
from orchestrator.workflow.evaluated.values import EvaluatedValue
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle, require_extern_targets
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.test_workflow_evaluated_provider_delivery import _execution, _launch_and_read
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


def test_preflight_checks_slash_on_a_later_branch_before_starting_a_run(tmp_path):
    compile_call(tmp_path, '(if (= focus "") (providers.codex "work") (providers.codex /compact))')
    manifest = tmp_path / "providers.json"
    manifest.write_text(json.dumps({"providers.codex": "codex"}))
    request = FrontendBuildRequest(source_path=tmp_path / "slash.orc", source_roots=(tmp_path,),
        entry_workflow="slash::run", provider_externs_path=manifest, workspace_root=tmp_path)
    built = build_closed_program_bundle(request)
    with pytest.raises(LispFrontendCompileError) as stopped:
        require_extern_targets(built, request)
    assert [d.code for d in stopped.value.diagnostics] == ["provider_slash_unsupported"]


@pytest.mark.parametrize("session", [None, {}, {"normalized_stdout": "partial"},
    {"is_error": True, "last_assistant_text": "denied"}, {"last_assistant_text": 17}])
def test_slash_never_promotes_partial_messages_or_errors(tmp_path, session):
    (node,) = provider_nodes(compile_call(tmp_path, "(providers.codex /review)").tree)
    execution = _execution(b"partial")
    execution.provider_session = session
    with pytest.raises(ProviderPerformerError) as stopped:
        _launch_and_read(tmp_path, node, None, execution=execution,
                         metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value)
    assert stopped.value.code == "provider_slash_result_invalid"
    assert not list(tmp_path.rglob("result.json"))


@pytest.mark.parametrize("text", ["", '{"ok":true}\n'])
def test_slash_commits_the_final_text_as_a_string_even_if_it_looks_like_json(tmp_path, text):
    (node,) = provider_nodes(compile_call(tmp_path, "(providers.codex /review)").tree)
    execution = _execution(b"partial")
    execution.provider_session = {"last_assistant_text": text}
    (value, _), _ = _launch_and_read(tmp_path, node, None, execution=execution,
                                    metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value)
    assert value.json_value() == text


def test_slash_does_not_reuse_or_overwrite_a_provider_planted_result(tmp_path):
    (node,) = provider_nodes(compile_call(tmp_path, "(providers.codex /review)").tree)
    execution = _execution(b"partial")
    execution.provider_session = {"last_assistant_text": "done"}
    planted = tmp_path / "effects/site/attempt-1/result.json"
    with pytest.raises(ProviderPerformerError) as stopped:
        _launch_and_read(tmp_path, node, None, execution=execution,
                         metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
                         before_return=lambda: planted.write_text('"planted"'))
    assert stopped.value.code == "provider_slash_result_invalid"
    assert planted.read_text() == '"planted"'
