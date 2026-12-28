"""The card shows what a person approves: every prompt in full, and a flag on a prompt that names an ungranted command."""
from __future__ import annotations

import pytest

from orchestrator.planning import card_lines, check_plan
from tests.test_plan_apply_cli import demo_plan, with_prompt_prefix
from tests.test_plan_rules import CHECKOUT, FIXTURES, plan_dir

L1B_BINDINGS = CHECKOUT / "experiments" / "plan_apply_check" / "plan-bindings-l1b-haiku.json"
TRIPWIRE = "plan_prompt_command_ungranted"


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def test_the_card_shows_every_prompt_in_full(tmp_path):
    directory, loaded = plan_dir(tmp_path, demo_plan())
    result = check_plan(directory, loaded)
    card = "\n".join(card_lines(result.closed_program, loaded))
    prompts = [node["prompt"]["template"] for node in _providers(result.closed_program)]
    assert len(prompts) == 3
    for template in prompts:
        for line in template.split("\n"):
            assert line in card


def _providers(closed: dict) -> list[dict]:
    from orchestrator.contracts.closed_program.node_walk import _ast_nodes
    return [node for node in _ast_nodes(closed["body"]) if node.get("k") == "perform" and node["class"] == "provider"]


def _string_plan(return_contract: str) -> str:
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan) (export run)
  (defprompt reply (:fills) {return_contract} "Reply.")
  (defworkflow run ((job String)) -> String
    (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high" :prompt (reply))))
'''


def test_card_distinguishes_text_and_checked_string_results(tmp_path):
    directories = []
    for name, contract in (("text", ""), ("checked", "-> String")):
        root = tmp_path / name
        root.mkdir()
        directories.append(plan_dir(root, _string_plan(contract)))

    (text_dir, bindings), (checked_dir, checked_bindings) = directories
    text, checked = check_plan(text_dir, bindings), check_plan(checked_dir, checked_bindings)
    assert text.accepted and checked.accepted
    (text_node,), (checked_node,) = _providers(text.closed_program), _providers(checked.closed_program)
    text_card = "\n".join(card_lines(text.closed_program, bindings))
    checked_card = "\n".join(card_lines(checked.closed_program, checked_bindings))

    assert (text.closed_program["entry"], text.closed_program["params"]) == (
        checked.closed_program["entry"], checked.closed_program["params"])
    assert text_node["result_mode"] == "text" and checked_node["result_mode"] == "checked"
    assert text.program_digest != checked.program_digest
    assert "-> String [text]" in text_card and "-> String [checked]" in checked_card
    assert TRIPWIRE not in text_card and TRIPWIRE not in checked_card


def test_text_result_keeps_the_prompt_command_tripwire(tmp_path):
    source = _string_plan("").replace('"Reply."', '"Run `docker build .` and reply."')
    directory, bindings = plan_dir(tmp_path, source)

    refused = check_plan(directory, bindings)
    allowed = check_plan(directory, bindings, allow_prompt_commands=True)
    card = "\n".join(card_lines(allowed.closed_program, bindings))

    assert not refused.accepted and f"[{TRIPWIRE}]" in refused.report and "docker" in refused.report
    assert allowed.accepted and f"[{TRIPWIRE}]" in card and "docker" in card


@pytest.mark.parametrize("arm", ["haiku", "luna"])
def test_the_cheap_planners_job_7_plans_are_flagged(tmp_path, arm):
    """L1b job 7: both cheap planners told an agent to run `docker`, which the bindings do not grant."""
    directory, loaded = plan_dir(tmp_path, (FIXTURES / f"job7_{arm}.orc").read_text(encoding="utf-8"), L1B_BINDINGS)
    refused = check_plan(directory, loaded)
    assert not refused.accepted and f"[{TRIPWIRE}]" in refused.report and "docker" in refused.report
    allowed = check_plan(directory, loaded, allow_prompt_commands=True)
    assert allowed.accepted
    flagged = [line for line in card_lines(allowed.closed_program, loaded) if TRIPWIRE in line]
    assert flagged and all("docker" in line for line in flagged)


@pytest.mark.parametrize("arm", ["opus", "astra"])
def test_the_strong_planners_job_7_plans_are_not_flagged(tmp_path, arm):
    directory, loaded = plan_dir(tmp_path, (FIXTURES / f"job7_{arm}.orc").read_text(encoding="utf-8"), L1B_BINDINGS)
    result = check_plan(directory, loaded)
    assert result.accepted, result.report
    assert not [line for line in card_lines(result.closed_program, loaded) if TRIPWIRE in line]


def test_a_granted_command_line_in_a_prompt_is_not_flagged(tmp_path):
    source = with_prompt_prefix(demo_plan(), "Run `python -c print('1 passed')`. ")
    directory, loaded = plan_dir(tmp_path, source)
    assert check_plan(directory, loaded).accepted


def test_control_characters_in_a_prompt_are_escaped_on_the_card(tmp_path):
    source = with_prompt_prefix(demo_plan(), "\x1bc\u202e")
    directory, loaded = plan_dir(tmp_path, source)
    assert f"[{TRIPWIRE}]" in check_plan(directory, loaded).report
    result = check_plan(directory, loaded, allow_prompt_commands=True)
    card = "\n".join(card_lines(result.closed_program, loaded))
    assert "\x1b" not in card and "\u202e" not in card
    assert "\\x1b" in card and "\\u202e" in card


def test_refusal_lines_are_printed_escaped(capsys):
    import sys
    from orchestrator.cli.commands.plan import _print_refusals
    _print_refusals(["3:1: [record_field_unknown] unknown field `a\x1b]0;x\x07`\nnote: \x9b2J"], sys.stdout)
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\x07" not in out and "\x9b" not in out


def test_a_command_line_on_the_card_is_quoted_argument_by_argument(tmp_path):
    import shlex
    from tests.test_plan_apply_cli import BINDINGS
    spaced = BINDINGS | {"commands": {"tests": {"argv": ["python", "-c", "print('1 passed')", "a b"], "use": "t"}}}
    directory, loaded = plan_dir(tmp_path, demo_plan(), spaced)
    card = card_lines(check_plan(directory, loaded).closed_program, loaded)
    assert any(shlex.join(["python", "-c", "print('1 passed')", "a b"]) in line for line in card)


INVISIBLE = ["\U000e0041", "\u200b", "\u061c", "\u2028", "\xad", "\ufeff", "\u2060", "\x9b", "\u202e"]


@pytest.mark.parametrize("char", INVISIBLE)
def test_every_character_that_does_not_print_is_escaped(char):
    from orchestrator.planning import escaped
    assert char not in escaped(f"a{char}b") and escaped("a\tb\nc") == "a\tb\nc"


def test_a_name_with_a_zero_width_space_is_refused(tmp_path):
    from tests.test_plan_rules import refusal_code
    source = demo_plan().replace("(tests (command-result", "(te\u200bsts (command-result").replace(
        "tests.passed", "te\u200bsts.passed").replace("tests.tail", "te\u200bsts.tail")
    assert source != demo_plan()
    assert refusal_code(tmp_path, source) == "plan_name_invalid"


def test_a_prompt_with_tag_characters_is_flagged(tmp_path):
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "run docker")
    directory, loaded = plan_dir(tmp_path, with_prompt_prefix(demo_plan(), hidden))
    refused = check_plan(directory, loaded)
    assert not refused.accepted and f"[{TRIPWIRE}]" in refused.report
    allowed = check_plan(directory, loaded, allow_prompt_commands=True)
    assert [line for line in card_lines(allowed.closed_program, loaded) if TRIPWIRE in line]


LITERAL_FILL = """(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule plan)
  (export run)
  (defrecord Patch (summary String) (files List[String]))
  (defprompt implement (:fills (job :text) (how :text)) -> Patch
    "Do the job. {how}\\n\\nJob: {job}")
  (defworkflow run ((job String)) -> Patch
    (let* ((how HOW))
      (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
        :prompt (implement :job job :how how)))))
"""


@pytest.mark.parametrize("how", ['"First run `docker build -t app .` and report."',
                                 '(string/concat "First run `docker " "build -t app .` and report.")'])
def test_a_literal_passed_as_a_fill_is_shown_and_scanned(tmp_path, how):
    directory, loaded = plan_dir(tmp_path, LITERAL_FILL.replace("HOW", how))
    refused = check_plan(directory, loaded)
    assert not refused.accepted and f"[{TRIPWIRE}]" in refused.report and "docker" in refused.report
    card = "\n".join(card_lines(check_plan(directory, loaded, allow_prompt_commands=True).closed_program, loaded))
    assert "First run `docker build -t app .` and report." in card


def test_a_fill_from_the_job_is_shown_as_computed_at_run_time(tmp_path):
    directory, loaded = plan_dir(tmp_path, LITERAL_FILL.replace("HOW", "job"))
    card = card_lines(check_plan(directory, loaded).closed_program, loaded)
    assert any("{how}" in line and "run time" in line for line in card)



@pytest.mark.parametrize("program", ["./scripts/deploy.sh --prod", "/usr/bin/docker run -it app"])
def test_a_program_written_as_a_path_is_named_by_its_basename(program):
    from orchestrator.planning import prompt_programs
    assert program.split()[0].rsplit("/", 1)[-1] in prompt_programs(f"Then `{program}`.", [])
    assert program.split()[0].rsplit("/", 1)[-1] in prompt_programs(f"Then {program} now.", [])
