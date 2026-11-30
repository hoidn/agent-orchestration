"""Find-references through a real stdio server (plan 2026-11-30, language server utility, slice B).

Positions are 0-based LSP (line, UTF-16 character). An expected answer is the list of `(document, line,
character)` starts of the returned locations, in order, or `None` for a `null` answer.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from orchestrator.lsp.navigation import references_at_lsp_position
from tests.test_workflow_lisp_lsp_definition_coverage import (
    COVERAGE_ROOT,
    GD_ENTRY,
    GD_TWINS,
    GD_TYPES,
    PROMPT_ENTRY,
    PROMPT_LIB,
    PROMPT_ROOT,
    _Workspace,
)
from tests.test_workflow_lisp_lsp_hover import HOVER_ROOT
from tests.test_workflow_lisp_lsp_semantic_tokens import _compile, _index_of


# (document, cursor line, cursor character, includeDeclaration) -> expected starts or None
COVERAGE_CASES = {
    "from-a-use": ((GD_ENTRY, 12, 18, False), [(GD_ENTRY, 12, 18)]),
    "from-a-use-with-its-declaration": ((GD_ENTRY, 12, 18, True), [(GD_ENTRY, 11, 24), (GD_ENTRY, 12, 18)]),
    "from-a-record-name": (
        (GD_ENTRY, 7, 13, True),
        [(GD_ENTRY, 7, 13), (GD_ENTRY, 8, 44), (GD_ENTRY, 11, 29), (GD_ENTRY, 25, 38), (GD_ENTRY, 54, 40)],
    ),
    "from-a-procedure-name-in-another-file": (
        (GD_ENTRY, 14, 46, True),
        [(GD_TYPES, 12, 11), (GD_ENTRY, 4, 53), (GD_ENTRY, 14, 46), (GD_ENTRY, 19, 20), (GD_TYPES, 4, 28)],
    ),
    "type-used-in-two-files": (
        (GD_ENTRY, 7, 30, True),
        [
            (GD_TYPES, 6, 13), (GD_ENTRY, 4, 40), (GD_ENTRY, 7, 25), (GD_ENTRY, 22, 23), (GD_ENTRY, 23, 40),
            (GD_ENTRY, 44, 40), (GD_ENTRY, 45, 12), (GD_ENTRY, 47, 40), (GD_ENTRY, 50, 27),
            (GD_TYPES, 4, 10), (GD_TYPES, 9, 16), (GD_TYPES, 12, 27),
        ],
    ),
    "shadowed-binding-lists-its-own-uses": ((GD_ENTRY, 12, 12, False), [(GD_ENTRY, 13, 31), (GD_ENTRY, 14, 37)]),
    "shadowing-binding-lists-its-own-uses": ((GD_ENTRY, 15, 28, True), [(GD_ENTRY, 14, 14), (GD_ENTRY, 15, 28)]),
    "from-an-export-name": ((GD_ENTRY, 5, 10, False), [(GD_ENTRY, 5, 10), (GD_ENTRY, 55, 10)]),
    "from-a-field-declaration": ((GD_ENTRY, 7, 19, True), [(GD_ENTRY, 7, 19), (GD_ENTRY, 12, 23)]),
    "from-a-record-keyword": (
        (GD_ENTRY, 45, 17, True), [(GD_TYPES, 6, 19), (GD_ENTRY, 45, 17), (GD_ENTRY, 48, 31), (GD_TYPES, 13, 9)],
    ),
    "parameter-with-a-call-keyword": (
        (GD_ENTRY, 25, 21, True), [(GD_ENTRY, 25, 21), (GD_ENTRY, 26, 59), (GD_ENTRY, 55, 14)],
    ),
    "from-a-match-pattern": (
        (GD_ENTRY, 19, 8, True), [(GD_TYPES, 9, 5), (GD_ENTRY, 19, 8), (GD_ENTRY, 23, 21)],
    ),
    "from-an-enum-member-declaration": ((GD_ENTRY, 57, 21, True), [(GD_ENTRY, 57, 21), (GD_ENTRY, 60, 17)]),
    "binding-with-no-use": ((GD_ENTRY, 13, 12, False), []),
    "form-head": ((GD_ENTRY, 11, 3, True), None),
    "builtin-type": ((GD_ENTRY, 11, 39, True), None),
}

PROMPT_CASES = {
    "prompt-from-a-use": (
        (PROMPT_ENTRY, 29, 28, True),
        [
            (PROMPT_ENTRY, 9, 13), (PROMPT_ENTRY, 23, 64), (PROMPT_ENTRY, 29, 28), (PROMPT_ENTRY, 30, 29),
            (PROMPT_ENTRY, 33, 73), (PROMPT_ENTRY, 37, 74),
        ],
    ),
    "from-a-slot-declaration": (
        (PROMPT_ENTRY, 9, 32, False),
        [(PROMPT_ENTRY, 23, 74), (PROMPT_ENTRY, 29, 38), (PROMPT_ENTRY, 30, 39), (PROMPT_ENTRY, 33, 83),
         (PROMPT_ENTRY, 37, 84)],
    ),
    "prompt-in-another-file": (
        (PROMPT_ENTRY, 26, 62, True),
        [
            (PROMPT_LIB, 8, 13), (PROMPT_ENTRY, 4, 52), (PROMPT_ENTRY, 24, 63), (PROMPT_ENTRY, 25, 65),
            (PROMPT_ENTRY, 26, 62), (PROMPT_ENTRY, 28, 47), (PROMPT_ENTRY, 31, 45), (PROMPT_ENTRY, 32, 46),
            (PROMPT_LIB, 4, 15),
        ],
    ),
}


# (document, cursor line, cursor character) -> whole ranges (document, start line, start, end line, end), with
# the declaration: a binder used under a dotted name is referenced by the root's range; names written alike in two
# definitions keep their own references
RANGE_CASES = {
    "parameter-used-under-a-dotted-name": (
        (GD_ENTRY, 11, 24), [(GD_ENTRY, 11, 24, 11, 28), (GD_ENTRY, 12, 18, 12, 22)],
    ),
    "match-binder-used-under-a-dotted-name": (
        (GD_ENTRY, 19, 13), [(GD_ENTRY, 19, 13, 19, 17), (GD_ENTRY, 19, 29, 19, 33)],
    ),
    "field-of-the-local-record": (
        (GD_TWINS, 8, 19), [(GD_TWINS, 8, 19, 8, 23), (GD_TWINS, 14, 24, 14, 28), (GD_TWINS, 17, 17, 17, 22)],
    ),
    "field-of-the-imported-record": (
        (GD_TWINS, 14, 34),
        [(GD_TYPES, 6, 19, 6, 23), (GD_TWINS, 14, 34, 14, 38), (GD_TWINS, 20, 17, 20, 22), (GD_TYPES, 13, 9, 13, 13)],
    ),
    "variant-of-the-local-union": ((GD_TWINS, 9, 20), [(GD_TWINS, 9, 20, 9, 24), (GD_TWINS, 24, 8, 24, 12)]),
    "variant-of-the-imported-union": ((GD_TWINS, 29, 8), [(GD_TYPES, 9, 5, 9, 9), (GD_TWINS, 29, 8, 29, 12)]),
    "enum-value-named-like-a-variant": ((GD_TWINS, 10, 17), [(GD_TWINS, 10, 17, 10, 21), (GD_TWINS, 33, 19, 33, 23)]),
    "member-of-an-imported-enum": ((GD_TWINS, 36, 17), [(GD_TYPES, 7, 16, 7, 20), (GD_TWINS, 36, 17, 36, 21)]),
}


class _ReferencesWorkspace(_Workspace):
    def references(
        self, document: str, line: int, character: int, include_declaration: bool, *, ends: bool = False
    ) -> list[tuple[str, int, int]] | None:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        answer = self.session.request(
            "textDocument/references",
            {
                "textDocument": {"uri": path.as_uri()},
                "position": {"line": line, "character": character},
                "context": {"includeDeclaration": include_declaration},
            },
        )["result"]
        if answer is None:
            return None
        return [
            (
                Path(location["uri"].removeprefix("file://")).relative_to(self.root).as_posix(),
                location["range"]["start"]["line"],
                location["range"]["start"]["character"],
                *((location["range"]["end"]["line"], location["range"]["end"]["character"]) if ends else ()),
            )
            for location in answer
        ]


@pytest.fixture(scope="module")
def coverage_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _ReferencesWorkspace(
        COVERAGE_ROOT, tmp_path_factory.mktemp("refs"), {"provider_externs_path": "providers.json"}
    )
    yield workspace
    workspace.close()


@pytest.fixture(scope="module")
def prompt_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _ReferencesWorkspace(
        PROMPT_ROOT,
        tmp_path_factory.mktemp("refs"),
        {"provider_externs_path": "providers.json", "prompt_externs_path": "prompts.json"},
    )
    yield workspace
    workspace.close()


@pytest.mark.parametrize("case", COVERAGE_CASES)
def test_references_of_types_procedures_and_locals(coverage_server: _ReferencesWorkspace, case: str) -> None:
    cursor, expected = COVERAGE_CASES[case]
    assert coverage_server.references(*cursor) == expected


@pytest.mark.parametrize("case", RANGE_CASES)
def test_references_keep_their_own_definition_and_range(coverage_server: _ReferencesWorkspace, case: str) -> None:
    cursor, expected = RANGE_CASES[case]
    assert coverage_server.references(*cursor, True, ends=True) == expected


@pytest.mark.parametrize("case", PROMPT_CASES)
def test_references_of_prompts(prompt_server: _ReferencesWorkspace, case: str) -> None:
    cursor, expected = PROMPT_CASES[case]
    assert prompt_server.references(*cursor) == expected


def test_server_advertises_references(tmp_path: Path) -> None:
    workspace = _ReferencesWorkspace(COVERAGE_ROOT, tmp_path, {"provider_externs_path": "providers.json"})
    try:
        assert workspace.capabilities["referencesProvider"] is True
    finally:
        workspace.close()


def test_references_in_an_unsaved_buffer_answer_null(tmp_path: Path) -> None:
    workspace = _ReferencesWorkspace(COVERAGE_ROOT, tmp_path, {"provider_externs_path": "providers.json"})
    try:
        entry = workspace.root / GD_ENTRY
        assert workspace.references(GD_ENTRY, 12, 18, True) is not None
        workspace.session.notify(
            "textDocument/didChange",
            {
                "textDocument": {"uri": entry.as_uri(), "version": 2},
                "contentChanges": [{"text": "\n" + entry.read_text(encoding="utf-8")}],
            },
        )
        assert workspace.references(GD_ENTRY, 13, 18, True) is None
    finally:
        workspace.close()


FIXTURE_ENTRIES = (
    (COVERAGE_ROOT, GD_ENTRY, {"providers.review": "claude"}, None),
    (COVERAGE_ROOT, GD_TWINS, {"providers.review": "claude"}, None),
    (PROMPT_ROOT, PROMPT_ENTRY, {"providers.review": "claude"}, {"prompts.review": "prompts/review.md"}),
    (HOVER_ROOT, "lsp_hover/entry.orc", {"providers.review": "claude"}, None),
)


@pytest.mark.parametrize("root, entry, providers, prompts", FIXTURE_ENTRIES)
def test_no_own_name_belongs_to_two_definitions(root: Path, entry: str, providers: dict, prompts: dict | None) -> None:
    index = _index_of(_compile(root / entry, (root,), providers, prompts))
    counts = Counter(name for _, name in index.own_names)
    assert [name for name, count in counts.items() if count > 1] == []


def test_references_from_a_module_name_list_its_imports() -> None:
    index = _index_of(_compile(COVERAGE_ROOT / GD_ENTRY, (COVERAGE_ROOT,), {"providers.review": "claude"}))
    texts = {path.resolve(): path.read_text(encoding="utf-8") for path in (COVERAGE_ROOT / "lsp_gd").glob("*.orc")}
    spans = references_at_lsp_position(
        index, source_path=COVERAGE_ROOT / GD_TYPES, line=3, character=13,
        accepted_text_by_path=texts, include_declaration=False,
    )
    assert [(Path(span.start.path).name, span.start.line - 1, span.start.column - 1) for span in spans] == [
        ("entry.orc", 4, 10)
    ]
