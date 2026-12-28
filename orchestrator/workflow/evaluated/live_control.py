"""Authenticated local ingress for the current evaluated writer."""

from __future__ import annotations

from concurrent.futures import Future
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import select
import socket
import stat
import struct
from threading import Event, Thread, get_ident
from time import monotonic
from uuid import uuid4

from orchestrator.run_lock import run_root_matches_fd
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.workspace_files import WorkspaceFiles

from .authority import refuse_retired_run_target
from .live_interaction import Decision, Steer, TurnKey
from .live_protocol import MAX_BYTES, _invalid_constant, _unique_object, read_reply, reply_payload, text
from .live_sessions import _inspection, _project_history, _redact_display, _select, _workspace

_QUEUE_TIMEOUT = .8
_COMMAND_TIMEOUT = 3
_FRAME_TIMEOUT = 1
_MAX_LOCK_FDS = 4096
_MAX_FDINFO_BYTES = 4096


@dataclass(frozen=True, slots=True)
class Control:
    generation: str
    nonce: str
    action: str
    target: str
    payload: str | dict
    request: str | None = None
    predecessor: str | None = None


def _digest(*items):
    return canonical_sha256(items).removeprefix("sha256:")


def operator_fingerprint(scope, predecessor, nonce, prompt, writer_generation):
    return _digest("operator", scope, predecessor, nonce, prompt, writer_generation)


def _run(files):
    info = os.fstat(files.root_fd)
    return _digest(str(files.workspace), info.st_dev, info.st_ino)


def _address(files):
    return "\0orc-live-" + _run(files)


def _fdinfo_owns_lock(pid, fields, lock_info):
    try:
        with os.scandir(f"/proc/{pid}/fdinfo") as entries:
            for index, entry in enumerate(entries):
                if index >= _MAX_LOCK_FDS:
                    break
                if not entry.name.isascii() or not entry.name.isdecimal():
                    continue
                try:
                    target = os.stat(f"/proc/{pid}/fd/{entry.name}")
                    if (target.st_dev, target.st_ino) != (lock_info.st_dev, lock_info.st_ino):
                        continue
                    with open(entry.path, encoding="ascii") as info:
                        record = info.read(_MAX_FDINFO_BYTES + 1)
                        if len(record) <= _MAX_FDINFO_BYTES and record.endswith("\n") and any(
                                row.startswith("lock:") and row.split()[2:] == fields
                                for row in record.split("\n")[:-1]):
                            return True
                except (OSError, UnicodeError):
                    continue
    except OSError:
        pass
    return False


def _owns_lock(files, pid):
    if type(pid) is not int or pid <= 0:
        return False
    if not run_root_matches_fd(files.workspace, files.root_fd):
        return False
    info = os.stat("run.lock", dir_fd=files.root_fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
        return False
    identity = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
    fields = ["FLOCK", "ADVISORY", "WRITE", str(pid), identity, "0", "EOF"]
    with open("/proc/locks", encoding="ascii") as locks:
        if any(row.split()[1:] == fields for row in locks):
            return True
    if not _fdinfo_owns_lock(pid, fields, info):
        return False
    try:
        current = os.stat("run.lock", dir_fd=files.root_fd, follow_symlinks=False)
    except OSError:
        return False
    return (stat.S_ISREG(current.st_mode) and current.st_uid == os.geteuid()
            and (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino)
            and run_root_matches_fd(files.workspace, files.root_fd))


def _peer(connection):
    pid, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.geteuid() or pid <= 0:
        raise PermissionError("live control peer is not the local owner")
    return pid


def _read_exact(connection, size, deadline):
    body = bytearray()
    while len(body) < size:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("live control frame timed out")
        connection.settimeout(remaining)
        chunk = connection.recv(size - len(body))
        if not chunk:
            raise ValueError("incomplete live control frame")
        body.extend(chunk)
    return body


def decode(body):
    if not 0 < len(body) <= MAX_BYTES:
        raise ValueError("live control exceeds 65536 bytes")
    return json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


def _receive(connection, timeout=_FRAME_TIMEOUT):
    deadline = monotonic() + timeout
    size, = struct.unpack("!I", _read_exact(connection, 4, deadline))
    if not 0 < size <= MAX_BYTES:
        raise ValueError("invalid live control frame size")
    return decode(_read_exact(connection, size, deadline))


def _send(connection, data):
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_BYTES:
        raise ValueError("live control exceeds 65536 bytes")
    connection.sendall(struct.pack("!I", len(encoded)) + encoded)


@contextmanager
def _connected(files):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2)
        connection.connect(_address(files))
        pid = _peer(connection)
        if not _owns_lock(files, pid):
            raise PermissionError("live peer does not own the run")
        yield connection, pid


def _call(connection, files, pid, **message):
    if "frontier" not in message:
        refuse_retired_run_target(files.workspace, files)
    challenge = uuid4().hex
    _send(connection, dict(run=_run(files), challenge=challenge, **message))
    timeout = _FRAME_TIMEOUT
    if "frontier" not in message and "workspace" not in message:
        timeout += _QUEUE_TIMEOUT + _COMMAND_TIMEOUT
    result = _receive(connection, timeout)
    if type(result) is not dict or result.pop("challenge", None) != challenge or not _owns_lock(files, pid):
        raise PermissionError("live control authority changed")
    return result


def _exchange(files, **message):
    with _connected(files) as (connection, pid):
        return _call(connection, files, pid, **message)


def edit_packet(command):
    """Measure the same owner envelope before committing to a private draft."""
    return dict(run="0" * 64, challenge="0" * 32, edit=asdict(command))


def _valid_edit(command):
    if (not text(command.generation, 64) or not text(command.nonce, 128)
            or not re.fullmatch(r"[a-zA-Z0-9._-]+", command.nonce)
            or command.request is not None or command.predecessor is not None):
        return False
    if command.action == "hold":
        return text(command.target, 128) and text(command.payload, MAX_BYTES)
    if command.target != "":
        return False
    if command.action == "confirm":
        return text(command.payload, 69) and bool(re.fullmatch(r"edit-[0-9a-f]{64}", command.payload))
    return command.action in {"status", "cancel"} and command.payload == ""


@contextmanager
def edit_client(run, generation, nonce):
    """One attachment holds an edit only while its checked connection stays open."""
    with closing(WorkspaceFiles(run)) as files:
        refuse_retired_run_target(run, files)
        with _connected(files) as (connection, pid):
            yield _edit_request(files, connection, pid, generation, nonce)


def _edit_request(files, connection, pid, generation, nonce):
    def request(action, target="", payload=""):
        command = Control(generation, nonce, action, target, payload)
        if not _valid_edit(command):
            raise ValueError("invalid live edit command")
        response = _call(connection, files, pid, edit=asdict(command))
        if response.get("nonce") != nonce or not text(response.get("state"), 32):
            raise ValueError("invalid live edit response")
        return response

    return request


@dataclass(frozen=True, slots=True)
class _EditMessage:
    command: Control
    peer: _EditPeer


class _EditPeer:
    def __init__(self, connection):
        self.closed = Event()
        self.retired = Event()
        self.terminal = Event()
        self.poll = select.poll()
        self.poll.register(connection, select.POLLRDHUP | select.POLLHUP | select.POLLERR)
        self.hangup = select.poll()
        self.hangup.register(connection, select.POLLHUP)

    def disconnected(self):
        return self.closed.is_set() or bool(self.poll.poll(0))

    def can_reap(self):
        # A half-close can still read the terminal frame. Poll independently of the writer.
        hung_up = self.terminal.is_set() and any(events & select.POLLHUP for _, events in self.hangup.poll(0))
        return hung_up or self.closed.is_set()


def _valid(command, *, selection=False):
    if not (text(command.generation, 64) and text(command.target, 128)
            and text(command.nonce, 128) and re.fullmatch(r"[a-zA-Z0-9._-]+", command.nonce)):
        return False
    if selection and (command.request is not None or command.predecessor is not None):
        return False
    if command.action == "answer":
        if (not selection and not text(command.request, 128)) or command.predecessor is not None:
            return False
        reply = read_reply(command.payload)
        return reply_payload(reply) == command.payload and command.payload.get("variant") == "Answer"
    if command.request is not None or not text(command.payload):
        return False
    if command.action == "steer":
        return command.predecessor is None
    return command.action == "converse" and (selection or text(command.predecessor, 128))


def selection_generation(capture, workspace):
    """Read the current writer generation for a headless selection."""
    snapshot = capture.snapshot
    if not snapshot.live.turns and not snapshot.live.scopes and not snapshot.deadlines.reserved:
        return None
    _workspace(capture.authority, workspace)
    if capture.authority.retired or not capture.active:
        return None
    try:
        bound = _digest(os.fspath(workspace.resolve(strict=True)))
        generation = _exchange(capture.files, workspace=bound).get("generation")
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    return generation if text(generation, 64) else None


def submit(run_root: Path, command: Control, *, selection=False, fresh=False) -> Decision:
    """One owner submission. An indeterminate connection outcome never triggers a retry."""
    if type(command) is not Control or not _valid(command, selection=selection):
        raise ValueError("invalid live control")
    with _inspection(run_root, None) as (capture, projection):
        if refusal := capture.authority.retirement_error:
            raise refusal
        if projection.status not in {"running", "settling"}:
            return Decision(command.nonce, "stale")
        # Only a fresh nonce can skip the writer's replay check. Reconstruct the
        # original generation's keys from this prefix, without querying new rights.
        if fresh and command.request is not None:
            targets = _Targets(capture.snapshot, projection, command.generation)
            if command.request not in targets.requests:
                return Decision(command.nonce, "stale")
        response = _exchange(capture.files, **{"selection" if selection else "command": asdict(command)})
    if set(response) != {"nonce", "disposition"} or response["nonce"] != command.nonce:
        raise ValueError("invalid live control response")
    return Decision(**response)


class Listener:
    """The socket worker handles only bounded I/O. The run writer alone decides."""

    def __init__(self, coordinator, *, editable=False):
        self.coordinator = coordinator
        self.files = coordinator.authority.run_files
        self.workspace = _digest(os.fspath(coordinator.context["workspace"]))
        authority = coordinator.authority
        source = authority.source_bundle
        binding = () if source is None else (authority.program.digest, source.revision, authority.source_lineage)
        self.generation = _digest(uuid4().hex, self.workspace, *binding)
        self.decisions = {}
        self.closing = Event()
        self.edit_socket = None
        self.edit_thread = None
        self.edit_peer = None
        self.hold = None
        if editable:
            from .live_edit import Hold
            self.hold = Hold(self)
        self.socket = socket.socket(socket.AF_UNIX)
        try:
            if not _owns_lock(self.files, os.getpid()):
                raise PermissionError("live writer lacks the run lock")
            self.socket.bind(_address(self.files))
            self.socket.listen(8)
            self.socket.settimeout(.1)
            self.thread = Thread(target=self._serve, name="live-owner", daemon=True)
            self.thread.start()
        except BaseException:
            self.socket.close()
            raise

    def close(self):
        self.closing.set()
        self.socket.close()
        self.thread.join()
        if self.edit_socket is not None:
            try:
                self.edit_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.edit_thread.join()
        if self.hold is not None:
            self.hold.close()

    def _serve(self):
        while not self.closing.is_set():
            try:
                client, _ = self.socket.accept()
                self._serve_client(client)
            except (OSError, ValueError, TypeError, RecursionError, OverflowError):
                continue

    def _serve_client(self, client):
        transferred = False
        try:
            _peer(client)
            packet = _receive(client)
            if type(packet) is dict and "edit" in packet:
                transferred = self._open_edit(client, packet)
            else:
                result = self._request(packet)
                _send(client, dict(challenge=packet["challenge"], **result))
        finally:
            if not transferred:
                client.close()

    def _read_edit(self, packet):
        self._envelope(packet)
        if set(packet) != {"run", "challenge", "edit"} or type(packet["edit"]) is not dict:
            raise ValueError("invalid live edit envelope")
        command = Control(**packet["edit"])
        if not _valid_edit(command):
            raise ValueError("invalid live edit command")
        return command

    def _open_edit(self, client, packet):
        command = self._read_edit(packet)
        if self.hold is None or command.action != "hold":
            result = dict(nonce=command.nonce, state="denied")
        elif command.generation != self.generation:
            result = dict(nonce=command.nonce, state="stale")
        elif self._edit_busy():
            result = dict(nonce=command.nonce, state="busy")
        else:
            self.edit_socket = client
            self.edit_peer = _EditPeer(client)
            self.edit_thread = Thread(target=self._edit_session, args=(client, packet, command, self.edit_peer),
                                      name="live-edit-owner", daemon=True)
            self.edit_thread.start()
            return True
        _send(client, dict(challenge=packet["challenge"], **result))
        return False

    def _edit_busy(self):
        thread = self.edit_thread
        if thread is None or not thread.is_alive():
            return False
        if self.edit_peer.can_reap():
            thread.join(_FRAME_TIMEOUT)
        return thread.is_alive()

    def _edit_session(self, client, packet, command, peer):
        with client:
            try:
                while not self.closing.is_set():
                    result = self._dispatch(_EditMessage(command, peer))
                    terminal = result.get("state") not in {"draining", "checking", "preview", "confirming"}
                    if terminal:
                        peer.terminal.set()
                    _send(client, dict(challenge=packet["challenge"], **result))
                    if terminal:
                        return
                    if not self._wait_for_edit_frame(client, peer):
                        return
                    packet = _receive(client)
                    command = self._read_edit(packet)
            except (OSError, ValueError, TypeError, RecursionError, OverflowError):
                pass
            finally:
                peer.closed.set()
                self.coordinator.queue.put_nowait(("wake", (), None))

    def _wait_for_edit_frame(self, client, peer):
        retire_at = None
        while not self.closing.is_set():
            if peer.retired.is_set() and retire_at is None:
                retire_at = monotonic() + _FRAME_TIMEOUT
            if retire_at is not None and monotonic() >= retire_at:
                break
            if select.select([client], [], [], .1)[0]:
                return True
        return False

    def _envelope(self, packet):
        if (type(packet) is not dict or packet.get("run") != _run(self.files)
                or not text(packet.get("challenge"), 64)):
            raise ValueError("invalid live control envelope")

    def _request(self, packet):
        self._envelope(packet)
        if (set(packet) in ({"run", "challenge", "frontier"}, {"run", "challenge", "frontier", "operator"})
                and type(packet["frontier"]) is int):
            value = packet["frontier"]
            if "operator" in packet:
                if not text(packet["operator"], 128):
                    raise ValueError("invalid operator nonce")
                value = (value, packet["operator"])
        elif set(packet) == {"run", "challenge", "workspace"} and text(packet["workspace"], 64):
            value = packet["workspace"]
        elif set(packet) in ({"run", "challenge", "command"}, {"run", "challenge", "selection"}):
            field = "selection" if "selection" in packet else "command"
            if type(packet[field]) is not dict:
                raise ValueError("invalid live control")
            value = Control(**packet[field])
            if not _valid(value, selection=field == "selection"):
                raise ValueError("invalid live control")
        else:
            raise ValueError("invalid live control envelope")
        return self._dispatch(value)

    def _dispatch(self, value):
        done = Future()
        ready = Event()
        done.add_done_callback(lambda _: ready.set())
        status = type(value) is _EditMessage and value.command.action == "status"
        budget = _QUEUE_TIMEOUT + _COMMAND_TIMEOUT if status else _QUEUE_TIMEOUT
        deadline = monotonic() + budget
        self.coordinator.queue.put_nowait(("operator", (value, deadline, ready), done))
        if status:
            # Status can wait behind publication and gets one deadline for the entire poll.
            result = done.result(timeout=max(0, deadline - monotonic()))
            if monotonic() >= deadline:
                raise TimeoutError("live edit status timed out")
            return result
        if not ready.wait(_QUEUE_TIMEOUT):
            raise TimeoutError("live control queue timed out")
        return done.result(timeout=_COMMAND_TIMEOUT)

    def handle(self, value, deadline, ready):
        if self.closing.is_set() or not _owns_lock(self.files, os.getpid()) or monotonic() >= deadline:
            return {}
        if get_ident() != self.coordinator.thread:
            raise PermissionError("live control decision must run on the writer thread")
        operator = None
        if type(value) is tuple:
            value, operator = value
        # Only an admitted command can wait for durable publication beyond the queue deadline.
        if type(value) not in (int, str):
            ready.set()
        if self.hold is not None and self.hold.retiring:
            return self._retired_result(value)
        if type(value) is str:
            return {"generation": self.generation} if value == self.workspace else {}
        writer = getattr(self.coordinator, "live", None)
        snapshot = self.coordinator._snapshot() if writer is None else writer.snapshot()
        if type(value) is _EditMessage:
            if getattr(self.coordinator, "replay_edit", None) is not None:
                return dict(nonce=value.command.nonce, state="denied")
            return self.hold.submit(value.command, value.peer, snapshot)
        if type(value) is int:
            return self._frontier_rights(writer, snapshot, value, operator)
        if writer is None or getattr(self.coordinator, "replay_edit", None) is not None:
            return asdict(Decision(value.nonce, "denied"))
        return asdict(self._decide(writer, snapshot, value))

    def _frontier_rights(self, writer, snapshot, frontier, operator):
        if frontier != snapshot.complete_bytes:
            return {}
        rights = self._rights(writer, snapshot)
        if writer is not None and operator in writer.routes.operator_nonces:
            command, status = writer.routes.operator_nonces[operator]
            rights["operator"] = dict(status=status, fingerprint=operator_fingerprint(*command))
        return rights

    def _retired_result(self, value):
        peer, result = self.hold.finished
        if (type(value) is _EditMessage and peer is value.peer and result["nonce"] == value.command.nonce
                and value.command.generation == self.generation):
            return result
        return asdict(Decision(value.nonce, "stale")) if type(value) is Control else {}

    def _rights(self, writer, snapshot):
        rights = dict(generation=self.generation, allowed=[], chat=self.coordinator.context["chat"],
                      workspace=self.workspace, statuses={})
        if getattr(self.coordinator, "replay_edit", None) is not None:
            return rights
        if self.hold is not None:
            rights["editable"] = True
        if writer is None:
            return rights
        projection = _history(writer.coordinator.authority, snapshot, self.generation)
        rights["statuses"] = {key: projection.lead_status(writer, row) for key, row in projection.scopes.items()
                    if row["scope"] not in snapshot.live.scope_closes}
        if rights["chat"]:
            rights["allowed"] = [row["key"] for row in projection.rows() if projection.available(writer, row)]
        return rights

    def _decide(self, writer, snapshot, command):
        nonce = command.nonce
        if command.generation != self.generation:
            return Decision(nonce, "stale")
        if not self.coordinator.context["chat"]:
            return Decision(nonce, "denied")
        fingerprint = _digest(asdict(command))
        if nonce in self.decisions:
            saved, initial = self.decisions[nonce]
            return initial if saved == fingerprint else Decision(nonce, "rejected")
        from .live_routing import used_operator_nonce
        if nonce in snapshot.live.actions or nonce in writer.routes.operator_nonces or used_operator_nonce(snapshot.live, nonce):
            return Decision(nonce, "rejected")
        projection = _history(self.coordinator.authority, snapshot, self.generation)
        decision = projection.submit(writer, command)
        self.decisions[nonce] = fingerprint, decision
        return decision


def _history(authority, snapshot, generation):
    history = _project_history(authority, snapshot, None, active=True, status="running")
    return _Targets(snapshot, history, generation)


class _Targets:
    """Join opaque control keys to checked occurrence keys and private native bindings."""

    def __init__(self, snapshot, history, generation):
        self.snapshot = snapshot
        self.live = snapshot.live
        self.history = history
        self.generation = generation
        self.attempts = {(node.identity, node.attempt): node for node in history.nodes if node.kind == "attempt"}
        self.leads = {node.identity: node for node in history.nodes if node.kind == "lead"}
        self.turns = {}
        self.requests = {}
        self.request_ids = {}
        self.scopes = {}
        self.by_turn = {}
        for attempt, turn in self.live.bindings.items():
            self._turn(attempt, turn)
        for (turn, request_id), state in self.live.requests.items():
            self._request(turn, request_id, state)
        for scope, entry in self.live.scopes.items():
            self._scope(scope, entry)

    def _turn(self, attempt, turn):
        node = self.attempts[attempt]
        key = _digest(self.generation, "turn", node.key, asdict(turn))
        self.by_turn[turn] = key
        self.turns[key] = dict(key=key, selection=node.key, activation=turn.activation, attempt=turn.attempt,
                               route=list(self.live.routes[attempt]), status=node.status, actions=[])

    def _request(self, turn, request_id, state):
        target = self.by_turn[turn]
        key = _digest(self.generation, "answer", target, request_id, state.generation)
        opened = state.opened.data
        private = (turn.native_turn, request_id)
        if "version" in opened:
            questions = [_question(item, private) for item in opened["questions"]]
        else:
            # Historical requests carry no checked question schema.
            questions = [dict(id=None, prompt="[historical question unavailable]", options=[], free_text=False)]
        self.request_ids[key] = request_id
        delivery = "cancelled" if state.cancelled else "open"
        if state.winner is not None:
            delivery = self.live.actions[state.winner].disposition
        self.requests[key] = dict(key=key, target=target, questions=questions, deadline=opened["deadline"],
                                  route=opened["route"], responder=state.responder, generation=state.generation,
                                  delivery=delivery, actions=[])

    def _scope(self, scope, entry):
        from .agent_turns import predecessor_commit

        agent = entry.data["agent"]
        close = self.live.scope_closes.get(scope)
        previous = predecessor_commit(self.snapshot, agent, before_offset=close.offset if close else None)
        predecessor = None if previous is None else self.attempts[
            previous.data["identity"], previous.data["attempt"]].key
        key = _digest(self.generation, "converse", self.leads[scope].key, agent, entry.offset, predecessor)
        self.scopes[key] = dict(key=key, selection=self.leads[scope].key, scope=scope, agent=agent,
                                predecessor=predecessor, status=self.leads[scope].status, actions=[])

    def rows(self):
        for group in (self.turns, self.requests, self.scopes):
            yield from group.values()

    def _resolve_turn(self, key):
        row = self.turns[key]
        node = _select(self.history, row["selection"], "inspect")
        return self.live.bindings[node.identity, node.attempt]

    def _resolve_request(self, key):
        row = self.requests[key]
        target = self._resolve_turn(row["target"])
        return target, self.request_ids[key]

    def available(self, writer, row):
        key = row["key"]
        if key in self.scopes:
            return self._can_converse(writer, row)
        if key in self.turns:
            channel = writer.routes._active(self._resolve_turn(key))
            return channel is not None and "steer" in channel.capabilities
        request = self._resolve_request(key)
        routes = writer.routes
        channel = routes._active(request[0])
        return (row["delivery"] == "open" and request in routes.requests and channel is not None
                and {"question", "reply"} <= channel.capabilities and monotonic() < routes.requests[request])

    def lead_status(self, writer, row):
        scope, agent = row["scope"], row["agent"]
        if scope in self.live.scope_closes or scope not in writer.scopes or scope in writer.closing:
            return "closed"
        if agent in writer.routes.operators or writer.coordinator._agent_busy(
                self.snapshot, writer.scopes[scope].json_value()):
            return "busy"
        if row["predecessor"] is None:
            return "unopened"
        expected = _select(self.history, row["predecessor"], "inspect").identity
        return "idle" if writer.routes._conversation_ready(self.snapshot, agent, expected) else "unopened"

    def _can_converse(self, writer, row):
        return self.lead_status(writer, row) == "idle" and not writer.edit_frozen

    def submit(self, writer, command):
        nonce, target = command.nonce, command.target
        if command.action == "answer":
            key = command.request or target
            row = self.requests.get(key)
            if row is not None and (command.request is None or row["target"] == target):
                turn, request_id = self._resolve_request(key)
                return writer.respond(turn, request_id, row["generation"], nonce, read_reply(command.payload))
        elif command.action == "steer" and target in self.turns:
            return writer.offer_steer(self._resolve_turn(target), Steer(nonce, command.payload))
        elif command.action == "converse":
            scope = self.scopes.get(target)
            if scope is not None and (command.predecessor is None or scope["predecessor"] == command.predecessor):
                status = self.lead_status(writer, scope)
                if status != "idle":
                    return Decision(nonce, "busy" if status == "busy" else "stale")
                node = _select(self.history, scope["predecessor"], "inspect")
                return writer.converse(scope["scope"], node.identity, nonce, command.payload)
        return Decision(nonce, "stale")

    def deliveries(self):
        for state in self.live.actions.values():
            row = state.proposed.data
            target = self.by_turn[TurnKey(**row["turn"])]
            item = dict(target=target, action=row["action"], disposition=state.disposition)
            if row["scope"] is None:
                item["nonce"] = row["nonce"]
            yield item

    def report(self, allowed, active, chat, statuses, *, retired=False):
        for key, row in self.scopes.items():
            if row["scope"] not in self.live.scope_closes:
                row["status"] = statuses.get(key, "unknown")
        for action, entries in (("steer", self.turns), ("answer", self.requests), ("converse", self.scopes)):
            for key, row in entries.items():
                if key in allowed and action == "answer" and not _answerable(row["questions"]):
                    row["write_exclusion"] = "a question ID or every permitted choice was omitted"
                elif key in allowed:
                    row["actions"].append(action)
                else:
                    row["write_exclusion"] = _exclusion(active, self.generation, chat, row, retired=retired)
        return dict(generation=self.generation, requests=list(self.requests.values()), turns=list(self.turns.values()),
                    scopes=list(self.scopes.values()), deliveries=list(self.deliveries()),
                    recovery=_recovery(self.snapshot, active))

    def operator(self, nonce, fingerprint, disposition):
        """Look up one submitted conversation at the captured frontier, even after writer loss."""
        for attempt, entry in self.live.turns.items():
            inputs = entry.data.get("service_input")
            try:
                payload = inputs["payload"]
                scope = entry.data["anchor"]["scope"]
                recorded = (scope, payload["expected_predecessor"], payload["nonce"], payload["prompt"],
                            payload["writer_generation"])
            except (KeyError, TypeError):
                continue
            if payload["nonce"] == nonce and operator_fingerprint(*recorded) == fingerprint:
                if node := self.attempts.get(attempt):
                    return dict(selection=node.key, scope=scope, status=node.status)
        if (type(disposition) is dict and set(disposition) == {"status", "fingerprint"}
                and disposition["fingerprint"] == fingerprint and text(disposition["status"], 32)):
            return dict(status=disposition["status"])
        return dict(status="unknown")


def _question(item, private):
    def choice(value):
        # A substituted display string could itself name another valid choice.
        return value if _redact_display(value, private) == value else None

    return dict(id=choice(item["id"]), prompt=_redact_display(item["prompt"], private),
                options=[choice(option) for option in item["options"]], free_text=item["free_text"])


def _answerable(questions):
    return all(q["id"] is not None and (q["free_text"] or any(option is not None for option in q["options"]))
               for q in questions)


def _exclusion(active, generation, chat, row, *, retired=False):
    if retired and active:
        return "Inspection only for this retired target"
    if not active or generation is None:
        return "writer unavailable"
    if not chat:
        return "operator input closed"
    if "scope" in row:
        return {"busy": "lead busy", "unopened": "lead needs a committed program turn",
                "closed": "closed"}.get(row["status"], "lead unavailable")
    if row.get("delivery") not in (None, "open") or row.get("status") not in (None, "running"):
        return "closed"
    if "questions" in row:
        return "request expired or turn closed"
    return "turn closed or transport does not support steering"


def _recovery(snapshot, active):
    if snapshot.terminal is not None and snapshot.terminal.data["outcome"] == "completed":
        return "completed"
    if active:
        return "refresh"
    if any(state.disposition in {"uncertain", "offered"} for state in snapshot.live.actions.values()):
        return "resume to reconcile delivery; if unresolved, start a fresh run"
    return "resume, then refresh"


def report_live(capture, files, *, workspace=None, history=None, operator=None):
    """Read questions and action rights at the same checked journal frontier as the report."""
    snapshot = capture.snapshot
    if not snapshot.live.turns and not snapshot.live.scopes and not snapshot.deadlines.reserved:
        return None
    if history is None:
        history = _project_history(capture.authority, snapshot, workspace, active=capture.active, status=capture.status)
    operator_nonce, fingerprint = operator if operator is not None else (None, None)
    generation, allowed, chat, statuses = None, set(), False, {}
    disposition = None
    if capture.active:
        try:
            query = {"frontier": snapshot.complete_bytes}
            if operator_nonce is not None:
                query["operator"] = operator_nonce
            response = _exchange(files, **query)
            if workspace is not None and response["workspace"] != _digest(os.fspath(workspace.resolve(strict=True))):
                raise ValueError("live workspace differs from the writer workspace")
            generation = response["generation"]
            allowed = set(response["allowed"])
            chat = response["chat"]
            statuses = response["statuses"]
            if type(statuses) is not dict or type(chat) is not bool or not text(generation, 64):
                raise ValueError("invalid live rights")
            disposition = response.get("operator")
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            generation, allowed, chat, statuses = None, set(), False, {}
    targets = _Targets(snapshot, history, generation)
    # Preserve the old writer's occurrence keys for inspection, but never grant its controls.
    refusal = capture.authority.retirement_error
    report = targets.report(set() if refusal else allowed, capture.active, chat, statuses, retired=bool(refusal))
    if refusal:
        report["generation"] = None
        report["recovery"] = str(refusal)
    if operator_nonce is not None:
        report["operator"] = targets.operator(operator_nonce, fingerprint, disposition)
    if snapshot.deadlines.reserved:
        from .views import _waits
        report['waits'] = _waits(snapshot)
    return report
