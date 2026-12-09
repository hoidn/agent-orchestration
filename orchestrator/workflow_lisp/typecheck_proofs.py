"""Variant-proof typing ownership for Workflow Lisp."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import NoReturn

from .conditionals import CondClauseRewrite, normalize_condition_expr, rewrite_cond_clauses

from .effects import EMPTY_EFFECT_SUMMARY, merge_effect_summaries
from .expressions import (
    CondExpr,
    FieldAccessExpr,
    IfExpr,
    LetProcExpr,
    LetStarExpr,
    ListExpr,
    ListMapExpr,
    LiteralExpr,
    MatchExpr,
    NameExpr,
    PureOpExpr,
    UnionVariantTagExpr,
)
from .loops import LoopControlTypeRef
from .parametric_constraints import SharedUnionFieldCapability, constraint_field_type_satisfied
from .syntax import ExpansionFrame

from .type_env import (
    DiscriminantTypeRef,
    FrontendTypeEnvironment,
    PrimitiveTypeRef,
    RecordTypeRef,
    TypeRef,
    TypeParamRef,
    UnionTypeRef,
    VariantCaseTypeRef,
    type_refs_compatible,
    unknown_field_notes,
)
from .typecheck_context import (
    _type_label,
    _unify_loop_control_types,
    raise_error,
)


@dataclass(frozen=True)
class BindingIdentity:
    """Stable identity for one lexical binding, independent of spelling.

    ``path`` is the enclosing authored form path, ``kind`` distinguishes the
    binder family (root, param, arm, let), ``name`` is the binder spelling, and
    ``ordinal`` disambiguates same-spelling binders in nested scopes. Shadowed
    binders receive distinct ordinals so facts keyed by identity never collide
    merely because two binders share a name.
    """

    path: tuple[str, ...]
    kind: str
    name: str
    ordinal: int = 0
    # Where the binder is written (`binder_origin`): its node's source file and, for each macro expansion the node
    # comes from, the expanding module and the expansion's id. `path` names neither, so binders of one name in
    # same-named procedures of two modules, or in two modules' expansions of one macro, are otherwise equal. Not
    # compared or hashed, so every fact keyed by identity keeps its key; not printed or serialized, as it holds
    # absolute paths.
    origin: tuple = field(default=(), compare=False, hash=False, repr=False,
                          metadata={"json_omit_always": True, "semantic_identity_omit": True})
    # The base definition whose parameter this binder is (its qualified name; a `let-proc` local's base name for its
    # `param` binders), read only by the pure-procedure expansion's map of renamed parameters: `path` names no
    # module, so two definitions of one name in two modules have equal identities. Not compared, hashed, printed or
    # keyed: every fact keyed by identity keeps its key.
    owner: str | None = field(default=None, compare=False, hash=False, repr=False,
                              metadata={"json_omit_always": True, "semantic_identity_omit": True})


@dataclass(frozen=True)
class PossibleVariants:
    """Closed set of variants still possible for one union binding.

    ``variants`` is the frozenset of variant names still reachable on this
    path. An empty set is unreachable; only a singleton authorizes a
    variant-only field. ``union_name`` preserves the owning union's identity so
    facts remain self-contained through WCC carriage and restore descriptors.
    """

    union_name: str
    variants: frozenset[str]


@dataclass(frozen=True)
class ProofScope:
    """Frontend-local proof facts for the current checking scope.

    Facts are keyed by stable lexical :class:`BindingIdentity`, never by
    identifier spelling. A binding absent from ``facts`` is unconstrained (all
    declared variants possible).
    """

    facts: Mapping[BindingIdentity, PossibleVariants]


class _Unreachable:
    """Sentinel marking a statically unreachable branch path."""


UNREACHABLE = _Unreachable()


def join_possible_variants(
    left: PossibleVariants | None,
    right: PossibleVariants | None,
) -> PossibleVariants | None:
    """Union two possible sets for the same binding identity.

    ``None`` means "no fact established" (all variants possible). The union of
    an unconstrained path and a narrowed path is unconstrained.
    """
    if left is None or right is None:
        return None
    if left.union_name != right.union_name:
        return None
    return PossibleVariants(
        union_name=left.union_name,
        variants=left.variants | right.variants,
    )


def join_fact_maps(
    left: Mapping[BindingIdentity, PossibleVariants],
    right: Mapping[BindingIdentity, PossibleVariants],
) -> dict[BindingIdentity, PossibleVariants]:
    """Join two fact maps per binding identity."""
    merged: dict[BindingIdentity, PossibleVariants] = {}
    for identity in set(left) | set(right):
        joined = join_possible_variants(left.get(identity), right.get(identity))
        if joined is not None:
            merged[identity] = joined
    return merged


def intersect_variant(
    current: PossibleVariants | None,
    *,
    union_name: str,
    variant: str,
) -> PossibleVariants:
    """Refine one binding's possible set to a single variant."""
    if current is None:
        return PossibleVariants(union_name=union_name, variants=frozenset({variant}))
    return PossibleVariants(
        union_name=current.union_name,
        variants=current.variants & frozenset({variant}),
    )


def exclude_variant(
    current: PossibleVariants | None,
    *,
    union_name: str,
    variant: str,
    full_variants: frozenset[str],
) -> PossibleVariants:
    """Refine one binding's possible set by excluding one variant."""
    if current is None:
        return PossibleVariants(union_name=union_name, variants=full_variants - {variant})
    return PossibleVariants(
        union_name=current.union_name,
        variants=current.variants - {variant},
    )


def _variant_has_field(variant_type: VariantCaseTypeRef, field_name: str) -> bool:
    return any(field.name == field_name for field in variant_type.definition.fields)


def _union_has_any_field(union_type: UnionTypeRef, field_name: str) -> bool:
    return any(field.name == field_name for variant in union_type.definition.variants for field in variant.fields)


def _singleton_variant(possible: PossibleVariants | None) -> str | None:
    if possible is None or len(possible.variants) != 1:
        return None
    return next(iter(possible.variants))


def _variant_proof_hint(union: UnionTypeRef, field_name: str, binding_identity, *, path_segment: bool) -> str:
    """Which variants carry `field_name`, and the proving forms, for an unproved read."""
    owners = [row.name for row in union.definition.variants
              if field_name in union.variant_field_types.get(row.name, {})]
    hint = f": variant {' or '.join(f'`{name}`' for name in owners)} has it"
    subject = "" if path_segment else getattr(binding_identity, "name", "")
    if not subject or subject.startswith("%"):  # a field path, or a macro-generated binding
        return hint + "; bind the value to a name, then test or match that name"
    return (hint + f"; prove it in the same body with `(if (= {subject}.variant {owners[0]}) ...)` or "
            f"`(match {subject} (({owners[0]} v) ... v.{field_name} ...) ...)` (a proof does not reach "
            f"into a `fn`, map or `let-proc` body)")


def resolve_field_access(
    base_type: TypeRef,
    *,
    base_name: str,
    binding_identity: BindingIdentity | None,
    field_name: str,
    span,
    form_path: tuple[str, ...],
    type_env: FrontendTypeEnvironment,
    proof_scope: ProofScope,
    shared_union_field_capabilities: tuple[SharedUnionFieldCapability, ...] = (),
    path_segment: bool = False,
) -> TypeRef:
    capability_type = _shared_union_field_type(
        base_type=base_type,
        field_name=field_name,
        shared_union_field_capabilities=shared_union_field_capabilities,
    )
    if capability_type is not None:
        return capability_type
    if isinstance(base_type, UnionTypeRef) and field_name == "variant":
        return DiscriminantTypeRef(
            union_name=base_type.name,
            variant_names=tuple(variant.name for variant in base_type.definition.variants),
            applied_union=base_type if base_type.type_args else None,
            owner_union=base_type,
        )
    if isinstance(base_type, RecordTypeRef):
        return type_env.record_field(base_type, field_name, span=span, form_path=form_path)
    if isinstance(base_type, VariantCaseTypeRef):
        if _variant_has_field(base_type, field_name):
            return type_env.record_field(base_type, field_name, span=span, form_path=form_path)
        if type_env.field_exists_in_other_variant(base_type, field_name):
            raise_error(
                f"field `{field_name}` is not available under proven variant `{base_type.variant_name}`",
                code="variant_ref_wrong_variant",
                span=span,
                form_path=form_path,
            )
        _raise_unknown_variant_field(base_type, field_name, span=span, form_path=form_path)
    if isinstance(base_type, UnionTypeRef):
        possible = proof_scope.facts.get(binding_identity) if binding_identity is not None else None
        variant_name = _singleton_variant(possible)
        if variant_name is None:
            if _union_has_any_field(base_type, field_name):
                raise_error(
                    f"field `{field_name}` requires variant proof for `{base_type.name}`"
                    + _variant_proof_hint(base_type, field_name, binding_identity, path_segment=path_segment),
                    code="variant_ref_unproved",
                    span=span,
                    form_path=form_path,
                )
            raise_error(
                f"unknown field `{field_name}` for union `{base_type.name}`",
                code="record_field_unknown",
                span=span,
                form_path=form_path,
                notes=unknown_field_notes(field_name, tuple(dict.fromkeys(
                    field.name for variant in base_type.definition.variants for field in variant.fields
                ))),
            )
        variant_type = type_env.union_variant(
            base_type,
            variant_name,
            span=span,
            form_path=form_path,
        )
        if _variant_has_field(variant_type, field_name):
            return type_env.record_field(
                variant_type,
                field_name,
                span=span,
                form_path=form_path,
            )
        if type_env.field_exists_in_other_variant(variant_type, field_name):
            raise_error(
                f"field `{field_name}` is not available under proven variant `{variant_name}`",
                code="variant_ref_wrong_variant",
                span=span,
                form_path=form_path,
            )
        _raise_unknown_variant_field(variant_type, field_name, span=span, form_path=form_path)
    raise_error(
        f"type `{_type_label(base_type)}` does not support field access",
        code="record_field_unknown",
        span=span,
        form_path=form_path,
    )


def _raise_unknown_variant_field(
    variant_type: VariantCaseTypeRef,
    field_name: str,
    *,
    span,
    form_path: tuple[str, ...],
) -> NoReturn:
    raise_error(
        f"unknown field `{field_name}` for variant `{variant_type.variant_name}` of `{variant_type.union_name}`",
        code="record_field_unknown",
        span=span,
        form_path=form_path,
        notes=unknown_field_notes(field_name, tuple(field.name for field in variant_type.definition.fields)),
    )


def typecheck_field_access_expr(
    expr: FieldAccessExpr,
    *,
    context,
    recurse,
    typed_factory,
):
    typed_base = recurse(expr.base)
    current_type = typed_base.type_ref
    base_name = expr.base.name if isinstance(expr.base, NameExpr) else ""
    binding_identity = context.binding_env.get(base_name) if base_name else None
    shared_field_types = []
    retained = expr.shared_field_types or (None,) * len(expr.fields)
    for index, (field_name, prior_target) in enumerate(zip(expr.fields, retained, strict=True)):
        capabilities = context.shared_union_field_capabilities
        target = _shared_union_field_type(
            base_type=current_type, field_name=field_name,
            shared_union_field_capabilities=capabilities,
        )
        if target is None:
            target = _validated_retained_shared_target(current_type, field_name, prior_target)
            if target is not None:
                capabilities = (*capabilities, SharedUnionFieldCapability(current_type.name, field_name, target))
        shared_field_types.append(target)
        current_type = resolve_field_access(
            current_type,
            base_name=base_name,
            binding_identity=binding_identity,
            field_name=field_name,
            span=expr.span,
            form_path=expr.form_path,
            type_env=context.type_env,
            proof_scope=context.proof_scope,
            shared_union_field_capabilities=capabilities,
            path_segment=index > 0,
        )
    typed_expr = replace(
        expr, base=typed_base.expr,
        shared_field_types=tuple(shared_field_types) if any(shared_field_types) else (),
    )
    return typed_factory(expr=typed_expr, type_ref=current_type, effect=typed_base.effect_summary)


def _validated_retained_shared_target(base_type: TypeRef, field_name: str, target: TypeRef | None) -> TypeRef | None:
    """Revalidate a typed segment when inline retyping has lost its local context."""
    if target is None or isinstance(target, TypeParamRef) or not isinstance(base_type, UnionTypeRef) or not base_type.definition.variants:
        return None
    actuals = (base_type.variant_field_types.get(variant.name, {}).get(field_name)
               for variant in base_type.definition.variants)
    return target if all(actual is not None and constraint_field_type_satisfied(actual, target)
                         for actual in actuals) else None


def _shared_union_field_type(
    *,
    base_type: TypeRef,
    field_name: str,
    shared_union_field_capabilities: tuple[SharedUnionFieldCapability, ...],
) -> TypeRef | None:
    for capability in shared_union_field_capabilities:
        if capability.field_name != field_name:
            continue
        if isinstance(base_type, UnionTypeRef) and capability.union_type_name == base_type.name:
            return capability.field_type_ref
        if isinstance(base_type, TypeParamRef) and capability.type_param_name == base_type.name:
            return capability.field_type_ref
    return None


def binder_origin(node) -> tuple:
    """Where a binder is written: its node's source file and the expansions it comes from.

    Each expansion is keyed by (expanding module, `expansion_id`): ids are numbered per module, so the pair names
    one expansion in the program, nested or not. Procedure and helper frames are left out."""
    span = getattr(node, "span", None)
    return (span.start.path if span is not None else None,
            tuple((frame.module, frame.expansion_id)
                  for frame in node.expansion_stack if isinstance(frame, ExpansionFrame)))


def _allocate_binding_identity(
    binding_env: Mapping[str, BindingIdentity],
    *,
    form_path: tuple[str, ...],
    kind: str,
    name: str,
    node,
) -> BindingIdentity:
    """Allocate a stable identity for one new binder, shadow-aware; `node` gives its `origin`."""
    parent = binding_env.get(name)
    ordinal = (parent.ordinal + 1) if parent is not None else 0
    return BindingIdentity(path=form_path, kind=kind, name=name, ordinal=ordinal, origin=binder_origin(node))


def _typed_subject_records_more(typed_subject_expr) -> bool:
    """Whether the typed subject records what its authored form lacks: a field read through a shared
    field type, or an effect in a constructor, list, `list/map` source or path child."""

    from .expression_traversal import holds_effect_in_a_value, walk_expr

    return holds_effect_in_a_value(typed_subject_expr) or any(
        isinstance(node, FieldAccessExpr) and node.shared_field_types for node in walk_expr(typed_subject_expr)
    )


def _authored_list(expr) -> bool:
    """A list or a `list/map` as written: their item types only typecheck records, and elaboration does not
    lower them in that form."""
    if isinstance(expr, ListExpr):
        return not isinstance(expr.element_type_ref, TypeRef) or len(expr.items) != len(expr.item_type_refs)
    return isinstance(expr, ListMapExpr) and (expr.source_item_type_ref is None or expr.result_item_type_ref is None)


def _reached_unlowerable(expr, *, in_let_proc: bool = False) -> bool:
    """Whether `expr` holds a `cond` outside the bodies of its `let-proc` locals, which lower from their lifted
    procedures, or an authored list or `list/map` outside every `let-proc` form. Typecheck replaces a
    `let-proc` node, the call in its body included, by its rewrite, so a list there lowered from the rewrite
    and the subject built as written; it keeps doing so (B1 of the review of staged-authoring Task 0b)."""
    from .expression_traversal import iter_child_exprs

    if isinstance(expr, CondExpr) or (not in_let_proc and _authored_list(expr)):
        return True
    if isinstance(expr, LetProcExpr):
        return _reached_unlowerable(expr.body, in_let_proc=True)
    return any(_reached_unlowerable(child, in_let_proc=in_let_proc) for child in iter_child_exprs(expr))


def _kept_match_subject(expr: MatchExpr, typed_subject_expr, *, context):
    """Return the subject the typed `match` node carries.

    The authored subject, so every program that compiled before lowers as it did,
    with the provider marks of its typed form (`prompt_values.carry_provider_marks`).
    Subjects that cannot lower in their authored form carry their typechecked
    form instead, as the same subject bound with `let*` does:
    - a call of a generic procedure through a hook whose type uses a type
      parameter: it lowers only as the specialized procedure, and the authored
      call is rejected with `proc_ref_signature_invalid`;
    - a subject that applies a typed prompt, in a provider call or as a
      `request-input` question: typecheck gives the application its compiled
      identity, and the authored application, which has none, is rejected with
      `compiled_prompt_fragment_identity_missing` (a provider call) or ends in
      `compiler_defect` (a question);
    - a call of a procedure with `Prompt[T]` or `Provider` parameters, or a
      provider call naming such a parameter: it lowers only as typecheck
      rewrote it (Task P2 of the staged-authoring plan);
    - an external command with omitted argv: typecheck resolves its static
      command, and the authored empty argv cannot cross into the closed program;
    - a subject whose constructor, list, `list/map` source or path child holds an
      effect: only the typechecked form records it, and no earlier program has one;
    - a subject with a `cond` in it that elaboration reaches (`_reached_unlowerable`):
      typecheck erases it into `if`, and the authored `cond`, which elaboration
      does not take, ended in `compiler_defect`;
    - a subject with a list or a `list/map` in it outside every `let-proc`
      form: typecheck records their item types, and the authored forms, which
      have none, ended in `compiler_defect` (D2 of the staged-authoring plan).
    """
    from .expression_traversal import walk_expr
    from .expressions import CommandResultExpr, ProviderResultExpr, RequestInputExpr
    from .procedure_typecheck import calls_generic_procedure_through_type_dependent_hook
    from .prompt_values import carry_provider_marks, lowers_only_typed
    from .prompts import PromptApplicationExpr

    if _typed_subject_records_more(typed_subject_expr):
        return typed_subject_expr

    if any(
        (isinstance(node, ProviderResultExpr) and isinstance(node.prompt, PromptApplicationExpr))
        or (isinstance(node, RequestInputExpr) and isinstance(node.question, PromptApplicationExpr))
        or (isinstance(node, CommandResultExpr) and node.adapter_name is None and not node.argv)
        for node in walk_expr(expr.subject)
    ) or _reached_unlowerable(expr.subject) or (
        context.procedure_catalog is not None
        and calls_generic_procedure_through_type_dependent_hook(
            expr.subject, procedure_catalog=context.procedure_catalog
        )
    ) or lowers_only_typed(expr.subject, context):
        return typed_subject_expr
    return carry_provider_marks(expr.subject, typed_subject_expr)


def _branch_types_differ(first: TypeRef, second: TypeRef) -> bool:
    """Return whether two `if` or `cond` branch types are different types.

    Two applied generic unions are one type when they apply the same
    declaration to compatible arguments, whatever module spelling their names
    carry (`p/lib::Result[Candidate String]` and `Result[Candidate String]`).
    Applied unions exist only from target 2.33; every other type compares
    exactly, as before.
    """

    if isinstance(first, UnionTypeRef) and isinstance(second, UnionTypeRef) and first.type_args and second.type_args:
        return not type_refs_compatible(first, second)
    return first != second


def typecheck_match_expr(
    expr: MatchExpr,
    *,
    context,
    recurse,
    typed_factory,
    expected_type: TypeRef | None = None,
):
    from dataclasses import replace

    typed_subject = recurse(expr.subject)
    if isinstance(typed_subject.type_ref, TypeParamRef):
        raise_error(
            f"match on type parameter `{typed_subject.type_ref.name}` requires declared `has-union-variant` capabilities",
            code="parametric_capability_undeclared",
            span=expr.subject.span,
            form_path=expr.subject.form_path,
        )
    if not isinstance(typed_subject.type_ref, UnionTypeRef):
        raise_error(
            "match subject must have a union type",
            code="match_subject_not_union",
            span=expr.subject.span,
            form_path=expr.subject.form_path,
        )
    union_type = typed_subject.type_ref
    seen_variants: set[str] = set()
    expected_variants = {variant.name for variant in union_type.definition.variants}
    arm_result_type: TypeRef | LoopControlTypeRef | None = None
    arm_summaries = [typed_subject.effect_summary]
    rewritten_arms = []
    subject_identity = (
        context.binding_env.get(expr.subject.name)
        if isinstance(expr.subject, NameExpr)
        else None
    )
    for arm in expr.arms:
        if arm.variant_name in seen_variants:
            raise_error(
                f"duplicate match arm `{arm.variant_name}`",
                code="union_match_non_exhaustive",
                span=arm.span,
                form_path=arm.form_path,
            )
        seen_variants.add(arm.variant_name)
        variant_type = context.type_env.union_variant(
            union_type,
            arm.variant_name,
            span=arm.span,
            form_path=arm.form_path,
        )
        arm_env = dict(context.value_env)
        arm_env[arm.binding_name] = variant_type
        arm_binding_env = dict(context.binding_env)
        # A procedure body copied into its caller keeps its arm's identity, as a `let*` and a loop keep theirs: a
        # `let-proc` capture of the arm binder reads it by that identity.
        binding_identity = arm.binding_identity or _allocate_binding_identity(
            arm_binding_env,
            form_path=arm.form_path,
            kind="arm",
            name=arm.binding_name,
            node=arm,
        )
        arm_binding_env[arm.binding_name] = binding_identity
        arm_facts = dict(context.proof_scope.facts)
        if subject_identity is not None:
            arm_facts[subject_identity] = PossibleVariants(
                union_name=union_type.name,
                variants=frozenset({arm.variant_name}),
            )
        typed_body = recurse(
            arm.body,
            value_env=arm_env,
            binding_env=arm_binding_env,
            proof_scope=ProofScope(facts=arm_facts),
            expected_type=expected_type,
        )
        arm_summaries.append(typed_body.effect_summary)
        rewritten_arms.append(
            replace(
                arm,
                body=typed_body.expr,
                binding_identity=binding_identity,
            )
        )
        if arm_result_type is None:
            arm_result_type = typed_body.type_ref
            continue
        unified_loop_control = _unify_loop_control_types(arm_result_type, typed_body.type_ref)
        if unified_loop_control is not None:
            arm_result_type = unified_loop_control
            continue
        if isinstance(arm_result_type, LoopControlTypeRef) and isinstance(typed_body.type_ref, LoopControlTypeRef):
            raise_error(
                f"`done` expected `{_type_label(arm_result_type.result_type_ref)}` but got `{_type_label(typed_body.type_ref.result_type_ref)}`",
                code="loop_recur_done_type_mismatch",
                span=arm.body.span,
                form_path=arm.body.form_path,
            )
        if not type_refs_compatible(arm_result_type, typed_body.type_ref):
            raise_error(
                f"match arm for `{arm.variant_name}` returned `{_type_label(typed_body.type_ref)}`"
                f" but expected `{_type_label(arm_result_type)}`",
                code="type_mismatch",
                span=arm.body.span,
                form_path=arm.body.form_path,
            )
    if seen_variants != expected_variants:
        missing = sorted(expected_variants - seen_variants)
        raise_error(
            f"match must cover every variant of `{union_type.name}`; missing `{missing[0]}`",
            code="union_match_non_exhaustive",
            span=expr.span,
            form_path=expr.form_path,
        )
    if arm_result_type is None:
        raise_error(
            "match requires at least one arm",
            code="union_match_non_exhaustive",
            span=expr.span,
            form_path=expr.form_path,
        )
    return typed_factory(
        expr=replace(
            expr,
            subject=_kept_match_subject(expr, typed_subject.expr, context=context),
            arms=tuple(rewritten_arms),
        ),
        type_ref=arm_result_type,
        effect=merge_effect_summaries(*arm_summaries),
    )

def _require_exact_bool(type_ref: TypeRef, *, condition_expr) -> None:
    """Reject a non-``Bool`` `if` condition with ``if_condition_not_bool``."""
    if type_ref != PrimitiveTypeRef(name="Bool"):
        raise_error(
            "`if` condition must resolve to exact `Bool`",
            code="if_condition_not_bool",
            span=condition_expr.span,
            form_path=condition_expr.form_path,
        )


def typecheck_if_expr(
    expr: IfExpr,
    *,
    context,
    recurse,
    typed_factory,
    expected_type: TypeRef | None = None,
):
    from dataclasses import replace

    typed_condition = recurse(expr.condition_expr)

    true_proof_facts: dict | None = None
    false_proof_facts: dict | None = None
    _require_exact_bool(typed_condition.type_ref, condition_expr=expr.condition_expr)
    true_env, false_env = analyze_condition(
        typed_condition.expr,
        binding_env=context.binding_env,
        facts=context.proof_scope.facts,
    )
    true_proof_facts = dict(true_env) if true_env is not UNREACHABLE else {}
    false_proof_facts = dict(false_env) if false_env is not UNREACHABLE else {}
    normalized_condition = normalize_condition_expr(
        typed_condition.expr,
        type_ref=typed_condition.type_ref,
        effect_summary=typed_condition.effect_summary,
    )
    then_proof_scope = (
        ProofScope(facts=true_proof_facts)
        if true_proof_facts is not None
        else context.proof_scope
    )
    else_proof_scope = (
        ProofScope(facts=false_proof_facts)
        if false_proof_facts is not None
        else context.proof_scope
    )
    typed_then = recurse(
        expr.then_expr,
        proof_scope=then_proof_scope,
        expected_type=expected_type,
    )
    typed_else = recurse(
        expr.else_expr,
        proof_scope=else_proof_scope,
        expected_type=expected_type,
    )
    result_type = _unify_loop_control_types(typed_then.type_ref, typed_else.type_ref)
    if result_type is None:
        if isinstance(typed_then.type_ref, LoopControlTypeRef) and isinstance(
            typed_else.type_ref,
            LoopControlTypeRef,
        ):
            raise_error(
                f"`done` expected `{_type_label(typed_then.type_ref.result_type_ref)}` but got `{_type_label(typed_else.type_ref.result_type_ref)}`",
                code="loop_recur_done_type_mismatch",
                span=expr.else_expr.span,
                form_path=expr.else_expr.form_path,
            )
        if _branch_types_differ(typed_then.type_ref, typed_else.type_ref):
            raise_error(
                f"`if` branches must return the same type; got `{_type_label(typed_then.type_ref)}` and `{_type_label(typed_else.type_ref)}`",
                code="type_mismatch",
                span=expr.span,
                form_path=expr.form_path,
            )
        result_type = typed_then.type_ref
    normalized_if = replace(
        expr,
        condition_expr=normalized_condition.terminal,
        then_expr=typed_then.expr,
        else_expr=typed_else.expr,
        true_proof_context=true_proof_facts,
        false_proof_context=false_proof_facts,
    )
    if normalized_condition.bindings:
        result_expr = LetStarExpr(
            bindings=normalized_condition.bindings,
            body=normalized_if,
            span=expr.span,
            form_path=expr.form_path,
            expansion_stack=expr.expansion_stack,
            condition_normalization_input=replace(
                normalized_if,
                condition_expr=typed_condition.expr,
            ),
        )
    else:
        result_expr = normalized_if
    return typed_factory(
        expr=result_expr,
        type_ref=result_type,
        effect=merge_effect_summaries(
            normalized_condition.effect_summary,
            typed_then.effect_summary,
            typed_else.effect_summary,
        ),
    )


def typecheck_cond_expr(
    expr: CondExpr,
    *,
    context,
    recurse,
    typed_factory,
    expected_type: TypeRef | None = None,
):
    """Typecheck and erase one target-2.26 ``cond`` form.

    Clauses are checked in authored order: each condition is analyzed under the
    residual false environment of all earlier clauses, and each body is checked
    under its own true environment. All clause and else body result types unify
    exactly as ``if`` does, even when a clause is statically dead. A
    no-``else`` form is exhaustive only when a pure condition statically folds
    true or possible-set refinement makes the final false environment
    unreachable. An effect-free exhaustive terminal test is erased; an effectful
    one binds its normalized condition once and continues to its body.
    """

    condition_clauses = [clause for clause in expr.clauses if not clause.is_else]
    final_else_clause = next(
        (clause for clause in expr.clauses if clause.is_else),
        None,
    )
    no_else = final_else_clause is None

    residual_facts: dict = dict(context.proof_scope.facts)
    # Facts the emitted tree actually justifies at the else continuation: the
    # false-proof context of the last EMITTED clause. Erased guards (dead
    # clauses, exhaustive-clause false envs) contribute nothing.
    else_facts: dict = dict(residual_facts)
    rewritten: list[CondClauseRewrite] = []
    effect_summaries: list = []
    result_type: TypeRef | LoopControlTypeRef | None = None
    residual_unreachable = False
    terminal_rewrite: CondClauseRewrite | None = None
    terminal_effect_summary = EMPTY_EFFECT_SUMMARY
    terminal_facts: dict = dict(residual_facts)

    def unify_result(new_type, *, span, form_path):
        nonlocal result_type
        if result_type is None:
            result_type = new_type
            return
        unified = _unify_loop_control_types(result_type, new_type)
        if unified is not None:
            result_type = unified
            return
        if isinstance(result_type, LoopControlTypeRef) and isinstance(
            new_type,
            LoopControlTypeRef,
        ):
            raise_error(
                f"`done` expected `{_type_label(result_type.result_type_ref)}` but got `{_type_label(new_type.result_type_ref)}`",
                code="loop_recur_done_type_mismatch",
                span=span,
                form_path=form_path,
            )
        if _branch_types_differ(result_type, new_type):
            raise_error(
                f"`cond` clauses must return the same type; got `{_type_label(result_type)}` and `{_type_label(new_type)}`",
                code="type_mismatch",
                span=span,
                form_path=form_path,
            )
        result_type = new_type

    for clause in condition_clauses:
        clause_is_dead = residual_unreachable
        clause_facts = dict(residual_facts)
        typed_condition = recurse(
            clause.condition_expr,
            proof_scope=ProofScope(facts=residual_facts),
        )
        if typed_condition.type_ref != PrimitiveTypeRef(name="Bool"):
            raise_error(
                "`cond` clause condition must resolve to exact `Bool`",
                code="cond_condition_not_bool",
                span=clause.condition_expr.span,
                form_path=clause.condition_expr.form_path,
                expansion_stack=clause.condition_expr.expansion_stack,
            )
        true_env, false_env = analyze_condition(
            typed_condition.expr,
            binding_env=context.binding_env,
            facts=residual_facts,
        )
        true_proof_facts = dict(true_env) if true_env is not UNREACHABLE else {}
        false_proof_facts = dict(false_env) if false_env is not UNREACHABLE else {}
        typed_result = recurse(
            clause.result_expr,
            proof_scope=ProofScope(facts=true_proof_facts),
            expected_type=expected_type,
        )
        normalized_condition = normalize_condition_expr(
            typed_condition.expr,
            type_ref=typed_condition.type_ref,
            effect_summary=typed_condition.effect_summary,
        )
        if not clause_is_dead:
            effect_summaries.append(typed_condition.effect_summary)
            effect_summaries.append(typed_result.effect_summary)
        unify_result(
            typed_result.type_ref,
            span=clause.result_expr.span,
            form_path=clause.result_expr.form_path,
        )
        rewrite = CondClauseRewrite(
            condition_bindings=normalized_condition.bindings,
            condition_input=typed_condition.expr,
            condition_terminal=normalized_condition.terminal,
            result_expr=typed_result.expr,
            true_proof_context=true_proof_facts,
            false_proof_context=false_proof_facts,
            span=clause.span,
            form_path=clause.form_path,
            expansion_stack=clause.expansion_stack,
        )
        if no_else and not clause_is_dead and false_env is UNREACHABLE:
            # The reachable clause whose false environment becomes unreachable
            # is the effective terminal: its body supplies the final
            # continuation and its now-provably-true condition is erased. A
            # positional terminal that is already dead is dropped here, so its
            # body is never emitted into the rewritten tree.
            terminal_rewrite = rewrite
            terminal_effect_summary = typed_condition.effect_summary
            terminal_facts = clause_facts
        elif not clause_is_dead:
            rewritten.append(rewrite)
        if not clause_is_dead:
            else_facts = false_proof_facts
        if false_env is UNREACHABLE:
            residual_unreachable = True
            residual_facts = clause_facts
        else:
            residual_facts = false_proof_facts

    if final_else_clause is not None:
        typed_else = recurse(
            final_else_clause.result_expr,
            proof_scope=ProofScope(facts=else_facts),
            expected_type=expected_type,
        )
        effect_summaries.append(typed_else.effect_summary)
        unify_result(
            typed_else.type_ref,
            span=final_else_clause.result_expr.span,
            form_path=final_else_clause.result_expr.form_path,
        )
        final_expr = typed_else.expr
    else:
        if not residual_unreachable:
            raise_error(
                "`cond` requires a final `else` clause unless the clauses are provably exhaustive",
                code="cond_non_exhaustive",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        assert terminal_rewrite is not None
        if terminal_effect_summary == EMPTY_EFFECT_SUMMARY:
            final_expr = terminal_rewrite.result_expr
        elif terminal_rewrite.condition_bindings:
            from .wcc.hygiene import fresh_name, reserved_identifiers

            terminal_condition = _fold_forced_terminal_tests(
                terminal_rewrite.condition_input,
                binding_env=context.binding_env,
                facts=terminal_facts,
            )
            discard_name = fresh_name(
                "__cond_terminal_test",
                reserved_identifiers(
                    (terminal_condition, terminal_rewrite.result_expr),
                    value_env=context.value_env,
                    compile_time_bindings=context.session_state.value_expr_env,
                ),
            )
            final_expr = LetStarExpr(
                bindings=tuple(
                    (name, _fold_forced_terminal_tests(binding_expr, binding_env=context.binding_env, facts=terminal_facts))
                    for name, binding_expr in terminal_rewrite.condition_bindings
                ),
                body=terminal_rewrite.result_expr,
                span=terminal_rewrite.span,
                form_path=terminal_rewrite.form_path,
                expansion_stack=terminal_rewrite.expansion_stack,
                condition_normalization_input=LetStarExpr(
                    bindings=((discard_name, terminal_condition),),
                    body=terminal_rewrite.result_expr,
                    span=terminal_rewrite.span,
                    form_path=terminal_rewrite.form_path,
                    expansion_stack=terminal_rewrite.expansion_stack,
                ),
            )
        else:
            raise AssertionError(
                "effectful cond terminal normalized without bindings"
            )

    return typed_factory(
        expr=rewrite_cond_clauses(rewritten, final_expr=final_expr),
        type_ref=result_type,
        effect=merge_effect_summaries(*effect_summaries),
    )

def analyze_condition(
    expr,
    *,
    binding_env: Mapping[str, BindingIdentity],
    facts: Mapping[BindingIdentity, PossibleVariants],
):
    """Return ``(when_true, when_false)`` proof environments for a condition.

    Each result is either ``UNREACHABLE`` or a fresh facts dict. Literals,
    ``=``/``!=`` discriminant comparisons, and ``and``/``or``/``not``
    composition refine the incoming facts. Any other Boolean expression routes
    without narrowing (``(facts, facts)``).
    """
    if isinstance(expr, LiteralExpr) and expr.literal_kind == "bool":
        if expr.value is True:
            return (dict(facts), UNREACHABLE)
        return (UNREACHABLE, dict(facts))
    if isinstance(expr, PureOpExpr):
        if expr.operator == "not":
            true_f, false_f = analyze_condition(
                expr.args[0], binding_env=binding_env, facts=facts
            )
            return (false_f, true_f)
        if expr.operator == "and":
            return _analyze_conjunction(expr.args, binding_env=binding_env, facts=facts)
        if expr.operator == "or":
            return _analyze_disjunction(expr.args, binding_env=binding_env, facts=facts)
        if expr.operator in {"=", "!="}:
            return _analyze_equality(expr, binding_env=binding_env, facts=facts)
    return (dict(facts), dict(facts))


def _analyze_conjunction(args, *, binding_env, facts):
    """``and``: analyze each later operand under the prior true environment."""
    true_env = dict(facts)
    false_envs: list = []
    for arg in args:
        if true_env is UNREACHABLE:
            break
        true_f, false_f = analyze_condition(arg, binding_env=binding_env, facts=true_env)
        false_envs.append(false_f)
        true_env = true_f
    return (true_env, _join_envs(false_envs))


def _analyze_disjunction(args, *, binding_env, facts):
    """``or``: analyze each later operand under the prior false environment."""
    false_env = dict(facts)
    true_envs: list = []
    for arg in args:
        if false_env is UNREACHABLE:
            break
        true_f, false_f = analyze_condition(arg, binding_env=binding_env, facts=false_env)
        true_envs.append(true_f)
        false_env = false_f
    return (_join_envs(true_envs), false_env)


def _join_envs(envs):
    """Conservatively join reachable fact maps; unreachable paths drop out."""
    merged = None
    reachable = False
    for env in envs:
        if env is UNREACHABLE:
            continue
        reachable = True
        merged = env if merged is None else join_fact_maps(merged, env)
    return merged if reachable else UNREACHABLE


def _analyze_equality(expr, *, binding_env, facts):
    left, right = expr.args
    if isinstance(left, UnionVariantTagExpr) and _is_variant_access(right):
        tag, discriminant = left, right
    elif isinstance(right, UnionVariantTagExpr) and _is_variant_access(left):
        tag, discriminant = right, left
    else:
        # Discriminant-to-discriminant equality proves no variant.
        return (dict(facts), dict(facts))

    identity = binding_env.get(discriminant.base.name)
    if identity is None:
        return (dict(facts), dict(facts))

    union_name = tag.union_name
    variant = tag.variant_name
    full_variants = frozenset(tag.variant_names)
    current = facts.get(identity)
    if expr.operator == "=":
        true_fact = intersect_variant(current, union_name=union_name, variant=variant)
        false_fact = exclude_variant(
            current, union_name=union_name, variant=variant, full_variants=full_variants
        )
    else:
        true_fact = exclude_variant(
            current, union_name=union_name, variant=variant, full_variants=full_variants
        )
        false_fact = intersect_variant(current, union_name=union_name, variant=variant)
    return (
        _reachable({**facts, identity: true_fact}),
        _reachable({**facts, identity: false_fact}),
    )


def _is_variant_access(expr) -> bool:
    return isinstance(expr, FieldAccessExpr) and expr.fields == ("variant",)


def _discriminant_base_name(expr) -> str | None:
    """Base name of the discriminant in a variant-tag comparison, if any."""
    left, right = expr.args
    if isinstance(left, UnionVariantTagExpr) and _is_variant_access(right):
        return right.base.name
    if isinstance(right, UnionVariantTagExpr) and _is_variant_access(left):
        return left.base.name
    return None


def _reachable(facts: dict):
    """Mark a fact map unreachable when any binding's possible set is empty."""
    for possible in facts.values():
        if len(possible.variants) == 0:
            return UNREACHABLE
    return facts


def _fold_forced_terminal_tests(expr, *, binding_env, facts, shadowed=frozenset()):
    """Fold statically-decided discriminant tests inside a normalized terminal.

    An exhaustive no-``else`` terminal condition is provably true under
    ``facts``. Its pure discriminant comparisons (``(= x.variant TAG)`` /
    ``(!= x.variant TAG)``) whose result ``facts`` already decides are replaced
    with a literal so WCC never elaborates ``x.variant`` under a narrowed
    :class:`VariantCaseTypeRef`. Only the comparison and its reachable effect
    prefixes remain, preserving the normalized short-circuit structure.

    ``shadowed`` accumulates authored ``let*`` binding names entered while
    recursing. A discriminant whose base name is shadowed refers to a binding
    ``facts`` does not track, so its comparison is never folded.
    """
    from dataclasses import replace

    if isinstance(expr, PureOpExpr) and expr.operator in {"=", "!="}:
        base_name = _discriminant_base_name(expr)
        if base_name is not None and base_name in shadowed:
            return expr
        true_f, false_f = analyze_condition(expr, binding_env=binding_env, facts=facts)
        if false_f is UNREACHABLE:
            return LiteralExpr(
                value=True,
                literal_kind="bool",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        if true_f is UNREACHABLE:
            return LiteralExpr(
                value=False,
                literal_kind="bool",
                span=expr.span,
                form_path=expr.form_path,
                expansion_stack=expr.expansion_stack,
            )
        return expr
    if isinstance(expr, PureOpExpr):
        return replace(
            expr,
            args=tuple(
                _fold_forced_terminal_tests(
                    arg, binding_env=binding_env, facts=facts, shadowed=shadowed
                )
                for arg in expr.args
            ),
        )
    if isinstance(expr, IfExpr):
        return replace(
            expr,
            condition_expr=_fold_forced_terminal_tests(
                expr.condition_expr, binding_env=binding_env, facts=facts, shadowed=shadowed
            ),
            then_expr=_fold_forced_terminal_tests(
                expr.then_expr, binding_env=binding_env, facts=facts, shadowed=shadowed
            ),
            else_expr=_fold_forced_terminal_tests(
                expr.else_expr, binding_env=binding_env, facts=facts, shadowed=shadowed
            ),
        )
    if isinstance(expr, LetStarExpr):
        retained_input = (
            _fold_forced_terminal_tests(
                expr.condition_normalization_input,
                binding_env=binding_env,
                facts=facts,
                shadowed=shadowed,
            )
            if expr.condition_normalization_input is not None
            else None
        )
        bindings = []
        for name, binding_expr in expr.bindings:
            bindings.append(
                (
                    name,
                    _fold_forced_terminal_tests(
                        binding_expr, binding_env=binding_env, facts=facts, shadowed=shadowed
                    ),
                )
            )
            shadowed = shadowed | {name}
        return replace(
            expr,
            bindings=tuple(bindings),
            body=_fold_forced_terminal_tests(
                expr.body, binding_env=binding_env, facts=facts, shadowed=shadowed
            ),
            condition_normalization_input=retained_input,
        )
    return expr
