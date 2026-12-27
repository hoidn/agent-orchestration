"""Frontend syntax, typing and lowering for scoped leads and named branches."""

from dataclasses import replace

from .effects import LiveParallelEffect, UsesProviderEffect, effect_summary_from_direct, merge_effect_summaries
from .expressions import (
    ExposeExpr, LeadScopeExpr, NameExpr, NamedBranch, NamedParallelExpr, ObserverExpr, ProcedureCallExpr,
    ProviderResultExpr, ProviderSlashCommand, WhenReadyExpr, _elaborate,
)
from .syntax import SyntaxIdentifier, SyntaxKeyword, SyntaxList, syntax_head
from .type_env import PathTypeRef, PrimitiveTypeRef
from .typecheck_context import raise_error


def _refuse(node, message, code, form_path=()):
    raise_error(message, code=code, span=node.span, form_path=getattr(node, "form_path", form_path),
        expansion_stack=node.expansion_stack)


def _observation_spelling(datum):
    if len(datum.items) != 3 or not isinstance(datum.items[1], SyntaxList):
        return False
    bindings = datum.items[1].items
    if len(bindings) != 2 or not isinstance(bindings[1], SyntaxList) or len(bindings[1].items) != 2:
        return False
    watch = bindings[1].items[1]
    return (isinstance(watch, SyntaxList) and len(watch.items) >= 3
        and (head := syntax_head(watch)) is not None and head.resolved_name == "watch"
        and isinstance(watch.items[1], SyntaxList)
        and any(isinstance(part, SyntaxKeyword) and part.value in {":every", ":max"} for part in watch.items[2:]))


def elaborate_live(datum, *, form_path, bound_names, procedure_names, session_state):
    head, *args = datum.items
    kind = head.resolved_name
    if kind in {"with-observer", "watch"} or kind == "parallel" and _observation_spelling(datum):
        from .observer import elaborate_observer
        return elaborate_observer(datum, form_path=form_path, bound_names=bound_names,
            procedure_names=procedure_names, session_state=session_state)

    def parse(node, names=bound_names):
        return _elaborate(node, form_path=form_path, bound_names=names,
            procedure_names=procedure_names, session_state=session_state)

    metadata = dict(span=datum.span, form_path=form_path, expansion_stack=datum.expansion_stack)
    if kind == "__when-ready__":
        from .timing import parse_guard
        return parse_guard(datum, parse, session_state.prompt_catalog, metadata)
    if kind == "with-lead":
        if len(args) != 2 or not isinstance(args[0], SyntaxIdentifier):
            _refuse(datum, "with-lead requires a lexical Agent name and one body", "lead_scope_shape", form_path)
        return LeadScopeExpr(agent=parse(args[0]), body=parse(args[1]), **metadata)
    if kind == "expose":
        if len(args) != 1:
            _refuse(datum, "expose requires one direct provider or agent call", "live_exposure", form_path)
        return ExposeExpr(call=parse(args[0]), **metadata)
    if len(args) != 2 or not isinstance(args[0], SyntaxList) or not args[0].items:
        _refuse(datum, "parallel requires named branches and a pure join", "live_group_shape", form_path)
    siblings = {row.items[0].resolved_name for row in args[0].items if isinstance(row, SyntaxList)
        and row.items and isinstance(row.items[0], SyntaxIdentifier)}
    branches = tuple(_parse_branch(row, parse, form_path, siblings) for row in args[0].items)
    names = {row.name for row in branches}
    if len(names) != len(branches):
        _refuse(datum, "parallel branch names must be distinct", "live_group_shape", form_path)
    return NamedParallelExpr(branches=branches, join_expr=parse(args[1], bound_names | names), **metadata)


def _parse_branch(row, parse, form_path, siblings):
    from .timing import parse_timer
    if (not isinstance(row, SyntaxList) or len(row.items) not in {2, 4}
            or not isinstance(row.items[0], SyntaxIdentifier)):
        _refuse(row, "parallel branches require a name, optional :workspace and body", "live_group_shape", form_path)
    workspace = None
    if len(row.items) == 4:
        key = row.items[1]
        if not isinstance(key, SyntaxKeyword) or key.value != ":workspace":
            _refuse(key, "expected :workspace in parallel branch", "live_group_shape", form_path)
        workspace = parse(row.items[2])
    name = row.items[0].resolved_name
    timer, body = parse_timer(row.items[-1], parse, siblings, name)
    if timer and workspace is not None:
        _refuse(row, "a timer is read-only", "timing_workspace")
    return NamedBranch(name, workspace, body, timer=timer)


def typecheck_live(expr, *, context, recurse, typed_factory, expected_type):
    if isinstance(expr, ObserverExpr):
        from .observer import typecheck_observer
        return typecheck_observer(expr, context=context, recurse=recurse, typed_factory=typed_factory)
    if isinstance(expr, WhenReadyExpr):
        from .timing import check_guard
        return check_guard(expr, context, recurse, typed_factory, expected_type)
    if isinstance(expr, ExposeExpr):
        if not isinstance(expr.call, (ProviderResultExpr, ProcedureCallExpr)):
            _refuse(expr, "expose requires one direct provider or agent call", "live_exposure")
        call = recurse(expr.call)
        if not isinstance(call.expr, ProviderResultExpr) or isinstance(call.expr.prompt, ProviderSlashCommand):
            _refuse(expr, "expose requires one direct provider or agent call", "live_exposure")
        return replace(call, expr=replace(call.expr, expose=True))
    if isinstance(expr, LeadScopeExpr):
        from .typecheck_agents import AGENT_TYPE, agent_origins

        if not isinstance(expr.agent, NameExpr) or recurse(expr.agent).type_ref != AGENT_TYPE:
            _refuse(expr, "with-lead requires a lexical Agent name", "lead_scope_agent")
        body = recurse(expr.body, expected_type=expected_type)
        _require_data_result(body, context)
        origins = tuple(sorted(agent_origins(expr.agent, context)))
        service = effect_summary_from_direct(direct_effects=tuple(
            UsesProviderEffect(subject=tuple(name.split("."))) for name in origins))
        return typed_factory(expr=replace(expr, body=body.expr, result_type_ref=body.type_ref, origins=origins),
            type_ref=body.type_ref, effect=merge_effect_summaries(service, body.effect_summary))
    return _typecheck_branches(expr, context, recurse, typed_factory, expected_type)


def _require_data_result(typed, context):
    from .contracts import is_transportable_result_type
    from .typecheck_agents import require_no_agent
    from .typecheck_structural_values import _require_value

    _require_value(typed, place="this live body", holder="live form")
    expr = typed.expr
    require_no_agent(typed.type_ref, where="a live result", span=expr.span,
        form_path=expr.form_path, expansion_stack=expr.expansion_stack)
    if not is_transportable_result_type(typed.type_ref, type_env=context.type_env):
        _refuse(expr, "live work must return a checked data value", "live_result_type")


def _require_pure(typed, code):
    if typed.effect_summary.direct_effects or typed.effect_summary.transitive_effects:
        _refuse(typed.expr, "parallel workspace and join expressions must be pure", code)


def _typecheck_branches(expr, context, recurse, typed_factory, expected_type):
    from .typecheck_proofs import _allocate_binding_identity
    from .timing import check_timer_body

    results = [effect_summary_from_direct(direct_effects=(LiveParallelEffect(),))]
    branches = []
    for branch in expr.branches:
        workspace = _typecheck_workspace(branch.workspace, recurse)
        body = recurse(branch.body)
        _require_data_result(body, context)
        identity = branch.binding_identity or _allocate_binding_identity(context.binding_env,
            form_path=expr.form_path, kind="parallel-branch", name=branch.name, node=branch.body)
        results.append(body.effect_summary)
        value, result = (check_timer_body(body, branch.timer, context) if branch.timer
            else (body.expr, body.type_ref))
        branches.append(replace(branch, workspace=workspace, body=value,
            result_type_ref=result, binding_identity=identity))
    _check_timer_sources(branches)
    join = recurse(expr.join_expr,
        value_env={**context.value_env, **{branch.name: branch.result_type_ref for branch in branches}},
        binding_env={**context.binding_env, **{branch.name: branch.binding_identity for branch in branches}},
        expected_type=expected_type)
    _require_pure(join, "live_group_join")
    _require_data_result(join, context)
    return typed_factory(expr=replace(expr, branches=tuple(branches), join_expr=join.expr,
        result_type_ref=join.type_ref), type_ref=join.type_ref,
        effect=merge_effect_summaries(*results, join.effect_summary))


def _check_timer_sources(branches):
    siblings = {branch.name: branch for branch in branches}
    for branch in branches:
        if branch.timer is None:
            continue
        source = siblings[branch.timer.source]
        if source.timer or (branch.timer.action == "steer" and not isinstance(source.body, ProviderResultExpr)):
            _refuse(branch.body, "invalid timer source or steering destination", "timing_source")


def _typecheck_workspace(workspace, recurse):
    if workspace is None:
        return None
    typed = recurse(workspace)
    _require_pure(typed, "live_group_workspace")
    if not isinstance(typed.type_ref, PathTypeRef) and typed.type_ref != PrimitiveTypeRef(name="String"):
        _refuse(workspace, "parallel workspace must have String or path type", "live_group_workspace")
    return typed.expr


def elaborate_live_body(expr, *, scope, value_env, compile_time_bindings, **inputs):
    if isinstance(expr, ObserverExpr):
        from .observer import elaborate_group_body
        return elaborate_group_body(expr, scope=scope, value_env=value_env,
            compile_time_bindings=compile_time_bindings, **inputs)

    if isinstance(expr, WhenReadyExpr):
        from .timing import lower_guard
        return lower_guard(expr, scope=scope, value_env=value_env,
            compile_time_bindings=compile_time_bindings, **inputs)

    from .effects import EMPTY_EFFECT_SUMMARY
    from .wcc.elaborate import _elaborate_atomic_value, _elaborate_expr_to_body
    from .wcc.model import WccLeadScope, WccNamedBranch, WccNamedParallel

    def body(node, local_scope, env=value_env, bindings=compile_time_bindings, *, pure=False):
        options = {**inputs, "effect_summary": EMPTY_EFFECT_SUMMARY} if pure else inputs
        return _elaborate_expr_to_body(node, scope=local_scope, value_env=env,
            compile_time_bindings=bindings, **options)

    role = "lead-scope" if isinstance(expr, LeadScopeExpr) else "named-parallel"
    metadata = scope.body_metadata(role=role, type_ref=expr.result_type_ref,
        source_span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack,
        effect_summary=inputs["effect_summary"], phase_scope=inputs["active_phase_scope"])
    if isinstance(expr, LeadScopeExpr):
        agent = _elaborate_atomic_value(expr.agent, scope=scope.child_scope("lead-agent"),
            value_env=value_env, compile_time_bindings=compile_time_bindings, **inputs)
        return WccLeadScope(metadata=metadata, agent=agent, origins=expr.origins,
            body=body(expr.body, scope.child_scope("lead-body")))
    branches = []
    for branch in expr.branches:
        branch_scope = scope.child_scope("parallel-branch", authored_binding_name=branch.name)
        workspace = None if branch.workspace is None else body(
            branch.workspace, branch_scope.child_scope("workspace"), pure=True)
        branches.append(WccNamedBranch(name=branch.name, label=branch.name, workspace=workspace,
            body=body(branch.body, branch_scope.child_scope("body")),
            type_ref=branch.result_type_ref, binding_identity=branch.binding_identity, timer=branch.timer))
    join_env = {**value_env, **{branch.name: branch.result_type_ref for branch in expr.branches}}
    names = {branch.name for branch in expr.branches}
    join_bindings = {name: value for name, value in compile_time_bindings.items() if name not in names}
    return WccNamedParallel(metadata=metadata, branches=tuple(branches),
        join_body=body(expr.join_expr, scope.child_scope("parallel-join"), join_env, join_bindings, pure=True))


def build_live_body(builder, node, d, env):
    from .closed.agent_effects import _provider_id
    from .closed.build import _prepend_lets
    from .wcc.model import WccLeadScope, WccParallelGroup

    if isinstance(node, WccParallelGroup):
        from .observer import build_group
        return build_group(builder, node, d, env)

    result = builder.desc(node.metadata.type_ref, d)
    if isinstance(node, WccLeadScope):
        return {"k": "lead-scope", "label": "lead", "agent": builder.value(node.agent, d, env),
            "origins": sorted({_provider_id(builder, d, name) for name in node.origins}),
            "body": builder.body(node.body, d, env), "result": result}
    joined, joined_env, branches, capture_prefix = d, dict(env), [], []
    for branch in node.branches:
        label = branch.label if branch.name not in joined.names else None
        joined, name = builder.bind(joined, branch.name, label=label)
        joined, aliases = builder._freeze_bound_capture(joined, branch.binding_identity, name, None)
        capture_prefix.extend(aliases)
        joined_env[branch.name] = branch.type_ref
        workspace = None if branch.workspace is None else {"k": "block",
            "body": builder.body(branch.workspace, d, env)}
        branches.append({"name": name, "label": branch.label, "workspace": workspace,
            "body": builder.body(branch.body, d, env), "result": builder.desc(branch.type_ref, d)})
    wires = {branch["label"]: branch["name"] for branch in branches}
    for branch, source in zip(branches, node.branches, strict=True):
        if (timer := source.timer) is not None:
            branch["timer"] = {"source": wires[timer.source], "interval_ms": timer.interval_ms,
                "max_visits": timer.max_visits, "action": timer.action}
            if timer.command:
                branch["timer"]["command"] = timer.command
    return {"k": "par-group", "version": 2, "label": "parallel", "branches": branches,
        "join": _prepend_lets(builder.body(node.join_body, joined, joined_env), capture_prefix), "result": result}
