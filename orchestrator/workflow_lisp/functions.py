"""Pure helper definitions, catalogs, validation, and normalization."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import InitVar, dataclass, field, replace
from hashlib import sha1
from typing import TYPE_CHECKING

from .compiler_session import CompilerSession
from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .expression_traversal import (_rebuild_with_replacements, free_expr_names, iter_child_exprs, map_expr,
                                   map_command_operands, walk_expr)
from .expressions import (
    AgentExpr,
    BindProcExpr,
    CallExpr,
    CommandResultExpr,
    CompilerListNonemptyHeadExpr,
    CondExpr,
    ContinueExpr,
    DoneExpr,
    EnumMemberExpr,
    ExprNode,
    FieldAccessExpr,
    FunctionCallExpr,
    IfExpr,
    LetStarExpr,
    ListExpr,
    ListMapEffectExpr,
    ListMapExpr,
    LiveProviderPeerBinding,
    LiveProviderBinding,
    LiteralExpr,
    LoopStateField,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    LoopRecurExpr,
    MatchArm,
    MatchExpr,
    NameExpr,
    PathJoinUnderExpr,
    PhaseTargetExpr,
    PureOpExpr,
    ProcRefLiteralExpr,
    ProcedureCallExpr,
    ProviderResultExpr,
    WhenReadyExpr,
    ProviderSlashCommand,
    RecordUpdateExpr,
    RecordExpr,
    RunRefExpr,
    UnionVariantExpr,
    WithLiveProviderPeersExpr,
    WithLiveProvidersExpr,
    WithPhaseExpr,
    WorkflowRefLiteralExpr,
    elaborate_expression,
)
from .result_guidance import ReturnSpec, parse_return_spec
from .prompts import PromptApplicationExpr
from .spans import SourceSpan
from .syntax import ExpansionFrame, ExpansionStack, HelperExpansionFrame, ProcedureExpansionFrame, SyntaxList, SyntaxNode, WorkflowLispSyntaxModule, syntax_head, syntax_identifier, syntax_node_datum, syntax_resolved_name
from .type_env import (
    FrontendTypeEnvironment,
    ListTypeRef,
    PrimitiveTypeRef,
    ProcRefTypeRef,
    TypeRef,
    WorkflowRefTypeRef,
    substitute_type_params,
    type_refs_compatible,
)
from .type_expressions import parse_type_expression, type_expression_names
from .typecheck import TypedExpr, typecheck_expression


if TYPE_CHECKING:
    from .procedures import ProcedureCatalog
    from .workflows import WorkflowCatalog


@dataclass(frozen=True)
class FunctionParam:
    """Authored `defun` parameter before type resolution."""

    name: str
    type_name: str
    span: SourceSpan
    form_path: tuple[str, ...]
    expansion_stack: ExpansionStack = ()


@dataclass(frozen=True)
class FunctionDef:
    """Parsed pure helper definition."""

    name: str
    params: tuple[FunctionParam, ...]
    body: SyntaxNode
    span: SourceSpan
    form_path: tuple[str, ...]
    expansion_stack: ExpansionStack = ()
    return_spec: ReturnSpec | None = field(
        default=None,
        repr=False,
        metadata={"json_name": "return_type_name", "json_value_attr": "type_name"},
    )
    return_type_name: InitVar[str | None] = None

    def __post_init__(self, return_type_name: str | None) -> None:
        if self.return_spec is None:
            if return_type_name is None:
                raise TypeError("function definitions require a return spec")
            object.__setattr__(
                self,
                "return_spec",
                ReturnSpec(type_name=return_type_name, guidance=None, span=self.span),
            )
        elif return_type_name is not None and self.return_spec.type_name != return_type_name:
            object.__setattr__(
                self,
                "return_spec",
                replace(self.return_spec, type_name=return_type_name),
            )


FunctionDef.return_type_name = property(lambda self: self.return_spec.type_name)


@dataclass(frozen=True)
class FunctionSignature:
    """Type-resolved pure helper signature."""

    name: str
    params: tuple[tuple[str, TypeRef], ...]
    return_type_ref: TypeRef
    span: SourceSpan
    form_path: tuple[str, ...]


@dataclass(frozen=True)
class TypedFunctionDef:
    """Pure helper definition after body typechecking."""

    definition: FunctionDef
    signature: FunctionSignature
    typed_body: TypedExpr


@dataclass(frozen=True)
class FunctionCatalog:
    """Lookup table for helper signatures, definitions, and call graph."""

    signatures_by_name: Mapping[str, FunctionSignature]
    definitions_by_name: Mapping[str, FunctionDef]
    call_graph: Mapping[str, frozenset[str]]


def elaborate_function_definitions(module_syntax: WorkflowLispSyntaxModule) -> tuple[FunctionDef, ...]:
    """Extract and parse every `defun` form in a syntax module."""

    definitions: list[FunctionDef] = []
    for form in module_syntax.forms:
        if syntax_resolved_name(syntax_head(form)) == "defun":
            definitions.append(_elaborate_function_definition(form))
    return tuple(definitions)


def build_function_catalog(
    function_defs: tuple[FunctionDef, ...],
    *,
    type_env: FrontendTypeEnvironment,
    imported_signatures: Mapping[str, FunctionSignature] | None = None,
    lookup_aliases: Mapping[str, str] | None = None,
) -> FunctionCatalog:
    """Build helper signatures and detect duplicate local definitions."""

    signatures_by_name: dict[str, FunctionSignature] = dict(imported_signatures or {})
    definitions_by_name: dict[str, FunctionDef] = {}
    diagnostics: list[LispFrontendDiagnostic] = []
    for function_def in function_defs:
        if function_def.name in definitions_by_name:
            diagnostics.append(
                LispFrontendDiagnostic(
                    code="function_definition_duplicate",
                    message=f"duplicate function definition `{function_def.name}`",
                    span=function_def.span,
                    form_path=function_def.form_path,
                    expansion_stack=function_def.expansion_stack,
                )
            )
            continue
        return_type_ref = type_env.resolve_type(
            function_def.return_type_name,
            span=function_def.span,
            form_path=function_def.form_path,
            expansion_stack=function_def.expansion_stack,
        )
        params: list[tuple[str, TypeRef]] = []
        for param in function_def.params:
            params.append(
                (
                    param.name,
                    type_env.resolve_type(
                        param.type_name,
                        span=param.span,
                        form_path=param.form_path,
                        expansion_stack=param.expansion_stack,
                    ),
                )
            )
        signatures_by_name[function_def.name] = FunctionSignature(
            name=function_def.name,
            params=tuple(params),
            return_type_ref=return_type_ref,
            span=function_def.span,
            form_path=function_def.form_path,
        )
        definitions_by_name[function_def.name] = function_def
    for alias_name, canonical_name in (lookup_aliases or {}).items():
        signature = signatures_by_name.get(canonical_name)
        if signature is not None:
            signatures_by_name[alias_name] = signature
    if diagnostics:
        raise LispFrontendCompileError(tuple(diagnostics))
    return FunctionCatalog(
        signatures_by_name=signatures_by_name,
        definitions_by_name=definitions_by_name,
        call_graph={},
    )


def typecheck_function_definitions(
    function_defs: tuple[FunctionDef, ...],
    *,
    type_env: FrontendTypeEnvironment,
    function_catalog: FunctionCatalog,
    workflow_catalog: "WorkflowCatalog | None" = None,
    procedure_catalog: "ProcedureCatalog | None" = None,
    function_name_resolver=None,
    procedure_name_resolver=None,
    workflow_name_resolver=None,
    prompt_catalog: object | None = None,
    compiler_session: CompilerSession | None = None,
) -> tuple[TypedFunctionDef, ...]:
    """Typecheck helper bodies against the pure expression subset."""

    compiler_session = compiler_session or CompilerSession()
    typed_functions: list[TypedFunctionDef] = []
    procedure_names = (
        frozenset()
        if procedure_catalog is None
        else frozenset(procedure_catalog.signatures_by_name)
    )
    function_names = frozenset(function_catalog.signatures_by_name)
    for function_def in function_defs:
        signature = function_catalog.signatures_by_name[function_def.name]
        value_env = {name: type_ref for name, type_ref in signature.params}
        body_expr = elaborate_expression(
            function_def.body,
            bound_names=frozenset(value_env),
            procedure_names=procedure_names,
            function_names=function_names,
            function_name_resolver=function_name_resolver,
            procedure_name_resolver=procedure_name_resolver,
            workflow_name_resolver=workflow_name_resolver,
            target_dsl_version=type_env.target_dsl_version,
            prompt_catalog=prompt_catalog,
            session_state=compiler_session.elaboration,
        )
        _validate_pure_function_expr(body_expr, function_def=function_def)
        typed_body = typecheck_expression(
            body_expr,
            type_env=type_env,
            value_env=value_env,
            workflow_catalog=workflow_catalog,
            procedure_catalog=procedure_catalog,
            function_catalog=function_catalog,
            prompt_catalog=prompt_catalog,
            expected_type=signature.return_type_ref,
            compiler_session=compiler_session,
            allow_provisional_procedure_calls=(
                True
            ),
        )
        if not type_refs_compatible(signature.return_type_ref, typed_body.type_ref):
            raise LispFrontendCompileError(
                (
                    LispFrontendDiagnostic(
                        code="function_return_type_invalid",
                        message=(
                            f"function `{function_def.name}` declared return type "
                            f"`{function_def.return_type_name}` but body returned a different type"
                        ),
                        span=function_def.body.span,
                        form_path=function_def.body.form_path,
                        expansion_stack=function_def.body.expansion_stack,
                    ),
                )
            )
        typed_functions.append(
            TypedFunctionDef(
                definition=function_def,
                signature=signature,
                typed_body=typed_body,
            )
        )
    return tuple(typed_functions)


def retypecheck_resolved_function_definitions(
    typed_functions: tuple[TypedFunctionDef, ...],
    *,
    type_env: FrontendTypeEnvironment,
    function_catalog: FunctionCatalog,
    workflow_catalog: "WorkflowCatalog | None",
    procedure_catalog: "ProcedureCatalog | None",
    typed_procedures_by_name: Mapping[str, object],
    typed_workflows_by_name: Mapping[str, object],
    compiler_session: CompilerSession,
    inlined_constructor_type: Callable[[object, ExprNode], TypeRef] | None = None,
) -> tuple[TypedFunctionDef, ...]:
    """Strictly recheck every function after procedure selection has settled."""


    typed_functions_by_name = {
        function.definition.name: function for function in typed_functions
    }
    rechecked: list[TypedFunctionDef] = []
    for function in typed_functions:
        normalized_functions = normalize_function_calls(
            function.typed_body,
            typed_functions_by_name=typed_functions_by_name,

        )
        normalized_body = normalize_resolved_inline_procedure_calls(
            normalized_functions,
            typed_procedures_by_name=typed_procedures_by_name,
            target_dsl_version=type_env.target_dsl_version,
            procedure_catalog=procedure_catalog,
            workflow_catalog=workflow_catalog,
            typed_workflows_by_name=typed_workflows_by_name,
            require_pure_procedure_calls=True,
            inlined_constructor_type=inlined_constructor_type,
        )
        typed_body = typecheck_expression(
            normalized_body.expr,
            type_env=type_env,
            value_env=dict(function.signature.params),
            workflow_catalog=workflow_catalog,
            procedure_catalog=procedure_catalog,
            function_catalog=function_catalog,
            expected_type=function.signature.return_type_ref,
            compiler_session=compiler_session,
        )
        if not type_refs_compatible(function.signature.return_type_ref, typed_body.type_ref):
            raise LispFrontendCompileError(
                (
                    LispFrontendDiagnostic(
                        code="function_return_type_invalid",
                        message=(
                            f"function `{function.definition.name}` declared return type "
                            f"`{function.definition.return_type_name}` but body returned a different type"
                        ),
                        span=function.definition.body.span,
                        form_path=function.definition.body.form_path,
                        expansion_stack=function.definition.body.expansion_stack,
                    ),
                )
            )
        rechecked.append(replace(function, typed_body=typed_body))
    return tuple(rechecked)


def validate_function_cycles(
    typed_functions: tuple[TypedFunctionDef, ...],
    *,
    function_catalog: FunctionCatalog,
) -> FunctionCatalog:
    """Attach the helper call graph and reject recursive helper cycles."""

    typed_by_name = {function.definition.name: function for function in typed_functions}
    call_graph = {
        name: frozenset(_function_dependencies(function.typed_body.expr))
        for name, function in typed_by_name.items()
    }
    visiting: list[str] = []
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            raise LispFrontendCompileError(
                tuple(
                    LispFrontendDiagnostic(
                        code="function_cycle",
                        message=f"recursive pure helper cycle detected for `{cycle_name}`",
                        span=typed_by_name[cycle_name].definition.span,
                        form_path=typed_by_name[cycle_name].definition.form_path,
                        expansion_stack=typed_by_name[cycle_name].definition.expansion_stack,
                    )
                    for cycle_name in visiting[visiting.index(name):]
                )
            )
        visiting.append(name)
        for callee in call_graph.get(name, frozenset()):
            if callee in typed_by_name:
                visit(callee)
        visiting.pop()
        visited.add(name)

    for name in typed_by_name:
        visit(name)
    return replace(function_catalog, call_graph=call_graph)


def normalize_function_calls(
    node: TypedExpr | ExprNode,
    *,
    typed_functions_by_name: Mapping[str, TypedFunctionDef],
) -> TypedExpr | ExprNode:
    """Rewrite helper calls into `let*` plus existing pure expression nodes."""

    from .conditionals import normalize_expanded_conditions

    allocator = _ExpansionNameAllocator()

    def _rewrite(expr: ExprNode) -> ExprNode:
        expanded = _normalize_expr(expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
        return normalize_expanded_conditions(expanded)

    if isinstance(node, TypedExpr):
        return replace(node, expr=_rewrite(node.expr))
    return _rewrite(node)


def _with_empty_list_type(arg: ExprNode, param_type: TypeRef | None) -> ExprNode:
    """An empty `(list)` passed to a `defun` takes its item type from the parameter.

    The call becomes `let*` bindings before the arguments are typed, and a binding states no type.
    """

    if (isinstance(arg, ListExpr) and not arg.items and arg.element_type_ref is None
            and isinstance(param_type, ListTypeRef)):
        return replace(arg, element_type_ref=param_type.item_type_ref)
    return arg


def _normalize_expr(
    expr: ExprNode,
    *,
    typed_functions_by_name: Mapping[str, TypedFunctionDef],
    allocator: _ExpansionNameAllocator,
) -> ExprNode:
    if isinstance(expr, FunctionCallExpr):
        function_def = typed_functions_by_name[expr.callee_name]
        helper_frame = HelperExpansionFrame(
            function_name=function_def.definition.name,
            call_span=expr.span,
            definition_span=function_def.definition.span,
        )
        helper_stack = expr.expansion_stack + (helper_frame,)
        cloned_body = _clone_function_expr(
            function_def.typed_body.expr,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=helper_stack,
        )
        param_types = tuple(param_type for _, param_type in function_def.signature.params)
        normalized_args = tuple(
            _with_empty_list_type(
                _normalize_expr(arg, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                param_types[index] if index < len(param_types) else None,
            )
            for index, arg in enumerate(expr.args)
        )
        call_bindings = (
            _ordered_call_bindings(
                params=function_def.signature.params,
                args=normalized_args,
                source_expr=expr,
                role="function",
                allocator=allocator,
            )
        )
        cloned_body = _rename_free_names(cloned_body, call_bindings.formal_names)
        bindings = call_bindings.bindings
        return LetStarExpr(
            bindings=bindings,
            body=_normalize_expr(
                cloned_body,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=helper_stack,
        )
    if isinstance(expr, RecordExpr):
        return replace(
            expr,
            fields=tuple(
                (
                    field_name,
                    _normalize_expr(field_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for field_name, field_expr in expr.fields
            ),
        )
    if isinstance(expr, PureOpExpr):
        return replace(
            expr,
            args=tuple(
                _normalize_expr(arg, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                for arg in expr.args
            ),
        )
    if isinstance(expr, ListExpr):
        return replace(
            expr,
            items=tuple(
                _normalize_expr(item, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                for item in expr.items
            ),
        )
    if isinstance(expr, (ListMapExpr, ListMapEffectExpr)):
        workspace_fields = {}
        if isinstance(expr, ListMapEffectExpr) and expr.workspace_expr is not None:
            workspace_fields["workspace_expr"] = _normalize_expr(
                expr.workspace_expr, typed_functions_by_name=typed_functions_by_name,
                allocator=allocator,
            )
        return replace(
            expr,
            **workspace_fields,
            source_expr=_normalize_expr(
                expr.source_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            body_expr=_normalize_expr(
                expr.body_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, CompilerListNonemptyHeadExpr):
        return replace(
            expr,
            source_expr=_normalize_expr(
                expr.source_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, PathJoinUnderExpr):
        return replace(
            expr,
            child_expr=_normalize_expr(
                expr.child_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, RecordUpdateExpr):
        return replace(
            expr,
            base_expr=_normalize_expr(
                expr.base_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            overrides=tuple(
                (
                    field_name,
                    _normalize_expr(field_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for field_name, field_expr in expr.overrides
            ),
        )
    if isinstance(expr, LoopStateSeedExpr):
        return replace(
            expr,
            fields=tuple(
                LoopStateField(
                    name=field.name,
                    type_name=field.type_name,
                    value_expr=_normalize_expr(
                        field.value_expr,
                        typed_functions_by_name=typed_functions_by_name, allocator=allocator,
                    ),
                    span=field.span,
                    form_path=field.form_path,
                    expansion_stack=field.expansion_stack,
                    resolved_type_ref=field.resolved_type_ref,
                )
                for field in expr.fields
            ),
        )
    if isinstance(expr, LoopStateUpdateExpr):
        return replace(
            expr,
            base_expr=_normalize_expr(
                expr.base_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            overrides=tuple(
                (
                    field_name,
                    _normalize_expr(field_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for field_name, field_expr in expr.overrides
            ),
        )
    if isinstance(expr, UnionVariantExpr):
        return replace(
            expr,
            fields=tuple(
                (
                    field_name,
                    _normalize_expr(field_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for field_name, field_expr in expr.fields
            ),
        )
    if isinstance(expr, LetStarExpr):
        return replace(
            expr,
            bindings=tuple(
                (
                    name,
                    _normalize_expr(binding_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for name, binding_expr in expr.bindings
            ),
            body=_normalize_expr(expr.body, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
            condition_normalization_input=(
                _normalize_expr(
                    expr.condition_normalization_input,
                    typed_functions_by_name=typed_functions_by_name,
                    allocator=allocator,
                )
                if expr.condition_normalization_input is not None
                else None
            ),
        )
    if isinstance(expr, IfExpr):
        return replace(
            expr,
            condition_expr=_normalize_expr(
                expr.condition_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            then_expr=_normalize_expr(
                expr.then_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
            else_expr=_normalize_expr(
                expr.else_expr,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, MatchExpr):
        return replace(
            expr,
            subject=_normalize_expr(expr.subject, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
            arms=tuple(
                replace(
                    arm,
                    body=_normalize_expr(arm.body, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for arm in expr.arms
            ),
        )
    if isinstance(expr, CallExpr):
        return replace(
            expr,
            bindings=tuple(
                (
                    binding_name,
                    _normalize_expr(binding_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
                )
                for binding_name, binding_expr in expr.bindings
            ),
        )
    if isinstance(expr, CommandResultExpr):
        return map_command_operands(expr, lambda section, slot, value: _normalize_expr(
            value, typed_functions_by_name=typed_functions_by_name,
            allocator=allocator))
    if isinstance(expr, ProviderResultExpr):
        normalized_prompt = (
            replace(
                expr.prompt,
                fills=tuple(
                    replace(
                        fill,
                        value_expr=_normalize_expr(
                            fill.value_expr,
                            typed_functions_by_name=typed_functions_by_name, allocator=allocator,
                        ),
                    )
                    for fill in expr.prompt.fills
                ),
            )
            if isinstance(expr.prompt, PromptApplicationExpr)
            else expr.prompt if isinstance(expr.prompt, ProviderSlashCommand) else _normalize_expr(
                expr.prompt,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            )
        )
        return replace(
            expr,
            provider=_normalize_expr(expr.provider, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
            prompt=normalized_prompt,
            inputs=tuple(
                _normalize_expr(arg, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                for arg in expr.inputs
            ),
            model=(
                _normalize_expr(expr.model, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                if expr.model is not None
                else None
            ),
            effort=(
                _normalize_expr(expr.effort, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                if expr.effort is not None
                else None
            ),
            **{name: _normalize_expr(getattr(expr, name), typed_functions_by_name=typed_functions_by_name,
                                     allocator=allocator)
               for name in ("fork_session", "continue_session") if getattr(expr, name) is not None},
            prompt_dependencies=(
                replace(
                    expr.prompt_dependencies,
                    required=tuple(
                        _normalize_expr(item, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                        for item in expr.prompt_dependencies.required
                    ),
                    optional=tuple(
                        _normalize_expr(item, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                        for item in expr.prompt_dependencies.optional
                    ),
                )
                if expr.prompt_dependencies is not None
                else None
            ),
            context_expr=(
                _normalize_expr(expr.context_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
                if expr.context_expr is not None
                else None
            ),
        )
    if isinstance(expr, WithLiveProvidersExpr):
        return replace(
            expr,
            bindings=tuple(
                LiveProviderBinding(
                    name=binding.name,
                    value_expr=_normalize_expr(
                        binding.value_expr,
                        typed_functions_by_name=typed_functions_by_name, allocator=allocator,
                    ),
                    observes=binding.observes,
                    name_span=binding.name_span,
                    observes_span=binding.observes_span,
                    observed_name_span=binding.observed_name_span,
                    span=binding.span,
                    form_path=binding.form_path,
                    expansion_stack=binding.expansion_stack,
                )
                for binding in expr.bindings
            ),
            body=_normalize_expr(
                expr.body,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, WithLiveProviderPeersExpr):
        return replace(
            expr,
            bindings=tuple(
                LiveProviderPeerBinding(
                    name=binding.name,
                    value_expr=_normalize_expr(
                        binding.value_expr,
                        typed_functions_by_name=typed_functions_by_name,
                        allocator=allocator,
                    ),
                    name_span=binding.name_span,
                    span=binding.span,
                    form_path=binding.form_path,
                    expansion_stack=binding.expansion_stack,
                )
                for binding in expr.bindings
            ),
            body=_normalize_expr(
                expr.body,
                typed_functions_by_name=typed_functions_by_name, allocator=allocator,
            ),
        )
    if isinstance(expr, WithPhaseExpr):
        return replace(
            expr,
            ctx_expr=_normalize_expr(expr.ctx_expr, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
            body=_normalize_expr(expr.body, typed_functions_by_name=typed_functions_by_name, allocator=allocator),
        )
    if isinstance(expr, FieldAccessExpr):
        return replace(
            expr,
            base=_clone_function_expr(
                expr.base,
                span=expr.base.span,
                form_path=expr.base.form_path,
                expansion_stack=expr.base.expansion_stack,
            ),
        )

    children = iter_child_exprs(expr)
    if not children:
        return expr
    replacements = {
        id(child): _normalize_expr(child, typed_functions_by_name=typed_functions_by_name, allocator=allocator)
        for child in children
    }
    return _rebuild_with_replacements(expr, replacements)


def normalize_resolved_inline_procedure_calls(
    node: TypedExpr | ExprNode,
    *,
    typed_procedures_by_name: Mapping[str, object],
    target_dsl_version: str | None,
    owning_proc_ref_bindings: Mapping[str, object] | None = None,
    owning_workflow_ref_bindings: Mapping[str, object] | None = None,
    procedure_catalog: "ProcedureCatalog | None" = None,
    workflow_catalog: "WorkflowCatalog | None" = None,
    typed_workflows_by_name: Mapping[str, object] | None = None,
    require_pure_procedure_calls: bool = False,
    inlined_constructor_type: Callable[[object, ExprNode], TypeRef] | None = None,
    read_literal_captures: bool = False,
    lowered_on_its_own: bool = False,
) -> TypedExpr | ExprNode:
    """Reduce final-inline procedure calls through the shared typed-expression path.

    Each copied `record` and `variant` constructor carries the type resolved
    in the selected procedure's defining environment. With `read_literal_captures` (the entry module, whose
    `typed_procedures_by_name` holds every procedure of the program), a copied local's capture of a literal whose
    binder this body does not bind reads the literal (`_static_capture_row`). With `lowered_on_its_own` (a workflow,
    or a procedure no call copies into its caller, `kept_where_called`), a reference call whose computed bound value reads a binder that
    no copied body binds and no capture slot supplies is kept, as one whose bound value holds an effect is.
    """


    from .conditionals import normalize_expanded_conditions
    from .procedure_refs import resolve_proc_ref_value
    from .procedure_specialization import materialized_specialization_rows
    from .workflow_refs import resolve_workflow_ref_expr

    def contains_selected_effect(
        value: ExprNode,
        *,
        proc_ref_bindings: Mapping[str, object],
        workflow_ref_bindings: Mapping[str, object],
    ) -> bool:
        from .conditionals import _EFFECT_EXPRS

        for candidate in walk_expr(value):
            if isinstance(candidate, ProcedureCallExpr):
                _binding, owner, _args, _references = select_call_procedure(
                    candidate,
                    candidate.args,
                    proc_ref_bindings=proc_ref_bindings,
                    workflow_ref_bindings=workflow_ref_bindings,
                )
                summary = getattr(owner, "transitive_effect_summary", None)
                if summary is not None and (
                    summary.direct_effects or summary.transitive_effects
                ):
                    return True
            elif isinstance(candidate, _EFFECT_EXPRS + (
                WithLiveProvidersExpr,
                WithLiveProviderPeersExpr, ListMapEffectExpr,
            )):
                return True
        return False

    visible_bindings = dict(node.binding_environment) if isinstance(node, TypedExpr) else {}
    frame_binders = set(visible_bindings.values())  # every binder bound in this body so far, hidden ones included
    # Every binder the elaborated body may hold: this body's, each copied body's, and those capture slots supply.
    present_binders = (frame_binders | _binder_identities(node.expr if isinstance(node, TypedExpr) else node)
                       | _supplied_binders((owning_proc_ref_bindings or {}).values()))
    visible_literal_values: dict[object, LiteralExpr] = {}
    capture_reification_enabled = True
    active_callees: set[str] = set()
    allocator = _ExpansionNameAllocator()

    def select_materialized_procedure(
        procedure: object,
        *,
        args: tuple[ExprNode, ...],
        proc_ref_bindings: Mapping[str, object],
        workflow_ref_bindings: Mapping[str, object],
    ) -> tuple[object | None, Mapping[str, object]]:
        """Consume the exact settled row selected by shared ref resolvers; with it, the references selected for the
        call's `ProcRef` parameters (empty where no row is selected)."""

        specialization = getattr(procedure, "specialization", None)
        selected_proc_bindings = dict(
            getattr(specialization, "proc_ref_bindings", {})
        )
        selected_workflow_bindings = dict(
            getattr(specialization, "workflow_ref_bindings", {})
        )
        for arg, (param_name, param_type) in zip(
            args, procedure.signature.params, strict=True
        ):
            if isinstance(param_type, ProcRefTypeRef) and procedure_catalog is not None:
                resolved = resolve_proc_ref_value(
                    arg,
                    procedure_catalog=procedure_catalog,
                    proc_ref_env=proc_ref_bindings,
                    expected_type=param_type,
                )
                if resolved is not None:
                    selected_proc_bindings[param_name] = resolved
            elif isinstance(param_type, WorkflowRefTypeRef):
                resolved = workflow_ref_bindings.get(arg.name) if isinstance(arg, NameExpr) else None
                if (
                    resolved is None
                    and workflow_catalog is not None
                    and isinstance(arg, WorkflowRefLiteralExpr | NameExpr | EnumMemberExpr)
                    and not (isinstance(arg, NameExpr) and arg.name in workflow_ref_bindings)
                ):
                    resolved = resolve_workflow_ref_expr(
                        arg,
                        workflow_catalog=workflow_catalog,
                        span=arg.span,
                        form_path=arg.form_path,
                        expansion_stack=arg.expansion_stack,
                        expected_type=param_type,
                        typed_workflows_by_name=typed_workflows_by_name,
                        allow_extern_rebinding=True,
                    )
                if resolved is not None:
                    selected_workflow_bindings[param_name] = resolved
        required_proc_bindings = {
            param_name
            for param_name, param_type in procedure.signature.params
            if isinstance(param_type, ProcRefTypeRef)
        }
        required_workflow_bindings = {
            param_name
            for param_name, param_type in procedure.signature.params
            if isinstance(param_type, WorkflowRefTypeRef)
        }
        if (
            not required_proc_bindings.issubset(selected_proc_bindings)
            or not required_workflow_bindings.issubset(selected_workflow_bindings)
        ):
            return None, {}
        if not selected_proc_bindings and not selected_workflow_bindings:
            return procedure, {}
        rows = materialized_specialization_rows(
            procedure,
            workflow_ref_bindings=selected_workflow_bindings,
            proc_ref_bindings=selected_proc_bindings,
            typed_procedures=typed_procedures_by_name,
        )
        # A reference over a renamed parameter is read through the map of renamed binders where the expansion expands
        # the call; one whose binder has no live entry stays refused (a call the expansion keeps is refused in `kept`).
        _refuse_bound_parameter_passed_on(
            selected_proc_bindings.values(), allocator.formal_names,
            live=_binders_readable_in(allocator.renamed_binders, typed_procedures_by_name))
        # A field of a renamed parameter passed on: the parameter refusal above does not see it (`walk_expr`
        # does not enter a field's base), and the closed build cannot read it.
        _refuse_moved_bound_value(
            selected_proc_bindings.values(), proc_ref_env=proc_ref_bindings, procedure_catalog=procedure_catalog,
            top_level=lambda argument: _reads_renamed_formal_field(argument.value_expr, allocator.formal_names))
        if len(rows) != 1:
            raise LispFrontendCompileError(
                (
                    LispFrontendDiagnostic(
                        code="procedure_lowering_unresolved",
                        message=(
                            "compiler-owned procedure specialization row is "
                            "missing or ambiguous during pure-call normalization"
                        ),
                        span=args[0].span if args else procedure.definition.span,
                        form_path=(args[0].form_path if args else procedure.definition.form_path),
                        expansion_stack=(
                            args[0].expansion_stack if args else procedure.definition.expansion_stack
                        ),
                    ),
                )
            )
        return rows[0], selected_proc_bindings

    def select_call_procedure(
        expr: ProcedureCallExpr,
        rewritten_args: tuple[ExprNode, ...],
        *,
        proc_ref_bindings: Mapping[str, object],
        workflow_ref_bindings: Mapping[str, object],
    ) -> tuple[object | None, object | None, tuple[ExprNode, ...], Mapping[str, object]]:
        selected_binding = proc_ref_bindings.get(expr.callee_name)
        selected_name = getattr(selected_binding, "call_target_name", expr.callee_name)
        candidate_procedure = typed_procedures_by_name.get(selected_name)
        procedure = candidate_procedure
        expansion_args = rewritten_args
        references: Mapping[str, object] = {}
        if candidate_procedure is not None:
            authored_params = candidate_procedure.signature.params
            selected_procedure, references = select_materialized_procedure(
                candidate_procedure,
                args=rewritten_args,
                proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings,
            )
            if selected_procedure is None:
                return selected_binding, None, rewritten_args, references
            procedure = selected_procedure
            selected_specialization = getattr(procedure, "specialization", None)
            selected_compile_time_params = {
                *getattr(selected_specialization, "proc_ref_bindings", {}),
                *getattr(selected_specialization, "workflow_ref_bindings", {}),
            }
            if selected_compile_time_params and len(rewritten_args) == len(authored_params):
                expansion_args = tuple(
                    arg
                    for arg, (param_name, _) in zip(
                        rewritten_args, authored_params, strict=True
                    )
                    if param_name not in selected_compile_time_params
                )
        return selected_binding, procedure, expansion_args, references

    def rewrite(
        expr: ExprNode,
        *,
        proc_ref_bindings: Mapping[str, object],
        workflow_ref_bindings: Mapping[str, object],
    ) -> ExprNode:
        nonlocal capture_reification_enabled
        def representation_unsupported() -> LispFrontendCompileError:
            return LispFrontendCompileError(
                (
                    LispFrontendDiagnostic(
                        code="pure_call_representation_unsupported",
                        message=(
                            "procedure calls inside an expanded pure function "
                            "must resolve to an effect-free inline specialization"
                        ),
                        span=expr.span,
                        form_path=expr.form_path,
                        expansion_stack=expr.expansion_stack,
                    ),
                )
            )

        if isinstance(expr, IfExpr):
            from .conditionals import LiteralBoolCondition, classify_condition_expr
            condition = rewrite(expr.condition_expr, proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings)
            literal = (classify_condition_expr(condition, type_ref=PrimitiveTypeRef("Bool"))
                if isinstance(condition, LiteralExpr) and condition.literal_kind == "bool" else None)
            def branch(node, selected):
                nonlocal capture_reification_enabled
                previous = capture_reification_enabled
                capture_reification_enabled = previous and selected
                try:
                    return rewrite(node, proc_ref_bindings=proc_ref_bindings,
                        workflow_ref_bindings=workflow_ref_bindings)
                finally:
                    capture_reification_enabled = previous
            then = branch(expr.then_expr, not isinstance(literal, LiteralBoolCondition) or literal.value)
            otherwise = branch(expr.else_expr, not isinstance(literal, LiteralBoolCondition) or not literal.value)
            return replace(expr, condition_expr=condition, then_expr=then, else_expr=otherwise)
        if isinstance(expr, LoopRecurExpr):
            maximum = rewrite(expr.max_iterations_expr,
                proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings)
            initial_state = rewrite(expr.initial_state_expr,
                proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings)
            saved_visible = dict(visible_bindings)
            visible_bindings[expr.binding_name] = expr.binding_identity
            frame_binders.add(expr.binding_identity)
            try:
                body = rewrite(expr.body_expr,
                    proc_ref_bindings=proc_ref_bindings,
                    workflow_ref_bindings=workflow_ref_bindings)
                exhausted = (rewrite(expr.on_exhausted_result_expr,
                    proc_ref_bindings=proc_ref_bindings,
                    workflow_ref_bindings=workflow_ref_bindings)
                    if expr.on_exhausted_result_expr is not None else None)
            finally:
                visible_bindings.clear()
                visible_bindings.update(saved_visible)
            return replace(expr, max_iterations_expr=maximum,
                initial_state_expr=initial_state, body_expr=body,
                on_exhausted_result_expr=exhausted)
        if isinstance(expr, MatchExpr):
            subject = rewrite(expr.subject, proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings)
            rewritten_arms = []
            for arm in expr.arms:
                saved_visible = dict(visible_bindings)
                visible_bindings[arm.binding_name] = arm.binding_identity
                frame_binders.add(arm.binding_identity)
                try:
                    rewritten_arms.append(replace(arm, body=rewrite(arm.body,
                        proc_ref_bindings=proc_ref_bindings,
                        workflow_ref_bindings=workflow_ref_bindings)))
                finally:
                    visible_bindings.clear()
                    visible_bindings.update(saved_visible)
            return replace(expr, subject=subject, arms=tuple(rewritten_arms))
        if isinstance(expr, LetStarExpr):
            saved_visible = dict(visible_bindings)
            saved_literal_values = dict(visible_literal_values)
            retained_input = (
                rewrite(
                    expr.condition_normalization_input,
                    proc_ref_bindings=proc_ref_bindings,
                    workflow_ref_bindings=workflow_ref_bindings,
                )
                if expr.condition_normalization_input is not None
                else None
            )
            child_proc_ref_bindings = dict(proc_ref_bindings)
            child_workflow_ref_bindings = dict(workflow_ref_bindings)
            rewritten_bindings: list[tuple[str, ExprNode]] = []
            for binding_index, (binding_name, binding_expr) in enumerate(expr.bindings):
                rewritten_binding = rewrite(
                    binding_expr,
                    proc_ref_bindings=child_proc_ref_bindings,
                    workflow_ref_bindings=child_workflow_ref_bindings,
                )
                rewritten_bindings.append((binding_name, rewritten_binding))
                if binding_index < len(expr.binding_identities):
                    visible_bindings[binding_name] = expr.binding_identities[binding_index]
                    frame_binders.add(expr.binding_identities[binding_index])
                    if isinstance(binding_expr, LiteralExpr):
                        visible_literal_values[expr.binding_identities[binding_index]] = binding_expr
                if procedure_catalog is not None:
                    resolved_proc_ref = resolve_proc_ref_value(
                        rewritten_binding,
                        procedure_catalog=procedure_catalog,
                        proc_ref_env=child_proc_ref_bindings,
                    )
                    if resolved_proc_ref is not None:
                        child_proc_ref_bindings[binding_name] = resolved_proc_ref
                if (
                    workflow_catalog is not None
                    and isinstance(
                        rewritten_binding,
                        WorkflowRefLiteralExpr | NameExpr | EnumMemberExpr,
                    )
                    and not (
                        isinstance(rewritten_binding, EnumMemberExpr)
                        and isinstance(rewritten_binding.resolved_type, PrimitiveTypeRef)
                        and rewritten_binding.resolved_type.allowed_values
                    )
                ):
                    resolved_workflow_ref = (
                        child_workflow_ref_bindings.get(rewritten_binding.name)
                        if isinstance(rewritten_binding, NameExpr)
                        else resolve_workflow_ref_expr(
                            rewritten_binding,
                            workflow_catalog=workflow_catalog,
                            span=rewritten_binding.span,
                            form_path=rewritten_binding.form_path,
                            expansion_stack=rewritten_binding.expansion_stack,
                            typed_workflows_by_name=typed_workflows_by_name,
                            allow_extern_rebinding=True,
                        )
                    )
                    if resolved_workflow_ref is not None or (
                        isinstance(rewritten_binding, NameExpr)
                        and rewritten_binding.name in child_workflow_ref_bindings
                    ):
                        child_workflow_ref_bindings[binding_name] = resolved_workflow_ref
            result = replace(
                expr,
                bindings=tuple(rewritten_bindings),
                body=rewrite(
                    expr.body,
                    proc_ref_bindings=child_proc_ref_bindings,
                    workflow_ref_bindings=child_workflow_ref_bindings,
                ),
                condition_normalization_input=retained_input,
            )
            visible_bindings.clear()
            visible_bindings.update(saved_visible)
            visible_literal_values.clear()
            visible_literal_values.update(saved_literal_values)
            return result
        if isinstance(expr, ProcedureCallExpr):
            rewritten_args = tuple(
                rewrite(
                    arg,
                    proc_ref_bindings=proc_ref_bindings,
                    workflow_ref_bindings=workflow_ref_bindings,
                )
                for arg in expr.args
            )
            selected_binding, procedure, expansion_args, call_references = select_call_procedure(
                expr,
                rewritten_args,
                proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings,
            )

            def kept() -> ProcedureCallExpr:
                """The call as written, its references refused where the closed build cannot read them: a callee
                the expansion keeps is lowered on its own and reads a passed value through any visible binder of
                equal identity, so a reference over a renamed parameter passed to it stays refused."""
                _refuse_bound_parameter_passed_on(call_references.values(), allocator.formal_names)
                _refuse_argument_name_unknown_in_kept_callee(
                    call_references, procedure, procedure_catalog=procedure_catalog, proc_ref_env=proc_ref_bindings,
                    typed_procedures_by_name=typed_procedures_by_name)
                passed = (resolve_proc_ref_value(arg, procedure_catalog=procedure_catalog, proc_ref_env=proc_ref_bindings)
                          for arg in rewritten_args) if procedure_catalog is not None else ()
                _refuse_moved_bound_value((selected_binding, *passed), proc_ref_env=proc_ref_bindings,
                                          procedure_catalog=procedure_catalog, top_level=lambda _argument: True)
                return replace(expr, args=rewritten_args)

            procedure_effect_summary = getattr(
                procedure, "transitive_effect_summary", None
            )
            is_pure_function_expansion = require_pure_procedure_calls or any(
                isinstance(frame, HelperExpansionFrame)
                for frame in expr.expansion_stack
            )
            if (procedure is not None and is_pure_function_expansion
                and procedure_effect_summary is not None):
                from .effects import unresolved_effect_calls
                if unresolved_effect_calls(procedure_effect_summary, typed_procedures_by_name):
                    raise representation_unsupported()
            if (
                procedure is not None
                and is_pure_function_expansion
                and procedure_effect_summary is not None
                and (
                    procedure_effect_summary.direct_effects
                    or procedure_effect_summary.transitive_effects
                )
            ):
                from .effects import effect_summary_contains_runs_ref
                from .typecheck_context import raise_run_ref_placement_invalid
                if effect_summary_contains_runs_ref(procedure_effect_summary):
                    raise_run_ref_placement_invalid(expr, reason="is not permitted in a pure function")
                raise LispFrontendCompileError(
                    (
                        LispFrontendDiagnostic(
                            code="pure_function_has_effect",
                            message=(
                                "function calls may not expand an effectful procedure "
                                "into a pure expression"
                            ),
                            span=expr.span,
                            form_path=expr.form_path,
                            expansion_stack=expr.expansion_stack,
                        ),
                    )
                )
            if (
                procedure is not None
                and is_pure_function_expansion
                and (
                    getattr(
                        getattr(procedure, "resolved_lowering_mode", None), "value", None
                    )
                    != "inline"
                    or procedure_effect_summary is None
                )
            ):
                raise representation_unsupported()
            if (
                procedure is None
                or getattr(getattr(procedure, "resolved_lowering_mode", None), "value", None)
                != "inline"
                or procedure_effect_summary is None
                or procedure_effect_summary.direct_effects
                or procedure_effect_summary.transitive_effects
                or procedure.definition.name in active_callees
            ):
                return kept()
            signature = procedure.signature
            if len(expansion_args) != len(signature.params):
                return kept()
            if any(
                isinstance(candidate, WorkflowRefLiteralExpr)
                for candidate in walk_expr(procedure.typed_body.expr)
            ):
                if is_pure_function_expansion:
                    raise representation_unsupported()
                return kept()
            active_callees.add(procedure.definition.name)
            try:
                helper_stack = expr.expansion_stack + (
                    ProcedureExpansionFrame(
                        procedure_name=procedure.definition.name,
                        call_span=expr.span,
                        definition_span=procedure.definition.span,
                    ),
                )
                try:
                    cloned_body = _clone_function_expr(
                        procedure.typed_body.expr,
                        span=expr.span,
                        form_path=expr.form_path,
                        expansion_stack=helper_stack,
                    )
                except TypeError:
                    if is_pure_function_expansion:
                        raise representation_unsupported() from None
                    return kept()
                if inlined_constructor_type is not None:
                    # A generic template calling an unspecialized generic
                    # procedure records no type arguments for the call, so
                    # type text naming the callee's parameters has no type
                    # to resolve to. Keep the call; each specialization of
                    # the template calls a specialization of the callee.
                    if _type_text_names(cloned_body) & {
                        type_param.name for type_param in signature.type_params
                    }:
                        if is_pure_function_expansion:
                            raise representation_unsupported()
                        return kept()
                    cloned_body = _with_resolved_constructor_types(
                        cloned_body,
                        lambda constructor: inlined_constructor_type(procedure, constructor),
                    )
                call_bindings = _ordered_call_bindings(
                    params=signature.params,
                    args=expansion_args,
                    source_expr=expr,
                    role="procedure",
                    allocator=allocator,
                )
                specialization = getattr(procedure, "specialization", None)
                cloned_body = _substitute_expanded_loop_state_type_facts(
                    cloned_body,
                    dict(getattr(specialization, "type_bindings", {})),
                )
                bound_param_types = dict(
                    getattr(specialization, "bound_param_types", {})
                )
                static_value_bindings = dict(
                    getattr(specialization, "value_bindings", {})
                )
                bound_args = tuple(_read_renamed_argument(argument, allocator, visible_bindings)
                                   for argument in getattr(selected_binding, "bound_args", ()))
                static_value_bindings.update({argument.name: argument.value_expr for argument in bound_args})
                from .expression_traversal import map_expr
                capture_prefix = []
                capture_prefix_rows = []
                def consume_capture(node):
                    if not capture_reification_enabled or node.capture_origin is None or _reads_its_binder(
                            node, visible_bindings, allocator.formal_names):
                        return node
                    identity, origin_type = node.capture_origin
                    original_literal = visible_literal_values.get(identity)
                    current_literal = visible_literal_values.get(visible_bindings.get(node.name))
                    if original_literal is not None and current_literal is not None:
                        from .procedure_refs import _source_identity
                        if _source_identity(original_literal) == _source_identity(current_literal):
                            return node
                    name = allocator.fresh(role="capture", source_expr=node)
                    capture_prefix.append((name, node))
                    capture_prefix_rows.append((identity, origin_type))
                    return replace(node, name=name)
                static_params = tuple(
                    (param_name, bound_param_types[param_name])
                    for param_name in static_value_bindings
                    if param_name in bound_param_types
                )
                bound_capture_sources = {argument.name: argument for argument in bound_args}
                local_capture_names = getattr(
                    procedure.definition.generated_local_procedure, "capture_names", ())
                static_capture_rows = tuple(
                    _static_capture_row(bound_capture_sources.get(param_name), param_name in local_capture_names,
                                        allocator.formal_names, frame_binders,
                                        typed_procedures_by_name if read_literal_captures else None)
                    for param_name, _type_ref in static_params
                )
                # A whole-origin row supplies the bound value itself. Its RHS
                # is historical metadata, so do not reify its free leaves.
                normalized_static_values = tuple(
                    static_value_bindings[param_name]
                    if capture_source is not None
                    else rewrite(
                        map_expr(static_value_bindings[param_name], consume_capture),
                        proc_ref_bindings=proc_ref_bindings,
                        workflow_ref_bindings=workflow_ref_bindings,
                    )
                    for (param_name, _), capture_source in zip(
                        static_params, static_capture_rows, strict=True
                    )
                )
                if (not is_pure_function_expansion) and (any(
                    capture_source is None and contains_selected_effect(
                        value,
                        proc_ref_bindings=proc_ref_bindings,
                        workflow_ref_bindings=workflow_ref_bindings,
                    )
                    for value, capture_source in zip(
                        normalized_static_values, static_capture_rows, strict=True
                    )
                )):
                    # The caller already evaluates the computed binding. Keep
                    # the reference call so Builder consumes its capture slot.
                    return kept()
                if (lowered_on_its_own and not is_pure_function_expansion
                        and not any(map(_constructs_an_imported_type, normalized_static_values))
                        and not _written_by_a_macro(bound_args) and not (frame_binders | present_binders).issuperset(
                            identity for identity, _ in capture_prefix_rows)):
                    # A bound value reads a binder of its creator that no body copied here binds and no capture
                    # slot supplies: kept, so the closed build evaluates the reference's computed capture where it
                    # was bound, as for an effect above.
                    return kept()
                present_binders.update(_binder_identities(procedure.typed_body.expr),
                                       procedure.typed_body.binding_environment.values())
                static_call_bindings = _ordered_call_bindings(
                    params=static_params,
                    args=normalized_static_values,
                    source_expr=expr,
                    role="procedure_bound",
                    allocator=allocator,
                )
                body_proc_ref_bindings = dict(
                    getattr(getattr(procedure, "specialization", None), "proc_ref_bindings", {})
                )
                body_workflow_ref_bindings = dict(
                    getattr(
                        getattr(procedure, "specialization", None),
                        "workflow_ref_bindings",
                        {},
                    )
                )
                # Formals are renamed before nested calls expand: a nested
                # call copies in the bound values of its callee's
                # specialization, whose names belong to their definition,
                # and reads a parameter's fresh name through its binder.
                with allocator.parameters_renamed(procedure.typed_body.binding_environment,
                                                  call_bindings.formal_names):
                    expanded_body = rewrite(
                        _rename_free_names(
                            cloned_body,
                            {
                                **static_call_bindings.formal_names,
                                **call_bindings.formal_names,
                            },
                        ),
                        proc_ref_bindings=body_proc_ref_bindings,
                        workflow_ref_bindings=body_workflow_ref_bindings,
                    )
                expanded = LetStarExpr(
                    bindings=(
                        *capture_prefix,
                        *static_call_bindings.bindings,
                        *call_bindings.bindings,
                    ),
                    body=expanded_body,
                    span=expr.span,
                    form_path=expr.form_path,
                    expansion_stack=helper_stack,
                    binding_labels=(
                        None,
                    ) * (len(capture_prefix) + len(static_call_bindings.bindings) + len(call_bindings.bindings)),
                    binding_capture_sources=(
                        *capture_prefix_rows,
                        *static_capture_rows,
                        *((None,) * (len(static_call_bindings.bindings) - len(static_capture_rows))),
                        *((None,) * len(call_bindings.bindings)),
                    ),
                )
                return expanded
            finally:
                active_callees.remove(procedure.definition.name)
        children = iter_child_exprs(expr)
        if not children:
            return expr
        replacements = {
            id(child): rewrite(
                child,
                proc_ref_bindings=proc_ref_bindings,
                workflow_ref_bindings=workflow_ref_bindings,
            )
            for child in children
            if isinstance(child, ExprNode)
        }
        return _rebuild_with_replacements(expr, replacements) if replacements else expr

    if isinstance(node, TypedExpr):
        return replace(
            node,
            expr=normalize_expanded_conditions(
                rewrite(
                    node.expr,
                    proc_ref_bindings=dict(owning_proc_ref_bindings or {}),
                    workflow_ref_bindings=dict(owning_workflow_ref_bindings or {}),
                ),

            ),
        )
    return normalize_expanded_conditions(
        rewrite(
            node,
            proc_ref_bindings=dict(owning_proc_ref_bindings or {}),
            workflow_ref_bindings=dict(owning_workflow_ref_bindings or {}),
        ),

    )


def _type_text_names(expr: ExprNode) -> frozenset[str]:
    """Return every type name written by the record and variant constructors in `expr`."""

    return frozenset().union(
        *(
            type_expression_names(
                parse_type_expression(node.type_name, span=node.span, form_path=node.form_path)
            )
            for node in walk_expr(expr)
            if isinstance(node, RecordExpr | UnionVariantExpr)
        )
    )


def _with_resolved_constructor_types(
    expr: ExprNode,
    constructor_type: Callable[[ExprNode], TypeRef],
) -> ExprNode:
    """Give each `record` and `variant` constructor in a copied body its resolved type.

    The copy is retyped and lowered in the caller's module, which may not see
    these types; the carried `resolved_type` is used there instead of the
    text. A constructor that already carries a type was inlined into the body
    when the body's own module was compiled; `constructor_type` receives it
    as well, since that type is written as the body's module sees it.
    """

    def rewrite(node: ExprNode) -> ExprNode:
        retained_input = (
            rewrite(node.condition_normalization_input)
            if isinstance(node, LetStarExpr)
            and node.condition_normalization_input is not None
            else None
        )
        children = iter_child_exprs(node)
        if children:
            node = _rebuild_with_replacements(
                node, {id(child): rewrite(child) for child in children}
            )
        if isinstance(node, LetStarExpr) and node.condition_normalization_input is not retained_input:
            node = replace(node, condition_normalization_input=retained_input)
        if isinstance(node, RecordExpr | UnionVariantExpr):
            return replace(node, resolved_type=constructor_type(node))
        return node

    return rewrite(expr)


@dataclass
class _ExpansionNameAllocator:
    """Per-normalization allocator for compiler-owned lexical names."""

    ordinal: int = 0
    reserved_names: set[str] = field(default_factory=set)
    formal_names: set[str] = field(default_factory=set)  # the parameters of every expanded call, renamed
    # `_binder_key` of each parameter binder of a procedure whose body is being expanded -> its fresh name, or
    # `_SECOND_PUSH` when two specializations of one base are live in one chain.
    renamed_binders: dict[tuple[str | None, object], object] = field(default_factory=dict)

    @contextmanager
    def parameters_renamed(self, binders: Mapping[str, object], fresh_names: Mapping[str, str]) -> Iterator[None]:
        """While an expanded body is rewritten, map each parameter's binder (`binders`) to its fresh name."""
        saved = self.renamed_binders
        self.renamed_binders = dict(saved)
        for param, fresh in fresh_names.items():
            if binders.get(param) is not None:
                key = _binder_key(binders[param])
                self.renamed_binders[key] = _SECOND_PUSH if key in saved else fresh
        try:
            yield
        finally:
            self.renamed_binders = saved

    def reserve_expr(self, expr: ExprNode) -> None:
        self.reserved_names.update(
            node.name for node in walk_expr(expr) if isinstance(node, NameExpr)
        )

    def fresh(self, *, role: str, source_expr: ExprNode) -> str:
        self.ordinal += 1
        basis = (
            f"{role}:{source_expr.form_path}:{source_expr.span.start.offset}:{self.ordinal}"
        )
        digest = sha1(basis.encode("utf-8")).hexdigest()[:12]
        candidate = f"__pure_{role}_{digest}"
        suffix = 0
        while candidate in self.reserved_names:
            suffix += 1
            candidate = f"__pure_{role}_{digest}_{suffix}"
        self.reserved_names.add(candidate)
        return candidate


def _reads_renamed_formal(value: ExprNode, formal_names: set[str]) -> bool:
    """A value that is a parameter of an expanded procedure, renamed by the expansion: its fresh name, which nothing
    can bind again, reads the parameter, and the binder it was typed with binds nothing where the procedure is
    expanded."""
    return isinstance(value, NameExpr) and value.name in formal_names


def _reads_its_binder(name: NameExpr, visible_bindings: Mapping[str, object], formal_names: set[str]) -> bool:
    """A captured name, where a procedure is expanded, still reads the binder it was typed with (`capture_origin`):
    that binder is visible under the name, or the name is a parameter the expansion renamed."""
    return visible_bindings.get(name.name) == name.capture_origin[0] or _reads_renamed_formal(name, formal_names)


def _static_capture_row(argument, is_capture: bool, formal_names: set[str], frame_binders: set[object],
                        procedures: Mapping[str, object] | None) -> tuple[object, TypeRef] | None:
    """The binder (and type) an expanded `let-proc` local's capture is read from, or None when its bound value is
    read instead: not a capture, no binder, a parameter the expansion renamed, whose binder binds nothing
    where the procedure is expanded, or a literal whose binder is not bound in the body being expanded (a `let*`
    name bound to a literal, the local passed to a procedure that expands it in its own body: no capture slot
    carries it). `frame_binders` holds every binder bound in that body so far, hidden ones included; `procedures`
    is every procedure of the program, or None in an imported module, where the literal is not read."""
    if (argument is None or argument.source_binding_identity is None or not is_capture
            or _reads_renamed_formal(argument.value_expr, formal_names)
            or _reference_bound_in_this_workflow(argument, frame_binders)):
        return None
    binder = argument.source_binding_identity
    if (procedures is not None and isinstance(argument.value_expr, LiteralExpr) and binder not in frame_binders
            and not any(map(_binds_an_argument_read, procedures.values()))):
        return None
    return binder, argument.type_ref


def _reference_bound_in_this_workflow(argument, frame_binders: set[object]) -> bool:
    """A local's capture of a reference (a `ProcRef`, bound at compile time: no runtime binder holds it) bound by a
    `let*` of the workflow whose body is being expanded: the reference's own `bind-proc` form is read there instead.
    Only a workflow's binder is taken: a procedure's identity names no module, so a binder of a callee lowered on its
    own could equal the creator's (a procedure of the same name in another module); a local's reference never
    reaches the body of a workflow other than the one that bound it."""
    binder = argument.source_binding_identity
    return (isinstance(argument.type_ref, ProcRefTypeRef) and binder in frame_binders
            and binder.path[1:2] == ("defworkflow",))


def _constructs_an_imported_type(value: ExprNode) -> bool:
    """`value` constructs a record or variant of a type it names through a module alias (`L.Bx`). Such a value is
    copied as before, not kept: a copy into the alias's own module is refused `type_unknown`, and a kept call whose
    reference reaches the callee through a copied procedure stops in the closed build
    (`Builder._prepare_reference_capture`)."""
    return any("." in name for name in _type_text_names(value))


def _written_by_a_macro(bound_args) -> bool:
    """A macro wrote the `bind-proc` of these bound arguments. Its expansions share one specialization, keyed by the
    template's position, so one expansion's bound value may name the binders of another (another procedure's
    parameter, or a binder the macro introduced: `bind-proc-macro-computed-names`), which no binder identity tells
    apart; such a reference is copied as before, not kept."""
    return any(isinstance(frame, ExpansionFrame) for argument in bound_args
               for frame in getattr(argument, "keyword_expansion_stack", ()))


def _binder_identities(expr: ExprNode) -> set[object]:
    """The identity of every binder written in `expr`: `let*` names, map items, loop states, `match` arms."""
    binders = set()
    for node in walk_expr(expr):
        binders.add(getattr(node, "binding_identity", None))
        binders.update(getattr(node, "binding_identities", ()))
        binders.update(arm.binding_identity for arm in getattr(node, "arms", ()) if isinstance(arm, MatchArm))
    binders.discard(None)
    return binders


def _supplied_binders(references) -> set[object]:
    """Every binder a bound argument of `references` (or of a reference bound in one, at any depth) names: the
    binders the closed build may seed from the procedure's capture slots (`Builder._command_capture_source_bindings`),
    a superset of them."""
    binders, pending, seen = set(), list(references), set()
    while pending:
        reference = pending.pop()
        if id(reference) in seen:
            continue
        seen.add(id(reference))
        for argument in getattr(reference, "bound_args", None) or getattr(reference, "bindings", None) or ():
            binders.add(argument.source_binding_identity)
            pending.extend(node for node in walk_expr(argument.value_expr) if isinstance(node, BindProcExpr))
    binders.discard(None)
    return binders


def _binds_an_argument_read(procedure) -> bool:
    """`procedure` was given a `bind-proc` written as an argument whose bound value reads a name that the procedure
    binds (a parameter, or a binder in its body): it may read its own binding instead (the
    `bound-argument-consumer-parameter` defect, a wrong value). A program that has one keeps the binder read of a
    literal capture, and its `compiler_defect`: read as the literal, it would build with that wrong value."""
    # ponytail: asked of every procedure of the program (the entry module's compile sees all modules; an imported
    # module's does not, so there the literal is never read), not only the one the local is passed to; it also
    # keeps the crash where the argument goes to a pure procedure or is nested. Precise when the
    # bound-argument-consumer-parameter defect is fixed.
    references = (getattr(procedure.specialization, "proc_ref_bindings", None) or {}).values()
    read = {name for reference in references for argument in getattr(reference, "bound_args", ())
            if argument.source_binding_identity is None for name in free_expr_names(argument.value_expr)}
    if not read:
        return False
    bound = {name for name, _ in procedure.signature.params}
    for node in walk_expr(procedure.typed_body.expr):
        if isinstance(node, LetStarExpr):
            bound.update(name for name, _ in node.bindings)
        elif isinstance(node, MatchExpr):
            bound.update(arm.binding_name for arm in node.arms)
        bound.update(filter(None, (getattr(node, "binding_name", None), getattr(node, "binder_name", None))))
    return bool(read & bound)


def _refuse_bound_parameter_passed_on(references, formal_names: set[str], *,
                                      live: Mapping[tuple[str | None, object], object] | None = None) -> None:
    """D5 of the staged-authoring plan. When a `bind-proc` argument of `references` reads a parameter of a pure
    procedure expanded where it is called, which the expansion renamed, refuse by name, whether or not a
    specialization row matches (keyed by the argument's binder, one does): the binder recorded for the argument is
    the parameter's, which binds nothing where the procedure is expanded.

    With `live` (the expansion's map of renamed binders, at a call it may expand), an argument is admitted when the
    binder of every renamed parameter it reads has an entry there: the expanded callee reads it through the map
    (`_read_renamed_argument`). Without `live` (a call the expansion keeps) every such argument is refused."""

    arguments = (argument for reference in references for argument in getattr(reference, "bound_args", ()))
    for argument in arguments:
        binders = list(_renamed_reads(argument.source_binding_identity, argument.value_expr, formal_names))
        if binders and (live is None or any(binder is None or _binder_key(binder) not in live for binder in binders)):
            _refuse_bound_parameter(argument)


def _refuse_bound_parameter(argument) -> None:
    raise LispFrontendCompileError((LispFrontendDiagnostic(
        code="proc_ref_binding_parameter_unsupported",
        message=(f"`bind-proc` binds `:{argument.name}` to a value that reads a parameter of the procedure "
                 "it is written in, and the reference is passed to a `ProcRef` parameter; that is not "
                 "supported yet. Bind the reference where the procedure is called and pass it in as a "
                 "`ProcRef` parameter"),
        span=argument.keyword_span, form_path=argument.keyword_form_path,
        expansion_stack=argument.keyword_expansion_stack),))


def _renamed_reads(binder, value: ExprNode, formal_names: set[str]) -> Iterator[object | None]:
    """The binder each renamed-parameter read in a bound value was typed with: the bound argument's own (`binder`),
    else the name's origin. A `bind-proc` value with no binder of its own (a local's captures) reads through its
    bindings' binders."""
    if binder is None and isinstance(value, BindProcExpr):
        for binding in value.bindings:
            yield from _renamed_reads(binding.source_binding_identity, binding.value_expr, formal_names)
        return
    for node in walk_expr(value):
        if _reads_renamed_formal(node, formal_names):
            yield binder if binder is not None else (node.capture_origin[0] if node.capture_origin else None)


def _lowered_on_its_own(procedure) -> bool:
    """No call expands `procedure` (it is not inline, or it has an effect): its own body is the copy lowered."""
    summary = getattr(procedure, "transitive_effect_summary", None)
    return (getattr(getattr(procedure, "resolved_lowering_mode", None), "value", None) != "inline"
            or summary is None or bool(summary.direct_effects or summary.transitive_effects))


def kept_where_called(procedure) -> bool:
    """No call copies `procedure`'s body into its caller, so that body is the one lowered: it has an effect or is not
    inline (`_lowered_on_its_own`), or its body cannot be copied (an expression the copy does not support, or a
    `workflow-ref` literal), as the expansion of a call finds. A body that a call may copy answers False."""
    body = procedure.typed_body.expr
    if _lowered_on_its_own(procedure) or any(isinstance(node, WorkflowRefLiteralExpr) for node in walk_expr(body)):
        return True
    try:
        _clone_function_expr(body, span=body.span, form_path=body.form_path, expansion_stack=())
    except TypeError:
        return True
    return False


_SECOND_PUSH = object()  # a parameter binder pushed again while live: two specializations of one base nested


def _module_of(procedure) -> str | None:
    """The source file defining a typed procedure (a `let-proc` local's: its creator's), None for no procedure."""
    definition = getattr(procedure, "definition", None)
    return definition.span.start.path if definition is not None else None


def _binders_readable_in(renamed_binders: Mapping, typed_procedures_by_name: Mapping[str, object]) -> Mapping:
    """The entries of the map of renamed binders a passed reference may be read through. Not one whose binder's
    definition is in a module while some other module writes a `let-proc` local: a procedure whose local captures its
    own parameter does not build where another module expands it (that crash needs no reference), whichever
    procedure the reference reaches, and `main`'s refusal of the reference kept such programs from reaching it.
    ponytail: a whole-program test of where locals are written, not of what the expansion reaches."""
    local_modules = {_module_of(local) for name, local in typed_procedures_by_name.items()
                     if name.startswith("%let-proc.")}

    def readable(owner: str | None) -> bool:
        return not local_modules - {_module_of(typed_procedures_by_name.get(owner))}
    return {key: entry for key, entry in renamed_binders.items() if readable(key[0])}


def _binder_key(identity) -> tuple[str | None, object]:
    """The key of a parameter binder in `_ExpansionNameAllocator.renamed_binders`: the base definition owning it and
    its identity (an identity names no module). A `let-proc` local's owned `param` binder (its creator's typecheck)
    keys as its `root` twin, the binder the local's specialization makes for the same parameter."""
    if identity.kind == "param" and identity.owner is not None:
        identity = replace(identity, kind="root", ordinal=0)
    return identity.owner, identity


def _same_binder(left, right) -> bool:
    """`left` and `right` name one binder: equal identities of one owning definition."""
    return left == right and getattr(left, "owner", None) == getattr(right, "owner", None)


def _read_renamed_argument(argument, allocator: _ExpansionNameAllocator, visible_bindings: Mapping[str, object]):
    """A bound argument that reads a parameter of a procedure being expanded where that parameter cannot be read
    today (the name is not a renamed formal and its binder, owner included, is not visible under it) reads the
    parameter's fresh name; a parameter pushed twice is refused; any other argument is returned unchanged (the
    same object). A bare name is read through the argument's binder, a computed value through each free name's
    `capture_origin`, a field's base included; a name written in a `bind-proc` argument (`_read_argument_name`)
    through the binder the typecheck stamped on it."""

    def fresh_name(binder) -> str | None:
        fresh = allocator.renamed_binders.get(_binder_key(binder))
        if fresh is _SECOND_PUSH:
            _refuse_bound_parameter(argument)
        return fresh

    def readable(name: str, binder) -> bool:
        return name in allocator.formal_names or _same_binder(visible_bindings.get(name), binder)

    value, binder = argument.value_expr, argument.source_binding_identity
    if binder is not None:
        fresh = fresh_name(binder) if isinstance(value, NameExpr) and not readable(value.name, binder) else None
        return argument if fresh is None else replace(argument, value_expr=replace(value, name=fresh))
    if isinstance(value, NameExpr) and value.capture_origin is not None:
        origin = value.capture_origin[0]
        if readable(value.name, origin):
            return argument
        return _read_argument_name(argument, fresh_name(origin), visible_bindings)

    def on_name(node: NameExpr) -> ExprNode:
        if node.capture_origin is None or readable(node.name, node.capture_origin[0]):
            return node
        fresh = fresh_name(node.capture_origin[0])
        return node if fresh is None else replace(node, name=fresh)

    rewritten = map_expr(value, on_name)
    return argument if rewritten is value else replace(argument, value_expr=rewritten)


def _read_argument_name(argument, fresh: str | None, visible_bindings: Mapping[str, object]):
    """A bare name written in a `bind-proc` argument, which `procedure_refs.with_bound_value_origins` stamped with
    the parameter binder it reads (no `source_binding_identity`), where that binder is not readable: through the map
    when its procedure is being expanded; else by name where a binder of that name is visible, as on `main` (which
    typed the name where the reference is called); else unchanged. A copy that reads it unchanged is not lowered:
    a call the expansion keeps refuses such a name (`_refuse_argument_name_unknown_in_kept_callee`)."""
    value = argument.value_expr
    if fresh is not None:
        return replace(argument, value_expr=replace(value, name=fresh))
    if visible_bindings.get(value.name) is not None:
        # By name, the binder read is the one visible where the consumer is expanded, which is by construction not
        # the stamped binder (that one is not visible): a consumer binding the name again reads its own binder, as
        # on `main` (rows W.arg.*).
        return replace(argument, value_expr=replace(value, capture_origin=None))
    return argument


def _argument_position_names(reference, *, procedure_catalog, proc_ref_env) -> Iterator[tuple[object, object]]:
    """Each binding of a bare name in a `bind-proc` written as an argument in `reference` (nested references
    included), with the reference that binds it: the names `procedure_refs.with_bound_value_origins` stamped with a
    parameter binder, which carry an origin and no `source_binding_identity`."""
    from .procedure_refs import resolve_proc_ref_value

    for argument in getattr(reference, "bound_args", ()):
        value = argument.value_expr
        if argument.source_identity.startswith("proc-ref:") and procedure_catalog is not None:
            nested = resolve_proc_ref_value(value, procedure_catalog=procedure_catalog, proc_ref_env=proc_ref_env)
            yield from _argument_position_names(nested, procedure_catalog=procedure_catalog, proc_ref_env=proc_ref_env)
        elif (isinstance(value, NameExpr) and value.capture_origin is not None
              and argument.source_binding_identity is None):
            yield argument, reference


def _refuse_argument_name_unknown_in_kept_callee(references: Mapping[str, object], callee, *, procedure_catalog,
                                                 proc_ref_env, typed_procedures_by_name) -> None:
    """A name bound by a `bind-proc` written as an argument and passed to a call the expansion keeps, whose callee
    calls the reference and expands its target (a pure inline procedure): the callee is lowered on its own, where
    the name's parameter binder binds nothing and the map of renamed binders is not live. A name the callee binds
    is read there by name, as on `main` (`_read_argument_name`); any other is refused with the code `main`'s
    typecheck gave it, which typed the target's bound value inside the callee (`_refuse_unread_argument_name`)."""
    # ponytail: "the callee binds it" is read as "names a parameter of the callee", and "calls the reference" as
    # "names the parameter in its body"; a name bound only inside the callee's body is refused here, where `main`
    # read that inner binder.
    body = getattr(getattr(callee, "typed_body", None), "expr", None)
    params = {name for name, _type_ref in getattr(getattr(callee, "signature", None), "params", ())}
    used = ({getattr(node, "name", None) or getattr(node, "callee_name", None) for node in walk_expr(body)}
            if body is not None else set())
    for param, reference in references.items():
        if param not in used:
            continue
        for argument, owner in _argument_position_names(reference, procedure_catalog=procedure_catalog,
                                                        proc_ref_env=proc_ref_env):
            name = argument.value_expr
            target = typed_procedures_by_name.get(getattr(owner, "call_target_name", None))
            if name.name not in params and target is not None and not _lowered_on_its_own(target):
                _refuse_unread_argument_name(argument, typed_procedures_by_name)


def _refuse_unread_argument_name(argument, typed_procedures_by_name: Mapping[str, object]) -> None:
    """`main`'s refusal of a bound name its typecheck could not read: a parameter of a procedure (or `let-proc`
    local) the expansion expands is the bound-parameter refusal, any other binder an unknown name."""
    name = argument.value_expr
    binder_owner = typed_procedures_by_name.get(name.capture_origin[0].owner)
    if binder_owner is not None and not _lowered_on_its_own(binder_owner):
        _refuse_bound_parameter(argument)
    raise LispFrontendCompileError((LispFrontendDiagnostic(
        code="name_unknown", message=f"unknown name `{name.name}`", span=name.span,
        form_path=name.form_path, expansion_stack=name.expansion_stack),))


def _reads_renamed_formal_field(value: ExprNode, formal_names: set[str]) -> bool:
    """A value that reads a field of a parameter the expansion renamed (`walk_expr` does not enter a field's base)."""
    return any(isinstance(node, FieldAccessExpr) and _reads_renamed_formal(node.base, formal_names)
               for node in walk_expr(value))


def _refuse_moved_bound_value(references, *, proc_ref_env, procedure_catalog,
                              top_level: Callable[[object], bool]) -> None:
    """Finding T9.5. A `bind-proc` keeps the key it was typechecked with (`BindProcBinding.source_key`), so the
    expansion finds the specialization of a computed bound value it copied and renamed, whose key by spelling
    moved. That serves a reference the expansion reads itself. One that reaches a call the expansion keeps, or is
    bound inside another reference (a `let-proc` local's capture), goes to the closed build, which cannot supply
    such a value there (the same programs written in a workflow crash in `CommandScopeContext.bind`); before the
    frozen key the moved key refused them here, and they stay refused, with the same code and message.
    A bound argument of `references` itself is refused only where `top_level` holds for it; one inside a reference
    they bind is always refused."""

    from .procedure_refs import bound_value_key, resolve_proc_ref_value

    for reference in references:
        for argument in getattr(reference, "bound_args", ()):
            if argument.source_identity.startswith("proc-ref:"):
                nested = (resolve_proc_ref_value(argument.value_expr, procedure_catalog=procedure_catalog,
                                                 proc_ref_env=proc_ref_env) if procedure_catalog is not None else None)
                _refuse_moved_bound_value((nested,), proc_ref_env=proc_ref_env, procedure_catalog=procedure_catalog,
                                          top_level=lambda _argument: True)
            elif top_level(argument) and argument.source_identity != bound_value_key(
                    argument.value_expr, argument.source_binding_identity):
                raise LispFrontendCompileError((LispFrontendDiagnostic(
                    code="procedure_lowering_unresolved",
                    message="compiler-owned procedure specialization row is missing or ambiguous during pure-call "
                            "normalization",
                    span=argument.keyword_span, form_path=argument.keyword_form_path,
                    expansion_stack=argument.keyword_expansion_stack),))


@dataclass(frozen=True)
class _OrderedCallBindings:
    bindings: tuple[tuple[str, ExprNode], ...]
    formal_names: Mapping[str, str]


def _ordered_call_bindings(
    *,
    params: tuple[tuple[str, TypeRef], ...],
    args: tuple[ExprNode, ...],
    source_expr: ExprNode,
    role: str,
    allocator: _ExpansionNameAllocator,
) -> _OrderedCallBindings:
    """Evaluate caller arguments before binding formal names."""

    allocator.reserve_expr(source_expr)
    for arg in args:
        allocator.reserve_expr(arg)
    temp_names = tuple(
        allocator.fresh(role=f"{role}_arg", source_expr=source_expr)
        for _ in args
    )
    formal_names = {
        param_name: allocator.fresh(role=f"{role}_param", source_expr=source_expr)
        for param_name, _ in params
    }
    allocator.formal_names.update(formal_names.values())
    temporary_bindings = tuple(zip(temp_names, args, strict=True))
    formal_bindings = tuple(
        (
            formal_names[param_name],
            NameExpr(
                name=temp_name,
                span=source_expr.span,
                form_path=source_expr.form_path,
                expansion_stack=source_expr.expansion_stack,
            ),
        )
        for (param_name, _), temp_name in zip(params, temp_names, strict=True)
    )
    return _OrderedCallBindings(
        bindings=(*temporary_bindings, *formal_bindings),
        formal_names=formal_names,
    )


def _rename_free_names(expr: ExprNode, names: Mapping[str, str]) -> ExprNode:
    """Alpha-rename expanded formal references without crossing local binders."""

    rewritten = map_expr(
        expr,
        lambda name: replace(name, name=names.get(name.name, name.name)),
    )
    assert isinstance(rewritten, ExprNode)
    return rewritten


def _inlined_call_site(expr: ProcedureCallExpr, span: SourceSpan,
    expansion_stack: ExpansionStack) -> tuple[SourceSpan, ExpansionStack]:
    """A call inlined from a procedure body keeps its own span and stack, so two calls of that body stay two
    sites; a call cloned by any other expansion takes the expansion's span and stack."""
    if expansion_stack and isinstance(expansion_stack[-1], ProcedureExpansionFrame):
        return expr.span, expansion_stack + expr.expansion_stack
    return span, expansion_stack


def _clone_origin(expr: ExprNode, stack: ExpansionStack) -> ExpansionStack:
    if not stack or not isinstance(stack[-1], (HelperExpansionFrame, ProcedureExpansionFrame)):
        return stack
    previous = next((frame.edit_origin for frame in reversed(expr.expansion_stack)
                     if isinstance(frame, (HelperExpansionFrame, ProcedureExpansionFrame))
                     and frame.edit_origin is not None), None)
    origin = previous or (expr.span, expr.form_path, type(expr).__name__)
    calls = tuple(call for frame in expr.expansion_stack for call in getattr(frame, "edit_calls", ()))
    return (*stack[:-1], replace(stack[-1], edit_origin=origin, edit_calls=calls))


def _clone_function_expr(
    expr: ExprNode,
    *,
    span: SourceSpan,
    form_path: tuple[str, ...],
    expansion_stack: ExpansionStack,
) -> ExprNode:
    expansion_stack = _clone_origin(expr, expansion_stack)
    if isinstance(expr, NameExpr):
        return replace(expr, span=span, form_path=form_path, expansion_stack=expansion_stack,
                       authored_span=expr.authored_span or expr.span)
    if isinstance(expr, LiteralExpr | EnumMemberExpr | ProcRefLiteralExpr):
        return replace(expr, span=span, form_path=form_path, expansion_stack=expansion_stack)
    if isinstance(expr, FieldAccessExpr):
        return replace(
            expr,
            base=_clone_function_expr(
                expr.base,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, RecordExpr):
        return replace(
            expr,
            fields=tuple(
                (
                    field_name,
                    _clone_function_expr(
                        field_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for field_name, field_expr in expr.fields
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, PureOpExpr):
        return replace(
            expr,
            args=tuple(
                _clone_function_expr(
                    arg,
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                )
                for arg in expr.args
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, ListExpr):
        return replace(
            expr,
            items=tuple(
                _clone_function_expr(
                    item,
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                )
                for item in expr.items
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, (ListMapExpr, ListMapEffectExpr)):
        workspace_fields = {}
        if isinstance(expr, ListMapEffectExpr) and expr.workspace_expr is not None:
            workspace_fields["workspace_expr"] = _clone_function_expr(
                expr.workspace_expr, span=span, form_path=form_path,
                expansion_stack=expansion_stack,
            )
        return replace(
            expr,
            **workspace_fields,
            source_expr=_clone_function_expr(
                expr.source_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            body_expr=_clone_function_expr(
                expr.body_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, CompilerListNonemptyHeadExpr):
        return replace(
            expr,
            source_expr=_clone_function_expr(
                expr.source_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, PathJoinUnderExpr):
        return replace(
            expr,
            child_expr=_clone_function_expr(
                expr.child_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, RecordUpdateExpr):
        return replace(
            expr,
            base_expr=_clone_function_expr(
                expr.base_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            overrides=tuple(
                (
                    field_name,
                    _clone_function_expr(
                        field_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for field_name, field_expr in expr.overrides
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, LoopStateSeedExpr):
        return replace(
            expr,
            fields=tuple(
                LoopStateField(
                    name=field.name,
                    type_name=field.type_name,
                    value_expr=_clone_function_expr(
                        field.value_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                    resolved_type_ref=field.resolved_type_ref,
                )
                for field in expr.fields
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, LoopStateUpdateExpr):
        return replace(
            expr,
            base_expr=_clone_function_expr(
                expr.base_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            overrides=tuple(
                (
                    field_name,
                    _clone_function_expr(
                        field_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for field_name, field_expr in expr.overrides
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, UnionVariantExpr):
        return replace(
            expr,
            fields=tuple(
                (
                    field_name,
                    _clone_function_expr(
                        field_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for field_name, field_expr in expr.fields
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, LetStarExpr):
        return replace(
            expr,
            bindings=tuple(
                (
                    name,
                    _clone_function_expr(
                        binding_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for name, binding_expr in expr.bindings
            ),
            body=_clone_function_expr(
                expr.body,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            condition_normalization_input=(
                _clone_function_expr(
                    expr.condition_normalization_input,
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                )
                if expr.condition_normalization_input is not None
                else None
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, IfExpr):
        return replace(
            expr,
            condition_expr=_clone_function_expr(
                expr.condition_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            then_expr=_clone_function_expr(
                expr.then_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            else_expr=_clone_function_expr(
                expr.else_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, MatchExpr):
        return replace(
            expr,
            subject=_clone_function_expr(
                expr.subject,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            arms=tuple(
                MatchArm(
                    variant_name=arm.variant_name,
                    binding_name=arm.binding_name,
                    body=_clone_function_expr(
                        arm.body,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                    binding_label=arm.binding_label,
                    binding_identity=arm.binding_identity,
                )
                for arm in expr.arms
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, FunctionCallExpr):
        return replace(
            expr,
            args=tuple(
                _clone_function_expr(
                    arg,
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                )
                for arg in expr.args
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if isinstance(expr, ProcedureCallExpr):
        call_span, call_stack = _inlined_call_site(expr, span, expansion_stack)
        return replace(
            expr,
            args=tuple(
                _clone_function_expr(
                    arg,
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                )
                for arg in expr.args
            ),
            span=call_span,
            form_path=form_path,
            expansion_stack=call_stack,
        )
    if isinstance(expr, BindProcExpr):
        return replace(
            expr,
            base_expr=_clone_function_expr(
                expr.base_expr,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
            bindings=tuple(
                replace(
                    binding,
                    value_expr=_clone_function_expr(
                        binding.value_expr,
                        span=span,
                        form_path=form_path,
                        expansion_stack=expansion_stack,
                    ),
                )
                for binding in expr.bindings
            ),
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    raise TypeError(f"unsupported pure helper expression clone: {type(expr)!r}")


def _substitute_expanded_loop_state_type_facts(
    expr: ExprNode,
    type_bindings: Mapping[str, TypeRef],
) -> ExprNode:
    """Substitute retained loop-state field types in one selected specialization."""

    if not type_bindings:
        return expr

    rewritten_by_id: dict[int, ExprNode] = {}

    def rewrite(node: ExprNode) -> ExprNode:
        known = rewritten_by_id.get(id(node))
        if known is not None:
            return known
        children = iter_child_exprs(node)
        replacements = {id(child): rewrite(child) for child in children}
        rewritten = (
            _rebuild_with_replacements(node, replacements)
            if any(replacements[id(child)] is not child for child in children)
            else node
        )
        if isinstance(rewritten, ListExpr):
            rewritten = replace(rewritten,
                element_type_ref=(substitute_type_params(rewritten.element_type_ref, dict(type_bindings))
                    if rewritten.element_type_ref is not None else None),
                item_type_refs=tuple(substitute_type_params(ref, dict(type_bindings)) for ref in rewritten.item_type_refs))
        if isinstance(rewritten, LoopStateSeedExpr):
            fields = []
            changed = False
            for field in rewritten.fields:
                if field.resolved_type_ref is None:
                    fields.append(field)
                    continue
                resolved_type = substitute_type_params(
                    field.resolved_type_ref,
                    dict(type_bindings),
                )
                if resolved_type is field.resolved_type_ref:
                    fields.append(field)
                    continue
                fields.append(replace(field, resolved_type_ref=resolved_type))
                changed = True
            if changed:
                rewritten = replace(rewritten, fields=tuple(fields))
        rewritten_by_id[id(node)] = rewritten
        return rewritten

    return rewrite(expr)


def _function_dependencies(expr: ExprNode) -> set[str]:
    return {
        node.callee_name
        for node in walk_expr(expr)
        if isinstance(node, FunctionCallExpr)
    }


def _validate_pure_function_expr(
    expr: ExprNode,
    *,
    function_def: FunctionDef,
) -> None:
    from .typecheck_context import raise_run_ref_placement_invalid

    for candidate in walk_expr(expr):
        if isinstance(candidate, RunRefExpr):
            raise_run_ref_placement_invalid(
                candidate,
                reason="is not permitted in a pure function",
            )
    violation = _find_purity_violation(
        expr,
        allow_procedure_calls=True,
    )
    if violation is None:
        return
    raise LispFrontendCompileError(
        (
            LispFrontendDiagnostic(
                code="pure_function_has_effect",
                message=(
                    f"function `{function_def.name}` may not use effectful form `{violation}` "
                    "inside a pure helper body"
                ),
                span=function_def.body.span,
                form_path=function_def.body.form_path,
                expansion_stack=function_def.body.expansion_stack,
            ),
        )
    )


def _find_purity_violation(
    expr: ExprNode,
    *,
    allow_procedure_calls: bool = False,
) -> str | None:
    if isinstance(expr, CallExpr):
        return "call"
    if isinstance(expr, ProcedureCallExpr):
        if not allow_procedure_calls:
            return "defproc"
        for arg in expr.args:
            violation = _find_purity_violation(
                arg,
                allow_procedure_calls=allow_procedure_calls,
            )
            if violation is not None:
                return violation
        return None
    if isinstance(expr, BindProcExpr):
        if not allow_procedure_calls:
            return "bind-proc"
        violation = _find_purity_violation(
            expr.base_expr,
            allow_procedure_calls=allow_procedure_calls,
        )
        if violation is not None:
            return violation
        for binding in expr.bindings:
            violation = _find_purity_violation(
                binding.value_expr,
                allow_procedure_calls=allow_procedure_calls,
            )
            if violation is not None:
                return violation
        return None
    if isinstance(expr, (ProviderResultExpr, WhenReadyExpr)):
        return "when-ready" if isinstance(expr, WhenReadyExpr) else "provider-result"
    if isinstance(expr, AgentExpr):
        return "agent"
    if isinstance(expr, CommandResultExpr):
        return "command-result"
    if isinstance(expr, WithPhaseExpr):
        return "with-phase"
    if isinstance(expr, PhaseTargetExpr):
        return "phase-target"
    if isinstance(expr, WithLiveProvidersExpr):
        return "with-live-providers"
    if isinstance(expr, WithLiveProviderPeersExpr):
        return "with-live-provider-peers"
    if isinstance(expr, LoopRecurExpr):
        return "loop/recur"
    if isinstance(expr, ListMapEffectExpr):
        return "list/map-effect"
    if isinstance(
        expr,
        FieldAccessExpr | NameExpr | LiteralExpr | EnumMemberExpr | ProcRefLiteralExpr,
    ):
        return None
    if isinstance(expr, RecordExpr):
        for _, field_expr in expr.fields:
            violation = _find_purity_violation(field_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, PureOpExpr):
        for arg in expr.args:
            violation = _find_purity_violation(arg, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, ListExpr):
        for item in expr.items:
            violation = _find_purity_violation(item, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, ListMapExpr):
        violation = _find_purity_violation(expr.source_expr, allow_procedure_calls=allow_procedure_calls)
        if violation is not None:
            return violation
        return _find_purity_violation(expr.body_expr, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, CompilerListNonemptyHeadExpr):
        return _find_purity_violation(expr.source_expr, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, PathJoinUnderExpr):
        return _find_purity_violation(expr.child_expr, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, RecordUpdateExpr):
        violation = _find_purity_violation(expr.base_expr, allow_procedure_calls=allow_procedure_calls)
        if violation is not None:
            return violation
        for _, field_expr in expr.overrides:
            violation = _find_purity_violation(field_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, LoopStateSeedExpr):
        for field in expr.fields:
            violation = _find_purity_violation(field.value_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, LoopStateUpdateExpr):
        violation = _find_purity_violation(expr.base_expr, allow_procedure_calls=allow_procedure_calls)
        if violation is not None:
            return violation
        for _, field_expr in expr.overrides:
            violation = _find_purity_violation(field_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, UnionVariantExpr):
        for _, field_expr in expr.fields:
            violation = _find_purity_violation(field_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, LetStarExpr):
        for _, binding_expr in expr.bindings:
            violation = _find_purity_violation(binding_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return _find_purity_violation(expr.body, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, IfExpr):
        for nested in (expr.condition_expr, expr.then_expr, expr.else_expr):
            violation = _find_purity_violation(nested, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, CondExpr):
        for clause in expr.clauses:
            if clause.condition_expr is not None:
                violation = _find_purity_violation(clause.condition_expr, allow_procedure_calls=allow_procedure_calls)
                if violation is not None:
                    return violation
            violation = _find_purity_violation(clause.result_expr, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, MatchExpr):
        violation = _find_purity_violation(expr.subject, allow_procedure_calls=allow_procedure_calls)
        if violation is not None:
            return violation
        for arm in expr.arms:
            violation = _find_purity_violation(arm.body, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, FunctionCallExpr):
        for arg in expr.args:
            violation = _find_purity_violation(arg, allow_procedure_calls=allow_procedure_calls)
            if violation is not None:
                return violation
        return None
    if isinstance(expr, ContinueExpr):
        return _find_purity_violation(expr.state_expr, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, DoneExpr):
        violation = _find_purity_violation(expr.result_expr, allow_procedure_calls=allow_procedure_calls)
        if violation is not None or expr.terminal_state_expr is None:
            return violation
        return _find_purity_violation(expr.terminal_state_expr, allow_procedure_calls=allow_procedure_calls)
    if isinstance(expr, PromptApplicationExpr):  # a prompt value is pure; typecheck refuses it outside `:prompt`
        return _first_fill_violation(expr, allow_procedure_calls=allow_procedure_calls)
    return f"unsupported expression container {type(expr).__name__}"


def _first_fill_violation(application: PromptApplicationExpr, *, allow_procedure_calls: bool) -> str | None:
    violations = (_find_purity_violation(fill.value_expr, allow_procedure_calls=allow_procedure_calls)
                  for fill in application.fills)
    return next((violation for violation in violations if violation is not None), None)


def _elaborate_function_definition(form: SyntaxNode) -> FunctionDef:
    datum = syntax_node_datum(form)
    if not isinstance(datum, SyntaxList) or len(datum.items) != 6:
        _raise_parse_error(
            "`defun` requires a name, params, return arrow, return type, and one body",
            span=form.span,
            form_path=form.form_path,
            expansion_stack=form.expansion_stack,
        )
    name_node = syntax_identifier(datum.items[1])
    if name_node is None:
        _raise_parse_error(
            "function name must be a symbol",
            span=form.span,
            form_path=form.form_path,
            expansion_stack=form.expansion_stack,
        )
    params_node = datum.items[2]
    if not isinstance(params_node, SyntaxList):
        _raise_parse_error(
            "function params must be a list",
            span=params_node.span,
            form_path=form.form_path,
            expansion_stack=params_node.expansion_stack,
        )
    arrow_node = syntax_identifier(datum.items[3])
    if arrow_node is None or arrow_node.resolved_name != "->":
        _raise_parse_error(
            "function return separator must be `->`",
            span=datum.items[3].span,
            form_path=form.form_path,
            expansion_stack=datum.items[3].expansion_stack,
        )
    return_type_node = datum.items[4]
    return_spec = parse_return_spec(
        return_type_node,
        form_path=form.form_path,
        label="function return type",
    )
    return FunctionDef(
        name=name_node.resolved_name,
        params=_elaborate_params(params_node, form_path=form.form_path),
        return_type_name=return_spec.type_name,
        body=SyntaxNode(
            datum=datum.items[5],
            span=datum.items[5].span,
            module_path=form.module_path,
            form_path=form.form_path,
        ),
        span=datum.span,
        form_path=form.form_path,
        expansion_stack=form.expansion_stack,
        return_spec=return_spec,
    )


def _elaborate_params(
    params_node: SyntaxList,
    *,
    form_path: tuple[str, ...],
) -> tuple[FunctionParam, ...]:
    params: list[FunctionParam] = []
    for raw_param in params_node.items:
        if not isinstance(raw_param, SyntaxList) or len(raw_param.items) != 2:
            _raise_parse_error(
                "function params must be pairs of `(name Type)`",
                span=raw_param.span,
                form_path=form_path,
                expansion_stack=raw_param.expansion_stack,
            )
        name_node = syntax_identifier(raw_param.items[0])
        type_node = syntax_identifier(raw_param.items[1])
        if name_node is None or type_node is None:
            _raise_parse_error(
                "function params must use symbol names and symbol types",
                span=raw_param.span,
                form_path=form_path,
                expansion_stack=raw_param.expansion_stack,
            )
        params.append(
            FunctionParam(
                name=name_node.resolved_name,
                type_name=type_node.resolved_name,
                span=raw_param.span,
                form_path=form_path,
                expansion_stack=raw_param.expansion_stack,
            )
        )
    return tuple(params)


def _raise_parse_error(
    message: str,
    *,
    span: SourceSpan,
    form_path: tuple[str, ...],
    expansion_stack: ExpansionStack = (),
) -> None:
    raise LispFrontendCompileError(
        (
            LispFrontendDiagnostic(
                code="definition_form_unknown",
                message=message,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
        )
    )
