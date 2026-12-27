"""Read-only full-prefix checks for editing an active run."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import zip_longest
from types import MappingProxyType

from orchestrator.contracts.closed_program.program import strip_node_provenance, strip_provenance

from . import live_source
from .agent_sessions import resolve_agent_reference
from .agent_turns import predecessor_commit
from .live_interaction import checked_site, requires_management
from .machine import _checked_sites
from .rebase import Plan, PlanRefusal, compute_plan
from .replay import MissingCommit, ReachedEffect, discover_prefix
from .values import EvaluatedValue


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


def require_reuse(plan: Plan) -> None:
    """Only a proven full-prefix rebase can authorize a live switch."""
    if (plan.record != "rebased" or plan.program is None or plan.cut is not None or plan.cancelled
            or plan.retired or plan.unproven or plan.waiting or plan.asked_again or not isinstance(plan.reuse, Reuse)):
        raise PlanRefusal("live_edit_conflict", "live editing requires a complete retained prefix")


def preview_plan(capture, workspace, node, replacement, *, adapter=None, interactive=False):
    """Recheck the selected pinned graph and plan with its own IO, never dispatching."""
    try:
        preview = live_source.preview(capture, workspace, node, replacement)
        authority = replace(capture.authority, run_files=capture.files)
        plan = compute_plan(authority, preview.program, preview.inputs, workspace=workspace,
                            provider_io=preview.provider_io, full_reuse=True, adapter=adapter,
                            interactive=interactive)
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
        self.current = None
        self.attempts = {}
        self.failures = {}
        for entry in snapshot.entries:
            if entry.data["record"] == "started":
                self.attempts.setdefault(entry.data["identity"], []).append(entry.data["attempt"])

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
                    reached.lead_route, managed, exposed, reached.releases, reached.launch_workspace)
        if len(attempts) > 1:
            self.record("retry", identity, strip_node_provenance(reached.node), reached.operands)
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


def prove_reuse(authority, snapshot, planning, after, prefix, trace, costs):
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
    return Reuse(_digest(snapshot), snapshot.complete_bytes, MappingProxyType(trace.bindings), trace.open_scopes,
                 tuple(prefix.frontiers), future, costs, policy, trace.boundary)
