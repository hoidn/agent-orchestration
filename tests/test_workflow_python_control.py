"""Python control thunks lower to ordinary checked Workflow Lisp regions."""
from __future__ import annotations

import pytest

from orchestrator.workflow.evaluated.machine import evaluate_closed_program
from orchestrator.workflow.evaluated.values import coerce_evaluated_value
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from orchestrator.py.diagnostics import PythonFrontendError
from orchestrator.py import concat
from orchestrator.py.trace import Expr, TraceScope
from tests.test_workflow_python_declarations import compile_source
from tests.test_workflow_python_procedures import _compile_with_commands


def _provider_run(program, inputs, events):
    def perform(node, _operands, identity, _owner, _reader):
        label = node["prompt"]["fills"][0]["value"]["v"]
        events.append(label)
        if node["result"] == {"kind": "primitive", "name": "Bool"}:
            value = label in {"all-second", "any-first"}
        else:
            value = f"reply:{label}"
        return coerce_evaluated_value(value, node["result"], dependencies={identity})

    return evaluate_closed_program(program, inputs, effect_handler=perform)


def test_when_traces_effects_in_selected_region(tmp_path):
    source = '''
    p = Prompt(text="Evaluate {task}", fills={"task": Text}, returns=str)
    agent = Provider("trace")

    def then_arm():
        agent(p(task="then-ignored"))
        return agent(p(task="then-result"))

    def else_arm():
        agent(p(task="else-ignored"))
        return agent(p(task="else-result"))

    @workflow
    def run(flag: bool) -> str:
        outer = agent(p(task="outer"))
        return when(flag,
            then=lambda: concat(outer, then_arm()),
            else_=lambda: concat(outer, else_arm()))
    '''
    _, _, built = compile_source(
        tmp_path, source, providers={"providers.trace": "stub"}
    )

    events = []
    selected = _provider_run(built.program, {"flag": True}, events)
    assert selected.value == "reply:outerreply:then-result"
    assert events == ["outer", "then-ignored", "then-result"]

    events.clear()
    selected = _provider_run(built.program, {"flag": False}, events)
    assert selected.value == "reply:outerreply:else-result"
    assert events == ["outer", "else-ignored", "else-result"]


def test_match_requires_exact_cases_and_scopes_binders(tmp_path):
    source = '''
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad

    @workflow
    def run(_case0: str, _match: str, value: Outcome) -> str:
        # Both parameters are read after the generated binders that would shadow them.
        return concat(match(value,
            Good=lambda good: concat(good.text, _case0),
            Bad=lambda bad: bad.reason), _match)
    '''
    _, _, built = compile_source(tmp_path / "valid", source)
    assert evaluate_closed_program(
        built.program,
        {"_case0": "authored-case", "_match": "authored-effect",
         "value": {"variant": "Good", "text": "done"}},
    ).value == "doneauthored-caseauthored-effect"
    assert evaluate_closed_program(
        built.program,
        {"_case0": "authored-case", "_match": "authored-effect",
         "value": {"variant": "Bad", "reason": "blocked"}},
    ).value == "blockedauthored-effect"

    with pytest.raises(PythonFrontendError, match="python_match_cases"):
        compile_source(tmp_path / "missing", source.replace(",\n            Bad=lambda bad: bad.reason", ""))
    with pytest.raises(PythonFrontendError, match="python_match_cases"):
        compile_source(tmp_path / "extra", source.replace(
            "Bad=lambda bad: bad.reason), _match)",
            "Bad=lambda bad: bad.reason, Other=lambda other: \"other\"), _match)"))

    wrong_arm_field = source.replace("good.text", "good.reason")
    with pytest.raises(PythonFrontendError, match="python_symbolic_attribute"):
        compile_source(tmp_path / "wrong-arm-field", wrong_arm_field)

    unproved_constructor_field = '''
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad
    @workflow
    def run() -> str:
        return Good(text="done").text
    '''
    with pytest.raises(PythonFrontendError, match="python_symbolic_attribute"):
        compile_source(tmp_path / "unproved", unproved_constructor_field)

    wrong_join = '''
    @workflow
    def run(flag: bool) -> int:
        return when(flag, then=lambda: 1, else_=lambda: "wrong")
    '''
    with pytest.raises(LispFrontendCompileError):
        compile_source(tmp_path / "wrong-join", wrong_join)


def test_nested_when_and_match_regions_compile_and_evaluate(tmp_path):
    source = '''
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad
    @workflow
    def run(flag: bool) -> str:
        candidate = when(flag,
            then=lambda: Good(text="done"),
            else_=lambda: Bad(reason="blocked"))
        return match(candidate,
            Good=lambda good: when(flag, then=lambda: good.text, else_=lambda: "unused"),
            Bad=lambda bad: when(flag, then=lambda: "unused", else_=lambda: bad.reason))
    '''
    _, _, built = compile_source(tmp_path, source)
    assert evaluate_closed_program(
        built.program, {"flag": True}
    ).value == "done"
    assert evaluate_closed_program(
        built.program, {"flag": False}
    ).value == "blocked"


@pytest.mark.parametrize("control", ["when", "match"])
def test_contextual_union_flows_from_nested_region_to_ancestor_binding(tmp_path, control):
    if control == "when":
        body = '''
        return when(flag,
            then=lambda: when(flag, then=lambda: choice,
                              else_=lambda: A(value=2)),
            else_=lambda: B(value=3))
        '''
        signature = "flag: bool"
    else:
        body = '''
        return match(value,
            A=lambda a: when(flag, then=lambda: choice,
                             else_=lambda: A(value=2)),
            B=lambda b: B(value=3))
        '''
        signature = "value: First, flag: bool"
    source = f'''
    @variant
    class A:
        value: int
    @variant
    class B:
        value: int
    @variant
    class C:
        value: int
    First = A | B
    Second = A | C
    @workflow
    def run({signature}) -> First:
        choice = when(True, then=lambda: A(value=1), else_=lambda: A(value=2))
        {body}
    '''
    _, _, built = compile_source(tmp_path, source)
    inputs = {"flag": True, **({} if control == "when" else {
        "value": {"variant": "A", "value": 0}
    })}
    assert evaluate_closed_program(built.program, inputs).value == {
        "variant": "A", "value": 1
    }


@pytest.mark.parametrize("control", ["when", "match"])
def test_float_literal_branch_hint_survives_unary_negation(tmp_path, control):
    if control == "when":
        body = "when(flag, then=lambda: 1.0, else_=lambda: 2.0)"
        signature = "flag: bool"
        inputs = {"flag": True}
    else:
        body = "match(value, A=lambda a: 1.0, B=lambda b: 2.0)"
        signature = "value: Outcome"
        inputs = {"value": {"variant": "A", "value": 0}}
    source = f'''
    @variant
    class A:
        value: int
    @variant
    class B:
        value: int
    Outcome = A | B
    @workflow
    def run({signature}) -> float:
        return -{body}
    '''
    _, _, built = compile_source(tmp_path, source)
    assert evaluate_closed_program(built.program, inputs).value == -1.0


def test_loop_continued_with_an_empty_list_takes_the_state_type(tmp_path):
    """The emitter writes `cont([])` as `(continue (list))`, which takes its type from the loop state."""
    _, _, built = compile_source(tmp_path, '''
    @workflow
    def run(xs: list[str], flag: bool) -> int:
        return loop(state=xs, max=2,
            body=lambda s: when(flag, then=lambda: done(1), else_=lambda: cont([])),
            on_exhausted=lambda s: 0)
    ''')
    assert evaluate_closed_program(built.program, {"xs": ["a"], "flag": False}).value == 0


def test_module_level_record_constant_remains_usable(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    @record
    class Counter:
        count: int
    initial = Counter(count=3)
    class Report(RelPath, under="reports", must_exist=True): pass
    initial_path = Report("fixed.md")
    @workflow
    def run() -> int:
        return initial.count + 2
    @workflow
    def path() -> Report:
        return initial_path
    ''')
    assert evaluate_closed_program(built.program, {}).value == 5


def test_module_level_pure_expressions_remain_usable(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    joined = concat("a", "b")
    combined = concat(joined, "!")
    size = length(["a", "b"])
    doubled_size = size + length(["c", "d"])
    enabled = not_(False)
    negative = -size
    @record
    class Values:
        joined: str
        combined: str
        size: int
        doubled_size: int
        enabled: bool
        negative: int
    initial = Values(joined=joined, combined=combined, size=size,
                     doubled_size=doubled_size, enabled=enabled, negative=negative)
    @workflow
    def run() -> Values:
        return initial
    ''')
    assert evaluate_closed_program(built.program, {}).value == {
        "joined": "ab", "combined": "ab!", "size": 2,
        "doubled_size": 4, "enabled": True, "negative": -2,
    }


def test_take_and_list_reductions_emit_the_list_operators(tmp_path):
    from orchestrator.workflow.evaluated.values import EvaluatedValue

    _, generated, built = compile_source(tmp_path, '''
    @record
    class Summary:
        first: list[int]
        every: bool
        some: bool
    @workflow
    def run(xs: list[int], flags: list[bool]) -> Summary:
        return Summary(first=take(xs, 2), every=all_of(flags), some=any_of(flags))
    ''')
    text = generated.source_path.read_text()
    int_list = {"kind": "list", "item": {"kind": "primitive", "name": "Int"}}
    bool_list = {"kind": "list", "item": {"kind": "primitive", "name": "Bool"}}
    inputs = {"xs": EvaluatedValue([4, 5, 6], int_list, {"input:xs"}),
              "flags": EvaluatedValue([True, False], bool_list, {"input:flags"})}

    assert [form for form in ("(list/take xs 2)", "(list/all flags)", "(list/any flags)") if form not in text] == []
    assert evaluate_closed_program(built.program, inputs).json_value() == {"first": [4, 5], "every": False, "some": True}


def test_boolean_operators_evaluate_as_and_or(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    @workflow
    def run(a: bool, b: bool, c: bool) -> bool:
        return (a & b) | (a & c) | (b & c)
    ''')
    cases = [(a, b, c) for a in (False, True) for b in (False, True) for c in (False, True)]
    assert [evaluate_closed_program(built.program, {"a": a, "b": b, "c": c}).value for a, b, c in cases] == \
        [a + b + c >= 2 for a, b, c in cases]


def test_negation_and_a_python_bool_operand(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    @workflow
    def run(a: bool, b: bool) -> bool:
        return (False | ~a) | (True & b)
    ''')
    cases = [(a, b) for a in (False, True) for b in (False, True)]
    assert [evaluate_closed_program(built.program, {"a": a, "b": b}).value for a, b in cases] == \
        [(not a) or b for a, b in cases]


@pytest.mark.parametrize(("body", "error"), [
    ("count == 1 & flag", LispFrontendCompileError),
    ("count == 1 & other == 2", PythonFrontendError),
])
def test_a_comparison_beside_an_operator_without_parentheses_fails_at_build(tmp_path, body, error):
    with pytest.raises(error):
        compile_source(tmp_path, f'''
    @workflow
    def run(count: int, other: int, flag: bool) -> bool:
        return {body}
    ''')


def test_or_between_loop_controls_is_still_refused(tmp_path):
    with pytest.raises(PythonFrontendError) as error:
        compile_source(tmp_path, '''
    @workflow
    def run() -> int:
        return loop(state=0, max=2, body=lambda s: cont(s) | done(s), on_exhausted=lambda s: s)
    ''')
    assert error.value.code == "python_loop_control_not_tail"


def test_first_rest_and_or_else_read_a_list_of_records(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    @record
    class Verdict:
        accept: bool
    @workflow
    def run(xs: list[Verdict]) -> bool:
        return or_else(first(rest(xs)), Verdict(accept=False)).accept
    ''')
    assert [evaluate_closed_program(built.program, {"xs": xs}).value
            for xs in ([{"accept": False}, {"accept": True}], [{"accept": True}])] == [True, False]


def test_or_else_reads_an_optional_parameter(tmp_path):
    _, _, built = compile_source(tmp_path, '''
    @workflow
    def run(note: str | None) -> str:
        return or_else(note, "none")
    ''')
    assert evaluate_closed_program(built.program, {"note": None}).value == "none"


_PROBE = {"probe": {"stable_command": ["python", "probe.py"], "closure": ["probe.py"]}}


def test_a_binding_read_in_the_work_per_item_takes_its_type_from_that_use(tmp_path):
    _generated, built, _manifest = _compile_with_commands(tmp_path, '''
    @variant
    class A:
        value: int
    @variant
    class B:
        value: int
    @variant
    class C:
        value: int
    First = A | B
    Second = A | C
    probe = Command("probe", returns=int)
    @workflow
    def consume(value: First) -> int:
        return match(value, A=lambda a: probe("python", "probe.py", a.value), B=lambda b: b.value)
    @workflow
    def run(flag: bool, dirs: list[str]) -> list[int]:
        choice = when(flag, then=lambda: A(value=1), else_=lambda: A(value=2))
        return parallel_map(dirs, lambda d: consume(choice), max=4, parallel=2, workspace=lambda d: d)
    ''', _PROBE)
    assert built.program.digest


def test_a_map_result_reads_as_a_list_of_the_work_type(tmp_path):
    # The type of the negated value comes from the map alone: untyped, it would be written `(- 0 ...)`.
    _generated, built, _manifest = _compile_with_commands(tmp_path, '''
    score = Command("probe", returns=float)
    @workflow
    def run(dirs: list[str]) -> float:
        scores = parallel_map(dirs, lambda d: score("python", "probe.py", d), max=4, parallel=2,
                              workspace=lambda d: d)
        return -or_else(first(scores), 0.5)
    ''', _PROBE)
    assert built.program.digest


_UNIONS = '''
@variant
class Good:
    n: int
@variant
class Bad:
    why: str
@variant
class Other:
    n: int
Outcome = Good | Bad
Second = Good | Other
probe = Command("probe", returns=int)
'''


@pytest.mark.parametrize("run", [
    # The items are written against the list of the item type.
    '''def run() -> list[int]:
    return parallel_map([Good(n=1), Bad(why="b")], lambda x: probe("python", "probe.py", "x"),
                        max=2, parallel=2, workspace=lambda x: "w")''',
    # The work per item is written against the element of the expected list.
    '''def run(dirs: list[str]) -> list[Outcome]:
    return parallel_map(dirs, lambda d: Good(n=probe("python", "probe.py", d)),
                        max=2, parallel=2, workspace=lambda d: d)''',
    # A binding read in the items takes its type from the list of the item type.
    '''def run(flag: bool) -> list[int]:
    choice = when(flag, then=lambda: Good(n=1), else_=lambda: Good(n=2))
    return parallel_map([choice, Bad(why="b")], lambda x: probe("python", "probe.py", "x"),
                        max=2, parallel=2, workspace=lambda x: "w")''',
    # A binding returned by the work per item takes its type from the expected element.
    '''def run(flag: bool, dirs: list[str]) -> list[Outcome]:
    choice = when(flag, then=lambda: Good(n=1), else_=lambda: Good(n=2))
    def work(d):
        probe("python", "probe.py", d)
        return choice
    return parallel_map(dirs, work, max=2, parallel=2, workspace=lambda d: d)''',
])
def test_a_map_writes_a_variant_against_the_union_its_place_expects(tmp_path, run):
    source = _UNIONS + "@workflow\n" + run + "\n"
    _generated, built, _manifest = _compile_with_commands(tmp_path, source, _PROBE)
    assert built.program.digest


def test_a_workflow_called_per_item_through_a_lambda_writes_its_call(tmp_path):
    generated, built, _manifest = _compile_with_commands(tmp_path, '''
    probe = Command("probe", returns=int)
    @workflow
    def worker(repo: str) -> int:
        return probe("python", "probe.py", repo)
    @workflow
    def run(repos: list[str]) -> list[int]:
        return parallel_map(repos, lambda r: worker(r), max=2, parallel=2, workspace=lambda r: r)
    ''', _PROBE)
    assert "(call worker :repo _item0)" in generated.source_path.read_text(encoding="utf-8")


def test_the_list_readers_carry_the_element_type(tmp_path):
    # Untyped, the negation would be written `(- 0 ...)` against a Float.
    _, _, built = compile_source(tmp_path, '''
    @workflow
    def run(fs: list[float]) -> float:
        return -or_else(first(rest(fs)), 0.5)
    ''')
    assert evaluate_closed_program(built.program, {"fs": [1.0, 2.0]}).value == -2.0


def test_a_map_over_rest_of_a_list_reads_the_item_type(tmp_path):
    _generated, built, _manifest = _compile_with_commands(tmp_path, '''
    probe = Command("probe", returns=int)
    @workflow
    def run(dirs: list[str]) -> list[int]:
        return parallel_map(rest(dirs), lambda d: probe("python", "probe.py", d), max=2, parallel=2,
                            workspace=lambda d: d)
    ''', _PROBE)
    assert built.program.digest


def test_a_map_nests_with_loops(tmp_path):
    _generated, built, _manifest = _compile_with_commands(tmp_path, '''
    probe = Command("probe", returns=int)
    def work(d):
        return loop(state=probe("python", "probe.py", d), max=3,
                    body=lambda s: when(s >= 2, then=lambda: done(s),
                                        else_=lambda: cont(probe("python", "probe.py", d, s))),
                    on_exhausted=lambda s: s)
    @workflow
    def run(dirs: list[str]) -> int:
        return loop(state=0, max=2,
                    body=lambda n: when(n >= 1, then=lambda: done(n),
                                        else_=lambda: cont(length(parallel_map(
                                            dirs, work, max=4, parallel=2, workspace=lambda d: d)))),
                    on_exhausted=lambda n: n)
    ''', _PROBE)
    assert built.program.digest


def _map_call(items="dirs", body='lambda d: probe("python", "probe.py", d)', bound="max=2, parallel=2",
              workspace="lambda d: d"):
    return (f"    return length(parallel_map({items}, {body}, {bound}, workspace={workspace}))  # here\n")


_MAP_LOOP_CONTROL = '''
    return loop(state=0, max=2,
                body=lambda n: length(parallel_map(
                    dirs,
                    lambda d: {control}(n),  # here
                    max=2, parallel=2, workspace=lambda d: d)),
                on_exhausted=lambda n: n)
'''

_MAP_SOURCES = {
    "body not callable": _map_call(body="3"),
    "body takes no parameter": _map_call(body="lambda: 1"),
    "body takes two": _map_call(body="lambda a, b: a"),
    "workspace not callable": _map_call(workspace='"reviews"'),
    "workspace takes no parameter": _map_call(workspace='lambda: "reviews"'),
    "max=0": _map_call(bound="max=0, parallel=2"),
    "max=True": _map_call(bound="max=True, parallel=1"),
    "max=2.0": _map_call(bound="max=2.0, parallel=2"),
    "max traced": _map_call(bound="max=limit, parallel=2"),
    "parallel=0": _map_call(bound="max=2, parallel=0"),
    "parallel traced": _map_call(bound="max=2, parallel=limit"),
    'parallel="2"': _map_call(bound='max=2, parallel="2"'),
    "workspace calls a command": _map_call(workspace='lambda d: concat("r", probe("python", "probe.py", d))'),
    "items []": _map_call(items="[]"),
    'items ["a", 1]': _map_call(items='["a", 1]'),
    "items a traced str": _map_call(items="note"),
    "items a tuple": _map_call(items='("a", "b")'),
    "items a generator": _map_call(items='(d for d in ["a", "b"])'),
    "done of the enclosing loop": _MAP_LOOP_CONTROL.format(control="done"),
    "cont of the enclosing loop": _MAP_LOOP_CONTROL.format(control="cont"),
    "item kept and used after the map": '''
    kept = []
    def work(d):
        kept.append(d)
        return probe("python", "probe.py", d)
    parallel_map(dirs, work, max=2, parallel=2, workspace=lambda d: d)
    word = concat(kept[0], "!")  # here
    return length(dirs)
''',
}


@pytest.mark.parametrize(("case", "code"), [
    ("body not callable", "python_match_binder_required"),
    ("body takes no parameter", "python_match_binder_required"),
    ("body takes two", "python_match_binder_required"),
    ("workspace not callable", "python_match_binder_required"),
    ("workspace takes no parameter", "python_match_binder_required"),
    ("max=0", "python_parallel_map_bound_invalid"),
    ("max=True", "python_parallel_map_bound_invalid"),
    ("max=2.0", "python_parallel_map_bound_invalid"),
    ("max traced", "python_parallel_map_bound_invalid"),
    ("parallel=0", "python_parallel_map_bound_invalid"),
    ("parallel traced", "python_parallel_map_bound_invalid"),
    ('parallel="2"', "python_parallel_map_bound_invalid"),
    ("workspace calls a command", "python_parallel_map_workspace_effect"),
    ("items []", "python_parallel_map_items_untyped"),
    ('items ["a", 1]', "python_parallel_map_items_untyped"),
    ("items a traced str", "python_parallel_map_items_untyped"),
    ("items a tuple", "python_parallel_map_items_untyped"),
    ("items a generator", "python_parallel_map_items_untyped"),
    ("done of the enclosing loop", "python_loop_control_owner_mismatch"),
    ("cont of the enclosing loop", "python_loop_control_owner_mismatch"),
    ("item kept and used after the map", "python_scope_escape"),
])
def test_parallel_map_refusals_while_tracing_name_the_python_line(tmp_path, case, code):
    source = ('''
probe = Command("probe", returns=int)
@workflow
def run(dirs: list[str], limit: int, note: str) -> int:
''' + _MAP_SOURCES[case])
    with pytest.raises(PythonFrontendError) as error:
        compile_source(tmp_path, source)
    line = (tmp_path / "sample.py").read_text().splitlines()[error.value.site.line - 1]
    assert (error.value.code, "# here" in line) == (code, True)


@pytest.mark.parametrize(("bound", "named"), [("limit", "`limit`"), ("limit + 1", "a traced value")])
def test_a_traced_bound_is_described_not_printed(tmp_path, bound, named):
    with pytest.raises(PythonFrontendError) as error:
        compile_source(tmp_path, f'''
    probe = Command("probe", returns=int)
    @workflow
    def run(dirs: list[str], limit: int) -> list[int]:
        return parallel_map(dirs, lambda d: probe("python", "probe.py", d), max={bound}, parallel=2,
                            workspace=lambda d: d)
    ''')
    assert ("Expr(" in error.value.message, named in error.value.message) == (False, True)


@pytest.mark.parametrize("call", ["any_of(flag)", "all_of(count)", "all_of(True)"])
def test_one_argument_that_is_not_a_list_keeps_the_thunk_hint(tmp_path, call):
    with pytest.raises(PythonFrontendError, match="python_when_thunk_required"):
        compile_source(tmp_path, f'''
    @workflow
    def run(flag: bool, count: int) -> bool:
        return {call}
    ''')


def test_module_level_pure_helper_refuses_scoped_operands():
    escaped = Expr("ref", ("_case0",), str, _scope=TraceScope())
    with pytest.raises(PythonFrontendError, match="python_scope_escape"):
        concat([escaped])


def test_boolean_thunks_short_circuit(tmp_path):
    source = '''
    p = Prompt(text="Check {task}", fills={"task": Text}, returns=bool)
    agent = Provider("trace")
    @workflow
    def run(use_all: bool) -> bool:
        return when(use_all,
            then=lambda: all_of(
                lambda: agent(p(task="all-first")),
                lambda: agent(p(task="all-second"))),
            else_=lambda: any_of(
                lambda: agent(p(task="any-first")),
                lambda: agent(p(task="any-second"))))
    '''
    _, _, built = compile_source(
        tmp_path, source, providers={"providers.trace": "stub"}
    )

    events = []
    result = _provider_run(built.program, {"use_all": True}, events)
    assert result.value is False
    assert events == ["all-first"]

    events.clear()
    result = _provider_run(built.program, {"use_all": False}, events)
    assert result.value is True
    assert events == ["any-first"]


def test_eager_branches_and_escaped_binders_refuse(tmp_path):
    eager = '''
    p = Prompt(text="Evaluate {task}", fills={"task": Text}, returns=str)
    agent = Provider("trace")
    @workflow
    def run(flag: bool) -> str:
        result = agent(p(task="already-recorded"))
        return when(flag, then=result, else_=lambda: "else")
    '''
    with pytest.raises(PythonFrontendError, match="python_when_thunk_required"):
        compile_source(tmp_path / "eager", eager,
            providers={"providers.trace": "stub"})

    wrong_thunk_arity = '''
    @workflow
    def run(flag: bool) -> int:
        return when(flag, then=lambda value: value, else_=lambda: 0)
    '''
    with pytest.raises(PythonFrontendError, match="python_when_thunk_required"):
        compile_source(tmp_path / "wrong-arity", wrong_thunk_arity)

    escaped = '''
    captured = []
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad

    def keep(value):
        captured.append(value)
        return "kept"

    @workflow
    def run(value: Outcome) -> str:
        match(value,
            Good=lambda good: keep(good),
            Bad=lambda bad: "bad")
        return captured[0].text
    '''
    with pytest.raises(PythonFrontendError, match="python_scope_escape"):
        compile_source(tmp_path / "escaped", escaped)


@pytest.mark.parametrize(("expression", "result_type", "providers"), [
    ("Box(value=captured[0])", "Box", None),
    ("[captured[0]]", "list[Outcome]", None),
    ("concat(captured[0])", "str", None),
    ("captured[0] + \"suffix\"", "str", None),
    ("agent(p(task=captured[0]))", "str", {"providers.trace": "stub"}),
    ("agent(p(task=\"ok\"), model=captured[0])", "str", {"providers.trace": "stub"}),
    ("helper(captured[0])", "Outcome", None),
])
def test_escaped_binders_refuse_inside_nested_runtime_values(
    tmp_path, expression, result_type, providers
):
    source = f'''
    captured = []
    p = Prompt(text="Evaluate {{task}}", fills={{"task": Text}}, returns=str)
    agent = Provider("trace")
    @record
    class Box:
        value: str
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad
    @workflow
    def helper(value: Outcome) -> Outcome:
        return value
    def keep(value):
        captured.append(value)
        return "kept"
    @workflow
    def run(value: Outcome) -> {result_type}:
        match(value, Good=lambda good: keep(good), Bad=lambda bad: "bad")
        return {expression}
    '''
    with pytest.raises(PythonFrontendError, match="python_scope_escape") as error:
        compile_source(tmp_path, source, providers=providers)
    assert error.value.site.path == str(tmp_path / "sample.py")


def test_match_binder_captured_by_sibling_arm_refuses(tmp_path):
    source = '''
    captured = []
    @variant
    class Good:
        text: str
    @variant
    class Bad:
        reason: str
    Outcome = Good | Bad
    def keep(value):
        captured.append(value)
        return "kept"
    @workflow
    def run(value: Outcome) -> str:
        return match(value,
            Good=lambda good: keep(good),
            Bad=lambda bad: captured[0].reason)
    '''
    with pytest.raises(PythonFrontendError, match="python_scope_escape"):
        compile_source(tmp_path, source)


@pytest.mark.parametrize("nested", [False, True])
def test_discarded_workflow_calls_propagate_declared_argument_context(tmp_path, nested):
    invocation = "consume(choice)"
    if nested:
        invocation = f"when(enabled, then=lambda: {invocation}, else_=lambda: 0)"
    source = f'''
    @variant
    class A:
        value: int
    @variant
    class B:
        value: int
    @variant
    class C:
        value: int
    First = A | B
    Second = A | C
    @workflow
    def consume(value: First) -> int:
        return match(value, A=lambda a: a.value, B=lambda b: b.value)
    @workflow
    def run(flag: bool, enabled: bool) -> int:
        choice = when(flag, then=lambda: A(value=1), else_=lambda: A(value=2))
        {invocation}
        return 1
    '''
    _, _, built = compile_source(tmp_path, source)
    for flag in (False, True):
        for enabled in (False, True):
            assert evaluate_closed_program(built.program,
                {"flag": flag, "enabled": enabled}).value == 1


@pytest.mark.parametrize("nested", [False, True])
def test_discarded_provider_calls_propagate_declared_fill_context(tmp_path, nested):
    invocation = "agent(p(choice=choice))"
    if nested:
        invocation = f"when(enabled, then=lambda: {invocation}, else_=lambda: 0)"
    source = f'''
    @variant
    class A:
        value: int
    @variant
    class B:
        value: int
    @variant
    class C:
        value: int
    First = A | B
    Second = A | C
    p = Prompt(text="Inspect {{choice}}", fills={{"choice": Value[First]}}, returns=int)
    agent = Provider("trace")
    @workflow
    def run(flag: bool, enabled: bool) -> int:
        choice = when(flag, then=lambda: A(value=1), else_=lambda: A(value=2))
        {invocation}
        return 1
    '''
    _, _, built = compile_source(tmp_path, source, providers={"providers.trace": "stub"})
    events = []
    def perform(node, operands, identity, _owner, _reader):
        events.append([value.value for value in operands])
        return coerce_evaluated_value(7, node["result"], dependencies={identity})
    for flag in (False, True):
        for enabled in (False, True):
            events.clear()
            assert evaluate_closed_program(built.program,
                {"flag": flag, "enabled": enabled}, effect_handler=perform).value == 1
            expected = [[{"variant": "A", "value": 1 if flag else 2}]] if not nested or enabled else []
            assert events == expected
