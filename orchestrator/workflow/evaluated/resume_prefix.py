"""Read-only resume prefix discovery and validation, moved out of `runtime.py`.

None of these helpers appends a memo record except through the run-ref reconcile
owner (`reconcile_evaluated_run_ref`), so every `runtime.append_record` kill-point
hook is unaffected. `runtime` imports them back under the same names.
"""

from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.workflow.run_ref.contracts import canonical_sha256

from . import agent_guards, effect_inputs
from .attempt_processes import attempt_processes
from .interactive_turns import attempt_terminal
from .attempts import accepted_attempt_lines, unproven_command_retries
from .closure import resolve_command_evidence
from .memo import MemoError, read_memo
from .replay import Prefix, discover_prefix


def _runtime():
    """`reconcile_evaluated_run_ref` and `_resume_refusal` are called through `runtime`, the names existing
    spies and patches observe (they predate this module)."""
    from . import runtime
    return runtime

logger = logging.getLogger(__name__)


def checked_resume_prefix(authority, inputs, *, run_id, workspace, provider_io, site_classes, confined=None,
                          snapshot=None, commits_proven=False, trace=None):
    """The complete read-only reached-prefix preflight for resume and host settlement.

    `snapshot`: an in-memory reduction to check instead of the journal on disk (the plan's journal as it will be,
    `rebase.py`); None reads the journal. `commits_proven`: the caller has already compared every reached commit's
    fresh input (condition 5), so it is not compared again."""
    if snapshot is None:
        snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    prefix = discover_prefix(authority, snapshot, inputs=inputs, run_id=run_id, provider_io=provider_io, trace=trace)
    _validate_discovered_prefix(authority, prefix, snapshot, workspace, defer_parallel_fault=trace is None, confined=confined,
                                commits_proven=commits_proven, trace=trace)
    from .parallel import has_parallel
    if has_parallel(authority.program):
        from .run_ref import inventory_parallel_run_ref_recovery
        obligations = [reached for reached in prefix.commits if reached.node["class"] == "run_ref"
            and (reached.identity, reached.commit.data["attempt"]) not in snapshot.settlements]
        inventory_parallel_run_ref_recovery(authority, obligations, workspace)
    return snapshot, prefix


def _replay_resume_prefix(authority, inputs, *, run_id, workspace, provider_io, site_classes, confined=None):
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    refuse_live_attempts(authority.run_root.name, snapshot, exempt=RESUME_EXEMPT, run_root=authority.run_root)
    snapshot, prefix = checked_resume_prefix(authority, inputs, run_id=run_id, workspace=workspace,
        provider_io=provider_io, site_classes=site_classes, confined=confined, snapshot=snapshot)
    from .timing import check_pending
    check_pending(snapshot)
    if authority.accept_changes and not authority.plan_accepted:
        _require_changes_to_accept(snapshot, prefix, workspace)
    commits = sorted(snapshot.active_commits.values(), key=lambda entry: entry.offset)
    # Discovery checks every active commit, including untyped historical service results.
    return snapshot, commits, len(commits), prefix.value, not prefix.halted


# The classes `resume` leaves to their own recovery: an agent turn quiesces its recorded process group, and a phased
# provider call's exact-attempt cleanup (`phased_providers.recover_phased_provider_attempt`) ends its terminal's
# processes before the rerun. `invalidate` runs no such cleanup, so it exempts agent turns only.
RESUME_EXEMPT = frozenset({"agent_turn", "provider_phased"})


def refuse_live_attempts(run_id: str, snapshot, *, exempt: frozenset[str], since: int = 0,
                         then: tuple[str, ...] = (), run_root: Path | None = None) -> None:
    """Design P2: refuse `resume_attempt_process_alive` when a live process carries the result locator of a pending
    attempt started at or after journal offset `since`, which resume (or `invalidate`, from its anchor) would
    otherwise supersede; it names every such attempt and its pids, and stops and writes nothing. `then` is the
    command the recovery lines print after the stop command (empty: `resume`). Where process environments cannot be
    read, every such pending attempt counts (as `run_process_alive`). A pending attempt of a class in `exempt` is
    left to its own recovery (`RESUME_EXEMPT`). Under `run_root`, an attempt whose interactive task turn's client
    may survive (design provider_interactive_calls N11 P2) adds its type and `kill-server` commands
    (`refusal.terminals`)."""
    pending = [start for start in sorted(snapshot.pending_starts.values(), key=lambda entry: entry.offset)
               if start.offset >= since and start.data.get("result_path")
               and snapshot.lineage.class_at(start.offset, start.data["identity"]) not in exempt]
    directories = [Path(start.data["result_path"]).parent.as_posix() for start in pending]
    found = attempt_processes(run_id, directories) if pending else {}
    live = [(start, directory) for start, directory in zip(pending, directories) if found is None or found[directory]]
    attempts = [(start.data["identity"], start.data["attempt"], None if found is None else found[directory])
                for start, directory in live]
    if not attempts:
        return
    named = "; ".join(f"{identity} attempt {attempt}" + ("" if pids is None else f" (pids {' '.join(map(str, pids))})")
                      for identity, attempt, pids in attempts)
    reason = ("process environments cannot be read on this platform, so a process of an unfinished attempt may "
              "still be running" if found is None else "a process of an unfinished attempt is still running")
    refusal = effect_inputs._PreflightRefusal("resume_attempt_process_alive",
                                              f"{reason}; its next attempt is not started beside it: {named}")
    refusal.attempts, refusal.then = attempts, then
    refusal.terminals = [] if run_root is None else [
        (identity, attempt, terminal) for (identity, attempt, _pids), (_start, directory) in zip(attempts, live)
        if (terminal := attempt_terminal(Path(run_root) / directory)) is not None]
    raise refusal


def _require_changes_to_accept(snapshot, prefix, workspace) -> None:
    """The flag needs an unproven command attempt whose declared files differ from its `started` evidence, or one
    preflight does not reach yet (it runs after other steps, as after an `invalidate`): those cannot be rehashed
    before they run, so they count, and are printed now as the flag accepts them unseen."""
    reached = {item.identity: item for item in prefix.frontiers}
    unproven = unproven_command_retries(snapshot)
    unreached = [identity for identity in unproven if identity not in reached]
    if unreached:
        logger.warning("[accept_changes_unreached] --accept-changes also accepts steps resume reaches later, "
                       "with their files as they are then:")
        for line in accepted_attempt_lines(snapshot, unreached):
            logger.warning("%s", line)
    elif not any(_evidence_differs(reached[identity], snapshot.latest_starts[identity], workspace)
                 for identity in unproven):
        raise effect_inputs._PreflightRefusal("resume_preflight_failed",
            "--accept-changes: no unfinished command attempt needs it; resume without the flag")


def _evidence_differs(item, start, workspace) -> bool:
    recorded = start.data["implementation_files"]
    try:
        current = resolve_command_evidence(item.node["command"], item.node["closure"], workspace_root=workspace,
            prior=recorded, launch_cwd=effect_inputs.resolve_launch_cwd(workspace, item.launch_workspace))
    except Exception:  # noqa: BLE001 - the boundary check already refused unreadable evidence; count it, so that check decides
        return True
    return current != recorded


def _prepare_parallel_recovery(authority, inputs, run_id, workspace, provider_io, site_classes, confined=None):
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files, authority=authority)
    if not snapshot.entries:
        return Prefix()
    prefix = discover_prefix(authority, snapshot, inputs=inputs, run_id=run_id, provider_io=provider_io)
    _validate_discovered_prefix(authority, prefix, snapshot, workspace, defer_parallel_fault=True, confined=confined)
    from .timing import check_pending
    check_pending(snapshot)
    run_ref_obligations = []
    for reached in prefix.commits:
        if reached.node['class'] == 'run_ref' and (reached.identity, reached.commit.data['attempt']) not in snapshot.settlements:
            run_ref_obligations.append(reached)
    from .run_ref import inventory_parallel_run_ref_recovery, resolve_run_ref_input
    inventory_parallel_run_ref_recovery(authority, run_ref_obligations, workspace)
    for reached in run_ref_obligations:
        resolved, _parts = resolve_run_ref_input(reached.node, reached.operands)
        _runtime().reconcile_evaluated_run_ref(authority, resolved, reached.identity, workspace, reached.commit, site_classes)
    return prefix


def _validate_discovered_prefix(authority, prefix, snapshot, workspace, *, defer_parallel_fault=False, confined=None,
                                proof_only=False, commits_proven=False, trace=None):
    for reached in () if commits_proven else sorted(prefix.commits, key=lambda reached: reached.commit.offset):
        effect_inputs._replay_committed_effect(authority, reached.node, reached.operands,
            reached.identity, reached.reader, reached.commit, workspace, snapshot, reached.owner,
            launch_workspace=reached.launch_workspace, confined=confined, releases=reached.releases,
            profile_check=trace.check_profile if trace is not None else None)
    agent_guards.validate_prefix_receipts(authority, snapshot)
    if proof_only:
        return
    frontiers = frozenset(reached.identity for reached in prefix.frontiers)
    managed = {identity for (identity, attempt) in snapshot.live.turns
               if (identity, attempt) not in snapshot.live.outcomes}
    for reached in prefix.frontiers:
        if reached.identity in managed:
            _check_managed_boundary(authority, reached, snapshot, workspace)
            continue
        effect_inputs._check_resume_boundary(authority, snapshot, reached.node, reached.operands,
            reached.identity, reached.reader, workspace, reached.owner, reached_frontiers=frontiers,
            launch_workspace=reached.launch_workspace, confined=confined, releases=reached.releases)
    if prefix.fault is not None and not (defer_parallel_fault and prefix.fault_in_parallel):
        raise prefix.fault


def _check_managed_boundary(authority, reached, snapshot, workspace):
    pending = snapshot.pending_starts.get(reached.identity)
    if reached.node["class"] != "agent_turn" or pending is None:
        return
    from .agent_turn_recovery import resolve_pending_input

    launch_cwd = effect_inputs.resolve_launch_cwd(workspace, reached.launch_workspace,
        identity=reached.identity, previous=pending)
    resolve_pending_input(authority, reached.node, reached.operands, reached.identity, snapshot,
        dict(workspace=workspace, reader=reached.reader, launch_cwd=launch_cwd, releases=reached.releases))


def _resume_refusal(exc: Exception) -> tuple[int, None]:
    code = getattr(exc, "code", "resume_preflight_failed")
    logger.error("[%s] %s", code, str(exc) or code)
    return 2, None


def _replayed_halt_result(snapshot, value, reached_boundary, refuse):
    if reached_boundary:
        return None
    if snapshot.pending_starts:
        return refuse(
            MemoError("memo_inconsistent", "evaluated halt leaves active effect evidence unsettled")
        )
    terminal = snapshot.terminal
    if terminal is None or terminal.data["outcome"] != "completed":
        return None
    if canonical_sha256(value) != canonical_sha256(terminal.data["value"]):
        return refuse(MemoError("memo_inconsistent", "completed terminal differs from evaluated halt"))
    return 0, terminal.data["value"]
