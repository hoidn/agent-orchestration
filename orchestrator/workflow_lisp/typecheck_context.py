"""Shared typecheck context, diagnostics, and session state."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, TypeVar

from orchestrator.workflow.provider_phased_delivery.diagnostics import (
    PhasedDeliveryDiagnostic,
)

from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .compiler_session import CompilerSession, TypecheckSessionState
from .effects import EMPTY_EFFECT_SUMMARY, EffectSummary
from .expressions import ExprNode, LiteralExpr
from .lints import required_lint_diagnostic
from .loops import LoopControlTypeRef
from .parametric_constraints import SharedUnionFieldCapability
from .procedure_refs import ResolvedProcRefValue
from .procedures import TypedProcedureDef
from .spans import SourceSpan
from .type_env import DiscriminantTypeRef, TypeRef, UnionTypeRef, VariantCaseTypeRef, type_refs_compatible

if TYPE_CHECKING:
    from .functions import FunctionCatalog


_Key = TypeVar("_Key")
_NestedKey = TypeVar("_NestedKey")
_Value = TypeVar("_Value")


class TypecheckSessionStateCollisionError(RuntimeError):
    """A nested typecheck produced an ambiguous compile-session output."""


@dataclass(frozen=True)
class TypedExpr:
    """One expression paired with its resolved Workflow Lisp type."""

    expr: ExprNode
    type_ref: TypeRef | LoopControlTypeRef
    span: SourceSpan
    form_path: tuple[str, ...]
    effect_summary: EffectSummary = EMPTY_EFFECT_SUMMARY
    binding_environment: Mapping[str, object] = field(
        default_factory=dict,
        repr=False,
        compare=False,
        hash=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )
    # Tooling only (language-server hover): `(node, type, mark)` for each sub-expression typed through
    # `typecheck_dispatch._typecheck`'s `recurse`, outside any macro expansion, in completion order;
    # `mark` is the count of rows when the node's typecheck began.
    expression_types: tuple[tuple[object, TypeRef | LoopControlTypeRef, int], ...] = field(
        default=(),
        repr=False,
        compare=False,
        hash=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )


ValueEnvironment = Mapping[str, TypeRef]


@dataclass(frozen=True)
class LoopTypecheckContext:
    """Active loop typing contract for nested `continue` and `done` forms."""

    state_type_ref: TypeRef
    result_type_ref: TypeRef | None = None


@dataclass(frozen=True)
class TypecheckContext:
    """Recursive typecheck inputs carried through dispatch owners."""

    type_env: object
    value_env: ValueEnvironment
    binding_env: Mapping[str, object]
    proof_scope: object
    workflow_catalog: object | None
    procedure_catalog: object | None
    extern_environment: object | None
    command_boundary_environment: object | None
    active_phase_scope: object | None
    procedure_effects_by_name: Mapping[str, EffectSummary]
    workflow_effects_by_name: Mapping[str, EffectSummary]
    proc_ref_resolution_context: object | None
    prompt_catalog: object | None
    shared_union_field_capabilities: tuple[SharedUnionFieldCapability, ...]
    compiler_session: CompilerSession
    session_state: TypecheckSessionState
    session_artifact_allowed: bool = False
    allow_provisional_procedure_calls: bool = False


def snapshot_session_state(state: TypecheckSessionState) -> TypecheckSessionState:
    return TypecheckSessionState(
        function_catalog=state.function_catalog,
        proc_ref_value_env=dict(state.proc_ref_value_env),
        value_expr_env=dict(state.value_expr_env),
        loop_context=list(state.loop_context),
        generated_local_procedures=dict(state.generated_local_procedures),
        let_proc_rewrite_results=dict(state.let_proc_rewrite_results),
        pending_local_hook_preparer=state.pending_local_hook_preparer,
        workflow_signature=state.workflow_signature,
        procedure_hidden_context_signature=state.procedure_hidden_context_signature,
        compile_time_arguments=dict(state.compile_time_arguments),
        captured_references=dict(state.captured_references),
        shared_union_field_capabilities=tuple(state.shared_union_field_capabilities),
        loop_carrier_metadata_by_name=dict(
            state.loop_carrier_metadata_by_name
        ),
        loop_carrier_metadata_by_expr_key={
            expr_key: dict(metadata_by_signature)
            for expr_key, metadata_by_signature in (
                state.loop_carrier_metadata_by_expr_key.items()
            )
        },
        loop_carrier_families_by_expr_key=dict(
            state.loop_carrier_families_by_expr_key
        ),
        run_ref_origins_by_source_key=dict(
            state.run_ref_origins_by_source_key
        ),
        agent_origins_by_binding=dict(state.agent_origins_by_binding),
        run_ref_metadata_by_name=dict(state.run_ref_metadata_by_name),
        run_ref_metadata_by_expr_key={
            expr_key: dict(metadata_by_signature)
            for expr_key, metadata_by_signature in (
                state.run_ref_metadata_by_expr_key.items()
            )
        },
        parametric_specialization_requests=dict(
            state.parametric_specialization_requests
        ),
        retyped_specializations=state.retyped_specializations,
    )


def restore_session_state(
    state: TypecheckSessionState,
    snapshot: TypecheckSessionState,
) -> None:
    state.function_catalog = snapshot.function_catalog
    state.proc_ref_value_env = snapshot.proc_ref_value_env
    state.value_expr_env = snapshot.value_expr_env
    state.loop_context = list(snapshot.loop_context)
    state.generated_local_procedures = dict(snapshot.generated_local_procedures)
    state.let_proc_rewrite_results = dict(snapshot.let_proc_rewrite_results)
    state.pending_local_hook_preparer = snapshot.pending_local_hook_preparer
    state.workflow_signature = snapshot.workflow_signature
    state.procedure_hidden_context_signature = snapshot.procedure_hidden_context_signature
    state.compile_time_arguments = dict(snapshot.compile_time_arguments)
    state.captured_references = dict(snapshot.captured_references)
    state.shared_union_field_capabilities = tuple(snapshot.shared_union_field_capabilities)
    state.loop_carrier_metadata_by_name = dict(
        snapshot.loop_carrier_metadata_by_name
    )
    state.loop_carrier_metadata_by_expr_key = {
        expr_key: dict(metadata_by_signature)
        for expr_key, metadata_by_signature in (
            snapshot.loop_carrier_metadata_by_expr_key.items()
        )
    }
    state.loop_carrier_families_by_expr_key = dict(
        snapshot.loop_carrier_families_by_expr_key
    )
    state.run_ref_origins_by_source_key = dict(
        snapshot.run_ref_origins_by_source_key
    )
    state.agent_origins_by_binding = dict(snapshot.agent_origins_by_binding)
    state.run_ref_metadata_by_name = dict(snapshot.run_ref_metadata_by_name)
    state.run_ref_metadata_by_expr_key = {
        expr_key: dict(metadata_by_signature)
        for expr_key, metadata_by_signature in (
            snapshot.run_ref_metadata_by_expr_key.items()
        )
    }
    state.parametric_specialization_requests = dict(
        snapshot.parametric_specialization_requests
    )
    state.retyped_specializations = snapshot.retyped_specializations


def _values_match(left: object, right: object) -> bool:
    if left is right:
        return True
    try:
        comparison = left == right
        return comparison if isinstance(comparison, bool) else False
    except Exception:
        return False


def _merge_unique_outputs(
    root_name: str,
    outer: Mapping[_Key, _Value],
    completed: Mapping[_Key, _Value],
    *,
    values_match: Callable[[object, object], bool] = _values_match,
) -> dict[_Key, _Value]:
    merged = dict(outer)
    for key, value in completed.items():
        if key in outer and not values_match(outer[key], value):
            raise TypecheckSessionStateCollisionError(
                f"typecheck session output collision in {root_name}: {key!r}"
            )
        merged[key] = value
    return merged


def _specialization_requests_match(left: object, right: object) -> bool:
    semantic_fields = (
        "base_name",
        "specialized_name",
        "type_bindings",
        "proc_ref_bindings",
        "shared_union_field_capabilities",
        "remaining_params",
    )
    if not all(
        hasattr(left, field_name) and hasattr(right, field_name)
        for field_name in semantic_fields
    ):
        return _values_match(left, right)
    return all(
        _values_match(
            getattr(left, field_name),
            getattr(right, field_name),
        )
        for field_name in semantic_fields
    )


def _merge_nested_unique_outputs(
    root_name: str,
    outer: Mapping[_Key, Mapping[_NestedKey, _Value]],
    completed: Mapping[_Key, Mapping[_NestedKey, _Value]],
    *,
    values_match: Callable[[object, object], bool] = _values_match,
) -> dict[_Key, dict[_NestedKey, _Value]]:
    merged = {key: dict(values) for key, values in outer.items()}
    for key, completed_values in completed.items():
        merged[key] = _merge_unique_outputs(
            root_name,
            outer.get(key, {}),
            completed_values,
            values_match=values_match,
        )
    return merged


def merge_successful_session_outputs(
    outer: TypecheckSessionState,
    completed: TypecheckSessionState,
) -> TypecheckSessionState:
    """Merge persistent nested outputs without changing lexical state."""

    merged = snapshot_session_state(outer)
    merged.generated_local_procedures = _merge_unique_outputs(
        "generated_local_procedures",
        outer.generated_local_procedures,
        completed.generated_local_procedures,
    )
    merged.loop_carrier_metadata_by_name = _merge_unique_outputs(
        "loop_carrier_metadata_by_name",
        outer.loop_carrier_metadata_by_name,
        completed.loop_carrier_metadata_by_name,
    )
    merged.loop_carrier_metadata_by_expr_key = (
        _merge_nested_unique_outputs(
            "loop_carrier_metadata_by_expr_key",
            outer.loop_carrier_metadata_by_expr_key,
            completed.loop_carrier_metadata_by_expr_key,
        )
    )
    merged.loop_carrier_families_by_expr_key = _merge_unique_outputs(
        "loop_carrier_families_by_expr_key",
        outer.loop_carrier_families_by_expr_key,
        completed.loop_carrier_families_by_expr_key,
    )
    merged.run_ref_origins_by_source_key = _merge_unique_outputs(
        "run_ref_origins_by_source_key",
        outer.run_ref_origins_by_source_key,
        completed.run_ref_origins_by_source_key,
        values_match=lambda left, right: left == right,
    )
    merged.agent_origins_by_binding = _merge_unique_outputs(
        "agent_origins_by_binding",
        outer.agent_origins_by_binding,
        completed.agent_origins_by_binding,
        values_match=lambda left, right: left == right,
    )
    from .typecheck_run_ref import run_ref_metadata_equivalent

    merged.run_ref_metadata_by_name = _merge_unique_outputs(
        "run_ref_metadata_by_name",
        outer.run_ref_metadata_by_name,
        completed.run_ref_metadata_by_name,
        values_match=run_ref_metadata_equivalent,
    )
    merged.run_ref_metadata_by_expr_key = _merge_nested_unique_outputs(
        "run_ref_metadata_by_expr_key",
        outer.run_ref_metadata_by_expr_key,
        completed.run_ref_metadata_by_expr_key,
        values_match=run_ref_metadata_equivalent,
    )
    merged.parametric_specialization_requests = _merge_unique_outputs(
        "parametric_specialization_requests",
        outer.parametric_specialization_requests,
        completed.parametric_specialization_requests,
        values_match=_specialization_requests_match,
    )
    return merged


def consume_generated_local_procedures(
    state: TypecheckSessionState,
) -> tuple[TypedProcedureDef, ...]:
    """Return and clear generated `let-proc` procedures from the active pass."""

    procedures = tuple(state.generated_local_procedures.values())
    state.generated_local_procedures = {}
    return procedures


def reset_generated_local_procedure_state(
    state: TypecheckSessionState,
) -> None:
    """Clear compiler-pass-local `let-proc` generated state."""

    state.generated_local_procedures = {}
    state.let_proc_rewrite_results = {}


def set_active_workflow_signature(
    state: TypecheckSessionState,
    signature,
) -> None:
    """Record the current workflow signature for nested typecheck helpers."""

    state.workflow_signature = signature


def clear_active_workflow_signature(state: TypecheckSessionState) -> None:
    """Clear the active workflow signature after finishing one workflow body."""

    state.workflow_signature = None


def raise_required_lint(
    message: str,
    *,
    code: str,
    span: SourceSpan,
    form_path: tuple[str, ...],
    expansion_stack: tuple[object, ...] = (),
) -> None:
    raise LispFrontendCompileError(
        (
            required_lint_diagnostic(
                code,
                message=message,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
        )
    )


def raise_error(
    message: str,
    *,
    code: str,
    span: SourceSpan,
    form_path: tuple[str, ...],
    expansion_stack: tuple[object, ...] = (),
    notes: tuple[str, ...] = (),
    phased_delivery_diagnostic: PhasedDeliveryDiagnostic | None = None,
) -> None:
    raise LispFrontendCompileError(
        (
            LispFrontendDiagnostic(
                code=code,
                message=message,
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
                phase="typecheck",
                notes=notes,
                phased_delivery_diagnostic=phased_delivery_diagnostic,
            ),
        )
    )


def require_simple_parts(
    parts,
    *,
    place: str,
    code: str,
    advice: str = "bind this part with `let*` first and write its name here",
) -> None:
    """Refuse `place`, which holds an effect, unless each of its parts is simple (frontend specification 16.3).

    `code` is the code the place gave while it took no effect; a part that holds such a place
    itself keeps that place's code, so a program refused before is refused under the same code.
    """

    from .expression_traversal import first_effect_place_code, is_simple_value

    for part in parts:
        if not is_simple_value(part):
            raise_error(
                f"{place} holds an effect, so each of its parts must be simple: a literal, a name, a field "
                "read, or a provider, command, agent or workflow call, an operator application or a "
                f"constructor over simple parts; {advice}",
                code=first_effect_place_code(part) or code,
                span=part.span,
                form_path=part.form_path,
                expansion_stack=part.expansion_stack,
            )


def refuse_effect_place_in(exprs, *, where: str, advice: str) -> None:
    """Refuse the first value of `exprs` that holds an effect in a place surface coherence E1 opened.

    `where` (a procedure or function call's arguments, a `let-proc` local's body) admits nothing
    new: the place keeps the refusal and the code it had (frontend specification 16.3).
    """

    from .expression_traversal import first_effect_place

    for expr in exprs:
        place = first_effect_place(expr)
        if place is not None:
            node, code = place
            raise_error(
                f"{where} does not take a record or variant field, a list element, a path child, a map "
                f"source or an `:on-exhausted` value that holds an effect; {advice}",
                code=code,
                span=node.span,
                form_path=node.form_path,
                expansion_stack=node.expansion_stack,
            )


def raise_run_ref_placement_invalid(
    expr: ExprNode,
    *,
    reason: str,
) -> None:
    """Reject child-run work at its owning authored form or call boundary."""

    from .expression_traversal import walk_expr
    from .expressions import RunRefExpr

    owner = next(
        (candidate for candidate in walk_expr(expr) if isinstance(candidate, RunRefExpr)),
        expr,
    )
    raise_error(
        f"`run-ref` {reason}",
        code="run_ref_placement_invalid",
        span=owner.span,
        form_path=owner.form_path,
        expansion_stack=owner.expansion_stack,
    )


def _typed(*, expr: ExprNode, type_ref: TypeRef, effect: EffectSummary) -> TypedExpr:
    return TypedExpr(
        expr=expr,
        type_ref=type_ref,
        effect_summary=effect,
        span=expr.span,
        form_path=expr.form_path,
    )


def _literal_type_name(literal_kind: str) -> str:
    if literal_kind == "string":
        return "String"
    if literal_kind == "int":
        return "Int"
    if literal_kind == "bool":
        return "Bool"
    if literal_kind == "float":
        return "Float"
    raise ValueError(f"unsupported literal kind: {literal_kind}")


def _type_refs_compatible(expected: TypeRef, actual: TypeRef) -> bool:
    return type_refs_compatible(expected, actual)


def _unify_loop_control_types(
    left: TypeRef | LoopControlTypeRef,
    right: TypeRef | LoopControlTypeRef,
) -> LoopControlTypeRef | None:
    """Unify loop-control payloads across match arms when possible."""

    if not isinstance(left, LoopControlTypeRef) or not isinstance(right, LoopControlTypeRef):
        return None
    if left.state_type_ref != right.state_type_ref:
        return None
    if left.result_type_ref is None:
        return LoopControlTypeRef(
            state_type_ref=left.state_type_ref,
            result_type_ref=right.result_type_ref,
        )
    if right.result_type_ref is None:
        return LoopControlTypeRef(
            state_type_ref=left.state_type_ref,
            result_type_ref=left.result_type_ref,
        )
    if left.result_type_ref != right.result_type_ref:
        return None
    return LoopControlTypeRef(
        state_type_ref=left.state_type_ref,
        result_type_ref=left.result_type_ref,
    )


def _type_label(type_ref: TypeRef | LoopControlTypeRef) -> str:
    if isinstance(type_ref, LoopControlTypeRef):
        result_label = (
            "?"
            if type_ref.result_type_ref is None
            else _type_label(type_ref.result_type_ref)
        )
        return f"LoopControl[{_type_label(type_ref.state_type_ref)} -> {result_label}]"
    if isinstance(type_ref, VariantCaseTypeRef):
        return f"{type_ref.union_name}.{type_ref.variant_name}"
    if isinstance(type_ref, DiscriminantTypeRef):
        return f"{type_ref.union_name}.variant"
    return type_ref.name


def _literal_string(expr: ExprNode) -> str | None:
    if isinstance(expr, LiteralExpr) and expr.literal_kind == "string" and isinstance(expr.value, str):
        return expr.value
    return None


def _variant_has_field(variant_type: VariantCaseTypeRef, field_name: str) -> bool:
    return any(field.name == field_name for field in variant_type.definition.fields)


def _union_has_any_field(union_type: UnionTypeRef, field_name: str) -> bool:
    return any(field.name == field_name for variant in union_type.definition.variants for field in variant.fields)


def _span_contains(outer: SourceSpan | None, inner: SourceSpan) -> bool:
    if outer is None:
        return False
    if outer.start.path != inner.start.path or outer.end.path != inner.end.path:
        return False
    return outer.start.offset <= inner.start.offset and inner.end.offset <= outer.end.offset
