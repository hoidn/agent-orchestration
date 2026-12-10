"""What a refused draft's report tells the planner beyond the compiler's diagnostic: the parenthesis note."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from orchestrator.planning import check_plan
from tests.test_plan_rules import FIXTURES, KIT_BINDINGS, plan_dir


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def report_for(tmp_path: Path, source: str) -> str:
    directory, loaded = plan_dir(tmp_path, source, KIT_BINDINGS)
    result = check_plan(directory, loaded)
    assert not result.accepted
    return result.report


def numbers(text: str) -> set[int]:
    return {int(number) for number in re.findall(r"\d+", text)}


@pytest.mark.parametrize("draft, workflow_line, last_line", [
    ("l1_job3_refused.orc", 17, 31),
    ("l1_job5_refused.orc", 16, 33),
])
def test_a_missing_final_parenthesis_is_located(tmp_path, draft, workflow_line, last_line):
    """The two drafts L1 refused: each lacks the file's last `)`, and the compiler points at 1:1."""
    report = report_for(tmp_path, (FIXTURES / draft).read_text(encoding="utf-8"))
    first, *notes = report.splitlines()
    assert "[frontend_parse_error]" in first and first.startswith("1:1:")
    assert notes
    assert {workflow_line, last_line} <= numbers("\n".join(notes))


def test_a_missing_parenthesis_inside_a_form_names_the_form_left_open(tmp_path):
    source = (FIXTURES / "l1_job3_plan.orc").read_text(encoding="utf-8")
    lines = source.splitlines()
    target = next(number for number, line in enumerate(lines) if "(defprompt do_step" in line)
    lines[target] = lines[target].replace("(defprompt do_step (:fills (job :text) (step :text))",
                                          "(defprompt do_step (:fills (job :text) (step :text)")
    assert "\n".join(lines) != source.rstrip("\n")
    report = report_for(tmp_path, "\n".join(lines) + "\n")
    assert target + 1 in numbers("\n".join(report.splitlines()[1:]))


def test_an_extra_parenthesis_names_where_the_top_form_closed(tmp_path):
    source = (FIXTURES / "l1_job3_plan.orc").read_text(encoding="utf-8")
    changed = source.replace("(defrecord Split (steps List[String]))", "(defrecord Split (steps List[String])))", 1)
    assert changed != source
    report = report_for(tmp_path, changed)
    assert 5 in numbers("\n".join(report.splitlines()[1:]))


def test_a_deeply_nested_draft_is_a_refusal_not_a_crash(tmp_path):
    report = report_for(tmp_path, "(" * 20000 + ")" * 20000 + "\n")
    assert report.startswith("1:1: [")


def test_the_parenthesis_note_is_linear_and_bounded(tmp_path):
    import time
    from orchestrator.planning import paren_notes
    source = "(workflow-lisp\n" + "(a " * 13500
    assert len(source) > 40000
    started = time.monotonic()
    notes = paren_notes(source)
    assert time.monotonic() - started < 2
    assert notes and sum(len(note) for note in notes) < 2000


def test_an_ungranted_command_gets_a_hint_to_decline_not_to_edit_commands_json(tmp_path):
    from tests.test_plan_apply_cli import BINDINGS, demo_plan
    source = demo_plan().replace("(command-result tests :returns CheckRun)", "(command-result docker :returns CheckRun)")
    assert source != demo_plan()
    directory, loaded = plan_dir(tmp_path, source, BINDINGS)
    report = check_plan(directory, loaded).report
    assert "commands.json" not in report
    assert "not granted" in report and "tests" in report and "decline" in report
