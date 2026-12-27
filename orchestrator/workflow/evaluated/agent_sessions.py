"""Run-local agent allocation (ordinary `agent` effect) and the attempt receipt of a turn.

Allocation never launches a provider: it pins the provider id, the model/effort policy and a
digest of the registry template's native configuration (I7) into a runtime-owned `Agent`
descriptor `{run_id, identity, provider, policy, config_digest}` committed as an ordinary
memo value. A handle decodes only against this run's active allocation commit with the same
descriptor. Depends on: `ProviderRegistry()` (current templates), the attempt directory's
`WorkspaceFiles` (`result.json`, `receipt.json`). `write_receipt` is the one receipt writer and
enforces monotonicity; `read_receipt` refuses a malformed receipt as `memo_inconsistent`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from typing import Any, Mapping
from uuid import UUID

from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles

from .memo import MemoError, MemoSnapshot
from .values import EvaluatedValue, coerce_evaluated_value

AGENT_DESCRIPTOR = {"kind": "primitive", "name": "Agent"}
RECEIPT_SCHEMA = "agent_turn_receipt.v1"
TEXT_RECEIPT_SCHEMA = "agent_turn_receipt.v2"
MANAGED_RECEIPT_SCHEMA = "agent_turn_receipt.v3"
KEYED_RECEIPT_SCHEMAS = {TEXT_RECEIPT_SCHEMA, MANAGED_RECEIPT_SCHEMA}


@dataclass(frozen=True)
class AgentBinding:
    identity: str
    run_id: str
    provider: str
    policy: Mapping[str, str]
    config_digest: str

    def record(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "identity": self.identity, "provider": self.provider,
                "policy": dict(self.policy), "config_digest": self.config_digest}


def pinned_config_digest(template, policy: Mapping[str, str], launch_cwd) -> str:
    """Everything the conversation's native configuration depends on, pinned once at allocation."""
    session = template.session_support
    return canonical_sha256({
        "name": template.name, "command": list(template.command), "input_mode": template.input_mode.value,
        "defaults": dict(template.defaults),
        "bindings": {name: binding.target_param for name, binding in template.call_policy_bindings.items()},
        "session": None if session is None else {
            "metadata_mode": session.metadata_mode, "fresh": list(session.fresh_command),
            "resume": list(session.resume_command or [])},
        "policy": dict(policy), "launch_cwd": None if launch_cwd is None else str(launch_cwd),
    })


def effective_cwd(launch_cwd, workspace):
    """The directory a turn's CLI runs in; Claude keys its native store by it, so it is pinned at allocation."""
    return launch_cwd or workspace


def require_agent_workspace(snapshot, identity, root, directory):
    from .effect_inputs import _PreflightRefusal, _cwd_digest
    allocation = snapshot.active_commits[identity]
    pin = allocation.data['input_parts'].get('launch_cwd', _cwd_digest(root, root))
    if pin != _cwd_digest(root, directory):
        raise _PreflightRefusal('parallel_agent_workspace_mismatch',
            f'{identity}: the allocation is pinned to a different launch workspace')


def resolve_allocation_input(node: Mapping[str, Any], operands) -> tuple[dict[str, Any], dict[str, str]]:
    """Pin provider and policy once; both parts enter the ordinary input digest."""
    policy = dict(zip(node["policy"], (value.json_value() for value in operands), strict=True))
    if any(not isinstance(value, str) for value in policy.values()):
        raise MemoError("memo_inconsistent", "agent policy operands must be strings")
    resolved = {"provider": node["provider"], "policy": policy}
    return resolved, {"provider": canonical_sha256(node["provider"]), "policy": canonical_sha256(policy)}


def perform_allocation(attempt):
    """Write the descriptor as the attempt result; no provider, no session, no process."""
    from orchestrator.providers.registry import ProviderRegistry

    from .effect_execution import ExternalOutcome

    provider, policy = attempt.resolved["provider"], attempt.resolved["policy"]
    template = ProviderRegistry().get(provider)
    if template is None:
        raise MemoError("memo_inconsistent", f"agent provider {provider!r} is not registered")
    binding = AgentBinding(attempt.identity, attempt.authority.header["run_id"], provider, policy,
                           pinned_config_digest(template, policy, effective_cwd(attempt.launch_cwd, attempt.workspace)))
    attempt.attempt_files.write_atomic("result.json", canonical_json_bytes(binding.record()))
    return ExternalOutcome(result_path=attempt.result_path)


def allocation_result(attempt) -> tuple[EvaluatedValue, str]:
    raw = attempt.attempt_files.read("result.json")
    value = coerce_evaluated_value(json.loads(raw), AGENT_DESCRIPTOR, committed_result_path=attempt.result_path,
                                   context="agent allocation result")
    return value, "sha256:" + hashlib.sha256(raw).hexdigest()


def resolve_agent_reference(snapshot: MemoSnapshot, value: Any, *, run_id: str) -> AgentBinding:
    """Decode a handle only against this run's active allocation commit with the same pinned configuration."""
    if not isinstance(value, Mapping) or value.get("run_id") != run_id:
        raise MemoError("memo_inconsistent", "agent reference does not belong to this run")
    commit = snapshot.active_commits.get(value.get("identity"))
    if commit is None or commit.data["effect_class"] != "agent" or commit.data["value"] != dict(value):
        raise MemoError("memo_inconsistent", f"agent reference has no matching active allocation: {value.get('identity')!r}")
    return AgentBinding(value["identity"], run_id, value["provider"], dict(value["policy"]), value["config_digest"])


@dataclass(frozen=True)
class Receipt:
    run_id: str
    agent: str
    turn: str
    attempt: int
    predecessor: str | None
    input_digest: str
    adapter: str
    config_digest: str
    mode: str                          # "fresh" | "resume"
    locator: str | None
    pgid: int | None
    leader_start_time: int | None      # R3: /proc/<pgid>/stat field 22, recorded with pgid at `launching`
    position_before: dict | None
    position_after: dict | None
    completion: str                    # intent | launching | completed | not_dispatched | unknown | conflicted | abandoned
    result_digest: str | None
    schema: str = RECEIPT_SCHEMA
    request_key: str | None = None
    generation: str | None = None
    prepared_text: str | None = None


# Allowed `completion` moves; `completed -> completed` adds the prepared `result_digest`. A move into
# `not_dispatched` is only possible before the adapter saw an advance, so it never licenses a retry over one; the
# caller holds that proof obligation (for `unknown`: resume proved a quiescent group and an unchanged, closed head).
_TRANSITIONS = {
    "intent": {"launching", "not_dispatched", "unknown"},
    "launching": {"unknown", "completed", "not_dispatched", "conflicted"},
    "unknown": {"completed", "abandoned", "not_dispatched"},
    "completed": {"completed", "abandoned"},
    "conflicted": {"abandoned"},
    "not_dispatched": set(),
    "abandoned": set(),
}
_BINDING_FIELDS = ("run_id", "agent", "turn", "attempt", "input_digest", "predecessor", "schema",
                   "request_key", "generation")
_TEXT_FIELDS = ("request_key", "generation", "prepared_text")
_TEXT_NATIVE_FIELDS = ("adapter", "config_digest", "mode", "position_before")
_TEXT, _OPTIONAL_TEXT, _OPTIONAL_INT = (str,), (str, type(None)), (int, type(None))
_FIELD_TYPES = {"run_id": _TEXT, "agent": _TEXT, "turn": _TEXT, "attempt": (int,), "predecessor": _OPTIONAL_TEXT,
                "input_digest": _TEXT, "adapter": _TEXT, "config_digest": _TEXT, "mode": _TEXT, "locator": _OPTIONAL_TEXT,
                "pgid": _OPTIONAL_INT, "leader_start_time": _OPTIONAL_INT, "completion": _TEXT, "result_digest": _OPTIONAL_TEXT,
                "schema": _TEXT, **dict.fromkeys(_TEXT_FIELDS, _OPTIONAL_TEXT)}
_ENUMS = {"mode": {"fresh", "resume"}, "completion": set(_TRANSITIONS), "schema": {RECEIPT_SCHEMA, *KEYED_RECEIPT_SCHEMAS}}


def _check_receipt(receipt: Receipt) -> None:
    """Field types and enums of one receipt; a malformed receipt is unreadable evidence (`memo_inconsistent`)."""
    from orchestrator.providers.native_store import NativePosition

    wrong = [name for name, kinds in _FIELD_TYPES.items() if type(getattr(receipt, name)) not in kinds]
    wrong += [name for name, allowed in _ENUMS.items() if getattr(receipt, name) not in allowed]
    if wrong or receipt.attempt < 1:
        raise MemoError("memo_inconsistent", f"agent turn receipt is malformed: {wrong or 'attempt'}")
    try:
        for position in (receipt.position_before, receipt.position_after):
            if position is not None:
                NativePosition.from_record(position)
    except ValueError as exc:
            raise MemoError("memo_inconsistent", "agent turn receipt is malformed: a recorded position") from exc
    if receipt.schema in KEYED_RECEIPT_SCHEMAS:
        _check_keyed_receipt(receipt)
    elif receipt.completion == "conflicted" or any(getattr(receipt, field) is not None for field in _TEXT_FIELDS):
        raise MemoError("memo_inconsistent", "version 1 agent receipt carries text evidence")


def _check_keyed_receipt(receipt: Receipt) -> None:
    try:
        if str(UUID(receipt.request_key or "")) != receipt.request_key:
            raise ValueError("invalid request key")
        # The first request anchors the bootstrap until the server assigns its native thread ID.
        expected_generation = receipt.locator if receipt.mode == "resume" else receipt.request_key
        if receipt.generation != expected_generation or not receipt.generation:
            raise ValueError("generation and session differ")
        has_predecessor = receipt.mode == "resume"
        if has_predecessor != (receipt.predecessor is not None) or has_predecessor != (receipt.position_before is not None):
            raise ValueError("invalid predecessor boundary")
        if receipt.completion == "completed" and (receipt.position_after is None or receipt.locator is None):
            raise ValueError("no closed native position")
        _check_prepared_result(receipt)
    except (ValueError, UnicodeError) as exc:
        raise MemoError("memo_inconsistent", f"keyed agent receipt is malformed: {exc}") from exc


def _check_prepared_result(receipt):
    if receipt.schema == MANAGED_RECEIPT_SCHEMA:
        if receipt.prepared_text is not None:
            raise ValueError("checked terminal receipt carries plain text")
    else:
        expected_digest = None if receipt.prepared_text is None else canonical_sha256(receipt.prepared_text)
        if receipt.result_digest != expected_digest:
            raise ValueError("prepared text digest differs")
    if receipt.result_digest is not None and receipt.completion not in {"completed", "abandoned"}:
        raise ValueError("prepared result lacks native completion")


def write_receipt(files: WorkspaceFiles, receipt: Receipt) -> None:
    """The one receipt writer: creation, or a monotone update of the stored receipt.

    Binding fields never change, `completion` moves only along `_TRANSITIONS`, and once `completed` the native facts
    (locator, positions, launch facts) are frozen: only the first `result_digest` may be added.
    """
    _check_receipt(receipt)
    current = read_receipt(files)
    if current is not None:
        fields = _BINDING_FIELDS
        if current.schema in KEYED_RECEIPT_SCHEMAS:
            fields += _TEXT_NATIVE_FIELDS + (("locator",) if current.locator is not None else ())
        changed = [name for name in fields if getattr(current, name) != getattr(receipt, name)]
        if current.completion == "completed" and receipt != replace(
                current, completion=receipt.completion, result_digest=current.result_digest or receipt.result_digest,
                prepared_text=current.prepared_text if current.prepared_text is not None else receipt.prepared_text):
            changed.append("completed native facts")
        binds_locator = (current.schema in KEYED_RECEIPT_SCHEMAS and current.completion == receipt.completion == "launching"
                         and current.locator is None and receipt.locator is not None
                         and receipt == replace(current, locator=receipt.locator))
        if changed or (receipt.completion not in _TRANSITIONS[current.completion] and not binds_locator):
            raise MemoError("memo_inconsistent", f"receipt update is not monotone: binding {changed}, "
                            f"completion {current.completion} -> {receipt.completion}")
    record = asdict(receipt)
    if receipt.schema == RECEIPT_SCHEMA:
        for field in _TEXT_FIELDS:
            record.pop(field)
    files.write_atomic("receipt.json", canonical_json_bytes(record))


def merged_receipt(files: WorkspaceFiles, **changes) -> Receipt:
    """The stored receipt with `changes` applied: a field already set keeps its value unless `changes` gives one.

    Callers write the result through `write_receipt`, which refuses a non-monotone update.
    """
    current = read_receipt(files)
    if current is None:
        raise MemoError("memo_inconsistent", "receipt update without a stored receipt")
    return replace(current, **{name: value for name, value in changes.items() if value is not None or getattr(current, name) is None})


def read_receipt(files: WorkspaceFiles) -> Receipt | None:
    try:
        raw = files.read("receipt.json")
    except FileNotFoundError:
        return None
    try:
        receipt = Receipt(**json.loads(raw))
    except (ValueError, TypeError) as exc:
        raise MemoError("memo_inconsistent", f"agent turn receipt is unreadable: {exc}") from exc
    _check_receipt(receipt)
    return receipt
