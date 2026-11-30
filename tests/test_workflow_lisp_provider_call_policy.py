from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrator.workflow_lisp.compiler import compile_stage3_module
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from orchestrator.workflow_lisp.effects import (
    EMPTY_EFFECT_SUMMARY,
    ProcedureCallEdge,
    UsesProviderEffect,
    effect_summary,
)
from orchestrator.workflow_lisp.expressions import (
    FieldAccessExpr,
    FunctionCallExpr,
    LetStarExpr,
    LiteralExpr,
    NameExpr,
    ProviderResultExpr,
    elaborate_expression,
)
from orchestrator.workflow_lisp.reader import read_sexpr_text
from orchestrator.workflow_lisp.expression_traversal import iter_child_exprs, walk_expr
from orchestrator.workflow_lisp.functions import (
    FunctionDef,
    FunctionSignature,
    TypedFunctionDef,
    normalize_function_calls,
)
from orchestrator.workflow_lisp.macros import collect_macro_catalog, expand_module_forms
from orchestrator.workflow_lisp.spans import SourcePosition, SourceSpan
from orchestrator.workflow_lisp.syntax import (
    SyntaxIdentifier,
    SyntaxKeyword,
    SyntaxList,
    SyntaxNode,
    build_syntax_module,
    syntax_head_name,
)
from orchestrator.workflow_lisp.type_env import FrontendTypeEnvironment, PrimitiveTypeRef
from orchestrator.workflow_lisp.typecheck import TypedExpr, typecheck_expression
from orchestrator.workflow_lisp.typecheck_effects import typecheck_provider_result_expr
from orchestrator.workflow_lisp.workflows import build_extern_environment
from orchestrator.workflow_lisp.wcc.elaborate import elaborate_typed_workflow_body
from orchestrator.workflow_lisp.wcc.model import (
    WccBody,
    WccLet,
    WccLiteralAtom,
    WccNameAtom,
    WccPerform,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_ROOT = REPO_ROOT / "tests/fixtures/workflow_lisp/provider_call_policy"
TYPE_FIXTURE = REPO_ROOT / "tests/fixtures/workflow_lisp/valid/type_definitions.orc"
KEYWORD_FREE_FIXTURE = FIXTURE_ROOT / "keyword_free.orc"
POLICY_FIXTURE = FIXTURE_ROOT / "policy.orc"
PROCEDURE_POLICY_FIXTURE = FIXTURE_ROOT / "procedure_policy.orc"
KEYWORD_FREE_BASELINE = (
    REPO_ROOT / "tests/baselines/workflow_lisp/provider_call_policy_keyword_free.json"
)
WORKFLOW_NAME = "keyword-free"
NODE_ID = "root.keyword_free__result"
RUNTIME_NAME = "KeywordFreeProvider"
RUNTIME_STEP_ID = "keyword_free_provider"
CONSTANT_SPAN = SourceSpan(
    start=SourcePosition(path="<provider-call-policy-fixture>", line=1, column=1, offset=0),
    end=SourcePosition(path="<provider-call-policy-fixture>", line=1, column=2, offset=1),
)


def _load_manifest(name: str) -> dict[str, str]:
    return json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8"))


def _compile_keyword_free():
    return compile_stage3_module(
        KEYWORD_FREE_FIXTURE.relative_to(REPO_ROOT),
        entry_workflow=WORKFLOW_NAME,
        provider_externs=_load_manifest("providers.json"),
        prompt_externs=_load_manifest("prompts.json"),
        validate_shared=True,
        workspace_root=REPO_ROOT,

    )






def _compile_policy_fixture(path: Path, *, route: str = "wcc_m4"):
    workflow_name = {
        POLICY_FIXTURE: "policy",
        PROCEDURE_POLICY_FIXTURE: "procedure-policy",
    }[path]
    return compile_stage3_module(
        path.relative_to(REPO_ROOT),
        entry_workflow=workflow_name,
        provider_externs=_load_manifest("providers.json"),
        prompt_externs=_load_manifest("prompts.json"),
        validate_shared=False,
        workspace_root=REPO_ROOT,

    )










def _first_wcc_perform(body: WccBody, *, perform_kind: str) -> WccPerform:
    current = body
    while isinstance(current, WccLet):
        if (
            isinstance(current.bound_value, WccPerform)
            and current.bound_value.perform_kind == perform_kind
        ):
            return current.bound_value
        current = current.body
    raise AssertionError(f"no WCC perform of kind {perform_kind!r}")


def _elaborated_policy_perform(path: Path = POLICY_FIXTURE) -> WccPerform:
    result = _compile_policy_fixture(path)
    workflow_name = {
        POLICY_FIXTURE: "policy",
        PROCEDURE_POLICY_FIXTURE: "procedure-policy",
    }[path]
    typed_workflow = next(
        workflow
        for workflow in result.typed_workflows
        if workflow.definition.name.rsplit("::", 1)[-1] == workflow_name
    )
    type_env = FrontendTypeEnvironment.from_module(result.module)
    workflow_return_types = {
        workflow.definition.name: workflow.signature.return_type_ref
        for workflow in result.typed_workflows
    }
    procedure_return_types = {
        procedure.definition.name: procedure.signature.return_type_ref
        for procedure in result.typed_procedures
    }
    body = elaborate_typed_workflow_body(
        typed_workflow.typed_body,
        owner_name=typed_workflow.definition.name,
        value_env=dict(typed_workflow.signature.params),
        type_env=type_env,
        workflow_return_types=workflow_return_types,
        procedure_return_types=procedure_return_types,
        route_schema_version="wcc_m4",
    )
    return _first_wcc_perform(body, perform_kind="provider_result")




def _expression_syntax(source: str) -> SyntaxNode:
    module = read_sexpr_text(source, source_path="provider_call_policy_test.orc")
    assert len(module.items) == 1
    datum = module.items[0]
    return SyntaxNode(
        datum=datum,
        span=datum.span,
        module_path="provider_call_policy_test.orc",
        form_path=("workflow-lisp", "provider-call-policy-test"),
    )


def _elaborate_policy_expr(source: str) -> ProviderResultExpr:
    expr = elaborate_expression(
        _expression_syntax(source),
        bound_names=frozenset(
            {
                "providers.execute",
                "prompts.execute",
                "model_input",
                "effort_input",
            }
        ),
    )
    assert isinstance(expr, ProviderResultExpr)
    return expr


def _diagnostic_code(source: str) -> str:
    with pytest.raises(LispFrontendCompileError) as excinfo:
        _elaborate_policy_expr(source)
    return excinfo.value.diagnostics[0].code


def _policy_type_env() -> FrontendTypeEnvironment:
    from orchestrator.workflow_lisp.compiler import compile_stage1_module

    return FrontendTypeEnvironment.from_module(compile_stage1_module(TYPE_FIXTURE))


def _policy_extern_environment():
    return build_extern_environment(
        provider_externs={"providers.execute": "test-provider"},
        prompt_externs={"prompts.execute": "prompts/execute.md"},
    )


def _typecheck_policy_source(
    source: str,
    *,
    value_env: dict[str, object] | None = None,
) -> TypedExpr:
    names = set(value_env or {})
    names.update({"providers.execute", "prompts.execute"})
    expr = elaborate_expression(
        _expression_syntax(source),
        bound_names=frozenset(names),
    )
    return typecheck_expression(
        expr,
        type_env=_policy_type_env(),
        value_env=value_env or {},
        extern_environment=_policy_extern_environment(),
    )


def _typed(expr, type_ref, summary=EMPTY_EFFECT_SUMMARY) -> TypedExpr:
    return TypedExpr(
        expr=expr,
        type_ref=type_ref,
        effect_summary=summary,
        span=expr.span,
        form_path=expr.form_path,
    )


@pytest.mark.parametrize(
    ("keyword_section", "field_name", "expected_type"),
    [
        (':model "gpt-5"', "model", LiteralExpr),
        (':effort "high"', "effort", LiteralExpr),
        (":timeout-sec 7200", "timeout_sec", LiteralExpr),
    ],
)
def test_parse_provider_call_policy_accepts_each_optional_keyword_alone(
    keyword_section: str,
    field_name: str,
    expected_type: type,
) -> None:
    expr = _elaborate_policy_expr(
        "(provider-result providers.execute "
        ":prompt prompts.execute :inputs () "
        f"{keyword_section} :returns Bool)"
    )

    assert isinstance(getattr(expr, field_name), expected_type)
    for absent_name in {"model", "effort", "timeout_sec"} - {field_name}:
        assert getattr(expr, absent_name) is None


@pytest.mark.parametrize(
    "sections",
    [
        ':prompt prompts.execute :inputs () :returns Bool '
        ':model model_input :effort effort_input :timeout-sec 7200',
        ':timeout-sec 7200 :returns Bool :effort effort_input '
        ':prompt prompts.execute :model model_input :inputs ()',
        ':effort effort_input :prompt prompts.execute :model model_input '
        ':inputs () :timeout-sec 7200 :returns Bool',
    ],
)
def test_parse_provider_call_policy_is_keyword_order_independent(sections: str) -> None:
    source = f"(provider-result providers.execute {sections})"

    expr = _elaborate_policy_expr(source)

    assert isinstance(expr.model, NameExpr)
    assert expr.model.name == "model_input"
    assert isinstance(expr.effort, NameExpr)
    assert expr.effort.name == "effort_input"
    assert isinstance(expr.timeout_sec, LiteralExpr)
    assert expr.timeout_sec.value == 7200
    assert expr.model.span.start.offset == source.index("model_input")
    assert expr.effort.span.start.offset == source.index("effort_input")
    assert expr.timeout_sec.span.start.offset == source.index("7200")


def test_provider_call_policy_ast_marks_optional_fields_for_none_omission() -> None:
    expr = _elaborate_policy_expr(
        "(provider-result providers.execute "
        ":prompt prompts.execute :inputs () :returns Bool)"
    )

    field_map = {item.name: item for item in fields(expr)}
    assert expr.model is None
    assert expr.effort is None
    assert expr.timeout_sec is None
    assert field_map["model"].metadata["json_omit_if_none"] is True
    assert field_map["effort"].metadata["json_omit_if_none"] is True
    assert field_map["timeout_sec"].metadata["json_omit_if_none"] is True


@pytest.mark.parametrize(
    "source",
    [
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ":returns Bool :model)",
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ':model "a" :model "b" :returns Bool)',
    ],
)
def test_parse_provider_call_policy_rejects_malformed_or_duplicate_keywords(source: str) -> None:
    assert _diagnostic_code(source) == "frontend_parse_error"


def test_parse_provider_call_policy_rejects_unknown_keyword() -> None:
    assert (
        _diagnostic_code(
            "(provider-result providers.execute :prompt prompts.execute :inputs () "
            ":temperature 1 :returns Bool)"
        )
        == "provider_result_keyword_invalid"
    )


@pytest.mark.parametrize(
    ("operand", "value_env"),
    [
        ('"gpt-5"', {}),
        ("workflow_model", {"workflow_model": PrimitiveTypeRef(name="String")}),
        ("procedure_model", {"procedure_model": PrimitiveTypeRef(name="String")}),
        ("lexical_model", {"lexical_model": PrimitiveTypeRef(name="String")}),
    ],
    ids=["literal", "workflow-input", "procedure-parameter", "lexical-name"],
)
def test_type_provider_call_policy_accepts_inline_string_sources(
    operand: str,
    value_env: dict[str, object],
) -> None:
    typed = _typecheck_policy_source(
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        f":model {operand} :returns Bool)",
        value_env=value_env,
    )

    assert typed.type_ref == PrimitiveTypeRef(name="Bool")


def test_type_provider_call_policy_accepts_string_field_projection() -> None:
    type_env = _policy_type_env()
    result_type = type_env.resolve_type(
        "ImplementationSummary",
        span=CONSTANT_SPAN,
        form_path=("workflow-lisp", "provider-call-policy-test"),
    )
    source = (
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ":effort result.status :returns Bool)"
    )
    names = frozenset({"providers.execute", "prompts.execute", "result"})
    expr = elaborate_expression(_expression_syntax(source), bound_names=names)

    typed = typecheck_expression(
        expr,
        type_env=type_env,
        value_env={"result": result_type},
        extern_environment=_policy_extern_environment(),
    )

    assert typed.type_ref == PrimitiveTypeRef(name="Bool")
    assert isinstance(expr.effort, FieldAccessExpr)


@pytest.mark.parametrize(
    ("keyword", "operand", "value_env", "expected_code"),
    [
        (":model", "true", {}, "provider_result_model_type_invalid"),
        (":model", "(if ready 1 2)", {"ready": PrimitiveTypeRef(name="Bool")}, "provider_result_model_type_invalid"),
        (":effort", "1", {}, "provider_result_effort_type_invalid"),
        (
            ":effort",
            "(record ImplementationSummary :status \"ok\" :report report)",
            {
                "report": _policy_type_env().resolve_type(
                    "WorkReport",
                    span=CONSTANT_SPAN,
                    form_path=("workflow-lisp", "provider-call-policy-test"),
                )
            },
            "provider_result_effort_type_invalid",
        ),
    ],
)
def test_type_provider_call_policy_rejects_non_string_before_inline_shape(
    keyword: str,
    operand: str,
    value_env: dict[str, object],
    expected_code: str,
) -> None:
    source = (
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        f"{keyword} {operand} :returns Bool)"
    )

    with pytest.raises(LispFrontendCompileError) as excinfo:
        _typecheck_policy_source(source, value_env=value_env)

    diagnostic = excinfo.value.diagnostics[0]
    assert diagnostic.code == expected_code
    assert diagnostic.span.start.offset == source.index(operand)


@pytest.mark.parametrize(
    ("operand", "value_env"),
    [
        (
            '(if ready "gpt-5" "gpt-5-mini")',
            {"ready": PrimitiveTypeRef(name="Bool")},
        ),
        ('(string/concat "gpt" "-5")', {}),
        (
            "(provider-result providers.execute :prompt prompts.execute :inputs () :returns String)",
            {},
        ),
    ],
    ids=["computed-if", "pure-operator", "direct-effect"],
)
def test_inline_lowerable_provider_call_policy_rejects_computed_string_operands(
    operand: str,
    value_env: dict[str, object],
) -> None:
    source = (
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        f":model {operand} :returns Bool)"
    )

    with pytest.raises(LispFrontendCompileError) as excinfo:
        _typecheck_policy_source(source, value_env=value_env)

    diagnostic = excinfo.value.diagnostics[0]
    assert diagnostic.code == "provider_result_policy_operand_not_inline_lowerable"
    assert diagnostic.span.start.offset == source.index(operand)


def test_inline_lowerable_policy_rejects_transitive_effects_but_allows_procedure_edges() -> None:
    expr = _elaborate_policy_expr(
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ":model model_input :returns Bool)"
    )
    assert expr.model is not None
    context = SimpleNamespace(
        type_env=_policy_type_env(),
        value_env={},
        active_phase_scope=None,
        extern_environment=_policy_extern_environment(),
        session_state=SimpleNamespace(compile_time_arguments={}),
    )
    edge = ProcedureCallEdge(callee_name="render-model")
    edge_only_summary = effect_summary(procedure_edges=(edge,))

    def edge_only_recurse(node):
        if node is expr.provider:
            return _typed(node, PrimitiveTypeRef(name="Provider"))
        if node is expr.prompt:
            return _typed(node, PrimitiveTypeRef(name="Prompt"))
        if node is expr.model:
            return _typed(node, PrimitiveTypeRef(name="String"), edge_only_summary)
        raise AssertionError(f"unexpected recurse node: {node!r}")

    accepted = typecheck_provider_result_expr(
        expr,
        context=context,
        recurse=edge_only_recurse,
        typed_factory=lambda *, expr, type_ref, effect: _typed(expr, type_ref, effect),
    )
    assert edge in accepted.effect_summary.procedure_edges

    transitive_summary = effect_summary(
        direct_effects=(),
        transitive_effects=(UsesProviderEffect(subject=("providers", "other")),),
        procedure_edges=(edge,),
    )

    def transitive_recurse(node):
        if node is expr.provider:
            return _typed(node, PrimitiveTypeRef(name="Provider"))
        if node is expr.prompt:
            return _typed(node, PrimitiveTypeRef(name="Prompt"))
        if node is expr.model:
            return _typed(node, PrimitiveTypeRef(name="String"), transitive_summary)
        raise AssertionError(f"unexpected recurse node: {node!r}")

    with pytest.raises(LispFrontendCompileError) as excinfo:
        typecheck_provider_result_expr(
            expr,
            context=context,
            recurse=transitive_recurse,
            typed_factory=lambda *, expr, type_ref, effect: _typed(expr, type_ref, effect),
        )
    assert excinfo.value.diagnostics[0].code == "provider_result_policy_operand_not_inline_lowerable"


@pytest.mark.parametrize("value", [1, 7200])
def test_timeout_provider_call_policy_accepts_positive_int_literals(value: int) -> None:
    typed = _typecheck_policy_source(
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        f":timeout-sec {value} :returns Bool)"
    )

    assert typed.type_ref == PrimitiveTypeRef(name="Bool")


@pytest.mark.parametrize(
    ("operand", "value_env", "expected_code"),
    [
        ("(+ 1 2)", {}, "provider_result_timeout_literal_required"),
        ("true", {}, "provider_result_timeout_type_invalid"),
        ("1.5", {}, "provider_result_timeout_type_invalid"),
        ('"7200"', {}, "provider_result_timeout_type_invalid"),
        ("0", {}, "provider_result_timeout_nonpositive"),
        ("-1", {}, "provider_result_timeout_nonpositive"),
    ],
)
def test_timeout_provider_call_policy_enforces_literal_type_and_positive_domain(
    operand: str,
    value_env: dict[str, object],
    expected_code: str,
) -> None:
    source = (
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        f":timeout-sec {operand} :returns Bool)"
    )

    with pytest.raises(LispFrontendCompileError) as excinfo:
        _typecheck_policy_source(source, value_env=value_env)

    diagnostic = excinfo.value.diagnostics[0]
    assert diagnostic.code == expected_code
    assert diagnostic.span.start.offset == source.index(operand)
    if operand in {"0", "-1"}:
        assert f"value={operand}" in diagnostic.message
        assert "minimum=1" in diagnostic.message


def test_public_run_displays_provider_timeout_value_and_minimum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from tests.test_workflow_lisp_improve_stdlib import _public_run, _public_run_files

    entry = tmp_path / "grt" / "entry.orc"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "(workflow-lisp (:language \"0.1\") (:target-dsl \"2.40\") "
        "(defmodule grt/entry) (export run) "
        "(defworkflow run () -> Bool "
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ":timeout-sec 0 :returns Bool)))",
        encoding="utf-8",
    )
    (tmp_path / "prompt.md").write_text("prompt", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    files = _public_run_files(tmp_path, {})
    files["providers"].write_text('{"providers.execute":"test-provider"}', encoding="utf-8")
    files["prompts"].write_text('{"prompts.execute":"prompt.md"}', encoding="utf-8")

    result = _public_run(files)

    assert result.exit_code == 2
    assert "provider_result_timeout_nonpositive" in caplog.text
    assert "value=0" in caplog.text
    assert "minimum=1" in caplog.text


def test_traversal_provider_call_policy_visits_model_and_effort_but_not_literal_timeout() -> None:
    expr = _elaborate_policy_expr(
        "(provider-result providers.execute :effort effort_input :timeout-sec 30 "
        ":inputs (model_input) :returns Bool :model model_input :prompt prompts.execute)"
    )

    children = iter_child_exprs(expr)
    assert [getattr(child, "name", None) for child in children] == [
        "providers.execute",
        "prompts.execute",
        "model_input",
        "model_input",
        "effort_input",
    ]
    assert expr.timeout_sec not in children
    assert tuple(walk_expr(expr)) == (expr, *children)


def test_normalization_provider_call_policy_rewrites_model_and_effort_and_preserves_timeout() -> None:
    base = _elaborate_policy_expr(
        "(provider-result providers.execute :prompt prompts.execute :inputs () "
        ':model "unused" :effort "unused" :timeout-sec 30 :returns Bool)'
    )
    helper_arg = NameExpr(name="value", span=CONSTANT_SPAN, form_path=base.form_path)
    helper_call = FunctionCallExpr(
        callee_name="identity-model",
        args=(LiteralExpr(value="gpt-5", literal_kind="string", span=CONSTANT_SPAN, form_path=base.form_path),),
        span=CONSTANT_SPAN,
        form_path=base.form_path,
    )
    function_def = FunctionDef(
        name="identity-model",
        params=(),
        return_type_name="String",
        body=_expression_syntax("value"),
        span=CONSTANT_SPAN,
        form_path=base.form_path,
    )
    signature = FunctionSignature(
        name="identity-model",
        params=(("value", PrimitiveTypeRef(name="String")),),
        return_type_ref=PrimitiveTypeRef(name="String"),
        span=CONSTANT_SPAN,
        form_path=base.form_path,
    )
    typed_function = TypedFunctionDef(
        definition=function_def,
        signature=signature,
        typed_body=_typed(helper_arg, PrimitiveTypeRef(name="String")),
    )
    expr = replace(base, model=helper_call, effort=helper_call)
    authored_timeout = expr.timeout_sec

    normalized = normalize_function_calls(
        expr,
        typed_functions_by_name={"identity-model": typed_function},
    )

    assert isinstance(normalized, ProviderResultExpr)
    assert isinstance(normalized.model, LetStarExpr)
    assert isinstance(normalized.effort, LetStarExpr)
    assert normalized.timeout_sec is authored_timeout


def test_macro_hygiene_provider_call_policy_uses_keyword_roles_in_reordered_form() -> None:
    source = "\n".join(
        [
            "(workflow-lisp",
            '  (:language "0.1")',
            '  (:target-dsl "2.40")',
            "  (make-policy policy)",
            "  (defmacro make-policy (workflow-name)",
            "    (defworkflow workflow-name",
            "      ((source String))",
            "      -> Bool",
            "      (let* ((tmp source))",
            "        (provider-result providers.execute",
            "          :returns Bool",
            "          :effort tmp",
            "          :timeout-sec 30",
            "          :inputs ()",
            "          :model tmp",
            "          :prompt prompts.execute)))))",
        ]
    )
    syntax_module = build_syntax_module(
        read_sexpr_text(source, source_path="provider_policy_macro.orc")
    )
    expanded = expand_module_forms(
        syntax_module,
        catalog=collect_macro_catalog(syntax_module),
    )

    def lists(node):
        if isinstance(node, SyntaxNode):
            yield from lists(node.datum)
            return
        if isinstance(node, SyntaxList):
            yield node
            for item in node.items:
                yield from lists(item)

    provider_form = next(
        item
        for form in expanded.forms
        for item in lists(form)
        if syntax_head_name(item) == "provider-result"
    )
    sections = {
        keyword.value: provider_form.items[index + 1]
        for index, keyword in enumerate(provider_form.items[:-1])
        if isinstance(keyword, SyntaxKeyword)
    }

    assert isinstance(sections[":model"], SyntaxIdentifier)
    assert isinstance(sections[":effort"], SyntaxIdentifier)
    assert sections[":model"].resolved_name == "%macro__make-policy__m0001__tmp"
    assert sections[":effort"].resolved_name == "%macro__make-policy__m0001__tmp"
    assert sections[":timeout-sec"].value == 30












def test_wcc_provider_call_policy_payload_preserves_present_operands() -> None:
    perform = _elaborated_policy_perform()

    assert perform.perform_kind == "provider_result"
    assert isinstance(perform.operation_payload, dict)
    assert isinstance(perform.operation_payload["model"], WccNameAtom)
    assert perform.operation_payload["model"].name == "model"
    assert isinstance(perform.operation_payload["effort"], WccNameAtom)
    assert perform.operation_payload["effort"].name == "effort"
    assert isinstance(perform.operation_payload["timeout_sec"], WccLiteralAtom)
    assert perform.operation_payload["timeout_sec"].value == 7200




def test_wcc_provider_call_policy_payload_preserves_absence() -> None:
    result = _compile_keyword_free()
    typed_workflow = result.typed_workflows[0]
    body = elaborate_typed_workflow_body(
        typed_workflow.typed_body,
        owner_name=typed_workflow.definition.name,
        value_env=dict(typed_workflow.signature.params),
        type_env=FrontendTypeEnvironment.from_module(result.module),
        workflow_return_types={
            typed_workflow.definition.name: typed_workflow.signature.return_type_ref
        },
        route_schema_version="wcc_m4",
    )
    perform = _first_wcc_perform(body, perform_kind="provider_result")

    assert isinstance(perform.operation_payload, dict)
    assert not {"model", "effort", "timeout_sec"} & perform.operation_payload.keys()


TIMEOUT_PROGRAM = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule timeouts) (export run)
  (defrecord Answer (ok Bool))
  (defrecord Limits (sec Int))
  (defprompt ask (:fills (q :text)) -> Answer "Answer {q}.")
DEFS
  (defworkflow run ((t Int) (label String)) -> Answer
    BODY))'''
CALL = '(provider-result providers.coder :model "m" :timeout-sec OPERAND :prompt (ask :q "x"))'
ASK_WITHIN = '''  (defproc ask-within ((limit Int) (q String)) -> Answer
    (provider-result providers.coder :model "m" :timeout-sec limit :prompt (ask :q q)))'''
TIMEOUT_NAMES = {
    "workflow-input": CALL.replace("OPERAND", "t"),
    "let-name": f'(let* ((limit t)) {CALL.replace("OPERAND", "limit")})',
    "record-field": f'(let* ((limits (record Limits :sec t))) {CALL.replace("OPERAND", "limits.sec")})',
    "procedure-parameter": (ASK_WITHIN, '(ask-within t "x")'),
    "bind-proc-argument": (ASK_WITHIN, '(let* ((bound (bind-proc (proc-ref ask-within) :limit t))) (bound "x"))'),
    "agent-turn": '(let* ((coder (agent providers.coder :model "m"))) '
                  '(provider-result coder :timeout-sec t :prompt (ask :q "x")))',
}


def _compile_timeout_program(tmp_path: Path, body, defs: str = ""):
    from orchestrator.workflow_lisp.closed.build import build_closed_program
    from orchestrator.workflow_lisp.closed.frontend import compile_typed_program

    path = tmp_path / "timeouts.orc"
    if isinstance(body, tuple):
        defs, body = body
    path.write_text(TIMEOUT_PROGRAM.replace("DEFS", defs).replace("BODY", body), encoding="utf-8")
    typed = compile_typed_program(
        path, entry_workflow="timeouts::run", source_roots=(tmp_path,), command_boundaries={},
        provider_externs={"providers.coder": "claude_unrestricted_workspace"}, prompt_externs={},
        workspace_root=tmp_path,
    )
    return build_closed_program(typed)


def _timeout_operand_kinds(program) -> list[str]:
    from orchestrator.contracts.closed_program.sites import _ast_nodes

    bodies = (program.tree["body"], *(row["body"] for row in program.tree["definitions"].values()))
    return [node["policy"]["timeout_sec"]["k"] for body in bodies for node in _ast_nodes(body)
            if node.get("k") == "perform" and "timeout_sec" in (node.get("policy") or {})]


@pytest.mark.parametrize("shape", sorted(TIMEOUT_NAMES))
def test_timeout_accepts_a_name_or_a_field(tmp_path: Path, shape: str) -> None:
    program = _compile_timeout_program(tmp_path, TIMEOUT_NAMES[shape])

    assert _timeout_operand_kinds(program) in (["name"], ["field"])


@pytest.mark.parametrize(
    ("operand", "code"),
    [
        ("(+ t 1)", "provider_result_timeout_literal_required"),
        ("label", "provider_result_timeout_type_invalid"),
        ("0", "provider_result_timeout_nonpositive"),
    ],
)
def test_timeout_refuses_a_computed_expression(tmp_path: Path, operand: str, code: str) -> None:
    with pytest.raises(LispFrontendCompileError) as excinfo:
        _compile_timeout_program(tmp_path, CALL.replace("OPERAND", operand))

    assert excinfo.value.diagnostics[0].code == code
