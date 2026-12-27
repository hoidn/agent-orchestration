"""Read-only source-site manifest over one in-memory checked build.

Contract: docs/design/workflow_lisp_source_site_inspection.md §3. Input is the `ClosedProgramBuildResult` of
`prepare_closed_program_bundle` with its retained `typed_program`, `stage3` and `builder`. Authored sites come
from each definition's typed body in the files the caller names; per-node types and binders come from the
owner's normalized WCC body; executable rows come from the closed program. Nothing is written, nothing is
inferred from text, and a fact the build does not hold is reported as "unavailable" with an exclusion reason.

Owner WCC bodies (probe P-1, tests/test_workflow_lisp_source_sites_probe.py): callee bodies are the builder's
retained `prepared_body`, one request per canonical key in `Builder.prepared_by_key` (the builder asserts that
a repeated key prepared the same body); the entry body is re-elaborated once as `_build_with_builder`
elaborates it, without a call preparator, which leaves the builder and the artifact unchanged.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields, is_dataclass, replace
import hashlib
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from orchestrator.contracts.closed_program.node_walk import _ast_nodes

from .closed.names import canonical_type_identity
from .expression_traversal import walk_expr
from .expressions import (
    CommandResultExpr,
    EnumMemberExpr,
    FieldAccessExpr,
    LiteralExpr,
    RequestInputExpr,
    AgentExpr,
    CallExpr,
    CondExpr,
    FunctionCallExpr,
    IfExpr,
    LetStarExpr,
    ListMapEffectExpr,
    ListMapExpr,
    LoopRecurExpr,
    MatchExpr,
    NameExpr,
    ProcedureCallExpr,
    ProviderResultExpr,
    RunRefExpr,
)
from .loops import LoopControlTypeRef
from .procedures import TypedProcedureDef, procedure_effect_inspection
from .prompts import PromptApplicationExpr
from .reader import exponent_float_literal, read_sexpr_bytes
from .sexpr import BoolAtom, FloatAtom, IntAtom, ListExpr, StringAtom, SymbolAtom
from .spans import SourceSpan
from .syntax import ExpansionFrame, HelperExpansionFrame, ProcedureExpansionFrame
from .type_env import render_type_ref
from .wcc.model import (
    WccBlock,
    WccCall,
    WccCase,
    WccCaseArm,
    WccFieldAccessAtom,
    WccHalt,
    WccIf,
    WccInject,
    WccLet,
    WccList,
    WccListMap,
    WccLiteralAtom,
    WccLoopContinue,
    WccLoopDone,
    WccNameAtom,
    WccNodeMetadata,
    WccParallelMap,
    WccPerform,
    WccPureOp,
    WccRecordAtom,
    WccRecJoin,
    WccSelect,
)

if TYPE_CHECKING:
    from .closed.artifact import ClosedProgramBuildResult

# Provenance and frontend carriers hold no WCC nodes; `Builder._wcc_workflow_calls` skips the same fields.
SKIPPED_WCC_FIELDS = frozenset({"metadata", "body_metadata", "type_ref", "source_span", "form_path",
    "expansion_stack", "bound_proc_source", "source_binding"})
# Fields of a binder node that its binders scope over: a let binds in its body, not in its bound value; a loop's
# state also reaches its exhaustion result.
_SCOPED_FIELDS = frozenset({"body", "workspace_body", "exhaustion"})
# Identity of a binder in scope whose authored identity the build does not carry.
_UNRESOLVED = "unresolved"
_ATOMS = (str, bytes, int, float, bool, Path)

_KINDS = {ProviderResultExpr: "provider-call",
    AgentExpr: "agent-turn", ProcedureCallExpr: "procedure-call", CallExpr: "workflow-call", RunRefExpr: "run-ref",
    LetStarExpr: "let*", IfExpr: "if", CondExpr: "cond", MatchExpr: "match", LoopRecurExpr: "loop",
    ListMapExpr: "list-map", ListMapEffectExpr: "list-map", FunctionCallExpr: "function-call"}
# The WCC node that carries an authored site's value at the site's start; `let*` is anchored separately.
_VALUE_NODES = {"provider-call": (WccPerform,), "agent-turn": (WccPerform,),
    "procedure-call": (WccCall,), "workflow-call": (WccPerform,), "run-ref": (WccPerform,),
    "if": (WccIf, WccSelect), "cond": (WccIf, WccSelect), "match": (WccCase,), "loop": (WccRecJoin,),
    "list-map": (WccListMap, WccParallelMap), "function-call": (WccBlock,)}
_PROVIDER_FORMS = (ProviderResultExpr, AgentExpr)

Position = tuple[str, int, int]


def wcc_value_nodes(body: Any) -> list[Any]:
    """Every WCC node reachable from `body` (each object once, pre-order) that carries `WccNodeMetadata`."""
    return [node for node, _ in _scoped_nodes(body)]


def _scoped_nodes(body: Any) -> Iterator[tuple[Any, tuple]]:
    """`wcc_value_nodes` paired with the binders in scope at each node, outermost first.

    A binder is `(name, identity, type_ref)` of an enclosing `WccLet`, `WccCaseArm`, `WccListMap`,
    `WccParallelMap` or `WccRecJoin` parameter; it scopes over the node's `_SCOPED_FIELDS` only.
    """
    seen, pending = set(), [(body, ())]
    while pending:
        node, chain = pending.pop()
        if node is None or isinstance(node, _ATOMS) or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(getattr(node, "metadata", None), WccNodeMetadata):
            yield node, chain
        pending.extend(_children(node, chain))


def _children(node: Any, chain: tuple) -> list[tuple[Any, tuple]]:
    """The children of one WCC value in pre-order stack order, each with the binders in scope at it."""
    if isinstance(node, Mapping):
        return [(value, chain) for value in reversed(list(node.values()))]
    if isinstance(node, (tuple, list)):
        return [(value, chain) for value in reversed(node)]
    if not is_dataclass(node) or isinstance(node, type):
        return []
    inner = (*chain, *_binders(node))
    return [(getattr(node, f.name), inner if f.name in _SCOPED_FIELDS else chain)
        for f in reversed(fields(node)) if f.name not in SKIPPED_WCC_FIELDS]


def _binders(node: Any) -> tuple[tuple[str, object, Any], ...]:
    if isinstance(node, WccLet):
        return ((node.bound_name, node.metadata.binding_identity, node.bound_type_ref),)
    if isinstance(node, WccCaseArm):
        return ((node.binding_name, node.binding_identity, node.binding_type_ref),)
    if isinstance(node, (WccListMap, WccParallelMap)):
        return ((node.binder_name, node.binding_identity, node.binder_type_ref),)
    if isinstance(node, WccRecJoin):
        # The loop's identity is the authored `LoopRecurExpr.binding_identity`; a generated loop carries none.
        identity = node.metadata.binding_identity
        return tuple((param.name, identity if identity is None or identity.name == param.name else _UNRESOLVED,
            param.type_ref) for param in node.params)
    return ()


def reelaborate_entry(result) -> Any:
    """The entry's normalized WCC body, elaborated as `_build_with_builder` does but with no call preparator."""
    typed, entry = result.typed_program, result.typed_program.entry
    return result.builder._command_wcc_body(entry, typed,
        type_env=typed.workflow_type_env(entry.definition.name), value_env=dict(entry.signature.params))


def _prepared_owners(result, *, entry_body=None) -> list[tuple[str, Any, Any]]:
    """(closed owner canonical name, typed callable it lowers, normalized WCC body) for every closed owner."""
    tree = result.program.tree
    rows = [(request.canonical, getattr(request, "procedure", None) or request.workflow, request.prepared_body)
        for request in result.builder.prepared_by_key.values()]
    if entry_body is None:
        entry_body = reelaborate_entry(result)
    rows.append((tree["entry"], result.typed_program.entry, entry_body))
    owners, expected = [row[0] for row in rows], {tree["entry"], *tree["definitions"]}
    if len(owners) != len(set(owners)) or set(owners) != expected:
        raise ValueError(f"prepared owners {sorted(owners)} do not match the closed owners {sorted(expected)}")
    return rows


def owner_wcc_bodies(result) -> dict[str, Any]:
    """Closed owner canonical name -> normalized WCC body: callees retained by the builder, entry re-elaborated."""
    return {owner: body for owner, _, body in _prepared_owners(result)}


def _parse_position(span: str) -> Position:
    path, line, column = span.rsplit(":", 2)
    return path, int(line), int(column)


def closed_perform_rows(program) -> list[tuple[str, str, Position]]:
    """(owner, site label path, `@` start) for every perform node of every closed owner body."""
    return [(owner, node["site"], _parse_position(node["@"]["span"]))
        for owner, node in _closed_nodes(program) if node.get("k") == "perform"]


def _closed_nodes(program) -> list[tuple[str, dict]]:
    tree = program.tree
    owners = [(tree["entry"], tree["body"]), *((name, row["body"]) for name, row in tree["definitions"].items())]
    return [(owner, node) for owner, body in owners for node in _ast_nodes(body)]


def _key(position) -> Position:
    return position.path, position.line, position.column


def _within(position: Position, span) -> bool:
    path, line, column = position
    return path == span.start.path and (span.start.line, span.start.column) <= (line, column) < (
        span.end.line, span.end.column)


class _Build:
    """Facts of one build shared by every site record: lowerings, closed rows, digests and paths."""

    def __init__(self, result, root: Path, files: Sequence[Path]) -> None:
        self.result, self.typed, self.root = result, result.typed_program, root.resolve()
        named = {str((self.root / file).resolve()) for file in files}
        sources = {str(path): module for module, path in self.typed._io_source_paths.items()}
        if missing := named - sources.keys():
            raise ValueError(f"named files are not sources of this build: {sorted(missing)}")
        self.named = named
        self.digests = {path: f"sha256:{self.typed.source_file_digests[sources[path]]}" for path in named}
        self.lowerings: dict[str, list] = defaultdict(list)
        for owner, callable_def, body in _prepared_owners(result):
            index = defaultdict(list)
            for node, chain in _scoped_nodes(body):
                index[_key(node.metadata.source_span.start)].append((node, chain))
            self.lowerings[_base_name(callable_def)].append((owner, callable_def, index))
        self.rows = closed_perform_rows(result.program)
        self.closed = defaultdict(list)  # owner -> [(`@` start, perform or call node)]
        for owner, node in _closed_nodes(result.program):
            if node.get("k") in {"perform", "call"} and "@" in node:
                self.closed[owner].append((_parse_position(node["@"]["span"]), node))

    def relative(self, path: str) -> str:
        return Path(path).relative_to(self.root).as_posix()

    def type_row(self, type_ref) -> tuple[str, str]:
        return canonical_type_identity(type_ref, typed=self.typed), render_type_ref(type_ref)


def build_manifest(result, *, root: Path, files: Sequence[Path]) -> dict:
    """Source-site manifest of `result` for the authored definitions of `files` (paths relative to `root`).

    Returns a JSON-serializable mapping `{build_key, program_digest, target, entry, file_digests, sites}`;
    `sites` maps `<owner canonical name>@<path relative to root>:<line>:<column>` to one record per eligible
    expression kind (§3.2), sorted by site id. Raises ValueError when a named file is not a source of the build
    or the builder's prepared owners do not match the closed program's owners.
    """
    build = _Build(result, root, files)
    sites: dict[str, dict] = {}
    for owner, kind, typed_def, authored in _indexed_definitions(build):
        authored_binders = _authored_binders(typed_def.typed_body.expr)
        for node in walk_expr(typed_def.typed_body.expr):
            record = _site_record(build, (owner, kind, typed_def, authored, authored_binders), node)
            if record is not None:  # pre-order: an outer form keeps a start an inner form reuses
                sites.setdefault(record["site_id"], record)
    return {"build_key": result.build_key, "program_digest": result.program.digest, "target": build.typed.target,
        "entry": result.program.tree["entry"],
        "file_digests": {build.relative(path): digest for path, digest in sorted(build.digests.items())},
        "sites": dict(sorted(sites.items()))}


@dataclass(frozen=True)
class EditOrigin:
    """An item in the original, unexpanded reader tree. File locators are logical absolute paths."""

    file: str
    file_digest: str
    owner: str
    form_path: tuple[int, ...]
    start: int
    end: int
    kind: str
    revision: str | None = None
    callee: str | None = None


@dataclass(frozen=True)
class EditUse:
    """A value occurrence in one prepared owner. Only emitted performs have a site."""

    owner: str
    path: tuple[int, ...]
    node_id: str
    site: str | None = None
    binding: str | None = None


@dataclass(frozen=True)
class EditOriginIndex:
    program_digest: str
    rows: Mapping[EditOrigin, tuple[EditUse, ...]]
    sources: Mapping[str, bytes] = field(repr=False, compare=False)
    revision: str | None = None

    def editable(self, origin: EditOrigin) -> bool:
        return origin in self.rows

    def uses(self, origin: EditOrigin) -> tuple[EditUse, ...]:
        return self.rows[origin]

    def slice(self, origin: EditOrigin) -> bytes:
        if not self.editable(origin):
            raise ValueError("not an authored edit origin")
        return self.sources[origin.file][origin.start:origin.end]

    def bind(self, revision: str) -> EditOriginIndex:
        return replace(self, revision=revision, rows=MappingProxyType({
            replace(row, revision=revision): uses for row, uses in self.rows.items()
        }))


@dataclass(frozen=True)
class _ReaderItem:
    datum: Any
    path: tuple[int, ...]
    parent: SourceSpan | None
    start: int
    end: int


def _items(raw: bytes, file: str) -> Iterator[_ReaderItem]:
    tree, boundaries = read_sexpr_bytes(raw, source_path=file)

    def children(parent, path):
        for i, datum in enumerate(parent.items):
            span = datum.span
            child_path = (*path, i)
            yield _ReaderItem(datum, child_path, parent.span if path else None,
                              boundaries[span.start.offset], boundaries[span.end.offset])
            if isinstance(datum, ListExpr):
                yield from children(datum, child_path)

    # The synthetic root can have the same span as its only child.
    yield from children(tree, ())


_EDIT_KINDS = {**_KINDS, CommandResultExpr: "command-call", RequestInputExpr: "request-input",
               LiteralExpr: "literal", NameExpr: "name", FieldAccessExpr: "field",
               PromptApplicationExpr: "prompt-application"}
_EDIT_VALUES = {**_VALUE_NODES, "PureOpExpr": (WccPureOp,), "RecordExpr": (WccRecordAtom,),
                "ListExpr": (WccList,), "UnionVariantExpr": (WccInject,), "DoneExpr": (WccLoopDone,),
                "ContinueExpr": (WccLoopContinue,), "command-call": (WccPerform,), "request-input": (WccPerform,)}
_INLINE_FRAMES = (HelperExpansionFrame, ProcedureExpansionFrame)
_LITERAL_ATOMS = (BoolAtom, IntAtom, FloatAtom, StringAtom)


def _authored_kind(expr, datum):
    if isinstance(expr, LiteralExpr):
        numeric = isinstance(datum, SymbolAtom) and expr.literal_kind == "float" and exponent_float_literal(datum.value) is not None
        return "literal" if expr.authored_literal and (isinstance(datum, _LITERAL_ATOMS) or numeric) else None
    if isinstance(expr, EnumMemberExpr) and isinstance(datum, SymbolAtom):
        return "enum-member"
    if isinstance(expr, (NameExpr, FieldAccessExpr)):
        if not isinstance(datum, SymbolAtom) or getattr(expr, "denotes_provider", False):
            return None
        if isinstance(expr, NameExpr) and not expr.authored_reference:
            return None
        return _EDIT_KINDS[type(expr)]
    if isinstance(datum, ListExpr):
        return _EDIT_KINDS.get(type(expr), type(expr).__name__)
    return None


class _EditCatalog:
    """Join authored reader items to typed expression positions before enumerating checked copies."""

    def __init__(self, sources: Mapping[str, bytes]):
        self.items = {item.datum.span: item for file, raw in sources.items() for item in _items(raw, file)}
        self.digests = {file: "sha256:" + hashlib.sha256(raw).hexdigest() for file, raw in sources.items()}
        self.origins: dict[SourceSpan, EditOrigin] = {}
        self.typed_origins: dict[SourceSpan, tuple[tuple[str, ...], str]] = {}
        self.ambiguous: set[SourceSpan] = set()
        self.uses: dict[SourceSpan, list[EditUse]] = defaultdict(list)

    def add(self, span, owner, kind, callee=None):
        item = self.items.get(span)
        if item is None or kind is None or span in self.ambiguous:
            return
        file = span.start.path
        origin = EditOrigin(file, self.digests[file], owner, item.path, item.start, item.end, kind, callee=callee)
        old = self.origins.get(span)
        if old is not None and old != origin:
            self.ambiguous.add(span)
            del self.origins[span]
        else:
            self.origins[span] = origin

    def seed_definitions(self, result):
        typed = result.typed_program
        self.externs = typed.externs
        owners = {}
        for kind, definitions in (("workflow", typed.workflows), ("procedure", typed.procedures),
                                  ("function", result.stage3.expression_context.typed_functions_by_name)):
            for definition in definitions.values():
                if getattr(definition, "specialization", None) is not None or definition.definition.name.startswith("%"):
                    continue
                owner = f"{kind}:{definition.definition.name}"
                owners[definition.definition.span] = owner
                self.seed_definition(owner, definition)
        # A let-proc body has an authored lexical owner even when it lowers under a hidden procedure name.
        for procedure in typed.procedures.values():
            local = procedure.definition.generated_local_procedure
            if local is None or procedure.specialization is not None or local.origin_span not in self.items:
                continue
            item = self.items[local.origin_span]
            enclosing = next((owner for span, owner in owners.items()
                              if span in self.items and self.inside(self.items[span], item.datum.span)), None)
            if enclosing is not None:
                self.seed_definition(enclosing, procedure)

    def seed_definition(self, owner, definition):
        scope = self.items.get(definition.definition.span)
        if scope is None or definition.definition.expansion_stack:
            return
        expressions = list(walk_expr(definition.typed_body.expr))
        names = Counter(expr.span for expr in expressions if isinstance(expr, NameExpr))
        for expr in expressions:
            for frame in expr.expansion_stack:
                if isinstance(frame, ExpansionFrame):
                    self.ambiguous.update(span for span, count in frame.edit_names if names[span] != count)
        for expr in expressions:
            self.seed_expr(owner, scope, expr)
            for prompt in (getattr(expr, "prompt", None), getattr(expr, "question", None)):
                if isinstance(prompt, PromptApplicationExpr):
                    self.seed_expr(owner, scope, prompt)
                    template = prompt.prompt.declaration.template.span
                    if template == prompt.span and template in self.items:
                        self.add(template, owner, "prompt-template")

    def seed_expr(self, owner, scope, expr):
        stack = expr.expansion_stack
        for frame in stack:
            if isinstance(frame, ExpansionFrame) and self.inside(scope, frame.call_span):
                self.add(frame.call_span, owner, "macro-call")
        if isinstance(expr, NameExpr) and expr.name in self.externs:
            return
        if not self.inside(scope, expr.span):
            return
        if stack and isinstance(stack[-1], _INLINE_FRAMES):
            frame = stack[-1]
            if frame.edit_origin is None and isinstance(expr, LetStarExpr) and expr.span == frame.call_span:
                if isinstance(frame, HelperExpansionFrame):
                    self.add(expr.span, owner, "function-call", frame.function_name)
            return
        if stack and not any(isinstance(frame, ExpansionFrame) and frame.edit_argument
                             and self.inside(scope, frame.call_span)
                             and self.inside(self.items[frame.call_span], expr.span) for frame in stack):
            return
        if isinstance(expr, (CallExpr, ProcedureCallExpr)) and not stack:
            return  # The direct-call catalog also covers calls erased by inlining.
        item = self.items[expr.span]
        kind = _authored_kind(expr, item.datum)
        if kind is not None:
            self.typed_origins[expr.span] = (expr.form_path, type(expr).__name__)
            self.add(expr.span, owner, kind, getattr(expr, "callee_name", None))

    def inside(self, scope, span):
        item = self.items.get(span)
        return (item is not None and item.datum.span.start.path == scope.datum.span.start.path
                and item.path[:len(scope.path)] == scope.path and len(item.path) > len(scope.path))

    def seed_calls(self, calls):
        for call in calls:
            token = self.items.get(call.authored_callee_span)
            if token is None or token.parent is None:
                continue
            self.add(token.parent, f"{call.owner_kind}:{call.owner_name}", f"{call.callee_kind}-call",
                     call.callee_name)

    def seed_prompts(self, prompts):
        for prompt in prompts:
            declaration = prompt.declaration
            if not declaration.expansion_stack and declaration.span in self.items:
                self.add(declaration.template.span, "prompt:" + prompt.qualified_name, "prompt-template")

    def record(self, owner, ordinal, node, site, chain, parameters):
        metadata = node.metadata
        binding = _checked_binding(node, chain, parameters)
        use = EditUse(owner, (ordinal,), metadata.node_id, site, binding)
        span = _value_origin(node, self.origins, self.typed_origins)
        if span is not None:
            self.uses[span].append(use)
        if isinstance(node, WccPerform) and metadata.edit_prompt:
            for prompt_span in dict.fromkeys(metadata.edit_prompt):
                if prompt_span in self.origins:
                    self.uses[prompt_span].append(use)
        if isinstance(node, WccNameAtom) and span is None:
            return
        for root in _value_roots(node):
            if root in self.origins and root != span:
                self.uses[root].append(use)


def _checked_binding(node, chain, parameters):
    identity = node.metadata.binding_identity
    if identity is None and isinstance(node, WccNameAtom):
        identity = next((identity for name, identity, _ in reversed(chain) if name == node.name),
                        parameters.get(node.name))
    if identity is None or identity is _UNRESOLVED:
        return None
    return json.dumps(_identity(identity), sort_keys=True)


def _value_roots(node):
    if isinstance(node, WccLet):
        return node.metadata.edit_roots
    if isinstance(node, (WccHalt, WccBlock)):
        return ()
    # An inline wrapper consumes the caller's macro root. Its descendants carry only their own roots.
    stack = node.metadata.expansion_stack
    return getattr(stack[-1], "edit_calls", ()) if stack else ()


def _value_origin(node, origins, typed_origins):
    """Require a matching value carrier, never a generated let, halt or ANF reference."""
    metadata = node.metadata
    if isinstance(node, WccNameAtom):
        span = metadata.authored_reference
        return span if span in origins and origins[span].kind == "name" else None
    span = metadata.source_span
    frames = [frame for frame in metadata.expansion_stack if isinstance(frame, _INLINE_FRAMES)]
    if frames and frames[-1].edit_origin is not None:
        span, path, kind = frames[-1].edit_origin
        if typed_origins.get(span) != (path, kind):
            return None
    elif span in typed_origins and metadata.form_path != typed_origins[span][0]:
        return None
    row = origins.get(span)
    if row is None:
        return None
    if isinstance(node, WccLiteralAtom):
        if row.kind == "enum-member" and node.literal_kind == "enum":
            return span
        return span if metadata.authored_literal and row.kind == "literal" else None
    if isinstance(node, WccFieldAccessAtom):
        return span if row.kind == "field" else None
    if isinstance(node, WccBlock):
        return None  # The first let of its body is already the inline call's anchor.
    return span if isinstance(node, _EDIT_VALUES.get(row.kind, ())) else None


def _edit_sources(result, root, files):
    snapshot = result.source_read_trace.raw_bytes_by_path
    sources = {}
    for name in files:
        path = root / name
        if path not in snapshot:
            raise ValueError(f"missing pinned source: {path}")
        if ".orchestrate/python/" in path.as_posix() or path.suffix.lower() != ".orc":
            continue
        sources[str(path)] = snapshot[path]
    return sources


def build_edit_origin_index(result: ClosedProgramBuildResult, *, root: Path, files: Sequence[Path]) -> EditOriginIndex:
    """Index exact reader items of the selected source files without reopening the checkout."""
    sources = _edit_sources(result, root, files)
    catalog = _EditCatalog(sources)
    catalog.seed_definitions(result)
    catalog.seed_calls(result.typed_program._authored_direct_calls)
    catalog.seed_prompts(result.typed_program._authored_prompts)
    checked = set(result.program.sites)
    sites = {(owner, id(metadata)): emitted["site"] for owner, metadata, emitted in result.builder.edit_performs
             if (owner, emitted.get("site")) in checked}
    for owner, definition, body in _prepared_owners(result, entry_body=result.builder.edit_entry_body):
        parameters = definition.typed_body.binding_environment
        for ordinal, (node, chain) in enumerate(_scoped_nodes(body)):
            site = sites.get((owner, id(node.metadata))) if isinstance(node, WccPerform) else None
            catalog.record(owner, ordinal, node, site, chain, parameters)
    rows = {row: tuple(catalog.uses[span]) for span, row in sorted(
        catalog.origins.items(), key=lambda entry: (entry[1].file, entry[1].start))}
    return EditOriginIndex(result.program.digest, MappingProxyType(rows), MappingProxyType(sources))


def _indexed_definitions(build: _Build) -> Iterator[tuple[str, str, Any, bool]]:
    """(owner canonical name, kind, typed definition, authored) per base definition in the named files.

    A specialization is grouped under the definition it specializes, which represents the group when it is
    in the typed program. A group whose representative is a specialization or a generated local procedure
    reports its sites as `generated-definition`.
    """
    groups: dict[str, list] = defaultdict(list)
    for typed_def in [*build.typed.workflows.values(), *build.typed.procedures.values()]:
        if typed_def.definition.span.start.path in build.named:
            groups[_base_name(typed_def)].append(typed_def)
    for base, group in groups.items():
        typed_def = next((member for member in group if member.signature.name == base), group[0])
        kind = "procedure" if isinstance(typed_def, TypedProcedureDef) else "workflow"
        # ponytail: the compiler's own authored-procedure test (compiler.py: `specialization is None and not
        # definition.name.startswith("%")`); use a builder flag if one is added.
        authored = typed_def.specialization is None and not typed_def.definition.name.startswith("%")
        yield f"{kind}:{typed_def.signature.name}", kind, typed_def, authored


def _base_name(callable_def: Any) -> str:
    """The definition a callable lowers: its specialization's base, else itself."""
    return getattr(callable_def.specialization, "base_name", None) or callable_def.signature.name


def _authored_binders(expr: Any) -> frozenset:
    """Binding identities the author wrote in this body: not introduced by any expansion or normalization."""
    identities = set()
    for node in walk_expr(expr):
        if getattr(node, "expansion_stack", ()):
            continue
        identities.update(getattr(node, "binding_identities", ()))
        identities.add(getattr(node, "binding_identity", None))
        if isinstance(node, MatchExpr):
            identities.update(arm.binding_identity for arm in node.arms if not arm.expansion_stack)
    identities.discard(None)
    return frozenset(identities)


def _site_record(build: _Build, owner_row: tuple, node: Any) -> dict | None:
    owner, kind, typed_def, authored, authored_binders = owner_row
    site = _authored_site(node, typed_def.definition.span)
    if site is None:
        return None
    site_kind, span, exclusion, inlined = site
    lowerings = build.lowerings.get(_base_name(typed_def), [])
    facts = _facts(build, lowerings, (_anchor(site_kind, node, inlined), node, typed_def, authored_binders))
    start, end = span.start, span.end
    return {
        "site_id": f"{owner}@{build.relative(start.path)}:{start.line}:{start.column}",
        "span": {"start": _position(build, start), "end": _position(build, end)},
        "file_digest": build.digests[start.path],
        "owner": {"kind": kind, "name": owner, "form_path": list(node.form_path)},
        "kind": site_kind,
        "result_type": facts["result_type"],
        "bindings": facts["bindings"],
        "dependencies": _dependencies(build, lowerings, (node, span), owner),
        # WCC effect nodes carry the owner body's summary (`wcc/elaborate.py` threads `typed_body.effect_summary`
        # to every node), not the expression's; no retained carrier holds per-expression inferred effects.
        "effects": {"inferred": "unavailable", "restriction": _restriction(build, typed_def)},
        "executable_sites": sorted([row_owner, label] for row_owner, label, position in build.rows
            if position == _key(start)),
        "authored_calls": [{"callee_kind": call.callee_kind, "callee_name": call.callee_name}
            for call in build.result.stage3.authored_direct_calls or ()
            if _within(_key(call.authored_callee_span.start), span)],
        "eligibility": _eligibility(authored, exclusion, facts),
    }


def _authored_site(node: Any, owner_span) -> tuple[str, Any, str | None, bool] | None:
    """(kind, authored span, exclusion reason or None, inlined) of the site `node` starts, or None.

    Inline normalization replaces a procedure or pure-helper call with the callee's body; each body node carries
    a frame naming the call. The body node that starts at a call in this owner stands for that call (an
    effect-free `procedure-call`, or a `function-call` excluded as `pure-call-unretained`); the body's inner
    nodes are not sites of their own.
    """
    calls = [frame for frame in node.expansion_stack
        if isinstance(frame, (ProcedureExpansionFrame, HelperExpansionFrame))]
    if calls:
        frame = next((frame for frame in calls if _key(frame.call_span.start) == _key(node.span.start)
            and _within(_key(frame.call_span.start), owner_span)), None)
        if frame is None:
            return None
        if isinstance(frame, ProcedureExpansionFrame):
            return "procedure-call", frame.call_span, None, True
        return "function-call", frame.call_span, "pure-call-unretained", True
    site_kind = _KINDS.get(type(node))
    if site_kind is None:
        return None
    if site_kind == "function-call":
        return site_kind, node.span, "pure-call-unretained", False
    return site_kind, node.span, "macro-generated" if node.expansion_stack else None, False


def _anchor(site_kind: str, node: Any, inlined: bool) -> tuple[Position | None, tuple]:
    """The start and WCC classes of the node that carries the site's value in a lowering.

    An inlined call is the `WccBlock` at the call start; a `let*` is the `WccLet` of its first binding, which
    starts at the first bound value (no WCC node starts at the `let*` itself).
    """
    if inlined:
        return _key(node.span.start), (WccBlock,)
    if site_kind == "let*":
        return (_key(node.bindings[0][1].span.start) if node.bindings else None), (WccLet,)
    return _key(node.span.start), _VALUE_NODES[site_kind]


def _position(build: _Build, position) -> dict:
    return {"path": build.relative(position.path), "line": position.line, "column": position.column,
        "offset": position.offset}


def _eligibility(authored: bool, exclusion: str | None, facts: dict) -> str:
    if not authored:
        return "generated-definition"
    if exclusion is not None:
        return exclusion
    if facts.get("loop_control"):
        return "loop-control"
    if "unavailable" in (facts["result_type"], facts["bindings"]):
        return "facts-unavailable"
    return "eligible"


_UNAVAILABLE = {"result_type": "unavailable", "bindings": "unavailable"}


def _facts(build: _Build, lowerings: list, site: tuple) -> dict:
    """Result type and bindings of the node's WCC counterpart in every lowering of its definition.

    The result type is unavailable when the definition has no lowering, a lowering has no single counterpart at
    the anchor, or lowerings disagree (a generic definition specialized to different types).
    """
    (anchor, classes), node, typed_def, authored_binders = site
    per_lowering = []
    for _, callable_def, index in lowerings:
        matches = [(wcc, chain) for wcc, chain in index.get(anchor, ()) if isinstance(wcc, classes)
            and (not isinstance(wcc, WccLet) or wcc.metadata.binding_identity in node.binding_identities[:1])]
        if len(matches) != 1:
            return _UNAVAILABLE
        per_lowering.append(_lowering_facts(build, callable_def, *matches[0], authored_binders))
    if len({result_type for result_type, _, _ in per_lowering}) != 1:
        return _UNAVAILABLE
    (canonical, rendered, loop_control), _, _ = per_lowering[0]
    return {"result_type": {"canonical": canonical, "rendered": rendered}, "loop_control": loop_control,
        "bindings": _merged_bindings(typed_def, per_lowering)}


def _lowering_facts(build: _Build, callable_def: Any, wcc: Any, chain: tuple, authored_binders: frozenset):
    """((canonical, rendered, loop control), binders in scope, parameter types) for one lowering.

    Hashable, so lowerings of one definition can be compared. Binders are the authored ones plus any whose
    identity is unresolved; parameter types are this lowering's (a specialization drops bound ProcRef params).
    """
    type_ref = wcc.metadata.type_ref
    if isinstance(type_ref, LoopControlTypeRef):
        result = type_ref.result_type_ref
        result_type = ("unavailable", f"LoopControlTypeRef(state={render_type_ref(type_ref.state_type_ref)}, "
            f"result={render_type_ref(result) if result is not None else None})", True)
    else:
        result_type = (*build.type_row(type_ref), False)
    binders = tuple((name, identity, canonical_type_identity(binder_type, typed=build.typed))
        for name, identity, binder_type in chain if identity in authored_binders or identity is _UNRESOLVED)
    params = tuple((name, canonical_type_identity(param_type, typed=build.typed))
        for name, param_type in callable_def.signature.params)
    return result_type, binders, params


def _merged_bindings(typed_def: Any, per_lowering: list) -> list[dict] | str:
    """The authored parameters, then the binders in scope, innermost last; "unavailable" if any is unresolved.

    Parameter names and identities come from the authored definition; a type is reported only when every
    lowering has the same one, else "unavailable" for that binding.
    """
    shapes = {tuple((name, identity) for name, identity, _ in binders) for _, binders, _ in per_lowering}
    if len(shapes) != 1:
        return "unavailable"
    environment = typed_def.typed_body.binding_environment
    rows = [(name, environment.get(name) or _UNRESOLVED, _agreed([dict(params).get(name)
        for _, _, params in per_lowering])) for name, _ in typed_def.signature.params]
    rows += [(name, identity, _agreed([binders[position][2] for _, binders, _ in per_lowering]))
        for position, (name, identity) in enumerate(shapes.pop())]
    if any(identity is _UNRESOLVED for _, identity, _ in rows):
        return "unavailable"
    merged: dict[str, dict] = {}
    for name, identity, type_name in rows:
        merged.pop(name, None)  # the innermost binder of a repeated name wins and moves last
        merged[name] = {"name": name, "identity": _identity(identity), "type": type_name}
    return list(merged.values())


def _agreed(values: list) -> str:
    return values[0] if values and None not in values and len(set(values)) == 1 else "unavailable"


def _identity(identity: object) -> Any:
    """A `BindingIdentity` as plain JSON values, or "unavailable"."""
    if identity is None:
        return "unavailable"
    fields = asdict(identity)
    del fields["origin"]  # absolute paths; the manifest prints `owner` and stays as it was
    return json.loads(json.dumps(fields))


def _restriction(build: _Build, typed_def: Any) -> str:
    if not isinstance(typed_def, TypedProcedureDef):
        return "omitted"
    return procedure_effect_inspection(typed_def, build.typed.procedures)[0].removeprefix("restriction: ")


def _dependencies(build: _Build, lowerings: list, site: tuple, owner: str) -> dict:
    """Prompts and providers the site's typed subtree names; commands and callees of closed nodes in its span."""
    node, span = site
    prompts, providers = _authored_dependencies(build, lowerings, node)
    commands, callees = _closed_dependencies(build, lowerings, span)
    own_module = owner.partition(":")[2].partition("::")[0]
    modules = {callee.partition(":")[2].partition("::")[0] for callee in callees} - {own_module}
    return {"prompts": prompts, "providers": providers, "commands": commands, "modules": sorted(modules),
        "callees": callees}


def _authored_dependencies(build: _Build, lowerings: list, node: Any) -> tuple[list, list]:
    """Prompt names and `{extern, binding}` provider rows of the provider forms in the site's subtree."""
    prompts, providers = set(), set()
    for child in (child for child in walk_expr(node) if isinstance(child, _PROVIDER_FORMS)):
        if isinstance(child.provider, NameExpr):
            providers.add((child.provider.name, _resolved_provider(build, lowerings, child)))
        prompt = getattr(child, "prompt", None)  # an agent turn names no prompt
        if isinstance(prompt, NameExpr):
            prompts.add(prompt.name)
        elif isinstance(prompt, PromptApplicationExpr):
            prompts.add(prompt.prompt.qualified_name)
    return sorted(prompts), [{"extern": extern, "binding": binding} for extern, binding in sorted(providers)]


def _resolved_provider(build: _Build, lowerings: list, form: Any) -> str:
    """The closed perform `provider` at the form's start in every lowering, else "unavailable"."""
    start = _key(form.span.start)
    return _agreed([next((node.get("provider") for position, node in build.closed[owner]
        if position == start and node["k"] == "perform"), None) for owner, _, _ in lowerings])


def _closed_dependencies(build: _Build, lowerings: list, span) -> tuple[list, list]:
    """Command boundaries and callee canonical names of the closed nodes that start inside the site span."""
    commands, callees = set(), set()
    for owner, _, _ in lowerings:
        for position, closed in build.closed[owner]:
            if not _within(position, span):
                continue
            if closed["k"] == "call":
                callees.add(closed["callee"])
            elif "boundary" in closed:
                commands.add(closed["boundary"])
    return sorted(commands), sorted(callees)
