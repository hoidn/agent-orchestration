"""Route checked requests and directed actions on the single run writer."""

from __future__ import annotations

from dataclasses import asdict
import json
from math import ceil
from secrets import token_hex
from uuid import uuid4

from orchestrator.providers.types import Question, RestrictedProfile

from .live_interaction import Decision, Steer, TurnKey
from .live_protocol import (REPLY_CONTRACT, REPLY_RESULT, STRING, Delivery, bounded_json,
                            checked_reply, finite_time, question_rows, read_reply, reply_payload, responder_prompt,
                            scope_selection_key, steer_argument, text)

_INTERACTION_LIMIT = 300


class Routes:
    def __init__(self, writer):
        self.writer = writer
        self.requests = {}
        self.slices = {}
        self.deliveries = {}
        self.selection_keys = {}
        self.operators = {}
        self.operator_nonces = {}
        self._local_generation = token_hex(32)
        self.uncertain = set()

    def _now(self):
        from .live_interaction import monotonic
        return monotonic()

    def _active(self, target):
        if type(target) is not TurnKey:
            return None
        key = target.activation, target.attempt
        channel = self.writer.channels.get(key)
        if (channel is not None and channel.key == target and not channel.native_closed.is_set()
                and not channel.cancelled.is_set() and target not in self.uncertain):
            return channel

    def open_question(self, channel, question):
        if (type(question) is not Question or type(question.target) is not TurnKey or question.target != channel.key
                or self._active(channel.key) is not channel
                or not {"question", "reply"} <= channel.capabilities):
            return Decision("", "denied")
        return self._open_question(channel, question)

    def _open_question(self, channel, question):
        questions = question_rows(question.questions)
        evidence = bounded_json(question.evidence)
        if (not text(question.id, 128) or questions is None or type(evidence) is not dict
                or bounded_json([questions, evidence]) is None or not finite_time(question.deadline)):
            return Decision("", "invalid")
        key = channel.key, question.id
        if key in self.requests:
            previous = self.writer.snapshot().live.requests[key].opened.data
            same = previous["questions"] == questions and previous["evidence"] == evidence
            return Decision(question.id, "duplicate" if same else "request_conflict")
        now = self._now()
        deadline = min(channel.deadline, question.deadline, now + _INTERACTION_LIMIT)
        if now >= deadline:
            return Decision(question.id, "expired")
        live = self.writer.snapshot().live
        self.writer.append(dict(record="live_request_opened", version=1, turn=asdict(channel.key),
            request_id=question.id, questions=questions, evidence=evidence,
            route=list(live.routes[(channel.key.activation, channel.key.attempt)]), deadline=self.writer.wall_time() + deadline - now))
        self.requests[key] = deadline
        self._arm_request(key, 0, deadline)
        return Decision(question.id, "open")

    def _arm_request(self, key, generation, deadline):
        live = self.writer.snapshot().live
        remaining = len(live.requests[key].opened.data["route"]) + 1 - generation
        now = self._now()
        until = min(deadline, now + (deadline - now) / remaining)
        self.slices[key] = until
        self.writer.call_at(until, lambda writer: self._expire_request(key, generation))

    def _expire_request(self, key, generation):
        live = self.writer.snapshot().live
        request = live.requests[key]
        if request.generation != generation or request.cancelled:
            return
        if self._now() >= self.requests[key]:
            if request.winner is not None:
                self._expire_delivery(request.winner)
            else:
                self._cancel(key, "interaction_deadline")
        elif request.winner is None:
            reason = "timeout" if (*key, generation) in live.services else "busy"
            self._handoff(key, request, reason)

    def _cancel(self, key, reason):
        target, request_id = key
        self.writer.append(dict(record="live_request_cancelled", turn=asdict(target), request_id=request_id, reason=reason))
        channel = self.writer.channels[(target.activation, target.attempt)]
        self._cancel_channel(channel, reason)

    def _cancel_channel(self, channel, reason):
        channel.cancelled.set()
        control = self.writer.controls.get(channel)
        if control is not None:
            control.request_cancel(reason=reason)

    def _handoff(self, key, request, reason):
        target, request_id = key
        self.writer.append(dict(record="live_handoff", turn=asdict(target), request_id=request_id,
            generation=request.generation, reason=reason))
        self._arm_request(key, request.generation + 1, self.requests[key])
        self.writer.coordinator.queue.put_nowait(("wake", (), None))

    def poll(self):
        if not self.requests and not self.operators:
            return
        live = self.writer.snapshot().live
        waiting = set()
        for key in self.requests:
            request = live.requests[key]
            if request.cancelled or request.winner is not None or request.responder is None:
                continue
            agent = live.scopes[request.responder].data["agent"]
            if agent not in waiting:
                waiting.add(agent)
                self._offer_response(key, request, agent)
        if self.writer.edit_frozen:
            return
        for agent, pending in tuple(self.operators.items()):
            if agent not in waiting:
                self._offer_operator(agent, *pending)

    def _offer_response(self, key, request, agent):
        live = self.writer.snapshot().live
        generation = request.generation
        if (*key, generation) in live.services or self._now() >= self.slices[key]:
            return
        if self._cycle(live, key[0], agent):
            self._handoff(key, request, "cycle")
            return
        if request.responder in self.writer.closing or self._active(key[0]) is None:
            self._handoff(key, request, "unavailable")
            return
        self._start_response(key, request)

    def _cycle(self, live, target, agent):
        owner = live.turns[(target.activation, target.attempt)].data["agent"]
        if owner is None:
            return False
        edges = {}
        for key in self.requests:
            request = live.requests[key]
            sender = live.turns[(key[0].activation, key[0].attempt)].data["agent"]
            if sender is not None and request.responder is not None and not request.cancelled and request.winner is None:
                edges.setdefault(sender, set()).add(live.scopes[request.responder].data["agent"])
        remaining = [agent]
        seen = set()
        while remaining:
            item = remaining.pop()
            if item == owner:
                return True
            if item not in seen:
                remaining.extend(edges.get(item, ()))
                seen.add(item)
        return False

    def _start_response(self, key, request):
        from .agent_turns import AgentTurnError
        from .effect_inputs import _PreflightRefusal
        from .spend_cap import SpendCapRefusal

        scope = request.responder
        target, request_id = key
        generation = request.generation
        anchor = dict(scope=scope, turn=asdict(target), request_id=request_id, generation=generation)
        question = request.opened.data
        data = {"questions": question["questions"], "evidence": question["evidence"]}
        if self.writer.snapshot().live.scopes[scope].data.get("profile") == RestrictedProfile.PI_SCOPED_LEAD_V1:
            data["steering_targets"] = self._scope_selections(scope)
        prompt = responder_prompt(data)
        if bounded_json(data) is None or not text(prompt, 140_000):
            self._handoff(key, request, "unavailable")
            return
        timeout = max(1, ceil(self.slices[key] - self._now()))
        try:
            self.writer.schedule_service(scope, "responder", anchor, prompt, REPLY_RESULT,
                lambda result, error: self._response_done(key, generation, result, error),
                contract=REPLY_CONTRACT, timeout_sec=timeout, service_input=data)
        except (AgentTurnError, _PreflightRefusal, SpendCapRefusal):
            self._handoff(key, request, "unavailable")

    def _response_done(self, key, generation, result, error):
        live = self.writer.snapshot().live
        request = live.requests[key]
        if request.cancelled or request.winner is not None or request.generation != generation:
            return
        if self._now() >= self.slices[key]:
            self._expire_request(key, generation)
            return
        if error is not None:
            self._handoff(key, request, "unavailable")
            return
        reply = read_reply(result.json_value())
        nonce = uuid4().hex
        decision = self.respond(*key, generation, nonce, reply, scope=request.responder)
        if decision.disposition == "invalid":
            self._handoff(key, request, "invalid")

    def respond(self, target, request_id, generation, nonce, reply, *, scope=None):
        payload = reply_payload(reply)
        if not text(nonce, 128) or not text(request_id, 128) or type(generation) is not int or payload is None:
            return Decision("", "invalid")
        if scope is None and not self.writer.coordinator.context["chat"]:
            return Decision(nonce, "denied")
        if not _valid_target(target):
            return Decision(nonce, "invalid")
        return self._respond(target, request_id, generation, nonce, payload, scope)

    def _respond(self, target, request_id, generation, nonce, payload, scope):
        key = target, request_id
        live = self.writer.snapshot().live
        row = self._proposal(target, nonce, "reply", payload, request_id, generation, scope)
        duplicate = self._duplicate(live, row)
        if duplicate is not None:
            return duplicate
        request = live.requests.get(key)
        channel = self._active(target)
        if (key not in self.requests or request.generation != generation or request.cancelled
                or request.winner is not None or channel is None or self._now() >= self.requests[key]):
            return Decision(nonce, "stale")
        if payload["variant"] == "Pass":
            if scope is None:
                return Decision(nonce, "invalid")
            self._handoff(key, request, "pass")
            return Decision(nonce, "passed")
        if not checked_reply(request.opened.data["questions"], payload):
            return Decision(nonce, "invalid")
        return self._enqueue(channel, row, self.requests[key])

    def _sender_scope(self, channel, live):
        if self._active(channel.key) is not channel or "scoped_steer" not in channel.capabilities:
            return None
        reservation = live.turns[(channel.key.activation, channel.key.attempt)].data
        anchor = reservation["anchor"]
        if anchor is not None:
            scope = anchor["scope"]
        else:
            parts = channel.key.activation.split(" / ")
            scope = next((prefix for index in range(len(parts) - 1, 0, -1)
                if parts[index] == "body" and (prefix := " / ".join(parts[:index])) in self.writer.scopes
                and live.scopes[prefix].data["agent"] == reservation["agent"]), None)
        return None if scope in self.writer.closing else scope

    def selections(self, channel):
        live = self.writer.snapshot().live
        scope = self._sender_scope(channel, live)
        if scope is None:
            return {}
        return self._scope_selections(scope)

    def _scope_selections(self, scope):
        return {key: target.activation for key, (granted, target) in self.selection_keys.items()
                if granted == scope and self._active(target) is not None}

    def grant_selection(self, key):
        authority = self.writer.coordinator.context["site_classes"].authority
        channel = self._active(key)
        if key.site not in authority.exposed or channel is None or "steer" not in channel.capabilities:
            return
        from .memo_reducer_live import _body_ancestors
        scopes = self.writer.scopes
        scope = next((path for path in _body_ancestors(key.activation) if path in scopes), None)
        if scope is not None and scope not in self.writer.closing:
            self.selection_keys[scope_selection_key(scope, key)] = (scope, key)

    def steer_from(self, channel, selection, payload):
        live = self.writer.snapshot().live
        scope = self._sender_scope(channel, live)
        granted = self.selection_keys.get(selection) if text(selection, 128) else None
        if scope is None or granted is None or granted[0] != scope:
            return Decision("", "denied")
        grant = None
        if channel.profile == RestrictedProfile.PI_SCOPED_LEAD_V1:
            grant = channel.key, selection
            if not self._responder_grant(live, grant, granted[1]):
                return Decision("", "denied")
        return self.offer_steer(granted[1], payload, scope=scope, grant=grant)

    def _responder_grant(self, live, grant, target, *, allow_own_answer=False):
        sender, selection = grant
        service = sender.activation, sender.attempt
        reservation = live.turns[service].data
        inputs = reservation.get("service_input")
        if inputs is None or inputs["payload"].get("steering_targets", {}).get(selection) != target.activation:
            return False
        anchor = reservation["anchor"]
        scope, generation = anchor["scope"], anchor["generation"]
        if (scope not in self.writer.scopes or scope in self.writer.closing
                or self.selection_keys.get(selection) != (scope, target)):
            return False
        key = TurnKey(**anchor["turn"]), anchor["request_id"]
        request = live.requests[key]
        if (live.services.get((*key, generation)) != service or request.generation != generation
                or request.responder != scope or request.cancelled or self._now() >= self.slices[key]):
            return False
        if request.winner is None:
            return True
        winner = live.actions[request.winner].proposed.data
        return allow_own_answer and (winner["scope"], winner["generation"]) == (scope, generation)

    def offer_steer(self, target, payload, *, scope=None, grant=None, timer=None):
        if type(payload) is not Steer or not text(payload.nonce, 128) or not steer_argument(payload.command, payload.text):
            return Decision("", "invalid")
        if timer is None and scope is None and not self.writer.coordinator.context["chat"]:
            return Decision(payload.nonce, "denied")
        if not _valid_target(target):
            return Decision(payload.nonce, "invalid")
        row = self._proposal(target, payload.nonce, "steer", payload.text, None, None, scope)
        if payload.command is not None:
            if timer is None:
                return Decision(payload.nonce, "denied")
            row["command"] = payload.command
        if timer is not None:
            row["timer"] = timer
        duplicate = self._duplicate(self.writer.snapshot().live, row)
        if duplicate is not None:
            return duplicate
        channel = self._active(target)
        if channel is None:
            return Decision(payload.nonce, "stale")
        capability = "skill_steer" if payload.command else "steer"
        if capability not in channel.capabilities:
            return Decision(payload.nonce, "unavailable")
        return self._enqueue(channel, row, min(channel.deadline, self._now() + _INTERACTION_LIMIT), grant=grant)

    @staticmethod
    def _proposal(target, nonce, action, payload, request_id, generation, scope):
        return dict(record="live_proposed", version=1, turn=asdict(target), nonce=nonce, action=action,
                    payload=payload, request_id=request_id, generation=generation, scope=scope)

    def _duplicate(self, live, row):
        nonce = row["nonce"]
        if nonce in self.operator_nonces or used_operator_nonce(live, nonce):
            return Decision(nonce, "nonce_conflict")
        existing = live.actions.get(nonce)
        if existing is not None:
            return Decision(nonce, existing.disposition if existing.proposed.data == row else "nonce_conflict")

    def _enqueue(self, channel, row, deadline, *, grant=None):
        target = channel.key
        nonce = row["nonce"]
        self.writer.append(row)
        disposition = "proposed"
        if row["action"] == "reply":
            disposition = "won"
            self._record(target, nonce, disposition)
        delivery = Delivery(target, nonce, row["action"], json.dumps(row["payload"], ensure_ascii=False),
                            row["request_id"], row["generation"], row.get("command"))
        self.deliveries[nonce] = (delivery, deadline, grant)
        channel.deliveries.put_nowait(delivery)
        self.writer.call_at(deadline, lambda writer: self._expire_delivery(nonce))
        return Decision(nonce, disposition)

    def begin_delivery(self, channel, delivery):
        if not self._owns_delivery(channel, delivery):
            return False
        live = self.writer.snapshot().live
        if live.actions[delivery.nonce].disposition not in {"won", "proposed"}:
            return False
        _, deadline, grant = self.deliveries[delivery.nonce]
        if delivery.command and ("skill_steer" not in channel.capabilities
                or not getattr(self.writer.coordinator.adapter, "supports_skill_steer", lambda *_: False)(
                    channel._attempt.node, delivery.command)):
            self._end_delivery(delivery, "expired")
            return False
        if (self._now() >= deadline or self._active(delivery.target) is not channel
                or (grant is not None and not self._responder_grant(live, grant, delivery.target, allow_own_answer=True))):
            self._end_delivery(delivery, "expired")
            return False
        self._record(delivery.target, delivery.nonce, "offered")
        return True

    def finish_delivery(self, channel, delivery, disposition, evidence):
        if not self._owns_delivery(channel, delivery):
            return Decision("", "denied")
        action = self.writer.snapshot().live.actions[delivery.nonce]
        proof = bounded_json(evidence)
        if action.disposition not in {"offered", "uncertain"} or disposition not in {"acknowledged", "rejected", "uncertain"}:
            return Decision(delivery.nonce, "stale")
        if disposition != "uncertain" and (type(proof) is not dict or not proof):
            return Decision(delivery.nonce, "invalid")
        if proof is not None:
            proof = {"native_key": delivery.native_key, "receipt": proof}
        if action.disposition != disposition:
            self._end_delivery(delivery, disposition, proof)
        return Decision(delivery.nonce, disposition)

    def _owns_delivery(self, channel, delivery):
        if type(delivery) is not Delivery or not text(delivery.nonce, 128):
            return False
        pending = self.deliveries.get(delivery.nonce)
        return pending is not None and pending[0] is delivery and delivery.target == channel.key

    def _expire_delivery(self, nonce):
        delivery, _, _ = self.deliveries[nonce]
        action = self.writer.snapshot().live.actions[nonce]
        if action.disposition in {"proposed", "won", "offered"}:
            self._end_delivery(delivery, "uncertain" if action.disposition == "offered" else "expired")
        if action.disposition in {"offered", "uncertain"}:
            target = delivery.target
            channel = self.writer.channels.get((target.activation, target.attempt))
            if channel is not None and not channel.native_closed.is_set():
                self._cancel_channel(channel, "live_delivery_uncertain")

    def _end_delivery(self, delivery, disposition, evidence=None):
        target = delivery.target
        self._record(target, delivery.nonce, disposition, evidence)
        if disposition in {'acknowledged', 'expired', 'rejected'} and getattr(self.writer.coordinator, 'timers', None):
            row = self.writer.snapshot().live.actions[delivery.nonce].proposed.data
            if 'timer' in row:
                for timer in self.writer.coordinator.timers.values():
                    if timer.site == row['timer']:
                        timer.delivery(disposition)
        if disposition == "uncertain":
            self.uncertain.add(target)
        elif target in self.uncertain and not self._has_uncertain(self.writer.snapshot().live, target):
            self.uncertain.remove(target)
        if disposition in {"expired", "rejected"} and delivery.action == "reply":
            self._cancel((delivery.target, delivery.request_id), "reply_delivery_" + disposition)

    def _record(self, target, nonce, disposition, evidence=None):
        self.writer.append(dict(record="live_decision", turn=asdict(target), nonce=nonce,
            disposition=disposition, evidence=evidence))

    def complete(self, channel, error):
        channel.closed = True
        if channel.key is None:
            return error
        target = channel.key
        for nonce, (delivery, _, _) in self.deliveries.items():
            if delivery.target == target:
                self._expire_delivery(nonce)
        return self._completed_error(channel, error)

    def _completed_error(self, channel, error):
        from .live_interaction import LiveRouteError

        live = self.writer.snapshot().live
        target = channel.key
        if self._has_uncertain(live, target):
            return LiveRouteError("live_delivery_uncertain", "delivery cannot be proved", keep_pending=True)
        for key in self.requests:
            request = live.requests[key]
            if key[0] == target and request.winner is None and not request.cancelled:
                self._cancel(key, "native_turn_closed")
        if channel.cancelled.is_set() and error is None:
            return LiveRouteError("live_question_cancelled", "native turn closed with unanswered question")
        return error

    @staticmethod
    def _has_uncertain(live, target):
        key = asdict(target)
        return any(action.proposed.data["turn"] == key and action.disposition == "uncertain"
                   for action in live.actions.values())

    def converse(self, scope, expected_predecessor, nonce, prompt):
        if not self.writer.coordinator.context["chat"] or self.writer.edit_frozen:
            return Decision(nonce, "denied")
        if not all(text(value, limit) for value, limit in ((scope, 8192), (expected_predecessor, 8192),
                (nonce, 128), (prompt, 8192))):
            return Decision("", "invalid")
        listener = getattr(self.writer.coordinator, "listener", None)
        generation = listener.generation if listener is not None else self._local_generation
        command = (scope, expected_predecessor, nonce, prompt, generation)
        return self._queue_operator(command)

    def _queue_operator(self, command):
        scope, expected, nonce, _, _ = command
        snapshot = self.writer.snapshot()
        if nonce in snapshot.live.actions:
            return Decision(nonce, "nonce_conflict")
        previous = self.operator_nonces.get(nonce)
        if previous is not None:
            initial, disposition = previous
            return Decision(nonce, disposition if initial == command else "nonce_conflict")
        if used_operator_nonce(snapshot.live, nonce):
            return Decision(nonce, "nonce_conflict")
        if scope not in self.writer.scopes or scope in self.writer.closing:
            return Decision(nonce, "stale")
        agent = snapshot.live.scopes[scope].data["agent"]
        if agent in self.operators:
            return Decision(nonce, "busy")
        if not self._conversation_ready(snapshot, agent, expected):
            return Decision(nonce, "stale")
        self.operators[agent] = command
        self.operator_nonces[nonce] = (command, "queued")
        return Decision(nonce, "queued")

    @staticmethod
    def _conversation_ready(snapshot, agent, expected):
        from .agent_turns import predecessor_commit
        predecessor = predecessor_commit(snapshot, agent)
        return (predecessor is not None and predecessor.data["identity"] == expected
            and any(commit.data["effect_class"] == "agent_turn" and commit.data["proof"]["agent"] == agent
                and (identity, commit.data["attempt"]) in snapshot.settlements
                and (snapshot.live.turns.get((identity, commit.data["attempt"])) is None
                     or snapshot.live.turns[(identity, commit.data["attempt"])].data["anchor"] is None)
                for identity, commit in snapshot.active_commits.items()))

    def _offer_operator(self, agent, scope, expected, nonce, prompt, writer_generation):
        from .agent_turns import AgentTurnError
        from .effect_inputs import _PreflightRefusal
        from .spend_cap import SpendCapRefusal

        if scope in self.writer.closing or not self._conversation_ready(self.writer.snapshot(), agent, expected):
            self._finish_operator(agent, nonce, "expired")
            return
        payload = {"prompt": prompt, "nonce": nonce, "expected_predecessor": expected}
        if self.writer.coordinator.context["site_classes"].authority.operator_generation:
            payload["writer_generation"] = writer_generation
        try:
            started = self.writer.schedule_service(scope, "operator", {"scope": scope}, prompt, STRING,
                lambda result, error: self._operator_status(nonce, "committed" if error is None else "failed"),
                timeout_sec=_INTERACTION_LIMIT, service_input=payload)
        except (AgentTurnError, _PreflightRefusal, SpendCapRefusal):
            self._finish_operator(agent, nonce, "unavailable")
            return
        if started:
            self._finish_operator(agent, nonce, "started")

    def expire_queued_operator(self, scope, agent):
        pending = self.operators.get(agent)
        if pending is not None and pending[0] == scope:
            self._finish_operator(agent, pending[2], "expired")

    def _finish_operator(self, agent, nonce, disposition):
        self.operators.pop(agent)
        self._operator_status(nonce, disposition)

    def _operator_status(self, nonce, disposition):
        self.operator_nonces[nonce] = (self.operator_nonces[nonce][0], disposition)


def _valid_target(target):
    return (type(target) is TurnKey
            and all(text(getattr(target, field)) for field in ("run", "revision", "site", "activation", "native_turn"))
            and type(target.attempt) is int and target.attempt > 0
            and type(target.session_generation) is int and target.session_generation > 0)


def used_operator_nonce(live, nonce):
    return any((entry.data.get("service_input") or {}).get("payload", {}).get("nonce") == nonce
               for entry in live.turns.values())
