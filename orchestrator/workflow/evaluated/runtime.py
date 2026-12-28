"""Minimal evaluated execution on a durably published run authority."""

from __future__ import annotations

from dataclasses import replace
from contextlib import closing
import logging
import sys
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Sequence

from orchestrator.workflow.evaluated.attempts import (allocate_attempt, attempt_paths, changed_files_note,
    closure_after_failure)
from orchestrator.workflow.evaluated.commands import CommandPerformerError, command_result  # noqa: F401 (re-export)
from orchestrator.workflow.evaluated.confined_dispatch import EFFECT_UNSUPPORTED, ConfinedDispatchRefusal, require_confinable
from orchestrator.workflow.evaluated.memo import (
    MemoError,
    append_record,
    read_memo,
    repair_torn_tail,
)
from orchestrator.workflow.evaluated.values import EvaluatedValue, coerce_evaluated_value
from orchestrator.workflow.run_ref.contracts import canonical_sha256, canonical_json_bytes
from orchestrator.workflow.workspace_files import WorkspaceFiles

from orchestrator.providers.control import signals_end_calls
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.host_access import HostProviderWarnings
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal, forks_in_tui
from orchestrator.workflow.evaluated.provider_io import ProviderIOContext
from .prompts import is_text_result, is_two_turn
from .providers import (AGY_FORK_DELIVERY_NAME, ProviderPerformerError, provider_result, provider_transport,
                        text_result, two_turn_capable)
from .spend_cap import check_spend_cap
from .snapshots import snapshot_before
from .agent_sessions import allocation_result
from . import effect_execution  # noqa: F401 (dispatch hook)
from .effect_execution import PreparedAttempt, ExternalOutcome, perform_external
from .run_ref import (
    project_evaluated_run_ref,
    settle_evaluated_run_ref, validate_evaluated_run_ref, reconcile_evaluated_run_ref,
    validate_evaluated_run_ref_start,
)
from .authority import RunAuthority, _require_retained_root
from .machine import evaluate_closed_program, site_classes
from .resume_prefix import (
    _prepare_parallel_recovery, _replay_resume_prefix, _replayed_halt_result, _resume_refusal,
    _validate_discovered_prefix,  # noqa: F401 (compatibility re-export)
)
from .views import ViewPublicationError
from . import effect_inputs, retry
from . import agent_turns, phased_providers, host_input
from .agent_views import AgentViews


logger = logging.getLogger(__name__)


class RevisionChanged(BaseException):
    """Discard the old evaluation stack after a durable or uncertain switch."""

    def __init__(self, authority=None, *, error=None, prefix_digest=None, decisions=None, operator_nonces=None):
        self.authority = authority
        self.error = error
        self.prefix_digest = prefix_digest
        self.decisions = decisions
        self.operator_nonces = operator_nonces


def observation_backend():
    """`None` selects the tmux backend inside the manager; test drivers replace this attribute in-process."""
    return None


def managed_adapter(program_or_authority):
    """Resolve a code-owned transport for launch preflight or a bound run."""
    return None


def preflight_launch(program, workspace, *, chat, interactive):
    """Check public launch routes before starting a run or accepting a plan."""
    from .live_interaction import preflight_managed
    from .live_profiles import IntegratedManagedAdapter
    from .observer import require_enabled
    from .parallel import has_managed

    effect_inputs.require_text_routes(program, chat=chat)
    require_enabled(program, interactive=interactive)
    if has_managed(program):
        preflight_managed(program, checked_classes=site_classes(program),
                          adapter=IntegratedManagedAdapter(), interactive=interactive, workspace=workspace)


def provider_executor_for_run(workspace, run_root, *, agents_present: bool,
                              host_provider_warnings: HostProviderWarnings):
    """One executor per run; observation only for agent-bearing programs (R2), best-effort, never changing execution."""
    manager = None
    if agents_present:
        from orchestrator.providers.observation import ProviderObservationManager
        try:
            manager = ProviderObservationManager(run_root, backend=observation_backend())
            logger.info("[provider_observation] session %s (attach read-only with tmux attach -r)", manager.session_name)
        except Exception as exc:
            logger.warning("[provider_observation] disabled: %s", type(exc).__name__)
    return ProviderExecutor(workspace, ProviderRegistry(), provider_observation_enabled=manager is not None,
                            observation_manager=manager, host_provider_warnings=host_provider_warnings), manager


class _SerialEffects:
    def __init__(self, authority, context, expire_host_input):
        self.authority, self.context = authority, context
        self.expire_host_input = expire_host_input
        self.executor = None
        self.views = AgentViews(None)
        self.warnings = HostProviderWarnings()

    def __call__(self, node, operands, identity, owner, reader, *, launch_workspace=None, releases=frozenset(),
                 edit_coordinator=None):
        effect = node['class']
        if effect not in {"command", "provider", "provider_phased", "run_ref", "agent", "agent_turn", "request_input"}:
            raise RuntimeError("unsupported evaluated effect class")
        if self.context['confined'] is not None:
            require_confinable(node, self.authority.header["interpreters"])
        if self.executor is None and self._needs_provider(effect, identity):
            self.executor, manager = provider_executor_for_run(self.context['workspace'], self.authority.run_root,
                agents_present=not {"agent", "agent_turn"}.isdisjoint(self.context['site_classes'].values()),
                host_provider_warnings=self.warnings)
            self.views = AgentViews(manager)
        request = {"expire_host_input": self.expire_host_input} if effect == "request_input" else {}
        return _execute_effect(self.authority, node, operands, identity, owner=owner, reader=reader,
            provider_executor=self.executor, launch_workspace=launch_workspace, views=self.views, releases=releases,
            edit_coordinator=edit_coordinator, **self.context, **request)

    def _needs_provider(self, effect, identity):
        return effect in {"provider", "agent_turn"} or (
            effect == "provider_phased" and identity not in read_memo(self.authority.memo_path,
                self.context['site_classes'], run_files=self.authority.run_files).active_commits)


def _execution_refusal(authority, confined):
    if not isinstance(authority, RunAuthority):
        raise TypeError("authority must be a checked RunAuthority")
    if refusal := authority.retirement_error:
        return refusal
    if authority.confined and confined is None and site_classes(authority.program):
        return ConfinedDispatchRefusal(EFFECT_UNSUPPORTED)
    return None


@signals_end_calls()
def execute_pure_run(
    authority: RunAuthority,
    inputs: Mapping[str, Any],
    *,
    run_id: str,
    workspace: Path,
    provider_io: ProviderIOContext | None = None,
    stream_output: bool = False,
    confined: Any = None,
    expire_host_input: bool = False,
    on_error: Callable[[Exception], None] | None = None,
    chat: bool = False,
    interactive: bool = False,
    public_live: bool = False,
    provider_slots: int = 3,
) -> tuple[int, Any]:
    """Evaluate the checked table and persist its terminal outcome under its writer lock.

    `chat` launches each plain call whose template opens its input with that input kept open (design
    dashboard_chat I1); `interactive` (`--chat` given) also runs a two-turn call's task turn in its CLI's TUI when it
    qualifies (design provider_interactive_calls N1). Both belong to the invocation, like `stream_output`, and change
    no digest.

    `confined` is a confined run-ref child's session (`run_ref.confined_session`): its
    command attempts dispatch only through the session's holder (no host route).
    SIGINT, SIGTERM and SIGHUP end every running call's process group and raise `RunSignal` (a
    `KeyboardInterrupt`) out of this function; the interrupted attempts stay pending for `resume`.
    """
    if refusal := _execution_refusal(authority, confined):
        return _reported_refusal(refusal, on_error)
    workspace = Path(workspace).resolve(strict=True)
    run_files = authority.run_files or WorkspaceFiles(authority.run_root)
    owns_run_files = authority.run_files is None
    authority = replace(authority, run_files=run_files)
    workspace_files = WorkspaceFiles(workspace)
    context = dict(workspace=workspace, run_files=run_files, workspace_files=workspace_files,
                   stream_output=stream_output, chat=chat, interactive=interactive, confined=confined)
    change = None
    try:
        while True:
            try:
                return _execute_revision(authority, inputs, run_id, provider_io, context, public_live,
                                         provider_slots, expire_host_input, on_error, change)
            except RevisionChanged as accepted:
                if accepted.error is not None:
                    return _reported_refusal(accepted.error, on_error)
                change = accepted
                authority, inputs, provider_io = _reload_revision(authority, accepted.authority, workspace)
                expire_host_input = True
    except Exception as exc:
        if getattr(exc, "change_in_force", None):
            return _reported_refusal(exc, on_error)
        code = getattr(exc, "code", "evaluated_execution_failed")
        message = str(exc) or code
        logger.error("[%s] %s", code, message)
        if on_error is not None:
            on_error(exc)
        return 1, None
    finally:
        workspace_files.close()
        if owns_run_files:
            run_files.close()


def _reload_revision(previous, accepted, workspace):
    from orchestrator.cli.commands.evaluated import prepare_evaluated_resume
    from .rebase import _in_force

    try:
        current, inputs, provider_io = prepare_evaluated_resume(previous.run_root, workspace=workspace,
                                                               run_files=previous.run_files)
        if current != accepted or current.source_bundle != accepted.source_bundle:
            raise MemoError("memo_inconsistent", "re-entry authority differs from the accepted revision")
        authority = replace(previous, program=current.program, earlier=current.earlier,
                            source_bundle=current.source_bundle, source_lineage=current.source_lineage)
        return authority, inputs, provider_io
    except Exception as exc:
        raise _in_force(exc, "is") from exc


def _execute_revision(authority, inputs, run_id, provider_io, context, public_live, provider_slots,
                      expire_host_input, on_error, change):
    sites = site_classes(authority.program)
    serial = _SerialEffects(authority, dict(context, site_classes=sites), expire_host_input)
    try:
        try:
            _require_retained_root(authority.run_files)
            before = read_memo(authority.memo_path, sites, run_files=authority.run_files, authority=authority)
            if change is not None:
                _check_reentry(authority, inputs, run_id, provider_io, context["workspace"], sites, before, change)
            if before.terminal is not None and before.terminal.data["outcome"] == "completed":
                return _checked_completed_run(authority, before)
            if not expire_host_input:
                _require_fresh_invocation(before)
            handler = _execution_handler(serial, authority, inputs, run_id, context["workspace"], provider_io, sites,
                authority.run_files, context["workspace_files"], context["stream_output"], serial.warnings,
                context["confined"], context["chat"], context["interactive"], public_live, provider_slots,
                snapshot=before, change=change)
        except Exception as exc:
            if change is not None:
                from .rebase import _in_force
                raise _in_force(exc, "is") from exc
            raise
        try:
            return _evaluate_revision(authority, inputs, run_id, provider_io, sites, handler, context["confined"], on_error)
        finally:
            close = getattr(handler, "close", None)
            if close is not None:
                # Close errors during a switch must never allow the old evaluator to continue.
                switching = isinstance(sys.exc_info()[1], RevisionChanged)
                try:
                    close()
                except Exception as exc:
                    if switching:
                        from .rebase import _in_force
                        raise _in_force(exc, "may") from exc
                    raise
    finally:
        serial.views.close()


def _check_reentry(authority, inputs, run_id, provider_io, workspace, sites, snapshot, change):
    from hashlib import sha256
    from .resume_prefix import checked_resume_prefix

    offset = authority.source_lineage[-1][0]
    if (not snapshot.entries or snapshot.entries[-1].offset != offset or snapshot.tail
            or "sha256:" + sha256(snapshot.raw[:offset]).hexdigest() != change.prefix_digest):
        raise MemoError("memo_inconsistent", "re-entry journal differs from the accepted prefix")
    checked_resume_prefix(authority, inputs, run_id=run_id, workspace=workspace, provider_io=provider_io,
                          site_classes=sites, snapshot=snapshot)


def _evaluate_revision(authority, inputs, run_id, provider_io, sites, handler, confined, on_error):
    try:
        value = evaluate_closed_program(authority.program, inputs, effect_handler=handler, provider_io=provider_io,
                                        run_id=run_id, print_sink=sys.stdout).json_value()
        if confined is not None:
            confined.finish()
    except host_input.HostInputSuspended:
        return 0, None
    except Exception as exc:
        if getattr(exc, "change_in_force", None):
            raise
        return _execution_failed(authority, sites, exc, on_error, confined)
    return _persist_completed_terminal(authority, sites, value)


def _require_fresh_invocation(snapshot):
    if snapshot.deadlines.settled or snapshot.deadlines.timers:
        raise effect_inputs._PreflightRefusal('timing_resume_required', 'saved elapsed deadlines require resume')
    if snapshot.live.turns or snapshot.live.scopes:
        raise effect_inputs._PreflightRefusal('live_resume_required', 'saved managed interaction requires resume')


def _checked_completed_run(authority, snapshot):
    value = snapshot.terminal.data["value"]
    checked = snapshot.lineage.tables[-1].authority
    if snapshot.live.turns or snapshot.live.scopes or checked.timing_sites or checked.timers:
        from .replay import discover_prefix
        prefix = discover_prefix(authority, snapshot)
        if not prefix.halted or canonical_sha256(prefix.value) != canonical_sha256(value):
            raise MemoError("memo_inconsistent", "completed terminal differs from checked managed replay")
    return 0, value


def _reported_refusal(exc, on_error):
    result = _resume_refusal(exc)
    if on_error is not None:
        on_error(exc)
    return result


def _execution_failed(authority, checked_sites, exc, on_error, confined):
    code = getattr(exc, "code", "evaluated_execution_failed")
    message = str(exc) or code
    logger.error("[%s] %s", code, message)
    if on_error is not None:
        on_error(exc)
    if _can_append_failure_terminal(exc):
        if confined is not None:
            confined.record_failure(authority, exc)
        _append_failed_terminal_if_clear(authority, checked_sites, code=code, message=message)
    return 1, None


def _live_adapter(authority, site_classes, workspace, *, managed, public_live, interactive):
    if not managed:
        return None, False
    adapter = managed_adapter(authority)
    if public_live:
        from .live_profiles import IntegratedManagedAdapter
        adapter = IntegratedManagedAdapter()
    from .live_interaction import preflight_managed
    return adapter, preflight_managed(authority.program, checked_classes=site_classes,
                                      adapter=adapter, interactive=interactive, workspace=workspace)


def _execution_handler(handle, authority, inputs, run_id, workspace, provider_io,
                       site_classes, run_files, workspace_files, stream_output, host_provider_warnings,
                       confined=None, chat=False, interactive=False, public_live=False, provider_slots=3, *,
                       snapshot=None, change=None):
    from .parallel import ParallelCoordinator, has_managed, has_parallel
    from . import observer
    observer.require_enabled(authority.program, interactive=interactive)
    parallel = has_parallel(authority.program) or bool(site_classes.authority.timing_sites)
    editable = public_live and chat and confined is None and authority.source_bundle is not None
    if not parallel and not editable:
        return handle
    prefix = (_prepare_parallel_recovery(authority, inputs, run_id, workspace, provider_io,
                                        site_classes, confined=confined) if parallel else None)
    managed = has_managed(authority.program)
    adapter, has_transport = _live_adapter(authority, site_classes, workspace, managed=managed,
                                         public_live=public_live, interactive=interactive)
    coordinator = ParallelCoordinator(handle, authority, dict(workspace=workspace, run_files=run_files,
        workspace_files=workspace_files, site_classes=site_classes, stream_output=stream_output,
        confined=confined, chat=chat, interactive=interactive, provider_capacity=provider_slots),
        frontiers=(() if prefix is None else (reached.identity for reached in prefix.frontiers)),
        host_provider_warnings=host_provider_warnings,
        managed=managed, adapter=adapter)
    if managed:
        from .live_recovery import recover_prefix
        recover_prefix(coordinator.live, prefix)
    if snapshot is not None and authority.source_lineage and snapshot.entries[-1].data["record"] == "rebased":
        from .live_edit import replay_boundary
        coordinator.replay_edit = replay_boundary(authority, snapshot)
    if change is not None and managed:
        coordinator.live.routes.operator_nonces.update(change.operator_nonces or {})
    if editable or (public_live and has_transport):
        from .live_control import Listener
        coordinator.listener = Listener(coordinator, editable=editable)
        if change is not None:
            coordinator.listener.decisions.update(change.decisions)
    return coordinator


def _can_append_failure_terminal(exc):
    return not isinstance(exc, ViewPublicationError) and not getattr(exc, "preflight", False)


def execute_pure_resume(
    authority: RunAuthority,
    inputs: Mapping[str, Any],
    *,
    run_id: str,
    workspace: Path,
    provider_io: ProviderIOContext | None = None,
    stream_output: bool = False,
    confined: Any = None,
    on_error: Callable[[Exception], None] | None = None,
    chat: bool = False,
    interactive: bool = False,
    public_live: bool = False,
    provider_slots: int = 3,
) -> tuple[int, Any]:
    """Replay committed effects before allowing resume to repair or continue.

    `on_error` (here and in `execute_pure_run`) receives each exception turned into exit 1 or 2,
    after it is logged.
    """
    if refusal := _execution_refusal(authority, confined):
        return _reported_refusal(refusal, on_error)
    workspace = Path(workspace).resolve(strict=True)
    checked_site_classes = site_classes(authority.program)

    def refuse(exc):
        return _reported_refusal(exc, on_error)

    try:
        from .observer import require_enabled
        require_enabled(authority.program, interactive=interactive)
        snapshot, commits, consumed, value, reached_boundary = _replay_resume_prefix(
            authority, inputs, run_id=run_id, workspace=workspace, provider_io=provider_io,
            site_classes=checked_site_classes, confined=confined,
        )
    except Exception as exc:
        if confined is not None:
            confined.resume_error = exc
        return refuse(exc)
    if consumed != len(commits):
        return refuse(MemoError("memo_inconsistent", "active commits remain after replay"))
    if public_live and authority.source_bundle is not None:
        try:
            _restore_edit_index(authority, workspace)
        except Exception as exc:
            return refuse(exc)
    terminal_result = _replayed_halt_result(snapshot, value, reached_boundary, refuse)
    if terminal_result is not None:
        return _after_resume(authority, workspace, terminal_result, refuse, snapshot=snapshot)
    if snapshot.tail:
        try:
            repair_torn_tail(authority.memo_path, snapshot, run_files=authority.run_files)
        except Exception as exc:
            return refuse(exc)
    result = execute_pure_run(
        authority, inputs, run_id=run_id, workspace=workspace, provider_io=provider_io,
        stream_output=stream_output, confined=confined, expire_host_input=True, on_error=on_error, chat=chat,
        interactive=interactive, public_live=public_live, provider_slots=provider_slots,
    )
    return _after_resume(authority, workspace, result, refuse)


def _after_resume(authority, workspace, result, refuse, *, snapshot=None):
    if result[0] != 0:
        return result
    from .run_ref import retry_evaluated_cleanup
    try:
        if snapshot is None:
            if authority.source_bundle is not None:
                from .authority import load_run_authority
                authority = load_run_authority(authority.run_root, run_files=authority.run_files)
            snapshot = read_memo(authority.memo_path, site_classes(authority.program),
                                 run_files=authority.run_files, authority=authority)
        pending = retry_evaluated_cleanup(authority, snapshot, workspace)
        for row in pending:
            logger.error('[run_ref_cleanup_pending] %s attempt=%s: %s', row['identity'], row['attempt'], row['error'])
        return (2, result[1]) if pending else result
    except Exception as exc:
        return refuse(exc)


def _restore_edit_index(authority, workspace):
    from orchestrator.cli.commands.evaluated import _resume_build_request
    from . import live_source
    from .live_control import _owns_lock
    import os

    files, bundle = authority.run_files, authority.source_bundle
    if files is None or not _owns_lock(files, os.getpid()):
        return
    name = live_source.edit_index_name(bundle.revision, authority.program.digest)
    if not files.exists(name):
        built = live_source.rebuild(_resume_build_request(authority.header, workspace, files), bundle)
        if built.program.digest != authority.program.digest:
            raise MemoError("memo_inconsistent", "edit index rebuild differs from the current program")
        live_source.publish_edit_index(files, bundle, built)


def _persist_completed_terminal(
    authority: RunAuthority,
    site_classes: Mapping[str, str],
    value: Any,
) -> tuple[int, Any]:
    after = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    if after.pending_starts or after.unsettled_coordinators or after.deadlines.pending:
        message = "evaluation returned with an unsettled effect"
        logger.error("[memo_inconsistent] %s", message)
        return 1, None
    if after.terminal is not None:
        # A prior failed terminal can only be reopened by a new durable start.
        return 1, None
    _require_retained_root(authority.run_files)
    append_record(
        authority.memo_path,
        {"record": "terminal", "outcome": "completed", "value": value},
        run_files=authority.run_files,
        checked_authority=authority,
    )
    _require_retained_root(authority.run_files)
    return 0, value


def _append_failed_terminal_if_clear(
    authority: RunAuthority,
    site_classes: Mapping[str, str],
    *,
    code: str,
    message: str,
) -> None:
    try:
        snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    except (MemoError, OSError, ValueError):
        return
    if (snapshot.pending_starts or snapshot.unsettled_coordinators or snapshot.deadlines.pending
            or snapshot.terminal is not None
            or any(timer.closed is None or timer.active for timer in snapshot.deadlines.timers.values())):
        return
    append_record(
        authority.memo_path,
        {"record": "terminal", "outcome": "failed", "code": code, "message": message},
        run_files=authority.run_files,
        checked_authority=authority,
    )


def _execute_effect(authority, node, operands, identity, *, edit_coordinator=None, **kwargs):
    """Prepare and perform the effect's attempt; after a failure that `retry.decide` admitted, wait and prepare the
    next attempt by the rule `resume` uses (design run_retry RT1). `used` is bounded by `authority.max_retries`."""
    if node['class'] == 'request_input':
        return host_input.execute_request(authority, node, operands, identity, **kwargs)
    used = 0
    while True:
        attempt = prepare_effect(authority, node, operands, identity, **kwargs)
        if isinstance(attempt, EvaluatedValue):
            return attempt
        try:
            return _start_and_perform_effect(attempt, used, edit_coordinator=edit_coordinator)
        except Exception as exc:
            if getattr(exc, "retry_at", None) is None:
                raise
            if edit_coordinator is None:
                retry.wait_until(exc.retry_at)
            else:
                edit_coordinator.serial_retry(exc.retry_at)
            used += 1


def prepare_effect(
    authority: RunAuthority,
    node: Mapping[str, Any],
    operands: Sequence[EvaluatedValue],
    identity: str,
    *,
    owner: str,
    workspace: Path,
    run_files: WorkspaceFiles,
    workspace_files: WorkspaceFiles,
    site_classes: Mapping[str, str],
    reader,
    provider_executor: ProviderExecutor | None,
    stream_output: bool = False,
    chat: bool = False,
    interactive: bool = False,
    launch_workspace: EvaluatedValue | None = None,
    parallel_frontiers: frozenset[str] = frozenset(),
    parallel_unsettled: bool = False,
    confined: Any = None,
    views=None,
    observation: bytes | None = None,
    observer_input=None,
    observer_timeout=None,
    reserve_live=None,
    close_live_reservation=None,
    profile_live=None,
    live_service_input=None,
    releases=frozenset(),
) -> PreparedAttempt | EvaluatedValue:
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    commit = snapshot.active_commits.get(identity)
    if commit is None:
        effect_inputs._ensure_effect_can_start(snapshot, identity,
            reached_frontiers=parallel_frontiers, allow_unsettled=parallel_unsettled)
        if confined is not None:  # Q1: before `started`, so a refusal leaves no attempt record
            require_confinable(node, authority.header["interpreters"])
    baseline = None if commit is not None else effect_inputs._retry_baseline(
        snapshot, identity, snapshot.latest_starts.get(identity))
    launch_cwd = effect_inputs.resolve_launch_cwd(workspace, launch_workspace,
        identity=identity, previous=commit or baseline, recorded=confined is not None and commit is not None)
    ordinal, attempt_directory, result_path = (
        attempt_paths(snapshot, identity) if commit is None
        else (None, None, commit.data["result_path"]))
    if commit is None:
        effect_inputs.check_phased_retry(authority, node, operands, identity, reader, workspace, owner,
            baseline, launch_cwd=launch_cwd, cleanup=True)
    phased_deadline = (phased_providers.capture_phased_deadline(node)
        if node["class"] == "provider_phased" and commit is None else None)
    resolved, parts, implementation_files = effect_inputs._resolve_effect_input(
        authority, node, operands, identity, workspace, reader,
        commit, baseline, attempt_directory, result_path, owner=owner, workspace_files=workspace_files, launch_cwd=launch_cwd,
        confined=confined,
        snapshot=snapshot,
        fresh_delivery=_fresh_delivery(provider_executor, node),
        observation=observation,
        observer_timeout=observer_timeout,
        releases=releases,
    )
    resolved, parts = _managed_provider_input(
        authority, node, workspace, result_path, resolved, parts, commit, profile_live,
        identity=identity, executor=provider_executor, chat=chat, reviewer=observation is not None)
    if confined is not None and commit is None:  # D5 attempt snapshot of named clone files (P1, Q3, Q5)
        parts = {**parts, **confined.clone_input_parts(node, launch_cwd, operands)}
    if observer_input is not None and (node["class"] != "agent_turn" or commit is not None):
        observer_input(identity, resolved, parts)
    input_digest = canonical_sha256(parts)
    dependencies = effect_inputs.effect_dependencies(operands, launch_workspace, releases)
    if commit is not None:
        return _reuse_reached_commit(authority, node, identity, parts, input_digest,
            dependencies, resolved, workspace, commit, snapshot, site_classes)
    _check_phased_slots(authority, node, identity, snapshot, resolved, workspace, result_path, site_classes)
    if node['class'] == 'agent_turn':
        return agent_turns.prepare_agent_attempt(authority, node, operands, identity, snapshot, ordinal=ordinal,
            attempt_directory=attempt_directory, result_path=result_path, resolved=resolved, parts=parts,
            implementation_files=implementation_files, dependencies=dependencies, context=dict(run_files=run_files,
            workspace=workspace, workspace_files=workspace_files, site_classes=site_classes, reader=reader,
            provider_executor=provider_executor, launch_cwd=launch_cwd, stream_output=stream_output, views=views,
            observer_input=observer_input, reserve_live=reserve_live, close_live_reservation=close_live_reservation,
            profile_live=profile_live, live_service_input=live_service_input, reviewer=observation is not None))
    _check_provider_delivery(provider_executor, node, identity)     # before the cap: name the fix that works
    check_spend_cap(authority, snapshot, node, executor=provider_executor, policy=getattr(resolved, "policy", None))
    snapshot_before(authority, snapshot, node, identity, workspace)
    if baseline is not None and node.get("repeat") == "never":
        raise effect_inputs._PreflightRefusal("lexical_restore_pending_effect_unsafe",
            f"{identity}: effect declares that it must not be repeated", identity=identity)
    if node['class'] == 'provider':
        _check_session_source(provider_executor, node, resolved.policy, identity)
    if node['class'] == 'run_ref':
        validate_evaluated_run_ref_start(authority, resolved, identity, ordinal, workspace)
    leaf_context = None if confined is None else confined.leaf_context()  # after the snapshot copy (R3)
    started = dict(record='started', identity=identity, attempt=ordinal,
        input_digest=input_digest, input_parts=parts, implementation_files=implementation_files,
        result_path=result_path, time=time.time())
    if confined is not None:
        confined.check_evidence(extra_bytes=len(canonical_json_bytes(started)) + 1)
    _require_retained_root(run_files)
    _reserve_if_managed(reserve_live, node, identity, ordinal, resolved)
    code = "provider_attempt_interrupted_rerun" if node['class'] == 'provider_phased' else "effect_rerun"
    # the evaluator reached this site and the preflight refused other pending work: no replay needed
    attempt_files = allocate_attempt(run_files, authority.memo_path, started, checked_authority=authority, start_reached=True,
        before_failure=_start_failure_handler(confined, authority, close_live_reservation, identity, ordinal),
        # logged once `started` is durable, so the terminal's `run` and `start` lines come before it
        after_started=None if baseline is None else lambda: logger.warning(
            "[%s] %s attempts=%s%s", code, identity, list(range(1, ordinal)),
            changed_files_note(baseline.data["implementation_files"], implementation_files)))
    return PreparedAttempt(authority, node, identity, ordinal, result_path, input_digest,
        parts, implementation_files, tuple(dependencies), resolved, workspace, workspace_files,
        site_classes, provider_executor, attempt_files, launch_cwd, stream_output, confined=leaf_context, views=views,
        phased_deadline=phased_deadline, chat=chat, interactive=interactive)


def _managed_provider_input(authority, node, workspace, result_path, resolved, parts, commit, select, *,
                            identity, executor, chat, reviewer):
    if commit is not None or node["class"] != "provider":
        return resolved, parts
    effect_inputs.check_text_dispatch(executor, node, identity, resolved.policy,
                                      managed=select is not None, chat=chat, reviewer=reviewer)
    if select is None:
        return resolved, parts
    return effect_inputs.managed_provider_input(
        authority, node, workspace, result_path, resolved, parts, select(node, resolved))


def _start_failure_handler(confined, authority, close_live_reservation, identity, ordinal):
    if close_live_reservation is not None:
        return lambda _: close_live_reservation(identity, ordinal)
    if confined is not None:
        return lambda exc: confined.record_failure(authority, exc)
    return None


def _reserve_if_managed(reserve, node, identity, ordinal, resolved):
    if reserve is not None:
        reserve(node, identity, ordinal, resolved)


def _fresh_delivery(executor, node) -> str | None:
    """The rendering a fresh attempt of an agy fork call uses, `file/2-absolute` (fork design D9: the fork's model
    takes the source's workspace as its place); None, the current default, for every other call."""
    if (node["class"] == "provider" and "fork_session" in node["policy"] and executor is not None
            and forks_in_tui(executor.registry.get(node["provider"]))):
        return AGY_FORK_DELIVERY_NAME
    return None


def _check_session_source(executor, node, policy, identity) -> None:
    """A call from an existing session: refuse a bad, missing or unsupported source before `started` (design D5);
    a Claude or Codex fork with two-turn delivery is refused here, by the bound template (D9)."""
    if policy.get("fork_session") is None and policy.get("continue_session") is None:
        return
    try:
        executor.session_preflight(node["provider"], fork_session=policy.get("fork_session"),
                                   continue_session=policy.get("continue_session"), two_turn=is_two_turn(node))
    except ProviderSessionRefusal as exc:
        raise effect_inputs._PreflightRefusal(exc.code, f"{identity}: {exc}", identity=identity) from exc


def _check_provider_delivery(executor, node, identity) -> None:
    """Check the actual launch template before `started`, including on resume or retry."""
    if node["class"] == "provider" and (command := node["prompt"].get("slash_command")):
        try:
            executor.registry.slash_preflight(node["provider"], command)
        except ProviderSessionRefusal as exc:
            raise effect_inputs._PreflightRefusal(exc.code, f"{identity}: {exc}", identity=identity) from exc
    if is_two_turn(node) and not two_turn_capable(executor.registry.get(node["provider"])):
        raise effect_inputs._PreflightRefusal("provider_two_turn_unsupported",
            f"{identity}: template {node['provider']!r} has no session support with a resume command that a "
            "two-turn call can use", identity=identity)


def _reuse_reached_commit(authority, node, identity, parts, input_digest, dependencies,
    resolved, workspace, commit, snapshot, site_classes):
    if node["class"] == "agent_turn":
        dependencies = list(agent_turns.turn_dependencies(resolved, dependencies))
    result = effect_inputs._reuse_effect_commit(authority, commit, node, identity, parts, input_digest, dependencies)
    settled = (identity, commit.data["attempt"]) in snapshot.settlements
    if node["class"] == "run_ref":
        validate_evaluated_run_ref(authority, resolved, identity, workspace, commit, settled=settled)
        if not settled:
            reconcile_evaluated_run_ref(authority, resolved, identity, workspace, commit, site_classes)
    elif node["class"] == "provider_phased":
        effect_inputs.validate_phased_commit(authority, node, resolved, identity, commit, workspace)
        if not settled:
            with closing(effect_inputs.open_phased_attempt(authority, commit.data, create=True)) as files:
                phased_providers.settle_phased_receipt(files, commit.data["proof"])
            append_record(authority.memo_path, dict(record="settled", identity=identity,
                attempt=commit.data["attempt"], by="reconcile"), run_files=authority.run_files,
                checked_authority=authority)
    elif node["class"] == "agent_turn":
        agent_turns.validate_turn(authority, resolved, identity, commit, settled=settled)
        if not settled:
            agent_turns.reconcile_turn(authority, resolved, identity, commit, site_classes)
    return result


def _start_and_perform_effect(attempt, used=0, *, edit_coordinator=None):
    try:
        _require_retained_root(attempt.authority.run_files)
        outcome = (perform_external(attempt) if edit_coordinator is None
                   else edit_coordinator.serial_perform(perform_external, attempt))
    except Exception as exc:
        return finish_effect(attempt, error=exc, retry_at=retry.decide(attempt, exc, used))
    except BaseException:
        attempt.attempt_files.close()
        raise
    return finish_effect(attempt, outcome)


def finish_effect(attempt: PreparedAttempt, outcome: ExternalOutcome | None = None,
                  *, error: Exception | None = None, fatal_publication: bool = False,
                  retry_at: float | None = None) -> EvaluatedValue:
    """Validate, rehash, publish and settle on the run's coordinator. `retry_at` (`retry.decide`) goes into the
    `failed` row of `error`."""
    authority, node = attempt.authority, attempt.node
    projected = False
    prepared = None
    try:
        if error is not None:
            raise error
        result, digest, proof, prepared = _validate_attempt_outcome(attempt, outcome)
        projected = node['class'] == 'agent_turn'   # prepared proof durable: commit the same attempt later, never `failed`
        implementation = (effect_inputs.rehash_command_implementation(node, attempt.workspace,
            attempt.implementation_files, attempt.launch_cwd, authority=authority, confined=attempt.confined)
            if node['class'] == 'command' else {})
        _require_retained_root(authority.run_files)
        committed = dict(record='committed', identity=attempt.identity, attempt=attempt.ordinal,
            input_digest=attempt.input_digest, input_parts=attempt.parts, value=result.json_value(),
            result_path=attempt.result_path, result_digest=digest, implementation_files=implementation,
            depends_on=list(attempt.dependencies), effect_class=node['class'], time=time.time())
        if proof is not None:
            committed['proof'] = proof
        if attempt.confined is not None:
            attempt.confined.runner.check_evidence(extra_bytes=len(canonical_json_bytes(committed)) + 1)
        if node['class'] == 'provider_phased':
            phased_providers.verify_phased_precommit(prepared)
        _attach_live_exchange(attempt, committed, outcome)
        _append_effect_commit(authority, committed, fatal_publication)
        if prepared is not None:
            if node['class'] == 'provider_phased':
                _require_retained_root(authority.run_files)
                durable = read_memo(authority.memo_path, attempt.site_classes, run_files=authority.run_files)
                active = durable.active_commits.get(attempt.identity)
                if active is None or canonical_json_bytes(active.data) != canonical_json_bytes(committed):
                    raise MemoError("memo_inconsistent", "phased settlement requires the exact durable commit")
                phased_providers.settle_phased_provider_attempt(prepared)
                append_record(authority.memo_path, dict(record='settled', identity=attempt.identity,
                    attempt=attempt.ordinal, by='settle'), run_files=authority.run_files,
                    checked_authority=authority)
            else:
                settle = settle_evaluated_run_ref if node['class'] == 'run_ref' else agent_turns.settle_turn
                settle(authority, attempt.resolved, attempt.identity, attempt.ordinal,
                    attempt.workspace, attempt.site_classes, prepared, committed)
        return EvaluatedValue(result.value, result.descriptor,
            dependencies=(*attempt.dependencies, attempt.identity),
            committed_result_path=effect_inputs.committed_result_locator(authority, node, attempt.result_path))
    except ViewPublicationError:
        raise
    except Exception as exc:
        if _keeps_start_unfailed(exc, fatal_publication):
            raise
        if attempt.confined is not None:
            attempt.confined.runner.record_failure(authority, exc)
        if projected:
            raise agent_turns.unresolved_after_projection(attempt, exc) from exc
        publication_error = _fail_started_effect(
            authority, attempt.identity, attempt.ordinal, attempt.site_classes, exc,
            closure=closure_after_failure(attempt), retry_at=retry_at)
        _raise_if_publication_fatal(publication_error, fatal_publication)
        raise
    finally:
        if node["class"] == "provider_phased" and prepared is not None:
            prepared.coordinator.close()
            prepared.bindings.candidates.close()
        attempt.attempt_files.close()


def _attach_live_exchange(attempt, committed, outcome):
    if attempt.node.get('timing_role') in {'predicate', 'monitor'} and "slash_command" not in attempt.node["prompt"]:
        committed['timing_terminal'] = outcome.terminal_json.decode('utf-8')
    if attempt.node['class'] not in {'provider', 'agent_turn'} or (attempt.managed is None and not attempt.recovered):
        return
    authority = attempt.authority
    try:
        snapshot = read_memo(authority.memo_path, attempt.site_classes, run_files=authority.run_files)
        key = attempt.identity, attempt.ordinal
        turn = snapshot.live.bindings.get(key)
        if turn is not None and key in snapshot.live.closes:
            from .live_sessions import _freeze_exchange
            committed.update(_freeze_exchange(attempt, committed, turn.native_turn))
    except Exception as exc:
        from .parallel import ParallelPublicationError
        raise ParallelPublicationError(exc) from exc


def _keeps_start_unfailed(exc, fatal_publication):
    """Publication failures propagate as they are; an unresolved agent turn (`keep_pending`) keeps its `started`
    pending, so neither `failed` nor a terminal is appended."""
    return bool(getattr(exc, "publication_failure", False) or getattr(exc, "keep_pending", False)
                or (fatal_publication and getattr(exc, "code", "") == "reserved_run_root_changed"))


def _append_effect_commit(authority, committed, fatal_publication):
    try:
        append_record(authority.memo_path, committed, run_files=authority.run_files, checked_authority=authority)
    except Exception as exc:
        _raise_if_publication_fatal(exc, fatal_publication)
        raise


def _raise_if_publication_fatal(error, fatal_publication):
    if fatal_publication and error is not None:
        from .parallel import ParallelPublicationError
        raise ParallelPublicationError(error) from error


def _validate_attempt_outcome(attempt, outcome):
    if attempt.node['class'] == 'provider_phased':
        prepared = outcome.phased
        if (not isinstance(prepared, phased_providers.EvaluatedPhasedPrepared)
                or prepared.bindings.attempt is not attempt):
            raise ValueError("phased effect requires its concrete prepared outcome")
        result = coerce_evaluated_value(prepared.value.json_value(), attempt.node["result"],
            context="prepared phased provider result")
        return result, canonical_sha256(result.json_value()), prepared.proof, prepared
    if attempt.node['class'] == 'run_ref':
        return project_evaluated_run_ref(attempt.node, outcome.run_ref, attempt.attempt_files)
    if attempt.node['class'] == 'agent_turn':
        return agent_turns.project_turn(attempt, outcome)
    if attempt.node['class'] == 'agent':
        result, digest = allocation_result(attempt)
    elif attempt.node['class'] == 'command':
        result, digest = command_result(attempt.node, attempt_files=attempt.attempt_files,
            workspace_files=attempt.workspace_files, result_path=outcome.result_path)
    else:
        result, digest = _provider_outcome(attempt, outcome)
    return result, digest, None, None


def _provider_outcome(attempt, outcome):
    if is_text_result(attempt.node):
        return text_result(outcome.final_text)
    if attempt.resolved.restricted_profile is not None and outcome.terminal_json is None:
        from .live_interaction import LiveRouteError
        raise LiveRouteError("live_codex_unresolved", "managed worker lacks a checked terminal reply", keep_pending=True)
    return provider_result(attempt.node, attempt.resolved, attempt.attempt_files,
        attempt.workspace_files, outcome.result_path, slash_text=outcome.slash_text, terminal_json=outcome.terminal_json,
        transport=provider_transport(attempt.provider_executor, attempt.node))


def _check_phased_slots(authority, node, identity, snapshot, resolved, workspace, result_path, site_classes) -> None:
    """A phased step's output slots, before its new `started` and after `check_phased_retry` cleaned up and
    abandoned an old attempt. A refusal closes a pending old attempt `failed` with the refusal's code, so the run is
    left as a failed attempt that a corrected source can move past (`resume --accept-changes=TOKEN`)."""
    try:
        effect_inputs.check_phased_output_slots(authority, node, resolved, workspace, result_path)
    except ProviderPerformerError as exc:
        pending = snapshot.pending_starts.get(identity)
        error = None if pending is None else _fail_started_effect(
            authority, identity, pending.data["attempt"], site_classes, exc)
        if error is not None:
            raise error from exc
        raise


def _fail_started_effect(authority, identity, ordinal, site_classes, exc, *, closure=None,
                         retry_at=None) -> Exception | None:
    try:
        after = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
        pending = after.pending_starts.get(identity)
        if pending is not None and pending.data["attempt"] == ordinal:
            failure = {
                "record": "failed",
                "identity": identity,
                "attempt": ordinal,
                "code": getattr(exc, "code", "evaluated_execution_failed"),
                "exit_info": getattr(exc, "exit_info", None) or {},
            }
            violations = getattr(exc, "violations", None)
            if violations is not None:
                failure["violations"] = violations
            if closure is not None:
                failure["closure"] = closure
            if retry_at is not None:
                failure["retry_at"] = retry_at
            append_record(authority.memo_path, failure, run_files=authority.run_files, checked_authority=authority)
    except ViewPublicationError:
        raise
    except (MemoError, OSError, ValueError) as publication_error:
        exc.retry_at = None     # a failure that is not durable schedules no retry
        return publication_error
    return None
