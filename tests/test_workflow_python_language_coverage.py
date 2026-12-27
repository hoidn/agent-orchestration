"""Python against the language: every public form of the form registry, and every keyword the registry
records for a form Python writes, is written by Python or listed with a reason.

A language author who adds a form head or a registry keyword sees one of these tests fail
in the same change and adds one line: the Python construct that writes it, or a
sentence saying why Python does not write it. The tests read the registry (`FORM_TEXT`):
a keyword a parser admits without a registry entry fails nothing here, and only
`provider-result`, `agent`, `defprompt` and `run-ref` have a test tying registry text to the parser.
"""
from __future__ import annotations

from dataclasses import replace
import json

from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.form_registry import FORM_TEXT, registered_form_heads
from orchestrator.workflow_lisp.reader import read_sexpr_text
from orchestrator.workflow_lisp.sexpr import KeywordAtom, ListExpr, SymbolAtom
from tests.test_workflow_python_declarations import generate


ADVICE = ("Add one line for each head or keyword in the difference: in a *_WRITTEN table, the Python "
          "construct that writes it (and use that construct in FIXTURE); in a *_NOT_EXPOSED table, "
          "why Python does not write it. A head or keyword the fixture writes but the tables do not "
          "list as written, or the reverse, means FIXTURE and *_WRITTEN disagree")

_ORC_ONLY = "write it in an .orc module and call it through import_orc"

FORMS_WRITTEN = {
    "+": "`+` on a traced number",
    "-": "`-` on a traced number, and unary `-`",
    "*": "`*` on a traced number",
    "/": "`/` on a traced number",
    "=": "`==` on a traced value",
    "!=": "`!=` on a traced value",
    "<": "`<` on a traced value",
    "<=": "`<=` on a traced value",
    ">": "`>` on a traced value",
    ">=": "`>=` on a traced value",
    "int/div": "`//` on a traced integer",
    "int/mod": "`%` on a traced integer",
    "not": "`not_` and `~`",
    "and": "`&` on traced Booleans",
    "or": "`|` on traced Booleans",
    "string/concat": "`concat`",
    "list/length": "`length`",
    "list/take": "`take`",
    "list/head": "`first`",
    "list/rest": "`rest`",
    "or-else": "`or_else`",
    "list/all": "`all_of` on one list of Booleans",
    "list/any": "`any_of` on one list of Booleans",
    "if": "`when`, and `all_of`/`any_of` on thunks",
    "match": "`match`",
    "loop/recur": "`loop`",
    "list/map-effect": "`parallel_map`",
    "fn": "the `body` callback of `loop`",
    "continue": "`cont`",
    "done": "`done`",
    "let*": "every bound effect, and the bindings of a region",
    "list": "a Python list",
    "record": "constructing a `@record` class",
    "variant": "constructing a `@variant` class",
    "path/join-under": "constructing a `RelPath` subclass",
    "call": "calling a `@workflow`",
    "command-result": "calling a `Command`",
    "provider-result": "calling a `Provider`",
    "request-input": "`ask`",
    "workflow-lisp": "every generated module",
    "defmodule": "every generated module (`py/<module>`)",
    "import": "`ask`, which imports std/host (the fixture's only import)",
    "export": "the module's public definitions",
    "defenum": "an `Enum` class",
    "defrecord": "a `@record` class",
    "defunion": "a union of `@variant` classes",
    "defpath": "a `RelPath` subclass",
    "defprompt": "`@prompt`",
    "defworkflow": "`@workflow`",
    "defproc": "`@proc`",
    "defun": "`@pure`",
}

FORMS_NOT_EXPOSED = {
    "with-observer": "The observation group has no Python authoring surface; " + _ORC_ONLY,
    "parallel": "Python exposes independent parallel maps; author named and observation groups in .orc",
    "watch": "Observation context is currently authored in .orc only; " + _ORC_ONLY,
    "with-lead": "Python does not author scoped Agent routing; " + _ORC_ONLY,
    "expose": "Python does not mark calls for lead steering; " + _ORC_ONLY,
    "agent": "No reference workflow needs one conversation across steps (design, Agent Sessions And "
             "Procedure References); " + _ORC_ONLY,
    "cond": "Nested `when` writes the same branches",
    "bind-proc": "A `Provider` with its options is the bound role; Python composes procedures by calling "
                 "Python functions (design, Agent Sessions And Procedure References)",
    "let-proc": "An undecorated Python function called from a workflow is traced in place",
    "proc-ref": "Passing a `@proc` to an imported `ProcRef` parameter is deferred (design, Agent Sessions "
                "And Procedure References); " + _ORC_ONLY,
    "defmacro": "Python functions generate source at trace time; macros have no Python use",
    "defschema": "A `@record` class covers the fields; schema inclusion has no Python form",
    "float/abs": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "float/floor": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "float/log": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "float/round": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "float/sqrt": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "int/to-float": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "max": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "min": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "list/append": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "list/empty?": "No Python construct is mapped to it yet; `length(items) == 0` tests the same",
    "some?": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "list/map": "No reference workflow needs a pure map from Python (design, Parallel Map); " + _ORC_ONLY,
    "loop-state": "`loop` carries a constructed `@record` as its state",
    "record-update": "Construct the record again with every field",
    "string/empty?": "No Python construct is mapped to it yet; `concat` and `==` on \"\" test the same",
    "symbol/name": "No Python construct is mapped to it yet; " + _ORC_ONLY,
    "print": "A Python workflow has no debugging output; tracing runs no effect",
    "phase-target": "No reference workflow uses phase targets; " + _ORC_ONLY,
    "provider-bundle-path": "No reference workflow reads a provider bundle; " + _ORC_ONLY,
    "review-revise-loop": "A library loop over procedure references; Python writes the loop with `loop` and "
                          "`when`, and `ProcRef` arguments are deferred",
    "run-ref": "No reference workflow runs a pinned child; " + _ORC_ONLY,
    "workflow-ref": "No reference workflow passes a workflow as a value; " + _ORC_ONLY,
    "with-live-providers": "No reference workflow observes live provider peers; " + _ORC_ONLY,
    "with-live-provider-peers": "No reference workflow observes live provider peers; " + _ORC_ONLY,
}

KEYWORDS_WRITTEN = {
    ("command-result", ":argv"): "the positional arguments of a `Command` call",
    ("command-result", ":inputs"): "`inputs=` on a `Command` call",
    ("command-result", ":returns"): "`Command(..., returns=T)`",
    ("defpath", ":kind"): "every `RelPath` subclass",
    ("defpath", ":under"): "`under=` on a `RelPath` subclass",
    ("defpath", ":must-exist"): "`must_exist=` on a `RelPath` subclass",
    ("defproc", ":effects"): "`@proc(effects=...)`",
    ("defprompt", ":fills"): "the fills of a prompt",
    ("defprompt", ":text"): "a `Text` fill",
    ("defprompt", ":doc"): "a `Doc[P]` fill",
    ("defprompt", ":path"): "a `PathOf[P]` or `Out[P]` fill",
    ("defprompt", ":value"): "a `Value[T]` fill",
    ("defprompt", ":out"): "an `Out[P]` fill",
    ("defworkflow", ":default"): "a default on a `@workflow` parameter",
    ("import", ":as"): "every import",
    ("loop/recur", ":max"): "`max=` on `loop`",
    ("list/map-effect", ":max"): "`max=` on `parallel_map`",
    ("list/map-effect", ":parallel"): "`parallel=` on `parallel_map`",
    ("list/map-effect", ":workspace"): "`workspace=` on `parallel_map`",
    ("loop/recur", ":state"): "`state=` on `loop`",
    ("loop/recur", ":on-exhausted"): "`on_exhausted=` on `loop`",
    ("provider-result", ":prompt"): "the prompt application given to a `Provider` call",
    ("provider-result", ":inputs"): "the positional values of a `Prompt.extern` application",
    ("provider-result", ":returns"): "`Prompt.extern(..., returns=T)`",
    ("provider-result", ":model"): "`model=` on a `Provider` or its call",
    ("provider-result", ":effort"): "`effort=` on a `Provider` or its call",
    ("provider-result", ":timeout-sec"): "`timeout_sec=` on a `Provider` or its call",
    ("provider-result", ":delivery"): "`delivery=` on a `Provider` or its call",
    ("provider-result", ":composed"): "`delivery=\"composed\"`",
    ("provider-result", ":phased"): "`delivery=\"phased\"`",
    ("provider-result", ":two-turn"): "`delivery=\"two-turn\"`",
    ("provider-result", ":materialization-attempts"): "`materialization_attempts=` on a `Provider` or its call",
    ("provider-result", ":fork-session"): "`fork_session=` on a `Provider` or its call",
    ("provider-result", ":continue-session"): "`continue_session=` on a `Provider` or its call",
    ("request-input", ":returns"): "`returns=` on `ask`",
    ("request-input", ":timeout-sec"): "`timeout_sec=` on `ask`",
    ("request-input", ":show"): "`show=` on `ask`",
    ("workflow-lisp", ":language"): "every generated module",
    ("workflow-lisp", ":target-dsl"): "every generated module (`TARGET`)",
}

_RESULT_TEXT = "a Python return annotation has no place for a description, format hint or example"
_FIELD_TEXT = "a Python `@record` field has no place for a description, format hint or example"

KEYWORDS_NOT_EXPOSED = {
    ("command-result", ":adapter"): "No reference workflow calls a certified adapter; " + _ORC_ONLY,
    ("defproc", ":forall"): "A Python procedure is not generic; Python types are concrete at trace time",
    ("defproc", ":where"): "A Python procedure is not generic, so it has no structural constraints",
    ("defproc", ":description"): _RESULT_TEXT,
    ("defproc", ":format-hint"): _RESULT_TEXT,
    ("defproc", ":example"): _RESULT_TEXT,
    ("defprompt", ":description"): _RESULT_TEXT,
    ("defprompt", ":format-hint"): _RESULT_TEXT,
    ("defprompt", ":example"): _RESULT_TEXT,
    ("defun", ":description"): _RESULT_TEXT,
    ("defun", ":format-hint"): _RESULT_TEXT,
    ("defun", ":example"): _RESULT_TEXT,
    ("defworkflow", ":description"): _RESULT_TEXT,
    ("defworkflow", ":format-hint"): _RESULT_TEXT,
    ("defworkflow", ":example"): _RESULT_TEXT,
    ("defworkflow", ":publish"): "No Python source publishes a result variant; " + _ORC_ONLY,
    ("defworkflow", ":as"): "Part of `:publish`, which Python does not write",
    ("defworkflow", ":renderer"): "Part of `:publish`, which Python does not write",
    ("defrecord", ":include"): "A `@record` class lists its fields; schema inclusion has no Python form",
    ("defrecord", ":description"): _FIELD_TEXT,
    ("defrecord", ":format-hint"): _FIELD_TEXT,
    ("defrecord", ":example"): _FIELD_TEXT,
    ("defunion", ":forall"): "A union of `@variant` classes is not generic",
    ("defunion", ":include"): "A `@variant` class lists its fields; schema inclusion has no Python form",
    ("import", ":only"): "Python reaches imported names through the module object `import_orc` returns",
    ("list", ":of"): "The element type comes from the list's place; an empty list in a place without a "
                     "stated type is the compiler's refusal",
    ("provider-result", ":prompt-dependencies"): "Applies only to a prompt extern; a declared prompt takes file "
                                                 "contents through `Doc` fills, and no Python source uses an "
                                                 "extern with dependencies",
    ("provider-result", ":required"): "Part of `:prompt-dependencies`, which Python does not write",
    ("provider-result", ":optional"): "Part of `:prompt-dependencies`, which Python does not write",
    ("provider-result", ":position"): "Part of `:prompt-dependencies`, which Python does not write",
    ("provider-result", ":instruction"): "Part of `:prompt-dependencies`, which Python does not write",
    ("provider-result", ":session-artifact"): "The build refuses it (`closed_program_gap`)",
    ("provider-result", ":context"): "The build refuses it (`closed_program_gap`)",
    ("provider-result", ":capture-context"): "The build refuses it (`closed_program_gap`)",
    ("provider-result", ":portable"): "The value of `:capture-context`, which the build refuses",
}

FIXTURE = '''
from enum import Enum

class Verdict(Enum):
    ACCEPT = "accept"
    REVISE = "revise"

class Report(RelPath, under="reports", must_exist=True): pass
class Output(RelPath, under="output", must_exist=False): pass

@record
class Result:
    ok: bool

@record
class State:
    count: int

@variant
class Ready:
    note: str
    verdict: Verdict

@variant
class Empty: pass

Outcome = Ready | Empty

@prompt(returns=Result)
def inspect(task: Text, rules: Value[list[str]], report: Doc[Report], where: PathOf[Report], out: Out[Output]) -> str:
    return "Inspect {task} {rules} {where} {out}"

external = Prompt.extern("prompts.review", returns=Result)
agent = Provider("review", model="chosen-model", effort="low", timeout_sec=10)
probe = Command("probe", returns=int)

@pure
def arithmetic(value: int, ratio: float) -> bool:
    return all_of([value + 1 > value * 2 - 3, ratio / 2.0 >= -ratio, value // 2 < value % 3,
                   value <= 4, value == 1, value != 2])

@proc(effects=(uses_command(probe),))
def checked(task: str) -> int:
    return probe("python", "probe.py", task, inputs={"task": task})

@workflow
def helper(task: str) -> Result:
    return agent(external(task), timeout_sec=20)

@workflow
def run(task: str, notes: list[str], report: Report, target: Output, limit: int = 3) -> Outcome:
    inspected = agent(inspect(task=task, rules=notes, report=report, where=report, out=target))
    agent(inspect(task=task, rules=notes, report=report, where=report, out=target),
          delivery="two-turn", fork_session=task)
    agent(inspect(task=task, rules=notes, report=report, where=report, out=target),
          delivery="phased", timeout_sec=60, materialization_attempts=2)
    agent(inspect(task=task, rules=notes, report=report, where=report, out=target),
          delivery="composed", continue_session=task)
    second = helper(task)
    counted = checked(task)
    parallel_map(notes, lambda note: probe("python", "probe.py", note), max=2, parallel=2,
                 workspace=lambda note: note)
    asked = ask("Review?", returns=str, timeout_sec=60, show=(report, Report("extra.md")))
    answer = match(asked, ANSWERED=lambda answered: answered.value,
                   CANCELLED=lambda cancelled: cancelled.by, EXPIRED=lambda _: "expired")
    state = loop(state=State(count=counted), max=limit,
                 body=lambda current: when(current.count >= 2, then=lambda: done(current.count),
                                           else_=lambda: cont(State(count=current.count + 1))),
                 on_exhausted=lambda exhausted: exhausted.count)
    flag = all_of(lambda: inspected.ok, lambda: arithmetic(state, 1.5))
    either = any_of(lambda: second.ok & flag, lambda: not_(flag) | flag,
                    lambda: any_of([flag, length(["a", task]) > 1, length(take(notes, 1)) == 0]))
    word = concat(or_else(first(rest(notes)), answer), "!")
    return when(either, then=lambda: Ready(note=word, verdict=Verdict.ACCEPT), else_=lambda: Empty())
'''

_PUBLIC = {head for head in registered_form_heads() if not head.startswith("__")}


def build_fixture(root):
    (root / "external.md").write_text("Review the input")
    _module, generated, request = generate(
        root, FIXTURE, providers={"providers.review": "codex"},
        prompts={"prompts.review": {"asset_file": "external.md"}})
    commands = root / "commands.json"
    commands.write_text(json.dumps({"probe": {"stable_command": ["python", "probe.py"], "closure": ["probe.py"]}}))
    build_closed_program_bundle(replace(request, command_boundaries_path=commands))
    return generated.source_path.read_text(encoding="utf-8")


def written(text):
    """{head: {keyword, ...}} for each public head in `text`, with the registry's keywords found under it."""
    seen = {}

    def visit(node, head):
        if not isinstance(node, ListExpr):
            return
        first = node.items[0] if node.items else None
        if isinstance(first, SymbolAtom) and first.value in _PUBLIC:
            head = first.value
            seen.setdefault(head, set())
        known = set(FORM_TEXT[head].keywords) | set(FORM_TEXT[head].nested_keywords) if head else set()
        for item in node.items:
            if isinstance(item, KeywordAtom) and item.value in known:
                seen[head].add(item.value)
            visit(item, head)

    visit(read_sexpr_text(text, source_path="fixture.orc"), None)
    return seen


def test_every_public_head_is_written_or_listed_with_a_reason():
    assert not set(FORMS_WRITTEN) & set(FORMS_NOT_EXPOSED)
    assert set(FORMS_WRITTEN) | set(FORMS_NOT_EXPOSED) == _PUBLIC, ADVICE
    assert all(FORMS_NOT_EXPOSED.values())


def test_every_keyword_of_a_written_form_is_written_or_listed_with_a_reason():
    registry = {(head, keyword) for head in FORMS_WRITTEN
                for keyword in (*FORM_TEXT[head].keywords, *FORM_TEXT[head].nested_keywords)}
    assert not set(KEYWORDS_WRITTEN) & set(KEYWORDS_NOT_EXPOSED)
    assert set(KEYWORDS_WRITTEN) | set(KEYWORDS_NOT_EXPOSED) == registry, ADVICE
    assert all(KEYWORDS_NOT_EXPOSED.values())


def test_the_fixture_writes_exactly_what_the_tables_say(tmp_path):
    seen = written(build_fixture(tmp_path))
    assert set(seen) == set(FORMS_WRITTEN), ADVICE
    assert {(head, keyword) for head, keywords in seen.items() for keyword in keywords} == set(KEYWORDS_WRITTEN), ADVICE
