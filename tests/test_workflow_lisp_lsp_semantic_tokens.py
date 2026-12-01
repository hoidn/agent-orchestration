"""Semantic tokens: prompts (plan 2026-11-29) and names (plan 2026-11-30, whole-language highlighting, S2)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from lsprotocol import types

from orchestrator.lsp import compile_driver as lsp_compile_driver
from orchestrator.lsp import coordinates as lsp_coordinates
from orchestrator.lsp import navigation as navigation_module
from orchestrator.lsp import server as server_module
from orchestrator.lsp import state as lsp_state
from orchestrator.lsp.navigation import (
    _original_syntax_lists,
    build_navigation_index,
    project_form_completion_rows,
    prompt_tokens_for_document,
    semantic_tokens_for_document,
)
from orchestrator.lsp.server import WorkflowLispLanguageServer
from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
from orchestrator.workflow_lisp.form_registry import registered_form_heads
from orchestrator.workflow_lisp.syntax import SyntaxIdentifier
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


def _compile(entry: Path, roots: tuple[Path, ...], providers: dict, prompts: dict | None = None) -> object:
    return compile_stage3_entrypoint(
        entry.resolve(),
        source_roots=tuple(root.resolve() for root in roots),
        provider_externs=providers,
        prompt_externs=prompts or {},
        command_boundaries={},
        validate_shared=False,
        workspace_root=roots[0].resolve(),
    )


def _index_of(result: object) -> object:
    return build_navigation_index(
        result,
        frozen_form_completions=project_form_completion_rows(
            tuple(registered_form_heads(target_dsl_version=None))
        ),
    )


@pytest.fixture(scope="module")
def index() -> object:
    return _index_of(_compile(
        ROOT / ENTRY, (ROOT,), {"providers.review": "claude"}, {"prompts.review": "prompts/review.md"}
    ))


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


LEGEND = {
    "tokenTypes": ["macro", "parameter", "function", "type", "variable", "namespace", "enumMember", "property"],
    "tokenModifiers": ["declaration", "definition", "prompt", "effect", "readonly"],
}
# S3: slots and an enum where declared (`property`, `enumMember`), the two macros where defined and called
# (`macro` without `prompt`); types enumMember=6 property=7, modifiers declaration|definition=3.
S3_ENTRY_WIRE = [
    (9, 32, 7, 7, 3), (12, 20, 3, 6, 3), (12, 24, 2, 6, 3), (13, 30, 7, 7, 3),
    (15, 12, 6, 0, 3), (16, 12, 4, 0, 3), (39, 64, 6, 0, 0), (40, 63, 4, 0, 0),
]
# Line 33 of the entry, after `"😀é"` (4 UTF-16 units): a local binder, an extern, a prompt, a parameter.
WIDE_LINE_WIRE = [(33, 12, 4, 4, 3), (33, 34, 16, 4, 16), (33, 73, 9, 0, 4), (33, 92, 7, 1, 0)]


def _prompt_rows(rows: tuple[tuple[int, int, int, int, int], ...]) -> tuple[tuple[int, int, int, int, int], ...]:
    return tuple(row for row in rows if row[4] & 4)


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
        assert provider["legend"] == LEGEND  # append-only: the prompt rows keep their numbers
        assert provider["full"] is True
        assert session.tokens(lib)["error"]["code"] == CONTENT_MODIFIED  # never opened

        session.open_until_refresh(entry)
        entry_rows = _decode(session.tokens(entry)["result"]["data"])
        assert _prompt_rows(entry_rows) == ENTRY_WIRE
        assert [row for row in entry_rows if row[0] == 33] == WIDE_LINE_WIRE
        assert [row for row in entry_rows if row[3] in (6, 7) or (row[3] == 0 and not row[4] & 4 and row[0] != 4)] \
            == S3_ENTRY_WIRE  # line 4: a prompt in `:only` is `macro` without `prompt` (S2)
        definition = session.request(
            "textDocument/definition",
            {"textDocument": {"uri": entry.as_uri()}, "position": {"line": 23, "character": 66}},
        )
        assert definition["result"]["range"]["start"]["line"] == 9
        symbols = session.request("textDocument/documentSymbol", {"textDocument": {"uri": entry.as_uri()}})
        assert "exercise" in {symbol["name"] for symbol in symbols["result"]}

        session.open_until_refresh(lib)
        assert _prompt_rows(_decode(session.tokens(lib)["result"]["data"])) == LIB_WIRE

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


# Names (plan 2026-11-30, whole-language highlighting, S2). Rows are (1-based line, text, type, modifiers),
# in source order; `d` is `declaration` with `definition`.

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = REPO_ROOT / "workflows" / "examples"
ASK_ROLES = EXAMPLES / "ask_roles.orc"
COVERAGE_ROOT = ROOT.parent / "lsp_definition_coverage"
KISS = REPO_ROOT / "tests" / "fixtures" / "workflow_lisp" / "current_examples" / "kiss_backlog_item.orc"
KISS_INPUTS = REPO_ROOT / "tests" / "fixtures" / "workflow_lisp" / "retired_examples" / "inputs" / "kiss_backlog_item"


def _modifiers(modifiers: frozenset[str]) -> str:
    rest = sorted(modifiers - {"declaration", "definition"})
    return " ".join((["d"] if {"declaration", "definition"} <= modifiers else []) + rest)


def _name_rows(index: object, path: Path) -> list[tuple[int, str, str, str]]:
    text = path.read_text(encoding="utf-8")
    return [
        (token.span.start.line, text[token.span.start.offset : token.span.end.offset], token.token_type,
         _modifiers(token.modifiers))
        for token in semantic_tokens_for_document(index, source_path=path)
    ]


# fmt: off
ASK_ROLES_ROWS = [
    (4, "ask_roles", "namespace", "d"),
    (5, "std/ask", "namespace", ""), (5, "ask", "function", ""),
    (6, "run", "function", ""),
    (16, "Plan", "type", "d"), (16, "steps", "property", "d"), (16, "List[String]", "type", ""),
    (17, "Change", "type", "d"), (17, "summary", "property", "d"), (17, "String", "type", ""),
    (18, "Verdict", "type", "d"), (18, "approved", "property", "d"), (18, "Bool", "type", ""),
    (18, "findings", "property", "d"), (18, "List[String]", "type", ""),
    (20, "plan-steps", "macro", "d prompt"), (20, "task", "property", "d"), (20, "Plan", "type", ""),
    (22, "do-step", "macro", "d prompt"), (22, "task", "property", "d"), (22, "step", "property", "d"),
    (22, "Change", "type", ""),
    (24, "judge", "macro", "d prompt"), (24, "task", "property", "d"), (24, "steps", "property", "d"),
    (24, "List[String]", "type", ""), (24, "changes", "property", "d"), (24, "List[Change]", "type", ""),
    (24, "Verdict", "type", ""),
    (27, "run", "function", "d"), (27, "task", "parameter", "d"), (27, "String", "type", ""),
    (27, "Verdict", "type", ""),
    (28, "planner", "function", "d"), (28, "ask", "function", ""), (28, "providers.claude", "variable", "readonly"),
    (29, "coder", "function", "d"), (29, "ask", "function", ""), (29, "providers.claude", "variable", "readonly"),
    (30, "reviewer", "function", "d"), (30, "ask", "function", ""),
    (30, "providers.claude", "variable", "readonly"),
    (31, "plan", "variable", "d"), (31, "planner", "function", "effect"), (31, "plan-steps", "macro", "prompt"),
    (31, "task", "parameter", ""),
    (32, "changes", "variable", "d"), (32, "step", "variable", "d"), (32, "plan.steps", "variable", ""),
    (33, "coder", "function", "effect"), (33, "do-step", "macro", "prompt"), (33, "task", "parameter", ""),
    (33, "step", "variable", ""),
    (34, "reviewer", "function", "effect"), (34, "judge", "macro", "prompt"), (34, "task", "parameter", ""),
    (34, "plan.steps", "variable", ""), (34, "changes", "variable", ""),
]

# A generic body: its parameters and types as written. The call of `relay` has `effect`: the generic `relay`
# has none of its own, but a specialization of it in the program has (its caller's provider).
LIB_ROWS = [
    (4, "lsp_prompt_tokens/lib", "namespace", "d"),
    (5, "Note", "type", ""), (5, "shared", "macro", ""), (5, "relay", "function", ""), (5, "relay-on", "function", ""),
    (7, "Note", "type", "d"), (7, "text", "property", "d"), (7, "String", "type", ""),
    (9, "shared", "macro", "d prompt"), (9, "message", "property", "d"), (9, "Note", "type", ""),
    (12, "relay", "function", "d"), (12, "who", "parameter", "d"), (12, "Provider", "type", ""),
    (12, "prompt", "parameter", "d prompt"), (12, "Prompt[T]", "type", ""), (12, "T", "type", ""),
    (13, "who", "parameter", ""), (13, "prompt", "parameter", "prompt"),
    (15, "relay-on", "function", "d"), (15, "who", "parameter", "d"), (15, "Provider", "type", ""),
    (15, "asked", "parameter", "d prompt"), (15, "Prompt[T]", "type", ""), (15, "T", "type", ""),
    (16, "relay", "function", "effect"), (16, "who", "parameter", ""), (16, "asked", "parameter", "prompt"),
]

# Each binder kind, a shadowed name, the import names.
COVERAGE_ROWS = [
    (4, "lsp_gd/entry", "namespace", "d"),
    (5, "lsp_gd/types", "namespace", ""), (5, "Note", "type", ""), (5, "Outcome", "type", ""),
    (5, "describe", "function", ""),
    (6, "run", "function", ""),
    (8, "Plan", "type", "d"), (8, "steps", "property", "d"), (8, "List[Note]", "type", ""),
    (8, "mood", "property", "d"), (8, "types.Mood", "type", ""),
    (9, "split", "macro", "d prompt"), (9, "task", "property", "d"), (9, "Plan", "type", ""),
    (12, "first-text", "function", "d"), (12, "plan", "parameter", "d"), (12, "Plan", "type", ""),
    (12, "String", "type", ""),
    (13, "notes", "variable", "d"), (13, "plan.steps", "parameter", ""),
    (14, "count", "variable", "d"), (14, "notes", "variable", ""),
    # the inner `notes` shadows the outer one, which its own binding still reads
    (15, "notes", "variable", "d"), (15, "note", "variable", "d"), (15, "notes", "variable", ""),
    (15, "describe", "function", ""), (15, "note", "variable", ""),
    (16, "notes", "variable", ""),
    (18, "outcome-text", "function", "d"), (18, "outcome", "parameter", "d"), (18, "Outcome", "type", ""),
    (18, "String", "type", ""),
    (19, "outcome", "parameter", ""),
    (20, "DONE", "enumMember", ""), (20, "done", "variable", "d"), (20, "describe", "function", ""),
    (20, "done.note", "variable", ""),
    (21, "FAILED", "enumMember", ""), (21, "failed", "variable", "d"), (21, "failed.reason", "variable", ""),
    (23, "wrap", "function", "d"), (23, "note", "parameter", "d"), (23, "Note", "type", ""),
    (23, "Outcome", "type", ""),
    (24, "Outcome", "type", ""), (24, "DONE", "enumMember", ""), (24, "Note", "type", ""),
    (24, "note.text", "parameter", ""),
    (26, "run", "function", "d"), (26, "task", "parameter", "d"), (26, "String", "type", ""),
    (26, "Plan", "type", ""),
    (27, "providers.review", "variable", "readonly"), (27, "split", "macro", "prompt"),
    (27, "task", "parameter", ""),
    (29, "count-up", "function", "d"), (29, "limit", "parameter", "d"), (29, "Int", "type", ""),
    (29, "Int", "type", ""),
    (30, "step", "variable", "d"),
    (31, "step", "variable", ""), (31, "limit", "parameter", ""), (31, "step", "variable", ""),
    (31, "step", "variable", ""),
    # a loop binder over a parameter of the same name, in the body and in `:on-exhausted`
    (33, "count-to", "function", "d"), (33, "s", "parameter", "d"), (33, "Int", "type", ""),
    (33, "Int", "type", ""),
    (34, "s", "variable", "d"), (34, "s", "variable", ""),
    (35, "s", "variable", ""), (35, "s", "variable", ""), (35, "s", "variable", ""),
    (37, "state-loop", "function", "d"), (37, "state", "parameter", "d"), (37, "String", "type", ""),
    (37, "Int", "type", ""),
    (38, "i", "property", "d"), (38, "Int", "type", ""),
    (38, "state.i", "variable", ""),  # a `loop-state` field's type is not kept with its span
    (39, "state", "variable", "d"), (39, "state.i", "variable", ""), (39, "state.i", "variable", ""),
    (39, "state", "variable", ""), (39, "state.i", "variable", ""),
    # a `let-proc` local: its parameter and types; its name, its call and the capture `n` have no fact
    (41, "local-add", "function", "d"), (41, "n", "parameter", "d"), (41, "Int", "type", ""),
    (41, "Int", "type", ""),
    (42, "x", "parameter", "d"), (42, "Int", "type", ""), (42, "Int", "type", ""), (42, "x", "parameter", ""),
    (45, "make-note", "function", "d"), (45, "text", "parameter", "d"), (45, "String", "type", ""),
    (45, "Note", "type", ""),
    (46, "Note", "type", ""), (46, "text", "parameter", ""),
    (48, "label", "function", "d"), (48, "prefix", "parameter", "d"), (48, "String", "type", ""),
    (48, "note", "parameter", "d"), (48, "Note", "type", ""), (48, "String", "type", ""),
    (49, "prefix", "parameter", ""), (49, "note.text", "parameter", ""),
    (51, "labelled", "function", "d"), (51, "note", "parameter", "d"), (51, "Note", "type", ""),
    (51, "String", "type", ""),
    (52, "tag", "function", "d"), (52, "label", "function", ""),
    (53, "note", "parameter", ""),
    (55, "again", "function", "d"), (55, "task", "parameter", "d"), (55, "String", "type", ""),
    (55, "Plan", "type", ""),
    (56, "run", "function", "effect"), (56, "task", "parameter", ""),
    (58, "Pace", "type", "d"), (58, "SLOW", "enumMember", "d"), (58, "FAST", "enumMember", "d"),
    (60, "fast?", "function", "d"), (60, "pace", "parameter", "d"), (60, "Pace", "type", ""), (60, "Bool", "type", ""),
    (61, "pace", "parameter", ""), (61, "Pace.FAST", "enumMember", ""),  # the whole token names the member
]
# fmt: on


@pytest.fixture(scope="module")
def ask_roles_index() -> object:
    providers = json.loads((EXAMPLES / "inputs" / "ask_roles" / "providers.json").read_text(encoding="utf-8"))
    return _index_of(_compile(ASK_ROLES, (EXAMPLES, REPO_ROOT / "workflows" / "library"), providers))


def test_ask_roles_names_are_coloured_by_compiler_facts(ask_roles_index: object) -> None:
    assert _name_rows(ask_roles_index, ASK_ROLES) == ASK_ROLES_ROWS


def test_the_prompt_rows_are_the_prompt_tokens_unchanged(index: object) -> None:
    for relative, expected in ((ENTRY, ENTRY_TOKENS), (LIB, LIB_TOKENS)):
        rows = [(line - 1, text, "prompt" if kind == "macro" else "prompt-parameter", modifiers.startswith("d"))
                for line, text, kind, modifiers in _name_rows(index, (ROOT / relative).resolve())
                if "prompt" in modifiers.split()]
        assert tuple(rows) == expected


def test_a_generic_body_has_its_parameters_and_types_as_written(index: object) -> None:
    assert _name_rows(index, (ROOT / LIB).resolve()) == LIB_ROWS


def test_binders_shadowing_and_import_names() -> None:
    entry = COVERAGE_ROOT / "lsp_gd" / "entry.orc"
    index = _index_of(_compile(entry, (COVERAGE_ROOT,), {"providers.review": "claude"}))
    assert _name_rows(index, entry.resolve()) == COVERAGE_ROWS


def test_members_and_fields_where_declared_in_another_module() -> None:
    """S3: a union's variants and their fields, an enum's members, a record's fields, where the types module declares them."""

    entry = COVERAGE_ROOT / "lsp_gd" / "entry.orc"
    index = _index_of(_compile(entry, (COVERAGE_ROOT,), {"providers.review": "claude"}))
    rows = _name_rows(index, (COVERAGE_ROOT / "lsp_gd" / "types.orc").resolve())
    assert [row for row in rows if row[2] in ("enumMember", "property")] == [
        (7, "text", "property", "d"),
        (8, "CALM", "enumMember", "d"), (8, "ANGRY", "enumMember", "d"),
        (10, "DONE", "enumMember", "d"), (10, "note", "property", "d"),
        (11, "FAILED", "enumMember", "d"), (11, "reason", "property", "d"),
    ]


def test_macros_where_defined_and_called(index: object) -> None:
    """S3: a `defmacro` name and each call head of it; nothing inside the template or the call's arguments."""

    rows = _name_rows(index, (ROOT / ENTRY).resolve())
    assert [row for row in rows if row[2] == "macro" and "prompt" not in row[3] and row[0] != 5] == [  # 5: `:only`
        (16, "ask-it", "macro", "d"), (17, "pass", "macro", "d"), (40, "ask-it", "macro", ""), (41, "pass", "macro", ""),
    ]
    assert [row for row in rows if row[0] in (16, 17) and row[2] != "macro"] == []


def test_an_extern_prompt_stays_a_prompt_and_a_role_call_is_an_effect(index: object, ask_roles_index: object) -> None:
    entry_rows = _name_rows(index, (ROOT / ENTRY).resolve())
    assert (35, "prompts.review", "macro", "prompt") in entry_rows
    assert (31, "planner", "function", "effect") in _name_rows(ask_roles_index, ASK_ROLES)


def test_no_name_inside_a_macro_call_is_coloured_but_its_head() -> None:
    """A library macro's call head is `macro` (S3); `review-revise-loop`, a registered form, keeps the syntax colour."""

    inputs = {name: json.loads((KISS_INPUTS / f"{name}.json").read_text(encoding="utf-8"))
              for name in ("providers", "prompts")}
    result = _compile(KISS, (KISS.parent,), inputs["providers"], inputs["prompts"])
    index = _index_of(result)
    source = result.graph.modules_by_name["kiss_backlog_item"].syntax_module
    calls = [form.span for form in _original_syntax_lists(source)
             if form.items and type(form.items[0]) is SyntaxIdentifier and form.items[0].resolved_name == "with-phase"]
    assert len(calls) == 2
    tokens = semantic_tokens_for_document(index, source_path=KISS.resolve())
    assert len(tokens) > 100
    inside = [token for token in tokens for call in calls
              if call.start.offset <= token.span.start.offset < call.end.offset]
    assert [(token.span.start.line, token.token_type, token.modifiers) for token in inside] == [
        (161, "macro", frozenset()), (190, "macro", frozenset())]


def _in_process_server(tmp_path: Path) -> tuple[WorkflowLispLanguageServer, Path]:
    """A server over a copy of the coverage fixture, its entry compiled and current."""

    root = tmp_path / "workspace"
    shutil.copytree(COVERAGE_ROOT, root)
    entry = root / "lsp_gd" / "entry.orc"
    driver = lsp_compile_driver.initialize_compile_driver(
        lsp_state.initialize_lsp_state(
            root_uri=root.as_uri(),
            initialization_options={"source_roots": (str(root),), "provider_externs_path": "providers.json"},
        )
    )
    driver.apply_transition(
        lsp_state.open_entry(
            driver.state,
            document_uri=entry.as_uri(),
            editor_text=entry.read_text(encoding="utf-8"),
            disk_snapshot=lsp_compile_driver.probe_disk_source(entry),
        )
    )
    driver.drain()
    server = WorkflowLispLanguageServer()
    server.driver = driver
    return server, entry


def test_a_token_request_and_a_hover_share_one_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server, entry = _in_process_server(tmp_path)
    builds = SimpleNamespace(count=0)
    build = server_module.build_navigation_index

    def counting_build(*args: object, **kwargs: object) -> object:
        builds.count += 1
        return build(*args, **kwargs)

    monkeypatch.setattr(server_module, "build_navigation_index", counting_build)
    document = types.TextDocumentIdentifier(uri=entry.as_uri())
    assert server.semantic_tokens(types.SemanticTokensParams(text_document=document)).data
    position = types.Position(line=14, character=46)
    assert server.hover(types.HoverParams(text_document=document, position=position)) is not None
    assert builds.count == 1


def test_each_request_builds_the_line_table_of_a_text_at_most_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Translating a span used to split the whole text into lines again for every token or link tried."""

    server, entry = _in_process_server(tmp_path)
    builds = SimpleNamespace(count=0)
    line_bounds = lsp_coordinates._line_bounds

    def counting(text: str) -> object:
        builds.count += 1
        return line_bounds(text)

    monkeypatch.setattr(lsp_coordinates, "_line_bounds", counting)
    document = types.TextDocumentIdentifier(uri=entry.as_uri())
    position = types.Position(line=14, character=46)
    requests = {
        "tokens": lambda: server.semantic_tokens(types.SemanticTokensParams(text_document=document)),
        "hover": lambda: server.hover(types.HoverParams(text_document=document, position=position)),
        "definition": lambda: server.definition(types.DefinitionParams(text_document=document, position=position)),
    }
    counts = {}
    for name, request in requests.items():
        builds.count = 0
        assert request() is not None
        counts[name] = builds.count
    # the parser view and the disk text of the entry, and of the file a definition or hover names
    assert all(count <= 4 for count in counts.values()), counts


def test_a_cursor_request_translates_no_candidate_span(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hover, definition and references find the cursor by offset; translating every link's span to an LSP
    range per request made each of them cost tens of milliseconds on a long file."""

    server, entry = _in_process_server(tmp_path)
    document = types.TextDocumentIdentifier(uri=entry.as_uri())
    server.semantic_tokens(types.SemanticTokensParams(text_document=document))  # the index, built once
    calls = SimpleNamespace(count=0)
    translate = navigation_module.source_span_to_lsp_range

    def counting(*args: object) -> object:
        calls.count += 1
        return translate(*args)

    monkeypatch.setattr(navigation_module, "source_span_to_lsp_range", counting)
    position = types.Position(line=14, character=46)
    assert server.hover(types.HoverParams(text_document=document, position=position)) is not None
    assert server.definition(types.DefinitionParams(text_document=document, position=position)) is not None
    assert calls.count == 0


def test_a_let_proc_local_call_has_the_effects_of_the_local(index: object) -> None:
    """`(g message)` names `%let-proc-call.g`; the local it calls is joined by the call's exact span."""

    assert (39, "g", "function", "effect") in _name_rows(index, (ROOT / ENTRY).resolve())


SOLO = """(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule solo)
  (export run)
  (defrecord Note (text String))
  (defprompt ask (:fills (q :text)) -> Note
    "Ask {q}")
  (defproc relay :forall (T) ((who Provider) (prompt Prompt[T])) -> T
    (provider-result who :prompt prompt))
  (defproc relay-on :forall (T) ((who Provider) (asked Prompt[T])) -> T
    (relay who asked))
  (defworkflow run ((q String)) -> Note
    (provider-result providers.review :prompt (ask :q q))))
"""


def test_a_generic_callee_never_specialized_in_the_program_is_plain(tmp_path: Path) -> None:
    source = tmp_path / "solo.orc"
    source.write_text(SOLO, encoding="utf-8")
    index = _index_of(_compile(source, (tmp_path,), {"providers.review": "claude"}))
    assert (12, "relay", "function", "") in _name_rows(index, source.resolve())
