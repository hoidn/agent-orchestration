"""Semantic tokens for prompt definitions and references (plan 2026-11-29)."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from orchestrator.lsp.coordinates import source_span_to_lsp_range
from orchestrator.lsp.navigation import (
    build_navigation_index,
    project_form_completion_rows,
    prompt_tokens_for_document,
)
from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
from orchestrator.workflow_lisp.form_registry import registered_form_heads
from tests.test_workflow_lisp_lsp_stdio import _initialize_request, _LspProcess


ROOT = (
    Path(__file__).parent
    / "fixtures"
    / "workflow_lisp"
    / "modules"
    / "valid"
    / "lsp_prompt_tokens"
)
ENTRY = Path("lsp_prompt_tokens/entry.orc")
LIB = Path("lsp_prompt_tokens/lib.orc")

# (0-based line, token text, kind, is definition)
ENTRY_TOKENS = (
    (9, "local-ask", "prompt", True),
    (13, "approve", "prompt", True),
    (17, "approve", "prompt", False),  # request-input question
    (21, "local-ask", "prompt", False),  # in place in provider-result
    (22, "lib.shared", "prompt", False),  # alias-qualified, other module
    (23, "lsp_prompt_tokens/lib/shared", "prompt", False),  # canonical
    (24, "shared", "prompt", False),  # phased call, :only import
    (26, "shared", "prompt", False),  # argument of a Prompt[T] parameter
    (27, "local-ask", "prompt", False),  # role made with bind-proc over std/ask
    (28, "prompts.review", "prompt", False),  # extern prompt name
)
LIB_TOKENS = (
    (8, "shared", "prompt", True),
    (11, "prompt", "prompt-parameter", True),
    (12, "prompt", "prompt-parameter", False),  # given to :prompt
    (14, "asked", "prompt-parameter", True),
    (15, "asked", "prompt-parameter", False),  # passed on to another wrapper
)


@pytest.fixture(scope="module")
def index() -> object:
    root = ROOT.resolve()
    result = compile_stage3_entrypoint(
        root / ENTRY,
        source_roots=(root,),
        provider_externs={"providers.review": "claude"},
        prompt_externs={"prompts.review": "prompts/review.md"},
        command_boundaries={},
        validate_shared=False,
        workspace_root=root,
    )
    return build_navigation_index(
        result,
        frozen_form_completions=project_form_completion_rows(
            tuple(registered_form_heads(target_dsl_version=None))
        ),
    )


def _rows(index: object, relative: Path) -> tuple[tuple[int, str, str, bool], ...]:
    path = (ROOT / relative).resolve()
    text = path.read_text(encoding="utf-8")
    rows = []
    for token in prompt_tokens_for_document(index, source_path=path):
        line = source_span_to_lsp_range(token.span, text)["start"]["line"]
        rows.append(
            (
                line,
                text[token.span.start.offset : token.span.end.offset],
                token.kind,
                token.definition,
            )
        )
    return tuple(rows)


def test_entry_prompt_tokens_cover_every_reference_kind(index: object) -> None:
    assert _rows(index, ENTRY) == ENTRY_TOKENS


def test_library_prompt_tokens_cover_the_definition_and_prompt_parameters(
    index: object,
) -> None:
    assert _rows(index, LIB) == LIB_TOKENS


def _decode(data: list[int]) -> tuple[tuple[int, int, int, int, int], ...]:
    rows = []
    line = character = 0
    for index in range(0, len(data), 5):
        delta_line, delta_start, length, token_type, modifiers = data[index : index + 5]
        line += delta_line
        character = delta_start if delta_line else character + delta_start
        rows.append((line, character, length, token_type, modifiers))
    return tuple(rows)


def _expected_wire(
    index: object,
    relative: Path,
) -> tuple[tuple[int, int, int, int, int], ...]:
    """The index rows the tests above check, as decoded (line, start, length, type, modifiers)."""

    path = (ROOT / relative).resolve()
    text = path.read_text(encoding="utf-8")
    wire = []
    for token in prompt_tokens_for_document(index, source_path=path):
        start = source_span_to_lsp_range(token.span, text)["start"]
        wire.append(
            (
                start["line"],
                start["character"],
                token.span.end.offset - token.span.start.offset,
                {"prompt": 0, "prompt-parameter": 1}[token.kind],
                0b11 if token.definition else 0,
            )
        )
    return tuple(wire)


class _Session:
    def __init__(self, process: _LspProcess) -> None:
        self.process = process
        self.next_id = 10

    def open_and_settle(self, path: Path, text: str) -> list[object]:
        self.process.send(
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        "uri": path.as_uri(),
                        "languageId": "workflow-lisp",
                        "version": 1,
                        "text": text,
                    }
                },
            }
        )
        # A clean success publishes nothing new, so wait for the compile's progress end.
        diagnostics: list[object] = []
        while True:
            message, _ = self.process.read_until(lambda item: "method" in item, timeout=120.0)
            if message["method"] == "window/workDoneProgress/create":
                self.process.send({"jsonrpc": "2.0", "id": message["id"], "result": None})
            elif (
                message["method"] == "textDocument/publishDiagnostics"
                and message["params"]["uri"] == path.as_uri()
            ):
                diagnostics = message["params"]["diagnostics"]
            elif message["method"] == "$/progress" and message["params"]["value"]["kind"] == "end":
                return diagnostics

    def tokens(self, path: Path) -> dict[str, object]:
        self.next_id += 1
        request_id = self.next_id
        self.process.send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "textDocument/semanticTokens/full",
                "params": {"textDocument": {"uri": path.as_uri()}},
            }
        )
        response, _ = self.process.read_until(
            lambda item: item.get("id") == request_id,
            timeout=60.0,
        )
        return response


def test_real_server_serves_prompt_tokens_and_empty_data_without_a_current_compile(
    tmp_path: Path,
    index: object,
) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(ROOT, workspace)
    broken = workspace / "lsp_prompt_tokens" / "broken.orc"
    broken_text = '(workflow-lisp\n  (defprompt ask (:fills (q :text)) -> String "x {q}")\n'
    broken.write_text(broken_text, encoding="utf-8")
    process = _LspProcess(workspace)
    try:
        process.send(
            _initialize_request(
                1,
                root_uri=workspace.as_uri(),
                initialization_options={
                    "source_roots": [str(workspace)],
                    "provider_externs_path": "providers.json",
                    "prompt_externs_path": "prompts.json",
                },
                capabilities={"window": {"workDoneProgress": True}},
            )
        )
        initialized, _ = process.read_until(lambda item: item.get("id") == 1)
        provider = initialized["result"]["capabilities"]["semanticTokensProvider"]
        assert provider["legend"] == {
            "tokenTypes": ["macro", "parameter"],
            "tokenModifiers": ["declaration", "definition"],
        }
        assert provider["full"] is True
        process.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        session = _Session(process)

        for relative in (ENTRY, LIB):
            path = workspace / relative
            assert session.open_and_settle(path, path.read_text(encoding="utf-8")) == []
            response = session.tokens(path)
            assert _decode(response["result"]["data"]) == _expected_wire(index, relative)

        assert session.open_and_settle(broken, broken_text) != []
        broken_response = session.tokens(broken)
        assert "error" not in broken_response
        assert broken_response["result"]["data"] == []

        entry = workspace / ENTRY
        process.send(
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didChange",
                "params": {
                    "textDocument": {"uri": entry.as_uri(), "version": 2},
                    "contentChanges": [
                        {"text": "\n" + entry.read_text(encoding="utf-8")}
                    ],
                },
            }
        )
        dirty_response = session.tokens(entry)
        assert "error" not in dirty_response
        assert dirty_response["result"]["data"] == []
        process.shutdown()
    finally:
        process.close()
