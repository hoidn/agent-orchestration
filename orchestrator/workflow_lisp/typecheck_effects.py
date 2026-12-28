"""Effect-bearing typecheck ownership for Workflow Lisp."""

from __future__ import annotations

from dataclasses import replace

from .diagnostics import LispFrontendCompileError, build_authored_phased_delivery_diagnostic
from .expression_traversal import walk_expr, map_command_operands
from .effects import (
    EMPTY_EFFECT_SUMMARY,
    HostInputEffect,
    LivePeerMessagingEffect,
    LiveSupervisionEffect,
    UsesCommandEffect,
    UsesProviderEffect,
    effect_summary_from_direct,
    effect_summary_contains_runs_ref,
    merge_effect_summaries,
)
from .expressions import (
    CommandResultExpr,
    EnumMemberExpr,
    ExprNode,
    FieldAccessExpr,
    LiveProviderPeerBinding,
    LiveProviderBinding,
    LiteralExpr,
    NameExpr,
    ProviderBundlePathExpr,
    ProviderResultExpr,
    ProviderSlashCommand,
    RequestInputExpr,
    WithLiveProviderPeersExpr,
    WithLiveProvidersExpr,
)
from .syntax import MAX_STATIC_LIVE_PROVIDER_PEERS, PROVIDER_STEERING_DIRECTIVE_TYPE_NAME
from .phase import is_implementation_attempt_result_type
from .prompt_values import bind_compile_time_operands, refuse_prompt_question
from .prompts import (
    PromptApplicationExpr,
    PromptOutputRole,
    result_mode,
    typecheck_prompt_application,
    with_phased_prompt_attempt_identity,
)
from .type_env import PathTypeRef, PrimitiveTypeRef, UnionTypeRef, type_refs_compatible
from .typecheck_context import (
    TypedExpr,
    raise_error,
    raise_required_lint,
    raise_run_ref_placement_invalid,
)


def typecheck_expected_extern_operand(
    expr: ExprNode,
    *,
    expected_primitive: str,
    context,
    recurse,
    typed_factory,
):
    extern_name = _extern_operand_name(expr)
    if extern_name is not None and extern_name not in context.value_env:
        return typed_factory(
            expr=expr,
            type_ref=PrimitiveTypeRef(name=expected_primitive),
            effect=EMPTY_EFFECT_SUMMARY,
        )
    return recurse(expr)


def typecheck_request_input_expr(
    expr: RequestInputExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    """Type one host question and retain any prefix effects before it."""

    def invalid(message, code, node=expr):
        raise_error(message, code=code, span=node.span, form_path=node.form_path,
            expansion_stack=node.expansion_stack)
    if isinstance(expr.question, PromptApplicationExpr):
        question, summaries = typecheck_prompt_application(expr.question, recurse=recurse, type_env=context.type_env)
    else:
        refuse_prompt_question(expr.question, context.value_env)
        typed_question = recurse(expr.question)
        if typed_question.type_ref != PrimitiveTypeRef(name="String"):
            invalid("`request-input` question must have type `String`", "request_input_question_type_invalid", expr.question)
        question, summaries = typed_question.expr, (typed_question.effect_summary,)
    from .contracts import derive_prompt_guided_structured_result_contract
    answer = context.type_env.resolve_type(expr.answer_type_name, span=expr.span, form_path=expr.form_path)
    if not (answer == PrimitiveTypeRef(name="String") or isinstance(answer, UnionTypeRef) or isinstance(answer, PrimitiveTypeRef) and bool(answer.allowed_values)):
        invalid("host answers require String, enum or closed transportable union", "request_input_answer_type_invalid")
    derive_prompt_guided_structured_result_contract(answer, workflow_name="host-input", step_id="answer",
        span=expr.span, form_path=expr.form_path, type_env=context.type_env)
    if (isinstance(question, PromptApplicationExpr) and question.prompt.declaration.return_contract_declared
            and not type_refs_compatible(answer, question.prompt.return_type_ref)):
        invalid("question prompt return contract must match :returns", "request_input_prompt_return_invalid")
    result_name = f"std/host::HostReply[{expr.answer_type_name}]"
    timeout = recurse(expr.timeout_sec) if expr.timeout_sec is not None else None
    if timeout is not None:
        if timeout.type_ref != PrimitiveTypeRef(name="Int") or (isinstance(timeout.expr, LiteralExpr) and (type(timeout.expr.value) is not int or timeout.expr.value <= 0)):
            invalid("timeout must be a positive Int", "request_input_timeout_invalid", expr.timeout_sec)
        summaries = (*summaries, timeout.effect_summary)
    shown = tuple(recurse(item) for item in expr.show)
    for item in shown:
        if not isinstance(item.type_ref, PathTypeRef) or item.type_ref.definition.kind != "relpath":
            invalid("shown evidence requires typed file paths", "request_input_show_invalid", item.expr)
    return typed_factory(expr=replace(expr, question=question,
        timeout_sec=timeout.expr if timeout else None, show=tuple(item.expr for item in shown)),
        type_ref=context.type_env.resolve_type(result_name, span=expr.span, form_path=expr.form_path,
            expansion_stack=expr.expansion_stack),
        effect=merge_effect_summaries(*summaries, *(item.effect_summary for item in shown),
            effect_summary_from_direct(direct_effects=(HostInputEffect(),))))


def _extern_operand_name(expr: ExprNode) -> str | None:
    if isinstance(expr, (NameExpr, EnumMemberExpr)):
        return expr.name
    return None


def _literal_string(expr: ExprNode) -> str | None:
    if isinstance(expr, LiteralExpr) and expr.literal_kind == "string" and isinstance(expr.value, str):
        return expr.value
    return None


def _reject_provider_context_capture_in_group(
    typed_members,
    *,
    group_label: str,
) -> None:
    for typed_member in typed_members.values():
        captured = next(
            (
                node
                for node in walk_expr(typed_member.expr)
                if isinstance(node, ProviderResultExpr)
                and node.capture_context is not None
            ),
            None,
        )
        if captured is not None:
            raise_error(
                f"`:capture-context` is not permitted in {group_label}",
                code="provider_context_peer_group_invalid",
                span=captured.span,
                form_path=captured.form_path,
                expansion_stack=captured.expansion_stack,
            )


def typecheck_with_live_providers_expr(
    expr: WithLiveProvidersExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    """Type one bounded live-provider group and infer its ownership effect."""


    supervisor_binding, worker_binding = _validated_live_provider_roles(expr)

    typed_members = {
        binding.name: recurse(binding.value_expr)
        for binding in expr.bindings
    }
    _reject_provider_context_capture_in_group(
        typed_members,
        group_label="`with-live-providers`",
    )
    typed_supervisor = typed_members[supervisor_binding.name]
    typed_worker = typed_members[worker_binding.name]
    for typed_member in typed_members.values():
        if effect_summary_contains_runs_ref(typed_member.effect_summary):
            raise_run_ref_placement_invalid(
                typed_member.expr,
                reason="is not permitted in a live-provider evaluation body",
            )

    directive_type = context.type_env.resolve_type(
        PROVIDER_STEERING_DIRECTIVE_TYPE_NAME,
        span=supervisor_binding.value_expr.span,
        form_path=supervisor_binding.value_expr.form_path,
        expansion_stack=supervisor_binding.value_expr.expansion_stack,
    )
    if (
        not isinstance(typed_supervisor.type_ref, UnionTypeRef)
        or typed_supervisor.type_ref != directive_type
    ):
        raise_error(
            (
                "the observing provider must return the exact compiler-owned "
                f"`{PROVIDER_STEERING_DIRECTIVE_TYPE_NAME}` union"
            ),
            code="provider_supervision_supervisor_type_invalid",
            span=supervisor_binding.value_expr.span,
            form_path=supervisor_binding.value_expr.form_path,
            expansion_stack=supervisor_binding.value_expr.expansion_stack,
        )

    from .contracts import is_transportable_result_type

    if not is_transportable_result_type(
        typed_worker.type_ref,
        type_env=context.type_env,
    ):
        raise_error(
            "the observed provider must return a transportable result type",
            code="provider_supervision_worker_type_invalid",
            span=worker_binding.value_expr.span,
            form_path=worker_binding.value_expr.form_path,
            expansion_stack=worker_binding.value_expr.expansion_stack,
        )

    typed_body = recurse(
        expr.body,
        value_env={
            **context.value_env,
            **{
                binding.name: typed_members[binding.name].type_ref
                for binding in expr.bindings
            },
        },
    )
    body_effects = typed_body.effect_summary
    if effect_summary_contains_runs_ref(body_effects):
        raise_run_ref_placement_invalid(
            typed_body.expr,
            reason="is not permitted in a live-provider settlement body",
        )
    if (
        body_effects.direct_effects
        or body_effects.transitive_effects
        or body_effects.procedure_edges
    ):
        raise_error(
            "`with-live-providers` settlement body must be pure",
            code="provider_supervision_settlement_effectful",
            span=expr.body.span,
            form_path=expr.body.form_path,
            expansion_stack=expr.body.expansion_stack,
        )

    rewritten_bindings = tuple(
        replace(
            binding,
            value_expr=typed_members[binding.name].expr,
        )
        for binding in expr.bindings
    )
    live_summary = effect_summary_from_direct(
        direct_effects=(
            LiveSupervisionEffect(
                supervisor=supervisor_binding.name,
                worker=worker_binding.name,
            ),
        )
    )
    return typed_factory(
        expr=replace(
            expr,
            bindings=rewritten_bindings,
            body=typed_body.expr,
        ),
        type_ref=typed_body.type_ref,
        effect=merge_effect_summaries(
            *(typed_member.effect_summary for typed_member in typed_members.values()),
            typed_body.effect_summary,
            live_summary,
        ),
    )


def typecheck_with_live_provider_peers_expr(
    expr: WithLiveProviderPeersExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    """Type one static provider peer group and infer its ownership effect."""


    bindings = _validated_live_provider_peer_bindings(expr)
    typed_members = {
        binding.name: recurse(binding.value_expr)
        for binding in bindings
    }
    _reject_provider_context_capture_in_group(
        typed_members,
        group_label="`with-live-provider-peers`",
    )
    for typed_member in typed_members.values():
        if effect_summary_contains_runs_ref(typed_member.effect_summary):
            raise_run_ref_placement_invalid(
                typed_member.expr,
                reason="is not permitted in a provider-peer evaluation body",
            )

    from .contracts import is_transportable_result_type

    for binding in bindings:
        typed_member = typed_members[binding.name]
        if not is_transportable_result_type(
            typed_member.type_ref,
            type_env=context.type_env,
        ):
            raise_error(
                (
                    f"provider-peer member `{binding.name}` must return "
                    "a transportable result type"
                ),
                code="provider_peer_messaging_member_type_invalid",
                span=binding.value_expr.span,
                form_path=binding.value_expr.form_path,
                expansion_stack=(
                    binding.value_expr.expansion_stack
                ),
            )

    typed_body = recurse(
        expr.body,
        value_env={
            binding.name: typed_members[binding.name].type_ref
            for binding in bindings
        },
    )
    body_effects = typed_body.effect_summary
    if effect_summary_contains_runs_ref(body_effects):
        raise_run_ref_placement_invalid(
            typed_body.expr,
            reason="is not permitted in a provider-peer settlement body",
        )
    if (
        body_effects.direct_effects
        or body_effects.transitive_effects
        or body_effects.procedure_edges
    ):
        raise_error(
            (
                "`with-live-provider-peers` settlement body must be "
                "pure"
            ),
            code="provider_peer_messaging_settlement_effectful",
            span=expr.body.span,
            form_path=expr.body.form_path,
            expansion_stack=expr.body.expansion_stack,
        )
    if not is_transportable_result_type(
        typed_body.type_ref,
        type_env=context.type_env,
    ):
        raise_error(
            (
                "`with-live-provider-peers` settlement must return a "
                "transportable result type"
            ),
            code="provider_peer_messaging_settlement_type_invalid",
            span=expr.body.span,
            form_path=expr.body.form_path,
            expansion_stack=expr.body.expansion_stack,
        )

    rewritten_bindings = tuple(
        replace(
            binding,
            value_expr=typed_members[binding.name].expr,
        )
        for binding in bindings
    )
    live_summary = effect_summary_from_direct(
        direct_effects=(
            LivePeerMessagingEffect(
                members=tuple(
                    binding.name for binding in bindings
                ),
            ),
        )
    )
    return typed_factory(
        expr=replace(
            expr,
            bindings=rewritten_bindings,
            body=typed_body.expr,
        ),
        type_ref=typed_body.type_ref,
        effect=merge_effect_summaries(
            *(
                typed_members[binding.name].effect_summary
                for binding in bindings
            ),
            typed_body.effect_summary,
            live_summary,
        ),
    )


def _validated_live_provider_peer_bindings(
    expr: WithLiveProviderPeersExpr,
) -> tuple[LiveProviderPeerBinding, ...]:
    """Revalidate exported peer AST invariants before type selection."""

    if not 2 <= len(expr.bindings) <= MAX_STATIC_LIVE_PROVIDER_PEERS:
        raise_error(
            (
                "`with-live-provider-peers` binding count must be within its bounds; "
                f"value={len(expr.bindings)}, minimum=2, "
                f"maximum={MAX_STATIC_LIVE_PROVIDER_PEERS}"
            ),
            code="with_live_provider_peers_bindings_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    seen_names: set[str] = set()
    for binding in expr.bindings:
        if binding.name in seen_names:
            raise_error(
                f"duplicate provider-peer binding `{binding.name}`",
                code="with_live_provider_peers_binding_duplicate",
                span=binding.name_span,
                form_path=binding.form_path,
                expansion_stack=binding.expansion_stack,
            )
        seen_names.add(binding.name)
    return expr.bindings


def _validated_live_provider_roles(
    expr: WithLiveProvidersExpr,
) -> tuple[LiveProviderBinding, LiveProviderBinding]:
    """Revalidate exported AST invariants before selecting member roles."""

    if len(expr.bindings) != 2:
        raise_error(
            "`with-live-providers` requires exactly two bindings",
            code="with_live_providers_bindings_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )

    seen_names: set[str] = set()
    for binding in expr.bindings:
        if binding.name in seen_names:
            raise_error(
                f"duplicate live-provider binding `{binding.name}`",
                code="with_live_providers_binding_duplicate",
                span=binding.name_span,
                form_path=binding.form_path,
                expansion_stack=binding.expansion_stack,
            )
        seen_names.add(binding.name)

    observers = tuple(
        binding for binding in expr.bindings if binding.observes is not None
    )
    if not observers:
        raise_error(
            "`with-live-providers` requires exactly one `:observes` edge",
            code="with_live_providers_observation_missing",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    if len(observers) != 1:
        duplicate = observers[1]
        raise_error(
            "`with-live-providers` permits exactly one `:observes` edge",
            code="with_live_providers_observation_duplicate",
            span=duplicate.observes_span or duplicate.span,
            form_path=duplicate.form_path,
            expansion_stack=duplicate.expansion_stack,
        )

    supervisor_binding = observers[0]
    worker_binding = next(
        (
            binding
            for binding in expr.bindings
            if binding.name == supervisor_binding.observes
            and binding is not supervisor_binding
        ),
        None,
    )
    if worker_binding is None:
        raise_error(
            "`:observes` must name the sibling live-provider binding",
            code="with_live_providers_observed_peer_invalid",
            span=(
                supervisor_binding.observed_name_span
                or supervisor_binding.span
            ),
            form_path=supervisor_binding.form_path,
            expansion_stack=supervisor_binding.expansion_stack,
        )
    return supervisor_binding, worker_binding


def validate_command_argv(
    expr: CommandResultExpr,
    binding,
) -> None:
    argv = list(expr.argv)
    first = _literal_string(argv[0]) if argv else None
    if first:
        packed_head = first.split()
        if len(packed_head) >= 2:
            head = packed_head[0]
            flag = packed_head[1]
            if head.startswith("python") and flag in {"-c", "-"}:
                raise_error(
                    "inline Python command glue is not allowed in `command-result`",
                    code="inline_python_command_in_workflow",
                    span=expr.span,
                    form_path=expr.form_path,
                )
            if head in {"bash", "sh"} and flag in {"-c", "-lc"}:
                raise_error(
                    "one-string shell wrappers are not allowed in `command-result`",
                    code="command_result_argv_invalid",
                    span=expr.span,
                    form_path=expr.form_path,
                )
    if len(argv) >= 2:
        second = _literal_string(argv[1])
        if first and first.startswith("python") and second in {"-c", "-"}:
            raise_error(
                "inline Python command glue is not allowed in `command-result`",
                code="inline_python_command_in_workflow",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        if first in {"bash", "sh"} and second in {"-c", "-lc"}:
            raise_error(
                "inline shell command glue is not allowed in `command-result`",
                code="inline_shell_command_in_workflow",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
    if not argv:
        raise_error(
            "`command-result` requires a non-empty argv list",
            code="command_result_argv_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    if binding is None:
        return
    stable_prefix = list(binding.stable_command)
    if len(argv) < len(stable_prefix):
        raise_error(
            f"`command-result` `{expr.step_name}` must start with the stable command {' '.join(stable_prefix)!r}",
            code="command_result_argv_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    for index, token in enumerate(stable_prefix):
        actual = _literal_string(argv[index])
        if actual != token:
            raise_error(
                f"`command-result` `{expr.step_name}` must start with the stable command {' '.join(stable_prefix)!r}",
                code="command_result_argv_invalid",
                span=expr.argv[index].span,
                form_path=expr.argv[index].form_path,
                expansion_stack=expr.argv[index].expansion_stack,
            )
    if len(argv) == 1:
        only = _literal_string(argv[0])
        if only and (" " in only or ";" in only or "|" in only):
            raise_error(
                "one-string shell wrappers are not allowed in `command-result`",
                code="command_result_argv_invalid",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )


def validate_semantic_command_adapter_usage(
    expr: CommandResultExpr,
    binding,
) -> None:
    effects = set(binding.effects)
    if (
        "resource_transition" in effects
        or "ledger_update" in effects
        or binding.behavior_class == "resource_transition"
    ):
        raise_error(
            "resource movement through a command adapter is refused; the `resource-transition` form was removed",
            code="resource_move_without_transition",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    if "resume_state_reuse" in effects or binding.behavior_class == "resume_state_reuse":
        raise_error(
            "reusable-state gating through a raw `command-result` adapter call is refused; the `resume-or-start` form was removed",
            code="recovery_gate_without_resume_or_start",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )


def _span_contains(outer, inner) -> bool:
    if outer is None:
        return False
    if outer.start.path != inner.start.path or outer.end.path != inner.end.path:
        return False
    return outer.start.offset <= inner.start.offset and inner.end.offset <= outer.end.offset


def is_macro_introduced_effect(
    span,
    expansion_stack: tuple[object, ...],
) -> bool:
    for frame in expansion_stack:
        definition_span = getattr(frame, "definition_span", None)
        if _span_contains(definition_span, span):
            return True
    return False


def _check_provider_timeout(operand: ExprNode, typed: TypedExpr, *, phased: bool) -> None:
    """`:timeout-sec` is an `Int` literal of at least 1, or, on a composed call, a name or a field with no effect.

    The phased deadline is read from the checked node before any input is resolved, so it stays a literal; a
    value below 1 from a name or a field is refused when the step resolves its input."""
    def refuse(message: str, code: str) -> None:
        raise_error(message, code=code, span=operand.span, form_path=operand.form_path,
                    expansion_stack=operand.expansion_stack)

    int_type = PrimitiveTypeRef(name="Int")
    if isinstance(operand, LiteralExpr):
        if typed.type_ref != int_type or type(operand.value) is not int:
            refuse("`provider-result :timeout-sec` must have type `Int`", "provider_result_timeout_type_invalid")
        if operand.value <= 0:
            refuse(f"`provider-result :timeout-sec` must be positive; value={operand.value}, minimum=1",
                   "provider_result_timeout_nonpositive")
        return
    summary = typed.effect_summary
    if (phased or not isinstance(operand, (NameExpr, FieldAccessExpr))
            or summary.direct_effects or summary.transitive_effects):
        refuse("`provider-result :timeout-sec` requires an integer literal, or a name or a field on a composed call",
               "provider_result_timeout_literal_required")
    if typed.type_ref != int_type:
        refuse("`provider-result :timeout-sec` must have type `Int`", "provider_result_timeout_type_invalid")


def _check_slash_operator(expr: ProviderResultExpr, context) -> None:
    name = _extern_operand_name(expr.provider)
    if name in context.value_env and context.value_env[name] != PrimitiveTypeRef(name="Provider"):
        raise_error(
            "a slash command requires a Provider operator",
            code="provider_slash_provider_invalid",
            span=expr.provider.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )


def typecheck_provider_inputs(expr: ProviderResultExpr, recurse):
    from .typecheck_agents import require_no_agent

    summaries = []
    for operand in expr.inputs:
        typed = recurse(operand)
        facts = {"span": operand.span, "form_path": operand.form_path, "expansion_stack": operand.expansion_stack}
        if isinstance(expr.prompt, ProviderSlashCommand):
            if typed.type_ref != PrimitiveTypeRef(name="String"):
                raise_error("a provider slash command argument must have type String",
                            code="provider_slash_input_type_invalid", **facts)
            if typed.effect_summary.direct_effects or typed.effect_summary.transitive_effects:
                raise_error("bind the effect result before using it as a provider slash command argument",
                            code="provider_slash_input_effectful", **facts)
        require_no_agent(typed.type_ref, where="a provider input", **facts)
        summaries.append(typed.effect_summary)
    return summaries


def _text_prompt(prompt) -> bool:
    return isinstance(prompt, PromptApplicationExpr) and result_mode(prompt.prompt.declaration) == "text"


def _check_text_result_options(expr: ProviderResultExpr) -> None:
    if not _text_prompt(expr.prompt) or expr.prompt.return_redeclaration_span is not None:
        return
    for slot in expr.prompt.prompt.declaration.slots:
        if slot.output_role != PromptOutputRole.NONE:
            raise_error(
                "a prompt with an output slot requires an explicit return contract",
                code="provider_text_output_slot_unsupported",
                span=slot.output_role_span or slot.span,
                form_path=slot.form_path,
                expansion_stack=slot.expansion_stack,
            )
    delivery = expr.delivery
    for option in (expr.materialization_attempts,
                   delivery if getattr(delivery, "value", None) in ("phased", "two-turn") else None):
        if option is not None:
            raise_error(
                "this provider delivery option requires an explicit return contract",
                code="provider_text_delivery_unsupported",
                span=option.span,
                form_path=option.form_path,
                expansion_stack=option.expansion_stack,
            )


def typecheck_provider_result_expr(
    expr: ProviderResultExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    from .contracts import (
        derive_prompt_guided_structured_result_contract,
        is_transportable_result_type,
    )
    from .workflows import PromptExtern, ProviderExtern

    def phased_diagnostic(
        reason: str,
        *,
        canonical_value: bool | int | str | None,
        primary_owner: str,
        primary_span,
    ):
        return build_authored_phased_delivery_diagnostic(
            reason,
            canonical_value=canonical_value,
            source_spans_by_owner={
                primary_owner: primary_span,
                "provider_application": expr.span,
            },
        )

    if is_macro_introduced_effect(expr.span, expr.expansion_stack):
        raise_required_lint(
            "macro expansion introduced a hidden provider effect; move the `provider-result` to authored workflow code",
            code="macro_hidden_effect",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    from .typecheck_agents import typecheck_agent_turn
    slash = isinstance(expr.prompt, ProviderSlashCommand)
    if slash and expr.timing_role != "monitor":
        _check_slash_operator(expr, context)
    expr, provisional = bind_compile_time_operands(expr, context=context, recurse=recurse, typed_factory=typed_factory)
    if provisional is not None:
        return provisional
    _check_text_result_options(expr)
    expr = replace(expr, agent_origins=typecheck_agent_turn(expr, context=context, recurse=recurse))
    if expr.session_artifact is not None and not context.session_artifact_allowed:
        raise_error(
            "`:session-artifact` is only permitted at the entry workflow root or its sequential `let*` spine",
            code="session_artifact_placement_invalid",
            span=expr.session_artifact.span,
            form_path=expr.session_artifact.form_path,
            expansion_stack=expr.session_artifact.expansion_stack,
        )

    if expr.capture_context not in {None, "portable"}:
        raise_error(
            "`provider-result :capture-context` must be `:portable`",
            code="provider_context_capture_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    if expr.capture_context is not None and expr.session_artifact is not None:
        raise_error(
            "`:session-artifact` cannot pair with `:capture-context`",
            code="provider_context_session_artifact_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    return_type = (
        expr.prompt.prompt.return_type_ref
        if isinstance(expr.prompt, PromptApplicationExpr)
        else context.type_env.resolve_type(
            expr.returns_type_name,
            span=expr.span,
            form_path=expr.form_path,
        )
    )
    typed_prompt_application = None
    prompt_fill_summaries = ()
    if isinstance(expr.prompt, PromptApplicationExpr):
        (
            typed_prompt_application,
            prompt_fill_summaries,
        ) = typecheck_prompt_application(
            expr.prompt,
            recurse=recurse,
            type_env=context.type_env,
        )
        if expr.prompt.return_redeclaration_span is not None:
            raise_error(
                "fragment-backed provider calls cannot redeclare `:returns`",
                code="prompt_return_redeclaration_forbidden",
                span=expr.prompt.return_redeclaration_span,
                form_path=expr.form_path,
                expansion_stack=expr.prompt.return_redeclaration_expansion_stack,
            )
    delivery = (
        expr.delivery.value
        if isinstance(expr.delivery, LiteralExpr)
        and expr.delivery.literal_kind == "string"
        and isinstance(expr.delivery.value, str)
        else None
    )
    phased = delivery == "phased"
    if expr.delivery is not None:

        if delivery not in {"composed", "phased", "two-turn"}:
            reason = (
                "delivery_enum_invalid"
                if isinstance(expr.delivery, LiteralExpr)
                and expr.delivery.literal_kind == "string"
                else "delivery_type_invalid"
            )
            raise_error(
                "`provider-result :delivery` must be the literal :composed, :phased or :two-turn",
                code="provider_phased_delivery_policy_invalid",
                span=expr.delivery.span,
                form_path=expr.delivery.form_path,
                expansion_stack=expr.delivery.expansion_stack,
                phased_delivery_diagnostic=phased_diagnostic(
                    reason,
                    canonical_value=None,
                    primary_owner="delivery_keyword",
                    primary_span=expr.delivery.span,
                ),
            )
    attempts = expr.materialization_attempts
    if attempts is not None:
        if (
            not isinstance(attempts, LiteralExpr)
            or attempts.literal_kind != "int"
            or isinstance(attempts.value, bool)
            or not isinstance(attempts.value, int)
            or attempts.value not in {1, 2, 3}
        ):
            if not isinstance(attempts, LiteralExpr):
                reason = "attempts_literal_required"
                canonical_attempts = None
            elif (
                attempts.literal_kind != "int"
                or isinstance(attempts.value, bool)
                or not isinstance(attempts.value, int)
            ):
                reason = "attempts_type_invalid"
                canonical_attempts = None
            else:
                reason = "attempts_out_of_range"
                canonical_attempts = (
                    attempts.value
                    if -(2**63) <= attempts.value <= 2**63 - 1
                    else None
                )
            raise_error(
                (
                    "`provider-result :materialization-attempts` requires an integer "
                    "literal in 1..3; "
                    + (
                        f"value={attempts.value}, minimum=1, maximum=3"
                        if reason == "attempts_out_of_range"
                        else "minimum=1, maximum=3"
                    )
                ),
                code="provider_phased_delivery_policy_invalid",
                span=attempts.span,
                form_path=attempts.form_path,
                expansion_stack=attempts.expansion_stack,
                phased_delivery_diagnostic=phased_diagnostic(
                    reason,
                    canonical_value=canonical_attempts,
                    primary_owner="materialization_attempts_keyword",
                    primary_span=attempts.span,
                ),
            )
        if not phased:
            raise_error(
                "`provider-result :materialization-attempts` requires :delivery :phased",
                code="provider_phased_delivery_policy_invalid",
                span=attempts.span,
                form_path=attempts.form_path,
                expansion_stack=attempts.expansion_stack,
                phased_delivery_diagnostic=phased_diagnostic(
                    "attempts_pairing_invalid",
                    canonical_value=None,
                    primary_owner="materialization_attempts_keyword",
                    primary_span=attempts.span,
                ),
            )
    if phased and typed_prompt_application is None:
        raise_error(
            "`provider-result :delivery :phased` requires a prompt fragment application",
            code="provider_phased_delivery_policy_invalid",
            span=expr.delivery.span,
            form_path=expr.delivery.form_path,
            expansion_stack=expr.delivery.expansion_stack,
            phased_delivery_diagnostic=phased_diagnostic(
                "fragment_application_required",
                canonical_value=None,
                primary_owner="fragment_contract",
                primary_span=expr.prompt.span,
            ),
        )
    if phased and expr.capture_context is not None:
        raise_error(
            "`:capture-context` cannot pair with phased delivery",
            code="provider_context_phased_delivery_invalid",
            span=expr.delivery.span,
            form_path=expr.delivery.form_path,
            expansion_stack=expr.delivery.expansion_stack,
        )
    if phased:
        result_contract = derive_prompt_guided_structured_result_contract(
            return_type,
            workflow_name="phased-provider",
            step_id="result",
            type_env=context.type_env,
            span=expr.span,
            form_path=expr.form_path,
        )
        payload = result_contract.payload
        if result_contract.contract_kind == "output_bundle":
            has_result_content = bool(payload.get("fields"))
        else:
            # The discriminant is meaningful result content even when a union
            # variant intentionally has no fields.
            has_result_content = bool(payload.get("discriminant", {}).get("allowed"))
        if not has_result_content:
            raise_error(
                "contract_suffix_required: phased delivery requires a non-empty generated result contract",
                code="provider_phased_delivery_policy_invalid",
                span=expr.prompt.span,
                form_path=expr.prompt.form_path,
                expansion_stack=expr.prompt.expansion_stack,
                phased_delivery_diagnostic=phased_diagnostic(
                    "contract_suffix_required",
                    canonical_value=None,
                    primary_owner="result_contract_suffix",
                    primary_span=(
                        expr.prompt.prompt.declaration.return_spec.span
                        if isinstance(expr.prompt, PromptApplicationExpr)
                        else expr.prompt.span
                    ),
                ),
            )
    if phased:
        typed_prompt_application = with_phased_prompt_attempt_identity(
            typed_prompt_application
        )
    from .result_guidance import validate_result_guidance_example

    validate_result_guidance_example(
        expr.return_spec.guidance,
        expected_type=return_type,
        type_env=context.type_env,
    )
    if not is_transportable_result_type(
        return_type,
        type_env=context.type_env,
    ):
        raise_error(
            f"`provider-result` must return a transportable result type, got `{expr.returns_type_name}`",
            code="provider_result_return_type_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    active_phase_scope = context.active_phase_scope
    if (
        getattr(active_phase_scope, "uses_legacy_bridge", False)
        and not is_implementation_attempt_result_type(return_type)
    ):
        raise_error(
            "legacy implementation `with-phase` provider-result must return `ImplementationAttempt`",
            code="provider_result_return_type_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    typed_provider = typecheck_expected_extern_operand(
        expr.provider,
        expected_primitive="Provider",
        context=context,
        recurse=recurse,
        typed_factory=typed_factory,
    )
    if slash:
        typed_prompt = None
    elif typed_prompt_application is not None:
        typed_prompt = typed_factory(
            expr=typed_prompt_application,
            type_ref=PrimitiveTypeRef(name="Prompt"),
            effect=merge_effect_summaries(*prompt_fill_summaries),
        )
    else:
        typed_prompt = typecheck_expected_extern_operand(
            expr.prompt,
            expected_primitive="Prompt",
            context=context,
            recurse=recurse,
            typed_factory=typed_factory,
        )
    if expr.agent_origins is None and typed_provider.type_ref != PrimitiveTypeRef(name="Provider"):
        raise_error(
            "`provider-result` provider operand must resolve to `Provider`",
            code="provider_result_provider_invalid",
            span=expr.provider.span,
            form_path=expr.provider.form_path,
            expansion_stack=expr.provider.expansion_stack,
        )
    if typed_prompt is not None and typed_prompt.type_ref != PrimitiveTypeRef(name="Prompt"):
        raise_error(
            "`provider-result` prompt operand must resolve to `Prompt`",
            code="provider_result_prompt_invalid",
            span=expr.prompt.span,
            form_path=expr.prompt.form_path,
            expansion_stack=expr.prompt.expansion_stack,
        )
    provider_extern_name = None if expr.agent_origins is not None else _extern_operand_name(expr.provider)
    if expr.agent_origins is None and (provider_extern_name is None or context.extern_environment is None):
        raise_error(
            "`provider-result` requires a compiler-known provider extern",
            code="provider_result_provider_invalid",
            span=expr.provider.span,
            form_path=expr.provider.form_path,
            expansion_stack=expr.provider.expansion_stack,
        )
    provider_binding = context.extern_environment.bindings_by_name.get(provider_extern_name)
    if expr.agent_origins is None and not isinstance(provider_binding, ProviderExtern):
        raise_error(
            f"`provider-result` provider `{provider_extern_name}` is not a declared provider extern",
            code="provider_result_provider_invalid",
            span=expr.provider.span,
            form_path=expr.provider.form_path,
            expansion_stack=expr.provider.expansion_stack,
        )
    if typed_prompt_application is None and not slash:
        prompt_extern_name = _extern_operand_name(expr.prompt)
        if prompt_extern_name is None or context.extern_environment is None:
            raise_error(
                "`provider-result` requires a compiler-known prompt extern",
                code="provider_result_prompt_invalid",
                span=expr.prompt.span,
                form_path=expr.prompt.form_path,
                expansion_stack=expr.prompt.expansion_stack,
            )
        prompt_binding = context.extern_environment.bindings_by_name.get(prompt_extern_name)
        if not isinstance(prompt_binding, PromptExtern):
            raise_error(
                f"`provider-result` prompt `{prompt_extern_name}` is not a declared prompt extern",
                code="provider_result_prompt_invalid",
                span=expr.prompt.span,
                form_path=expr.prompt.form_path,
                expansion_stack=expr.prompt.expansion_stack,
            )
    session_operand = expr.fork_session or expr.continue_session
    if phased and session_operand is not None:
        raise_error(
            "`provider-result :fork-session` and `:continue-session` cannot pair with phased delivery",
            code="provider_result_session_phased_unsupported",
            span=session_operand.span,
            form_path=session_operand.form_path,
            expansion_stack=session_operand.expansion_stack,
        )
    # The contract turns would append to the conversation again (design D1). A fork with two turns is decided at
    # preflight by the bound template (fork design D9): an agy fork's launches all resume the fork.
    if delivery == "two-turn" and expr.continue_session is not None:
        raise_error(
            "`provider-result :continue-session` cannot pair with two-turn delivery",
            code="provider_result_session_two_turn_unsupported",
            span=expr.continue_session.span,
            form_path=expr.continue_session.form_path,
            expansion_stack=expr.continue_session.expansion_stack,
        )
    policy_summaries = []
    for field_name, policy_expr in (("model", expr.model), ("effort", expr.effort),
                                    ("fork_session", expr.fork_session), ("continue_session", expr.continue_session)):
        if policy_expr is None:
            continue
        typed_policy = recurse(policy_expr)
        if typed_policy.type_ref != PrimitiveTypeRef(name="String"):
            raise_error(
                f"`provider-result :{field_name.replace('_', '-')}` must have type `String`",
                code=f"provider_result_{field_name}_type_invalid",
                span=policy_expr.span,
                form_path=policy_expr.form_path,
                expansion_stack=policy_expr.expansion_stack,
            )
        if (
            not isinstance(policy_expr, (LiteralExpr, NameExpr, FieldAccessExpr))
            or typed_policy.effect_summary.direct_effects
            or typed_policy.effect_summary.transitive_effects
        ):
            raise_error(
                f"`provider-result :{field_name.replace('_', '-')}` must use an inline-lowerable String operand",
                code="provider_result_policy_operand_not_inline_lowerable",
                span=policy_expr.span,
                form_path=policy_expr.form_path,
                expansion_stack=policy_expr.expansion_stack,
            )
        policy_summaries.append(typed_policy.effect_summary)
    if expr.timeout_sec is not None:
        typed_timeout = recurse(expr.timeout_sec)
        _check_provider_timeout(expr.timeout_sec, typed_timeout, phased=phased)
        policy_summaries.append(typed_timeout.effect_summary)
    if phased and expr.timeout_sec is None:
        raise_error(
            "`provider-result :timeout-sec` is required for phased delivery",
            code="provider_phased_timeout_required",
            span=expr.delivery.span,
            form_path=expr.delivery.form_path,
            expansion_stack=expr.delivery.expansion_stack,
        )
    prompt_dependency_summaries = []
    if expr.prompt_dependencies is not None:
        for dependency_expr in (
            *expr.prompt_dependencies.required,
            *expr.prompt_dependencies.optional,
        ):
            dependency_extern_name = _extern_operand_name(dependency_expr)
            dependency_extern = (
                context.extern_environment.bindings_by_name.get(dependency_extern_name)
                if dependency_extern_name is not None and context.extern_environment is not None
                else None
            )
            if isinstance(dependency_extern, ProviderExtern):
                typed_dependency = typed_factory(
                    expr=dependency_expr,
                    type_ref=PrimitiveTypeRef(name="Provider"),
                    effect=EMPTY_EFFECT_SUMMARY,
                )
            elif isinstance(dependency_extern, PromptExtern):
                typed_dependency = typed_factory(
                    expr=dependency_expr,
                    type_ref=PrimitiveTypeRef(name="Prompt"),
                    effect=EMPTY_EFFECT_SUMMARY,
                )
            else:
                typed_dependency = recurse(dependency_expr)
            if (
                not isinstance(typed_dependency.type_ref, PathTypeRef)
                or typed_dependency.type_ref.definition.kind != "relpath"
            ):
                raise_error(
                    "prompt dependency operands must resolve to a relpath type",
                    code="prompt_dependency_operand_type_invalid",
                    span=dependency_expr.span,
                    form_path=dependency_expr.form_path,
                    expansion_stack=dependency_expr.expansion_stack,
                )
            if (
                not isinstance(dependency_expr, (NameExpr, FieldAccessExpr))
                or typed_dependency.effect_summary.direct_effects
                or typed_dependency.effect_summary.transitive_effects
            ):
                raise_error(
                    "prompt dependency operands must be inline-lowerable references",
                    code="prompt_dependency_operand_not_inline_lowerable",
                    span=dependency_expr.span,
                    form_path=dependency_expr.form_path,
                    expansion_stack=dependency_expr.expansion_stack,
                )
            prompt_dependency_summaries.append(typed_dependency.effect_summary)
    context_summary = EMPTY_EFFECT_SUMMARY
    context_type = None
    if expr.context_expr is not None:
        typed_context = recurse(expr.context_expr)
        from .context_types import is_fixed_context_type

        if not is_fixed_context_type(typed_context.type_ref):
            raise_error(
                "`provider-result :context` must have type `Context`",
                code="provider_context_input_type_invalid",
                span=expr.context_expr.span,
                form_path=expr.context_expr.form_path,
                expansion_stack=expr.context_expr.expansion_stack,
            )
        context_type = typed_context.type_ref
        context_summary = typed_context.effect_summary
    if expr.capture_context is not None and context_type is None:
        context_type = context.type_env.resolve_type(
            "Context",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    expression_result_type = return_type
    if expr.capture_context is not None:
        from .context_types import contextual_type

        expression_result_type = contextual_type(return_type, context_type)

    input_summaries = typecheck_provider_inputs(expr, recurse)
    provider_names = expr.agent_origins or (provider_extern_name or "provider-result",)
    provider_summary = effect_summary_from_direct(
        direct_effects=tuple(UsesProviderEffect(subject=tuple(name.split("."))) for name in provider_names)
    )
    return typed_factory(
        expr=(
            replace(expr, prompt=typed_prompt_application)
            if typed_prompt_application is not None
            else expr
        ),
        type_ref=expression_result_type,
        effect=merge_effect_summaries(
            typed_provider.effect_summary,
            typed_prompt.effect_summary if typed_prompt is not None else EMPTY_EFFECT_SUMMARY,
            *policy_summaries,
            *prompt_dependency_summaries,
            context_summary,
            *input_summaries,
            provider_summary,
        ),
    )


def require_evaluated_provider_bundle_path_target(
    expr: ProviderBundlePathExpr,
    target_type: PathTypeRef,
) -> None:
    """Apply the evaluated X4 root constraint to an already typed path."""

    if target_type.definition.under != ".orchestrate/runs":
        raise_error(
            "`provider-bundle-path :as` must be rooted under `.orchestrate/runs` for evaluated execution",
            code="provider_bundle_path_target_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )


def typecheck_provider_bundle_path_expr(
    expr: ProviderBundlePathExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    typed_source = recurse(expr.source_expr)
    target_type = context.type_env.resolve_type(
        expr.target_type_name,
        span=expr.span,
        form_path=expr.form_path,
    )
    if not isinstance(target_type, PathTypeRef) or target_type.definition.kind != "relpath":
        raise_error(
            "`provider-bundle-path :as` must resolve to a relpath type",
            code="provider_bundle_path_target_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    if ".." in target_type.definition.under.split("/"):
        raise_error(
            "`provider-bundle-path :as` may not escape the workspace",
            code="provider_bundle_path_target_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    require_evaluated_provider_bundle_path_target(expr, target_type)

    name = expr.source_expr.name if isinstance(expr.source_expr, NameExpr) else None
    binding = context.binding_env.get(name)
    source_expr = context.session_state.value_expr_env.get(name)
    if (getattr(binding, "kind", None) != "let" or not isinstance(source_expr, ProviderResultExpr)
            or _text_prompt(source_expr.prompt)):
        raise_error(
            "`provider-bundle-path` source must name a direct bundle-producing provider-result binding",
            code="provider_bundle_path_source_invalid",
            span=expr.source_expr.span,
            form_path=expr.source_expr.form_path,
            expansion_stack=expr.source_expr.expansion_stack,
        )

    return typed_factory(
        expr=expr,
        type_ref=target_type,
        effect=typed_source.effect_summary,
    )


def typecheck_command_result_expr(
    expr: CommandResultExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    from .contracts import is_transportable_result_type
    from .typecheck_agents import require_no_agent

    if is_macro_introduced_effect(expr.span, expr.expansion_stack):
        raise_required_lint(
            "macro expansion introduced a hidden command effect; move the `command-result` to authored workflow code",
            code="macro_hidden_effect",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    return_type = context.type_env.resolve_type(
        expr.returns_type_name,
        span=expr.span,
        form_path=expr.form_path,
    )
    from .result_guidance import validate_result_guidance_example

    validate_result_guidance_example(
        expr.return_spec.guidance,
        expected_type=return_type,
        type_env=context.type_env,
    )
    if not is_transportable_result_type(
        return_type,
        type_env=context.type_env,
    ):
        raise_error(
            f"`command-result` must return a transportable result type, got `{expr.returns_type_name}`",
            code="command_result_return_type_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    command_binding = None
    if context.command_boundary_environment is not None:
        binding_name = expr.adapter_name or expr.step_name
        command_binding = context.command_boundary_environment.bindings_by_name.get(binding_name)
        if command_binding is None:
            raise_error(
                f"`command-result` `{binding_name}` is missing command boundary metadata. "
                "Add it to commands.json beside the source, or name the manifest with --command-boundaries-file",
                code="command_adapter_missing_contract",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
    if expr.adapter_name is not None:
        _validate_command_adapter_binding(expr, command_binding)
    elif not expr.argv:
        from .command_boundaries import ExternalToolBinding

        if not isinstance(command_binding, ExternalToolBinding):
            raise_error("omitted `command-result :argv` requires an external-tool binding",
                        code="command_result_adapter_invalid" if command_binding is not None else "command_adapter_missing_contract",
                        span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack)
        expr = replace(expr, argv=tuple(
            LiteralExpr(value=token, literal_kind="string", span=expr.span,
                        form_path=expr.form_path, expansion_stack=expr.expansion_stack)
            for token in command_binding.stable_command
        ))
    arg_summaries = []
    typed_inputs = {}

    def check_operand(section, slot, value):
        typed = recurse(value)
        require_no_agent(typed.type_ref, where=f"command {section}", span=value.span,
                         form_path=value.form_path, expansion_stack=value.expansion_stack)
        arg_summaries.append(typed.effect_summary)
        if section == "inputs":
            typed_inputs[slot] = typed
        return typed.expr

    expr = map_command_operands(expr, check_operand)
    _validate_command_result_binding(expr, command_binding, context=context, typed_inputs=typed_inputs)
    command_summary = effect_summary_from_direct(
        direct_effects=(UsesCommandEffect(subject=(expr.step_name,)),)
    )
    return typed_factory(
        expr=expr,
        type_ref=return_type,
        effect=merge_effect_summaries(*arg_summaries, command_summary),
    )


def _validate_command_result_binding(expr, binding, *, context, typed_inputs):
    from .command_boundaries import CertifiedAdapterBinding, ExternalToolBinding

    if expr.adapter_name is None:
        if expr.inputs_present and not isinstance(binding, ExternalToolBinding):
            raise_error("`command-result :argv/:inputs` requires an external-tool binding",
                        code="command_result_adapter_invalid", span=expr.span,
                        form_path=expr.form_path, expansion_stack=expr.expansion_stack)
        validate_command_argv(expr, binding)
        for name, typed in typed_inputs.items():
            _validate_command_document_input(name, typed, context=context, expr=expr)
        if isinstance(binding, CertifiedAdapterBinding):
            validate_semantic_command_adapter_usage(expr, binding)
            _validate_command_adapter_return(expr, binding)
        return
    _validate_command_adapter_fields(expr, binding, typed_inputs=typed_inputs, context=context)


def _validate_command_adapter_binding(expr, binding):
    from .command_boundaries import CertifiedAdapterBinding, certified_adapter_supports_promoted_calls

    if not isinstance(binding, CertifiedAdapterBinding) or not certified_adapter_supports_promoted_calls(binding):
        raise_error(f"`command-result` adapter `{expr.adapter_name}` is missing promoted declaration metadata",
                    code="command_adapter_missing_contract", span=expr.span,
                    form_path=expr.form_path, expansion_stack=expr.expansion_stack)
    validate_semantic_command_adapter_usage(expr, binding)
    _validate_command_adapter_return(expr, binding)


def _validate_command_adapter_return(expr, binding):
    if binding.output_type_name != expr.returns_type_name:
        raise_error(f"`command-result` `{expr.step_name}` must return `{binding.output_type_name}`",
                    code="command_result_return_type_invalid", span=expr.span,
                    form_path=expr.form_path, expansion_stack=expr.expansion_stack)


def _validate_command_document_input(name, typed, *, context, expr, code="command_result_inputs_invalid"):
    from .contracts import _structured_result_field_definition
    from .procedure_typecheck import _type_ref_contains_type_param

    if _type_ref_contains_type_param(typed.type_ref):
        # Generic bodies are checked again with their instantiated type environment.
        return
    try:
        _structured_result_field_definition(typed.type_ref, span=expr.span,
            form_path=expr.form_path, type_env=context.type_env, allow_nested_structures=True)
    except (LispFrontendCompileError, TypeError):
        raise_error(f"`command-result` input `{name}` must be transportable", code=code,
                    span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack)


def _command_input_types_compatible(expected_type, input_type):
    from .procedure_typecheck import _type_ref_contains_type_param

    if (
        _type_ref_contains_type_param(input_type)
    ):
        return True
    return type_refs_compatible(expected_type, input_type)


def _validate_command_adapter_fields(expr, binding, *, typed_inputs, context):
    expected_fields = {field.name: field for field in binding.input_signature}
    missing_fields = tuple(
        field.name
        for field in binding.input_signature
        if field.required and field.name not in typed_inputs
    )
    if missing_fields:
        raise_error(
            f"`command-result` adapter `{expr.adapter_name}` is missing required inputs: {', '.join(missing_fields)}",
            code="command_result_adapter_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    extra_fields = tuple(name for name in typed_inputs if name not in expected_fields)
    if extra_fields:
        raise_error(
            f"`command-result` adapter `{expr.adapter_name}` declares unknown inputs: {', '.join(extra_fields)}",
            code="command_result_adapter_invalid",
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
        )
    for field_name, typed_input in typed_inputs.items():
        declared_field = expected_fields[field_name]
        expected_type = context.type_env.resolve_type(
            declared_field.type_name,
            span=expr.span,
            form_path=expr.form_path,
        )
        if not _command_input_types_compatible(expected_type, typed_input.type_ref):
            raise_error(
                f"`command-result` adapter `{expr.adapter_name}` input `{field_name}` must resolve to `{declared_field.type_name}`",
                code="type_mismatch",
                span=typed_input.expr.span,
                form_path=typed_input.expr.form_path,
                expansion_stack=typed_input.expr.expansion_stack,
            )
        _validate_adapter_input_projectable(
            field_name=field_name,
            typed_input=typed_input,
            context=context,
        )


def _validate_adapter_input_projectable(*, field_name: str, typed_input, context) -> None:
    _validate_command_document_input(field_name, typed_input, context=context, expr=typed_input.expr,
                                     code="command_adapter_input_not_projectable")
    return
