"""Compile-time procedure-reference helpers for Workflow Lisp."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from typing import TYPE_CHECKING

from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .expression_traversal import stamp_capture_origin
from .expressions import (
    BindProcExpr,
    EnumMemberExpr,
    ListExpr,
    LiteralExpr,
    NameExpr,
    ProcRefLiteralExpr,
    PureOpExpr,
    RecordExpr,
    UnionVariantExpr,
    WorkflowRefLiteralExpr,
)
from .type_env import ProcRefTypeRef, TypeRef, render_type_ref, type_ref_name, type_refs_compatible

if TYPE_CHECKING:
    from .modules import ModuleImportScope
    from .procedures import ProcedureCatalog, ProcedureSignature


@dataclass(frozen=True)
class ProcRefAuthoritySource:
    """Where a resolved procedure reference came from."""

    kind: str
    procedure_name: str


@dataclass(frozen=True)
class ResolvedProcRef:
    """Concrete compile-time procedure target selected from a literal."""

    procedure_name: str
    signature_params: tuple[tuple[str, TypeRef], ...]
    return_type_ref: TypeRef
    authority_source: ProcRefAuthoritySource
    definition_span: object | None = None


@dataclass(frozen=True)
class BoundProcArg:
    """One keyword argument captured by `bind-proc`."""

    name: str
    value_expr: object
    type_ref: TypeRef
    source_identity: str
    keyword_span: object
    keyword_form_path: tuple[str, ...]
    keyword_expansion_stack: tuple[object, ...] = ()
    source_binding_identity: object | None = field(
        default=None,
        repr=False,
        compare=False,
        hash=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )


@dataclass(frozen=True)
class ResolvedProcRefValue:
    """One compile-time ProcRef value after following forwarding/bind-proc."""

    procedure_name: str
    signature_params: tuple[tuple[str, TypeRef], ...]
    return_type_ref: TypeRef
    authority_source: ProcRefAuthoritySource
    bound_args: tuple[BoundProcArg, ...] = ()
    definition_span: object | None = None

    @property
    def residual_params(self) -> tuple[tuple[str, TypeRef], ...]:
        bound_names = {binding.name for binding in self.bound_args}
        return tuple(
            (name, type_ref)
            for name, type_ref in self.signature_params
            if name not in bound_names
        )

    @property
    def residual_type_ref(self) -> ProcRefTypeRef:
        return proc_ref_type_from_parts(self.residual_params, self.return_type_ref)

    @property
    def call_target_name(self) -> str:
        if not self.bound_args:
            return self.procedure_name
        return proc_ref_specialization_name(
            self.procedure_name,
            self.bound_args,
            signature_params=self.signature_params,
            residual_type_ref=self.residual_type_ref,
        )


@dataclass(frozen=True)
class ProcRefRequirement:
    """Required signature shape for one compile-time proc-ref position."""

    role_name: str
    required_param_types: tuple[TypeRef, ...]
    required_return_type: TypeRef


@dataclass(frozen=True)
class ProcRefResolutionContext:
    """Local/import visibility metadata for ProcRef diagnostics."""

    import_scope: "ModuleImportScope | None" = None
    local_raw_names: frozenset[str] = frozenset()
    visible_procedure_names_by_module: Mapping[str, frozenset[str]] = field(default_factory=dict)


def proc_ref_type_from_signature(signature: "ProcedureSignature") -> ProcRefTypeRef:
    return proc_ref_type_from_parts(signature.params, signature.return_type_ref)


def proc_ref_type_from_parts(
    params: tuple[tuple[str, TypeRef], ...],
    return_type_ref: TypeRef,
) -> ProcRefTypeRef:
    return ProcRefTypeRef(
        name=_proc_ref_type_name(params, return_type_ref),
        param_type_refs=tuple(type_ref for _, type_ref in params),
        return_type_ref=return_type_ref,
    )


def proc_ref_target_name(expr: ProcRefLiteralExpr | NameExpr) -> str:
    if isinstance(expr, ProcRefLiteralExpr):
        return expr.target_name
    return expr.name


def proc_ref_specialization_name(
    procedure_name: str,
    bound_args: tuple[BoundProcArg, ...],
    *,
    signature_params: tuple[tuple[str, TypeRef], ...],
    residual_type_ref: ProcRefTypeRef,
) -> str:
    binding_by_name = {binding.name: binding for binding in bound_args}
    digest = hashlib.sha1(
        "|".join(
            [
                procedure_name,
                residual_type_ref.name,
                *(
                    f"{binding.name}:{type_ref_name(binding.type_ref)}:{binding.source_identity}"
                    for param_name, _ in signature_params
                    if (binding := binding_by_name.get(param_name)) is not None
                ),
            ]
        ).encode("utf-8")
    ).hexdigest()[:12]
    normalized_base = procedure_name.replace("/", ".").replace("::", ".").replace("-", "_")
    return f"%proc-ref.{normalized_base}.{digest}"


def validate_proc_ref_signature(
    expected: ProcRefTypeRef,
    actual_signature: "ProcedureSignature",
    *,
    span,
    form_path,
    expansion_stack=(),
) -> None:
    mismatch = _proc_ref_signature_mismatch(
        expected,
        actual_signature.params,
        actual_signature.return_type_ref,
    )
    if mismatch is not None:
        raise LispFrontendCompileError(
            (
                LispFrontendDiagnostic(
                    code="proc_ref_signature_invalid",
                    message=_proc_ref_signature_invalid_message(
                        actual_signature.name,
                        expected,
                        actual_signature.params,
                        actual_signature.return_type_ref,
                        mismatch,
                    ),
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                    notes=(_proc_ref_target_note(actual_signature.span),),
                ),
            )
        )


def validate_proc_ref_value(
    value: ResolvedProcRefValue,
    *,
    expected_type: ProcRefTypeRef | None,
    span,
    form_path,
    expansion_stack=(),
) -> None:
    if expected_type is None:
        return
    mismatch = _proc_ref_signature_mismatch(
        expected_type,
        value.residual_params,
        value.return_type_ref,
    )
    if mismatch is not None:
        raise LispFrontendCompileError(
            (
                LispFrontendDiagnostic(
                    code="proc_ref_signature_invalid",
                    message=_proc_ref_signature_invalid_message(
                        value.procedure_name,
                        expected_type,
                        value.residual_params,
                        value.return_type_ref,
                        mismatch,
                    ),
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                    notes=(
                        ()
                        if value.definition_span is None
                        else (_proc_ref_target_note(value.definition_span),)
                    ),
                ),
            )
        )


def _proc_ref_signature_mismatch(
    expected: ProcRefTypeRef,
    actual_params: tuple[tuple[str, TypeRef], ...],
    actual_return_type_ref: TypeRef,
) -> str | None:
    if len(actual_params) != len(expected.param_type_refs):
        return (
            "arity "
            f"(expected {len(expected.param_type_refs)} parameters, got {len(actual_params)})"
        )
    for index, (expected_param, actual_param) in enumerate(
        zip(expected.param_type_refs, actual_params, strict=True),
        start=1,
    ):
        actual_name, actual_type_ref = actual_param
        if not type_refs_compatible(expected_param, actual_type_ref):
            name_detail = f" `{actual_name}`" if actual_name else ""
            return (
                f"parameter {index}{name_detail} "
                f"(expected {render_type_ref(expected_param)}, got {render_type_ref(actual_type_ref)})"
            )
    if not type_refs_compatible(expected.return_type_ref, actual_return_type_ref):
        return (
            "return "
            f"(expected {render_type_ref(expected.return_type_ref)}, "
            f"got {render_type_ref(actual_return_type_ref)})"
        )
    return None


def _proc_ref_signature_invalid_message(
    procedure_name: str,
    expected: ProcRefTypeRef,
    actual_params: tuple[tuple[str, TypeRef], ...],
    actual_return_type_ref: TypeRef,
    mismatch: str,
) -> str:
    actual = proc_ref_type_from_parts(actual_params, actual_return_type_ref)
    return (
        f"procedure ref `{procedure_name}` does not match `{expected.name}`: "
        f"expected `{render_type_ref(expected)}`, got `{render_type_ref(actual)}`; "
        f"first mismatch at {mismatch}"
    )


def _proc_ref_target_note(span) -> str:
    start = span.start
    return f"procedure ref target declared at {start.path}:{start.line}:{start.column}"


def resolve_proc_ref_name(
    target_name: str,
    *,
    procedure_catalog: "ProcedureCatalog",
    span,
    form_path,
    authored_name: str | None = None,
    expansion_stack=(),
    expected_type: ProcRefTypeRef | None = None,
    resolution_context: ProcRefResolutionContext | None = None,
) -> ResolvedProcRef:
    if (authored_name or target_name).startswith("%let-proc."):
        raise LispFrontendCompileError(
            (
                LispFrontendDiagnostic(
                    code="let_proc_generated_name_private",
                    message="authored references to generated `let-proc` names are not allowed",
                    span=span,
                    form_path=form_path,
                    expansion_stack=expansion_stack,
                ),
            )
        )
    signature = procedure_catalog.signatures_by_name.get(target_name)
    if signature is None:
        _raise_unknown_or_private(
            authored_name=authored_name or target_name,
            resolution_context=resolution_context,
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    if expected_type is not None:
        validate_proc_ref_signature(
            expected_type,
            signature,
            span=span,
            form_path=form_path,
            expansion_stack=expansion_stack,
        )
    return ResolvedProcRef(
        procedure_name=signature.name,
        signature_params=signature.params,
        return_type_ref=signature.return_type_ref,
        authority_source=ProcRefAuthoritySource(kind="linked_procedure", procedure_name=signature.name),
        definition_span=signature.span,
    )


def resolve_proc_ref_expr(
    expr: ProcRefLiteralExpr | NameExpr,
    *,
    procedure_catalog: "ProcedureCatalog",
    span,
    form_path,
    expected_type: ProcRefTypeRef | None = None,
    resolution_context: ProcRefResolutionContext | None = None,
) -> ResolvedProcRef:
    authored_name = expr.authored_name if isinstance(expr, ProcRefLiteralExpr) else expr.name
    expansion_stack = getattr(expr, "expansion_stack", ())
    return resolve_proc_ref_name(
        proc_ref_target_name(expr),
        procedure_catalog=procedure_catalog,
        span=span,
        form_path=form_path,
        authored_name=authored_name,
        expansion_stack=expansion_stack,
        expected_type=expected_type,
        resolution_context=resolution_context,
    )


def resolve_proc_ref_value(
    expr: object,
    *,
    procedure_catalog: "ProcedureCatalog",
    proc_ref_env: Mapping[str, ResolvedProcRefValue] | None = None,
    resolution_context: ProcRefResolutionContext | None = None,
    expected_type: ProcRefTypeRef | None = None,
) -> ResolvedProcRefValue | None:
    env = proc_ref_env or {}
    if isinstance(expr, ResolvedProcRefValue):
        value = expr
    elif isinstance(expr, NameExpr):
        value = env.get(expr.name)
        if value is None:
            return None
    elif isinstance(expr, ProcRefLiteralExpr):
        resolved = resolve_proc_ref_expr(
            expr,
            procedure_catalog=procedure_catalog,
            span=expr.span,
            form_path=expr.form_path,
            resolution_context=resolution_context,
        )
        value = ResolvedProcRefValue(
            procedure_name=resolved.procedure_name,
            signature_params=resolved.signature_params,
            return_type_ref=resolved.return_type_ref,
            authority_source=resolved.authority_source,
            definition_span=resolved.definition_span,
        )
    elif isinstance(expr, BindProcExpr):
        base_value = resolve_proc_ref_value(
            expr.base_expr,
            procedure_catalog=procedure_catalog,
            proc_ref_env=env,
            resolution_context=resolution_context,
        )
        if base_value is None:
            return None
        param_types = dict(base_value.signature_params)
        bound_args_by_name = {binding.name: binding for binding in base_value.bound_args}
        for binding in expr.bindings:
            type_ref = param_types.get(binding.name)
            if type_ref is None:
                raise LispFrontendCompileError(
                    (
                        LispFrontendDiagnostic(
                            code="proc_ref_binding_unknown",
                            message=f"unknown `bind-proc` keyword `:{binding.name}`",
                            span=binding.keyword_span,
                            form_path=binding.keyword_form_path,
                            expansion_stack=binding.keyword_expansion_stack,
                        ),
                    )
                )
            from .typecheck_agents import require_no_agent
            require_no_agent(type_ref, where=f"`bind-proc` argument `:{binding.name}`", span=binding.keyword_span,
                             form_path=binding.keyword_form_path, code="let_proc_capture_agent_forbidden")
            if binding.name in bound_args_by_name:
                raise LispFrontendCompileError(
                    (
                        LispFrontendDiagnostic(
                            code="proc_ref_binding_duplicate",
                            message=f"duplicate `bind-proc` keyword `:{binding.name}`",
                            span=binding.keyword_span,
                            form_path=binding.keyword_form_path,
                            expansion_stack=binding.keyword_expansion_stack,
                        ),
                    )
                )
            resolved_proc_ref_binding = None
            if isinstance(type_ref, ProcRefTypeRef):
                resolved_proc_ref_binding = resolve_proc_ref_value(
                    binding.value_expr,
                    procedure_catalog=procedure_catalog,
                    proc_ref_env=env,
                    resolution_context=resolution_context,
                    expected_type=type_ref,
                )
            bound_args_by_name[binding.name] = BoundProcArg(
                name=binding.name,
                value_expr=binding.value_expr,
                type_ref=type_ref,
                source_identity=(
                    _proc_ref_value_identity(resolved_proc_ref_binding)
                    if resolved_proc_ref_binding is not None
                    else _frozen_bound_value_key(binding)
                ),
                keyword_span=binding.keyword_span,
                keyword_form_path=binding.keyword_form_path,
                keyword_expansion_stack=binding.keyword_expansion_stack,
                source_binding_identity=getattr(binding, "source_binding_identity", None),
            )
        ordered_bound_args = tuple(
            bound_args_by_name[param_name]
            for param_name, _ in base_value.signature_params
            if param_name in bound_args_by_name
        )
        value = ResolvedProcRefValue(
            procedure_name=base_value.procedure_name,
            signature_params=base_value.signature_params,
            return_type_ref=base_value.return_type_ref,
            authority_source=base_value.authority_source,
            bound_args=ordered_bound_args,
            definition_span=base_value.definition_span,
        )
    else:
        return None
    validate_proc_ref_value(
        value,
        expected_type=expected_type,
        span=getattr(expr, "span", None),
        form_path=getattr(expr, "form_path", ()),
        expansion_stack=getattr(expr, "expansion_stack", ()),
    )
    return value


def _proc_ref_value_identity(value: ResolvedProcRefValue) -> str:
    return f"proc-ref:{value.call_target_name}"


def bound_value_key(expr: object, binder: object | None) -> str:
    """The key a runtime value bound by `bind-proc` (or captured by a `let-proc` local) gives the specialization it
    names: the binder it reads (`source_binding_identity`) where it has one, else the spelling of the value. The
    binder survives the renaming of an expanded procedure's parameters; the spelling does not."""
    if binder is None:
        return _source_identity(expr)
    return f"binder:{'/'.join(binder.path)}:{binder.kind}:{binder.name}:{binder.ordinal}"


def _frozen_bound_value_key(binding: object) -> str:
    """The key `with_bound_value_keys` froze on `binding`, else the key of its value as it stands."""
    return getattr(binding, "source_key", None) or bound_value_key(
        binding.value_expr, getattr(binding, "source_binding_identity", None))


def with_bound_value_keys(expr: object) -> object:
    """`expr` with the key of each `bind-proc` binding in it (nested ones included) frozen as `source_key`.

    Called where a `bind-proc` is typechecked, so the frozen key is the one `bound_value_key` gives there. The
    expansion of a pure procedure re-spans and renames a computed value, which moves its spelling key; the frozen
    key keeps naming the specialization the typecheck made (`resolve_proc_ref_value` reads it)."""
    if not isinstance(expr, BindProcExpr):
        return expr
    bindings = tuple(
        replace(
            binding,
            value_expr=with_bound_value_keys(binding.value_expr),
            source_key=bound_value_key(binding.value_expr, binding.source_binding_identity),
        )
        for binding in expr.bindings
    )
    return replace(expr, base_expr=with_bound_value_keys(expr.base_expr), bindings=bindings)


def with_bound_value_origins(expr: object, *, binding_env: Mapping[str, object],
                             value_env: Mapping[str, object]) -> object:
    """A `bind-proc` written as an argument, whose values are not typed: a bound value that is a bare name records
    the parameter binder it reads (`capture_origin`), a root binder or a `let-proc` local's owned `param` binder, so
    the pure-procedure expansion can read it through its map of renamed parameters, and elsewhere by name, as before
    (`functions._read_argument_name`). Not stamped: a computed value (a stamped name there could not be told from a
    typed capture); a `bind-proc` nested in a bound value (its name would be read by spelling inside the consumer,
    where a binder of that name may be the consumer's own); other binders (a stamped `list/map` binder, for one,
    makes the expansion reify the value as a capture)."""
    if not isinstance(expr, BindProcExpr):
        return expr
    parameters = {name: identity for name, identity in binding_env.items()
                  if identity.kind == "root" or (identity.kind == "param" and identity.owner is not None)}
    return replace(expr, bindings=tuple(
        replace(binding, value_expr=stamp_capture_origin(binding.value_expr, binding_env=parameters,
                                                         value_env=value_env))
        if isinstance(binding.value_expr, NameExpr) else binding
        for binding in expr.bindings))


def _source_identity(expr: object) -> str:
    literal_kind = getattr(expr, "literal_kind", None)
    literal_value = getattr(expr, "value", None)
    if literal_kind is not None:
        return f"literal:{literal_kind}:{literal_value!r}"
    base = getattr(expr, "base", None)
    fields = getattr(expr, "fields", None)
    if isinstance(base, NameExpr) and isinstance(fields, tuple):
        return f"field:{base.name}:{'.'.join(fields)}"
    if isinstance(expr, NameExpr):
        return f"name:{expr.name}"
    span = getattr(expr, "span", None)
    if span is None:
        return repr(expr)
    start = span.start
    position = f"{start.path}:{start.line}:{start.column}"
    # The content only splits what the position joins (two expansions of one template): a binding never shares an
    # identity that the position alone would not give it.
    content = _stable_content(expr)
    if content is None:
        return position
    return f"{position}:content:" + hashlib.sha1(json.dumps(content).encode("utf-8")).hexdigest()[:16]


# Expression kinds that no later pass rewrites in a bound value (conditional normalization hoists `if`, `let*`,
# `match`, loops, `and`/`or`/`not` and effects into generated bindings; inlining rewrites calls). None of them binds
# a name, so a value made only of them reads no local.
_STABLE_KINDS = (LiteralExpr, PureOpExpr, WorkflowRefLiteralExpr, EnumMemberExpr, RecordExpr, UnionVariantExpr, ListExpr)
_SHORT_CIRCUIT = frozenset({"and", "or", "not"})
_IGNORED_FIELDS = frozenset({
    "span", "form_path", "expansion_stack", "resolved_type", "element_type_ref",
})


def _stable_content(item: object) -> object | None:
    """The value without source coordinates and types, or None when a node is not of a stable kind."""
    if item is None or type(item) in (str, int, float, bool):
        return [type(item).__name__, item]
    if isinstance(item, tuple):
        parts = [_stable_content(child) for child in item]
        return None if None in parts else ["tuple", parts]
    if not isinstance(item, _STABLE_KINDS) or getattr(item, "operator", None) in _SHORT_CIRCUIT:
        return None
    parts = [
        [entry.name, _stable_content(getattr(item, entry.name))]
        for entry in fields(item)
        if entry.name not in _IGNORED_FIELDS and not entry.metadata.get("semantic_identity_omit")
    ]
    return None if any(part is None for _, part in parts) else [type(item).__name__, parts]


def _raise_unknown_or_private(
    *,
    authored_name: str,
    resolution_context: ProcRefResolutionContext | None,
    span,
    form_path,
    expansion_stack,
) -> None:
    if resolution_context is not None:
        qualified_target = _qualified_import_target(
            authored_name,
            import_scope=resolution_context.import_scope,
        )
        if qualified_target is not None:
            module_name, member_name = qualified_target
            visible_names = resolution_context.visible_procedure_names_by_module.get(
                module_name,
                frozenset(),
            )
            if member_name in visible_names:
                raise LispFrontendCompileError(
                    (
                        LispFrontendDiagnostic(
                            code="proc_ref_private_import_invalid",
                            message=(
                                f"procedure ref `{authored_name}` names a private imported procedure"
                            ),
                            span=span,
                            form_path=form_path,
                            expansion_stack=expansion_stack,
                        ),
                    )
                )
    raise LispFrontendCompileError(
        (
            LispFrontendDiagnostic(
                code="proc_ref_unknown",
                message=f"unknown procedure ref `{authored_name}`",
                span=span,
                form_path=form_path,
                expansion_stack=expansion_stack,
            ),
        )
    )


def _qualified_import_target(
    authored_name: str,
    *,
    import_scope: "ModuleImportScope | None",
) -> tuple[str, str] | None:
    if import_scope is None:
        return None
    if authored_name.count(".") == 1:
        alias_name, _, member_name = authored_name.partition(".")
        module_name = import_scope.alias_to_module.get(alias_name)
        if module_name is not None:
            return module_name, member_name
    if "/" in authored_name:
        module_name, _, member_name = authored_name.rpartition("/")
        if module_name in import_scope.explicitly_imported_modules:
            return module_name, member_name
    return None


def _proc_ref_type_name(params: tuple[tuple[str, TypeRef], ...], return_type_ref: TypeRef) -> str:
    if len(params) == 1:
        return f"ProcRef[{type_ref_name(params[0][1])} -> {return_type_ref.name}]"
    if params:
        params_label = " ".join(type_ref_name(type_ref) for _, type_ref in params)
        return f"ProcRef[({params_label}) -> {return_type_ref.name}]"
    return f"ProcRef[() -> {return_type_ref.name}]"
