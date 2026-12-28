"""Preparation and reuse checks for reached evaluated effects."""

from __future__ import annotations

from contextlib import ExitStack, closing, nullcontext
import hashlib
import time
import stat
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

from orchestrator.workflow.evaluated.attempts import _retry_baseline, attempt_paths, retry_change_admitted
from orchestrator.workflow.evaluated.closure import (ClosureEvidenceError, FrozenClosureChanged, PriorEvidenceUnbindable,
                                                    cache_directories, resolve_command_evidence)
from orchestrator.workflow.evaluated.closure_evidence import parse_command_evidence_key
from orchestrator.workflow.evaluated.commands import (
    CommandPerformerError,
    CommandTemplateError,
    render_command_argv,
    workspace_relative_path,
)
from orchestrator.workflow.evaluated.confined_dispatch import image_implementation_files
from orchestrator.workflow.evaluated.memo import MemoSnapshot
from orchestrator.workflow.evaluated.values import coerce_evaluated_value
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles
from .authority import RunAuthority, workspace_result_locator, _require_retained_root
from .agent_sessions import resolve_allocation_input
from .agent_turns import AgentTurnError, live_turn_input, resolve_turn_input, turn_dependencies, validate_turn
from .agent_turn_recovery import classify_pending_turn, latest_failure
from .declaration import declaration_subject, replay_parts, written_subject
from .memo import MemoError
from .inputs import (DocumentInputError, command_binding_frozen, command_binding_kind, command_binding_scope,
                     prepare_command_document)
from . import phased_providers
from .providers import (AGY_FORK_DELIVERY_NAME, DELIVERY_NAMES_BY_DIGEST, FILE_DELIVERY_NAME, PHASED_DELIVERY_NAME,
                        SLASH_DELIVERY_NAME, check_output_slots, resolve_provider_input, ProviderTimeoutNonpositive)
from .prompts import TEXT_DELIVERY_NAME, is_text_result
from .run_ref import require_run_ref_root, resolve_run_ref_input, validate_evaluated_run_ref


class _PreflightRefusal(RuntimeError):
    def __init__(self, code: str, message: str, *, identity: str | None = None) -> None:
        self.code = code
        self.preflight = True
        self.identity = identity
        super().__init__(message)


class _EffectInputDiverged(_PreflightRefusal):
    """`changed_files` are implementation-file keys; whether the step is committed is read from the memo."""

    def __init__(self, identity: str, detail: str, *, changed_parts=(), changed_files=()) -> None:
        super().__init__(
            "effect_input_diverged",
            f"{identity}: effect input diverged ({detail})",
            identity=identity,
        )
        self.changed_parts, self.changed_files = list(changed_parts), list(changed_files)


def _replay_committed_effect(authority, node, operands, identity, reader, commit, workspace, snapshot, owner, *,
                             launch_workspace=None, confined=None, releases=frozenset(), profile_check=None):
    resolved, parts, _implementation_files = _resolve_effect_input(
        authority, node, operands, identity, workspace, reader,
        commit, None, None, commit.data["result_path"],
        check_command_destinations=False, owner=owner, launch_cwd=resolve_launch_cwd(workspace, launch_workspace, identity=identity, previous=commit, recorded=confined is not None),
        confined=confined, snapshot=snapshot, releases=releases,
    )
    dependencies = effect_dependencies(operands, launch_workspace, releases)
    if node["class"] == "agent_turn":
        dependencies = list(turn_dependencies(resolved, dependencies))
    result = _reuse_effect_commit(
        authority, commit, node, identity, parts, canonical_sha256(parts), dependencies,
        implementation_files=_implementation_files,
    )
    key = identity, commit.data["attempt"]
    if profile_check is not None:
        profile_check(node, resolved, key)
    settled = key in snapshot.settlements
    if node["class"] == "run_ref":
        validate_evaluated_run_ref(authority, resolved, identity, workspace, commit, settled=settled)
    elif node["class"] == "provider_phased":
        validate_phased_commit(authority, node, resolved, identity, commit, workspace)
    elif node["class"] == "agent_turn":
        validate_turn(authority, resolved, identity, commit, settled=settled)
    return result



def _phased_attempt_directory(row):
    directory = f"effects/{hashlib.sha256(row['identity'].encode('utf-8')).hexdigest()}/attempt-{row['attempt']}"
    if row["result_path"] != directory + "/result.json":
        raise ValueError("phased result path differs from exact memo-derived attempt")
    return Path(directory)


def open_phased_attempt(authority, row, *, create=False):
    """Walk exact memo-derived components, proving absence at the first missing leaf."""
    directory = _phased_attempt_directory(row)
    with ExitStack() as owners:
        root = authority.run_files
        if root is None:
            root = owners.enter_context(closing(WorkspaceFiles(authority.run_root)))
        opened = []

        def revalidate():
            _require_retained_root(root)
            for parent, name, child in opened:
                linked, pinned = parent.stat(name), os.fstat(child.root_fd)
                if (not stat.S_ISDIR(linked.st_mode)
                        or (linked.st_dev, linked.st_ino) != (pinned.st_dev, pinned.st_ino)):
                    raise ValueError("phased attempt ancestor replaced")
            _require_retained_root(root)

        parent = root
        for component in directory.parts:
            revalidate()
            try:
                child = parent.subroot(component)
            except FileNotFoundError:
                revalidate()
                try:
                    parent.stat(component)
                except FileNotFoundError:
                    revalidate()
                    if not create:
                        return None
                else:
                    raise ValueError("phased attempt path changed during absence admission")
                revalidate()
                child = parent.mkdir_exclusive(component)
            owners.enter_context(closing(child))
            opened.append((parent, component, child))
            parent = child
        revalidate()
        pinned = parent.duplicate()
        pinned._phased_ancestor_bindings = tuple((files.workspace, os.fstat(files.root_fd).st_dev,
            os.fstat(files.root_fd).st_ino) for files in (root, *(child for _, _, child in opened)))
        return pinned


def phased_candidate_declarations(resolved, workspace, authority, result_path):
    # This projection reads declarations only; committed recovery never opens candidates.
    return [dict(contract_ordinal=index, role="expected_output", logical_name=row["name"],
            workspace_relative_path=row["path"]) for index, row in enumerate(resolved.expected_outputs)] + [
        dict(contract_ordinal=len(resolved.expected_outputs), role="structured_bundle",
            logical_name="__structured_result_bundle__",
            workspace_relative_path=workspace_relative_path(workspace, authority.run_root / result_path))]


def validate_phased_commit(authority, node, resolved, identity, commit, workspace):
    row = commit.data
    phased_providers.validate_phased_commit_proof(row["proof"], identity=identity,
        attempt=row["attempt"], input_digest=row["input_digest"], result_path=row["result_path"],
        result_digest=canonical_sha256(row["value"]), canonical_prompt_sha256=resolved.input_parts["prompt"],
        candidates=phased_candidate_declarations(resolved, workspace, authority, row["result_path"]))
    files = open_phased_attempt(authority, row)
    if files is not None:
        with closing(files):
            phased_providers.validate_phased_settlement_receipt(files, row["proof"])


def check_phased_retry(authority, node, operands, identity, reader, workspace, owner, baseline,
        *, launch_cwd=None, cleanup=False):
    """Validate the old memo attempt before either cleanup or a new live budget."""
    if node["class"] != "provider_phased" or baseline is None:
        return
    try:
        row = baseline.data
        files = open_phased_attempt(authority, row)
        if files is None:
            return
        with closing(files):
            # Receipt absence precedes every dispatch. Never clean candidates in this case.
            phased_providers._check_attempt_root(files)
            try:
                files.stat("phased-attempt.json")
            except FileNotFoundError:
                phased_providers._check_attempt_root(files)
                return
            resolved, _parts, _ = _resolve_effect_input(authority, node, operands, identity, workspace, reader,
                None, baseline, None, row["result_path"], owner=owner, launch_cwd=launch_cwd)
            receipt = phased_providers._load_receipt(files)
            declarations = phased_candidate_declarations(resolved, workspace, authority, row["result_path"])
            reservation = phased_providers.validate_phased_attempt_receipt(receipt, identity=identity,
                attempt=row["attempt"], input_digest=row["input_digest"], result_path=row["result_path"],
                candidates=declarations, transport_root=Path('/tmp'))
            if receipt["state"] == "settled":
                raise ValueError("uncommitted phased attempt has a settled receipt")
            if receipt["state"] == "prepared":
                phased_providers.validate_phased_commit_proof(receipt["proof"],
                    canonical_prompt_sha256=row["input_parts"]["prompt"])
            if receipt["state"] == "abandoned":
                return
            deadline = time.monotonic() + 30.0
            phased_providers.PhasedSubmitEndpoint.inspect_owned(reservation, deadline=deadline)
            if cleanup:
                from types import SimpleNamespace
                with closing(WorkspaceFiles(workspace)) as workspace_files:
                    old = SimpleNamespace(authority=authority, node=node, identity=identity,
                        ordinal=row["attempt"], result_path=row["result_path"], input_digest=row["input_digest"],
                        resolved=resolved, workspace=workspace, workspace_files=workspace_files,
                        attempt_files=files, launch_cwd=launch_cwd)
                    phased_providers.recover_phased_provider_attempt(old, deadline=deadline, transport_root=Path('/tmp'))
    except (OSError, ValueError, RuntimeError) as exc:
        raise _PreflightRefusal("provider_phased_cleanup_failed", f"{identity}: exact old attempt unresolved: {exc}") from exc

def _check_resume_boundary(authority, snapshot, node, operands, identity, reader, workspace, owner,
                           *, reached_frontiers=frozenset(), launch_workspace=None, confined=None, releases=frozenset()) -> None:
    _ensure_effect_can_start(snapshot, identity, allow_unsettled=True, reached_frontiers=reached_frontiers)
    if node["class"] == "run_ref":
        require_run_ref_root(authority)
    baseline = _retry_baseline(snapshot, identity, snapshot.latest_starts.get(identity))
    if node['class'] == 'request_input' and identity in snapshot.pending_starts:
        from .host_input import validate_checked_request, resolve_request_input
        started = snapshot.pending_starts[identity]
        request = validate_checked_request(authority, node, started)
        resolved = resolve_request_input(node, operands, workspace=workspace)
        if (canonical_sha256(resolved.input_parts) != started.data['input_digest']
                or effect_dependencies(operands, releases=releases) != request['depends_on']):
            raise _EffectInputDiverged(identity, 'pending host request semantic inputs changed')
    launch_cwd = resolve_launch_cwd(workspace, launch_workspace, identity=identity, previous=baseline)
    if launch_cwd is not None and baseline is not None:
        _check_retry_cwd(identity, baseline, workspace, launch_cwd)
    if node["class"] == "command" and baseline is not None:
        _ordinal, attempt_directory, result_path = attempt_paths(snapshot, identity)
        _resolve_effect_input(
            authority, node, operands, identity, workspace, reader,
            None, baseline, attempt_directory, result_path, owner=owner,
            check_command_destinations=False, launch_cwd=launch_cwd, confined=confined, snapshot=snapshot, releases=releases,
        )
    elif (node["class"] == "provider" and identity in snapshot.pending_starts
            or node["class"] == "provider_phased"):
        _ordinal, attempt_directory, result_path = attempt_paths(snapshot, identity)
        _resolve_effect_input(
            authority, node, operands, identity, workspace, reader,
            None, baseline, attempt_directory, result_path, owner=owner,
            launch_cwd=launch_cwd, snapshot=snapshot, releases=releases,
        )
    check_phased_retry(authority, node, operands, identity, reader, workspace, owner, baseline,
        launch_cwd=launch_cwd)
    _check_pending_turn(authority, snapshot, node, operands, identity, reader, workspace, launch_cwd)
    if baseline is not None and node.get("repeat") == "never":
        raise _PreflightRefusal(
            "lexical_restore_pending_effect_unsafe",
            f"{identity}: effect declares that it must not be repeated",
            identity=identity,
        )


def _check_pending_turn(authority, snapshot, node, operands, identity, reader, workspace, launch_cwd) -> None:
    """Read-only: a later turn whose latest attempt closed `agent_turn_result_invalid` refuses with that code; a pending
    agent turn is classified at its own result path (probe only, nothing signalled): `unresolved` refuses;
    `not_dispatched` and `bootstrap`, which a new dispatch follows, refuse when the turn's output slots collide
    (`check_output_slots`) and are otherwise admitted (bootstrap writes under the lock); `needs_quiescence` and
    `recoverable` are admitted."""
    if node["class"] != "agent_turn":
        return
    failure = latest_failure(snapshot, identity)
    if failure is not None and failure["code"] == "agent_turn_result_invalid":
        raise _PreflightRefusal("agent_turn_result_invalid", f"{identity}: attempt {failure['attempt']} returned an invalid result")
    pending = snapshot.pending_starts.get(identity)
    if pending is None:
        return
    resolved, _parts, _files = _resolve_effect_input(authority, node, operands, identity, workspace, reader, None, pending,
        None, pending.data["result_path"], owner=None, launch_cwd=launch_cwd, snapshot=snapshot)
    classified = classify_pending_turn(authority, node, identity, snapshot, workspace, resolved, probe_only=True)
    if classified.disposition == "unresolved":
        raise _PreflightRefusal("agent_turn_unresolved", f"{identity}: {classified.detail}")
    if classified.disposition in ("not_dispatched", "bootstrap"):   # a new dispatch follows; recovered work is not checked
        check_output_slots(resolved.provider_node, resolved.provider, workspace=workspace,
            result_path=workspace_relative_path(workspace, authority.run_root / pending.data["result_path"]))


def _resolve_effect_input(
    authority, node, operands, identity, workspace, reader,
    commit, baseline, attempt_directory, result_path, *, owner, workspace_files=None, check_command_destinations=True, launch_cwd=None,
    confined=None, snapshot=None, fresh_delivery=None, observation=None, observer_timeout=None, releases=frozenset(),
):
    """Resolve the reached effect; `snapshot` is required for `agent_turn`. `fresh_delivery` is the rendering a
    fresh attempt of a provider call uses when not the current default (`runtime.prepare_effect` chooses it).

    `confined` takes C4 evidence from image bytes and a committed effect's clone
    inputs from its verified attempt snapshot (P1, Q2).
    """
    from .observer import input_context
    context = input_context(snapshot, identity)
    observation = context.get("observation", observation)
    observer_timeout = context.get("observer_timeout", observer_timeout)
    if launch_cwd is not None and (commit is not None or baseline is not None):
        _check_retry_cwd(identity, commit or baseline, workspace, launch_cwd)
    if node["class"] == "command":
        resolved, parts, implementation_files = _resolve_command_input(authority, node, operands, identity, owner, workspace,
            commit, baseline, attempt_directory, result_path, workspace_files, check_command_destinations, launch_cwd,
            confined, snapshot)
    else:
        resolved, parts = _resolve_external_input(authority, node, operands, identity, workspace, reader,
            commit, result_path, launch_cwd, snapshot, fresh_delivery, observation)
        implementation_files = {}
    reservation = _recorded_live_input(snapshot, node, commit or baseline, identity, result_path)
    if reservation is not None:
        resolved, parts = recorded_live_input(authority, node, workspace, result_path, resolved, parts, reservation.data)
    if launch_cwd is not None:
        parts["launch_cwd"] = _cwd_digest(workspace, launch_cwd)
    if observer_timeout is not None and node['class'] in {'provider', 'agent_turn'}:
        from .observer import bounded_input
        resolved, parts = bounded_input(resolved, parts, observer_timeout)
    if releases and node['class'] != 'request_input':
        parts['wait_releases'] = release_digest(snapshot, releases)
    return resolved, parts, implementation_files


def _recorded_live_input(snapshot, node, record, identity, result_path):
    if (snapshot is None or node["class"] not in {"agent_turn", "provider"} or record is None
            or record.data["result_path"] != result_path):
        return None
    return snapshot.live.turns.get((identity, record.data["attempt"]))


def recorded_live_input(authority, node, workspace, result_path, resolved, parts, row):
    profile = row.get("profile")
    if node["class"] == "provider":
        return managed_provider_input(authority, node, workspace, result_path, resolved, parts, profile)
    return live_turn_input(authority, workspace, result_path, resolved, parts,
                           profile=profile, service_input=row.get("service_input"))


def managed_provider_input(authority, node, workspace, result_path, resolved, parts, profile):
    if profile is None:
        return resolved, parts
    from .live_profiles import provider_terminal_input
    marker = workspace_relative_path(workspace, authority.run_root / result_path)
    resolved = provider_terminal_input(resolved, node, profile, marker)
    return resolved, {**parts, **resolved.input_parts}


def _resolve_external_input(authority, node, operands, identity, workspace, reader, commit, result_path, launch_cwd, snapshot,
                            fresh_delivery=None, observation=None):
    if node['class'] == 'request_input':
        from .host_input import resolve_request_input
        resolved = resolve_request_input(node, operands, workspace=workspace)
        return resolved, dict(resolved.input_parts)
    if node["class"] == "run_ref":
        require_run_ref_root(authority)
        return resolve_run_ref_input(node, operands)
    if node["class"] == "agent":
        return resolve_allocation_input(node, operands)
    try:
        if node["class"] == "agent_turn":
            resolved = _resolve_turn_effect_input(authority, node, operands, identity, workspace, reader,
                commit, result_path, launch_cwd, snapshot, observation)
        else:
            resolved = _resolve_provider_effect_input(authority, node, operands, identity, workspace, reader,
                commit, result_path, launch_cwd, fresh_delivery)
    except ProviderTimeoutNonpositive as exc:
        exc.identity = identity     # the recovery lines name the refused step
        raise
    if commit is not None:      # comparison point 1: both callers of `_reuse_effect_commit` resolve here
        return resolved, replay_parts(resolved.input_parts, commit.data["input_parts"], declaration_subject(node, resolved),
                                      written_subject(authority, commit, node, resolved))
    return resolved, dict(resolved.input_parts)


def _resolve_turn_effect_input(authority, node, operands, identity, workspace, reader, commit, result_path, launch_cwd, snapshot, observation=None):
    """A committed turn replays against its historical predecessor and its committed delivery rendering."""
    try:
        return resolve_turn_input(authority, node, operands, identity, workspace, reader, snapshot=snapshot,
            result_path=result_path, launch_cwd=launch_cwd, committed_offset=None if commit is None else commit.offset,
            delivery_name=None if commit is None else _provider_delivery_name(node, commit, identity), observation=observation)
    except (AgentTurnError, MemoError, _EffectInputDiverged):
        raise
    except Exception as exc:
        if commit is not None:
            raise _EffectInputDiverged(identity, f"agent turn inputs could not be resolved: {exc}") from exc
        raise


def _resolve_provider_effect_input(authority, node, operands, identity, workspace, reader, commit, result_path, launch_cwd,
                                   fresh_delivery=None):
    delivery_name = _provider_delivery_name(node, commit, identity, fresh_delivery)
    bundle_path = workspace_relative_path(workspace, authority.run_root / result_path)
    # `file/2-absolute` (an agy fork, fork design D9) shows the result file's absolute path; the slots check below
    # keeps the workspace-relative one.
    shown = str(Path(workspace) / bundle_path) if delivery_name == AGY_FORK_DELIVERY_NAME else bundle_path
    try:
        resolved = resolve_provider_input(node, operands, workspace=workspace, reader=reader,
            result_path=shown, delivery_name=delivery_name, logical_workspace=launch_cwd is not None)
    except Exception as exc:
        if commit is not None:
            raise _EffectInputDiverged(identity, f"provider inputs could not be resolved: {exc}") from exc
        raise
    # A committed row replays as recorded (specs/versioning.md rule 3); a phased step is checked in
    # `runtime.prepare_effect`, after its old attempt is cleaned up.
    if commit is None and node["class"] == "provider":
        check_output_slots(node, resolved, workspace=workspace, result_path=bundle_path)
    return resolved


def check_phased_output_slots(authority, node, resolved, workspace, result_path) -> None:
    """A phased step's slots, before its new attempt's `started`: `runtime.prepare_effect` calls this after
    `check_phased_retry` has cleaned up and abandoned an old attempt, so a refusal leaves no live provider."""
    if node["class"] == "provider_phased":
        check_output_slots(node, resolved, workspace=workspace,
            result_path=workspace_relative_path(workspace, authority.run_root / result_path))


def _provider_delivery_name(node, commit, identity, fresh=None):
    """The committed row's rendering on replay (None when it predates the part), else `fresh` when given, else the
    current one."""
    if node.get("class") == "provider_phased":
        return _pinned_delivery(PHASED_DELIVERY_NAME, commit, identity)
    if "slash_command" in node.get("prompt", {}):
        return _pinned_delivery(SLASH_DELIVERY_NAME, commit, identity)
    if is_text_result(node):
        return _pinned_delivery(TEXT_DELIVERY_NAME, commit, identity)
    if commit is None and fresh is not None:
        return fresh
    if commit is None:
        # omp children never receive ORCHESTRATOR_OUTPUT_BUNDLE_PATH; they deliver by final assistant text
        # that the parent materializes (specs/providers.md), so they keep the legacy wording.
        return "legacy" if node["provider"].startswith("omp") else FILE_DELIVERY_NAME
    digest = commit.data["input_parts"].get("delivery")
    if digest is None:
        return None
    if DELIVERY_NAMES_BY_DIGEST.get(digest) == TEXT_DELIVERY_NAME:
        raise _EffectInputDiverged(identity, "expected a checked delivery rendering", changed_parts=("delivery",))
    if digest not in DELIVERY_NAMES_BY_DIGEST or DELIVERY_NAMES_BY_DIGEST[digest] == SLASH_DELIVERY_NAME:
        raise _EffectInputDiverged(identity, "delivery rendering unknown")
    return DELIVERY_NAMES_BY_DIGEST[digest]


def _pinned_delivery(name, commit, identity):
    if commit is not None and commit.data["input_parts"].get("delivery") != canonical_sha256(name):
        raise _EffectInputDiverged(identity, f"expected delivery rendering {name}", changed_parts=("delivery",))
    return name


def check_text_dispatch(executor, node, identity, policy, *, mode="plain", chat=False, reviewer=False, managed=False):
    """Refuse before starting an attempt that cannot obtain an inline terminal proof."""
    if not is_text_result(node):
        return
    require_text_route(executor.registry, node["provider"], identity, policy, mode=mode, chat=chat,
                       reviewer=reviewer, managed=managed)


def require_text_route(registry, provider, identity, policy, *, mode="plain", chat=False, reviewer=False,
                       managed=False, observation=False):
    if managed:
        mode = "managed"
    elif reviewer:
        mode = "observer_reviewer"
    elif policy.get("fork_session") is not None:
        mode = "fork"
    elif policy.get("continue_session") is not None:
        mode = "session_append"
    elif chat and registry.opens_input(provider):
        mode = "open_input"
    if error := registry.final_text_capability_error(provider, mode, observation=observation):
        raise _PreflightRefusal(error["type"], f"{identity}: {error['message']}", identity=identity)


def require_text_routes(program, *, chat=False):
    """Check text routes on a new program before dispatch or edit publication."""
    from orchestrator.contracts.closed_program.node_walk import _ast_nodes
    from orchestrator.providers.registry import ProviderRegistry
    from .machine import _ScopeAllocations, _checked_sites, site_classes
    from .observer import groups

    text_calls = [(identity, node) for identity, node in _checked_sites(program)[0].items()
                  if node.get("result_mode") == "text"]
    if not text_calls:
        return
    registry = ProviderRegistry()
    authority = site_classes(program).authority
    turns = _ScopeAllocations(program).turns if authority.managed or authority.scope_allocations else {}
    managed_agents = frozenset().union(*authority.scope_allocations.values())
    managed_agents |= frozenset(agent for site, agents in turns.items() if authority.manages_site(site)
                                for agent in agents)
    observed = {id(node) for group in groups(program) for node in _ast_nodes(group["source"]["body"])}
    for identity, node in text_calls:
        managed = authority.manages_site(identity) or not managed_agents.isdisjoint(turns.get(identity, ()))
        origins = node.get("origins")
        modes = ("fresh_session", "continuation") if origins else ("plain",)
        for provider in origins or (node["provider"],):
            for mode in modes:
                require_text_route(registry, provider, identity, node["policy"] or {}, mode=mode,
                                   chat=chat and mode == "plain", managed=managed, observation=id(node) in observed)


def committed_result_locator(authority, node, result_path):
    return None if is_text_result(node) else workspace_result_locator(authority.header, result_path)


def resolve_launch_cwd(workspace, value, *, identity=None, previous=None, recorded=False):
    if value is None:
        return None
    try:
        if recorded:
            from .confined_dispatch import guest_cwd
            cwd = Path(workspace) / value.json_value()
            guest_cwd(Path(workspace), cwd)  # lexical confinement check; no mutable clone lookup
            return cwd
        cwd = (Path(workspace) / value.json_value()).resolve(strict=True)
        if not cwd.is_dir():
            raise ValueError("launch workspace is not a directory")
        return cwd
    except (OSError, RuntimeError, ValueError) as exc:
        if previous is not None:
            raise _EffectInputDiverged(identity, f"launch cwd could not be re-resolved: {exc}") from exc
        raise


def require_parallel_cwd(workspace, value, registered):
    try:
        directory = resolve_launch_cwd(workspace, value) or workspace
    except (OSError, RuntimeError, ValueError) as exc:
        raise _PreflightRefusal('parallel_workspace_changed', f'{registered}: {exc}') from exc
    if directory != registered:
        raise _PreflightRefusal('parallel_workspace_changed', f'{registered} now resolves to {directory}')


def _cwd_digest(workspace, cwd):
    locator = cwd.relative_to(workspace).as_posix() if cwd.is_relative_to(workspace) else str(cwd)
    return canonical_sha256(locator)


def _check_retry_cwd(identity, baseline, workspace, cwd):
    if baseline.data['input_parts'].get('launch_cwd') != _cwd_digest(workspace, cwd):
        raise _EffectInputDiverged(identity, 'launch_cwd changed')


def release_digest(snapshot, releases):
    proofs = []
    for identity in sorted(releases):
        entry = snapshot.deadlines.decided.get(identity)
        if entry is None or entry.data['value'] is not True:
            raise MemoError('memo_inconsistent', 'guard body requires a positive decision')
        proofs.append((identity, entry.data['digest'], entry.data['receipt']))
    return canonical_sha256(proofs)


def effect_dependencies(operands, launch_workspace=None, releases=frozenset()):
    values = (*operands, launch_workspace) if launch_workspace is not None else operands
    return sorted(set(releases) | {dependency for value in values for dependency in value.dependencies})


def _ensure_effect_can_start(snapshot: MemoSnapshot, identity: str, *, allow_unsettled=False,
                             reached_frontiers=frozenset()) -> None:
    pending_elsewhere = sorted(set(snapshot.pending_starts) - {identity} - reached_frontiers)
    if pending_elsewhere or (snapshot.unsettled_coordinators and not allow_unsettled):
        raise _PreflightRefusal(
            "memo_inconsistent",
            f"cannot start {identity}: other effect evidence is unsettled",
        )
    terminal = snapshot.terminal
    if terminal is not None and terminal.data["outcome"] == "completed":
        raise _PreflightRefusal(
            "memo_inconsistent",
            f"cannot start {identity}: run already has a completed terminal",
        )


def _resolve_command_input(authority, node, operands, identity, owner, workspace,
    commit, baseline, attempt_directory, result_path, workspace_files, check_destinations, launch_cwd=None,
    confined=None, snapshot=None):
    previous = commit if commit is not None else baseline
    external = command_binding_kind(authority.program, owner, node["boundary"]) == "external_tool"
    if confined is not None and commit is not None:
        from .confined_dispatch import SnapshotPaths
        workspace_files = SnapshotPaths(Path(workspace), confined.verified_parts(commit.data["input_parts"]))
    with nullcontext(workspace_files) if workspace_files is not None else closing(WorkspaceFiles(workspace)) as files:
        argv, document, contract = _render_resolved_argv(node, operands, commit, identity,
            external=external, workspace=workspace, workspace_files=files)
    destinations = (_command_destinations(authority, attempt_directory, result_path,
        include_input=external and document is not None)
        if commit is None and check_destinations else ())
    if confined is not None:
        implementation_files = (confined.implementation_files(node, authority.header["interpreters"])
            if hasattr(confined, 'implementation_files') else
            image_implementation_files(node, authority.header["interpreters"], confined.image))
    else:
        implementation_files = _resolve_command_implementation(node, workspace, identity,
            None if previous is None else previous.data["implementation_files"], destinations, launch_cwd)
    _check_frozen_closure(authority, owner, node, identity, workspace, confined)
    _check_retry_implementation(identity, baseline, implementation_files, snapshot, authority.accept_changes)
    parts = _command_input_parts(node, argv, implementation_files, document)
    if external and document is not None:
        parts["input_contract"] = canonical_sha256(contract)
    if confined is not None and commit is not None:
        parts.update(confined.verified_parts(commit.data["input_parts"]))
    return (argv, document if external else None), parts, implementation_files


def rehash_command_implementation(node, workspace, implementation_files, launch_cwd=None, *, authority=None,
                                  confined=None):
    """The precommit rehash (C4); a confined command rehashes its image pins only (Q2)."""
    try:
        if confined is not None:
            after_files = image_implementation_files(node, authority.header["interpreters"], confined.image)
        else:
            after_files = resolve_command_evidence(node["command"], node["closure"], workspace_root=workspace,
                                                   prior=implementation_files, launch_cwd=launch_cwd)
    except ClosureEvidenceError as exc:
        raise CommandPerformerError(
            "command_closure_written",
            f"command closure changed during its attempt: {exc}",
        ) from exc
    if after_files != implementation_files:
        raise CommandPerformerError(
            "command_closure_written",
            f"command closure changed during its attempt: {_changed_evidence(implementation_files, after_files)}",
        )
    return after_files


def _render_resolved_argv(node, operands, commit, identity, *, external, workspace, workspace_files):
    try:
        tail = render_command_argv(node, operands)
        document, contract = prepare_command_document(node, operands, external=external,
            workspace=workspace, workspace_files=workspace_files)
    except (CommandTemplateError, DocumentInputError) as exc:
        if commit is not None:
            detail = "document validation failed" if isinstance(exc, DocumentInputError) else "template resolution failed"
            error = _EffectInputDiverged(identity, f"{detail}: {exc}")
            if isinstance(exc, DocumentInputError):
                error.field, error.value_path, error.violation = exc.field, exc.value_path, exc.violation
                error.violations = exc.violations
            raise error from exc
        raise
    argv = [*node["command"], *tail]
    if document is not None and not external:
        argv.append(document.decode("utf-8"))
    return argv, document, contract


def _resolve_command_implementation(node, workspace, identity, previous, destinations, launch_cwd=None):
    """The command's declared files now. `previous` (a commit's or a retry baseline's evidence) adds the files it bound;
    when the stable command changed so that it cannot be re-bound, the files are those of the current command, and
    the comparison that follows sees the change (a commit diverges; a retry needs §8.1's acceptance)."""
    def resolve(prior):
        return resolve_command_evidence(node["command"], node["closure"], workspace_root=workspace, prior=prior,
                                        destinations=destinations, launch_cwd=launch_cwd)
    try:
        try:
            return resolve(previous)
        except PriorEvidenceUnbindable:
            return resolve(None)
    except ClosureEvidenceError as exc:
        if previous is not None and not _is_destination_overlap(exc):
            raise _EffectInputDiverged(
                identity, f"implementation evidence could not be re-resolved: {exc}"
            ) from exc
        raise


def _check_frozen_closure(authority, owner, node, identity, workspace, confined) -> None:
    """Design attested_runs F4, F5: before a frozen host command is started or its commit is reused, its declared
    closure entries, hashed with their `__pycache__` directories, equal the run's baseline for its binding (scope and
    boundary); a binding the header has no baseline for, or whose declared entries differ from it, has none. A
    confined child's closures are pinned in its image (F6)."""
    if confined is not None or not command_binding_frozen(authority.program, owner, node["boundary"]):
        return
    scope = command_binding_scope(authority.program, owner)
    baseline = next((row["files"] for row in authority.header.get("frozen_closures", ())
                     if (row["scope"], row["boundary"]) == (scope, node["boundary"])), None)
    declared = resolve_command_evidence((), node["closure"], workspace_root=workspace, keep_bytecode=True)
    if baseline is None or set(baseline) != set(declared):
        raise FrozenClosureChanged(node["boundary"], f"no baseline for this binding, before {identity}")
    for key, row in baseline.items():
        if declared[key] != row:
            error = FrozenClosureChanged(parse_command_evidence_key(key)[1], f"frozen {row['kind']} changed since the "
                f"run started ({_evidence_text(row)} at start, {_evidence_text(declared[key])} now), before {identity}"
                f"{_cache_hint(key, row, workspace)}")
            error.start_digest = row["digest"]
            raise error


def _cache_hint(key, row, workspace) -> str:
    """Names the bytecode and pytest caches a changed frozen directory now holds, the usual change an honest run makes."""
    caches = cache_directories(key, workspace_root=workspace) if row["kind"] == "directory" else []
    return (f"; it now holds {', '.join(caches)}, which Python or pytest writes: if the run started without them, "
            "remove them and resume" if caches else "")


def _evidence_text(row) -> str:
    return row["digest"] if "target" not in row else f"{row['digest']} through {row['target']}"


def _check_retry_implementation(identity, baseline, implementation_files, snapshot=None, accept_changes=False) -> None:
    """Changed retry evidence refuses unless §8.1 accepts it; without `snapshot` nothing proves the attempt clean."""
    if baseline is None or implementation_files == baseline.data["implementation_files"]:
        return
    if retry_change_admitted(snapshot, baseline, accept_changes):
        return
    changed = _changed_evidence(baseline.data["implementation_files"], implementation_files)
    raise _EffectInputDiverged(identity, f"retry implementation files changed: {changed}",
                               changed_files=changed)


def _reuse_effect_commit(authority, commit, node, identity, parts, input_digest, dependencies,
                         implementation_files=None):
    row = commit.data
    changed_parts = sorted(
        name for name in set(parts) | set(row["input_parts"])
        if parts.get(name) != row["input_parts"].get(name)
    )
    dependency_changed = dependencies != row["depends_on"]
    if input_digest != row["input_digest"] or changed_parts or dependency_changed:
        raise _EffectInputDiverged(
            identity,
            f"input parts changed: {changed_parts}; dependency identities changed: {dependency_changed}; previous {row['input_digest']}, current {input_digest}",
            changed_parts=changed_parts, changed_files=() if implementation_files is None else
            _changed_evidence(row.get("implementation_files") or {}, implementation_files),
        )
    return coerce_evaluated_value(
        row["value"],
        node["result"],
        dependencies=(*dependencies, identity),
        committed_result_path=committed_result_locator(authority, node, row["result_path"]),
        context=f"committed {node['class']} result",
    )


def _command_destinations(
    authority: RunAuthority,
    attempt_directory: str,
    result_path: str,
    *, include_input: bool = False,
) -> tuple[Path, ...]:
    run_root = authority.run_root
    attempt_root = run_root / attempt_directory
    paths = [
        attempt_root,
        run_root / result_path,
        attempt_root / "stdout.txt",
        attempt_root / "stderr.txt",
        authority.memo_path,
    ]
    if include_input:
        paths.append(attempt_root / "inputs.json")
    return tuple(paths)


def _command_input_parts(
    node: Mapping[str, Any],
    resolved_argv: Sequence[str],
    implementation_files: Mapping[str, Any],
    document_bytes: bytes | None,
) -> dict[str, str]:
    parts = {
        "argv": canonical_sha256(list(resolved_argv)),
        "contract": canonical_sha256(node["contract"]),
        "closure": canonical_sha256(node["closure"]),
        "implementation_files": canonical_sha256(dict(implementation_files)),
    }
    if document_bytes is not None:
        parts["document"] = "sha256:" + hashlib.sha256(document_bytes).hexdigest()
    return parts


def _changed_evidence(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    return sorted(
        key for key in set(before) | set(after) if before.get(key) != after.get(key)
    )


def _is_destination_overlap(exc: ClosureEvidenceError) -> bool:
    return "runtime destination overlaps command closure" in exc.reason
