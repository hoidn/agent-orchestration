"""Immutable source evidence for opt-in evaluated runs."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
import hashlib
from pathlib import Path
from types import MappingProxyType

from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import ClosedProgramBuildResult, prepare_closed_program_bundle
from orchestrator.workflow_lisp.reader import SourceReadTrace

from .run_header import RunAuthorityError, _decode_header_json, _valid_digest, _validate_locator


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
        )
        if bundle.artifact() != payload:
            raise RunAuthorityError("source bundle is noncanonical or has inconsistent file digests")
        return bundle
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise RunAuthorityError(f"invalid source bundle: {exc}") from exc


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
    )


def rebuild(request: FrontendBuildRequest, bundle: SourceBundle) -> ClosedProgramBuildResult:
    """Recompile against logical source locators and the current physical configuration."""
    if request.source_path != bundle.entry or _recipe_digest(request) != bundle.recipe_digest:
        raise RunAuthorityError("pinned build request differs from its launch recipe")
    trace = SourceReadTrace(pinned=bundle.sources, edges=bundle.edges, stdlib_root=bundle.stdlib_root)
    with trace.scoped():
        built = prepare_closed_program_bundle(request, source_read_trace=trace)
    observed = capture(request, built, trace)
    if (tuple(dict.fromkeys(observed.reads)) != tuple(dict.fromkeys(bundle.reads))
            or observed.sources != bundle.sources or observed.editable != bundle.editable
            or observed.edges != bundle.edges or observed.roots != bundle.roots
            or observed.configuration != bundle.configuration):
        raise RunAuthorityError("pinned source graph or configuration has changed")
    return built
