"""Go-to-definition, find-references and hover on externs through a real stdio server (plan 2026-11-30,
fourth round, F3).

A provider or prompt extern and a `command-result` step name go to their key in the manifest the server was
initialized with. Positions are 0-based LSP (line, UTF-16 character); a location is `(document, start line,
start, end line, end)`.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from orchestrator.lsp.server import _json_key_location
from tests.test_workflow_lisp_lsp_references import _ReferencesWorkspace
from tests.test_workflow_lisp_lsp_semantic_tokens import ROOT as PROMPT_ROOT


EXTERN_ROOT = PROMPT_ROOT.parent / "lsp_externs"
ENTRY = "externs/entry.orc"
OPTIONS = {
    "provider_externs_path": "providers.json",
    "prompt_externs_path": "prompts.json",
    "command_boundaries_path": "commands.json",
}
PLANNER_KEY = ("providers.json", 1, 2, 1, 21)
PROMPT_KEY = ("prompts.json", 1, 2, 1, 15)
CODER_KEY = ("providers.json", 2, 2, 2, 19)

DEFINITION_CASES = {
    "provider": ((ENTRY, 10, 34), PLANNER_KEY),
    "part-after-the-dot-of-a-provider": ((ENTRY, 10, 45), PLANNER_KEY),
    "second-provider": ((ENTRY, 11, 35), CODER_KEY),
    "prompt-extern": ((ENTRY, 10, 60), PROMPT_KEY),
    "prompt-extern-again": ((ENTRY, 12, 97), PROMPT_KEY),
    "command-step-name": ((ENTRY, 13, 23), ("commands.json", 1, 2, 1, 13)),
    "command-result-head": ((ENTRY, 13, 8), None),
    # with `:adapter` the compiler binds the adapter: its name goes to the key, the step name answers nothing
    "adapter-name": ((ENTRY, 16, 45), ("commands.json", 2, 2, 2, 16)),
    "step-name-of-an-adapter-call": ((ENTRY, 16, 22), None),
    # an extern passed to a `Provider` parameter, at each call; an extern inside a procedure that takes one
    "provider-passed-to-a-parameter": ((ENTRY, 22, 25), CODER_KEY),
    "provider-passed-again": ((ENTRY, 23, 25), CODER_KEY),
    "prompt-extern-in-a-procedure-taking-a-provider": ((ENTRY, 19, 35), PROMPT_KEY),
}

REFERENCE_CASES = {
    "provider-with-its-key": (
        (ENTRY, 10, 34, True), [PLANNER_KEY, (ENTRY, 10, 34, 10, 51), (ENTRY, 12, 35, 12, 52)],
    ),
    "provider-without-its-key": ((ENTRY, 12, 40, False), [(ENTRY, 10, 34, 10, 51), (ENTRY, 12, 35, 12, 52)]),
    "prompt-extern-used-four-times": (
        (ENTRY, 11, 60, True),
        [PROMPT_KEY, (ENTRY, 10, 60, 10, 71), (ENTRY, 11, 58, 11, 69), (ENTRY, 12, 97, 12, 108), (ENTRY, 19, 33, 19, 44)],
    ),
    "provider-passed-to-a-provider-parameter": (
        (ENTRY, 23, 25, True),
        [CODER_KEY, (ENTRY, 11, 34, 11, 49), (ENTRY, 22, 23, 22, 38), (ENTRY, 23, 23, 23, 38)],
    ),
    "adapter-name": ((ENTRY, 16, 45, True), [("commands.json", 2, 2, 2, 16), (ENTRY, 16, 42, 16, 54)]),
    "command-step-name": ((ENTRY, 13, 23, True), [("commands.json", 1, 2, 1, 13), (ENTRY, 13, 22, 13, 31)]),
}


class _ExternWorkspace(_ReferencesWorkspace):
    def _opened(self, document: str) -> Path:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        return path

    def definition_range(self, document: str, line: int, character: int) -> tuple[str, int, int, int, int] | None:
        path = self._opened(document)
        location = self.session.request(
            "textDocument/definition",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )["result"]
        if location is None:
            return None
        start, end = location["range"]["start"], location["range"]["end"]
        target = Path(location["uri"].removeprefix("file://")).relative_to(self.root).as_posix()
        return target, start["line"], start["character"], end["line"], end["character"]

    def hover_value(self, document: str, line: int, character: int) -> str | None:
        path = self._opened(document)
        answer = self.session.request(
            "textDocument/hover",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )["result"]
        return None if answer is None else answer["contents"]["value"]


@pytest.fixture(scope="module")
def extern_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _ExternWorkspace(EXTERN_ROOT, tmp_path_factory.mktemp("externs"), OPTIONS)
    yield workspace
    workspace.close()


@pytest.mark.parametrize("case", DEFINITION_CASES)
def test_definition_of_an_extern_is_its_manifest_key(extern_server: _ExternWorkspace, case: str) -> None:
    cursor, expected = DEFINITION_CASES[case]
    assert extern_server.definition_range(*cursor) == expected


@pytest.mark.parametrize("case", REFERENCE_CASES)
def test_references_of_an_extern_list_every_token_naming_it(extern_server: _ExternWorkspace, case: str) -> None:
    cursor, expected = REFERENCE_CASES[case]
    assert extern_server.references(*cursor, ends=True) == expected


HOVER_CASES = {
    "command-step-name": ((ENTRY, 13, 23), "**command** `dev-check`\n\n```text\nstable_command: python check.py\n```"),
    "adapter-name": (
        (ENTRY, 16, 45), "**command** `fetch_report`\n\n```text\nstable_command: python check.py fetch-report\n```"),
    "provider-passed-to-a-parameter": ((ENTRY, 22, 25), "**provider** `providers.coder`\n\n```text\nclaude\n```"),
}


@pytest.mark.parametrize("case", HOVER_CASES)
def test_hover_on_a_command_or_an_untyped_extern_shows_its_binding(extern_server: _ExternWorkspace, case: str) -> None:
    cursor, expected = HOVER_CASES[case]
    assert extern_server.hover_value(*cursor) == expected


def test_a_key_written_with_an_escape_is_found_where_it_is_written(tmp_path: Path) -> None:
    root = tmp_path / "fixture"
    shutil.copytree(EXTERN_ROOT, root)
    (root / "providers.json").write_text(
        '{"providers\\u002eplanner": "claude", "providers.coder": "claude"}', encoding="utf-8")
    workspace = _ExternWorkspace(root, tmp_path, OPTIONS)
    try:
        assert workspace.definition_range(ENTRY, 10, 34) == ("providers.json", 0, 1, 0, 25)
        assert workspace.references(ENTRY, 10, 34, True) == [("providers.json", 0, 1), (ENTRY, 10, 34), (ENTRY, 12, 35)]
        assert workspace.definition_range(ENTRY, 11, 35) == ("providers.json", 0, 37, 0, 54)
    finally:
        workspace.close()


def test_a_manifest_key_range_counts_utf16_columns(tmp_path: Path) -> None:
    manifest = tmp_path / "commands.json"
    manifest.write_text('{"\U0001f642": 1, "dev-check": {}}', encoding="utf-8")
    found = _json_key_location(manifest, "dev-check")
    assert (found.range.start.line, found.range.start.character, found.range.end.character) == (0, 10, 21)


@pytest.mark.parametrize("text", ['{"other": 1}', '["dev-check"]', "not json"])
def test_a_manifest_without_that_top_level_key_has_no_location(tmp_path: Path, text: str) -> None:
    manifest = tmp_path / "commands.json"
    manifest.write_text(text, encoding="utf-8")
    assert _json_key_location(manifest, "dev-check") is None


# a name that is also a key nested in another entry's value, or written inside a string, is found at the top
# level; a key written twice is found where a JSON reader takes it, the last time
TOP_LEVEL_CASES = {
    "nested-key-of-the-same-name": (
        '{"dev-check": {"stable_command": ["python"], "closure": ["x"]}, "closure": {}}', "closure"),
    "a-key-written-twice-is-the-last": ('{"closure": 1, "dev-check": 2, "closure": 3}', "closure"),
    "brackets-and-quotes-inside-strings": ('{"a": "[{\\"closure\\": ", "closure": 1}', "closure"),
}


@pytest.mark.parametrize("case", TOP_LEVEL_CASES)
def test_only_a_key_of_the_top_level_object_is_found(tmp_path: Path, case: str) -> None:
    text, name = TOP_LEVEL_CASES[case]
    manifest = tmp_path / "commands.json"
    manifest.write_text(text, encoding="utf-8")
    found = _json_key_location(manifest, name)
    start = text.rindex(f'"{name}"')
    assert (found.range.start.character, found.range.end.character) == (start, start + len(name) + 2)


def test_a_missing_manifest_has_no_location(tmp_path: Path) -> None:
    assert _json_key_location(tmp_path / "absent.json", "dev-check") is None
