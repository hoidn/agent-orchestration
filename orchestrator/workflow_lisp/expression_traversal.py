"""Shared structural traversal for Workflow Lisp expressions."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import fields as dataclass_fields, is_dataclass, replace
from typing import Any, cast

from .expressions import (
    AgentExpr,
    ExposeExpr,
    LeadScopeExpr,
    WhenReadyExpr,
    NamedParallelExpr,
    ObserverExpr,
    BindProcExpr,
    CallExpr,
    CommandResultExpr,
    CompilerListNonemptyHeadExpr,
    ContinueExpr,
    DoneExpr,
    EnumMemberExpr,
    ExprNode,
    FieldAccessExpr,
    CondExpr,
    FunctionCallExpr,
    GeneratedRelpathSeedExpr,
    IfExpr,
    LetProcExpr,
    LetStarExpr,
    ListExpr,
    ListMapEffectExpr,
    ListMapExpr,
    LiteralExpr,
    LoopBodyFnExpr,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    LoopRecurExpr,
    MatchExpr,
    NameExpr,
    PathJoinUnderExpr,
    PhaseTargetExpr,
    PureOpExpr,
    ProcedureCallExpr,
    ProcRefLiteralExpr,
    ProviderBundlePathExpr,
    ProviderResultExpr,
    ProviderSlashCommand,
    RequestInputExpr,
    RecordUpdateExpr,
    RecordExpr,
    RunRefExpr,
    UnionVariantExpr,
    UnionVariantTagExpr,
    WithLiveProviderPeersExpr,
    WithLiveProvidersExpr,
    WithPhaseExpr,
    WorkflowRefLiteralExpr,
)
from .prompts import PromptApplicationExpr


def is_pure_projection_expr(
    expr: Any,
    *,
    allow_generated_relpath_seed: bool = False,
) -> bool:
    """Return whether one frontend expression can lower through pure projection."""

    if isinstance(
        expr,
        (
            LiteralExpr,
            EnumMemberExpr,
            NameExpr,
            FieldAccessExpr,
            PureOpExpr,
            ListExpr,
            ListMapExpr,
            CompilerListNonemptyHeadExpr,
            PathJoinUnderExpr,
            RecordUpdateExpr,
        ),
    ):
        return True
    if isinstance(expr, GeneratedRelpathSeedExpr):
        return allow_generated_relpath_seed
    if isinstance(expr, RecordExpr):
        return all(
            is_pure_projection_expr(
                field_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
            for _, field_expr in expr.fields
        )
    if isinstance(expr, UnionVariantExpr):
        return all(
            is_pure_projection_expr(
                field_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
            for _, field_expr in expr.fields
        )
    if isinstance(expr, IfExpr):
        return (
            is_pure_projection_expr(
                expr.condition_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
            and is_pure_projection_expr(
                expr.then_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
            and is_pure_projection_expr(
                expr.else_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
        )
    if isinstance(expr, LetStarExpr):
        return all(
            is_pure_projection_expr(
                binding_expr,
                allow_generated_relpath_seed=allow_generated_relpath_seed,
            )
            for _, binding_expr in expr.bindings
        ) and is_pure_projection_expr(
            expr.body,
            allow_generated_relpath_seed=allow_generated_relpath_seed,
        )
    return False


def command_operands(expr: CommandResultExpr):
    """Yield section, slot and value in expanded command source order."""
    sections = {
        "argv": tuple(("argv", index, value) for index, value in enumerate(expr.argv)),
        "inputs": tuple(("inputs", name, value) for name, value in expr.adapter_inputs),
    }
    return tuple(item for section in (expr.operand_order or ("argv", "inputs")) for item in sections[section])


def map_command_operands(expr: CommandResultExpr, transform):
    values = {(section, slot): transform(section, slot, value) for section, slot, value in command_operands(expr)}
    return replace(expr, argv=tuple(values["argv", index] for index in range(len(expr.argv))),
                   adapter_inputs=tuple((name, values["inputs", name]) for name, _ in expr.adapter_inputs))


# Expressions without a child expression: literals, names and field reads.
_LEAF_EXPRS = (
    NameExpr,
    LiteralExpr,
    EnumMemberExpr,
    UnionVariantTagExpr,
    FieldAccessExpr,
    PhaseTargetExpr,
    GeneratedRelpathSeedExpr,
    WorkflowRefLiteralExpr,
    ProcRefLiteralExpr,
)


def _control_children(expr):
    if isinstance(expr, ObserverExpr):
        return (expr.source_expr, expr.reviewer_expr, *((expr.join_expr,) if expr.join_expr is not None else ()))
    if isinstance(expr, WhenReadyExpr):
        return (expr.predicate, *expr.show, expr.body)
    if isinstance(expr, LeadScopeExpr):
        return (expr.agent, expr.body)
    if isinstance(expr, ExposeExpr):
        return (expr.call,)
    return tuple(child for branch in expr.branches for child in (branch.workspace, branch.body)
        if child is not None) + (expr.join_expr,)


def iter_child_exprs(expr: ExprNode) -> tuple[ExprNode, ...]:
    """Return the direct child expressions for one authored expression node."""

    if isinstance(expr, (ObserverExpr, LeadScopeExpr, ExposeExpr, NamedParallelExpr, WhenReadyExpr)):
        return _control_children(expr)
    if isinstance(expr, _LEAF_EXPRS):
        return ()
    if isinstance(expr, RecordExpr):
        return tuple(field_expr for _, field_expr in expr.fields)
    if isinstance(expr, PureOpExpr):
        return expr.args
    if isinstance(expr, ListExpr):
        return expr.items
    if isinstance(expr, ListMapExpr):
        return (expr.source_expr, expr.body_expr)
    if isinstance(expr, ListMapEffectExpr):
        maximum = (expr.max_expr,) if expr.max_expr is not None else ()
        workspace = (expr.workspace_expr,) if expr.workspace_expr is not None else ()
        return (expr.source_expr, *maximum, *workspace, expr.body_expr)
    if isinstance(expr, CompilerListNonemptyHeadExpr):
        return (expr.source_expr,)
    if isinstance(expr, PathJoinUnderExpr):
        return (expr.child_expr,)
    if isinstance(expr, RecordUpdateExpr):
        return (expr.base_expr,) + tuple(field_expr for _, field_expr in expr.overrides)
    if isinstance(expr, LoopStateSeedExpr):
        return tuple(field.value_expr for field in expr.fields)
    if isinstance(expr, LoopStateUpdateExpr):
        return (expr.base_expr,) + tuple(field_expr for _, field_expr in expr.overrides)
    if isinstance(expr, UnionVariantExpr):
        return tuple(field_expr for _, field_expr in expr.fields)
    if isinstance(expr, LetStarExpr):
        return tuple(binding_expr for _, binding_expr in expr.bindings) + (expr.body,)
    if isinstance(expr, IfExpr):
        return (expr.condition_expr, expr.then_expr, expr.else_expr)
    if isinstance(expr, CondExpr):
        children: list[ExprNode] = []
        for clause in expr.clauses:
            if clause.condition_expr is not None:
                children.append(clause.condition_expr)
            children.append(clause.result_expr)
        return tuple(children)
    if isinstance(expr, MatchExpr):
        return (expr.subject,) + tuple(arm.body for arm in expr.arms)
    if isinstance(expr, CallExpr):
        return tuple(binding_expr for _, binding_expr in expr.bindings)
    if isinstance(expr, RunRefExpr):
        commit = expr.source.commit
        return ((commit,) if not isinstance(commit, str) else ()) + tuple(
            value_expr for _, value_expr in expr.inputs
        )
    if isinstance(expr, FunctionCallExpr):
        return expr.args
    if isinstance(expr, ProcedureCallExpr):
        return expr.args
    if isinstance(expr, WithPhaseExpr):
        return (expr.ctx_expr, expr.body)
    if isinstance(expr, WithLiveProvidersExpr):
        return tuple(binding.value_expr for binding in expr.bindings) + (expr.body,)
    if isinstance(expr, WithLiveProviderPeersExpr):
        return tuple(
            binding.value_expr for binding in expr.bindings
        ) + (expr.body,)
    if isinstance(expr, BindProcExpr):
        return (expr.base_expr,) + tuple(binding.value_expr for binding in expr.bindings)
    if isinstance(expr, LetProcExpr):
        return tuple(binding.local_body for binding in expr.bindings) + (expr.body,)
    if isinstance(expr, ProviderResultExpr):
        prompt_children = (
            [fill.value_expr for fill in expr.prompt.fills]
            if isinstance(expr.prompt, PromptApplicationExpr)
            else [] if isinstance(expr.prompt, ProviderSlashCommand) else [expr.prompt]
        )
        children = [expr.provider, *prompt_children, *expr.inputs]
        if expr.prompt_dependencies is not None:
            children.extend(expr.prompt_dependencies.required)
            children.extend(expr.prompt_dependencies.optional)
        if expr.model is not None:
            children.append(expr.model)
        if expr.effort is not None:
            children.append(expr.effort)
        children.extend(each for each in (expr.fork_session, expr.continue_session) if each is not None)
        if expr.context_expr is not None:
            children.append(expr.context_expr)
        return tuple(children)
    if isinstance(expr, ProviderBundlePathExpr):
        return (expr.source_expr,)
    if isinstance(expr, CommandResultExpr):
        return tuple(value for _, _, value in command_operands(expr))
    if isinstance(expr, RequestInputExpr):
        question = tuple(fill.value_expr for fill in expr.question.fills) if isinstance(expr.question, PromptApplicationExpr) else (expr.question,)
        return (*question, *((expr.timeout_sec,) if expr.timeout_sec is not None else ()), *expr.show)
    if isinstance(expr, AgentExpr):
        return tuple(child for child in (expr.provider, expr.model, expr.effort) if child is not None)
    if isinstance(expr, ContinueExpr):
        return (expr.state_expr,)
    if isinstance(expr, DoneExpr):
        return (
            (expr.result_expr,)
            if expr.terminal_state_expr is None
            else (expr.result_expr, expr.terminal_state_expr)
        )
    if isinstance(expr, LoopRecurExpr):
        children: list[ExprNode] = [
            expr.max_iterations_expr,
            expr.initial_state_expr,
            expr.body_expr,
        ]
        if expr.on_exhausted_result_expr is not None:
            children.append(expr.on_exhausted_result_expr)
        return tuple(children)
    if isinstance(expr, LoopBodyFnExpr):
        return (expr.body_expr,)
    if isinstance(expr, PromptApplicationExpr):  # a prompt value outside `:prompt`
        return tuple(fill.value_expr for fill in expr.fills)
    raise TypeError(f"unsupported expression traversal node: {type(expr)!r}")


def _rebuild_with_replacements(
    expr: ExprNode,
    replacements: Mapping[int, ExprNode],
) -> ExprNode:
    """Rebuild one dataclass expression, swapping child nodes keyed by ``id``."""

    def _map_value(value: object) -> object:
        if isinstance(value, ExprNode):
            return replacements.get(id(value), value)
        if isinstance(value, tuple):
            return tuple(_map_value(item) for item in value)
        if isinstance(value, list):
            return [_map_value(item) for item in value]
        # Type references are checked owner facts, not expression children.
        # Rebuilding their nested declaration dataclasses loses the identity
        # keys used by FrontendTypeEnvironment for nominal ownership.
        from .type_env import TypeRef

        if isinstance(value, TypeRef):
            return value
        if is_dataclass(value) and not isinstance(value, type):
            return _map_node(value)
        return value

    def _map_node(node: object) -> object:
        updates = {
            field.name: _map_value(getattr(node, field.name))
            for field in dataclass_fields(node)
            if field.init and field.name not in {"run_ref_metadata", "run_ref_origin", "carrier_family", "owner_union", "discriminant_owner", "resolved_type_ref"}
        }
        return replace(node, **updates)

    return _map_node(expr)


def walk_expr(expr: ExprNode) -> Iterator[ExprNode]:
    """Yield one expression tree in deterministic pre-order."""

    yield expr
    for child in iter_child_exprs(expr):
        yield from walk_expr(child)


# The effect forms, operator applications and constructors: simple when each operand is.
_SIMPLE_APPLICATIONS = (
    AgentExpr, ProviderResultExpr, CommandResultExpr, CallExpr,
    PureOpExpr, RecordExpr, UnionVariantExpr, ListExpr, PathJoinUnderExpr,
)


def is_simple_value(expr: ExprNode) -> bool:
    """Whether `expr` is simple (frontend specification 16.3): a literal, a name, a field read, or a
    provider, command, agent or workflow call, an operator application other than `and`, `or` and
    `not`, or a record, variant, list or `path/join-under` whose operands are all simple.

    A simple value evaluates its effects one after another with no branch, so each is named by its
    ordinal alone. A place that surface coherence E1 opened takes an effect only in a simple value.
    A run reference keeps its own placement contract and is not simple. No procedure or function
    call is simple, whatever its callee holds: whether a call holds an
    effect is not known while callee summaries are provisional, and a pure procedure's call is a
    call in one pass and its inlined body in another. The test reads the form only, so it gives one
    answer in every pass and place.
    """

    if isinstance(expr, PureOpExpr) and expr.operator in ("and", "or", "not"):
        return False
    if isinstance(expr, _SIMPLE_APPLICATIONS):
        return all(is_simple_value(child) for child in iter_child_exprs(expr))
    return isinstance(expr, _LEAF_EXPRS)


def first_effect_place(expr: ExprNode) -> tuple[ExprNode, str] | None:
    """The first place in `expr`, innermost first, that holds an effect only since surface coherence
    E1, with the code the place gave before, or None. A refusal of a value around that place keeps
    that code."""

    for child in iter_child_exprs(expr):
        if (place := first_effect_place(child)) is not None:
            return place
    if any(getattr(expr, flag, False) for flag in ("effectful_fields", "effectful_items", "effectful_child")):
        return expr, "effect_not_permitted"
    if getattr(expr, "effectful_source", False):
        return expr, ("list_map_body_effect_forbidden" if isinstance(expr, ListMapExpr) else "list_map_effect_body_unsupported")
    code = getattr(expr, "effect_place_code", None)
    return None if code is None else (expr, code)


def first_effect_place_code(expr: ExprNode) -> str | None:
    """The code of `first_effect_place(expr)`, or None."""

    place = first_effect_place(expr)
    return None if place is None else place[1]


# Set by typecheck on a constructor, list, `list/map` or path form when an operand holds an effect.
_VALUE_EFFECT_FLAGS = ("effectful_fields", "effectful_items", "effectful_source", "effectful_child")


def holds_effect_in_a_value(expr: ExprNode) -> bool:
    """Whether a typed constructor, list, `list/map` source or path child in `expr` holds an effect.

    These are the places surface coherence E1 opened; no program that built before
    has one, so a lowering keyed on this changes no earlier program.
    """

    return any(getattr(node, flag, False) for node in walk_expr(expr) for flag in _VALUE_EFFECT_FLAGS)


def _map_group(expr, on_name, bound, on_free_callee):
    def visit(node, names=bound):
        return map_expr(node, on_name, bound=names, on_free_callee=on_free_callee)

    if isinstance(expr, ObserverExpr):
        return replace(expr, source_expr=visit(expr.source_expr),
            reviewer_expr=visit(expr.reviewer_expr, bound | {expr.context_name}),
            join_expr=visit(expr.join_expr, bound | {expr.source_name, expr.reviews_name}))
    return replace(expr,
        branches=tuple(replace(branch, workspace=visit(branch.workspace),
            body=visit(branch.body)) for branch in expr.branches),
        join_expr=visit(expr.join_expr, bound | {branch.name for branch in expr.branches}))


def map_expr(
    expr: object,
    on_name: Callable[[NameExpr], ExprNode],
    *,
    bound: frozenset[str] = frozenset(),
    on_free_callee: Callable[[str], None] | None = None,
) -> object:
    """Rebuild one expression, applying ``on_name`` to each free ``NameExpr``.

    ``on_name`` receives every ``NameExpr`` whose name is not locally bound
    and returns its replacement expression.  Binder forms thread their bound
    names so locally-scoped references are left untouched: sequential
    ``let*`` bindings, ``list/map`` binder names, per-arm ``match`` binding
    names, loop body binders, and local procedure parameter scopes all shadow
    outer references independently.  Nested containers and dataclass fields
    are traversed structurally; the original node is returned unchanged
    whenever no child was rewritten.

    ``on_free_callee`` optionally observes procedure-call names under those
    same scopes without rewriting callable references.
    """

    if isinstance(expr, ProcedureCallExpr) and on_free_callee is not None:
        if expr.callee_name not in bound:
            on_free_callee(expr.callee_name)
    if isinstance(expr, NameExpr):
        if expr.name in bound:
            return expr
        return on_name(expr)
    if isinstance(expr, FieldAccessExpr):
        rewritten_base = map_expr(expr.base, on_name, bound=bound, on_free_callee=on_free_callee)
        if rewritten_base is expr.base:
            return expr
        if isinstance(rewritten_base, FieldAccessExpr):
            return replace(
                expr,
                base=rewritten_base.base,
                fields=(*rewritten_base.fields, *expr.fields),
                shared_field_types=(
                    (*(rewritten_base.shared_field_types or (None,) * len(rewritten_base.fields)),
                     *(expr.shared_field_types or (None,) * len(expr.fields)))
                    if rewritten_base.shared_field_types or expr.shared_field_types else ()
                ),
            )
        if isinstance(rewritten_base, NameExpr):
            return replace(expr, base=rewritten_base)
        # A field access is only ever name-rooted. When the base resolved to a
        # non-name value, keep the original NameExpr base rather than emitting
        # an invalid non-Name-rooted FieldAccessExpr; the caller owns how a
        # non-name substitution is handled.
        return expr
    if isinstance(expr, (ObserverExpr, NamedParallelExpr)):
        return _map_group(expr, on_name, bound, on_free_callee)
    if isinstance(expr, LetStarExpr):
        retained_input = expr.condition_normalization_input
        rewritten_retained_input = (
            map_expr(retained_input, on_name, bound=bound, on_free_callee=on_free_callee)
            if retained_input is not None
            else None
        )
        local_bound = set(bound)
        rewritten_bindings: list[tuple[str, ExprNode]] = []
        changed = False
        for binding_name, binding_expr in expr.bindings:
            rewritten_binding = map_expr(
                binding_expr,
                on_name,
                bound=frozenset(local_bound),
                on_free_callee=on_free_callee,
            )
            rewritten_bindings.append((binding_name, cast(ExprNode, rewritten_binding)))
            changed = changed or rewritten_binding is not binding_expr
            local_bound.add(binding_name)
        rewritten_body = map_expr(
            expr.body,
            on_name,
            bound=frozenset(local_bound),
            on_free_callee=on_free_callee,
        )
        changed = changed or rewritten_body is not expr.body
        changed = changed or rewritten_retained_input is not retained_input
        if not changed:
            return expr
        return replace(
            expr,
            bindings=tuple(rewritten_bindings),
            body=rewritten_body,
            condition_normalization_input=rewritten_retained_input,
        )
    if isinstance(expr, (ListMapExpr, ListMapEffectExpr)):
        rewritten_source = map_expr(expr.source_expr, on_name, bound=bound, on_free_callee=on_free_callee)
        workspace = expr.workspace_expr if isinstance(expr, ListMapEffectExpr) else None
        rewritten_workspace = (
            map_expr(workspace, on_name, bound=bound | {expr.binder_name}, on_free_callee=on_free_callee)
            if workspace is not None else None
        )
        maximum = expr.max_expr if isinstance(expr, ListMapEffectExpr) else None
        rewritten_max = (
            map_expr(maximum, on_name, bound=bound, on_free_callee=on_free_callee)
            if maximum is not None else None
        )
        rewritten_body = map_expr(
            expr.body_expr,
            on_name,
            bound=bound | {expr.binder_name},
            on_free_callee=on_free_callee,
        )
        if (
            rewritten_source is expr.source_expr
            and rewritten_body is expr.body_expr
            and rewritten_workspace is workspace
            and rewritten_max is maximum
        ):
            return expr
        return replace(
            expr,
            source_expr=rewritten_source,
            body_expr=rewritten_body,
            **({"workspace_expr": rewritten_workspace, "max_expr": rewritten_max}
               if isinstance(expr, ListMapEffectExpr) else {}),
        )
    if isinstance(expr, MatchExpr):
        rewritten_subject = map_expr(expr.subject, on_name, bound=bound, on_free_callee=on_free_callee)
        changed = rewritten_subject is not expr.subject
        rewritten_arms: list[object] = []
        for arm in expr.arms:
            rewritten_arm_body = map_expr(
                arm.body,
                on_name,
                bound=bound | {arm.binding_name},
                on_free_callee=on_free_callee,
            )
            changed = changed or rewritten_arm_body is not arm.body
            if rewritten_arm_body is arm.body:
                rewritten_arms.append(arm)
            else:
                rewritten_arms.append(replace(arm, body=rewritten_arm_body))
        if not changed:
            return expr
        return replace(
            expr,
            subject=rewritten_subject,
            arms=tuple(rewritten_arms),
        )
    if isinstance(expr, LoopBodyFnExpr):
        rewritten_body = map_expr(
            expr.body_expr,
            on_name,
            bound=bound | {expr.binding_name},
            on_free_callee=on_free_callee,
        )
        if rewritten_body is expr.body_expr:
            return expr
        return replace(expr, body_expr=rewritten_body)
    if isinstance(expr, LoopRecurExpr):
        rewritten_body = map_expr(
            expr.body_expr,
            on_name,
            bound=bound | {expr.binding_name},
            on_free_callee=on_free_callee,
        )
        changed = rewritten_body is not expr.body_expr
        changed_updates: dict[str, object] = {}
        if changed:
            changed_updates["body_expr"] = rewritten_body
        for field_name in ("max_iterations_expr", "initial_state_expr"):
            current = getattr(expr, field_name)
            rewritten = map_expr(current, on_name, bound=bound, on_free_callee=on_free_callee)
            changed = changed or rewritten is not current
            if rewritten is not current:
                changed_updates[field_name] = rewritten
        if expr.on_exhausted_result_expr is not None:
            # the loop binder is in scope in `:on-exhausted` (specification §13)
            current = expr.on_exhausted_result_expr
            rewritten = map_expr(current, on_name, bound=bound | {expr.binding_name}, on_free_callee=on_free_callee)
            changed = changed or rewritten is not current
            if rewritten is not current:
                changed_updates["on_exhausted_result_expr"] = rewritten
        if not changed:
            return expr
        return replace(expr, **changed_updates)
    if isinstance(expr, LetProcExpr):
        local_names = {binding.local_name for binding in expr.bindings}
        bindings = tuple(replace(binding, local_body=map_expr(binding.local_body, on_name,
            bound=bound | local_names | {param.name for param in binding.params},
            on_free_callee=on_free_callee)) for binding in expr.bindings)
        body = map_expr(expr.body, on_name, bound=bound | local_names, on_free_callee=on_free_callee)
        return replace(expr, binding=bindings[0], additional_bindings=bindings[1:], body=body)
    if isinstance(expr, tuple):
        rewritten_items = tuple(
            map_expr(item, on_name, bound=bound, on_free_callee=on_free_callee) for item in expr
        )
        if all(
            rewritten is original
            for rewritten, original in zip(
                rewritten_items,
                expr,
                strict=True,
            )
        ):
            return expr
        return rewritten_items
    if isinstance(expr, list):
        rewritten_items = [
            map_expr(item, on_name, bound=bound, on_free_callee=on_free_callee) for item in expr
        ]
        if all(
            rewritten is original
            for rewritten, original in zip(
                rewritten_items,
                expr,
                strict=True,
            )
        ):
            return expr
        return rewritten_items
    if isinstance(expr, Mapping):
        rewritten_items = {
            key: map_expr(item, on_name, bound=bound, on_free_callee=on_free_callee)
            for key, item in expr.items()
        }
        if all(
            rewritten_items[key] is item
            for key, item in expr.items()
        ):
            return expr
        return rewritten_items
    if is_dataclass(expr) and not isinstance(expr, type):
        changed_updates: dict[str, object] = {}
        for field in dataclass_fields(expr):
            if not field.init or field.name in {"run_ref_metadata", "run_ref_origin", "carrier_family", "owner_union", "discriminant_owner", "resolved_type_ref"}:
                continue
            current = getattr(expr, field.name)
            rewritten = map_expr(current, on_name, bound=bound, on_free_callee=on_free_callee)
            if rewritten is not current:
                changed_updates[field.name] = rewritten
        if changed_updates:
            return replace(expr, **changed_updates)
        return expr
    return expr


def free_expr_names(
    expr: object,
    *,
    bound: frozenset[str] = frozenset(),
    include_callees: bool = False,
) -> set[str]:
    """Return the free ``NameExpr`` names referenced by one expression."""

    names: set[str] = set()

    def collect(node: NameExpr) -> NameExpr:
        names.add(node.name)
        return node

    map_expr(
        expr, collect, bound=bound,
        on_free_callee=names.add if include_callees else None,
    )
    return names


def stamp_capture_origin(expr, *, binding_env, value_env):
    """Retain creation provenance on free captured reads only."""
    def stamp(node):
        if node.capture_origin is not None or node.name not in binding_env:
            return node
        return replace(node, capture_origin=(binding_env[node.name], value_env[node.name]))
    return map_expr(expr, stamp)
