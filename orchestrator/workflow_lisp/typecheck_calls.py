"""Call-family typing ownership for Workflow Lisp."""

from __future__ import annotations

from dataclasses import replace

from .context_classification import classify_structural_private_exec_context
from .effects import (
    EMPTY_EFFECT_SUMMARY,
    CallsWorkflowEffect,
    effect_summary_from_direct,
    merge_effect_summaries,
)
from .expressions import CallExpr, EnumMemberExpr, ExprNode, FunctionCallExpr, NameExpr, WorkflowRefLiteralExpr
from .phase import (
    PHASE_CONTEXT_NAME,
    derived_private_child_context_eligibility,
    private_exec_context_kind,
)
from .procedure_refs import (
    ProcRefResolutionContext,
    ResolvedProcRefValue,
    resolve_proc_ref_value,
    with_bound_value_keys,
    with_bound_value_origins,
)
from .type_env import (
    ProcRefTypeRef,
    RecordTypeRef,
    TypeRef,
    UnionTypeRef,
    WorkflowRefTypeRef,
    type_refs_compatible,
)
from .typecheck_context import raise_error, _type_label
from .workflow_refs import (
    resolve_workflow_ref_name,
    workflow_ref_target_name,
    workflow_ref_type_from_signature,
)

def hidden_context_omission_allowed(
    *,
    session_state,
    callee_signature,
    param_name: str,
    expected_type: TypeRef,
    span,
    form_path: tuple[str, ...],
) -> bool:
    active_signature = session_state.workflow_signature
    if active_signature is None:
        # Defproc bodies carry no active workflow signature; the proc-shaped
        # hidden-context signature (activated only for procs whose params
        # carry a structural private exec context) authorizes the same
        # derived-private-child eligibility evaluation a defworkflow body
        # receives (structural private-exec-context / std/context contract,
        # docs/design/workflow_lisp_core_calculus_middle_end.md).
        active_signature = session_state.procedure_hidden_context_signature
    if callee_signature is None or active_signature is None:
        return False
    if not isinstance(expected_type, RecordTypeRef):
        return False
    if (
        private_exec_context_kind(expected_type) is None
        and classify_structural_private_exec_context(expected_type) is None
    ):
        return False

    ambiguities = getattr(callee_signature, "hidden_context_ambiguities", {})
    requirements = getattr(callee_signature, "hidden_context_requirements", {})
    requirement = requirements.get(param_name) if isinstance(requirements, dict) else None
    allowed_callees = getattr(active_signature, "allowed_hidden_context_callees", frozenset())
    if requirement is not None and requirement.binding_kind == "derived_private_child_context":
        if requirement.phase_name is None or param_name in ambiguities:
            raise_error(
                f"derived child phase context for `{param_name}` is ambiguous in this callee",
                code="derived_phase_context_ambiguous",
                span=span,
                form_path=form_path,
            )
        eligibility = derived_private_child_context_eligibility(
            active_signature,
            param_name=param_name,
        )
        if not eligibility.allowed:
            if (
                getattr(requirement, "allows_entry_bootstrap", False)
                and callee_signature.name in allowed_callees
            ):
                return True
            raise_error(
                eligibility.diagnostic_message or f"invalid derived child phase context for `{param_name}`",
                code=eligibility.diagnostic_code or "derived_phase_context_binding_invalid",
                span=span,
                form_path=form_path,
            )
        return True

    if (
        requirement is not None
        and requirement.context_kind == PHASE_CONTEXT_NAME
        and requirement.phase_name is not None
    ):
        eligibility = derived_private_child_context_eligibility(
            active_signature,
            param_name=param_name,
        )
        if eligibility.allowed:
            return True
        family_profile_catalog = getattr(
            getattr(session_state, "workflow_catalog", None),
            "family_profile_catalog",
            None,
        )
        hidden_context_rule = (
            family_profile_catalog.hidden_context_rule(callee_signature.name)
            if family_profile_catalog is not None
            else None
        )
        if (
            hidden_context_rule is not None
            and hidden_context_rule.parameter_name == param_name
        ):
            raise_error(
                eligibility.diagnostic_message
                or f"invalid derived child phase context for `{param_name}`",
                code=eligibility.diagnostic_code
                or "derived_phase_context_binding_invalid",
                span=span,
                form_path=form_path,
            )
        if callee_signature.name in allowed_callees:
            return True
        if requirement.binding_kind != "derived_private_child_context":
            return False
        raise_error(
            eligibility.diagnostic_message or f"invalid derived child phase context for `{param_name}`",
            code=eligibility.diagnostic_code or "derived_phase_context_binding_invalid",
            span=span,
            form_path=form_path,
        )

    if callee_signature.name not in allowed_callees:
        return False

    if param_name in ambiguities:
        phase_names = ambiguities[param_name]
        raise_error(
            (
                f"promoted-entry hidden `{param_name}` binding is ambiguous across phases "
                f"`{phase_names[0]}` and `{phase_names[-1]}`"
            ),
            code="promoted_entry_hidden_phase_ctx_ambiguous",
            span=span,
            form_path=form_path,
        )

    if requirement is None:
        raise_error(
            f"promoted-entry hidden binding for `{param_name}` is unavailable in this callee",
            code="promoted_entry_hidden_context_binding_invalid",
            span=span,
            form_path=form_path,
        )
    return True


def compatibility_bridge_omission_allowed(
    *,
    session_state,
    callee_signature,
    param_name: str,
) -> bool:
    active_signature = session_state.workflow_signature
    if active_signature is None or callee_signature is None:
        return False
    if param_name not in getattr(callee_signature, "private_compatibility_bridge_types", {}):
        return False
    if not getattr(active_signature, "allow_private_compatibility_bridge_omission", False):
        return False
    return callee_signature.name in getattr(
        active_signature,
        "allowed_private_compatibility_bridge_callees",
        frozenset(),
    )


def _shared_proof_compatibility_bridge_eligibility(signature) -> bool:
    return bool(getattr(signature, "allowed_private_compatibility_bridge_callees", frozenset()))


def typecheck_workflow_ref_argument(
    expr: ExprNode,
    *,
    expected_type: WorkflowRefTypeRef,
    value_env: dict[str, TypeRef],
    workflow_catalog,
    typed_factory,
) :
    if workflow_catalog is None:
        raise TypeError("workflow_catalog is required for workflow-ref arguments")
    if isinstance(expr, NameExpr):
        bound_type = value_env.get(expr.name)
        if isinstance(bound_type, WorkflowRefTypeRef):
            return typed_factory(expr=expr, type_ref=bound_type, effect=EMPTY_EFFECT_SUMMARY)
        if bound_type is not None:
            raise_error(
                "workflow-ref arguments must be literals or forwarded workflow-ref bindings",
                code="workflow_ref_literal_required",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
    if isinstance(expr, (WorkflowRefLiteralExpr, NameExpr, EnumMemberExpr)):
        resolved_ref = resolve_workflow_ref_name(
            workflow_ref_target_name(expr),
            workflow_catalog=workflow_catalog,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=getattr(expr, "expansion_stack", ()),
            allow_extern_rebinding=True,
        )
        return typed_factory(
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
    raise_error(
        "workflow-ref arguments must be literals or forwarded workflow-ref bindings",
        code="workflow_ref_literal_required",
        span=expr.span,
        form_path=expr.form_path,
    )


def typecheck_proc_ref_argument(
    expr: ExprNode,
    *,
    expected_type: ProcRefTypeRef,
    value_env: dict[str, TypeRef],
    procedure_catalog,
    proc_ref_resolution_context: ProcRefResolutionContext | None,
    active_proc_ref_value_env,
    typed_factory,
    binding_env=None,
) -> tuple[object, ResolvedProcRefValue | None]:
    if procedure_catalog is None:
        raise TypeError("procedure_catalog is required for proc-ref arguments")
    expr = with_bound_value_keys(expr)
    if binding_env is not None:
        expr = with_bound_value_origins(expr, binding_env=binding_env, value_env=value_env)
    resolved = resolve_proc_ref_value(
        expr,
        procedure_catalog=procedure_catalog,
        proc_ref_env=active_proc_ref_value_env,
        resolution_context=proc_ref_resolution_context,
        expected_type=expected_type,
    )
    if resolved is not None:
        bound_type = value_env.get(expr.name) if isinstance(expr, NameExpr) else resolved.residual_type_ref
        type_ref = bound_type if isinstance(bound_type, ProcRefTypeRef) else resolved.residual_type_ref
        return typed_factory(expr=expr, type_ref=type_ref, effect=EMPTY_EFFECT_SUMMARY), resolved
    if isinstance(expr, NameExpr):
        bound_type = value_env.get(expr.name)
        if isinstance(bound_type, ProcRefTypeRef):
            return typed_factory(expr=expr, type_ref=bound_type, effect=EMPTY_EFFECT_SUMMARY), None
    raise_error(
        "proc-ref arguments must be literals or forwarded proc-ref bindings",
        code="proc_ref_literal_required",
        span=expr.span,
        form_path=expr.form_path,
    )


def _ordinary_call_binding_types_compatible(expected_type, actual_type):
    if ((isinstance(expected_type, UnionTypeRef)) and (isinstance(actual_type, UnionTypeRef))):
        return (expected_type.definition == actual_type.definition
                and type_refs_compatible(expected_type, actual_type))
    return type_refs_compatible(expected_type, actual_type)


def _refuse_call_of_positional_callable(expr: CallExpr, context) -> None:
    """`(call p …)` on a procedure, function or procedure reference names `(p …)`.

    A bound name stays as written; any other callee is canonical, so a
    `let-proc` local is found by its unqualified name.
    """

    name = expr.callee_name
    # The workflow resolver qualifies an imported name with this module; the
    # catalogs also hold each visible name as written.
    visible = {name, name.rpartition("::")[2]}
    functions = getattr(context.session_state.function_catalog, "signatures_by_name", {})
    procedures = getattr(context.procedure_catalog, "signatures_by_name", {})
    kind = (
        "a procedure" if visible & procedures.keys()
        else "a function" if visible & functions.keys()
        else "a procedure reference" if isinstance(context.value_env.get(name), ProcRefTypeRef)
        else "a local procedure" if name.rpartition("::")[2] in context.session_state.proc_ref_value_env
        else None
    )
    if kind is not None:
        shown = name.rpartition("::")[2]
        raise_error(
            f"`{shown}` is {kind}; call it as `({shown} …)` with positional arguments, not with `call`",
            code="workflow_call_unknown",
            span=expr.span,
            form_path=expr.form_path,
        )


def typecheck_call_expr(
    expr: CallExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    if context.workflow_catalog is None:
        raise TypeError("workflow_catalog is required for CallExpr typechecking")
    workflow_ref_type = context.value_env.get(expr.callee_name)
    signature = None
    if isinstance(workflow_ref_type, WorkflowRefTypeRef):
        if len(expr.bindings) != len(workflow_ref_type.param_type_refs):
            raise_error(
                f"call is missing required binding for workflow ref `{expr.callee_name}`",
                code="workflow_signature_mismatch",
                span=expr.span,
                form_path=expr.form_path,
            )
        expected_bindings = {
            binding_name: type_ref
            for (binding_name, _), type_ref in zip(expr.bindings, workflow_ref_type.param_type_refs, strict=True)
        }
        signature_name = expr.callee_name
        return_type = workflow_ref_type.return_type_ref
        ordered_params = tuple(
            (binding_name, type_ref)
            for (binding_name, _), type_ref in zip(expr.bindings, workflow_ref_type.param_type_refs, strict=True)
        )
    else:
        signature = context.workflow_catalog.signatures_by_name.get(expr.callee_name)
        if signature is None:
            _refuse_call_of_positional_callable(expr, context)
            raise_error(
                f"unknown workflow callee `{expr.callee_name}`",
                code="workflow_call_unknown",
                span=expr.span,
                form_path=expr.form_path,
            )
        expected_bindings = dict(signature.params)
        expected_bindings.update(signature.private_compatibility_bridge_types)
        signature_name = signature.name
        return_type = signature.return_type_ref
        ordered_params = signature.params
    defaulted_bindings = (
        frozenset()
        if isinstance(workflow_ref_type, WorkflowRefTypeRef)
        else frozenset(signature.param_defaults)
    )
    seen_bindings: set[str] = set()
    binding_summaries = []
    rewritten_bindings: list[tuple[str, ExprNode]] = []
    for binding_name, binding_expr in expr.bindings:
        if binding_name in seen_bindings:
            raise_error(
                f"duplicate call binding `{binding_name}`",
                code="workflow_signature_mismatch",
                span=binding_expr.span,
                form_path=binding_expr.form_path,
            )
        seen_bindings.add(binding_name)
        expected_type = expected_bindings.get(binding_name)
        if expected_type is None:
            raise_error(
                f"call binding `{binding_name}` does not match the callee signature",
                code="workflow_signature_mismatch",
                span=binding_expr.span,
                form_path=binding_expr.form_path,
            )
        if isinstance(expected_type, WorkflowRefTypeRef):
            typed_binding = typecheck_workflow_ref_argument(
                binding_expr,
                expected_type=expected_type,
                value_env=dict(context.value_env),
                workflow_catalog=context.workflow_catalog,
                typed_factory=typed_factory,
            )
            binding_summaries.append(typed_binding.effect_summary)
            if not isinstance(binding_expr, (WorkflowRefLiteralExpr, NameExpr, EnumMemberExpr)):
                raise_error(
                    "workflow-ref arguments must be literals or forwarded workflow-ref bindings",
                    code="workflow_ref_literal_required",
                    span=binding_expr.span,
                    form_path=binding_expr.form_path,
                )
            if not type_refs_compatible(expected_type, typed_binding.type_ref):
                raise_error(
                    f"workflow ref argument `{binding_name}` does not match `{expected_type.name}`",
                    code="workflow_ref_signature_invalid",
                    span=binding_expr.span,
                    form_path=binding_expr.form_path,
                )
            rewritten_bindings.append((binding_name, typed_binding.expr))
            continue
        if isinstance(expected_type, ProcRefTypeRef):
            typed_binding, _ = typecheck_proc_ref_argument(
                binding_expr,
                expected_type=expected_type,
                value_env=dict(context.value_env),
                procedure_catalog=context.procedure_catalog,
                proc_ref_resolution_context=context.proc_ref_resolution_context,
                active_proc_ref_value_env=context.session_state.proc_ref_value_env,
                typed_factory=typed_factory,
            )
            binding_summaries.append(typed_binding.effect_summary)
            if not type_refs_compatible(expected_type, typed_binding.type_ref):
                raise_error(
                    f"procedure ref argument `{binding_name}` does not match `{expected_type.name}`",
                    code="proc_ref_signature_invalid",
                    span=binding_expr.span,
                    form_path=binding_expr.form_path,
                )
            rewritten_bindings.append((binding_name, typed_binding.expr))
            continue
        typed_binding = recurse(binding_expr, expected_type=expected_type)
        binding_summaries.append(typed_binding.effect_summary)
        if not _ordinary_call_binding_types_compatible(expected_type, typed_binding.type_ref):
            raise_error(
                f"call binding `{binding_name}` expected `{_type_label(expected_type)}`"
                f" but got `{_type_label(typed_binding.type_ref)}`",
                code="type_mismatch",
                span=binding_expr.span,
                form_path=binding_expr.form_path,
            )
        rewritten_bindings.append((binding_name, typed_binding.expr))
    missing_bindings = [
        name
        for name, expected_type in ordered_params
        if name not in seen_bindings
        and name not in defaulted_bindings
        and not hidden_context_omission_allowed(
            session_state=context.session_state,
            callee_signature=signature if not isinstance(workflow_ref_type, WorkflowRefTypeRef) else None,
            param_name=name,
            expected_type=expected_type,
            span=expr.span,
            form_path=expr.form_path,
        )
        and not compatibility_bridge_omission_allowed(
            session_state=context.session_state,
            callee_signature=signature if not isinstance(workflow_ref_type, WorkflowRefTypeRef) else None,
            param_name=name,
        )
    ]
    if signature is not None:
        missing_bindings.extend(
            name
            for name in signature.private_compatibility_bridge_types
            if name not in seen_bindings
            and name not in defaulted_bindings
            and name not in {param_name for param_name, _ in ordered_params}
            and not compatibility_bridge_omission_allowed(
                session_state=context.session_state,
                callee_signature=signature,
                param_name=name,
            )
        )
    if missing_bindings:
        active_signature = context.session_state.workflow_signature
        if active_signature is None:
            active_signature = context.session_state.procedure_hidden_context_signature
        entry_bootstrap_gate_denial_note = getattr(
            active_signature,
            "entry_bootstrap_gate_denial",
            None,
        )
        raise_error(
            f"call is missing required binding `{missing_bindings[0]}`",
            code="workflow_signature_mismatch",
            span=expr.span,
            form_path=expr.form_path,
            notes=(
                (entry_bootstrap_gate_denial_note,)
                if entry_bootstrap_gate_denial_note
                else ()
            ),
        )
    call_summary = effect_summary_from_direct(
        direct_effects=(CallsWorkflowEffect(subject=(signature_name,)),)
    )
    return typed_factory(
        expr=replace(expr, bindings=tuple(rewritten_bindings)),
        type_ref=return_type,
        effect=merge_effect_summaries(
            *binding_summaries,
            call_summary,
            context.workflow_effects_by_name.get(signature_name, EMPTY_EFFECT_SUMMARY),
        ),
    )


def typecheck_function_call_expr(
    expr: FunctionCallExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    if context.session_state.function_catalog is None:
        raise TypeError("function_catalog is required for FunctionCallExpr typechecking")
    signature = context.session_state.function_catalog.signatures_by_name.get(expr.callee_name)
    if signature is None:
        raise_error(
            f"unknown function callee `{expr.callee_name}`",
            code="function_call_unknown",
            span=expr.span,
            form_path=expr.form_path,
        )
    if len(expr.args) != len(signature.params):
        raise_error(
            f"function `{expr.callee_name}` expected {len(signature.params)} positional arguments but got {len(expr.args)}",
            code="function_arity_mismatch",
            span=expr.span,
            form_path=expr.form_path,
        )
    arg_summaries = []
    rewritten_args: list[ExprNode] = []
    for arg_expr, (param_name, expected_type) in zip(expr.args, signature.params, strict=True):
        typed_arg = recurse(arg_expr, expected_type=expected_type)
        arg_summaries.append(typed_arg.effect_summary)
        rewritten_args.append(typed_arg.expr)
        if not type_refs_compatible(expected_type, typed_arg.type_ref):
            raise_error(
                f"function argument `{param_name}` expected `{_type_label(expected_type)}`"
                f" but got `{_type_label(typed_arg.type_ref)}`",
                code="type_mismatch",
                span=arg_expr.span,
                form_path=arg_expr.form_path,
            )
    return typed_factory(
        expr=replace(expr, args=tuple(rewritten_args)),
        type_ref=signature.return_type_ref,
        effect=merge_effect_summaries(*arg_summaries),
    )
