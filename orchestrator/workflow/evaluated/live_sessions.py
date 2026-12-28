"""Select exact occurrences in a checked evaluated history."""

from __future__ import annotations

import html
import os
import re
from collections import defaultdict
from collections.abc import Mapping
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass, field, replace
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote

from orchestrator._common.safe_tree import SafeTreeError
from orchestrator.contracts.closed_program.node_walk import _ast_nodes, _closed_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram
from orchestrator.contracts.closed_program.sites import SEPARATOR
from orchestrator.providers.native_store import PI_CHECKPOINT_MAX_BYTES, NativePosition
from orchestrator.providers.observation import terminal_safe_text
from orchestrator.run_lock import run_root_matches_fd
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles

from .attempts import attempt_result_path
from .authority import RunAuthority, RunAuthorityError
from .machine import site_nodes
from .memo import JournalEntry, MemoSnapshot
from .memo_reducer import EXCHANGE_BASE_OMISSIONS, class_in
from .views import (
    _authority_sibling_present, _capture_evaluated_run, has_evaluated_authority, retired_run_refusal,
)

if TYPE_CHECKING:
    from orchestrator.workflow_lisp.source_sites import EditOrigin, EditUse

_CUT_FIELDS = {"invalidated": "from_commit", "rebased": "from_offset"}
_SPAN = re.compile(r"([^\x00]+):([1-9][0-9]*):([1-9][0-9]*)")
_REPEAT_LABEL = re.compile(r"(?<=.)#(?:[2-9]|[1-9][0-9]+)$")
_EXCHANGE_NAME = "exchange.txt"
_EXCHANGE_LIMIT = 64 * 1024
_EXCHANGE_SECTION_LIMIT = (_EXCHANGE_LIMIT - len(b"Prompt\n\n\nResult\n\n")) // 2
_CREDENTIAL_ASSIGNMENT = re.compile(r"""(?<![\w.-])([\w.-]++)["']?\s*+[:=]""")
_CREDENTIAL_KEY = re.compile(r"api[_-]?key|token|password|secret|authorization", re.I)
_PRIVATE_TEXT = re.compile(
    r"""(?ix)
    \b(?:bearer|basic)\s++[a-z0-9_.+/-]{8,}=*
    |\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[a-z0-9_-]+
    |-----BEGIN [^-\r\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)
    |(?<![\w+.-])[a-z][a-z0-9+.-]*+://[^\s<>"']+
    |(?<![\w./\\-])(?:[a-z]:[\\/]|[~/][\\/]|/|\.\.?[\\/]|[\w.-]++[\\/])[^\s<>"'\x00-\x1f]+
    """)


@dataclass(frozen=True)
class Origin:
    file: str
    line: int
    column: int
    form: tuple[int | str, ...]


def _selection_key(scope, kind, revision, offset, occurrence):
    digest = canonical_sha256([scope, kind, revision, offset, occurrence])
    return "sel-" + digest.removeprefix("sha256:")


@dataclass(frozen=True)
class Node:
    """An attempt, a checked activation path or a recorded authored expression."""

    key: str
    kind: str
    revision: str
    revision_offset: int | None
    label: str
    status: str
    parent: str | None = None
    identity: str | None = None
    activation: tuple[str, ...] = ()
    origin: Origin | None = None
    source: str | None = None
    sites: tuple[str, ...] = ()
    uses: tuple[str, ...] = ()
    attempt: int | None = None
    effect_class: str | None = None
    start_offset: int | None = None
    outcome: str | None = None
    outcome_offset: int | None = None
    invalidated_at: int | None = None
    result_path: str | None = None
    result_digest: str | None = None
    exchange_digest: str | None = None
    exchange_omissions: tuple[str, ...] = ()
    failure_code: str | None = None
    agent: str | None = None
    agent_key: str | None = None
    predecessor: str | None = None
    predecessor_known: bool = False
    request_deadline: float | None = None
    request_id: str | None = None
    route: str | None = None
    delivery: str | None = None
    actions: frozenset[str] = frozenset({"inspect"})
    write_exclusion: str = "no verified live interaction binding"
    fork_binding: str | None = None
    edit_origin: EditOrigin | None = None
    checked_uses: tuple[EditUse, ...] = ()
    _source_bytes: bytes | None = field(default=None, repr=False, compare=False)
    _edit_scope: tuple | None = field(default=None, repr=False)

    def matches_edit_key(self) -> bool:
        return (self.edit_origin is not None and self._edit_scope is not None
                and self.key == _selection_key(self._edit_scope, self.kind, self.revision, self.revision_offset,
                                               astuple(self.edit_origin)))

    @property
    def selected_bytes(self) -> bytes | None:
        if self._source_bytes is None or self.edit_origin is None:
            return None
        return self._source_bytes[self.start:self.end]

    @property
    def start(self) -> int | None:
        return self.edit_origin.start if self.edit_origin is not None else None

    @property
    def end(self) -> int | None:
        return self.edit_origin.end if self.edit_origin is not None else None


@dataclass(frozen=True)
class Session:
    agent: str
    allocation: str
    turns: tuple[str, ...]


@dataclass(frozen=True)
class Projection:
    revision: str
    frontier: int
    status: str
    nodes: tuple[Node, ...]
    sessions: tuple[Session, ...]
    controls: Mapping | None = None
    retired: bool = False


@dataclass(frozen=True)
class Exchange:
    """Read-only evidence associated with a completed attempt."""

    text: str | None
    omissions: tuple[str, ...]
    status: str


class SelectionError(ValueError):
    """The selected occurrence cannot be used for the requested action."""

    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(f"{code}: {detail}. Use refresh to select again.")


class _RetiredRunError(RunAuthorityError):
    code = "workflow_execution_profile_retired"


def _workspace(authority: RunAuthority, supplied: Path | None) -> Path | None:
    root = authority.run_root
    locator = authority.header.get("result_root")
    inferred = None
    if locator is None:
        if root.parent.parts[-2:] == (".orchestrate", "runs"):
            inferred = root.parents[2]
    else:
        parts = Path(locator).parts
        if root.parts[-len(parts):] == parts:
            inferred = root.parents[len(parts) - 1]
    if supplied is None:
        return inferred

    workspace = supplied.resolve(strict=True)
    if not workspace.is_dir():
        raise RunAuthorityError("supplied workspace must be a directory")
    if inferred is not None and workspace != inferred:
        raise RunAuthorityError("run directory disagrees with the inferred workspace")
    if locator is not None and os.path.relpath(root, workspace) != locator:
        raise RunAuthorityError("run directory disagrees with the checked workspace locator")
    # An external result locator validates the supplied directory but cannot name its original absolute path.
    return inferred if locator is not None else workspace


def _origin(node: Mapping) -> Origin | None:
    provenance = node.get("@")
    if provenance is None or (match := _SPAN.fullmatch(provenance["span"])) is None:
        return None
    form = provenance["form"]
    if any(type(part) not in (int, str) for part in form):
        return None
    return Origin(match[1], int(match[2]), int(match[3]), tuple(form))


def _label(segment: str) -> str:
    return unquote(_REPEAT_LABEL.sub("", segment))


@dataclass
class _Attempt:
    node: Node
    end: JournalEntry | None = None

    @property
    def boundary(self) -> int:
        return self.node.start_offset if self.end is None else self.end.offset


def _source_nodes(program: ClosedProgram, sites: Mapping[str, Mapping], node):
    """Group checked uses by recorded authored origin, including expressions never reached."""
    by_origin: dict[Origin, list[str]] = {}
    for body in (program.tree["body"], *(item["body"] for item in program.tree["definitions"].values())):
        for expression in _ast_nodes(body):
            if (origin := _origin(expression)) is not None:
                by_origin.setdefault(origin, [])
    for site, expression in sites.items():
        if (origin := _origin(expression)) is not None:
            by_origin[origin].append(site)
    return {
        origin: node("source", (origin.file, origin.line, origin.column, origin.form),
                     label=_label(rows[0].rsplit(SEPARATOR, 1)[-1]) if rows else f"{origin.file}:{origin.line}",
                     origin=origin, sites=tuple(rows), status="source")
        for origin, rows in by_origin.items()
    }


@dataclass
class _Revision:
    program: ClosedProgram
    offset: int | None
    scope: tuple
    sites: dict[str, Mapping] = field(init=False)
    sources: dict[Origin, Node] = field(init=False)
    activations: dict[tuple[str, ...], Node] = field(default_factory=dict)

    def __post_init__(self):
        self.sites = site_nodes(self.program)
        self.sources = _source_nodes(self.program, self.sites, self.node)

    def node(self, kind: str, occurrence, **fields) -> Node:
        key = _selection_key(self.scope, kind, self.program.digest, self.offset, occurrence)
        return Node(key, kind, self.program.digest, self.offset, **fields)

    def edit_sources(self, index, positions, attempts):
        """Match owner-local performs to checked frames, including repeated calls and dynamic indices."""
        owners = {id(node): (owner, node["site"]) for owner, node in _closed_nodes(self.program)
                  if node.get("k") == "perform"}
        sites, uses = defaultdict(list), defaultdict(list)
        for identity, node in self.sites.items():
            sites[owners.get(id(node))].append(identity)
        for attempt in attempts:
            if attempt.revision_offset == self.offset:
                node = class_in(self.sites, attempt.identity)
                uses[owners.get(id(node))].append(attempt.key)

        for row, checked in index.rows.items():
            start = positions[row]
            pairs = dict.fromkeys((use.owner, use.site) for use in checked if use.site is not None)
            yield self.node(
                "source", astuple(row), _edit_scope=self.scope,
                label=f"{row.file}:{start.line}:{start.column}", status="source",
                origin=Origin(row.file, start.line, start.column, row.form_path), edit_origin=row,
                checked_uses=checked, _source_bytes=index.sources[row.file], actions=frozenset({"inspect", "edit"}),
                sites=tuple(identity for pair in pairs for identity in sites[pair]),
                uses=tuple(key for pair in pairs for key in uses[pair]),
            )

    def parent(self, activation: tuple[str, ...]) -> str | None:
        parent = None
        for end, segment in enumerate(activation, 1):
            path = activation[:end]
            if path not in self.activations:
                self.activations[path] = self.node("activation", path, label=_label(segment), parent=parent,
                                                   identity=SEPARATOR.join(path), activation=path, status="scope")
            parent = self.activations[path].key
        return parent

    def start(self, entry: JournalEntry) -> Node:
        row = entry.data
        identity, ordinal = row["identity"], row["attempt"]
        result_path = attempt_result_path(identity, ordinal)
        if row["result_path"] != result_path:
            raise RunAuthorityError("attempt result locator disagrees with its checked identity and ordinal")
        checked = class_in(self.sites, identity)
        if checked is None:
            raise RunAuthorityError("attempt has no checked effect source")
        *path, leaf = identity.split(SEPARATOR)
        activation = tuple(path)
        origin = _origin(checked)
        source = self.sources.get(origin)
        return self.node(
            "attempt", (identity, ordinal, entry.offset), label=_label(leaf),
            status="running", parent=self.parent(activation), activation=activation,
            identity=identity, effect_class=checked["class"], origin=origin,
            source=None if source is None else source.key, attempt=ordinal,
            start_offset=entry.offset, result_path=result_path,
        )

    def lead(self, entry: JournalEntry, snapshot: MemoSnapshot, history: _History) -> Node:
        scope, agent = entry.data["scope"], entry.data["agent"]
        *path, leaf = scope.split(SEPARATOR)
        origin = _origin(class_in(self.sites, scope))
        source = self.sources.get(origin)
        allocation = history.current[agent].node
        return self.node(
            "lead", (scope, agent, entry.offset), label=_label(leaf), identity=scope,
            activation=tuple(path), parent=self.parent(tuple(path)), origin=origin,
            source=None if source is None else source.key, agent=agent, agent_key=allocation.key,
            status="closed" if scope in snapshot.live.scope_closes else "unopened",
        )


class _History:
    def __init__(self):
        self.attempts: dict[tuple[str, int], _Attempt] = {}
        self.current: dict[str, _Attempt] = {}
        self.sessions: dict[str, tuple[str, list[str]]] = {}

    def start(self, node: Node, reservation: JournalEntry | None):
        # The reducer verifies the reservation against this start and allocation.
        if reservation is not None and reservation.data["agent"] is not None:
            allocation = self.current[reservation.data["agent"]].node
            node = replace(node, agent=allocation.identity, agent_key=allocation.key)
        if (previous := self.current.get(node.identity)) is not None:
            previous.node = replace(previous.node, status="superseded", write_exclusion="attempt was superseded")
        attempt = _Attempt(node)
        self.attempts[node.identity, node.attempt] = self.current[node.identity] = attempt

    def cut(self, entry: JournalEntry):
        cut = entry.data[_CUT_FIELDS[entry.data["record"]]]
        if cut is None:
            return
        for identity, attempt in tuple(self.current.items()):
            if attempt.boundary >= cut:
                attempt.node = replace(attempt.node, status="invalidated", invalidated_at=entry.offset,
                                       write_exclusion="attempt was invalidated")
                del self.current[identity]

    def committed(self, attempt: _Attempt, entry: JournalEntry):
        row = entry.data
        node = attempt.node
        attempt.end = entry
        attempt.node = replace(node, status="completed", outcome="completed", outcome_offset=entry.offset,
                               result_digest=row["result_digest"], exchange_digest=row.get("exchange_digest"),
                               exchange_omissions=tuple(row.get("exchange_omissions", ())))
        if node.effect_class == "agent":
            attempt.node = replace(attempt.node, agent=node.identity, agent_key=node.key)
            self.sessions[node.key] = node.identity, []
        elif node.effect_class == "agent_turn":
            proof = row["proof"]
            allocation = self.current[proof["agent"]].node
            previous = self.current[proof["predecessor"]].node.key if proof["predecessor"] is not None else None
            attempt.node = replace(attempt.node, agent=allocation.identity, agent_key=allocation.key,
                                   predecessor=previous, predecessor_known=True)
            self.sessions[allocation.key][1].append(node.key)

    def apply(self, entry: JournalEntry):
        row = entry.data
        kind = row["record"]
        if kind in _CUT_FIELDS:
            self.cut(entry)
        elif kind == "committed":
            self.committed(self.attempts[row["identity"], row["attempt"]], entry)
        elif kind == "failed":
            attempt = self.current.pop(row["identity"])
            attempt.end = entry
            attempt.node = replace(attempt.node, status="failed", outcome="failed", outcome_offset=entry.offset,
                                   failure_code=row["code"])

    def nodes(self, snapshot: MemoSnapshot, active: bool):
        for key, attempt in self.attempts.items():
            node = attempt.node
            if key in snapshot.unsettled_coordinators:
                node = replace(node, status="settling")
            elif node.status == "running" and node.identity in snapshot.suspensions:
                request = snapshot.pending_starts[node.identity].data["host_request"]
                node = replace(node, status="suspended", request_id=request["request_id"],
                               request_deadline=request["deadline"])
            elif node.status == "running" and not active:
                node = replace(node, status="interrupted")
            yield node


def _edit_sources(files, authority, revision, attempts):
    if files is None or authority.source_bundle is None:
        return ()
    from .live_source import read_edit_evidence

    try:
        index, positions = read_edit_evidence(files, authority.source_bundle, revision.program)
    except (OSError, SafeTreeError, ValueError, TypeError, RecursionError):
        # The companion is optional navigation evidence. Only a writer may restore it.
        return ()
    return tuple(revision.edit_sources(index, positions, attempts)) if index is not None else ()


def _project_history(authority, snapshot, workspace, *, active, status, edit_files=None) -> Projection:
    root = authority.run_root
    bound = _workspace(authority, workspace)
    scope = (None if bound is None else os.fspath(bound), os.fspath(root.parent), root.name,
             canonical_sha256(authority.header))
    lineage = (*authority.earlier, (authority.program, None))
    offsets = (None, *snapshot.lineage.record_offsets)
    revisions = [_Revision(program, offset, scope) for (program, _), offset in zip(lineage, offsets, strict=True)]
    by_revision = {(revision.program.digest, revision.offset): revision for revision in revisions}
    history = _History()
    leads = []
    revision_offset = None
    for entry in snapshot.entries:
        kind = entry.data["record"]
        if kind in {"started", "live_scope_entered"}:
            program = authority.program_at(entry.offset)
            revision = by_revision[program.digest, revision_offset]
            if kind == "started":
                reservation = snapshot.live.turns.get((entry.data["identity"], entry.data["attempt"]))
                history.start(revision.start(entry), reservation)
            else:
                if authority.source_lineage and entry.data["scope"] not in snapshot.live.scope_closes:
                    revision = revisions[-1]
                leads.append(revision.lead(entry, snapshot, history))
        else:
            history.apply(entry)
        if kind == "rebased":
            revision_offset = entry.offset
    attempts = tuple(history.nodes(snapshot, active))
    uses = defaultdict(list)
    for node in (*attempts, *leads):
        if node.source is not None:
            uses[node.source].append(node.key)
    scopes = tuple(node for revision in revisions for node in revision.activations.values())
    sources = tuple(
        replace(node, uses=tuple(uses[node.key])) for revision in revisions for node in revision.sources.values()
    )
    sessions = tuple(Session(agent, key, tuple(turns)) for key, (agent, turns) in history.sessions.items())
    edits = () if authority.retired else _edit_sources(edit_files, authority, revisions[-1], attempts)
    return Projection(authority.program.digest, snapshot.complete_bytes, status,
                      (*scopes, *leads, *attempts, *sources, *edits), sessions, retired=authority.retired)


@contextmanager
def _inspection(run: Path, workspace: Path | None, *, controls=False, operator=None, edits=False):
    try:
        with closing(WorkspaceFiles(run)) as files:
            root = files.workspace
            if _authority_sibling_present(files, "state.json") and not has_evaluated_authority(root, run_files=files):
                raise _RetiredRunError(retired_run_refusal(root.name))
            with _capture_evaluated_run(root, run_files=files) as capture:
                projection = _project_history(capture.authority, capture.snapshot, workspace,
                                              active=capture.active, status=capture.status,
                                              edit_files=files if edits else None)
                if controls:
                    from .live_control import report_live
                    live = report_live(capture, files, workspace=workspace, history=projection, operator=operator)
                    if live is not None:
                        projection = _with_controls(projection, live)
                    projection = _with_forks(capture, projection, workspace)
            yield capture, projection
            if not run_root_matches_fd(root, files.root_fd):
                raise RunAuthorityError("run directory changed during inspection")
    except (OSError, SafeTreeError) as exc:
        raise RunAuthorityError(f"cannot open the run directory for inspection: {exc}") from exc


def project(run: Path, *, workspace: Path | None = None) -> Projection:
    """Project one verified prefix and its optional pinned edit index without reading the checkout."""
    with _inspection(run, workspace, controls=True, edits=True) as (_, projection):
        return projection


def native_actions(node: Node) -> frozenset[str]:
    """Only explicitly checked evidence grants a native action. Steering is mediated."""
    if (node.kind == "attempt" and node.effect_class == "agent_turn" and node.status == "completed"
            and node.fork_binding is not None):
        return node.actions & {"fork"}
    return frozenset()


def _fork_source(capture, node, workspace):
    from .commands import workspace_relative_path

    snapshot = capture.snapshot
    commit = snapshot.active_commits.get(node.identity)
    if (capture.authority.retired or capture.active or capture.status != "completed"
            or commit is None or commit.offset != node.outcome_offset
            or node.status != "completed" or node.effect_class != "agent_turn"):
        return None
    row = commit.data
    proof = row["proof"]
    if "checkpoint" not in proof or _exchange_for(capture.files, node).status not in {"verified", "truncated"}:
        return None
    descriptor = snapshot.active_commits[proof["agent"]].data["value"]
    if descriptor["provider"] not in {"pi", "pi_metered"}:
        return None
    from orchestrator.providers.adapters import PI

    adapter = PI.require()
    adapter.fork_policy(descriptor["policy"])
    previous = snapshot.active_commits.get(proof["predecessor"])
    prior = {} if previous is None else previous.data["proof"]
    before = None if previous is None else NativePosition.from_record(prior["position"])
    if previous is not None and prior["locator"] != proof["locator"]:
        return None
    root = capture.authority.run_root
    workspace = workspace or _workspace(capture.authority, None)
    if workspace is None:
        return None
    marker = workspace_relative_path(workspace, root / node.result_path)
    prompt = capture.files.read(Path(node.result_path).with_name("prompt.txt"), max_bytes=PI_CHECKPOINT_MAX_BYTES)
    if _exchange_digest(prompt) != row["input_parts"]["prompt"]:
        return None
    raw = adapter.native_store(proof["adapter"]).checked_checkpoint(
        proof, after=before, prior_checkpoint=prior.get("checkpoint"), marker=marker,
        prompt=prompt.decode("utf-8"), result_digest=row["result_digest"])
    if _exchange_digest(capture.files.read(node.result_path, max_bytes=_EXCHANGE_LIMIT)) != node.result_digest:
        return None
    binding = canonical_sha256([node.key, row, descriptor])
    return binding, raw, descriptor["policy"]


def _with_forks(capture, projection, workspace):
    if capture.authority.retired or capture.active or capture.status != "completed":
        return projection
    heads = {session.turns[-1] for session in projection.sessions if session.turns}

    def decorate(node):
        if node.key in heads:
            try:
                source = _fork_source(capture, node, workspace)
            except (OSError, SafeTreeError, ValueError, TypeError, KeyError, RecursionError):
                return node
            if source is not None:
                return replace(node, fork_binding=source[0], actions=node.actions | {"fork"})
        return node

    return replace(projection, nodes=tuple(decorate(node) for node in projection.nodes))


def checked_fork(run: Path, workspace: Path, selected: Node):
    """Never act on the advertised binding alone. Recheck the current run and full native file."""
    try:
        with _capture_evaluated_run(run) as capture:
            projection = _project_history(capture.authority, capture.snapshot, workspace,
                                          active=capture.active, status=capture.status)
            node = _select(projection, selected.key, "inspect")
            source = _fork_source(capture, node, workspace)
            if (source is not None and source[0] == selected.fork_binding
                    and run_root_matches_fd(run, capture.files.root_fd)):
                return source[1:]
    except (OSError, SafeTreeError, ValueError, TypeError, KeyError, RecursionError):
        pass
    raise SelectionError("action_unavailable", "the exact Pi checkpoint could not be verified")


def _with_controls(projection: Projection, live: Mapping) -> Projection:
    """Add offered actions to the same occurrence captured for the writer's frontier check."""
    turns = {row["selection"]: row for row in live["turns"]}
    scopes = {row["scope"]: row for row in live["scopes"]}
    requests = defaultdict(list)
    deliveries = defaultdict(list)
    for row in live["requests"]:
        requests[row["target"]].append(row)
    for row in live["deliveries"]:
        deliveries[row["target"]].append(row["disposition"])

    def decorate(node):
        if node.kind == "lead":
            row = scopes[node.identity]
            return replace(node, status=row["status"], predecessor=row["predecessor"], predecessor_known=True,
                           actions=node.actions.union(row["actions"]), write_exclusion=row.get("write_exclusion", ""))
        if (turn := turns.get(node.key)) is None:
            return node
        key = turn["key"]
        questions = requests[key]
        actions = node.actions.union(turn["actions"], *(row["actions"] for row in questions))
        request = questions[0] if len(questions) == 1 else {}
        return replace(node, actions=actions, route=SEPARATOR.join(turn["route"]),
                       request_id=request.get("key"), request_deadline=request.get("deadline"),
                       delivery=deliveries[key][-1] if deliveries[key] else None,
                       write_exclusion=turn.get("write_exclusion", ""))

    return replace(projection, controls=live, nodes=tuple(decorate(node) for node in projection.nodes))


def _select(projection: Projection, selection: str, action: str) -> Node:
    matches = [node for node in projection.nodes if node.key == selection]
    if len(matches) != 1:
        raise SelectionError("selection_ambiguous" if matches else "selection_absent",
                             "selection does not identify one occurrence in this run")
    (node,) = matches
    if action not in node.actions:
        raise SelectionError("action_unavailable", node.write_exclusion)
    return node


def resolve(run: Path, selection: str, action: str, *, workspace: Path | None = None) -> Node:
    """Match one opaque key and check the advertised action. Only the writer can authorize it."""
    return _select(project(run, workspace=workspace), selection, action)


def exchange(run: Path, selection: str, *, workspace: Path | None = None) -> Exchange:
    """Read exchange bytes through the same pinned run directory as the checked selection."""
    with _inspection(run, workspace) as (capture, projection):
        node = _select(projection, selection, "inspect")
        return _exchange_for(capture.files, node)


def _exchange_for(files: WorkspaceFiles, node: Node) -> Exchange:
    if node.kind != "attempt" or node.effect_class not in {"provider", "agent_turn"}:
        raise SelectionError("action_unavailable", "selection is not a provider or agent attempt")
    if node.exchange_digest is None:
        return Exchange(None, (), "unavailable")
    return _read_exchange(files, node)


def recent_activity(files: WorkspaceFiles, node: Node) -> str | None:
    """Read a small, confined tail from the selected attempt, never a native transport transcript."""
    if node.kind != "attempt" or node.status not in {"running", "settling"}:
        return None
    path = Path(node.result_path).with_name("activity.txt")
    try:
        with files.open_read(path) as source:
            size = os.fstat(source.fileno()).st_size
            source.seek(max(0, size - 8192))
            tail = source.read(8192).decode("utf-8", "replace")
    except (OSError, SafeTreeError):
        return None
    return terminal_safe_text(tail)


def _read_exchange(files: WorkspaceFiles, node: Node) -> Exchange:
    path = Path(node.result_path).with_name(_EXCHANGE_NAME)
    omissions = node.exchange_omissions
    try:
        with files.open_read(path) as source:
            content = _read_exchange_bytes(source)
        if _exchange_digest(content) != node.exchange_digest:
            return Exchange(None, omissions, "corrupt")
        text = content.decode("utf-8")
    except FileNotFoundError:
        return Exchange(None, omissions, "missing")
    except (OSError, UnicodeDecodeError):
        return Exchange(None, omissions, "corrupt")
    return Exchange(text, omissions, "truncated" if "truncated" in omissions else "verified")


def _read_exchange_bytes(source) -> bytes:
    info = os.fstat(source.fileno())
    if info.st_mode & 0o077 or info.st_nlink != 1:
        raise OSError("exchange must be private to the owner")
    content = source.read(_EXCHANGE_LIMIT + 1)
    if len(content) > _EXCHANGE_LIMIT:
        raise OSError("exchange exceeds its byte limit")
    return content


def _freeze_exchange(attempt, committed, native_turn: str) -> dict:
    """Publish a display projection of the resolved task and validated completion."""
    resolved = attempt.resolved.provider if committed["effect_class"] == "agent_turn" else attempt.resolved
    cut = resolved.canonical_cut
    omissions = set(EXCHANGE_BASE_OMISSIONS)
    if cut is None:
        omissions.add("prompt")
    prompt = b"" if cut is None else cut.task_slice
    value = committed["value"]
    reply = value if isinstance(value, str) else _bounded_exchange_json(value)
    private_values = (native_turn, committed.get("proof", {}).get("locator"))
    prompt, reply = (_exchange_section(text, private_values, omissions) for text in (prompt, reply))
    content = b"Prompt\n" + prompt + b"\n\nResult\n" + reply + b"\n"
    try:
        attempt.attempt_files.publish_new(_EXCHANGE_NAME, content)
    except FileExistsError:
        if not attempt.recovered:
            raise
        with attempt.attempt_files.open_read(_EXCHANGE_NAME) as staged:
            if _read_exchange_bytes(staged) != content:
                raise
            # The first writer may have stopped between rename and directory sync.
            os.fsync(staged.fileno())
            os.fsync(attempt.attempt_files.root_fd)
    return {"exchange_digest": _exchange_digest(content), "exchange_omissions": sorted(omissions)}


def _bounded_exchange_json(value) -> bytes | None:
    """Bound traversal and scalar sizes before handing a display result to the JSON encoder."""
    remaining = _EXCHANGE_SECTION_LIMIT - 1
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, (dict, list)):
            mapping = isinstance(item, dict)
            remaining -= len(item) * (2 if mapping else 1)
            if remaining < 0:
                return None
            pending.extend(item)
            if mapping:
                pending.extend(item.values())
        elif isinstance(item, str):
            remaining -= len(item)
        elif isinstance(item, int):
            remaining -= item.bit_length() // 3
        elif isinstance(item, float):
            remaining -= 24
        if remaining < 0:
            return None
    return canonical_json_bytes(value)


def _exchange_section(text: str | bytes | None, private_values: tuple, omissions: set[str]) -> bytes:
    if text is not None and len(text) <= _EXCHANGE_SECTION_LIMIT:
        decoded = text.decode("utf-8") if isinstance(text, bytes) else text
        safe = html.escape(_redact_display(decoded, private_values), quote=False)
        if safe != decoded:
            omissions.add("sanitized")
        content = safe.encode("utf-8")
        if len(content) <= _EXCHANGE_SECTION_LIMIT:
            return content
    # Dropping the whole section avoids displaying a prefix of a credential or path.
    omissions.add("truncated")
    return b"[omitted: size limit]"


def _redact_display(text: str, private_values: tuple) -> str:
    if any(_CREDENTIAL_KEY.search(key[1]) for key in _CREDENTIAL_ASSIGNMENT.finditer(text)):
        return "[redacted: credential assignment]"
    safe = _PRIVATE_TEXT.sub("[redacted]", text)
    for value in private_values:
        if value:
            safe = safe.replace(value, "[redacted]")
    return terminal_safe_text(safe)


def _exchange_digest(content: bytes) -> str:
    return "sha256:" + sha256(content).hexdigest()
