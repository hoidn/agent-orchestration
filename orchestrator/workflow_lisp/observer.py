"""Restricted structured observation: lexical evidence, never a portable value."""

from dataclasses import replace
import re

from .effects import merge_effect_summaries
from .expressions import FieldAccessExpr, ObserverExpr, NameExpr, ProviderResultExpr, CommandResultExpr, LetStarExpr, RecordExpr, ProcedureCallExpr, _elaborate
from .expressions import ProviderSlashCommand
from .syntax import SyntaxIdentifier, SyntaxInt, SyntaxKeyword, SyntaxList, SyntaxString
from .type_env import ListTypeRef, PrimitiveTypeRef
from .typecheck_context import raise_error


def refuse(node, message, code="observer_shape"):
    raise_error(message, code=code, span=node.span, form_path=getattr(node, "form_path", ()),
        expansion_stack=node.expansion_stack)


def _name(node):
    if not isinstance(node, SyntaxIdentifier):
        refuse(node, "observer bindings require identifiers")
    return node.resolved_name


def _bounds(items, owner):
    if (len(items) != 4 or not isinstance(items[0], SyntaxKeyword)
            or items[0].value != ":every" or not isinstance(items[1], SyntaxString)
            or not isinstance(items[2], SyntaxKeyword) or items[2].value != ":max"
            or not isinstance(items[3], SyntaxInt) or items[3].value <= 0):
        refuse(owner, "observation requires literal :every duration and positive :max")
    match = re.fullmatch(r"([0-9]+)(ms|s|m|h)", items[1].value)
    if match is None or int(match[1]) <= 0:
        refuse(owner, "observation interval must be a positive literal duration")
    return int(match[1]) * {"ms": 1, "s": 1000, "m": 60000, "h": 3600000}[match[2]], items[3].value


def elaborate_observer(datum, *, form_path, bound_names, procedure_names, session_state):
    items = datum.items
    kind = _name(items[0])
    context_supplied = False
    def parse(node, names=bound_names):
        return _elaborate(node, form_path=form_path, bound_names=names,
            procedure_names=procedure_names, session_state=session_state)
    if kind == "with-observer":
        work, source, reviews, ctx, reviewer, join, every, cap = _short_observer(datum, bound_names, parse)
        context_supplied = True
    elif kind == "parallel":
        work, source, reviews, ctx, reviewer, join, every, cap, context_supplied = _explicit_observer(datum, bound_names, parse)
    else:
        refuse(datum, "watch is only admitted as the observer branch of parallel")
    return ObserverExpr(source_name=work, source_expr=source, reviews_name=reviews,
        context_name=ctx, reviewer_expr=reviewer, join_expr=join, every_ms=every,
        max_visits=cap, span=datum.span, form_path=form_path, expansion_stack=datum.expansion_stack,
        reviewer_context_supplied=context_supplied)


def _short_observer(datum, bound_names, parse):
    items = datum.items
    if len(items) != 4 or not isinstance(items[1], SyntaxList) or not items[1].items:
        refuse(datum, "with-observer requires (agent :every duration :max cap), prompt and source")
    clause = items[1].items
    every, cap = _bounds(clause[1:], datum)
    # Compiler-reserved spellings cannot capture authored bindings.
    suffix = 0
    while any(f"%observer-{part}-{suffix}" in bound_names for part in ("work", "reviews", "ctx")):
        suffix += 1
    work, reviews, ctx = (f"%observer-{part}-{suffix}" for part in ("work", "reviews", "ctx"))
    reviewer = parse(replace(datum, items=(clause[0], items[2])))
    source, join = parse(items[3]), None
    return work, source, reviews, ctx, reviewer, join, every, cap


def _explicit_observer(datum, bound_names, parse):
    items = datum.items
    if len(items) != 3 or not isinstance(items[1], SyntaxList) or len(items[1].items) != 2:
        refuse(datum, "parallel requires one source, one watch and a pure join")
    bindings = items[1].items
    if any(not isinstance(row, SyntaxList) or len(row.items) != 2 for row in bindings):
        refuse(datum, "parallel bindings require a name and expression")
    work, reviews = (_name(row.items[0]) for row in bindings)
    if work == reviews:
        refuse(datum, "parallel branch names must be distinct")
    source = parse(bindings[0].items[1])
    watch = bindings[1].items[1]
    ctx, reviewer, every, cap, context_supplied = _watch(watch, work, reviews, bound_names, parse)
    join = parse(items[2], bound_names | {work, reviews})
    return work, source, reviews, ctx, reviewer, join, every, cap, context_supplied


def _watch(watch, work, reviews, bound_names, parse):
    if (not isinstance(watch, SyntaxList) or len(watch.items) != 7
            or _name(watch.items[0]) != "watch" or not isinstance(watch.items[1], SyntaxList)
            or len(watch.items[1].items) != 2):
        refuse(watch, "second branch must directly watch the source")
    ctx, watched = (_name(part) for part in watch.items[1].items)
    if watched != work or ctx in {work, reviews}:
        refuse(watch, "watch must bind fresh evidence for this group's source")
    every, cap = _bounds(watch.items[2:6], watch)
    reviewer, context_supplied = _review_turn(watch.items[6], ctx, bound_names, parse)
    return ctx, reviewer, every, cap, context_supplied


def _review_turn(turn, ctx, bound_names, parse):
    context_supplied = False
    if (isinstance(turn, SyntaxList) and len(turn.items) == 4
            and isinstance(turn.items[2], SyntaxKeyword) and turn.items[2].value == ":context"):
        if _name(turn.items[3]) != ctx:
            refuse(turn, "reviewer context must be this visit's Observation", "observer_context")
        reviewer = parse(replace(turn, items=turn.items[:2]), bound_names | {ctx})
        context_supplied = True
    else:
        reviewer = parse(turn, bound_names | {ctx})

    return reviewer, context_supplied


def _check_source(expr, source, string):
    from .expression_traversal import walk_expr
    effects = [node for node in walk_expr(source.expr) if isinstance(node, (ProviderResultExpr, CommandResultExpr))]
    if source.type_ref != string or not effects or not _source_sequence(source.expr):
        refuse(expr, "observation source requires direct sequential providers or commands returning String", "observer_source")


def _source_sequence(node):
    from .expression_traversal import is_pure_projection_expr, walk_expr
    if isinstance(node, LetStarExpr):
        return all(_source_sequence(value) for _name, value in node.bindings) and _source_sequence(node.body)
    if isinstance(node, ProviderResultExpr):
        return _source_provider(node)
    if isinstance(node, CommandResultExpr):
        return True
    return all(is_pure_projection_expr(child) for child in walk_expr(node))


def _source_provider(node):
    return (node.agent_origins is None and node.continue_session is None
        and node.capture_context is None and node.context_expr is None and node.session_artifact is None
        and (node.delivery is None or node.delivery.value == "composed"))


def _without_observation(expr, turn):
    from .expression_traversal import walk_expr
    plain = replace(turn, context_expr=None)
    if any((isinstance(node, NameExpr) and node.name == expr.context_name)
            or (isinstance(node, FieldAccessExpr) and node.base.name == expr.context_name)
            or (isinstance(node, ProcedureCallExpr) and node.callee_name == expr.context_name)
            for node in walk_expr(plain)):
        refuse(expr, "Observation cannot be aliased, captured or used as a prompt fill", "observer_context")
    return plain


def _invalid_context(expr, turn):
    return (not isinstance(turn, ProviderResultExpr) or turn.capture_context is not None
            or not (isinstance(turn.context_expr, NameExpr) and turn.context_expr.name == expr.context_name
                or turn.context_expr is None and turn.observation_source == expr.source_name))


def _check_reviewer(expr, context, recurse):
    turn = expr.reviewer_expr
    if isinstance(turn, ProviderResultExpr) and isinstance(turn.prompt, ProviderSlashCommand):
        refuse(turn.prompt, "an observer reviewer cannot use a provider slash command", "observer_slash_command")
    if isinstance(turn, ProcedureCallExpr) and expr.reviewer_context_supplied:
        from .typecheck_agents import callable_provider_application, callable_slash_prompt
        if (slash := callable_slash_prompt(turn, context=context)) is not None:
            refuse(slash, "an observer reviewer cannot use a provider slash command", "observer_slash_command")
        converted = callable_provider_application(turn, context=context)
        if converted is not None:
            turn = replace(converted, context_expr=NameExpr(name=expr.context_name,
                span=turn.span, form_path=turn.form_path, expansion_stack=turn.expansion_stack))
    if _invalid_context(expr, turn):
        refuse(expr, "reviewer must consume its Observation exactly once as :context", "observer_context")
    plain = _without_observation(expr, turn)
    review = recurse(plain)
    if not isinstance(review.expr, ProviderResultExpr):
        refuse(expr, "observer requires a persistent Agent", "observer_agent")
    if review.expr.agent_origins is None:
        from .typecheck_agents import AGENT_TYPE, typecheck_agent_turn
        if recurse(review.expr.provider).type_ref != AGENT_TYPE:
            refuse(expr, "observer requires a persistent Agent", "observer_agent")
        review = replace(review, expr=replace(review.expr,
            agent_origins=typecheck_agent_turn(review.expr, context=context, recurse=recurse)))
    from .prompts import PromptApplicationExpr, result_mode
    prompt = review.expr.prompt
    if isinstance(prompt, PromptApplicationExpr) and result_mode(prompt.prompt.declaration) == "text":
        refuse(prompt, "observer reviewer requires a checked result contract", "observer_result_mode")
    return review


def typecheck_observer(expr, *, context, recurse, typed_factory):
    from .typecheck_run_ref import _record_type, _install_type, _type_identity, _sha256
    source = recurse(expr.source_expr)
    string = PrimitiveTypeRef(name="String")
    _check_source(expr, source, string)
    review = _check_reviewer(expr, context, recurse)
    review_list = ListTypeRef(name=f"List[{review.type_ref.name}]", item_type_ref=review.type_ref)
    if expr.join_expr is None:
        digest = _sha256([context.type_env.declaring_module(review.type_ref), _type_identity(review.type_ref)])[:16]
        record = _record_type(f"ObserverResult${digest}", (("value", string), ("reviews", review_list)))
        _install_type(context.type_env, record)
        record = context.type_env._type_refs[record.name]
        context.type_env._compiler_type_identities_by_definition_id[id(record.definition)] = record.name
        join_expr = RecordExpr(type_name=record.name, fields=tuple((field, NameExpr(name=name,
            span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack))
            for field, name in (("value", expr.source_name), ("reviews", expr.reviews_name))),
            span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack)
    else:
        join_expr = expr.join_expr
    joined = recurse(join_expr, value_env={**context.value_env,
        expr.source_name: string, expr.reviews_name: review_list})
    if joined.effect_summary.direct_effects or joined.effect_summary.transitive_effects:
        refuse(expr, "observer join must be pure", "observer_join")
    result = replace(expr, source_expr=source.expr,
        reviewer_expr=replace(review.expr, observation_source=expr.source_name), join_expr=joined.expr,
        result_type_ref=joined.type_ref, review_type_ref=review.type_ref)
    return typed_factory(expr=result, type_ref=joined.type_ref,
        effect=merge_effect_summaries(source.effect_summary, review.effect_summary))


def elaborate_group_body(expr, *, scope, type_env, value_env, compile_time_bindings, **inputs):
    from .wcc.elaborate import _elaborate_expr_to_body
    from .wcc.model import WccParallelGroup
    metadata = scope.body_metadata(role="parallel-group", type_ref=expr.result_type_ref,
        source_span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack,
        effect_summary=inputs["effect_summary"], phase_scope=inputs["active_phase_scope"])
    def body(node, role, env):
        return _elaborate_expr_to_body(node, scope=scope.child_scope(role),
            type_env=type_env, value_env=env, compile_time_bindings=compile_time_bindings, **inputs)
    return WccParallelGroup(metadata=metadata, source_name=expr.source_name,
        source_body=body(expr.source_expr, "observer-source", value_env),
        reviews_name=expr.reviews_name, review_type_ref=expr.review_type_ref,
        watch_body=body(expr.reviewer_expr, "observer-watch", value_env),
        join_body=body(expr.join_expr, "observer-join", {**value_env,
            expr.source_name: PrimitiveTypeRef(name="String"), expr.reviews_name:
                ListTypeRef(name=f"List[{expr.review_type_ref.name}]", item_type_ref=expr.review_type_ref)}),
        every_ms=expr.every_ms, max_visits=expr.max_visits)


def build_group(builder, node, d, env):
    string = PrimitiveTypeRef(name="String")
    local, source = builder.bind(d, node.source_name, label=None)
    local, reviews = builder.bind(local, node.reviews_name, label=None)
    watch_body = builder.body(node.watch_body, d, env)
    from orchestrator.contracts.closed_program.node_walk import _ast_nodes
    for turn in _ast_nodes(watch_body):
        if turn.get("class") == "agent_turn" and "observation" in turn:
            turn["observation"]["source"] = source
    return {"k": "par-group", "version": 1, "label": "observer",
        "source": {"name": source, "result": builder.desc(string, d),
            "body": builder.body(node.source_body, d, env)},
        "watch": {"name": reviews, "source": source, "every_ms": node.every_ms,
            "max": node.max_visits, "result": builder.desc(node.review_type_ref, d),
            "body": watch_body},
        "join": builder.body(node.join_body, local, {**env, node.source_name: string,
            node.reviews_name: ListTypeRef(name=f"List[{node.review_type_ref.name}]",
                item_type_ref=node.review_type_ref)}),
        "result": builder.desc(node.metadata.type_ref, d)}
