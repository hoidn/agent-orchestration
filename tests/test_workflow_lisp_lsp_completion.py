"""Completion through a real stdio server (plan 2026-11-30, "Third round: completion").

C1: names from the last good compile while the buffer is unsaved, compiling or failing (owner's ruling,
2026-11-30). C2: prompts, types and local names. C3: fields after `name.` and keywords of the open list,
read from the buffer's text before the cursor. Positions are 0-based LSP (line, UTF-16 character).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import shutil
import sys

from lsprotocol import types
import pytest

from orchestrator.lsp import compile_driver as lsp_compile_driver
from orchestrator.lsp import server as server_module
from orchestrator.lsp import state as lsp_state
from orchestrator.lsp.server import WorkflowLispLanguageServer
from orchestrator.workflow_lisp.form_registry import FORM_TEXT, registered_form_heads
from tests.test_workflow_lisp_lsp_definition_coverage import _Workspace
from tests.test_workflow_lisp_lsp_integration import (
    CONTROLLED_SERVER,
    _LspProcess,
    _initialize,
    _open,
    _request,
    _wait_for_path,
)


ROOT = Path(__file__).parent / "fixtures" / "workflow_lisp" / "modules" / "valid" / "lsp_completion"
ENTRY = "lsp_completion/entry.orc"
OTHER = "lsp_completion/other.orc"
DRAFT = "lsp_completion/draft.orc"

# LSP CompletionItemKind
TEXT, FUNCTION, FIELD, VARIABLE, CLASS, PROPERTY, ENUM, KEYWORD, ENUM_MEMBER, STRUCT = 1, 3, 5, 6, 7, 10, 13, 14, 20, 22


class _CompletionWorkspace(_Workspace):
    def open(self, document: str) -> Path:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        return path

    def complete(self, document: str, line: int, character: int) -> dict[str, object]:
        path = self.root / document
        return self.session.request(
            "textDocument/completion",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )["result"]

    def edit(self, document: str, text: str, version: int = 2) -> None:
        path = self.root / document
        self.session.notify("textDocument/didChange", {
            "textDocument": {"uri": path.as_uri(), "version": version}, "contentChanges": [{"text": text}]})

    def save_broken(self, document: str, text: str, version: int = 3) -> None:
        """Write `text` to disk and the buffer, save, and wait for its diagnostics."""

        path = self.root / document
        path.write_text(text, encoding="utf-8")
        self.edit(document, text, version)
        self.session.notify("textDocument/didSave", {"textDocument": {"uri": path.as_uri()}})
        self.session.read_until(lambda item: item.get("method") == "textDocument/publishDiagnostics"
                                and item["params"]["uri"] == path.as_uri() and item["params"]["diagnostics"])

    def close_document(self, document: str) -> None:
        self.session.notify("textDocument/didClose", {"textDocument": {"uri": (self.root / document).as_uri()}})
        self.opened.discard(document)

    def text(self, document: str) -> str:
        return (self.root / document).read_text(encoding="utf-8")


def _workspace(root: Path) -> _CompletionWorkspace:
    return _CompletionWorkspace(ROOT, root, {"provider_externs_path": "providers.json"})


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _workspace(tmp_path_factory.mktemp("completion"))
    workspace.open(ENTRY)
    yield workspace
    workspace.close()


@pytest.fixture
def fresh(tmp_path: Path):
    workspace = _workspace(tmp_path)
    yield workspace
    workspace.close()


def _rows(result: dict[str, object]) -> list[tuple[str, int, str]]:
    return [(item["label"], item["kind"], item["detail"]) for item in result["items"]]


def _labels(result: dict[str, object]) -> list[str]:
    return [item["label"] for item in result["items"]]


BROKEN_TAIL = "\n  (defproc broken () -> String missing-name)\n"


# C1: names from the last good compile.


def test_an_unsaved_edit_still_offers_the_last_compiles_names(fresh: _CompletionWorkspace) -> None:
    fresh.open(ENTRY)
    fresh.edit(ENTRY, fresh.text(ENTRY) + "; typing\n")
    result = fresh.complete(ENTRY, 0, 0)
    assert (result["isIncomplete"], {"describe", "judge", "task"} <= set(_labels(result))) == (True, True)


def test_a_save_that_fails_to_compile_still_offers_them(fresh: _CompletionWorkspace) -> None:
    fresh.open(ENTRY)
    fresh.save_broken(ENTRY, fresh.text(ENTRY) + BROKEN_TAIL)
    result = fresh.complete(ENTRY, 0, 0)
    assert (result["isIncomplete"], {"describe", "judge", "task"} <= set(_labels(result))) == (True, True)


def test_a_document_that_never_compiled_offers_form_heads_only(fresh: _CompletionWorkspace) -> None:
    path = fresh.root / ENTRY
    path.write_text(fresh.text(ENTRY) + BROKEN_TAIL, encoding="utf-8")
    fresh.session.open(path, path.read_text(encoding="utf-8"))
    fresh.session.read_until(lambda item: item.get("method") == "textDocument/publishDiagnostics"
                             and item["params"]["uri"] == path.as_uri() and item["params"]["diagnostics"])
    result = fresh.complete(ENTRY, 0, 0)
    assert (result["isIncomplete"], _labels(result)) == (True, list(registered_form_heads()))


def test_closing_a_document_forgets_its_last_good_compile(fresh: _CompletionWorkspace) -> None:
    fresh.open(ENTRY)
    fresh.close_document(ENTRY)
    path = fresh.root / ENTRY
    path.write_text(fresh.text(ENTRY) + BROKEN_TAIL, encoding="utf-8")
    fresh.session.open(path, path.read_text(encoding="utf-8"))
    fresh.session.read_until(lambda item: item.get("method") == "textDocument/publishDiagnostics"
                             and item["params"]["uri"] == path.as_uri() and item["params"]["diagnostics"])
    assert _labels(fresh.complete(ENTRY, 0, 0)) == list(registered_form_heads())


def test_another_documents_names_do_not_leak_in(fresh: _CompletionWorkspace) -> None:
    fresh.open(OTHER)
    fresh.open(ENTRY)
    fresh.edit(ENTRY, fresh.text(ENTRY) + "; typing\n")
    labels = set(_labels(fresh.complete(ENTRY, 0, 0)))
    assert ({"only-here", "Elsewhere", "far-away"} & labels, "describe" in labels) == (set(), True)


def test_a_current_document_is_complete(server: _CompletionWorkspace) -> None:
    assert server.complete(ENTRY, 0, 0)["isIncomplete"] is False


# C2: prompts, types and local names.


C2_ROWS = {
    "judge": (TEXT, "prompt (task :text, steps :value List[String]) -> Note"),
    "shared": (TEXT, "prompt (topic :text) -> Note"),
    "Plan": (STRUCT, "record"),
    "Note": (STRUCT, "record"),
    "Outcome": (ENUM, "union"),
    "Pace": (ENUM, "enum"),
    "Mood": (ENUM, "enum"),
    "Notes": (CLASS, "path"),
    "task": (VARIABLE, "task: String"),
    "outline": (VARIABLE, "outline: Plan"),
    "reviewer": (VARIABLE, "reviewer: ProcRef[Prompt[T] -> T]"),
}


@pytest.mark.parametrize("label", C2_ROWS)
def test_each_name_appears_once_with_its_kind_and_detail(server: _CompletionWorkspace, label: str) -> None:
    found = [(kind, detail) for name, kind, detail in _rows(server.complete(ENTRY, 0, 0)) if name == label]
    assert found == [C2_ROWS[label]]


def test_a_name_bound_by_several_binders_appears_once(server: _CompletionWorkspace) -> None:
    assert _labels(server.complete(ENTRY, 0, 0)).count("plan") == 1


def test_an_alias_qualified_prompt_and_type_appear(server: _CompletionWorkspace) -> None:
    assert {"lib.shared", "lib.Note", "lib.Mood"} <= set(_labels(server.complete(ENTRY, 0, 0)))


# C3: what fits at the cursor, from the unsaved text before it.


def _context(
    fresh: _CompletionWorkspace, typed: str, document: str = ENTRY, newline: str = "\n",
) -> list[tuple[str, int, str]]:
    """The context rows offered at the end of `typed`, written from a new last line of the open document
    (its lines ended by `newline`)."""

    fresh.open(document)
    text = fresh.text(document).replace("\n", newline)
    fresh.edit(document, f"{text}{typed}")
    last = typed.rsplit("\n", 1)[-1]
    result = fresh.complete(document, text.count("\n") + typed.count("\n"), len(last.encode("utf-16-le")) // 2)
    return _context_rows(result)


def _context_rows(result: dict[str, object]) -> list[tuple[str, int, str]]:
    return [(item["label"], item["kind"], item["detail"]) for item in result["items"]
            if item["sortText"].startswith(" ")]


FIELD_ROWS = {
    "outline": [("steps", FIELD, "Plan.steps: List[String]"), ("text", FIELD, "Plan.text: String")],
    "plan": [("score", FIELD, "Note.score: Int"), ("steps", FIELD, "Plan.steps: List[String]"),
             ("text", FIELD, "Note.text: String"), ("text", FIELD, "Plan.text: String")],
}


@pytest.mark.parametrize("name", FIELD_ROWS)
def test_a_dot_after_a_binder_offers_its_records_fields(fresh: _CompletionWorkspace, name: str) -> None:
    assert sorted(_context(fresh, f"  (describe {name}.")) == FIELD_ROWS[name]


def test_a_partial_field_after_the_dot_still_offers_them(fresh: _CompletionWorkspace) -> None:
    assert [label for label, _, _ in _context(fresh, "  (x outline.st")] == ["steps", "text"]


@pytest.mark.parametrize("enum", ("Mood", "Pace"))
def test_a_dot_after_an_enum_offers_its_values(fresh: _CompletionWorkspace, enum: str) -> None:
    values = {"Mood": ["ANGRY", "CALM"], "Pace": ["FAST", "SLOW"]}[enum]
    assert sorted(_context(fresh, f"  (f {enum}.")) == [(value, ENUM_MEMBER, f"{enum}.{value}") for value in values]


def test_a_prompt_application_offers_its_slots_not_yet_written(fresh: _CompletionWorkspace) -> None:
    assert _context(fresh, '  (reviewer (judge :task "t" ') == [(":steps", PROPERTY, "steps :value List[String]")]


def test_a_workflow_call_offers_its_inputs(fresh: _CompletionWorkspace) -> None:
    assert _context(fresh, "  (call review :depth 1 :") == [(":task", PROPERTY, "task: String")]


def test_a_bind_proc_offers_the_procedures_parameters_not_yet_bound(fresh: _CompletionWorkspace) -> None:
    assert [label for label, _, _ in _context(fresh, "  (bind-proc (proc-ref ask) :who providers.review ")] == [
        ":model", ":effort", ":timeout", ":prompt"]


def test_a_built_in_form_offers_its_keywords(fresh: _CompletionWorkspace) -> None:
    rows = _context(fresh, "  (provider-result providers.review :model \"m\" ")
    assert rows == [(keyword, KEYWORD, line) for keyword, line in FORM_TEXT["provider-result"].keywords.items()
                    if keyword != ":model"]


@pytest.mark.parametrize("typed", ('  (judge :task "plan.', "  ; (judge :task outline."))
def test_inside_a_string_or_a_comment_nothing_fits(fresh: _CompletionWorkspace, typed: str) -> None:
    assert _context(fresh, typed) == []


def test_context_rows_come_first_and_the_documents_names_follow(fresh: _CompletionWorkspace) -> None:
    fresh.open(ENTRY)
    text = fresh.text(ENTRY)
    typed = "  (describe outline."
    fresh.edit(ENTRY, f"{text}{typed}")
    labels = _labels(fresh.complete(ENTRY, text.count("\n"), len(typed)))
    assert (labels[:2], "describe" in labels[2:]) == (["steps", "text"], True)


# Review fixes.


def test_the_trigger_characters_are_announced(server: _CompletionWorkspace) -> None:
    assert server.capabilities["completionProvider"]["triggerCharacters"] == [".", ":", "("]


def test_a_keyword_heading_a_closed_child_list_counts_as_written(server: _CompletionWorkspace) -> None:
    # line 8 is blank, directly inside `(workflow-lisp …)`, after `(:language …)` and `(:target-dsl …)`
    labels = {label for label, _, _ in _context_rows(server.complete(ENTRY, 7, 0))}
    assert {":language", ":target-dsl"} & labels == set()


def test_a_form_keyword_written_as_a_child_list_is_not_offered_again(fresh: _CompletionWorkspace) -> None:
    labels = {label for label, _, _ in _context(fresh, '  (defprompt p2 (:fills (a :text)) -> Note "x" ')}
    assert ":fills" not in labels


def test_a_parameter_never_used_offers_its_records_fields(fresh: _CompletionWorkspace) -> None:
    assert sorted(_context(fresh, "  (f draft.", DRAFT)) == [
        ("steps", FIELD, "Plan.steps: List[String]"), ("text", FIELD, "Plan.text: String")]


PROVIDER_KEYWORDS = [(keyword, KEYWORD, line) for keyword, line in FORM_TEXT["provider-result"].keywords.items()
                     if keyword != ":model"]
OUTLINE_FIELDS = [("steps", FIELD, "Plan.steps: List[String]"), ("text", FIELD, "Plan.text: String")]


@pytest.mark.parametrize("broken", ("  (f List[String\n", "  (f x]\n", '  (f "abc\\\n'))
def test_rows_are_offered_after_broken_text(fresh: _CompletionWorkspace, broken: str) -> None:
    assert _context(fresh, f'{broken}  (provider-result providers.review :model "m" ') == PROVIDER_KEYWORDS


@pytest.mark.parametrize("typed", ('  (f "\U0001F600" outline.', '  (f "say \\"hi\\"" outline.'))
def test_a_wide_character_or_an_escaped_quote_before_the_cursor(fresh: _CompletionWorkspace, typed: str) -> None:
    assert sorted(_context(fresh, typed)) == OUTLINE_FIELDS


def test_a_crlf_document_offers_rows_at_the_cursor(fresh: _CompletionWorkspace) -> None:
    assert sorted(_context(fresh, "  (f outline.", newline="\r\n")) == OUTLINE_FIELDS


# One index per snapshot, built only when an answer needs it (in-process server, builds counted).


class _InProcess:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, fail: bool = False) -> None:
        root = tmp_path / "workspace"
        shutil.copytree(ROOT, root)
        self.entry = root / ENTRY
        self.driver = lsp_compile_driver.initialize_compile_driver(lsp_state.initialize_lsp_state(
            root_uri=root.as_uri(),
            initialization_options={"source_roots": (str(root),), "provider_externs_path": "providers.json"}))
        self.server = WorkflowLispLanguageServer()
        self.server.driver = self.driver
        self.builds, self.logged = 0, []
        build = server_module.build_navigation_index

        def counting_build(*args: object, **kwargs: object) -> object:
            self.builds += 1
            if fail:
                raise ValueError("index build failed")
            return build(*args, **kwargs)

        monkeypatch.setattr(server_module, "build_navigation_index", counting_build)
        monkeypatch.setattr(self.server, "text_document_publish_diagnostics", lambda *_: None)
        monkeypatch.setattr(self.server, "window_log_message", self.logged.append)
        text = self.entry.read_text(encoding="utf-8")
        self.driver.apply_transition(lsp_state.open_entry(
            self.driver.state, document_uri=self.entry.as_uri(), editor_text=text,
            disk_snapshot=lsp_compile_driver.probe_disk_source(self.entry)))
        self.server._emit_transition_effects(self.driver.drain())
        self.document = types.TextDocumentIdentifier(uri=self.entry.as_uri())

    def complete(self) -> types.CompletionList:
        return self.server.completion(types.CompletionParams(text_document=self.document, position=types.Position(0, 0)))

    def hover(self) -> object:
        return self.server.hover(types.HoverParams(text_document=self.document, position=types.Position(29, 13)))

    def edit(self) -> None:
        self.driver.apply_transition(lsp_state.change_entry(
            self.driver.state, document_uri=self.entry.as_uri(),
            editor_text=self.entry.read_text(encoding="utf-8") + "; typing\n"))


def test_a_completion_then_a_hover_on_a_current_document_build_one_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _InProcess(tmp_path, monkeypatch)
    assert (served.complete().is_incomplete, served.hover() is not None, served.builds) == (False, True, 1)


def test_a_completion_answering_nothing_builds_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    served = _InProcess(tmp_path, monkeypatch)
    served.driver.state = replace(served.driver.state, configuration_stale=True)
    assert (list(served.complete().items), served.builds) == ([], 0)


def test_a_failed_index_build_is_not_retried_for_the_same_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    served = _InProcess(tmp_path, monkeypatch, fail=True)
    served.edit()
    served.complete()
    served.complete()
    assert (served.builds, len(served.logged)) == (1, 1)


def test_a_completion_while_a_saved_edit_compiles_offers_the_last_good_rows(tmp_path: Path) -> None:
    workspace = (tmp_path / "workspace").resolve()
    control = (tmp_path / "control").resolve()
    shutil.copytree(ROOT, workspace)
    control.mkdir()
    entry = workspace / ENTRY
    process = _LspProcess(workspace, server_command=(sys.executable, str(CONTROLLED_SERVER)), extra_environment={
        "WORKFLOW_LSP_TEST_CONTROL_ROOT": str(control), "WORKFLOW_LSP_TEST_GATED_BUILD": "2"})  # the save's build waits
    try:
        _initialize(process, workspace=workspace, initialization_options={
            "source_roots": [str(workspace)], "provider_externs_path": "providers.json"})
        _open(process, source_path=entry, text=entry.read_text(encoding="utf-8"))
        assert _wait_for_path(control / "build-1-finished", timeout=60.0)
        _request(process, request_id="current", method="textDocument/completion",
                 params={"textDocument": {"uri": entry.as_uri()}, "position": {"line": 0, "character": 0}})
        text = entry.read_text(encoding="utf-8") + "; saved\n"
        entry.write_text(text, encoding="utf-8")
        process.send({"jsonrpc": "2.0", "method": "textDocument/didChange", "params": {
            "textDocument": {"uri": entry.as_uri(), "version": 2}, "contentChanges": [{"text": text}]}})
        process.send({"jsonrpc": "2.0", "method": "textDocument/didSave",
                      "params": {"textDocument": {"uri": entry.as_uri()}}})
        assert _wait_for_path(control / "build-2-started", timeout=60.0)
        response, _ = _request(process, request_id="pending", method="textDocument/completion",
                               params={"textDocument": {"uri": entry.as_uri()}, "position": {"line": 0, "character": 0}})
        labels = {item["label"] for item in response["result"]["items"]}
        assert (response["result"]["isIncomplete"], {"describe", "judge", "task"} <= labels) == (True, True)
        (control / "release-build-2").touch()
        process.shutdown()
    finally:
        (control / "release-build-2").touch(exist_ok=True)
        process.close()
