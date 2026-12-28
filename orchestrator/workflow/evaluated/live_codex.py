"""Authenticated writer-side I/O and evidence for the managed Codex profile."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict
from io import BytesIO
import json
from queue import Empty, Full, Queue
from threading import Event
from time import monotonic
from uuid import uuid4

from orchestrator.providers.bundled.live_codex import (
    OVERLOAD_CODE, OVERLOAD_EXIT, AppServerConflict, captured_delivery_frames, question_arguments, read_frame,
    reply_content, write_frame,
)
from orchestrator.providers.types import ProviderSessionMode, ProviderSessionRequest, Question, QuestionItem, RestrictedProfile

from .live_protocol import Delivery, DeliveryProof, MAX_BYTES


PROFILE = RestrictedProfile.CODEX_MANAGED_V1.value


def action_frame(delivery):
    if delivery.command is not None:
        raise AppServerConflict("native Codex skill steering is unavailable")
    return dict(native_turn=delivery.target.native_turn, key=delivery.native_key, action=delivery.action,
                request_id=delivery.request_id, payload=delivery.payload)


class ManagedCodexIO:
    """One input writer and a mailbox from the executor's stdout reader."""

    def __init__(self, channel, *, direct=False):
        self.channel = channel
        self.direct = direct
        self.events = Queue(maxsize=128)
        self.eof = Event()
        self.target = self.thread = None
        self.offered = {}
        self.proofs = {}
        self.closed_frames = 0
        self.failure = None
        self.capture_failed = False
        self.unregistered_question = False

    def end_capture(self):
        self.channel.native_closed.set()
        self.eof.set()

    def capture_after(self, existing, control):
        def capture(chunk):
            try:
                existing(chunk)
            except Exception:
                self.capture_failed = True
                raise
            try:
                self._capture_frame(chunk)
            except (Full, ValueError, KeyError, TypeError):
                self.capture_failed = True
                self.end_capture()
                control.request_cancel(reason="managed_codex_capture_failure")
        return capture

    def _capture_frame(self, chunk):
        if self.failure is not None:
            raise AppServerConflict("unexpected frame after the managed Codex failure receipt")
        if not chunk.startswith(b'{"type": "orc.'):
            return
        event = read_frame(BytesIO(chunk))
        kind = event["type"]
        if kind == "orc.closed":
            if event != {"type": kind}:
                raise AppServerConflict("malformed managed Codex closure")
            self.closed_frames += 1
            self.channel.native_closed.set()
        elif kind == "orc.failed":
            if not self.direct or self.closed_frames != 1:
                raise AppServerConflict("unbound managed Codex failure receipt")
            self.failure = event
        elif kind != "orc.usage":
            self.events.put_nowait(event)

    def write(self, pipe, prompt_bytes, control, *, stdin_outcomes, stdin_outcome_lock, **_):
        self.thread, = control.session_snapshot.session_ids
        failure = None
        try:
            with closing(pipe):
                write_frame(pipe, {"prompt": json.loads(prompt_bytes),
                    "questions": {"question", "reply"} <= self.channel.capabilities, "direct": self.direct})
                self._interact(pipe, control)
        except Exception:
            failure = "managed Codex control input failed"
            control.request_cancel(reason="managed_codex_input_failure")
        finally:
            with stdin_outcome_lock:
                stdin_outcomes["stdin"] = (failure is None, failure)

    def _interact(self, pipe, control):
        while True:
            try:
                event = self.events.get(timeout=0.01)
            except Empty:
                if self.eof.is_set() or control.cancellation_requested:
                    return
                if not self.channel.native_closed.is_set():
                    self._offer(pipe)
            else:
                self._receive(event)

    def _receive(self, event):
        if event["type"] == "orc.turn":
            if self.target is not None or not isinstance(event.get("native_turn"), str):
                raise AppServerConflict("ambiguous managed Codex native turn")
            self.target = self.channel.register(1, event["native_turn"])
        elif event["type"] == "orc.question":
            question = self.classify(event)
            # Capture can see closure before the writer handles this queued question.
            if question is None or self.channel.open_question(question).disposition != "open":
                self.unregistered_question = True
        elif event["type"] == "orc.question_closed":
            if self.target is None or event.get("native_turn") != self.target.native_turn:
                raise AppServerConflict("managed Codex question closure identifies another turn")
            self.channel.call(_cancel_closed_question, self.target, event["request_id"])
        elif event["type"] == "orc.delivery":
            self._settle(event)
        else:
            raise AppServerConflict("unknown managed Codex control frame")

    def classify(self, event):
        rows = question_arguments(event.get("arguments"))
        if self.target is None or event.get("native_turn") != self.target.native_turn or rows is None:
            raise AppServerConflict("managed Codex question lacks an exact native turn")
        if not {"question", "reply"} <= self.channel.capabilities:
            return None
        items = tuple(QuestionItem(row["id"], row["prompt"], tuple(row["options"]), row["free_text"]) for row in rows)
        return Question(self.target, event["request_id"], items, {}, min(self.channel.deadline, monotonic() + 300))

    def _offer(self, pipe):
        try:
            delivery = self.channel.next_delivery(timeout=0)
        except Empty:
            return
        frame = action_frame(delivery)
        if delivery.target != self.target or delivery.action not in self.channel.capabilities:
            raise AppServerConflict("managed Codex delivery belongs to a different target or capability")
        if self.channel.begin_delivery(delivery):
            self.offered[delivery.native_key] = delivery
            write_frame(pipe, frame)

    def _settle(self, event):
        delivery = self.offered.pop(event.get("key"), None)
        disposition = event.get("disposition")
        if (delivery is None or disposition not in {"acknowledged", "rejected"}
                or event != {"type": "orc.delivery", **action_frame(delivery),
                             "thread": self.thread, "disposition": disposition}):
            raise AppServerConflict("managed Codex action receipt differs from its offered delivery")
        proof = wire_receipt(delivery, self.thread)
        self.channel.finish_delivery(delivery, disposition, proof)
        self.proofs[delivery.nonce] = disposition

    def delivery_status(self, target, nonce):
        if target != self.target:
            return "unknown"
        return {"acknowledged": "delivered", "rejected": "unsent"}.get(self.proofs.get(nonce), "unknown")

    def confirmed_overload(self, request, control, error):
        proof = control.terminal_result
        if (not self.direct or request.mode != ProviderSessionMode.FRESH or request.session_id is not None
                or self.capture_failed or not self.eof.is_set() or not self.events.empty() or self.unregistered_question
                or self.failure is None or self.target is None or self.target != self.channel.key or self.offered
                or self.channel.cancelled.is_set() or self.channel.stopping.is_set() or control.cancellation_requested
                or proof is None or proof.disposition != "natural_exit" or not proof.proof_complete
                or proof.leader_return_code != OVERLOAD_EXIT or proof.term_sent or proof.kill_sent
                or error.code != "provider_exit_nonzero" or (error.exit_info or {}).get("exit_code") != OVERLOAD_EXIT):
            return False
        identity = proof.final_session_snapshot
        return (identity is not None and identity.status == "unique" and identity.session_ids == (self.thread,)
                and not identity.terminal_seen and self.failure == {
                    "type": "orc.failed", "request_key": request.request_key, "thread": self.thread,
                    "native_turn": self.target.native_turn, "code": OVERLOAD_CODE})


def _cancel_closed_question(writer, target, request_id):
    key = target, request_id
    live = writer.snapshot().live
    request = live.requests.get(key)
    if request is not None and not request.cancelled:
        if request.winner is None:
            writer.routes._cancel(key, "native_request_closed")
        elif live.actions[request.winner].disposition == "won":
            writer.routes._expire_delivery(request.winner)


def wire_receipt(delivery, thread):
    return {"thread": thread, "turn": delivery.target.native_turn, "action": delivery.action,
            "request": delivery.request_id, "client_action": delivery.native_key}


def binding_delivery(target, row):
    return Delivery(target, row["nonce"], row["action"], json.dumps(row["payload"], ensure_ascii=False),
                    row["request_id"], row["generation"], row.get("command"))


def target_actions(live, target):
    if target is None:
        return ()
    target_row = asdict(target)
    return tuple((binding_delivery(target, state.proposed.data), state.disposition)
                 for state in live.actions.values() if state.proposed.data["turn"] == target_row)


def native_action(evidence, delivery, questions):
    if evidence is None:
        return False
    if delivery.action == "steer":
        return evidence.steers.get(delivery.native_key) == delivery.payload
    item = evidence.tools.get(delivery.request_id)
    return (item is not None and questions is not None and item.get("tool") == "orc_ask"
            and item.get("namespace") is None and question_arguments(item.get("arguments")) == questions
            and item.get("status") == "completed" and item.get("success") is True
            and item.get("content_items") == reply_content(delivery.payload, delivery.native_key))


def native_evidence(resolved, receipt, *, before, target, live):
    session_id = receipt.locator
    if receipt.request_key is None or session_id is None:
        return None
    located = resolved.adapter.locate(session_id)
    if located.path is None:
        return None
    actions = target_actions(live, target)
    allowed = {delivery.native_key: delivery.payload for delivery, state in actions
               if delivery.action == "steer" and state in {"offered", "uncertain", "acknowledged"}}
    from orchestrator.providers.bundled.store import managed_codex_turn

    evidence = managed_codex_turn(located.path, after=before, session_id=session_id,
        request_key=receipt.request_key, prompt=resolved.provider.prompt, steers=allowed)
    if evidence is None:
        return None
    return evidence if _actions_agree(evidence, actions, live) else None


def _actions_agree(evidence, actions, live):
    confirmed_tools = set()
    for delivery, state in actions:
        if state not in {"offered", "uncertain", "acknowledged"}:
            continue
        request = live.requests.get((delivery.target, delivery.request_id))
        questions = None if request is None else request.opened.data["questions"]
        if native_action(evidence, delivery, questions):
            if delivery.action == "reply":
                confirmed_tools.add(delivery.request_id)
        elif state == "acknowledged":
            return False
    return all(item.get("success") is not True or call_id in confirmed_tools
               for call_id, item in evidence.tools.items())


def verify_completion(attempt, resolved, execution, before):
    from orchestrator.providers.executor import verified_final_text
    from .agent_sessions import read_receipt
    from .agent_turns import _conflicted, _record_receipt, _unresolved, update_receipt

    live_text = verified_final_text(execution)
    session = execution.provider_session
    receipt = read_receipt(attempt.attempt_files)
    snapshot = attempt.managed.call(lambda writer: writer.snapshot())
    target = attempt.managed.key
    evidence = native_evidence(resolved, receipt, before=before, target=target, live=snapshot.live)
    if target is None or evidence is None:
        raise _unresolved(attempt, receipt.locator, "managed Codex evidence lacks an exact native successor")
    if (session.get("session_id"), session.get("native_turn_id"), target.native_turn, live_text) != (
            receipt.locator, evidence.turn.position.turn_id, evidence.turn.position.turn_id, evidence.text):
        raise _conflicted(attempt, "managed Codex native and wire terminal evidence differs")
    raw = live_text.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise _unresolved(attempt, receipt.locator, "managed Codex terminal reply exceeds its size limit")
    _record_receipt(attempt, update_receipt, position_after=evidence.turn.position.record(), completion="completed")
    return evidence.turn, raw


def reconcile_delivery(delivery, attempt):
    pending = getattr(attempt.resolved, "pending", None)
    if pending is None or pending.managed_evidence is None or not pending.quiescent:
        return None
    disposition = pending.managed_evidence.get(delivery)
    if disposition is None:
        return None
    return DeliveryProof(delivery.target, delivery.nonce, delivery.native_key, delivery.request_id, delivery.generation,
                         disposition, wire_receipt(delivery, pending.receipt.locator))


def classify_pending(authority, pending, snapshot, resolved, receipt):
    from orchestrator.providers.native_store import NativePosition, NativeStoreError
    from .agent_turn_recovery import PendingTurn, _attempt_files
    from .agent_turns import read_captured_reply

    key = pending.data["identity"], pending.data["attempt"]
    target = snapshot.live.bindings.get(key)
    before = None if receipt.position_before is None else NativePosition.from_record(receipt.position_before)
    captured_actions = {}
    try:
        evidence = native_evidence(resolved, receipt, before=before, target=target, live=snapshot.live)
        with _attempt_files(authority.run_files, pending) as files:
            captured = read_captured_reply(files, receipt)
            if evidence is not None and files.exists("stdout.txt"):
                frames = captured_delivery_frames(files.read("stdout.txt"))
                captured_actions = _check_captured_actions(snapshot.live, target, receipt.locator, evidence, frames)
    except (NativeStoreError, OSError, TypeError, ValueError, RecursionError):
        evidence, captured = None, None
    if not _pending_matches(evidence, receipt, captured, target):
        return PendingTurn("unresolved", receipt, None, "managed Codex native successor or action proof is unavailable")
    proven = _recovered_actions(snapshot.live, target, evidence, captured_actions)
    return PendingTurn("recoverable", receipt, evidence.turn, "managed Codex native successor confirmed",
                       terminal_json=evidence.text.encode("utf-8"), managed_evidence=proven)


def _check_captured_actions(live, target, thread, evidence, frames):
    actions = {delivery.native_key: delivery for delivery, state in target_actions(live, target)
               if state in {"offered", "uncertain", "acknowledged", "rejected"}}
    confirmed = {}
    for frame in frames:
        key = frame.get("key")
        disposition = frame.get("disposition")
        if not isinstance(key, str) or disposition not in ("acknowledged", "rejected"):
            raise AppServerConflict("captured Codex action has malformed identity or disposition")
        delivery = actions.pop(key, None)
        if (delivery is None or frame != {"type": "orc.delivery", **action_frame(delivery), "thread": thread,
                             "disposition": disposition}):
            raise AppServerConflict("captured Codex action differs from its journal offer")
        request = live.requests.get((target, delivery.request_id))
        questions = None if request is None else request.opened.data["questions"]
        if native_action(evidence, delivery, questions) != (disposition == "acknowledged"):
            raise AppServerConflict("captured and native Codex action evidence differ")
        confirmed[delivery] = disposition
    return confirmed


def _pending_matches(evidence, receipt, captured, target):
    if evidence is None or len(evidence.text.encode("utf-8")) > MAX_BYTES:
        return False
    if receipt.position_after is not None and receipt.position_after != evidence.turn.position.record():
        return False
    turn_id = evidence.turn.position.turn_id
    if target is not None and turn_id != target.native_turn:
        return False
    return captured is None or captured.agrees(turn_id, evidence.text)


def _recovered_actions(live, target, evidence, captured):
    proven = {}
    for delivery, disposition in target_actions(live, target):
        if disposition not in {"offered", "uncertain"}:
            continue
        request = live.requests.get((target, delivery.request_id))
        questions = None if request is None else request.opened.data["questions"]
        if native_action(evidence, delivery, questions):
            proven[delivery] = "acknowledged"
        elif captured.get(delivery) == "rejected":
            proven[delivery] = "rejected"
    return proven


def perform_direct(attempt, channel):
    from orchestrator.providers.control import ProviderExecutionControl
    from orchestrator.providers.executor import verified_final_text
    from .agent_turns import _result_path
    from .effect_execution import ExternalOutcome
    from .live_interaction import LiveRouteError
    from .live_recovery import _requests_acknowledged
    from .providers import ProviderPerformerError, launch_provider

    control = ProviderExecutionControl()
    managed_io = ManagedCodexIO(channel, direct=True)
    channel.track_control(control)
    path = _result_path(attempt)
    session = ProviderSessionRequest(mode=ProviderSessionMode.FRESH, request_key=str(uuid4()))
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="managed-codex") as pool:
            future = pool.submit(launch_provider, attempt.node, attempt.resolved, attempt.identity,
                executor=attempt.provider_executor, attempt_files=attempt.attempt_files,
                workspace_files=attempt.workspace_files, result_path=path, stream_output=attempt.stream_output,
                launch_cwd=attempt.launch_cwd, logical_workspace_root=attempt.workspace if attempt.launch_cwd else None,
                session_request=session, control=control, restricted_profile=PROFILE, managed_io=managed_io,
                on_progress=attempt.on_progress)
            control.attach_execution_future(future)
            execution = future.result()
        target = channel.key
        if target is None or execution.provider_session.get("native_turn_id") != target.native_turn:
            raise AppServerConflict("managed Codex terminal differs from its bound turn")
        return ExternalOutcome(result_path=path, terminal_json=verified_final_text(execution).encode("utf-8"))
    except (ProviderPerformerError, AppServerConflict) as exc:
        if (isinstance(exc, ProviderPerformerError) and managed_io.confirmed_overload(session, control, exc)
                and channel.call(_requests_acknowledged, channel.key)):
            raise ProviderPerformerError("provider_exit_nonzero", "managed Codex turn failed with a server overload",
                exit_info={"exit_code": OVERLOAD_EXIT, "error": {"type": OVERLOAD_CODE}}) from None
        raise LiveRouteError("live_codex_unresolved", f"{attempt.identity}: managed Codex transport is unsettled",
                             keep_pending=True) from exc
