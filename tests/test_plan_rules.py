"""The plan rules and the bound: what a plan may contain and the largest number of steps its card states."""
from __future__ import annotations

import ast
import json
import shutil
from pathlib import Path

import pytest

from orchestrator.contracts.closed_program import node_walk
from orchestrator.planning import (
    AST_BOUND, EXEC_PREFIX, VALUE_BOUND, PlanRuleError, bound, check_plan, load_bindings, plan_rule_refusals,
    write_manifests,
)
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from tests.test_plan_apply_cli import BINDINGS, demo_plan

CHECKOUT = Path(__file__).resolve().parents[1]
FIXTURES = CHECKOUT / "tests" / "fixtures" / "plan_apply"
KIT_BINDINGS = CHECKOUT / "experiments" / "plan_apply_check" / "plan-bindings.json"


def plan_dir(tmp_path: Path, source: str, bindings: dict | Path = BINDINGS):
    """A plan directory holding `source` and the manifests of `bindings`; the working directory is tmp_path."""
    bindings_file = tmp_path / "plan-bindings.json"
    if isinstance(bindings, Path):
        shutil.copyfile(bindings, bindings_file)
    else:
        bindings_file.write_text(json.dumps(bindings), encoding="utf-8")
    loaded = load_bindings(bindings_file)
    directory = tmp_path / "plan"
    directory.mkdir()
    (directory / "plan.orc").write_text(source, encoding="utf-8")
    write_manifests(loaded, directory)
    return directory, loaded


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def closed(tmp_path: Path, source: str, bindings=BINDINGS) -> dict:
    directory, loaded = plan_dir(tmp_path, source, bindings)
    result = check_plan(directory, loaded)
    assert result.accepted, result.report
    return result.closed_program


def refusal_code(tmp_path: Path, source: str, bindings=BINDINGS) -> str:
    directory, loaded = plan_dir(tmp_path, source, bindings)
    result = check_plan(directory, loaded)
    assert not result.accepted
    return result.report.split("[", 1)[1].split("]", 1)[0]


def is_site(site: str):
    return lambda node: int(node.get("site") == site)


def is_agent(node: dict) -> int:
    return int(node.get("class") == "provider")


def test_bound_of_the_demo_plan_is_ten(tmp_path):
    assert bound(closed(tmp_path, demo_plan()), lambda node: 1) == 10


def test_bound_of_panel_review_is_seventeen(tmp_path):
    examples = CHECKOUT / "workflows" / "examples"
    built = build_closed_program_bundle(FrontendBuildRequest(
        source_path=examples / "panel_review.orc", entry_workflow="panel_review::run",
        provider_externs_path=examples / "inputs" / "panel_review" / "providers.json", workspace_root=tmp_path))
    program = json.loads(Path(built.artifact_path).read_text(encoding="utf-8"))
    assert bound(program, lambda node: 1) == 17


def test_the_demo_plan_bounds_seven_agent_steps_and_three_commands(tmp_path):
    program = closed(tmp_path, demo_plan())
    assert bound(program, is_agent) == 7
    assert bound(program, lambda node: int(node.get("class") == "command")) == 3


def test_plan_refuses_native_provider_command(tmp_path):
    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule plan) (export run)
      (defworkflow run ((job String)) -> String
        (providers.worker /review :model "claude-sonnet-5-5" :effort "high")))"""
    assert refusal_code(tmp_path, source) == "plan_effect_unsupported"


def test_job_3_of_l1_maps_at_most_four_items(tmp_path):
    """The accepted plan of L1 job 3 maps over (list/take split.steps 4) with :max 4."""
    program = closed(tmp_path, (FIXTURES / "l1_job3_plan.orc").read_text(encoding="utf-8"), KIT_BINDINGS)
    sites = [site for _workflow, site in program["sites"]]
    assert [bound(program, is_site(site)) for site in sites] == [1, 4, 4, 4, 4]
    assert bound(program, is_agent) == 9


SERIAL_MAP_OVER_A_RESULT = demo_plan().replace(
    "(tests (command-result tests :returns CheckRun))",
    "(tests (command-result tests :returns CheckRun))\n"
    "               (notes (list/map-effect ((f s.patch.files)) :max (list/length s.patch.files)\n"
    "                        (provider-result providers.worker :model \"claude-sonnet-5-5\" :effort \"high\"\n"
    "                          :prompt (implement :job f))))")
PARALLEL_MAP = demo_plan().replace(
    "(tests (command-result tests :returns CheckRun))",
    "(tests (command-result tests :returns CheckRun))\n"
    "               (notes (list/map-effect ((f s.patch.files)) :max 2 :parallel 2 :workspace f\n"
    "                        (provider-result providers.worker :model \"claude-sonnet-5-5\" :effort \"high\"\n"
    "                          :prompt (implement :job f))))")
BUILT_IN_ADAPTER = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (export run)
  (defrecord ReviewFindings (items List[String]))
  (defworkflow run ((job String)) -> ReviewFindings
    (command-result validate_review_findings_v1
      :argv ("python" "-m" "orchestrator.workflow_lisp.adapters.validate_review_findings_v1") :returns ReviewFindings)))
"""
RULE_CASES = {
    "plan_entry_signature": demo_plan().replace("(defworkflow run ((job String))", "(defworkflow run ((job String) (n Int))"),
    "plan_effect_unsupported": PARALLEL_MAP,
    "plan_bound_not_literal": SERIAL_MAP_OVER_A_RESULT,
    "plan_role_unknown": demo_plan().replace('"claude-sonnet-5-5"', '"claude-opus-4-6"', 1),
    "plan_command_arguments": demo_plan().replace(
        "(command-result tests :returns CheckRun)",
        f'(command-result tests :argv ({" ".join(json.dumps(part) for part in EXEC_PREFIX)} "python" "-c" '
        '"print(\'1 passed\')" "-x") :returns CheckRun)'),
    "plan_too_many_steps": demo_plan().replace("(loop/recur :max 3", "(loop/recur :max 20"),
    "plan_bound_below_one": demo_plan().replace("(loop/recur :max 3", "(loop/recur :max -1"),
    "plan_command_unknown": BUILT_IN_ADAPTER,
    "plan_name_invalid": demo_plan().replace("(tests (command-result", "(t\x08ests (command-result")
                                     .replace("tests.passed", "t\x08ests.passed").replace("tests.tail", "t\x08ests.tail"),
}


@pytest.mark.parametrize("code", sorted(RULE_CASES))
def test_each_rule_refuses_its_program(tmp_path, code):
    assert RULE_CASES[code] != demo_plan()  # each case is the demo plan with one change, or a plan of its own
    assert refusal_code(tmp_path, RULE_CASES[code]) == code


def test_a_provider_call_without_a_model_is_refused(tmp_path):
    source = demo_plan().replace(':model "claude-sonnet-5-5" :effort "high"\n                              :prompt (implement',
                                 ':effort "high"\n                              :prompt (implement')
    assert source != demo_plan()
    assert refusal_code(tmp_path, source) == "plan_role_unknown"


def test_a_text_result_does_not_bypass_the_bound_role(tmp_path):
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule plan) (export run)
      (defprompt reply (:fills) "Reply.")
      (defworkflow run ((job String)) -> String
        (provider-result providers.worker :model "unbound-model" :effort "high" :prompt (reply))))'''
    assert refusal_code(tmp_path, source) == "plan_role_unknown"


def test_rules_report_nothing_for_the_demo_plan(tmp_path):
    directory, loaded = plan_dir(tmp_path, demo_plan())
    assert plan_rule_refusals(check_plan(directory, loaded).closed_program, loaded) == []


def _kinds_branched_on(function) -> set[str]:
    """String literals compared with `kind` in one walker function."""
    tree = ast.parse(Path(node_walk.__file__).read_text(encoding="utf-8"))
    body = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function)
    kinds = set()
    for node in ast.walk(body):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "kind":
            for constant in ast.walk(node):
                if isinstance(constant, ast.Constant) and isinstance(constant.value, str):
                    kinds.add(constant.value)
    return kinds


def test_the_bound_knows_every_node_kind_the_walker_knows():
    assert _kinds_branched_on("_ast_nodes") <= set(AST_BOUND)
    assert (_kinds_branched_on("_value_nodes") | _kinds_branched_on("_value_children")) <= set(VALUE_BOUND)


def test_observer_groups_are_explicitly_refused_by_the_plan_bound(tmp_path):
    from tests.test_workflow_lisp_observer import compile_observer

    program = compile_observer(tmp_path)
    with pytest.raises(PlanRuleError) as raised:
        bound(program.tree, is_agent)
    assert raised.value.refusal.code == "plan_effect_unsupported"
    assert "observer groups" in raised.value.refusal.message


def test_a_negative_loop_bound_cannot_hide_steps_from_the_limit(tmp_path):
    """Thirteen agent steps under `:max -1` beside the demo's seven would bound at fewer than the limit."""
    hidden = "\n".join(f"               (h{i} (provider-result providers.worker :model \"claude-sonnet-5-5\" "
                       f":effort \"high\" :prompt (implement :job job)))" for i in range(13))
    source = demo_plan().replace("(loop/recur :max 3", "(loop/recur :max -1").replace(
        "(tests (command-result tests :returns CheckRun))", "(tests (command-result tests :returns CheckRun))\n" + hidden)
    assert refusal_code(tmp_path, source) == "plan_bound_below_one"


def test_a_name_longer_than_the_limit_is_refused(tmp_path):
    long = "t" * 5000
    source = demo_plan().replace("(tests (command-result", f"({long} (command-result").replace(
        "tests.passed", f"{long}.passed").replace("tests.tail", f"{long}.tail")
    assert refusal_code(tmp_path, source) == "plan_name_invalid"


def test_the_check_reads_the_program_it_built_not_the_file_written_after(tmp_path, monkeypatch):
    """A writer that replaces the build's artifact right after the build does not change what the check reads."""
    from orchestrator import planning
    real_build = planning.build_closed_program_bundle

    def build_then_replace(request):
        result = real_build(request)
        Path(result.artifact_path).write_text("{not the program")
        return result

    monkeypatch.setattr(planning, "build_closed_program_bundle", build_then_replace)
    directory, loaded = plan_dir(tmp_path, demo_plan())
    assert check_plan(directory, loaded).accepted


def test_a_plan_importing_a_module_beside_it_is_refused(tmp_path):
    """apply copies plan.orc alone, so a module beside it would be missing when the plan runs."""
    source = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (import helper :only (echo CheckRun))
  (export run)
  (defworkflow run ((job String)) -> CheckRun
    (call echo :job job)))
"""
    directory, loaded = plan_dir(tmp_path, source)
    (directory / "helper.orc").write_text("""(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule helper)
  (export echo CheckRun)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defworkflow echo ((job String)) -> CheckRun
    (command-result tests :returns CheckRun)))
""")
    result = check_plan(directory, loaded)
    assert not result.accepted and "[plan_import_unsupported]" in result.report
