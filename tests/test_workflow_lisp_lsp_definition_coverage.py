"""Go-to-definition coverage through a real stdio server (plan 2026-11-29, go-to-definition coverage).

Positions and targets are 0-based LSP (line, UTF-16 character); a target is the start of the
returned range, `None` a `null` answer.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from tests.test_workflow_lisp_lsp_semantic_tokens import ROOT as PROMPT_ROOT, _Session
from tests.test_workflow_lisp_lsp_stdio import _initialize_request, _LspProcess


COVERAGE_ROOT = PROMPT_ROOT.parent / "lsp_definition_coverage"
GD_ENTRY = "lsp_gd/entry.orc"
GD_TYPES = "lsp_gd/types.orc"
GD_TWINS = "lsp_gd/twins.orc"
GD_FIELDS = "lsp_gd/fields.orc"
GD_GENERIC = "lsp_gd/generic.orc"
PROMPT_ENTRY = "lsp_prompt_tokens/entry.orc"
PROMPT_LIB = "lsp_prompt_tokens/lib.orc"

# (document, cursor line, cursor character) -> (target document, line, character) or None
COVERAGE_CASES = {
    # type names: signatures, results, type arguments, fields, constructors, across modules
    "list-type-argument": ((GD_ENTRY, 7, 25), (GD_TYPES, 6, 2)),
    "alias-qualified-enum-field": ((GD_ENTRY, 7, 43), (GD_TYPES, 7, 2)),
    "prompt-result-type": ((GD_ENTRY, 8, 44), (GD_ENTRY, 7, 2)),
    "parameter-type": ((GD_ENTRY, 11, 29), (GD_ENTRY, 7, 2)),
    "imported-union-parameter-type": ((GD_ENTRY, 17, 34), (GD_TYPES, 8, 2)),
    "procedure-result-type": ((GD_ENTRY, 22, 33), (GD_TYPES, 8, 2)),
    "imported-record-parameter-type": ((GD_ENTRY, 22, 23), (GD_TYPES, 6, 2)),
    "variant-constructor-type": ((GD_ENTRY, 23, 13), (GD_TYPES, 8, 2)),
    "record-constructor-type": ((GD_ENTRY, 23, 40), (GD_TYPES, 6, 2)),
    "workflow-result-type": ((GD_ENTRY, 25, 38), (GD_ENTRY, 7, 2)),
    "field-type-in-other-module": ((GD_TYPES, 9, 16), (GD_TYPES, 6, 2)),
    "builtin-type": ((GD_ENTRY, 11, 39), None),
    # local names, shadowing included
    "parameter-under-field-access": ((GD_ENTRY, 12, 18), (GD_ENTRY, 11, 24)),
    "let-binding": ((GD_ENTRY, 13, 31), (GD_ENTRY, 12, 12)),
    "shadowed-name-in-its-own-binding": ((GD_ENTRY, 14, 37), (GD_ENTRY, 12, 12)),
    "map-binder": ((GD_ENTRY, 14, 55), (GD_ENTRY, 14, 32)),
    "shadowing-binding": ((GD_ENTRY, 15, 28), (GD_ENTRY, 14, 14)),
    "match-subject-parameter": ((GD_ENTRY, 18, 11), (GD_ENTRY, 17, 26)),
    "match-binder": ((GD_ENTRY, 19, 29), (GD_ENTRY, 19, 13)),
    "second-match-binder": ((GD_ENTRY, 20, 23), (GD_ENTRY, 20, 15)),
    "parameter-shadowing-nothing": ((GD_ENTRY, 23, 51), (GD_ENTRY, 22, 18)),
    "workflow-parameter-in-prompt-fill": ((GD_ENTRY, 26, 59), (GD_ENTRY, 25, 21)),
    "parameter-in-other-module": ((GD_TYPES, 13, 4), (GD_TYPES, 12, 22)),
    "loop-binder": ((GD_ENTRY, 30, 13), (GD_ENTRY, 29, 18)),
    "parameter-inside-a-loop": ((GD_ENTRY, 30, 18), (GD_ENTRY, 28, 22)),
    "binding-name-itself": ((GD_ENTRY, 29, 18), None),
    # `:on-exhausted` is in the loop binder's scope (specification §13), not the parameter of the same name
    "loop-binder-in-on-exhausted": ((GD_ENTRY, 33, 45), (GD_ENTRY, 33, 18)),
    "loop-binder-in-body-over-parameter": ((GD_ENTRY, 34, 13), (GD_ENTRY, 33, 18)),
    "fn-loop-state-in-on-exhausted": ((GD_ENTRY, 37, 67), (GD_ENTRY, 38, 11)),
    "fn-loop-state-in-body": ((GD_ENTRY, 38, 25), (GD_ENTRY, 38, 11)),
    "fn-loop-state-in-like": ((GD_ENTRY, 38, 79), (GD_ENTRY, 38, 11)),
    "let-proc-parameter": ((GD_ENTRY, 41, 40), (GD_ENTRY, 41, 22)),
    "let-proc-capture-not-covered": ((GD_ENTRY, 41, 42), None),  # a capture is a hidden parameter, no binder span
    # imports
    "import-module-path": ((GD_ENTRY, 4, 10), (GD_TYPES, 0, 0)),
    "import-only-type": ((GD_ENTRY, 4, 40), (GD_TYPES, 6, 2)),
    "import-only-procedure": ((GD_ENTRY, 4, 53), (GD_TYPES, 12, 2)),
    # export names
    "export-workflow": ((GD_ENTRY, 5, 10), (GD_ENTRY, 25, 2)),
    "export-type": ((GD_TYPES, 4, 10), (GD_TYPES, 6, 2)),
    "export-procedure": ((GD_TYPES, 4, 28), (GD_TYPES, 12, 2)),
    "export-head": ((GD_ENTRY, 5, 3), None),
    # a definition's own name answers nothing
    "record-own-name": ((GD_ENTRY, 7, 13), None),
    "module-own-name": ((GD_ENTRY, 3, 13), None),
    # fields: a segment after a dot, a `record` keyword; the root of a dotted name keeps its binder
    "field-after-a-dot": ((GD_ENTRY, 12, 23), (GD_ENTRY, 7, 18)),
    "field-after-a-dot-in-other-module": ((GD_TYPES, 13, 9), (GD_TYPES, 6, 18)),
    "record-keyword": ((GD_ENTRY, 45, 17), (GD_TYPES, 6, 18)),
    # a `record` written as a field value of another constructor has no typechecker row: its type is resolved
    # from the name written
    "record-keyword-in-a-field-value": ((GD_ENTRY, 23, 45), (GD_TYPES, 6, 18)),
    "field-after-a-dot-in-a-field-value": ((GD_ENTRY, 23, 56), (GD_TYPES, 6, 18)),
    "field-declaration": ((GD_ENTRY, 7, 19), None),
    # a part after a dot of a `match` binder goes to its variant's field, of a `loop/recur` `:state` to the
    # `loop-state` seed's field; the root keeps its binder
    "field-of-a-match-binder": ((GD_ENTRY, 19, 34), (GD_TYPES, 9, 10)),
    "root-of-a-match-binder-field": ((GD_ENTRY, 19, 29), (GD_ENTRY, 19, 13)),
    "field-of-a-loop-state": ((GD_ENTRY, 38, 31), (GD_ENTRY, 37, 42)),
    # argument keywords: `bind-proc` and a workflow `call`; a built-in form's keyword answers nothing
    "bind-proc-keyword": ((GD_ENTRY, 51, 44), (GD_ENTRY, 47, 19)),
    "workflow-call-keyword": ((GD_ENTRY, 55, 14), (GD_ENTRY, 25, 21)),
    "builtin-form-keyword": ((GD_ENTRY, 29, 27), None),
    # variant and enum members: in a `match` pattern, in a `variant` form, after the dot of `Enum.MEMBER`
    "match-pattern-variant": ((GD_ENTRY, 19, 8), (GD_TYPES, 9, 4)),
    "second-match-pattern-variant": ((GD_ENTRY, 20, 8), (GD_TYPES, 10, 4)),
    "variant-form-member": ((GD_ENTRY, 23, 21), (GD_TYPES, 9, 4)),
    "enum-member": ((GD_ENTRY, 60, 17), (GD_ENTRY, 57, 21)),
    "enum-name-before-a-member": ((GD_ENTRY, 60, 12), None),
    "variant-field-keyword": ((GD_ENTRY, 23, 26), (GD_TYPES, 9, 10)),
    "member-declaration": ((GD_ENTRY, 57, 21), None),
    # names written alike in two definitions keep their own targets (lsp_gd/twins.orc)
    "field-of-the-local-record": ((GD_TWINS, 14, 24), (GD_TWINS, 8, 18)),
    "field-of-the-imported-record": ((GD_TWINS, 14, 34), (GD_TYPES, 6, 18)),
    "record-keyword-of-the-local-record": ((GD_TWINS, 17, 17), (GD_TWINS, 8, 18)),
    "record-keyword-of-the-imported-record": ((GD_TWINS, 20, 17), (GD_TYPES, 6, 18)),
    "variant-of-the-local-union": ((GD_TWINS, 24, 8), (GD_TWINS, 9, 19)),
    "variant-of-the-imported-union": ((GD_TWINS, 29, 8), (GD_TYPES, 9, 4)),
    "enum-value-named-like-a-variant": ((GD_TWINS, 33, 19), (GD_TWINS, 10, 17)),
    "member-of-an-imported-enum": ((GD_TWINS, 36, 17), (GD_TYPES, 7, 16)),
    # variant fields and `loop-state` fields (lsp_gd/fields.orc); two loops' fields `round` keep their own seeds
    "field-of-a-first-variant-binder": ((GD_FIELDS, 11, 21), (GD_FIELDS, 7, 25)),
    "field-of-a-second-variant-binder": ((GD_FIELDS, 12, 45), (GD_FIELDS, 7, 50)),
    "root-of-a-variant-binder-field": ((GD_FIELDS, 12, 41), (GD_FIELDS, 12, 16)),
    "variant-form-field-keyword": ((GD_FIELDS, 15, 29), (GD_FIELDS, 7, 50)),
    "variant-field-declaration": ((GD_FIELDS, 7, 51), None),
    "loop-state-field-in-on-exhausted": ((GD_FIELDS, 18, 100), (GD_FIELDS, 18, 56)),
    "loop-state-field-after-a-dot": ((GD_FIELDS, 19, 31), (GD_FIELDS, 18, 42)),
    "loop-state-update-keyword": ((GD_FIELDS, 19, 97), (GD_FIELDS, 18, 42)),
    "loop-state-like-keyword": ((GD_FIELDS, 19, 85), None),
    "loop-state-field-declaration": ((GD_FIELDS, 18, 43), None),
    "second-loop-field-after-a-dot": ((GD_FIELDS, 23, 23), (GD_FIELDS, 22, 42)),
    "second-loop-update-keyword": ((GD_FIELDS, 23, 81), (GD_FIELDS, 22, 42)),
    "second-loop-field-in-on-exhausted": ((GD_FIELDS, 22, 96), (GD_FIELDS, 22, 56)),
    # nested loops both bound `s`: inside the inner loop `s` is the inner state, after it the outer one again
    "inner-loop-field-in-on-exhausted": ((GD_FIELDS, 29, 104), (GD_FIELDS, 29, 75)),
    "inner-loop-field-shadows-the-outer": ((GD_FIELDS, 30, 41), (GD_FIELDS, 29, 60)),
    "inner-loop-update-keyword": ((GD_FIELDS, 30, 97), (GD_FIELDS, 29, 60)),
    "outer-loop-field-after-the-inner-loop": ((GD_FIELDS, 31, 19), (GD_FIELDS, 27, 42)),
    "outer-loop-update-keyword": ((GD_FIELDS, 31, 77), (GD_FIELDS, 27, 42)),
    # a generic union's variant field, then the field of the record it holds (`Box[Pair]`)
    "field-of-a-generic-variant": ((GD_FIELDS, 39, 24), (GD_FIELDS, 35, 34)),
    "field-of-the-record-in-a-generic-variant": ((GD_FIELDS, 39, 30), (GD_FIELDS, 34, 18)),
    # a type written in a `loop-state` seed field goes to its definition; a built-in one answers nothing
    "authored-type-of-a-loop-state-field": ((GD_FIELDS, 44, 49), (GD_FIELDS, 34, 2)),
    "builtin-type-of-a-loop-state-field": ((GD_FIELDS, 44, 93), None),
    "loop-state-field-of-an-authored-type-after-a-dot": ((GD_FIELDS, 44, 118), (GD_FIELDS, 44, 42)),
    # a `record` or `variant` written as `:on-exhausted`: its type resolved from the name written
    "on-exhausted-variant-name": ((GD_FIELDS, 49, 85), (GD_FIELDS, 7, 41)),
    "on-exhausted-variant-keyword": ((GD_FIELDS, 49, 93), (GD_FIELDS, 7, 50)),
    "on-exhausted-record-keyword": ((GD_FIELDS, 53, 81), (GD_FIELDS, 34, 18)),
    # a variant known only from a `:where` constraint has no `defunion`: its field answers nothing
    "field-of-a-constraint-variant": ((GD_GENERIC, 16, 22), None),
    "root-of-a-constraint-variant-field": ((GD_GENERIC, 16, 20), (GD_GENERIC, 16, 17)),
    # unchanged: a direct call head
    "procedure-call-head": ((GD_ENTRY, 14, 46), (GD_TYPES, 12, 2)),
}

PROMPT_CASES = {
    "request-input-question": ((PROMPT_ENTRY, 19, 20), (PROMPT_ENTRY, 13, 2)),
    "prompt-passed-to-wrapper-from-other-module": ((PROMPT_ENTRY, 28, 47), (PROMPT_LIB, 8, 2)),
    "prompt-passed-to-role": ((PROMPT_ENTRY, 29, 28), (PROMPT_ENTRY, 9, 2)),
    "same-role-and-prompt-again": ((PROMPT_ENTRY, 30, 29), (PROMPT_ENTRY, 9, 2)),
    "wrapper-called-with-one-prompt": ((PROMPT_ENTRY, 31, 45), (PROMPT_LIB, 8, 2)),
    "wrapper-called-with-one-prompt-again": ((PROMPT_ENTRY, 32, 46), (PROMPT_LIB, 8, 2)),
    "prompt-without-fills": ((PROMPT_ENTRY, 41, 43), (PROMPT_ENTRY, 46, 2)),
    "prompt-without-fills-again": ((PROMPT_ENTRY, 42, 43), (PROMPT_ENTRY, 46, 2)),
    "in-place-unchanged": ((PROMPT_ENTRY, 23, 64), (PROMPT_ENTRY, 9, 2)),
    "alias-qualified-unchanged": ((PROMPT_ENTRY, 24, 63), (PROMPT_LIB, 8, 2)),
    "extern-prompt": ((PROMPT_ENTRY, 34, 63), ("prompts.json", 1, 2)),  # its key in the prompt manifest
    "prompt-parameter-use": ((PROMPT_LIB, 12, 33), (PROMPT_LIB, 11, 46)),
    "prompt-parameter-passed-on": ((PROMPT_LIB, 15, 15), (PROMPT_LIB, 14, 49)),
    "import-only-prompt": ((PROMPT_ENTRY, 4, 52), (PROMPT_LIB, 8, 2)),
    "export-prompt": ((PROMPT_LIB, 4, 15), (PROMPT_LIB, 8, 2)),
    "defprompt-own-name": ((PROMPT_ENTRY, 9, 13), None),
    # fill keywords, wherever the application is written
    "fill-in-provider-result": ((PROMPT_ENTRY, 23, 74), (PROMPT_ENTRY, 9, 31)),
    "fill-alias-qualified": ((PROMPT_ENTRY, 24, 74), (PROMPT_LIB, 8, 28)),
    "fill-at-a-role-call": ((PROMPT_ENTRY, 29, 38), (PROMPT_ENTRY, 9, 31)),
    "fill-at-a-wrapper-call": ((PROMPT_ENTRY, 31, 52), (PROMPT_LIB, 8, 28)),
    "fill-of-a-request-input-question": ((PROMPT_ENTRY, 19, 28), (PROMPT_ENTRY, 13, 29)),
    "fill-in-a-let-proc-local": ((PROMPT_ENTRY, 37, 84), (PROMPT_ENTRY, 9, 31)),
    "fill-passed-to-a-macro": ((PROMPT_ENTRY, 40, 77), None),
    "provider-result-keyword": ((PROMPT_ENTRY, 23, 55), None),
    # a macro call head goes to its `defmacro`; the names in its arguments still answer nothing
    "macro-head": ((PROMPT_ENTRY, 39, 64), (PROMPT_ENTRY, 15, 2)),
    "macro-head-around-a-prompt": ((PROMPT_ENTRY, 40, 63), (PROMPT_ENTRY, 16, 2)),
    "returns-type-from-other-module": ((PROMPT_ENTRY, 35, 50), (PROMPT_LIB, 6, 2)),
    "inputs-name": ((PROMPT_ENTRY, 35, 32), (PROMPT_ENTRY, 21, 26)),
    # the index holds a let-proc local, a macro-made application and one passed to a macro, and every
    # other case in this server still answers; a name inside a macro argument is excluded
    "beside-a-let-proc-local": ((PROMPT_ENTRY, 38, 23), (PROMPT_ENTRY, 21, 26)),
    "name-passed-to-a-macro-excluded": ((PROMPT_ENTRY, 39, 71), None),
    "beside-an-application-passed-to-a-macro": ((PROMPT_ENTRY, 43, 27), (PROMPT_ENTRY, 21, 26)),
}


class _Workspace:
    def __init__(self, root: Path, tmp_path: Path, options: dict[str, object]) -> None:
        self.root = tmp_path / "workspace"
        shutil.copytree(root, self.root)
        self.process = _LspProcess(self.root)
        self.process.send(
            _initialize_request(
                1,
                root_uri=self.root.as_uri(),
                initialization_options={"source_roots": [str(self.root)], **options},
                capabilities={"workspace": {"semanticTokens": {"refreshSupport": True}}},
            )
        )
        initialized, _ = self.process.read_until(lambda item: item.get("id") == 1)
        self.capabilities = initialized["result"]["capabilities"]
        self.process.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        self.session = _Session(self.process)
        self.opened: set[str] = set()

    def definition(self, document: str, line: int, character: int) -> tuple[str, int, int] | None:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        answer = self.session.request(
            "textDocument/definition",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )
        location = answer["result"]
        if location is None:
            return None
        target = Path(location["uri"].removeprefix("file://")).relative_to(self.root).as_posix()
        start = location["range"]["start"]
        return target, start["line"], start["character"]

    def close(self) -> None:
        self.process.shutdown()
        self.process.close()


@pytest.fixture(scope="module")
def coverage_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _Workspace(
        COVERAGE_ROOT, tmp_path_factory.mktemp("gd"), {"provider_externs_path": "providers.json"}
    )
    yield workspace
    workspace.close()


@pytest.fixture(scope="module")
def prompt_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _Workspace(
        PROMPT_ROOT,
        tmp_path_factory.mktemp("gd"),
        {"provider_externs_path": "providers.json", "prompt_externs_path": "prompts.json"},
    )
    yield workspace
    workspace.close()


@pytest.mark.parametrize("case", COVERAGE_CASES)
def test_definition_of_types_locals_and_imports(coverage_server: _Workspace, case: str) -> None:
    cursor, expected = COVERAGE_CASES[case]
    assert coverage_server.definition(*cursor) == expected


@pytest.mark.parametrize("case", PROMPT_CASES)
def test_definition_of_prompt_references(prompt_server: _Workspace, case: str) -> None:
    cursor, expected = PROMPT_CASES[case]
    assert prompt_server.definition(*cursor) == expected


def test_a_macro_head_answers_the_location_of_its_defmacro(prompt_server: _Workspace) -> None:
    path = prompt_server.root / PROMPT_ENTRY
    location = prompt_server.session.request("textDocument/definition", {
        "textDocument": {"uri": path.as_uri()}, "position": {"line": 39, "character": 65}})["result"]
    assert location == {"uri": path.as_uri(), "range": {
        "start": {"line": 15, "character": 2}, "end": {"line": 15, "character": 46}}}
