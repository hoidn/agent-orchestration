"""Frontend-local conditional classification and predicate rendering."""

from __future__ import annotations

import dataclasses
import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .effects import EffectSummary
from .expression_traversal import _rebuild_with_replacements, iter_child_exprs, walk_expr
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
    GeneratedRelpathSeedExpr,
    IfExpr,
    LeadScopeExpr,
    LetProcExpr,
    LetStarExpr,
    ListExpr,
    ListMapEffectExpr,
    ListMapExpr,
    LiteralExpr,
    LoopRecurExpr,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    MatchArm,
    MatchExpr,
    NameExpr,
    NamedParallelExpr,
    PathJoinUnderExpr,
    PhaseTargetExpr,
    ProcRefLiteralExpr,
    ProcedureCallExpr,
    ProviderBundlePathExpr,
    ProviderResultExpr,
    PureOpExpr,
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
from .type_env import PrimitiveTypeRef, TypeRef


@dataclass(frozen=True)
class LiteralBoolCondition:
    value: bool


@dataclass(frozen=True)
class BoolRefCondition:
    base_name: str
    fields: tuple[str, ...]


ConditionShape = LiteralBoolCondition | BoolRefCondition


@dataclass(frozen=True)
class PureExprCondition:
    expr: ExprNode


ConditionShape = LiteralBoolCondition | BoolRefCondition | PureExprCondition


def classify_condition_expr(
    expr: ExprNode,
    *,
    type_ref: TypeRef,
    allow_pure_projection: bool = False,
) -> ConditionShape:
    """Classify one `if` condition into the lowering subset.

    ``allow_pure_projection`` admits the broader pure-projection terminal
    surface (enum members, record/list values, nested pure ``if``) produced by
    the target-2.26 normalizer. It stays off so the legacy 2.25 projectability
    gate is byte-for-byte unchanged.
    """

    if type_ref != PrimitiveTypeRef(name="Bool"):
        _raise_condition_error(
            expr,
            code="if_condition_not_bool",
            message="`if` condition must resolve to exact `Bool`",
        )
    if isinstance(expr, LiteralExpr) and expr.literal_kind == "bool":
        return LiteralBoolCondition(value=bool(expr.value))
    if isinstance(expr, NameExpr):
        return BoolRefCondition(base_name=expr.name, fields=())
    if isinstance(expr, FieldAccessExpr):
        return BoolRefCondition(
            base_name=expr.base.name,
            fields=tuple(expr.fields),
        )
    if allow_pure_projection:
        from .expression_traversal import is_pure_projection_expr

        if is_pure_projection_expr(expr):
            return PureExprCondition(expr=expr)
    elif _is_projectable_pure_bool_expr(expr):
        return PureExprCondition(expr=expr)
    _raise_condition_error(
        expr,
        code="if_condition_not_projectable",
        message="`if` condition must lower from a Bool literal or already-typed Bool ref",
    )


def render_condition_predicate(
    shape: ConditionShape,
    *,
    local_values: Mapping[str, Any],
) -> dict[str, Any]:
    """Render one classified condition as a shared typed predicate payload."""

    if isinstance(shape, LiteralBoolCondition):
        return {
            "compare": {
                "left": shape.value,
                "op": "eq",
                "right": True,
            }
        }
    resolved = _resolve_condition_ref(shape, local_values=local_values)
    if isinstance(resolved, bool):
        return {
            "compare": {
                "left": resolved,
                "op": "eq",
                "right": True,
            }
        }
    if isinstance(resolved, str):
        return {
            "artifact_bool": {
                "ref": resolved,
            }
        }
    if isinstance(shape, PureExprCondition):
        raise ValueError("pure boolean conditions require WCC pure-projection lowering")
    raise ValueError("Bool ref condition did not resolve to a shared ref or literal bool")


def _resolve_condition_ref(
    shape: BoolRefCondition | PureExprCondition,
    *,
    local_values: Mapping[str, Any],
) -> str | bool | None:
    if isinstance(shape, PureExprCondition):
        return None
    current: Any = local_values.get(shape.base_name)
    if isinstance(current, LiteralExpr) and current.literal_kind == "bool":
        current = bool(current.value)
    for field_name in shape.fields:
        if isinstance(current, Mapping):
            current = current.get(field_name)
        else:
            return None
        if isinstance(current, LiteralExpr) and current.literal_kind == "bool":
            current = bool(current.value)
    if isinstance(current, (bool, str)):
        return current
    return None


def _is_projectable_pure_bool_expr(expr: ExprNode) -> bool:
    if isinstance(expr, (LiteralExpr, NameExpr, FieldAccessExpr)):
        return True
    if isinstance(expr, PureOpExpr):
        return all(_is_projectable_pure_bool_expr(arg) for arg in expr.args)
    if isinstance(expr, LetStarExpr):
        return all(_is_projectable_pure_bool_expr(binding_expr) for _, binding_expr in expr.bindings) and _is_projectable_pure_bool_expr(expr.body)
    if isinstance(expr, IfExpr):
        return (
            _is_projectable_pure_bool_expr(expr.condition_expr)
            and _is_projectable_pure_bool_expr(expr.then_expr)
            and _is_projectable_pure_bool_expr(expr.else_expr)
        )
    return False


def _raise_condition_error(expr: ExprNode, *, code: str, message: str) -> None:
    raise LispFrontendCompileError(
        (
            LispFrontendDiagnostic(
                code=code,
                message=message,
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=getattr(expr, "expansion_stack", ()),
            ),
        )
    )


@dataclass(frozen=True)
class NormalizedCondition:
    """One normalized target-2.26 strict-Boolean `if` condition.

    ``bindings`` are compiler-owned ``let*`` bindings evaluated left-to-right
    before the pure ``terminal`` is routed. ``true_env``/``false_env`` are the
    branch path environments reserved for Task 3 proof refinement; Task 2
    carries them through unchanged.
    """

    bindings: tuple[tuple[str, ExprNode], ...]
    terminal: ExprNode
    type_ref: TypeRef
    effect_summary: EffectSummary
    true_env: object | None
    false_env: object | None


_EFFECT_EXPRS: tuple[type, ...] = (
    AgentExpr,
    ProviderResultExpr,
    CommandResultExpr,
    RunRefExpr,
    CallExpr,
    ProcedureCallExpr,
)

_LIVE_SCOPE_EXPRS = (LeadScopeExpr, NamedParallelExpr)

# Scope/lifecycle owners are handled by dedicated rebuilders below, never by
# the generic effect traversal: their body/arm bindings must stay inside
# the owner that supplies their names/lifecycle rather than hoist to the
# enclosing condition prefix.

# Composite value/call expressions traversed for nested `and`/`or`. Loop-control
# terminals (`continue`/`done`) are normalized in place: their state/result
# children fold any condition-owned Bool projection without binding the control
# form itself, which stays inside its loop body.
_COMPOSITE_VALUE_EXPRS: tuple[type, ...] = (
    FunctionCallExpr,
    RecordExpr,
    UnionVariantExpr,
    RecordUpdateExpr,
    ListExpr,
    CompilerListNonemptyHeadExpr,
    PathJoinUnderExpr,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    BindProcExpr,
    ContinueExpr,
    DoneExpr,
)

# Closed expression variants that carry no condition-owned child and are safe
# terminals.
_LEAF_EXPRS: tuple[type, ...] = (
    NameExpr,
    LiteralExpr,
    EnumMemberExpr,
    UnionVariantTagExpr,
    FieldAccessExpr,
    PhaseTargetExpr,
    GeneratedRelpathSeedExpr,
    WorkflowRefLiteralExpr,
    ProcRefLiteralExpr,
    # Intentional leaf: ``iter_child_exprs`` yields ``source_expr`` here, but
    # that child is path-typed and can never carry a Bool `and`/`or`, so
    # treating the bundle path as a closed terminal is safe.
    ProviderBundlePathExpr,
)


# Every node kind that can perform an effect. A post-expansion `and`/`or` whose
# subtree reaches any of these must not be folded without bindings (the fold
# would emit a raw effect condition that WCC's value consumer cannot route).
_EFFECT_NODE_TYPES: tuple[type, ...] = _EFFECT_EXPRS + _LIVE_SCOPE_EXPRS + (
    WithLiveProvidersExpr,
    WithLiveProviderPeersExpr,
    LoopRecurExpr,
    ListMapEffectExpr,
)


# Control/value spine forms inside a loop body. In the loop-body normalizer
# these are rebuilt in place (never bound) so the `done`/`continue` terminals
# stay directly reachable by loop lowering.
_LOOP_SPINE_EXPRS: tuple[type, ...] = (
    IfExpr,
    LetStarExpr,
    MatchExpr,
    LoopRecurExpr,
    WithLiveProvidersExpr,
    WithLiveProviderPeersExpr,
)


def _contains_effect(expr: ExprNode) -> bool:
    """Return whether one expression subtree contains any effect node."""

    if isinstance(expr, _EFFECT_NODE_TYPES):
        return True
    return any(_contains_effect(child) for child in iter_child_exprs(expr))


def _is_helper_expanded(expr: ExprNode) -> bool:
    """Return whether one expression was inserted by helper expansion."""

    from .syntax import HelperExpansionFrame, ProcedureExpansionFrame

    return any(
        isinstance(frame, (HelperExpansionFrame, ProcedureExpansionFrame))
        for frame in getattr(expr, "expansion_stack", ())
    )

def normalize_condition_expr(
    expr: ExprNode,
    *,
    type_ref: TypeRef,
    effect_summary: EffectSummary,
    closed_program: bool = False,
) -> NormalizedCondition:
    """Normalize one exact-``Bool`` condition into bindings plus pure terminal.

    Every target-2.26 ``and``/``or`` (including pure and literal operands)
    becomes a nested short-circuit ``IfExpr``, effects are bound exactly once
    in left-to-right order, ``not`` evaluates once and inverts, nested
    ``if``/``match`` values reuse the existing non-tail control join, and the
    terminal is a literal, ref, or existing pure projection.
    """

    prefix, terminal = _normalize_operand(expr, path=(), closed_program=closed_program)
    return NormalizedCondition(
        bindings=prefix,
        terminal=terminal,
        type_ref=type_ref,
        effect_summary=effect_summary,
        true_env=None,
        false_env=None,
    )


def _normalize_operand(
    expr: ExprNode,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    if isinstance(expr, PureOpExpr) and expr.operator in {"and", "or"}:
        return _normalize_short_circuit(expr, path=path, closed_program=closed_program)
    if isinstance(expr, PureOpExpr) and expr.operator == "not":
        return _normalize_not(expr, path=path, closed_program=closed_program)
    if isinstance(expr, PureOpExpr):
        return _normalize_pure_op(expr, path=path, closed_program=closed_program)
    if isinstance(expr, IfExpr):
        return _normalize_if_value(expr, path=path, closed_program=closed_program)
    if isinstance(expr, LetStarExpr):
        return _normalize_let_value(expr, path=path, closed_program=closed_program)
    if isinstance(expr, MatchExpr):
        return _normalize_match_value(expr, path=path, closed_program=closed_program)
    if isinstance(expr, (ListMapExpr, ListMapEffectExpr)):
        return _normalize_list_map(expr, path=path, closed_program=closed_program)
    if isinstance(expr, LoopRecurExpr):
        return _normalize_loop_recur(expr, path=path, closed_program=closed_program)
    if isinstance(expr, WithLiveProvidersExpr):
        return _normalize_with_live_providers(expr, path=path, closed_program=closed_program)
    if isinstance(expr, WithLiveProviderPeersExpr):
        return _normalize_with_live_provider_peers(expr, path=path, closed_program=closed_program)
    if isinstance(expr, WithPhaseExpr):
        return _normalize_with_phase(expr, path=path, closed_program=closed_program)
    if isinstance(expr, LetProcExpr):
        return _normalize_let_proc(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _LIVE_SCOPE_EXPRS):
        name = _condition_binding_name(expr, role="value", path=path)
        return ((name, expr),), _name_expr(name, expr)
    if isinstance(expr, _EFFECT_EXPRS):
        return _normalize_effect_operand(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _COMPOSITE_VALUE_EXPRS):
        return _normalize_composite(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _LEAF_EXPRS):
        return (), expr
    raise TypeError(
        f"unhandled condition operand variant {type(expr).__name__}; "
        "add an explicit scope-preserving handler"
    )


def _normalize_short_circuit(
    expr: PureOpExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    # Twin of ``fold_pure_short_circuit``: both fold `and`/`or` into nested
    # `if`; this one also hoists each operand into a compiler binding. The
    # nested-`if` topology must stay identical in both.
    operator = expr.operator
    normalized = tuple(
        _normalize_operand(arg, path=path + (index,), closed_program=closed_program)
        for index, arg in enumerate(expr.args)
    )
    first_prefix, first_terminal = normalized[0]
    rest = normalized[1:]
    if operator == "and":
        inner = _literal_bool(True, expr)
        for prefix, terminal in reversed(rest):
            inner = _wrap_bindings(
                prefix,
                IfExpr(
                    condition_expr=terminal,
                    then_expr=inner,
                    else_expr=_literal_bool(False, expr),
                    span=expr.span,
                    form_path=expr.form_path,
                    expansion_stack=expr.expansion_stack,
                ),
                expr,
            )
        terminal_if = IfExpr(
            condition_expr=first_terminal,
            then_expr=inner,
            else_expr=_literal_bool(False, expr),
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    else:
        inner = _literal_bool(False, expr)
        for prefix, terminal in reversed(rest):
            inner = _wrap_bindings(
                prefix,
                IfExpr(
                    condition_expr=terminal,
                    then_expr=_literal_bool(True, expr),
                    else_expr=inner,
                    span=expr.span,
                    form_path=expr.form_path,
                    expansion_stack=expr.expansion_stack,
                ),
                expr,
            )
        terminal_if = IfExpr(
            condition_expr=first_terminal,
            then_expr=_literal_bool(True, expr),
            else_expr=inner,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    binding_name = _condition_binding_name(expr, role="short_circuit", path=path)
    return (*first_prefix, (binding_name, terminal_if)), _name_expr(binding_name, expr)


def _normalize_not(
    expr: PureOpExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    prefix, terminal = _normalize_operand(expr.args[0], path=path + (0,), closed_program=closed_program)
    return prefix, dataclasses.replace(expr, args=(terminal,))


def _normalize_pure_op(
    expr: PureOpExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    bindings: list[tuple[str, ExprNode]] = []
    args: list[ExprNode] = []
    for index, arg in enumerate(expr.args):
        prefix, terminal = _normalize_operand(arg, path=path + (index,), closed_program=closed_program)
        bindings.extend(prefix)
        args.append(terminal)
    return tuple(bindings), dataclasses.replace(expr, args=tuple(args))


def _normalize_if_value(
    expr: IfExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    condition_prefix, condition_terminal = _normalize_operand(
        expr.condition_expr,
        path=path + (0,),
        closed_program=closed_program,
    )
    then_prefix, then_terminal = _normalize_operand(expr.then_expr, path=path + (1,), closed_program=closed_program)
    else_prefix, else_terminal = _normalize_operand(expr.else_expr, path=path + (2,), closed_program=closed_program)
    nested_if = dataclasses.replace(
        expr,
        condition_expr=condition_terminal,
        then_expr=_wrap_bindings(then_prefix, then_terminal, expr.then_expr),
        else_expr=_wrap_bindings(else_prefix, else_terminal, expr.else_expr),
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (*condition_prefix, (binding_name, nested_if)), _name_expr(binding_name, expr)


def _normalize_let_value(
    expr: LetStarExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    # Keep each authored `let*` binding in its own lexical scope; normalize
    # binding expressions and the body but do not export authored names to the
    # enclosing condition prefix (that would break shadowing).
    body_prefix, body_terminal = _normalize_operand(
        expr.body,
        path=path + (len(expr.bindings),),
        closed_program=closed_program,
    )
    nested_let = dataclasses.replace(
        _normalize_let_bindings(expr, path=path, normalize=_normalize_operand, closed_program=closed_program),
        body=_wrap_bindings(body_prefix, body_terminal, expr.body),
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (
        ((binding_name, nested_let),),
        _name_expr(binding_name, expr),
    )


def _normalize_match_value(
    expr: MatchExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    subject_prefix, subject_terminal = _normalize_operand(expr.subject, path=path + (0,), closed_program=closed_program)
    arms: list[MatchArm] = []
    for index, arm in enumerate(expr.arms):
        arm_prefix, arm_terminal = _normalize_operand(arm.body, path=path + (1 + index,), closed_program=closed_program)
        arms.append(
            MatchArm(
                variant_name=arm.variant_name,
                binding_name=arm.binding_name,
                body=_wrap_bindings(arm_prefix, arm_terminal, arm.body),
                span=arm.span,
                form_path=arm.form_path,
                expansion_stack=arm.expansion_stack,
                binding_label=arm.binding_label,
                scope_identity=arm.binding_identity or arm.scope_identity,
            )
        )
    nested_match = MatchExpr(
        subject=subject_terminal,
        arms=tuple(arms),
        span=expr.span,
        form_path=expr.form_path,
        expansion_stack=expr.expansion_stack,
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (*subject_prefix, (binding_name, nested_match)), _name_expr(binding_name, expr)


def _normalize_list_map(
    expr: ListMapExpr | ListMapEffectExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    # The source evaluates in the enclosing scope; body bindings stay inside
    # the binder/iteration scope so they never leave the per-item execution.
    source_prefix, source_terminal = _normalize_operand(expr.source_expr, path=path + (0,), closed_program=closed_program)
    body_prefix, body_terminal = _normalize_operand(expr.body_expr, path=path + (1,), closed_program=closed_program)
    workspace_fields = {}
    if isinstance(expr, ListMapEffectExpr) and expr.workspace_expr is not None:
        workspace_prefix, workspace_terminal = _normalize_operand(expr.workspace_expr, path=path + (2,), closed_program=closed_program)
        workspace_fields["workspace_expr"] = _wrap_bindings(workspace_prefix, workspace_terminal, expr.workspace_expr)
    rebuilt = dataclasses.replace(
        expr,
        source_expr=source_terminal,
        body_expr=_wrap_bindings(body_prefix, body_terminal, expr.body_expr),
        **workspace_fields,
    )
    if isinstance(expr, ListMapEffectExpr):
        binding_name = _condition_binding_name(expr, role="effect", path=path)
        return (*source_prefix, (binding_name, rebuilt)), _name_expr(binding_name, expr)
    return source_prefix, rebuilt


def _normalize_loop_recur(
    expr: LoopRecurExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    head_prefix, rebuilt = _normalize_loop_recur_parts(
        expr,
        path=path,
        closed_program=closed_program,
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (*head_prefix, (binding_name, rebuilt)), _name_expr(binding_name, expr)


def _normalize_loop_recur_parts(
    expr: LoopRecurExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool,
) -> tuple[tuple[tuple[str, ExprNode], ...], LoopRecurExpr]:
    # Bounds/seed evaluate in the enclosing scope. The loop body normalizes in
    # its iteration scope (state-dependent `and`/`or` folds, the `done`/
    # `continue` spine stays intact); exhaustion bindings wrap inside the
    # exhaustion branch so they only execute on exhaustion.
    max_prefix, max_terminal = _normalize_operand(
        expr.max_iterations_expr,
        path=path + (0,),
        closed_program=closed_program,
    )
    init_prefix, init_terminal = _normalize_operand(
        expr.initial_state_expr,
        path=path + (1,),
        closed_program=closed_program,
    )
    order = expr.operand_evaluation_order or (":max", ":state")
    if len(order) != 2 or set(order) != {":max", ":state"}:
        raise AssertionError("loop operand order must contain :max and :state exactly once")
    prefix_by_name = {":max": max_prefix, ":state": init_prefix}
    head_prefix = tuple(
        binding
        for operand_name in (order if closed_program else (":max", ":state"))
        for binding in prefix_by_name[operand_name]
    )
    body_prefix, body_terminal = _normalize_loop_body(
        expr.body_expr,
        path=path + (2,),
        closed_program=closed_program,
    )
    on_exhausted = expr.on_exhausted_result_expr
    if on_exhausted is not None:
        exhausted_prefix, exhausted_terminal = _normalize_operand(
            on_exhausted,
            path=path + (3,),
            closed_program=closed_program,
        )
        on_exhausted = _wrap_bindings(
            exhausted_prefix,
            exhausted_terminal,
            on_exhausted,
        )
    rebuilt = dataclasses.replace(
        expr,
        max_iterations_expr=max_terminal,
        initial_state_expr=init_terminal,
        body_expr=_wrap_bindings(body_prefix, body_terminal, expr.body_expr),
        on_exhausted_result_expr=on_exhausted,
    )
    return head_prefix, rebuilt


def _normalize_loop_body(
    expr: ExprNode,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    """Normalize one loop body inside its iteration scope.

    Like ``_normalize_operand``, except control/value spine forms are rebuilt
    in place rather than bound, preserving the ``done``/``continue`` terminals
    loop lowering requires.
    """

    if closed_program and isinstance(expr, LoopRecurExpr):
        return _normalize_loop_recur_parts(
            expr,
            path=path,
            closed_program=True,
        )
    if isinstance(expr, _LIVE_SCOPE_EXPRS):
        return _normalize_operand(expr, path=path, closed_program=closed_program)

    if isinstance(expr, PureOpExpr) and expr.operator in {"and", "or"}:
        return _normalize_short_circuit(expr, path=path, closed_program=closed_program)
    if isinstance(expr, PureOpExpr) and expr.operator == "not":
        return _normalize_not(expr, path=path, closed_program=closed_program)
    if isinstance(expr, PureOpExpr):
        return _normalize_pure_op(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _EFFECT_EXPRS):
        return _normalize_effect_operand(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _LEAF_EXPRS):
        return (), expr
    if isinstance(expr, IfExpr):
        return _normalize_loop_body_if(expr, path=path, closed_program=closed_program)
    if isinstance(expr, MatchExpr):
        return _normalize_loop_body_match(expr, path=path, closed_program=closed_program)
    if isinstance(expr, LetStarExpr):
        return _normalize_loop_body_let(expr, path=path, closed_program=closed_program)
    if isinstance(expr, (ListMapExpr, ListMapEffectExpr)):
        return _normalize_list_map(expr, path=path, closed_program=closed_program)
    if isinstance(expr, _LOOP_SPINE_EXPRS) or isinstance(
        expr, _COMPOSITE_VALUE_EXPRS
    ):
        return _normalize_loop_body_composite(expr, path=path, closed_program=closed_program)
    raise TypeError(
        f"unhandled loop-body operand variant {type(expr).__name__}; "
        "add an explicit scope-preserving handler"
    )


def _normalize_loop_body_if(
    expr: IfExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    condition_prefix, condition_terminal = _normalize_loop_body(
        expr.condition_expr,
        path=path + (0,),
        closed_program=closed_program,
    )
    then_prefix, then_terminal = _normalize_loop_body(expr.then_expr, path=path + (1,), closed_program=closed_program)
    else_prefix, else_terminal = _normalize_loop_body(expr.else_expr, path=path + (2,), closed_program=closed_program)
    rebuilt = dataclasses.replace(
        expr,
        condition_expr=condition_terminal,
        then_expr=_wrap_bindings(then_prefix, then_terminal, expr.then_expr),
        else_expr=_wrap_bindings(else_prefix, else_terminal, expr.else_expr),
    )
    return condition_prefix, rebuilt

def _normalize_loop_body_match(
    expr: MatchExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    subject_prefix, subject_terminal = _normalize_loop_body(
        expr.subject,
        path=path + (0,),
        closed_program=closed_program,
    )
    arms: list[MatchArm] = []
    for index, arm in enumerate(expr.arms):
        arm_prefix, arm_terminal = _normalize_loop_body(arm.body, path=path + (1 + index,), closed_program=closed_program)
        arms.append(
            MatchArm(
                variant_name=arm.variant_name,
                binding_name=arm.binding_name,
                body=_wrap_bindings(arm_prefix, arm_terminal, arm.body),
                span=arm.span,
                form_path=arm.form_path,
                expansion_stack=arm.expansion_stack,
                binding_label=arm.binding_label,
                scope_identity=arm.binding_identity or arm.scope_identity,
            )
        )
    rebuilt = MatchExpr(
        subject=subject_terminal,
        arms=tuple(arms),
        span=expr.span,
        form_path=expr.form_path,
        expansion_stack=expr.expansion_stack,
    )
    return subject_prefix, rebuilt


def _normalize_loop_body_let(
    expr: LetStarExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    body_prefix, body_terminal = _normalize_loop_body(
        expr.body,
        path=path + (len(expr.bindings),),
        closed_program=closed_program,
    )
    rebuilt = dataclasses.replace(
        _normalize_let_bindings(expr, path=path, normalize=_normalize_loop_body, closed_program=closed_program),
        body=_wrap_bindings(body_prefix, body_terminal, expr.body),
    )
    return (), rebuilt


# A normalizer of one operand: `_normalize_operand` or `_normalize_loop_body`, the hoisted bindings and the terminal.
_Normalizer = Callable[..., tuple[tuple[tuple[str, ExprNode], ...], ExprNode]]

# The per-binding tuples of a `let*`, parallel to its bindings.
_LET_PARALLEL_FIELDS = ("binding_labels", "binding_identities", "binding_capture_sources")


def _normalize_let_bindings(
    expr: LetStarExpr,
    *,
    path: tuple[int, ...],
    normalize: _Normalizer,
    closed_program: bool,
) -> LetStarExpr:
    """``expr`` with each binding's value normalized by ``normalize`` (the body is the caller's).

    - A binding read from its binder (``binding_capture_sources``) whose right side is one effect is left alone:
      closed elaboration reads the binder, and that right side is only the history of the value (normalized, a
      generic call's history became a ``let*`` closed elaboration could not type). A composite history, such as
      ``(+ k E)``, is normalized as before: leaving it alone built the same values under another digest.
    - A ``bind-proc`` bound here keeps each bound value read from its binder, and in a closed program binds a bound
      value holding an effect whole to a fresh name (``_normalize_bind_proc``).
    - In a closed program, a binding whose value normalizes to a compile-time reference (``bind-proc``,
      ``proc-ref``) keeps that reference as its value and takes the hoisted bindings as siblings just before it,
      so it stays a reference binding; the hoisted names are fresh and see exactly the scope the value saw.
    - Any other binding wraps its hoisted bindings around its value.

    Where the first three rules differ from wrapping, the wrapped form failed: a reference binding wrapped in
    hoisted bindings is refused by the strict pass (``proc_ref_literal_required``) and closed elaboration does
    not lower it. Outside closed programs (the typechecker's ``if`` and ``cond``) the splice is not applied:
    there it let the strict pass accept bindings that closed elaboration then crashes on.
    """

    bindings: list[tuple[str, ExprNode]] = []
    origins: list[int | None] = []  # the source index of each new binding; None for a spliced one
    for index, (binding_name, binding_expr) in enumerate(expr.bindings):
        if (_parallel_entry(expr.binding_capture_sources, index) is not None
                and isinstance(binding_expr, _EFFECT_EXPRS)):
            bindings.append((binding_name, binding_expr))
        else:
            value_path = path + (index,)
            prefix, terminal = (
                _normalize_bind_proc(binding_expr, path=value_path, normalize=normalize, closed_program=closed_program,
                                     bind_whole=closed_program)
                if isinstance(binding_expr, BindProcExpr)
                else normalize(binding_expr, path=value_path, closed_program=closed_program)
            )
            if closed_program and isinstance(terminal, (BindProcExpr, ProcRefLiteralExpr)):
                bindings.extend(prefix)
                origins.extend([None] * len(prefix))
                bindings.append((binding_name, terminal))
            else:
                bindings.append((binding_name, _wrap_bindings(prefix, terminal, binding_expr)))
        origins.append(index)
    if len(bindings) == len(expr.bindings):
        return dataclasses.replace(expr, bindings=tuple(bindings))
    padded = {
        name: tuple(None if origin is None else _parallel_entry(getattr(expr, name), origin) for origin in origins)
        for name in _LET_PARALLEL_FIELDS
        if getattr(expr, name)
    }
    return dataclasses.replace(expr, bindings=tuple(bindings), **padded)


def _parallel_entry(entries: tuple, index: int):
    return entries[index] if index < len(entries) else None


def _normalize_loop_body_composite(
    expr: ExprNode,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    children = iter_child_exprs(expr)
    if not children:
        return (), expr
    hoisted: list[tuple[str, ExprNode]] = []
    replacements: dict[int, ExprNode] = {}
    for index, child in enumerate(children):
        if not isinstance(child, ExprNode):
            continue
        child_prefix, child_terminal = _normalize_loop_body(
            child,
            path=path + (index,),
            closed_program=closed_program,
        )
        hoisted.extend(child_prefix)
        replacements[id(child)] = child_terminal
    return (
        tuple(hoisted),
        _rebuild_with_replacements(expr, replacements),
    )


def _normalize_with_phase(
    expr: WithPhaseExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    # The phase context evaluates in the enclosing scope; the phase body
    # evaluates inside the phase scope, so its generated bindings stay inside
    # the body. The complete wrapper result is bound once through the generic
    # non-linear join like other control values.
    ctx_prefix, ctx_terminal = _normalize_operand(expr.ctx_expr, path=path + (0,), closed_program=closed_program)
    body_prefix, body_terminal = _normalize_operand(expr.body, path=path + (1,), closed_program=closed_program)
    rebuilt = dataclasses.replace(
        expr,
        ctx_expr=ctx_terminal,
        body=_wrap_bindings(body_prefix, body_terminal, expr.body),
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (*ctx_prefix, (binding_name, rebuilt)), _name_expr(binding_name, expr)


def _normalize_let_proc(
    expr: LetProcExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    body_prefix, body_terminal = _normalize_operand(expr.body, path=path + (0,), closed_program=closed_program)
    nested = dataclasses.replace(
        expr,
        body=_wrap_bindings(body_prefix, body_terminal, expr.body),
    )
    binding_name = _condition_binding_name(expr, role="value", path=path)
    return (
        ((binding_name, nested),),
        _name_expr(binding_name, expr),
    )

def _normalize_live_provider_owner(
    expr: WithLiveProvidersExpr | WithLiveProviderPeersExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    # Member value expressions are provider performs owned by the group: keep
    # the provider node itself as the member (WCC validates the closed perform)
    # and wrap any generated member-child binding inside the member `value_expr`
    # so it executes within the live-provider lifecycle rather than acquiring
    # outer state ancestry. The settlement body evaluates inside the owner
    # where the member names are bound, so its bindings stay inside the body.
    new_bindings = []
    for index, binding in enumerate(expr.bindings):
        child_prefix, terminal = _normalize_composite(
            binding.value_expr,
            path=path + (index,),
            closed_program=closed_program,
        )
        new_bindings.append(
            dataclasses.replace(
                binding,
                value_expr=_wrap_bindings(
                    child_prefix,
                    terminal,
                    binding.value_expr,
                ),
            )
        )
    body_prefix, body_terminal = _normalize_operand(
        expr.body,
        path=path + (len(expr.bindings),),
        closed_program=closed_program,
    )
    rebuilt = dataclasses.replace(
        expr,
        bindings=tuple(new_bindings),
        body=_wrap_bindings(body_prefix, body_terminal, expr.body),
    )
    binding_name = _condition_binding_name(expr, role="effect", path=path)
    return (
        ((binding_name, rebuilt),),
        _name_expr(binding_name, expr),
    )


def _normalize_with_live_providers(
    expr: WithLiveProvidersExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    return _normalize_live_provider_owner(expr, path=path, closed_program=closed_program)


def _normalize_with_live_provider_peers(
    expr: WithLiveProviderPeersExpr,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    return _normalize_live_provider_owner(expr, path=path, closed_program=closed_program)


def _normalize_effect_operand(
    expr: ExprNode,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    binding_name = _condition_binding_name(expr, role="effect", path=path)
    # Normalize ordinary expression children (arguments/inputs) before binding
    # the parent; body-scoped children (live-provider settlement bodies) keep
    # their bindings inside the wrapper via _normalize_composite's guard.
    child_prefix, rebuilt = _normalize_composite(expr, path=path, closed_program=closed_program)
    return (*child_prefix, (binding_name, rebuilt)), _name_expr(binding_name, expr)


def _normalize_composite(
    expr: ExprNode,
    *,
    path: tuple[int, ...],
    closed_program: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], ExprNode]:
    if closed_program and isinstance(expr, BindProcExpr):
        return _normalize_bind_proc(expr, path=path, normalize=_normalize_operand, closed_program=True)
    children = iter_child_exprs(expr)
    if not children:
        return (), expr
    hoisted: list[tuple[str, ExprNode]] = []
    replacements: dict[int, ExprNode] = {}
    for index, child in enumerate(children):
        if not isinstance(child, ExprNode):
            continue
        child_prefix, child_terminal = _normalize_operand(child, path=path + (index,), closed_program=closed_program)
        hoisted.extend(child_prefix)
        replacements[id(child)] = child_terminal
    return tuple(hoisted), _rebuild_with_replacements(expr, replacements)


def _normalize_bind_proc(
    expr: BindProcExpr,
    *,
    path: tuple[int, ...],
    normalize: _Normalizer,
    closed_program: bool,
    bind_whole: bool = False,
) -> tuple[tuple[tuple[str, ExprNode], ...], BindProcExpr]:
    """One ``bind-proc`` with its base and bound values normalized by ``normalize``.

    A value read from its binder (``_is_history``) is kept: elaboration reads the binder, so that right side is
    history and hoisting its effects would run them again. With ``bind_whole`` (a ``let*``-bound ``bind-proc`` in a
    closed program), a value holding an effect is bound whole to a fresh name, the spelling an author writes
    (``(a (+ y E)) (h (bind-proc ... :a a))``): hoisting only the effect left a computed value beside it that a
    reference passed on could not be lowered from, and the program built and then failed at run time."""

    prefix, base = normalize(expr.base_expr, path=path + (0,), closed_program=closed_program)
    hoisted = list(prefix)
    bindings = []
    for index, binding in enumerate(expr.bindings):
        value, value_path = binding.value_expr, path + (index + 1,)
        if _is_history(binding, closed_program):
            pass
        elif bind_whole and not isinstance(value, BindProcExpr) and _contains_effect(value):
            name = _condition_binding_name(value, role="bound", path=value_path)
            hoisted.append((name, _wrap_bindings(*normalize(value, path=value_path, closed_program=closed_program),
                                                 value)))
            value = _name_expr(name, value)
        else:
            prefix, value = normalize(value, path=value_path, closed_program=closed_program)
            hoisted.extend(prefix)
        bindings.append(dataclasses.replace(binding, value_expr=value))
    return tuple(hoisted), dataclasses.replace(expr, base_expr=base, bindings=tuple(bindings))


def _is_history(binding, closed_program: bool) -> bool:
    """Whether a bound value is read from its binder (``source_binding_identity``, a whole-binding origin such as a
    ``let-proc`` capture) and so is kept as it is. Outside closed programs a value that reads a procedure parameter
    is not (``_reads_procedure_parameter``)."""

    value = binding.value_expr
    return (
        binding.source_binding_identity is not None
        and not isinstance(value, BindProcExpr)
        and (closed_program or not _reads_procedure_parameter(value))
    )


def _reads_procedure_parameter(expr: ExprNode) -> bool:
    """Whether a captured value reads a parameter of the procedure it is written in (its free names' binders).

    The typechecker's normalization keeps such a value hoisted as before, so its program stays refused: kept as
    history, the program builds until the closed build folds a literal argument into the parameter, which crashes
    (``Renamer.ref``, the effectful-literal class, open)."""

    return any(
        isinstance(node, NameExpr)
        and node.capture_origin is not None
        and getattr(node.capture_origin[0], "kind", None) == "root"
        and "defworkflow" not in getattr(node.capture_origin[0], "path", ("defworkflow",))
        for node in walk_expr(expr)
    )


def normalize_expanded_conditions(expr: ExprNode) -> ExprNode:
    """Fold helper-inserted pure ``and``/``or`` after helper expansion.

    The frontend ``if`` typechecker already normalizes authored conditions
    (hoisting effects with the exact effect summary). Helper bodies are
    inlined later, so a pure ``and``/``or`` authored there re-enters the
    condition; this pass only folds those operators back into nested
    ``IfExpr`` and is idempotent (no effect hoisting, no new bindings).
    """


    if isinstance(expr, PureOpExpr) and expr.operator in {"and", "or"}:
        # Only fold exact helper-expansion clones (a `HelperExpansionFrame`
        # present in the expansion stack). Authored pure `and`/`or` in a value
        # position is folded later by WCC value elaboration, and authored
        # condition `and`/`or` is normalized by the `if` typechecker; folding
        # authored subtrees here would hoist/rewrite non-condition forms.
        if not _is_helper_expanded(expr) or _contains_effect(expr):
            return expr
        normalized_args = tuple(
            normalize_expanded_conditions(arg)
            for arg in expr.args
        )
        return fold_pure_short_circuit(
            dataclasses.replace(expr, args=normalized_args)
        )
    if isinstance(expr, PureOpExpr):
        return dataclasses.replace(
            expr,
            args=tuple(
                normalize_expanded_conditions(arg)
                for arg in expr.args
            ),
        )
    children = iter_child_exprs(expr)
    retained_input = (
        normalize_expanded_conditions(
            expr.condition_normalization_input,
        )
        if isinstance(expr, LetStarExpr)
        and expr.condition_normalization_input is not None
        else None
    )
    if not children:
        if isinstance(expr, LetStarExpr) and retained_input is not None:
            return dataclasses.replace(
                expr,
                condition_normalization_input=retained_input,
            )
        return expr
    replacements = {
        id(child): normalize_expanded_conditions(
            child
        )
        for child in children
        if isinstance(child, ExprNode)
    }
    if not replacements:
        return expr
    rebuilt = _rebuild_with_replacements(expr, replacements)
    if isinstance(rebuilt, LetStarExpr) and retained_input is not None:
        return dataclasses.replace(
            rebuilt,
            condition_normalization_input=retained_input,
        )
    return rebuilt


def fold_pure_short_circuit(expr: PureOpExpr) -> IfExpr:
    """Fold one pure ``and``/``or`` into nested ``if`` without bindings.

    Twin of ``_normalize_short_circuit``: both fold `and`/`or` into nested
    `if`; this one emits no compiler bindings. The nested-`if` topology must
    stay identical in both.
    """

    operator = expr.operator
    if operator == "and":
        inner = _literal_bool(True, expr)
        for terminal in reversed(expr.args[1:]):
            inner = IfExpr(
                condition_expr=terminal,
                then_expr=inner,
                else_expr=_literal_bool(False, expr),
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        return IfExpr(
            condition_expr=expr.args[0],
            then_expr=inner,
            else_expr=_literal_bool(False, expr),
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    inner = _literal_bool(False, expr)
    for terminal in reversed(expr.args[1:]):
        inner = IfExpr(
            condition_expr=terminal,
            then_expr=_literal_bool(True, expr),
            else_expr=inner,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    return IfExpr(
        condition_expr=expr.args[0],
        then_expr=_literal_bool(True, expr),
        else_expr=inner,
        span=expr.span,
        form_path=expr.form_path,
        expansion_stack=expr.expansion_stack,
    )


def _wrap_bindings(
    prefix: tuple[tuple[str, ExprNode], ...],
    terminal: ExprNode,
    source_expr: ExprNode,
) -> ExprNode:
    if not prefix:
        return terminal
    return LetStarExpr(
        bindings=prefix,
        body=terminal,
        span=source_expr.span,
        form_path=source_expr.form_path,
        expansion_stack=source_expr.expansion_stack,
        binding_labels=(None,) * len(prefix),
    )


def _restore_condition_inputs(expr: ExprNode) -> ExprNode:
    """Replace generated condition wrappers with their retained typed input."""

    if isinstance(expr, LetStarExpr) and expr.condition_normalization_input is not None:
        return _restore_condition_inputs(expr.condition_normalization_input)
    replacements = {
        id(child): _restore_condition_inputs(child)
        for child in iter_child_exprs(expr)
        if isinstance(child, ExprNode)
    }
    return _rebuild_with_replacements(expr, replacements) if replacements else expr


def _select_closed_condition_inputs(expr: ExprNode) -> ExprNode:
    if isinstance(expr, LetStarExpr) and expr.condition_normalization_input is not None:
        semantic_input = expr.condition_normalization_input
        if isinstance(semantic_input, IfExpr):
            condition_input = _restore_condition_inputs(semantic_input.condition_expr)
            prefix, terminal = _normalize_operand(
                condition_input,
                path=(),
                closed_program=True,
            )
            rebuilt = dataclasses.replace(
                semantic_input,
                condition_expr=terminal,
                then_expr=_select_closed_condition_inputs(semantic_input.then_expr),
                else_expr=_select_closed_condition_inputs(semantic_input.else_expr),
            )
            return _wrap_bindings(prefix, rebuilt, expr)
        if isinstance(semantic_input, LetStarExpr):
            if len(semantic_input.bindings) != 1:
                raise AssertionError("retained terminal cond input must have one discard row")
            discard_name, condition_expr = semantic_input.bindings[0]
            condition_input = _restore_condition_inputs(condition_expr)
            prefix, terminal = _normalize_operand(
                condition_input,
                path=(),
                closed_program=True,
            )
            return LetStarExpr(
                bindings=(*prefix, (discard_name, terminal)),
                body=_select_closed_condition_inputs(semantic_input.body),
                span=semantic_input.span,
                form_path=semantic_input.form_path,
                expansion_stack=semantic_input.expansion_stack,
                binding_labels=(
                    (None,) * len(prefix)
                    + (
                        semantic_input.binding_labels[0]
                        if len(semantic_input.binding_labels) == 1
                        else None,
                    )
                ),
            )
        raise AssertionError(
            f"unsupported retained condition input {type(semantic_input).__name__}"
        )
    replacements = {
        id(child): _select_closed_condition_inputs(child)
        for child in iter_child_exprs(expr)
        if isinstance(child, ExprNode)
    }
    return _rebuild_with_replacements(expr, replacements) if replacements else expr


def prepare_closed_condition_expr(expr: ExprNode) -> ExprNode:
    """Select retained typed condition inputs and normalize each exactly once."""

    return _select_closed_condition_inputs(expr)


def _name_expr(name: str, source_expr: ExprNode) -> NameExpr:
    return NameExpr(
        name=name,
        span=source_expr.span,
        form_path=source_expr.form_path,
        expansion_stack=source_expr.expansion_stack,
    )


def _literal_bool(value: bool, source_expr: ExprNode) -> LiteralExpr:
    return LiteralExpr(
        value=value,
        literal_kind="bool",
        span=source_expr.span,
        form_path=source_expr.form_path,
        expansion_stack=source_expr.expansion_stack,
    )


def _condition_binding_name(
    source_expr: ExprNode,
    *,
    role: str,
    path: tuple[int, ...],
) -> str:
    safe_role = "".join(char if char.isalnum() else "_" for char in role).strip("_")
    basis = repr(
        (
            tuple(source_expr.form_path),
            role,
            tuple(path),
            source_expr.span.start.offset,
            source_expr.span.end.offset,
        )
    )
    digest = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]
    return f"__cond_{safe_role}_{digest}"


@dataclass(frozen=True)
class CondClauseRewrite:
    """One typechecked ``cond`` clause prepared for nested-``if`` erasure.

    ``condition_bindings``/``condition_terminal`` are the normalized condition
    (bindings plus pure terminal), ``result_expr`` is the already-typechecked
    clause body, and ``true_proof_context``/``false_proof_context`` carry the
    branch proof facts the same way ``IfExpr`` does. ``span``/``form_path``/
    ``expansion_stack`` are the authored clause's provenance, retained on every
    generated node.
    """

    condition_bindings: tuple[tuple[str, ExprNode], ...]
    condition_input: ExprNode
    condition_terminal: ExprNode
    result_expr: ExprNode
    true_proof_context: object | None
    false_proof_context: object | None
    span: Any
    form_path: tuple[str, ...]
    expansion_stack: Any


def rewrite_cond_clauses(
    clauses: Sequence["CondClauseRewrite"],
    *,
    final_expr: ExprNode,
) -> ExprNode:
    """Fold ordered ``cond`` clauses into nested normalized ``IfExpr``.

    ``final_expr`` is the already-typechecked continuation (an ``else`` body, or
    the final exhaustive clause's body, possibly wrapped with its normalized
    condition bindings). Clauses fold right-to-left so each earlier clause's
    false continuation is the nested remainder; each clause's condition bindings
    wrap its own generated ``if`` inside a ``let*``.
    """

    result = final_expr
    for clause in reversed(clauses):
        nested_if = IfExpr(
            condition_expr=clause.condition_terminal,
            then_expr=clause.result_expr,
            else_expr=result,
            span=clause.span,
            form_path=clause.form_path,
            expansion_stack=clause.expansion_stack,
            true_proof_context=clause.true_proof_context,
            false_proof_context=clause.false_proof_context,
        )
        if clause.condition_bindings:
            result = LetStarExpr(
                bindings=clause.condition_bindings,
                body=nested_if,
                span=clause.span,
                form_path=clause.form_path,
                expansion_stack=clause.expansion_stack,
                binding_labels=(None,) * len(clause.condition_bindings),
                condition_normalization_input=dataclasses.replace(
                    nested_if,
                    condition_expr=clause.condition_input,
                ),
            )
        else:
            result = nested_if
    return result
