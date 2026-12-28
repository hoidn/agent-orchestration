"""Task P3 of the staged-workflow authoring plan: a reference over a generic procedure is called where it is bound.

Design: `docs/design/workflow_lisp_staged_workflow_authoring.md` §4.4. `(name (bind-proc (proc-ref g) :x operand …))`
in a `let*`, with `g` generic, may be called by name in the scope of that `let*`; each call infers `g`'s type
parameters from its arguments, as a direct call does, and its operands are evaluated once, at the binding.
Otherwise the reference follows the rules of every reference.

The compile tests build workflow `run` of module `m` with the helpers of `tests/test_workflow_lisp_prompt_values.py`
(inputs `n Int` and `model String`; records `Pair` and `Note`, prompts `ask` and `jot`). Digests named "recorded by
the base build" were read from builds of these sources on `main` at `b6f5ca70`, before this change. The run tests
go through `orchestrator run` with the stand-in CLIs of the provider usage tests; no provider is reached.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_workflow_evaluated_provider_usage import _orchestrator, _workspace
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.test_workflow_lisp_prompt_values import ASK, build, outcome, specializations
from tests.workflow_lisp_cli_run_helpers import COMMAND, command_log, run_workflow
from tests.workflow_lisp_closed_program_helpers import for_240_pin

PICK = "(defproc pick :forall (T) ((n Int) (x T)) -> T x)"
KEEP = "(defproc keep :forall (T) ((x T)) -> T x)"
ADD = "(defproc add ((k Int) (m Int)) -> Int (+ k m))"
ROLE = ("(defproc role :forall (T) ((who Provider) (model String) (prompt Prompt[T])) -> T\n"
        "    (provider-result who :model model :prompt prompt))")
BIND_ROLE = "(bind-proc (proc-ref role) :who providers.a :model model)"
TALLY = ("(defrecord Count (k Int))", '(defprompt tally (:fills (q :text)) -> Count "Count {q}.")')


def test_bound_generic_procedure_is_called_at_two_types(tmp_path):
    """Each call is the direct call of `pick` with the bound operand: the program of the direct spelling."""
    (tmp_path / "bound").mkdir()
    (tmp_path / "direct").mkdir()
    through = '(let* ((f (bind-proc (proc-ref pick) :n 1)) (a (f 2)) (b (f "s"))) a)'
    direct = '(let* ((f (bind-proc (proc-ref pick) :n 1)) (a (pick 1 2)) (b (pick 1 "s"))) a)'

    built = outcome(tmp_path / "direct", direct, PICK)

    assert (outcome(tmp_path / "bound", through, PICK), built[0]) == (built, "builds")


def test_role_bound_once_is_called_with_prompts_of_three_result_types(tmp_path):
    body = f'(let* ((r {BIND_ROLE}) (a (r {ASK})) (b (r (jot :q "y"))) (c (r (tally :q "z")))) (+ a.a c.k))'

    assert set(specializations(build(tmp_path, body, ROLE, *TALLY), module="m")) == {
        "role<m::ask@providers.a>", "role<m::jot@providers.a>", "role<m::tally@providers.a>"}


RUN_HEAD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defproc role :forall (T) ((who Provider) (model String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :timeout-sec timeout :prompt prompt))
  (defworkflow run ((message String)) -> Result
    BODY))'''


def _run(tmp_path: Path, body: str, *definitions: str) -> Path:
    """`orchestrator run` of `body` (after `definitions`) beside the stand-in `claude` and the stand-in command
    `c LABEL VALUE`."""
    root = _workspace(tmp_path / "w", "claude")
    source = RUN_HEAD.replace("BODY", body).replace("  (defworkflow run", "".join(
        f"  {definition}\n" for definition in definitions) + "  (defworkflow run")
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "c.py").write_text(COMMAND, encoding="utf-8")
    (root / "commands.json").write_text(json.dumps({"c": {"stable_command": ["python", "c.py"], "closure": ["c.py"]}}))
    done = _orchestrator(root, "run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
                         "--command-boundaries-file", "commands.json", "--input", "message=hi")
    assert done.returncode == 0, done.stderr
    return root


def _launched_models(root: Path) -> list[str]:
    calls = [json.loads(line)["argv"] for line in (root / "argv.jsonl").read_text(encoding="utf-8").splitlines()]
    return [argv[argv.index("--model") + 1] for argv in calls]


def test_name_bound_into_a_reference_and_rebound_before_the_call_keeps_its_binding_site_value(tmp_path):
    body = ('(let* ((m "claude-haiku-5-5") (r (bind-proc (proc-ref role) :who providers.review :model m :timeout 60)))'
            ' (let* ((m "claude-sonnet-5-5")) (r (work :task m))))')

    assert _launched_models(_run(tmp_path, body)) == ["claude-haiku-5-5"]


def test_operand_with_an_effect_runs_once_at_the_binding(tmp_path):
    body = ('(let* ((r (bind-proc (proc-ref role) :who providers.review :model "claude-haiku-5-5"'
            ' :timeout (command-result c :argv ("python" "c.py" "t" "60") :returns Int)))'
            ' (a (r (work :task "a")))) (r (work :task "b")))')
    root = _run(tmp_path, body)

    assert (command_log(root), len(_launched_models(root))) == (["t"], 2)


UNCALLED = {
    "a reference over a generic procedure with a name operand": (
        "(let* ((f (bind-proc (proc-ref pick) :n n))) n)", (PICK,),
        "sha256:b1a55001d85fe2f7b0dcba0c7d39f45302f98a712836589209bfab32c7764b31"),
    "a role": (f"(let* ((r {BIND_ROLE})) n)", (ROLE,),
               "sha256:e15dd283e5fba3afc20b4bda4c997e87f3b9cc2eeaee80e416c68cd32720b1b4"),
    "a role shadowed by a reference of the same name that is called": (
        f"(let* ((r {BIND_ROLE})) (let* ((r (bind-proc (proc-ref add) :k n))) (r 1)))", (ROLE, ADD),
        "sha256:3e3978649d2f9169416d97c1fb6e6169de26e916b8b9552f4136b85e4a101a72"),
}


@pytest.mark.parametrize("case", sorted(UNCALLED))
def test_uncalled_reference_over_a_generic_procedure_keeps_its_digest(tmp_path, case):
    """Recorded by the base build: only a reference that is called is rewritten."""
    body, definitions, recorded = UNCALLED[case]

    assert for_240_pin(build(tmp_path, body, *definitions).program).digest == recorded


USE = "(defproc use ((f ProcRef[(Int) -> Int])) -> Int (f 1))"


@pytest.mark.parametrize("body", [
    "(let* ((f (bind-proc (proc-ref pick) :n 1))) (use f))",
    "(let* ((f (bind-proc (proc-ref pick) :n 1)) (a (f 2))) (use f))",
], ids=["uncalled", "also called"])
def test_bound_generic_reference_passed_to_a_procref_parameter_stays_refused(tmp_path, body):
    assert outcome(tmp_path, body, PICK, USE) == ("refused", "proc_ref_signature_invalid")


def test_binding_an_argument_whose_type_is_a_type_parameter_stays_refused(tmp_path):
    assert outcome(tmp_path, "(let* ((f (bind-proc (proc-ref pick) :x 1))) (f 2))", PICK) == (
        "refused", "proc_ref_binding_type_invalid")


@pytest.mark.parametrize("call", [
    f"(keep {ASK})", f"(let* ((k (bind-proc (proc-ref pick) :n 1))) (k {ASK}))",
    "(let* ((k (bind-proc (proc-ref pick) :n 1)) (p (k providers.a))) n)",
], ids=["a prompt, direct", "a prompt, through a reference", "a provider, through a reference"])
def test_type_parameter_is_never_a_prompt_or_a_provider(tmp_path, call):
    assert outcome(tmp_path, f"(let* ((v {call})) n)", PICK, KEEP) == ("refused", "prompt_value_escape")


def test_role_bound_inside_a_procedure_from_its_parameter(tmp_path):
    stage = ("(defproc stage ((w Provider) (model String)) -> Pair\n"
             f"    (let* ((r (bind-proc (proc-ref role) :who w :model model))) (r {ASK})))")
    built = build(tmp_path, "(stage providers.b model)", ROLE, stage, result="Pair")

    assert "role<m::ask@providers.b>" in specializations(built, module="m")


# Review of P3 (2026-11-29), finding 1: a call is rewritten only through the name its reference's operands were
# pre-bound under. Through an alias the hidden name was read where the call is made, so after an inner `let*`
# rebound the role's name the alias read the other role's operand (102020 and 2020 here, for 101020 and 1020).
G = "(defproc g :forall (T) ((x Int) (y T)) -> Int x)"
ALIAS = {
    "a let*": ('(let* ((a 10) (b 20) (f (bind-proc (proc-ref g) :x a)) (r1 (f "p1")) (k f))'
               ' (let* ((f (bind-proc (proc-ref g) :x b)) (r2 (k "p2")) (r3 (f "p3")))'
               ' (+ (* 10000 r1) (+ (* 100 r2) r3))))'),
    "a loop body": ('(let* ((a 10) (b 20) (f (bind-proc (proc-ref g) :x a)) (r1 (f "p1")) (k f))'
                    ' (loop/recur ((s 0)) :max 1 :on-exhausted 0'
                    ' (let* ((f (bind-proc (proc-ref g) :x b))) (done (+ (* 100 (k "p2")) (f "p3"))))))'),
}


@pytest.mark.parametrize("shape", sorted(ALIAS))
def test_call_through_an_alias_of_a_pre_bound_reference_stays_refused(tmp_path, shape):
    """As on the base: an alias is not the name the reference was bound under."""
    assert outcome(tmp_path, ALIAS[shape], G) == ("refused", "type_mismatch")


# Finding 2 (the coordinator's ruling): inside a `let-proc` local, a call through a reference of the enclosing scope
# over a generic procedure keeps the base's refusal where its provider reaches the local as a capture parameter, which
# the closed build cannot lower: a `Provider` parameter bound, or a reference the local keeps as a capture because a
# name it reads is bound again before the local. One with a provider extern's name bound is copied into the local and
# reads the extern there (row let-proc-role-capture, fixed 2026-11-30).
GP = "(defproc gp :forall (T) ((w Provider) (y T)) -> T y)"
LOCAL = '(let-proc ((h ((t String)) -> Pair (r (ask :q t)))) (h "x"))'
IN_A_LOCAL_REFUSED = {
    "a Provider parameter bound": ("(stage providers.b model)", (
        "(defproc stage ((w Provider) (m String)) -> Pair\n"
        f"    (let* ((r (bind-proc (proc-ref role) :who w :model m))) {LOCAL}))",), "prompt_value_escape"),
    "an extern bound and rebound before the local": (
        f"(let* ((r {BIND_ROLE}) (providers.a 5)) {LOCAL})", (), "prompt_value_escape"),
}
IN_A_LOCAL_BUILDS = {
    "an extern bound": (f"(let* ((r {BIND_ROLE})) {LOCAL})", ()),
    "inside a procedure": ("(stage model)", ("(defproc stage ((m String)) -> Pair\n"
                           f"    (let* ((r (bind-proc (proc-ref role) :who providers.a :model m))) {LOCAL}))",)),
    "a generic procedure without a prompt": (
        "(let* ((r (bind-proc (proc-ref gp) :w providers.a))) (let-proc ((h ((q Int)) -> Int (r q))) (h 1)))",
        (GP,)),
    "the local called in a map body": (
        f'(let* ((r {BIND_ROLE})) (let-proc ((h ((t String)) -> Pair (r (ask :q t))))'
        ' (list/map-effect ((x (list "a" "b"))) :max 2 (h x))))', ()),
}
LOCAL_RESULT = {"a generic procedure without a prompt": "Int", "the local called in a map body": "List[Pair]"}


@pytest.mark.parametrize("shape", sorted(IN_A_LOCAL_REFUSED))
def test_role_with_a_captured_provider_called_in_a_local_keeps_the_base_refusal(tmp_path, shape):
    body, definitions, code = IN_A_LOCAL_REFUSED[shape]

    assert outcome(tmp_path, body, ROLE, *definitions) == ("refused", code)


@pytest.mark.parametrize("shape", sorted(IN_A_LOCAL_BUILDS))
def test_role_with_an_extern_bound_called_in_a_local_builds(tmp_path, shape):
    body, definitions = IN_A_LOCAL_BUILDS[shape]

    assert outcome(tmp_path, body, ROLE, *definitions, result=LOCAL_RESULT.get(shape, "Pair"))[0] == "builds"


ROLE_IN_A_LOCAL = ('(let* ((m "claude-haiku-5-5") (r (bind-proc (proc-ref role) :who providers.review :model MODEL'
                   ' :timeout 60))) (let-proc ((g ((t String)) -> Result (r (work :task t)))) CALL))')


@pytest.mark.parametrize("model", ['"claude-haiku-5-5"', "m"], ids=["a literal model", "a model from a name"])
def test_role_bound_outside_a_local_is_called_inside_it(tmp_path, model):
    """Row let-proc-role-capture, run on the stand-in: one launch, from the local, with the role's model."""
    body = ROLE_IN_A_LOCAL.replace("MODEL", model).replace("CALL", '(g "x")')

    assert _launched_models(_run(tmp_path, body)) == ["claude-haiku-5-5"]


@pytest.mark.parametrize("bound, call", [
    (":who providers.review", "(r (work :task t))"),
    ("", "(r providers.review (work :task t))"),
], ids=["a provider bound", "the provider an argument"])
def test_role_called_in_a_local_reads_its_operand_where_it_was_bound(tmp_path, bound, call):
    """A name the role binds, bound again between the local and the local's call, does not change the launched
    model: the local reads the role's pre-bound operand, not the name (with the provider an argument, `main` at
    `a0dc22fe` launched the rebound model)."""
    body = (f'(let* ((m "claude-haiku-5-5") (r (bind-proc (proc-ref role) {bound} :model m :timeout 60)))'
            f' (let-proc ((g ((t String)) -> Result {call})) (let* ((m "claude-sonnet-5-5")) (g "x"))))')

    assert _launched_models(_run(tmp_path, body)) == ["claude-haiku-5-5"]


ALIAS_CALLS = {"provider-result": "(provider-result providers.review :model mm :timeout-sec 60 :prompt (work :task t))",
               "role": "(role providers.review mm 60 (work :task t))"}
ALIAS_USES = {"m bound again": '(let* ((m "claude-sonnet-5-5")) (g "x"))',
              "mm bound again": '(let* ((mm "claude-sonnet-5-5")) (g "x"))',
              "m bound again, the local passed on": '(let* ((m "claude-sonnet-5-5")) (apply (proc-ref g)))',
              "nothing bound again": '(g "x")'}


@pytest.mark.parametrize("use", sorted(ALIAS_USES))
@pytest.mark.parametrize("call", sorted(ALIAS_CALLS))
def test_local_reads_a_captured_model_name_where_it_is_written(tmp_path, call, use):
    """Row let-proc-alias-capture-rebound with a model: the local captures `mm`, bound to `m`. Called directly where
    `m` is bound again, `main` at `2599073f` launched `claude-sonnet-5-5` (the first use, with either call); every
    other use launched `claude-haiku-5-5` there and here."""
    body = (f'(let* ((m "claude-haiku-5-5") (mm m)) (let-proc ((g ((t String)) -> Result {ALIAS_CALLS[call]}))'
            f' {ALIAS_USES[use]}))')
    apply = '(defproc apply ((f ProcRef[String -> Result])) -> Result (f "x"))'

    assert _launched_models(_run(tmp_path, body, apply)) == ["claude-haiku-5-5"]


# Review of the let-proc fix (2026-11-30), finding 1: a second role of the same name, bound between the local and its
# call, pre-binds its operand under a name of its own; the local reads the first role's. The inner `z` launches first.
def _role(model: str, who: str = "") -> str:
    return f"(bind-proc (proc-ref role) {who}:model {model} :timeout 60)"


def _two_roles(*, who: str = "", inner: str, then: str) -> str:
    call = (lambda task: f"(r (work :task {task}))") if who else (lambda task: f"(r providers.review (work :task {task}))")
    local = f"(let-proc ((g ((t String)) -> Result {call('t')}))"
    return (f'(let* ((m "claude-haiku-5-5") (r {_role("m", who)})) {local} '
             + then.replace("INNER", inner).replace("Z", call('"y"')) + "))")


SECOND_ROLE = {
    "after the inner role's call": _two_roles(inner=_role("m2"), then='(let* ((m2 "claude-sonnet-5-5") (r INNER) (z Z)) (g "x"))'),
    "with a provider bound": _two_roles(who=":who providers.review ", inner=_role("m2", ":who providers.review "),
                                        then='(let* ((m2 "claude-sonnet-5-5") (r INNER) (z Z)) (g "x"))'),
    "before the inner role's call": _two_roles(inner=_role("m2"),
                                               then='(let* ((m2 "claude-sonnet-5-5") (r INNER) (a (g "x"))) Z)'),
    "the inner role binding the same name": _two_roles(inner=_role("m"),
                                                       then='(let* ((m "claude-sonnet-5-5") (r INNER) (z Z)) (g "x"))'),
}
SECOND_ROLE_ORDER = {"before the inner role's call": ["claude-haiku-5-5", "claude-sonnet-5-5"]}
AS_ROLE = "(defmacro as-role (name model body) (let* ((name (bind-proc (proc-ref role) :model model :timeout 60))) body))"


@pytest.mark.parametrize("shape", sorted(SECOND_ROLE))
def test_a_second_role_of_the_same_name_does_not_change_the_locals_model(tmp_path, shape):
    launched = _launched_models(_run(tmp_path, SECOND_ROLE[shape]))

    assert launched == SECOND_ROLE_ORDER.get(shape, ["claude-sonnet-5-5", "claude-haiku-5-5"])


def test_two_expansions_of_one_role_template_keep_their_models(tmp_path):
    """Both bindings of `r` come from one template position; each expansion pre-binds its operand on its own."""
    body = ('(let* ((m "claude-haiku-5-5")) (as-role r m (let-proc ((g ((t String)) -> Result'
            ' (r providers.review (work :task t)))) (let* ((m2 "claude-sonnet-5-5")) (as-role r m2'
            ' (let* ((z (r providers.review (work :task "y")))) (g "x")))))))')

    assert _launched_models(_run(tmp_path, body, AS_ROLE)) == ["claude-sonnet-5-5", "claude-haiku-5-5"]


EACH ='(list/map-effect ((x (list "a" "b"))) :max 2 MODE CALL)'
BUILDS_BESIDE_THE_GUARD = {
    "a local with a literal bound": (
        '(let* ((r (bind-proc (proc-ref role) :model "m"))) (let-proc ((h ((t String)) -> Pair'
        ' (r providers.a (ask :q t)))) (h "x")))', "Pair"),
    "a local with a name bound": (
        "(let* ((r (bind-proc (proc-ref role) :model model))) (let-proc ((h ((t String)) -> Pair"
        ' (r providers.a (ask :q t)))) (h "x")))', "Pair"),
    "a role bound inside the local": (
        f'(let-proc ((h ((t String)) -> Pair (let* ((r {BIND_ROLE})) (r (ask :q t))))) (h "x"))', "Pair"),
    **{f"a {mode} map body, {bound}": (f"(let* ((r {role})) {EACH.replace('MODE', flag).replace('CALL', call)})",
                                       "List[Pair]")
       for mode, flag in (("serial", ""), ("parallel", ":parallel 2 :workspace x"))
       for bound, role, call in (("an extern bound", BIND_ROLE, "(r (ask :q x))"),
                                 ("no extern bound", "(bind-proc (proc-ref role) :model model)",
                                  "(r providers.a (ask :q x))"))},
    **{f"a loop body, {bound}": (f"(let* ((r {role})) (loop/recur ((s 0)) :max 1 :on-exhausted 0"
                                 f" (let* ((p {call})) (done p.a))))", "Int")
       for bound, role, call in (("an extern bound", BIND_ROLE, f"(r {ASK})"),
                                 ("no extern bound", "(bind-proc (proc-ref role) :model model)",
                                  f"(r providers.a {ASK})"))},
}


def _refused_at(root: Path, body: str, *definitions: str, result: str = "Pair") -> tuple[str, str]:
    """The code of the one diagnostic a refused build gives, and the source text from its span on (10 characters)."""
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(root, body, *definitions, result=result)
    (diagnostic,) = stopped.value.diagnostics
    text = (root / "m.orc").read_text(encoding="utf-8")
    return diagnostic.code, text[diagnostic.span.start.offset:][:10]


def test_role_from_a_rebound_provider_parameter_is_refused_at_its_operand(tmp_path):
    """Row role-provider-parameter-shadowed: refused where the procedure is reached, at the role's operand `w`."""
    f2 = ("(defproc f2 ((w Provider)) -> Pair\n"
          f"    (let* ((r (bind-proc (proc-ref role) :who w :model \"m\"))) (let* ((w 5)) (r {ASK}))))")

    assert _refused_at(tmp_path, "(f2 providers.a)", ROLE, f2) == ("prompt_value_escape", 'w :model "')


def test_local_passed_a_captured_provider_is_refused_where_it_is_called(tmp_path):
    """Review of the let-proc fix, finding 2: a called procedure whose local captures a reference over a procedure
    that is not generic with an extern bound (an uncalled one builds) is refused at the local's call."""
    take = "(defproc take ((w Provider) (k Int)) -> Int k)"
    use = ("(defproc use ((n Int)) -> Int (let* ((f (bind-proc (proc-ref take) :w providers.a)))"
           " (let-proc ((g ((q Int)) -> Int (f q))) (g n))))")

    assert _refused_at(tmp_path, "(use n)", take, use, result="Int") == ("prompt_value_escape", "(g n))))\n ")


def test_a_local_capturing_a_bound_provider_operand_is_named_as_written(tmp_path):
    """Review of the section 7.8 fix, finding 1: the local captures the operand `:who` of `r` under a compiler name;
    the refusal names the reference and its operand, never the compiler name."""
    body = ("(let* ((p providers.a) (r (bind-proc (proc-ref role) :who p :model model)))"
            f" (let-proc ((g ((k Int)) -> Pair (r {ASK}))) (g 1)))")
    with pytest.raises(LispFrontendCompileError) as stopped:
        build(tmp_path, body, ROLE)
    (diagnostic,) = stopped.value.diagnostics

    assert (diagnostic.code, "%" in diagnostic.message, "`r`" in diagnostic.message, "who" in diagnostic.message) == (
        "prompt_value_escape", False, True, True)


@pytest.mark.parametrize("shape", sorted(BUILDS_BESIDE_THE_GUARD))
def test_role_calls_outside_the_guard_build(tmp_path, shape):
    body, result = BUILDS_BESIDE_THE_GUARD[shape]

    assert outcome(tmp_path, body, ROLE, result=result)[0] == "builds"


# Finding 3: a compiler name holds a character no authored name can, so an authored binding cannot shadow it.
def test_an_authored_name_spelled_like_a_pre_bound_operand_does_not_shadow_it(tmp_path):
    (tmp_path / "w").mkdir()
    body = '(let* ((a 7) (f (bind-proc (proc-ref g) :x a))) (let* ((%bound__f__x 99)) (f "s")))'

    assert run_workflow(tmp_path / "w", f"() -> Int {body}", definitions=(G,)) == (7, [])


V = ("(defunion V (A (k Int)) (B (j Int)))", '(defprompt pv (:fills (q :text)) -> V "V {q}.")')


@pytest.mark.parametrize("body", [
    f'(let* ((r {BIND_ROLE})) (match (r (pv :q "x")) ((A a) a.k) ((B b) b.j)))',
    f'(match (let* ((r {BIND_ROLE})) (r (pv :q "x"))) ((A a) a.k) ((B b) b.j))',
], ids=["bound outside the subject", "bound in the subject"])
def test_role_call_as_a_match_subject_builds(tmp_path, body):
    """Item c carried from the reviews of P2: a subject kept as written lowers the call through the reference,
    which only its typed form names (`typecheck_proofs._kept_match_subject`)."""
    assert outcome(tmp_path, body, ROLE, *V)[0] == "builds"
