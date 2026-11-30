"""Pure closed-matrix navigation views over one successful Stage-3 result."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from orchestrator.workflow_lisp.authored_symbols import (
    project_authored_symbols,
)
from orchestrator.workflow_lisp.compiler import LinkedStage3CompileResult
from orchestrator.workflow_lisp.effects import render_effect_set
from orchestrator.workflow_lisp.expression_traversal import map_expr, walk_expr
from orchestrator.workflow_lisp.expressions import (
    NameExpr,
    ProcedureCallExpr,
    ProcRefLiteralExpr,
    ProviderResultExpr,
    RequestInputExpr,
)
from orchestrator.workflow_lisp.modules import build_import_scope
from orchestrator.workflow_lisp.procedures import (
    ProcedureDef,
    ProcedureSignature,
    TypedProcedureDef,
    procedure_effect_inspection,
)
from orchestrator.workflow_lisp.prompts import (
    PromptApplicationExpr,
    PromptCatalog,
)
from orchestrator.workflow_lisp.spans import SourceSpan
from orchestrator.workflow_lisp.syntax import (
    SyntaxIdentifier,
    SyntaxList,
    WorkflowLispSyntaxModule,
    ensure_syntax_datum,
)
from orchestrator.workflow_lisp.type_env import PromptTypeRef, TypeRef, render_type_ref
from orchestrator.workflow_lisp.workflows import (
    AuthoredDirectCall,
    PromptExtern,
    WorkflowSignature,
)

from .coordinates import CoordinateTranslationError, source_span_to_lsp_range


@dataclass(frozen=True, slots=True)
class DefinitionLink:
    """One exact authored reference and its compiler-owned target."""

    reference_kind: str
    reference_span: SourceSpan
    canonical_target: str
    target_kind: str
    definition_span: SourceSpan

    def __post_init__(self) -> None:
        if self.reference_kind not in _REFERENCE_KINDS:
            raise ValueError(
                f"unsupported definition reference kind: {self.reference_kind}"
            )
        if self.target_kind not in _TARGET_KINDS:
            raise ValueError(
                f"unsupported definition target kind: {self.target_kind}"
            )


@dataclass(frozen=True, slots=True)
class NavigationSymbol:
    """One compiler-proven direct authored definition."""

    name: str
    kind: str
    definition_span: SourceSpan
    selection_span: SourceSpan
    source_ordinal: int


@dataclass(frozen=True, slots=True)
class NavigationCompletion:
    """One compiler-visible callable or registered form head."""

    label: str
    kind: str
    canonical_target: str
    detail: str


@dataclass(frozen=True, slots=True)
class PromptToken:
    """One authored prompt name or `Prompt[T]` parameter name, for semantic tokens.

    `kind` is `prompt` (a `defprompt` name, an application head or an extern
    prompt name) or `prompt-parameter`; `definition` marks the declaring name.
    """

    span: SourceSpan
    kind: str
    definition: bool


@dataclass(frozen=True, slots=True)
class NavigationIndex:
    """Immutable compiler-derived navigation views for one build result."""

    definition_links: tuple[DefinitionLink, ...]
    symbols_by_path: tuple[tuple[Path, tuple[NavigationSymbol, ...]], ...]
    completions_by_path: tuple[
        tuple[Path, tuple[NavigationCompletion, ...]],
        ...,
    ]
    prompt_tokens_by_path: tuple[tuple[Path, tuple[PromptToken, ...]], ...] = ()


def project_form_completion_rows(
    heads: tuple[str, ...],
) -> tuple[NavigationCompletion, ...]:
    """Validate and project one exact process-frozen form-head catalog."""

    if type(heads) is not tuple:
        raise TypeError("form completion heads must be a tuple")
    if any(type(head) is not str for head in heads):
        raise TypeError("form completion heads must contain only strings")
    if any(not head for head in heads):
        raise ValueError("form completion heads must be non-empty")
    if len(set(heads)) != len(heads):
        raise ValueError("form completion heads must be unique")
    if tuple(sorted(heads)) != heads:
        raise ValueError("form completion heads must be lexicographically sorted")
    return tuple(
        NavigationCompletion(
            label=head,
            kind="form",
            canonical_target=head,
            detail="form",
        )
        for head in heads
    )


def build_navigation_index(
    compile_result: LinkedStage3CompileResult,
    *,
    frozen_form_completions: tuple[NavigationCompletion, ...],
) -> NavigationIndex:
    """Derive the complete v1 navigation index without reading source text."""

    if not isinstance(compile_result, LinkedStage3CompileResult):
        raise TypeError("navigation requires a LinkedStage3CompileResult")
    _validate_frozen_form_completions(frozen_form_completions)

    definition_spans = _definition_spans(compile_result)
    procedure_definitions = _procedure_definitions(compile_result)
    typed_procedures = {procedure.definition.name: procedure
        for compiled in compile_result.compiled_results_by_name.values()
        for procedure in compiled.typed_procedures}
    definition_links: dict[
        tuple[str, str, int, int],
        DefinitionLink,
    ] = {}
    reference_kinds_by_span: dict[
        tuple[str, int, int],
        str,
    ] = {}
    symbols_by_path: dict[Path, list[NavigationSymbol]] = {}
    completions_by_path: dict[Path, tuple[NavigationCompletion, ...]] = {}

    for module_name in compile_result.graph.topological_order:
        compiled = compile_result.compiled_results_by_name.get(module_name)
        if compiled is None:
            continue
        module_path = _module_path(
            compile_result,
            module_name=module_name,
            fallback_span=compiled.module.span,
        )
        symbols = symbols_by_path.setdefault(module_path, [])
        resolved_source = compile_result.graph.modules_by_name[module_name]
        projected_symbols = tuple(
            NavigationSymbol(
                name=row.name,
                kind=row.kind,
                definition_span=row.definition_span,
                selection_span=row.selection_span,
                source_ordinal=row.source_ordinal,
            )
            for row in project_authored_symbols(
                resolved_source,
                compiled,
            )
        )
        symbols.extend(projected_symbols)
        syntax_lists = _original_syntax_lists(
            resolved_source.syntax_module
        )
        prompt_catalog = compiled.prompt_catalog

        for typed_procedure in compiled.typed_procedures:
            definition = typed_procedure.definition
            if (
                typed_procedure.specialization is not None
                or definition.generated_local_procedure is not None
                or definition.expansion_stack
            ):
                continue
            for link in _reference_links_for_authored_owner(
                typed_procedure.typed_body.expr,
                direct_calls=tuple(
                    call for call in compiled.authored_direct_calls
                    if (call.owner_kind, call.owner_name)
                    == ("procedure", definition.name)
                ),
                definition_spans=definition_spans,
                syntax_lists=syntax_lists,
                prompt_catalog=prompt_catalog,
                procedure_definitions=procedure_definitions,
            ):
                _insert_unique_reference_link(
                    definition_links,
                    reference_kinds_by_span,
                    link,
                )
        for typed_workflow in compiled.typed_workflows:
            definition = typed_workflow.definition
            if typed_workflow.specialization is not None or definition.expansion_stack:
                continue
            for link in _reference_links_for_authored_owner(
                typed_workflow.typed_body.expr,
                direct_calls=tuple(
                    call for call in compiled.authored_direct_calls
                    if (call.owner_kind, call.owner_name)
                    == ("workflow", definition.name)
                ),
                definition_spans=definition_spans,
                syntax_lists=syntax_lists,
                prompt_catalog=prompt_catalog,
                procedure_definitions=procedure_definitions,
            ):
                _insert_unique_reference_link(
                    definition_links,
                    reference_kinds_by_span,
                    link,
                )

        completion_rows: list[NavigationCompletion] = []
        for symbol in projected_symbols:
            if symbol.kind == "procedure":
                signature = compiled.procedure_catalog.signatures_by_name.get(
                    symbol.name
                )
                if signature is None:
                    raise ValueError(
                        "authored procedure completion is missing its "
                        f"compiler signature: {symbol.name}"
                    )
                completion_rows.append(
                    _procedure_completion(
                        label=symbol.name,
                        canonical_target=signature.name,
                        signature=signature,
                        procedure=typed_procedures.get(signature.name), known_procedures=typed_procedures,
                    )
                )
            elif symbol.kind == "workflow":
                signature = compiled.workflow_catalog.signatures_by_name.get(
                    symbol.name
                )
                if signature is None:
                    raise ValueError(
                        "authored workflow completion is missing its "
                        f"compiler signature: {symbol.name}"
                    )
                completion_rows.append(
                    _workflow_completion(
                        label=symbol.name,
                        canonical_target=signature.name,
                        signature=signature,
                    )
                )

        if compiled.module.module_name is not None:
            import_scope = build_import_scope(
                compiled.module,
                export_surfaces_by_name=(
                    compile_result.graph.export_surfaces_by_name
                ),
            )
            for label, binding in import_scope.procedure_bindings.items():
                signature = (
                    compiled.procedure_catalog.signatures_by_name.get(
                        binding.canonical_name
                    )
                )
                if signature is None:
                    raise ValueError(
                        "imported procedure completion is missing its "
                        f"compiler signature: {binding.canonical_name}"
                    )
                completion_rows.append(
                    _procedure_completion(
                        label=label,
                        canonical_target=binding.canonical_name,
                        signature=signature,
                        procedure=typed_procedures.get(signature.name), known_procedures=typed_procedures,
                    )
                )
            for label, binding in import_scope.workflow_bindings.items():
                signature = (
                    compiled.workflow_catalog.signatures_by_name.get(
                        binding.canonical_name
                    )
                )
                if signature is None:
                    raise ValueError(
                        "imported workflow completion is missing its "
                        f"compiler signature: {binding.canonical_name}"
                    )
                completion_rows.append(
                    _workflow_completion(
                        label=label,
                        canonical_target=binding.canonical_name,
                        signature=signature,
                    )
                )
        completion_rows.extend(
            completion
            for completion in frozen_form_completions
            if not completion.label.startswith("__")
        )
        completions_by_path[module_path] = tuple(
            sorted(
                completion_rows,
                key=lambda item: (
                    item.label,
                    _COMPLETION_KIND_RANK[item.kind],
                    item.canonical_target,
                ),
            )
        )

    normalized_symbols = tuple(
        (
            path,
            tuple(
                sorted(
                    symbols,
                    key=lambda symbol: (
                        symbol.definition_span.start.offset,
                        symbol.source_ordinal,
                    ),
                )
            ),
        )
        for path, symbols in sorted(
            symbols_by_path.items(),
            key=lambda item: item[0].as_posix(),
        )
    )
    normalized_completions = tuple(
        sorted(
            completions_by_path.items(),
            key=lambda item: item[0].as_posix(),
        )
    )
    return NavigationIndex(
        definition_links=tuple(
            sorted(
                definition_links.values(),
                key=lambda link: (
                    Path(link.reference_span.start.path)
                    .resolve(strict=False)
                    .as_posix(),
                    link.reference_span.start.offset,
                    link.reference_span.end.offset,
                    link.reference_kind,
                    link.target_kind,
                    link.canonical_target,
                ),
            )
        ),
        symbols_by_path=normalized_symbols,
        completions_by_path=normalized_completions,
        prompt_tokens_by_path=_prompt_tokens_by_path(compile_result),
    )


def prompt_tokens_for_document(
    index: NavigationIndex,
    *,
    source_path: str | Path,
) -> tuple[PromptToken, ...]:
    """Return the prompt tokens of one source path in source order."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.prompt_tokens_by_path).get(path, ())


def _prompt_tokens_by_path(
    compile_result: LinkedStage3CompileResult,
) -> tuple[tuple[Path, tuple[PromptToken, ...]], ...]:
    """Join retained prompt facts to original syntax by exact span.

    A fact without an exact original-syntax match is skipped, never raised:
    tokens are presentation and must not fail the navigation index.
    """

    syntax = _original_syntax_by_span(compile_result)
    specializations = _prompt_specializations(compile_result)
    tokens: set[PromptToken] = set()
    for compiled in compile_result.compiled_results_by_name.values():
        tokens.update(_prompt_definition_tokens(compiled.prompt_catalog, syntax))
        externs = compiled.extern_environment.bindings_by_name
        for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
            for node in walk_expr(owner.typed_body.expr):
                if type(node) is ProcedureCallExpr:
                    tokens.update(_call_site_prompt_tokens(node, syntax, specializations))
                    continue
                token = _prompt_reference_token(node, syntax, externs)
                if token is not None:
                    tokens.add(token)
            if type(owner) is TypedProcedureDef:
                tokens.update(_prompt_parameter_tokens(owner, syntax))
    by_path: dict[Path, list[PromptToken]] = {}
    for token in tokens:
        path = Path(token.span.start.path).resolve(strict=False)
        by_path.setdefault(path, []).append(token)
    return tuple(
        (path, tuple(sorted(rows, key=lambda row: row.span.start.offset)))
        for path, rows in sorted(by_path.items(), key=lambda item: item[0].as_posix())
    )


def _prompt_specializations(compile_result: LinkedStage3CompileResult) -> dict[str, object]:
    """Each specialization made for a `Prompt[T]` or `Provider` argument, by its procedure name."""

    return {
        owner.definition.name: owner.specialization
        for compiled in compile_result.compiled_results_by_name.values()
        for owner in compiled.typed_procedures
        if getattr(owner.specialization, "prompt_bindings", None)
    }


def _original_syntax_by_span(
    compile_result: LinkedStage3CompileResult,
) -> dict[SourceSpan, object]:
    rows: dict[SourceSpan, object] = {}
    for source in compile_result.graph.modules_by_name.values():
        for syntax_list in _original_syntax_lists(source.syntax_module):
            rows[syntax_list.span] = syntax_list
            rows.update(
                (item.span, item)
                for item in syntax_list.items
                if type(item) is SyntaxIdentifier
            )
    return rows


def _identifier_at(form: object, position: int, name: str | None = None) -> SyntaxIdentifier | None:
    """Item `position` of an original list, if it is an identifier (named `name` when given)."""

    if type(form) is not SyntaxList or len(form.items) <= position:
        return None
    item = form.items[position]
    if type(item) is SyntaxIdentifier and name in (None, item.resolved_name):
        return item
    return None


def _named_identifier(syntax: Mapping[SourceSpan, object], span: SourceSpan, name: str) -> SyntaxIdentifier | None:
    item = syntax.get(span)
    return item if type(item) is SyntaxIdentifier and item.resolved_name == name else None


def _prompt_definition_tokens(catalog: object, syntax: Mapping[SourceSpan, object]) -> tuple[PromptToken, ...]:
    if not isinstance(catalog, PromptCatalog):
        return ()
    tokens = []
    for definition in catalog.definitions_by_name.values():
        declaration = definition.declaration
        form = syntax.get(declaration.span)
        name = _identifier_at(form, 1, declaration.name)
        if not declaration.expansion_stack and _identifier_at(form, 0, "defprompt") and name is not None:
            tokens.append(PromptToken(name.span, "prompt", True))
    return tuple(tokens)


def _prompt_reference_token(
    node: object,
    syntax: Mapping[SourceSpan, object],
    externs: Mapping[str, object],
) -> PromptToken | None:
    """The head of an application, or an extern prompt name, held by `node`."""

    if type(node) is ProviderResultExpr:
        operand = node.prompt
    elif type(node) is RequestInputExpr:
        operand = node.question
    else:
        operand = node
    if getattr(operand, "expansion_stack", ()):
        return None
    if type(operand) is PromptApplicationExpr:
        head = _identifier_at(syntax.get(operand.span), 0)
    elif type(operand) is NameExpr and operand is not node and isinstance(
        externs.get(operand.name), PromptExtern
    ):
        head = _named_identifier(syntax, operand.span, operand.name)
    else:
        return None
    return None if head is None else PromptToken(head.span, "prompt", False)


def _call_site_prompt_tokens(
    call: ProcedureCallExpr,
    syntax: Mapping[SourceSpan, object],
    specializations: Mapping[str, object],
) -> tuple[PromptToken, ...]:
    """The head of each prompt application written as an argument of a call of a prompt specialization.

    Calls with the same prompt share one specialization, which retains the application of one of them only,
    so each call's own head is taken from its original list. A role call omits the arguments its reference
    binds, so the generic's parameter positions do not index the call; instead, a prompt argument is the
    argument list that holds none of the call's value arguments, which precede its fill operands
    (`prompt_values.bind_compile_time_arguments`). Provider arguments are names, not lists. When the count
    of such lists is not the count of bound prompts, nothing is claimed.
    """

    specialization = specializations.get(call.callee_name)
    form = syntax.get(call.span)
    if specialization is None or call.expansion_stack or type(form) is not SyntaxList:
        return ()
    prompts = [bound for bound in specialization.prompt_bindings.values() if hasattr(bound, "prompt")]
    values = call.args[: len(call.args) - sum(len(bound.fills) for bound in prompts)]
    heads = _heads_of_lists_without(form, values)
    if len(heads) != len(prompts) or None in heads:
        return ()
    return tuple(PromptToken(head.span, "prompt", False) for head in heads)


def _heads_of_lists_without(form: SyntaxList, values: tuple) -> list[SyntaxIdentifier | None]:
    """The head of each argument list of `form` that holds none of `values`."""

    return [
        _identifier_at(item, 0)
        for item in form.items[1:]
        if type(item) is SyntaxList and not any(_holds(item.span, value.span) for value in values)
    ]


def _holds(outer: SourceSpan, inner: SourceSpan) -> bool:
    return (outer.start.path == inner.start.path and outer.start.offset <= inner.start.offset
            and inner.end.offset <= outer.end.offset)


def _prompt_parameter_tokens(
    procedure: TypedProcedureDef,
    syntax: Mapping[SourceSpan, object],
) -> tuple[PromptToken, ...]:
    """A `Prompt[T]` parameter of an authored generic body: its name and free uses."""

    definition = procedure.definition
    names = {name for name, type_ref in procedure.signature.params if isinstance(type_ref, PromptTypeRef)}
    if not names or procedure.specialization is not None or definition.expansion_stack \
            or definition.generated_local_procedure is not None:
        return ()
    found = [(_identifier_at(syntax.get(param.span), 0, param.name), True)
             for param in definition.params if param.name in names and not param.expansion_stack]

    def on_name(expr: NameExpr) -> NameExpr:
        if expr.name in names and not expr.expansion_stack:
            found.append((_named_identifier(syntax, expr.span, expr.name), False))
        return expr

    map_expr(procedure.typed_body.expr, on_name)
    return tuple(PromptToken(identifier.span, "prompt-parameter", is_definition)
                 for identifier, is_definition in found if identifier is not None)


def definition_at_lsp_position(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
) -> SourceSpan | None:
    """Return a target only for a cursor inside an exact reference span."""

    path = Path(source_path).resolve(strict=False)
    accepted_text = accepted_text_by_path.get(path)
    if not isinstance(accepted_text, str):
        return None
    for link in index.definition_links:
        reference_path = Path(
            link.reference_span.start.path
        ).resolve(strict=False)
        if reference_path != path:
            continue
        if lsp_position_in_source_span(
            link.reference_span,
            line=line,
            character=character,
            accepted_text=accepted_text,
        ):
            return link.definition_span
    return None


def symbols_for_document(
    index: NavigationIndex,
    *,
    source_path: str | Path,
) -> tuple[NavigationSymbol, ...]:
    """Return all compiler-proven authored symbols for one source path."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.symbols_by_path).get(path, ())


def completion_for_document(
    index: NavigationIndex,
    *,
    source_path: str | Path,
) -> tuple[NavigationCompletion, ...]:
    """Return the exact visibility-plus-registry completion set."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.completions_by_path).get(path, ())


def lsp_position_in_source_span(
    span: SourceSpan,
    *,
    line: int,
    character: int,
    accepted_text: str,
) -> bool:
    """Check one 0-based UTF-16 LSP position against a half-open raw span."""

    if type(line) is not int or type(character) is not int:
        return False
    if line < 0 or character < 0:
        return False
    try:
        lsp_range = source_span_to_lsp_range(span, accepted_text)
    except CoordinateTranslationError:
        return False
    position = (line, character)
    start = (
        lsp_range["start"]["line"],
        lsp_range["start"]["character"],
    )
    end = (
        lsp_range["end"]["line"],
        lsp_range["end"]["character"],
    )
    return start <= position < end


def _definition_spans(
    compile_result: LinkedStage3CompileResult,
) -> dict[tuple[str, str], SourceSpan]:
    spans: dict[tuple[str, str], SourceSpan] = {}
    for compiled in compile_result.compiled_results_by_name.values():
        procedure_definitions = (
            compiled.procedure_catalog.definitions_by_name
        )
        for name, definition in procedure_definitions.items():
            if definition.expansion_stack:
                continue
            _insert_unique_definition_target(
                spans,
                target_kind="procedure",
                canonical_target=name,
                definition_span=definition.span,
            )
        workflow_definitions = compiled.workflow_catalog.definitions_by_name
        for name, definition in workflow_definitions.items():
            if definition.expansion_stack:
                continue
            _insert_unique_definition_target(
                spans,
                target_kind="workflow",
                canonical_target=name,
                definition_span=definition.span,
            )
        prompt_catalog = compiled.prompt_catalog
        if isinstance(prompt_catalog, PromptCatalog):
            for definition in prompt_catalog.definitions_by_name.values():
                declaration = definition.declaration
                if declaration.expansion_stack:
                    continue
                _insert_unique_definition_target(
                    spans,
                    target_kind="prompt",
                    canonical_target=definition.qualified_name,
                    definition_span=declaration.span,
                )
    return spans


def _procedure_definitions(
    compile_result: LinkedStage3CompileResult,
) -> dict[str, ProcedureDef]:
    """Return the unique canonical definitions from compiler catalogs."""

    definitions: dict[str, ProcedureDef] = {}
    for compiled in compile_result.compiled_results_by_name.values():
        for name, definition in (
            compiled.procedure_catalog.definitions_by_name.items()
        ):
            if definition.name != name:
                raise ValueError(
                    "procedure catalog definition canonical identity mismatch"
                )
            existing = definitions.get(name)
            if existing is not None and existing != definition:
                raise ValueError(
                    "procedure catalog has conflicting canonical definitions: "
                    f"{name}"
                )
            definitions[name] = definition
    return definitions


def _insert_unique_definition_target(
    targets: dict[tuple[str, str], SourceSpan],
    *,
    target_kind: str,
    canonical_target: str,
    definition_span: SourceSpan,
) -> None:
    key = (target_kind, canonical_target)
    existing = targets.get(key)
    if existing is not None and existing != definition_span:
        raise ValueError(
            "definition target has conflicting authored spans: "
            f"{target_kind} {canonical_target}"
        )
    targets[key] = definition_span


def _insert_unique_reference_link(
    links_by_occurrence: dict[
        tuple[str, str, int, int],
        DefinitionLink,
    ],
    reference_kinds_by_span: dict[tuple[str, int, int], str],
    link: DefinitionLink,
) -> None:
    canonical_path = (
        Path(link.reference_span.start.path)
        .resolve(strict=False)
        .as_posix()
    )
    span_key = (
        canonical_path,
        link.reference_span.start.offset,
        link.reference_span.end.offset,
    )
    existing_kind = reference_kinds_by_span.get(span_key)
    if existing_kind is not None and existing_kind != link.reference_kind:
        raise ValueError(
            "definition reference span has conflicting reference kinds: "
            f"{existing_kind} and {link.reference_kind}"
        )
    occurrence_key = (link.reference_kind, *span_key)
    existing = links_by_occurrence.get(occurrence_key)
    if existing is not None and existing != link:
        raise ValueError(
            "definition reference occurrence has conflicting semantic facts"
        )
    reference_kinds_by_span[span_key] = link.reference_kind
    links_by_occurrence[occurrence_key] = link


def _validate_frozen_form_completions(
    rows: tuple[NavigationCompletion, ...],
) -> None:
    if type(rows) is not tuple:
        raise TypeError("frozen form completions must be a tuple")
    if any(type(row) is not NavigationCompletion for row in rows):
        raise TypeError(
            "frozen form completions must contain NavigationCompletion rows"
        )
    labels = tuple(row.label for row in rows)
    if any(type(label) is not str for label in labels):
        raise TypeError("frozen form completion labels must be strings")
    if any(not label for label in labels):
        raise ValueError("frozen form completion labels must be non-empty")
    if len(set(labels)) != len(labels):
        raise ValueError("frozen form completion labels must be unique")
    if tuple(sorted(labels)) != labels:
        raise ValueError(
            "frozen form completion labels must be lexicographically sorted"
        )
    if any(
        row.kind != "form"
        or row.canonical_target != row.label
        or row.detail != "form"
        for row in rows
    ):
        raise ValueError(
            "frozen form completions must contain exact projected form rows"
        )


def _original_syntax_lists(
    syntax_module: WorkflowLispSyntaxModule,
) -> tuple[SyntaxList, ...]:
    """Return original retained lists in deterministic source-tree order."""

    rows: list[SyntaxList] = []

    def visit(datum: object) -> None:
        if not isinstance(datum, SyntaxList):
            return
        rows.append(datum)
        for item in datum.items:
            visit(item)

    for form in syntax_module.forms:
        visit(
            ensure_syntax_datum(
                form.datum,
                module_path=form.module_path,
                form_path=form.form_path,
            )
        )
    return tuple(rows)


def _prompt_application_assertions(
    expr: object,
) -> tuple[PromptApplicationExpr, ...]:
    """Return only final direct prompt applications retained by Stage 3."""

    return tuple(
        node.prompt
        for node in walk_expr(expr)
        if type(node) is ProviderResultExpr
        and type(node.prompt) is PromptApplicationExpr
    )


def _reference_links_for_authored_owner(
    expr: object,
    *,
    direct_calls: tuple[AuthoredDirectCall, ...] = (),
    definition_spans: Mapping[tuple[str, str], SourceSpan],
    syntax_lists: tuple[SyntaxList, ...],
    prompt_catalog: object,
    procedure_definitions: Mapping[str, ProcedureDef],
) -> tuple[DefinitionLink, ...]:
    links: list[DefinitionLink] = []
    for node in direct_calls:
        callee_span = node.authored_callee_span
        if callee_span is None:
            continue
        callable_kind = node.callee_kind
        definition_span = definition_spans.get(
            (callable_kind, node.callee_name)
        )
        if definition_span is None:
            continue
        links.append(
            DefinitionLink(
                reference_kind=(
                    "workflow-call"
                    if callable_kind == "workflow"
                    else "procedure-call"
                ),
                reference_span=callee_span,
                canonical_target=node.callee_name,
                target_kind=callable_kind,
                definition_span=definition_span,
            )
        )
    for occurrence in walk_expr(expr):
        if type(occurrence) is not ProcRefLiteralExpr:
            continue
        if occurrence.expansion_stack or _targets_generated_local(occurrence, procedure_definitions):
            continue
        links.append(
            _project_proc_ref_link(
                occurrence,
                syntax_lists=syntax_lists,
                procedure_definitions=procedure_definitions,
                definition_spans=definition_spans,
            )
        )
    for application in _prompt_application_assertions(expr):
        if application.expansion_stack:  # macro-produced or macro-passed: excluded, as for proc-refs
            continue
        links.append(
            _project_prompt_application_link(
                application,
                syntax_lists=syntax_lists,
                prompt_catalog=prompt_catalog,
                definition_spans=definition_spans,
            )
        )
    return tuple(links)


def _targets_generated_local(
    occurrence: ProcRefLiteralExpr,
    procedure_definitions: Mapping[str, ProcedureDef],
) -> bool:
    """A proc-ref the compiler made for a `let-proc` local: not authored-to-authored, so excluded."""

    target = procedure_definitions.get(occurrence.target_name)
    return target is not None and target.generated_local_procedure is not None


def _project_proc_ref_link(
    occurrence: ProcRefLiteralExpr,
    *,
    syntax_lists: tuple[SyntaxList, ...],
    procedure_definitions: Mapping[str, ProcedureDef],
    definition_spans: Mapping[tuple[str, str], SourceSpan],
) -> DefinitionLink:
    """Join one retained proc-ref assertion to its exact authored name."""

    if occurrence.expansion_stack:
        raise ValueError(
            "proc-ref navigation requires an unexpanded occurrence"
        )
    matching_lists = tuple(
        syntax_list
        for syntax_list in syntax_lists
        if syntax_list.span == occurrence.span
    )
    if len(matching_lists) != 1:
        raise ValueError(
            "proc-ref navigation requires one original syntax match"
        )
    syntax_list = matching_lists[0]
    if syntax_list.expansion_stack:
        raise ValueError(
            "proc-ref navigation requires unexpanded original syntax"
        )
    if (
        len(syntax_list.items) != 2
        or type(syntax_list.items[0]) is not SyntaxIdentifier
        or syntax_list.items[0].resolved_name != "proc-ref"
        or type(syntax_list.items[1]) is not SyntaxIdentifier
    ):
        raise ValueError(
            "proc-ref navigation requires an exact proc-ref name form"
        )
    name = syntax_list.items[1]
    if name.resolved_name != occurrence.authored_name:
        raise ValueError(
            "proc-ref navigation authored identity mismatch"
        )
    _validate_authored_token_span(
        name.span,
        whole_form_span=occurrence.span,
    )
    definition = procedure_definitions.get(occurrence.target_name)
    if definition is None:
        raise ValueError(
            "proc-ref navigation target is absent from procedure catalogs"
        )
    if definition.name != occurrence.target_name:
        raise ValueError(
            "proc-ref navigation canonical identity mismatch"
        )
    if (
        definition.generated_local_procedure is not None
        or definition.expansion_stack
    ):
        raise ValueError(
            "proc-ref navigation requires an authored procedure target"
        )
    definition_span = definition_spans.get(
        ("procedure", occurrence.target_name)
    )
    if definition_span is None:
        raise ValueError(
            "proc-ref navigation is missing its authored target"
        )
    if definition_span != definition.span:
        raise ValueError(
            "proc-ref navigation target span mismatch"
        )
    _validate_target_definition_span(definition_span)
    return DefinitionLink(
        reference_kind="proc-ref",
        reference_span=name.span,
        canonical_target=occurrence.target_name,
        target_kind="procedure",
        definition_span=definition_span,
    )


def _project_prompt_application_link(
    application: PromptApplicationExpr,
    *,
    syntax_lists: tuple[SyntaxList, ...],
    prompt_catalog: object,
    definition_spans: Mapping[tuple[str, str], SourceSpan],
) -> DefinitionLink:
    """Join one retained prompt assertion to one exact authored head."""

    if application.expansion_stack:
        raise ValueError(
            "prompt application navigation requires an unexpanded occurrence"
        )
    matching_lists = tuple(
        syntax_list
        for syntax_list in syntax_lists
        if syntax_list.span == application.span
    )
    if len(matching_lists) != 1:
        raise ValueError(
            "prompt application navigation requires one original syntax match"
        )
    syntax_list = matching_lists[0]
    if syntax_list.expansion_stack:
        raise ValueError(
            "prompt application navigation requires unexpanded original syntax"
        )
    if not syntax_list.items or type(syntax_list.items[0]) is not SyntaxIdentifier:
        raise ValueError(
            "prompt application navigation requires an identifier head"
        )
    head = syntax_list.items[0]
    _validate_authored_token_span(
        head.span,
        whole_form_span=application.span,
    )
    if not isinstance(prompt_catalog, PromptCatalog):
        raise ValueError(
            "prompt application navigation requires a compiler prompt catalog"
        )
    resolved = prompt_catalog.resolve(head.resolved_name)
    if resolved is None:
        raise ValueError(
            "prompt application navigation target is absent from the prompt catalog"
        )
    if resolved.qualified_name != application.prompt.qualified_name:
        raise ValueError(
            "prompt application navigation canonical identity mismatch"
        )
    if resolved.declaration.span != application.prompt.declaration.span:
        raise ValueError(
            "prompt application navigation declaration span mismatch"
        )
    if (
        resolved.declaration.expansion_stack
        or application.prompt.declaration.expansion_stack
    ):
        raise ValueError(
            "prompt application navigation requires an authored prompt target"
        )
    definition_span = definition_spans.get(
        ("prompt", application.prompt.qualified_name)
    )
    if definition_span is None:
        raise ValueError(
            "prompt application navigation is missing its authored target"
        )
    if definition_span != resolved.declaration.span:
        raise ValueError(
            "prompt application navigation target span mismatch"
        )
    _validate_target_definition_span(definition_span)
    return DefinitionLink(
        reference_kind="prompt-application",
        reference_span=head.span,
        canonical_target=application.prompt.qualified_name,
        target_kind="prompt",
        definition_span=definition_span,
    )


def _validate_target_definition_span(
    definition_span: SourceSpan,
) -> None:
    """Require one same-path, non-empty, positive target offset range."""

    if (
        definition_span.start.path != definition_span.end.path
        or definition_span.start.offset < 0
        or definition_span.end.offset <= definition_span.start.offset
    ):
        raise ValueError(
            "definition target span must be a non-empty same-path range"
        )


def _validate_authored_token_span(
    token_span: SourceSpan,
    *,
    whole_form_span: SourceSpan,
) -> None:
    """Require one non-empty same-path token strictly inside its form."""

    if (
        token_span.start.path != token_span.end.path
        or whole_form_span.start.path != whole_form_span.end.path
        or token_span.start.path != whole_form_span.start.path
        or token_span.start.offset >= token_span.end.offset
        or token_span.start.offset <= whole_form_span.start.offset
        or token_span.end.offset >= whole_form_span.end.offset
    ):
        raise ValueError(
            "definition reference token is not strictly contained in its form"
        )


def _module_path(
    compile_result: LinkedStage3CompileResult,
    *,
    module_name: str,
    fallback_span: SourceSpan,
) -> Path:
    resolved = compile_result.graph.modules_by_name.get(module_name)
    if resolved is not None:
        return resolved.path.resolve(strict=False)
    return Path(fallback_span.start.path).resolve(strict=False)


_COMPLETION_KIND_RANK = {
    "procedure": 0,
    "workflow": 1,
    "form": 2,
}

_REFERENCE_KINDS = frozenset(
    {
        "procedure-call",
        "workflow-call",
        "prompt-application",
        "proc-ref",
    }
)
_TARGET_KINDS = frozenset({"procedure", "workflow", "prompt"})


def _procedure_completion(
    *,
    label: str,
    canonical_target: str,
    signature: ProcedureSignature,
    procedure=None, known_procedures=(),
) -> NavigationCompletion:
    effects = ("; ".join(procedure_effect_inspection(procedure, known_procedures))
        if procedure is not None
        else f"effects {render_effect_set(signature.declared_effects)}")
    return NavigationCompletion(
        label=label,
        kind="procedure",
        canonical_target=canonical_target,
        detail=(
            f"procedure ({_render_signature_params(signature.params)}) -> "
            f"{render_type_ref(signature.return_type_ref)} {effects}"
        ),
    )


def _workflow_completion(
    *,
    label: str,
    canonical_target: str,
    signature: WorkflowSignature,
) -> NavigationCompletion:
    return NavigationCompletion(
        label=label,
        kind="workflow",
        canonical_target=canonical_target,
        detail=(
            f"workflow ({_render_signature_params(signature.params)}) -> "
            f"{render_type_ref(signature.return_type_ref)}"
        ),
    )


def _render_signature_params(
    params: tuple[tuple[str, TypeRef], ...],
) -> str:
    return ", ".join(
        f"{name}: {render_type_ref(type_ref)}"
        for name, type_ref in params
    )


__all__ = [
    "DefinitionLink",
    "NavigationCompletion",
    "NavigationIndex",
    "NavigationSymbol",
    "build_navigation_index",
    "completion_for_document",
    "definition_at_lsp_position",
    "lsp_position_in_source_span",
    "project_form_completion_rows",
    "symbols_for_document",
]
