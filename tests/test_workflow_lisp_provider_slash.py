"""Compile bare provider commands through the checked provider effect."""

import json

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.workflow_lisp_closed_program_helpers import build


def compile_call(root, call, *, declarations="", returns="String"):
    return build(root, f"""(workflow-lisp (:language "0.1") (:target-dsl "TARGET")
  (defmodule slash) (export run)
  (defprompt task (:fills) -> String "work") {declarations}
  (defworkflow run ((focus String)) -> {returns}
    {call}))""", providers={"providers.codex": "codex"})


def provider_nodes(tree):
    for body in [tree["body"], *(definition["body"] for definition in tree["definitions"].values())]:
        yield from (node for node in _ast_nodes(body) if node.get("class") == "provider")


def test_slash_command_has_a_checked_provider_site_and_no_synthetic_prompt(tmp_path):
    program = compile_call(tmp_path, "(providers.codex /review)")
    (node,) = provider_nodes(program.tree)
    assert node["prompt"] == {"slash_command": "/review"}
    assert node["provider"] == "codex"
    assert node["inputs"] == []
    assert node["result"] == {"kind": "primitive", "name": "String"}
    assert node["repeat"] == "rerun"
    assert node["@"]["span"].endswith("slash.orc:5:5")
    assert len(program.sites) == 1
    assert ClosedProgram.from_artifact(program.artifact()).digest == program.digest


def test_lexical_provider_specializes_a_slash_command_with_input_and_policy(tmp_path):
    declaration = """(defproc invoke ((p Provider) (text String)) -> String
      (p /skill:triage.v2 text :model "gpt-6" :effort "low" :timeout-sec 12))"""
    program = compile_call(tmp_path, "(invoke providers.codex focus)", declarations=declaration)
    (node,) = provider_nodes(program.tree)
    assert node["prompt"] == {"slash_command": "/skill:triage.v2"}
    assert node["inputs"][0][1] == "canonical-json"
    assert node["inputs"][0][2]["k"] == "name"
    assert node["provider"] == "codex"
    assert {key: value["v"] for key, value in node["policy"].items()} == {
        "model": "gpt-6", "effort": "low", "timeout_sec": 12,
    }


@pytest.mark.parametrize("call", [
    "(providers.codex /../../review)",
    "(providers.codex /review..local)",
    "(providers.codex /review//local)",
    "(providers.codex /révision)",
    "(providers.codex /-review)",
])
def test_invalid_command_is_diagnosed_at_the_token(tmp_path, call):
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, call)
    (diagnostic,) = stopped.value.diagnostics
    assert diagnostic.code == "provider_slash_command_invalid"
    assert diagnostic.span.start.line == 5
    assert diagnostic.span.start.column == 22


@pytest.mark.parametrize("policy", ["", ' :model "gpt-6"'])
@pytest.mark.parametrize(("operands", "expansion", "code"), [
    ("(expand) focus", "/Invalid//command", "provider_slash_command_invalid"),
    ("/review focus (expand)", '"extra"', "provider_slash_arity_invalid"),
])
def test_slash_diagnostic_retains_macro_operand_provenance(tmp_path, policy, operands, expansion, code):
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, f"(providers.codex {operands}{policy})",
                     declarations=f"(defmacro expand () {expansion})")
    (diagnostic,) = stopped.value.diagnostics
    assert diagnostic.code == code
    source = (tmp_path / "slash.orc").read_text(encoding="utf-8")
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == expansion
    assert [frame.macro_name for frame in diagnostic.expansion_stack] == ["expand"]


@pytest.mark.parametrize(("call", "code"), [
    ("(providers.codex /review 1)", "provider_slash_input_type_invalid"),
    ("(providers.codex /review focus focus)", "provider_slash_arity_invalid"),
    ('(providers.codex /review (providers.codex (task)))', "provider_slash_input_effectful"),
    ("(providers.codex /review :delivery :two-turn)", "provider_slash_keyword_invalid"),
    ("(providers.codex /review :returns Int)", "provider_slash_keyword_invalid"),
    ("(let* ((reviewer (agent providers.codex))) (reviewer /review))", "provider_slash_provider_invalid"),
    ("(focus /review :timeout-sec 2)", "provider_slash_provider_invalid"),
])
def test_slash_call_refuses_unsupported_operands(tmp_path, call, code):
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, call)
    assert stopped.value.diagnostics[0].code == code


def test_macro_cannot_introduce_a_slash_command_effect(tmp_path):
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, "(ask focus)",
                     declarations="(defmacro ask (text) (providers.codex /review text))")
    assert stopped.value.diagnostics[0].code == "macro_hidden_effect"


def test_authored_slash_call_survives_a_macro_argument_and_a_pure_string_expression(tmp_path):
    program = compile_call(tmp_path, '(pass (providers.codex /review (if true focus "work")))',
                           declarations="(defmacro pass (body) body)")
    (node,) = provider_nodes(program.tree)
    assert len(node["inputs"]) == 1
    assert node["prompt"] == {"slash_command": "/review"}


def test_observer_cannot_use_a_slash_command_as_its_reviewer(tmp_path):
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, """(let* ((reviewer (agent providers.codex)))
          (with-observer (reviewer :every "1s" :max 2) /review (providers.codex (task))))""")
    assert stopped.value.diagnostics[0].code == "observer_slash_command"


def test_quoted_slash_and_lexical_slash_name_keep_ordinary_prompt_semantics(tmp_path):
    source = '(let* ((half (/ 8.0 2.0))) (providers.codex "/review"))'
    ordinary = compile_call(tmp_path, source)
    (node,) = provider_nodes(ordinary.tree)
    assert set(node["prompt"]) == {"template", "fills"}
    assert node["result_mode"] == "text"
    declaration = """(defprompt ask (:fills (text :text)) -> String "{text}")
      (defproc wrap ((/review Prompt[String])) -> String (providers.codex /review))"""
    lexical = compile_call(tmp_path, "(wrap (ask :text focus))", declarations=declaration)
    (node,) = provider_nodes(lexical.tree)
    assert set(node["prompt"]) == {"template", "fills"}


def test_slash_prefixed_field_passes_to_an_ordinary_procedure_reference(tmp_path):
    declaration = """
      (defrecord R (field String))
      (defproc keep ((text String)) -> String text)"""
    program = compile_call(tmp_path,
        "(let* ((f (proc-ref keep)) (/r (record R :field focus))) (f /r.field))",
        declarations=declaration)
    assert program.sites == ()


def test_slash_prefixed_enum_passes_to_an_ordinary_procedure_reference(tmp_path):
    declaration = """
      (defenum /State Ready)
      (defproc keep ((state /State)) -> String "ready")"""
    program = compile_call(tmp_path,
        "(let* ((f (proc-ref keep))) (f /State.Ready))",
        declarations=declaration)
    assert program.sites == ()


@pytest.mark.parametrize("mutation", [
    {"prompt": {"slash_command": "/../review"}},
    {"prompt": {"slash_command": 1}},
    {"prompt": {"slash_command": "/review", "fills": []}},
    {"policy": {"delivery": {"k": "lit", "v": "composed", "type": {"kind": "primitive", "name": "String"}}}},
    {"policy": {"delivery": {"k": "lit", "v": [], "type": {"kind": "primitive", "name": "String"}}}},
    {"dependencies": {"required": [], "optional": [], "position": "append", "instruction": None}},
    {"inputs": [["focus", "canonical-json", {"k": "lit", "v": 1, "type": {"kind": "primitive", "name": "Int"}}]]},
    {"inputs": [["focus", "posix-path-line", {"k": "lit", "v": "src", "type": {
        "kind": "primitive", "name": "String",
    }}]]},
    {"inputs": [["one", "canonical-json", {"k": "name", "n": "focus"}],
                ["two", "canonical-json", {"k": "name", "n": "focus"}]]},
    {"contract": {"kind": "output_bundle", "payload": {"fields": [
        {"name": "__result__", "json_pointer": "", "type": "string", "path": "/other.json"},
    ]}}},
])
def test_closed_checker_refuses_a_forged_slash_command_effect(tmp_path, mutation):
    program = compile_call(tmp_path, "(providers.codex /review)")
    (node,) = provider_nodes(program.tree)
    assert ClosedProgram.from_artifact(program.artifact()).sites == program.sites
    node.update(mutation)
    with pytest.raises(ClosedProgramInvalid) as refusal:
        ClosedProgram.from_artifact(json.dumps(program.tree))
    assert refusal.value.rule in {"effect_shape", "effect_contract"}


def test_closed_checker_refuses_a_slash_command_on_an_agent_turn(tmp_path):
    program = compile_call(tmp_path, '(let* ((a (agent providers.codex))) (a (task)))')
    (turn,) = [node for node in _ast_nodes(program.tree["body"]) if node.get("class") == "agent_turn"]
    assert turn["result_mode"] == "checked"
    turn["prompt"] = {"slash_command": "/review"}
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(program.artifact())


def test_bare_command_can_project_its_result_but_quoted_data_cannot(tmp_path):
    declarations = '(defpath Results :kind relpath :under ".orchestrate/runs" :must-exist false)'
    template = "(let* ((r (providers.codex {}))) (provider-bundle-path r :as Results))"
    program = compile_call(tmp_path, template.format("/review"), declarations=declarations, returns="Results")
    (node,) = provider_nodes(program.tree)
    assert "contract" in node and "result_mode" not in node

    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_call(tmp_path, template.format('"/review ok"'), declarations=declarations, returns="Results")
    assert stopped.value.diagnostics[0].code == "provider_bundle_path_source_invalid"
