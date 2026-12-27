"""Pure closed-matrix navigation views over one successful Stage-3 result."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

from orchestrator.workflow_lisp.authored_symbols import (
    project_authored_symbols,
)
from orchestrator.workflow_lisp.compiler import (
    LinkedStage3CompileResult,
    linked_module_type_environment,
)
from orchestrator.workflow_lisp.definitions import EnumDef, PathDef, RecordDef, UnionDef
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from orchestrator.workflow_lisp.effects import render_effect_set
from orchestrator.workflow_lisp.expression_traversal import iter_child_exprs, map_expr, walk_expr
from orchestrator.workflow_lisp.form_registry import BUILTIN_TYPE_TEXT, FORM_TEXT, FormKind, get_form_spec
from orchestrator.workflow_lisp.expressions import (
    BindProcExpr,
    CallExpr,
    CommandResultExpr,
    ContinueExpr,
    EnumMemberExpr,
    LetStarExpr,
    ListMapEffectExpr,
    ListMapExpr,
    LoopRecurExpr,
    LoopStateField,
    LoopStateSeedExpr,
    LoopStateUpdateExpr,
    MatchExpr,
    NameExpr,
    NamedParallelExpr,
    ObserverExpr,
    ProcedureCallExpr,
    ProcRefLiteralExpr,
    ProviderResultExpr,
    RecordExpr,
    RequestInputExpr,
    FieldAccessExpr,
    UnionVariantExpr,
)
from orchestrator.workflow_lisp.result_guidance import ReturnSpec
from orchestrator.workflow_lisp.loops import LoopControlTypeRef
from orchestrator.workflow_lisp.macros import collect_macro_catalog
from orchestrator.workflow_lisp.modules import build_import_scope
from orchestrator.workflow_lisp.procedures import (
    GeneratedLocalProcedure,
    ProcedureDef,
    ProcedureSignature,
    TypedProcedureDef,
    procedure_effect_inspection,
)
from orchestrator.workflow_lisp.prompts import (
    PromptApplicationExpr,
    PromptCatalog,
)
from orchestrator.workflow_lisp.spans import SourcePosition, SourceSpan
from orchestrator.workflow_lisp.syntax import (
    ExpansionFrame,
    SyntaxIdentifier,
    SyntaxKeyword,
    SyntaxList,
    WorkflowLispSyntaxModule,
    syntax_node_datum,
    ensure_syntax_datum,
)
from orchestrator.workflow_lisp.type_env import (
    PRELUDE_PATH_TYPES,
    ListTypeRef,
    MapTypeRef,
    OptionalTypeRef,
    PathTypeRef,
    PrimitiveTypeRef,
    PromptTypeRef,
    RecordTypeRef,
    TypeRef,
    UnionTypeRef,
    VariantCaseTypeRef,
    render_type_ref,
)
from orchestrator.workflow_lisp.workflows import (
    AuthoredDirectCall,
    PromptExtern,
    ProviderExtern,
    WorkflowSignature,
)

from .coordinates import CoordinateTranslationError, lsp_position_to_offset, source_span_to_lsp_range
from .vim_syntax import head_group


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
    `target` is the `defprompt` form a prompt reference names, when the compiler fact it was read
    from proves one; it feeds go-to-definition and plays no part in the token itself.
    """

    span: SourceSpan
    kind: str
    definition: bool
    target: SourceSpan | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class SemanticToken:
    """One coloured name: an LSP token type and its modifiers (language-server design, "Highlighting").

    `token_type` is `macro`, `parameter`, `function`, `type`, `variable`, `namespace`, `enumMember` or
    `property`; `modifiers` are among `declaration`, `definition`, `prompt`, `effect` and `readonly`.
    """

    span: SourceSpan
    token_type: str
    modifiers: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class HoverTarget:
    """What hover says about one definition span (language-server design, "Hover").

    `kind` is `procedure`, `workflow`, `prompt`, `macro`, `form` (a library form's registry text), `module`, `record`, `union`, `enum`, `path`, `binding`,
    `provider`, `prompt file` or `command`; `text` is a callable's compiler-rendered signature and effects, a
    prompt's decoded template (whose span `template_span` ends the prompt's header) or what an extern or a
    command is bound to.
    """

    kind: str
    name: str
    text: str = ""
    template_span: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class NavigationIndex:
    """Immutable compiler-derived navigation views for one build result.

    `hover_targets` maps a definition span (an extern name: its token) to what hover says about it;
    `call_results` maps a specialization's generated name to the result and effects line of the calls
    naming it; `expression_types` maps an original identifier to its `name: Type` lines (a form head:
    its form's too; a binding name: its uses' type). `semantic_tokens_by_path` holds the coloured names
    of each file, prompts included, in source order. `own_names` maps a definition span to the span of
    the name it declares (a binder: itself), for find-references and hover at a definition's own name.
    `builtin_hovers` maps a built-in form's head, one of its keywords or a built-in type name to its
    Markdown from the form registry's text, where no link or own name starts. `completion_contexts_by_path`
    holds, per file, the rows completion offers in one context: `dot NAME` (a binder's record fields, an
    enum's values), `prompt NAME` (its slot keywords), `call NAME` (a workflow's inputs) and `bind-proc NAME`
    (a procedure's parameters). `extern_names` holds each provider or prompt extern token and each
    `command-result` step name with its kind (`provider`, `prompt`, `command`) and name: the manifest key it
    names, which the server finds in the manifest file at request time.
    """

    definition_links: tuple[DefinitionLink, ...]
    symbols_by_path: tuple[tuple[Path, tuple[NavigationSymbol, ...]], ...]
    completions_by_path: tuple[
        tuple[Path, tuple[NavigationCompletion, ...]],
        ...,
    ]
    prompt_tokens_by_path: tuple[tuple[Path, tuple[PromptToken, ...]], ...] = ()
    hover_targets: tuple[tuple[SourceSpan, HoverTarget], ...] = ()
    call_results: tuple[tuple[str, str], ...] = ()
    expression_types: tuple[tuple[SourceSpan, tuple[str, ...]], ...] = ()
    semantic_tokens_by_path: tuple[tuple[Path, tuple[SemanticToken, ...]], ...] = ()
    own_names: tuple[tuple[SourceSpan, SourceSpan], ...] = ()
    builtin_hovers: tuple[tuple[SourceSpan, str], ...] = ()
    completion_contexts_by_path: tuple[
        tuple[Path, tuple[tuple[str, tuple[NavigationCompletion, ...]], ...]], ...
    ] = ()
    extern_names: tuple[tuple[SourceSpan, str, str], ...] = ()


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
        completions_by_path[module_path] = _sorted_completions(completion_rows)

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
    syntax = _original_syntax_by_span(compile_result)
    names, contexts = _document_names(compile_result, syntax, completions_by_path)
    normalized_completions = tuple(
        sorted(
            ((path, _sorted_completions((*rows, *names.get(path, ())))) for path, rows in completions_by_path.items()),
            key=lambda item: item[0].as_posix(),
        )
    )
    prompt_tokens = _prompt_tokens_by_path(compile_result, syntax)
    for link in _coverage_links(compile_result, prompt_tokens, syntax):
        if _span_key(link.reference_span) not in reference_kinds_by_span:
            _insert_unique_reference_link(definition_links, reference_kinds_by_span, link)
    hover_views = _typed_hover_views(
        compile_result, syntax, definition_spans, normalized_completions, tuple(definition_links.values()))
    normalized_completions = _with_local_names(compile_result, syntax, normalized_completions,
                                               dict(hover_views["expression_types"]))
    own_names = _own_names(compile_result, syntax, normalized_symbols)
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
        prompt_tokens_by_path=prompt_tokens,
        call_results=_call_results(typed_procedures),
        semantic_tokens_by_path=_semantic_tokens_by_path(
            compile_result, syntax, prompt_tokens, normalized_symbols,
            tuple(definition_links.values()), hover_views["hover_targets"], own_names),
        own_names=own_names,
        builtin_hovers=_builtin_hovers(compile_result, syntax, own_names, tuple(definition_links.values())),
        completion_contexts_by_path=tuple(
            (path, tuple(sorted(rows.items()))) for path, rows in sorted(contexts.items(), key=lambda item: item[0].as_posix())),
        extern_names=_extern_names(compile_result, syntax),
        **hover_views,
    )


def _own_names(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    symbols: tuple[tuple[Path, tuple[NavigationSymbol, ...]], ...],
) -> tuple[tuple[SourceSpan, SourceSpan], ...]:
    """Each definition span with its name's: a symbol's selection, a `defprompt`, `defmacro` or module name, a
    binder itself, an authored `loop-state` seed field.

    A module's name belongs to its whole-file span, the target of `import` links, not to its `defmodule` symbol.
    """

    names = {symbol.definition_span: symbol.selection_span for _, rows in symbols for symbol in rows
             if symbol.kind != "module"}
    for module_name, source in compile_result.graph.modules_by_name.items():
        compiled = compile_result.compiled_results_by_name.get(module_name)
        directive = source.syntax_module.module_directive
        if compiled is None:
            continue
        if directive is not None:
            names[compiled.module.span] = directive.name_span
        for declaration, name in _prompt_names(compiled.prompt_catalog, syntax):
            names[declaration.span] = name.span
            names.update(_list_names(declaration.slots, syntax))
        names.update(_member_names(compiled.module, syntax))
        for name, macro in collect_macro_catalog(source.syntax_module).definitions_by_name.items():
            identifier = _identifier_at(syntax.get(macro.span), 1, name)
            if identifier is not None:
                names[macro.span] = identifier.span
    owners = tuple(owner for compiled in compile_result.compiled_results_by_name.values()
                   for owner in _authored_owners(compiled))
    names.update((span, span) for span in _binder_kinds(owners, syntax))
    names.update(_list_names(chain.from_iterable(_loop_state_seeds(compile_result).values()), syntax))
    return tuple(names.items())


def _call_results(typed_procedures: Mapping[str, TypedProcedureDef]) -> tuple[tuple[str, str], ...]:
    """The result type and inferred effects of the calls of each specialization, by its generated name."""

    return tuple(
        (name, f"this call -> {render_type_ref(procedure.signature.return_type_ref)} "
               + "; ".join(procedure_effect_inspection(procedure, typed_procedures)))
        for name, procedure in typed_procedures.items() if procedure.specialization is not None
    )


_TYPE_DEFINITION_KINDS = {RecordDef: "record", UnionDef: "union", EnumDef: "enum", PathDef: "path"}


def _typed_hover_views(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    definition_spans: Mapping[tuple[str, str], SourceSpan],
    completions: tuple[tuple[Path, tuple[NavigationCompletion, ...]], ...],
    links: tuple[DefinitionLink, ...],
) -> dict[str, tuple]:
    """`hover_targets` and `expression_types` of the index; types come from the rows of authored owners only.

    A target is keyed by its definition span, an extern name by its token; a span with two targets gets none.
    """

    tables, externs = [], []
    specializations = _prompt_specializations(compile_result)
    for compiled in compile_result.compiled_results_by_name.values():
        tables.extend(owner.typed_body.expression_types for owner in _authored_owners(compiled))
        externs.extend(_extern_targets(compiled, syntax, specializations))
        externs.extend((span, HoverTarget("command", name, _command_line(binding)))
                       for span, name, binding in _command_names(compiled, syntax))
    found: dict[SourceSpan, set[HoverTarget]] = {}
    for span, target in (*_callable_targets(definition_spans, completions), *_declared_targets(compile_result), *externs,
                         *_loop_state_targets(compile_result), *_macro_targets(compile_result)):
        found.setdefault(span, set()).add(target)
    lines = _type_lines_by_span(tables, syntax)
    return {
        "hover_targets": tuple((span, targets.pop()) for span, targets in found.items() if len(targets) == 1),
        "expression_types": tuple({**_bound_value_lines(compile_result, lines), **_binder_type_lines(links, lines),
                                   **_by_token(lines, syntax)}.items()),
    }


def _type_lines_by_span(
    tables: Iterable[tuple[tuple[object, object, int], ...]],
    syntax: Mapping[SourceSpan, object],
) -> dict[SourceSpan, tuple[str, ...]]:
    """The `name: Type` lines of each original identifier or list span (design, "Expression types", rules 2 and 3).

    Each table is one authored owner's rows; a span whose tables give different lines gets none.
    """

    found: dict[SourceSpan, set[tuple[str, ...]]] = {}
    for rows in tables:
        by_span: dict[SourceSpan, list[tuple[int, object, object, int]]] = {}
        for index, (node, type_ref, mark) in enumerate(rows):
            if node.span in syntax:
                by_span.setdefault(node.span, []).append((index, node, type_ref, mark))
        for span, at_span in by_span.items():
            found.setdefault(span, set()).add(_span_type_lines(at_span, syntax[span]))
    return {span: lines.pop() for span, lines in found.items() if len(lines) == 1 and () not in lines}


def _span_type_lines(rows: list[tuple[int, object, object, int]], item: object) -> tuple[str, ...]:
    """The row holding every other row at one span, under its label; then each name typed there, under that name."""

    *inner, (_, node, type_ref, mark) = rows
    label = _type_label(node, item) if all(mark <= index for index, *_ in inner) else None
    lines = {} if label is None else {label: _hover_type(type_ref, node)}
    names: dict[str, set[str]] = {}
    for _, row_node, row_type, _ in rows:
        if type(row_node) is NameExpr and _type_label(row_node, item) is not None:
            names.setdefault(row_node.name, set()).add(_hover_type(row_type, row_node))
    lines.update((name, types.pop()) for name, types in names.items() if len(types) == 1 and name not in lines)
    return tuple(f"{name}: {rendered}" for name, rendered in lines.items() if "%" not in rendered)  # no generated type


_LOOP_STATE_RECORD = "%loop-state."


def _hover_type(type_ref: object, node: object) -> str:
    """A type as a hover shows it: a `loop-state` record as its fields; the loop-control type of a `done`, a
    `continue` or a loop body form by what that form can hand the loop (`_loop_control_text`).

    Any other generated name stays in the rendering, so `_span_type_lines` drops it."""

    if isinstance(type_ref, LoopControlTypeRef):
        return _loop_control_text(type_ref, node)
    if isinstance(type_ref, RecordTypeRef) and type_ref.name.startswith(_LOOP_STATE_RECORD):
        return "{" + ", ".join(f"{name}: {_hover_type(field, None)}" for name, field in type_ref.field_types.items()) + "}"
    return render_type_ref(type_ref)


def _loop_control_text(type_ref: LoopControlTypeRef, node: object) -> str:
    """`loop result R`, `next state {…}`, or both when the form can do either.

    The type carries the state even where only `done` can be reached and a result wherever some arm is `done`,
    so whether a form can continue is read from the form: a `continue` in it outside a nested `loop/recur`. A
    name has no form to read and shows both parts of the type."""

    state = f"next state {_hover_type(type_ref.state_type_ref, None)}"
    if type_ref.result_type_ref is None:
        return state
    result = f"loop result {_hover_type(type_ref.result_type_ref, None)}"
    if type(node) is NameExpr:
        return f"loop control ({result}; {state})"
    return f"{result}, or {state}" if _continues(node) else result


def _continues(node: object) -> bool:
    """Whether a `continue` of the loop around `node` is in it: one not inside a nested `loop/recur`."""

    return type(node) is ContinueExpr or any(
        _continues(child) for child in iter_child_exprs(node) if type(child) is not LoopRecurExpr)


def _type_label(node: object, item: object) -> str | None:
    """`(head …)` for a list; for an identifier, the name a name or field-access node carries, if the token spells it.

    A name node at a list's span is one the compiler made for the form (a lowered call's argument): it gets no label.
    """

    if type(item) is SyntaxList:
        head = _identifier_at(item, 0)
        named = type(node) in (NameExpr, FieldAccessExpr)
        return None if head is None or named else f"({head.display_name} …)"
    if type(node) is NameExpr:
        name = node.name
    elif type(node) is FieldAccessExpr:
        name = ".".join((node.base.name, *node.fields))
    else:
        return None
    token = item.resolved_name
    return name if token == name or token.startswith(f"{name}.") else None


def _by_token(
    lines: Mapping[SourceSpan, tuple[str, ...]],
    syntax: Mapping[SourceSpan, object],
) -> dict[SourceSpan, tuple[str, ...]]:
    """The lines of each identifier, then of the list it heads, keyed by the identifier's span."""

    by_token = {span: rows for span, rows in lines.items() if type(syntax[span]) is SyntaxIdentifier}
    for span, rows in lines.items():
        head = _identifier_at(syntax[span], 0)
        if head is not None:
            by_token[head.span] = (*by_token.get(head.span, ()), *rows)
    return by_token


def _bound_value_lines(
    compile_result: LinkedStage3CompileResult,
    lines: Mapping[SourceSpan, tuple[str, ...]],
) -> dict[SourceSpan, tuple[str, ...]]:
    """A `let*` name's type read from its value: the line its value's list or name has (`change: Change`).

    It answers where `_binder_type_lines` has nothing, a binding with no use; the original `let*` lists are read,
    since the compiled form keeps no span for a binding's name."""

    found: dict[SourceSpan, tuple[str, ...]] = {}
    for source in compile_result.graph.modules_by_name.values():
        for form in source.syntax_module.forms:
            for name, value in _let_bindings(syntax_node_datum(form)):
                label = f"({_identifier_at(value, 0).display_name} …): " if _identifier_at(value, 0) is not None else (
                    f"{value.resolved_name}: " if type(value) is SyntaxIdentifier else None)
                line = next((row for row in lines.get(value.span, ()) if label and row.startswith(label)), None)
                if line is not None:
                    found[name.span] = (f"{name.resolved_name}: {line[len(label):]}",)
    return found


def _let_bindings(datum: object) -> Iterator[tuple[SyntaxIdentifier, object]]:
    """Each `(NAME VALUE)` binding of every `let*` list in an original list and the lists inside it."""

    if type(datum) is not SyntaxList:
        return
    head = _identifier_at(datum, 0)
    if head is not None and head.resolved_name == "let*" and len(datum.items) > 1 and type(datum.items[1]) is SyntaxList:
        for binding in datum.items[1].items:
            name = _identifier_at(binding, 0) if type(binding) is SyntaxList and len(binding.items) == 2 else None
            if name is not None:
                yield name, binding.items[1]
    for item in datum.items:
        yield from _let_bindings(item)


def _binder_type_lines(
    links: tuple[DefinitionLink, ...],
    lines: Mapping[SourceSpan, tuple[str, ...]],
) -> dict[SourceSpan, tuple[str, ...]]:
    """A binding name's type: the type of its name at every use, when every use has the same one."""

    by_start = {_start_key(span): rows for span, rows in lines.items()}  # a use's link is its root part
    uses: dict[SourceSpan, set[str | None]] = {}
    for link in links:
        if link.reference_kind == "local-name":
            prefix = f"{link.canonical_target}: "
            line = next((row for row in by_start.get(_start_key(link.reference_span), ()) if row.startswith(prefix)), None)
            uses.setdefault(link.definition_span, set()).add(line)
    return {span: (found.pop(),) for span, found in uses.items() if len(found) == 1 and None not in found}


def _extern_targets(
    compiled: object,
    syntax: Mapping[SourceSpan, object],
    specializations: Mapping[str, object],
) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """A provider or prompt extern written in a body (`_written_externs`): what it is bound to, keyed by its token."""

    for span, name, binding in _written_externs(compiled, syntax, specializations):
        if isinstance(binding, ProviderExtern):
            yield span, HoverTarget("provider", name, binding.provider_id)
        else:
            yield span, HoverTarget("prompt file", name, f"{binding.source_kind}: {binding.path}")


def _written_externs(
    compiled: object,
    syntax: Mapping[SourceSpan, object],
    specializations: Mapping[str, object],
) -> Iterator[tuple[SourceSpan, str, object]]:
    """Each provider or prompt extern written in a body, with its name and binding.

    The rows of the specializations are read too: an extern written in a procedure that takes a `Provider`
    is typed only there. A node counts only where the original identifier at its exact span spells its
    name, so a parameter replaced by the extern it was given (`who`) is not one. An extern passed to a
    `Provider` or `Prompt[T]` parameter is erased from the call, and a specialization keeps the span of one
    call only: each call is joined through its own list (`_bound_externs`).
    """

    bindings = compiled.extern_environment.bindings_by_name
    specialized = (owner for owner in compiled.typed_procedures if owner.specialization is not None)
    for owner in (*_authored_owners(compiled), *specialized):
        yield from _row_externs(owner.typed_body.expression_types, bindings, syntax)
    for owner in _authored_owners(compiled):
        for node in walk_expr(owner.typed_body.expr):
            if type(node) is ProcedureCallExpr and node.callee_name in specializations:
                yield from _bound_externs(syntax.get(node.span), specializations[node.callee_name], bindings)


def _row_externs(
    rows: tuple[tuple[object, object, int], ...],
    bindings: Mapping[str, object],
    syntax: Mapping[SourceSpan, object],
) -> Iterator[tuple[SourceSpan, str, object]]:
    """Each extern name node of one owner's rows whose original identifier at that exact span spells it."""

    for node, _, _ in rows:
        binding = bindings.get(node.name) if type(node) is NameExpr else None
        item = syntax.get(node.span)
        if isinstance(binding, (ProviderExtern, PromptExtern)) and type(item) is SyntaxIdentifier \
                and item.resolved_name == node.name:
            yield node.span, node.name, binding


def _bound_externs(
    form: object,
    specialization: object,
    bindings: Mapping[str, object],
) -> Iterator[tuple[SourceSpan, str, object]]:
    """The arguments of one call's original list that spell an extern its specialization bound to a parameter."""

    names = {value.name for value in specialization.prompt_bindings.values() if type(value) is NameExpr}
    for item in form.items[1:] if type(form) is SyntaxList else ():
        binding = bindings.get(item.resolved_name) if type(item) is SyntaxIdentifier and item.resolved_name in names else None
        if isinstance(binding, (ProviderExtern, PromptExtern)):
            yield item.span, item.resolved_name, binding


def _command_names(compiled: object, syntax: Mapping[SourceSpan, object]) -> Iterator[tuple[SourceSpan, str, object]]:
    """The name each `command-result` of an authored body binds, with that command boundary: the identifier
    after `:adapter` when there is one (the compiler binds the adapter), else the step name after the head."""

    commands = compiled.command_boundary_environment.bindings_by_name
    for owner in _authored_owners(compiled):
        for node in walk_expr(owner.typed_body.expr):
            name = _command_identifier(syntax.get(node.span), node) if type(node) is CommandResultExpr else None
            if name is not None and name.resolved_name in commands:
                yield name.span, name.resolved_name, commands[name.resolved_name]


def _command_identifier(form: object, node: CommandResultExpr) -> SyntaxIdentifier | None:
    """The identifier of a `command-result` list naming the command it binds."""

    if node.adapter_name is None:
        return _identifier_at(form, 1, node.step_name)
    items = form.items if type(form) is SyntaxList else ()
    value = next((value for keyword, value in zip(items, items[1:])
                  if type(keyword) is SyntaxKeyword and keyword.value == ":adapter"), None)
    return value if type(value) is SyntaxIdentifier and value.resolved_name == node.adapter_name else None


def _command_line(binding: object) -> str:
    """What a command boundary runs, as both external tools and adapters state it: `stable_command: python check.py`."""

    return f"stable_command: {' '.join(binding.stable_command)}"


def _extern_names(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> tuple[tuple[SourceSpan, str, str], ...]:
    """Each provider or prompt extern token and `command-result` step name of the compile, with its kind and name."""

    kinds = {ProviderExtern: "provider", PromptExtern: "prompt"}
    specializations = _prompt_specializations(compile_result)
    found: dict[SourceSpan, tuple[str, str]] = {}
    for compiled in compile_result.compiled_results_by_name.values():
        found.update((span, (kinds[type(binding)], name))
                     for span, name, binding in _written_externs(compiled, syntax, specializations))
        found.update((span, ("command", name)) for span, name, _ in _command_names(compiled, syntax))
    return tuple((span, kind, name) for span, (kind, name) in found.items())


def _callable_targets(
    definition_spans: Mapping[tuple[str, str], SourceSpan],
    completions: tuple[tuple[Path, tuple[NavigationCompletion, ...]], ...],
) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """Each procedure and workflow with the detail completion shows in its own module (types unqualified there)."""

    details = {(path, row.canonical_target): row.detail for path, rows in completions for row in rows}
    for (kind, name), span in definition_spans.items():
        detail = details.get((Path(span.start.path).resolve(strict=False), name))
        if kind in ("procedure", "workflow") and detail is not None:
            yield span, HoverTarget(kind, name, detail)


def _declared_targets(compile_result: LinkedStage3CompileResult) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """Each module, type definition and authored `defprompt` of the compile."""

    for compiled in compile_result.compiled_results_by_name.values():
        module = compiled.module
        if module.module_name is not None:
            yield module.span, HoverTarget("module", module.module_name)
        yield from ((definition.span, HoverTarget(_TYPE_DEFINITION_KINDS[type(definition)], definition.name))
                    for definition in module.definitions if type(definition) in _TYPE_DEFINITION_KINDS)
        yield from _member_targets(module)
        catalog = compiled.prompt_catalog
        for prompt in catalog.definitions_by_name.values() if isinstance(catalog, PromptCatalog) else ():
            declaration = prompt.declaration
            if not declaration.expansion_stack:
                yield declaration.span, HoverTarget(
                    "prompt", prompt.qualified_name, declaration.template.text, declaration.template.span)
                yield from ((slot.span, HoverTarget("slot", slot.name, _slot_line(slot))) for slot in declaration.slots)


def _macro_targets(compile_result: LinkedStage3CompileResult) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """Each `defmacro` of the compile, shown as written like any authored form; a library form's
    (`review-revise-loop`), the form registry's text (`form`), at its call heads and names alike."""

    for module_name, source in compile_result.graph.modules_by_name.items():
        for name, macro in collect_macro_catalog(source.syntax_module).definitions_by_name.items():
            if _library_form(module_name, name) and name in FORM_TEXT:
                yield macro.span, HoverTarget("form", name, _form_markdown(name, FORM_TEXT[name]))
            else:
                yield macro.span, HoverTarget("macro", name)


def _member_targets(module: object) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """Each record field of a module, with its `Record.field: Type` line as written (a variant's field:
    `Union.VARIANT.field: Type`); each variant and enum value."""

    for definition in module.definitions:
        owners = ((definition.name, definition.fields),) if type(definition) is RecordDef else ()
        if type(definition) is UnionDef:
            owners = tuple((f"{definition.name}.{variant.name}", variant.fields) for variant in definition.variants)
        for owner, fields in owners:
            for field_def in fields:
                name = f"{owner}.{field_def.name}"
                yield field_def.span, HoverTarget("field", name, f"{name}: {field_def.type_name}")
        members = {UnionDef: "variants", EnumDef: "values"}.get(type(definition))
        yield from ((member.span, HoverTarget("member", f"{definition.name}.{member.name}"))
                    for member in (getattr(definition, members) if members else ()))


def _loop_state_targets(compile_result: LinkedStage3CompileResult) -> Iterator[tuple[SourceSpan, HoverTarget]]:
    """Each authored `loop-state` seed field, with its `name: Type` line as written."""

    for fields in _loop_state_seeds(compile_result).values():
        yield from ((item.span, HoverTarget("field", f"loop-state.{item.name}", f"{item.name}: {item.type_name}"))
                    for item in fields)


def _slot_line(slot: object) -> str:
    """A prompt slot's name, delivery kind and type, as written: `steps :value List[String]`."""

    refinement = "" if slot.refinement_type_name is None else f" {slot.refinement_type_name}"
    return f"{slot.name} :{slot.kind.value}{refinement}"


def _builtin_hovers(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    own_names: tuple[tuple[SourceSpan, SourceSpan], ...],
    links: tuple[DefinitionLink, ...],
) -> tuple[tuple[SourceSpan, str], ...]:
    """The registry text of each built-in head, keyword and type name in the original syntax of the compile.

    A list is a form only where the compiler retained an expression or a specific wrapper proof: a list whose
    first atom is a name the author chose (a `loop-state` field, a binding, a slot) is none, even when that
    name is spelled like a form. Nothing inside a `defmacro` or a macro call's arguments; a library form
    called as a macro (`review-revise-loop`, any spelling the import allows) answers on its head only. A
    token that is a definition's own name or a link's reference keeps that answer. The file header and the
    directives answer from the reader's `header_tokens` (`_header_rows`). A built-in symbol written as a
    keyword's value (`relpath` after `:kind`, `_SYMBOL_VALUE_KEYWORDS`) shows that keyword's text.
    """

    elaborated = _elaborated_spans(compile_result)
    rows: dict[SourceSpan, str] = {}
    for module_name, source in compile_result.graph.modules_by_name.items():
        compiled = compile_result.compiled_results_by_name.get(module_name)
        if compiled is None:
            continue
        observer_spans, exposed_call_spans = _retained_live_form_spans(compiled)
        walk = _FormWalk(_macro_forms(compile_result, source, compiled), elaborated,
                         observer_spans, exposed_call_spans)
        for form in source.syntax_module.forms:
            rows.update(_form_rows(syntax_node_datum(form), (), walk))
        rows.update(_header_rows(source.syntax_module))
        rows.update(_builtin_type_rows(compiled, source.path, syntax))
        for form in source.syntax_module.forms:
            for span, text in _type_parameter_rows(syntax_node_datum(form)):
                rows[span] = f"{rows[span]}\n\n{text}" if span in rows else text
    taken = {_span_key(span) for span in (*(name for _, name in own_names), *(link.reference_span for link in links))}
    return tuple((span, text) for span, text in rows.items() if _span_key(span) not in taken)


@dataclass(frozen=True, slots=True)
class _FormWalk:
    """What the walk of one module's original syntax needs: its macros (name to the library form each one
    is, if any) and the spans where the compiler elaborated a form."""

    macros: Mapping[str, str | None]
    elaborated: frozenset[SourceSpan]
    observer_spans: frozenset[SourceSpan] = frozenset()
    exposed_call_spans: frozenset[SourceSpan] = frozenset()


def _retained_live_form_spans(
    compiled: object,
) -> tuple[frozenset[SourceSpan], frozenset[SourceSpan]]:
    """The observation groups and exposed provider calls whose wrappers have no retained expression node."""

    observers: set[SourceSpan] = set()
    exposed_calls: set[SourceSpan] = set()
    for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
        for node in walk_expr(owner.typed_body.expr):
            if type(node) is ObserverExpr:
                observers.add(node.span)
            elif type(node) is ProviderResultExpr and node.expose:
                exposed_calls.add(node.span)
    return frozenset(observers), frozenset(exposed_calls)


def _elaborated_spans(compile_result: LinkedStage3CompileResult) -> frozenset[SourceSpan]:
    """The spans of every typed expression node, definition, prompt and `let-proc` local the compile holds, and
    the callee name of each direct call written by the author."""

    spans: set[SourceSpan] = set()
    for compiled in compile_result.compiled_results_by_name.values():
        for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
            local = getattr(owner.definition, "generated_local_procedure", None)  # workflows have none
            spans.update((owner.definition.span, *((local.origin_span,) if isinstance(local, GeneratedLocalProcedure) else ())))
            spans.update(node.span for node in walk_expr(owner.typed_body.expr))
        spans.update(definition.span for definition in (*compiled.module.definitions, *compiled.module.schemas))
        spans.update(call.authored_callee_span for call in compiled.authored_direct_calls)
        catalog = compiled.prompt_catalog
        spans.update(prompt.declaration.span for prompt in (
            catalog.definitions_by_name.values() if isinstance(catalog, PromptCatalog) else ()))
    return frozenset(spans)


def _macro_forms(compile_result: LinkedStage3CompileResult, source: object, compiled: object) -> dict[str, str | None]:
    """The macros a module can call, each with the library form it is (`review-revise-loop` under any
    spelling its import allows), or None for the module's own and other macros."""

    forms: dict[str, str | None] = dict.fromkeys(collect_macro_catalog(source.syntax_module).definitions_by_name)
    if compiled.module.module_name is None:
        return forms
    scope = build_import_scope(compiled.module, export_surfaces_by_name=compile_result.graph.export_surfaces_by_name)
    for name, binding in scope.macro_bindings.items():
        forms.setdefault(name, binding.member_name if _library_form(binding.module_name, binding.member_name) else None)
    return forms


def _library_form(module_name: str, name: str) -> bool:
    """Whether a macro of a module is a library form of the registry (`review-revise-loop` of `std/phase`)."""

    spec = get_form_spec(name)
    return spec is not None and spec.kind is FormKind.STDLIB_EXTENSION and (
        spec.owner_module == f"stdlib_modules/{module_name}.orc")


# Keywords whose value is a built-in symbol, not an author's name: there the symbol shows the keyword's text.
_SYMBOL_VALUE_KEYWORDS = frozenset({("defpath", ":kind")})


# Keywords of a form whose value is a keyword-headed list of the author's names (a child run's inputs,
# environment variables): the keywords in that list are no form's.
_AUTHOR_KEYWORD_LISTS = {"run-ref": frozenset({":inputs", ":env"})}


def _form_rows(
    datum: object,
    chain: tuple[tuple[SyntaxList, str | None], ...],
    walk: _FormWalk,
    names: bool = False,
) -> Iterator[tuple[SourceSpan, str]]:
    """The head and keyword rows of one original list and the lists inside it.

    `chain` holds the enclosing lists, innermost first, each with the form it is (None: no form); `names`
    marks a list of the author's keywords.
    """

    if type(datum) is not SyntaxList:
        return
    head = _identifier_at(datum, 0)
    name = None if head is None else head.resolved_name
    if name in walk.macros or name == "defmacro":  # a template or a macro's arguments: not the forms they become
        form = "defmacro" if name == "defmacro" else walk.macros[name]
        if form is not None:
            yield head.span, _form_markdown(form, FORM_TEXT[form])
        return
    form = name if name in FORM_TEXT and _is_form(datum, name, chain, walk) else None
    if form is not None:
        yield head.span, _form_markdown(form, FORM_TEXT[form])
    yield from _item_rows(datum, ((datum, form), *chain), walk, names)


def _item_rows(
    datum: SyntaxList,
    chain: tuple[tuple[SyntaxList, str | None], ...],
    walk: _FormWalk,
    names: bool,
) -> Iterator[tuple[SourceSpan, str]]:
    """The keyword rows of one list's items, the row of a built-in symbol written as a keyword's value (the
    keyword's text), and the rows of the lists among them."""

    author_lists = _AUTHOR_KEYWORD_LISTS.get(next((found for _, found in chain if found), None), frozenset())
    previous, previous_owner = None, None
    for item in datum.items:
        owner = _keyword_owner(item.value, chain) if type(item) is SyntaxKeyword and not names else None
        if owner is not None:
            yield item.span, _keyword_markdown(item.value, *owner)
        elif previous_owner is not None and type(item) is SyntaxIdentifier \
                and (previous_owner[0], previous.value) in _SYMBOL_VALUE_KEYWORDS:
            yield item.span, _keyword_markdown(previous.value, *previous_owner)
        yield from _form_rows(item, chain, walk, type(previous) is SyntaxKeyword and previous.value in author_lists)
        previous, previous_owner = item, owner


def _is_form(
    datum: SyntaxList,
    name: str,
    chain: tuple[tuple[SyntaxList, str | None], ...],
    walk: _FormWalk,
) -> bool:
    """Whether a registered head is its form: the compiler retained a node at its span or a wrapper proof.

    Six forms leave no node at their own span: `fn` is the body of the `loop/recur`
    around it; `cond` becomes an `if` at its first clause's span; a `let-proc` is joined through its locals,
    whose own spans the compiler keeps; a `proc-ref` argument of a call that specialization erased is joined
    through that call's callee name; `watch` is part of its retained observation group; and `expose` wraps its
    retained provider call. A `defun` body is inlined at each call with the call's span, so the forms in it join
    nothing and answer nothing."""

    if datum.span in walk.elaborated or not chain:
        return True
    if name == "watch":
        return any(_is_explicit_observer_watch(parent, datum, walk) for parent, _ in chain)
    if name == "expose":
        return len(datum.items) == 2 and type(datum.items[1]) is SyntaxList \
            and datum.items[1].span in walk.exposed_call_spans
    if name == "fn":
        return chain[0][1] == "loop/recur"
    if name == "cond":
        return len(datum.items) > 1 and datum.items[1].span in walk.elaborated
    if name == "proc-ref":
        callee = _identifier_at(chain[0][0], 0)
        return callee is not None and callee.span in walk.elaborated
    bindings = datum.items[1] if name == "let-proc" and len(datum.items) > 1 else None
    return type(bindings) is SyntaxList and any(item.span in walk.elaborated for item in bindings.items)


def _is_explicit_observer_watch(parallel: SyntaxList, watch: SyntaxList, walk: _FormWalk) -> bool:
    """Only the second branch's expression in a retained observer parallel is its watch form."""

    if parallel.span not in walk.observer_spans or _identifier_at(parallel, 0, "parallel") is None:
        return False
    if len(parallel.items) != 3 or type(parallel.items[1]) is not SyntaxList:
        return False
    branches = parallel.items[1]
    if len(branches.items) != 2 or type(branches.items[1]) is not SyntaxList:
        return False
    review_branch = branches.items[1]
    return len(review_branch.items) == 2 and type(review_branch.items[1]) is SyntaxList \
        and review_branch.items[1].span == watch.span


def _keyword_owner(keyword: str, chain: tuple[tuple[SyntaxList, str | None], ...]) -> tuple[str, str] | None:
    """The built-in form a keyword belongs to, and its line.

    The nearest enclosing list headed by an identifier decides: a form, through its keywords; a list headed
    by a name the author chose (a prompt slot, a parameter), the next such list's form, through its nested
    keywords.
    """

    named = [form for item, form in chain if _identifier_at(item, 0) is not None]
    if named and named[0] is not None:
        line = FORM_TEXT[named[0]].keywords.get(keyword)
        return None if line is None else (named[0], line)
    if len(named) > 1 and named[1] is not None:
        line = FORM_TEXT[named[1]].nested_keywords.get(keyword)
        return None if line is None else (named[1], line)
    return None


def _header_rows(syntax_module: WorkflowLispSyntaxModule) -> Iterator[tuple[SourceSpan, str]]:
    """The registry text of the root head, the header keywords and each directive's head and `import` keyword,
    from the reader's `header_tokens` (the compile keeps no original syntax for them)."""

    for form, token, span in syntax_module.header_tokens:
        line = FORM_TEXT[form].keywords.get(token) if token.startswith(":") else None
        if token == form:
            yield span, _form_markdown(form, FORM_TEXT[form])
        elif line is not None:
            yield span, _keyword_markdown(token, form, line)


def _type_parameter_rows(form: object) -> Iterator[tuple[SourceSpan, str]]:
    """Each token of a generic `defproc` or `defunion` that names its `:forall` type parameters (alone, or inside
    a written type such as `ProcRef[(S) -> Decision[F B]]`): one line per parameter, with its `:where` clauses."""

    generic = _generic_parameters(form)
    if generic is None:
        return
    owner, clauses = generic
    for token in _identifiers(form):
        if "." in token.resolved_name:  # a field access (`r.T`), never a written type with a parameter in it
            continue
        found = dict.fromkeys(part for part in _TYPE_NAME_PART.findall(token.resolved_name) if part in clauses)
        if found:
            yield token.span, "\n\n".join(_type_parameter_line(param, owner, clauses[param]) for param in found)


def _generic_parameters(form: object) -> tuple[str, dict[str, list[str]]] | None:
    """A generic `defproc` or `defunion`'s name and its `:forall` names, each with its `:where` clauses as written."""

    head, name = (_identifier_at(form, 0), _identifier_at(form, 1)) if type(form) is SyntaxList else (None, None)
    if head is None or name is None or head.resolved_name not in ("defproc", "defunion"):
        return None
    params = _keyword_value(form, ":forall")
    names = [item.resolved_name for item in params.items if type(item) is SyntaxIdentifier] if type(params) is SyntaxList else []
    return (name.resolved_name, _where_clauses(form, names)) if names else None


def _where_clauses(form: SyntaxList, names: list[str]) -> dict[str, list[str]]:
    """Each type parameter's `:where` clauses, as written."""

    clauses: dict[str, list[str]] = {param: [] for param in names}
    where = _keyword_value(form, ":where")
    for clause in where.items if type(where) is SyntaxList else ():
        first = _identifier_at(clause, 0) if type(clause) is SyntaxList else None
        if first is not None and first.resolved_name in clauses:
            clauses[first.resolved_name].append(" ".join(_token_text(item) for item in clause.items))
    return clauses


def _type_parameter_line(param: str, owner: str, clauses: list[str]) -> str:
    """`**type parameter** T · owner`, then its `:where` clauses as written."""

    where = "" if not clauses else " — `:where` " + ", ".join(_code_span(f"({text})") for text in clauses)
    return f"**type parameter** {_code_span(param)} · {_code_span(owner)}{where}"


def _keyword_value(form: SyntaxList, keyword: str) -> object | None:
    """The item after `keyword` among a list's items, if any."""

    items = form.items
    return next((items[index + 1] for index, item in enumerate(items[:-1])
                 if type(item) is SyntaxKeyword and item.value == keyword), None)


def _identifiers(datum: object) -> Iterator[SyntaxIdentifier]:
    """Every identifier of a list and the lists inside it, in written order."""

    if type(datum) is SyntaxIdentifier:
        yield datum
    elif type(datum) is SyntaxList:
        for item in datum.items:
            yield from _identifiers(item)


def _token_text(item: object) -> str:
    """An identifier, keyword or list as written (a list's items joined by spaces); any other atom by its value."""

    if type(item) is SyntaxIdentifier:
        return item.resolved_name
    if type(item) is SyntaxList:
        return "(" + " ".join(_token_text(child) for child in item.items) + ")"
    return str(getattr(item, "value", ""))


def _keyword_markdown(keyword: str, form: str, line: str) -> str:
    """`**keyword** :name · form`, then the keyword's line."""

    return f"**keyword** {_code_span(keyword)} · {_code_span(form)}\n\n{line}"


def _form_markdown(name: str, text: object) -> str:
    """`**form** name`, the syntax line as `lisp`, the summary, then one line per keyword."""

    parts = [f"**form** {_code_span(name)}", _fence("lisp", text.syntax), text.summary]
    keywords = (*text.keywords.items(), *text.nested_keywords.items())
    if keywords:
        parts.append("\n".join(f"- {_code_span(keyword)} — {line}" for keyword, line in keywords))
    return "\n\n".join(parts)


_TYPE_NAME_PART = re.compile(r"Path\.[A-Za-z-]+|[A-Za-z_][A-Za-z0-9_]*")  # a prelude path type is one name


def _builtin_type_text(name: str) -> str | None:
    """The hover line of a built-in type name: the registry's text, or a prelude path type's definition."""

    if name in BUILTIN_TYPE_TEXT:
        return f"**type** {_code_span(BUILTIN_TYPE_TEXT[name][0])} — {BUILTIN_TYPE_TEXT[name][1]}"
    path = PRELUDE_PATH_TYPES.get(name)
    return None if path is None else (
        f"**type** {_code_span(name)} — a prelude path type: a relative path under `{path.under}`, "
        f"`:must-exist {str(path.must_exist).lower()}`.")


def _builtin_type_rows(
    compiled: object,
    path: Path,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[tuple[SourceSpan, str]]:
    """Each written type of a module that names built-in types: one line per built-in name, in written order."""

    for type_name, span, type_params in _written_types(compiled):
        identifier = _type_identifier(syntax, span, type_name)
        if identifier is None or Path(span.start.path).resolve(strict=False) != path.resolve(strict=False):
            continue
        lines = dict.fromkeys(line for line in (_builtin_type_text(part) for part in _TYPE_NAME_PART.findall(type_name)
                                                if part not in type_params) if line is not None)
        if lines:
            yield identifier.span, "\n\n".join(lines)


def hover_at_lsp_position(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
    roots: tuple[Path, ...],
) -> tuple[str, SourceSpan] | None:
    """The Markdown hover for an exact reference or a definition's own name, and the token it covers.

    A file is shown relative to the first of `roots` that holds it.
    """

    path = Path(source_path).resolve(strict=False)
    at = _cursor(path, line, character, accepted_text_by_path)
    if at is None:
        return None
    types = dict(index.expression_types)
    subject = (_link_subject(index, types, at) or _own_name_subject(index, at) or _typed_subject(index, types, at)
               or _token_target_subject(index, at))
    builtin = next(((text, span) for span, text in index.builtin_hovers if at(span)), None)
    if subject is None:
        return builtin
    target, call, token, definition, typed = subject
    type_block = _fence("text", "\n".join(types[typed])) if typed in types else None
    if target is None:
        return _below_types(type_block, token, builtin), token
    source = accepted_text_by_path.get(Path(definition.start.path).resolve(strict=False))
    if not isinstance(source, str):
        return None
    body = _render_hover(target, definition, call, source.replace("\r\n", "\n").replace("\r", "\n"), roots)
    return body if type_block is None else f"{type_block}\n\n{body}", token


def _below_types(type_block: str, token: SourceSpan, builtin: tuple[str, SourceSpan] | None) -> str:
    """A token with only type lines; a form's head keeps them, and the form's registry text follows."""

    return type_block if builtin is None or builtin[1] != token else f"{type_block}\n\n{builtin[0]}"


# target (None: the token has only types), call line, token, definition, span whose type lines lead
_HoverSubject = tuple["HoverTarget | None", "str | None", SourceSpan, SourceSpan, "SourceSpan | None"]


def _cursor(
    path: Path, line: int, character: int, accepted_text_by_path: Mapping[Path, str]
) -> Callable[[SourceSpan], bool] | None:
    """Whether a span of the accepted text of `path` holds the cursor; `None` without that text.

    The cursor is turned into an offset once and each span's path resolved once, so a request costs one
    comparison per candidate span, not one LSP range.
    """

    text = accepted_text_by_path.get(path)
    offset = lsp_position_to_offset(text, line, character) if isinstance(text, str) else None
    if offset is None:
        return None
    same_path: dict[str, bool] = {}

    def at(span: SourceSpan) -> bool:
        found = same_path.get(span.start.path)
        if found is None:
            found = same_path[span.start.path] = Path(span.start.path).resolve(strict=False) == path
        return found and span.start.offset <= offset < span.end.offset

    return at


def _link_at(index: NavigationIndex, at: Callable[[SourceSpan], bool]) -> DefinitionLink | None:
    """The innermost link under the cursor: a field segment inside a dotted name wins over the whole name."""

    return max((link for link in index.definition_links if at(link.reference_span)),
               key=lambda link: link.reference_span.start.offset, default=None)


def _link_subject(
    index: NavigationIndex,
    types: Mapping[SourceSpan, tuple[str, ...]],
    at: Callable[[SourceSpan], bool],
) -> _HoverSubject | None:
    """The definition link under the cursor: its target decides the answer; a binding shows its line.

    The type lines are those of the identifier the link starts (a root part: its whole dotted name); an
    argument keyword's are its parameter's.
    """

    link = _link_at(index, at)
    if link is None:
        return None
    target = dict(index.hover_targets).get(link.definition_span)
    if target is None and link.target_kind == "binding":
        target = HoverTarget("binding", link.canonical_target)
    call = dict(index.call_results).get(link.canonical_target) if link.reference_kind == "procedure-call" else None
    start = link.reference_span.start.offset  # compared first: resolving every typed span's path made hover slow
    typed = link.definition_span if link.reference_kind == "argument-keyword" else next(
        (span for span in types if span.start.offset == start and _start_key(span) == _start_key(link.reference_span)),
        None)
    return None if target is None else (target, call, link.reference_span, link.definition_span, typed)


def _own_name_subject(index: NavigationIndex, at: Callable[[SourceSpan], bool]) -> _HoverSubject | None:
    """A definition's own name under the cursor: what a reference to that definition shows."""

    targets = dict(index.hover_targets)
    found = next(((definition, name) for definition, name in index.own_names
                  if at(name) and definition in targets), None)
    return None if found is None else (targets[found[0]], None, found[1], found[0], found[1])


_TOKEN_TARGET_KINDS = frozenset({"provider", "prompt file", "command"})


def _token_target_subject(index: NavigationIndex, at: Callable[[SourceSpan], bool]) -> _HoverSubject | None:
    """An extern or command name under the cursor with no type of its own (a command name, an extern passed to
    a `Provider` parameter): its target, keyed by the token itself."""

    span = next((span for span, target in index.hover_targets if target.kind in _TOKEN_TARGET_KINDS and at(span)), None)
    return None if span is None else (dict(index.hover_targets)[span], None, span, span, None)


def _typed_subject(
    index: NavigationIndex,
    types: Mapping[SourceSpan, tuple[str, ...]],
    at: Callable[[SourceSpan], bool],
) -> _HoverSubject | None:
    """A typed token no link starts from: an extern name, a binding name, or a form head."""

    token = next((span for span in types if at(span)), None)
    if token is None:
        return None
    target = dict(index.hover_targets).get(token)
    binder = next((link for link in index.definition_links
                   if link.reference_kind == "local-name" and link.definition_span == token), None)
    if target is None and binder is not None:
        target = HoverTarget("binding", binder.canonical_target)
    return target, None, token, token, token


_EXTERN_KINDS = frozenset({"provider", "prompt file"})
_WHOLE_FORM_KINDS = frozenset({"record", "union", "enum", "path", "macro"})  # shown as the form written
_SUMMARY_KINDS = frozenset({"field", "slot"})  # `text` is one line naming the type, shown first as types are


def _render_hover(target: HoverTarget, definition: SourceSpan, call: str | None, source: str, roots: tuple[Path, ...]) -> str:
    """`**kind** name · file:line`, then what is there: authored text as `lisp`, compiler text as `text`."""

    if target.kind == "form":  # a library form's registry text, as at a built-in head
        return target.text
    if target.kind in (*_EXTERN_KINDS, "command"):  # bound in the manifest files: no source span
        return f"**{target.kind}** {_code_span(target.name)}\n\n{_fence('text', target.text)}"
    parts = [_fence("text", target.text)] if target.kind in _SUMMARY_KINDS else []
    parts += [f"**{target.kind}** {_code_span(target.name)} · "
             f"{_code_span(f'{_display_path(definition, roots)}:{definition.start.line}')}"]
    if target.kind == "prompt" and target.template_span is not None:
        parts.append(_fence("lisp", _authored_lines(source, definition.start.offset, target.template_span.start.offset)))
        parts.append(_fence("text", target.text))
    elif target.kind in ("procedure", "workflow"):
        parts.append(_fence("text", target.text if call is None else f"{target.text}\n{call}"))
    elif target.kind in _WHOLE_FORM_KINDS:  # the form alone: not the `)` that closes the file after a last form
        parts.append(_fence("lisp", _authored_lines(source, definition.start.offset, definition.end.offset)))
    elif target.kind != "module":
        line_end = source.find("\n", definition.end.offset)
        parts.append(_fence("lisp", _authored_lines(source, definition.start.offset, len(source) if line_end < 0 else line_end)))
    return "\n\n".join(parts)


def _authored_lines(source: str, start: int, end: int) -> str:
    """The text from the start of the line holding `start` up to `end`, common indentation removed."""

    return textwrap.dedent(source[source.rfind("\n", 0, start) + 1:end].rstrip())


def _display_path(span: SourceSpan, roots: tuple[Path, ...]) -> str:
    path = Path(span.start.path).resolve(strict=False)
    root = next((root for root in roots if path.is_relative_to(root)), None)
    return path.as_posix() if root is None else path.relative_to(root).as_posix()


_HOVER_BLOCK_LINES = 12
_HOVER_BLOCK_CHARACTERS = 800


def _fence(info: str, text: str) -> str:
    """A fenced block longer than any backtick run in `text`, cut to the block limits.

    Whole lines are dropped first; a first line longer than the block itself is cut at the limit and ends in `…`.
    """

    lines = text.split("\n")
    if len(lines) > _HOVER_BLOCK_LINES or len(text) > _HOVER_BLOCK_CHARACTERS:
        kept: list[str] = []
        for item in lines[: _HOVER_BLOCK_LINES - 1]:
            if kept and sum(len(row) + 1 for row in (*kept, item)) > _HOVER_BLOCK_CHARACTERS:
                break
            kept.append(item if len(item) <= _HOVER_BLOCK_CHARACTERS else f"{item[:_HOVER_BLOCK_CHARACTERS]}…")
        dropped = len(lines) - len(kept)
        text = "\n".join((*kept, f"… (+{dropped} lines)") if dropped else kept)
    ticks = "`" * max(3, _longest_backtick_run(text) + 1)
    return f"{ticks}{info}\n{text}\n{ticks}"


def _code_span(text: str) -> str:
    ticks = "`" * (_longest_backtick_run(text) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def _longest_backtick_run(text: str) -> int:
    return max((len(run) for run in re.findall("`+", text)), default=0)


def prompt_tokens_for_document(
    index: NavigationIndex,
    *,
    source_path: str | Path,
) -> tuple[PromptToken, ...]:
    """Return the prompt tokens of one source path in source order."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.prompt_tokens_by_path).get(path, ())


def semantic_tokens_for_document(
    index: NavigationIndex,
    *,
    source_path: str | Path,
) -> tuple[SemanticToken, ...]:
    """Return the coloured names of one source path, prompts included, in source order."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.semantic_tokens_by_path).get(path, ())


_DECLARED = frozenset({"declaration", "definition"})
_SYMBOL_TOKEN_TYPES = {"module": "namespace", "procedure": "function", "workflow": "function"}  # else `type`
_TARGET_TOKEN_TYPES = {
    "procedure": "function", "workflow": "function", "prompt": "macro", "module": "namespace",
    "record": "type", "union": "type", "enum": "type", "path": "type",
}
_TokenKey = tuple[str, int, int]


def _semantic_tokens_by_path(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    prompt_tokens: tuple[tuple[Path, tuple[PromptToken, ...]], ...],
    symbols: tuple[tuple[Path, tuple[NavigationSymbol, ...]], ...],
    links: tuple[DefinitionLink, ...],
    hover_targets: tuple[tuple[SourceSpan, HoverTarget], ...],
    own_names: tuple[tuple[SourceSpan, SourceSpan], ...],
) -> tuple[tuple[Path, tuple[SemanticToken, ...]], ...]:
    """The names of each file, from compiler facts joined by exact span (design, "Highlighting").

    A token is kept only on an original identifier outside any `defmacro` form: an item of an original
    list, or a name of a module or `import` directive, whose span the reader gave. The sources are read in
    order and the first to name an identifier decides; a source that gives one identifier two answers
    leaves it uncoloured. Like the coverage links, a fact that does not join is skipped.
    """

    owners = tuple(owner for compiled in compile_result.compiled_results_by_name.values()
                   for owner in _authored_owners(compiled))
    kinds = _binder_kinds(owners, syntax)
    identifiers = {_start_key(span): span for span, item in syntax.items() if type(item) is SyntaxIdentifier}
    targets = dict(hover_targets)
    sources = (
        _prompt_semantic_tokens(prompt_tokens),
        (SemanticToken(symbol.selection_span, _SYMBOL_TOKEN_TYPES.get(symbol.kind, "type"), _DECLARED)
         for _, rows in symbols for symbol in rows),
        _call_semantic_tokens(owners, links, _callees(compile_result)),
        _binding_semantic_tokens(links, kinds, identifiers, roles=True),
        _type_semantic_tokens(compile_result, syntax),
        _binding_semantic_tokens(links, kinds, identifiers, roles=False),
        (SemanticToken(span, "variable", frozenset({"readonly"}))
         for span, target in hover_targets if target.kind in _EXTERN_KINDS),
        _import_semantic_tokens(links, targets),
        _member_semantic_tokens(syntax, links, own_names, targets),
        _macro_semantic_tokens(compile_result, syntax),
    )
    decided = _first_answers(sources, _placement(compile_result, syntax))
    by_path: dict[str, list[SemanticToken]] = {}
    for key, token in decided.items():
        if token is not None:
            by_path.setdefault(key[0], []).append(token)
    return tuple(
        (Path(path), tuple(sorted(rows, key=lambda row: row.span.start.offset)))
        for path, rows in sorted(by_path.items())
    )


def _placement(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Callable[[SourceSpan], bool]:
    """Whether a span is an original identifier (or directive name) outside every `defmacro` form, or its name."""

    directive_names = _directive_name_spans(compile_result)
    templates = [span for span, item in syntax.items() if _identifier_at(item, 0, "defmacro") is not None]
    macro_names = {name.span for name in (_identifier_at(syntax[span], 1) for span in templates) if name is not None}

    def placed(span: SourceSpan) -> bool:
        original = type(syntax.get(span)) is SyntaxIdentifier or span in directive_names
        return original and (span in macro_names or not any(_holds(template, span) for template in templates))

    return placed


def _first_answers(
    sources: Iterable[Iterable[SemanticToken]],
    placed: Callable[[SourceSpan], bool],
) -> dict[_TokenKey, SemanticToken | None]:
    """The first source to name a placed identifier decides; two answers from that source decide none."""

    decided: dict[_TokenKey, SemanticToken | None] = {}
    for source in sources:
        answers: dict[_TokenKey, set[SemanticToken]] = {}
        for token in source:
            if placed(token.span):
                answers.setdefault(_span_key(token.span), set()).add(token)
        for key, found in answers.items():
            decided.setdefault(key, found.pop() if len(found) == 1 else None)
    return decided


def _directive_name_spans(compile_result: LinkedStage3CompileResult) -> frozenset[SourceSpan]:
    """The reader's spans of each module name, `export` name and `import` module path and `:only` name."""

    spans: set[SourceSpan] = set()
    for source in compile_result.graph.modules_by_name.values():
        syntax_module = source.syntax_module
        if syntax_module.module_directive is not None:
            spans.add(syntax_module.module_directive.name_span)
        if syntax_module.export_directive is not None:
            spans.update(syntax_module.export_directive.name_spans)
        for directive in syntax_module.imports:
            spans.update(directive.only_spans)
            spans.add(directive.module_name_span)
    return frozenset(spans - {None})


def _prompt_semantic_tokens(
    prompt_tokens: tuple[tuple[Path, tuple[PromptToken, ...]], ...],
) -> Iterator[SemanticToken]:
    """The prompt tokens as they were: `macro` or `parameter`, with `prompt`, and `declaration`, `definition`."""

    for _, tokens in prompt_tokens:
        for token in tokens:
            modifiers = frozenset({"prompt"}) | (_DECLARED if token.definition else frozenset())
            yield SemanticToken(token.span, "macro" if token.kind == "prompt" else "parameter", modifiers)


@dataclass(frozen=True, slots=True)
class _Callees:
    """What a call head's token needs of the procedure called.

    `known` holds every typed procedure and workflow; `effectful` those with inferred effects, and each
    generic procedure of which some specialization in the program has effects; `locals_by_call` the
    generated procedure of a `let-proc` local, keyed by the exact span of each call of it.
    """

    known: frozenset[str]
    effectful: frozenset[str]
    locals_by_call: Mapping[_TokenKey, str]


def _callees(compile_result: LinkedStage3CompileResult) -> _Callees:
    known: set[str] = set()
    effectful: set[str] = set()
    locals_by_call: dict[_TokenKey, str] = {}
    for compiled in compile_result.compiled_results_by_name.values():
        for owner in compiled.typed_procedures:
            name = owner.definition.name
            known.add(name)
            if owner.transitive_effect_summary.transitive_effects:
                effectful.update((name, getattr(owner.specialization, "base_name", name)))
            local = owner.definition.generated_local_procedure
            if owner.specialization is None and getattr(local, "generated_name", None) == name:  # lenient join
                locals_by_call.update((_span_key(span), name) for span in local.consumer_proc_ref_spans)
        for owner in compiled.typed_workflows:
            known.add(owner.definition.name)
            if owner.effect_summary.transitive_effects:
                effectful.add(owner.definition.name)
    return _Callees(frozenset(known), frozenset(effectful), locals_by_call)


def _call_semantic_tokens(
    owners: tuple[object, ...],
    links: tuple[DefinitionLink, ...],
    callees: _Callees,
) -> Iterator[SemanticToken]:
    """Call heads (with `effect` when the callee has effects; a role call names its specialization) and proc-refs.

    A call naming no typed procedure (a `let-proc` local's call names `%let-proc-call.NAME`) is joined to
    the local by its exact span; without that join it gets no token.
    """

    def call(span: SourceSpan, callee: str) -> SemanticToken:
        return SemanticToken(span, "function", frozenset({"effect"}) if callee in callees.effectful else frozenset())

    for link in links:
        if link.reference_kind in ("procedure-call", "workflow-call"):
            yield call(link.reference_span, link.canonical_target)
        elif link.reference_kind == "proc-ref":
            yield SemanticToken(link.reference_span, "function")
    for owner in owners:
        for node in walk_expr(owner.typed_body.expr):
            if type(node) is ProcedureCallExpr and not node.expansion_stack and node.authored_callee_span is not None:
                callee = callees.locals_by_call.get(_span_key(node.span), node.callee_name)
                if callee in callees.known:
                    yield call(node.authored_callee_span, callee)


def _binder_kinds(owners: tuple[object, ...], syntax: Mapping[SourceSpan, object]) -> dict[SourceSpan, str]:
    """Each binding name's token type: `parameter`; `function` for a `let*` role (bound to `bind-proc` or a
    `proc-ref`); `variable` for any other `let*`, map, loop or `match` binder."""

    kinds: dict[SourceSpan, str] = {}
    for owner in owners:
        for param in owner.definition.params:
            binder = None if param.expansion_stack else _identifier_at(syntax.get(param.span), 0, param.name)
            if binder is not None:
                kinds[binder.span] = "parameter"
        for node in walk_expr(owner.typed_body.expr):
            roles = {name for name, value in node.bindings if type(value) in (BindProcExpr, ProcRefLiteralExpr)} \
                if type(node) is LetStarExpr else set()
            for binder, _ in _binders(node, syntax):
                if binder is not None:
                    kinds[binder.span] = "function" if binder.resolved_name in roles else "variable"
    return kinds


def _binding_semantic_tokens(
    links: tuple[DefinitionLink, ...],
    kinds: Mapping[SourceSpan, str],
    identifiers: Mapping[tuple[str, int], SourceSpan],
    *,
    roles: bool,
) -> Iterator[SemanticToken]:
    """Binding names (`declaration`, `definition`) and their uses, from the local-name links; roles or the rest.

    A use is the whole identifier its link starts (`plan.steps` for the link of its root `plan`).
    """

    yield from (SemanticToken(span, kind, _DECLARED) for span, kind in kinds.items() if (kind == "function") == roles)
    for link in links:
        kind = kinds.get(link.definition_span) if link.reference_kind == "local-name" else None
        if kind is not None and (kind == "function") == roles:
            yield SemanticToken(identifiers.get(_start_key(link.reference_span), link.reference_span), kind)


def _type_semantic_tokens(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[SemanticToken]:
    """Each written type, built-in ones included; fields only of a record or union written as itself."""

    for compiled in compile_result.compiled_results_by_name.values():
        for type_name, span, _ in _written_types(compiled, keep=lambda definition: _authored_type(definition, syntax)):
            identifier = _type_identifier(syntax, span, type_name)
            if identifier is not None:
                yield SemanticToken(identifier.span, "type")


def _authored_type(definition: object, syntax: Mapping[SourceSpan, object]) -> bool:
    """A record or union written as itself: its span is an original `defrecord`/`defunion` list naming it."""

    head = {RecordDef: "defrecord", UnionDef: "defunion"}.get(type(definition))
    form = syntax.get(definition.span)
    return head is None or (_identifier_at(form, 0, head) is not None
                            and _identifier_at(form, 1, definition.name) is not None)


def _import_semantic_tokens(
    links: tuple[DefinitionLink, ...],
    targets: Mapping[SourceSpan, HoverTarget],
) -> Iterator[SemanticToken]:
    """A module path in `import` is a `namespace`; an `:only` or `export` name has the token type of what it names."""

    for link in links:
        if link.reference_kind not in ("import-name", "export-name"):
            continue
        target = targets.get(link.definition_span)
        token_type = "namespace" if link.target_kind == "module" else _TARGET_TOKEN_TYPES.get(
            None if target is None else target.kind)
        if token_type is not None:
            yield SemanticToken(link.reference_span, token_type)


_MEMBER_TOKEN_TYPES = {"field": "property", "slot": "property", "member": "enumMember"}


def _member_semantic_tokens(
    syntax: Mapping[SourceSpan, object],
    links: tuple[DefinitionLink, ...],
    own_names: tuple[tuple[SourceSpan, SourceSpan], ...],
    targets: Mapping[SourceSpan, HoverTarget],
) -> Iterator[SemanticToken]:
    """Fields, slots, variants and enum members where declared; a variant or member where a link names it.

    A declared name is one hover answers at as a field (a variant's and a `loop-state` seed's included),
    slot or member; a use is the identifier that ends where a `member-name` link ends (`DONE` in a pattern,
    the whole `Pace.FAST`).
    """

    for definition, name in own_names:
        token_type = _MEMBER_TOKEN_TYPES.get(getattr(targets.get(definition), "kind", None))
        if token_type is not None:
            yield SemanticToken(name, token_type, _DECLARED)
    ends = {(key[0], span.end.offset): span for key, span in (
        (_start_key(span), span) for span, item in syntax.items() if type(item) is SyntaxIdentifier)}
    for link in links:
        if link.reference_kind == "member-name":
            span = link.reference_span
            yield SemanticToken(ends.get((_start_key(span)[0], span.end.offset), span), "enumMember")


def _macro_semantic_tokens(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[SemanticToken]:
    """Each `defmacro` name, from each module's macro catalog; each macro call head, from the expansion frames.

    A head the syntax file colours as a registered form (`review-revise-loop`) gets no token.
    """

    for source in compile_result.graph.modules_by_name.values():
        for name, macro in collect_macro_catalog(source.syntax_module).definitions_by_name.items():
            identifier = _identifier_at(syntax.get(macro.span), 1, name)
            if identifier is not None:
                yield SemanticToken(identifier.span, "macro", _DECLARED)
    for frame in _expansion_frames(compile_result):
        head = _identifier_at(syntax.get(frame.call_span), 0, frame.macro_name)
        if head is not None and head_group(frame.macro_name) is None:
            yield SemanticToken(head.span, "macro")


def _macro_call_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """Each macro call head to the `defmacro` it calls, both from the expansion frames: the module's own macro,
    an imported one, a library form called as a macro, under any spelling the import allows. A head inside a
    `defmacro` or inside another macro call's arguments gets none."""

    frames = _expansion_frames(compile_result)
    placed = _placement(compile_result, syntax)
    for frame in frames:
        head = _identifier_at(syntax.get(frame.call_span), 0)
        if head is None or not placed(head.span) or type(syntax.get(frame.definition_span)) is not SyntaxList:
            continue
        if not any(other.call_span != frame.call_span and _holds(other.call_span, head.span) for other in frames):
            yield DefinitionLink("macro-call", head.span, frame.macro_name, "macro", frame.definition_span)


def _expansion_frames(compile_result: LinkedStage3CompileResult) -> set[ExpansionFrame]:
    """The macro-expansion frames on the definitions and on the nodes of the unspecialized bodies."""

    stacks: list[tuple] = []
    for compiled in compile_result.compiled_results_by_name.values():
        stacks.extend(getattr(definition, "expansion_stack", ()) for definition in compiled.module.definitions)
        for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
            if owner.specialization is None:
                stacks.extend(getattr(node, "expansion_stack", ()) for node in walk_expr(owner.typed_body.expr))
    return {frame for stack in stacks for frame in stack or () if type(frame) is ExpansionFrame}


def _prompt_tokens_by_path(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> tuple[tuple[Path, tuple[PromptToken, ...]], ...]:
    """Join retained prompt facts to original syntax by exact span.

    A fact without an exact original-syntax match is skipped, never raised:
    tokens are presentation and must not fail the navigation index.
    """

    specializations = _prompt_specializations(compile_result)
    tokens: set[PromptToken] = set()
    for compiled in compile_result.compiled_results_by_name.values():
        tokens.update(_prompt_definition_tokens(compiled.prompt_catalog, syntax))
        externs = compiled.extern_environment.bindings_by_name
        for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
            for node in walk_expr(owner.typed_body.expr):
                if type(node) is ProcedureCallExpr:
                    tokens.update(_call_site_prompt_tokens(node, syntax, specializations, compiled.prompt_catalog))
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


def _member_names(module: object, syntax: Mapping[SourceSpan, object]) -> Iterator[tuple[SourceSpan, SourceSpan]]:
    """Each record field's, union variant's and variant field's declaration with its name; an enum value is its own name."""

    for definition in module.definitions:
        yield from _list_names(definition.fields if type(definition) is RecordDef else (), syntax)
        yield from _list_names(definition.variants if type(definition) is UnionDef else (), syntax)
        for variant in definition.variants if type(definition) is UnionDef else ():
            yield from _list_names(variant.fields, syntax)
        yield from ((value.span, value.span) for value in (definition.values if type(definition) is EnumDef else ())
                    if _named_identifier(syntax, value.span, value.name) is not None)


def _list_names(items: Iterable[object], syntax: Mapping[SourceSpan, object]) -> Iterator[tuple[SourceSpan, SourceSpan]]:
    """Each item declared as `(name …)` with the span of that first identifier."""

    for item in items:
        name = _identifier_at(syntax.get(item.span), 0, item.name)
        if name is not None:
            yield item.span, name.span


def _prompt_definition_tokens(catalog: object, syntax: Mapping[SourceSpan, object]) -> tuple[PromptToken, ...]:
    return tuple(PromptToken(name.span, "prompt", True) for _, name in _prompt_names(catalog, syntax))


def _prompt_names(catalog: object, syntax: Mapping[SourceSpan, object]) -> Iterator[tuple[object, SyntaxIdentifier]]:
    """Each unexpanded `defprompt` declaration of a catalog with the identifier naming it."""

    for definition in catalog.definitions_by_name.values() if isinstance(catalog, PromptCatalog) else ():
        declaration = definition.declaration
        form = syntax.get(declaration.span)
        name = _identifier_at(form, 1, declaration.name)
        if not declaration.expansion_stack and _identifier_at(form, 0, "defprompt") and name is not None:
            yield declaration, name


def _prompt_reference_token(
    node: object,
    syntax: Mapping[SourceSpan, object],
    externs: Mapping[str, object],
) -> PromptToken | None:
    """The head of an application, or an extern prompt name, held by `node`."""

    operand = _prompt_operand(node)
    if getattr(operand, "expansion_stack", ()):
        return None
    target = None
    if type(operand) is PromptApplicationExpr:
        head = _identifier_at(syntax.get(operand.span), 0)
        declaration = operand.prompt.declaration
        target = None if declaration.expansion_stack else declaration.span
    elif type(operand) is NameExpr and operand is not node and isinstance(
        externs.get(operand.name), PromptExtern
    ):
        head = _named_identifier(syntax, operand.span, operand.name)
    else:
        return None
    return None if head is None else PromptToken(head.span, "prompt", False, target)


def _prompt_operand(node: object) -> object:
    """The prompt a `provider-result` or a `request-input` question holds; any other node itself."""

    if type(node) is ProviderResultExpr:
        return node.prompt
    if type(node) is RequestInputExpr:
        return node.question
    return node


def _call_site_prompt_tokens(
    call: ProcedureCallExpr,
    syntax: Mapping[SourceSpan, object],
    specializations: Mapping[str, object],
    catalog: object = None,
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
    bound = {bound.prompt.qualified_name: bound.prompt.declaration for bound in prompts}
    return tuple(PromptToken(head.span, "prompt", False, _bound_prompt_target(head, catalog, bound)) for head in heads)


def _bound_prompt_target(head: SyntaxIdentifier, catalog: object, bound: Mapping[str, object]) -> SourceSpan | None:
    """The `defprompt` a call's prompt argument names: resolved by the caller's catalog, one of the bound prompts."""

    resolved = catalog.resolve(head.resolved_name) if isinstance(catalog, PromptCatalog) else None
    declaration = None if resolved is None else bound.get(resolved.qualified_name)
    return None if declaration is None or declaration.expansion_stack else declaration.span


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


def _coverage_links(
    compile_result: LinkedStage3CompileResult,
    prompt_tokens: tuple[tuple[Path, tuple[PromptToken, ...]], ...],
    syntax: Mapping[SourceSpan, object],
) -> tuple[DefinitionLink, ...]:
    """Links for prompt references, type names, local names, imports and exports (plans 2026-11-29, 2026-11-30).

    Each joins a compiler fact by exact span to an original identifier. Unlike the L5 rows these are
    lenient: a fact that does not join is skipped, and a token given two different targets gets none.
    """

    keywords = _keywords_before(syntax)
    candidates = [
        DefinitionLink("prompt-reference", token.span, "prompt", "prompt", token.target)
        for _, tokens in prompt_tokens for token in tokens
        if token.kind == "prompt" and not token.definition and token.target is not None
    ]
    candidates.extend(_type_name_links(compile_result, syntax))
    candidates.extend(_local_name_links(compile_result, syntax))
    candidates.extend(_import_links(compile_result))
    candidates.extend(_export_links(compile_result))
    candidates.extend(_field_links(compile_result, syntax, keywords))
    candidates.extend(_keyword_links(compile_result, syntax, keywords))
    candidates.extend(_member_links(compile_result, syntax))
    candidates.extend(_constructor_links_without_rows(compile_result, syntax, keywords))
    candidates.extend(_macro_call_links(compile_result, syntax))
    targets: dict[tuple[str, int, int], set[SourceSpan]] = {}
    for link in candidates:
        targets.setdefault(_span_key(link.reference_span), set()).add(link.definition_span)
    unique: dict[tuple[str, int, int], DefinitionLink] = {}
    for link in candidates:
        if len(targets[_span_key(link.reference_span)]) == 1:
            unique.setdefault(_span_key(link.reference_span), link)
    return tuple(unique.values())


def _field_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    keywords: Mapping[SourceSpan, SyntaxKeyword],
) -> Iterator[DefinitionLink]:
    """A field after a dot, or as a `record`, `variant` or `loop-state :like` keyword, to its declaration.

    The type of the typechecker's row decides the fields: for `plan.steps` the row of the base `plan` gives
    the record of `steps`, and each field type the next. A record is an authored one, or the record the
    compiler made for a `loop-state` seed (its fields are the seed's); a `match` binder's type is its
    variant. `:like` names no field. A dotted name is also read from the walk of the body: the one written
    as `:on-exhausted` has no field-access row, only rows of its base.
    """

    seeds = _loop_state_seeds(compile_result)
    for compiled in compile_result.compiled_results_by_name.values():
        for owner in _authored_owners(compiled):
            rows = owner.typed_body.expression_types
            typed = {id(node): type_ref for node, type_ref, _ in rows}
            for node in (*(node for node, _, _ in rows), *walk_expr(owner.typed_body.expr)):
                if type(node) is FieldAccessExpr:
                    yield from _segment_links(node, typed.get(id(node.base)), syntax, seeds)
            for node, type_ref, _ in rows:
                if type(node) in (RecordExpr, LoopStateUpdateExpr):
                    values = node.fields if type(node) is RecordExpr else node.overrides
                    yield from _keyword_field_links(values, _field_owner(type_ref, syntax, seeds), keywords, syntax)
                elif type(node) is UnionVariantExpr:
                    yield from _keyword_field_links(node.fields, _variant_owner(type_ref, node.variant_name),
                                                    keywords, syntax)


_CONSTRUCTORS = (RecordExpr, UnionVariantExpr)


def _constructor_links_without_rows(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    keywords: Mapping[SourceSpan, SyntaxKeyword],
) -> Iterator[DefinitionLink]:
    """The variant name and field keywords of a `record` or `variant` the typechecker kept no row for (one
    written as `:on-exhausted`, or as another constructor's field value), as for a row-typed one.

    The type is resolved from the name written, by the module's own type environment with the owner's type
    parameters in scope; a name the environment does not resolve is skipped.
    """

    seeds = _loop_state_seeds(compile_result)
    for module_name, compiled in compile_result.compiled_results_by_name.items():
        environment = linked_module_type_environment(compile_result, module_name)
        for owner in _authored_owners(compiled):
            rowed = {node.span for node, _, _ in owner.typed_body.expression_types if type(node) in _CONSTRUCTORS}
            params = frozenset(param.name for param in getattr(owner.definition, "type_params", ()))
            for node in walk_expr(owner.typed_body.expr):
                if type(node) in _CONSTRUCTORS and node.span not in rowed and not node.expansion_stack:
                    type_ref = _resolved_type_name(environment, node.type_name, node.span, params)
                    yield from _constructor_links(node, type_ref, syntax, keywords, seeds)


def _resolved_type_name(environment: object, type_name: str, span: SourceSpan, params: frozenset[str]) -> object:
    """The type a module's environment resolves a written name to, or None where it refuses it."""

    try:
        return environment.resolve_type(type_name, span=span, form_path=(), local_type_params=params,
                                        prompt_parameter=True)
    except LispFrontendCompileError:
        return None


def _constructor_links(
    node: RecordExpr | UnionVariantExpr,
    type_ref: object,
    syntax: Mapping[SourceSpan, object],
    keywords: Mapping[SourceSpan, SyntaxKeyword],
    seeds: Mapping[SourceSpan, tuple[LoopStateField, ...]],
) -> Iterator[DefinitionLink]:
    """A constructor's field keywords to their declarations and, for a `variant`, its variant name."""

    if type(node) is RecordExpr:
        yield from _keyword_field_links(node.fields, _field_owner(type_ref, syntax, seeds), keywords, syntax)
        return
    yield from _keyword_field_links(node.fields, _variant_owner(type_ref, node.variant_name), keywords, syntax)
    yield from _variant_link(_identifier_at(syntax.get(node.span), 2, node.variant_name), type_ref, syntax)


# The canonical prefix of a type's fields and each field's declaration span by name.
_FieldOwner = tuple[str, Mapping[str, SourceSpan]]


def _loop_state_seeds(compile_result: LinkedStage3CompileResult) -> dict[SourceSpan, tuple[LoopStateField, ...]]:
    """The fields of each `loop-state` seed form of an authored body, by the span of the form.

    The record the compiler makes for a seed has the seed's span, and its fields have it too; the seed's
    own fields keep their `(name Type value)` spans.
    """

    return {node.span: node.fields
            for compiled in compile_result.compiled_results_by_name.values()
            for owner in _authored_owners(compiled)
            for node in walk_expr(owner.typed_body.expr)
            if type(node) is LoopStateSeedExpr and not node.expansion_stack}


def _field_owner(
    type_ref: object,
    syntax: Mapping[SourceSpan, object],
    seeds: Mapping[SourceSpan, tuple[LoopStateField, ...]],
) -> _FieldOwner | None:
    """The fields read from a type: an authored record's, a `loop-state` seed's, a matched variant's.

    A variant counts only where it is written as `(NAME …)`: a variant the compiler built from a `:where`
    constraint of a `:forall` union parameter has the constraint's span and no `defunion` to go to.
    """

    if isinstance(type_ref, VariantCaseTypeRef):
        if _identifier_at(syntax.get(type_ref.definition.span), 0, type_ref.variant_name) is None:
            return None
        return (f"{type_ref.union_name.rpartition('::')[2]}.{type_ref.variant_name}",
                {item.name: item.span for item in type_ref.definition.fields})
    if not isinstance(type_ref, RecordTypeRef):
        return None
    record = type_ref.definition
    if record.span in seeds:
        return "loop-state", {item.name: item.span for item in seeds[record.span]}
    return (record.name, {item.name: item.span for item in record.fields}) if _authored_type(record, syntax) else None


def _variant_owner(union: object, variant_name: str) -> _FieldOwner | None:
    """The fields of variant `variant_name` of a union type."""

    variant = next((item for item in union.definition.variants if item.name == variant_name), None) \
        if isinstance(union, UnionTypeRef) else None
    return None if variant is None else (
        f"{union.definition.name}.{variant_name}", {item.name: item.span for item in variant.fields})


def _field_type(type_ref: object, name: str) -> object:
    """The type of field `name` of a record or a matched variant, if known."""

    if isinstance(type_ref, RecordTypeRef):
        return type_ref.field_types.get(name)
    return (type_ref.field_types or {}).get(name) if isinstance(type_ref, VariantCaseTypeRef) else None


def _segment_links(
    node: FieldAccessExpr,
    type_ref: object,
    syntax: Mapping[SourceSpan, object],
    seeds: Mapping[SourceSpan, tuple[LoopStateField, ...]],
) -> Iterator[DefinitionLink]:
    """Each field segment of a dotted identifier, while the type it is read from has fields (`_field_owner`)."""

    item = syntax.get(node.span)
    if type(item) is not SyntaxIdentifier or item.resolved_name != ".".join((node.base.name, *node.fields)):
        return
    for name, span in zip(node.fields, _segments(item)[1:]):
        link = _field_link(span, _field_owner(type_ref, syntax, seeds), name, syntax)
        if link is not None:
            yield link
        type_ref = _field_type(type_ref, name)


def _keyword_field_links(
    values: tuple[tuple[str, object], ...],
    owner: _FieldOwner | None,
    keywords: Mapping[SourceSpan, SyntaxKeyword],
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """Each `:name value` of a constructor to the field `name`, the keyword joined by its value's exact span."""

    for name, value in values:
        keyword = keywords.get(value.span)
        link = None if keyword is None or keyword.value != f":{name}" else _field_link(keyword.span, owner, name, syntax)
        if link is not None:
            yield link


def _field_link(
    span: SourceSpan, owner: _FieldOwner | None, name: str, syntax: Mapping[SourceSpan, object]
) -> DefinitionLink | None:
    """A link to field `name` of a type's fields, when the field's own name joins the reader's syntax."""

    declaration = None if owner is None else owner[1].get(name)
    if declaration is None or _identifier_at(syntax.get(declaration), 0, name) is None:
        return None
    return DefinitionLink("field-name", span, f"{owner[0]}.{name}", "field", declaration)


def _segments(identifier: SyntaxIdentifier) -> tuple[SourceSpan, ...]:
    """The span of each dot-separated part of an identifier, from its own text and span."""

    text, start = identifier.display_name, identifier.span.start
    if identifier.span.end.offset - start.offset != len(text) or identifier.span.end.line != start.line:
        return ()
    spans, column = [], 0
    for part in text.split("."):
        spans.append(SourceSpan(
            SourcePosition(start.path, start.line, start.column + column, start.offset + column),
            SourcePosition(start.path, start.line, start.column + column + len(part), start.offset + column + len(part)),
        ))
        column += len(part) + 1
    return tuple(spans)


def _keyword_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    keywords: Mapping[SourceSpan, SyntaxKeyword],
) -> Iterator[DefinitionLink]:
    """A prompt fill keyword to its slot; a `bind-proc` or workflow `call` keyword to the parameter it binds."""

    specializations = _prompt_specializations(compile_result)
    callables = {**_procedure_definitions(compile_result), **{
        name: definition for compiled in compile_result.compiled_results_by_name.values()
        for name, definition in compiled.workflow_catalog.definitions_by_name.items()}}
    for compiled in compile_result.compiled_results_by_name.values():
        for owner in _authored_owners(compiled):
            for node in walk_expr(owner.typed_body.expr):
                if getattr(node, "expansion_stack", ()):
                    continue
                for name, value_span, declaration in _fills(node, specializations):
                    yield from _slot_links(name, keywords.get(value_span), declaration, syntax)
                yield from _argument_links(node, keywords, callables, syntax)


def _fills(node: object, specializations: Mapping[str, object]) -> Iterator[tuple[str, SourceSpan, object]]:
    """`(fill name, value span, prompt declaration)` of a prompt application, or of the fill operands of a call.

    A call of a prompt specialization passes the fill values of its prompt arguments last, in the order of
    the bound prompts' fills (`prompt_values.bind_compile_time_arguments`).
    """

    operand = _prompt_operand(node)
    if type(operand) is PromptApplicationExpr and not operand.expansion_stack:
        yield from ((fill.name, fill.span, operand.prompt.declaration) for fill in operand.fills)
    specialization = specializations.get(node.callee_name) if type(node) is ProcedureCallExpr else None
    if specialization is None:
        return
    fills = [(fill.name, bound.prompt.declaration) for bound in specialization.prompt_bindings.values()
             if hasattr(bound, "prompt") for fill in bound.fills]
    if 0 < len(fills) <= len(node.args):
        yield from ((name, value.span, declaration)
                    for (name, declaration), value in zip(fills, node.args[len(node.args) - len(fills):]))


def _slot_links(
    name: str,
    keyword: SyntaxKeyword | None,
    declaration: object,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """The fill keyword written before a fill's value to the slot of that name in its `defprompt`."""

    slot = next((slot for slot in declaration.slots if slot.name == name), None)
    if keyword is None or keyword.value != f":{name}" or slot is None or declaration.expansion_stack \
            or _identifier_at(syntax.get(slot.span), 0, name) is None:
        return
    yield DefinitionLink("fill-keyword", keyword.span, f"{declaration.name}:{name}", "slot", slot.span)


def _argument_links(
    node: object,
    keywords: Mapping[SourceSpan, SyntaxKeyword],
    callables: Mapping[str, object],
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """Each keyword of `(bind-proc (proc-ref p) :name v)` or `(call w :name v)` to that parameter's binding name."""

    callee, pairs = _argument_keywords(node, keywords)
    params = {param.name: param for param in getattr(callables.get(callee), "params", ()) if not param.expansion_stack}
    for name, span in pairs:
        binder = _identifier_at(syntax.get(params[name].span), 0, name) if name in params else None
        if binder is not None:
            yield DefinitionLink("argument-keyword", span, name, "binding", binder.span)


def _argument_keywords(
    node: object,
    keywords: Mapping[SourceSpan, SyntaxKeyword],
) -> tuple[str | None, list[tuple[str, SourceSpan]]]:
    """The callee and `(parameter, keyword span)` pairs of a `bind-proc` of a `proc-ref` or a workflow `call`.

    `bind-proc` keeps each keyword's span; a `call` keyword is joined by its value's exact span.
    """

    if type(node) is BindProcExpr and type(node.base_expr) is ProcRefLiteralExpr:
        return node.base_expr.target_name, [(binding.name, binding.keyword_span) for binding in node.bindings
                                            if not binding.keyword_expansion_stack]
    if type(node) is CallExpr:
        found = [(name, keywords.get(value.span)) for name, value in node.bindings]
        return node.callee_name, [(name, keyword.span) for name, keyword in found
                                  if keyword is not None and keyword.value == f":{name}"]
    return None, []


def _member_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """A variant in a `match` pattern or a `variant` form, and the member of `Enum.MEMBER`, to its declaration.

    The union or enum is the type of the typechecker's row: of the `match` subject, of the form itself. The
    type environment keys enum ownership by its own type objects, so an enum member's row type is matched to
    the environment's entry under the row type's own name (canonical for an imported enum).
    """

    for module_name, compiled in compile_result.compiled_results_by_name.items():
        environment = linked_module_type_environment(compile_result, module_name)
        for owner in _authored_owners(compiled):
            rows = owner.typed_body.expression_types
            typed = {id(node): type_ref for node, type_ref, _ in rows}
            for node, type_ref, _ in rows:
                if type(node) is MatchExpr:
                    yield from (link for arm in node.arms for link in _variant_link(
                        _pattern_variant(syntax.get(arm.span), arm.variant_name), typed.get(id(node.subject)), syntax))
                elif type(node) is UnionVariantExpr:
                    yield from _variant_link(_identifier_at(syntax.get(node.span), 2, node.variant_name), type_ref, syntax)
                elif type(node) is EnumMemberExpr:
                    enum = environment.retained_type_ref(type_ref.name)  # the row's type, by its canonical name
                    enum = _enum_definition(enum, environment, compile_result) if enum == type_ref else None
                    yield from _enum_member_link(node, enum, syntax)


def _pattern_variant(arm: object, name: str) -> SyntaxIdentifier | None:
    """The variant name of a `match` arm `((VARIANT binder) body)`."""

    return _identifier_at(arm.items[0], 0, name) if type(arm) is SyntaxList and arm.items else None


def _variant_link(
    identifier: SyntaxIdentifier | None,
    union: object,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """An identifier naming a variant of an authored union type to that variant's declaration."""

    if identifier is None or not isinstance(union, UnionTypeRef) or not _authored_type(union.definition, syntax):
        return
    name = identifier.resolved_name
    variant = next((item for item in union.definition.variants if item.name == name), None)
    if variant is not None and _identifier_at(syntax.get(variant.span), 0, name) is not None:
        yield DefinitionLink("member-name", identifier.span, f"{union.definition.name}.{name}", "member", variant.span)


def _enum_member_link(
    node: EnumMemberExpr,
    enum: EnumDef | None,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """The member segment of `Enum.MEMBER` to the value in its `defenum`."""

    item = syntax.get(node.span)
    value = None if enum is None else next((value for value in enum.values if value.name == node.member_name), None)
    if type(item) is not SyntaxIdentifier or item.resolved_name != node.name or value is None \
            or _named_identifier(syntax, value.span, value.name) is None:
        return
    segments = _segments(item)
    if len(segments) == 2:
        yield DefinitionLink("member-name", segments[1], node.name, "member", value.span)


def _keywords_before(syntax: Mapping[SourceSpan, object]) -> dict[SourceSpan, SyntaxKeyword]:
    """The keyword written just before each item of an original list, keyed by that item's span."""

    return {item.span: keyword for form in syntax.values() if type(form) is SyntaxList
            for keyword, item in zip(form.items, form.items[1:]) if type(keyword) is SyntaxKeyword}


def _start_key(span: SourceSpan) -> tuple[str, int]:
    return Path(span.start.path).resolve(strict=False).as_posix(), span.start.offset


def _span_key(span: SourceSpan) -> tuple[str, int, int]:
    return (Path(span.start.path).resolve(strict=False).as_posix(), span.start.offset, span.end.offset)


def _authored_owners(compiled: object) -> Iterator[object]:
    """Typed procedures and workflows written by the author, `let-proc` locals included: not specialized or expanded."""

    for owner in (*compiled.typed_procedures, *compiled.typed_workflows):
        if owner.specialization is None and not owner.definition.expansion_stack:
            yield owner


def _type_name_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """A written type name to its record, union, enum or path definition, resolved by the module's type environment."""

    for module_name, compiled in compile_result.compiled_results_by_name.items():
        source = compile_result.graph.modules_by_name.get(module_name)
        if source is None:
            continue
        path = source.path.resolve(strict=False)
        environment = linked_module_type_environment(compile_result, module_name)
        for type_name, span, type_params in _written_types(compiled):
            identifier = _type_identifier(syntax, span, type_name)
            if identifier is None or Path(span.start.path).resolve(strict=False) != path:
                continue
            type_ref = _resolved_type_name(environment, type_name, span, type_params)
            if type_ref is None:
                continue
            spans = _nominal_definition_spans(type_ref, environment, compile_result)
            if len(spans) == 1:
                yield DefinitionLink("type-name", identifier.span, type_name, "type", spans.pop())


def _written_types(
    compiled: object,
    keep: Callable[[object], bool] = lambda definition: True,
) -> Iterator[tuple[str, SourceSpan, frozenset[str]]]:
    """Each `(type name, span, type parameters in scope)` the compiler kept for one module.

    `keep` selects the module definitions whose field types are read.
    """

    for definition in compiled.module.definitions:
        if not keep(definition):
            continue
        if type(definition) is RecordDef:
            yield from ((item.type_name, item.span, frozenset()) for item in definition.fields)
        elif type(definition) is UnionDef:
            params = frozenset(getattr(definition, "type_params", ()))
            yield from ((item.type_name, item.span, params) for variant in definition.variants
                        for item in variant.fields)
    for owner in _authored_owners(compiled):
        yield from _owner_types(owner)
    yield from _prompt_types(compiled.prompt_catalog)


def _prompt_types(catalog: object) -> Iterator[tuple[str, SourceSpan, frozenset[str]]]:
    """The result and slot types of each authored `defprompt` (imported ones are filtered by path later)."""

    for prompt in catalog.definitions_by_name.values() if isinstance(catalog, PromptCatalog) else ():
        declaration = prompt.declaration
        if not declaration.expansion_stack:
            yield declaration.return_spec.type_name, declaration.return_spec.span, frozenset()
            yield from ((slot.refinement_type_name, slot.span, frozenset()) for slot in declaration.slots
                        if slot.refinement_type_name is not None)


def _owner_types(owner: object) -> Iterator[tuple[str, SourceSpan, frozenset[str]]]:
    """The types of a procedure's or workflow's parameters and result, and those written in its body (a
    `loop-state` seed's field types included, each at its field's `(name Type value)` span)."""

    definition = owner.definition
    params = frozenset(param.name for param in getattr(definition, "type_params", ()))
    yield from ((param.type_name, param.span, params) for param in definition.params)
    if definition.return_spec is not None:
        yield definition.return_spec.type_name, definition.return_spec.span, params
    for node in walk_expr(owner.typed_body.expr):
        if getattr(node, "expansion_stack", ()):
            continue
        if isinstance(getattr(node, "type_name", None), str):
            yield node.type_name, node.span, params
        if isinstance(getattr(node, "return_spec", None), ReturnSpec):
            yield node.return_spec.type_name, node.return_spec.span, params
        if type(node) is LoopStateSeedExpr:
            yield from ((item.type_name, item.span, params) for item in node.fields)


def _type_identifier(syntax: Mapping[SourceSpan, object], span: SourceSpan, type_name: str) -> SyntaxIdentifier | None:
    """The identifier spelling `type_name` at `span`, or the one such item after the head of the list at `span`."""

    form = syntax.get(span)
    if type(form) is SyntaxIdentifier:
        return form if form.resolved_name == type_name else None
    if type(form) is not SyntaxList:
        return None
    found = [item for item in form.items[1:] if type(item) is SyntaxIdentifier and item.resolved_name == type_name]
    return found[0] if len(found) == 1 else None


def _nominal_definition_spans(
    type_ref: object,
    environment: object,
    compile_result: LinkedStage3CompileResult,
) -> set[SourceSpan]:
    """The definition spans of the records, unions, enums and paths a resolved type is built from."""

    if isinstance(type_ref, (RecordTypeRef, UnionTypeRef, PathTypeRef)):
        spans = {type_ref.definition.span}
        for argument in getattr(type_ref, "type_args", ()):
            spans |= _nominal_definition_spans(argument, environment, compile_result)
        return spans
    if isinstance(type_ref, (ListTypeRef, OptionalTypeRef, PromptTypeRef)):
        return _nominal_definition_spans(type_ref.item_type_ref, environment, compile_result)
    if isinstance(type_ref, MapTypeRef):
        return (_nominal_definition_spans(type_ref.key_type_ref, environment, compile_result)
                | _nominal_definition_spans(type_ref.value_type_ref, environment, compile_result))
    enum = _enum_definition(type_ref, environment, compile_result)
    return set() if enum is None else {enum.span}


def _enum_definition(type_ref: object, environment: object, compile_result: LinkedStage3CompileResult) -> EnumDef | None:
    """The `defenum` an enum type was declared by, from the type environment's declaring module and name."""

    if not isinstance(type_ref, PrimitiveTypeRef) or not type_ref.allowed_values:
        return None
    owner = compile_result.compiled_results_by_name.get(environment.declaring_module(type_ref))
    name = environment.declaring_name(type_ref)
    return next((definition for definition in (owner.module.definitions if owner is not None else ())
                 if type(definition) is EnumDef and definition.name == name), None)


def _local_name_links(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """Each use of a parameter or a local binder to its binding name, scoped by the compiler's traversal."""

    for compiled in compile_result.compiled_results_by_name.values():
        for owner in _authored_owners(compiled):
            body = owner.typed_body.expr
            for param in owner.definition.params:
                binder = None if param.expansion_stack else _identifier_at(syntax.get(param.span), 0, param.name)
                yield from _uses(binder, (body,), syntax)
            for node in walk_expr(body):
                for binder, scope in _binders(node, syntax):
                    yield from _uses(binder, scope, syntax)


def _binders(node: object, syntax: Mapping[SourceSpan, object]) -> Iterator[tuple[SyntaxIdentifier | None, tuple]]:
    """Each binder a typed node introduces, joined to its original name, with the expressions it scopes over."""

    if getattr(node, "expansion_stack", ()):
        return
    if type(node) is LetStarExpr:
        yield from _let_binders(node, syntax)
    elif type(node) in (ListMapExpr, ListMapEffectExpr):
        yield _binding_heads(syntax.get(node.span)).get(node.binder_name), (node.body_expr,)
    elif type(node) is NamedParallelExpr:
        form = syntax.get(node.span)
        branches = form.items[1] if type(form) is SyntaxList and len(form.items) > 1 else None
        if type(branches) is SyntaxList and len(branches.items) == len(node.branches):
            for branch, branch_form in zip(node.branches, branches.items, strict=True):
                yield _identifier_at(branch_form, 0, branch.name), (node.join_expr,)
    elif type(node) is LoopRecurExpr:  # `:on-exhausted` is in the binder's scope (specification §13)
        scope = (node.body_expr,) if node.on_exhausted_result_expr is None else (
            node.body_expr, node.on_exhausted_result_expr)
        yield _loop_binder(node, syntax.get(node.span)), scope
    elif type(node) is MatchExpr:
        for arm in node.arms:
            pattern = syntax.get(arm.span)
            pattern = pattern.items[0] if type(pattern) is SyntaxList and pattern.items else None
            yield _identifier_at(pattern, 1, arm.binding_name), (arm.body,)


def _let_binders(node: LetStarExpr, syntax: Mapping[SourceSpan, object]) -> Iterator[tuple]:
    """Each `let*` binding scopes over the later bindings and the body, up to a rebinding of its name."""

    heads = _binding_heads(syntax.get(node.span))
    names = [name for name, _ in node.bindings]
    for index, name in enumerate(names):
        later = [expr for _, expr in node.bindings[index + 1:]]
        if name in names[index + 1:]:
            yield heads.get(name), tuple(later[: names.index(name, index + 1) - index])
        else:
            yield heads.get(name), (*later, node.body)


def _loop_binder(node: LoopRecurExpr, form: object) -> SyntaxIdentifier | None:
    """The binder of `(loop/recur ((name init)) …)`, or of the `:state` form's `(fn (name) …)`."""

    binder = _binding_heads(form).get(node.binding_name)
    if binder is not None or type(form) is not SyntaxList:
        return binder
    functions = [item for item in form.items if _identifier_at(item, 0, "fn") is not None and len(item.items) > 1]
    return _identifier_at(functions[0].items[1], 0, node.binding_name) if len(functions) == 1 else None


def _binding_heads(form: object) -> dict[str, SyntaxIdentifier]:
    """In `(head ((name expr) …) …)`, each binding name written once."""

    if type(form) is not SyntaxList or len(form.items) < 2 or type(form.items[1]) is not SyntaxList:
        return {}
    heads = [_identifier_at(item, 0) for item in form.items[1].items]
    names = [head.resolved_name for head in heads if head is not None]
    return {head.resolved_name: head for head in heads if head is not None and names.count(head.resolved_name) == 1}


def _uses(
    binder: SyntaxIdentifier | None,
    scope: tuple,
    syntax: Mapping[SourceSpan, object],
) -> Iterator[DefinitionLink]:
    """Each original identifier naming `binder` free in `scope`; of a dotted access, its root part is the use."""

    if binder is None:
        return
    name = binder.resolved_name
    found: list[SyntaxIdentifier] = []

    def on_name(expr: NameExpr) -> NameExpr:
        item = syntax.get(expr.span)
        if expr.name == name and not expr.expansion_stack and type(item) is SyntaxIdentifier \
                and item is not binder and item.resolved_name.split(".")[0] == name:
            found.append(item)
        return expr

    for expr in scope:
        map_expr(expr, on_name)
    for item in found:
        span = item.span if "." not in item.display_name else next(iter(_segments(item)), None)
        if span is not None:
            yield DefinitionLink("local-name", span, name, "binding", binder.span)


def _import_links(compile_result: LinkedStage3CompileResult) -> Iterator[DefinitionLink]:
    """The module path of an `import` to its file, and each `:only` name to the exported definition."""

    macros = _macro_spans(compile_result)
    for compiled in compile_result.compiled_results_by_name.values():
        for directive in compiled.module.imports:
            imported = compile_result.compiled_results_by_name.get(directive.module_name)
            surface = compile_result.graph.export_surfaces_by_name.get(directive.module_name)
            if imported is None or surface is None or directive.module_name_span is None:
                continue
            yield DefinitionLink(
                "import-name", directive.module_name_span, directive.module_name, "module", imported.module.span
            )
            for name, span in zip(directive.only, directive.only_spans, strict=True):
                binding = surface.binding_for(name)
                target = None if binding is None else _exported_definition_span(imported, binding, macros)
                if target is not None:
                    yield DefinitionLink("import-name", span, binding.canonical_name, "export", target)


def _export_links(compile_result: LinkedStage3CompileResult) -> Iterator[DefinitionLink]:
    """Each name of a module's `export` to the definition it exports, by `ExportDirective.name_spans`."""

    macros = _macro_spans(compile_result)
    for module_name, source in compile_result.graph.modules_by_name.items():
        compiled = compile_result.compiled_results_by_name.get(module_name)
        surface = compile_result.graph.export_surfaces_by_name.get(module_name)
        directive = source.syntax_module.export_directive
        if compiled is None or surface is None or directive is None:
            continue
        for name, span in zip(directive.names, directive.name_spans, strict=True):
            binding = surface.binding_for(name)
            target = None if binding is None else _exported_definition_span(compiled, binding, macros)
            if target is not None:
                yield DefinitionLink("export-name", span, binding.canonical_name, "export", target)


def _macro_spans(compile_result: LinkedStage3CompileResult) -> dict[tuple[str, str], SourceSpan]:
    """The `defmacro` form of each macro of the compile, by module and macro name."""

    return {(module_name, name): macro.span for module_name, source in compile_result.graph.modules_by_name.items()
            for name, macro in collect_macro_catalog(source.syntax_module).definitions_by_name.items()}


def _exported_definition_span(
    imported: object, binding: object, macros: Mapping[tuple[str, str], SourceSpan]
) -> SourceSpan | None:
    """The definition an export-surface binding names: a procedure, workflow, prompt, type or macro of its module."""

    if binding.kind == "macro":
        return macros.get((binding.module_name, binding.member_name))

    if binding.kind in ("procedure", "workflow"):
        catalog = imported.procedure_catalog if binding.kind == "procedure" else imported.workflow_catalog
        return _authored_span(catalog.definitions_by_name.get(binding.canonical_name))
    if binding.kind == "prompt" and isinstance(imported.prompt_catalog, PromptCatalog):
        prompt = imported.prompt_catalog.resolve(binding.member_name)
        return None if prompt is None else _authored_span(prompt.declaration)
    if binding.kind == "type":
        return next((item.span for item in imported.module.definitions
                     if type(item) in (RecordDef, UnionDef, EnumDef, PathDef) and item.name == binding.member_name), None)
    return None


def _authored_span(definition: object) -> SourceSpan | None:
    return None if definition is None or definition.expansion_stack else definition.span


def definition_at_lsp_position(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
) -> SourceSpan | None:
    """Return a target only for a cursor inside an exact reference span."""

    at = _cursor(Path(source_path).resolve(strict=False), line, character, accepted_text_by_path)
    link = None if at is None else _link_at(index, at)
    return None if link is None else link.definition_span


def references_at_lsp_position(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
    include_declaration: bool,
) -> tuple[SourceSpan, ...] | None:
    """Every reference span of the definition under the cursor, in file and source order.

    The definition is the target of the link under the cursor, or the one whose own name it is; with
    `include_declaration` its name comes first. Links are matched by definition span, never by name.
    """

    definition = definition_under_cursor(
        index, source_path=source_path, line=line, character=character, accepted_text_by_path=accepted_text_by_path)
    if definition is None:
        return None
    uses = references_to(index, definition)
    return (declaration_name(index, definition), *uses) if include_declaration else uses


def definition_under_cursor(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
) -> SourceSpan | None:
    """The definition span of the link under the cursor, or of the definition whose own name it is."""

    at = _cursor(Path(source_path).resolve(strict=False), line, character, accepted_text_by_path)
    if at is None:
        return None
    link = _link_at(index, at)
    return link.definition_span if link is not None else next(
        (definition for definition, name in index.own_names if at(name)), None)


def extern_at_lsp_position(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    line: int,
    character: int,
    accepted_text_by_path: Mapping[Path, str],
) -> tuple[str, str] | None:
    """The kind and name of the extern or command name under the cursor (`extern_names`), if any."""

    at = _cursor(Path(source_path).resolve(strict=False), line, character, accepted_text_by_path)
    return None if at is None else next(((kind, name) for span, kind, name in index.extern_names if at(span)), None)


def extern_uses(index: NavigationIndex, kind: str, name: str) -> tuple[SourceSpan, ...]:
    """The span of every token of an index naming one extern or command."""

    return tuple(span for span, found_kind, found_name in index.extern_names if (found_kind, found_name) == (kind, name))


def references_to(index: NavigationIndex, definition: SourceSpan) -> tuple[SourceSpan, ...]:
    """The reference span of every link of an index to one definition span, in file and source order."""

    return tuple(link.reference_span for link in index.definition_links if link.definition_span == definition)


def declaration_name(index: NavigationIndex, definition: SourceSpan) -> SourceSpan:
    """The span of a definition's own name, or the definition's span when the index holds no name for it."""

    return dict(index.own_names).get(definition, definition)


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
    """The document's completion rows: visible procedures, workflows, prompts, types, local names and form heads."""

    path = Path(source_path).resolve(strict=False)
    return dict(index.completions_by_path).get(path, ())


def _sorted_completions(rows: Iterable[NavigationCompletion]) -> tuple[NavigationCompletion, ...]:
    return tuple(sorted(rows, key=lambda item: (item.label, _COMPLETION_KIND_RANK[item.kind], item.canonical_target)))


def _document_names(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    completions: Mapping[Path, tuple[NavigationCompletion, ...]],
) -> tuple[dict[Path, list[NavigationCompletion]], dict[Path, dict[str, tuple[NavigationCompletion, ...]]]]:
    """Each file's visible prompts and types, and its completion contexts (`NavigationIndex`)."""

    names: dict[Path, list[NavigationCompletion]] = {}
    contexts: dict[Path, dict[str, tuple[NavigationCompletion, ...]]] = {}
    for module_name, compiled in compile_result.compiled_results_by_name.items():
        path = _module_path(compile_result, module_name=module_name, fallback_span=compiled.module.span)
        rows, context = names.setdefault(path, []), contexts.setdefault(path, {})
        for row, key, context_rows in (*_prompt_rows(compiled.prompt_catalog),
                                       *_type_rows(compile_result, compiled)):
            rows.append(row)
            context.update({key: context_rows} if context_rows else {})
        context.update(_field_contexts(compiled, syntax))
        context.update(_argument_contexts(compiled, completions.get(path, ())))
    return names, contexts


def _prompt_rows(catalog: object) -> Iterator[tuple[NavigationCompletion, str, tuple[NavigationCompletion, ...]]]:
    """Each prompt name the module can write, with its slots and result; its slots as keywords."""

    for label, prompt in catalog.definitions_by_name.items() if isinstance(catalog, PromptCatalog) else ():
        if "::" in label:  # the canonical name, never written
            continue
        slots = prompt.declaration.slots
        detail = f"prompt ({', '.join(_slot_line(slot) for slot in slots)}) -> {prompt.declaration.return_type_name}"
        yield (NavigationCompletion(label, "prompt", prompt.qualified_name, detail), f"prompt {label}",
               tuple(NavigationCompletion(f":{slot.name}", "argument", label, _slot_line(slot)) for slot in slots))


def _type_rows(
    compile_result: LinkedStage3CompileResult,
    compiled: object,
) -> Iterator[tuple[NavigationCompletion, str, tuple[NavigationCompletion, ...]]]:
    """Each record, union, enum and path name the module can write (its own, imported); an enum's values."""

    named = [(definition.name, definition) for definition in compiled.module.definitions]
    if compiled.module.module_name is not None:
        scope = build_import_scope(compiled.module, export_surfaces_by_name=compile_result.graph.export_surfaces_by_name)
        for label, binding in {**scope.type_bindings, **scope.unqualified_type_bindings}.items():
            source = compile_result.compiled_results_by_name.get(binding.module_name)
            named.extend((label, definition) for definition in (() if source is None else source.module.definitions)
                         if definition.name == binding.member_name)
    for label, definition in named:
        kind = _TYPE_DEFINITION_KINDS.get(type(definition))
        values = definition.values if kind == "enum" else ()
        if kind is not None:
            yield (NavigationCompletion(label, kind, definition.name, kind), f"dot {label}",
                   tuple(NavigationCompletion(value.name, "member", label, f"{label}.{value.name}") for value in values))


def _field_contexts(compiled: object, syntax: Mapping[SourceSpan, object]) -> dict[str, tuple[NavigationCompletion, ...]]:
    """`dot NAME`: the fields of each record type the typechecker recorded for a name written in the module, or
    a parameter declares (used or not). A binder whose type is only inferred offers fields only once it is used."""

    fields: dict[str, dict[tuple[str, str], NavigationCompletion]] = {}
    for owner in _authored_owners(compiled):
        used = ((node.name, type_ref) for node, type_ref, _ in owner.typed_body.expression_types
                if type(node) is NameExpr and node.span in syntax)
        for binder, type_ref in (*owner.signature.params, *used):
            if type(type_ref) is not RecordTypeRef:
                continue
            record = type_ref.name.rsplit("::", 1)[-1]
            for name, field_type in type_ref.field_types.items():
                detail = f"{record}.{name}: {render_type_ref(field_type)}"
                fields.setdefault(binder, {})[(name, detail)] = NavigationCompletion(name, "field", record, detail)
    return {f"dot {name}": tuple(rows.values()) for name, rows in fields.items()}


def _argument_contexts(
    compiled: object,
    rows: tuple[NavigationCompletion, ...],
) -> dict[str, tuple[NavigationCompletion, ...]]:
    """`call NAME`: a workflow's inputs; `bind-proc NAME`: a procedure's parameters; as keywords."""

    contexts = {}
    for row in rows:
        catalog = {"workflow": compiled.workflow_catalog, "procedure": compiled.procedure_catalog}.get(row.kind)
        signature = None if catalog is None else catalog.signatures_by_name.get(row.canonical_target)
        if signature is not None:
            contexts[f"{'call' if row.kind == 'workflow' else 'bind-proc'} {row.label}"] = tuple(
                NavigationCompletion(f":{name}", "argument", row.label, f"{name}: {render_type_ref(type_ref)}")
                for name, type_ref in signature.params)
    return contexts


def _with_local_names(
    compile_result: LinkedStage3CompileResult,
    syntax: Mapping[SourceSpan, object],
    completions: tuple[tuple[Path, tuple[NavigationCompletion, ...]], ...],
    types: Mapping[SourceSpan, tuple[str, ...]],
) -> tuple[tuple[Path, tuple[NavigationCompletion, ...]], ...]:
    """Each file's rows with the names its parameters and binders bind, once each, with the `name: Type` lines
    the file's typed names give that name.

    ponytail: locals are offered per file, not per scope: every binder of the file wherever the cursor is.
    Upgrade: scope ranges from the compiler's traversal (`expression_traversal.map_expr`, as `_local_name_links`).
    """

    owners = tuple(owner for compiled in compile_result.compiled_results_by_name.values()
                   for owner in _authored_owners(compiled))
    typed: dict[tuple[Path, str], set[str]] = {}
    for span, rows in types.items():
        for row in rows:
            typed.setdefault((Path(span.start.path).resolve(strict=False), row.split(": ", 1)[0]), set()).add(row)
    names = {(Path(span.start.path).resolve(strict=False), syntax[span].resolved_name)
             for span in _binder_kinds(owners, syntax)}
    by_path = dict(completions)
    for path, name in names:
        if path in by_path:
            detail = "; ".join(sorted(typed.get((path, name), ()))) or "local"
            by_path[path] = (*by_path[path], NavigationCompletion(name, "local", name, detail))
    return tuple((path, _sorted_completions(rows)) for path, rows in by_path.items())


_ATOM_DELIMITERS = frozenset('();"')


def completion_context_rows(
    index: NavigationIndex,
    *,
    source_path: str | Path,
    text: str,
    line: int,
    character: int,
) -> tuple[NavigationCompletion, ...]:
    """The rows that fit at the cursor, read from the buffer's text before it (the one place text is read).

    After `name.` (or `name.partial`): `dot name`. Inside an open list: its head's keywords (a prompt's slots,
    `call` and `bind-proc` targets' parameters, a built-in form's), less those already written in the list.
    Nothing inside a string or a comment.
    """

    scanned = _open_lists(_text_before(text, line, character))
    if scanned is None:
        return ()
    lists, typing = scanned
    contexts = dict(dict(index.completion_contexts_by_path).get(Path(source_path).resolve(strict=False), ()))
    if "." in typing:
        return contexts.get(f"dot {typing.rsplit('.', 1)[0]}", ())
    if len(lists) < 2:
        return ()
    items = lists[-1]
    # written: a bare keyword, or one heading a closed child list (`(:language …)`, `(:fills …)`)
    written = {item[0] if type(item) is tuple and item else item for item in items}
    written = {item for item in written if type(item) is str and item.startswith(":")}
    return tuple(row for row in _list_keywords(items, contexts) if row.label not in written)


def _list_keywords(
    items: list[object],
    contexts: Mapping[str, tuple[NavigationCompletion, ...]],
) -> tuple[NavigationCompletion, ...]:
    """The keywords an open list's head takes."""

    head = items[0] if items and type(items[0]) is str else None
    target = items[1] if len(items) > 1 else None
    if head == "call" and type(target) is str:
        return contexts.get(f"call {target}", ())
    if head == "bind-proc" and type(target) is tuple and len(target) > 1 and target[0] == "proc-ref":
        return contexts.get(f"bind-proc {target[1]}", ())
    if head in FORM_TEXT:
        return tuple(NavigationCompletion(keyword, "option", head, line)
                     for keyword, line in FORM_TEXT[head].keywords.items())
    return contexts.get(f"prompt {head}", ())


def _text_before(text: str, line: int, character: int) -> str:
    """The text before an LSP position (0-based line, UTF-16 character)."""

    lines = text.split("\n")
    if line >= len(lines):
        return text
    before = lines[line].encode("utf-16-le")[: 2 * character].decode("utf-16-le", errors="ignore")
    return "\n".join((*lines[:line], before))


def _open_lists(text: str) -> tuple[list[list[object]], str] | None:
    """The items of each list still open at the end of `text`, the top level first, and the atom being typed.

    The reader's lexical rules (`reader.py`), forgiving where it refuses: a string ends at its closing quote or
    its line's end, `;` runs to the end of the line, an unmatched `)` is dropped. A closed list is kept as a
    tuple of its items, a string as `"`. None when `text` ends inside a string or a comment.
    """

    lists: list[list[object]] = [[]]
    index, typing = 0, ""
    while index < len(text):
        char, typing = text[index], ""
        if char in '";':
            end = _string_end(text, index) if char == '"' else text.find("\n", index)
            if end < 0:
                return None
            lists[-1].extend('"' if char == '"' else ())
            index = end
        elif char in "()" or char.isspace():
            _open_or_close(lists, char)
            index += 1
        else:
            end = _atom_end(text, index)
            typing = text[index:end]
            lists[-1].append(typing)
            index = end
    if typing:
        lists[-1].pop()
    return lists, typing


def _string_end(text: str, index: int) -> int:
    """The index after the string starting at `index`, or its line's end (an escape never takes the newline);
    -1 when `text` ends inside it."""

    index += 1
    while index < len(text):
        if text[index] in '"\n':
            return index + (text[index] == '"')
        index += 2 if text[index] == "\\" and text[index + 1:index + 2] != "\n" else 1
    return -1


def _atom_end(text: str, index: int) -> int:
    """The end of the atom at `index`; inside `[...]` (a type such as `Map[String, V]`) spaces do not end it,
    a newline does whatever the depth (an unclosed `[`)."""

    depth = 0
    while index < len(text):
        char = text[index]
        if char == "\n" or depth == 0 and (char.isspace() or char in _ATOM_DELIMITERS):
            break
        depth = max(0, depth + (char == "[") - (char == "]"))
        index += 1
    return index


def _open_or_close(lists: list[list[object]], char: str) -> None:
    if char == "(":
        lists.append([])
    elif char == ")" and len(lists) > 1:
        closed = lists.pop()
        lists[-1].append(tuple(closed))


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
    if link.definition_span.start.path.startswith("<prelude:"):  # a prelude type has no file to go to
        return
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
    "prompt": 3,
    "record": 4,
    "union": 5,
    "enum": 6,
    "path": 7,
    "local": 8,
}

_REFERENCE_KINDS = frozenset(
    {
        "procedure-call",
        "workflow-call",
        "prompt-application",
        "proc-ref",
        "prompt-reference",
        "type-name",
        "local-name",
        "import-name",
        "export-name",
        "field-name",
        "fill-keyword",
        "macro-call",
        "argument-keyword",
        "member-name",
    }
)
_TARGET_KINDS = frozenset(
    {"procedure", "workflow", "prompt", "type", "binding", "module", "export", "field", "slot", "member", "macro"})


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
    "HoverTarget",
    "NavigationCompletion",
    "NavigationIndex",
    "NavigationSymbol",
    "build_navigation_index",
    "completion_for_document",
    "declaration_name",
    "definition_at_lsp_position",
    "definition_under_cursor",
    "hover_at_lsp_position",
    "lsp_position_in_source_span",
    "project_form_completion_rows",
    "references_at_lsp_position",
    "references_to",
    "symbols_for_document",
]
