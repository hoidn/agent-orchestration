from copy import deepcopy
import json

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.planning import PlanRuleError, bound
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.test_workflow_lisp_observer import groups
from tests.workflow_lisp_closed_program_helpers import build


EXAMPLE = """(let* ((lead (agent provider)))
  (with-lead lead
    (let* ((brief (lead (scope-change))))
      (parallel
        ((draft :workspace "draft" (expose (author (write-change :brief brief))))
         (checks :workspace "checks" (tester (test-change :brief brief))))
        (summarize draft checks)))))"""
PROVIDERS = {"provider": "probe-provider", "author": "author-provider", "tester": "tester-provider"}


def source(body, declarations="", *, result="String"):
    return f"""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule live) (export run)
      (defprompt scope-change (:fills) -> String "Scope.")
      (defprompt write-change (:fills (brief :text)) -> String "Write {{brief}}.")
      (defprompt test-change (:fills (brief :text)) -> String "Test {{brief}}.")
      (defproc summarize ((text String) (checks String)) -> String (string/concat text checks))
      {declarations}
      (defworkflow run () -> {result} {body}))"""


def compile_live(tmp_path, body=EXAMPLE, declarations="", **options):
    return build(tmp_path, source(body, declarations, **options), providers=PROVIDERS)


def test_checked_scope(tmp_path):
    program = compile_live(tmp_path)
    loaded = ClosedProgram.from_artifact(program.artifact())
    group, = groups(loaded)
    assert group["version"] == 2
    assert [b["name"] for b in group["branches"]] == ["draft", "checks"]
    scope, = [node for node in _ast_nodes(loaded.tree["body"]) if node["k"] == "lead-scope"]
    assert scope["agent"]["n"] == "lead"
    assert scope["result"] == group["result"]
    assert len({scope["site"], scope["responder_site"], scope["operator_site"]}) == 3
    draft, checks = group["branches"]
    writer, = [node for node in _ast_nodes(draft["body"]) if node.get("class") == "provider"]
    reader, = [node for node in _ast_nodes(checks["body"]) if node.get("class") == "provider"]
    assert writer["expose"] is True
    assert "expose" not in reader
    assert loaded.digest == program.digest


@pytest.mark.parametrize("mutation", ["lead", "duplicate", "binder", "scope-site", "responder-site",
    "operator-site", "branch-site", "malformed-branch", "missing-join", "exposure", "exposure-on-allocation",
    "exposure-outside-branch", "branch-dependency", "join-effect"])
def test_scope_forgery(tmp_path, mutation):
    program = compile_live(tmp_path)
    tree = deepcopy(program.tree)
    nodes = tuple(_ast_nodes(tree["body"]))
    scope, = [node for node in nodes if node["k"] == "lead-scope"]
    group, = [node for node in nodes if node["k"] == "par-group"]
    draft, checks = group["branches"]
    writer, = [node for node in _ast_nodes(draft["body"]) if node.get("class") == "provider"]
    if mutation == "lead":
        scope["agent"]["n"] = "unknown"
    elif mutation == "duplicate":
        checks["name"] = draft["name"]
    elif mutation == "binder":
        draft["name"] = "forged"
    elif mutation in {"scope-site", "responder-site", "operator-site"}:
        scope[{"scope-site": "site", "responder-site": "responder_site", "operator-site": "operator_site"}[mutation]] = "forged"
    elif mutation == "branch-site":
        draft["site"] = checks["site"]
    elif mutation == "malformed-branch":
        group["branches"] = [None]
    elif mutation == "missing-join":
        del group["join"]
    elif mutation == "exposure":
        writer["expose"] = "true"
    elif mutation.startswith("exposure-"):
        next(node for node in nodes if node.get("class") ==
             ("agent" if mutation == "exposure-on-allocation" else "agent_turn"))["expose"] = True
    elif mutation == "branch-dependency":
        writer["prompt"]["fills"][0]["value"]["n"] = checks["name"]
    else:
        group["join"] = deepcopy(draft["body"])
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("body", [
    '(with-lead "not an agent" "result")',
    '(with-lead (agent provider) "result")',
    '(expose (author "request"))',
    '(parallel ((draft (expose (if true (author "a") (author "b"))))) draft)',
    '(parallel ((draft (author "request"))) (tester "effectful join"))',
    '(parallel ((draft (author "request")) (checks draft)) checks)',
    '(parallel ((draft (agent provider))) "escaped result")',
    '(parallel ((draft (proc-ref summarize))) "escaped result")',
    '(parallel ((draft :workspace (author "workspace") "value")) draft)',
    '(parallel ((draft (author "a")) (checks (tester "b"))) draft)',
    '(parallel ((draft (hidden))) draft)',
    '(let* ((one (agent provider)) (alias one)) (parallel '
    '((draft :workspace "one" (one "A")) (checks :workspace "two" (alias "B"))) draft))',
])
def test_refuses_unsupported_live_forms(tmp_path, body):
    declarations = '(defproc hidden () -> String (provider-result author :prompt (scope-change) :delivery :two-turn))'
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_live(tmp_path, body, declarations)
    assert all(diagnostic.code != "compiler_defect" for diagnostic in failure.value.diagnostics)


@pytest.mark.parametrize("call", [
    "(author /review)",
    "(provider-result author :prompt (scope-change) :delivery :two-turn)",
    "(provider-result author :prompt (scope-change) :delivery :phased :timeout-sec 60)",
])
def test_checked_lead_refuses_unsupported_provider_transport(tmp_path, call):
    body = f"(let* ((lead (agent provider))) (with-lead lead {call}))"
    with pytest.raises(LispFrontendCompileError) as failure:
        compile_live(tmp_path, body)
    assert all(diagnostic.code != "compiler_defect" for diagnostic in failure.value.diagnostics)


def test_checked_lead_cannot_be_reloaded_with_split_delivery(tmp_path):
    call = "(provider-result author :prompt (scope-change) :delivery :composed)"
    body = f"(let* ((lead (agent provider))) (with-lead lead {call}))"
    tree = deepcopy(compile_live(tmp_path, body).tree)
    provider, = [node for node in _ast_nodes(tree["body"]) if node.get("class") == "provider"]
    provider["policy"]["delivery"]["v"] = "two-turn"
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_live_callable_precedence(tmp_path):
    declarations = """(defproc parallel ((x String)) -> String x)
        (defproc with-lead ((x String)) -> String (parallel x))"""
    program = compile_live(tmp_path,
        '(let* ((expose (agent author)) (first (expose "work"))) (with-lead first))', declarations)
    assert groups(program) == []
    assert all("expose" not in node for node in _ast_nodes(program.tree["body"]))


@pytest.mark.parametrize("name", ["with-lead", "expose"])
def test_local_procedure_shadows_live_form(tmp_path, name):
    from orchestrator.workflow.evaluated.machine import evaluate_closed_program

    body = f'(let-proc (({name} ((x Int)) -> Int (+ x 3))) ({name} 5))'
    program = compile_live(tmp_path, body, result="Int")
    assert evaluate_closed_program(program, {}, effect_handler=None).json_value() == 8


@pytest.mark.parametrize("name", ["with-lead", "expose"])
@pytest.mark.parametrize("has_fill", [False, True])
def test_prompt_application_shadows_live_form(tmp_path, name, has_fill):
    slots, fills, text = ('(word :text)', ':word "ready"', '{word}') if has_fill else ("", "", "ready")
    declarations = f'(defprompt {name} (:fills {slots}) -> String "{text}")'
    program = compile_live(tmp_path, f'(author ({name} {fills}))', declarations)
    provider, = [node for node in _ast_nodes(program.tree["body"]) if node.get("class") == "provider"]
    assert not provider.get("expose")
    assert len(provider["prompt"]["fills"]) == int(has_fill)


def test_helper_body_and_shadowed_branch_roundtrip(tmp_path):
    body = """(let* ((lead (agent provider)))
        (with-lead lead
          (let* ((draft "outer")
                 (result (parallel ((draft :workspace draft (worker draft))) draft)))
            (string/concat draft result))))"""
    declarations = """(defproc worker ((seed String)) -> String
        (let* ((first (author (write-change :brief seed))))
          (parallel ((nested (expose (author (write-change :brief first))))) nested)))"""
    program = compile_live(tmp_path, body, declarations)
    loaded = ClosedProgram.from_artifact(program.artifact())
    outer, inner = groups(loaded)
    branch, = outer["branches"]
    assert branch["label"] == "draft"
    assert branch["name"] != "draft"
    exposed, = [node for node in _ast_nodes(inner["branches"][0]["body"]) if node.get("expose")]
    assert exposed["class"] == "provider"
    assert loaded.sites == program.sites


def test_item_local_agent_with_sequential_turns(tmp_path):
    body = """(list/map-effect ((repo (list "a" "b"))) :max 2 :parallel 2 :workspace repo
        (let* ((worker (agent provider)))
          (with-lead worker
            (parallel ((draft (let* ((first (worker "first"))) (worker "second"))))
              draft))))"""
    program = compile_live(tmp_path, body, result="List[String]")
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


def test_item_local_agent_can_enter_lead_scope_through_helper(tmp_path):
    declaration = '(defproc use ((lead Agent)) -> String (with-lead lead (lead (scope-change))))'
    body = """(list/map-effect ((repo (list "a" "b"))) :max 2 :parallel 2 :workspace repo
        (let* ((local (agent provider))) (use local)))"""
    program = compile_live(tmp_path, body, declaration, result="List[String]")
    loaded = ClosedProgram.from_artifact(program.artifact())
    assert any(row["body"]["k"] == "lead-scope" for row in loaded.tree["definitions"].values())


def test_command_index_passes_through_live_owners(tmp_path):
    body = """(list/map-effect ((repo (list "a" "b"))) :max 2 :parallel 2 :workspace repo
        (let* ((lead (agent provider)))
          (with-lead lead
            (parallel ((draft (command-result fetch :argv ("python" "probe.py" "${loop.index}")
                :returns String))) draft))))"""
    program = compile_live(tmp_path, body, result="List[String]")
    loaded = ClosedProgram.from_artifact(program.artifact())
    mapped, = [node for node in _ast_nodes(loaded.tree["body"]) if node["k"] == "par-map"]
    command, = [node for node in _ast_nodes(mapped["body"]) if node.get("class") == "command"]
    slot, = [slot for plan in command["argv_transport"] for slot in plan.get("parts", []) if slot["kind"] == "slot"]
    assert slot["value"]["n"] == mapped["index"]


def test_agent_ownership_follows_helper_arguments(tmp_path):
    declaration = '(defproc use ((worker Agent)) -> String (worker (scope-change)))'
    body = """(let* ((first (agent provider)) (second (agent provider)))
        (parallel ((a :workspace "a" (use first)) (b :workspace "b" (use second))) b))"""
    compile_live(tmp_path / "distinct", body, declaration)
    shared = body.replace("(use second)", "(use first)")
    with pytest.raises(LispFrontendCompileError, match="live_agent_ownership"):
        compile_live(tmp_path / "shared", shared, declaration)


def test_specialized_prompt_retains_lead_and_exposure(tmp_path):
    declaration = """(defproc work ((lead Agent) (prompt Prompt[String])) -> String
        (with-lead lead (parallel ((draft (expose (lead prompt)))) draft)))"""
    body = '(let* ((lead (agent provider))) (work lead (scope-change)))'
    program = ClosedProgram.from_artifact(compile_live(tmp_path, body, declaration).artifact())
    definition, = [row for row in program.tree["definitions"].values()
        if row["body"]["k"] == "lead-scope"]
    scope = definition["body"]
    assert scope["agent"]["n"] == definition["params"][0][0]
    assert scope["origins"] == ["author-provider", "probe-provider", "tester-provider"]
    assert scope["responder_site"] == "lead-scope:lead / responder[*]"
    assert scope["operator_site"] == "lead-scope:lead / operator[*]"
    assert any(node.get("class") == "agent_turn" and node.get("expose")
        for node in _ast_nodes(scope["body"]))


@pytest.mark.parametrize("body", [EXAMPLE, '(parallel ((draft "ok")) draft)'])
def test_live_controls_have_no_plan_bound(tmp_path, body):
    program = compile_live(tmp_path, body)
    with pytest.raises(PlanRuleError, match="scoped live interaction"):
        bound(program.tree, lambda _: 1)


def test_hidden_host_suspension_is_refused(tmp_path):
    declaration = '(defproc hidden () -> HostReply[String] (request-input "Question?" :returns String))'
    text = source('(parallel ((draft (hidden))) "done")', declaration).replace(
        "(defmodule live) (export run)", "(defmodule live) (import std/host :only (HostReply)) (export run)")
    with pytest.raises(LispFrontendCompileError, match="live_concurrent_effect"):
        build(tmp_path, text, providers=PROVIDERS)


def test_group_scheduling_is_an_inferred_effect(tmp_path):
    declaration = '(defproc hidden () -> String (parallel ((inner "answer")) inner))'
    body = '(parallel ((outer "ready")) (hidden))'
    with pytest.raises(LispFrontendCompileError, match="live_group_join") as failure:
        compile_live(tmp_path, body, declaration)
    assert failure.value.diagnostics[0].phase != "lowering"


_PURE_MAP = '(list/map-effect ((item (list "a"))) :max 1 :parallel 1 :workspace item item)'


@pytest.mark.parametrize("position", ["workspace", "join"])
@pytest.mark.parametrize("helper", [False, True])
def test_parallel_map_cannot_schedule_in_named_group_pure_context(tmp_path, position, helper):
    value = f'(let* ((items {_PURE_MAP})) "out")'
    declaration = f'(defproc work () -> String {value})' if helper else ""
    value = '(work)' if helper else value
    body = (f'(parallel ((draft :workspace {value} "ready")) draft)' if position == "workspace"
            else f'(parallel ((draft "ready")) {value})')
    with pytest.raises(LispFrontendCompileError, match=f"live_group_{position}"):
        compile_live(tmp_path, body, declaration)


@pytest.mark.parametrize("position", ["workspace", "join"])
def test_checked_named_group_rejects_forged_parallel_map(tmp_path, position):
    program = compile_live(tmp_path / "group", '(parallel ((draft "ready")) draft)')
    mapped = compile_live(tmp_path / "map", _PURE_MAP, result="List[String]")
    tree = deepcopy(program.tree)
    group = tree["body"]
    scheduled = {"k": "join", "name": "target", "params": [["batch", mapped.tree["result"]]],
        "result": mapped.tree["result"], "body": mapped.tree["body"], "cont": group["join"]}
    if position == "workspace":
        scheduled["cont"] = {"k": "halt", "value": {"k": "lit", "v": "out", "type": group["result"]}}
        group["branches"][0]["workspace"] = {"k": "block", "body": scheduled}
    else:
        group["join"] = scheduled
    with pytest.raises(ClosedProgramInvalid, match=f"live_group_{position}"):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("collection", [False, True])
def test_checked_named_group_rejects_nontransportable_branch_result(tmp_path, collection):
    program = compile_live(tmp_path, '(parallel ((draft "ready")) "done")')
    tree = deepcopy(program.tree)
    branch, = tree["body"]["branches"]
    descriptor = {"kind": "primitive", "name": "Json"}
    value = {"draft": "ready"}
    if collection:
        descriptor = {"kind": "list", "item": descriptor}
        value = [value]
    branch["result"] = descriptor
    branch["body"]["value"] = {"k": "lit", "v": value, "type": descriptor}
    with pytest.raises(ClosedProgramInvalid, match="live_result_type"):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize("body", [
    '(let* ((lead (agent provider))) (if (with-lead lead true) "yes" "no"))',
    '(if (parallel ((ready true)) ready) "yes" "no")',
])
def test_condition_binds_the_complete_live_scope(tmp_path, body):
    program = compile_live(tmp_path, body)
    loaded = ClosedProgram.from_artifact(program.artifact())
    assert any(node["k"] in {"lead-scope", "par-group"} for node in _ast_nodes(loaded.tree["body"]))
