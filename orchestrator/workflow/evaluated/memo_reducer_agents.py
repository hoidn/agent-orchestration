"""Journal-only agent guards for the pure memo reducer (R1).

Each function reads the reducer's in-memory state (`active`, `entries`,
`class_at`) and raises through `reducer.inconsistent`; none reads a receipt
or touches the filesystem. Receipt-based guards live in the write preflight and
the resume-time prefix validation.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from orchestrator.providers.native_store import PI_CHECKPOINT_MAX_BYTES, NativePosition, supports_correlated_turn
from orchestrator.providers.types import ProviderSessionMetadataMode, RestrictedProfile
from orchestrator.workflow.run_ref.contracts import canonical_sha256

DISPATCHED_FAILURE_CODES = frozenset({"agent_bootstrap_restarted", "agent_turn_result_invalid", "provider_result_invalid"})

_PROOF_FIELDS = {"adapter", "locator", "position", "predecessor", "agent", "config_digest"}
_TEXT_PROOF_FIELDS = _PROOF_FIELDS | {"generation", "request_key", "position_before"}


def check_started(reducer, identity: str, kind: str) -> None:
    """An `agent_turn` start requires an active allocation commit and no pending earlier attempt of the turn."""
    if kind != "agent_turn":
        return
    if identity in reducer.pending:
        raise reducer.inconsistent(f"agent turn {identity} starts a new attempt while an earlier attempt is still pending")
    if not any(commit.data["effect_class"] == "agent" for commit in reducer.active.values()):
        raise reducer.inconsistent(f"agent turn {identity} started without an active allocation commit")


def _agent_turns(reducer, agent: str):
    return (
        commit for commit in reducer.active.values()
        if commit.data["effect_class"] == "agent_turn" and commit.data["proof"]["agent"] == agent
    )


def latest_turn(reducer, agent: str) -> str | None:
    """Identity of the allocation's latest active committed turn."""
    latest = max(_agent_turns(reducer, agent), key=lambda commit: commit.offset, default=None)
    return None if latest is None else latest.data["identity"]


def check_committed_proof(reducer, row: dict[str, Any], identity: str) -> None:
    """Validate the inline proof and refuse forks or drift from a live reservation."""
    proof = _agent_turn_proof(reducer, row.get("proof"))
    expected = latest_turn(reducer, proof["agent"])
    if proof["predecessor"] != expected:
        raise reducer.inconsistent(
            f"agent turn {identity} names predecessor {proof['predecessor']!r}; the agent's latest committed turn is {expected!r}"
        )
    key = identity, row["attempt"]
    reservation = reducer.live.turns.get(key)
    if reservation is not None and (
        proof["agent"], proof["predecessor"], proof["position"]["turn_id"]
    ) != (
        reservation.data["agent"], reservation.data["predecessor"], reducer.live.bindings[key].native_turn
    ):
        raise reducer.inconsistent("agent receipt differs from the reserved native binding")
    if "checkpoint" in proof:
        _check_checkpoint(reducer, proof, reservation)
    if "request_key" in proof:
        _check_text_proof(reducer, row, proof)
    if expected is not None and (identity in reducer.deadlines.reserved or ' / visit[' in identity):
        check_predicate_predecessor(proof, reducer.active[expected].data["proof"])


def check_predicate_predecessor(proof, previous):
    from .memo_reducer import _inconsistent

    current, prior = proof["position"], previous["position"]
    if (proof["locator"] != previous["locator"] or current["turn_id"] == prior["turn_id"]
            or current["end_line"] <= prior["end_line"]):
        raise _inconsistent("predicate turn differs from its advancing native predecessor")


def _check_checkpoint(reducer, proof, reservation):
    from .memo_reducer import _digest, _object

    if (reservation is None or reservation.data.get("profile") != RestrictedProfile.PI_JSON_V1
            or proof["adapter"] != ProviderSessionMetadataMode.PI_JSON_STDOUT.value):
        raise reducer.inconsistent("checkpoint requires a restricted Pi reservation")
    checkpoint = _object(proof["checkpoint"], "proof.checkpoint")
    if (set(checkpoint) != {"size", "digest", "location"} or type(checkpoint["size"]) is not int
            or not 0 < checkpoint["size"] <= PI_CHECKPOINT_MAX_BYTES):
        raise reducer.inconsistent("Pi checkpoint has invalid fields or size")
    _digest(checkpoint["digest"], "proof.checkpoint.digest")
    _digest(checkpoint["location"], "proof.checkpoint.location")


def _check_text_proof(reducer, row, proof) -> None:
    if not supports_correlated_turn(proof["adapter"]):
        raise reducer.inconsistent("agent text proof names a native adapter without request correlation")
    key = proof["request_key"]
    try:
        if str(UUID(key)) != key:
            raise ValueError("invalid key")
        if proof["position_before"] is not None:
            NativePosition.from_record(proof["position_before"])
    except (TypeError, ValueError) as exc:
        raise reducer.inconsistent("agent text proof has a malformed key or predecessor position") from exc
    latest = reducer.active.get(proof["predecessor"])
    previous = None if latest is None else latest.data["proof"]
    _check_text_predecessor(reducer, proof, previous)
    if any(commit.data["proof"].get("request_key") == key for commit in _agent_turns(reducer, proof["agent"])):
        raise reducer.inconsistent("agent text proof repeats a request key")
    if not isinstance(row["value"], str) or canonical_sha256(row["value"]) != row["result_digest"]:
        raise reducer.inconsistent("agent text proof disagrees with the inline result digest")


def _check_text_predecessor(reducer, proof, previous) -> None:
    if previous is None:
        if proof["position_before"] is not None or proof["generation"] != proof["request_key"]:
            raise reducer.inconsistent("agent text proof lacks a fresh native generation")
    elif (proof["generation"], proof["locator"], proof["position_before"], proof["adapter"]) != (
            previous["locator"], previous["locator"], previous["position"], previous["adapter"]):
        raise reducer.inconsistent("agent text proof disagrees with its native predecessor")
    elif (proof["position"]["turn_id"] == previous["position"]["turn_id"]
          or proof["position"]["end_line"] <= previous["position"]["end_line"]):
        raise reducer.inconsistent("agent text proof does not advance its predecessor")


def check_invalidation_cut(reducer, anchor: int) -> None:
    """Refuse a cut over an `agent_turn` attempt that is pending or failed after dispatch.

    Each row is classified by the program that wrote it (`class_at`), so an attempt keeps its class across a
    `rebased` record even where the next program gives its identity another class.
    """
    pending: set[tuple[str, int]] = set()
    for entry in reducer.entries:
        row = entry.data
        if entry.offset < anchor or row["record"] not in {"started", "committed", "failed"}:
            continue
        if reducer.class_at(entry.offset, row["identity"]) != "agent_turn":
            continue
        key = (row["identity"], row["attempt"])
        if row["record"] == "started":
            pending.add(key)
        elif key in pending:
            pending.discard(key)
            if row["record"] == "failed" and row["code"] in DISPATCHED_FAILURE_CODES:
                raise reducer.inconsistent(f"invalidation range covers a dispatched agent turn attempt: {key[0]} #{key[1]}")
    if pending:
        identity, attempt = min(pending)
        raise reducer.inconsistent(f"invalidation range covers a pending agent turn attempt: {identity} #{attempt}")


def _agent_turn_proof(reducer, value: Any) -> dict[str, Any]:
    """Exact proof shape, bound to an active allocation (same pinned configuration) and an active predecessor turn."""
    from .memo_reducer import _text

    proof = _proof_shape(reducer, value)
    allocation = reducer.active.get(_text(proof["agent"], "proof.agent"))
    if allocation is None or allocation.data["effect_class"] != "agent":
        raise reducer.inconsistent("agent turn proof names no active allocation commit")
    descriptor = allocation.data["value"]
    if not isinstance(descriptor, dict) or descriptor.get("config_digest") != proof["config_digest"]:
        raise reducer.inconsistent("agent turn config_digest differs from the allocation's pinned configuration")
    predecessor = proof["predecessor"]
    if predecessor is not None:
        commit = reducer.active.get(_text(predecessor, "proof.predecessor"))
        if commit is None or commit.data["effect_class"] != "agent_turn":
            raise reducer.inconsistent("agent turn predecessor is not an active committed turn")
    return proof


def _proof_shape(reducer, value: Any) -> dict[str, Any]:
    from .memo_reducer import _object, _text

    proof = _object(value, "agent turn proof")
    if set(proof) not in (_PROOF_FIELDS, _TEXT_PROOF_FIELDS, _PROOF_FIELDS | {"checkpoint"}):
        raise reducer.inconsistent("agent turn proof fields do not match either receipt version")
    for field in ("adapter", "locator", "config_digest", *(() if "request_key" not in proof else ("generation", "request_key"))):
        _text(proof[field], f"proof.{field}")
    position = _object(proof["position"], "proof.position")
    if set(position) != {"turn_id", "end_line"} or type(position["end_line"]) is not int or position["end_line"] < 1:
        raise reducer.inconsistent("agent turn position must carry turn_id and a positive end_line")
    _text(position["turn_id"], "proof.position.turn_id")
    return proof
