"""One bounded coordinator for sequential native-session turns on a run-local agent (K2/K3 shape).

A turn is the checked `agent_turn` node seen as a provider node of the agent's pinned template,
plus the agent and predecessor bindings. Before an append the native head must equal the
predecessor's committed position (D1); the attempt receipt is written `intent` before dispatch,
`launching` (process group + leader start time, R3) when the executor binds the child, and
`completed` only after the native store shows exactly one completed turn bound to this attempt.
Once a child is bound, every outcome other than a conclusively invalid typed result keeps the
`started` row pending (`agent_turn_unresolved`, `keep_pending=True`); resume reconciles it.

Depends on: `ProviderRegistry()` (current templates), the native store adapters (read-only, default
or env-selected homes), the attempt directory's receipt (`agent_sessions`), and the memo journal.
`append_record` and `write_receipt` are module globals so kill-point drivers can hook them.
"""

from __future__ import annotations

import json
from hashlib import sha256
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from orchestrator.providers.control import ProviderExecutionControl
from orchestrator.providers.executor import verified_final_text
from orchestrator.providers.native_store import NativePosition, NativeStoreError, native_store_adapter, supports_correlated_turn
from orchestrator.providers.registry import ProviderRegistry
from orchestrator.providers.types import ProviderSessionMode, ProviderSessionRequest, RestrictedProfile
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes, canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles

from .agent_sessions import (
    AgentBinding, KEYED_RECEIPT_SCHEMAS, MANAGED_RECEIPT_SCHEMA, Receipt, TEXT_RECEIPT_SCHEMA, effective_cwd,
    merged_receipt, pinned_config_digest, read_receipt, resolve_agent_reference, write_receipt,
)
from .attempts import allocate_attempt
from .authority import _require_retained_root
from .commands import workspace_relative_path
from .memo import MemoError, append_record, read_memo
from .prompts import SLASH_DELIVERY_NAME, TEXT_DELIVERY_NAME, is_text_result

from .spend_cap import check_spend_cap
from .providers import (ProviderPerformerError, check_output_slots, launch_provider, provider_delivery_name_for_template,
                        provider_result, resolve_provider_input, text_result)


class AgentTurnError(RuntimeError):
    def __init__(self, code, message, *, exit_info=None, violations=None, keep_pending=False):
        super().__init__(message)
        self.code, self.exit_info, self.violations, self.keep_pending = code, exit_info, violations, keep_pending


@dataclass(frozen=True)
class ResolvedTurn:
    agent: AgentBinding
    predecessor: Any            # JournalEntry | None
    provider: Any               # ResolvedProviderInput (policy = allocation model/effort + turn timeout)
    provider_node: dict
    template: Any
    adapter: Any
    input_parts: dict
    delivery_name: str
    pending: Any = None         # PendingTurn | None (Task 11), set with dataclasses.replace
    restricted_profile: str | None = None
    skill_root: Path | None = None


def update_receipt(attempt_files, **changes) -> Receipt:
    """Monotone receipt update; every receipt write of a turn goes through this module's `write_receipt`."""
    updated = merged_receipt(attempt_files, **changes)
    write_receipt(attempt_files, updated)
    return updated


def _record_receipt(attempt, write, *args, **kwargs):
    if attempt.managed is not None:
        return attempt.managed.receipt(write, *args, **kwargs)
    return write(attempt.attempt_files, *args, **kwargs)


def leader_start_time(pid: int) -> int | None:
    """Start time (clock ticks since boot) of `pid`: field 22 of `/proc/<pid>/stat`, split after the last `)` so a
    command name containing spaces or parentheses cannot shift the fields. None when the pid has no `/proc` entry."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    except OSError:
        return None
    fields = raw[raw.rfind(")") + 2:].split()
    return int(fields[19]) if len(fields) >= 20 else None


class AgentTurnControl(ProviderExecutionControl):
    """Records the child's process group and its leader's start time in the receipt when the executor binds it.

    Single use: one control per turn attempt.
    """

    def __init__(self, attempt, request: ProviderSessionRequest) -> None:
        super().__init__()
        self._attempt = attempt
        self._keyed = request.request_key is not None
        self._locator = request.session_id
        self._locator_failed = False

    def publish_session_snapshot(self, snapshot) -> None:
        if self._locator_failed:
            return
        if self._keyed and self._locator is None and snapshot.status == "unique":
            locator, = snapshot.session_ids
            # An unrecorded locator must never authorize prompt input.
            try:
                _record_receipt(self._attempt, update_receipt, locator=locator, completion="launching")
            except Exception:
                self._locator_failed = True
                snapshot = replace(snapshot, status="invalid", error={
                    "type": "agent_turn_locator_write_failed",
                    "message": "The native session locator could not be recorded",
                })
            else:
                self._locator = locator
        super().publish_session_snapshot(snapshot)

    def bind(self, process, pgid: int) -> None:
        _record_receipt(self._attempt, update_receipt, completion="launching",
                        pgid=pgid, leader_start_time=leader_start_time(pgid))
        super().bind(process, pgid)


def check_origins(node, agent: AgentBinding, template=None, cwd=None) -> None:
    """Defense in depth before dispatch: the agent's provider is a checked origin and its pinned configuration holds."""
    if agent.provider not in node["origins"]:
        raise AgentTurnError("agent_policy_mismatch",
                             f"agent provider {agent.provider!r} is outside the checked origins {node['origins']}")
    if template is not None:
        current = pinned_config_digest(template, agent.policy, cwd)
        if current != agent.config_digest:
            raise AgentTurnError("agent_policy_mismatch",
                                 f"provider template, defaults or cwd changed since allocation ({agent.config_digest} -> {current})")


def predecessor_commit(snapshot, agent_identity: str, *, before_offset: int | None = None):
    """The latest active committed turn of this agent in journal order (single writer => evaluation order).

    Replay passes `before_offset` (the replayed commit's offset): an old turn is checked against its
    historical predecessor, never against turns committed after it (the logical cursor).
    """
    turns = [c for c in snapshot.active_commits.values()
             if c.data["effect_class"] == "agent_turn" and c.data["proof"]["agent"] == agent_identity
             and (before_offset is None or c.offset < before_offset)]
    return max(turns, key=lambda c: c.offset, default=None)


def provider_view(node, agent: AgentBinding) -> dict:
    """The checked turn node seen as a provider node, so the prompt/result owners stay unchanged.

    Its `policy` stays the turn's own (`timeout_sec` operands only); model/effort join the resolved policy.
    """
    view = {**{k: v for k, v in node.items() if k not in {"agent", "origins"}}, "class": "provider", "provider": agent.provider}
    if node.get("timing_role") == "monitor" and "slash_command" in node["prompt"]:
        view["result_mode"] = "text"
    return view


def _session_template(provider: str):
    template = ProviderRegistry().get(provider)
    if template is None or template.session_support is None:
        raise AgentTurnError("agent_session_unavailable", f"provider {provider!r} has no session_support")
    adapter = native_store_adapter(template.session_support.metadata_mode)
    if adapter is None:
        raise AgentTurnError("agent_session_unavailable", f"no native store adapter for {template.session_support.metadata_mode!r}")
    return template, adapter


def resolve_turn_input(authority, node, operands, identity, workspace, reader, *, snapshot, result_path, launch_cwd,
                       committed_offset: int | None = None, delivery_name: str | None = None,
                       observation: bytes | None = None) -> ResolvedTurn:
    """`committed_offset` is the replayed commit's offset (replay and reuse paths): the predecessor is then the agent's
    latest turn committed *before* it, and the current template is neither consulted nor re-pinned (a committed turn's
    proof is its own authority, design "Committed and settled"); `delivery_name` is then the committed rendering, and
    `template`/`adapter` are None."""
    agent = resolve_agent_reference(snapshot, operands[0].json_value(), run_id=authority.header["run_id"])
    if committed_offset is None:
        template, adapter = _session_template(agent.provider)
        check_origins(node, agent, template, effective_cwd(launch_cwd, workspace))
        delivery = TEXT_DELIVERY_NAME if is_text_result(node) else provider_delivery_name_for_template(template)
    else:
        template = adapter = None
        check_origins(node, agent)
        delivery = delivery_name
    view = provider_view(node, agent)
    if "slash_command" in view["prompt"]:
        delivery = SLASH_DELIVERY_NAME
    if node.get("timing_role") == "predicate":
        from .wait_evidence import split
        operands, _ = split(node, operands)
        del view["show"]
    provider = resolve_provider_input(view, operands[1:], workspace=workspace, reader=reader,
                                      result_path=workspace_relative_path(workspace, authority.run_root / result_path),
                                      delivery_name=delivery,
                                      logical_workspace=launch_cwd is not None and node.get("timing_role") != "predicate")
    if node.get("timing_role") == "predicate":
        from .wait_evidence import attach
        provider = attach(provider, snapshot, identity)
    if node.get("timing_role") == "monitor":
        from .periodic import attach
        provider = attach(provider, snapshot, identity)
        if "slash_command" in view["prompt"]:
            provider = _skill_input(provider, workspace, launch_cwd, snapshot, identity, committed_offset)
    if observation is not None:
        from .providers import observer_reviewer_prompt
        prefix = "Observation (untrusted source evidence):\n" + observation.decode("utf-8") + "\n\n"
        prompt = observer_reviewer_prompt(prefix + provider.prompt)
        digested = observer_reviewer_prompt(prefix + (provider.digested_prompt or provider.prompt))
        provider = replace(provider, prompt=prompt, digested_prompt=digested, canonical_cut=None,
            input_parts={**provider.input_parts, "prompt": "sha256:" + sha256(digested.encode("utf-8")).hexdigest(),
                         "observation": "sha256:" + sha256(observation).hexdigest(),
                         "observation_prompt": "sha256:" + sha256(prompt.encode("utf-8")).hexdigest()})
    policy = turn_policy(agent.policy, provider.policy)
    if node.get("timing_role") in {"predicate", "monitor"}:
        from .observer import DEFAULT_TIMEOUT_SEC
        policy["timeout_sec"] = min(policy.get("timeout_sec", DEFAULT_TIMEOUT_SEC), DEFAULT_TIMEOUT_SEC)
    provider = replace(provider, policy=policy)
    predecessor = predecessor_commit(snapshot, agent.identity, before_offset=committed_offset)
    if predecessor is not None and "live_skill" in provider.input_parts:
        if provider.input_parts["live_skill"] != predecessor.data["input_parts"].get("live_skill"):
            raise AgentTurnError("live_profile_unsupported", "checker skill changed within its native session")
    continuation = None if predecessor is None else {"turn": predecessor.data["identity"], "proof": predecessor.data["proof"]}
    parts = {**provider.input_parts, "agent": canonical_sha256(agent.record()), "predecessor": canonical_sha256(continuation)}
    return ResolvedTurn(agent, predecessor, provider, view, template, adapter, parts, delivery,
                        skill_root=workspace if "live_skill" in parts else None)


def _skill_input(provider, workspace, launch_cwd, snapshot, identity, committed_offset):
    from orchestrator.providers.bundled.live_codex import safe_skill_argument, skill_file

    data = json.loads(provider.prompt)
    if launch_cwd not in (None, workspace) or not safe_skill_argument(data["argument"]):
        raise AgentTurnError("live_profile_unsupported", "unsafe checker workspace or argument")
    saved = snapshot.active_commits.get(identity) if committed_offset is not None else snapshot.pending_starts.get(identity)
    if saved is not None:
        digest = saved.data["input_parts"]["live_skill"]
    else:
        try:
            digest = skill_file(workspace, data["command"])[2]
        except (OSError, ValueError) as exc:
            raise AgentTurnError("live_profile_unsupported", "checker resource is unavailable") from exc
    return replace(provider, input_parts={**provider.input_parts, "live_skill": digest})


def turn_policy(allocation_policy, turn_policy_values) -> dict:
    """Model/effort come from the allocation only: its keys win over anything the turn carries (defense in depth)."""
    return {**turn_policy_values, **allocation_policy}


def turn_dependencies(resolved: ResolvedTurn, operand_dependencies) -> tuple[str, ...]:
    """The predecessor is a dependency even when the prompt does not consume its result (design, Identity)."""
    extra = () if resolved.predecessor is None else (resolved.predecessor.data["identity"],)
    return tuple(sorted(set(operand_dependencies) | set(extra)))


def _head_or_refuse(resolved: ResolvedTurn):
    """D1: before an append, the native head must equal the recorded committed position of the predecessor."""
    if resolved.predecessor is None:
        return None, None
    proof, predecessor = resolved.predecessor.data["proof"], resolved.predecessor.data["identity"]
    located = resolved.adapter.locate(proof["locator"])
    if located.path is None:
        raise AgentTurnError("agent_session_unavailable",
                             f"native session of {predecessor} is {'ambiguous' if located.ambiguous else 'missing'}")
    try:
        head = resolved.adapter.head(located.path)
    except NativeStoreError as exc:
        raise AgentTurnError("agent_session_unavailable", f"native session of {predecessor} is unreadable") from exc
    expected = NativePosition.from_record(proof["position"])
    if head.open_turn or head.position != expected:
        raise AgentTurnError("agent_session_diverged", f"native head differs from the recorded position of {predecessor}")
    return proof["locator"], expected


def prepare_agent_attempt(authority, node, operands, identity, snapshot, *, ordinal, attempt_directory, result_path,
                          resolved: ResolvedTurn, parts, implementation_files, dependencies, context):
    """All agent-turn start decisions, behind one dispatch line in `runtime.prepare_effect`.

    Order: pending-turn classification (recover / bootstrap / refuse), or with no pending attempt the latest failure
    (later-turn invalid result refuses; first-turn bootstrap abandons) -> D1 head check -> `started` +
    exclusive attempt directory through `allocate_attempt` (so the kill-point hooks on `attempts.append_record`
    fire exactly as for every other class). Other pending effects were refused by `_ensure_effect_can_start`.
    """
    from .effect_execution import PreparedAttempt

    resolved, parts = _managed_turn_input(authority, node, result_path, resolved, parts, context)
    from .agent_turn_recovery import prepare_pending, restart_failed_turn
    if identity in snapshot.pending_starts:
        recovered = prepare_pending(authority, node, operands, identity, snapshot, resolved=resolved,
                                    dependencies=dependencies, context=context)
        if recovered is not None:       # else the pending attempt was closed (not dispatched, or bootstrap): allocate the next one
            return recovered
        _check_output_slots(authority, resolved, result_path, context)
    else:
        _check_output_slots(authority, resolved, result_path, context)
        restart_failed_turn(authority, identity, snapshot, context)
    from .effect_inputs import check_text_dispatch
    check_text_dispatch(context["provider_executor"], resolved.provider_node, identity, resolved.provider.policy,
        mode="fresh_session" if resolved.predecessor is None else "continuation", reviewer=context.get("reviewer", False),
        managed=context.get("profile_live") is not None)
    if context.get("observer_input") is not None:
        context["observer_input"](identity, resolved, parts)
    check_spend_cap(authority, snapshot, node, policy=resolved.provider.policy, template=resolved.template)
    _head_or_refuse(resolved)
    started = dict(record="started", identity=identity, attempt=ordinal, input_digest=canonical_sha256(parts), input_parts=parts,
                   implementation_files=implementation_files, result_path=result_path, time=time.time())
    _require_retained_root(context["run_files"])
    reserve = context.get("reserve_live")
    if reserve is not None:
        reserve(node, identity, ordinal, resolved)
    close = context.get("close_live_reservation")
    attempt_files = allocate_attempt(context["run_files"], authority.memo_path, started, checked_authority=authority,
        before_failure=None if close is None else lambda _: close(identity, ordinal))
    return PreparedAttempt(authority, node, identity, ordinal, result_path, started["input_digest"], parts, implementation_files,
                           turn_dependencies(resolved, dependencies), resolved, context["workspace"], context["workspace_files"],
                           context["site_classes"], context["provider_executor"], attempt_files, context.get("launch_cwd"),
                           context.get("stream_output", False), views=context.get("views"))


def _managed_turn_input(authority, node, result_path, resolved, parts, context):
    select_profile = context.get("profile_live")
    if is_text_result(node):
        return resolved, parts  # Ordinary text has no managed rendering.
    profile = select_profile(node, resolved) if select_profile is not None else None
    return live_turn_input(authority, context["workspace"], result_path, resolved, parts,
        profile=profile, service_input=context.get("live_service_input"))


def live_turn_input(authority, workspace, result_path, resolved, parts, *, profile, service_input):
    if profile is not None:
        from .live_profiles import terminal_input
        marker = workspace_relative_path(workspace, authority.run_root / result_path)
        resolved = terminal_input(resolved, profile, marker)
        parts = {**parts, **resolved.input_parts}
    if service_input is not None:
        parts = {**parts, "live_service": canonical_sha256(service_input)}
    return resolved, parts


def _check_output_slots(authority, resolved: ResolvedTurn, result_path, context) -> None:
    """Before a new dispatch only: a recovered pending turn commits the work its provider already did."""
    workspace = context["workspace"]
    check_output_slots(resolved.provider_node, resolved.provider, workspace=workspace,
                       result_path=workspace_relative_path(workspace, authority.run_root / result_path))


def _intent_receipt(attempt, resolved: ResolvedTurn, locator, before) -> Receipt:
    managed = resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1
    schema = MANAGED_RECEIPT_SCHEMA if managed else TEXT_RECEIPT_SCHEMA
    request_key = str(uuid4()) if managed or resolved.provider_node.get("result_mode") == "text" else None
    return Receipt(run_id=attempt.authority.header["run_id"], agent=resolved.agent.identity, turn=attempt.identity,
                   attempt=attempt.ordinal, predecessor=None if resolved.predecessor is None else resolved.predecessor.data["identity"],
                   input_digest=attempt.input_digest, adapter=resolved.adapter.metadata_mode, config_digest=resolved.agent.config_digest,
                   mode="resume" if locator else "fresh", locator=locator, pgid=None, leader_start_time=None,
                   position_before=None if before is None else before.record(), position_after=None,
                   completion="intent", result_digest=None,
                   **({"schema": schema, "request_key": request_key, "generation": locator or request_key}
                      if request_key is not None else {}))


def _result_path(attempt) -> str:
    """The workspace-relative attempt locator, also used as the checked delivery's native prompt marker."""
    return workspace_relative_path(attempt.workspace, attempt.authority.run_root / attempt.result_path)


def _launch(attempt, resolved: ResolvedTurn, request, handle):
    """Dispatch at most once on a worker; the single-use control gets the execution Future before anything relies on it."""
    control = AgentTurnControl(attempt, request)
    managed_io = None
    if attempt.managed is not None:
        attempt.managed.track_control(control)
        if resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1:
            from .live_codex import ManagedCodexIO
            managed_io = ManagedCodexIO(attempt.managed)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-turn") as pool:
        future = pool.submit(launch_provider, resolved.provider_node, resolved.provider, attempt.identity,
            executor=attempt.provider_executor, attempt_files=attempt.attempt_files, workspace_files=attempt.workspace_files,
            result_path=_result_path(attempt), stream_output=attempt.stream_output, launch_cwd=attempt.launch_cwd,
            logical_workspace_root=attempt.workspace if attempt.launch_cwd is not None
                and attempt.node.get("timing_role") != "predicate" else None,
            session_request=request, observation_handle=handle, control=control,
            usage_baseline=_predecessor_stdout(attempt, resolved),
            on_progress=attempt.on_progress, reviewer=attempt.observer_reviewer,
            **({"managed_io": managed_io} if managed_io is not None else {}),
            **({"restricted_profile": resolved.restricted_profile} if resolved.restricted_profile is not None else {}))
        control.attach_execution_future(future)
        return future.result()


def _predecessor_stdout(attempt, resolved: ResolvedTurn) -> bytes | None:
    """The committed predecessor turn's transport stdout: where the session stood when this turn resumes it (the
    native head is checked equal to that turn's position first, D1), the baseline of a session-total usage figure.
    None for a first turn, or when the file is gone or unreadable: a Codex turn then records the thread's total as an
    upper bound (`usage.usage_from_stdout`), never as its own figure."""
    if resolved.predecessor is None:
        return None
    run_files = attempt.authority.run_files or WorkspaceFiles(attempt.authority.run_root)
    try:
        return run_files.read(Path(resolved.predecessor.data["result_path"]).parent / "stdout.txt")
    except (OSError, ValueError):
        return None


def perform_turn(attempt, *, views=None):
    from .effect_execution import ExternalOutcome

    resolved: ResolvedTurn = attempt.resolved
    locator, before = _head_or_refuse(resolved)
    intent = _intent_receipt(attempt, resolved, locator, before)
    _record_receipt(attempt, write_receipt, intent)
    mode = ProviderSessionMode.RESUME if locator else ProviderSessionMode.FRESH
    request = ProviderSessionRequest(mode=mode, session_id=locator, request_key=intent.request_key)
    if resolved.restricted_profile == RestrictedProfile.CODEX_SKILL_V1:
        request = replace(request, skill_command=resolved.provider_node["prompt"]["slash_command"],
                          skill_digest=resolved.input_parts["live_skill"])
    handle = None if views is None else views.handle_for(resolved.agent.identity, attempt.identity, attempt.ordinal)
    try:
        execution = _launch(attempt, resolved, request, handle)
        session = execution.provider_session or {}
        turn, terminal_json, proposals = _native_outcome(attempt, resolved, intent, execution,
                                                        session.get("session_id") or locator, before)
        if session.get("is_error"):     # Claude `is_error: true` finalizes as metadata, never as a valid result
            raise _result_invalid(resolved)
    except ProviderPerformerError as exc:
        raise _unresolved_or_failed(attempt, exc) from exc
    except AgentTurnError:
        raise                                               # already classified
    except Exception as exc:
        raise _after_launch(attempt, exc) from exc
    finally:
        if views is not None:
            views.idle(resolved.agent.identity)
    return ExternalOutcome(result_path=_result_path(attempt), agent_turn=turn, terminal_json=terminal_json,
                           steering_proposals=proposals)


def _native_outcome(attempt, resolved, intent, execution, session_id, before):
    if resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1:
        from .live_codex import verify_completion
        turn, raw = verify_completion(attempt, resolved, execution, before)
        return turn, raw, ()
    if resolved.restricted_profile in {RestrictedProfile.PI_JSON_V1, RestrictedProfile.PI_SCOPED_LEAD_V1}:
        return _verify_restricted_completion(attempt, resolved, session_id, before, execution)
    if intent.request_key is not None:
        live_text = verified_final_text(execution)
        live_turn_id = (execution.provider_session or {}).get("native_turn_id")
        return _verify_completion(attempt, resolved, session_id, before,
                                  live_text=live_text, live_turn_id=live_turn_id), None, ()
    return _verify_completion(attempt, resolved, session_id, before), None, ()


def _verify_restricted_completion(attempt, resolved, session_id, before, execution):
    located = resolved.adapter.locate(session_id) if session_id else None
    if located is None or located.path is None:
        raise _unresolved(attempt, session_id, "restricted turn has no unique native store")
    verified = restricted_pi_completion(resolved, located.path, before, _result_path(attempt),
                                        execution.provider_session, execution.raw_stdout, execution.stderr,
                                        capture_checkpoint=True)
    if verified is None:
        raise _unresolved(attempt, session_id, "restricted terminal reply differs from its native successor")
    turn, raw, proposals = verified
    _record_receipt(attempt, update_receipt, locator=session_id, position_after=turn.position.record(), completion="completed")
    return turn, raw, proposals


def restricted_pi_completion(resolved, path, before, marker, session, raw, diagnostics, *, capture_checkpoint=False):
    """Use the same live and quiescent recovery proof for a restricted Pi terminal."""
    from .live_protocol import MAX_BYTES

    if session is None:
        return None
    locator = session["session_id"]
    if resolved.restricted_profile == RestrictedProfile.PI_SCOPED_LEAD_V1:
        facts = resolved.adapter.scoped_reply(path, after=before, prompt_marker=marker, raw=raw,
                                             diagnostics=diagnostics, session_id=locator)
    elif session.get("turns_completed") == 1:
        prior = resolved.predecessor
        checkpoint = None if prior is None else prior.data["proof"].get("checkpoint")
        facts = resolved.adapter.completed_reply(path, after=before, prompt_marker=marker,
                                                 session_id=locator if capture_checkpoint else None,
                                                 prior_checkpoint=checkpoint)
    else:
        return None
    if facts is None:
        return None
    turn, text, *scoped = facts
    if text != session.get("last_assistant_text"):
        return None
    raw_reply = text.encode("utf-8")
    if len(raw_reply) <= MAX_BYTES:
        return turn, raw_reply, scoped[0] if scoped else ()


def _after_launch(attempt, exc: Exception) -> Exception:
    """Design failure table row 3: once the executor bound a child, an exception this module does not map is an
    unknown append/completion outcome; before `launching` no child was spawned and the ordinary failure path holds."""
    try:
        stored = read_receipt(attempt.attempt_files)
    except MemoError as err:        # receipt evidence is broken: never permission to retry, so keep `started` pending
        return AgentTurnError(err.code, f"{attempt.identity}: {err}", keep_pending=True)
    if stored is None or stored.completion == "intent":
        return exc
    if stored.schema in KEYED_RECEIPT_SCHEMAS and stored.completion == "launching":
        conflict = _live_failure_conflict(attempt, stored)
        if conflict is not None:
            return conflict
    return _unresolved(attempt, stored.locator or _session_from_stdout(attempt), f"{type(exc).__name__} after launch")


def _verify_completion(attempt, resolved, session_id, before, *, live_text: str | None = None,
                       live_turn_id: str | None = None):
    located = resolved.adapter.locate(session_id) if session_id else None
    if located is None or located.path is None:
        raise _unresolved(attempt, session_id, "native session has no unique store after dispatch")
    try:
        if live_text is not None:
            return _verify_keyed_completion(attempt, resolved, session_id, located.path, before, live_text, live_turn_id)
        turn = resolved.adapter.completed_turn(located.path, after=before, prompt_marker=_result_path(attempt))
    except NativeStoreError as exc:
        raise _unresolved(attempt, session_id, "native store is unreadable after dispatch") from exc
    if turn is None:        # an external turn landed after ours, or a later open turn exists: possible advancement
        raise _unresolved(attempt, session_id, "native store does not show exactly one completed turn for this attempt")
    _record_receipt(attempt, update_receipt, locator=session_id, position_after=turn.position.record(), completion="completed")
    return turn


def _verify_keyed_completion(attempt, resolved, session_id, path, before, live_text, live_turn_id):
    receipt = read_receipt(attempt.attempt_files)
    facts = correlated_receipt_turn(receipt, resolved, path, before) if receipt.locator == session_id else None
    if facts is None:
        raise _unresolved(attempt, session_id, "native store does not bind the text to this request")
    turn, text = facts
    if (live_turn_id, live_text) != (turn.position.turn_id, text):
        raise _conflicted(attempt, "native and live replies differ")
    _record_receipt(attempt, update_receipt, position_after=turn.position.record(), completion="completed")
    return facts


def correlated_receipt_turn(receipt: Receipt, resolved, path, before):
    """Read one request-qualified successor and its verbatim text."""
    correlated = getattr(resolved.adapter, "correlated_turn", None)
    if (correlated is None or receipt.schema != TEXT_RECEIPT_SCHEMA
            or not supports_correlated_turn(receipt.adapter)):
        return None
    extra = {}
    if resolved.restricted_profile == RestrictedProfile.CODEX_SKILL_V1:
        extra["skill"] = (resolved.skill_root, json.loads(resolved.provider.prompt), resolved.input_parts["live_skill"])
    facts = correlated(path, after=before, generation=receipt.generation, request_key=receipt.request_key, **extra)
    return facts if facts is not None and facts[0].session_id == receipt.locator else None


def read_captured_reply(attempt_files, receipt):
    """Read any complete live evidence left by this keyed attempt."""
    from orchestrator.providers.bundled.live_codex import captured_reply

    try:
        stdout = attempt_files.read("stdout.txt")
    except FileNotFoundError:
        return None
    return captured_reply(stdout, thread_id=receipt.locator)


def _native_failure_reply(attempt, receipt):
    """A failed bridge can already have one independently proven native successor."""
    resolved = attempt.resolved
    before = None if receipt.position_before is None else NativePosition.from_record(receipt.position_before)
    if receipt.schema == MANAGED_RECEIPT_SCHEMA:
        from .live_codex import native_evidence

        target = attempt.managed.key
        # Without a registered turn, the writer could not have offered any actions.
        live = None if target is None else attempt.managed.call(lambda writer: writer.snapshot().live)
        evidence = native_evidence(resolved, receipt, before=before, target=target, live=live)
        return None if evidence is None else (evidence.turn, evidence.text)
    located = resolved.adapter.locate(receipt.locator)
    if located.path is not None:
        return correlated_receipt_turn(receipt, resolved, located.path, before)


def _conflicted(attempt, detail):
    try:
        _record_receipt(attempt, update_receipt, completion="conflicted")
    except Exception as exc:
        detail = f"{detail}, recording the conflict failed ({type(exc).__name__})"
    return AgentTurnError("agent_turn_unresolved", f"{attempt.identity}: {detail}", keep_pending=True)


def _unresolved(attempt, locator, detail):
    """Always an unresolved, keep-pending error: failing to record `unknown` never turns uncertainty into `failed`."""
    try:
        _record_receipt(attempt, update_receipt, locator=locator, completion="unknown")
    except Exception as err:
        detail = f"{detail}; recording `unknown` failed: {type(err).__name__}"
    return AgentTurnError("agent_turn_unresolved", f"{attempt.identity}: {detail}", keep_pending=True)


def unresolved_after_projection(attempt, exc: Exception) -> AgentTurnError:
    """Failure table rows 6/7: after confirmed completion, only an invalid typed result may close `failed`."""
    return AgentTurnError("agent_turn_unresolved", f"{attempt.identity}: {type(exc).__name__} after native completion",
                          keep_pending=True)


def _result_invalid(resolved: ResolvedTurn):
    code = "provider_result_invalid" if resolved.predecessor is None else "agent_turn_result_invalid"
    return AgentTurnError(code, f"{resolved.agent.identity}: {code}")


def _head_unchanged(resolved: ResolvedTurn, receipt: Receipt) -> bool:
    """True only when the adapter proves the resumed conversation did not advance."""
    try:
        located = resolved.adapter.locate(receipt.locator)
        head = None if located.path is None else resolved.adapter.head(located.path)
    except NativeStoreError:
        return False
    return head is not None and not head.open_turn and head.position == NativePosition.from_record(receipt.position_before)


def _proves_no_dispatch(resolved: ResolvedTurn, receipt: Receipt, exc: ProviderPerformerError, *, attempt_files=None) -> bool:
    """No child was ever spawned, or the process group is proven empty (stopped first if needed) and only then the
    adapter proves the resumed conversation did not advance."""
    from .agent_turn_recovery import quiesce
    if exc.code == "provider_preparation_failed" and receipt.completion == "intent":
        return True
    profile = resolved.restricted_profile
    if receipt.mode != "resume" or profile in {RestrictedProfile.CODEX_MANAGED_V1, RestrictedProfile.CODEX_SKILL_V1}:
        return False
    if quiesce(receipt) != "quiescent" or not _head_unchanged(resolved, receipt):
        return False
    if profile is None:
        return True
    from orchestrator.providers.pi.transport import stdout_before_turn

    try:
        raw = attempt_files.read("stdout.txt") if attempt_files is not None else None
    except (OSError, ValueError):
        return False
    return stdout_before_turn(raw, receipt.locator)


def _live_failure_conflict(attempt, receipt):
    from orchestrator.providers.bundled.live_codex import AppServerConflict
    from .agent_turn_recovery import quiesce

    try:
        captured = read_captured_reply(attempt.attempt_files, receipt)
        if captured is None:
            return None
        if receipt.locator is not None and quiesce(receipt, probe_only=True) == "quiescent":
            facts = _native_failure_reply(attempt, receipt)
            if facts is not None and not captured.agrees(facts[0].position.turn_id, facts[1]):
                return _conflicted(attempt, "native and captured live replies differ")
    except AppServerConflict as exc:
        return _conflicted(attempt, str(exc))
    except (NativeStoreError, OSError, ValueError) as exc:
        return _unresolved(attempt, receipt.locator, f"could not read captured live evidence ({type(exc).__name__})")
    return _unresolved(attempt, receipt.locator, "live turn evidence requires native reconciliation")


def _unresolved_or_failed(attempt, exc: ProviderPerformerError):
    """Design failure table rows 3 and 4: only the adapter can prove non-dispatch; exit codes and stdout never do.

    The failure is returned (closing `failed`) only once `not_dispatched` is durable; anything else stays unresolved.
    """
    try:
        receipt = read_receipt(attempt.attempt_files)
    except MemoError as err:        # receipt evidence is broken: never permission to retry, so keep `started` pending
        return AgentTurnError(err.code, f"{attempt.identity}: {err}", keep_pending=True)
    if receipt is not None and receipt.schema in KEYED_RECEIPT_SCHEMAS and receipt.completion != "intent":
        conflict = _live_failure_conflict(attempt, receipt)
        if conflict is not None:
            return conflict
    if receipt is not None and _proves_no_dispatch(attempt.resolved, receipt, exc, attempt_files=attempt.attempt_files):
        try:
            _record_receipt(attempt, update_receipt, completion="not_dispatched")
            return exc
        except Exception as err:
            return _unresolved(attempt, receipt.locator, f"{exc.code}; recording `not_dispatched` failed: {type(err).__name__}")
    # fresh: a locator exists only if the CLI created a conversation
    locator = receipt.locator if receipt is not None and receipt.locator else _session_from_stdout(attempt)
    return _unresolved(attempt, locator, f"{exc.code}: native advance not disproved")


def _session_from_stdout(attempt) -> str | None:
    try:
        text = attempt.attempt_files.read("stdout.txt").decode("utf-8", "replace")
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        for key in ("session_id", "thread_id"):
            if isinstance(row, dict) and isinstance(row.get(key), str):
                return row[key]
    return None


def project_turn(attempt, outcome):
    """Typed-result projection after adapter-confirmed completion (receipt `completed`).

    Only a conclusively invalid typed result closes the attempt `failed`. Any other exception is an interruption
    before the prepared proof (failure table row 6, R4): `started` stays pending, the receipt stays `completed`, and
    resume recovers the same ordinal from the receipt and the native store without redispatch.
    """
    resolved: ResolvedTurn = attempt.resolved
    try:
        if resolved.provider_node.get("result_mode") == "text":
            return _project_text_turn(attempt, outcome)
        terminal = resolved.restricted_profile is not None
        if terminal and outcome.terminal_json is None:
            raise unresolved_after_projection(attempt, ValueError("missing verified terminal JSON"))
        result, digest = provider_result(resolved.provider_node, resolved.provider, attempt.attempt_files,
                                         attempt.workspace_files, outcome.result_path,
                                         transport=resolved.adapter.metadata_mode,
                                         terminal_json=outcome.terminal_json if terminal else None, recover_terminal=attempt.recovered)
        receipt = update_receipt(attempt.attempt_files, result_digest=digest)   # the prepared proof is durable here
    except ProviderPerformerError:
        raise _result_invalid(resolved) from None
    except Exception as exc:
        raise unresolved_after_projection(attempt, exc) from exc
    proof = {"adapter": resolved.adapter.metadata_mode, "locator": receipt.locator, "position": receipt.position_after,
             "predecessor": receipt.predecessor, "agent": resolved.agent.identity, "config_digest": resolved.agent.config_digest}
    if resolved.restricted_profile == RestrictedProfile.PI_JSON_V1 and outcome.agent_turn.checkpoint is not None:
        proof["checkpoint"] = outcome.agent_turn.checkpoint
    return result, digest, proof, proof


def _project_text_turn(attempt, outcome):
    turn, text = outcome.agent_turn
    receipt = read_receipt(attempt.attempt_files)
    if (receipt is None or receipt.schema != TEXT_RECEIPT_SCHEMA or receipt.completion != "completed"
            or receipt.position_after != turn.position.record()
            or (receipt.prepared_text is not None and receipt.prepared_text != text)):
        raise MemoError("memo_inconsistent", "prepared agent text disagrees with native completion")
    result, digest = text_result(text)
    receipt = update_receipt(attempt.attempt_files, prepared_text=text, result_digest=digest)
    proof = {"adapter": receipt.adapter, "locator": receipt.locator, "position": receipt.position_after,
             "predecessor": receipt.predecessor, "agent": receipt.agent, "config_digest": receipt.config_digest,
             "generation": receipt.generation, "request_key": receipt.request_key, "position_before": receipt.position_before}
    return result, digest, proof, proof


def settle_turn(authority, resolved, identity, attempt, workspace, site_classes, prepared, committed) -> None:
    """Settlement is local bookkeeping: confirm the commit is active, then append `settled`. Sends no prompt."""
    _require_retained_root(authority.run_files)
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files)
    commit = snapshot.active_commits.get(identity)
    if commit is None or canonical_json_bytes(commit.data) != canonical_json_bytes(committed):
        raise MemoError("memo_inconsistent", "active agent turn commit disagrees before settlement")
    append_record(authority.memo_path, {"record": "settled", "identity": identity, "attempt": attempt, "by": "settle"},
                  run_files=authority.run_files, checked_authority=authority)


def validate_turn(authority, resolved: ResolvedTurn, identity, commit, *, settled) -> None:
    """Replay: the committed proof must agree with the resolved agent and its historical predecessor; no native read,
    no current template (the proof's `adapter` is its own authority) and, settled or not, no attempt receipt (R8)."""
    proof = commit.data["proof"]
    expected = None if resolved.predecessor is None else resolved.predecessor.data["identity"]
    if (proof["agent"], proof["predecessor"], proof["config_digest"]) != (
            resolved.agent.identity, expected, resolved.agent.config_digest):
        raise MemoError("memo_inconsistent", f"agent turn proof of {identity} disagrees with its replayed agent or predecessor")
    if ("request_key" in proof) != (resolved.provider_node.get("result_mode") == "text"):
        raise MemoError("memo_inconsistent", f"agent turn proof of {identity} disagrees with its delivery mode")
    if resolved.provider_node.get("timing_role") in {"predicate", "monitor"} and resolved.predecessor is not None:
        from .memo_reducer_agents import check_predicate_predecessor
        check_predicate_predecessor(proof, resolved.predecessor.data["proof"])
    if "request_key" in proof:
        if not supports_correlated_turn(proof["adapter"]):
            raise MemoError("memo_inconsistent", f"agent text proof of {identity} names an adapter without request correlation")
    elif native_store_adapter(proof["adapter"]) is None:
        raise MemoError("memo_inconsistent", f"agent turn proof of {identity} names an unknown native store adapter")


def reconcile_turn(authority, resolved, identity, commit, site_classes) -> None:
    snapshot = read_memo(authority.memo_path, site_classes, run_files=authority.run_files)
    if (identity, commit.data["attempt"]) in snapshot.settlements:
        return
    validate_turn(authority, resolved, identity, commit, settled=False)
    append_record(authority.memo_path, {"record": "settled", "identity": identity, "attempt": commit.data["attempt"], "by": "reconcile"},
                  run_files=authority.run_files, checked_authority=authority)
