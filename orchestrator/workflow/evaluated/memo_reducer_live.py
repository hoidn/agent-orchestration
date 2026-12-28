"""Pure validation of managed attempt ownership and interaction delivery."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import re
from typing import TYPE_CHECKING, Any

from orchestrator.workflow.run_ref.contracts import canonical_sha256

from .live_interaction import ActionState, Attempt, LiveMemo, RequestKey, RequestState, TurnKey
from .memo_reducer import _DYNAMIC_INDEX, _digest, _finite_time, _inconsistent, _object, _ordinal, _shape, _text
from .memo_reducer_agents import latest_turn

if TYPE_CHECKING:
    from .memo_reducer import JournalEntry, _Reducer


SCOPE_CLASS = "lead_scope"
_SERVICE = re.compile(r"(?P<scope>.+) / (?P<kind>responder|operator)\[(?P<ordinal>0|[1-9][0-9]*)\]\Z")
_KEY = {"run", "revision", "site", "activation", "attempt"}
_TERMINAL = {"acknowledged", "rejected", "expired"}
_TRANSITIONS = {
    "proposed": {"won", "offered", "rejected", "expired"},
    "won": {"offered", "rejected", "expired"},
    "offered": {"acknowledged", "rejected", "uncertain"},
    "uncertain": {"acknowledged", "rejected"},
}


def _checked(activation: str) -> str:
    if "[*]" in activation:
        raise _inconsistent("uninstantiated interaction activation")
    return _DYNAMIC_INDEX.sub("[*]", activation)


def _turn(value: Any) -> TurnKey:
    row = _object(value, "native turn")
    _shape(row, _KEY | {"session_generation", "native_turn"})
    for field in ("run", "site", "activation", "native_turn"):
        _text(row[field], field)
    _digest(row["revision"], "revision")
    _ordinal(row["attempt"])
    _ordinal(row["session_generation"])
    return TurnKey(**row)


def _attempt(turn: TurnKey) -> Attempt:
    return turn.activation, turn.attempt


def _active_turn(reducer: _Reducer, value: Any) -> TurnKey:
    turn = _turn(value)
    key = _attempt(turn)
    if reducer.live.bindings.get(key) != turn or key in reducer.live.closes:
        raise _inconsistent("interaction does not match an open native binding")
    reducer._pending_attempt(*key)
    return turn


def _allocation(reducer: _Reducer, identity: Any) -> JournalEntry:
    allocation = reducer.active.get(_text(identity, "agent allocation"))
    if allocation is None or allocation.data["effect_class"] != "agent":
        raise _inconsistent("interaction agent has no active allocation")
    return allocation


def _matches_allocation_activation(activation: str, agent: str) -> bool:
    for target_part, agent_part in zip(activation.split(" / "), agent.split(" / ")):
        if target_part != agent_part:
            return _checked(target_part) != _checked(agent_part)
    return True


def _allocation_activation(activation: str, agent: str) -> None:
    if not _matches_allocation_activation(activation, agent):
        raise _inconsistent("agent allocation activation belongs to a different dynamic item")


def _check_scope_agent(reducer: _Reducer, scope: str, site: str, allocation: JournalEntry) -> None:
    authority = getattr(reducer.site_classes, "authority", None)
    if authority is None:
        return
    descriptor = _object(allocation.data["value"], "agent allocation")
    if descriptor.get("provider") not in authority.scope_origins[site]:
        raise _inconsistent("scope allocation does not match the checked provider origins")
    possible = authority.scope_allocations.get(site, frozenset())
    active = [identity for identity, commit in reducer.active.items()
              if commit.data["effect_class"] == "agent" and _checked(identity) in possible
              and _matches_allocation_activation(scope, identity)]
    if allocation.data["identity"] not in active or (reducer.authority is None and len(active) != 1):
        raise _inconsistent("scope does not bind exactly one checked lexical allocation")


def _scope_paths(reducer: _Reducer, activation: str) -> tuple[str, ...]:
    return tuple(scope for scope in _body_ancestors(activation)
                 if reducer.site_classes.get(_checked(scope)) == SCOPE_CLASS)


def _body_ancestors(activation: str):
    parts = activation.split(" / ")
    for index in range(len(parts) - 1, 0, -1):
        if parts[index] == "body":
            yield " / ".join(parts[:index])


def _open_scope(live: LiveMemo, scope: Any) -> JournalEntry:
    opened = live.scopes.get(_text(scope, "scope activation"))
    if opened is None or scope in live.scope_closes:
        raise _inconsistent("interaction lacks an open checked scope activation")
    return opened


def _enter_scope(reducer: _Reducer, entry: JournalEntry) -> None:
    row = entry.data
    _shape(row, {"record", "scope", "agent"}, {"profile"})
    scope = _text(row["scope"], "scope activation")
    site = _checked(scope)
    if reducer.site_classes.get(site) != SCOPE_CLASS or scope in reducer.live.scopes:
        raise _inconsistent("scope activation is repeated or does not resolve to a checked site")
    for parent in _scope_paths(reducer, scope):
        _open_scope(reducer.live, parent)
    allocation = _allocation(reducer, row["agent"])
    _allocation_activation(scope, row["agent"])
    _check_scope_agent(reducer, scope, site, allocation)
    _require_lead_profile(row.get("profile"))
    _enforce_profile(reducer, row["agent"], row.get("profile"))
    reducer.live.scopes[scope] = entry


def _turn_finished(reducer: _Reducer, key: Attempt) -> bool:
    return key in reducer.live.outcomes and key not in reducer.unsettled


def _scope_owns(reservation: dict, scope: str) -> bool:
    anchor = reservation["anchor"]
    return ((anchor is not None and anchor["scope"] == scope)
            or reservation["activation"].startswith(f"{scope} / body / "))


def _close_scope(reducer: _Reducer, entry: JournalEntry) -> None:
    row = entry.data
    _shape(row, {"record", "scope"})
    scope = row["scope"]
    live = reducer.live
    _open_scope(live, scope)
    if any(child.startswith(f"{scope} / body / ") and child not in live.scope_closes for child in live.scopes):
        raise _inconsistent("scope close leaves a nested scope obligation")
    if any(_scope_owns(turn.data, scope) and not _turn_finished(reducer, key) for key, turn in live.turns.items()):
        raise _inconsistent("scope close leaves an interaction obligation")
    live.scope_closes[scope] = entry


def _reservation_key(reducer: _Reducer, row: dict) -> Attempt:
    live = reducer.live
    activation = _text(row["activation"], "turn activation")
    attempt = _ordinal(row["attempt"])
    run = _text(row["run"], "run")
    revision = _digest(row["revision"], "revision")
    site = _text(row["site"], "checked turn site")
    authority = getattr(reducer.site_classes, "authority", None)
    if (live.run or live.journal_run or run) != run or (authority is not None and revision != authority.revision):
        raise _inconsistent("turn has a different run or checked program revision")
    if site != _checked(activation) or reducer.site_class(activation) not in {"provider", "agent_turn"}:
        raise _inconsistent("turn does not match a checked activation")
    key = (activation, attempt)
    if (attempt != reducer.next_ordinal.get(activation, 1) or key in live.turns
            or activation in reducer.pending or activation in reducer.active):
        raise _inconsistent("turn reservation does not precede its next started attempt")
    return key


def _check_agent(reducer: _Reducer, row: dict, key: Attempt) -> None:
    agent = row["agent"]
    if reducer.site_class(key[0]) == "provider":
        if agent is not None or row["predecessor"] is not None:
            raise _inconsistent("provider turn cannot carry an agent or predecessor")
        return
    allocation = _allocation(reducer, agent)
    _allocation_activation(key[0], agent)
    agent_digest = canonical_sha256(allocation.data["value"])
    if any(started.data["input_parts"].get("agent") == agent_digest for started in reducer.pending.values()):
        raise _inconsistent("interaction turn overlaps a pending agent attempt")
    if row["predecessor"] != latest_turn(reducer, agent):
        raise _inconsistent("interaction turn has a stale agent predecessor")
    if any(item.data["agent"] == agent and not _turn_finished(reducer, reserved)
           for reserved, item in reducer.live.turns.items()):
        raise _inconsistent("interaction turns overlap on the same agent")


def _reserve(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "agent", "predecessor", "anchor"} | _KEY, {"profile", "service_input"})
    key = _reservation_key(reducer, row)
    from orchestrator.providers.types import RestrictedProfile

    authority = getattr(reducer.site_classes, 'authority', None)
    if getattr(authority, 'timers', None):
        from .memo_reducer_periodic import check_turn as check_monitor
        check_monitor(reducer, row)
    elif row.get("profile") == RestrictedProfile.CODEX_SKILL_V1:
        raise _inconsistent("checker profile requires a checked timer")
    if reducer.deadlines.reserved:
        from .memo_reducer_timing import check_turn
        check_turn(reducer, row)
    _check_agent(reducer, row, key)
    service = _SERVICE.fullmatch(key[0])
    _check_reservation_metadata(reducer, row, service)
    scopes = _normal_scopes(reducer, row) if service is None else _reserve_service(reducer, row, service)
    reducer.live.journal_run = row["run"]
    reducer.live.turns[key] = entry
    reducer.live.routes[key] = scopes
    return key


def _profile(value):
    from orchestrator.providers.types import RestrictedProfile

    if value not in tuple(profile.value for profile in RestrictedProfile):
        raise _inconsistent("unknown managed restricted profile")


def _enforce_profile(reducer, agent, profile):
    pinned = reducer.live.profiles.get(agent)
    if pinned is not None and profile != pinned:
        raise _inconsistent("managed allocation changed restricted profile")
    if profile is None or profile == pinned:
        return
    _profile(profile)
    _check_profile_history(reducer, agent, profile)
    reducer.live.profiles[agent] = profile


def _check_profile_history(reducer, agent, profile):
    for row in reducer.live.scopes.values():
        if row.data["agent"] == agent and row.data.get("profile") != profile:
            raise _inconsistent("managed allocation changed restricted profile")
    for row in reducer.active.values():
        data = row.data
        if data["effect_class"] == "agent_turn" and data["proof"]["agent"] == agent:
            attempt = reducer.live.turns.get((data["identity"], data["attempt"]))
            if attempt is None or attempt.data.get("profile") != profile:
                raise _inconsistent("managed allocation has a turn outside its restricted profile")


def _require_lead_profile(profile):
    from orchestrator.providers.types import RestrictedProfile

    if profile in (RestrictedProfile.CODEX_MANAGED_V1.value, RestrictedProfile.CODEX_SKILL_V1.value):
        raise _inconsistent("a Codex profile cannot own a lead scope or service")


def _check_reservation_metadata(reducer, row, service):
    from orchestrator.providers.types import RestrictedProfile

    profile = row.get("profile")
    if service is not None:
        _require_lead_profile(profile)
    if row["agent"] is None:
        if profile not in (None, RestrictedProfile.CODEX_MANAGED_V1.value):
            raise _inconsistent("restricted profile requires a checked allocation")
    else:
        _enforce_profile(reducer, row["agent"], profile)
    if service is None:
        if "service_input" in row:
            raise _inconsistent("ordinary turn carries service inputs")
        return
    kind = service.group("kind")
    authority = getattr(reducer.site_classes, "authority", None)
    require_generation = kind == "operator" and getattr(authority, "operator_generation", False)
    if require_generation and "service_input" not in row:
        raise _inconsistent("operator reservation lacks checked service input")
    if "service_input" in row:
        _check_service_input(row, kind, reducer, require_generation)


def _check_service_input(row, kind, reducer, require_generation):
    from .live_protocol import STRING, bounded_json, text

    service = _object(row["service_input"], "service inputs")
    _shape(service, {"version", "payload", "prompt", "result", "contract", "timeout_sec"})
    if (type(service["version"]) is not int or service["version"] != 1
            or type(service["timeout_sec"]) is not int or not 1 <= service["timeout_sec"] <= 300
            or not text(service["prompt"], 140_000) or bounded_json(service["payload"]) is None):
        raise _inconsistent("invalid checked service input")
    if kind == "responder":
        _check_responder_input(row, service, reducer)
    else:
        _check_operator_input(service, row["predecessor"], STRING, require_generation)


def _check_responder_input(row, service, reducer):
    from orchestrator.providers.types import RestrictedProfile
    from .live_protocol import REPLY_CONTRACT, REPLY_RESULT, responder_prompt

    anchor = _object(row["anchor"], "responder anchor")
    request_id = _text(anchor.get("request_id"), "request ID")
    request = _request(reducer.live, (_turn(anchor.get("turn")), request_id)).opened.data
    expected = {key: request[key] for key in ("questions", "evidence")}
    if row.get("profile") == RestrictedProfile.PI_SCOPED_LEAD_V1:
        payload = _object(service["payload"], "responder payload")
        targets = _object(payload.get("steering_targets"), "frozen steering targets")
        _check_steering_targets(reducer, anchor["scope"], targets)
        expected["steering_targets"] = targets
    if (service["result"] != REPLY_RESULT or service["contract"] != REPLY_CONTRACT
            or service["payload"] != expected or service["prompt"] != responder_prompt(expected)):
        raise _inconsistent("responder inputs differ from the frozen request")


def _check_steering_targets(reducer, scope, targets):
    from .live_protocol import scope_selection_key

    authority = getattr(reducer.site_classes, "authority", None)
    expected = {scope_selection_key(scope, turn): turn.activation
                for key, turn in reducer.live.bindings.items() if key not in reducer.live.closes
                and authority is not None and turn.site in authority.exposed
                and _scope_paths(reducer, turn.activation)[:1] == (scope,)}
    if any(expected.get(key) != _text(value, "steering activation") for key, value in targets.items()):
        raise _inconsistent("frozen steering target lacks a checked exposure to the responder")


def _check_operator_input(service, predecessor, result, require_generation):
    from .live_protocol import text

    payload = _object(service["payload"], "operator service payload")
    fields = {"prompt", "nonce", "expected_predecessor"}
    if require_generation:
        fields.add("writer_generation")
        generation = payload.get("writer_generation")
        if not isinstance(generation, str) or not re.fullmatch("[0-9a-f]{64}", generation):
            raise _inconsistent("invalid operator writer generation")
    _shape(payload, fields)
    contract = {"kind": "output_bundle", "payload": {
        "fields": [{"json_pointer": "", "name": "__result__", "type": "string"}]}}
    if (not text(payload["nonce"], 128) or not text(payload["prompt"])
            or payload["prompt"] != service["prompt"] or service["result"] != result or service["contract"] != contract
            or payload["expected_predecessor"] != predecessor):
        raise _inconsistent("operator inputs differ from the checked conversation")


def _normal_scopes(reducer: _Reducer, row: dict) -> tuple[str, ...]:
    if row["anchor"] is not None:
        raise _inconsistent("ordinary interaction turn cannot carry a service anchor")
    return _distinct_scopes(reducer.live, _scope_paths(reducer, row["activation"]), row["agent"])


def _distinct_scopes(live: LiveMemo, scopes: tuple[str, ...], owner: str | None) -> tuple[str, ...]:
    route = []
    seen = {owner}
    for scope in scopes:
        agent = _open_scope(live, scope).data["agent"]
        if agent not in seen:
            route.append(scope)
            seen.add(agent)
    return tuple(route)


def _reserve_service(reducer: _Reducer, row: dict, service: re.Match[str]) -> tuple[str, ...]:
    live = reducer.live
    scope, kind, ordinal = service.group("scope", "kind", "ordinal")
    anchor = _object(row["anchor"], "service anchor")
    _shape(anchor, {"scope", "turn", "request_id", "generation"} if kind == "responder" else {"scope"})
    if anchor["scope"] != scope or _open_scope(live, scope).data["agent"] != row["agent"]:
        raise _inconsistent("service anchor disagrees with its checked scope or allocation")
    order = scope, kind
    if ordinal != str(live.ordinals.get(order, 0)):
        raise _inconsistent("service ordinal is not the next in its scope")
    if kind == "responder":
        route = _check_responder(reducer, row, scope)
    else:
        _check_operator(reducer, row)
        route = _distinct_scopes(live, _scope_paths(reducer, scope), row["agent"])
    live.ordinals[order] = int(ordinal) + 1
    return route


def _check_responder(reducer: _Reducer, row: dict, scope: str) -> tuple[str, ...]:
    anchor = row["anchor"]
    live = reducer.live
    request_key = _request_key(reducer, anchor)
    request = _request(live, request_key)
    _generation(request, anchor["generation"])
    _request_open(request)
    if request.responder != scope:
        raise _inconsistent("responder service disagrees with the current route")
    service = (*request_key, request.generation)
    if service in live.services or any(other.opened.offset < request.opened.offset
            and _waiting_on(live, other, row["agent"]) for other in live.requests.values()):
        raise _inconsistent("responder service repeats or bypasses the journal request order")
    live.services[service] = (row["activation"], row["attempt"])
    return tuple(request.opened.data["route"][request.generation + 1:])


def _waiting_on(live: LiveMemo, request: RequestState, agent: str) -> bool:
    scope = request.responder
    return (scope is not None and live.scopes[scope].data["agent"] == agent
            and request.winner is None and not request.cancelled)


def _check_operator(reducer: _Reducer, row: dict) -> None:
    live = reducer.live
    if not any(commit.data["effect_class"] == "agent_turn" and commit.data["proof"]["agent"] == row["agent"]
               and (identity, commit.data["attempt"]) in reducer.settlements and not _SERVICE.fullmatch(identity)
               for identity, commit in reducer.active.items()):
        raise _inconsistent("operator service requires the lead's committed program turn")
    if any(_waiting_on(live, request, row["agent"]) for request in live.requests.values()):
        raise _inconsistent("operator service bypasses an open question")


def _bind(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn"})
    turn = _turn(row["turn"])
    key = _attempt(turn)
    reducer._pending_attempt(*key)
    reservation = reducer.live.turns.get(key)
    if reservation is None or key in reducer.live.bindings or key in reducer.live.closes:
        raise _inconsistent("native binding lacks a unique live turn reservation")
    if any(row["turn"][field] != reservation.data[field] for field in _KEY):
        raise _inconsistent("native binding differs from its checked attempt reservation")
    reducer.live.bindings[key] = turn
    return key


def _request_key(reducer: _Reducer, row: dict) -> RequestKey:
    return _active_turn(reducer, row["turn"]), _text(row["request_id"], "request ID")


def _request(live: LiveMemo, key: RequestKey) -> RequestState:
    request = live.requests.get(key)
    if request is None:
        raise _inconsistent("interaction has no matching open request")
    return request


def _request_open(request: RequestState) -> None:
    if request.winner is not None or request.cancelled:
        raise _inconsistent("request already has a winner or cancellation")


def _generation(request: RequestState, generation: Any) -> None:
    if type(generation) is not int or generation != request.generation:
        raise _inconsistent("interaction route generation is stale or invalid")


def _open_request(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn", "request_id", "questions", "evidence", "route", "deadline"}, {"version"})
    live = reducer.live
    key = _request_key(reducer, row)
    attempt = _attempt(key[0])
    if key in live.requests or not isinstance(row["questions"], list) or not row["questions"]:
        raise _inconsistent("request repeats its ID or lacks ordered questions")
    if "version" in row:
        _check_question_payload(row)
    _finite_time(row["deadline"])
    if row["deadline"] <= 0 or row["route"] != list(live.routes[attempt]):
        raise _inconsistent("request deadline or frozen route differs from the checked activation")
    live.requests[key] = RequestState(entry)
    return attempt


def _check_question_payload(row):
    from .live_protocol import bounded_json, frozen_questions, text

    if (type(row["version"]) is not int or row["version"] != 1 or not text(row["request_id"], 128)
            or not frozen_questions(row["questions"]) or type(row["evidence"]) is not dict
            or bounded_json([row["questions"], row["evidence"]]) is None):
        raise _inconsistent("request does not have a bounded checked question payload")


def _handoff(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn", "request_id", "generation", "reason"})
    key = _request_key(reducer, row)
    request = _request(reducer.live, key)
    _request_open(request)
    _generation(request, row["generation"])
    if request.responder is None or row["reason"] not in ("pass", "invalid", "busy", "timeout", "unavailable", "cycle"):
        raise _inconsistent("handoff is outside the frozen route or lacks a valid reason")
    if row["reason"] in ("pass", "invalid"):
        verdict = _settled_responder_value(reducer, key, request)
        if request.opened.data.get("version") == 1:
            _check_responder_handoff(request, row["reason"], verdict)
    reducer.live.requests[key] = replace(request, generation=request.generation + 1)
    return _attempt(key[0])


def _settled_responder_value(reducer: _Reducer, key: RequestKey, request: RequestState):
    service = reducer.live.services.get((*key, request.generation))
    outcome = reducer.live.outcomes.get(service)
    if service not in reducer.settlements or outcome is None or outcome.data["record"] != "committed":
        raise _inconsistent("decision requires its current settled responder service turn")
    return outcome.data["value"]


def _check_responder_handoff(request: RequestState, reason: str, value) -> None:
    from orchestrator.providers.types import Answer, Pass
    from .live_protocol import checked_reply, read_reply, reply_payload

    try:
        reply = read_reply(value)
    except ValueError:
        raise _inconsistent("handoff lacks a checked settled responder value") from None
    matches = isinstance(reply, Pass) if reason == "pass" else (
        isinstance(reply, Answer) and not checked_reply(request.opened.data["questions"], reply_payload(reply)))
    if not matches:
        raise _inconsistent("handoff reason differs from its settled responder value")


def _cancel_request(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn", "request_id", "reason"})
    _text(row["reason"], "cancellation reason")
    key = _request_key(reducer, row)
    live = reducer.live
    request = _request(live, key)
    winner = live.actions.get(request.winner)
    if request.cancelled or (winner is not None and winner.disposition not in {"rejected", "expired"}):
        raise _inconsistent("request cancellation would abandon the winning delivery")
    live.requests[key] = replace(request, cancelled=True)
    return _attempt(key[0])


def _check_reply(reducer: _Reducer, row: dict) -> RequestKey:
    key = _request_key(reducer, row)
    live = reducer.live
    request = _request(live, key)
    _request_open(request)
    _generation(request, row["generation"])
    _object(row["payload"], "reply payload")
    if request.opened.data.get("version") == 1:
        from .live_protocol import checked_reply
        if row.get("version") != 1 or not checked_reply(request.opened.data["questions"], row["payload"]):
            raise _inconsistent("reply does not answer the frozen questions")
    if row["scope"] is not None:
        if row["scope"] != request.responder:
            raise _inconsistent("reply lacks its current responder service turn")
        value = _settled_responder_value(reducer, key, request)
        if row.get("version") == 1 and row["payload"] != value:
            raise _inconsistent("reply differs from its settled responder value")
    return key


def _check_steer(reducer: _Reducer, turn: TurnKey, row: dict) -> None:
    if row["request_id"] is not None or row["generation"] is not None:
        raise _inconsistent("steer cannot participate in question settlement")
    if "command" not in row:
        _text(row["payload"], "steer text")
    elif "timer" not in row:
        raise _inconsistent("skill steer requires a checked timer")
    if "timer" in row:
        from .memo_reducer_periodic import check_proposal
        return check_proposal(reducer, turn, row)
    if row["scope"] is None:
        return
    authority = getattr(reducer.site_classes, "authority", None)
    scopes = _scope_paths(reducer, turn.activation)
    if not scopes or row["scope"] != scopes[0] or authority is None or turn.site not in authority.exposed:
        raise _inconsistent("steer lacks checked exposure to the nearest scope")
    _open_scope(reducer.live, row["scope"])


def _propose(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn", "request_id", "generation", "scope", "nonce", "action", "payload"}, {"version", "timer", "command"})
    if "version" in row:
        _check_proposal_payload(row)
    turn = _active_turn(reducer, row["turn"])
    nonce = _text(row["nonce"], "action nonce")
    if nonce in reducer.live.actions:
        raise _inconsistent("action nonce was already consumed")
    if "timer" not in row and any(timer.active and nonce == timer.nonce for timer in reducer.deadlines.timers.values()):
        raise _inconsistent("action nonce belongs to a periodic visit")
    if row["action"] == "reply":
        if "timer" in row or "command" in row:
            raise _inconsistent("a timer cannot answer a question")
        _check_reply(reducer, row)
    elif row["action"] == "steer":
        _check_steer(reducer, turn, row)
    else:
        raise _inconsistent("unknown interaction action")
    reducer.live.actions[nonce] = ActionState(entry)
    return _attempt(turn)


def _check_proposal_payload(row):
    from .live_protocol import bounded_json, steer_argument, text

    if type(row["version"]) is not int or row["version"] != 1 or not text(row["nonce"], 128):
        raise _inconsistent("invalid live proposal version or nonce")
    if row["action"] == "steer" and not steer_argument(row.get("command"), row["payload"]):
        raise _inconsistent("steering text exceeds its limit")
    if row["action"] == "reply" and bounded_json(row["payload"]) is None:
        raise _inconsistent("reply exceeds its limit")


def _decide(reducer: _Reducer, entry: JournalEntry) -> Attempt:
    row = entry.data
    _shape(row, {"record", "turn", "nonce", "disposition", "evidence"})
    turn = _active_turn(reducer, row["turn"])
    nonce = _text(row["nonce"], "action nonce")
    live = reducer.live
    action = live.actions.get(nonce)
    if action is None or action.proposed.data["turn"] != row["turn"]:
        raise _inconsistent("disposition has no matching proposal")
    disposition = _text(row["disposition"], "disposition")
    if disposition not in _TRANSITIONS.get(action.disposition, ()):
        raise _inconsistent("invalid interaction disposition transition")
    _check_delivery(reducer, action, row, nonce)
    live.actions[nonce] = replace(action, disposition=disposition, decision=entry)
    return _attempt(turn)


def _check_delivery(reducer: _Reducer, action: ActionState, row: dict, nonce: str) -> None:
    proposal = action.proposed.data
    disposition = row["disposition"]
    is_reply = proposal["action"] == "reply"
    if disposition == "won":
        if not is_reply:
            raise _inconsistent("only a reply can win question settlement")
        key = _check_reply(reducer, proposal)
        live = reducer.live
        live.requests[key] = replace(live.requests[key], winner=nonce)
    if disposition == "offered" and is_reply and action.disposition != "won":
        raise _inconsistent("reply offer does not have a recorded winner")
    if disposition == "acknowledged" or (disposition == "rejected" and action.disposition in {"offered", "uncertain"}):
        _check_delivery_evidence(row, proposal)


def _check_delivery_evidence(row, proposal):
    from .live_protocol import bounded_json, native_delivery_key

    proof = _object(row["evidence"], "adapter evidence")
    if not proof or (proposal.get("version") == 1 and "native_key" not in proof):
        raise _inconsistent("delivery disposition requires bound adapter evidence")
    if "native_key" in proof:
        expected = native_delivery_key(_turn(row["turn"]), row["nonce"], proposal["action"])
        if proof["native_key"] != expected or not _object(proof.get("receipt"), "bound native receipt"):
            raise _inconsistent("delivery evidence differs from its native action key")
        if "command" in proposal and proof["receipt"] != {
                "turn": row["turn"]["native_turn"], "client_action": expected,
                "command": proposal["command"], "argument": proposal["payload"]}:
            raise _inconsistent("skill steering receipt differs from the exact command and turn")
        if bounded_json(proof["receipt"]) is None:
            raise _inconsistent("native delivery receipt exceeds its limit")


def _turn_obligations(reducer: _Reducer, key: Attempt) -> bool:
    live = reducer.live
    for (turn, _), request in live.requests.items():
        if _attempt(turn) == key and not request.cancelled:
            if request.winner is None or live.actions[request.winner].disposition != "acknowledged":
                return True
    for action in live.actions.values():
        if _attempt(_turn(action.proposed.data["turn"])) == key and action.disposition not in _TERMINAL:
            return True
    return any(_attempt(turn) == key and not _turn_finished(reducer, service)
               for (turn, _, _), service in live.services.items())


def _close_turn(reducer: _Reducer, entry: JournalEntry) -> None:
    row = entry.data
    _shape(row, {"record", "activation", "attempt", "history_digest"})
    key = _text(row["activation"], "activation"), _ordinal(row["attempt"])
    live = reducer.live
    reducer._pending_attempt(*key)
    reservation = live.turns.get(key)
    if reservation is None or key in live.closes:
        raise _inconsistent("close does not match an unclosed turn reservation")
    if _turn_obligations(reducer, key):
        raise _inconsistent("turn close leaves an interaction obligation")
    if row["history_digest"] != live.history_digest(*key):
        raise _inconsistent("close history digest differs from the interaction prefix")
    live.closes[key] = entry
    record_service_outcome(live, key, entry)


def record_service_outcome(live: LiveMemo, key: Attempt, entry: JournalEntry) -> None:
    reservation = live.turns.get(key)
    anchor = None if reservation is None else reservation.data["anchor"]
    if anchor is not None and "turn" in anchor:
        _record_evidence(live, _attempt(_turn(anchor["turn"])), entry)


def _record_evidence(live: LiveMemo, key: Attempt, entry: JournalEntry) -> None:
    try:
        live.histories[key] = canonical_sha256([live.histories.get(key), entry.data])
    except UnicodeEncodeError as exc:
        raise _inconsistent("interaction evidence is not valid UTF-8") from exc


_HANDLERS = {
    "live_scope_entered": _enter_scope,
    "live_scope_closed": _close_scope,
    "live_turn_reserved": _reserve,
    "live_turn_bound": _bind,
    "live_request_opened": _open_request,
    "live_handoff": _handoff,
    "live_request_cancelled": _cancel_request,
    "live_proposed": _propose,
    "live_decision": _decide,
    "live_turn_closed": _close_turn,
}
RECORDS = frozenset(_HANDLERS)


def accept(reducer: _Reducer, entry: JournalEntry) -> None:
    key = _HANDLERS[entry.data["record"]](reducer, entry)
    if key is not None:
        _record_evidence(reducer.live, key, entry)


def check_start(reducer: _Reducer, row: dict, kind: str) -> None:
    if kind not in {"agent_turn", "provider"}:
        return
    identity = row["identity"]
    live = reducer.live
    pending = reducer.pending.get(identity)
    if pending is not None and (identity, pending.data["attempt"]) in live.turns:
        raise _inconsistent("retry would supersede a managed attempt without an outcome")
    reservation = live.turns.get((identity, row["attempt"]))
    if reservation is None:
        if _needs_reservation(reducer, identity):
            raise _inconsistent("managed start lacks its checked turn reservation")
        if kind == "agent_turn":
            _check_unreserved_agent(reducer, row["input_parts"].get("agent"))
    else:
        _check_profile_input(row["input_parts"], reservation.data)
        if kind == "agent_turn":
            _check_agent_input(reducer, row, reservation.data)


def _needs_reservation(reducer: _Reducer, identity: str) -> bool:
    authority = getattr(reducer.site_classes, "authority", None)
    return bool(_SERVICE.fullmatch(identity) or _scope_paths(reducer, identity)
                or (authority is not None and _checked(identity) in authority.managed))


def _check_unreserved_agent(reducer, agent_digest):
    if any(canonical_sha256(_allocation(reducer, identity).data["value"]) == agent_digest
           for identity in reducer.live.profiles if identity in reducer.active):
        raise _inconsistent("ordinary turn lacks the allocation's restricted profile")
    if _overlaps_managed_agent(reducer, agent_digest):
        raise _inconsistent("ordinary turn overlaps a managed agent attempt")


def _overlaps_managed_agent(reducer: _Reducer, agent_digest: str | None) -> bool:
    if agent_digest is None:
        return False
    return any(not _turn_finished(reducer, key)
               and canonical_sha256(_allocation(reducer, entry.data["agent"]).data["value"]) == agent_digest
               for key, entry in reducer.live.turns.items() if entry.data["agent"] is not None)


def _check_profile_input(parts, reserved):
    profile = reserved.get("profile")
    expected = None if profile is None else "sha256:" + sha256(profile.encode()).hexdigest()
    if parts.get("live_profile") != expected:
        raise _inconsistent("managed start does not bind its restricted profile")


def _check_agent_input(reducer: _Reducer, row: dict, reserved: dict) -> None:
    allocation = _allocation(reducer, reserved["agent"])
    predecessor = reserved["predecessor"]
    prior = reducer.active.get(predecessor)
    expected = None if prior is None else {"turn": predecessor, "proof": prior.data["proof"]}
    parts = row["input_parts"]
    service_input = reserved.get("service_input")
    if service_input is not None and parts.get("live_service") != canonical_sha256(service_input):
        raise _inconsistent("managed start does not bind its checked service input")
    if (parts.get("agent") != canonical_sha256(allocation.data["value"])
            or parts.get("predecessor") != canonical_sha256(expected)
            or predecessor != latest_turn(reducer, reserved["agent"])):
        raise _inconsistent("managed start does not bind its pinned agent and predecessor")


def check_end(reducer: _Reducer, identity: str, attempt: int, *, committed: bool) -> None:
    key = identity, attempt
    live = reducer.live
    if key not in live.turns:
        return
    if key not in live.closes:
        raise _inconsistent("managed outcome lacks its interaction close")
    if committed:
        if key not in live.bindings:
            raise _inconsistent("managed commit lacks its native binding")
        if any(_attempt(turn) == key and request.cancelled for (turn, _), request in live.requests.items()):
            raise _inconsistent("managed commit follows a cancelled question")
        if any(_attempt(turn) == key and _invalid_service(live, service)
               for (turn, _, _), service in live.services.items()):
            raise _inconsistent("managed commit follows an invalid native continuation")


def _invalid_service(live, key):
    outcome = live.outcomes.get(key)
    return (outcome is not None and outcome.data["record"] == "failed"
            and outcome.data["code"] == "agent_turn_result_invalid"
            and live.turns[key].data["anchor"] is not None)


def check_terminal(reducer: _Reducer, *, allow_open=False) -> None:
    live = reducer.live
    if (not allow_open and live.scopes.keys() != live.scope_closes.keys()) or any(
            not _turn_finished(reducer, key) for key in live.turns):
        raise _inconsistent("completed terminal leaves a live interaction obligation")
    if any(_invalid_service(live, key) for key in live.outcomes):
        raise _inconsistent("completed terminal follows an invalid native continuation")


def check_switch(reducer: _Reducer) -> None:
    """A source switch may retain only a dormant lexical scope."""
    from .memo_reducer_observer import check_terminal as check_observers

    if (reducer.terminal or reducer.pending or reducer.unsettled or reducer.suspensions
            or reducer.deadlines.pending or reducer.deadlines.reserved.keys() - reducer.deadlines.decided.keys()
            or any(timer.closed is None or timer.active for timer in reducer.deadlines.timers.values())
            or any(action.disposition not in {"acknowledged", "rejected", "expired"}
                   for action in reducer.live.actions.values())
            or reducer.live.turns.keys() != reducer.live.closes.keys()
            or reducer.live.turns.keys() != reducer.live.outcomes.keys()):
        raise _inconsistent("source switch crosses an unfinished obligation")
    check_terminal(reducer, allow_open=True)
    check_observers(reducer)


def check_cut(live: LiveMemo, active: dict[str, JournalEntry], cut: int | None, unsettled) -> None:
    if live.scopes.keys() != live.scope_closes.keys() or live.turns.keys() != live.outcomes.keys():
        raise _inconsistent("cut crosses an active live interaction")
    if any(key in unsettled for key in live.turns):
        raise _inconsistent("cut crosses an unsettled live interaction")
    if type(cut) is int and (
        any(entry.offset >= cut for entry in (*live.scope_closes.values(), *live.closes.values()))
        or any(identity in active and active[identity].offset >= cut for identity, _ in live.turns)
    ):
        raise _inconsistent("cut would orphan live interaction history")
