"""Reconcile saved managed attempts on the run writer without native dispatch."""

from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import time

from orchestrator.workflow.run_ref.contracts import canonical_sha256

from . import agent_turn_recovery, agent_turns, effect_inputs
from .agent_turns import AgentTurnError
from .attempts import attempt_result_path
from .live_interaction import Decision, LiveRouteError, TurnKey
from .live_protocol import Delivery, DeliveryProof, bounded_json, text
from .memo import MemoError

_TERMINAL = {"acknowledged", "rejected", "expired"}


def reconcile_delivery(writer, target, nonce):
    if type(target) is not TurnKey or not text(nonce, 128):
        return Decision("", "invalid")
    live = writer.snapshot().live
    state = live.actions.get(nonce)
    if state is None or state.proposed.data["turn"] != asdict(target):
        return Decision(nonce, "stale")
    if state.disposition in _TERMINAL:
        return Decision(nonce, state.disposition)
    recovery_key = target.activation, target.attempt
    if recovery_key not in writer.recovery_attempts:
        return Decision(nonce, "denied")
    if state.disposition in {"proposed", "won"}:
        writer.routes._record(target, nonce, "expired")
        return Decision(nonce, "expired")
    row = state.proposed.data
    delivery = Delivery(target, nonce, row["action"], json.dumps(row["payload"], ensure_ascii=False),
                        row["request_id"], row["generation"], row.get("command"))
    return _reconcile_offer(writer, delivery, state, writer.recovery_attempts[recovery_key])


def _reconcile_offer(writer, delivery, state, attempt):
    probe = getattr(writer.coordinator.adapter, "reconcile_delivery", None)
    try:
        proof = None if probe is None or attempt is None else probe(delivery, attempt=attempt)
    except (OSError, ValueError):
        proof = None
    receipt = _action_receipt(delivery, proof)
    if receipt is not None:
        writer.routes._record(delivery.target, delivery.nonce, proof.disposition, {
            "native_key": delivery.native_key, "receipt": receipt,
        })
        return Decision(delivery.nonce, proof.disposition)
    if state.disposition == "offered":
        writer.routes._record(delivery.target, delivery.nonce, "uncertain")
    return Decision(delivery.nonce, "uncertain")


def _action_receipt(delivery, proof):
    if type(proof) is not DeliveryProof or proof.disposition not in {"acknowledged", "rejected"}:
        return None
    if type(proof.target) is not TurnKey or asdict(proof.target) != asdict(delivery.target):
        return None
    if type(proof.target.attempt) is not int or type(proof.target.session_generation) is not int:
        return None
    if type(proof.generation) is not type(delivery.generation) or (
            proof.nonce, proof.native_key, proof.request_id, proof.generation) != (
            delivery.nonce, delivery.native_key, delivery.request_id, delivery.generation):
        return None
    receipt = bounded_json(proof.receipt)
    return receipt if type(receipt) is dict and receipt else None


def recover_prefix(writer, prefix):
    """Finish checked saved service/direct attempts before the evaluator resumes new work."""
    snapshot = writer.snapshot()
    if not snapshot.live.turns:
        return
    for reached in prefix.commits:
        _settle_saved_commit(writer, snapshot, reached)
    reached_by_identity = {reached.identity: reached for reached in prefix.frontiers}
    unresolved = []
    for key, entry in reversed(snapshot.live.turns.items()):
        if key in snapshot.live.outcomes:
            continue
        try:
            _recover_reserved(writer, reached_by_identity.get(key[0]), entry.data)
        except (AgentTurnError, LiveRouteError) as exc:
            unresolved.append(exc)
    if unresolved:
        raise unresolved[0]


# Kept outside the runtime dispatcher so recovery cannot accidentally start a provider.
def _recover_reserved(writer, reached, reservation):
    identity, ordinal = reservation["activation"], reservation["attempt"]
    snapshot = writer.snapshot()
    pending = snapshot.pending_starts.get(identity)
    if reached is None:
        raise MemoError("memo_inconsistent", "managed reservation has no reached checked effect")
    if pending is None:
        if reservation["anchor"] is not None or reached.node.get("timing_role") == "monitor":
            _retire_unstarted_turn(writer, reached, reservation, snapshot)
        return
    if pending.data["attempt"] != ordinal:
        raise MemoError("memo_inconsistent", "managed pending start differs from its reservation")
    if reached.node["class"] == "agent_turn":
        _recover_agent(writer, reached, reservation, snapshot, pending)
    else:
        _recover_provider(writer, reached, reservation, pending, snapshot)


def _prepared_context(writer, reached, row):
    context = writer.coordinator.context
    launch_cwd = effect_inputs.resolve_launch_cwd(context["workspace"], reached.launch_workspace,
        identity=reached.identity, previous=row)
    return dict(context, reader=reached.reader, launch_cwd=launch_cwd, releases=reached.releases)


def _settle_saved_commit(writer, snapshot, reached):
    row = reached.commit
    key = reached.identity, row.data["attempt"]
    if key not in snapshot.unsettled_coordinators or key not in snapshot.live.turns:
        return
    from .runtime import _reuse_reached_commit

    coordinator = writer.coordinator
    authority = coordinator.authority
    context = _prepared_context(writer, reached, row)
    resolved, parts, _files = effect_inputs._resolve_effect_input(
        authority, reached.node, reached.operands, reached.identity, context["workspace"], reached.reader,
        row, None, None, row.data["result_path"], owner=reached.owner, launch_cwd=context["launch_cwd"], snapshot=snapshot,
        releases=reached.releases)
    _reuse_reached_commit(authority, reached.node, reached.identity, parts, canonical_sha256(parts),
        effect_inputs.effect_dependencies(reached.operands, reached.launch_workspace, reached.releases), resolved,
        context["workspace"], row, snapshot, context["site_classes"])


def _retire_unstarted_turn(writer, reached, reservation, snapshot):
    authority = writer.coordinator.authority
    context = _prepared_context(writer, reached, None)
    identity, ordinal = reached.identity, reservation["attempt"]
    result_path = attempt_result_path(identity, ordinal)
    resolved, parts, files = effect_inputs._resolve_effect_input(
        authority, reached.node, reached.operands, identity, context["workspace"], reached.reader,
        None, None, None, result_path, owner=reached.owner, launch_cwd=context["launch_cwd"], snapshot=snapshot,
        releases=reached.releases)
    _, parts = agent_turns.live_turn_input(authority, context["workspace"], result_path, resolved, parts,
        profile=reservation.get("profile"), service_input=reservation.get("service_input"))
    writer.append(dict(record="started", identity=identity, attempt=ordinal, input_parts=parts,
        input_digest=canonical_sha256(parts), result_path=result_path, implementation_files=files, time=time.time()))
    _record_no_dispatch(writer, reservation, "turn was reserved before the start was recorded")


def _recover_agent(writer, reached, reservation, snapshot, pending):
    identity, node, operands = reached.identity, reached.node, reached.operands
    authority = writer.coordinator.authority
    context = _prepared_context(writer, reached, pending)
    resolved = agent_turn_recovery.resolve_pending_input(authority, node, operands, identity, snapshot, context)
    classified = agent_turn_recovery.classify_pending_turn(authority, node, identity, snapshot, context["workspace"], resolved)
    key = identity, pending.data["attempt"]
    target = snapshot.live.bindings.get(key)
    if classified.disposition == "not_dispatched" and target is None:
        _retire_undispatched_agent(writer, reservation, pending, classified)
        return
    if not classified.quiescent or classified.receipt is None:
        _reconcile_actions(writer, key, target, None)
        raise AgentTurnError("agent_turn_unresolved", f"{identity}: {classified.detail}", keep_pending=True)
    dependencies = effect_inputs.effect_dependencies(operands, reached.launch_workspace, reached.releases)
    attempt = agent_turn_recovery.recovered_attempt(authority, node, identity, pending, resolved, classified,
                                                    dependencies, context)
    try:
        _reconcile_agent(writer, attempt, reservation, classified, target, pending)
    finally:
        attempt.attempt_files.close()


def _retire_undispatched_agent(writer, reservation, pending, classified):
    receipt = classified.receipt
    if receipt is not None and receipt.completion != "not_dispatched":
        agent_turn_recovery._update(writer.coordinator.authority.run_files, pending, completion="not_dispatched")
    _record_no_dispatch(writer, reservation, classified.detail)


def _record_no_dispatch(writer, reservation, detail):
    identity, ordinal = reservation["activation"], reservation["attempt"]
    writer.close_reserved(identity, ordinal)
    writer.append(dict(record="failed", identity=identity, attempt=ordinal,
        code="provider_preparation_failed", exit_info={"error": detail}))


def _reconcile_agent(writer, attempt, reservation, classified, target, pending):
    key = attempt.identity, attempt.ordinal
    if target is not None:
        if classified.native_turn is not None and target.native_turn != classified.native_turn.position.turn_id:
            raise LiveRouteError("agent_turn_unresolved", "native completion differs from the saved live binding", keep_pending=True)
        _reconcile_actions(writer, key, target, attempt)
    if classified.disposition == "not_dispatched" and not _acknowledged_action(writer, target):
        _cancel_unanswered_requests(writer, target)
        if writer.ready(attempt):
            _retire_undispatched_agent(writer, reservation, pending, classified)
            return
    if classified.disposition != "recoverable":
        raise AgentTurnError("agent_turn_unresolved", f"{key[0]}: {classified.detail}", keep_pending=True)
    _publish_recovered_agent(writer, attempt, reservation, classified, target, pending)


def _publish_recovered_agent(writer, attempt, reservation, classified, target, pending):
    from .runtime import finish_effect

    key = attempt.identity, attempt.ordinal
    if target is None:
        native_turn = classified.native_turn.position.turn_id
        target = TurnKey(reservation["run"], reservation["revision"], reservation["site"], key[0], key[1], 1, native_turn)
        writer.append(dict(record="live_turn_bound", turn=asdict(target)))
    if not _requests_acknowledged(writer, target):
        _cancel_unanswered_requests(writer, target)
        raise LiveRouteError("live_recovery_pending", "native completion lacks an acknowledged reply", keep_pending=True)
    if not writer.ready(attempt):
        raise LiveRouteError("live_recovery_pending", f"{attempt.identity}: owned services are still pending", keep_pending=True)
    agent_turn_recovery.confirm_recovered_receipt(attempt.authority.run_files, pending, classified)
    writer.close_reserved(*key)
    finish_effect(attempt, agent_turn_recovery.recover_pending_turn(attempt), fatal_publication=True)


def _reconcile_actions(writer, key, target, attempt):
    if target is None:
        return
    writer.recovery_attempts[key] = attempt
    try:
        actions = [writer.reconcile(target, nonce) for nonce, state in writer.snapshot().live.actions.items()
                   if state.proposed.data["turn"] == asdict(target)]
    finally:
        del writer.recovery_attempts[key]
    if any(decision.disposition == "uncertain" for decision in actions):
        raise LiveRouteError("live_delivery_uncertain", f"{key[0]}: native delivery cannot be proved", keep_pending=True)


def _requests_acknowledged(writer, target):
    live = writer.snapshot().live
    return all(not request.cancelled and request.winner is not None
               and live.actions[request.winner].disposition == "acknowledged"
               for (turn, _), request in live.requests.items() if turn == target)


def _acknowledged_action(writer, target):
    target_row = asdict(target)
    return any(action.proposed.data["turn"] == target_row and action.disposition == "acknowledged"
               for action in writer.snapshot().live.actions.values())


def _cancel_unanswered_requests(writer, target):
    live = writer.snapshot().live
    for (turn, request_id), request in live.requests.items():
        if turn != target or request.cancelled:
            continue
        state = live.actions.get(request.winner)
        if state is None or state.disposition in {"expired", "rejected"}:
            writer.append(dict(record="live_request_cancelled", turn=asdict(target), request_id=request_id,
                reason="interrupted_before_reply_delivery"))


def _recover_provider(writer, reached, reservation, pending, snapshot):
    key = reservation["activation"], reservation["attempt"]
    target = snapshot.live.bindings.get(key)
    authority = writer.coordinator.authority
    directory = Path(pending.data["result_path"]).parent
    if target is None and not authority.run_files.exists(directory):
        _record_no_dispatch(writer, reservation, "attempt directory was never created")
        return
    if target is not None and getattr(writer.coordinator.adapter, "reconcile_delivery", None) is not None:
        _reconcile_provider_actions(writer, reached, pending, snapshot, target)
    else:
        _reconcile_actions(writer, key, target, None)
    raise LiveRouteError("live_recovery_pending", f"{key[0]}: native provider completion cannot be proved", keep_pending=True)


def _reconcile_provider_actions(writer, reached, pending, snapshot, target):
    from .effect_execution import PreparedAttempt
    from .resume_prefix import RESUME_EXEMPT, refuse_live_attempts

    authority = writer.coordinator.authority
    refuse_live_attempts(authority.run_root.name, snapshot, exempt=RESUME_EXEMPT, run_root=authority.run_root)
    context = _prepared_context(writer, reached, pending)
    row = pending.data
    resolved, parts, _files = effect_inputs._resolve_effect_input(
        authority, reached.node, reached.operands, reached.identity, context["workspace"], reached.reader,
        pending, None, None, row["result_path"], owner=reached.owner, launch_cwd=context["launch_cwd"], snapshot=snapshot,
        releases=reached.releases)
    if parts != row["input_parts"] or canonical_sha256(parts) != row["input_digest"]:
        raise effect_inputs._EffectInputDiverged(reached.identity, "the pending managed provider's input changed before recovery")
    dependencies = tuple(effect_inputs.effect_dependencies(reached.operands, reached.launch_workspace, reached.releases))
    with closing(authority.run_files.subroot(Path(row["result_path"]).parent)) as files:
        attempt = PreparedAttempt(authority, reached.node, reached.identity, row["attempt"], row["result_path"],
            row["input_digest"], parts, row["implementation_files"], dependencies, resolved,
            context["workspace"], context["workspace_files"], context["site_classes"], None, files,
            context["launch_cwd"], recovered=True)
        _reconcile_actions(writer, (reached.identity, row["attempt"]), target, attempt)
