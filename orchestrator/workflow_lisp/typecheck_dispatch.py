"""Type and proof checking for Workflow Lisp expressions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from .compiler_session import CompilerSession, TypecheckSessionState
from .diagnostics import LispFrontendCompileError
from .effects import (
    EMPTY_EFFECT_SUMMARY,
    EffectSummary,
    merge_effect_summaries,
)
from .expressions import (
    BindProcExpr,
    ExposeExpr,
    LeadScopeExpr,
    NamedParallelExpr,
    ObserverExpr,
    CallExpr,
    CommandResultExpr,
    CondExpr,
    ContinueExpr,
    DoneExpr,
    EnumMemberExpr,
    ExprNode,
    FieldAccessExpr,
    FunctionCallExpr,
    IfExpr,
    LetProcExpr,
    LetStarExpr,
    ListExpr,
    LiteralExpr,
    LoopRecurExpr,
    LoopStateField,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    MatchExpr,
    NameExpr,
    PhaseTargetExpr,
    ProcRefLiteralExpr,
    PureOpExpr,
    ProcedureCallExpr,
    ProviderBundlePathExpr,
    AgentExpr,
    ProviderResultExpr,
    RequestInputExpr,
    RecordExpr,
    RecordUpdateExpr,
    RunRefExpr,
    UnionVariantExpr,
    UnionVariantTagExpr,
    WithLiveProviderPeersExpr,
    WithLiveProvidersExpr,
    WithPhaseExpr,
    WorkflowRefLiteralExpr,
)

from .loops import LoopControlTypeRef
from .loop_state import typecheck_loop_state_expr as typecheck_loop_state_expr_owner
from .procedure_refs import (
    ProcRefResolutionContext,
    ResolvedProcRefValue,
    proc_ref_type_from_signature,
    resolve_proc_ref_value,
    resolve_proc_ref_name,
    with_bound_value_keys,
)
from .phase import PhaseScope, build_phase_scope
from .prompt_values import (
    mark_provider_name,
    prebind_called_references,
    refuse_prompt_application,
    refuse_prompt_name,
)
from .prompts import PromptApplicationExpr
from .parametric_constraints import SharedUnionFieldCapability
from .typecheck_calls import (
    typecheck_call_expr as _typecheck_call_expr,
    typecheck_function_call_expr as _typecheck_function_call_expr,
    typecheck_proc_ref_argument as _typecheck_proc_ref_argument,
    typecheck_workflow_ref_argument as _typecheck_workflow_ref_argument,
)
from .typecheck_context import (
    TypecheckContext,
    TypedExpr,
    ValueEnvironment,
    merge_successful_session_outputs,
    raise_error as _raise_error,
    raise_run_ref_placement_invalid,
    refuse_effect_place_in,
    restore_session_state,
    snapshot_session_state,
    _literal_type_name,
    _type_label,
    _type_refs_compatible,
    _typed,
)
from .typecheck_agents import record_agent_origin, typecheck_agent_expr
from .typecheck_drain_phase import typecheck_phase_target_expr
from .typecheck_effects import (
    typecheck_command_result_expr as _typecheck_command_result_expr,
    typecheck_provider_bundle_path_expr as _typecheck_provider_bundle_path_expr,
    typecheck_provider_result_expr as _typecheck_provider_result_expr,
    typecheck_request_input_expr as _typecheck_request_input_expr,
    typecheck_with_live_provider_peers_expr as _typecheck_with_live_provider_peers_expr,
    typecheck_with_live_providers_expr as _typecheck_with_live_providers_expr,
)
from .typecheck_loop_recur import typecheck_loop_recur_expr
from .typecheck_pure_ops import typecheck_pure_expr as _typecheck_pure_expr
from .typecheck_run_ref import typecheck_run_ref_expr
from .typecheck_structural_values import place_effect, typecheck_structural_value_expr
from .typecheck_proofs import (
    BindingIdentity,
    ProofScope,
    _allocate_binding_identity,
    binder_origin,
    typecheck_cond_expr as _typecheck_cond_expr,
    typecheck_field_access_expr as _typecheck_field_access_expr,
    typecheck_if_expr as _typecheck_if_expr,
    typecheck_match_expr as _typecheck_match_expr,
)


from .type_env import (
    DiscriminantTypeRef,
    FrontendTypeEnvironment,
    OptionalTypeRef,
    PathTypeRef,
    PrimitiveTypeRef,
    ProcRefTypeRef,
    RecordTypeRef,
    TypeRef,
    UnionTypeRef,
    unknown_field_notes,
)
from .workflow_refs import resolve_workflow_ref_name, workflow_ref_type_from_signature

def _kept_continue_state(expr: ContinueExpr, typed_state: TypedExpr):
    return replace(expr, state_expr=typed_state.expr)


def _continue_expected_type(expr: ContinueExpr, loop_context) -> TypeRef | None:
    """An empty `(list)` written as the `continue` value takes the loop state's type; every other
    value is typed alone and, when it is not the state's type, is `loop_recur_continue_type_mismatch`."""

    state = expr.state_expr
    if isinstance(state, ListExpr) and not state.items and state.element_type_ref is None:
        return loop_context.state_type_ref
    return None


if TYPE_CHECKING:
    from .functions import FunctionCatalog
    from .procedures import ProcedureCatalog
    from .workflows import CommandBoundaryEnvironment, ExternEnvironment, WorkflowCatalog
def typecheck_expression(
    expr: ExprNode,
    *,
    type_env: FrontendTypeEnvironment,
    value_env: ValueEnvironment,
    binding_env: Mapping[str, BindingIdentity] | None = None,
    proof_scope: ProofScope | None = None,
    workflow_catalog: "WorkflowCatalog | None" = None,
    procedure_catalog: "ProcedureCatalog | None" = None,
    function_catalog: "FunctionCatalog | None" = None,
    extern_environment: "ExternEnvironment | None" = None,
    command_boundary_environment: "CommandBoundaryEnvironment | None" = None,
    active_phase_scope: PhaseScope | None = None,
    procedure_effects_by_name: Mapping[str, EffectSummary] | None = None,
    workflow_effects_by_name: Mapping[str, EffectSummary] | None = None,
    proc_ref_resolution_context: ProcRefResolutionContext | None = None,
    proc_ref_value_env: Mapping[str, ResolvedProcRefValue] | None = None,
    prompt_catalog: object | None = None,
    shared_union_field_capabilities: tuple[SharedUnionFieldCapability, ...] = (),
    expected_type: TypeRef | None = None,
    compiler_session: CompilerSession | None = None,
    session_artifact_allowed: bool = False,
    allow_provisional_procedure_calls: bool = False,
    binding_owner: str | None = None,
) -> TypedExpr:
    """Typecheck one supported Workflow Lisp expression. `binding_owner` is set on the root binders it makes (the
    base definition's name, `BindingIdentity.owner`)."""

    active_proof = proof_scope or ProofScope(facts={})
    active_binding_env: dict[str, BindingIdentity] = dict(binding_env or {})
    for name in value_env:
        active_binding_env.setdefault(
            name,
            BindingIdentity(path=expr.form_path, kind="root", name=name, ordinal=0, owner=binding_owner,
                            origin=binder_origin(expr)),
        )
    compiler_session = compiler_session or CompilerSession()
    session_state = compiler_session.typecheck
    previous_session_state = snapshot_session_state(session_state)
    previous_type_refs = dict(type_env._type_refs)
    previous_compiler_type_identities = dict(type_env._compiler_type_identities_by_definition_id)
    previous_compiler_owned_type_names = set(
        type_env._compiler_owned_type_names
    )
    session_state.function_catalog = function_catalog
    session_state.proc_ref_value_env = dict(proc_ref_value_env or {})
    session_state.value_expr_env = {}
    session_state.loop_context = []
    session_state.let_proc_rewrite_results = {}
    session_state.shared_union_field_capabilities = tuple(shared_union_field_capabilities)
    outer_expression_types = session_state.expression_types
    session_state.expression_types = recorded = []
    try:
        typed = _typecheck(
            expr,
            type_env=type_env,
            value_env=dict(value_env),
            binding_env=active_binding_env,
            proof_scope=active_proof,
            workflow_catalog=workflow_catalog,
            procedure_catalog=procedure_catalog,
            extern_environment=extern_environment,
            command_boundary_environment=command_boundary_environment,
            active_phase_scope=active_phase_scope,
            procedure_effects_by_name=procedure_effects_by_name or {},
            workflow_effects_by_name=workflow_effects_by_name or {},
            proc_ref_resolution_context=proc_ref_resolution_context,
            prompt_catalog=prompt_catalog,
            expected_type=expected_type,
            session_state=session_state,
            compiler_session=compiler_session,
            session_artifact_allowed=session_artifact_allowed,
            allow_provisional_procedure_calls=allow_provisional_procedure_calls,
        )
        from .procedure_typecheck import _replace_eliminated_let_procs as _replace_eliminated_let_procs_owner

        result = replace(
            typed,
            expr=_replace_eliminated_let_procs_owner(
                typed.expr,
                let_proc_rewrite_results=session_state.let_proc_rewrite_results,
            ),
            binding_environment=dict(active_binding_env),
            expression_types=(*recorded, *(() if expr.expansion_stack else ((expr, typed.type_ref, 0),))),
        )
        merged_session_state = merge_successful_session_outputs(
            previous_session_state,
            snapshot_session_state(session_state),
        )
    except BaseException:
        session_state.expression_types = outer_expression_types
        restore_session_state(session_state, previous_session_state)
        type_env._type_refs.clear()
        type_env._type_refs.update(previous_type_refs)
        type_env._compiler_type_identities_by_definition_id.clear()
        type_env._compiler_type_identities_by_definition_id.update(previous_compiler_type_identities)
        type_env._compiler_owned_type_names.clear()
        type_env._compiler_owned_type_names.update(
            previous_compiler_owned_type_names
        )
        raise
    restore_session_state(session_state, merged_session_state)
    session_state.expression_types = outer_expression_types
    return result


def _refuse_unresolved_proc_ref_binding(
    name: str, expr: ExprNode, value_env: Mapping[str, TypeRef], binding_expr: ExprNode
) -> None:
    """A `let*` binds a procedure reference it can resolve, or forwards a name typed `ProcRef`.

    The forwarding exemption is the one `typecheck_proc_ref_argument` makes.
    """
    if isinstance(expr, NameExpr) and isinstance(value_env.get(expr.name), ProcRefTypeRef):
        return
    _raise_error(
        f"`{name}` is bound to a procedure reference chosen at run time; a procedure "
        "reference is a compile-time name: bind `(proc-ref f)` or a forwarded reference, "
        "not one chosen by `if`, `cond` or `match` or returned by a procedure",
        code="proc_ref_literal_required",
        span=binding_expr.span,
        form_path=binding_expr.form_path,
    )


def _fields_hold_effect(fields, summaries, context, *, place: str) -> bool:
    """Whether a constructor field holds an effect; every field must then be simple."""

    _, effectful = place_effect(summaries, [field_expr for _, field_expr in fields], context=context,
                                place=place, code="effect_not_permitted")
    return effectful


def _no_effect_place_in_arguments(typed: TypedExpr) -> TypedExpr:
    """Refuse a procedure or function call with an argument that holds an effect in an opened place.

    A call is a boundary the bound-first lowering does not cross: a pure callee is inlined, and
    the place's effects were then named by the binding the call stood in. Nothing new is admitted
    inside an argument, of any callee, so one authored call has one answer in every pass.
    """

    refuse_effect_place_in(
        getattr(typed.expr, "args", ()), where="an argument of a procedure or function call",
        advice="bind that value with `let*` first and pass its name")
    return typed


def _no_effect_place_in_function_arguments(typed: TypedExpr) -> TypedExpr:
    """The same refusal for a `defun` call, which typecheck meets expanded: a `let*` that binds the
    call's arguments around the function's body, marked by the expansion frame of that call."""

    from .syntax import HelperExpansionFrame

    expr = typed.expr
    frame = expr.expansion_stack[-1] if expr.expansion_stack else None
    if isinstance(frame, HelperExpansionFrame) and frame.call_span == expr.span:
        refuse_effect_place_in(
            [value for _, value in expr.bindings], where="an argument of a procedure or function call",
            advice="bind that value with `let*` first and pass its name")
    return typed


def _typecheck(
    expr: ExprNode,
    *,
    type_env: FrontendTypeEnvironment,
    value_env: dict[str, TypeRef],
    binding_env: Mapping[str, BindingIdentity],
    proof_scope: ProofScope,
    workflow_catalog: "WorkflowCatalog | None",
    procedure_catalog: "ProcedureCatalog | None",
    extern_environment: "ExternEnvironment | None",
    command_boundary_environment: "CommandBoundaryEnvironment | None",
    active_phase_scope: PhaseScope | None,
    procedure_effects_by_name: Mapping[str, EffectSummary],
    workflow_effects_by_name: Mapping[str, EffectSummary],
    proc_ref_resolution_context: ProcRefResolutionContext | None,
    prompt_catalog: object | None,
    expected_type: TypeRef | None = None,
    session_state: TypecheckSessionState,
    compiler_session: CompilerSession,
    session_artifact_allowed: bool = False,
    allow_provisional_procedure_calls: bool = False,
) -> TypedExpr:
    context = TypecheckContext(
        type_env=type_env,
        value_env=value_env,
        binding_env=binding_env,
        proof_scope=proof_scope,
        workflow_catalog=workflow_catalog,
        procedure_catalog=procedure_catalog,
        extern_environment=extern_environment,
        command_boundary_environment=command_boundary_environment,
        active_phase_scope=active_phase_scope,
        procedure_effects_by_name=procedure_effects_by_name,
        workflow_effects_by_name=workflow_effects_by_name,
        proc_ref_resolution_context=proc_ref_resolution_context,
        prompt_catalog=prompt_catalog,
        shared_union_field_capabilities=session_state.shared_union_field_capabilities,
        compiler_session=compiler_session,
        session_state=session_state,
        session_artifact_allowed=session_artifact_allowed,
        allow_provisional_procedure_calls=allow_provisional_procedure_calls,
    )
    check = partial(
        _typecheck,
        session_state=session_state,
        compiler_session=compiler_session,
        binding_env=binding_env,
        allow_provisional_procedure_calls=allow_provisional_procedure_calls,
    )

    def recurse(
        node: ExprNode,
        **overrides,
    ) -> TypedExpr:
        recurse_value_env = overrides.pop("value_env", value_env)
        recurse_binding_env = overrides.pop("binding_env", binding_env)
        recurse_proof_scope = overrides.pop("proof_scope", proof_scope)
        recurse_workflow_catalog = overrides.pop("workflow_catalog", workflow_catalog)
        recurse_procedure_catalog = overrides.pop("procedure_catalog", procedure_catalog)
        recurse_extern_environment = overrides.pop("extern_environment", extern_environment)
        recurse_command_boundary_environment = overrides.pop(
            "command_boundary_environment",
            command_boundary_environment,
        )
        recurse_active_phase_scope = overrides.pop("active_phase_scope", active_phase_scope)
        recurse_procedure_effects = overrides.pop(
            "procedure_effects_by_name",
            procedure_effects_by_name,
        )
        recurse_workflow_effects = overrides.pop(
            "workflow_effects_by_name",
            workflow_effects_by_name,
        )
        recurse_proc_ref_resolution_context = overrides.pop(
            "proc_ref_resolution_context",
            proc_ref_resolution_context,
        )
        recurse_proc_ref_value_env = overrides.pop("proc_ref_value_env", None)
        recurse_value_expr_env = overrides.pop("value_expr_env", None)
        recurse_expected_type = overrides.pop("expected_type", None)
        recurse_session_artifact_allowed = overrides.pop(
            "session_artifact_allowed",
            False,
        )
        if overrides:
            raise TypeError(f"unexpected recurse overrides: {sorted(overrides)}")
        previous_proc_ref_env = session_state.proc_ref_value_env
        previous_value_expr_env = session_state.value_expr_env
        if recurse_proc_ref_value_env is not None:
            session_state.proc_ref_value_env = recurse_proc_ref_value_env
        if recurse_value_expr_env is not None:
            session_state.value_expr_env = recurse_value_expr_env
        rows = session_state.expression_types
        mark = 0 if rows is None else len(rows)
        try:
            typed_node = check(
                node,
                type_env=type_env,
                value_env=dict(recurse_value_env),
                binding_env=recurse_binding_env,
                proof_scope=recurse_proof_scope,
                workflow_catalog=recurse_workflow_catalog,
                procedure_catalog=recurse_procedure_catalog,
                extern_environment=recurse_extern_environment,
                command_boundary_environment=recurse_command_boundary_environment,
                active_phase_scope=recurse_active_phase_scope,
                procedure_effects_by_name=recurse_procedure_effects,
                workflow_effects_by_name=recurse_workflow_effects,
                proc_ref_resolution_context=recurse_proc_ref_resolution_context,
                prompt_catalog=prompt_catalog,
                expected_type=recurse_expected_type,
                session_artifact_allowed=recurse_session_artifact_allowed,
            )
            if rows is not None and not getattr(node, "expansion_stack", ()):
                rows.append((node, typed_node.type_ref, mark))
            return typed_node
        finally:
            session_state.proc_ref_value_env = previous_proc_ref_env
            session_state.value_expr_env = previous_value_expr_env

    if isinstance(expr, (ExposeExpr, LeadScopeExpr, NamedParallelExpr)):
        from .live import typecheck_live
        return typecheck_live(expr, context=context, recurse=recurse, typed_factory=_typed, expected_type=expected_type)
    if isinstance(expr, ObserverExpr):
        from .observer import typecheck_observer
        return typecheck_observer(expr, context=context, recurse=recurse, typed_factory=_typed)
    typed_structural_value = typecheck_structural_value_expr(
        expr,
        context=context,
        recurse=recurse,
        typed_factory=_typed,
        expected_type=expected_type,
    )
    if typed_structural_value is not None:
        return typed_structural_value

    if isinstance(expr, UnionVariantTagExpr):
        owner = expr.discriminant_owner
        union_owner = owner if isinstance(owner, UnionTypeRef) else None
        return _typed(
            expr=expr,
            type_ref=DiscriminantTypeRef(
                union_name=expr.union_name,
                variant_names=expr.variant_names,
                applied_union=(
                    union_owner if union_owner is not None and union_owner.type_args else None
                ),
                owner_union=union_owner,
            ),
            effect=EMPTY_EFFECT_SUMMARY,
        )

    if isinstance(expr, LiteralExpr):
        return _typed(
            expr=expr,
            type_ref=PrimitiveTypeRef(name=_literal_type_name(expr.literal_kind)),
            effect=EMPTY_EFFECT_SUMMARY,
        )
    if isinstance(expr, EnumMemberExpr):
        try:
            enum_type = (
                expr.resolved_type
            ) or type_env.resolve_type(
                expr.enum_name,
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        except LispFrontendCompileError as exc:
            if exc.diagnostics and exc.diagnostics[0].code == "type_unknown":
                _raise_error(
                    f"unknown name `{expr.enum_name}.{expr.member_name}`",
                    code="name_unknown",
                    span=expr.span,
                    form_path=expr.form_path,
                    expansion_stack=expr.expansion_stack,
                )
            raise
        if not isinstance(enum_type, PrimitiveTypeRef) or not enum_type.allowed_values:
            _raise_error(
                f"unknown name `{expr.enum_name}.{expr.member_name}`",
                code="name_unknown",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        if expr.member_name not in enum_type.allowed_values:
            _raise_error(
                f"unknown enum member `{expr.member_name}` for `{expr.enum_name}`",
                code="enum_member_unknown",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        return _typed(
            expr=(
                replace(expr, resolved_type=enum_type)
            ),
            type_ref=enum_type,
            effect=EMPTY_EFFECT_SUMMARY,
        )
    if isinstance(expr, NameExpr):
        try:
            type_ref = expr.capture_origin[1] if expr.capture_origin is not None else value_env[expr.name]
        except KeyError:
            _raise_error(
                f"unknown name `{expr.name}`",
                code="name_unknown",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        refuse_prompt_name(expr, type_ref)
        expr = mark_provider_name(expr, type_ref, binding_env.get(expr.name), session_state.compile_time_arguments)
        return _typed(expr=expr, type_ref=type_ref, effect=EMPTY_EFFECT_SUMMARY)
    if isinstance(expr, WorkflowRefLiteralExpr):
        if workflow_catalog is None:
            raise TypeError("workflow_catalog is required for workflow-ref literals")
        resolved_ref = resolve_workflow_ref_name(
            expr.target_name,
            workflow_catalog=workflow_catalog,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
            allow_extern_rebinding=True,
        )
        return _typed(
            expr=expr,
            type_ref=workflow_ref_type_from_signature(
                type(
                    "WorkflowRefSignature",
                    (),
                    {
                        "params": resolved_ref.signature_params,
                        "return_type_ref": resolved_ref.return_type_ref,
                    },
                )()
            ),
            effect=EMPTY_EFFECT_SUMMARY,
        )
    if isinstance(expr, ProcRefLiteralExpr):
        if procedure_catalog is None:
            raise TypeError("procedure_catalog is required for proc-ref literals")
        resolved_ref = resolve_proc_ref_name(
            expr.target_name,
            procedure_catalog=procedure_catalog,
            span=expr.span,
            form_path=expr.form_path,
            authored_name=expr.authored_name,
            expansion_stack=expr.expansion_stack,
            resolution_context=proc_ref_resolution_context,
        )
        return _typed(
            expr=expr,
            type_ref=proc_ref_type_from_signature(
                type(
                    "ProcRefSignature",
                    (),
                    {
                        "params": resolved_ref.signature_params,
                        "return_type_ref": resolved_ref.return_type_ref,
                        "name": resolved_ref.procedure_name,
                    },
                )()
            ),
            effect=EMPTY_EFFECT_SUMMARY,
        )
    if isinstance(expr, BindProcExpr):
        if procedure_catalog is None:
            raise TypeError("procedure_catalog is required for bind-proc expressions")
        base_typed = recurse(expr.base_expr)
        if not isinstance(base_typed.type_ref, ProcRefTypeRef):
            _raise_error(
                "`bind-proc` requires a proc-ref value",
                code="proc_ref_literal_required",
                span=expr.base_expr.span,
                form_path=expr.base_expr.form_path,
                expansion_stack=expr.base_expr.expansion_stack,
            )
        base_value = resolve_proc_ref_value(
            expr.base_expr,
            procedure_catalog=procedure_catalog,
            proc_ref_env=session_state.proc_ref_value_env,
            resolution_context=proc_ref_resolution_context,
        )
        if base_value is None:
            _raise_error(
                "`bind-proc` requires a proc-ref value",
                code="proc_ref_literal_required",
                span=expr.base_expr.span,
                form_path=expr.base_expr.form_path,
                expansion_stack=expr.base_expr.expansion_stack,
            )
        expected_bindings = dict(base_value.signature_params)
        seen_bindings: set[str] = {binding.name for binding in base_value.bound_args}
        typed_bindings = []
        for binding in expr.bindings:
            expected_type = expected_bindings.get(binding.name)
            if expected_type is None:
                _raise_error(
                    f"unknown `bind-proc` keyword `:{binding.name}`",
                    code="proc_ref_binding_unknown",
                    span=binding.keyword_span,
                    form_path=binding.keyword_form_path,
                    expansion_stack=binding.keyword_expansion_stack,
                )
            if binding.name in seen_bindings:
                _raise_error(
                    f"duplicate `bind-proc` keyword `:{binding.name}`",
                    code="proc_ref_binding_duplicate",
                    span=binding.keyword_span,
                    form_path=binding.keyword_form_path,
                    expansion_stack=binding.keyword_expansion_stack,
                )
            seen_bindings.add(binding.name)
            from .expression_traversal import stamp_capture_origin
            captured_expr = stamp_capture_origin(binding.value_expr, binding_env=binding_env, value_env=value_env)
            typed_binding = recurse(captured_expr)
            if typed_binding.type_ref != expected_type:
                _raise_error(
                    f"`bind-proc` argument `:{binding.name}` expected `{_type_label(expected_type)}`"
                    f" but got `{_type_label(typed_binding.type_ref)}`",
                    code="proc_ref_binding_type_invalid",
                    span=binding.value_expr.span,
                    form_path=binding.value_expr.form_path,
                    expansion_stack=binding.value_expr.expansion_stack,
                )
            source_identity = binding.source_binding_identity
            if isinstance(typed_binding.expr, NameExpr):
                if source_identity is None:
                    source_identity = binding_env.get(typed_binding.expr.name)
            typed_bindings.append(replace(binding, value_expr=typed_binding.expr,
                source_binding_identity=source_identity))
        expr = with_bound_value_keys(replace(expr, base_expr=base_typed.expr, bindings=tuple(typed_bindings)))
        resolved = resolve_proc_ref_value(
            expr,
            procedure_catalog=procedure_catalog,
            proc_ref_env=session_state.proc_ref_value_env,
            resolution_context=proc_ref_resolution_context,
        )
        assert resolved is not None
        return _typed(
            expr=expr,
            type_ref=resolved.residual_type_ref,
            effect=EMPTY_EFFECT_SUMMARY,
        )
    if isinstance(expr, (PureOpExpr, RecordUpdateExpr)):
        return _typecheck_pure_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is FieldAccessExpr:
        typed_base = recurse(expr.base)
        if isinstance(typed_base.type_ref, OptionalTypeRef):
            _raise_error(
                f"field `{expr.fields[0]}` requires `some?` or `or-else` before optional access",
                code="pure_expr_optional_access_unproved",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        return _typecheck_field_access_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if isinstance(expr, (LoopStateSeedExpr, LoopStateUpdateExpr)):
        return typecheck_loop_state_expr_owner(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
            raise_error=_raise_error,
            type_label=_type_label,
        )
    if isinstance(expr, WithLiveProvidersExpr):
        return _typecheck_with_live_providers_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if isinstance(expr, WithLiveProviderPeersExpr):
        return _typecheck_with_live_provider_peers_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if isinstance(expr, RecordExpr):
        record_type = type_env.resolve_constructor_type(expr)
        if not isinstance(record_type, RecordTypeRef):
            _raise_error(
                f"`{expr.type_name}` is not a record type",
                code="type_mismatch",
                span=expr.span,
                form_path=expr.form_path,
            )
        expected_fields = {field.name: field for field in record_type.definition.fields}
        seen_fields: set[str] = set()
        field_summaries: list[EffectSummary] = []
        rewritten_fields: list[tuple[str, ExprNode]] = []
        for field_name, field_expr in expr.fields:
            if field_name in seen_fields:
                _raise_error(
                    f"duplicate field `{field_name}` in record expression",
                    code="record_field_duplicate",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
            seen_fields.add(field_name)
            expected_field = expected_fields.get(field_name)
            if expected_field is None:
                _raise_error(
                    f"unknown field `{field_name}` for record `{record_type.name}`",
                    code="record_field_unknown",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                    notes=unknown_field_notes(field_name, tuple(expected_fields)),
                )
            field_expected_type = record_type.field_types.get(field_name)
            if field_expected_type is None:
                field_expected_type = type_env.resolve_type(
                    expected_field.type_name,
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
            typed_field = check(
                field_expr,
                type_env=type_env,
                value_env=value_env,
                proof_scope=proof_scope,
                workflow_catalog=workflow_catalog,
                procedure_catalog=procedure_catalog,
                extern_environment=extern_environment,
                command_boundary_environment=command_boundary_environment,
                active_phase_scope=active_phase_scope,
                procedure_effects_by_name=procedure_effects_by_name,
                workflow_effects_by_name=workflow_effects_by_name,
                proc_ref_resolution_context=proc_ref_resolution_context,
                prompt_catalog=prompt_catalog,
                expected_type=field_expected_type,
            )
            field_summaries.append(typed_field.effect_summary)
            rewritten_fields.append((field_name, typed_field.expr))
            if not _type_refs_compatible(
                field_expected_type,
                typed_field.type_ref,
            ):
                _raise_error(
                    f"record field `{field_name}` expected `{_type_label(field_expected_type)}`"
                    f" but got `{_type_label(typed_field.type_ref)}`",
                    code="type_mismatch",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
        missing_fields = [field.name for field in record_type.definition.fields if field.name not in seen_fields]
        if missing_fields:
            _raise_error(
                f"missing required field `{missing_fields[0]}` for record `{record_type.name}`",
                code="record_field_missing",
                span=expr.span,
                form_path=expr.form_path,
            )
        return _typed(
            expr=replace(expr, fields=tuple(rewritten_fields), effectful_fields=_fields_hold_effect(
                rewritten_fields, field_summaries, context, place="this record")),
            type_ref=record_type,
            effect=merge_effect_summaries(*field_summaries),
        )
    if isinstance(expr, UnionVariantExpr):
        union_type = type_env.resolve_constructor_type(expr)
        if not isinstance(union_type, UnionTypeRef):
            _raise_error(
                f"`{expr.type_name}` is not a union type",
                code="type_mismatch",
                span=expr.span,
                form_path=expr.form_path,
            )
        variant_type = type_env.union_variant(
            union_type,
            expr.variant_name,
            span=expr.span,
            form_path=expr.form_path,
        )
        expected_fields = {field.name: field for field in variant_type.definition.fields}
        seen_fields: set[str] = set()
        field_summaries: list[EffectSummary] = []
        rewritten_fields: list[tuple[str, ExprNode]] = []
        for field_name, field_expr in expr.fields:
            if field_name in seen_fields:
                _raise_error(
                    f"duplicate field `{field_name}` in union variant expression",
                    code="record_field_duplicate",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
            seen_fields.add(field_name)
            expected_field = expected_fields.get(field_name)
            if expected_field is None:
                _raise_error(
                    f"unknown field `{field_name}` for variant `{expr.variant_name}` in union `{union_type.name}`",
                    code="record_field_unknown",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
            field_expected_type = union_type.variant_field_types.get(
                expr.variant_name,
                {},
            ).get(field_name)
            if field_expected_type is None:
                field_expected_type = type_env.resolve_type(
                    expected_field.type_name,
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
            typed_field = check(
                field_expr,
                type_env=type_env,
                value_env=value_env,
                proof_scope=proof_scope,
                workflow_catalog=workflow_catalog,
                procedure_catalog=procedure_catalog,
                extern_environment=extern_environment,
                command_boundary_environment=command_boundary_environment,
                active_phase_scope=active_phase_scope,
                procedure_effects_by_name=procedure_effects_by_name,
                workflow_effects_by_name=workflow_effects_by_name,
                proc_ref_resolution_context=proc_ref_resolution_context,
                prompt_catalog=prompt_catalog,
                expected_type=field_expected_type,
            )
            field_summaries.append(typed_field.effect_summary)
            rewritten_fields.append((field_name, typed_field.expr))
            if not _type_refs_compatible(
                field_expected_type,
                typed_field.type_ref,
            ):
                _raise_error(
                    f"union field `{field_name}` expected `{_type_label(field_expected_type)}`"
                    f" but got `{_type_label(typed_field.type_ref)}`",
                    code="type_mismatch",
                    span=field_expr.span,
                    form_path=field_expr.form_path,
                )
        missing_fields = [field.name for field in variant_type.definition.fields if field.name not in seen_fields]
        if missing_fields:
            _raise_error(
                f"missing required field `{missing_fields[0]}` for variant `{expr.variant_name}` in union `{union_type.name}`",
                code="record_field_missing",
                span=expr.span,
                form_path=expr.form_path,
            )
        return _typed(
            expr=replace(expr, fields=tuple(rewritten_fields), effectful_fields=_fields_hold_effect(
                rewritten_fields, field_summaries, context, place="this variant")),
            type_ref=union_type,
            effect=merge_effect_summaries(*field_summaries),
        )
    if isinstance(expr, ContinueExpr):
        if not session_state.loop_context:
            _raise_error(
                "`continue` is valid only inside `loop/recur`",
                code="loop_recur_continue_outside_loop",
                span=expr.span,
                form_path=expr.form_path,
            )
        loop_context = session_state.loop_context[-1]
        typed_state = recurse(expr.state_expr, expected_type=_continue_expected_type(expr, loop_context))
        if typed_state.type_ref != loop_context.state_type_ref:
            _raise_error(
                f"`continue` expected `{_type_label(loop_context.state_type_ref)}` but got `{_type_label(typed_state.type_ref)}`",
                code="loop_recur_continue_type_mismatch",
                span=expr.state_expr.span,
                form_path=expr.state_expr.form_path,
            )
        return _typed(
            expr=_kept_continue_state(expr, typed_state),
            type_ref=LoopControlTypeRef(
                state_type_ref=loop_context.state_type_ref,
                result_type_ref=loop_context.result_type_ref,
            ),
            effect=typed_state.effect_summary,
        )
    if isinstance(expr, DoneExpr):
        if not session_state.loop_context:
            _raise_error(
                "`done` is valid only inside `loop/recur`",
                code="loop_recur_done_outside_loop",
                span=expr.span,
                form_path=expr.form_path,
            )
        loop_context = session_state.loop_context[-1]
        typed_result = recurse(expr.result_expr)
        typed_terminal_state = (
            recurse(expr.terminal_state_expr)
            if expr.terminal_state_expr is not None
            else None
        )
        if (
            typed_terminal_state is not None
            and typed_terminal_state.effect_summary != EMPTY_EFFECT_SUMMARY
        ):
            _raise_error(
                "compiler-owned terminal loop state must be pure",
                code="loop_recur_done_terminal_state_invalid",
                span=expr.terminal_state_expr.span,
                form_path=expr.terminal_state_expr.form_path,
                expansion_stack=expr.terminal_state_expr.expansion_stack,
            )
        if (
            typed_terminal_state is not None
            and typed_terminal_state.type_ref != loop_context.state_type_ref
        ):
            _raise_error(
                (
                    "compiler-owned terminal loop state expected "
                    f"`{_type_label(loop_context.state_type_ref)}` but got "
                    f"`{_type_label(typed_terminal_state.type_ref)}`"
                ),
                code="loop_recur_done_type_mismatch",
                span=expr.terminal_state_expr.span,
                form_path=expr.terminal_state_expr.form_path,
            )
        if loop_context.result_type_ref is not None and typed_result.type_ref != loop_context.result_type_ref:
            _raise_error(
                f"`done` expected `{_type_label(loop_context.result_type_ref)}` but got `{_type_label(typed_result.type_ref)}`",
                code="loop_recur_done_type_mismatch",
                span=expr.result_expr.span,
                form_path=expr.result_expr.form_path,
            )
        return _typed(
            expr=replace(
                expr,
                result_expr=typed_result.expr,
                terminal_state_expr=(
                    typed_terminal_state.expr
                    if typed_terminal_state is not None
                    else None
                ),
            ),
            type_ref=LoopControlTypeRef(
                state_type_ref=loop_context.state_type_ref,
                result_type_ref=typed_result.type_ref,
            ),
            effect=typed_result.effect_summary,
        )
    if isinstance(expr, LetStarExpr):
        expr = prebind_called_references(expr, context)
        local_env = dict(value_env)
        local_binding_env = dict(binding_env)
        local_proc_ref_env = dict(session_state.proc_ref_value_env)
        local_value_expr_env = dict(session_state.value_expr_env)
        seen_names: set[str] = set()
        binding_summaries: list[EffectSummary] = []
        rewritten_bindings: list[tuple[str, ExprNode]] = []
        binding_identities = []
        for index, (name, binding_expr) in enumerate(expr.bindings):
            if name in seen_names:
                _raise_error(
                    f"duplicate let* binding `{name}`",
                    code="binding_duplicate",
                    span=binding_expr.span,
                    form_path=binding_expr.form_path,
                )
            capture_source = (
                expr.binding_capture_sources[index]
                if index < len(expr.binding_capture_sources) else None
            )
            rhs_expr, rhs_env, rhs_binding_env = binding_expr, local_env, local_binding_env
            if capture_source is not None:
                source_identity, source_type = capture_source
                rhs_expr = NameExpr(name=source_identity.name, span=binding_expr.span,
                    form_path=binding_expr.form_path, expansion_stack=binding_expr.expansion_stack,
                    capture_origin=(source_identity, source_type))
                rhs_env = {**local_env, source_identity.name: source_type}
                rhs_binding_env = {**local_binding_env, source_identity.name: source_identity}
            typed_binding = recurse(
                rhs_expr,
                value_env=rhs_env,
                binding_env=rhs_binding_env,
                proc_ref_value_env=local_proc_ref_env,
                value_expr_env=local_value_expr_env,
                session_artifact_allowed=context.session_artifact_allowed,
            )
            binding_summaries.append(typed_binding.effect_summary)
            seen_names.add(name)
            local_env[name] = typed_binding.type_ref
            binding_identity = (
                expr.binding_identities[index]
                if index < len(expr.binding_identities)
                and expr.binding_identities[index] is not None
                else _allocate_binding_identity(
                    local_binding_env,
                    form_path=binding_expr.form_path,
                    kind="let",
                    name=name,
                    node=binding_expr,
                )
            )
            local_binding_env[name] = binding_identity
            binding_identities.append(binding_identity)
            record_agent_origin(context, binding_identity, rhs_expr, typed_binding.type_ref, rhs_binding_env)
            local_value_expr_env[name] = typed_binding.expr
            rewritten_bindings.append((name, typed_binding.expr))
            if isinstance(typed_binding.type_ref, ProcRefTypeRef):
                resolved_binding = resolve_proc_ref_value(
                    typed_binding.expr,
                    procedure_catalog=procedure_catalog,
                    proc_ref_env=local_proc_ref_env,
                    resolution_context=proc_ref_resolution_context,
                )
                if resolved_binding is not None:
                    local_proc_ref_env[name] = resolved_binding
                else:
                    _refuse_unresolved_proc_ref_binding(name, typed_binding.expr, rhs_env, binding_expr)
        typed_body = recurse(
            expr.body,
            value_env=local_env,
            binding_env=local_binding_env,
            proc_ref_value_env=local_proc_ref_env,
            value_expr_env=local_value_expr_env,
            session_artifact_allowed=context.session_artifact_allowed,
        )
        rewritten_expr = LetStarExpr(
            bindings=tuple(rewritten_bindings),
            body=typed_body.expr,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
            binding_labels=expr.binding_labels,
            binding_identities=tuple(binding_identities),
            binding_capture_sources=expr.binding_capture_sources,
            condition_normalization_input=expr.condition_normalization_input,
        )
        return _no_effect_place_in_function_arguments(_typed(
            expr=rewritten_expr,
            type_ref=typed_body.type_ref,
            effect=merge_effect_summaries(*binding_summaries, typed_body.effect_summary),
        ))
    if type(expr) is LetProcExpr:
        from .procedure_typecheck import typecheck_let_proc_expr

        return typecheck_let_proc_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
            raise_error=_raise_error,
            type_label=_type_label,
        )
    if isinstance(expr, IfExpr):
        return _typecheck_if_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
            expected_type=expected_type,
        )
    if type(expr) is CondExpr:
        return _typecheck_cond_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
            expected_type=expected_type,
        )
    if type(expr) is MatchExpr:
        return _typecheck_match_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
            expected_type=expected_type,
        )
    if isinstance(expr, LoopRecurExpr):
        return typecheck_loop_recur_expr(
            expr,
            context=context,
            recurse=recurse,
            check=check,
            typed_factory=_typed,
        )
    if type(expr) is CallExpr:
        return _typecheck_call_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is RunRefExpr:
        return typecheck_run_ref_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if isinstance(expr, ProcedureCallExpr):
        from .typecheck_agents import callable_provider_application

        provider_application = callable_provider_application(expr, context=context)
        if provider_application is not None:
            return _typecheck_provider_result_expr(
                provider_application,
                context=context,
                recurse=recurse,
                typed_factory=_typed,
            )
        from .procedure_typecheck import ProcedureTypecheckContext, typecheck_procedure_call_expr

        return _no_effect_place_in_arguments(typecheck_procedure_call_expr(
            expr,
            context=ProcedureTypecheckContext(
                type_env=type_env,
                value_env=value_env,
                workflow_catalog=workflow_catalog,
                procedure_catalog=procedure_catalog,
                extern_environment=extern_environment,
                command_boundary_environment=command_boundary_environment,
                procedure_effects_by_name=procedure_effects_by_name,
                workflow_effects_by_name=workflow_effects_by_name,
                proc_ref_resolution_context=proc_ref_resolution_context,
                prompt_catalog=prompt_catalog,
                active_proc_ref_value_env=session_state.proc_ref_value_env,
                generated_local_procedure_state=session_state.let_proc_rewrite_results,
                compiler_session=compiler_session,
                session_state=session_state,
            ),
            recurse=recurse,
            typecheck_workflow_ref_argument=lambda arg_expr, expected_type: _typecheck_workflow_ref_argument(
                arg_expr,
                expected_type=expected_type,
                value_env=dict(value_env),
                workflow_catalog=workflow_catalog,
                typed_factory=_typed,
            ),
            typecheck_proc_ref_argument=lambda arg_expr, expected_type: _typecheck_proc_ref_argument(
                arg_expr,
                expected_type=expected_type,
                value_env=dict(value_env),
                binding_env=binding_env,
                procedure_catalog=procedure_catalog,
                proc_ref_resolution_context=proc_ref_resolution_context,
                active_proc_ref_value_env=session_state.proc_ref_value_env,
                typed_factory=_typed,
            ),
            typed_factory=_typed,
            raise_error=_raise_error,
            type_label=_type_label,
        ))
    if type(expr) is FunctionCallExpr:
        return _no_effect_place_in_arguments(_typecheck_function_call_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        ))
    if isinstance(expr, WithPhaseExpr):
        if active_phase_scope is not None:
            _raise_error(
                "nested `with-phase` scopes are not supported in this slice",
                code="phase_scope_nested_unsupported",
                span=expr.span,
                form_path=expr.form_path,
            )
        typed_context = check(
            expr.ctx_expr,
            type_env=type_env,
            value_env=value_env,
            proof_scope=proof_scope,
            workflow_catalog=workflow_catalog,
            procedure_catalog=procedure_catalog,
            extern_environment=extern_environment,
            command_boundary_environment=command_boundary_environment,
            active_phase_scope=active_phase_scope,
            procedure_effects_by_name=procedure_effects_by_name,
            workflow_effects_by_name=workflow_effects_by_name,
            proc_ref_resolution_context=proc_ref_resolution_context,
            prompt_catalog=prompt_catalog,
        )
        phase_scope = build_phase_scope(
            typed_context.type_ref,
            phase_name=expr.phase_name,
            type_env=type_env,
            span=expr.ctx_expr.span,
            form_path=expr.ctx_expr.form_path,
        )
        typed_body = check(
            expr.body,
            type_env=type_env,
            value_env=value_env,
            proof_scope=proof_scope,
            workflow_catalog=workflow_catalog,
            procedure_catalog=procedure_catalog,
            extern_environment=extern_environment,
            command_boundary_environment=command_boundary_environment,
            active_phase_scope=phase_scope,
            procedure_effects_by_name=procedure_effects_by_name,
            workflow_effects_by_name=workflow_effects_by_name,
            proc_ref_resolution_context=proc_ref_resolution_context,
            prompt_catalog=prompt_catalog,
        )
        return _typed(
            expr=WithPhaseExpr(
                ctx_expr=typed_context.expr,
                phase_name=expr.phase_name,
                body=typed_body.expr,
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            ),
            type_ref=typed_body.type_ref,
            effect=merge_effect_summaries(typed_context.effect_summary, typed_body.effect_summary),
        )
    if isinstance(expr, PhaseTargetExpr):
        return typecheck_phase_target_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is AgentExpr:
        return typecheck_agent_expr(expr, context=context, recurse=recurse, typed_factory=_typed)
    if type(expr) is ProviderResultExpr:
        return _typecheck_provider_result_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is ProviderBundlePathExpr:
        return _typecheck_provider_bundle_path_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is CommandResultExpr:
        return _typecheck_command_result_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is RequestInputExpr:
        return _typecheck_request_input_expr(
            expr,
            context=context,
            recurse=recurse,
            typed_factory=_typed,
        )
    if type(expr) is PromptApplicationExpr:
        return refuse_prompt_application(expr, recurse=recurse, type_env=context.type_env)
    raise TypeError(f"unsupported expression node: {type(expr)!r}")
