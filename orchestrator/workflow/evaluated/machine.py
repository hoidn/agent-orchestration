"""Structured evaluation of checked workflow-lisp programs."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
import re
from typing import Any

from orchestrator.workflow.pure_expr import coerce_pure_value
from orchestrator.workflow.evaluated.provider_io import ProviderIOActivation, ProviderIOContext, WorkflowIOReader
from orchestrator.contracts.closed_program.check_live import LiveReach, _AgentOwnership, is_named_group
from orchestrator.contracts.closed_program.program import ClosedProgram
from orchestrator.contracts.closed_program.sites import _ast_nodes, _effect_value_children
from orchestrator.contracts.closed_program.targets import requires_operator_generation

from .calls import call_environment, call_result
from .live_interaction import LiveSiteClasses, SiteAuthority, checked_site
from .values import (
    BindingEvaluator,
    EvaluatedValue,
    EvaluatedValueError,
    LexicalEnvironment,
    coerce_evaluated_value,
    evaluate_closed_value,
)


EffectHandler = Callable[
    [Mapping[str, Any], tuple[EvaluatedValue, ...], str, str, WorkflowIOReader | None],
    EvaluatedValue,
]
_LoopActivation = tuple[str, int]


def has_timing(program):
    return any("guard" in node or is_named_group(node) and any("timer" in row for row in node["branches"])
        for body in LiveReach(program.tree).all_bodies() for node in _ast_nodes(body))


def has_timers(program):
    return any("timer" in node for node, _ in _checked_sites(program)[2].values())


def site_nodes(program: ClosedProgram) -> dict[str, Mapping[str, Any]]:
    """Map checked effect nodes through their statically checked call frames."""
    return _checked_sites(program)[0]


def _checked_sites(program: ClosedProgram):
    tree = program.tree
    definitions = tree["definitions"]
    sites: dict[str, Mapping[str, Any]] = {}
    branches: set[str] = set()
    timing = {}

    def visit(body: Mapping[str, Any], activation: tuple[str, ...]) -> None:
        nodes = tuple(_ast_nodes(body))
        for node in nodes:
            if is_named_group(node):
                branches.update(" / ".join((*activation, branch["site"])) for branch in node["branches"])
            _project_timing(node, activation, timing)
            for site in _projected_nodes(node):
                identity = " / ".join((*activation, site["site"]))
                previous = sites.setdefault(identity, site)
                if previous["class"] != site["class"]:
                    raise ValueError(f"checked effect identity has conflicting classes: {identity}")

        for node in nodes:
            if node.get("k") != "call":
                continue
            callee = node["callee"]
            frame = node.get("frame")
            call_activation = activation
            if frame is not None:
                call_activation = (*activation, *frame.split(" / "))
            visit(definitions[callee]["body"], call_activation)

    entry = tree["entry"]
    visit(tree["body"], (entry,))
    return sites, branches, timing


def _project_timing(node, activation, timing):
    if "guard" in node:
        guard = node["guard"]
        timing[" / ".join((*activation, guard["snapshot_site"]))] = (node, activation)
    if is_named_group(node):
        for branch in node["branches"]:
            if "timer" in branch:
                timing[" / ".join((*activation, branch["site"]))] = (branch, activation)


def _projected_nodes(node: Mapping[str, Any]):
    if node["k"] == "perform":
        yield node
    elif node["k"] == "lead-scope":
        yield {**node, "class": "lead_scope"}
        for kind in ("responder", "operator"):
            yield {"k": "lead-service", "class": "agent_turn", "site": node[f"{kind}_site"],
                   "scope": node["site"], "service": kind, "agent": node["agent"], "origins": node["origins"]}


class _ScopeAllocations(_AgentOwnership):
    def __init__(self, program: ClosedProgram) -> None:
        super().__init__(LiveReach(program.tree), None)
        self.activation = (program.tree["entry"],)
        self.sites: dict[str, frozenset[str]] = {}
        self.turns: dict[str, frozenset[str]] = {}
        self.body(program.tree["body"], {}, set())

    def _callee(self, node, definition, args, uses):
        previous = self.activation
        if "frame" in node:
            self.activation = (*previous, node["frame"])
        try:
            return super()._callee(node, definition, args, uses)
        finally:
            self.activation = previous

    def _allocate(self, node):
        return " / ".join((*self.activation, node["site"]))

    def _perform(self, node, env, uses):
        if node["class"] != "agent_turn":
            return super()._perform(node, env, uses)
        identity = " / ".join((*self.activation, node["site"]))
        bindings = self.value(node["agent"], env, uses)
        self.turns[identity] = frozenset(token for path, token in bindings if not path)
        uses.update(self.turns[identity])
        return set()

    def _lead(self, node, bindings, uses):
        identity = " / ".join((*self.activation, node["site"]))
        self.sites[identity] = frozenset(token for path, token in bindings if not path)


def site_classes(program: ClosedProgram) -> dict[str, str]:
    """Project classes from the same checked effect and scope identity traversal."""
    nodes, branches, timing = _checked_sites(program)
    scopes = {identity: tuple(node["origins"]) for identity, node in nodes.items() if node["k"] == "lead-scope"}
    managed = frozenset(identity for identity, node in nodes.items()
                        if node["class"] in {"provider", "agent_turn"}
                        and (node.get("timing_role") == "predicate"
                             or any(identity.startswith(f"{branch} / ") for branch in branches)))
    allocations = _ScopeAllocations(program) if scopes or timing else None
    authority = SiteAuthority(
        program.digest,
        frozenset(identity for identity, node in nodes.items() if node.get("expose")),
        scopes,
        managed,
        allocations.sites if scopes else {},
        timing_sites=_deadlines(timing, allocations),
        timers=_timers(timing, allocations),
        operator_generation=requires_operator_generation(program.tree["target"]),
    )
    return LiveSiteClasses({identity: node["class"] for identity, node in nodes.items()}, authority)


def _timers(timing, allocations):
    from .timing import TimerSite

    result = {}
    for site, (branch, activation) in timing.items():
        if "timer" not in branch:
            continue
        timer = branch["timer"]
        prefix = " / ".join(activation) + " / "
        monitors = []
        checker = None
        for node in _ast_nodes(branch["body"]):
            if node.get("timing_role") == "monitor":
                turn = prefix + node["site"]
                (agent,) = allocations.turns[turn]
                monitors.append((turn, agent))
                if "slash_command" in node["prompt"]:
                    checker = turn
        target = prefix + timer["source_turn"] if "source_turn" in timer else None
        result[site] = TimerSite(prefix + timer["source_site"], target, tuple(monitors),
                                 timer["interval_ms"], timer["max_visits"], timer.get("command"), checker)
    return result


def _deadlines(timing, allocations):
    from .timing import DeadlineSite

    result = {}
    for snapshot, (node, activation) in timing.items():
        if "guard" not in node:
            continue
        guard = node["guard"]
        turn = node["body"]["value"]
        predicate = " / ".join((*activation, turn["site"]))
        (agent,) = allocations.turns[predicate]
        site = " / ".join((*activation, guard["deadline_site"]))
        result[site] = DeadlineSite(predicate, guard["interval_ms"], node["budget"]["v"], snapshot, agent)
    return result


class _ControlTransfer(Exception):
    def __init__(
        self, kind: str, target: str | None, values: tuple[EvaluatedValue, ...],
        selection_dependencies: frozenset[str] = frozenset(),
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.target = target
        self.values = values
        self.selection_dependencies = selection_dependencies


_MAP_CAP_CODE = "list_map_effect_cap_exceeded"


def _exhaustion_message(code: str, budget: int, state: EvaluatedValue) -> str:
    """What exhausted the loop; a serial `list/map-effect` says which bound its list passed."""
    if code != _MAP_CAP_CODE:
        return "bounded loop exhausted without a result"
    if budget < 1:
        return f"`list/map-effect` `:max` evaluated to {budget}, which is below 1"
    length = budget + len(state.value["remaining"])
    return (f"`list/map-effect` list has {length} items, more than its `:max` of {budget}; "
            f"the first {budget} ran")


@dataclass(frozen=True)
class _Machine:
    program: ClosedProgram
    effect_handler: EffectHandler | None
    run_id: str | None
    provider_io: ProviderIOContext | None
    io_activation: ProviderIOActivation | None
    print_sink: Any = None
    launch_workspace: EvaluatedValue | None = None
    lead_route: tuple[str, ...] = ()
    releases: frozenset[str] = frozenset()
    predicates: frozenset[str] = frozenset()

    def evaluate(self, inputs: Mapping[str, Any]) -> EvaluatedValue:
        if has_timing(self.program):
            if not hasattr(self.effect_handler, "decision") or (
                    has_timers(self.program) and not hasattr(self.effect_handler, "parallel_group")):
                raise EvaluatedValueError("timing_runtime_unavailable", "timing requires a qualified writer")
            predicates = frozenset(identity for identity, node in site_nodes(self.program).items()
                                   if node.get("timing_role") == "predicate")
            self = replace(self, predicates=predicates)
        entry = self.program.tree
        environment = self._input_environment(entry, inputs)
        result = self._body(
            entry["body"], environment, entry["entry"], (entry["entry"],), ()
        )
        return self._coerce_result(result, entry["result"], entry["body"])

    def _input_environment(
        self, entry: Mapping[str, Any], inputs: Mapping[str, Any]
    ) -> LexicalEnvironment:
        if not isinstance(inputs, Mapping):
            raise TypeError("program inputs must be a mapping")
        params = dict(entry["params"])
        defaults = dict(entry.get("defaults", {}))
        unknown = set(inputs) - set(params)
        missing = set(params) - set(inputs) - set(defaults)
        if unknown or missing:
            raise EvaluatedValueError(
                "closed_input_names",
                f"input names differ from the entry signature (unknown={sorted(unknown)!r}, missing={sorted(missing)!r})",
            )
        supplied = {**defaults, **inputs}
        values = {
            name: self._coerce_result(
                value
                if isinstance(value, EvaluatedValue)
                else coerce_evaluated_value(value, params[name], context=f"input {name}"),
                params[name],
                entry,
            )
            for name, value in supplied.items()
        }
        return LexicalEnvironment(values, run_id=self.run_id, print_sink=self.print_sink)

    def _body(
        self,
        node: Mapping[str, Any],
        environment: LexicalEnvironment,
        owner: str,
        activation: tuple[str, ...],
        loops: tuple[_LoopActivation, ...],
    ) -> EvaluatedValue:
        evaluator = {
            "let": self._let,
            "halt": self._halt,
            "if": self._if,
            "case": self._case,
            "join": self._join,
            "jump": self._jump,
            "loop": self._loop,
            "continue": self._continue,
            "done": self._done,
            "par-map": self._par_map,
            "par-group": self._par_group,
            "lead-scope": self._lead_scope,
        }.get(node.get("k"))
        if evaluator is None:
            raise self._error("closed_body_kind", f"unsupported body kind {node.get('k')!r}", node)
        return evaluator(node, environment, owner, activation, loops)

    def _par_group(self, node, environment, owner, activation, loops):
        handler = getattr(self.effect_handler, "parallel_group", None)
        if handler is None:
            raise self._error("closed_body_kind", "unsupported body kind 'par-group'", node)
        return handler(self, node, environment, owner, activation, loops)

    def _lead_scope(self, node, environment, owner, activation, loops):
        handler = getattr(self.effect_handler, "lead_scope", None)
        if handler is None:
            raise self._error("live_runtime_unavailable", "lead scope requires a managed writer", node)
        return handler(self, node, environment, owner, activation, loops)

    @staticmethod
    def _group_admission(node, activation, loops):
        # Switch re-entry and execution share the same checked tree in this process.
        return "group", id(node), activation, loops

    def _lead_binding(self, node, environment, owner, activation, loops):
        site = self._instantiate(node["site"], loops)
        scope = self._identity((*activation, *self._segments(site)))
        return scope, self._value(node["agent"], environment, owner, activation, loops)

    def _branch_workspace(self, branch, environment, owner, activation, loops):
        value = branch["workspace"]
        return self.launch_workspace if value is None else self._value(value, environment, owner, activation, loops)

    def _named_join(self, node, environment, owner, activation, loops, results):
        dependencies = frozenset(d for value in results if not self._branch_guarded(value) for d in value.dependencies)
        for branch, value in zip(node["branches"], results, strict=True):
            environment = environment.extend(branch["name"], value)
        result = self._body(node["join"], environment, owner, activation, loops)
        return self._add_dependencies(result, dependencies)

    def _branch_guarded(self, value):
        return self.predicates and any(checked_site(d) in self.predicates for d in value.dependencies - self.releases)

    def _par_map(self, node, environment, owner, activation, loops):
        handler = getattr(self.effect_handler, "parallel_map", None)
        if handler is None:
            raise self._error("closed_body_kind", "unsupported body kind 'par-map'", node)
        return handler(self, node, environment, owner, activation, loops)

    def _parallel_source(self, node, environment, owner, activation, loops):
        source = self._value(node["source"], environment, owner, activation, loops)
        if len(source.value) > node["max"]:
            raise self._error("list_map_effect_cap_exceeded",
                f"parallel map length {len(source.value)} exceeds limit {node['max']}", node)
        return source

    def _parallel_item(self, node, environment, owner, activation, loops, index, item, source):
        value = coerce_evaluated_value(item, node["item_type"], dependencies=source.dependencies)
        local = environment.extend(node["binder"], value)
        if "index" in node:
            local = local.extend(
                node["index"],
                coerce_evaluated_value(index, {"kind": "primitive", "name": "Int"}),
            )
        workspace = self._value(node["workspace"], local, owner, activation, loops)
        return local, self._add_dependencies(workspace, source.dependencies)

    def _let(self, node, environment, owner, activation, loops):
        value = self._bound(node["value"], environment, owner, activation, loops)
        return self._body(
            node["body"], environment.extend(node["name"], value), owner, activation, loops
        )

    def _halt(self, node, environment, owner, activation, loops):
        return self._value(node["value"], environment, owner, activation, loops)

    def _if(self, node, environment, owner, activation, loops):
        condition = self._value(node["cond"], environment, owner, activation, loops)
        selected = self._strict_bool(condition, node["cond"])
        branch = node["then"] if selected else node["else"]
        return self._selected(
            condition.dependencies,
            lambda: self._body(branch, environment, owner, activation, loops),
        )

    def _case(self, node, environment, owner, activation, loops):
        subject = self._value(node["subject"], environment, owner, activation, loops)
        selected = subject.value.get("variant") if isinstance(subject.value, Mapping) else None
        arm = next((row for row in node["arms"] if row["variant"] == selected), None)
        if arm is None:
            raise self._error("closed_case_variant", f"no arm for variant {selected!r}", node)
        descriptor = self._variant_descriptor(subject.descriptor, selected)
        bound = self._coerce_result(subject, descriptor, arm)
        local = environment.extend(arm["bind"], bound)
        return self._selected(
            subject.dependencies,
            lambda: self._body(arm["body"], local, owner, activation, loops),
        )

    def _selected(self, dependencies, evaluate):
        try:
            result = evaluate()
        except _ControlTransfer as transfer:
            raise _ControlTransfer(
                transfer.kind,
                transfer.target,
                tuple(self._add_dependencies(value, dependencies) for value in transfer.values),
                transfer.selection_dependencies | dependencies,
            ) from transfer
        return self._add_dependencies(result, dependencies)

    def _join(self, node, environment, owner, activation, loops):
        try:
            joined = self._body(node["body"], environment, owner, activation, loops)
        except _ControlTransfer as transfer:
            if transfer.kind != "jump" or transfer.target != node["name"]:
                raise
            if len(transfer.values) != 1:
                raise self._error("join_arity", "join expects one result value", node)
            (joined,) = transfer.values
        joined = self._coerce_result(joined, node["result"], node)
        parameter = node["params"][0][0]
        continuation = environment.extend(parameter, joined)
        return self._body(node["cont"], continuation, owner, activation, loops)

    def _jump(self, node, environment, owner, activation, loops):
        values = tuple(
            self._value(argument, environment, owner, activation, loops)
            for argument in node["args"]
        )
        raise _ControlTransfer("jump", node["join"], values)

    def _loop(self, node, environment, owner, activation, loops):
        budget_value = self._value(node["budget"], environment, owner, activation, loops)
        initial = self._value(node["init"], environment, owner, activation, loops)
        try:
            budget = coerce_pure_value(
                budget_value.value, {"kind": "primitive", "name": "Int"}, context="loop budget"
            )
        except (TypeError, ValueError) as exc:
            raise self._error("loop_budget_invalid", str(exc), node["budget"]) from exc
        state = self._coerce_result(initial, node["state_type"], node["init"])
        if budget < 1 and node.get("code") == _MAP_CAP_CODE and not state.value["remaining"]:
            budget = 1  # a serial map over an empty list needs no item: its one round finds the list empty
        # Choices select the eventual loop result even when it does not read state.
        selection_dependencies = budget_value.dependencies
        for ordinal in range(1, max(0, budget) + 1):
            local = environment.extend(node["param"], state)
            if "index" in node:
                local = local.extend(
                    node["index"],
                    coerce_evaluated_value(
                        ordinal - 1,
                        {"kind": "primitive", "name": "Int"},
                        context="command loop index",
                    ),
                )
            active = (*loops, (node["name"], ordinal))
            try:
                if "guard" in node:
                    self._guard_iteration(node, local, owner, activation, active, ordinal < budget)
                else:
                    self._body(node["body"], local, owner, activation, active)
            except _ControlTransfer as transfer:
                if transfer.target != node["name"]:
                    raise
                selection_dependencies |= transfer.selection_dependencies
                if transfer.kind == "done":
                    (result,) = transfer.values
                    completed = self._coerce_result(result, node["result"], node)
                    return self._add_dependencies(completed, selection_dependencies)
                if transfer.kind == "continue":
                    (next_state,) = transfer.values
                    state = self._coerce_result(next_state, node["state_type"], node)
                    continue
                raise self._error("loop_control", "invalid loop transfer", node)
            raise self._error("loop_control", "loop body returned without continue or done", node)
        exhausted = self._exhausted(node, environment, state, owner, activation, loops, budget)
        return self._add_dependencies(exhausted, selection_dependencies)

    def _exhausted(self, node, environment, state, owner, activation, loops, budget):
        exhausted = node.get("exhausted")
        if exhausted is None:
            code = node.get("code") or "loop_exhausted"
            raise self._error(code, _exhaustion_message(code, budget, state), node)
        local = environment.extend(node["param"], state)
        result = self._body(exhausted, local, owner, activation, loops)
        return self._coerce_result(result, node["result"], exhausted)

    def _guard_iteration(self, node, environment, owner, activation, loops, remaining):
        iteration = node["body"]
        predicate = iteration["value"]
        verdict = self._perform(predicate, environment, owner, activation, loops)
        identity = self._identity((*activation, *self._segments(self._instantiate(predicate["site"], loops))))
        self.effect_handler.decision(identity, verdict)
        choice = iteration["body"]
        if self._strict_bool(verdict, predicate):
            local = replace(self, releases=self.releases | {identity})
            return local._selected(frozenset({identity}),
                                   lambda: local._body(choice["then"], environment, owner, activation, loops))
        if remaining:
            site = " / ".join((*map(checked_site, activation), node["guard"]["deadline_site"]))
            self._deadline(site, activation, loops)
        self._body(choice["else"], environment, owner, activation, loops)

    def _deadline(self, site, activation, loops):
        """Instantiate the checked negative edge under the current call and loop frames."""
        prefix = self._identity(activation) + " / "
        frame = checked_site(prefix)
        if not site.startswith(frame):
            raise ValueError("deadline belongs to another call frame")
        self.effect_handler.deadline(prefix + self._instantiate(site[len(frame):], loops))

    def _continue(self, node, environment, owner, activation, loops):
        state = self._value(node["args"][0], environment, owner, activation, loops)
        raise _ControlTransfer("continue", node["loop"], (state,))

    def _done(self, node, environment, owner, activation, loops):
        result = self._value(node["value"], environment, owner, activation, loops)
        raise _ControlTransfer("done", loops[-1][0] if loops else None, (result,))

    def _bound(self, node, environment, owner, activation, loops):
        kind = node.get("k")
        if kind == "perform":
            return self._perform(node, environment, owner, activation, loops)
        if kind == "call":
            return self._call(node, environment, owner, activation, loops)
        return self._value(node, environment, owner, activation, loops)

    def _value(self, node, environment, owner, activation, loops):
        evaluate_body = lambda body, scope: self._body(
            body, scope, owner, activation, loops
        )
        evaluate_binding: BindingEvaluator = lambda value, scope: self._bound(
            value, scope, owner, activation, loops
        )
        return evaluate_closed_value(
            node,
            environment,
            evaluate_body=evaluate_body,
            evaluate_binding=evaluate_binding,
        )

    def _call(self, node, environment, owner, activation, loops):
        definition = self.program.tree["definitions"].get(node["callee"])
        if definition is None:
            raise self._error("closed_call_target", f"unknown call target {node['callee']!r}", node)
        arguments = tuple(
            self._value(value, environment, owner, activation, loops)
            for value in node["args"]
        )
        native_environment = replace(
            call_environment(node, definition, arguments, run_id=self.run_id),
            print_sink=self.print_sink,
        )
        frame = node.get("frame")
        call_activation = activation
        if frame is not None:
            call_activation = (*activation, *self._segments(self._instantiate(frame, loops)))
        machine = self
        if self.provider_io is not None:
            if self.io_activation is None or self.io_activation.owner != owner:
                raise ValueError("workflow IO activation does not match the checked call owner")
            io_activation = (
                self.provider_io.call(owner, frame, self.io_activation)
                if frame is not None
                else replace(self.io_activation, owner=node["callee"])
            )
            machine = replace(self, io_activation=io_activation)
        result = machine._body(
            definition["body"], native_environment, node["callee"], call_activation, ()
        )
        return call_result(node, definition, result)

    def _perform(self, node, environment, owner, activation, loops):
        if self.effect_handler is None:
            raise self._error("closed_effect_handler_missing", "effect callback is required", node)
        operands = tuple(
            self._value(value, environment, owner, activation, loops)
            for value in _effect_value_children(node)
        )
        site = self._instantiate(node["site"], loops)
        identity = self._identity((*activation, *self._segments(site)))
        reader = None
        if self.provider_io is not None:
            if self.io_activation is None:
                raise ValueError("workflow IO activation is unavailable for a checked effect")
            reader = self.provider_io.effect(owner, node["site"], self.io_activation)
        result = self._dispatch(node, operands, identity, owner, reader)
        if not isinstance(result, EvaluatedValue):
            raise TypeError("effect handler must return an EvaluatedValue")
        return self._coerce_result(result, node["result"], node)

    def _dispatch(self, node, operands, identity, owner, reader):
        context = {}
        if self.launch_workspace is not None:
            operands = tuple(self._add_dependencies(value, self.launch_workspace.dependencies) for value in operands)
            context["launch_workspace"] = self.launch_workspace
        if self.lead_route:
            context["lead_route"] = self.lead_route
        if self.releases:
            context["releases"] = self.releases
        return self.effect_handler(node, operands, identity, owner, reader, **context)

    @staticmethod
    def _variant_descriptor(union: Mapping[str, Any], name: str) -> Mapping[str, Any]:
        variant = next((row for row in union.get("variants", ()) if row["name"] == name), None)
        if variant is None:
            raise EvaluatedValueError("closed_case_variant", f"unknown union variant {name!r}")
        return {
            "kind": "variant_case",
            "union_name": union["name"],
            "variant": name,
            "fields": variant["fields"],
        }

    @staticmethod
    def _strict_bool(value: EvaluatedValue, node: Mapping[str, Any]) -> bool:
        try:
            return coerce_pure_value(
                value.value, {"kind": "primitive", "name": "Bool"}, context="if condition"
            )
        except (TypeError, ValueError) as exc:
            location = node.get("@", {}).get("span") if isinstance(node.get("@"), Mapping) else None
            raise EvaluatedValueError("closed_condition_type", str(exc), location=location) from exc

    @staticmethod
    def _coerce_result(
        value: EvaluatedValue, descriptor: Mapping[str, Any], node: Mapping[str, Any]
    ) -> EvaluatedValue:
        try:
            return coerce_evaluated_value(
                value.value,
                descriptor,
                dependencies=value.dependencies,
                committed_result_path=value.committed_result_path,
                context="closed evaluation result",
            )
        except (TypeError, ValueError) as exc:
            location = node.get("@", {}).get("span") if isinstance(node.get("@"), Mapping) else None
            raise EvaluatedValueError(
                "closed_result_type", str(exc), location=location
            ) from exc

    @staticmethod
    def _add_dependencies(value: EvaluatedValue, dependencies: frozenset[str]) -> EvaluatedValue:
        if not dependencies:
            return value
        return EvaluatedValue(
            value.value,
            value.descriptor,
            value.dependencies | dependencies,
            value.committed_result_path,
        )

    @staticmethod
    def _segments(path: str) -> tuple[str, ...]:
        return tuple(path.split(" / ")) if path else ()

    @staticmethod
    def _identity(segments: Sequence[str]) -> str:
        return " / ".join(segments)

    @staticmethod
    def _instantiate(path: str, loops: tuple[_LoopActivation, ...]) -> str:
        ordinals = iter(ordinal for _, ordinal in loops)

        def replace(_match: re.Match[str]) -> str:
            try:
                return f"[{next(ordinals)}]"
            except StopIteration as exc:
                raise EvaluatedValueError(
                    "closed_identity_loop", "checked identity has more loop sites than active loops"
                ) from exc

        result = re.sub(r"\[\*\]", replace, path)
        try:
            next(ordinals)
        except StopIteration:
            return result
        raise EvaluatedValueError(
            "closed_identity_loop", "active loop count differs from checked identity path"
        )

    @staticmethod
    def _error(code: str, message: str, node: Mapping[str, Any]) -> EvaluatedValueError:
        location = node.get("@", {}).get("span") if isinstance(node.get("@"), Mapping) else None
        return EvaluatedValueError(code, message, location=location)


def evaluate_closed_program(
    program: ClosedProgram,
    inputs: Mapping[str, Any],
    *,
    effect_handler: EffectHandler | None = None,
    provider_io: ProviderIOContext | None = None,
    run_id: str | None = None,
    print_sink: Any = None,
) -> EvaluatedValue:
    """Evaluate a validated closed artifact using one structured control machine.

    `print_sink` receives one JSON line per evaluated `print`; readers pass none.
    """

    if not isinstance(program, ClosedProgram):
        raise TypeError("program must be a validated ClosedProgram")
    if provider_io is not None:
        if not isinstance(provider_io, ProviderIOContext):
            raise TypeError("provider_io must be a checked ProviderIOContext")
        provider_io = provider_io.bind(program)
    activation = None if provider_io is None else provider_io.entry
    return _Machine(program, effect_handler, run_id, provider_io, activation, print_sink).evaluate(inputs)
