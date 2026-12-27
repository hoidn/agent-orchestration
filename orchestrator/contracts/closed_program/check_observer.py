"""Independent admission of the first, locally versioned observation group."""

from collections.abc import Mapping

from .node_walk import _ast_nodes

STRING = {"kind": "primitive", "name": "String"}


def _branch_shape(checker, branch, keys, node):
    if not isinstance(branch, Mapping) or set(branch) != keys:
        checker.fail("observer_shape", "invalid observation branch", node)


def check_group_shape(checker, node):
    source, watch = node.get("source"), node.get("watch")
    if (type(node.get("version")) is not int or node["version"] != 1
            or not isinstance(node.get("label"), str) or not node["label"]):
        checker.fail("observer_shape", "invalid versioned observation group", node)
    _branch_shape(checker, source, {"name", "result", "body", "site"}, node)
    _branch_shape(checker, watch, {"name", "source", "every_ms", "max", "result", "body", "site"}, node)
    checker._binding_name(source["name"], node)
    checker._binding_name(watch["name"], node)
    if source["name"] == watch["name"] or watch["source"] != source["name"]:
        checker.fail("observer_source", "watch must refer to its sibling source", node)
    if any(type(watch[key]) is not int or watch[key] <= 0 for key in ("every_ms", "max")):
        checker.fail("observer_bound", "observation bounds must be positive literal integers", node)


def _check_direct_result(checker, effects, current, kind, body):
    if (len(effects) != 1 or effects[0][1].get("class") != kind
            or not isinstance(current, Mapping) or current.get("k") != "halt"
            or current.get("value", {}).get("k") != "name"
            or current["value"].get("n") != effects[0][0]):
        checker.fail("observer_body", "observation branch must return its one direct effect", body)


def _direct_turn(checker, body, kind):
    current = body
    effects = []
    while isinstance(current, Mapping) and current.get("k") == "let":
        if effects and current["name"] == effects[0][0]:
            checker.fail("observer_body", "observation branch cannot shadow its effect result", current)
        value = current["value"]
        if value.get("k") == "perform":
            effects.append((current["name"], value))
        elif any(n.get("k") in {"perform", "call", "par-group"} for n in _ast_nodes(
                {"k": "halt", "value": value})):
            checker.fail("observer_body", "observation branches cannot hide effects or ownership in helpers", value)
        current = current["body"]
    _check_direct_result(checker, effects, current, kind, body)
    return effects[0][1]


def _source_sequence(checker, body):
    current, effects, names = body, [], set()
    while isinstance(current, Mapping) and current.get("k") == "let":
        if current["name"] in names:
            checker.fail("observer_body", "observation source cannot shadow a sequential binding", current)
        names.add(current["name"])
        value = current["value"]
        if _source_value(checker, value):
            effects.append(value)
        current = current["body"]
    if not effects or not isinstance(current, Mapping) or current.get("k") != "halt":
        checker.fail("observer_body", "source requires a direct sequence and a local return", body)


def _source_value(checker, value):
    if value.get("k") == "perform":
        if value.get("class") not in {"provider", "command"}:
            checker.fail("observer_source", "source requires direct providers or commands", value)
        if value["class"] == "provider":
            _check_source_policy(checker, value)
        return True
    if any(n.get("k") in {"perform", "call", "par-group", "par-map", "loop"}
            for n in _ast_nodes({"k": "halt", "value": value})):
        checker.fail("observer_body", "source cannot hide effects or ownership in helpers", value)
    return False


def _check_source_policy(checker, writer):
    policy = writer.get("policy")
    if not isinstance(policy, Mapping) or "continue_session" in policy:
        checker.fail("observer_source", "source requires an independent provider call", writer)
    delivery = policy.get("delivery")
    if delivery is not None and (not isinstance(delivery, Mapping)
            or delivery.get("k") != "lit" or delivery.get("v") != "composed"):
        checker.fail("observer_source", "source requires composed delivery", writer)


def check_group(checker, node, env, **context):
    from .check import _BodyOutcome

    check_group_shape(checker, node)
    if vars(checker).get("_active_observer"):
        checker.fail("observer_nested", "nested observation groups are unavailable", node)
    source, watch = node["source"], node["watch"]
    checker._require_type(source["result"], STRING, "observer_source", node)
    for descriptor in (watch["result"], node["result"]):
        checker._validate_descriptor(descriptor, node=node)
    _source_sequence(checker, source["body"])
    reviewer = _direct_turn(checker, watch["body"], "agent_turn")
    if reviewer.get("result_mode") == "text":
        checker.fail("observer_result_mode", "observer reviewer requires a checked result contract", reviewer)
    reference = {"source": source["name"], "site": source["site"]}
    if reviewer.get("observation") != reference:
        checker.fail("observer_context", "reviewer must consume this source's Observation", reviewer)
    if checker._body_has_effect(node["join"]):
        checker.fail("observer_join", "observation join must be pure", node)
    context.update(joins={}, loops=())
    checker._active_observer = True
    checker._observation_turn, checker._observation_reference = reviewer, reference
    try:
        for branch, expected in ((source["body"], source["result"]), (watch["body"], watch["result"])):
            outcomes = checker._body(branch, dict(env), result=expected, **context)
            checker._halt_body_type(outcomes, expected, rule="observer_body",
                message="observation branches must halt locally", node=node)
        joined = {**env, source["name"]: source["result"],
            watch["name"]: {"kind": "list", "item": watch["result"]}}
        outcomes = checker._body(node["join"], joined, result=node["result"], **context)
        checker._halt_body_type(outcomes, node["result"], rule="observer_join",
            message="observation join must halt locally", node=node)
    finally:
        checker._active_observer = False
        checker._observation_turn = checker._observation_reference = None
    return (_BodyOutcome("halt", node["result"]),)
