"""Prompts in the outline and hover for the built-in language, through a real stdio server.

Plan 2026-11-30, "Second round": D1 and H4. Positions are 0-based LSP (line, UTF-16 character).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_workflow_lisp_lsp_definition_coverage import _Workspace


ROOT = Path(__file__).parent / "fixtures" / "workflow_lisp" / "modules" / "valid" / "lsp_builtin_hover"
ENTRY = "lsp_builtin_hover/entry.orc"


class _BuiltinWorkspace(_Workspace):
    def _open(self, document: str) -> Path:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        return path

    def symbols(self, document: str) -> list[dict[str, object]]:
        path = self._open(document)
        return self.session.request("textDocument/documentSymbol", {"textDocument": {"uri": path.as_uri()}})["result"]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _BuiltinWorkspace(ROOT, tmp_path_factory.mktemp("builtin"), {"provider_externs_path": "providers.json"})
    yield workspace
    workspace.close()


def _range(start_line: int, start_character: int, end_line: int, end_character: int) -> dict[str, object]:
    return {
        "start": {"line": start_line, "character": start_character},
        "end": {"line": end_line, "character": end_character},
    }


# D1: prompts in the outline.


def test_an_authored_prompt_is_a_string_symbol_with_its_form_and_name_ranges(server: _BuiltinWorkspace) -> None:
    [prompt] = [symbol for symbol in server.symbols(ENTRY) if symbol["name"] == "ask-model"]
    assert (prompt["kind"], prompt["range"], prompt["selectionRange"]) == (15, _range(8, 2, 9, 29), _range(8, 13, 8, 22))


def test_prompts_take_their_place_in_source_order(server: _BuiltinWorkspace) -> None:
    assert [symbol["name"] for symbol in server.symbols(ENTRY)] == [
        "lsp_builtin_hover/entry", "Note", "ask-model", "count-all", "run"]


def test_a_prompt_made_by_a_macro_is_not_a_symbol(server: _BuiltinWorkspace) -> None:
    assert "made" not in {symbol["name"] for symbol in server.symbols(ENTRY)}
