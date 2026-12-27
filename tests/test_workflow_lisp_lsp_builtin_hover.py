"""Prompts in the outline and hover for the built-in language, through a real stdio server.

Plan 2026-11-30, "Second round": D1 and H4. Positions are 0-based LSP (line, UTF-16 character).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.workflow.run_ref.contracts import RUN_REF_CONFINED_LIMITS, RUN_REF_CONFINED_NETWORKS
from orchestrator.lsp.navigation import (
    NavigationIndex,
    build_navigation_index,
    hover_at_lsp_position,
    project_form_completion_rows,
)
from orchestrator.workflow_lisp.agent_forms import _AGENT_KEYWORDS
from orchestrator.workflow_lisp.definitions import WorkflowLispModule
from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
from orchestrator.workflow_lisp.expressions import _PROVIDER_RESULT_KEYWORDS
from orchestrator.workflow_lisp.form_registry import BUILTIN_TYPE_TEXT, FORM_TEXT, registered_form_heads
from orchestrator.workflow_lisp.prompts import PromptSlotKind
from orchestrator.workflow_lisp.spans import SourcePosition, SourceSpan
from orchestrator.workflow_lisp.type_env import (
    PRELUDE_PRIMITIVE_TYPE_NAMES,
    FrontendTypeEnvironment,
    PrimitiveTypeRef,
)
from orchestrator.workflow_lisp.type_expressions import AppliedTypeExpr, NamedTypeExpr, parse_type_expression
from tests.test_workflow_lisp_lsp_definition_coverage import _Workspace
from tests.test_workflow_lisp_lsp_hover import _answer, _form, _type


ROOT = Path(__file__).parent / "fixtures" / "workflow_lisp" / "modules" / "valid" / "lsp_builtin_hover"
ENTRY = "lsp_builtin_hover/entry.orc"
NAMES = "lsp_builtin_hover/names.orc"
KINDS = "lsp_builtin_hover/kinds.orc"
JOINS = "lsp_builtin_hover/joins.orc"
ERASED = "lsp_builtin_hover/erased.orc"


class _BuiltinWorkspace(_Workspace):
    def _open(self, document: str) -> Path:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        return path

    def hover(self, document: str, line: int, character: int) -> dict[str, object] | None:
        path = self._open(document)
        return self.session.request(
            "textDocument/hover",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )["result"]

    def symbols(self, document: str) -> list[dict[str, object]]:
        path = self._open(document)
        return self.session.request("textDocument/documentSymbol", {"textDocument": {"uri": path.as_uri()}})["result"]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _BuiltinWorkspace(ROOT, tmp_path_factory.mktemp("builtin"), {
        "provider_externs_path": "providers.json", "command_boundaries_path": "commands.json"})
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


# H4: hover for built-in forms, their keywords and built-in types; the text comes from the form registry.


def _keyword(keyword: str, form: str, nested: bool = False) -> str:
    line = (FORM_TEXT[form].nested_keywords if nested else FORM_TEXT[form].keywords)[keyword]
    return f"**keyword** `{keyword}` · `{form}`\n\n{line}"


def _typed_form(type_line: str, name: str) -> str:
    """A head that already had its form's type keeps that line; the form's text follows it."""

    return f"```text\n{type_line}\n```\n\n{_form(name)}"


def _position_hover(index: NavigationIndex, path: Path, source: str, offset: int) -> tuple[str, str] | None:
    line = source.count("\n", 0, offset)
    character = offset - source.rfind("\n", 0, offset) - 1
    answer = hover_at_lsp_position(index, source_path=path, line=line, character=character,
                                   accepted_text_by_path={path.resolve(): source}, roots=())
    return None if answer is None else (answer[0], source[answer[1].start.offset:answer[1].end.offset])


HOVER_CASES = {
    "head-without-a-type": ((8, 3), ((8, 3, 8, 12), _form("defprompt"))),
    "head-of-a-definition": ((19, 3), ((19, 3, 19, 14), _form("defworkflow"))),
    "head-with-its-type-line": ((20, 5), ((20, 5, 20, 9), _typed_form("(let* …): Note", "let*"))),
    "operator-head-with-its-type-line": ((17, 5), ((17, 5, 17, 16), _typed_form("(list/length …): Int", "list/length"))),
    "keyword-of-a-built-in-form": ((20, 52), ((20, 52, 20, 58), _keyword(":model", "provider-result"))),
    "keyword-in-a-keyword-headed-list": ((8, 24), ((8, 24, 8, 30), _keyword(":fills", "defprompt"))),
    "slot-kind-inside-fills": ((8, 38), ((8, 38, 8, 43), _keyword(":text", "defprompt", nested=True))),
    "built-in-type": ((19, 27), ((19, 27, 19, 33), _type("String"))),
    "built-in-type-constructor": ((16, 29), ((16, 29, 16, 41), _type("List", "String"))),
    "defmacro-head": ((14, 3), ((14, 3, 14, 11), _form("defmacro"))),
    # nothing inside a macro call's arguments or a `defmacro`
    "head-in-a-macro-call": ((21, 26), None),
    "keyword-in-a-macro-call": ((21, 59), None),
    "head-in-a-defmacro": ((14, 25), None),
    "definition-head-in-a-defmacro": ((11, 32), None),
}


@pytest.mark.parametrize("case", HOVER_CASES)
def test_hover_on_the_built_in_language(server: _BuiltinWorkspace, case: str) -> None:
    cursor, expected = HOVER_CASES[case]
    assert _answer(server.hover(ENTRY, *cursor)) == expected


def test_a_prompt_fill_spelled_like_a_form_keyword_keeps_its_slot(server: _BuiltinWorkspace) -> None:
    # `:model` fills the prompt's slot `model` inside `provider-result`, which has a `:model` of its own
    (token, value) = _answer(server.hover(ENTRY, 20, 82))
    assert (token, value.split("\n\n")[:2]) == ((20, 82, 20, 88), ["```text\nmodel :text\n```", (
        "**slot** `model` · `lsp_builtin_hover/entry.orc:9`")])


def test_hover_in_an_unsaved_buffer_still_gives_the_reason(tmp_path: Path) -> None:
    workspace = _BuiltinWorkspace(ROOT, tmp_path, {"provider_externs_path": "providers.json"})
    try:
        entry = workspace._open(ENTRY)
        workspace.session.notify("textDocument/didChange", {
            "textDocument": {"uri": entry.as_uri(), "version": 2},
            "contentChanges": [{"text": entry.read_text(encoding="utf-8") + "\n"}],
        })
        assert workspace.hover(ENTRY, 8, 3) == {
            "contents": {"kind": "markdown", "value": "No hover: unsaved changes. Save to compile and refresh it."}
        }
    finally:
        workspace.close()


# Review fixes: a name the author chose is no form and holds no form's keywords.


def _loop_state_field(name: str, type_name: str) -> str:
    return (f"```text\n{name}: {type_name}\n```\n\n**field** `loop-state.{name}` · `lsp_builtin_hover/names.orc:26`"
            "\n\n```lisp\n(let* ((s (loop-state (list Int 1) (agent String topic)))\n```")


NAME_CASES = {
    # a keyword in the value of `run-ref :inputs` or `:setup … :env` names the child's input or a variable
    "child-input-named-like-a-run-ref-keyword": ((21, 62), None),
    "second-child-input": ((21, 74), None),
    "environment-variable-named-like-a-keyword": ((22, 100), None),
    "run-ref-keyword-of-the-program": ((21, 26), ((21, 26, 21, 31), _keyword(":path", "run-ref"))),
    "run-ref-keyword-inside-setup": ((22, 94), ((22, 94, 22, 98), _keyword(":env", "run-ref"))),
    # a list whose first atom is a name the author chose is no form: a `loop-state` field answers as that field
    "loop-state-field-named-list": ((25, 27), ((25, 27, 25, 31), _loop_state_field("list", "Int"))),
    "loop-state-field-named-agent": ((25, 40), ((25, 40, 25, 45), _loop_state_field("agent", "String"))),
    "command-input-named-max": ((26, 51), None),
    # and the keyword inside it belongs to the form around it
    "default-of-a-parameter-named-agent": ((19, 51), ((19, 51, 19, 59), _keyword(":default", "defworkflow", nested=True))),
    "kind-of-a-slot-named-run-ref": ((11, 54), ((11, 54, 11, 59), _keyword(":text", "defprompt", nested=True))),
}


@pytest.mark.parametrize("case", NAME_CASES)
def test_names_the_author_chose_are_not_forms(server: _BuiltinWorkspace, case: str) -> None:
    cursor, expected = NAME_CASES[case]
    assert _answer(server.hover(NAMES, *cursor)) == expected


@pytest.mark.parametrize(("cursor", "form"), (((25, 15), "loop-state"), ((20, 15), "run-ref"), ((26, 15), "command-result")))
def test_a_form_around_the_authors_names_keeps_its_text(server: _BuiltinWorkspace, cursor: tuple, form: str) -> None:
    token, value = _answer(server.hover(NAMES, *cursor))
    assert (token[:2], value.endswith(_form(form))) == (cursor, True)


@pytest.mark.parametrize(("cursor", "form"), (((8, 5), "cond"), ((11, 63), "fn"), ((12, 15), "let-proc")))
def test_forms_that_leave_no_node_at_their_span_still_answer(server: _BuiltinWorkspace, cursor: tuple, form: str) -> None:
    token, value = _answer(server.hover(JOINS, *cursor))
    assert (token[:2], value.endswith(_form(form))) == (cursor, True)


@pytest.mark.parametrize("cursor", ((11, 23), (11, 54)))
def test_a_proc_ref_argument_erased_by_specialization_still_answers(server: _BuiltinWorkspace, cursor: tuple) -> None:
    token, value = _answer(server.hover(ERASED, *cursor))
    assert (token[:2], value.endswith(_form("proc-ref"))) == (cursor, True)


def test_a_form_in_a_helper_body_answers_nothing_since_the_body_is_inlined_at_each_call(server: _BuiltinWorkspace) -> None:
    assert server.hover(JOINS, 9, 33) is None


def test_an_alias_qualified_library_form_shows_the_forms_text(server: _BuiltinWorkspace) -> None:
    token, value = _answer(server.hover(NAMES, 29, 5))
    assert (token, value.endswith(_form("review-revise-loop"))) == ((29, 5, 29, 26), True)


def test_a_module_without_typed_bodies_still_answers_on_its_heads(server: _BuiltinWorkspace) -> None:
    assert _answer(server.hover(KINDS, 6, 3)) == ((6, 3, 6, 12), _form("defrecord"))


def test_type_lines_of_one_token_ignore_a_built_in_row_at_another() -> None:
    # Two rows under the cursor at different spans: the type-only token keeps its lines alone.
    path = str(ROOT / "unit.orc")
    text = "(f :model)"
    wide = SourceSpan(SourcePosition(path, 1, 1, 0), SourcePosition(path, 1, 11, 10))
    keyword = SourceSpan(SourcePosition(path, 1, 4, 3), SourcePosition(path, 1, 10, 9))
    index = NavigationIndex(definition_links=(), symbols_by_path=(), completions_by_path=(),
                            expression_types=((wide, ("x: Int",)),), builtin_hovers=((keyword, "**keyword**"),))
    found = hover_at_lsp_position(index, source_path=path, line=0, character=4,
                                  accepted_text_by_path={Path(path).resolve(strict=False): text}, roots=())
    assert found == ("```text\nx: Int\n```", wide)


# The registry text itself.


def test_every_public_registered_head_has_text_and_no_other_head_does() -> None:
    public = {head for head in registered_form_heads() if not head.startswith("__")}
    assert set(FORM_TEXT) == public


def test_every_entry_has_one_syntax_line_and_a_summary_and_its_keywords_are_keywords() -> None:
    for name, text in FORM_TEXT.items():
        assert text.syntax.startswith(f"({name}") and "\n" not in text.syntax, name
        assert text.summary and "\n" not in text.summary, name
        for keyword, line in {**text.keywords, **text.nested_keywords}.items():
            assert keyword.startswith(":") and line and "\n" not in line, (name, keyword)


def test_with_observer_hover_covers_both_builtin_reviewer_profiles() -> None:
    summary = FORM_TEXT["with-observer"].summary.casefold()
    assert "codex" in summary
    assert "pi" in summary


def test_live_form_heads_and_nested_keywords_have_position_hover(tmp_path: Path) -> None:
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule entry) (export run)
      (defrecord Observed (value String) (reviews List[String]))
      (defprompt write-guide (:fills) -> String "Write.")
      (defprompt review-guide (:fills) -> String "Review.")
      (defworkflow run () -> Observed
        (let* ((monitor (agent provider))
               (observed (with-observer (monitor :every "5m" :max 4)
                 (review-guide) (writer (write-guide)))))
          (record Observed :value observed.value :reviews observed.reviews)))
      (defworkflow explicit () -> Observed
        (let* ((monitor (agent provider)))
          (parallel
            ((work (writer (write-guide)))
             (reviews (watch (ctx work) :every "5m" :max 4
               (monitor (review-guide) :context ctx))))
            (record Observed :value work :reviews reviews))))
      (defworkflow exposed () -> String
        (let* ((lead (agent provider)))
          (with-lead lead
            (parallel ((draft :workspace "draft" (expose (writer (write-guide))))) draft)))))'''
    entry = tmp_path / "entry.orc"
    entry.write_text(source, encoding="utf-8")
    compiled = compile_stage3_entrypoint(
        entry.resolve(),
        source_roots=(tmp_path.resolve(),),
        provider_externs={"provider": "test-provider", "writer": "writer-provider"},
        prompt_externs={},
        command_boundaries={},
        validate_shared=False,
        workspace_root=tmp_path.resolve(),
    )
    index = build_navigation_index(
        compiled,
        frozen_form_completions=project_form_completion_rows(tuple(registered_form_heads())),
    )

    observer_every = source.index(":every")
    observer_max = source.index(":max")
    watch_every = source.index(":every", observer_every + 1)
    watch_max = source.index(":max", observer_max + 1)
    cases = (
        (source.index(":workspace"), "**keyword** `:workspace` · `parallel`", ":workspace"),
        (observer_every, "**keyword** `:every` · `with-observer`", ":every"),
        (observer_max, "**keyword** `:max` · `with-observer`", ":max"),
        (source.index("(watch") + 1, "**form** `watch`", "watch"),
        (watch_every, "**keyword** `:every` · `watch`", ":every"),
        (watch_max, "**keyword** `:max` · `watch`", ":max"),
        (source.index(":context"), "**keyword** `:context` · `watch`", ":context"),
        (source.index("(expose") + 1, "**form** `expose`", "expose"),
    )
    for offset, expected, token in cases:
        result = _position_hover(index, entry, source, offset)
        assert result is not None, token
        actual, selected = result
        assert actual.startswith(expected)
        assert selected == token


def test_observer_source_named_watch_is_not_the_watch_form(tmp_path: Path) -> None:
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule entry) (export run)
      (defrecord Observed (value String) (reviews List[String]))
      (defprompt write-guide (:fills) -> String "Write.")
      (defprompt review-guide (:fills) -> String "Review.")
      (defworkflow run () -> Observed
        (let* ((monitor (agent provider)))
          (parallel
            ((watch (writer (write-guide)))
             (reviews (watch (ctx watch) :every "5m" :max 4
               (monitor (review-guide) :context ctx))))
            (record Observed :value watch :reviews reviews)))))'''
    entry = tmp_path / "entry.orc"
    entry.write_text(source, encoding="utf-8")
    compiled = compile_stage3_entrypoint(
        entry.resolve(),
        source_roots=(tmp_path.resolve(),),
        provider_externs={"provider": "test-provider", "writer": "writer-provider"},
        prompt_externs={},
        command_boundaries={},
        validate_shared=False,
        workspace_root=tmp_path.resolve(),
    )
    index = build_navigation_index(
        compiled,
        frozen_form_completions=project_form_completion_rows(tuple(registered_form_heads())),
    )

    source_binder_hover = _position_hover(index, entry, source, source.index("((watch") + 2)
    assert source_binder_hover is None


def test_local_callables_named_watch_and_expose_keep_callable_hover(tmp_path: Path) -> None:
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule entry) (export run)
      (defproc watch ((value Int)) -> Int value)
      (defproc expose ((value Int)) -> Int value)
      (defworkflow run () -> Int (expose (watch 7))))'''
    entry = tmp_path / "entry.orc"
    entry.write_text(source, encoding="utf-8")
    compiled = compile_stage3_entrypoint(
        entry.resolve(),
        source_roots=(tmp_path.resolve(),),
        validate_shared=False,
        workspace_root=tmp_path.resolve(),
    )
    index = build_navigation_index(
        compiled,
        frozen_form_completions=project_form_completion_rows(tuple(registered_form_heads())),
    )

    for name in ("expose", "watch"):
        result = _position_hover(index, entry, source, source.index(f"({name}") + 1)
        assert result is not None
        assert (result[1], result[0].startswith("**procedure**")) == (name, True)


def test_the_type_table_names_exactly_the_built_in_primitives_and_constructors() -> None:
    span = SourceSpan(SourcePosition("<t>", 1, 1, 0), SourcePosition("<t>", 1, 2, 1))
    environment = FrontendTypeEnvironment.from_module(WorkflowLispModule("0.1", "2.40", None, (), (), (), span))
    primitives = {name for name in (*PRELUDE_PRIMITIVE_TYPE_NAMES, "Value", "Agent")
                  if type(environment.resolve_type(name, span=span, form_path=())) is PrimitiveTypeRef}
    constructors = {"Optional": "Optional[String]", "List": "List[String]", "Map": "Map[String, Int]",
                    "Contextual": "Contextual[String]", "WorkflowRef": "WorkflowRef[(String) -> Int]",
                    "ProcRef": "ProcRef[() -> String]"}
    parsed = {name: type(parse_type_expression(text, span=span, form_path=())) for name, text in constructors.items()}
    assert primitives == PRELUDE_PRIMITIVE_TYPE_NAMES | {"Value", "Agent"}
    # The parser keeps its constructor heads in code, not data: a name outside the table parses as an application.
    assert not {kind for kind in parsed.values() if kind in (NamedTypeExpr, AppliedTypeExpr)}
    assert type(parse_type_expression("Box[String]", span=span, form_path=())) is AppliedTypeExpr
    assert set(BUILTIN_TYPE_TEXT) == primitives | set(constructors)


def test_keywords_equal_the_parsers_own_keyword_data_where_it_has_some() -> None:
    assert tuple(FORM_TEXT["agent"].keywords) == _AGENT_KEYWORDS
    # The registry also lists the values of `:delivery` and the keywords inside `:prompt-dependencies`.
    assert set(_PROVIDER_RESULT_KEYWORDS) <= set(FORM_TEXT["provider-result"].keywords), (
        "`provider-result` admits a keyword the registry has no text for: add it to "
        "FORM_TEXT['provider-result'] in form_registry.py, then a line for it in "
        "tests/test_workflow_python_language_coverage.py")
    slot_kinds = {f":{kind.value}" for kind in PromptSlotKind}
    assert slot_kinds <= set(FORM_TEXT["defprompt"].nested_keywords)
    assert {f":{limit}" for limit in RUN_REF_CONFINED_LIMITS} <= set(FORM_TEXT["run-ref"].keywords)
    assert {f":{network}" for network in RUN_REF_CONFINED_NETWORKS} <= set(FORM_TEXT["run-ref"].keywords)
