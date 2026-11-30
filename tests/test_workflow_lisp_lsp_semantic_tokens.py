"""Semantic tokens for prompt definitions and references (plan 2026-11-29)."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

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
CONTENT_MODIFIED = -32801

# (0-based line, token text, kind, is definition)
ENTRY_TOKENS = (
    (9, "local-ask", "prompt", True),
    (13, "approve", "prompt", True),
    (19, "approve", "prompt", False),  # request-input question
    (23, "local-ask", "prompt", False),  # in place in provider-result
    (24, "lib.shared", "prompt", False),  # alias-qualified, other module
    (25, "lsp_prompt_tokens/lib/shared", "prompt", False),  # canonical
    (26, "shared", "prompt", False),  # phased call, :only import
    (28, "shared", "prompt", False),  # argument of a Prompt[T] parameter
    (29, "local-ask", "prompt", False),  # role made with bind-proc over std/ask
    (30, "local-ask", "prompt", False),  # the same role and prompt again
    (31, "shared", "prompt", False),  # a wrapper called with one prompt ...
    (32, "shared", "prompt", False),  # ... twice
    (33, "local-ask", "prompt", False),  # after non-ASCII text
    (34, "prompts.review", "prompt", False),  # extern prompt name
    (37, "local-ask", "prompt", False),  # inside a let-proc local
    (41, "bare", "prompt", False),  # a prompt without fills passed to a wrapper ...
    (42, "bare", "prompt", False),  # ... twice
    (46, "bare", "prompt", True),
)
LIB_TOKENS = (
    (8, "shared", "prompt", True),
    (11, "prompt", "prompt-parameter", True),
    (12, "prompt", "prompt-parameter", False),  # given to :prompt
    (14, "asked", "prompt-parameter", True),
    (15, "asked", "prompt-parameter", False),  # passed on to another wrapper
)
# Decoded wire rows (line, UTF-16 start, UTF-16 length, type, modifiers); legend
# types macro=0 parameter=1, modifiers declaration=1 definition=2 prompt=4.
ENTRY_WIRE = (
    (9, 13, 9, 0, 7),
    (13, 13, 7, 0, 7),
    (19, 20, 7, 0, 4),
    (23, 64, 9, 0, 4),
    (24, 63, 10, 0, 4),
    (25, 65, 28, 0, 4),
    (26, 62, 6, 0, 4),
    (28, 47, 6, 0, 4),
    (29, 28, 9, 0, 4),
    (30, 29, 9, 0, 4),
    (31, 45, 6, 0, 4),
    (32, 46, 6, 0, 4),
    (33, 73, 9, 0, 4),  # `"😀é"` before it is 4 UTF-16 units, 7 UTF-8 bytes
    (34, 63, 14, 0, 4),
    (37, 74, 9, 0, 4),
    (41, 43, 4, 0, 4),
    (42, 43, 4, 0, 4),
    (46, 13, 4, 0, 7),
)
LIB_WIRE = (
    (8, 13, 6, 0, 7),
    (11, 46, 6, 1, 7),
    (12, 33, 6, 1, 4),
    (14, 49, 5, 1, 7),
    (15, 15, 5, 1, 4),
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
    return tuple(
        (
            token.span.start.line - 1,
            text[token.span.start.offset : token.span.end.offset],
            token.kind,
            token.definition,
        )
        for token in prompt_tokens_for_document(index, source_path=path)
    )


def test_entry_prompt_tokens_cover_every_reference_kind(index: object) -> None:
    assert _rows(index, ENTRY) == ENTRY_TOKENS


def test_library_prompt_tokens_cover_the_definition_and_prompt_parameters(
    index: object,
) -> None:
    assert _rows(index, LIB) == LIB_TOKENS


def _decode(data: list[int]) -> tuple[tuple[int, int, int, int, int], ...]:
    rows = []
    line = character = 0
    for start in range(0, len(data), 5):
        delta_line, delta_start, length, token_type, modifiers = data[start : start + 5]
        line += delta_line
        character = delta_start if delta_line else character + delta_start
        rows.append((line, character, length, token_type, modifiers))
    return tuple(rows)


class _Session:
    """A protocol client that answers the server's requests while it waits."""

    def __init__(self, process: _LspProcess) -> None:
        self.process = process
        self.next_id = 10
        self.refreshes = 0

    def read_until(self, predicate) -> dict[str, object]:
        while True:
            message, _ = self.process.read_until(lambda item: True, timeout=120.0)
            if message.get("method") == "workspace/semanticTokens/refresh":
                self.refreshes += 1
                self.process.send({"jsonrpc": "2.0", "id": message["id"], "result": None})
            if predicate(message):
                return message

    def notify(self, method: str, params: dict[str, object]) -> None:
        self.process.send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, object]) -> dict[str, object]:
        self.next_id += 1
        request_id = self.next_id
        self.process.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        return self.read_until(lambda item: item.get("id") == request_id and "method" not in item)

    def open(self, path: Path, text: str) -> None:
        self.notify(
            "textDocument/didOpen",
            {"textDocument": {"uri": path.as_uri(), "languageId": "workflow-lisp", "version": 1, "text": text}},
        )

    def open_until_refresh(self, path: Path) -> None:
        """Open a clean file; its compile ends with the server's refresh request."""

        self.open(path, path.read_text(encoding="utf-8"))
        self.read_until(lambda item: item.get("method") == "workspace/semanticTokens/refresh")

    def tokens(self, path: Path) -> dict[str, object]:
        return self.request("textDocument/semanticTokens/full", {"textDocument": {"uri": path.as_uri()}})


def _start(workspace: Path, capabilities: dict[str, object]) -> tuple[_LspProcess, _Session, dict[str, object]]:
    process = _LspProcess(workspace)
    process.send(
        _initialize_request(
            1,
            root_uri=workspace.as_uri(),
            initialization_options={
                "source_roots": [str(workspace)],
                "provider_externs_path": "providers.json",
                "prompt_externs_path": "prompts.json",
            },
            capabilities=capabilities,
        )
    )
    initialized, _ = process.read_until(lambda item: item.get("id") == 1)
    process.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    return process, _Session(process), initialized["result"]["capabilities"]


_REFRESHING_CLIENT = {"workspace": {"semanticTokens": {"refreshSupport": True}}}


def test_real_server_refreshes_after_each_compile_and_answers_content_modified_without_one(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(ROOT, workspace)
    broken = workspace / "lsp_prompt_tokens" / "broken.orc"
    broken_text = '(workflow-lisp\n  (defprompt ask (:fills (q :text)) -> String "x {q}")\n'
    broken.write_text(broken_text, encoding="utf-8")
    entry, lib = workspace / ENTRY, workspace / LIB
    process, session, capabilities = _start(workspace, _REFRESHING_CLIENT)
    try:
        provider = capabilities["semanticTokensProvider"]
        assert provider["legend"] == {
            "tokenTypes": ["macro", "parameter"],
            "tokenModifiers": ["declaration", "definition", "prompt"],
        }
        assert provider["full"] is True
        assert session.tokens(lib)["error"]["code"] == CONTENT_MODIFIED  # never opened

        session.open_until_refresh(entry)
        assert _decode(session.tokens(entry)["result"]["data"]) == ENTRY_WIRE
        definition = session.request(
            "textDocument/definition",
            {"textDocument": {"uri": entry.as_uri()}, "position": {"line": 23, "character": 66}},
        )
        assert definition["result"]["range"]["start"]["line"] == 9
        symbols = session.request("textDocument/documentSymbol", {"textDocument": {"uri": entry.as_uri()}})
        assert "exercise" in {symbol["name"] for symbol in symbols["result"]}

        session.open_until_refresh(lib)
        assert _decode(session.tokens(lib)["result"]["data"]) == LIB_WIRE

        session.open(broken, broken_text)
        published = session.read_until(
            lambda item: item.get("method") == "textDocument/publishDiagnostics"
            and item["params"]["uri"] == broken.as_uri()
        )
        assert published["params"]["diagnostics"]
        assert session.tokens(broken)["error"]["code"] == CONTENT_MODIFIED

        session.notify(
            "textDocument/didChange",
            {
                "textDocument": {"uri": entry.as_uri(), "version": 2},
                "contentChanges": [{"text": "\n" + entry.read_text(encoding="utf-8")}],
            },
        )
        assert session.tokens(entry)["error"]["code"] == CONTENT_MODIFIED
        process.shutdown()
    finally:
        process.close()


def test_real_server_answers_utf16_columns_to_a_client_that_prefers_utf8(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(ROOT, workspace)
    entry = workspace / ENTRY
    process, session, capabilities = _start(
        workspace,
        {**_REFRESHING_CLIENT, "general": {"positionEncodings": ["utf-8", "utf-16"]}},
    )
    try:
        assert capabilities["positionEncoding"] == "utf-16"
        session.open_until_refresh(entry)
        rows = _decode(session.tokens(entry)["result"]["data"])
        assert (33, 73, 9, 0, 4) in rows
        process.shutdown()
    finally:
        process.close()
