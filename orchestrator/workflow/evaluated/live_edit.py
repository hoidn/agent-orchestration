"""Full-prefix checks and writer-owned installation of an active run's source edit."""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from hmac import compare_digest
from itertools import zip_longest
import os
from queue import Empty
from time import monotonic
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import uuid4

from orchestrator.contracts.closed_program.program import strip_node_provenance, strip_provenance
from orchestrator.workflow.workspace_files import WorkspaceFiles

from . import live_source
from .agent_sessions import resolve_agent_reference
from .agent_turns import predecessor_commit
from .attempts import retained_attempts
from .live_interaction import checked_site, requires_management
from .machine import _checked_sites
from .rebase import Plan, PlanRefusal, compute_plan
from .replay import MissingCommit, ReachedEffect, discover_prefix
from .values import EvaluatedValue

if TYPE_CHECKING:
    from orchestrator.workflow_lisp.source_sites import EditOrigin
    from .live_control import _EditPeer


@dataclass(frozen=True)
class LeadBinding:
    reference: EvaluatedValue
    workspace: EvaluatedValue | None
    enclosing: tuple[str, ...]
    releases: frozenset[str]
    profile: str | None
    predecessor: str | None = None


@dataclass(frozen=True)
class Reuse:
    journal_digest: str
    journal_bytes: int
    bindings: Mapping[str, LeadBinding]
    open_scopes: tuple[str, ...]
    frontiers: tuple[ReachedEffect, ...]
    future_sites: tuple[tuple[str, str], ...]
    costs: tuple[tuple[str, float | None, str], ...]
    policy: bytes
    boundary: str | None
    next_dispatch: tuple[str, ...]
    pending_transition: bool


@dataclass(frozen=True)
class ReplayBoundary:
    admission: tuple | None
    open_scopes: tuple[str, ...]
    bindings: Mapping[str, LeadBinding]
    retained: frozenset[str]


def replay_boundary(authority, snapshot):
    trace = Trace(authority, snapshot)
    discover_prefix(authority, snapshot, trace=trace)
    retained = snapshot.active_commits.keys() | snapshot.deadlines.reserved.keys()
    return ReplayBoundary(trace.admission, trace.open_scopes, trace.bindings, frozenset(retained))


def require_reuse(plan: Plan) -> None:
    """Only a proven full-prefix rebase can authorize a live switch."""
    if (plan.record != "rebased" or plan.program is None or plan.cut is not None or plan.cancelled
            or plan.retired or plan.unproven or plan.waiting or plan.asked_again or not isinstance(plan.reuse, Reuse)):
        raise PlanRefusal("live_edit_conflict", "live editing requires a complete retained prefix")


def preview_plan(capture, workspace, node, replacement, *, adapter=None, interactive=False, forecast=False):
    """Recheck the selected pinned graph and plan with its own IO, never dispatching."""
    try:
        preview = live_source.preview(capture, workspace, node, replacement)
        authority = replace(capture.authority, run_files=capture.files)
        plan = compute_plan(authority, preview.program, preview.inputs, workspace=workspace,
                            provider_io=preview.provider_io, full_reuse=True, adapter=adapter,
                            interactive=interactive, forecast=forecast)
        if (plan.reuse.journal_bytes != capture.snapshot.complete_bytes
                or plan.reuse.journal_digest != _digest(capture.snapshot)):
            raise PlanRefusal("live_edit_stale", "the checked journal prefix changed during preview")
    except ValueError as exc:
        exc.uses = node.uses
        exc.checked_uses = node.checked_uses
        raise
    return preview, plan


def _digest(snapshot):
    return "sha256:" + sha256(snapshot.raw[:snapshot.complete_bytes]).hexdigest()


_CONFIRM_SECONDS = 60


@dataclass
class _Proposal:
    selection: str
    origin: EditOrigin
    replacement: bytes
    nonce: str
    peer: _EditPeer
    ticket: str
    reply: dict
    deadline: float | None = None
    proof: _Proof | None = None


@dataclass(frozen=True)
class _Proof:
    candidate: live_source.Preview
    plan: Plan
    token: str
    display: dict


class Hold:
    """One attached client's volatile proposal, advanced only by the run writer."""

    def __init__(self, listener):
        from .live_control import _run

        self.listener = listener
        self.coordinator = listener.coordinator
        self.writer = getattr(self.coordinator, "live", None)
        self.run_key = _run(listener.files)
        self.retiring = False
        self.proposal = None
        self.finished = None
        self.job: Future | None = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="edit-proof")

    def close(self):
        self._finish("cancelled")
        self.pool.shutdown(wait=False, cancel_futures=True)

    def pending(self):
        proposal = self.proposal
        if proposal is not None:
            if proposal.peer.disconnected() or self.coordinator.fatal is not None:
                self._finish("cancelled")
            elif proposal.deadline is not None and monotonic() >= proposal.deadline:
                self._finish("expired")
        return self.proposal is not None

    def _finish(self, state, **details):
        proposal, self.proposal = self.proposal, None
        if proposal is not None:
            if self.writer is not None and not self.retiring:
                self.writer.edit_frozen = False
            self.finished = proposal.peer, dict(nonce=proposal.nonce, state=state, **details)
            proposal.peer.retired.set()
        if self.job is not None:
            self.job.cancel()
            if self.job.done():
                self.job = None

    def submit(self, command, peer, snapshot):
        reply = dict(nonce=command.nonce)
        self.pending()
        if command.generation != self.listener.generation:
            return dict(reply, state="stale")
        if command.action == "hold":
            return self._begin(command, peer, snapshot)
        if self.finished is not None and self.finished[0] is peer and self.finished[1]["nonce"] == command.nonce:
            return self.finished[1]
        proposal = self.proposal
        if proposal is None or proposal.peer is not peer or proposal.nonce != command.nonce:
            return dict(reply, state="denied")
        if command.action == "cancel":
            self._finish("cancelled")
            return self.finished[1]
        if command.action == "confirm":
            return self._confirm(command.payload)
        if proposal.reply["state"] == "draining":
            return dict(proposal.reply, blockers=self._blockers(snapshot))
        return proposal.reply

    def _begin(self, command, peer, snapshot):
        reply = dict(nonce=command.nonce)
        if self.proposal is not None or (self.job is not None and not self.job.done()):
            return dict(reply, state="busy")
        if (not self.coordinator.context["chat"] or snapshot.terminal is not None
                or peer.disconnected() or snapshot.suspensions or self.coordinator.authority.source_bundle is None):
            return dict(reply, state="denied")
        try:
            origin = self._selected_origin(command.target, snapshot)
        except (ValueError, OSError, KeyError, TypeError, RecursionError):
            return dict(reply, state="stale")
        self.job = self.finished = None
        reply.update(state="draining", blockers=self._blockers(snapshot))
        self.proposal = _Proposal(command.target, origin, command.payload.encode(), command.nonce, peer, uuid4().hex, reply)
        if self.writer is not None:
            self.writer.edit_frozen = True
        return reply

    def _selected_origin(self, target, snapshot):
        from .live_sessions import _project_history, _select

        view = _project_history(self.coordinator.authority, snapshot, self.coordinator.context["workspace"],
                                active=True, status="running", edit_files=self.listener.files)
        return _select(view, target, "edit").edit_origin

    def _confirm(self, token):
        proposal = self.proposal
        if (proposal.reply["state"] != "preview" or proposal.proof is None
                or not compare_digest(proposal.proof.token, token)):
            self._finish("stale", code="live_edit_stale")
            return self.finished[1]
        proposal.reply = dict(nonce=proposal.nonce, state="confirming")
        self._start_proof(proposal)
        return proposal.reply

    def _blockers(self, snapshot):
        coordinator = self.coordinator
        return [name for name, active in (
            ("active attempts or retries", coordinator.serial_active or coordinator.active),
            ("admitted group", coordinator.items or coordinator.groups or coordinator.steps),
            ("service turns or deferred delivery", coordinator.services or coordinator.deferred),
            ("pending or unsettled attempts", snapshot.pending_starts or snapshot.unsettled_coordinators),
            ("host input", snapshot.suspensions),
            ("elapsed wait or monitor", coordinator.elapsed or coordinator.timers or _pending_timing(snapshot)),
            ("unsettled interaction", _pending_interaction(snapshot)),
        ) if active]

    def boundary(self):
        """Called before outer admission, while nested work is still allowed to drain."""
        coordinator = self.coordinator
        if coordinator.items:
            return
        while self.pending():
            if self.writer is not None:
                for agent, (scope, *_rest) in tuple(self.writer.routes.operators.items()):
                    self.writer.routes.expire_queued_operator(scope, agent)
            if coordinator.services:
                coordinator._pump(lambda: not self.pending() or not coordinator.services)
            else:
                self._hold_at_boundary(self.proposal)

    def _hold_at_boundary(self, proposal):
        proposal.reply = dict(nonce=proposal.nonce, state="checking")
        self._start_proof(proposal)

        def released():
            return self.proposal is not proposal or not self.pending()

        while not released():
            if self.job is not None and self.job.done():
                self._checked_proof(proposal)
            self.coordinator._pump(lambda: released() or (self.job is not None and self.job.done()))

    def _start_proof(self, proposal):
        self._schedule(self._build, proposal)

    def _schedule(self, work, *args):
        job = self.job = self.pool.submit(work, *args)
        job.add_done_callback(lambda _job: self.coordinator.queue.put_nowait(("wake", (), None)))
        return job

    def _build(self, proposal):
        from .live_control import _digest as wire_digest, _run
        from .live_protocol import bounded_json
        from .live_sessions import _inspection, _select

        coordinator = self.coordinator
        authority = coordinator.authority
        workspace = coordinator.context["workspace"]
        with _inspection(authority.run_root, workspace, edits=True) as (capture, view):
            base = capture.authority.source_bundle
            if (not capture.active or capture.prefix.halted or _run(capture.files) != self.run_key
                    or capture.authority.header != authority.header
                    or capture.authority.source_lineage != authority.source_lineage
                    or base is None or base.revision != authority.source_bundle.revision
                    or view.revision != authority.program.digest):
                raise PlanRefusal("live_edit_stale", "the checked writer or program changed")
            node = _select(view, proposal.selection, "edit")
            if node.edit_origin != proposal.origin:
                raise PlanRefusal("live_edit_stale", "the checked expression selection changed")
            initial = proposal.proof is None
            candidate, plan = preview_plan(capture, workspace, node, proposal.replacement,
                                           adapter=coordinator.adapter, interactive=coordinator.context["interactive"],
                                           forecast=initial)
            require_reuse(plan)
            token = "edit-" + wire_digest(
                self.listener.generation, self.run_key, proposal.nonce, proposal.ticket, proposal.selection,
                base.revision, candidate.bundle.revision, asdict(node.edit_origin), authority.program.digest,
                plan.reuse.journal_digest, plan.reuse.journal_bytes, sha256(proposal.replacement).hexdigest(),
                base.recipe_digest, sha256(plan.reuse.policy).hexdigest(), plan.token)
            if initial:
                display = _edit_display(node, candidate, plan, coordinator.context["site_classes"])
                reply = dict(nonce=proposal.nonce, state="preview", token=token, preview=display)
                if bounded_json(dict(reply, challenge="0" * 32)) is None:
                    raise PlanRefusal("live_edit_preview_too_large", "the checked preview exceeds the live message limit")
            else:
                display = proposal.proof.display
            return _Proof(candidate, plan, token, display)

    def _checked_proof(self, proposal):
        job, self.job = self.job, None
        try:
            proof = job.result()
            self._verify_boundary(proof)
            if proposal.proof is not None and proof.token != proposal.proof.token:
                raise PlanRefusal("live_edit_stale", "the confirmation proof changed")
        except Exception as exc:
            self._refuse(exc)
            self._deliver_result(proposal)
            return
        if not self.pending():
            return
        if proposal.proof is not None:
            self._install(proposal, proof)
            return
        proposal.proof = proof
        proposal.deadline = monotonic() + _CONFIRM_SECONDS
        proposal.reply = dict(nonce=proposal.nonce, state="preview", token=proof.token, preview=proof.display)

    def _verify_boundary(self, proof):
        from .live_control import _owns_lock

        coordinator = self.coordinator
        snapshot = coordinator._snapshot()
        reuse = proof.plan.reuse
        if (not _owns_lock(self.listener.files, os.getpid()) or snapshot.terminal is not None
                or snapshot.tail or snapshot.complete_bytes != reuse.journal_bytes
                or _digest(snapshot) != reuse.journal_digest or self._blockers(snapshot)):
            raise PlanRefusal("live_edit_stale", "the writer is outside the checked boundary")
        _verify_idle(coordinator, snapshot, reuse)

    def _deliver_result(self, proposal):
        from .live_control import _FRAME_TIMEOUT, monotonic as wire_time

        # Give the attached client one bounded exchange to read a definitive result before a terminal can win.
        deadline = wire_time() + _FRAME_TIMEOUT
        while not proposal.peer.disconnected() and wire_time() < deadline and self.coordinator.fatal is None:
            timeout = max(0, deadline - wire_time())
            if self.retiring:
                # No scheduler or journal reads through the superseded authority.
                try:
                    kind, args, reply = self.coordinator.queue.get(timeout=timeout)
                except Empty:
                    break
                if kind == "operator":
                    reply.set_result(self.listener.handle(*args))
            else:
                self.coordinator._pump(proposal.peer.disconnected, limit=timeout)

    def _install(self, proposal, proof):
        from .rebase import accept_plan
        from .runtime import RevisionChanged

        coordinator, candidate = self.coordinator, proof.candidate
        try:
            authority = accept_plan(coordinator.authority, candidate.program, candidate.inputs, proof.plan.token,
                workspace=coordinator.context["workspace"], provider_io=candidate.provider_io,
                adapter=coordinator.adapter, interactive=coordinator.context["interactive"],
                source_bundle=candidate.bundle, read_proof=lambda check: self._read_acceptance(proposal, proof, check),
                before_write=lambda plan: self._before_write(proposal, proof, plan))
        except CancelledError:
            return
        except Exception as exc:
            self.retiring = bool(getattr(exc, "change_in_force", None))
            self._refuse(exc)
            self._deliver_result(proposal)
            if self.retiring:
                raise RevisionChanged(error=exc) from exc
            return
        self.retiring = True
        self._finish("applied", revision=candidate.bundle.revision, program=authority.program.digest,
                     retained=len(proof.plan.kept))
        self._deliver_result(proposal)
        nonces = None if self.writer is None else self.writer.routes.operator_nonces
        raise RevisionChanged(authority, prefix_digest=proof.plan.reuse.journal_digest,
                              decisions=self.listener.decisions, operator_nonces=nonces)

    def _refuse(self, exc):
        self._finish("refused", code=getattr(exc, "code", "live_edit_conflict"), detail=str(exc)[:4000],
                     identity=(getattr(exc, "identity", None) or "")[:3000],
                     uses=list(getattr(exc, "uses", ()))[:64], change_in_force=getattr(exc, "change_in_force", None))

    def _read_acceptance(self, proposal, proof, compute):
        from .live_control import _run

        def check():
            with closing(WorkspaceFiles(self.coordinator.authority.run_root)) as files:
                if _run(files) != self.run_key:
                    raise PlanRefusal("live_edit_stale", "the retained run directory changed")
                plan = compute(files)
                if self.proposal is not proposal:
                    raise CancelledError()
                self._check_build(proof, files)
                return plan

        job = self._schedule(check)

        def released():
            return self.proposal is not proposal or not self.pending()

        while not released() and not job.done():
            self.coordinator._pump(lambda: released() or job.done())
        if released():
            raise CancelledError()
        self.job = None
        return job.result()

    def _check_build(self, proof, files):
        from orchestrator.cli.commands.evaluated import _checked_inputs, _resume_build_request
        from .authority import frozen_closure_baseline, load_run_authority
        from .interpreters import check_command_interpreter

        authority = self.coordinator.authority
        workspace = self.coordinator.context["workspace"]
        current = load_run_authority(authority.run_root, run_files=files)
        if current != authority or current.source_bundle != authority.source_bundle:
            raise PlanRefusal("live_edit_stale", "the checked authority changed before publication")
        candidate = proof.candidate
        request = _resume_build_request(authority.header, workspace, files)
        built = live_source.rebuild(request, candidate.bundle)
        _checked_inputs(built.program, authority.header, workspace, files)
        if (built.program.digest != candidate.program.digest or built.provider_io.bind(built.program) != candidate.provider_io
                or frozen_closure_baseline(built.program, workspace) != authority.header.get("frozen_closures")
                or any(check_command_interpreter(pin) for pin in authority.header["interpreters"].values())):
            raise PlanRefusal("live_edit_stale", "the checked build or its external inputs changed")

    def _before_write(self, proposal, proof, plan):
        for _ in range(self.coordinator.queue.qsize()):
            self.coordinator._service(self.coordinator.queue.get_nowait())
        if self.proposal is not proposal or not self.pending():
            raise CancelledError()
        self._verify_boundary(replace(proof, plan=plan))
        expected = proof.plan.reuse
        if ((plan.reuse.journal_digest, plan.reuse.bindings, plan.reuse.policy, plan.runs_first)
                != (expected.journal_digest, expected.bindings, expected.policy, proof.plan.runs_first)):
            raise PlanRefusal("live_edit_stale", "the checked preview or owner changed before publication")
        if not self.pending():
            raise CancelledError()
        live_source.store_edit_index(self.listener.files, proof.candidate.index)


def _verify_idle(coordinator, snapshot, reuse):
    writer = getattr(coordinator, "live", None)
    if writer is None and not reuse.open_scopes:
        return
    scopes = () if writer is None else tuple(reversed(tuple(writer.scopes)))
    if (scopes != reuse.open_scopes or writer.closing or writer.channels or writer.controls
            or writer.routes.operators or writer.routes.uncertain):
        raise PlanRefusal("live_edit_stale", "the live lead stack or native obligations changed")
    for index, scope in enumerate(scopes):
        binding = reuse.bindings[scope]
        reference = writer.scopes[scope]
        agent = reference.json_value()["identity"]
        previous = predecessor_commit(snapshot, agent)
        actual = LeadBinding(reference, writer.agent_workspaces[agent], scopes[index + 1:],
                             coordinator.scope_releases[scope], snapshot.live.profiles[agent],
                             None if previous is None else previous.data["identity"])
        if binding != actual:
            raise PlanRefusal("live_edit_stale", "the live lead differs from its replayed binding", scope)


def _pending_timing(snapshot):
    deadlines = snapshot.deadlines
    return (deadlines.pending or deadlines.reserved.keys() - deadlines.decided.keys()
            or any(timer.closed is None or timer.active for timer in deadlines.timers.values()))


def _pending_interaction(snapshot):
    live = snapshot.live
    return (live.turns.keys() - live.outcomes.keys() or live.turns.keys() - live.closes.keys()
            or any(action.disposition not in {"acknowledged", "rejected", "expired"}
                   for action in live.actions.values()))


def _edit_display(node, candidate, plan, base_sites):
    reuse = plan.reuse
    row = node.edit_origin
    return dict(file=row.file, owner=row.owner, start=row.start, end=row.end,
                before=node.selected_bytes.decode(), after=candidate.index.slice(candidate.row).decode(),
                program=candidate.program.digest, revision=candidate.bundle.revision,
                uses=[asdict(use) for use in candidate.index.uses(candidate.row)],
                old_uses=[asdict(use) for use in node.checked_uses], retained_uses=list(node.uses),
                kept=[(entry.data["identity"], entry.data["attempt"]) for entry in plan.kept],
                next=list(reuse.next_dispatch), next_pending=reuse.pending_transition,
                future=reuse.future_sites, costs=reuse.costs,
                new_sites=[(site, kind) for site, kind in reuse.future_sites if base_sites.get(site) != kind],
                leads=[(scope, reuse.bindings[scope].predecessor, reuse.bindings[scope].profile) for scope in reuse.open_scopes],
                policy=sha256(reuse.policy).hexdigest())


class Trace:
    """Deterministic machine positions, including scope exits and drained groups."""

    def __init__(self, authority, snapshot, *, adapter=None):
        self.snapshot = snapshot
        self.adapter = adapter
        program = replace(authority.program, tree=strip_provenance(authority.program.tree))
        self.sites, _, self.timing = _checked_sites(program)
        self.checked = snapshot.lineage.tables[-1].authority
        if self.checked.revision != authority.program.digest:
            raise PlanRefusal("memo_inconsistent", "replay authority differs from the checked revision")
        self.events = []
        self.bindings = {}
        self.boundary = None
        self.boundary_route = None
        self.admission = None
        self.current = None
        self.attempts = retained_attempts(snapshot)
        self.failures = {}

    @staticmethod
    def refuse(identity, detail):
        raise PlanRefusal("live_edit_conflict", f"{identity}: {detail}", identity)

    def record(self, kind, identity, *evidence):
        self.current = identity
        self.events.append((kind, identity, evidence))

    def predicate(self, reached):
        from .timing import predicate

        _, descriptor, _ = predicate(self.checked, reached.identity)
        loop, _ = self.timing[descriptor.snapshot]
        guard = {key: value for key, value in loop["guard"].items() if key != "body_digest"}
        self.record("predicate", reached.identity, reached.releases, guard, self.sites[checked_site(reached.identity)])

    def effect(self, reached):
        identity = reached.identity
        site = checked_site(identity)
        attempts = self.attempts[identity]
        managed = requires_management(self.checked, lambda: self.snapshot.live.profiles, reached.node, identity,
                                      reached.operands, reached.lead_route, qualified=True)
        exposed = site in self.checked.exposed
        self.record("effect", identity, tuple(attempts), reached.commit.data["attempt"], reached.owner,
                    reached.lead_route, managed, exposed, reached.releases, reached.launch_workspace,
                    strip_node_provenance(reached.node), reached.operands)
        if managed != ((identity, reached.commit.data["attempt"]) in self.snapshot.live.turns):
            self.refuse(identity, "managed admission differs from the recorded attempt")

    def failed(self, key, reached, start, outcome):
        if outcome.data["record"] != "failed" or key in self.snapshot.live.bindings:
            self.refuse(key[0], "managed failure lacks a non-dispatched outcome")
        self.failures[key] = reached, start, outcome
        self.record("failed", key[0], key[1], strip_node_provenance(reached.node), reached.operands,
                    reached.lead_route, reached.releases, reached.launch_workspace)

    def check_failure_receipts(self, authority):
        from .agent_guards import _receipt, _receipt_disagreement

        for key, (_, start, outcome) in self.failures.items():
            row = self.snapshot.live.turns[key].data
            receipt = _receipt(authority.run_files, start.data)
            if (receipt is None or receipt.completion != "not_dispatched"
                    or (receipt.run_id, receipt.agent, receipt.predecessor) != (
                        row["run"], row["agent"], row["predecessor"])
                    or _receipt_disagreement(authority.run_files, start.data, outcome.data, receipt)):
                self.refuse(key[0], "managed failure lacks an exact non-dispatch receipt")

    def check_profile(self, node, resolved, key):
        reservation = self.snapshot.live.turns.get(key)
        if reservation is None:
            return
        row = reservation.data
        agent = row["agent"]
        restricted = agent is not None and any(
            checked_site(agent) in candidates for candidates in self.checked.scope_allocations.values())
        self._check_adapter(key[0], node, resolved, row.get("profile"), restricted)

    def _check_adapter(self, identity, node, resolved, profile, restricted):
        select = getattr(self.adapter, "checked_profile", None)
        if not select or not profile:
            self.refuse(identity, "managed attempt lacks a checked profile")
        self.adapter.preflight(node=node, resolved=resolved)
        if select(node, resolved, restricted=restricted) != profile:
            self.refuse(identity, "candidate adapter differs from the pinned profile")

    def enter(self, scope, reference, owner, machine, workspaces):
        if scope in self.bindings:
            self.refuse(scope, "scope entered twice")
        site = checked_site(scope)
        node = self.sites[site]
        agent = reference.json_value()["identity"]
        entry = self.snapshot.live.scopes[scope]
        binding = LeadBinding(reference, workspaces[agent], machine.lead_route, machine.releases,
                              entry.data.get("profile"))
        self.bindings[scope] = binding
        declaration = {key: value for key, value in node.items() if key != "body"}
        services = tuple(self.sites[site + " / " + kind + "[*]"]
                         for kind in ("responder", "operator"))
        self.record("entered", scope, owner, declaration, services, self.checked.scope_allocations[site], binding)

    def group(self, evaluate, machine, node, environment, owner, activation, loops):
        before = len(self.events)
        identity = machine._identity((*activation, node["label"]))
        try:
            result = evaluate(machine, node, environment, owner, activation, loops)
        except MissingCommit:
            if len(self.events) != before:
                self.refuse(identity, "a group containing retained work has not drained")
            self.admission = machine._group_admission(node, activation, loops)
            raise
        if len(self.events) != before:
            self.events.insert(before, ("group", identity, (owner, loops, node["k"])))
            self.record("joined", identity, result)
        return result

    def check_reach(self, prefix):
        """Report the first old site left behind, ordered by journal offset."""
        reached = {item.identity for item in prefix.commits}
        closed = {identity for kind, identity, _ in self.events if kind == "closed"}
        missing = [entry for scope, entry in self.snapshot.live.scopes.items() if scope not in self.bindings]
        missing.extend(entry for scope, entry in self.snapshot.live.scope_closes.items() if scope not in closed)
        services = {key[0] for key, turn in self.snapshot.live.turns.items() if turn.data["anchor"] is not None}
        missing.extend(entry for identity, entry in self.snapshot.active_commits.items()
                       if identity not in reached and identity not in services)
        if missing:
            row = min(missing, key=lambda entry: entry.offset).data
            self.refuse(row.get("scope") or row["identity"], "retained history is unreachable")

    def finish(self, prefix, cursor):
        if prefix.fault is not None:
            raise prefix.fault
        retained = {(item.identity, item.commit.data["attempt"]) for item in prefix.commits}
        for entry in self.snapshot.active_commits.values():
            row = entry.data
            if (row["identity"], row["attempt"]) not in retained:
                self.refuse(row["identity"], "committed attempt was not proven")
        for scope, binding in self.bindings.items():
            agent = binding.reference.json_value()["identity"]
            previous = predecessor_commit(self.snapshot, agent)
            head = previous.data["identity"] if previous is not None else None
            if cursor.get(agent) != head:
                self.refuse(scope, "lead predecessor differs from committed history")
            self.bindings[scope] = replace(binding, predecessor=head)
        self._check_turns(prefix)
        self._check_open(prefix)

    def _check_turns(self, prefix):
        effects = {(item.identity, attempt): item for item in prefix.commits
                   for attempt in self._reached_attempts(item)}
        effects.update((key, failed[0]) for key, failed in self.failures.items())
        for key, reservation in self.snapshot.live.turns.items():
            row = reservation.data
            reached = effects.get(key)
            if reached is None or key[1] not in self.attempts.get(key[0], ()):
                self.refuse(key[0], "managed attempt has no exact reached start or outcome")
            if row["anchor"] is None:
                self._check_route(reached.lead_route, key, row["agent"])
            else:
                self._check_service_route(key, row)

    def _reached_attempts(self, reached):
        if reached.node.get("service"):
            return (reached.commit.data["attempt"],)
        return self.attempts[reached.identity]

    def _check_service_route(self, key, row):
        anchor = row["anchor"]
        scope = anchor["scope"]
        if "turn" in anchor:
            target = anchor["turn"]
            parent = target["activation"], target["attempt"]
            route = self.snapshot.live.routes[parent]
            generation = anchor["generation"]
            if generation >= len(route) or route[generation] != scope:
                self.refuse(key[0], "service does not follow its requesting generation")
            if self.snapshot.live.routes[key] != route[generation + 1:]:
                self.refuse(key[0], "service route differs from the requesting route")
        else:
            self._check_route(self.bindings[scope].enclosing, key, row["agent"])

    def _check_route(self, enclosing, key, agent):
        seen = {agent}
        route = []
        for scope in enclosing:
            owner = self.bindings[scope].reference.json_value()["identity"]
            if owner not in seen:
                route.append(scope)
                seen.add(owner)
        if tuple(route) != self.snapshot.live.routes[key]:
            self.refuse(key[0], "replayed route differs from recorded route")

    def _check_open(self, prefix):
        opened = self.snapshot.live.scopes.keys() - self.snapshot.live.scope_closes.keys()
        self.open_scopes = tuple(reversed([scope for scope in self.bindings if scope in opened]))
        if not opened:
            return
        routes = {item.lead_route for item in prefix.frontiers}
        if self.boundary_route is not None and not routes:
            routes.add(self.boundary_route)
        if routes != {self.open_scopes}:
            self.refuse(self.open_scopes[0], "open scope does not enclose the replay boundary")


def compare_traces(old, fresh):
    """Compare only retained events, allowing the next admission to change."""
    for before, after in zip_longest(old.events, fresh.events):
        if before != after:
            identity = (before or after)[1]
            Trace.refuse(identity, "retained position, declaration or binding changed")
    if old.open_scopes != fresh.open_scopes:
        Trace.refuse((old.open_scopes or fresh.open_scopes)[0], "idle lead stack changed")


def prove_source_switch(authority, entry, before, after):
    """Check each complete switch on the retained prefix, using its two adjacent programs."""
    from .memo_reducer import _inconsistent

    previous, end = authority.earlier[len(before.lineage.record_offsets)]
    program = authority.program_at(entry.offset)
    if authority.confined or end != entry.offset or program.digest != entry.data["program_digest"]:
        raise _inconsistent("source switch differs from the verified program ancestry")
    original = replace(authority, program=previous)
    current = replace(authority, program=program)
    try:
        live_source.check_program_transition(previous, program)
        old, fresh = Trace(original, before), Trace(current, after)
        discover_prefix(original, before, trace=old)
        discover_prefix(current, after, trace=fresh)
        compare_traces(old, fresh)
    except (ValueError, RuntimeError) as exc:
        raise _inconsistent(f"invalid source switch: {exc}") from exc


def _forecast_prefix(planning, after, prefix, inputs, provider_io):
    # The proof stops before an unrecorded scope transition, even in a parallel branch.
    try:
        return discover_prefix(planning, after, inputs=inputs, provider_io=provider_io, forecast=True)
    except (ValueError, OSError):
        return prefix


def prove_reuse(authority, snapshot, planning, after, prefix, trace, costs, *, inputs, provider_io, forecast):
    """Compare adjacent programs on the same work and check the actual transport."""
    original = Trace(authority, snapshot)
    discover_prefix(authority, snapshot, trace=original)
    compare_traces(original, trace)
    trace.check_failure_receipts(authority)
    for scope, binding in trace.bindings.items():
        agent = resolve_agent_reference(after, binding.reference.json_value(), run_id=authority.header["run_id"])
        node = trace.sites[checked_site(scope)]
        trace._check_adapter(scope, node, agent, binding.profile, True)
    policy = live_source._execution_policy(planning.program)
    if policy != live_source._execution_policy(authority.program):
        raise PlanRefusal("live_edit_conflict", "candidate changes the checked execution policy")
    reached = snapshot.active_commits.keys() | snapshot.live.scopes.keys()
    future = tuple((site, kind) for site, kind in after.lineage.tables[-1].items() if site not in reached)
    display = prefix
    if forecast and prefix.pending_transition:
        display = _forecast_prefix(planning, after, prefix, inputs, provider_io)
    return Reuse(_digest(snapshot), snapshot.complete_bytes, MappingProxyType(trace.bindings), trace.open_scopes,
                 tuple(prefix.frontiers), future, costs, policy, trace.boundary,
                 tuple(item.identity for item in display.frontiers), display.pending_transition or display.fault is not None)
