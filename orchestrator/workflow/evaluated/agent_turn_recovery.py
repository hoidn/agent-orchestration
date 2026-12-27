"""Pending agent-turn recovery on resume (design "Persistence" failure table; ruling R3 on pgid reuse).

A `started` agent turn with no commit is classified from its receipt and the native store, never by the
generic retry rule, and no prompt is sent while classifying. Quiescence comes first: the recorded process
group is probed (read-only preflight, `probe_only=True`) or stopped (under the writer lock) before any
native read decides the outcome; inability to prove it stopped is `unresolved`.

Bootstrap (design "Bootstrap retry policy"; only an agent with no committed turn, only by explicit `resume`): after
quiescence and reconciliation, an uncertain first turn is abandoned — receipt `abandoned` and `abandoned.json`, then
`failed agent_bootstrap_restarted` while the attempt is still pending — before the caller appends the next `started`.

Depends on: the attempt directory's receipt, `result.json` and `abandoned.json` (through `run_files.subroot`), the
native store adapter carried by `ResolvedTurn`, `/proc/<pid>/stat` (leader start time), `os.killpg`, the memo journal,
and `agent_turns.update_receipt` / `agent_turns.append_record` (the hookable writers used by kill-point drivers).
"""

from __future__ import annotations

import logging
import os
import signal
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from orchestrator.providers.native_store import NativePosition, NativeStoreError
from orchestrator.providers.types import RestrictedProfile
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256

from . import agent_turns
from .agent_sessions import (KEYED_RECEIPT_SCHEMAS, MANAGED_RECEIPT_SCHEMA, RECEIPT_SCHEMA, Receipt,
                             TEXT_RECEIPT_SCHEMA, read_receipt)
from .agent_turns import AgentTurnError
from .authority import _require_retained_root
from .commands import workspace_relative_path
from .declaration import declaration_subject, replay_parts, written_subject
from .memo import MemoError, read_memo
from .memo_reducer_agents import DISPATCHED_FAILURE_CODES

logger = logging.getLogger(__name__)
_STOP_STEPS = ((0, 0.0), (signal.SIGTERM, 2.0), (signal.SIGKILL, 5.0))   # probe (signal 0), then the executor's termination shape


@dataclass(frozen=True)
class PendingTurn:
    disposition: str            # recoverable | not_dispatched | unresolved | bootstrap | needs_quiescence (probe_only)
    receipt: Receipt | None
    native_turn: Any            # NativeTurn | None
    detail: str
    native_text: str | None = None
    terminal_json: bytes | None = None
    quiescent: bool = False
    managed_evidence: Any = None


def quiesce(receipt: Receipt, *, probe_only: bool = False) -> str:
    """Prove the recorded process group gone, stopping it first unless `probe_only`.

    Returns "quiescent" (group gone), "alive" (probe_only and the group still answers; nothing was signalled) or
    "unprovable" (we do not own the pgid, or it survives SIGTERM + grace + SIGKILL + grace).

    R3: the pgid number is reusable once every member of our group has exited. A live leader whose start time differs
    from the one recorded at `launching` is therefore an unrelated process and is never signalled. A leader with no
    `/proc` entry says nothing about lingering members (Linux keeps the number reserved while the group has any), so
    the probe and signals proceed.
    """
    if receipt.pgid is None:
        return "quiescent" if receipt.completion in {"intent", "not_dispatched"} else "unprovable"   # launched, pgid never bound
    if _leader_reused(receipt):
        return "quiescent"                                           # our group is gone; never signal a stranger
    try:
        for sig, grace in _STOP_STEPS[:1] if probe_only else _STOP_STEPS:
            os.killpg(receipt.pgid, sig)
            _wait_until_gone(receipt.pgid, grace)
    except ProcessLookupError:
        return "quiescent"
    except PermissionError:
        return "unprovable"                                          # a reused pgid we do not own
    return "alive" if probe_only else "unprovable"


def _leader_reused(receipt: Receipt) -> bool:
    """R3: a live leader whose start time differs from the one recorded at `launching` is not our process."""
    live = agent_turns.leader_start_time(receipt.pgid)
    return receipt.leader_start_time is not None and live is not None and live != receipt.leader_start_time


def _wait_until_gone(pgid: int, grace: float) -> None:
    """Raise ProcessLookupError as soon as the group is empty; return when `grace` expires with members left."""
    deadline = time.monotonic() + grace
    while True:
        os.killpg(pgid, 0)
        if time.monotonic() >= deadline:
            return
        time.sleep(0.05)


def classify_pending_turn(authority, node, identity, snapshot, workspace, resolved, *, probe_only: bool = False) -> PendingTurn:
    """Reconcile a pending agent turn from its receipt and the native store; sends no prompt (design failure table).

    `probe_only=True` is the read-only resume preflight: it never signals a process and reports a live group as
    `needs_quiescence`, which the preflight admits; the writer-locked `prepare_pending` quiesces and re-classifies.
    A receipt locator is only a candidate until `locate` finds its store and that store shows this attempt's turn.
    """
    pending = snapshot.pending_starts[identity]
    try:
        files = authority.run_files.subroot(Path(pending.data["result_path"]).parent)
    except FileNotFoundError:       # killed between the `started` append and `mkdir_exclusive`: no receipt, no launch
        return PendingTurn("not_dispatched", None, None, "attempt directory never created", quiescent=True)
    try:
        receipt = read_receipt(files)
        if receipt is None and resolved.restricted_profile == RestrictedProfile.CODEX_SKILL_V1 and files.exists("prompt.txt"):
            return PendingTurn("unresolved", None, None, "checker input exists without its keyed receipt")
        result_present = receipt is not None and receipt.schema not in KEYED_RECEIPT_SCHEMAS and files.exists("result.json")
    finally:
        files.close()
    if receipt is not None and (receipt.turn, receipt.attempt, receipt.input_digest) != (
            identity, pending.data["attempt"], pending.data["input_digest"]):
        raise MemoError("memo_inconsistent", f"receipt of {identity} disagrees with its started reservation")
    if receipt is not None:
        _verify_pending_binding(authority, resolved, receipt)
    undispatched = _undispatched(receipt)
    if undispatched is not None:
        return PendingTurn("not_dispatched", receipt, None, undispatched, quiescent=True)
    stopped = quiesce(receipt, probe_only=probe_only)
    if stopped == "alive":
        return PendingTurn("needs_quiescence", receipt, None, "the dispatched process group is still alive; quiesce under the writer lock")
    if stopped == "unprovable":
        return PendingTurn("unresolved", receipt, None, "the dispatched process group cannot be proven stopped")
    return replace(_classify_quiescent(authority, pending, workspace, resolved, receipt, result_present, snapshot), quiescent=True)


def _classify_quiescent(authority, pending, workspace, resolved, receipt, result_present, snapshot):
    first_turn = resolved.predecessor is None
    if receipt.completion == "abandoned":
        return _uncertain(first_turn, receipt, None, "native candidate was abandoned")
    if receipt.completion == "conflicted":
        return PendingTurn("unresolved", receipt, None, "native and live evidence conflict")
    marker = workspace_relative_path(workspace, authority.run_root / pending.data["result_path"])
    if resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1:
        from .live_codex import classify_pending
        return classify_pending(authority, pending, snapshot, resolved, receipt)
    if resolved.restricted_profile in {RestrictedProfile.PI_JSON_V1, RestrictedProfile.PI_SCOPED_LEAD_V1}:
        return _classify_restricted(authority.run_files, pending, receipt, resolved, marker)
    try:
        live = _captured_live_reply(authority.run_files, pending, receipt)
    except ValueError as exc:
        return PendingTurn("unresolved", receipt, None, f"captured live evidence is contradictory or malformed: {exc}")
    return _classify_native(first_turn, receipt, resolved, marker, result_present, live)


def _classify_restricted(run_files, pending, receipt, resolved, marker):
    """A checked terminal needs both a captured Pi completion and the exact native successor."""
    from orchestrator.providers.pi.transport import stdout_before_turn

    adapter = resolved.adapter
    scoped = resolved.restricted_profile == RestrictedProfile.PI_SCOPED_LEAD_V1
    session, raw, diagnostics = _restricted_terminal(run_files, pending, receipt, scoped=scoped)
    locator = receipt.locator if session is None else session["session_id"]
    before = None if receipt.position_before is None else NativePosition.from_record(receipt.position_before)
    try:
        located = None if locator is None else adapter.locate(locator)
        if located is None or located.path is None:
            return PendingTurn("unresolved", receipt, None, "restricted session is missing or ambiguous")
        head = adapter.head(located.path)
        facts = agent_turns.restricted_pi_completion(resolved, located.path, before, marker, session, raw, diagnostics)
    except (NativeStoreError, ValueError):
        return PendingTurn("unresolved", receipt, None, "restricted native store is unreadable")
    if head.locator == locator and stdout_before_turn(raw, locator) and _head_unchanged(receipt, head, before):
        return PendingTurn("not_dispatched", receipt, None, "head and wire unchanged, process group quiescent")
    if facts is not None and head.locator == locator:
        turn, reply, _proposals = facts
        if _agrees(receipt, turn, reply.decode("utf-8")):
            return PendingTurn("recoverable", replace(receipt, locator=locator), turn,
                               "restricted native completion confirmed", terminal_json=reply)
    return PendingTurn("unresolved", receipt, None, "restricted terminal and native successor do not agree")


def _restricted_terminal(run_files, pending, receipt, *, scoped):
    from orchestrator.providers.pi.transport import PiJsonAccumulator

    try:
        with _attempt_files(run_files, pending) as files:
            raw = files.read("stdout.txt")
            diagnostics = files.read("stderr.txt") if scoped else b""
    except (OSError, ValueError):
        return None, None, b""
    codec = PiJsonAccumulator()
    codec.feed(raw)
    session, _ = codec.finalize(expected_session_id=receipt.locator, require_terminal=True)
    return session, raw, diagnostics


def _captured_live_reply(run_files, pending, receipt):
    if receipt.schema != TEXT_RECEIPT_SCHEMA:
        return None
    with _attempt_files(run_files, pending) as files:
        return agent_turns.read_captured_reply(files, receipt)


def _expected_schema(resolved):
    if resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1:
        return MANAGED_RECEIPT_SCHEMA
    return TEXT_RECEIPT_SCHEMA if resolved.provider_node.get("result_mode") == "text" else RECEIPT_SCHEMA


def _verify_pending_binding(authority, resolved, receipt: Receipt) -> None:
    expected = _expected_schema(resolved)
    if receipt.schema != expected:
        raise MemoError("memo_inconsistent", "agent receipt delivery differs from its reservation")
    predecessor = resolved.predecessor
    expected = None if predecessor is None else predecessor.data
    if (receipt.run_id, receipt.agent, receipt.adapter, receipt.config_digest) != (
            authority.header["run_id"], resolved.agent.identity, resolved.adapter.metadata_mode, resolved.agent.config_digest):
        raise MemoError("memo_inconsistent", "agent receipt differs from the bound agent or run")
    actual = (receipt.predecessor, receipt.position_before)
    expected_binding = (None, None) if expected is None else (expected["identity"], expected["proof"]["position"])
    if actual != expected_binding or receipt.mode != ("fresh" if expected is None else "resume") or (
            expected is not None and receipt.locator != expected["proof"]["locator"]):
        raise MemoError("memo_inconsistent", "agent receipt differs from the committed native predecessor")


def _undispatched(receipt: Receipt | None) -> str | None:
    """Non-dispatch the receipt alone proves: no child was ever bound, or an earlier resume already proved it."""
    if receipt is None or receipt.completion == "intent":
        return "no child bound (no `launching` receipt)"
    return "receipt records proven non-dispatch" if receipt.completion == "not_dispatched" else None


def _classify_native(first_turn, receipt: Receipt, resolved, marker, result_present, live) -> PendingTurn:
    """After quiescence, project a later exact native completion without its typed result; first turns bootstrap as before."""
    before = None if receipt.position_before is None else NativePosition.from_record(receipt.position_before)
    try:
        facts = _native_facts(receipt, resolved, marker, before)
    except NativeStoreError as exc:
        return _uncertain(first_turn, receipt, None, f"native store is unreadable ({type(exc).__name__})")
    if facts is None:
        return _uncertain(first_turn, receipt, None, "native session is missing, ambiguous or unknown")
    head, turn, text = facts
    if turn is not None:
        return _classify_completed(first_turn, receipt, turn, text, result_present, live)
    if _head_unchanged(receipt, head, before):
        return PendingTurn("not_dispatched", receipt, None, "head unchanged, process group quiescent")
    return _uncertain(first_turn, receipt, None, "native state advanced, open or uncertain without an intact result")


def _classify_completed(first_turn, receipt, turn, text, result_present, live):
    if live is not None and live != (turn.position.turn_id, text):
        return PendingTurn("unresolved", receipt, turn, "native and captured live replies differ")
    if _agrees(receipt, turn, text) and (text is not None or result_present or not first_turn):
        return PendingTurn("recoverable", receipt, turn, "native completion confirmed", text)
    return _uncertain(first_turn, receipt, turn, "native state advanced, open or uncertain without an intact result")


def _native_facts(receipt: Receipt, resolved, marker, before):
    """Read the head, paired completion and optional inline text from the uniquely located native store."""
    adapter = resolved.adapter
    located = None if receipt.locator is None else adapter.locate(receipt.locator)
    if located is None or located.path is None:
        return None
    head = adapter.head(located.path)
    if head.locator != receipt.locator:
        return None
    if receipt.schema == TEXT_RECEIPT_SCHEMA:
        found = agent_turns.correlated_receipt_turn(receipt, resolved, located.path, before)
        return (head, None, None) if found is None else (head, *found)
    return head, adapter.completed_turn(located.path, after=before, prompt_marker=marker), None


def _agrees(receipt: Receipt, turn, text) -> bool:
    """A `completed` receipt's position is frozen: the store must still show exactly that turn."""
    return receipt.completion != "completed" or (
        receipt.position_after == turn.position.record() and (receipt.prepared_text is None or receipt.prepared_text == text)
    )


def _head_unchanged(receipt: Receipt, head, before) -> bool:
    """Only a resumed conversation can prove non-advance; a `completed` receipt already saw our turn."""
    return receipt.mode == "resume" and receipt.completion != "completed" and not head.open_turn and head.position == before


def _uncertain(first_turn, receipt, turn, detail) -> PendingTurn:
    return PendingTurn("bootstrap" if first_turn else "unresolved", receipt, turn, detail)


def prepare_pending(authority, node, operands, identity, snapshot, *, resolved, dependencies, context):
    """Writer-locked half of recovery, behind `prepare_agent_attempt`: quiesce, re-classify, then act.

    `recoverable` -> a `PreparedAttempt` for the pending ordinal (`recovered=True`, no new `started`);
    `not_dispatched` -> the receipt records `not_dispatched` first, then the pending attempt is closed `failed` with
    `provider_preparation_failed` (R5: delivery never reached the native session; outside `DISPATCHED_FAILURE_CODES`;
    the reducer refuses a new start beside a pending one) and its proof in `exit_info.error`; None is returned, so the
    caller allocates the next attempt;
    `bootstrap` (first turn, quiesced, nothing recoverable) -> `abandon_candidate`, then None (the next attempt);
    anything else keeps the start pending as `agent_turn_unresolved`.
    """
    classified = classify_pending_turn(authority, node, identity, snapshot, context["workspace"], resolved)
    pending = snapshot.pending_starts[identity]
    if classified.disposition == "bootstrap":
        with _attempt_files(context["run_files"], pending) as files:
            abandon_candidate(authority, files, pending, classified.receipt, context["site_classes"])
        return None
    if classified.disposition == "not_dispatched":
        if classified.receipt is not None and classified.receipt.completion != "not_dispatched":
            _update(context["run_files"], pending, completion="not_dispatched")       # R6: the receipt records the proof
        _require_retained_root(authority.run_files)
        agent_turns.append_record(authority.memo_path, {"record": "failed", "identity": identity, "attempt": pending.data["attempt"],
                                                        "code": "provider_preparation_failed",
                                                        "exit_info": {"error": f"interrupted before native append: {classified.detail}"}},
                                  run_files=authority.run_files, checked_authority=authority)
        return None
    if classified.disposition != "recoverable":
        raise AgentTurnError("agent_turn_unresolved", f"{identity}: pending attempt {pending.data['attempt']} is "
                             f"{classified.disposition}: {classified.detail}", keep_pending=True)
    return _recovered_attempt(authority, node, operands, identity, snapshot, classified, dependencies, context)


def _update(run_files, pending, **changes) -> None:
    with _attempt_files(run_files, pending) as files:
        agent_turns.update_receipt(files, **changes)


@contextmanager
def _attempt_files(run_files, start):
    files = run_files.subroot(Path(start.data["result_path"]).parent)
    try:
        yield files
    finally:
        files.close()


def latest_failure(snapshot, identity) -> dict | None:
    """The `failed` row closing the turn's latest attempt, or None (no attempt, pending, or committed)."""
    latest = snapshot.latest_starts.get(identity)
    if latest is None or identity in snapshot.pending_starts:
        return None
    return next((e.data for e in reversed(snapshot.entries) if e.data["record"] == "failed"
                 and e.data["identity"] == identity and e.data["attempt"] == latest.data["attempt"]), None)


def abandon_candidate(authority, pending_files, pending, receipt, site_classes) -> dict:
    """Durably mark the old native candidate abandoned, then close its attempt `failed` while it is still pending.

    Idempotent at every kill point: an `abandoned` receipt, an existing `abandoned.json` and an existing `failed` row are
    each left as they are, so the next resume completes the ordering without adopting the candidate or duplicating
    `failed`. Returns the `failed` row it appended or would append.
    """
    attempt, locator = pending.data["attempt"], None if receipt is None else receipt.locator
    if receipt is not None and receipt.completion == "launching":
        agent_turns.update_receipt(pending_files, completion="unknown")     # the receipt has no launching -> abandoned edge
    if receipt is not None and receipt.completion != "abandoned":
        agent_turns.update_receipt(pending_files, completion="abandoned")
    if not pending_files.exists("abandoned.json"):
        pending_files.write_atomic("abandoned.json", canonical_json_bytes(
            {"schema": "agent_turn_abandoned.v1", "attempt": attempt, "locator": locator}))
    identity = pending.data["identity"]
    failure = {"record": "failed", "identity": identity, "attempt": attempt, "code": "agent_bootstrap_restarted",
               "exit_info": {"abandoned_attempt": attempt, "locator": locator}}
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files)
    if identity in snapshot.pending_starts:
        _require_retained_root(authority.run_files)
        agent_turns.append_record(authority.memo_path, failure, run_files=authority.run_files, checked_authority=authority)
    logger.warning("[agent_bootstrap_restarted] %s abandoned attempt %s", identity, attempt)   # logical identities only
    return failure


def restart_failed_turn(authority, identity, snapshot, context) -> None:
    """Before a new `started` with no pending attempt: a later turn whose latest attempt returned an invalid result
    refuses (checked before D1, which would otherwise report the failed turn's own append as divergence); a first turn
    whose latest attempt failed after dispatch (`provider_result_invalid`, or `agent_bootstrap_restarted` after a crash
    before the next start) is a bootstrap: its candidate is marked abandoned if not yet, and the diagnostic is logged."""
    failure = latest_failure(snapshot, identity)
    if failure is None or failure["code"] not in DISPATCHED_FAILURE_CODES:
        return
    if failure["code"] == "agent_turn_result_invalid":
        raise AgentTurnError("agent_turn_result_invalid", f"{identity}: attempt {failure['attempt']} returned an invalid "
                             "result after the agent's first committed turn; it cannot be restarted")
    latest = snapshot.latest_starts[identity]
    with _attempt_files(context["run_files"], latest) as files:
        abandon_candidate(authority, files, latest, read_receipt(files), context["site_classes"])


def resolve_pending_input(authority, node, operands, identity, snapshot, context):
    """Rebind the exact pending attempt, including durable profile and service inputs."""
    from . import effect_inputs

    pending = snapshot.pending_starts[identity]
    resolved, parts, _files = effect_inputs._resolve_effect_input(
        authority, node, operands, identity, context["workspace"], context["reader"], None, pending, None,
        pending.data["result_path"], owner=None, launch_cwd=context.get("launch_cwd"), snapshot=snapshot,
        releases=context.get("releases", frozenset()))
    parts = replay_parts(parts, pending.data["input_parts"], declaration_subject(node, resolved),
                         written_subject(authority, pending, node, resolved))
    if parts != pending.data["input_parts"] or canonical_sha256(parts) != pending.data["input_digest"]:
        raise effect_inputs._EffectInputDiverged(identity, "the pending agent turn's input changed before recovery")
    return resolved


def confirm_recovered_receipt(run_files, pending, classified):
    if classified.receipt.completion != "completed":
        _update(run_files, pending, locator=classified.receipt.locator,
            position_after=classified.native_turn.position.record(), completion="completed")


def _recovered_attempt(authority, node, operands, identity, snapshot, classified: PendingTurn, dependencies, context):
    """The pending ordinal re-resolved at its own result path; its input must not have changed since `started`."""
    pending = snapshot.pending_starts[identity]
    resolved = resolve_pending_input(authority, node, operands, identity, snapshot, context)
    confirm_recovered_receipt(context["run_files"], pending, classified)
    return recovered_attempt(authority, node, identity, pending, resolved, classified, dependencies, context)


def recovered_attempt(authority, node, identity, pending, resolved, classified, dependencies, context):
    from .effect_execution import PreparedAttempt

    return PreparedAttempt(authority, node, identity, pending.data["attempt"], pending.data["result_path"], pending.data["input_digest"],
                           pending.data["input_parts"], pending.data["implementation_files"],
                           agent_turns.turn_dependencies(resolved, dependencies), replace(resolved, pending=classified),
                           context["workspace"], context["workspace_files"], context["site_classes"], context.get("provider_executor"),
                           context["run_files"].subroot(Path(pending.data["result_path"]).parent), context.get("launch_cwd"),
                           context.get("stream_output", False), views=context.get("views"), recovered=True)


def recover_pending_turn(attempt):
    """Perform step of a recovered attempt: no dispatch; the outcome is the classified native turn."""
    from .effect_execution import ExternalOutcome
    pending = attempt.resolved.pending
    turn = pending.native_turn if pending.native_text is None else (pending.native_turn, pending.native_text)
    return ExternalOutcome(result_path=agent_turns._result_path(attempt), agent_turn=turn, terminal_json=pending.terminal_json)
