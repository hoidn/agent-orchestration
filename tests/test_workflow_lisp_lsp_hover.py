"""Hover through a real stdio server (plan 2026-11-29, language-server hover).

Positions are 0-based LSP (line, UTF-16 character). An expected answer is the hover range
`(start line, start character, end line, end character)` and the exact Markdown, or `None` for
a `null` answer.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import shutil
from types import SimpleNamespace

from lsprotocol import types
import pytest

from orchestrator.lsp import compile_driver as lsp_compile_driver
from orchestrator.lsp import server as server_module
from orchestrator.lsp import state as lsp_state
from orchestrator.lsp.server import WorkflowLispLanguageServer
from orchestrator.workflow_lisp.build_manifest_io import _json_data
from orchestrator.workflow_lisp.compiler import compile_stage3_entrypoint
from orchestrator.workflow_lisp.expressions import NameExpr
from orchestrator.workflow_lisp.form_registry import BUILTIN_TYPE_TEXT, FORM_TEXT
from orchestrator.workflow_lisp.procedure_typecheck import _semantic_identity
from orchestrator.workflow_lisp.spans import SourcePosition, SourceSpan
from orchestrator.workflow_lisp.syntax import SyntaxIdentifier
from orchestrator.workflow_lisp.type_env import PrimitiveTypeRef, render_type_ref
from tests.test_workflow_lisp_lsp_definition_coverage import COVERAGE_ROOT, _Workspace
from tests.test_workflow_lisp_lsp_semantic_tokens import ROOT as PROMPT_ROOT


HOVER_ROOT = PROMPT_ROOT.parent / "lsp_hover"
ENTRY = "lsp_prompt_tokens/entry.orc"
GD_ENTRY = "lsp_gd/entry.orc"
GD_TYPES = "lsp_gd/types.orc"
GD_TWINS = "lsp_gd/twins.orc"
GD_FIELDS = "lsp_gd/fields.orc"

ASK = (
    "procedure (who: Provider, model: String, effort: String, timeout: Int, prompt: Prompt[T]) -> T "
    "restriction: omitted; inferred effects: (); effect status: complete"
)
RELAY = (
    "procedure (who: Provider, prompt: Prompt[T]) -> T "
    "restriction: omitted; inferred effects: (); effect status: complete"
)
RELAY_ON = (
    "procedure (who: Provider, asked: Prompt[T]) -> T "
    "restriction: omitted; inferred effects: (); effect status: complete"
)
CONFIRM = (
    "procedure (message: String) -> std/host::HostReply[Approval] "
    "restriction: omitted; inferred effects: (host-input); effect status: complete"
)
NOTE_CALL = (
    "this call -> lsp_prompt_tokens/lib::Note "
    "restriction: omitted; inferred effects: (uses-provider(providers.review)); effect status: complete"
)
DESCRIBE = (
    "procedure (note: Note) -> String "
    "restriction: omitted; inferred effects: (); effect status: complete"
)


def _hover(head: str, *blocks: tuple[str, str]) -> str:
    return "\n\n".join((head, *(f"```{info}\n{text}\n```" for info, text in blocks)))


def _types(*lines: str) -> str:
    """The block of `name: Type` lines (H2) that leads a hover."""

    return "```text\n" + "\n".join(lines) + "\n```"


def _typed(lines: tuple[str, ...], rest: str) -> str:
    return f"{_types(*lines)}\n\n{rest}"


def _form(name: str) -> str:
    """The hover a built-in form's head gets from its registry entry: name, syntax, summary, one line per keyword."""

    text = FORM_TEXT[name]
    parts = [f"**form** `{name}`", f"```lisp\n{text.syntax}\n```", text.summary]
    keywords = {**text.keywords, **text.nested_keywords}
    if keywords:
        parts.append("\n".join(f"- `{keyword}` — {line}" for keyword, line in keywords.items()))
    return "\n\n".join(parts)


def _type(*names: str) -> str:
    """The hover of a written type naming built-in types: one line per built-in name, from the type table."""

    return "\n\n".join(f"**type** `{BUILTIN_TYPE_TEXT[name][0]}` — {BUILTIN_TYPE_TEXT[name][1]}" for name in names)


LOCAL_ASK = _hover(
    "**prompt** `lsp_prompt_tokens/entry::local-ask` · `lsp_prompt_tokens/entry.orc:10`",
    ("lisp", "(defprompt local-ask (:fills (message :text)) -> Note"),
    ("text", "Answer {message}"),
)
SHARED = _hover(
    "**prompt** `lsp_prompt_tokens/lib::shared` · `lsp_prompt_tokens/lib.orc:9`",
    ("lisp", "(defprompt shared (:fills (message :text)) -> Note"),
    ("text", "Review {message}"),
)
MESSAGE = _hover(
    "**binding** `message` · `lsp_prompt_tokens/entry.orc:22`",
    ("lisp", "(defworkflow exercise ((message String)) -> Note"),
)
NOTE = _hover("**record** `Note` · `lsp_prompt_tokens/lib.orc:7`", ("lisp", "(defrecord Note (text String))"))

MESSAGE_SLOT = _typed(("message :text",), _hover(
    "**slot** `message` · `lsp_prompt_tokens/entry.orc:10`", ("lisp", "(defprompt local-ask (:fills (message :text)) -> Note")))

PROMPT_CASES = {
    # prompt references, by where the prompt is written
    "prompt-passed-to-role": ((ENTRY, 29, 28), ((29, 28, 29, 37), LOCAL_ASK)),
    "prompt-passed-to-wrapper-from-other-module": ((ENTRY, 28, 47), ((28, 47, 28, 53), SHARED)),
    "prompt-in-provider-result": ((ENTRY, 23, 64), ((23, 64, 23, 73), LOCAL_ASK)),
    "prompt-after-non-ascii-text": ((ENTRY, 33, 73), ((33, 73, 33, 82), LOCAL_ASK)),
    "request-input-question": (
        (ENTRY, 19, 20),
        (
            (19, 20, 19, 27),
            _hover(
                "**prompt** `lsp_prompt_tokens/entry::approve` · `lsp_prompt_tokens/entry.orc:14`",
                ("lisp", "(defprompt approve (:fills (message :text)) -> Approval"),
                ("text", "Approve {message}?"),
            ),
        ),
    ),
    "prompt-without-fills": (
        (ENTRY, 41, 43),
        (
            (41, 43, 41, 47),
            _hover(
                "**prompt** `lsp_prompt_tokens/entry::bare` · `lsp_prompt_tokens/entry.orc:47`",
                ("lisp", "(defprompt bare (:fills) -> Note"),
                ("text", "Say something."),
            ),
        ),
    ),
    # call heads: a role and wrappers show the procedure they were made from, then this call
    "role-call-head": (
        (ENTRY, 29, 18),
        ((29, 18, 29, 26), _typed(("(reviewer …): lsp_prompt_tokens/lib::Note",), _hover(
            "**procedure** `std/ask::ask` · `std/ask.orc:6`", ("text", f"{ASK}\n{NOTE_CALL}")))),
    ),
    "wrapper-call-head": (
        (ENTRY, 31, 21),
        (
            (31, 21, 31, 26),
            _typed(("(relay …): lsp_prompt_tokens/lib::Note",), _hover(
                "**procedure** `lsp_prompt_tokens/lib::relay` · `lsp_prompt_tokens/lib.orc:12`",
                ("text", f"{RELAY}\n{NOTE_CALL}"),
            )),
        ),
    ),
    "wrapper-passing-its-prompt-on": (
        (ENTRY, 28, 20),
        (
            (28, 20, 28, 28),
            _typed(("(relay-on …): lsp_prompt_tokens/lib::Note",), _hover(
                "**procedure** `lsp_prompt_tokens/lib::relay-on` · `lsp_prompt_tokens/lib.orc:15`",
                ("text", f"{RELAY_ON}\n{NOTE_CALL}"),
            )),
        ),
    ),
    "plain-call-head": (
        (ENTRY, 43, 19),
        (
            (43, 19, 43, 26),
            _typed(("(confirm …): std/host::HostReply[Approval]",), _hover(
                "**procedure** `lsp_prompt_tokens/entry::confirm` · `lsp_prompt_tokens/entry.orc:19`", ("text", CONFIRM))),
        ),
    ),
    "proc-ref-name": (
        (ENTRY, 22, 42),
        ((22, 42, 22, 45), _hover("**procedure** `std/ask::ask` · `std/ask.orc:6`", ("text", ASK))),
    ),
    # a definition's own name
    "defproc-name": (
        (ENTRY, 18, 11),
        (
            (18, 11, 18, 18),
            _hover("**procedure** `lsp_prompt_tokens/entry::confirm` · `lsp_prompt_tokens/entry.orc:19`", ("text", CONFIRM)),
        ),
    ),
    "defworkflow-name": (
        (ENTRY, 21, 15),
        (
            (21, 15, 21, 23),
            _hover(
                "**workflow** `lsp_prompt_tokens/entry::exercise` · `lsp_prompt_tokens/entry.orc:22`",
                ("text", "workflow (message: String) -> lsp_prompt_tokens/lib::Note"),
            ),
        ),
    ),
    # a definition's own name: a prompt
    "defprompt-name": ((ENTRY, 9, 13), ((9, 13, 9, 22), LOCAL_ASK)),
    # a fill keyword and its slot's own name; an argument keyword of `bind-proc`
    "fill-keyword": ((ENTRY, 23, 74), ((23, 74, 23, 82), MESSAGE_SLOT)),
    "slot-declaration": ((ENTRY, 9, 32), ((9, 32, 9, 39), MESSAGE_SLOT)),
    "bind-proc-keyword-into-the-stdlib": (
        # `who` is used in `std/ask` only as a `provider-result` operand, which has no type row: no type line
        (ENTRY, 22, 47), ((22, 47, 22, 51), _hover("**binding** `who` · `std/ask.orc:8`", ("lisp", "((who Provider)"))),
    ),
    # imports
    "module-path": ((ENTRY, 4, 10), ((4, 10, 4, 31), "**module** `lsp_prompt_tokens/lib` · `lsp_prompt_tokens/lib.orc:1`")),
    "stdlib-module-path": ((ENTRY, 5, 10), ((5, 10, 5, 17), "**module** `std/ask` · `std/ask.orc:1`")),
    "only-procedure": (
        (ENTRY, 4, 59),
        (
            (4, 59, 4, 64),
            _hover("**procedure** `lsp_prompt_tokens/lib::relay` · `lsp_prompt_tokens/lib.orc:12`", ("text", RELAY)),
        ),
    ),
    "only-prompt": ((ENTRY, 4, 52), ((4, 52, 4, 58), SHARED)),
    "only-type": ((ENTRY, 4, 47), ((4, 47, 4, 51), NOTE)),
    "export-prompt": (("lsp_prompt_tokens/lib.orc", 4, 15), ((4, 15, 4, 21), SHARED)),
    "export-procedure": (
        ("lsp_prompt_tokens/lib.orc", 4, 22),
        ((4, 22, 4, 27), _hover("**procedure** `lsp_prompt_tokens/lib::relay` · `lsp_prompt_tokens/lib.orc:12`", ("text", RELAY))),
    ),
    # type names and local names
    "prompt-result-type": ((ENTRY, 9, 51), ((9, 51, 9, 55), NOTE)),
    "name-inside-a-role-call": ((ENTRY, 29, 47), ((29, 47, 29, 54), _typed(("message: String",), MESSAGE))),
    "name-inside-a-generic-body": (
        ("lsp_prompt_tokens/lib.orc", 12, 33),
        (
            (12, 33, 12, 39),
            _hover(
                "**binding** `prompt` · `lsp_prompt_tokens/lib.orc:12`",
                ("lisp", "(defproc relay :forall (T) ((who Provider) (prompt Prompt[T])) -> T"),
            ),
        ),
    ),
    "name-inside-a-let-proc-local": (
        (ENTRY, 37, 93),
        (
            (37, 93, 37, 94),
            _typed(("k: String",), _hover(
                "**binding** `k` · `lsp_prompt_tokens/entry.orc:37`", ("lisp", "(local (let-proc ((g ((k String)) -> Note"))),
        ),
    ),
    # a `let-proc` local's call: its type, never its generated name
    "let-proc-local-call-head": ((ENTRY, 38, 21), ((38, 21, 38, 22), _types("(g …): lsp_prompt_tokens/lib::Note"))),
    # a macro head: its `defmacro` form as written
    "macro-head": ((ENTRY, 39, 64), ((39, 64, 39, 70), _hover(
        "**macro** `ask-it` · `lsp_prompt_tokens/entry.orc:16`", ("lisp", "(defmacro ask-it (m) (local-ask :message m))")))),
    # answers nothing
    "name-passed-to-a-macro": ((ENTRY, 39, 71), None),
    "prompt-passed-to-a-macro": ((ENTRY, 40, 69), None),
    "string-literal": ((ENTRY, 22, 77), None),
    # with H2: an extern name and a form head
    "extern-prompt-name": (
        (ENTRY, 34, 63),
        ((34, 63, 34, 77), _typed(("prompts.review: Prompt",),
                                  "**prompt file** `prompts.review`\n\n```text\nasset_file: prompts/review.md\n```")),
    ),
    "form-head": ((ENTRY, 22, 5), ((22, 5, 22, 9), _typed(("(let* …): lsp_prompt_tokens/lib::Note",), _form("let*")))),
}

PLAN_STEPS = _typed(("Plan.steps: List[Note]",), _hover(
    "**field** `Plan.steps` · `lsp_gd/entry.orc:8`", ("lisp", "(defrecord Plan (steps List[Note]) (mood types.Mood))")))

DONE_NOTE = _typed(("Outcome.DONE.note: Note",), _hover(
    "**field** `Outcome.DONE.note` · `lsp_gd/types.orc:10`", ("lisp", "(DONE (note Note))")))

VERDICT_REASONS = _typed(("Verdict.NOT_MET.reasons: List[String]",), _hover(
    "**field** `Verdict.NOT_MET.reasons` · `lsp_gd/fields.orc:8`",
    ("lisp", "(defunion Verdict (MET (notes String)) (NOT_MET (reasons List[String])))")))

LOOP_ROUND = _typed(("round: Int",), _hover(
    "**field** `loop-state.round` · `lsp_gd/fields.orc:19`",
    ("lisp", '(loop/recur :max 3 :state (loop-state (round Int 0) (notes String "start")) :on-exhausted state.notes')))

DONE_MEMBER = _hover("**member** `Outcome.DONE` · `lsp_gd/types.orc:10`", ("lisp", "(DONE (note Note))"))

COVERAGE_CASES = {
    "shadowed-name-in-its-own-binding": (
        (GD_ENTRY, 14, 37),
        ((14, 37, 14, 42), _typed(("notes: List[Note]",), _hover(
            "**binding** `notes` · `lsp_gd/entry.orc:13`", ("lisp", "(let* ((notes plan.steps)")))),
    ),
    "shadowing-binding": (
        (GD_ENTRY, 15, 28),
        (
            (15, 28, 15, 33),
            _typed(("notes: List[String]",), _hover(
                "**binding** `notes` · `lsp_gd/entry.orc:15`",
                ("lisp", "(let* ((notes (list/map ((note notes)) (describe note))))"),
            )),
        ),
    ),
    "let-proc-parameter": (
        (GD_ENTRY, 41, 40),
        ((41, 40, 41, 41), _typed(("x: Int",), _hover(
            "**binding** `x` · `lsp_gd/entry.orc:42`", ("lisp", "(let-proc ((add ((x Int)) -> Int (+ x n)))")))),
    ),
    "union-type": (
        (GD_ENTRY, 17, 34),
        (
            (17, 34, 17, 41),
            _hover(
                "**union** `Outcome` · `lsp_gd/types.orc:9`",
                ("lisp", "(defunion Outcome\n  (DONE (note Note))\n  (FAILED (reason String)))"),
            ),
        ),
    ),
    "alias-qualified-enum": (
        (GD_ENTRY, 7, 43),
        ((7, 43, 7, 53), _hover("**enum** `Mood` · `lsp_gd/types.orc:8`", ("lisp", "(defenum Mood CALM ANGRY)"))),
    ),
    # inside `list/map` the call is lowered to a compiler-made name at its span: no type
    "call-head-into-other-module": (
        (GD_ENTRY, 14, 46),
        ((14, 46, 14, 54), _hover("**procedure** `lsp_gd/types::describe` · `lsp_gd/types.orc:13`", ("text", DESCRIBE))),
    ),
    # a capture has no binding span, so no binding line; with H2 its type, and the local's call its type
    "let-proc-capture": ((GD_ENTRY, 41, 42), ((41, 42, 41, 43), _types("n: Int"))),
    "let-proc-call-head": ((GD_ENTRY, 42, 7), ((42, 7, 42, 10), _types("(add …): Int"))),
    "builtin-type": ((GD_ENTRY, 11, 39), ((11, 39, 11, 45), _type("String"))),
    # a definition's own name: a type, a module
    "defrecord-name": (
        (GD_ENTRY, 7, 13),
        ((7, 13, 7, 17), _hover(
            "**record** `Plan` · `lsp_gd/entry.orc:8`", ("lisp", "(defrecord Plan (steps List[Note]) (mood types.Mood))"))),
    ),
    "defunion-name": (
        (GD_TYPES, 8, 12),
        (
            (8, 12, 8, 19),
            _hover(
                "**union** `Outcome` · `lsp_gd/types.orc:9`",
                ("lisp", "(defunion Outcome\n  (DONE (note Note))\n  (FAILED (reason String)))"),
            ),
        ),
    ),
    "defenum-name": (
        (GD_TYPES, 7, 11),
        ((7, 11, 7, 15), _hover("**enum** `Mood` · `lsp_gd/types.orc:8`", ("lisp", "(defenum Mood CALM ANGRY)"))),
    ),
    # fields
    "field-after-a-dot": ((GD_ENTRY, 12, 23), ((12, 23, 12, 28), PLAN_STEPS)),
    "field-declaration": ((GD_ENTRY, 7, 19), ((7, 19, 7, 24), PLAN_STEPS)),
    "record-keyword": (
        (GD_ENTRY, 45, 17),
        ((45, 17, 45, 22), _typed(("Note.text: String",), _hover(
            "**field** `Note.text` · `lsp_gd/types.orc:7`", ("lisp", "(defrecord Note (text String))")))),
    ),
    "workflow-call-keyword": (
        (GD_ENTRY, 55, 14),
        ((55, 14, 55, 19), _typed(("task: String",), _hover(
            "**binding** `task` · `lsp_gd/entry.orc:26`", ("lisp", "(defworkflow run ((task String)) -> Plan")))),
    ),
    # variant and enum members, and a member's own name
    "match-pattern-variant": ((GD_ENTRY, 19, 8), ((19, 8, 19, 12), DONE_MEMBER)),
    "variant-form-member": ((GD_ENTRY, 23, 21), ((23, 21, 23, 25), DONE_MEMBER)),
    "variant-declaration": ((GD_TYPES, 9, 5), ((9, 5, 9, 9), DONE_MEMBER)),
    "enum-member": (
        (GD_ENTRY, 60, 17),
        ((60, 17, 60, 21), _hover("**member** `Pace.FAST` · `lsp_gd/entry.orc:58`", ("lisp", "(defenum Pace SLOW FAST)"))),
    ),
    "bind-proc-keyword": (
        (GD_ENTRY, 51, 44),
        ((51, 44, 51, 51), _typed(("prefix: String",), _hover(
            "**binding** `prefix` · `lsp_gd/entry.orc:48`", ("lisp", "(defproc label ((prefix String) (note Note)) -> String")))),
    ),
    # a variant's field: after the dot of a `match` binder, as a `variant` keyword, at its declaration
    "field-of-a-match-binder": ((GD_ENTRY, 19, 34), ((19, 34, 19, 38), DONE_NOTE)),
    "variant-field-keyword": ((GD_ENTRY, 23, 26), ((23, 26, 23, 31), DONE_NOTE)),
    "variant-field-declaration": ((GD_FIELDS, 7, 51), ((7, 51, 7, 58), VERDICT_REASONS)),
    # a `loop-state` field: after a dot, as a `loop-state :like` keyword, at its declaration in the seed
    "loop-state-field-after-a-dot": ((GD_FIELDS, 19, 31), ((19, 31, 19, 36), LOOP_ROUND)),
    "loop-state-update-keyword": ((GD_FIELDS, 19, 97), ((19, 97, 19, 103), LOOP_ROUND)),
    "loop-state-field-declaration": ((GD_FIELDS, 18, 43), ((18, 43, 18, 48), LOOP_ROUND)),
    # names written alike in two definitions keep their own targets
    "field-of-the-local-record": (
        (GD_TWINS, 14, 24),
        ((14, 24, 14, 28), _typed(("Memo.text: String",), _hover(
            "**field** `Memo.text` · `lsp_gd/twins.orc:9`", ("lisp", "(defrecord Memo (text String))")))),
    ),
    "field-of-the-imported-record": (
        (GD_TWINS, 14, 34),
        ((14, 34, 14, 38), _typed(("Note.text: String",), _hover(
            "**field** `Note.text` · `lsp_gd/types.orc:7`", ("lisp", "(defrecord Note (text String))")))),
    ),
    "variant-of-the-local-union": (
        (GD_TWINS, 24, 8),
        ((24, 8, 24, 12), _hover(
            "**member** `Result.DONE` · `lsp_gd/twins.orc:10`",
            ("lisp", "(defunion Result (DONE (memo Memo)) (LATER (why String)))"))),
    ),
    "variant-of-the-imported-union": ((GD_TWINS, 29, 8), ((29, 8, 29, 12), DONE_MEMBER)),
    "enum-value-named-like-a-variant": (
        (GD_TWINS, 33, 19),
        ((33, 19, 33, 23), _hover("**member** `Stage.DONE` · `lsp_gd/twins.orc:11`", ("lisp", "(defenum Stage DONE OPEN)"))),
    ),
    "member-of-an-imported-enum": (
        (GD_TWINS, 36, 17),
        ((36, 17, 36, 21), _hover("**member** `Mood.CALM` · `lsp_gd/types.orc:8`", ("lisp", "(defenum Mood CALM ANGRY)"))),
    ),
    "defpath-name": (
        (GD_TWINS, 11, 11),
        ((11, 11, 11, 16), _hover(
            "**path** `Notes` · `lsp_gd/twins.orc:12`",
            ("lisp", '(defpath Notes :kind relpath :under "notes" :must-exist true)'))),
    ),
    "defmodule-name": ((GD_ENTRY, 3, 13), ((3, 13, 3, 25), "**module** `lsp_gd/entry` · `lsp_gd/entry.orc:1`")),
}

WIDE_LINES = "\n".join(("(defrecord Wide", *(f"  (f{index:02} String)" for index in range(1, 11)), "… (+4 lines)"))
LIMIT_CASES = {
    "definition-cut-at-twelve-lines": (
        ("lsp_hover/entry.orc", 25, 38),
        ((25, 38, 25, 42), f"**record** `Wide` · `lsp_hover/entry.orc:7`\n\n```lisp\n{WIDE_LINES}\n```"),
    ),
    "template-with-a-backtick-run": (
        ("lsp_hover/entry.orc", 26, 47),
        (
            (26, 47, 26, 53),
            "**prompt** `lsp_hover/entry::fenced` · `lsp_hover/entry.orc:23`\n\n"
            "```lisp\n(defprompt fenced (:fills (task :text)) -> Wide\n```\n\n"
            "````text\nAnswer in one block:\n```\n{task}\n```\n````",
        ),
    ),
    # one template line of 1,000 characters is itself cut at 800
    "template-line-cut-at-800-characters": (
        ("lsp_hover/entry.orc", 32, 47),
        (
            (32, 47, 32, 51),
            "**prompt** `lsp_hover/entry::long` · `lsp_hover/entry.orc:29`\n\n"
            "```lisp\n(defprompt long (:fills (task :text)) -> Wide\n```\n\n"
            f"```text\n{{task}} {'y' * 793}…\n```",
        ),
    ),
}


class _HoverWorkspace(_Workspace):
    def hover(self, document: str, line: int, character: int) -> dict[str, object] | None:
        path = self.root / document
        if document not in self.opened:
            self.session.open_until_refresh(path)
            self.opened.add(document)
        return self.session.request(
            "textDocument/hover",
            {"textDocument": {"uri": path.as_uri()}, "position": {"line": line, "character": character}},
        )["result"]


def _answer(result: dict[str, object] | None) -> tuple[tuple[int, int, int, int], str] | None:
    if result is None:
        return None
    assert result["contents"]["kind"] == "markdown"
    start, end = result["range"]["start"], result["range"]["end"]
    return (start["line"], start["character"], end["line"], end["character"]), result["contents"]["value"]


def _workspace(root: Path, factory: pytest.TempPathFactory, **options: str) -> _HoverWorkspace:
    return _HoverWorkspace(root, factory.mktemp("hover"), {"provider_externs_path": "providers.json", **options})


@pytest.fixture(scope="module")
def prompt_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _workspace(PROMPT_ROOT, tmp_path_factory, prompt_externs_path="prompts.json")
    yield workspace
    workspace.close()


@pytest.fixture(scope="module")
def coverage_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _workspace(COVERAGE_ROOT, tmp_path_factory)
    yield workspace
    workspace.close()


@pytest.fixture(scope="module")
def limits_server(tmp_path_factory: pytest.TempPathFactory):
    workspace = _workspace(HOVER_ROOT, tmp_path_factory)
    yield workspace
    workspace.close()


@pytest.mark.parametrize("case", PROMPT_CASES)
def test_hover_on_prompts_calls_imports_and_locals(prompt_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = PROMPT_CASES[case]
    assert _answer(prompt_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", COVERAGE_CASES)
def test_hover_on_types_and_shadowed_locals(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = COVERAGE_CASES[case]
    assert _answer(coverage_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", LIMIT_CASES)
def test_hover_cuts_long_blocks_and_fences_backticks(limits_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = LIMIT_CASES[case]
    assert _answer(limits_server.hover(*cursor)) == expected


def test_hover_without_a_current_compile_says_why(tmp_path: Path) -> None:
    workspace = _HoverWorkspace(
        COVERAGE_ROOT, tmp_path, {"provider_externs_path": "providers.json"}
    )
    try:
        broken = workspace.root / "lsp_gd" / "broken.orc"
        broken_text = '(workflow-lisp\n  (defprompt ask (:fills (q :text)) -> String "x {q}")\n'
        broken.write_text(broken_text, encoding="utf-8")
        session = workspace.session
        session.open(broken, broken_text)
        workspace.opened.add("lsp_gd/broken.orc")
        session.read_until(
            lambda item: item.get("method") == "textDocument/publishDiagnostics"
            and item["params"]["uri"] == broken.as_uri()
        )
        assert workspace.hover("lsp_gd/broken.orc", 1, 15) == {
            "contents": {"kind": "markdown", "value": "No hover: the saved text does not compile; see the diagnostics."}
        }

        entry = workspace.root / GD_ENTRY
        assert workspace.hover(GD_ENTRY, 14, 46) is not None
        session.notify(
            "textDocument/didChange",
            {
                "textDocument": {"uri": entry.as_uri(), "version": 2},
                "contentChanges": [{"text": "\n" + entry.read_text(encoding="utf-8")}],
            },
        )
        assert workspace.hover(GD_ENTRY, 15, 46) == {
            "contents": {"kind": "markdown", "value": "No hover: unsaved changes. Save to compile and refresh it."}
        }
    finally:
        workspace.close()


def test_server_advertises_hover(tmp_path: Path) -> None:
    workspace = _HoverWorkspace(COVERAGE_ROOT, tmp_path, {"provider_externs_path": "providers.json"})
    try:
        assert workspace.capabilities["hoverProvider"] is True
    finally:
        workspace.close()


def test_hover_after_definition_reuses_the_index_of_the_same_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    shutil.copytree(COVERAGE_ROOT, root)
    entry = root / GD_ENTRY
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
    builds = SimpleNamespace(count=0)
    build = server_module.build_navigation_index

    def counting_build(*args: object, **kwargs: object) -> object:
        builds.count += 1
        return build(*args, **kwargs)

    monkeypatch.setattr(server_module, "build_navigation_index", counting_build)
    document = types.TextDocumentIdentifier(uri=entry.as_uri())
    position = types.Position(line=14, character=46)
    assert server.definition(types.DefinitionParams(text_document=document, position=position)) is not None
    assert server.hover(types.HoverParams(text_document=document, position=position)) is not None
    assert server.hover(types.HoverParams(text_document=document, position=position)) is not None
    assert builds.count == 1


# H2: expression types recorded during typecheck.


STATE_FN = ("lisp", "(fn (state) (if (> state.i 1) (done state.i) (continue (loop-state :like state :i (+ state.i 1)))))))")

TYPE_CASES = {
    "parameter-use": (
        (GD_ENTRY, 26, 59),
        ((26, 59, 26, 63), _typed(("task: String",), _hover(
            "**binding** `task` · `lsp_gd/entry.orc:26`", ("lisp", "(defworkflow run ((task String)) -> Plan")))),
    ),
    "dotted-access-and-its-root": (
        (GD_ENTRY, 12, 18),
        ((12, 18, 12, 22), _typed(("plan.steps: List[Note]", "plan: Plan"), _hover(
            "**binding** `plan` · `lsp_gd/entry.orc:12`", ("lisp", "(defproc first-text ((plan Plan)) -> String")))),
    ),
    "form-head": ((GD_ENTRY, 13, 19), ((13, 19, 13, 30), _typed(("(list/length …): Int",), _form("list/length")))),
    "form-head-of-a-body": ((GD_ENTRY, 15, 9), ((15, 9, 15, 16), _typed(("(or-else …): String",), _form("or-else")))),
    "let-binder": (
        (GD_ENTRY, 12, 12),
        ((12, 12, 12, 17), _typed(("notes: List[Note]",), _hover(
            "**binding** `notes` · `lsp_gd/entry.orc:13`", ("lisp", "(let* ((notes plan.steps)")))),
    ),
    "parameter-binder": (
        (GD_ENTRY, 11, 24),
        ((11, 24, 11, 28), _typed(("plan: Plan",), _hover(
            "**binding** `plan` · `lsp_gd/entry.orc:12`", ("lisp", "(defproc first-text ((plan Plan)) -> String")))),
    ),
    "map-binder": (
        (GD_ENTRY, 14, 32),
        ((14, 32, 14, 36), _typed(("note: lsp_gd/types::Note",), _hover(
            "**binding** `note` · `lsp_gd/entry.orc:15`",
            ("lisp", "(let* ((notes (list/map ((note notes)) (describe note))))")))),
    ),
    "loop-binder": (
        (GD_ENTRY, 29, 18),
        ((29, 18, 29, 22), _typed(("step: Int",), _hover(
            "**binding** `step` · `lsp_gd/entry.orc:30`", ("lisp", "(loop/recur ((step 0)) :max 6 :on-exhausted 99")))),
    ),
    "provider-extern": (
        (GD_ENTRY, 26, 21),
        ((26, 21, 26, 37), _typed(("providers.review: Provider",), "**provider** `providers.review`\n\n```text\nclaude\n```")),
    ),
    # a `let*` name with no use: the type of its value
    "binder-with-no-use-shows-its-value-type": ((GD_ENTRY, 13, 12), ((13, 12, 13, 17), _types("count: Int"))),
    # a loop-state record's name is generated: it is shown as its fields
    "loop-state-record-shown-as-its-fields": (
        (GD_ENTRY, 38, 25),
        ((38, 25, 38, 30), _typed(("state.i: Int", "state: {i: Int}"), _hover("**binding** `state` · `lsp_gd/entry.orc:39`", STATE_FN))),
    ),
    "loop-state-binder": (
        (GD_ENTRY, 38, 11),
        ((38, 11, 38, 16), _typed(("state: {i: Int}",), _hover("**binding** `state` · `lsp_gd/entry.orc:39`", STATE_FN))),
    ),
    "loop-state-seed-head": ((GD_ENTRY, 37, 31), ((37, 31, 37, 41), _typed(("(loop-state …): {i: Int}",), _form("loop-state")))),
    "loop-state-update-head": ((GD_ENTRY, 38, 62), ((38, 62, 38, 72), _typed(("(loop-state …): {i: Int}",), _form("loop-state")))),
    # `done`, `continue` and a loop body form: what they hand the loop
    "done-head": ((GD_ENTRY, 38, 37), ((38, 37, 38, 41), _typed(("(done …): loop result Int",), _form("done")))),
    "continue-head": ((GD_ENTRY, 38, 52), ((38, 52, 38, 60), _typed(("(continue …): next state {i: Int}",), _form("continue")))),
    # a body form with no `continue` in it can only end the loop
    "loop-body-that-only-ends": ((GD_FIELDS, 59, 15), ((59, 15, 59, 17), _typed(("(if …): loop result Int",), _form("if")))),
    "loop-body-head": (
        (GD_ENTRY, 38, 19),
        ((38, 19, 38, 21), _typed(("(if …): loop result Int, or next state {i: Int}",), _form("if"))),
    ),
}

GENERIC_CASES = {
    "generic-body-shows-its-type-parameter": (
        ("lsp_prompt_tokens/lib.orc", 15, 5),
        ((15, 5, 15, 10), _typed(("(relay …): T",), _hover(
            "**procedure** `lsp_prompt_tokens/lib::relay` · `lsp_prompt_tokens/lib.orc:12`", ("text", RELAY)))),
    ),
    "call-site-shows-the-callers-type": (
        (ENTRY, 31, 21),
        ((31, 21, 31, 26), _typed(("(relay …): lsp_prompt_tokens/lib::Note",), _hover(
            "**procedure** `lsp_prompt_tokens/lib::relay` · `lsp_prompt_tokens/lib.orc:12`",
            ("text", f"{RELAY}\n{NOTE_CALL}")))),
    ),
    "name-inside-a-macro-expansion": ((ENTRY, 39, 71), None),
    "macro-head": ((ENTRY, 39, 64), ((39, 64, 39, 70), _hover(
        "**macro** `ask-it` · `lsp_prompt_tokens/entry.orc:16`", ("lisp", "(defmacro ask-it (m) (local-ask :message m))")))),
}


@pytest.mark.parametrize("case", TYPE_CASES)
def test_hover_shows_expression_types(coverage_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = TYPE_CASES[case]
    assert _answer(coverage_server.hover(*cursor)) == expected


@pytest.mark.parametrize("case", GENERIC_CASES)
def test_hover_types_generic_bodies_and_call_sites_apart(prompt_server: _HoverWorkspace, case: str) -> None:
    cursor, expected = GENERIC_CASES[case]
    assert _answer(prompt_server.hover(*cursor)) == expected


def test_typed_bodies_carry_expression_types_outside_their_identity(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    shutil.copytree(COVERAGE_ROOT, root)
    result = compile_stage3_entrypoint(
        root / GD_ENTRY, source_roots=(root,), provider_externs={"providers.review": "claude"},
        prompt_externs={}, command_boundaries={}, validate_shared=False, workspace_root=root,
    )
    [run] = [workflow for workflow in result.compiled_results_by_name["lsp_gd/entry"].typed_workflows
             if workflow.definition.name == "lsp_gd/entry::run"]
    body = run.typed_body
    rows = {(type(node).__name__, getattr(node, "name", None), node.span.start.line, node.span.start.column,
             render_type_ref(type_ref)) for node, type_ref, _mark in body.expression_types}
    assert ("NameExpr", "task", 27, 60, "String") in rows
    bare = replace(body, expression_types=())
    assert (bare, repr(bare), _json_data(bare), _semantic_identity(bare)) == (
        body, repr(body), _json_data(body), _semantic_identity(body))


def _row(type_name: str, mark: int) -> tuple[object, object, int]:
    span = SourceSpan(SourcePosition("m.orc", 1, 11, 10), SourcePosition("m.orc", 1, 12, 11))
    return NameExpr(name="a", span=span, form_path=()), PrimitiveTypeRef(name=type_name), mark


def test_a_name_typed_twice_with_two_results_or_by_two_owners_has_no_type() -> None:
    from orchestrator.lsp.navigation import _type_lines_by_span

    first, second = _row("Int", 0), _row("String", 1)
    identifier = SyntaxIdentifier("a", "a", first[0].span, "m.orc", (), ())
    syntax = {first[0].span: identifier}
    assert _type_lines_by_span(((first, second),), syntax) == {}
    assert _type_lines_by_span(((first,), (second,)), syntax) == {}
    assert _type_lines_by_span(((first,), (first,)), syntax) == {first[0].span: ("a: Int",)}
