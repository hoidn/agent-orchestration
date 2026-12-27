"""Admission for checked lead scopes, named work and direct exposure."""

from collections.abc import Mapping
import re

from orchestrator.workflow.agent_value import contains_agent_descriptor
from orchestrator.workflow.type_descriptor import is_transportable_type_descriptor

from . import check_agents
from .node_walk import _ast_nodes, _value_children, _value_nodes, group_branches
from .targets import LIVE_CONTROL_MIN_TARGET_DSL_VERSION


_STRING = {"kind": "primitive", "name": "String"}
_BRANCH_KEYS = {"name", "label", "workspace", "body", "result", "site"}
_WRITERS = {"provider", "agent_turn", "command"}
_CONCURRENT_REFUSED = {"provider_phased", "request_input", "run_ref", check_agents.SESSION_APPEND}


def is_named_group(node):
    return node.get("k") == "par-group" and node.get("version") == 2


def is_live_control(node):
    return "guard" in node or node.get("k") == "lead-scope" or is_named_group(node)


def _require_target(checker, node):
    if checker.tree["target"] < LIVE_CONTROL_MIN_TARGET_DSL_VERSION:
        checker.fail("live_target", f"scoped live interaction requires target {LIVE_CONTROL_MIN_TARGET_DSL_VERSION}", node)


def check_lead_shape(checker, node):
    _require_target(checker, node)
    agent = node["agent"]
    if (node["label"] != "lead" or not isinstance(agent, Mapping) or agent.get("k") != "name"
            or not isinstance(agent.get("n"), str)):
        checker.fail("lead_scope_agent", "lead scope requires a checked lexical Agent name", node)


def check_named_group_shape(checker, node):
    _require_target(checker, node)
    branches = node.get("branches")
    if (type(node.get("version")) is not int or node.get("label") != "parallel"
            or not isinstance(branches, list) or not branches):
        checker.fail("live_group_shape", "invalid versioned named group", node)
    names, labels = set(), set()
    for branch in branches:
        if not isinstance(branch, Mapping) or set(branch) - {"timer"} != _BRANCH_KEYS:
            checker.fail("live_group_shape", "invalid named branch", node)
        name = checker._binding_name(branch["name"], node)
        label = checker._binding_name(branch["label"], node)
        if name != label and re.fullmatch(r"%[1-9][0-9]*", name) is None:
            checker.fail("live_group_binder", "branch binder differs from its label", node)
        if name in names or label in labels:
            checker.fail("live_group_binder", "branch labels and binders must be distinct", node)
        names.add(name)
        labels.add(label)


def check_live_body(checker, node, env, **context):
    from .check import _BodyOutcome

    _check_data_result(checker, node["result"], node)
    if node["k"] == "lead-scope":
        origins = check_agents.check_agent_origins(checker, node)
        check_agents.check_agent_operand(checker, node, env, origins, {**context, "loops": ()})
        check_agents.check_agent_configuration(checker, node, context["scope"], context["owner"])
        _check_local_result(checker, node["body"], node["result"], env, context)
    else:
        _check_named_group(checker, node, env, context)
    return (_BodyOutcome("halt", node["result"]),)


def _check_data_result(checker, result, node):
    checker._validate_descriptor(result, node=node)
    check_agents.require_no_agent(checker, result, node)
    # The frontend admits checked named record and union results directly.
    if result["kind"] not in {"record", "union"} and not is_transportable_type_descriptor(
            result, allow_nested_structures=True):
        checker.fail("live_result_type", "live work must return a checked data value", node)


def _check_local_result(checker, body, result, env, context):
    outcomes = checker._body(body, dict(env), result=result, joins={}, loops=(), **context)
    checker._halt_body_type(outcomes, result, rule="live_local_result",
        message="live work must halt locally with its declared result", node=body)


def _check_named_group(checker, node, env, context):
    from .check_timing import check_timer

    if checker._body_has_effect(node["join"]):
        checker.fail("live_group_join", "parallel join must be pure", node)
    joined = dict(env)
    siblings = {branch["name"]: branch for branch in node["branches"]}
    for branch in node["branches"]:
        name, result = branch["name"], branch["result"]
        if name in joined:
            checker.fail("live_group_binder", "branch binder collides with an enclosing binding", node)
        _check_data_result(checker, result, node)
        _check_workspace(checker, branch["workspace"], env, context)
        if "timer" in branch:
            try:
                check_timer(branch, siblings)
            except (KeyError, TypeError, AttributeError, ValueError) as exc:
                checker.fail("timing_timer", str(exc), node)
            vars(checker).setdefault("_timing_turns", set()).update(
                id(turn) for turn in _ast_nodes(branch["body"]) if turn.get("timing_role") == "monitor")
        _check_local_result(checker, branch["body"], _STRING if "timer" in branch else result, env, context)
        joined[name] = result
    _check_local_result(checker, node["join"], node["result"], joined, context)


def _check_workspace(checker, workspace, env, context):
    if workspace is not None:
        value = checker._value(workspace, env, loops=(), allow_effect=False, **context)
        if value.get("kind") != "path" and value != _STRING:
            checker.fail("live_group_workspace", "branch workspace must be a pure String or path", workspace)


class LiveReach:
    """Follow checked call edges when reasoning about structured work."""

    def __init__(self, tree):
        self.tree = tree
        self.definitions = tree["definitions"]
        self.reached = {}

    def all_bodies(self):
        yield self.tree["body"]
        yield from (row["body"] for row in self.definitions.values())

    def nodes(self, body):
        for node in _ast_nodes(body):
            yield node
            if node.get("k") == "call":
                callee = node["callee"]
                if callee in self.definitions:
                    if callee not in self.reached:
                        self.reached[callee] = ()
                        self.reached[callee] = tuple({id(child): child for child in
                            self.nodes(self.definitions[callee]["body"])}.values())
                    yield from self.reached[callee]

    def is_managed(self, body):
        return any(is_live_control(node) for node in self.nodes(body))


def _check_concurrent(reach, body, fail):
    writes = False
    for node in reach.nodes(body):
        effect = check_agents.parallel_effect_class(node)
        if effect in _CONCURRENT_REFUSED or _legacy_transport(node):
            fail("live_concurrent_effect", "concurrent live work reaches an unsupported effect or delivery", node)
        writes |= effect in _WRITERS and "timing_role" not in node
    return writes


def _check_group_boundaries(reach, node, fail):
    writers = []
    for branch in node["branches"]:
        if branch["workspace"] is not None:
            _check_pure_edges(reach, _value_nodes(branch["workspace"]), node, fail, "live_group_workspace")
        if _check_concurrent(reach, branch["body"], fail):
            writers.append(branch)
    _check_pure_edges(reach, _ast_nodes(node["join"]), node, fail, "live_group_join")
    if len(writers) > 1 and any(branch["workspace"] is None for branch in writers):
        fail("live_group_workspace", "multiple writers require explicit branch workspaces", node)


def _check_pure_edges(reach, nodes, owner, fail, rule):
    for node in nodes:
        if _requires_scheduling_or_effects(node):
            fail(rule, "parallel workspaces and joins must be pure", owner)
        if node.get("k") == "call":
            callee = reach.definitions.get(node["callee"])
            if callee is not None and any(_requires_scheduling_or_effects(child)
                    for child in reach.nodes(callee["body"])):
                fail(rule, "parallel workspace or join reaches a helper with effects", owner)


def _requires_scheduling_or_effects(node):
    return is_live_control(node) or node.get("k") in {"perform", "par-map"}


def _legacy_transport(node):
    if node.get("k") == "par-group":
        return node["version"] == 1
    if node.get("class") == "provider_phased":
        return True
    if node.get("class") not in {"provider", "agent_turn"}:
        return False
    policy = node["policy"]
    delivery = policy.get("delivery")
    return (delivery is not None and delivery.get("v") != "composed"
            or "slash_command" in node["prompt"] and node.get("timing_role") != "monitor")


def _check_exposure(reach, local_nodes, fail):
    branch_nodes = {id(child)
        for node in local_nodes if is_named_group(node)
        for branch in node["branches"] for child in _ast_nodes(branch["body"])}
    visited, admitted = set(), set()

    def visit(body, in_branch=False):
        for node in _ast_nodes(body):
            owned = in_branch or id(node) in branch_nodes
            if "expose" in node:
                if (not owned or node["expose"] is not True or node.get("k") != "perform"
                        or node["class"] not in {"provider", "agent_turn"} or "observation" in node):
                    fail("live_exposure", "exposure requires a direct call in a named branch", node)
                admitted.add(id(node))
            if node.get("k") == "call" and (node["callee"], owned) not in visited:
                visited.add((node["callee"], owned))
                if node["callee"] in reach.definitions:
                    visit(reach.definitions[node["callee"]]["body"], owned)

    visit(reach.tree["body"])
    for node in local_nodes:
        if "expose" in node and id(node) not in admitted:
            fail("live_exposure", "exposure has no reachable named branch", node)


class _AgentOwnership:
    """Trace allocation identities through checked lexical bindings and calls."""

    def __init__(self, reach, fail):
        self.fail = fail
        self.reach = reach
        self.relevant = {}
        self.allocation = 0
        self.exclusive = {}
        self.ordinary = set()
        self.repeated = set()
        self.aliases = set()
        from .check_timing import guard_bindings
        self.guard_aliases = {id(bindings[0]) for body in reach.all_bodies()
            for _, bindings in guard_bindings(body)}
        self.timer = None

    def _call(self, node, env, uses):
        name = node["callee"]
        definition = self.reach.definitions[name]
        if name not in self.relevant:
            self.relevant[name] = contains_agent_descriptor(definition["result"]) or any(
                is_live_control(child) or child.get("class") == "agent_turn"
                for child in self.reach.nodes(definition["body"]))
        if not self.relevant[name]:
            return set()
        args = {param[0]: self.value(arg, env, uses)
            for param, arg in zip(definition["params"], node["args"], strict=True)}
        # Distinct formals can refer to one allocation, even without a lexical alias.
        seen = set()
        for bindings in args.values():
            tokens = {token for _, token in bindings}
            self.aliases.update(seen & tokens)
            seen.update(tokens)
        return self._callee(node, definition, args, uses)

    def _callee(self, node, definition, args, uses):
        return self.body(definition["body"], args, uses)

    def _allocate(self, node):
        self.allocation += 1
        return self.allocation

    def _lead(self, node, bindings, uses):
        tokens = {token for _, token in bindings}
        self._ordinary_use(tokens, node)
        uses.update(tokens)

    def _ordinary_use(self, tokens, node):
        if self.exclusive.keys() & tokens:
            self.fail("timing_ownership", "timed agents cannot be used for ordinary work", node)
        self.ordinary.update(tokens)

    def _timing_use(self, tokens, node):
        if len(tokens) != 1 or tokens & (self.ordinary | self.repeated | self.aliases):
            self.fail("timing_ownership", "timed work requires an exclusive fresh agent", node)
        token, = tokens
        # A definition may run at multiple call sites. Only turns in one visit share an owner.
        owner = self.timer if self.timer is not None else object()
        if self.exclusive.setdefault(token, owner) != owner:
            self.fail("timing_ownership", "timed agents cannot cross activations", node)

    def _perform(self, node, env, uses):
        if node["class"] == "agent":
            return {((), self._allocate(node))}
        if node["class"] == "agent_turn":
            tokens = {token for _, token in self.value(node["agent"], env, uses)}
            if "timing_role" in node:
                self._timing_use(tokens, node)
            else:
                self._ordinary_use(tokens, node)
            uses.update(tokens)
        return set()

    def _record_aliases(self, node, bindings, env):
        if bindings and id(node) not in self.guard_aliases:
            visible = {token for entry in env.values() for _, token in entry}
            self.aliases.update(token for _, token in bindings if token in visible)

    def _projection(self, node, env, uses):
        if node["k"] == "field":
            path = tuple(node["path"])
            return {(key[len(path):], token) for key, token in self.value(node["base"], env, uses)
                if key[:len(path)] == path}
        fields = node["fields"]
        rows = fields.items() if isinstance(fields, Mapping) else fields
        return {((name, *path), token) for name, child in rows
            for path, token in self.value(child, env, uses)}

    def _select_arm(self, arm, env, uses):
        local = dict(env)
        for row in arm["prefix"]:
            local[row["name"]] = self.value(row["value"], local, uses)
        return self.value(arm["value"], local, uses)

    def value(self, node, env, uses):
        kind = node["k"]
        if kind == "name":
            return env.get(node["n"], set())
        if kind == "call":
            return self._call(node, env, uses)
        if kind == "perform":
            return self._perform(node, env, uses)
        if kind == "block":
            return self.body(node["body"], env, uses)
        if kind == "select":
            return self._select_arm(node["then"], env, uses) | self._select_arm(node["else"], env, uses)
        if kind in {"field", "record", "inject"}:
            return self._projection(node, env, uses)
        if kind == "list_map":
            item = self.value(node["source"], env, uses)
            return self.value(node["body"], {**env, node["binder"]: item}, uses)
        return set().union(*(self.value(child, env, uses) for child in _value_children(node)))

    def _group(self, node, env, uses):
        owned_by_siblings = set()
        results = {}
        for branch in group_branches(node):
            branch_uses = set()
            previous = self.timer
            self.timer = object() if "timer" in branch else None
            try:
                results[branch["name"]] = self.body(branch["body"], env, branch_uses)
            finally:
                self.timer = previous
            if is_named_group(node) and owned_by_siblings & branch_uses:
                self.fail("live_agent_ownership", "concurrent branches share an Agent allocation", node)
            owned_by_siblings.update(branch_uses)
        uses.update(owned_by_siblings)
        return self.body(node["join"], {**env, **results}, uses)

    def _collection(self, node, env, uses):
        item = node.get("param", node.get("binder"))
        value = self.value(node["init"] if node["k"] == "loop" else node["source"], env, uses)
        local = {**env, item: value}
        previous = self.repeated
        if "guard" not in node:
            self.repeated = previous | {token for bindings in env.values() for _, token in bindings}
        try:
            result = self.body(node["body"], local, uses)
        finally:
            self.repeated = previous
        if node.get("exhausted") is not None:
            result |= self.body(node["exhausted"], local, uses)
        return result

    def body(self, node, env, uses):
        if node["k"] == "let":
            env = dict(env)
            while node["k"] == "let":
                bindings = self.value(node["value"], env, uses)
                self._record_aliases(node, bindings, env)
                env[node["name"]] = bindings
                node = node["body"]
        kind = node["k"]
        if kind in {"halt", "done"}:
            return self.value(node["value"], env, uses)
        if kind in {"jump", "continue"}:
            return set().union(*(self.value(arg, env, uses) for arg in node["args"]))
        if kind == "if":
            return self.body(node["then"], env, uses) | self.body(node["else"], env, uses)
        if kind == "case":
            value = self.value(node["subject"], env, uses)
            return set().union(*(self.body(arm["body"], {**env, arm["bind"]: value}, uses)
                for arm in node["arms"]))
        if kind == "join":
            result = self.body(node["body"], env, uses)
            self._record_aliases(node, result, env)
            return self.body(node["cont"], {**env, node["params"][0][0]: result}, uses)
        if kind == "par-group":
            return self._group(node, env, uses)
        if kind == "lead-scope":
            self._lead(node, self.value(node["agent"], env, uses), uses)
            return self.body(node["body"], env, uses)
        return self._collection(node, env, uses)


def check_live_boundaries(tree, fail):
    reach = LiveReach(tree)
    local_nodes = tuple(node for body in reach.all_bodies() for node in _ast_nodes(body))
    for node in local_nodes:
        if is_named_group(node):
            _check_group_boundaries(reach, node, fail)
        elif node["k"] == "lead-scope":
            _check_lead_observer_boundary(reach, node, fail)
        elif node["k"] == "par-map" and reach.is_managed(node["body"]):
            _check_concurrent(reach, node["body"], fail)
    if any("expose" in node for node in local_nodes):
        _check_exposure(reach, local_nodes, fail)
    if any(is_named_group(node) or "guard" in node for node in local_nodes):
        _AgentOwnership(reach, fail).body(tree["body"], {}, set())


def _check_lead_observer_boundary(reach, scope, fail):
    for child in reach.nodes(scope["body"]):
        if child["k"] == "par-group" and child["version"] == 1:
            fail("lead_observer_boundary", "version 1 observation requires its own scope outside a managed lead", scope)
        if _legacy_transport(child):
            fail("live_lead_delivery", "managed provider calls require composed delivery", child)
