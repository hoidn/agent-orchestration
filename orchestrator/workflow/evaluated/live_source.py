"""Immutable source evidence for opt-in evaluated runs."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
import hashlib
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from orchestrator._common.safe_tree import SafeTreeError
from orchestrator.contracts.closed_program.check_timing import guard_bindings
from orchestrator.contracts.closed_program.node_walk import _closed_nodes, _value_nodes, group_branches
from orchestrator.contracts.closed_program.program import ClosedProgram, strip_provenance
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from .run_header import RunAuthorityError, _decode_header_json, _valid_digest, _validate_locator


if TYPE_CHECKING:
    from orchestrator.workflow_lisp.build import FrontendBuildRequest
    from orchestrator.workflow_lisp.closed.artifact import ClosedProgramBuildResult
    from orchestrator.workflow_lisp.reader import SourceReadTrace
    from orchestrator.workflow_lisp.source_sites import EditOrigin, EditOriginIndex
    from orchestrator.workflow_lisp.spans import SourcePosition
    from .live_sessions import Node


class PinnedConfigurationChanged(RunAuthorityError):
    """A launch manifest changed outside the pinned source graph; it is safe to restore and resume."""

    pinned_configuration_changed = True

    def __init__(self, paths: tuple[Path, ...]) -> None:
        self.paths = tuple(map(str, paths))
        super().__init__("pinned run configuration has changed: " + ", ".join(self.paths))


def _digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _recipe_digest(request: FrontendBuildRequest) -> str:
    recipe = {field.name: getattr(request, field.name) for field in fields(request)}
    for key, value in recipe.items():
        if isinstance(value, Path):
            recipe[key] = str(value)
    recipe["source_roots"] = [str(root) for root in request.source_roots]
    return canonical_sha256(recipe)


def _locator(value: str) -> Path:
    _validate_locator(value)
    path = Path(value)
    if not path.is_absolute():
        raise RunAuthorityError("pinned source locator must be absolute")
    return path


@dataclass(frozen=True)
class SourceBundle:
    entry: Path
    stdlib_root: Path
    sources: Mapping[Path, bytes]
    editable: frozenset[Path]
    reads: tuple[Path, ...]
    edges: tuple[tuple[Path, str, Path], ...]
    roots: tuple[tuple[Path, ...], ...]
    configuration: tuple[tuple[Path, str], ...]
    recipe_digest: str
    program_digest: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "sources", MappingProxyType(dict(self.sources)))
        for path in self.sources:
            _locator(str(path))
            if path.suffix.lower() != ".orc":
                raise RunAuthorityError("pinned source must be a Lisp file")
        if self.entry not in self.sources or self.sources.keys() != set(self.reads):
            raise RunAuthorityError("pinned source graph is incomplete")
        if not self.editable <= self.sources.keys() or not _valid_digest(self.recipe_digest):
            raise RunAuthorityError("invalid pinned source authority")
        if self.program_digest is not None and not _valid_digest(self.program_digest):
            raise RunAuthorityError("invalid program digest in pinned source")
        self._validate_roots()
        for path, _ in self.configuration:
            _locator(str(path))
        if any(not _valid_digest(digest) for _, digest in self.configuration):
            raise RunAuthorityError("invalid configuration digest")
        origins = self.sources.keys() | {path for path, _ in self.configuration}
        if any(parent not in origins or not isinstance(name, str) or not name or path not in self.sources
               for parent, name, path in self.edges):
            raise RunAuthorityError("invalid pinned import")
        if len({(parent, name) for parent, name, _ in self.edges}) != len(self.edges):
            raise RunAuthorityError("duplicate pinned import")

    def _validate_roots(self) -> None:
        _locator(str(self.stdlib_root))
        if any(path.is_relative_to(self.stdlib_root) for path in self.editable):
            raise RunAuthorityError("pinned standard library must be read-only")
        if not self.roots or any(len(roots) < 2 or roots[1] != self.stdlib_root for roots in self.roots):
            raise RunAuthorityError("pinned graph lacks its standard library root")
        for roots in self.roots:
            for root in roots:
                _locator(str(root))

    def artifact(self) -> bytes:
        return canonical_json_bytes({
            **({"program_digest": self.program_digest} if self.program_digest is not None else {}),
            "entry": str(self.entry),
            "stdlib_root": str(self.stdlib_root),
            "recipe_digest": self.recipe_digest,
            "reads": list(map(str, self.reads)),
            "roots": [list(map(str, roots)) for roots in self.roots],
            "edges": [[str(parent), name, str(path)] for parent, name, path in self.edges],
            "configuration": [[str(path), digest] for path, digest in self.configuration],
            "files": {str(path): {"digest": _digest(raw), "text": raw.decode("utf-8"), "editable": path in self.editable}
                      for path, raw in self.sources.items()},
        })

    @property
    def revision(self) -> str:
        return _digest(self.artifact())

    def check_program(self, digest: str, *, legacy=False) -> None:
        if self.program_digest != digest and not (legacy and self.program_digest is None):
            raise RunAuthorityError("source bundle does not bind the checked program")

    def matches_legacy_header(self, header, digest: str) -> bool:
        return (self.program_digest is None and digest == header["program_digest"]
                and self.revision == header["source_revision"])


def source_artifact_name(revision: str) -> str:
    if not _valid_digest(revision):
        raise RunAuthorityError("invalid source revision")
    return f"source.{revision.removeprefix('sha256:')}.json"


def verified_source(read_artifact, revision: str) -> SourceBundle:
    payload = read_artifact(source_artifact_name(revision))
    if _digest(payload) != revision:
        raise RunAuthorityError("source bundle digest differs from its revision")
    data = _decode_header_json(payload)
    try:
        files = data["files"]
        bundle = SourceBundle(
            entry=_locator(data["entry"]),
            stdlib_root=_locator(data["stdlib_root"]),
            sources={_locator(path): row["text"].encode("utf-8") for path, row in files.items()},
            editable=frozenset(_locator(path) for path, row in files.items() if row["editable"]),
            reads=tuple(map(_locator, data["reads"])),
            edges=tuple((_locator(parent), name, _locator(path)) for parent, name, path in data["edges"]),
            roots=tuple(tuple(map(_locator, roots)) for roots in data["roots"]),
            configuration=tuple((_locator(path), digest) for path, digest in data["configuration"]),
            recipe_digest=data["recipe_digest"],
            program_digest=data.get("program_digest"),
        )
        if bundle.artifact() != payload:
            raise RunAuthorityError("source bundle is noncanonical or has inconsistent file digests")
        return bundle
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise RunAuthorityError(f"invalid source bundle: {exc}") from exc


def check_source_transition(previous: SourceBundle, current: SourceBundle) -> None:
    """A switch edits one authorized file within the same pinned recipe and graph."""
    changed = {path for path, raw in current.sources.items() if previous.sources.get(path) != raw}
    if (replace(current, sources=previous.sources, program_digest=previous.program_digest) != previous
            or len(changed) != 1 or not changed <= previous.editable):
        raise RunAuthorityError("source switch changes its pinned recipe, graph or read-only source")


def publish_source(run_files, bundle: SourceBundle) -> str:
    payload = bundle.artifact()
    revision = _digest(payload)
    name = source_artifact_name(revision)
    try:
        run_files.publish_new(name, payload)
    except FileExistsError:
        if run_files.read(name) != payload:
            raise RunAuthorityError("existing source bundle differs from its revision")
    return revision


def edit_index_name(revision: str, program_digest: str) -> str:
    if not _valid_digest(revision) or not _valid_digest(program_digest):
        raise RunAuthorityError("invalid edit index key")
    return f"edits.{revision.removeprefix('sha256:')}.{program_digest.removeprefix('sha256:')}.json"


def build_edit_index(bundle: SourceBundle, built: ClosedProgramBuildResult) -> EditOriginIndex:
    """Bind an index to the exact pinned graph, including its read-only inputs."""
    from orchestrator.workflow_lisp.source_sites import build_edit_origin_index

    if built.source_read_trace.raw_bytes_by_path != bundle.sources:
        raise RunAuthorityError("edit index requires the pinned build")
    return build_edit_origin_index(built, root=bundle.entry.parent, files=sorted(bundle.editable)).bind(bundle.revision)


def _index_artifact(index: EditOriginIndex) -> bytes:
    data = {"revision": index.revision, "program_digest": index.program_digest,
            "rows": [{"origin": asdict(row), "uses": [asdict(use) for use in uses]}
                     for row, uses in index.rows.items()]}
    return canonical_json_bytes({**data, "digest": canonical_sha256(data)})


def publish_edit_index(run_files, bundle: SourceBundle, built: ClosedProgramBuildResult) -> EditOriginIndex:
    """Publish a private companion for a new revision or restore a missing one under the writer lock."""
    index = build_edit_index(bundle, built)
    store_edit_index(run_files, index)
    return index


def store_edit_index(run_files, index: EditOriginIndex) -> None:
    name = edit_index_name(index.revision, index.program_digest)
    payload = _index_artifact(index)
    try:
        run_files.publish_new(name, payload)
    except FileExistsError:
        if run_files.read(name) != payload:
            raise RunAuthorityError("existing edit index differs from the pinned build")


def _read_origin(record, revision, file_digests, owners, sites, items):
    from orchestrator.workflow_lisp.source_sites import EditOrigin, EditUse

    raw = record["origin"]
    row = EditOrigin(**{**raw, "form_path": tuple(raw["form_path"])})
    if (not isinstance(row.owner, str) or not isinstance(row.kind, str)
            or row.callee is not None and not isinstance(row.callee, str)
            or type(row.start) is not int or type(row.end) is not int
            or any(type(i) is not int for i in row.form_path)):
        raise RunAuthorityError("invalid edit origin shape")
    if (row.file_digest != file_digests[row.file] or row.revision != revision
            or items[row.file][row.form_path][:2] != (row.start, row.end)):
        raise RunAuthorityError("edit index has a stale source occurrence")
    uses = tuple(EditUse(**{**use, "path": tuple(use["path"])}) for use in record["uses"])
    if any(use.owner not in owners or use.site is not None and (use.owner, use.site) not in sites
           or not isinstance(use.node_id, str) or use.binding is not None and not isinstance(use.binding, str)
           or not use.path or any(type(i) is not int or i < 0 for i in use.path) for use in uses):
        raise RunAuthorityError("edit index has an unknown closed use")
    return row, uses


def read_edit_index(run_files, bundle: SourceBundle, program) -> EditOriginIndex | None:
    """Read-only navigation. A missing companion grants no editable selections."""
    index, _ = read_edit_evidence(run_files, bundle, program)
    return index


def read_edit_evidence(run_files, bundle: SourceBundle, program) -> tuple[EditOriginIndex | None, dict[EditOrigin, SourcePosition]]:
    """Validate the companion and retain the reader coordinates for the same occurrences."""
    revision = bundle.revision
    name = edit_index_name(revision, program.digest)
    try:
        payload = run_files.read(name)
    except FileNotFoundError:
        return None, {}
    try:
        from orchestrator.workflow_lisp.source_sites import EditOriginIndex, _items
    except ModuleNotFoundError:
        # Recorded history needs only the closed program and journal.
        return None, {}
    data = _decode_header_json(payload)
    sources = {str(path): bundle.sources[path] for path in bundle.editable}
    items = {file: {item.path: (item.start, item.end, item.datum.span.start) for item in _items(raw, file)}
             for file, raw in sources.items()}
    try:
        digests = {file: _digest(raw) for file, raw in sources.items()}
        owners = {program.tree["entry"], *program.tree["definitions"]}
        sites = set(program.sites)
        rows = dict(_read_origin(record, revision, digests, owners, sites, items) for record in data["rows"])
        if len({(row.file, row.form_path) for row in rows}) != len(rows):
            raise RunAuthorityError("ambiguous edit index occurrence")
        index = EditOriginIndex(program.digest, MappingProxyType(rows), MappingProxyType(sources), revision)
        if _index_artifact(index) != payload:
            raise RunAuthorityError("edit index is inconsistent with its checked revision")
    except (KeyError, TypeError, ValueError) as exc:
        raise RunAuthorityError(f"invalid edit index: {exc}") from exc
    positions = {row: items[row.file][row.form_path][2] for row in rows}
    return index, positions


def verify_edit_index(run_files, bundle: SourceBundle, built: ClosedProgramBuildResult, selection: EditOrigin):
    """The writer has rebuilt the authoritative pair. Require the complete companion and selected row to agree."""
    index = publish_edit_index(run_files, bundle, built)
    if not index.editable(selection):
        raise RunAuthorityError("stale or unknown edit selection")
    return index


def _surrounding_ranges(raw: bytes, row: EditOrigin):
    """Keep the selected item and every path outside its subtree, including each ancestor."""
    from orchestrator.workflow_lisp.source_sites import _items

    return {item.path: (item.start, item.end) for item in _items(raw, row.file)
            if item.path == row.form_path or item.path[:len(row.form_path)] != row.form_path}


def splice(bundle: SourceBundle, node: Node, replacement: bytes) -> SourceBundle:
    """Splice a resolved occurrence into pinned bytes. Lexical checks require the ordinary rebuild."""
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    from orchestrator.workflow_lisp.reader import read_expression_bytes

    row = node.edit_origin
    if (node.kind != "source" or "edit" not in node.actions or not node.matches_edit_key()
            or row.revision != bundle.revision or node.origin is None
            or (node.origin.file, node.origin.form) != (row.file, row.form_path)):
        raise RunAuthorityError("stale or unavailable source selection")
    path = _locator(row.file)
    if path not in bundle.editable:
        raise RunAuthorityError("source is outside the editable graph")
    raw = bundle.sources[path]
    if row.file_digest != _digest(raw) or node.selected_bytes != raw[row.start:row.end]:
        raise RunAuthorityError("selected bytes differ from the pinned source")
    try:
        before = _surrounding_ranges(raw, row)
        if before.get(row.form_path) != (row.start, row.end):
            raise RunAuthorityError("selected range differs from the authored item")
        item = read_expression_bytes(replacement, source_path=row.file)
        changed = raw[:row.start] + item + raw[row.end:]
        delta = len(changed) - len(raw)
        # The unchanged prefix and suffix prove sibling bytes by their shifted boundaries.
        expected = {key: (start + (delta if start >= row.end else 0), end + (delta if end >= row.end else 0))
                    for key, (start, end) in before.items()}
        if _surrounding_ranges(changed, row) != expected:
            raise RunAuthorityError("replacement changed a neighboring token or form")
    except (LispFrontendCompileError, RecursionError) as exc:
        raise RunAuthorityError("replacement is not a readable expression") from exc
    return replace(bundle, sources={**bundle.sources, path: changed}, program_digest=None)


def capture(request: FrontendBuildRequest, built: ClosedProgramBuildResult, trace: SourceReadTrace) -> SourceBundle:
    snapshot = built.source_read_trace
    workspace = request.workspace_root
    if any(path not in snapshot.raw_bytes_by_path for program in built.builder._programs()
           for path in program._io_source_paths.values()):
        raise RunAuthorityError("compiled module lacks an exact pinned locator")
    immutable = {path for program in built.builder._programs() if program is not built.typed_program
                 for path in program._io_source_paths.values()}
    stdlib = trace.stdlib_root
    generated = workspace / ".orchestrate/python"
    editable = frozenset(path for path in snapshot.raw_bytes_by_path
                         if path.is_relative_to(workspace) and path.suffix.lower() == ".orc"
                         and not path.is_relative_to(stdlib) and not path.is_relative_to(generated)
                         and path not in immutable)
    return SourceBundle(
        entry=request.source_path,
        stdlib_root=stdlib,
        sources=snapshot.raw_bytes_by_path,
        editable=editable,
        reads=tuple(record.canonical_path for record in snapshot.records),
        edges=tuple((parent, name, path) for (parent, name), path in trace.edges.items()),
        roots=tuple(trace.roots),
        configuration=built.configuration_trace.revision_vector,
        recipe_digest=_recipe_digest(request),
        program_digest=built.program.digest,
    )


def rebuild(request: FrontendBuildRequest, bundle: SourceBundle) -> ClosedProgramBuildResult:
    """Recompile against logical source locators and the current physical configuration."""
    from orchestrator.workflow_lisp.closed.artifact import prepare_closed_program_bundle
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    from orchestrator.workflow_lisp.reader import SourceReadTrace

    if request.source_path != bundle.entry or _recipe_digest(request) != bundle.recipe_digest:
        raise RunAuthorityError("pinned build request differs from its launch recipe")
    trace = SourceReadTrace(pinned=bundle.sources, edges=bundle.edges, stdlib_root=bundle.stdlib_root)
    try:
        with trace.scoped():
            built = prepare_closed_program_bundle(request, source_read_trace=trace)
    except (LispFrontendCompileError, OSError, UnicodeError) as exc:
        _mark_observed_configuration_drift(exc, bundle.configuration)
        raise
    observed = capture(request, built, trace)
    changed = _configuration_drift(bundle.configuration, observed.configuration, complete=True)
    if changed:
        raise PinnedConfigurationChanged(changed)
    if (tuple(dict.fromkeys(observed.reads)) != tuple(dict.fromkeys(bundle.reads))
            or observed.sources != bundle.sources or observed.editable != bundle.editable
            or observed.edges != bundle.edges or observed.roots != bundle.roots):
        raise RunAuthorityError("pinned source graph or configuration has changed")
    return built


def _configuration_drift(expected, observed, *, complete: bool) -> tuple[Path, ...]:
    old, new = dict(expected), dict(observed)
    candidates = (*old, *new) if complete else tuple(path for path in new if path in old)
    seen: set[Path] = set()
    changed: list[Path] = []
    for path in candidates:
        if path not in seen and old.get(path) != new.get(path):
            changed.append(path)
            seen.add(path)
    return tuple(changed)


def _mark_observed_configuration_drift(error: Exception, expected) -> None:
    observed = getattr(error, "configuration_revision_vector", None)
    if not isinstance(observed, tuple) or any(
        not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[0], Path) or not isinstance(item[1], str)
        for item in observed
    ):
        return
    changed = _configuration_drift(expected, observed, complete=False)
    if changed:
        error.pinned_configuration_changed = True
        error.paths = tuple(map(str, changed))


@dataclass(frozen=True)
class Preview:
    bundle: SourceBundle
    program: ClosedProgram
    index: EditOriginIndex
    row: EditOrigin
    source_only: bool
    provider_io: object
    inputs: Mapping


def _effect_policy(node):
    """Keep dispatch and IO authority. Only ordinary prompt content may vary."""
    if node["class"] in {"provider", "provider_phased", "agent_turn"}:
        prompt = node["prompt"]
        if "template" in prompt:
            prompt.pop("template")
            for fill in prompt.get("fills", ()):
                if fill["output_role"] == "none":
                    fill.pop("value")
        node.pop("inputs")
    return node


def _has_bindings(operands):
    return any(value.get("k") in {"name", "call"} for operand in operands for value in _value_nodes(operand))


def _dynamic_grant(node):
    operands = list(node.get("policy", {}).values())
    if node["class"] in {"command", "run_ref", "request_input"}:
        operands.append(node)
    if node["class"] == "agent_turn":
        operands.extend((node["agent"], *node.get("show", ())))
    if node["class"] in {"provider", "provider_phased", "agent_turn"}:
        operands.extend(fill["value"] for fill in node["prompt"].get("fills", ()) if fill["output_role"] != "none")
        dependencies = node.get("dependencies") or {}
        operands.extend((*dependencies.get("required", ()), *dependencies.get("optional", ())))
    return _has_bindings(operands)


def _project_guard_policy(tree):
    """The timing frontend binds ordinary prompt text separately from evidence paths."""
    for body in (tree["body"], *(row["body"] for row in tree["definitions"].values())):
        for loop, bindings in guard_bindings(body):
            # The checked body itself is compared after removing ordinary prompt text.
            loop["guard"].pop("body_digest")
            fills = loop["body"]["value"]["prompt"]["fills"]
            for binding, fill in zip(bindings[1:], fills):
                value = binding.get("value", {})
                if fill["output_role"] == "none" and value.get("k") == "lit":
                    value.pop("v")


def _execution_policy(program):
    """Project grants by owner and site, including control scopes and workspaces."""
    tree = strip_provenance(program.tree)
    _project_guard_policy(tree)
    grants = []
    dynamic = False
    for owner, node in _closed_nodes(replace(program, tree=tree)):
        kind = node["k"]
        if kind == "perform":
            dynamic |= _dynamic_grant(node)
            grants.append((owner, _effect_policy(node)))
        elif kind == "par-group":
            branches = group_branches(node)
            grants.append((owner, kind, [(b.get("site"), b.get("workspace"), b.get("timer")) for b in branches]))
            dynamic |= _has_bindings(b["workspace"] for b in branches if b.get("workspace"))
        elif kind == "lead-scope":
            grants.append((owner, kind, node["site"], node["agent"]))
            dynamic |= _has_bindings((node["agent"],))
        elif kind in {"par-map", "loop"}:
            operands = [node[key] for key in ("budget", "source", "workspace") if key in node]
            grants.append((owner, kind, operands))
            dynamic |= _has_bindings(operands)
    # A policy can refer to a local or a function. Keep its entire checked binding
    # environment unless the operands are self-contained. Inline text is already elided.
    return canonical_json_bytes(tree if dynamic else grants)


def check_program_transition(previous, current):
    if (any(current.tree.get(key) != previous.tree.get(key) for key in
            ("entry", "target", "representation", "params", "defaults", "configuration", "children"))
            or _execution_policy(current) != _execution_policy(previous)):
        raise RunAuthorityError("candidate changes execution policy or IO authority")


def _check_preview(capture, workspace, request, base, candidate):
    from orchestrator.cli.commands.evaluated import _checked_inputs
    from orchestrator.workflow_lisp.closed.artifact import refuse_confined_run_ref_sites, require_extern_targets
    from .authority import frozen_closure_baseline
    from .interpreters import check_command_interpreter
    from .rebase import _check_candidate

    authority = capture.authority
    program = candidate.program
    _check_candidate(authority, program)
    refuse_confined_run_ref_sites(program)
    inputs = _checked_inputs(program, authority.header, workspace, capture.files)
    require_extern_targets(candidate, request)
    if any(check_command_interpreter(pin) for pin in authority.header["interpreters"].values()):
        raise RunAuthorityError("command interpreter changed")
    if frozen_closure_baseline(program, workspace) != authority.header.get("frozen_closures"):
        raise RunAuthorityError("frozen command evidence changed")
    check_program_transition(base.program, program)
    if candidate.provider_io.calls != base.provider_io.calls:
        raise RunAuthorityError("candidate changes execution policy or IO authority")
    return inputs


def preview(capture, workspace: Path, node: Node, replacement: bytes) -> Preview:
    """Rebuild both graphs without publishing, claiming the writer lock or replaying effects."""
    from orchestrator.cli.commands.evaluated import _resume_build_request
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    from orchestrator.workflow_lisp.reader import SourceChangedDuringReadError

    authority = capture.authority
    bundle = authority.source_bundle
    if bundle is None:
        raise RunAuthorityError("run has no pinned source")
    request = _resume_build_request(authority.header, workspace, capture.files)
    changed = splice(bundle, node, replacement)
    try:
        base = rebuild(request, bundle)
        original = build_edit_index(bundle, base)
        name = edit_index_name(bundle.revision, authority.program.digest)
        if (base.program.digest != authority.program.digest or not original.editable(node.edit_origin)
                or _index_artifact(original) != capture.files.read(name)):
            raise RunAuthorityError("selection differs from the checked pinned build")
        candidate = rebuild(request, changed)
        inputs = _check_preview(capture, workspace, request, base, candidate)
        if not changed.matches_legacy_header(authority.header, candidate.program.digest):
            changed = replace(changed, program_digest=candidate.program.digest)
        index = build_edit_index(changed, candidate)
    except (LispFrontendCompileError, SafeTreeError, SourceChangedDuringReadError) as exc:
        raise RunAuthorityError(str(exc)) from exc
    selected = node.edit_origin
    rows = [row for row in index.rows if (row.file, row.form_path) == (selected.file, selected.form_path)]
    if len(rows) != 1:
        raise RunAuthorityError("candidate has no unambiguous authored selection")
    return Preview(changed, candidate.program, index, rows[0], candidate.program.digest == authority.program.digest,
                   candidate.provider_io.bind(candidate.program), inputs)
