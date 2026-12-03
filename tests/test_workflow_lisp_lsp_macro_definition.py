"""Go-to-definition on macro call heads, and on the names a library module exports, at the index.

A macro call head goes to the `defmacro` it calls (the module's own, an imported one, a library form called as
a macro), joined through the compiler's expansion frames; a use of each kind of name the standard library
exports reaches its definition in the library file. Positions are 0-based LSP (line, UTF-16 character).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.lsp.navigation import (
    NavigationIndex,
    build_navigation_index,
    definition_at_lsp_position,
    hover_at_lsp_position,
    project_form_completion_rows,
    references_at_lsp_position,
)
from orchestrator.workflow_lisp import form_registry
from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
from orchestrator.workflow_lisp.form_registry import registered_form_heads
from orchestrator.workflow_lisp.workflows import ExternalToolBinding


VALID = Path(__file__).parent / "fixtures" / "workflow_lisp" / "modules" / "valid"
ROOT = (VALID / "lsp_macro_definition").resolve()
ENTRY = ROOT / "lsp_mdef" / "entry.orc"
MACROS = ROOT / "lsp_mdef" / "macros.orc"
LIBRARY = ROOT / "lsp_mdef" / "library.orc"
HOVER_ROOT = (VALID / "lsp_builtin_hover").resolve()
NAMES = HOVER_ROOT / "lsp_builtin_hover" / "names.orc"
STD = Path(form_registry.__file__).resolve().parent / "stdlib_modules" / "std"
PROVIDERS = {"providers.review": "claude"}


def _compiled(entry: Path, root: Path, **externs: object) -> tuple[NavigationIndex, dict[Path, str]]:
    result = compile_stage3_entrypoint(entry, source_roots=(root,), validate_shared=False, workspace_root=root, **externs)
    index = build_navigation_index(
        result, frozen_form_completions=project_form_completion_rows(tuple(registered_form_heads(target_dsl_version=None))))
    texts = {source.path.resolve(): source.path.read_text(encoding="utf-8")
             for source in result.graph.modules_by_name.values()}
    return index, texts


@pytest.fixture(scope="module")
def entry() -> tuple[NavigationIndex, dict[Path, str]]:
    return _compiled(ENTRY, ROOT, provider_externs=PROVIDERS)


@pytest.fixture(scope="module")
def library() -> tuple[NavigationIndex, dict[Path, str]]:
    return _compiled(LIBRARY, ROOT, provider_externs=PROVIDERS)


@pytest.fixture(scope="module")
def names() -> tuple[NavigationIndex, dict[Path, str]]:
    return _compiled(NAMES, HOVER_ROOT, provider_externs=PROVIDERS, command_boundaries={
        "run_checks": ExternalToolBinding(name="run_checks", stable_command=("python", "scripts/run_checks.py"))})


def _cursor(path: Path, line: int, token: str, nth: int = 0) -> dict[str, object]:
    """The cursor one character into the `nth` occurrence of `token` on a 0-based line (ASCII lines)."""

    text = path.read_text(encoding="utf-8").split("\n")[line]
    column = -1
    for _ in range(nth + 1):
        column = text.index(token, column + 1)
    return {"source_path": path, "line": line, "character": column + 1}


def _target(compiled: tuple[NavigationIndex, dict[Path, str]], path: Path, line: int, token: str, nth: int = 0
            ) -> tuple[str, str] | None:
    """The file name of the definition under the cursor and the start of its first line, from its first `(`."""

    index, texts = compiled
    found = definition_at_lsp_position(index, **_cursor(path, line, token, nth), accepted_text_by_path=texts)
    if found is None:
        return None
    first = Path(found.start.path).read_text(encoding="utf-8").split("\n")[found.start.line - 1]
    return Path(found.start.path).name, " ".join(first[found.start.column - 1:].split()[:2])


MACRO_CASES = {
    "own-module-macro": ((9, "shout"), ("entry.orc", "(defmacro shout")),
    "imported-macro-bare": ((10, "twice"), ("macros.orc", "(defmacro twice")),
    "imported-macro-alias-qualified": ((11, "m.twice"), ("macros.orc", "(defmacro twice")),
    "macro-calling-macros": ((12, "shout-twice"), ("entry.orc", "(defmacro shout-twice")),
    "import-only-name": ((4, "twice"), ("macros.orc", "(defmacro twice")),
    # nothing inside a macro call's arguments or a `defmacro`
    "macro-head-inside-a-macro-call's-arguments": ((11, "shout"), None),
    "name-inside-a-macro-call's-arguments": ((10, "topic"), None),
    "macro-head-inside-a-defmacro": ((7, "shout", 1), None),
    "imported-macro-head-inside-a-defmacro": ((7, "twice"), None),
}


@pytest.mark.parametrize("case", MACRO_CASES)
def test_a_macro_call_head_goes_to_its_defmacro(entry, case: str) -> None:
    cursor, expected = MACRO_CASES[case]
    assert _target(entry, ENTRY, *cursor) == expected


def test_an_exported_macro_name_goes_to_its_defmacro(entry) -> None:
    assert _target(entry, MACROS, 4, "twice") == ("macros.orc", "(defmacro twice")


def test_a_library_form_called_as_a_macro_goes_to_its_defmacro(names) -> None:
    assert _target(names, NAMES, 29, "sp.review-revise-loop") == ("phase.orc", "(defmacro review-revise-loop")


PHASE = STD / "phase.orc"
PHASE_LINES = PHASE.read_text(encoding="utf-8").split("\n")
LIBRARY_FORM_NAMES = {
    "import-only-name": (NAMES, 4, "review-revise-loop"),
    "export-name": (PHASE, next(n for n, text in enumerate(PHASE_LINES) if text.strip() == "review-revise-loop"),
                    "review-revise-loop"),
    "defmacro-name": (PHASE, next(n for n, text in enumerate(PHASE_LINES) if "(defmacro review-revise-loop" in text),
                      "review-revise-loop"),
}


@pytest.mark.parametrize("case", LIBRARY_FORM_NAMES)
def test_a_library_form_name_shows_the_text_its_call_head_shows(names, case: str) -> None:
    index, texts = names
    head = hover_at_lsp_position(index, **_cursor(NAMES, 29, "sp.review-revise-loop"), accepted_text_by_path=texts,
                                 roots=(HOVER_ROOT,))
    path, line, token = LIBRARY_FORM_NAMES[case]
    found = hover_at_lsp_position(index, **_cursor(path, line, token), accepted_text_by_path=texts, roots=(HOVER_ROOT,))
    assert (found or (None,))[0] == head[0]


# Each kind of name the standard library exports, used in an importing file (lsp_mdef/library.orc).
LIBRARY_CASES = {
    "procedure": ((13, "ask"), ("ask.orc", "(defproc ask")),
    "record": ((12, "PhaseCtx"), ("context.orc", "(defrecord PhaseCtx")),
    "union": ((9, "ReviewDecision"), ("phase.orc", "(defunion ReviewDecision")),
    "generic-union": ((10, "HostReply"), ("host.orc", "(defunion HostReply")),
    "enum": ((9, "BlockerClass"), ("phase.orc", "(defenum BlockerClass")),
    "path": ((10, "ReviewReportPath"), ("phase.orc", "(defpath ReviewReportPath")),
    "macro": ((14, "with-phase"), ("phase.orc", "(defmacro with-phase")),
    "import-only-macro": ((7, "with-phase"), ("phase.orc", "(defmacro with-phase")),
}


@pytest.mark.parametrize("case", LIBRARY_CASES)
def test_a_library_name_goes_to_its_definition_in_the_library_file(library, case: str) -> None:
    cursor, expected = LIBRARY_CASES[case]
    assert _target(library, LIBRARY, *cursor) == expected


# Find-references and hover on a macro.


def test_references_of_a_macro_list_its_defmacro_name_then_each_call_head(entry) -> None:
    index, texts = entry
    found = references_at_lsp_position(index, **_cursor(ENTRY, 9, "shout"), accepted_text_by_path=texts,
                                       include_declaration=True)
    assert [(span.start.line - 1, span.start.column - 1) for span in found] == [(6, 12), (9, 15)]


def test_references_of_an_imported_macro_from_its_defmacro_name_list_imports_exports_and_heads(entry) -> None:
    index, texts = entry
    found = references_at_lsp_position(index, **_cursor(MACROS, 5, "twice"), accepted_text_by_path=texts,
                                       include_declaration=False)
    assert sorted((Path(span.start.path).name, span.start.line - 1, span.start.column - 1) for span in found) == [
        ("entry.orc", 4, 39), ("entry.orc", 10, 15), ("entry.orc", 11, 15), ("macros.orc", 4, 10)]


def _macro_hover(name: str, place: str, *lines: str) -> str:
    """A macro's hover: its kind, name and place, then its `defmacro` form as written."""

    body = "\n".join(lines)
    return f"**macro** `{name}` · `{place}`\n\n```lisp\n{body}\n```"


SHOUT = _macro_hover("shout", "lsp_mdef/entry.orc:7", '(defmacro shout (text) (string/concat text "!"))')
TWICE = _macro_hover("twice", "lsp_mdef/macros.orc:6", "(defmacro twice (text) (string/concat text text))")
MACRO_HOVER_CASES = {
    # the whole form: the reader sees what a short macro expands to; no line about this call (the compiler
    # keeps no type at a macro call's span)
    "own-macro-head": ((ENTRY, 9, "shout"), SHOUT),
    "imported-macro-head": ((ENTRY, 10, "twice"), TWICE),
    "alias-qualified-head": ((ENTRY, 11, "m.twice"), TWICE),
    "import-only-name": ((ENTRY, 4, "twice"), TWICE),
    "export-name": ((MACROS, 4, "twice"), TWICE),
    "defmacro-own-name": ((MACROS, 5, "twice"), TWICE),
    # a form longer than the block: 11 lines, then what is cut
    "long-macro-cut": ((MACROS, 6, "long-concat"), _macro_hover(
        "long-concat", "lsp_mdef/macros.orc:7", "(defmacro long-concat (a)", "  (string/concat", *["    a"] * 9,
        "… (+3 lines)")),
    # the last form of a file: the form alone, without the `)` that closes the file on the same line
    "last-form-of-the-file": ((MACROS, 20, "last-in-file"), _macro_hover(
        "last-in-file", "lsp_mdef/macros.orc:21", "(defmacro last-in-file (text) text)")),
}


@pytest.mark.parametrize("case", MACRO_HOVER_CASES)
def test_hover_on_a_macro_shows_its_defmacro_form(entry, case: str) -> None:
    (path, line, token), expected = MACRO_HOVER_CASES[case]
    index, texts = entry
    found = hover_at_lsp_position(index, **_cursor(path, line, token), accepted_text_by_path=texts, roots=(ROOT,))
    assert found[0] == expected


def test_hover_on_a_standard_library_macro_shows_its_template(library) -> None:
    index, texts = library
    found = hover_at_lsp_position(index, **_cursor(LIBRARY, 14, "with-phase"), accepted_text_by_path=texts,
                                  roots=(ROOT, STD.parent))
    assert found[0] == _macro_hover("with-phase", "std/phase.orc:164", "(defmacro with-phase (ctx phase-name body)",
                                    "  (__with-phase__ ctx phase-name body))")


# A built-in has no `.orc` definition: go-to-definition answers nothing and hover is its documentation.
BUILTIN_CASES = {
    "operator-head": (15, "list/take"),
    "built-in-type": (14, "String"),
    "built-in-form-head": (9, "let*"),
    "header-keyword": (1, ":language"),
}


@pytest.mark.parametrize("case", BUILTIN_CASES)
def test_a_built_in_has_no_definition(entry, case: str) -> None:
    assert _target(entry, ENTRY, *BUILTIN_CASES[case]) is None


def test_hover_on_an_operator_shows_its_type_then_its_registry_text(entry) -> None:
    index, texts = entry
    found = hover_at_lsp_position(index, **_cursor(ENTRY, 15, "list/take"), accepted_text_by_path=texts, roots=(ROOT,))
    assert found[0].startswith("```text\n(list/take …): List[String]\n```\n\n**form** `list/take`")


def test_hover_on_a_library_form_called_as_a_macro_keeps_the_registry_text(names) -> None:
    index, texts = names
    found = hover_at_lsp_position(index, **_cursor(NAMES, 29, "sp.review-revise-loop"), accepted_text_by_path=texts,
                                  roots=(HOVER_ROOT,))
    assert found[0].startswith("**form** `review-revise-loop`")
