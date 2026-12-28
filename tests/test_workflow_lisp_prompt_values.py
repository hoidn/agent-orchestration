"""Task P1 of the staged-workflow authoring plan: a prompt application is a value of type `Prompt[T]`.

Design: `docs/design/workflow_lisp_staged_workflow_authoring.md` §4.1 (prompt values, the head rule, where
`Prompt[...]` may be written) and §4.4 (a provider is a value only as an argument). Nothing consumes a prompt
value yet, so every position outside `:prompt` refuses with `prompt_value_escape`, a call included.

Each program is workflow `run` of module `m` at target 2.41, built in process through the public build with a
provider externs file naming `providers.a` and `providers.b`. Digests named "recorded by the base build" were
read from builds of these sources on an export of `main` at `497853b3` (`git archive`), never on a tree with
this change.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re

import pytest

from orchestrator.contracts.closed_program.program import ClosedProgramInvalid, program_digest
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.workflow_lisp_closed_program_helpers import build_outcome, for_240_pin

SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule m)IMPORTS (export run)
  (defrecord Pair (a Int))
  (defrecord Note (text String))
  (defprompt ask (:fills (q :text)) -> Pair "Answer {q}.")
  (defprompt jot (:fills (q :text)) -> Note "Note {q}.")
  DEFINITIONS
  (defworkflow run ((n Int) (model String)) -> RESULT BODY))
'''
ASK = '(ask :q "x")'
CALL = '(provider-result providers.a :model model :prompt {})'


def build(root: Path, body: str, *definitions: str, result: str = "Int", lib: str | None = None):
    """The public build of `run`; returns the build result, or raises the build's error.

    `lib` is the definitions of a module `lib` beside `m`, exporting each name it defines; `m` imports them."""
    source = SOURCE.replace("DEFINITIONS", "\n  ".join(definitions)).replace("RESULT", result).replace("BODY", body)
    source = source.replace("IMPORTS", "" if lib is None else f" (import lib :as lib :only ({' '.join(_defined(lib))}))")
    if lib is not None:
        (root / "lib.orc").write_text(f'(workflow-lisp (:language "0.1") (:target-dsl "2.41")\n  (defmodule lib) '
                                      f"(export {' '.join(_defined(lib))})\n  {lib})\n", encoding="utf-8")
    (root / "m.orc").write_text(source, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.a": "codex", "providers.b": "codex"}))
    return build_closed_program_bundle(FrontendBuildRequest(
        source_path=root / "m.orc", source_roots=(root,), entry_workflow="m::run",
        provider_externs_path=root / "providers.json", workspace_root=root))


def _defined(definitions: str) -> list[str]:
    return re.findall(r"\((?:defrecord|defunion|defproc) ([^\s)]+)", definitions)


def outcome(root: Path, body: str, *definitions: str, result: str = "Int", lib: str | None = None) -> tuple:
    """`("builds", digest)`, `("refused", codes...)` or the crash of a `compiler_defect`."""
    built = []
    seen = build_outcome(lambda: built.append(build(root, body, *definitions, result=result, lib=lib)))
    return ("builds", built[0].program.digest) if built else seen


def refusal(root: Path, body: str, *definitions: str, result: str = "Int") -> str:
    """The message of the one diagnostic a refused build gives."""
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(root, body, *definitions, result=result)
    (diagnostic,) = stopped.value.diagnostics
    return diagnostic.message


# ---------------------------------------------------------------------------------------------
# The head rule keeps the meaning of every program that compiles today (design §4.1, §11).

SHARED_NAME = {
    "a let* binding named like the prompt, used in :prompt": (
        "Pair", f"(let* ((ask 1)) {CALL.format(ASK)})", (),
        "sha256:fad5c355321570ddb5a18f0f22e06a4ab5c081ba0193d0779118b85fc8dc4548"),
    "the binding's value a provider call": (
        "Pair", f'(let* ((ask {CALL.format(ASK)})) {CALL.format("(ask :q " + chr(34) + "y" + chr(34) + ")")})', (),
        "sha256:bb0893ed9c696affabc5307ac40f92f09b459f6946df9fb3f50536fab11c738f"),
    "a procedure named like the prompt, both used": (
        "Int", f'(let* ((r {CALL.format(ASK)})) (ask "z"))', ("(defproc ask ((q String)) -> Int 1)",),
        "sha256:2270fdc18a5143e29250140b6b3a8898518566069fd13ef1bc8aaaa60ec7ea1c"),
    "a prompt without slots": (
        "Pair", CALL.format("(nil0)"), ('(defprompt nil0 (:fills) -> Pair "Say nothing.")',),
        "sha256:2aed33a00046f31a227fb1ac4796101d860016e214236bd9d219b6c68f2421cf"),
    "a prompt without slots named like a procedure, both used": (
        "Int", f'(let* ((p {CALL.format("(nil0)")})) (nil0))',
        ('(defprompt nil0 (:fills) -> Pair "Say nothing.")', "(defproc nil0 () -> Int 7)"),
        "sha256:7f9618c4c4a6e44bb45c60a6459148aed5f34a876226719433274b2276a5ad51"),
    "a prompt named like a form (record), both used": (
        "Pair", f'(let* ((r (record Pair :a 1))) {CALL.format("(record :q " + chr(34) + "x" + chr(34) + ")")})',
        ('(defprompt record (:fills (q :text)) -> Pair "R {q}.")',),
        "sha256:31c6131c49f643bc1ac82a6ffeb5b73e096490921b0e72aea32c52cc797d349a"),
    "a prompt named like an operator (list/length), both used": (
        "Int", f'(let* ((r {CALL.format("(list/length :q " + chr(34) + "x" + chr(34) + ")")})) (list/length (list 1 2)))',
        ('(defprompt list/length (:fills (q :text)) -> Pair "R {q}.")',),
        "sha256:b05d44585f47ae0f9db433f1e55c1da3a32f08a77c2ce6ecfaade2d78c05788f"),
}


@pytest.mark.parametrize("case", sorted(SHARED_NAME))
def test_programs_whose_prompt_shares_a_name_keep_their_digests(tmp_path, case):
    result, body, definitions, recorded = SHARED_NAME[case]

    assert for_240_pin(build(tmp_path, body, *definitions, result=result).program).digest == recorded


# ---------------------------------------------------------------------------------------------
# The type of a prompt application, and the positions where a prompt value refuses.

@pytest.mark.parametrize(("application", "type_name"), [(ASK, "Prompt[Pair]"), ('(jot :q "x")', "Prompt[Note]")])
def test_prompt_application_has_type_prompt_of_its_result(tmp_path, application, type_name):
    """The refusal names the type of the value it refuses."""
    assert f"`{type_name}`" in refusal(tmp_path, f"(let* ((p {application})) n)")


def test_prompt_application_types_its_fills_before_it_refuses(tmp_path):
    assert outcome(tmp_path, "(let* ((p (ask :q n))) n)") == ("refused", "prompt_slot_type_mismatch")


TAKE = "(defproc take ((p Prompt[Pair]) (k Int)) -> Int k)"
VALUE_POSITIONS = {
    "a let* binding": (f"(let* ((p {ASK})) n)", ()),
    "a bind-proc argument": (f"(let* ((f (bind-proc (proc-ref add) :k {ASK}))) (f n))",
                             ("(defproc add ((k Int) (m Int)) -> Int (+ k m))",)),
    "a record field": (f"(let* ((r (record Pair :a {ASK}))) n)", ()),
    "a list element": (f"(list/length (list {ASK}))", ()),
    "loop state": (f"(loop/recur ((s {ASK})) :max 1 :on-exhausted n (done n))", ()),
    "an if value": (f"(let* ((p (if (> n 0) {ASK} {ASK}))) n)", ()),
    "a match value": (f"(let* ((p (match (variant V A :k 1) ((A a) {ASK}) ((B b) {ASK})))) n)",
                      ("(defunion V (A (k Int)) (B (j Int)))",)),
    "a procedure result": ("(f n)", (f"(defproc f ((k Int)) -> Int {ASK})",)),
    "a defun argument": (f"(g {ASK})", ("(defun g ((x Int)) -> Int x)",)),
    "a defun body": ("(g n)", (f"(defun g ((x Int)) -> Int (let* ((p {ASK})) x))",)),
    "a workflow input": (f"(call inner :x {ASK})", ("(defworkflow inner ((x Int)) -> Int x)",)),
    "a workflow result": (ASK, ()),
    "a procedure parameter used as a value": ("n", ("(defproc f ((p Prompt[Pair])) -> Int (let* ((q p)) 1))",)),
}


@pytest.mark.parametrize("position", sorted(VALUE_POSITIONS))
def test_prompt_value_positions_refuse(tmp_path, position):
    body, definitions = VALUE_POSITIONS[position]
    result = "Pair" if position == "a workflow result" else "Int"

    assert outcome(tmp_path, body, *definitions, result=result) == ("refused", "prompt_value_escape")


TYPE_POSITIONS = {
    "a record field": "(defrecord H (p Prompt[Pair]))",
    "a union field": "(defunion U (A (p Prompt[Pair])) (B (k Int)))",
    "List[Prompt[X]]": "(defproc f ((ps List[Prompt[Pair]])) -> Int 1)",
    "Optional[Prompt[X]]": "(defproc f ((p Optional[Prompt[Pair]])) -> Int 1)",
    "a workflow parameter": "(defworkflow w ((p Prompt[Pair])) -> Int 1)",
    "a defun parameter": "(defun g ((p Prompt[Pair])) -> Int 1)",
    "a result type": "(defproc f ((k Int)) -> Prompt[Pair] 1)",
    "inside ProcRef[...]": "(defproc f ((g ProcRef[Prompt[Pair] -> Int])) -> Int 1)",
}


@pytest.mark.parametrize("position", sorted(TYPE_POSITIONS))
def test_prompt_type_is_a_parameter_type_only(tmp_path, position):
    assert outcome(tmp_path, "n", TYPE_POSITIONS[position]) == ("refused", "prompt_value_escape")


def test_prompt_type_of_a_let_proc_local_parameter_refuses(tmp_path):
    body = "(let-proc ((h ((p Prompt[Pair])) -> Int 1)) (h n))"

    assert outcome(tmp_path, body) == ("refused", "prompt_value_escape")


def test_prompt_type_of_a_procedure_parameter_builds_the_program_without_it(tmp_path):
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()

    assert outcome(tmp_path / "with", "n", TAKE) == outcome(tmp_path / "without", "n")


# ---------------------------------------------------------------------------------------------
# A provider is a value only as the provider of a call (design §4.4, defect D7).

PROVIDER_VALUES = {
    "a let* binding": ("(let* ((p providers.a)) n)", ()),
    "a record field": ("(let* ((h (record H :p providers.a))) n)", ("(defrecord H (p Provider))",)),
    "an if value": ("(let* ((p (if (> n 0) providers.a providers.b))) n)", ()),
    "a procedure result": ("(let* ((p (f))) n)", ("(defproc f () -> Provider providers.a)",)),
}


@pytest.mark.parametrize("position", sorted(PROVIDER_VALUES))
def test_provider_used_as_a_value_refuses_with_one_diagnostic(tmp_path, position):
    """In reached code. The base build gives `compiler_defect` for each (`KeyError` in
    `wcc/elaborate.py:_infer_expr_type`)."""
    body, definitions = PROVIDER_VALUES[position]

    assert outcome(tmp_path, body, *definitions) == ("refused", "prompt_value_escape")


# The provider stands alone on its line; the refusal is located at that line, in the file that holds it.
PROVIDER_PLACES = {
    "directly in the workflow": ("m.orc", "(let* ((p\n      providers.a)) n)", (), None),
    "in a procedure the workflow calls": ("m.orc", "(f n)", ("(defproc f ((k Int)) -> Int\n    (let* ((p\n      providers.b)) k))",), None),
    "in a procedure of an imported module": ("lib.orc", "(g n)", (), "(defproc g ((k Int)) -> Int\n    (let* ((p\n      providers.a)) k))"),
}


def _provider_line(path: Path) -> int:
    (line,) = [number for number, text in enumerate(path.read_text().splitlines(), 1) if text.strip().startswith("providers.")]
    return line


@pytest.mark.parametrize("place", sorted(PROVIDER_PLACES))
def test_provider_used_as_a_value_is_refused_at_its_own_line(tmp_path, place):
    file_name, body, definitions, lib = PROVIDER_PLACES[place]
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, body, *definitions, lib=lib)
    (diagnostic,) = stopped.value.diagnostics

    assert (Path(diagnostic.span.start.path).name, diagnostic.span.start.line) == (file_name, _provider_line(tmp_path / file_name))


def _with_binder_named_like_a_provider(source: str) -> str:
    renamed = re.sub(r"(?<![\w.\-])u(?![\w\-])", "providers.a", source)
    if renamed == source:
        raise ValueError("the defect record's row no longer binds `u`")
    return renamed


@pytest.mark.parametrize("row", ["D7", "D7-hoisted"])
def test_a_defect_on_a_binder_named_like_a_provider_is_not_refused_as_a_provider(tmp_path, row):
    """The defect record's row (a loop binder out of scope) with that binder spelled `providers.a`, the extern
    declared: no provider is used as a value. On the base it is D7's `compiler_defect`; whatever D7 becomes,
    it is not refused as a provider (it builds, or stops with one diagnostic of another code)."""
    from tests.test_workflow_lisp_defect_backlog import ROWS, _install

    path = _install(tmp_path, {"m.orc": _with_binder_named_like_a_provider(ROWS[row].source)})
    (tmp_path / "providers.json").write_text(json.dumps({"providers.a": "codex"}))
    seen = build_outcome(lambda: build_closed_program_bundle(FrontendBuildRequest(
        source_path=path, source_roots=(tmp_path,), entry_workflow="m::run", workspace_root=tmp_path,
        command_boundaries_path=tmp_path / "commands.json", provider_externs_path=tmp_path / "providers.json")))

    codes = {"builds": (), "crash": ("compiler_defect",), "refused": seen[1:]}.get(seen[0], seen)

    assert len(codes) <= 1 and "prompt_value_escape" not in codes


def test_provider_used_as_a_value_beside_an_unreached_parameter_named_like_it_refuses(tmp_path):
    """Review of P1 (2026-11-29): the refusal reads what typecheck resolved the name to, not every binder of the
    program, so a parameter spelled like the extern in a definition the entry does not reach changes nothing."""
    body, definitions = "(let* ((p providers.a)) n)", ("(defproc z ((providers.a Int)) -> Int 1)",)

    assert outcome(tmp_path, body, *definitions) == ("refused", "prompt_value_escape")


SHADOWS_PROVIDER = {
    "a let* binding": ("(let* ((providers.a 1)) providers.a)", (), "sha256:061d33e31ce4586cc32b2f5d22001309f8e77417707c859cf897c374a091e54f"),
    "a let* binding in a procedure": ("(f 1)", ("(defproc f ((k Int)) -> Int (let* ((providers.a k)) providers.a))",),
                                      "sha256:a72a552c03e37b2cc75dacfe6a96b98d324bb2e7b2252118000e5bc2ad956944"),
}


@pytest.mark.parametrize("position", sorted(SHADOWS_PROVIDER))
def test_binding_named_like_a_provider_keeps_its_digest(tmp_path, position):
    """A name bound over a provider extern's name is that binding, not the provider (recorded by the base build)."""
    body, definitions, recorded = SHADOWS_PROVIDER[position]

    assert for_240_pin(build(tmp_path, body, *definitions).program).digest == recorded


TAKE_PROVIDER = "(defproc take ((w Provider) (k Int)) -> Int k)"
BIND = "(bind-proc (proc-ref take) :w providers.a)"
UNCALLED_BIND_PROC = {
    "a let* binding": (f"(let* ((f {BIND})) n)", (TAKE_PROVIDER,), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "an alias of it": (f"(let* ((f {BIND}) (g f)) n)", (TAKE_PROVIDER,), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "inside a reached procedure": ("(f n)", (TAKE_PROVIDER, f"(defproc f ((k Int)) -> Int (let* ((g {BIND})) k))"), None,
                                   "sha256:f3e85f5e4f834968add31aff4dc577724846a0e4b8ffef6ddaea1d6d8f0566f8"),
    "an if branch": (f"(if (> n 0) (let* ((f {BIND})) n) 0)", (TAKE_PROVIDER,), None, "sha256:fc359258b0fe46e139218ef99484a503c775fc1b0dd60fb31b114fb1eb0c2213"),
    "a map body": (f"(list/length (list/map ((x (list 1 2))) (let* ((f {BIND})) x)))", (TAKE_PROVIDER,), None, "sha256:dadf68606c17a1152f3e1bce42ce8315f85af9e748b72ad9783db10247c5a670"),
    "a loop body": (f"(loop/recur ((s 0)) :max 1 :on-exhausted n (let* ((f {BIND})) (done s)))", (TAKE_PROVIDER,), None,
                    "sha256:69e24e7b37cc2c08f31d9678a7bde00bd057fcae516ee9964f1443de6ce42836"),
    "over a let-proc local": ("(let-proc ((h ((w Provider) (k Int)) -> Int k)) "
                              "(let* ((g (bind-proc (proc-ref h) :w providers.a))) n))", (), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "beside a proc-ref": (f"(let* ((g {BIND}) (r (proc-ref take))) n)", (TAKE_PROVIDER,), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a macro expansion": ("(mk n)", (TAKE_PROVIDER, f"(defmacro mk (x) (let* ((f {BIND})) x))"), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "over an imported procedure": ("(let* ((f (bind-proc (proc-ref lib.take) :w providers.a))) n)", (), TAKE_PROVIDER,
                                   "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a provider chosen by if inside the argument": (
        "(let* ((f (bind-proc (proc-ref take) :w (if (> n 0) providers.a providers.b)))) n)", (TAKE_PROVIDER,), None,
        "sha256:b1a55001d85fe2f7b0dcba0c7d39f45302f98a712836589209bfab32c7764b31"),
    "a provider in a record inside the argument": (
        "(let* ((f (bind-proc (proc-ref tk) :h (record H :p providers.a)))) n)",
        ("(defrecord H (p Provider))", "(defproc tk ((h H) (k Int)) -> Int k)"), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a procedure returning a provider as the argument": (
        "(let* ((f (bind-proc (proc-ref take) :w (pick)))) n)",
        (TAKE_PROVIDER, "(defproc pick () -> Provider providers.a)"), None, "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
}


@pytest.mark.parametrize("position", sorted(UNCALLED_BIND_PROC))
def test_bind_proc_over_a_provider_that_is_not_called_keeps_its_digest(tmp_path, position):
    """A `bind-proc` argument is not a refused position (design §4.4); recorded by the base build."""
    body, definitions, lib, recorded = UNCALLED_BIND_PROC[position]

    assert for_240_pin(build(tmp_path, body, *definitions, lib=lib).program).digest == recorded


# A type the author declares, or imports, under the name `Prompt` or `Provider` keeps its meaning.
USER_PROMPT = "(defunion Prompt :forall (T) (SOME (value T)) (NONE (none Int)))"
OPEN = "(match p ((SOME s) s.value) ((NONE x) 0))"
DECLARED_PROMPT = {
    "a record field": ("n", (USER_PROMPT, "(defrecord H (p Prompt[Int]))"), "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a let* value": (f"(let* ((p (variant Prompt[Int] SOME :value n))) {OPEN})", (USER_PROMPT,), "sha256:014728386301059deac8f4e74a60d6ac3c21d6ca0474c589661d6da6a7371104"),
    "a result type": ("(match (f n) ((SOME s) s.value) ((NONE x) 0))",
                      (USER_PROMPT, "(defproc f ((k Int)) -> Prompt[Int] (variant Prompt[Int] SOME :value k))"),
                      "sha256:c18f857cad03539c2ca9a8f5826c4c118c07c7797fd550b68b918e3d3080e599"),
    "a workflow parameter": ("n", (USER_PROMPT, "(defworkflow w ((p Prompt[Int])) -> Int 1)"), "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a procedure parameter it uses": ("(f (variant Prompt[Int] SOME :value n))",
                                      (USER_PROMPT, f"(defproc f ((p Prompt[Int])) -> Int {OPEN})"), "sha256:a6aad26bc7d7a421f7ad3b38bc444531102839b5872e6fd393e3b2225662334b"),
    "a list item": ("n", (USER_PROMPT, "(defrecord H (ps List[Prompt[Int]]))"), "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
}


def test_a_type_parameter_named_prompt_keeps_the_base_refusal(tmp_path):
    """Under `:forall (Prompt)` the name is the type parameter, which takes no argument, as on the base."""
    definition = "(defproc f :forall (Prompt) ((x Prompt) (p Prompt[Pair])) -> Int 1)"

    assert outcome(tmp_path, "n", definition) == ("refused", "generic_union_not_generic")


@pytest.mark.parametrize("position", sorted(DECLARED_PROMPT))
def test_a_union_declared_as_prompt_keeps_its_digest(tmp_path, position):
    """`Prompt[...]` is the built-in type only where no declared or imported type has the name (recorded by the
    base build)."""
    body, definitions, recorded = DECLARED_PROMPT[position]

    assert for_240_pin(build(tmp_path, body, *definitions).program).digest == recorded


IMPORTED_PROMPT = {
    "a record field": ("n", ("(defrecord H (p Prompt[Int]))",)),
    "a procedure parameter it uses": ("(f (variant Prompt[Int] SOME :value n))",
                                      (f"(defproc f ((p Prompt[Int])) -> Int {OPEN})",)),
    "a procedure parameter it does not use": ("n", ("(defproc f ((p Prompt[Int])) -> Int 1)",)),
}


@pytest.mark.parametrize("position", sorted(IMPORTED_PROMPT))
def test_an_imported_union_named_prompt_keeps_the_base_refusal(tmp_path, position):
    """The prelude's `Prompt` shadows an imported one, so the base refuses these with `generic_union_not_generic`;
    the built-in `Prompt[...]` does not take them over."""
    body, definitions = IMPORTED_PROMPT[position]

    assert outcome(tmp_path, body, *definitions, lib=USER_PROMPT) == ("refused", "generic_union_not_generic")


USER_PROVIDER = {
    "a record field": ("n", ("(defrecord Provider (a Int))", "(defrecord H (p Provider))"), "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"),
    "a record as parameter and result": ("(let* ((r (f (record Provider :a n)))) r.a)",
                                         ("(defrecord Provider (a Int))", "(defproc f ((w Provider)) -> Provider w)"),
                                         "sha256:a14bdac276aea1f7decd3d19845a9df61f8079b664245af4e8c88e1720ab97d0"),
    "a union as parameter and result": ("(match (f (variant Provider ONE :a n)) ((ONE o) o.a) ((TWO t) t.b))",
                                        ("(defunion Provider (ONE (a Int)) (TWO (b Int)))",
                                         "(defproc f ((w Provider)) -> Provider w)"), "sha256:2df6ebd3b8cf077f81690b1e17387c97fb36763a05cf8133509377fe62d107e0"),
}


@pytest.mark.parametrize("position", sorted(USER_PROVIDER))
def test_a_type_declared_as_provider_keeps_its_digest(tmp_path, position):
    """Recorded by the base build; the provider check reads extern names, not the type name."""
    body, definitions, recorded = USER_PROVIDER[position]

    assert for_240_pin(build(tmp_path, body, *definitions).program).digest == recorded


UNREACHED_PROVIDER = "sha256:4c5fbebc34adead3e9e5abdfc4ff7f0b6e4700aba45a5604fecae6c4e235e738"
NAMES_PROVIDER = {
    "a record field": "(defrecord H (p Provider))",
    "a list item": "(defrecord H (ps List[Provider]))",
    "a defun parameter": "(defun g ((p Provider)) -> Int 1)",
    "a result type": "(defproc f ((k Int)) -> Provider providers.a)",
    "a ProcRef type": "(defproc f ((g ProcRef[Provider -> Int])) -> Int 1)",
    "a defproc parameter": "(defproc f ((p Provider)) -> Int 1)",
    "a provider bound by let* in an unreached procedure": "(defproc f () -> Int (let* ((p providers.a)) 1))",
}


@pytest.mark.parametrize("position", sorted(NAMES_PROVIDER))
def test_unreached_definition_that_names_provider_keeps_its_digest(tmp_path, position):
    assert for_240_pin(build(tmp_path, "n", NAMES_PROVIDER[position]).program).digest == UNREACHED_PROVIDER


# ---------------------------------------------------------------------------------------------
# What stays refused: a partial application, a prompt named as a value, a reference to a prompt.

STAYS_REFUSED = {
    "a partial application": ("(let* ((p (ask))) n)", "Int", "prompt_slot_undischarged"),
    "a partial application in :prompt": (CALL.format("(ask)"), "Pair", "prompt_slot_undischarged"),
    "a bare prompt name in :prompt": (CALL.format("ask"), "Pair", "prompt_partial_application_unsupported"),
    "a bare prompt name as a value": ("(let* ((p ask)) n)", "Int", "name_unknown"),
    "proc-ref of a prompt": ("(let* ((r (proc-ref ask))) n)", "Int", "proc_ref_unknown"),
    "bind-proc over a prompt": ('(let* ((r (bind-proc (proc-ref ask) :q "x"))) n)', "Int", "proc_ref_unknown"),
}


@pytest.mark.parametrize("case", sorted(STAYS_REFUSED))
def test_partial_application_and_proc_ref_of_a_prompt_stay_refused(tmp_path, case):
    body, result, code = STAYS_REFUSED[case]

    assert outcome(tmp_path, body, result=result) == ("refused", code)


# ---------------------------------------------------------------------------------------------
# Pins for Task P2 (review of P1, 2026-11-29). A phased call and a `request-input` question take a prompt
# application written in place (design §4.1, "Unchanged"): a `Prompt[T]` parameter there refuses, whether the
# procedure is reached or not and whether a call passes it a prompt value.

PHASED = ("(defproc ph ((p Prompt[Pair])) -> Pair\n"
          "    (provider-result providers.a :prompt p :delivery :phased :timeout-sec 60))")
QUESTION = "(defproc qu ((p Prompt[Pair])) -> Int (let* ((r (request-input p :returns String))) 1))"
IN_PLACE_ONLY = {
    "a phased call, unreached": ("n", PHASED, "provider_phased_delivery_policy_invalid"),
    "a phased call, passed a prompt value": ('(let* ((r (ph (ask :q "x")))) r.a)', PHASED,
                                             "provider_phased_delivery_policy_invalid"),
    "a request-input question, unreached": ("n", QUESTION, "prompt_value_escape"),
    "a request-input question, passed a prompt value": ('(qu (ask :q "x"))', QUESTION, "prompt_value_escape"),
}


@pytest.mark.parametrize("case", sorted(IN_PLACE_ONLY))
def test_prompt_parameter_where_only_an_application_in_place_is_taken_refuses(tmp_path, case):
    body, definition, code = IN_PLACE_ONLY[case]

    assert outcome(tmp_path, body, definition) == ("refused", code)


@pytest.mark.parametrize("body", ["n", '(qu (ask :q "x"))'])
def test_prompt_parameter_as_a_question_is_refused_at_the_name(tmp_path, body):
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, body, QUESTION)
    (diagnostic,) = stopped.value.diagnostics
    lines = (tmp_path / "m.orc").read_text().splitlines()
    (line,) = [number for number, text in enumerate(lines, 1) if "(request-input p " in text]
    column = lines[line - 1].index("(request-input p ") + len("(request-input ") + 1

    assert (diagnostic.span.start.line, diagnostic.span.start.column) == (line, column)


PICK = ("(defunion V (A (k Int)) (B (j Int)))", "(defproc pick ((p Prompt[Pair])) -> V (variant V A :k 1))")


def test_prompt_value_passed_in_a_match_subject_builds(tmp_path):
    """P1 refused it (`prompt_value_escape`), as every prompt argument; P2 makes the call legal, and the subject
    lowers as the specialization's call."""
    body = '(match (pick (ask :q "x")) ((A a) a.k) ((B b) b.j))'

    assert outcome(tmp_path, body, *PICK)[0] == "builds"


# ---------------------------------------------------------------------------------------------
# Task P2: `Prompt[T]` and `Provider` parameters are compile-time parameters (design §4.2). A call of a procedure
# with such parameters builds one checked procedure per wrapper, type arguments, prompt declaration and provider
# extern, in the wrapper's module; its parameters are the wrapper's value parameters and one per fill.

WRAP = ("(defproc wrap :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T\n"
        "    (provider-result who :model model :prompt prompt))")
TELL = '(defprompt tell (:fills (q :text) (r :text)) -> Pair "Tell {q} and {r}.")'


def wrapped(prompt: str, provider: str = "providers.a") -> str:
    return f"(lib.wrap {provider} model {prompt})"


def specializations(built, module: str = "lib") -> dict[str, list]:
    """The checked procedures of `module`, by declared name: their parameter names."""
    definitions = built.program.tree["definitions"].values()
    return {each["key"][2]: [name for name, _type in each["params"]]
            for each in definitions if each["key"][:2] == [module, "procedure"]}


def test_wrapper_called_with_three_prompts_builds_three_specializations(tmp_path):
    jot, tell = wrapped('(jot :q "y")'), wrapped('(tell :q model :r "z")')
    body = f"(let* ((a {wrapped(ASK)}) (b {jot}) (c {tell})) (+ a.a c.a))"
    built = build(tmp_path, body, TELL, lib=WRAP)

    assert sorted(len(params) for params in specializations(built).values()) == [2, 2, 3]
    assert {params[0] for params in specializations(built).values()} == {"model"}


def test_two_prompts_with_equal_slots_get_two_specializations(tmp_path):
    twin, TWIN = '(defprompt twin (:fills (q :text)) -> Pair "Twin {q}.")', '(twin :q "x")'
    body = f"(let* ((a {wrapped(ASK)}) (b {wrapped(TWIN)})) (+ a.a b.a))"

    assert len(specializations(build(tmp_path, body, twin, lib=WRAP))) == 2


def test_one_prompt_asked_of_two_externs_gets_two_specializations(tmp_path):
    body = f"(let* ((a {wrapped(ASK)}) (b {wrapped(ASK, 'providers.b')})) (+ a.a b.a))"

    assert len(specializations(build(tmp_path, body, lib=WRAP))) == 2


def test_specialization_name_carries_the_prompt_and_the_extern(tmp_path):
    body = f"(let* ((a {wrapped(ASK)}) (b {wrapped(ASK, 'providers.b')})) (+ a.a b.a))"

    assert set(specializations(build(tmp_path, body, lib=WRAP))) == {
        "wrap<m::ask@providers.a>", "wrap<m::ask@providers.b>"}


def _performs(built) -> list[dict]:
    """The provider nodes of the checked program, wherever they stand."""
    found, stack = [], [built.program.tree]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            found += [node] if node.get("class") == "provider" else []
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def test_wrapper_imported_from_another_module_holds_the_callers_prompt(tmp_path):
    """The specialization is the wrapper module's definition; its provider node holds the template and the
    provider of the call written in place in the caller's module."""
    (tmp_path / "wrapped").mkdir()
    (tmp_path / "in-place").mkdir()
    through = _performs(build(tmp_path / "wrapped", wrapped(ASK), result="Pair", lib=WRAP))
    in_place = _performs(build(tmp_path / "in-place", CALL.format(ASK), result="Pair"))

    assert [(each["prompt"]["template"], each["provider"]) for each in through] == [
        (each["prompt"]["template"], each["provider"]) for each in in_place]


OUTER = ("(defproc outer :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T\n"
         "    (wrap who model prompt))")


def test_prompt_parameter_forwarded_to_another_wrapper(tmp_path):
    built = build(tmp_path, f"(lib.outer providers.a model {ASK})", result="Pair", lib=f"{WRAP}\n  {OUTER}")

    assert set(specializations(built)) == {"outer<m::ask@providers.a>", "wrap<m::ask@providers.a>"}


ASK_PAIR = ("(defproc ask-pair ((who Provider) (model String) (prompt Prompt[Pair])) -> Pair\n"
            "    (provider-result who :model model :prompt prompt))")


def test_non_generic_wrapper_with_a_prompt_parameter(tmp_path):
    body = f"(let* ((a (ask-pair providers.a model {ASK})) (b (ask-pair providers.b model {ASK}))) (+ a.a b.a))"

    assert set(specializations(build(tmp_path, body, ASK_PAIR), module="m")) == {
        "ask-pair<m::ask@providers.a>", "ask-pair<m::ask@providers.b>"}


NOT_A_PROVIDER = {
    "a String": wrapped(ASK, '"providers.a"'),
    "a let* alias": f"(let* ((p providers.a)) {wrapped(ASK, 'p')})",
    "an if": wrapped(ASK, "(if (> n 0) providers.a providers.b)"),
}


@pytest.mark.parametrize("argument", sorted(NOT_A_PROVIDER))
def test_provider_argument_is_an_extern_name_or_a_forwarded_parameter(tmp_path, argument):
    assert outcome(tmp_path, NOT_A_PROVIDER[argument], result="Pair", lib=WRAP) == ("refused", "prompt_value_escape")


def test_provider_parameter_used_as_a_value_in_a_called_wrapper_refuses(tmp_path):
    keeps = "(defproc keeps ((who Provider) (p Prompt[Pair])) -> Pair (let* ((w who)) (provider-result who :prompt p)))"

    assert outcome(tmp_path, f"(keeps providers.a {ASK})", keeps, result="Pair") == ("refused", "prompt_value_escape")


def test_wrapper_with_two_prompt_parameters_names_both_in_parameter_order(tmp_path):
    two = ("(defproc two ((who Provider) (p Prompt[Pair]) (q Prompt[Note])) -> Pair\n"
           "    (let* ((n (provider-result who :prompt q))) (provider-result who :prompt p)))")
    built = build(tmp_path, f"(two providers.a {ASK} (jot :q model))", two, result="Pair")

    assert set(specializations(built, module="m")) == {"two<m::ask,m::jot@providers.a>"}


# ---------------------------------------------------------------------------------------------
# Review of P2 (2026-11-29).

V_UNION, V_PROMPT = "(defunion V (A (k Int)) (B (j Int)))", '(defprompt pv (:fills (q :text)) -> V "V {q}.")'
MATCHES_ITS_CALL = {
    "a Prompt parameter": ('(wm (pv :q "x") model)', "(defproc wm ((p Prompt[V]) (model String)) -> Int\n"
                           "    (match (provider-result providers.a :model model :prompt p) ((A a) a.k) ((B b) b.j)))"),
    "a Provider and a Prompt parameter": (
        '(wm providers.b model (pv :q "x"))', "(defproc wm ((w Provider) (model String) (p Prompt[V])) -> Int\n"
        "    (match (provider-result w :model model :prompt p) ((A a) a.k) ((B b) b.j)))"),
}


@pytest.mark.parametrize("shape", sorted(MATCHES_ITS_CALL))
def test_wrapper_that_matches_on_its_own_provider_call_builds(tmp_path, shape):
    body, wrapper = MATCHES_ITS_CALL[shape]

    assert outcome(tmp_path, body, V_UNION, V_PROMPT, wrapper)[0] == "builds"


WRAP_KEEPS = "(defproc wrapx ((w Provider)) -> Int (let* ((x w)) 1))"
WRAP_TAKES = "(defproc wrap2 ((w Provider) (k Int)) -> Int k)"
# Ruling 3 of the coordinator: what the base `d81f36da` builds keeps building; a provider used as a value is
# refused by the lowering, in code the entry reaches. Each case: its definitions and the call, reached by `run`
# or written in a procedure `u` that nothing calls.
PROVIDER_VALUE_THROUGH_A_CALL = {
    "a Provider parameter used as a value": ((WRAP_KEEPS,), "(wrapx providers.a)"),
    "an if as a Provider argument": ((WRAP_TAKES,), "(wrap2 (if (> k 0) providers.a providers.b) 1)"),
    "a let* alias as a Provider argument": ((WRAP_TAKES,), "(let* ((p providers.a)) (wrap2 p 1))"),
}


@pytest.mark.parametrize("case", sorted(PROVIDER_VALUE_THROUGH_A_CALL))
def test_provider_value_through_a_call_builds_where_unreached(tmp_path, case):
    """Recorded by the base build: the definitions the entry does not reach leave the program as without them."""
    definitions, call = PROVIDER_VALUE_THROUGH_A_CALL[case]

    program = build(tmp_path, "n", *definitions, f"(defproc u ((k Int)) -> Int {call})").program
    assert for_240_pin(program).digest == UNREACHED_PROVIDER


@pytest.mark.parametrize("case", sorted(PROVIDER_VALUE_THROUGH_A_CALL))
def test_provider_value_through_a_call_refuses_where_reached(tmp_path, case):
    definitions, call = PROVIDER_VALUE_THROUGH_A_CALL[case]

    assert outcome(tmp_path, "(u n)", *definitions, f"(defproc u ((k Int)) -> Int {call})") == (
        "refused", "prompt_value_escape")


AUTHORED_SUBJECT = {
    "a let*": "(match (let* ((p providers.a)) (variant V A :k 1)) ((A a) a.k) ((B b) b.j))",
    "a let* under an if": ("(match (if (> n 0) (let* ((p providers.a)) (variant V A :k 1)) (variant V B :j 2))"
                           " ((A a) a.k) ((B b) b.j))"),
}


@pytest.mark.parametrize("subject", sorted(AUTHORED_SUBJECT))
def test_provider_bound_in_a_match_subject_refuses(tmp_path, subject):
    """`prompt_value_escape` on the base `d81f36da`; the subject is lowered as written."""
    assert outcome(tmp_path, AUTHORED_SUBJECT[subject], V_UNION) == ("refused", "prompt_value_escape")


def test_effect_ceiling_refusal_through_a_wrapper_names_the_specialization_as_declared(tmp_path):
    wrapper = ("(defproc wrap ((who Provider) (model String) (prompt Prompt[Pair])) -> Pair :effects ()\n"
               "    (provider-result who :model model :prompt prompt))")
    message = refusal(tmp_path, f"(wrap providers.a model {ASK})", wrapper, result="Pair")

    assert ("`m::wrap<m::ask@providers.a>`" in message, "%" in message) == (True, False)


# Carried to P3 by the reviews of P2: a diagnostic names a specialization as declared, never by its internal name.
NAMES_THE_SPECIALIZATION = {
    "proc_lowering_cycle": (f"(rw providers.a {ASK} model)", "Pair",
                            "(defproc rw ((w Provider) (p Prompt[Pair]) (model String)) -> Pair (rw w p model))"),
}
# `procedure_return_type_invalid` named the specialization by its internal name when an authored parameter was
# spelled like a fill parameter (the fill's `String` was read for the authored `Int`). The review of P3 (finding
# 3) made those names unwritable, so the program builds; the message keeps `shown_name` for any other route.
SPELLED_LIKE_A_FILL = ("(defproc w2 ((who Provider) (p Prompt[Pair]) (%prompt__1__0 Int)) -> Int\n"
                       "    (let* ((r (provider-result who :prompt p))) %prompt__1__0))")


def test_an_authored_parameter_spelled_like_a_fill_parameter_is_its_own(tmp_path):
    assert outcome(tmp_path, f"(w2 providers.a {ASK} 1)", SPELLED_LIKE_A_FILL)[0] == "builds"


@pytest.mark.parametrize("code", sorted(NAMES_THE_SPECIALIZATION))
def test_diagnostic_names_a_specialization_as_declared(tmp_path, code):
    body, result, definition = NAMES_THE_SPECIALIZATION[code]
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, body, definition, result=result)
    (diagnostic,) = stopped.value.diagnostics
    declared = re.search(r"`m::\w+<m::ask@providers\.a>`", diagnostic.message)

    assert (diagnostic.code, declared is not None, "%" in diagnostic.message) == (code, True, False), (
        diagnostic.message)


def test_agent_can_be_called_with_a_typed_prompt(tmp_path):
    body = f'(let* ((reviewer (agent providers.a))) (reviewer {ASK}))'

    assert outcome(tmp_path, body, result="Pair")[0] == "builds"


def test_callable_agent_matches_provider_result(tmp_path):
    shorthand_dir, explicit_dir = tmp_path / "shorthand", tmp_path / "explicit"
    shorthand_dir.mkdir()
    explicit_dir.mkdir()
    shorthand = build(shorthand_dir, f'(let* ((reviewer (agent providers.a)) (answer (reviewer {ASK}))) answer)',
                      result="Pair").program.tree
    explicit = build(
        explicit_dir,
        f'(let* ((reviewer (agent providers.a)) (answer (provider-result reviewer :prompt {ASK}))) answer)',
        result="Pair",
    ).program.tree
    (callable_turn,) = [node for node in _tree_nodes(shorthand) if node.get("class") == "agent_turn"]
    (explicit_turn,) = [node for node in _tree_nodes(explicit) if node.get("class") == "agent_turn"]

    assert shorthand["result"] == explicit["result"]
    assert callable_turn["site"] == explicit_turn["site"] == "answer"
    assert _without_spans(callable_turn) == _without_spans(explicit_turn)


@pytest.mark.parametrize("provider", ("providers.a", "providers.b"))
def test_provider_extern_can_be_called_with_a_typed_prompt(tmp_path, provider):
    assert outcome(tmp_path, f'({provider} {ASK})', result="Pair")[0] == "builds"


def test_provider_extern_can_be_called_with_a_literal_string_prompt(tmp_path):
    program = build(tmp_path, '(providers.a "Summarize the change.")', result="String").program
    (node,) = [node for node in _tree_nodes(program.tree) if node.get("class") == "provider"]
    assert node["result_mode"] == "text" and "contract" not in node


def test_callable_provider_accepts_a_prompt_parameter(tmp_path):
    wrapper = "(defproc invoke ((who Provider) (prompt Prompt[Pair])) -> Pair (who prompt))"

    assert outcome(tmp_path, f'(invoke providers.a {ASK})', wrapper, result="Pair")[0] == "builds"


def _tree_nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _tree_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _tree_nodes(child)


def _without_spans(value):
    if isinstance(value, dict):
        return {key: _without_spans(child) for key, child in value.items() if key != "@"}
    if isinstance(value, list):
        return [_without_spans(child) for child in value]
    return value


def test_agent_binding_shadows_same_named_prompt(tmp_path):
    shadowed_prompt = '(defprompt reviewer (:fills) -> Pair "No fills.")'
    built = build(tmp_path, f'(let* ((reviewer (agent providers.a))) (reviewer {ASK}))', shadowed_prompt,
                  result="Pair")

    (turn,) = [node for node in _tree_nodes(built.program.tree) if node.get("class") == "agent_turn"]
    assert turn["origins"] == ["codex"]


def test_static_procedure_precedes_same_named_agent_binding(tmp_path):
    procedure = "(defproc reviewer ((p Prompt[Pair])) -> Pair (provider-result providers.b :prompt p))"
    built = build(tmp_path, f'(let* ((reviewer (agent providers.a)) (answer (reviewer {ASK}))) answer)',
                  procedure, result="Pair")

    assert not any(node.get("class") == "agent_turn" for node in _tree_nodes(built.program.tree))


def test_callable_provider_rejects_non_prompt_arguments(tmp_path):
    assert outcome(tmp_path, "(providers.a n)")[0:2] == ("refused", "provider_result_prompt_invalid")


def test_callable_operator_with_non_callable_type_is_diagnosed(tmp_path):
    assert outcome(tmp_path, '(n "prompt")')[0:2] == ("refused", "procedure_call_unknown")


def test_callable_provider_rejects_multiple_prompt_arguments(tmp_path):
    assert outcome(tmp_path, f'(providers.a {ASK} n)')[0:2] == ("refused", "callable_provider_arity_invalid")


def test_callable_provider_effect_introduced_by_macro_is_refused(tmp_path):
    macro = "(defmacro ask-with (prompt) (providers.a prompt))"

    assert outcome(tmp_path, "(ask-with " + ASK + ")", macro, result="Pair") == (
        "refused", "macro_hidden_effect")


def test_historical_pin_requires_checked_modes_and_preserves_other_semantics(tmp_path):
    checked = build(tmp_path, '(providers.a (reply))', '(defprompt reply (:fills) -> String "Reply.")',
                    result="String").program
    plain = build(tmp_path, '(providers.a (reply))', '(defprompt reply (:fills) "Reply.")',
                  result="String").program
    assert checked.digest != plain.digest
    with pytest.raises(AssertionError):
        for_240_pin(plain)
    (node,) = [row for row in _tree_nodes(checked.tree) if row.get("class") == "provider"]
    del node["result_mode"]
    with pytest.raises(ClosedProgramInvalid):
        for_240_pin(replace(checked, digest=program_digest(checked.tree)))
    node["result_mode"] = "checked"
    original = for_240_pin(checked)
    changed = build(tmp_path, '(providers.a (reply))', '(defprompt reply (:fills) -> String "Different.")',
                    result="String").program
    (other,) = [row for row in _tree_nodes(changed.tree) if row.get("class") == "provider"]
    node["prompt"] = other["prompt"]
    with pytest.raises(AssertionError):
        for_240_pin(checked)
    assert for_240_pin(changed).digest != original.digest


def test_equal_string_types_keep_origin(tmp_path):
    implicit = '(defprompt implicit (:fills) "Reply.")'
    explicit = '(defprompt explicit (:fills) -> String "Reply.")'
    built = build(tmp_path, '(let* ((a (providers.a (implicit))) (b (provider-result providers.a :prompt (explicit)))) a)',
                  implicit, explicit, result="String")
    nodes = sorted(_performs(built), key=lambda node: node["site"])

    assert [node["result_mode"] for node in nodes] == ["text", "checked"]
    assert "contract" not in nodes[0] and "contract" in nodes[1]


@pytest.mark.parametrize(("arrow", "projection", "allowed"), [
    ("", "v", False), ("", "x", False), ("-> String", "x", False), ("-> String", "v", True),
])
def test_bundle_path_requires_direct_checked_origin(tmp_path, arrow, projection, allowed):
    body = f"(let* ((v (providers.a (note))) (x v) (p (provider-bundle-path {projection} :as Results))) v)"
    expected = ("builds",) if allowed else ("refused", "provider_bundle_path_source_invalid")

    assert build_outcome(lambda: build(
        tmp_path, body, f'(defprompt note (:fills) {arrow} "Reply.")',
        '(defpath Results :kind relpath :under ".orchestrate/runs" :must-exist false)', result="String",
    )) == expected


@pytest.mark.parametrize(("option", "span_text"), [
    (":delivery :two-turn", ":two-turn"),
    (":delivery :phased", ":phased"),
    (":delivery :phased :materialization-attempts 2", "2"),
])
def test_text_provider_refuses_contract_delivery_options(tmp_path, option, span_text):
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, f"(provider-result providers.a :prompt (note) {option})",
              '(defprompt note (:fills) "Reply.")', result="String")
    (diagnostic,) = stopped.value.diagnostics
    source = (tmp_path / "m.orc").read_text()

    assert diagnostic.code == "provider_text_delivery_unsupported"
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == span_text


def test_text_provider_refuses_an_output_slot_at_its_declaration(tmp_path):
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, "(provider-result providers.a :prompt (note :outpath output))",
              '(defprompt note (:fills (outpath :path :out)) "{outpath}")',
              '(defpath Output :kind relpath :under "." :must-exist false)',
              result="String")
    (diagnostic,) = stopped.value.diagnostics
    source = (tmp_path / "m.orc").read_text()

    assert diagnostic.code == "provider_text_output_slot_unsupported"
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == ":out"


@pytest.mark.parametrize("arrow", ["", "-> String"])
def test_forwarded_bundle_origin_requires_checking(tmp_path, arrow):
    wrapper = """(defproc inner ((p Prompt[String])) -> String
        (let* ((v (providers.a p)) (path (provider-bundle-path v :as Results))) v))
      (defproc outer ((p Prompt[String])) -> String (inner p))"""
    expected = ("builds",) if arrow else ("refused", "provider_bundle_path_source_invalid")
    assert build_outcome(lambda: build(
        tmp_path, "(outer (note))", wrapper, f'(defprompt note (:fills) {arrow} "Reply.")',
        '(defpath Results :kind relpath :under ".orchestrate/runs" :must-exist false)', result="String",
    )) == expected


def test_typed_import_retains_independent_string_delivery_modes(tmp_path):
    from orchestrator.contracts.closed_program.program import ClosedProgram
    from orchestrator.workflow_lisp.closed.build import build_closed_program
    from orchestrator.workflow_lisp.closed.frontend import compile_typed_program

    provider = {"providers.a": "codex"}
    producer = tmp_path / "producer.orc"
    producer.write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule producer) (export collect)
      (defprompt open (:fills) "Reply.")
      (defprompt checked (:fills) -> String "Reply.")
      (defworkflow collect () -> String
        (let* ((a (providers.a (open))) (b (provider-result providers.a :prompt (checked)))) a)))''')
    consumer = tmp_path / "consumer.orc"
    consumer.write_text('''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule consumer) (export run)
      (defworkflow run () -> String (call upstream)))''')
    typed_producer = compile_typed_program(producer, entry_workflow="collect", source_roots=(tmp_path,),
                                          command_boundaries={}, provider_externs=provider, workspace_root=tmp_path)
    typed_consumer = compile_typed_program(consumer, entry_workflow="run", source_roots=(tmp_path,),
                                          command_boundaries={}, provider_externs={},
                                          imported_programs={"upstream": typed_producer}, workspace_root=tmp_path)

    program = build_closed_program(typed_consumer)
    loaded = ClosedProgram.from_artifact(program.artifact())
    nodes = sorted((node for node in _tree_nodes(loaded.tree) if node.get("class") == "provider"),
                   key=lambda node: node["site"])
    assert [node["result_mode"] for node in nodes] == ["text", "checked"]
    assert loaded.digest == program.digest


def test_ordinary_extern_prompt_retains_its_explicit_contract(tmp_path):
    from tests.workflow_lisp_closed_program_helpers import build as build_source

    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule m) (export run)
      (defworkflow run ((task String)) -> String
        (provider-result provider :prompt prompt :inputs (task) :returns String)))'''
    program = build_source(tmp_path, source)
    (node,) = [node for node in _tree_nodes(program.tree) if node.get("class") == "provider"]

    assert node["result_mode"] == "checked" and "contract" in node
    for operand in (" :inputs (task)", " :returns String"):
        assert build_outcome(lambda: build_source(tmp_path, source.replace(operand, "")))[0] == "refused"
