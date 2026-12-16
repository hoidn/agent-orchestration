"""Hover where none showed before, through a real stdio server (plan 2026-11-30, fifth round).

Positions are 0-based LSP (line, UTF-16 character). An expected answer is the hover range and the first line of
the Markdown's heading (its first `**kind**` line, before any ` — `), or `None` for a `null` answer; the registry prose below the heading is not asserted.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from tests.test_workflow_lisp_lsp_definition_coverage import COVERAGE_ROOT, GD_ENTRY, GD_FIELDS, GD_TWINS
from tests.test_workflow_lisp_lsp_hover import _answer, _HoverWorkspace


# (document, cursor line, cursor character) -> ((start line, start, end line, end), first line) or None
HEADER_CASES = {
    "root-head": ((GD_ENTRY, 0, 3), ((0, 1, 0, 14), "**form** `workflow-lisp`")),
    "language-keyword": ((GD_ENTRY, 1, 4), ((1, 3, 1, 12), "**keyword** `:language` · `workflow-lisp`")),
    "target-dsl-keyword": ((GD_ENTRY, 2, 5), ((2, 3, 2, 14), "**keyword** `:target-dsl` · `workflow-lisp`")),
    "defmodule-head": ((GD_ENTRY, 3, 4), ((3, 3, 3, 12), "**form** `defmodule`")),
    "import-head": ((GD_ENTRY, 4, 4), ((4, 3, 4, 9), "**form** `import`")),
    "import-as": ((GD_ENTRY, 4, 24), ((4, 23, 4, 26), "**keyword** `:as` · `import`")),
    "import-only": ((GD_ENTRY, 4, 34), ((4, 33, 4, 38), "**keyword** `:only` · `import`")),
    "export-head": ((GD_ENTRY, 5, 4), ((5, 3, 5, 9), "**form** `export`")),
    # a header value is a literal: nothing
    "header-value-string": ((GD_ENTRY, 1, 15), None),
}


# an identifier written as a built-in keyword's value shows that keyword; an author's name there keeps its own answer
KEYWORD_VALUE_CASES = {
    "defpath-kind": ((GD_TWINS, 11, 24), ((11, 23, 11, 30), "**keyword** `:kind` · `defpath`")),
    "binder-after-on-exhausted": ((GD_FIELDS, 18, 95), ((18, 94, 18, 99), "**binding** `state` · `lsp_gd/fields.orc:20`")),
    # the dot of that dotted binder: no link starts there and no keyword text, only the binder's type
    "dot-of-a-binder-after-on-exhausted": ((GD_FIELDS, 18, 99), ((18, 94, 18, 105), "```text")),
}


# a type written in a `loop-state` seed field: an authored type shows its definition, a built-in one its text
SEED_TYPE_CASES = {
    "authored-type": ((GD_FIELDS, 44, 49), ((44, 48, 44, 52), "**record** `Pair` · `lsp_gd/fields.orc:35`")),
    "builtin-type": ((GD_FIELDS, 44, 93), ((44, 92, 44, 95), "**type** `Int`")),
}


# a `record` or `variant` written as `:on-exhausted` has no typechecker row: its type is resolved from the name
ON_EXHAUSTED_CASES = {
    "variant-name": ((GD_FIELDS, 49, 85), ((49, 84, 49, 91), "**member** `Verdict.NOT_MET` · `lsp_gd/fields.orc:8`")),
    "variant-keyword": (
        (GD_FIELDS, 49, 93), ((49, 92, 49, 100), "**field** `Verdict.NOT_MET.reasons` · `lsp_gd/fields.orc:8`")),
    "record-keyword": ((GD_FIELDS, 53, 81), ((53, 80, 53, 85), "**field** `Pair.left` · `lsp_gd/fields.orc:35`")),
}


GD_GENERIC = "lsp_gd/generic.orc"
T_LINE = "**type parameter** `T` · `keep-root`"

# a `:forall` type parameter, wherever its definition names it; a prelude path type
TYPE_PARAMETER_CASES = {
    "in-the-forall-list": ((GD_GENERIC, 20, 13), ((20, 13, 20, 14), T_LINE)),
    "as-a-parameter-type": ((GD_GENERIC, 21, 12), ((21, 12, 21, 13), T_LINE)),
    "in-a-where-clause": ((GD_GENERIC, 22, 13), ((22, 13, 22, 14), T_LINE)),
    "constrained-by-where-clauses": ((GD_GENERIC, 10, 13), ((10, 13, 10, 23), "**type parameter** `SelectionT` · `note-of`")),
    "prelude-path-type": ((GD_GENERIC, 21, 23), ((21, 21, 21, 36), "**type** `Path.state-root`")),
}


def _heading(result: dict[str, object] | None) -> tuple[tuple[int, int, int, int], str] | None:
    answer = _answer(result)
    if answer is None:
        return None
    lines = answer[1].split("\n")
    return answer[0], next((line for line in lines if line.startswith("**")), lines[0]).split(" — ", 1)[0]


@pytest.fixture(scope="module")
def coverage_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _HoverWorkspace(
        COVERAGE_ROOT, tmp_path_factory.mktemp("hover"), {"provider_externs_path": "providers.json"}
    )
    yield workspace
    workspace.close()


@pytest.mark.parametrize("case", HEADER_CASES)
def test_hover_on_the_file_header_and_directives(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = HEADER_CASES[case]
    assert _heading(coverage_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", KEYWORD_VALUE_CASES)
def test_hover_on_a_symbol_written_as_a_keyword_value(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = KEYWORD_VALUE_CASES[case]
    assert _heading(coverage_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", SEED_TYPE_CASES)
def test_hover_on_a_type_written_in_a_loop_state_seed(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = SEED_TYPE_CASES[case]
    assert _heading(coverage_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", ON_EXHAUSTED_CASES)
def test_hover_on_a_constructor_written_as_on_exhausted(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = ON_EXHAUSTED_CASES[case]
    assert _heading(coverage_server.hover(*cursor)) == expected


REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_ROOT = REPO_ROOT / "tests" / "fixtures" / "workflow_lisp" / "modules" / "valid" / "schema_import"
PROPOSAL = REPO_ROOT / "workflows" / "examples" / "improve_experiment_proposal.orc"
PROPOSAL_INPUTS = REPO_ROOT / "workflows" / "examples" / "inputs" / "improve_experiment_proposal"


def _proposal_root(tmp_path: Path) -> Path:
    """The proposal workflow with its manifests and the prompt files they name, at their workspace paths."""

    root = tmp_path / "proposal"
    root.mkdir()
    shutil.copy(PROPOSAL, root / PROPOSAL.name)
    for manifest in PROPOSAL_INPUTS.glob("*.json"):
        shutil.copy(manifest, root / manifest.name)
    prompts = Path("prompts/workflows/improve_experiment_proposal")
    shutil.copytree(PROPOSAL.parent / prompts, root / prompts)
    return root


# an author's name after a built-in keyword whose value is no built-in symbol keeps no keyword text
def test_a_schema_name_after_include_shows_no_keyword_text(tmp_path: Path) -> None:
    workspace = _HoverWorkspace(SCHEMA_ROOT, tmp_path, {})
    try:
        assert workspace.hover("neurips/entry.orc", 7, 15) is None
    finally:
        workspace.close()


def test_a_type_after_returns_shows_no_keyword_text(tmp_path: Path) -> None:
    options = {"provider_externs_path": "providers.json", "prompt_externs_path": "prompts.json",
               "command_boundaries_path": "commands.json"}
    workspace = _HoverWorkspace(_proposal_root(tmp_path), tmp_path, options)
    try:
        assert workspace.hover(PROPOSAL.name, 56, 30) is None
    finally:
        workspace.close()


@pytest.mark.parametrize("case", TYPE_PARAMETER_CASES)
def test_hover_on_a_type_parameter_and_a_prelude_path_type(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = TYPE_PARAMETER_CASES[case]
    assert _heading(coverage_server.hover(*cursor)) == expected


def test_a_written_type_lists_the_type_parameters_inside_it(coverage_server: _HoverWorkspace) -> None:
    answer = _answer(coverage_server.hover(GD_GENERIC, 21, 54))
    assert answer is not None and answer[0] == (21, 45, 21, 65)
    assert f"{T_LINE} — `:where` `(T is-record)`" in answer[1].split("\n\n")
