"""Source and checked-program authority for bounded guards and lexical timers."""

from copy import deepcopy
import json

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.workflow.evaluated import values
from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.test_workflow_evaluated_control import _build_read_back, _machine_api
from tests.test_workflow_lisp_live import PROVIDERS
from tests.workflow_lisp_closed_program_helpers import build


@pytest.mark.parametrize("ready", [True, False])
def test_ordinary_loop_branch_shape(tmp_path, ready):
    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule baseline) (export run)
      (defproc check () -> Bool (command-result check :argv ("python" "probe.py") :returns Bool))
      (defproc build () -> String (command-result build :argv ("python" "probe.py") :returns String))
      (defproc publish ((doc String)) -> Bool
        (command-result publish :argv ("python" "probe.py" doc) :returns Bool))
      (defworkflow run () -> Bool
        (loop/recur ((state (loop-state (i Int 0)))) :max 3
          (if (check)
            (let* ((result (publish (build)))) (done result))
            (continue state)))))"""
    boundaries = {name: ExternalToolBinding(name=name, stable_command=("python", "probe.py"), closure=())
                  for name in ("check", "build", "publish")}
    program = _build_read_back(tmp_path, {"baseline.orc": source}, "baseline::run", boundaries=boundaries)
    effects = []

    def perform(node, operands, identity, owner, reader):
        effects.append(node["boundary"])
        value = {"check": ready and len(effects) == 3, "build": "doc", "publish": False}[effects[-1]]
        return values.coerce_evaluated_value(value, node["result"], dependencies={identity})

    def evaluate():
        return _machine_api().evaluate_closed_program(program, {}, effect_handler=perform)

    if ready:
        assert evaluate().value is False
    else:
        with pytest.raises(values.EvaluatedValueError) as failure:
            evaluate()
        assert failure.value.code == "loop_exhausted"
    assert effects == ["check"] * 3 + (["build", "publish"] if ready else [])


GUARD = '(when-ready (reviewer "Ready {now}?" :show (guide) :every "3m" :max 3) (publish (build-docs)))'
TIMER = """(parallel
  ((draft :workspace draft-dir (expose (author (write-change))))
   (checks :workspace test-dir (tester (test-change)))
   (passes (every (ctx draft) :interval "17m" :max 4
      (let* ((focus (reviewer (choose-focus) :context ctx)))
        (steer draft focus)))))
  passes)"""
DECLARATIONS = """(defpath Guide :kind relpath :under "out" :must-exist false)
  (defprompt write-change (:fills) -> String "write")
  (defprompt test-change (:fills) -> String "test")
  (defprompt choose-focus (:fills) -> String "focus")
  (defprompt ready (:fills (q :text)) -> Bool "{q}")
  (defproc build-docs () -> String (author "build"))
  (defproc publish ((doc String)) -> Bool (tester (ready :q doc)))"""


def compile_timing(tmp_path, body=GUARD, result="Bool", declarations=""):
    source = f"""(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule timing) (import std/timing :only (when-ready VisitOutcome)) (export run)
      {DECLARATIONS}
      {declarations}
      (defworkflow run ((guide Guide) (draft-dir String) (test-dir String)) -> {result}
        (let* ((reviewer (agent provider))) {body})))"""
    return build(tmp_path, source, providers=PROVIDERS)


def test_literals():
    from orchestrator.workflow_lisp.timing import duration_ms

    assert duration_ms("17m") == 1_020_000
    for text in ("0s", "-1h", "3d", "9999999999999999999999h", "1.5s", "1ms ", "1m\n"):
        with pytest.raises(ValueError):
            duration_ms(text)


@pytest.mark.parametrize("body,result", [(GUARD, "Bool"), (TIMER, "List[VisitOutcome]")])
def test_roundtrip(tmp_path, body, result):
    program = compile_timing(tmp_path, body, result)
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


@pytest.mark.parametrize("body", [
    GUARD.replace("3m", "0s"), GUARD.replace(":max 3", ":max 0"),
    GUARD.replace(":max 3", ":max (+ 1 2)"), GUARD.replace("(guide)", "(draft-dir)"),
    GUARD.replace('"Ready {now}?"', "(choose-focus)"),
    GUARD.replace("(publish (build-docs))", "reviewer"),
    GUARD.replace("(publish (build-docs))", "(done true)"),
    TIMER.replace("ctx draft", "ctx passes"), TIMER.replace("ctx draft", "ctx outside"),
    TIMER.replace("steer draft", "steer checks"), TIMER.replace(":context ctx", ":context other"),
    TIMER.replace("steer draft focus", "steer draft ctx"),
    TIMER.replace("(expose (author (write-change)))", '(let* ((x (author "work"))) x)'),
])
def test_refuses_source(tmp_path, body):
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path, body, "List[VisitOutcome]" if "every (ctx" in body else "Bool")
    assert all(d.code != "compiler_defect" for d in failure.value.diagnostics)


def _one(tree, **fields):
    node, = (n for n in _ast_nodes(tree["body"]) if all(n.get(k) == v for k, v in fields.items()))
    return node


@pytest.mark.parametrize("mutation", [
    "removed guard", "orphan", "unconditional", "wrong verdict", "hoisted operand", "cap", "policy",
    "show", "success result", "negative state", "snapshot", "deadline", "role",
])
def test_forged_guard(tmp_path, mutation):
    tree = deepcopy(compile_timing(tmp_path).tree)
    loop = _one(tree, k="loop")
    iteration = loop["body"]
    turn, choice = iteration["value"], iteration["body"]
    if mutation == "removed guard":
        del loop["guard"]
    elif mutation == "orphan":
        del turn["timing_role"]
    elif mutation == "unconditional":
        iteration["body"] = choice["then"]
    elif mutation == "wrong verdict":
        choice["cond"] = {"k": "lit", "v": True, "type": turn["result"]}
    elif mutation == "hoisted operand":
        choice["then"]["body"]["body"]["value"] = {"k": "name", "n": turn["prompt"]["fills"][0]["value"]["n"]}
    elif mutation == "cap":
        loop["budget"]["v"] = 0
    elif mutation == "policy":
        turn["policy"]["timeout_sec"] = {"k": "lit", "v": 1, "type": loop["state_type"]}
    elif mutation == "show":
        turn["show"][0]["n"] = "guide"
    elif mutation == "success result":
        choice["then"]["cont"]["value"]["n"] = iteration["name"]
    elif mutation == "negative state":
        choice["else"]["args"] = [deepcopy(loop["init"])]
    elif mutation in {"snapshot", "deadline"}:
        loop["guard"][mutation + "_site"] = "elsewhere"
    else:
        turn["timing_role"] = "monitor"
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("mutation", [
    "source", "self", "removed timer", "context", "role", "cap", "interval", "source site", "action",
    "monitor alias", "join", "visit", "escape", "policy", "result", "workspace",
])
def test_forged_timer(tmp_path, mutation):
    tree = deepcopy(compile_timing(tmp_path, TIMER, "List[VisitOutcome]").tree)
    group = _one(tree, k="par-group")
    draft, checks, passes = group["branches"]
    timer = passes["timer"]
    turn = passes["body"]["value"]
    changes = {"source": ("source", checks["name"]), "self": ("source", passes["name"]),
        "cap": ("max_visits", 0), "interval": ("interval_ms", True), "source site": ("source_site", checks["site"]),
        "action": ("action", "check"), "visit": ("visit_site", draft["site"])}
    if mutation in changes:
        field, value = changes[mutation]
        timer[field] = value
    elif mutation == "removed timer":
        del passes["timer"]
    elif mutation == "context":
        turn["timer_site"] = checks["site"]
    elif mutation == "role":
        del turn["timing_role"]
    elif mutation == "monitor alias":
        turn["agent"]["n"] = "draft"
    elif mutation == "join":
        group["join"] = deepcopy(passes["body"])
    elif mutation == "escape":
        passes["body"]["body"]["value"]["n"] = "draft-dir"
    elif mutation == "policy":
        turn["policy"]["timeout_sec"] = {"k": "lit", "v": 1, "type": {"kind": "primitive", "name": "Int"}}
    elif mutation == "result":
        passes["result"]["item"]["name"] = "other"
    else:
        passes["workspace"] = deepcopy(draft["workspace"])
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_guard_operands_are_isolated(tmp_path):
    program = compile_timing(tmp_path)
    loop = _one(program.tree, k="loop")
    turn = loop["body"]["value"]
    assert turn["result"]["name"] == "Bool"
    assert turn["show"][0]["n"] != "guide"
    assert loop["guard"]["interval_ms"] == 180_000
    assert loop["guard"]["deadline_site"].endswith(" / deadline")
    assert loop["guard"]["snapshot_site"].endswith(" / snapshot")
    assert [node["callee"] for node in _ast_nodes(loop["body"]["body"]["then"]) if node["k"] == "call"] == [
        "procedure:timing::build-docs", "procedure:timing::publish"]
    assert [node["callee"] for node in _ast_nodes(program.tree["body"]) if node["k"] == "call"] == [
        "procedure:timing::build-docs", "procedure:timing::publish"]


def test_named_and_literal_prompt_types(tmp_path):
    literal = compile_timing(tmp_path / "literal")
    named = compile_timing(tmp_path / "named", GUARD.replace('"Ready {now}?"', '(ready :q "ready")'))
    ordinary = compile_timing(tmp_path / "ordinary", '(reviewer "ready")', "String")
    literal_predicate = _one(literal.tree, timing_role="predicate")
    named_predicate = _one(named.tree, timing_role="predicate")
    ordinary_literal = _one(ordinary.tree, **{"class": "agent_turn"})
    assert literal_predicate["result"]["name"] == named_predicate["result"]["name"] == "Bool"
    assert ordinary_literal["result"]["name"] == "String"


def test_timer_is_lexical(tmp_path):
    body = f'(let* ((draft "outer")) {TIMER})'
    loaded = ClosedProgram.from_artifact(compile_timing(tmp_path, body, "List[VisitOutcome]").artifact())
    draft, checks, passes = _one(loaded.tree, k="par-group")["branches"]
    assert draft["name"] != "draft"
    assert passes["timer"]["source"] == draft["name"]
    assert passes["timer"]["source_site"] == draft["site"]
    assert passes["body"]["value"]["site"].startswith(passes["site"] + " / visit[*] / ")


def test_nested_guard_and_lexical_shadowing(tmp_path):
    inner = GUARD.replace("reviewer", "other").replace("(publish (build-docs))", "flag")
    body = f'(let* ((flag false) (other (agent provider))) {GUARD.replace("(publish (build-docs))", inner)})'
    program = ClosedProgram.from_artifact(compile_timing(tmp_path, body).artifact())
    outer, inner = [node for node in _ast_nodes(program.tree["body"]) if "guard" in node]
    assert inner["guard"]["snapshot_site"].count("loop:") == 2
    assert outer["guard"]["body_digest"] != inner["guard"]["body_digest"]
    tree = deepcopy(program.tree)
    outer, inner = [node for node in _ast_nodes(tree["body"]) if "guard" in node]
    inner["body"]["value"]["agent"]["n"] = outer["body"]["value"]["agent"]["n"]
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("body", [
    f'(let* ((alias reviewer)) {GUARD.replace("reviewer", "alias")})',
    f'(let* ((alias (if true reviewer reviewer))) {GUARD.replace("reviewer", "alias")})',
    f'(let* ((alias (if true reviewer reviewer))) {TIMER.replace("reviewer", "alias")})',
    f'(let* ((previous (reviewer "first"))) {GUARD})',
    f'(with-lead reviewer {GUARD})',
    f'(loop/recur ((state (loop-state (i Int 0)))) :max 2 (done {GUARD}))',
    f'(let* ((alias reviewer)) {TIMER.replace("reviewer", "alias")})',
    f'(with-lead reviewer {TIMER})',
    TIMER.replace("(tester (test-change))", "(reviewer (test-change))"),
    TIMER.replace("ctx draft", "ctx checks").replace("steer draft", "steer checks").replace("ctx checks", "ctx passes"),
    TIMER.replace("steer draft focus", "steer draft (author \"hidden\")"),
    GUARD.replace("(publish (build-docs))", "(continue state)"),
    GUARD.replace("when-ready", "__when-ready__"),
])
def test_ownership_and_private_syntax(tmp_path, body):
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path, body, "List[VisitOutcome]" if "every (ctx" in body else "Bool")
    assert all(d.code != "compiler_defect" for d in failure.value.diagnostics)


@pytest.mark.parametrize("body,result", [
    (GUARD.replace("(publish (build-docs))", "false"), "Bool"),
    (f'(if {GUARD} "yes" "no")', "String"),
    (f'(let* ((ignored {GUARD})) (author "after"))', "String"),
    (f'(string/concat {GUARD.replace("(publish (build-docs))", "(build-docs)")} (author "after"))', "String"),
    (f'(let* ((result (publish (build-docs)))) {GUARD.replace("(publish (build-docs))", "result")})', "Bool"),
    (GUARD.replace("(publish (build-docs))", "(loop/recur ((s (loop-state (i Int 0)))) :max 2 (done false))"), "Bool"),
    (TIMER.replace("(let* ((focus (reviewer (choose-focus) :context ctx)))\n        (steer draft focus))",
        '(steer draft "plain")'), "List[VisitOutcome]"),
    (TIMER.replace("(expose (author (write-change)))", '(let* ((x (author "x"))) (author "y"))')
        .replace("(steer draft focus)", "(reviewer (choose-focus) :context ctx)"), "List[VisitOutcome]"),
])
def test_composition(tmp_path, body, result):
    program = compile_timing(tmp_path, body, result)
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


@pytest.mark.parametrize("first", [True, False])
def test_guard_operand_keeps_the_local_halt_of_a_computed_path(tmp_path, first):
    declarations = """(defproc path ((g Guide)) -> Guide g)
      (defproc h () -> Bool (tester (ready :q "other")))
      (defproc f ((a Bool) (b Bool)) -> Bool a)"""
    guard = GUARD.replace("(guide)", "((path guide))")
    args = (guard, "(h)") if first else ("(h)", guard)
    program = compile_timing(tmp_path, f"(f {' '.join(args)})", declarations=declarations)
    loaded = ClosedProgram.from_artifact(program.artifact())
    nodes = list(_ast_nodes(loaded.tree["body"]))
    loop, = (node for node in nodes if "guard" in node)
    other, = (node for node in nodes if node.get("callee") == "procedure:timing::h")
    assert (nodes.index(loop) < nodes.index(other)) == first


@pytest.mark.parametrize("arm", ["(if true {} false)", "(if false true {})"])
@pytest.mark.parametrize("wrapper", ["(let* ((x {})) x)", "(take {})"])
def test_conditional_guard_local_halts(tmp_path, arm, wrapper):
    declarations = """(defproc path ((g Guide)) -> Guide g)
      (defproc take ((value Bool)) -> Bool value)"""
    guard = GUARD.replace("(guide)", "((path guide))")
    program = compile_timing(tmp_path, wrapper.format(arm.format(guard)), declarations=declarations)
    loaded = ClosedProgram.from_artifact(program.artifact())
    loop, = [node for node in _ast_nodes(loaded.tree["body"]) if "guard" in node]
    assert loop["body"]["value"]["timing_role"] == "predicate"


def test_guard_through_helper_after_effectful_instruction(tmp_path):
    declarations = """(defproc wait ((worker Agent) (g Guide)) -> Bool
        (let* ((instruction (author "instruction")))
          (when-ready (worker (ready :q instruction) :show (g) :every "5s" :max 2)
            (publish (build-docs)))))"""
    program = compile_timing(tmp_path, "(wait reviewer guide)", declarations=declarations)
    [definition] = [row for row in program.tree["definitions"].values()
        if any("guard" in node for node in _ast_nodes(row["body"]))]
    nodes = list(_ast_nodes(definition["body"]))
    loop = next(node for node in nodes if "guard" in node)
    instruction = next(node for node in nodes if node.get("class") == "provider")
    assert nodes.index(instruction) < nodes.index(loop)
    from orchestrator.planning import PlanRuleError, bound
    with pytest.raises(PlanRuleError):
        bound(program.tree, lambda _: 1)


@pytest.mark.parametrize("body,result", [(GUARD, "Bool"), (TIMER, "List[VisitOutcome]")])
def test_machine_refuses_unsupported_timing_before_dispatch(tmp_path, body, result):
    program = compile_timing(tmp_path, body, result)
    with pytest.raises(values.EvaluatedValueError) as failure:
        _machine_api().evaluate_closed_program(program,
            {"guide": "out/guide", "draft-dir": "draft", "test-dir": "test"},
            effect_handler=lambda *args: pytest.fail("premature effect"))
    assert failure.value.code == "timing_runtime_unavailable"


def test_dry_run_reports_checked_timing_sites(tmp_path, monkeypatch):
    from orchestrator.cli.commands import evaluated

    lines = []
    monkeypatch.setattr(evaluated, "say", lines.append)
    for body, result in [(GUARD, "Bool"), (TIMER, "List[VisitOutcome]")]:
        program = compile_timing(tmp_path, body, result)
        evaluated._describe_dry_run_access(program)
        descriptor = _one(program.tree, k="loop")["guard"] if body == GUARD else (
            _one(program.tree, k="par-group")["branches"][-1]["timer"])
        assert all(value in "\n".join(lines) for key, value in descriptor.items() if key.endswith("_site"))
        assert str(descriptor["interval_ms"]) in "\n".join(lines)


@pytest.mark.parametrize("body,result", [
    (GUARD.replace("(guide)", "((source guide) guide)"), "Bool"),
    (GUARD.replace("(guide)", "()"), "Bool"),
    (GUARD.replace("(publish (build-docs))", '(parallel ((one true) (two false)) one)'), "Bool"),
    (f'(if false {GUARD} false)', "Bool"),
    (f'(let* ((flag true)) (if flag {GUARD} false))', "Bool"),
    (f'(let* ((reviewer (agent provider))) {GUARD})', "Bool"),
    (f'(let* ((reviewer (agent provider))) (string/concat (author "before") '
        f'{GUARD.replace("(publish (build-docs))", "(build-docs)")}))', "String"),
    (f'(let* ((reviewer (agent provider))) (summarize '
        f'{GUARD.replace("(publish (build-docs))", "(build-docs)")} (author "after")))', "String"),
    (TIMER.replace("(steer draft focus)", "(reviewer (next :q focus) :context ctx)"), "List[VisitOutcome]"),
    (TIMER.replace("ctx", "local"), "List[VisitOutcome]"),
])
def test_timing_in_nested_owners(tmp_path, body, result):
    declarations = """(defproc source ((g Guide)) -> Guide g)
        (defproc summarize ((a String) (b String)) -> String (string/concat a b))
        (defprompt next (:fills (q :text)) -> String "{q}")"""
    program = compile_timing(tmp_path, body, result, declarations)
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


@pytest.mark.parametrize("body,result", [
    (TIMER.replace("(steer draft focus)", "(steer draft draft-dir)"), "List[VisitOutcome]"),
    (TIMER.replace("(choose-focus)", "(ready :q draft-dir)"), "List[VisitOutcome]"),
    (TIMER.replace("(choose-focus)", "(next :q ctx)"), "List[VisitOutcome]"),
    (TIMER.replace("(choose-focus)", "(next :q (author \"hidden\"))"), "List[VisitOutcome]"),
    (GUARD.replace("(publish (build-docs))", "(continue state)"), "Bool"),
    (GUARD.replace("(publish (build-docs))", "(done false)"), "Bool"),
    (GUARD.replace("(publish (build-docs))", "(if true false 2)"), "Bool"),
    (GUARD.replace("(publish (build-docs))", "(let* ((r (reviewer \"reuse\"))) false)"), "Bool"),
])
def test_invalid_timing_uses_are_source_diagnostics(tmp_path, body, result):
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path, body, result, '(defprompt next (:fills (q :text)) -> String "{q}")')
    assert all(d.code != "compiler_defect" for d in failure.value.diagnostics)


def test_unqualified_names_stay_lexical(tmp_path):
    declarations = """(defproc every ((x String)) -> String x)
      (defproc steer ((x String)) -> String x)"""
    program = compile_timing(tmp_path, '(parallel ((work (every "original"))) (steer work))', "String", declarations)
    assert "timer" not in _one(program.tree, k="par-group")["branches"][0]
    assert all("guard" not in node for node in _ast_nodes(program.tree["body"]))


def test_steering_source_must_be_direct_even_after_resiting(tmp_path):
    from orchestrator.contracts.closed_program.sites import assign_sites

    tree = deepcopy(compile_timing(tmp_path, TIMER, "List[VisitOutcome]").tree)
    draft, checks, passes = _one(tree, k="par-group")["branches"]
    draft["body"] = {"k": "if", "cond": {"k": "lit", "v": True, "type": {"kind": "primitive", "name": "Bool"}},
        "then": draft["body"], "else": deepcopy(checks["body"])}
    tree["sites"] = [list(row) for row in assign_sites(tree)]
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_guard_witness_rejects_relocated_effect_even_after_resiting(tmp_path):
    from orchestrator.contracts.closed_program.sites import assign_sites

    tree = deepcopy(compile_timing(tmp_path).tree)
    loop = _one(tree, k="loop")
    join = loop["body"]["body"]["then"]
    moved = join["body"]
    join["body"] = moved["body"]
    moved["body"] = tree["body"]
    tree["body"] = moved
    tree["sites"] = [list(row) for row in assign_sites(tree)]
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_forged_monitor_uses_lead_allocation(tmp_path):
    body = f'(let* ((lead (agent provider))) (with-lead lead {TIMER}))'
    tree = deepcopy(compile_timing(tmp_path, body, "List[VisitOutcome]").tree)
    turn = _one(tree, timing_role="monitor")
    turn["agent"]["n"] = _one(tree, k="lead-scope")["agent"]["n"]
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("first", [True, False])
def test_guard_keeps_argument_order(tmp_path, first):
    guard = GUARD.replace("(publish (build-docs))", "(build-docs)")
    args = (guard, '(author "sibling")') if first else ('(author "sibling")', guard)
    body = f'(summarize {" ".join(args)})'
    declarations = '(defproc summarize ((a String) (b String)) -> String (string/concat a b))'
    tree = compile_timing(tmp_path, body, "String", declarations).tree
    nodes = tuple(_ast_nodes(tree["body"]))
    loop = _one(tree, k="loop")
    sibling = _one(tree, **{"class": "provider"})
    assert (nodes.index(loop) < nodes.index(sibling)) == first
    assert sibling not in tuple(_ast_nodes(loop["body"]))
    assert loop["@"]["span"].startswith(str(tmp_path))
    assert loop["body"]["value"]["@"]["span"].startswith(str(tmp_path))


def test_waiting_on_an_outer_loop_transfer_is_rejected(tmp_path):
    for transfer in ("(continue s)", "(done true)"):
        guard = GUARD.replace("(publish (build-docs))", transfer)
        body = f'(loop/recur ((s (loop-state (i Int 0)))) :max 2 (done {guard}))'
        with pytest.raises(LispFrontendCompileError) as failure:
            compile_timing(tmp_path, body)
        assert all(d.code != "compiler_defect" for d in failure.value.diagnostics)


def test_timer_cannot_target_a_timer_or_a_cousin(tmp_path):
    for source in ("passes", "external"):
        timer = f'(every (ctx {source}) :interval "1s" :max 2 (reviewer (choose-focus) :context ctx))'
        body = TIMER.replace("focus)))))", f'focus)))) (other {timer}))')
        body = f'(parallel ((external (author "outer")) (inner {body})) inner)'
        with pytest.raises(LispFrontendCompileError) as failure:
            compile_timing(tmp_path, body, "List[VisitOutcome]")
        assert all(d.code != "compiler_defect" for d in failure.value.diagnostics)


@pytest.mark.parametrize("kind", ["guard", "timer"])
def test_timing_ownership_follows_distinct_helper_activations(tmp_path, kind):
    if kind == "guard":
        declaration = """(defproc wait ((worker Agent) (g Guide)) -> Bool
          (let* ((instruction (author "instruction")))
            (when-ready (worker (ready :q instruction) :show (g) :every "5s" :max 2)
              (publish (build-docs)))))"""
        call, result = "(wait reviewer guide)", "Bool"
    else:
        visit = TIMER.replace("reviewer", "worker").replace("(steer draft focus)",
            "(worker (choose-focus) :context ctx)")
        declaration = f"""(defproc monitor ((worker Agent) (draft-dir String) (test-dir String))
          -> List[VisitOutcome] {visit})"""
        call, result = "(monitor reviewer draft-dir test-dir)", "List[VisitOutcome]"
    repeated = f"(let* ((first {call})) {call})"
    distinct = f'(let* ((second (agent provider)) (first {call})) {call.replace("reviewer", "second")})'
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path / "repeated", repeated, result, declaration)
    assert any(d.code == "timing_ownership" for d in failure.value.diagnostics)

    program = compile_timing(tmp_path / "distinct", distinct, result, declaration)
    loaded = ClosedProgram.from_artifact(program.artifact())
    tree = deepcopy(loaded.tree)
    calls = [node for node in _ast_nodes(tree["body"]) if node["k"] == "call"]
    assert len(calls) == 2 and calls[0]["callee"] == calls[1]["callee"]
    assert calls[0]["frame"] != calls[1]["frame"]
    calls[1]["args"][0] = deepcopy(calls[0]["args"][0])
    with pytest.raises(ClosedProgramInvalid) as failure:
        ClosedProgram.from_artifact(json.dumps(tree))
    assert failure.value.rule == "timing_ownership"


@pytest.mark.parametrize("kind", ["group", "explicit", "inferred"])
def test_ordinary_local_procedure_keeps_its_generated_name(tmp_path, kind):
    from tests.test_workflow_lisp_let_proc_bindings import (
        MODULE, _compile_evaluated, _local_bases, _write_case, compile_typed_program,
    )

    if kind == "group":
        typed = _compile_evaluated(tmp_path, "(let-proc ((hook ((x Int)) -> Int (parallel ((work x)) work))) (hook 1))")
        expected = "%let-proc.run.hook.1e18be9bddfb"
    else:
        capture = ":captures (offset)" if kind == "explicit" else ""
        body = f"""(let-proc ((hook ((x Int)) -> Int {capture}
              (provider-result reviewer :prompt review_prompt :inputs (x offset) :returns Int)))
              (apply-int (proc-ref hook) offset))"""
        path = _write_case(tmp_path, body, params="((offset Int) (reviewer String) (review_prompt String))")
        (tmp_path / "review.md").write_text("Inputs.\n")
        typed = compile_typed_program(path, entry_workflow=f"{MODULE}::run", source_roots=(tmp_path,),
            workspace_root=tmp_path, command_boundaries={}, provider_externs={"reviewer": "codex"},
            prompt_externs={"review_prompt": "review.md"})
        expected = "%let-proc.run.hook.f99e45714d49"
    local, = _local_bases(typed)
    assert local.definition.generated_local_procedure.generated_name == expected


def test_present_timing_fields_contribute_to_local_identity(tmp_path):
    from dataclasses import replace
    from orchestrator.workflow_lisp.expressions import NamedBranch, ProviderResultExpr, TimerSpec
    from orchestrator.workflow_lisp.procedure_typecheck import _semantic_identity
    from tests.test_workflow_lisp_let_proc_bindings import _compile_evaluated, _local_bases

    typed = _compile_evaluated(tmp_path, "(let-proc ((hook ((x Int)) -> Int (parallel ((work x)) work))) (hook 1))")
    local, = _local_bases(typed)
    branch = local.typed_body.expr.branches[0]
    assert isinstance(branch, NamedBranch)
    timer = TimerSpec(source="work", context="ctx", interval_ms=1000, max_visits=2, action="check")
    assert _semantic_identity(branch) != _semantic_identity(replace(branch, timer=timer))

    turn = ProviderResultExpr(provider=branch.body, prompt=branch.body, inputs=(), returns_type_name="String",
        span=branch.body.span, form_path=branch.body.form_path)
    assert _semantic_identity(turn) != _semantic_identity(replace(turn, timing_role="monitor"))


@pytest.mark.parametrize("focus", ["focus", '"literal"'])
def test_steer_argument_cannot_hide_an_unscoped_monitor(tmp_path, focus):
    visit = TIMER[TIMER.index("(let*"):TIMER.index("focus)))))") + len("focus))")]
    body = TIMER.replace(visit, f"(steer draft (let* ((focus (reviewer (choose-focus)))) {focus}))")
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path, body, "List[VisitOutcome]")
    assert any(d.code == "timing_steer" for d in failure.value.diagnostics)


def test_helper_formals_must_not_alias_a_timed_agent(tmp_path):
    visit = TIMER.replace("reviewer", "worker").replace("(steer draft focus)",
        "(other (choose-focus) :context ctx)")
    declaration = f"""(defproc monitor ((worker Agent) (other Agent) (draft-dir String) (test-dir String))
        -> List[VisitOutcome] {visit})"""
    result = "List[VisitOutcome]"
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_timing(tmp_path / "alias", "(monitor reviewer reviewer draft-dir test-dir)", result, declaration)
    assert any(d.code == "timing_ownership" for d in failure.value.diagnostics)
    distinct = '(let* ((second (agent provider))) (monitor reviewer second draft-dir test-dir))'
    tree = deepcopy(compile_timing(tmp_path / "distinct", distinct, result, declaration).tree)
    call = _one(tree, k="call")
    call["args"][1] = deepcopy(call["args"][0])
    with pytest.raises(ClosedProgramInvalid) as failure:
        ClosedProgram.from_artifact(json.dumps(tree))
    assert failure.value.rule == "timing_ownership"


def test_ordinary_helper_can_use_two_formals_for_one_agent(tmp_path):
    declaration = """(defproc monitor ((worker Agent) (other Agent)) -> String
        (let* ((first (worker (choose-focus)))) (other (choose-focus))))"""
    program = compile_timing(tmp_path, "(monitor reviewer reviewer)", "String", declaration)
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


def test_steering_source_must_return_directly_after_the_turn(tmp_path):
    tree = deepcopy(compile_timing(tmp_path, TIMER, "List[VisitOutcome]").tree)
    source = _one(tree, k="par-group")["branches"][0]["body"]
    assert source["value"]["class"] == "provider" and source["body"]["k"] == "halt"
    source["body"] = {"k": "let", "name": "ignored",
        "value": {"k": "lit", "v": "post", "type": {"kind": "primitive", "name": "String"}},
        "body": source["body"]}
    with pytest.raises(ClosedProgramInvalid) as failure:
        ClosedProgram.from_artifact(json.dumps(tree))
    assert failure.value.rule == "timing_timer"
