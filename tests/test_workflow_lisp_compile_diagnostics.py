from __future__ import annotations

from argparse import Namespace
from pathlib import Path

import pytest

from orchestrator.cli.commands.compile import compile_workflow
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes
from orchestrator.workflow_lisp.build import (
    FrontendBuildRequest,
)
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.compile_diagnostics import (
    build_rejected_compile_diagnostics_document,
)
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError


def _source(*, return_type: str = "Result") -> str:
    return f"""\
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule candidate)
  (export Result run)
  (defrecord Result
    (value String))
  (defworkflow run
    ()
    -> {return_type}
    (record Result
      :value "ok")))
"""


def _request(source_path: Path, workspace_root: Path) -> FrontendBuildRequest:
    return FrontendBuildRequest(
        source_path=source_path,
        source_roots=(workspace_root,),
        entry_workflow="run",
        workspace_root=workspace_root,
    )


def _cli_args(source_path: Path, workspace_root: Path) -> Namespace:
    return Namespace(
        workflow=str(source_path),
        diagnostics_json=True,
        entry_workflow="run",
        source_root=[str(workspace_root)],
        provider_externs_file=None,
        prompt_externs_file=None,
        imported_workflow_bundles_file=None,
        command_boundaries_file=None,
        emit_executable_ir=[],
        emit_core_ast=[],
        emit_runtime_plan=[],
        emit_semantic_ir=[],
        emit_source_map=[],
        emit_debug_yaml=[],
    )


def test_cli_and_library_emit_identical_accepted_full_compile_document(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_path = tmp_path / "candidate.orc"
    source_path.write_text(_source(), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    build_result = build_closed_program_bundle(_request(source_path, tmp_path))
    library_document = {"status": "accepted", "program_digest": build_result.program.digest, "build_key": build_result.build_key}

    exit_code = compile_workflow(_cli_args(source_path, tmp_path))
    captured = capsys.readouterr()

    assert exit_code == 0
    assert library_document["status"] == "accepted"
    assert captured.err == ""
    assert captured.out == (
        canonical_json_bytes(library_document).decode("utf-8") + "\n"
    )


def test_cli_and_library_emit_identical_rejected_full_compile_document(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_path = tmp_path / "candidate.orc"
    source_path.write_text(
        _source(return_type="MissingResult"),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    with pytest.raises(LispFrontendCompileError) as excinfo:
        build_closed_program_bundle(_request(source_path, tmp_path))
    library_document = build_rejected_compile_diagnostics_document(
        excinfo.value.diagnostics
    )

    exit_code = compile_workflow(_cli_args(source_path, tmp_path))
    captured = capsys.readouterr()

    assert exit_code == 2
    assert library_document["status"] == "rejected"
    assert [row["code"] for row in library_document["diagnostics"]] == [
        "type_unknown"
    ]
    assert captured.err == ""
    assert captured.out == (
        canonical_json_bytes(library_document).decode("utf-8") + "\n"
    )


_NEWCOMER_SOURCE = """\
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule candidate)
  (export run)
  (defrecord Plan (steps List[String]))
  (defrecord Feedback (findings List[String]))
  (defrecord Execution (summary String))
  (defunion Choice (YES (why String)) (NO (reason String)))
  (defpath Report :kind relpath :under "reports" :must-exist true)
  (defpath Draft :kind relpath :under "drafts" :must-exist false)
  (defprompt review-plan (:fills (task :text) (steps :value List[String])) -> Feedback "Task: {task} Plan: {steps}")
  (defprompt execute-plan (:fills (task :text) (steps :value List[String]) (report :doc)) -> Execution
    "Task: {task} Plan: {steps}")
  (defworkflow run ((task String) (plan Plan) (report Report) (draft Draft) (c Choice))
    -> Execution
    (let* ((feedback (provider-result providers.codex
                       :prompt (review-plan :task task :steps plan.steps))))
      RESULT)))
"""
_NEWCOMER_RESULT = (
    "(provider-result providers.codex :prompt (execute-plan :task task :steps feedback.findings :report report))"
)


def _newcomer_build(tmp_path: Path, source: str):
    source_path = tmp_path / "candidate.orc"
    source_path.write_text(source, encoding="utf-8")
    (tmp_path / "providers.json").write_text('{"providers.codex": "codex"}', encoding="utf-8")
    return build_closed_program_bundle(FrontendBuildRequest(
        source_path=source_path,
        source_roots=(tmp_path,),
        entry_workflow="run",
        provider_externs_path=tmp_path / "providers.json",
        workspace_root=tmp_path,
    ))


def _newcomer_refusal(tmp_path: Path, old: str, new: str, value: str):
    """The one diagnostic of the source whose result has `old` replaced by `new`, and the line and column of `value` in `new`."""
    result = _NEWCOMER_RESULT.replace(old, new, 1)
    assert result != _NEWCOMER_RESULT
    source = _NEWCOMER_SOURCE.replace("RESULT", result)
    with pytest.raises(LispFrontendCompileError) as excinfo:
        _newcomer_build(tmp_path, source)
    (diagnostic,) = excinfo.value.diagnostics
    lines = source.splitlines()
    line_index = next(index for index, line in enumerate(lines) if new in line)
    column = lines[line_index].index(new) + new.index(value) + 1
    return diagnostic, (line_index + 1, column)


def test_newcomer_source_compiles(tmp_path: Path) -> None:
    assert _newcomer_build(tmp_path, _NEWCOMER_SOURCE.replace("RESULT", _NEWCOMER_RESULT)).program.digest


@pytest.mark.parametrize(
    ("old", "new", "value", "expected"),
    [
        (":steps feedback.findings", ":steps task", "task",
         "prompt fill `steps` of `execute-plan` takes `List[String]`, and the value given is `String`"),
        (":task task", ":task feedback.findings", "feedback.findings",
         "prompt fill `task` of `execute-plan` takes `String`, and the value given is `List[String]`"),
        (":task task", ":task c.variant", "c.variant",
         "prompt fill `task` of `execute-plan` takes `String`, and the value given is `Choice.variant`"),
        (":report report", ":report task", "task",
         "prompt fill `report` of `execute-plan` takes an existing relpath type"),
        (":report report", ":report c.variant", "c.variant",
         "and the value given is `Choice.variant`"),
        (":report report", ":report draft", "draft",
         "and the value given is `Draft`, which is declared without `:must-exist true`"),
    ],
    ids=["value-fill", "text-fill", "text-fill-discriminant", "doc-fill", "doc-fill-discriminant",
         "doc-fill-not-must-exist"],
)
def test_prompt_fill_type_mismatch_names_declared_and_given_types(
    tmp_path: Path, old: str, new: str, value: str, expected: str
) -> None:
    diagnostic, position = _newcomer_refusal(tmp_path, old, new, value)

    assert diagnostic.code == "prompt_slot_type_mismatch"
    assert (diagnostic.span.start.line, diagnostic.span.start.column) == position
    assert expected in diagnostic.message
    assert "defworkflow" in diagnostic.form_path


def test_record_field_given_a_discriminant_is_a_type_mismatch(tmp_path: Path) -> None:
    diagnostic, position = _newcomer_refusal(
        tmp_path, _NEWCOMER_RESULT, "(record Execution :summary c.variant)", "c.variant"
    )

    assert diagnostic.code == "type_mismatch"
    assert (diagnostic.span.start.line, diagnostic.span.start.column) == position
    assert "`Choice.variant`" in diagnostic.message


def test_unknown_record_field_names_the_record_and_suggests_the_close_field(tmp_path: Path) -> None:
    diagnostic, position = _newcomer_refusal(
        tmp_path, ":steps feedback.findings", ":steps feedback.findingz", "feedback.findingz"
    )

    assert diagnostic.code == "record_field_unknown"
    assert (diagnostic.span.start.line, diagnostic.span.start.column) == position
    assert "`Feedback`" in diagnostic.message
    assert diagnostic.notes == ("did you mean `findings`?",)


def test_unknown_record_field_lists_a_small_record_s_fields_when_none_is_close(tmp_path: Path) -> None:
    diagnostic, _ = _newcomer_refusal(
        tmp_path, ":steps feedback.findings", ":steps feedback.zzz", "feedback.zzz"
    )

    assert diagnostic.code == "record_field_unknown"
    assert diagnostic.notes == ("its field is `findings`",)


@pytest.mark.parametrize(
    ("new", "value", "message", "note"),
    [
        ("(record Execution :summry task)", "task",
         "unknown field `summry` for record `Execution`", "did you mean `summary`?"),
        ("(record-update (record Execution :summary task) :summry task)", "task)",
         "unknown field `summry` for record `Execution`", "did you mean `summary`?"),
        ("(match c ((YES y) (record Execution :summary y.whyy)) ((NO n) (record Execution :summary n.reason)))",
         "y.whyy", "unknown field `whyy` for variant `YES` of `Choice`", "did you mean `why`?"),
        ("(if (= c.variant YES) (record Execution :summary c.whyy) (record Execution :summary task))",
         "c.whyy", "unknown field `whyy` for variant `YES` of `Choice`", "did you mean `why`?"),
        ("(record Execution :summary c.reasn)", "c.reasn",
         "unknown field `reasn` for union `Choice`", "did you mean `reason`?"),
    ],
    ids=["record-construction", "record-update", "match-arm-variant", "if-proven-variant", "unproven-union"],
)
def test_unknown_field_names_its_owner_and_suggests_the_close_field(
    tmp_path: Path, new: str, value: str, message: str, note: str
) -> None:
    diagnostic, position = _newcomer_refusal(tmp_path, _NEWCOMER_RESULT, new, value)

    assert diagnostic.code == "record_field_unknown"
    assert message in diagnostic.message
    assert diagnostic.notes == (note,)
    assert diagnostic.span.start.line == position[0]
