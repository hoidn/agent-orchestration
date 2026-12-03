# Python Frontend: Parallel Map Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** selected 2026-12-02 by the owner; built (Tasks 1 to 8), independently reviewed and revised, merged to `main` (see the [ledger](#ledger)).

**Goal:** a Python workflow that runs the items of a list side by side, each
in its own directory, with `parallel_map`; reads the result with `first`,
`rest` and `or_else`; and combines traced Booleans with `&`, `|` and `~`.

**Approach:** `parallel_map` follows its sibling `loop` through
`orchestrator/py`: the body is traced once in its own region with the item
bound, the map is one more expression kind, and one writer method emits
`list/map-effect` with `:parallel` and `:workspace`. The frontend adds no form
to the language and no process to a run. It refuses only what the design's
table gives it; every other refusal stays the compiler's or the runtime's.

**What this approach makes harder:** see
[What This Plan Makes Harder Later](#what-this-plan-makes-harder-later). In
short: the generated text of a map is fixed by the first source that uses it;
the body cannot be specialised per item; and a program that holds a run
reference cannot hold a Python map.

**Tech stack:** Python 3.11+, pytest, the existing compiler and evaluated
runtime, stand-in commands.

**Spec:** [Python frontend design](../design/python_workflow_frontend.md),
subsections [Parallel Map](../design/python_workflow_frontend.md#parallel-map)
and recommendation 1 of
[Control Flow](../design/python_workflow_frontend.md#control-flow), and tranche
C of the
[roadmap's extension of Phase 4](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#extension-of-phase-4).
Where the two disagree with the code,
[this plan's corrections](#where-the-design-and-the-code-differ) govern once
the coordinator has ruled on them.

## Scope

Tranche C: `parallel_map(items, body, *, max, parallel, workspace, name=None)`;
`first`, `rest` and `or_else`; `&`, `|` and `~` on traced Booleans; every
refusal of the design's table at the place the table gives it; the roadmap
row's exit test.

Not in this plan, and nothing here is shaped for them: the reference workflow
pairs under `workflows/examples/`, the rewrite of the guide for one file, the
packaging case and the authoring check (tranches D and E, which are not
selected); the serial `list/map-effect` and the pure `list/map`; the item's
index; a provider chosen per item as data; `Agent`; procedure references. The
question of who the Python frontend is for stays open with the owner; this
plan does not answer it.

## What The Owner Can Do After It

Write a workflow in Python whose steps run side by side:
`parallel_map(repos, check, max=8, parallel=2, workspace=lambda repo: repo)`,
with a function defined in the workflow body as the work per item. Kill the
run and resume it with `orchestrator resume`; a committed step is not
dispatched again. Read the first verdict out of the result with
`or_else(first(verdicts), fallback).accept`, and write a two-of-three majority
as `(f.accept & a.accept) | (f.accept & n.accept) | (a.accept & n.accept)`.

## Global Constraints

- No provider spend and no real CLI. Every check uses stand-in commands.
- No new module in `orchestrator/py`, no dependency, and no change to any
  file under `orchestrator/workflow_lisp`, `orchestrator/workflow` or
  `orchestrator/contracts` (design, "What Must Not Change", points 1 and 5).
  No new test module: every test joins the module that holds its siblings.
- No Python source that builds today changes its generated text or its
  `source-map.json` (point 3). The [gate](#gate) checks both.
- The frontend refuses only the cases of the design's table (point 4).
- Each addition is its own function. `ModuleGenerator._expression` and the
  closure `collect` of `binding_expectations` gain one line of dispatch each;
  `Trace.validate_value` and `Trace.expression` gain a kind in an existing
  set and no branch. By ruff's McCabe count at the base, the four are at 42,
  32, 14 and under 6, in that order; no new function may pass 6.
- No test asserts prompt wording.
- Commands run from the worktree root with the worktree on `PYTHONPATH`,
  since the editable install on this machine points at another checkout, and
  with a fresh short basetemp:

```sh
W=/home/ollie/Documents/agent-orchestration/.worktrees/py-pmap
PY=/home/ollie/miniconda3/bin/python
B=/tmp/claude-1000/pm$$ && mkdir -m 700 $B
cd $W && PYTHONPATH=$W $PY -m pytest -q --basetemp=$B/t <selector>
```

  Remove `$B` afterwards (`chmod -R u+rwx $B` first if `rm -rf` refuses).
- Each task ends in a commit made with pathspecs (`git add` new files, then
  `git commit -m "<message>" -- <paths>`), with no assistant attribution and
  no `git stash`. Run `pytest --collect-only -q` on every test module a task
  adds tests to.

## Review Focus

Inputs the design implies and a person is likely to meet. Each has its test in
the task named.

1. A map inside a loop body whose work per item calls `done` of that loop. It
   is refused while tracing; a loop written inside the work per item keeps its
   own `cont` and `done`. Tasks 3 and 4.
2. A workspace callback that calls a command to learn its directory. Refused
   while tracing. Task 4.
3. One function used as the work of two maps. It is traced twice, with
   distinct item binders and step names. Task 3 (the mirror).
4. A value bound before the map and read inside the work per item, whose type
   comes from that use. Task 3.
5. A workspace that is the same directory for every item
   (`workspace=lambda r: "reviews"`). It builds, and the runtime refuses before
   any item starts. Task 7.
6. A forgotten pair of parentheses around a comparison beside `&`. It fails
   at build, never silently. Task 1.
7. `for r in PANEL:` over a Python list. It is legal Python, runs the items
   one after another and has no diagnostic; the guide names it. Task 8.

## Points Settled From The Code

Each was read from the code or checked with a provider-free probe at commit
`61220d3d6` (hand-written `.orc` in the shape the emitter will write, module
`py/sample`, compiled with `build_closed_program_bundle`; or a run through the
public commands in a scratch directory).

| Point | Decision | Evidence |
| --- | --- | --- |
| What the map writes | `(list/map-effect ((_item0 ITEMS)) :max N :parallel K :workspace E REGION)`, bound as `_parallel_map`. `REGION` is the work per item as every region is written, `(let* (...) result)`. A Python list is written in place as `(list ...)` | Probe: a literal list of two records, `:workspace _item0.dir` and a `let*` body with one command build |
| What the parent trace validates | The items only. The work per item and the workspace are regions with their own scope, as the arms of `when` are; validating them from the parent would refuse the map's own result as `python_scope_escape` | `Trace.expression` and `Trace.validate_value` each decide by kind which arguments belong to the parent |
| How the workspace reads the item | `Trace.region` makes a fresh binder for each call. `loop` solves its second callback by an alias in the generated text (`(let* ((_exhausted0 _loop0)) ...)`). The map writes `:workspace _item0.dir` as the design shows, so `region` takes the binder already made | `Trace.region`; the `loop` branch of `ModuleGenerator._expression` |
| How `cont` and `done` of an enclosing loop are refused | The work per item is traced with no loop owner. `cont` and `done` already refuse when there is none (`python_loop_control_owner_mismatch`), at the line of the call. A loop written inside the work per item sets its own owner | `cont`, `done`, `Trace.child` |
| How a use of the item outside the map is refused | The item is a reference in the region's scope; `Trace._validate_scope` refuses it anywhere else (`python_scope_escape`) | `Trace.region`, `Trace._validate_scope` |
| What a callback of the wrong shape gives | `Trace.region` refuses it with `python_match_binder_required`, the code `loop` gives for its body | `Trace.region` |
| Where the compiler reports a boundary refusal | At the map form, not at the call inside it. The line shown is therefore the `parallel_map(` call | Probes: a phased call, `:continue-session` and `request-input` in the body give `parallel_provider_boundary`, `parallel_session_append_boundary` and `parallel_host_input_boundary`, each at the first character of `(list/map-effect` |
| Where the compiler reports a workspace of the wrong type | At the first character of the workspace expression (`pure_expr_operand_type_mismatch`). The line shown is that of the smallest source-map entry there: the workspace callback's line for an expression made in the callback (`length(dirs)`), and the `parallel_map(` line for one that begins with the item (`r.count`), since the item's name carries the line of the call that bound it. A Python literal is given the workflow's `def` line by `ModuleGenerator.expression`, so the writer drops that entry and the map's line is shown, as `emit_provider_option` does for its values | Probes: `:workspace _item0.count` and `:workspace 3`; `Trace.region`, `remap_compiler_error` |
| What the compiler would say where the design has the frontend refuse | A workspace with an effect: `list_map_effect_workspace_invalid`. An empty list as the source: `list_empty_type_context_required` | Probes |
| What builds beside or inside a map | A map in a map (`_item0`, `_item1`); a loop inside the work per item; a two-turn call and a forked call in it; the map's result as a `:value` fill; a map in a program that also asks for host input and makes a phased call outside it | Probes |
| A field of `or_else(...)` | `.orc` reads a field of a name only. `Expr.__getattr__` already binds any other base as `_v` first, so `or_else(first(xs), fallback).accept` needs nothing new | Probe: the unbound form is refused (`type_expression_invalid`), the bound form builds |
| How a test can run a map | Only through the runtime. `evaluate_closed_program` with an effect handler refuses a parallel map (`unsupported body kind 'par-map'`). So the map's text is checked against a hand-written mirror by digest, and its behaviour through `py run` | Probe |
| How the kill is made deterministic | `Batch` of `tests/workflow_evaluated_parallel_kill_helpers.py` with `items=("a", "b")` and `waits={("b", "first"): 1}`, and a hold on `("b", "second")`: item `b` writes its first result only after item `a` has committed, then blocks in its second step and publishes the marker; `kill_at` kills the process tree | Probe on a hand-written `.orc` in the generated shape: two commits at the kill, values 1 and 20; after `resume`, value `[1, 21]` and dispatch counts 1, 1 and 2 |
| Whether `py run` can be killed and resumed this way | Yes. `kill_at` with `["py", "run", "--no-chat", "wf.py"]` finds the stand-in's parent to be the launched process; the command manifest is found beside the source; `resume` completes after the Python source is deleted | Probe with a serial Python workflow |
| Whether a list longer than `max` is refused at build when it is a literal | No. `list_map_effect_cap_exceeded` is a run-time refusal for a literal list too | `typecheck_structural_values.py` |
| `cont(x) \| done(y)` once `\|` exists | Still refused: the result is an operator expression, so the two controls are not in tail position (`python_loop_control_not_tail`). Today it is Python's `TypeError` | `Trace.run`, `_tail_controls` |
| What the coverage test needs | `and`, `or`, `list/head`, `list/rest`, `or-else` and `list/map-effect` move from `FORMS_NOT_EXPOSED` to `FORMS_WRITTEN`; `(list/map-effect, :max)`, `:parallel` and `:workspace` join `KEYWORDS_WRITTEN`; `FIXTURE` uses each new construct, since its third test reads back what is written | `tests/test_workflow_python_language_coverage.py` |
| Whether the compiler changes | It does not. No file outside `orchestrator/py` and the tests changes | The files of the tasks below |

## Where The Design And The Code Differ

For the coordinator to rule on. Each item says what the plan does meanwhile.
None blocks a task; items 1, 2 and 5 fix generated text, code names or a
stated limit, so a different ruling is cheapest before Task 3 starts.

1. **Footprint: two more places in `trace.py`.** The design lists "one
   function in `trace.py`; one branch each in `emit.py`'s `_expression` and
   `binding_expectations` and in `Trace.validate_value`; three one-line
   helpers; the exports". The code needs two things more. `Trace.region`
   takes the item binder already made, so that the workspace reads the same
   name as the work per item; the alternative that leaves `region` alone is
   the alias `loop` writes, which would give `:workspace (let* ((_workspace0
   _item0)) _workspace0.dir)` in every generated map. And `Trace.expression`
   has its own choice, by kind, of which arguments the parent validates; the
   map joins it as well as `validate_value`. Both joins are a kind added to an
   existing set, with no new branch. In `emit.py` the branch of
   `binding_expectations` is in its closure `collect` and needs the closure
   `collect_region`, so the dispatch hands both to the new method. **The plan
   builds the direct form (`:workspace _item0.dir`).** The text is fixed for
   good by the first source that uses a map, since it is covered by the
   program digest.
2. **The refusal table names one code.** The design's "while tracing" row
   names `python_scope_escape` only. The plan uses two existing codes and
   three new ones: a callback of the wrong shape, `python_match_binder_required`
   (what `loop` gives; its message says "Control callbacks require one named
   binder"); `cont` or `done` of an enclosing loop, `python_loop_control_owner_mismatch`
   (its message says the call "requires an active loop body", which reads
   oddly inside a loop; the plan does not change the message); `max` or
   `parallel` not a positive integer, `python_parallel_map_bound_invalid`; a
   workspace that performs an effect, `python_parallel_map_workspace_effect`;
   an item type that cannot be read, `python_parallel_map_items_untyped`.
3. **Two trace-time refusals repeat a compiler refusal.** The table has the
   frontend refuse a workspace that performs an effect and an empty Python
   list. The compiler refuses both as well (`list_map_effect_workspace_invalid`,
   `list_empty_type_context_required`), and the design's own rule is that the
   frontend checks nothing the compiler owns. **The plan follows the table.**
   Both fall under that rule's two exceptions: the frontend needs the item's
   type to give the item its fields, and a workspace that bound a step cannot
   be written as one expression. The workspace check is "the callback bound
   nothing", so it also refuses a pure value the tracer binds (a field of a
   computed value); the message says so. The item-type refusal covers more
   than the table's one case: an empty list, a list whose values are of two
   types or are enum members, and a traced value not typed as a list.
4. **"Shown at the Python line" is the map's line for a refusal in the
   body.** The compiler reports a phased call, host input or
   `continue_session` in the body at the map form, so the person sees the
   `parallel_map(` call and not the call inside the work per item. A workspace
   of the wrong type is shown at the workspace callback's line when the
   expression is made there, at the `parallel_map(` line when it begins with
   the item, and, by a two-line change in the writer, at the map's line when
   it is a Python literal (without the change, the workflow's `def` line).
5. **Two cases of the "at compile" row cannot be reached from a Python
   source, and one is wider than the row says.** `parallel_agent_boundary`
   needs an agent value, which Python cannot hold. The run-reference
   restrictions reach Python only through `import_orc` of a module that holds
   a run reference, and there the restriction is total: beside a run
   reference a map's body must be one call, and the emitter binds every
   effect in `let*`, so every Python map in such a program is refused
   (`list_map_effect_body_unsupported`; probed with a hand-written `.orc`:
   the `let*` body is refused and the bare call builds). **The plan builds
   nothing for it and tests neither case**; the guide states the limit.
   Lifting it means writing a one-step body in place, which changes the
   generated text and the step identities of every map and is a design
   decision, not a correction.
6. **The tests are not where the footprint puts them.** The design has "cases
   in the control module; one public-command case with a kill and a resume".
   A parallel map cannot be evaluated in process with an effect handler, so
   the control module holds the pure cases and the build-level cases, the
   map's text is compared with a hand-written mirror by digest in the
   procedures module, the compiler's refusals are checked for their line in
   the build module, and everything that runs is in the CLI module.
7. **A list given as Python values is typed for the map only.** `first`,
   `rest` and `or_else` read the type of a traced list (`T | None`, the list's
   type, and `T`). Given a Python list they carry no type, as `take` does
   today, and the compiler checks the result; a field read then needs the
   value typed some other way.

## Files Changed

| File | Change | Why there |
| --- | --- | --- |
| `orchestrator/py/trace.py` | `Expr.__and__`, `__rand__`, `__or__`, `__ror__`, `__invert__`; `first`, `rest`, `or_else`, `_item_type`; `parallel_map` and its two checks; `binder=` on `Trace.region`; the kind `parallel_map` in the sets of `Trace.expression` and `Trace.validate_value` | The siblings are the comparison operators on `Expr`, `length` and `take`, and `loop` |
| `orchestrator/py/emit.py` | `ModuleGenerator.emit_parallel_map` and `parallel_map_expectations`; one line of dispatch in `_expression` and one in `collect` | `emit_provider` and `emit_boolean_thunks` are writer methods of their own with one line of dispatch |
| `orchestrator/py/__init__.py` | `parallel_map`, `first`, `rest`, `or_else` in the import and in `__all__` | The exports |
| `tests/test_workflow_python_control.py`, `tests/test_workflow_python_procedures.py`, `tests/test_workflow_python_build.py`, `tests/test_workflow_python_cli.py`, `tests/test_workflow_python_language_coverage.py` | Cases | Each beside the cases of the same kind |
| The documents of Task 8 | Passages named there | |

`orchestrator/py/declarations.py`, `diagnostics.py`, `names.py`, `build.py`,
`imports.py` and `_worker.py` do not change.

## Before The First Task

`BASE` is the branch's last commit before Task 1; it differs from `61220d3d6`
in documents only. Keep one scratch directory `S` (`mkdir -m 700` under
`/tmp/claude-1000/`) until the [gate](#gate).

- [ ] **Record the two tracked examples at the base**, from an empty
  directory inside `S`:

```sh
PYTHONPATH=$W $PY -m orchestrator py check $W/workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file $W/workflows/examples/python_command_loop.commands.json
PYTHONPATH=$W $PY -m orchestrator py check $W/workflows/examples/durable_host_input/approval.py
```

  Keep each `program_digest`, `build_key` and the last component of
  `snapshot_path`. At `61220d3d6` they were `sha256:2652f56c…`,
  `bf30b0f1ad3f5ed0`, `082ba09d…` and `sha256:0461787a…`, `bb67479f45ab2181`,
  `688e7509…`.

- [ ] **Record what the base writes for the coverage fixture.** Save the
  base's fixture and this script in `S`, and run the script with the base's
  code:

```sh
git -C $W show $BASE:tests/test_workflow_python_language_coverage.py > $S/base_coverage.py
cat > $S/emit_fixture.py <<'EOF'
"""Write the .orc text and the source-map entries that the code on PYTHONPATH generates for a coverage FIXTURE."""
from dataclasses import asdict
import importlib.util, json, shutil, sys
from pathlib import Path
from tests.test_workflow_python_declarations import generate

fixture_module, root, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
spec = importlib.util.spec_from_file_location("base_coverage", fixture_module)
coverage = importlib.util.module_from_spec(spec); spec.loader.exec_module(coverage)
shutil.rmtree(root, ignore_errors=True); root.mkdir(parents=True)
(root / "external.md").write_text("Review the input")
_module, generated, _request = generate(root, coverage.FIXTURE, providers={"providers.review": "codex"},
                                        prompts={"prompts.review": {"asset_file": "external.md"}})
out.write_text(generated.source_path.read_text() + "\n" + json.dumps([asdict(e) for e in generated.source_map.entries], indent=1))
EOF
cd $W && PYTHONPATH=$W $PY $S/emit_fixture.py $S/base_coverage.py $S/gen $S/base.txt
```

  The script was run twice at `61220d3d6` and gave identical files. The same
  `$S/gen` is used for every later run, so the paths in the entries agree.

## Tasks

Tasks 1, 2 and 3 run in that order: they share `trace.py` and the coverage
module. After Task 3, Tasks 4, 5 and 6 touch disjoint files and can run in
parallel (Task 4: `trace.py` and the control module; Task 5: `emit.py` and the
build module; Task 6: the CLI module). Task 7 adds to the CLI module and
follows Task 6, by the same implementer if possible. Task 8, the documents,
is last and has one writer.

Expected effort, in implementer sittings: Task 1, half; Task 2, half; Task 3,
one and a half to two; Task 4, one; Task 5, half; Task 6, one; Task 7, half;
Task 8, one. The independent review is one sitting more.

### Task 1: `&`, `|` and `~` on traced Booleans

**Files:**
- Modify: `orchestrator/py/trace.py` (`Expr`)
- Test: `tests/test_workflow_python_control.py`, `tests/test_workflow_python_language_coverage.py`

**Interfaces:**
- Produces: `a & b` and `a | b` give an `op` expression with the head `and` or `or` and the annotation `bool`, with either operand a Python `bool` (the reflected methods); `~a` gives the `op` expression `not`. Nothing is flattened: `a & b & c` is `(and (and a b) c)`.

- [x] **Step 1: Write the failing tests.** In the control module:

```python
def test_boolean_operators_evaluate_as_and_or(tmp_path):
    # run(a: bool, b: bool, c: bool) -> bool returns (a & b) | (a & c) | (b & c)
    # evaluate_closed_program over the eight inputs: equal to Python's majority of three

def test_negation_and_a_python_bool_operand(tmp_path):
    # run(a: bool, b: bool) -> bool returns ~a | (True & b); over the four inputs: equal to (not a) or b

@pytest.mark.parametrize(("body", "error"), [
    ("count == 1 & flag", LispFrontendCompileError),          # (= count (and 1 flag)): the compiler refuses the operand
    ("count == 1 & other == 2", PythonFrontendError),         # a chained comparison: python_symbolic_coercion
])
def test_a_comparison_beside_an_operator_without_parentheses_fails_at_build(tmp_path, body, error):
    # run(count: int, other: int, flag: bool) -> bool returns the body

def test_or_between_loop_controls_is_still_refused(tmp_path):
    # loop body `lambda s: cont(s) | done(s)`: PythonFrontendError, code python_loop_control_not_tail
```

  In the coverage module, move `and` and `or` from `FORMS_NOT_EXPOSED` to
  `FORMS_WRITTEN` (`"`&` on traced Booleans"`, `"`|` on traced Booleans"`),
  make the entry of `not` read `` "`not_` and `~`" ``, and give `FIXTURE` one
  `&` and one `|`.

- [x] **Step 2: Run.** `tests/test_workflow_python_control.py -k "boolean_operators or negation or without_parentheses or loop_controls"` and the coverage module. Expected: every new control test fails with Python's `TypeError` (in the chained case `1 & other` is evaluated first), and the third coverage test fails.
- [x] **Step 3: Implement.** Five methods on `Expr`, beside the comparison operators: `__and__` and `__or__` through `_binary(..., annotation=bool)`, `__rand__` and `__ror__` with `reverse=True`, `__invert__` as `not_` builds its expression. No change in `emit.py`: an `op` expression is already written as `(HEAD operand ...)`.
- [x] **Step 4: Run** the selectors of Step 2, then the control and coverage modules whole. Expected: pass.
- [x] **Step 5: Commit.**

### Task 2: `first`, `rest` and `or_else`

**Files:**
- Modify: `orchestrator/py/trace.py` (beside `length` and `take`), `orchestrator/py/__init__.py`
- Test: `tests/test_workflow_python_control.py`, `tests/test_workflow_python_language_coverage.py`

**Interfaces:**
- Produces: `first(xs)` writes `(list/head xs)`, typed `T | None` when `xs` is a traced `list[T]` and untyped otherwise; `rest(xs)` writes `(list/rest xs)` with the annotation of `xs`; `or_else(value, fallback)` writes `(or-else value fallback)`, typed `T` when `value` is typed `T | None`, else by the fallback's annotation. `_item_type(annotation)` returns `T` for `list[T]` and `None` otherwise; Task 3 uses it. All three work at module level, as `length` does.

- [x] **Step 1: Write the failing tests.**

```python
def test_first_rest_and_or_else_read_a_list_of_records(tmp_path):
    # @record Verdict(accept: bool)
    # run(xs: list[Verdict]) -> bool returns or_else(first(rest(xs)), Verdict(accept=False)).accept
    # inputs [{"accept": False}, {"accept": True}] give True; [{"accept": True}] gives False

def test_or_else_reads_an_optional_parameter(tmp_path):
    # run(note: str | None) -> str returns or_else(note, "none"); given no value (None) the result is "none"
```

  In the coverage module, move `list/head`, `list/rest` and `or-else` to
  `FORMS_WRITTEN` and use the three in `FIXTURE` (its local variable `first`
  takes another name).

- [x] **Step 2: Run.** `-k "first_rest or or_else"` in the control module, and the coverage module. Expected: `NameError` in the control tests; the third coverage test fails.
- [x] **Step 3: Implement** the three helpers and `_item_type`, and export `first`, `rest` and `or_else`.
- [x] **Step 4: Run** the selectors of Step 2, then the control, coverage and names modules. Expected: pass. If a record list or an absent optional cannot be given to `evaluate_closed_program` as plain values, build the input as `test_take_and_list_reductions_emit_the_list_operators` builds its lists; the assertion does not change.
- [x] **Step 5: Commit.**

### Task 3: `parallel_map`, traced and written

**Files:**
- Modify: `orchestrator/py/trace.py`, `orchestrator/py/emit.py`, `orchestrator/py/__init__.py`
- Test: `tests/test_workflow_python_procedures.py`, `tests/test_workflow_python_control.py`, `tests/test_workflow_python_language_coverage.py`

**Interfaces:**
- Consumes: `_item_type` and `first`, `or_else` of Task 2.
- Produces: `parallel_map(items, body, *, max, parallel, workspace, name=None)`, exported. It returns the name of the bound map, typed `list[R]` when the work per item returns a value typed `R` and untyped otherwise. The expression kind is `parallel_map`, with the items as its first argument (the only one the parent trace validates) and then the body region `(trace, result, binder)`, the workspace expression, `max`, `parallel` and the item type. `Trace.region(..., binder=None)`: a binder already made, used in place of a fresh one.

- [x] **Step 1: Write the failing tests.** In the coverage module, move
  `list/map-effect` to `FORMS_WRITTEN`, add its three keywords to
  `KEYWORDS_WRITTEN`, make the reason of `list/map` read that no reference
  workflow needs a pure map from Python, and give `FIXTURE` one map whose work
  per item is a command and whose workspace reads the item. In the procedures
  module, beside the other mirrors:

```python
def test_generated_mirror_with_parallel_maps(tmp_path):
    # Python:
    #   @record Referee(dir: str, lane: str);  probe = Command("probe", returns=int)
    #   PANEL = [Referee(dir="reviews/r1", lane="fast"), Referee(dir="reviews/r2", lane="slow")]
    #   def review(r):
    #       once = probe("python", "probe.py", r.dir)
    #       return when(r.lane == "fast", then=lambda: once, else_=lambda: probe("python", "probe.py", r.dir, once))
    #   run(extra: list[Referee]) -> int:
    #       counts = parallel_map(PANEL, review, max=4, parallel=2, workspace=lambda r: r.dir)
    #       more = parallel_map(extra, review, max=4, parallel=1,
    #                           workspace=lambda r: concat("reviews/", r.lane), name="more")
    #       return length(counts) + length(more)
    # Mirror, module py/sample, with the generator's binders:
    #   (let* ((_parallel_map (list/map-effect ((_item0 (list (record Referee :dir "reviews/r1" :lane "fast")
    #                                                        (record Referee :dir "reviews/r2" :lane "slow"))))
    #                            :max 4 :parallel 2 :workspace _item0.dir
    #                            (let* ((_probe (command-result probe :argv ("python" "probe.py" _item0.dir) :returns Int))
    #                                   (_when (if (= _item0.lane "fast") _probe
    #                                            (let* ((_probe_2 (command-result probe :argv ("python" "probe.py" _item0.dir _probe) :returns Int)))
    #                                              _probe_2))))
    #                              _when)))
    #          (more (list/map-effect ((_item1 extra)) :max 4 :parallel 1 :workspace (string/concat "reviews/" _item1.lane)
    #                  (let* ((_probe_3 ...as _probe, reading _item1...)
    #                         (_when_2 (if (= _item1.lane "fast") _probe_3 (let* ((_probe_4 ...)) _probe_4))))
    #                    _when_2))))
    #     (+ (list/length _parallel_map) (list/length more)))
    assert (built.program.digest, built.program.sites) == (mirrored.program.digest, mirrored.program.sites)
```

  The mirror is written by hand from the generator's names and its export
  line. A digest that differs for any other reason is a finding to report,
  not a reason to change the mirror. In the control module:

```python
def test_a_binding_read_in_the_work_per_item_takes_its_type_from_that_use(tmp_path):
    # First = A | B and Second = A | C, as in test_contextual_union_flows_from_nested_region_to_ancestor_binding
    # choice = when(flag, then=lambda: A(value=1), else_=lambda: A(value=2))
    # parallel_map(dirs, lambda d: consume(choice), ...) with consume(value: First) -> int: builds
    # (without the expectation it is python_union_owner_ambiguous)

def test_a_map_result_reads_as_a_list_of_the_work_type(tmp_path):
    # @record Checked(passed: bool); the work per item returns a command typed Checked
    # run(dirs: list[str]) -> bool returns or_else(first(parallel_map(...)), Checked(passed=False)).passed: builds

def test_a_map_nests_with_loops(tmp_path):
    # a loop inside the work per item, with its own cont and done; and a map inside a loop body
    # whose result length is the next state: both build
```

- [x] **Step 2: Run.** The coverage module and `-k "parallel_map or work_per_item or map_result or map_nests"` in the two others. Expected: every new test fails with `NameError`.
- [x] **Step 3: Implement in `trace.py`.** `Trace.region` takes `binder=None` and uses it where it made a fresh one. `parallel_map` validates the items in the parent; reads the item type (`_item_type` of a traced value's annotation; `_branch_annotation` of a Python list's values); reserves the map's name (`trace.reserve("parallel_map", name)`) before any callback runs, as `loop` does; traces the work per item with `binder_required=True`, `binder_prefix="item"`, `loop_owner=None` and `loop_state_type=None`; traces the workspace the same way under the binder the first region made; and binds the expression under the reserved name. The kind `parallel_map` joins `when` and `match` in the set of `Trace.expression` that chooses what the parent validates (not its set of tail controls) and `match` in the branch of `Trace.validate_value`, where only the first argument is validated. This task refuses nothing of its own; Task 4 does.
- [x] **Step 4: Implement in `emit.py`.** `emit_parallel_map(self, value, expected)` writes the form: the item binder; the items through `self.expression` with the list of the item type as the expected type; `:max` and `:parallel` as integer text; the workspace through `self.expression`; the work per item through `self.region`, with the element type of `expected`, or of the map's own annotation, as its expected type. One line in `_expression` calls it. `parallel_map_expectations(self, value, annotation, collect, collect_region)` collects the items against the list of the item type and the body region against that same element type; one line in `collect` calls it.
- [x] **Step 5: Run** the selectors of Step 2, then `tests/test_workflow_python_*.py` with `-n 8`. Expected: pass.
- [x] **Step 6: Run the fixture comparison** of [Before The First Task](#before-the-first-task) with this commit's code (`$S/now.txt`) and `cmp $S/base.txt $S/now.txt`. Expected: identical.
- [x] **Step 7: Commit.**

### Task 4: The refusals made while tracing

**Files:**
- Modify: `orchestrator/py/trace.py` (`parallel_map`)
- Test: `tests/test_workflow_python_control.py`

**Interfaces:**
- Produces: three codes, `python_parallel_map_bound_invalid`, `python_parallel_map_workspace_effect` and `python_parallel_map_items_untyped`, each raised from `parallel_map` at the Python line of the call.

- [x] **Step 1: Write the test.** One test, one case per row. The source of each case marks one line with the comment `# here`; the test asserts the code and that the line of the reported site holds the marker.

```python
@pytest.mark.parametrize(("case", "code"), [...])
def test_parallel_map_refusals_while_tracing_name_the_python_line(tmp_path, case, code):
    with pytest.raises(PythonFrontendError) as error:
        compile_source(tmp_path, SOURCES[case])
    line = (tmp_path / "sample.py").read_text().splitlines()[error.value.site.line - 1]
    assert (error.value.code, "# here" in line) == (code, True)
```

| Case | Code | Line marked |
| --- | --- | --- |
| `body` is not callable; takes no parameter; takes two | `python_match_binder_required` | The `parallel_map(` call |
| `workspace` is not callable; takes no parameter | `python_match_binder_required` | The call |
| `max=0`; `max=True`; `max=2.0`; `max=limit`, a traced value; `parallel=0`; `parallel="2"` | `python_parallel_map_bound_invalid` | The call |
| The workspace calls a command | `python_parallel_map_workspace_effect` | The call |
| The items are `[]`; `["a", 1]`; a traced `str` | `python_parallel_map_items_untyped` | The call |
| The work per item, inside a loop body, returns `done(...)` of that loop; the same with `cont(...)` | `python_loop_control_owner_mismatch` | The `done(` or `cont(` call |
| The item is kept in a Python list by the work per item and used after the map in an expression (`concat(kept[0], "!")`) | `python_scope_escape` | The line of that expression |

- [x] **Step 2: Run.** `-k refusals_while_tracing`. Expected: the cases of the three new codes fail (the bound and item cases reach the compiler or build; the workspace case writes a name that is not bound); the shape, loop-control and escape cases pass, since Task 3's regions already refuse them. If one of those passing cases reports another line than the table's, report it before changing anything.
- [x] **Step 3: Implement.** In `parallel_map`: a bound must be an `int` that is not a `bool` and is above zero; an item type that is `None` is refused; a workspace region that holds a binding is refused, with a message that says the workspace must be one pure expression of the item and that a step or a bound value was found. Each check is one function or one `if`; `parallel_map` stays at 6 or under.
- [x] **Step 4: Run** the selector of Step 2, then the control module. Expected: pass.
- [x] **Step 5: Commit.**

### Task 5: The compiler's refusals, shown at a Python line of the map

**Files:**
- Modify: `orchestrator/py/emit.py` (`emit_parallel_map`)
- Test: `tests/test_workflow_python_build.py`

- [x] **Step 1: Write the test**, through `build(source, workspace_root=..., provider_externs_file=...)` as `test_provider_option_refusals_show_the_python_call_line` does, with `parallel_map(` on a line of its own and the workspace callback on another:

```python
@pytest.mark.parametrize(("work", "workspace", "code", "marker"), [
    ('agent(review(task=d), delivery="phased", timeout_sec=60)', "lambda d: d", "parallel_provider_boundary", "parallel_map("),
    ("agent(review(task=d), continue_session=session)", "lambda d: d", "parallel_session_append_boundary", "parallel_map("),
    ('match(ask("Go on?", returns=str), ANSWERED=lambda a: a.value, CANCELLED=lambda c: "no", EXPIRED=lambda e: "no")',
     "lambda d: d", "parallel_host_input_boundary", "parallel_map("),
    ('agent(review(task=d))', "lambda d: length(dirs)", "pure_expr_operand_type_mismatch", "workspace="),
    ('agent(review(task=d))', "lambda d: 3", "pure_expr_operand_type_mismatch", "parallel_map("),
])
def test_parallel_map_compile_refusals_show_a_python_line_of_the_map(tmp_path, work, workspace, code, marker):
    # review = Prompt(text="Review {task}", fills={"task": Text}, returns=str); agent = Provider("review")
    # run(dirs: list[str], session: str) -> list[str] returns
    #     parallel_map(
    #         dirs, lambda d: {work}, max=4, parallel=2,
    #         workspace={workspace},
    #     )
    diagnostic = error.value.diagnostics[0]
    line = source.read_text().splitlines()[diagnostic.span.start.line - 1]
    assert (diagnostic.code, marker in line) == (code, True)
```

- [x] **Step 2: Run.** `-k parallel_map_compile_refusals`. Expected: the first four pass on Task 3's code; the fifth fails, showing the workflow's `def` line. If one of the four fails, the compiler reports that refusal elsewhere than the probes found: report it and stop, since [difference 4](#where-the-design-and-the-code-differ) then needs a ruling.
- [x] **Step 3: Implement.** In `emit_parallel_map`, a workspace that is not an `Expr` leaves no source-map entry of its own: note the number of entries, write it, and delete the entries that call appended, as `emit_provider_option` does.
- [x] **Step 4: Run** the selector, then the build module, then the fixture comparison of Task 3, Step 6. Expected: pass; identical.
- [x] **Step 5: Commit.**

Not tested, with the reason: `parallel_agent_boundary` and the run-reference
rule, which no Python source can reach without an imported `.orc` module
built for the purpose ([difference 5](#where-the-design-and-the-code-differ)).

### Task 6: The exit test: killed in the map, resumed, nothing committed dispatched again

**Files:**
- Test: `tests/test_workflow_python_cli.py`

**Interfaces:**
- Consumes: Task 3. Reuses `Batch` and `committed` from `tests/workflow_evaluated_parallel_kill_helpers.py`, and `kill_at` and `resume` from `tests/workflow_evaluated_recovery_helpers.py`.

The Python source, `wf.py`, held in the test module:

```python
from orchestrator.py import Command, parallel_map, when, workflow

step = Command("step", returns=int)


def work(repo):
    once = step("python", "step.py", repo, "first")
    return when(repo == "b",
                then=lambda: step("python", "step.py", repo, "second", once),
                else_=lambda: once)


@workflow
def run() -> list[int]:
    return parallel_map(["a", "b"], work, max=2, parallel=2, workspace=lambda repo: repo)
```

- [x] **Step 1: Write the test.**

```python
def test_parallel_map_killed_mid_map_resumes_and_dispatches_no_committed_step_again(tmp_path):
```

  It builds `Batch(tmp_path, source=None, items=("a", "b"), waits={("b", "first"): 1})`,
  which makes the workspace, the directories `a` and `b` with a copy of the
  stand-in `step.py` in each, and `commands.json`; and writes `wf.py` into the
  workspace, beside `commands.json`. It writes `hold.json` in the control
  directory as `[["b", "second"]]`, and calls
  `kill_at(batch.ws, batch.control, ["py", "run", "--no-chat", "wf.py"], None, check)`,
  where `check` keeps `committed(batch.snapshot())`; then it removes
  `hold.json`. No manifest flag is given.

  The kill is deterministic by construction, not by timing: item `b` writes
  its first result only once the memo holds one commit (item `a`'s), then
  blocks in its second step and publishes the marker, and only then is the
  process tree killed. It asserts, at the kill:

  - the committed values are 1 and 20, and the run has no terminal row;
  - one start is pending;
  - `Counter(batch.dispatches())` is `{("a", "first"): 1, ("b", "first"): 1, ("b", "second"): 1}`.

  It then deletes `wf.py` and runs `resume(batch.ws, batch.run_root().name)`.
  It asserts, after the resume:

  - exit 0 and the terminal value `[1, 21]`, the results in the order of the items;
  - the first two committed rows are the rows kept at the kill;
  - `Counter(batch.dispatches())` is `{("a", "first"): 1, ("b", "first"): 1, ("b", "second"): 2}`.

  "Dispatches no committed item again" is the last assertion: each step that
  had committed was dispatched once in all, and the one step dispatched twice
  is the step that was running when the run was killed. Each `step.py` is
  named by a relative path, so a command found it only if it ran in its
  item's directory.

- [x] **Step 2: Run.** `tests/test_workflow_python_cli.py::test_parallel_map_killed_mid_map_resumes_and_dispatches_no_committed_step_again`. Expected: pass, since Task 3 is built.
- [x] **Step 3: Show once that it can fail.** Make `work` return `once` for every item: no step blocks, the run ends, and `kill_at` fails with "run missed its window marker". Restore it; commit nothing from this step.
- [x] **Step 4: Commit.**

### Task 7: The runtime's refusals, through `py run`

**Files:**
- Test: `tests/test_workflow_python_cli.py`

- [x] **Step 1: Write the test**, on the workspace `Batch(tmp_path, source=None, items=("a", "b"))` makes, with one command per item:

```python
@pytest.mark.parametrize(("call", "code"), [
    ('parallel_map(["a", "b"], work, max=1, parallel=2, workspace=lambda repo: repo)', "list_map_effect_cap_exceeded"),
    ('parallel_map(["a", "b"], work, max=2, parallel=2, workspace=lambda repo: "a")', "parallel_workspace_shared"),
    ('parallel_map(["a", "missing"], work, max=2, parallel=2, workspace=lambda repo: repo)', "parallel_workspace_missing"),
])
def test_parallel_map_runtime_refusals_start_no_item(tmp_path, call, code):
    # _cli(batch.ws, "py", "run", "--no-chat", "wf.py")
    assert (result.returncode != 0, f"[{code}]" in result.stdout + result.stderr, batch.dispatches()) == (True, True, [])
```

- [x] **Step 2: Run.** `-k runtime_refusals_start_no_item`. Expected: pass; the runtime owns all three. A case that builds but does not refuse is a finding to report.
- [x] **Step 3: Commit.**

### Task 8: The documents and the status lines

**Files:** the documents named below, and this plan's ledger. No code.

The main checkout holds another session's uncommitted edits in `README.md`
(one line in the Experiments table), `docs/index.md`,
`docs/lisp_workflow_drafting_guide.md` (the REPL passages) and
`workflows/README.md`. This task changes other lines of those files and
must not touch those passages. After its commit, run from the worktree root

```sh
git -C /home/ollie/Documents/agent-orchestration diff -- README.md docs/index.md docs/lisp_workflow_drafting_guide.md workflows/README.md | git apply --3way --check -
```

and report its output.

- [x] **Step 1: The guide**, `docs/python_workflow_drafting_guide.md`.
  - A new section, "Run Items Side By Side", after "Call A Provider". Its
    recipe is the Lisp guide's parallel map example in Python: a record
    `Checked`, a command `check`, and
    `parallel_map(repos, lambda repo: check("python", "check.py", repo), max=8, parallel=2, workspace=lambda repo: repo)`,
    with the same `commands.json`, the inputs and a `check.py` in each
    repository directory. It says, in this order: every item needs its own
    directory, which must exist before the run (`mkdir -p`), and the runtime
    creates none; a relative command argument is looked up in the item's
    directory, and no prompt is rewritten, so a prompt that names a file
    needs an absolute path; the result is a list in the order of the items;
    `first`, `rest` and `or_else` read it; the work per item is traced once,
    so it cannot differ by item except through a branch on the item; **a
    Python `for` over a Python list is not a map: it writes one step after
    another and gives no diagnostic**; a program that holds a run reference
    cannot hold a `parallel_map`. For what the runtime does on failure, kill,
    resume and under a spend cap it links to the
    [Lisp guide's recipe](../lisp_workflow_drafting_guide.md#173-parallel-map-target-237)
    and repeats none of it. Run the recipe once in a scratch directory
    (`py run`, then `resume` on the completed run) and record the commands
    and their output in the ledger.
  - In "Author Your Own Workflow": the paragraph that begins "Use lazy when
    branches" gains a sentence on `&`, `|` and `~` and the parentheses a
    comparison needs beside them; the sentence "Pass `name="x"` to an effect
    call, `when`, `match`, `loop` or `ask`" names `parallel_map` too.
  - The last paragraph: "Agent sessions, parallel mapping, macro authoring
    and Python runtime callbacks or ProcRef construction are outside this
    serial frontend" becomes a sentence that leaves out parallel mapping and
    "serial" and names the serial map and the pure map among what Python
    does not write.
- [x] **Step 2: The capability matrix**, row "Typed Python authoring".
  "Implemented serial subset" becomes "Implemented subset, with a parallel
  map"; "Yes within its serial declaration/control/import subset" loses
  "serial". The evidence cell gains this plan and the exit test. The limits
  cell says: `parallel_map` writes the parallel `list/map-effect`, whose
  bounds are those of the row "Evaluated-execution Phase 5 parallel map";
  `first`, `rest`, `or_else` and `&`, `|`, `~` are written; the Python map's
  own evidence is stand-in commands through `py run`, one run killed and
  resumed; "Agent, parallel-map, macro authoring" becomes "Agent, the serial
  and the pure map, macro authoring"; a program with a run reference cannot
  hold a Python map.
- [x] **Step 3: Versioning**, `specs/versioning.md`. The change list gains
  one entry after the three Python entries, "Python authoring: a parallel
  map, list readers and Boolean operators": `parallel_map`, `first`, `rest`,
  `or_else` and `&`, `|`, `~` write `list/map-effect` with `:parallel` and
  `:workspace`, `list/head`, `list/rest`, `or-else`, `and`, `or` and `not`
  (before: `ImportError` or Python's `TypeError`, reported as
  `python_import_or_trace_error`); the three new codes refused while tracing;
  no Python source that builds today changes its generated text, source map
  or program digest; no target and no row in the compatibility table. No
  other passage of that file changes.
- [x] **Step 4: The design**, `docs/design/python_workflow_frontend.md`.
  - Metadata: the status line loses "serial subset" and names the parallel
    map; the "Proposed update" bullet says three parts are built.
  - "Definitions And Symbolic Expressions": the paragraph that begins
    "Supported operator overloads" states `&`, `|`, `~`, `first`, `rest` and
    `or_else` as contract; the paragraph that begins "`bool`, `if`, `while`"
    keeps the keywords `and`, `or` and `not` refused and points to the
    operators.
  - "Branches, Matching And Loops": the paragraph on callbacks names
    `parallel_map`; the paragraph on binder names adds `parallel_map` to the
    callees and `_item<n>` to the counters.
  - "Implementation Evidence And Limits": the paragraph that begins "The
    frontend has no parallel map" is rewritten: the map is built; `Agent` and
    `ProcRef` arguments are not.
  - "Proposed Update": the status paragraphs say tranche C is built under
    this plan; "Parallel Map" opens with "**Built.**" and is corrected by the
    [differences](#where-the-design-and-the-code-differ) as ruled (the codes
    in the refusal table, the line shown, the two unreachable cases and the
    run-reference limit, the footprint); item 1 of the recommendation in
    "Control Flow" is marked built; in "Footprint And Passages To Change When
    Built" the passages this task changed are marked.
  - "Sketch: The Referee Panel": the sentence "It parses as Python and does
    not run today: the frontend has no `parallel_map`" is no longer true.
    Save the sketch in a scratch directory with a `providers.json` that binds
    its three roles, run `py check` on it, and write what that shows: that it
    builds, or the first refusal.
- [x] **Step 5: The roadmap.** The heading of the extension reads "(tranches
  A to C built, D and E proposed)"; its anchor is the explicit
  `extension-of-phase-4`, so no link changes. The status paragraph, row C
  ("selected 2026-12-02; built") and the Phase 4 line under "Routing and
  records" say tranche C is built under this plan. The roadmap records
  statuses and decisions; it passes no verdict on the project's aims.
- [x] **Step 6: The sentences that say "serial".** Each is changed as
  stated; nothing else on its line is.
  - `README.md`: "generated from the [typed Python serial frontend]" loses
    "serial"; the table row "Author a serial workflow in typed Python (it
    generates `.orc`)" loses "serial". The execution-model line, "typed
    Python source -> generated .orc source (optional authoring route)",
    stays true and is not changed. The Experiments table is not touched.
  - `docs/index.md`: "or serial Python generation into the same
    compiler/runtime" loses "serial"; the row "Typed Python Workflows",
    "provider-free build/check/run recipe and serial frontend limits",
    becomes "provider-free build/check/run recipe, the parallel map and the
    frontend's limits".
  - `docs/design/README.md`: "Serial subset implemented" becomes "Subset
    implemented, with a parallel map".
  - `docs/architecture_overview.md`: "ordinary `.orc` for a serial subset"
    becomes "ordinary `.orc` for a subset of the language".
  - `docs/lisp_workflow_drafting_guide.md`: "Its serial subset does not
    expose every Lisp feature" loses "serial"; in the parallel map recipe,
    "Not available inside a parallel map: Python `parallel_map`, an `Agent`"
    loses "Python `parallel_map`, ", and one sentence after the recipe's
    commands says the Python guide writes the same form with `parallel_map`.
  - `workflows/README.md`: "for its serial subset and the local command
    example" loses "serial"; the row "Author a serial workflow in typed
    Python" loses "serial". No registry row is added: this plan tracks no new
    workflow.
  - `specs/cli.md`: no sentence of "Python authoring frontend" becomes
    untrue; it is not changed.
  - Then search once more:
    `grep -rn -i "serial" README.md docs/*.md docs/design/README.md specs workflows/README.md | grep -i python`.
    Each remaining hit is either about host input ("one serial pending
    request") or is listed in the commit message as still true.
- [x] **Step 7: Links.** `PYTHONPATH=. $PY scripts/check_doc_links.py` on every `.md` file this task changed (with no argument the script checks nothing). Expected: `ok`.
- [x] **Step 8: The ledger** gains the "Built" row: the commits of Tasks 1 to 8, the recipe's run of Step 1, the sketch's check of Step 4, and spend, none.
- [x] **Step 9: Commit**, and run the apply check named at the head of this task.

## End-To-End Check

Task 6 is the check the roadmap row asks for, and Task 7 its companion. A
Python workflow with a parallel map of two items in two directories, the
second of which runs two commands, is built and run through `py run` with its
command manifest found beside the source. It is killed while the second
item's second command is running and after two steps have committed, the
Python source is deleted, and `orchestrator resume` finishes the run: the
result is in the order of the items, the committed rows are unchanged, and
only the step that was running is dispatched a second time. Isolated checks
are enough for the rest: the operators and the list readers are pure and are
evaluated in process, and the map's text is compared with hand-written `.orc`
by program digest.

## Gate

The tranche merges as one batch, Tasks 1 to 8.

1. The narrow modules: `tests/test_workflow_python_*.py tests/test_workflow_evaluated_parallel_kill_resume.py tests/test_workflow_lisp_panel_review_example.py tests/test_workflow_host_input_e2e.py` with `-n 8`.
2. `--collect-only -q` on the five test modules that gained tests.
3. The two tracked examples, checked again from the scratch directory of
   [Before The First Task](#before-the-first-task): the same `program_digest`,
   `build_key` and snapshot name as recorded.
4. The fixture comparison: `cmp $S/base.txt $S/now.txt` with the branch's
   last code. The base's fixture uses every construct Python wrote before
   this plan, so identical files are the evidence that no existing source
   changes its generated text or its source map.
5. `git diff --stat $BASE -- orchestrator/workflow_lisp orchestrator/workflow orchestrator/contracts` prints nothing.
6. The sampled suite: `PYTHONPATH=$W $PY -m pytest -q -n 16 --dist=worksteal --sample 10 --basetemp=$B/t`.
7. `scripts/check_doc_links.py` on every changed `.md` file.
8. An independent review of the trace and emitter change, by a reviewer who
   wrote none of it. It reads the diff of `orchestrator/py`; counts the branch
   points of each new function (none above 6) and confirms that `_expression`
   and `collect` gained one line each and `validate_value` no branch; repeats
   items 3 and 4; and makes a mutation pass, one change at a time, naming for
   each the test that fails or reporting that none does:
   - the kind `parallel_map` removed from the set in `Trace.expression`, and from the branch in `Trace.validate_value`;
   - `loop_owner=None` removed from the body's region;
   - the workspace traced under a fresh binder;
   - the dispatch line removed from `collect`;
   - each of the three checks of Task 4 removed;
   - a `bool` accepted as a bound;
   - `:max` and `:parallel` exchanged in the writer;
   - the deletion of a literal workspace's entry removed;
   - `__rand__` removed; `__or__` writing `and`;
   - `first` writing `list/rest`.

**The generated differential is not owed.** `AGENTS.md` asks for it on
compiler changes. This tranche changes no compiler file (item 5): the
frontend adds no form to the language, and the compiler checks everything it
writes. What stands in its place is items 3 and 4, which compare what the
frontend generates before and after for every construct it wrote before, and
the mirror digest case of Task 3, which compares what it generates for the
new construct with hand-written source. A review finding that a file outside
`orchestrator/py` changed reverses this.

When the batch is merged the plan is a finished line of work: run the whole
suite once on `main` (`PYTHONPATH=<main checkout> $PY -m pytest -q -n 16
--dist=worksteal --basetemp=<short>`, in tmux, with about 15 GB free for the
basetemp). A timing test that fails under load is rerun alone, and on the
base, before it is charged to this line.

## What This Plan Makes Harder Later

- The text of a generated map (`:workspace` read directly from the item
  binder, the work per item always a `let*` region, `_item<n>` and
  `_parallel_map`) is covered by the program digest. Changing any of it later
  moves the digest of every Python source with a map and makes its frozen pin
  refuse until a normal build.
- A Python map cannot sit in a program that holds a run reference, because
  its body is never one call. Lifting that changes the text above.
- The work per item is traced once, so Python cannot specialise it per item
  even when the list is literal; a difference between items is a branch.
- A later serial map needs a second function, or optional arguments on a
  function named "parallel".
- A compiler refusal inside the work per item is shown at the map's line
  when the compiler reports it at the map, which it does for the worker
  boundary refusals. The person must find the offending call in the body.
- `&`, `|` and `~` are a second way to write a conjunction beside `all_of`
  and `any_of`, and the precedence of `&` is a trap; the failure is loud but
  the message is the compiler's or the coercion refusal's, not a hint about
  parentheses.
- `first`, `rest` and `or_else` are common words. A workflow file that
  imports them cannot use those names for its own variables without hiding
  them, as with `run`.
- A Python list of enum members, or of values of two types, cannot be the
  source of a map; the author passes a typed parameter instead.
- `Trace.region` now has a caller that supplies the binder. A later change
  to how region binders are numbered must keep that caller's two regions on
  one name.
- The coverage fixture grows by a map, three readers and two operators.

## Not Verified While Planning

- No Python source with `parallel_map` was built: every probe of the map's
  text was hand-written `.orc`. That the tracer and the writer as described
  produce that text is what Task 3's mirror shows.
- That the four compile cases of Task 5 are shown at the lines named was
  reasoned from the positions the compiler reported for hand-written `.orc`
  and from `remap_compiler_error`, not run through the source map.
- That `evaluate_closed_program` takes a list of records and an absent
  optional as plain input values (Task 2).
- That a work per item with no step at all (a pure expression of the item)
  builds as a parallel map's body.
- That the design's referee panel sketch builds once the map exists (Task 8
  checks it).
- The whole of the kill and resume was probed on a hand-written `.orc` with
  the generated binder names, and `py run` under `kill_at` was probed on a
  serial Python workflow; the two together, a Python map killed through
  `py run`, need the code.
- `parallel_agent_boundary` and the run-reference rule were not reached from
  a Python source; the second was probed in `.orc` only.

## Ledger

| Date | Entry | Decision | Authority |
| --- | --- | --- | --- |
| 2026-12-02 | Selection | Tranche C of the roadmap's extension of Phase 4, the parallel map with its list readers and the operators on Booleans, is selected and planned under this plan. Tranches D and E stay proposed. The question of who the Python frontend is for stays open with the owner; the selection does not answer it. No provider spend: every check uses stand-in commands | The owner. Asked "status of python parallel mapping?", the coordinator answered that it was designed and not built and offered: "If you want it built, say so and I'll select tranche C and plan it"; the owner answered "build it" |
| 2026-12-02 | Plan written | Eight tasks. Seven differences between the design and the code are listed for the coordinator's ruling, each with what the plan does meanwhile; none blocks a task. Probes at `61220d3d6`, provider-free; spend: none | The planning session, for the coordinating session |
| 2026-12-02 | Rulings on the seven differences | (1) The map writes the direct workspace form, `:workspace _item0.dir`, through `Trace.region` taking the item's binder; the alias form is not written. (2) The three new codes are `python_parallel_map_bound_invalid`, `python_parallel_map_workspace_effect` and `python_parallel_map_items_untyped`; a wrong callback shape and a `cont` or `done` of an enclosing loop keep the existing codes and messages. (3) The two trace-time refusals that repeat a compiler refusal are built as the design's table has them. (4) A compiler refusal inside the body is shown at the `parallel_map(` call's line. (5) A program that holds a run reference through `import_orc` cannot hold a Python map; nothing is built for it and the guide states the limit; writing a one-step body in place is a design change and is not selected. (6) Tests sit where the plan puts them. (7) A Python list given to `first`, `rest` or `or_else` carries no type, as `take` does. | Coordinator, on the planner's report; the design is corrected to these in Task 8 |
| 2026-12-02 | Built | Tasks 1 to 8 on `python-api/parallel-map`: `fb796b6dc` (1), `d11e35cbf` (2), `a265ef3b1` (3), `79d3f4aeb` (4), `26dd99fa9` (5), `8d0b19dfe` (6), `1b1a636fe` (7), `56c2d96a8` (8). The guide's recipe, run in a scratch directory as the guide gives it (`for r in alpha beta gamma; do mkdir -p repos/$r && cp check.py repos/$r/; done`, `touch repos/beta/README.md`, `python -m orchestrator py run checks.py --input-file inputs.json`): `using commands.json beside checks.py`, three `start` and three `commit` lines for `par-map:_item0[0]` to `[2]`, the result `[{"passed":false,"repo":"repos/alpha"},{"passed":true,"repo":"repos/beta"},{"passed":false,"repo":"repos/gamma"}]`, `ended completed`, exit 0; `resume` of that run printed the same result and `ended completed`, exit 0 (program digest `sha256:e69d266c…`). The referee panel sketch of the design, saved with a `providers.json` binding `providers.claude`, `providers.codex` and `providers.agy` to `claude_unrestricted_workspace`, `codex` and `agy`: `py check` passes (program digest `sha256:ba15abab…`); not run. The independent review and the merge are not recorded here. Spend: none | The documentation session of Task 8, for the coordinating session |
| 2026-12-02 | Reviewed, revised and merged | **Review** (Opus 5.5 high, a reviewer distinct from the implementer, read-only): ready to merge after named test additions. Thirteen shapes built and read (traced and literal lists, field and concatenated workspaces, maps in loops, loops in maps, maps in maps, two maps in one workflow): no wrong text, no binder collision, nothing leaking between a map's body and its surroundings. The plan's mutation list fully killed; of 16 further mutants 10 survived with a visible effect, in how types reach the map and pass through `first`, `rest` and `or_else`. The exit test 15 of 15, and it fails if a committed step is dispatched again. Existing sources byte-identical; no compiler file changed. **Revision** (`1bf1011e7`, `4ac2aa186`, `88f2d1d6b`, `d38716be8`, `aebb068a5`, `2c5330cd2`): tests that kill the ten mutants; a tuple or generator as the items refused as untyped at the map's line; a workspace that is a bare reference shown at the map's line; a traced bound described, not printed; a build test and a guide sentence for calling a workflow per item through a lambda; three cleanups with the generated text unchanged. **Stated limit:** Python code in the body that changes an outside object is traced once and writes what that one trace saw, with no diagnostic. **Checks on the revised tip:** the frontend's modules 309 passed; sampled suite 2,752 passed; the two tracked examples' digests equal the base values. The coordinator read the production diff. The whole suite for the finished line follows the merge. | Coordinator, under `AGENTS.md`'s merge rule (owner, 2026-12-01) |
| 2026-12-02 | Whole suite for the finished line | On a clean checkout of `main` at `57f11ba13`, 16 workers: 27,610 passed, 1,021 skipped, none failed, in 21 minutes 15 seconds. | Coordinator, under `AGENTS.md`'s merge rule (owner, 2026-12-01) |
