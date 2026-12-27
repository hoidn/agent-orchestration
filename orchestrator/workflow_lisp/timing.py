"""The packaged guard and the contextual timer branch of named parallel work."""

from dataclasses import replace
import re

from orchestrator.contracts.provider_slash import is_provider_slash_command

from .effects import merge_effect_summaries
from .expressions import (
    LetStarExpr, LiteralExpr, NameExpr, ProcedureCallExpr, ProviderResultExpr, ProviderSlashCommand, TimerSpec, WhenReadyExpr,
    _keyword_sections,
)
from .live import _refuse
from .prompts import PromptApplicationExpr, PromptFill
from .syntax import ExpansionFrame, SyntaxIdentifier, SyntaxInt, SyntaxKeyword, SyntaxList, SyntaxString, syntax_head
from .type_env import PathTypeRef, PrimitiveTypeRef

_MAX = 2**63 - 1
_BOOL = PrimitiveTypeRef(name="Bool")
_STRING = PrimitiveTypeRef(name="String")


def duration_ms(text: str) -> int:
    match = re.fullmatch(r"([0-9]+)(ms|s|m|h)", text)
    if match is not None:
        value = int(match[1]) * {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000}[match[2]]
        if 0 < value <= _MAX:
            return value
    raise ValueError("expected positive milliseconds within the elapsed clock range")


def _bounds(node, sections, key):
    duration, cap = sections.get(key), sections.get(":max")
    if not isinstance(duration, SyntaxString) or not isinstance(cap, SyntaxInt) or not 0 < cap.value <= _MAX:
        _refuse(node, "timing requires a literal duration and a positive integer cap", "timing_bounds")
    try:
        return duration_ms(duration.value), cap.value
    except ValueError:
        _refuse(duration, "invalid timing interval", "timing_bounds")


def parse_guard(datum, parse, catalog, metadata):
    if len(datum.items) != 3 or not isinstance(datum.items[1], SyntaxList):
        _refuse(datum, "when-ready requires a condition and a body", "timing_guard")
    condition = datum.items[1]
    if len(condition.items) < 2 or not isinstance(condition.items[0], SyntaxIdentifier):
        _refuse(condition, "expected a reviewer and prompt", "timing_guard")
    sections = _keyword_sections(condition.items[2:], form_path=metadata["form_path"], label="when-ready")
    if set(sections) != {":show", ":every", ":max"} or not isinstance(sections[":show"], SyntaxList):
        _refuse(condition, "expected :show paths, :every and :max", "timing_guard")
    interval, cap = _bounds(condition, sections, ":every")
    predicate = parse(replace(condition, items=condition.items[:2]))
    if isinstance(predicate, ProcedureCallExpr) and isinstance(condition.items[1], SyntaxString):
        literal = predicate.args[0]
        prompt = catalog.resolve("std/timing::ready-condition") if catalog else None
        if prompt is None or prompt.qualified_name != "std/timing::ready-condition":
            _refuse(condition, "missing packaged condition prompt", "timing_prompt")
        application = PromptApplicationExpr(prompt, (PromptFill("text", literal, literal.span),),
            literal.span, literal.form_path, literal.expansion_stack)
        predicate = replace(predicate, args=(application,))
    frame = next(frame for frame in datum.items[0].expansion_stack if isinstance(frame, ExpansionFrame)
        and frame.expansion_id == datum.items[0].introduced_by_expansion_id)
    metadata["span"] = frame.call_span
    return WhenReadyExpr(predicate=predicate, show=tuple(parse(item) for item in sections[":show"].items),
        body=parse(datum.items[2]), every_ms=interval, max_checks=cap, **metadata)


def _checked_turn(typed, role, result):
    turn = typed.expr
    if typed.type_ref != result:
        _refuse(turn, "invalid result type for this timing role", "timing_prompt")
    return _checked_prompt(turn, role, result)


def _checked_prompt(turn, role, result):
    if (not isinstance(turn, ProviderResultExpr) or not turn.agent_origins
            or not isinstance(turn.provider, NameExpr) or not isinstance(turn.prompt, PromptApplicationExpr)
            or turn.prompt.prompt.return_type_ref != result
            or not turn.prompt.prompt.declaration.return_contract_declared):
        _refuse(turn, "timing requires a checked Agent turn with a declared result", "timing_prompt")
    if any(slot.declaration.output_role.value != "none" or slot.declaration.kind.value == "doc"
            for slot in turn.prompt.prompt.slots):
        _refuse(turn, "timing prompts cannot read documents or declare outputs", "timing_prompt")
    return replace(turn, timing_role=role)


def check_guard(expr, context, recurse, typed_factory, expected_type):
    from .loops import ensure_loop_projectable_type
    from .typecheck_structural_values import _require_value

    predicate = recurse(expr.predicate)
    turn = _checked_turn(predicate, "predicate", _BOOL)
    shown = tuple(recurse(item) for item in expr.show)
    for path in shown:
        if not isinstance(path.type_ref, PathTypeRef) or path.type_ref.definition.kind != "relpath":
            _refuse(path.expr, "expected a typed relative path", "timing_show")
    body = recurse(expr.body, expected_type=expected_type)
    _require_value(body, place="when-ready body", holder="when-ready")
    ensure_loop_projectable_type(body.type_ref, code="timing_result", span=body.expr.span,
        form_path=body.expr.form_path, type_env=context.type_env)
    return typed_factory(expr=replace(expr, predicate=turn, show=tuple(path.expr for path in shown),
        body=body.expr, result_type_ref=body.type_ref), type_ref=body.type_ref,
        effect=merge_effect_summaries(predicate.effect_summary, *(path.effect_summary for path in shown),
            body.effect_summary))


def _head(node):
    head = syntax_head(node) if isinstance(node, SyntaxList) else None
    return head.resolved_name if head else None


def _token(node, name):
    return isinstance(node, SyntaxIdentifier) and node.resolved_name == name


def parse_timer(node, parse, siblings, name):
    if _head(node) != "every" or not any(isinstance(key, SyntaxKeyword) and key.value in {":interval", ":max"}
                                         for key in node.items[2:]):
        return None, parse(node)
    binding = node.items[1]
    if (len(node.items) != 7 or not isinstance(binding, SyntaxList) or len(binding.items) != 2
            or not all(isinstance(item, SyntaxIdentifier) for item in binding.items)):
        _refuse(node, "expected a context, source, interval, cap and visit", "timing_timer")
    ctx, source = (item.resolved_name for item in binding.items)
    if source not in siblings or source == name or ctx in siblings:
        _refuse(binding, "expected a distinct sibling and a local context", "timing_source")
    sections = _keyword_sections(node.items[2:-1], form_path=node.form_path, label="every")
    interval, cap = _bounds(node, sections, ":interval")
    visit, action, command = _visit(node.items[-1], ctx, source)
    body = parse(visit)
    if command and action == "check":
        body = _checker(body, command)
    from .expression_traversal import free_expr_names
    if ctx in free_expr_names(body, include_callees=True):
        _refuse(node, "Observation is available only through :context", "timing_context")
    return TimerSpec(source, ctx, interval, cap, action, command if action == "steer" else None), body


def _visit(node, ctx, source):
    if _head(node) == "let*" and len(node.items) == 3 and isinstance(node.items[1], SyntaxList):
        rows = []
        for row in node.items[1].items:
            if (not isinstance(row, SyntaxList) or len(row.items) != 2
                    or not isinstance(row.items[0], SyntaxIdentifier) or _token(row.items[0], ctx)):
                _refuse(row, "expected a local monitor binding", "timing_context")
            rows.append(replace(row, items=(row.items[0], _monitor(row.items[1], ctx))))
        final, action, command = _visit(node.items[2], ctx, source)
        return replace(node, items=(node.items[0], replace(node.items[1], items=tuple(rows)), final)), action, command
    if _head(node) == "steer":
        if len(node.items) < 3 or not _token(node.items[1], source):
            _refuse(node, "steer requires the same sibling and a String", "timing_source")
        command = _command(node.items[2])
        if command:
            if len(node.items) == 3:
                token = node.items[2]
                return SyntaxString("", token.span, token.module_path, token.form_path, token.expansion_stack), "steer", command
            if len(node.items) == 4:
                return node.items[3], "steer", command
        if len(node.items) != 3 or not isinstance(node.items[2], (SyntaxString, SyntaxIdentifier)):
            _refuse(node, "expected text or a command with at most one String", "timing_steer")
        return node.items[2], "steer", None
    if isinstance(node, SyntaxList) and len(node.items) in (2, 3) and (command := _command(node.items[1])):
        return node, "check", command
    return _monitor(node, ctx), "check", None


def _command(token):
    if not isinstance(token, SyntaxIdentifier) or not token.display_name.startswith("/"):
        return None
    if token.introduced_by_expansion_id or not is_provider_slash_command(token.display_name):
        _refuse(token, "expected an authored bare command", "timing_command")
    return token.display_name


def _checker(node, command):
    if isinstance(node, LetStarExpr):
        return replace(node, body=_checker(node.body, command))
    if not isinstance(node, ProcedureCallExpr) or not node.operator_is_lexical_binding:
        _refuse(node, "expected a direct checker Agent", "timing_command")
    token = node.args[0]
    return ProviderResultExpr(NameExpr(node.callee_name, node.authored_callee_span or node.span,
        node.form_path, node.expansion_stack), ProviderSlashCommand(command, token.span, token.form_path,
        token.expansion_stack), node.args[1:], node.span, node.form_path, node.expansion_stack,
        timing_role="monitor", returns_type_name="String")


def _monitor(node, ctx):
    if (not isinstance(node, SyntaxList) or len(node.items) != 4 or not isinstance(node.items[2], SyntaxKeyword)
            or node.items[2].value != ":context" or not _token(node.items[3], ctx)):
        _refuse(node, "expected a monitor call with this :context", "timing_context")
    return replace(node, items=node.items[:2])


def check_timer_body(typed, timer, context):
    from .expression_traversal import walk_expr

    def checked(node, last=None):
        if isinstance(node, LetStarExpr):
            bindings = tuple((name, monitor(value)) for name, value in node.bindings)
            return replace(node, bindings=bindings, body=checked(node.body, bindings[-1][0] if bindings else last))
        if timer.action == "check":
            if isinstance(node, ProviderResultExpr) and isinstance(node.prompt, ProviderSlashCommand):
                if not node.agent_origins or node.prompt.command in context.value_env:
                    _refuse(node, "expected a checker Agent and a bare command", "timing_command")
                return node
            return monitor(node)
        if timer.command and timer.command in context.value_env:
            _refuse(node, "expected a bare command", "timing_command")
        if not isinstance(node, LiteralExpr) and not (isinstance(node, NameExpr) and node.name == last):
            _refuse(node, "steering requires a local checked focus", "timing_steer")
        return node

    def monitor(node):
        if not isinstance(node, ProviderResultExpr) or not node.agent_origins:
            _refuse(node, "expected a direct Agent monitor call", "timing_monitor")
        if any(isinstance(child, (ProcedureCallExpr, ProviderResultExpr)) for child in walk_expr(node)
               if child is not node):
            _refuse(node, "monitor operands must be pure", "timing_monitor")
        return _checked_prompt(node, "monitor", _STRING)

    if typed.type_ref != _STRING:
        _refuse(typed.expr, "a visit must produce a String", "timing_result")
    body = checked(typed.expr)
    outcome = context.type_env.resolve_type("List[std/timing/VisitOutcome]", span=body.span,
        form_path=body.form_path, expansion_stack=body.expansion_stack)
    return body, outcome


def lower_guard(expr, *, scope, value_env, compile_time_bindings, **inputs):
    """Bind all instruction operands outside the loop, then isolate the whole success body."""
    from .wcc.elaborate import _elaborate_effect_expr_to_binding_value, _elaborate_expr_to_body
    from .wcc.hygiene import fresh_name, reserved_identifiers
    from .wcc.model import WccHalt, WccJoin, WccJoinParam, WccLet, WccNameAtom

    reserved = reserved_identifiers(expr, value_env=value_env, compile_time_bindings=compile_time_bindings)
    options = dict(value_env=value_env, compile_time_bindings=compile_time_bindings, **inputs)
    predicate = expr.predicate
    operands = (predicate.provider, *(fill.value_expr for fill in predicate.prompt.fills), *expr.show)
    aliases, bindings = [], []
    for index, operand in enumerate(operands):
        child = scope.child_scope("timing-input", authored_binding_name=str(index))
        original = _elaborate_expr_to_body(operand, scope=child, **options)
        name = fresh_name(f"__wcc_timing_input_{index}", reserved)
        aliases.append(NameExpr(name, operand.span, operand.form_path, operand.expansion_stack))
        bindings.append((child, name, original))

    fills = tuple(replace(fill, value_expr=alias) for fill, alias in zip(predicate.prompt.fills, aliases[1:]))
    turn = replace(predicate, provider=aliases[0], prompt=replace(predicate.prompt, fills=fills))
    env = {**value_env, **{name: item.metadata.type_ref for _, name, item in bindings}}
    check = _elaborate_effect_expr_to_binding_value(turn, scope=scope.child_scope("predicate"),
        **{**options, "value_env": env})
    shown = tuple(WccNameAtom(child.atom_metadata(role="timing-show", type_ref=item.metadata.type_ref,
        source_span=item.metadata.source_span, form_path=item.metadata.form_path,
        expansion_stack=item.metadata.expansion_stack), name)
        for child, name, item in bindings[1 + len(fills):])
    check = replace(check, operation_payload={**check.operation_payload, "show": shown})
    body = _elaborate_expr_to_body(expr.body, scope=scope.child_scope("timing-body"), **options)
    loop = _guard_loop(expr, scope, reserved, check, body, inputs)
    for child, name, original in reversed(bindings):
        meta = child.body_metadata(role="timing-input-binding", type_ref=expr.result_type_ref,
            source_span=original.metadata.source_span, form_path=original.metadata.form_path,
            expansion_stack=original.metadata.expansion_stack, effect_summary=inputs["effect_summary"],
            phase_scope=inputs["active_phase_scope"])
        ref = original.metadata.type_ref
        if isinstance(original, WccHalt):
            loop = WccLet(meta, name, ref, original.result, loop)
        else:
            loop = WccJoin(meta, fresh_name("__wcc_timing_bind", reserved),
                (WccJoinParam(name, ref),), original, loop)
    return loop


def _guard_loop(expr, scope, reserved, check, body, inputs):
    from .wcc.hygiene import fresh_name
    from .wcc.model import (WccIf, WccJoin, WccJoinParam, WccLet, WccLiteralAtom, WccLoopContinue,
        WccLoopDone, WccNameAtom, WccRecJoin)

    def meta(role, ref, node, *, atom=False):
        child = scope.child_scope(role)
        make = child.atom_metadata if atom else child.body_metadata
        return make(role=role, type_ref=ref, source_span=node.span, form_path=node.form_path,
            expansion_stack=node.expansion_stack, effect_summary=inputs["effect_summary"],
            phase_scope=inputs["active_phase_scope"])

    integer = PrimitiveTypeRef(name="Int")
    result = expr.result_type_ref
    condition = expr.predicate
    loop = fresh_name("__wcc_timing_loop", reserved)
    state = fresh_name("__wcc_timing_state", reserved)
    verdict = fresh_name("__wcc_timing_verdict", reserved)
    value = fresh_name("__wcc_timing_result", reserved)
    done = WccLoopDone(meta("ready-done", result, expr.body),
        WccNameAtom(meta("ready-value", result, expr.body, atom=True), value))
    positive = WccJoin(meta("ready-success", result, expr.body),
        fresh_name("__wcc_timing_success", reserved), (WccJoinParam(value, result),), body, done)
    negative = WccLoopContinue(meta("ready-deadline", result, condition), loop,
        (WccNameAtom(meta("ready-state", integer, condition, atom=True), state),))
    choice = WccIf(meta("ready-choice", result, condition),
        WccNameAtom(meta("ready-test", _BOOL, condition, atom=True), verdict), None, positive, negative)
    iteration = WccLet(meta("ready-check", result, condition), verdict, _BOOL, check, choice)
    return WccRecJoin(meta("ready-loop", result, expr), loop, (WccJoinParam(state, integer),),
        WccLiteralAtom(meta("ready-cap", integer, condition, atom=True), expr.max_checks, "int"),
        iteration, None, WccLiteralAtom(meta("ready-initial", integer, condition, atom=True), 0, "int"),
        guard_interval_ms=expr.every_ms)
