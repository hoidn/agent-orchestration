"""Independent checks of the guarded loop and the finite visit spine."""

from collections.abc import Mapping

from ..provider_slash import is_provider_slash_command
from .node_walk import _ast_nodes, _value_nodes
from .targets import LIVE_CONTROL_MIN_TARGET_DSL_VERSION

_INT = {"kind": "primitive", "name": "Int"}
_STRING = {"kind": "primitive", "name": "String"}
_BOOL = {"kind": "primitive", "name": "Bool"}
_MAX = 2**63 - 1


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _positive(value):
    return type(value) is int and 0 < value <= _MAX


def _read(node, name):
    return node.get("k") == "name" and node.get("n") == name


def _turn(node, role, *, checker=False):
    _require(node.get("k") == "perform" and node.get("class") == "agent_turn"
        and node.get("result_mode") != "text" and node.get("timing_role") == role and node.get("agent", {}).get("k") == "name"
        and node.get("result") == (_BOOL if role == "predicate" else _STRING),
        "invalid timing turn")
    _require(node.get("dependencies") is None and node.get("policy") == {}
        and not {"observation", "expose"} & node.keys(), "invalid timing policy")
    prompt = node.get("prompt")
    if checker and isinstance(prompt, Mapping) and "slash_command" in prompt:
        _require(is_provider_slash_command(prompt["slash_command"]), "invalid checker command")
        return
    _require(node.get("inputs") == [] and isinstance(prompt, Mapping) and set(prompt) == {"template", "fills"}
        and isinstance(prompt["fills"], list), "expected an inline checked prompt")
    for fill in prompt["fills"]:
        _require(fill.get("output_role") == "none" and fill.get("kind") != "doc",
            "timing prompts cannot declare output or document slots")


def _guard_header(loop):
    guard = loop["guard"]
    _require(set(guard) == {"interval_ms", "snapshot_site", "deadline_site", "body_digest", "inputs"},
        "invalid guard descriptor")
    budget, init = loop["budget"], loop["init"]
    _require(_positive(guard["interval_ms"]) and budget.get("k") == "lit" and _positive(budget.get("v")),
        "expected positive literal timing bounds")
    _require(loop["state_type"] == _INT and init.get("k") == "lit" and type(init.get("v")) is int
        and init["v"] == 0 and loop["exhausted"] is None and loop["code"] is None and "index" not in loop,
        "invalid guard state")
    iteration = loop["body"]
    _require(iteration.get("k") == "let", "expected one predicate binding")
    _turn(iteration["value"], "predicate")
    choice = iteration["body"]
    _require(choice.get("k") == "if" and _read(choice["cond"], iteration["name"]), "invalid verdict")
    negative = choice["else"]
    _require(negative.get("k") == "continue" and negative["loop"] == loop["name"]
        and len(negative["args"]) == 1 and _read(negative["args"][0], loop["param"]), "invalid negative edge")
    return iteration["value"], choice["then"]


def _guard_success(loop, success, env):
    from .program import program_digest

    _require(success.get("k") == "join" and success["result"] == loop["result"]
        and len(success["params"]) == 1, "expected a local success join")
    name, result = success["params"][0]
    done = success["cont"]
    _require(name not in env and result == loop["result"] and done.get("k") == "done"
        and _read(done["value"], name), "expected a single done with the guarded result")
    body = success["body"]
    _require(program_digest({"body": body}) == loop["guard"]["body_digest"], "guarded body has changed")
    private = {loop["param"], loop["body"]["name"], name, *loop["guard"]["inputs"]}
    _require(not any(item["k"] == "name" and item["n"] in private for item in _ast_nodes(body)),
        "guarded body reads a private binding")


def guard_bindings(body):
    """Collect the exact contiguous binding chain preceding each guard in one definition."""
    parents = {}
    guards = []
    for node in _ast_nodes(body):
        if node["k"] == "let":
            parents[id(node["body"])] = node
        elif node["k"] == "join":
            parents[id(node["cont"])] = node
        elif "guard" in node:
            guards.append(node)
    for loop in guards:
        turn = loop["body"]["value"]
        count = 1 + len(turn["prompt"]["fills"]) + len(turn["show"])
        bindings = []
        child = loop
        for _ in range(count):
            child = parents.get(id(child))
            _require(child is not None, "missing timing input binding")
            bindings.append(child)
        yield loop, tuple(reversed(bindings))


def _guard_inputs(loop, turn, env, bindings):
    shown = turn.get("show")
    _require(isinstance(shown, list) and "timer_site" not in turn, "invalid evidence operands")
    reads = [turn["agent"], *(row["value"] for row in turn["prompt"]["fills"]), *shown]
    names = loop["guard"]["inputs"]
    expected = [row["name"] if row["k"] == "let" else row["params"][0][0] for row in bindings]
    _require(names == expected and bindings[0].get("value", {}).get("k") == "name",
        "guard input bindings differ from their lexical owner")
    _require(isinstance(names, list) and len(names) == len(reads) and len(set(names)) == len(names)
        and all(_read(value, name) and name in env for value, name in zip(reads, names)),
        "predicate must read its own immutable inputs")
    _require(all(env[value["n"]].get("kind") == "path" for value in shown), "invalid evidence path")
    _require(loop["param"] not in env and loop["body"]["name"] not in env, "guard bindings must be fresh")


def check_guard_sites(checker, loop, path):
    if "guard" in loop:
        guard = checker._mapping(loop["guard"], "timing_guard")
        if any(guard.get(f"{name}_site") != " / ".join((*path, name)) for name in ("snapshot", "deadline")):
            checker.fail("timing_site", "guard sites differ from lexical ownership", loop)


def check_guard(checker, loop, env):
    if "guard" not in loop:
        return
    try:
        _require(checker.tree["target"] >= LIVE_CONTROL_MIN_TARGET_DSL_VERSION, "unsupported timing target")
        turn, success = _guard_header(loop)
        if not hasattr(checker, "_guard_bindings"):
            roots = (checker.tree["body"], *(row["body"] for row in checker.definitions.values()))
            checker._guard_bindings = {id(node): bindings for root in roots for node, bindings in guard_bindings(root)}
        _guard_inputs(loop, turn, env, checker._guard_bindings[id(loop)])
        _guard_success(loop, success, env)
    except (KeyError, AttributeError, IndexError, TypeError, ValueError) as exc:
        checker.fail("timing_guard", f"invalid guard: {exc}", loop)
    vars(checker).setdefault("_timing_turns", set()).add(id(turn))
    vars(checker).setdefault("_timing_success", set()).add(id(success))


def _outcome():
    union = {"kind": "union", "name": "std/timing::VisitResult", "variants": [
        {"name": "COMPLETED", "fields": [{"name": "text", "type": _STRING}]},
        {"name": "ACKNOWLEDGED", "fields": []},
        {"name": "EXPIRED", "fields": []},
        {"name": "FAILED", "fields": [{"name": "code", "type": _STRING}]},
        {"name": "CANCELLED", "fields": []}]}
    return {"kind": "list", "item": {"kind": "record", "name": "std/timing::VisitOutcome", "fields": [
        {"name": "ordinal", "type": _INT}, {"name": "slot", "type": _INT}, {"name": "outcome", "type": union}]}}


def _spine(body, *, direct_source=False):
    names, effects = set(), []
    while body.get("k") == "let":
        name, value = body["name"], body["value"]
        _require(name not in names, "timing bindings may not shadow")
        names.add(name)
        if value.get("k") == "perform":
            if direct_source:
                _require(body["body"].get("k") == "halt", "the direct source must immediately return its result")
            effects.append((name, value))
        else:
            _require(not any(item.get("k") in {"call", "perform", "par-group", "lead-scope", "par-map", "loop"}
                for item in _value_nodes(value)), "hidden work in timing operands")
        body = body["body"]
    _require(body.get("k") == "halt", "expected a local return")
    return effects, body["value"]


def _check_visit(branch, action):
    effects, value = _spine(branch["body"])
    for index, (_, turn) in enumerate(effects):
        _turn(turn, "monitor", checker=action == "check" and index == len(effects) - 1)
        _require(turn.get("timer_site") == branch["site"] and "show" not in turn, "invalid visit context")
    if action == "steer" and value.get("k") == "lit":
        _require(value.get("type") == _STRING, "expected plain text")
    else:
        _require(effects and _read(value, effects[-1][0]), "expected the final checked monitor result")


def check_timer(node: Mapping, siblings: Mapping) -> None:
    """Require exact sibling, action, visit and aggregate authority."""
    timer = node["timer"]
    fields = {"source", "interval_ms", "max_visits", "action", "visit_site", "action_site", "source_site"}
    action = timer.get("action")
    if "command" in timer:
        _require(action == "steer" and is_provider_slash_command(timer["command"]), "invalid steer command")
        fields.add("command")
    _require(action in ("check", "steer") and set(timer) == fields | ({"source_turn"} if action == "steer" else set()),
        "invalid timer descriptor")
    _require(_positive(timer["interval_ms"]) and _positive(timer["max_visits"]), "invalid timer bounds")
    _require(node["workspace"] is None and node["result"] == _outcome(), "invalid timer workspace or result")
    source = siblings.get(timer["source"])
    _require(source is not None and "timer" not in source and source["site"] == timer["source_site"],
        "expected a local non-timer sibling")
    if action == "steer":
        effects, value = _spine(source["body"], direct_source=True)
        _require(len(effects) == 1 and effects[0][1].get("class") in ("provider", "agent_turn")
            and _read(value, effects[0][0]) and effects[0][1]["site"] == timer["source_turn"],
            "steering requires a direct call and its exact site")
    _check_visit(node, action)
