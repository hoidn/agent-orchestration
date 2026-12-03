# Python Frontend: Coverage Test And Provider Options Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** selected 2026-12-02 and built the same day, Tasks 1 to 6, independently reviewed and revised, on `main` since `440677f53` (see the [ledger](#ledger)). The whole suite ran after the merge.

**Goal:** a test that fails when the language gains a form or a
`provider-result` keyword that Python neither writes nor lists with a reason;
and a Python frontend that writes two-turn and phased delivery and calls from
an existing session, takes a Python list as a prompt fill, and finds its
manifests beside the source from `build`, `check` and `run`.

**Approach:** each addition follows the path its nearest existing sibling
takes through `orchestrator/py` (a keyword on `Provider`, the `options` of the
`provider` expression, one writer method in the emitter), and every refusal
the compiler already makes stays the compiler's, shown at the Python call
through the source map. The frontend gains one check of its own: a `delivery`
value that could not be written as a keyword.

**Tech stack:** Python 3.11+, pytest, the existing compiler and evaluated
runtime, stand-in provider scripts on a closed `PATH`.

**Spec:** [Python frontend design](../design/python_workflow_frontend.md), the
subsections its section
[Proposed Update](../design/python_workflow_frontend.md#proposed-update-provider-options-parallel-map-and-staying-current)
names as selected, and tranches A and B of the
[roadmap's extension of Phase 4](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#extension-of-phase-4-tranches-a-and-b-selected-c-to-e-proposed).
Where the two disagree with the code, [this plan's corrections](#where-this-plan-departs-from-the-design) govern.

## Scope

Tranche A is the coverage test. Tranche B is the provider options
(`delivery`, `fork_session`, `continue_session`, `materialization_attempts`),
a list or computed value as a prompt fill, the manifests beside the source for
the Python functions, and explicit keyword parameters on `build` and `check`.

Not in this plan, and nothing here is shaped for them: `parallel_map`,
`first`, `rest`, `or_else`, the operators `&`, `|` and `~`, the reference
workflow pairs under `workflows/examples/`, the rewrite of the guide for one
file, the packaging case and the authoring check (tranches C, D and E, which
are not selected). Control flow stays as callbacks.

## What The Owner Can Do After Each Tranche

**After tranche A.** Add a form or a keyword to the language and learn from
one failing test, in the same change, that Python has no line for it; write
that line as either the Python name that writes it or a sentence saying why
not. Read two tables in one test module to see everything Python does not
write, with the reason.

**After tranche B.** Declare a role once, with its model and its delivery
(`Provider("claude", model=..., delivery="two-turn")`), and call it in two
turns, in the phased protocol, or from an existing session
(`fork_session=`, `continue_session=`). Pass a Python list, an enum member or a
computed value as a prompt fill. Put `providers.json` beside a one-file
workflow and launch it from its own `if __name__ == "__main__":` block with
`run(__file__, inputs=...)`, with no manifest keyword.

## Global Constraints

- No provider spend. Every check uses stand-ins; a test that launches a
  provider gives its subprocesses `closed_path(...)` from
  `tests/agent_session_shims.py` and scratch session homes
  (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`).
- No new module in `orchestrator/py` and no dependency (design, "What Must Not
  Change", point 5). The one new file is a test module.
- No Python source that builds today changes its generated text (point 3).
  This plan adds: nor its `source-map.json`, because that file is part of the
  retained snapshot whose key the frozen pin records
  (`orchestrator/py/build.py`, `_build`). The [gate](#gate) checks both on the
  two tracked examples.
- The frontend checks nothing the compiler owns (point 4).
- `_build`, `ModuleGenerator._expression`, `binding_expectations` and
  `Trace.validate_value` are not edited. Every addition is its own function of
  complexity 5 or less, with at most one line of dispatch in an existing
  function that is under the limit of 12.
- No test asserts prompt wording. Prompts are compared between two runs.
- Run from the worktree root with `PYTHONPATH=$PWD`, since the editable
  install on this machine points at another checkout. Each task ends in a
  commit made with pathspecs. Run `pytest --collect-only -q` on every test
  module a task adds tests to, and `python scripts/check_doc_links.py` on
  every `.md` file it changes.

## Review Focus

Inputs the design implies and a person is likely to meet. Each has its test in
the task named.

1. A role declared with `delivery="two-turn"` whose next call forks a Claude or
   Codex session. The runtime refuses that pair before launch, so the call
   passes `delivery=None`; a `None` at the call must clear the declaration's
   value. Task 3.
2. One prompt application with a list fill passed to two calls, or used in two
   branches. Each call binds the list in its own region and the program
   builds. Task 4.
3. An empty Python list as a fill. The compiler refuses it
   (`list_empty_type_context_required`); the frontend does not guess a type.
   Task 4.
4. A session operand that is computed (`concat("a", session)`). The compiler
   refuses it (`provider_result_policy_operand_not_inline_lowerable`) and the
   person sees the call line, not the `def` line. Task 3.
5. A frozen pin made through `build()` before a `providers.json` was put
   beside the source. `check(frozen=True)` then refuses
   (`python_frozen_changed`) until a normal build. Task 5.

A role with two-turn delivery bound to a template that cannot resume a session
fails when the run starts, not at build
(`tests/test_provider_two_turn.py::test_template_without_resumable_sessions_is_refused_before_started`
owns that check). The guide says so; no Python test repeats it.

## Points Settled From The Code

Each was read from the code or checked with a provider-free probe on a scratch
source at commit `864227ecc`.

| Point | Decision | Evidence |
| --- | --- | --- |
| How `:delivery :two-turn` is written when `emit_provider` writes options as expressions | A new writer method, `emit_provider_option`, called from the option loop of `emit_provider`. For `delivery` it writes `":" + value`; the value was checked while tracing | A string is refused: `(provider-result ... :delivery "two-turn" ...)` gives `provider_phased_delivery_policy_invalid` |
| What the frontend refuses while tracing | One new code: `python_provider_delivery_invalid`, for a `delivery` that is not `None` and not a string matching `[a-z][a-z0-9-]*` (a traced value included). It protects the text the emitter writes. An unknown keyword is Python's `TypeError`, which the worker reports as `python_import_or_trace_error` at the call's line (probed) | `orchestrator/py/_worker.py`; probe |
| What the compiler refuses, with no second check in Python | A `delivery` outside the three and `materialization_attempts` without phased delivery, out of 1 to 3 or not a literal (`provider_phased_delivery_policy_invalid`); phased delivery without a timeout (`provider_phased_timeout_required`); `fork_session` with `continue_session` (`provider_result_session_operands_exclusive`); `continue_session` with two-turn delivery (`provider_result_session_two_turn_unsupported`); a computed session operand (`provider_result_policy_operand_not_inline_lowerable`); a session operand that is not a string (`provider_result_fork_session_type_invalid`) | Each built from a hand-written `.orc` |
| Where those refusals are shown | The compiler reports each at the option's value. The emitter gives every value a source-map entry of its own whose Python location is the definition, so today such a diagnostic shows the `def` line: `timeout_sec="x"` on a call at line 35 is reported at line 32. `emit_provider_option` therefore writes the four new options leaving no entry of their own, and the entry that contains the value is the call's | Probe; `diagnostics.remap_compiler_error` picks the smallest containing entry |
| Why the three older options keep their entries | Removing them changes `source-map.json` of sources that build today, which changes their snapshot key and makes `--frozen` refuse until a normal build | `build.py`: `files[Path("source-map.json")]` enters `identity["files"]` |
| What is bound as a fill | Everything the compiler's rule does not take in place. In place: a Python `str`, `int`, `float` or `bool`, and a traced name or a field of one (`Expr` kinds `ref`, `case_ref`, `field`). Bound under the fill's name: any other traced expression, a Python list, an enum member | `workflow_lisp/prompts.py`, `_typed_expression_identity`; `Verdict.accept` as a fill is refused today; `(let* ((_v Verdict.accept)) ...)` and `(let* ((_rules (list ...))) ...)` build |
| How a Python list is bound without touching the oversized functions | The pair `(binder, list)` goes into `Trace.bindings` as it is. `ModuleGenerator.region` already writes any value through `expression`, which writes `(list ...)`; `binding_expectations` already walks a list; the fill's use, a name typed by the fill, supplies the expected type | Probe: a scratch source that appends such pairs by hand builds, in the top region and in a `when` arm, with binders `_rules`, `_rules_2`, `_v` |
| Whether `ask` is covered | Yes. A computed fill in a question is refused the same way today, and the same helper serves it with one line | Probe |
| What the coverage test reads | `registered_form_heads()` without the heads that start with `__` (82 today), and `FORM_TEXT[form].keywords` and `.nested_keywords` | `workflow_lisp/form_registry.py` |
| Where the "not exposed, because" lists live | In the test module, as two dictionaries: `FORMS_NOT_EXPOSED` (head to reason) and `KEYWORDS_NOT_EXPOSED` (`(head, keyword)` to reason), beside `FORMS_WRITTEN` and `KEYWORDS_WRITTEN` (to the Python construct that writes it) | Design, "Staying Current" |
| How "written" is kept honest for keywords too | The third test reads back, from one generated fixture, the keywords under each written head as well as the heads, and compares them with `KEYWORDS_WRITTEN`. Marking `:delivery` as written then fails until the emitter writes it, which is the failing test of Task 3 | Extends the design's third test, which reads heads only |
| How the Python functions find the manifests | `build` and `check` call the commands' own `apply_manifest_defaults` on a namespace that holds the source and the three manifest attributes; `run` gets it through `build`. The namespace has no `input_file`, so `inputs.json` is not read, as the CLI contract already says of `run()`. Nothing is printed | `orchestrator/cli/defaults.py`; `specs/cli.md`, "Frontend flags" |
| Whether existing tests depend on the functions ignoring those files | No. The eight frontend modules and the four other modules that call the functions (340 tests) pass with a scratch plugin that applies the default inside `_build` | Probe run |
| Whether the end-to-end comparison can be made | Yes. A hand-written `.orc` with one two-turn call and one forked call runs against the stand-in of `tests/test_provider_two_turn.py` on `claude_unrestricted_workspace` with three launches. A copy named `py/wf` with generated binder names gives the same launches after session ids and the result path are normalised | Two probe runs |
| Whether a file can launch itself | Yes. `run(__file__, inputs=..., chat=False)` under `if __name__ == "__main__":` runs, and `py run` on the same file does not execute the block | Probe |

## Where This Plan Departs From The Design

1. **"Shown at the Python call line through the source map"** is not what
   happens for a refusal at an option's value; see the table above. The plan
   makes it true for the four new options and leaves `model`, `effort` and
   `timeout_sec` as they are.
2. **`Provider(name, *, model, ...)`.** Making `model`, `effort` and
   `timeout_sec` keyword-only would break a positional caller. They stay as
   they are; the four new parameters are keyword-only.
3. **Tranche B's exit test, "a two-turn call forked from a session ... the two
   launches of the call name one session".** Such a call builds on any
   binding, and runs only on an `agy` template, through the `agy` TUI in tmux.
   Bound to Claude or Codex it is refused before launch
   (`provider_session_fork_unsupported`; `providers/executor.py`,
   `session_preflight`;
   `tests/test_provider_fork_session.py::test_claude_or_codex_two_turn_fork_is_refused_at_preflight`).
   This plan builds the combined call and compares its digest with a
   hand-written mirror (Task 4), and runs one two-turn call and one forked
   call on a Claude template (Task 6).
4. **"The build key can move"** for an API caller with a manifest beside the
   source. The program digest moves too when the manifest was not used
   before: a workflow with no provider call has build key `2db1da88…` and
   digest `sha256:107f7b92…` without `providers.json`, and `a1abf817…` and
   `sha256:20b20822…` with it. No pair of source and manifests changes its
   digest; what changes is which manifests a call supplies. A recorded run is
   unaffected, since its recipe holds the paths its build used and `resume`
   reads no default.
5. **The explicit keyword parameters on `build` and `check`** are in the
   roadmap's tranche B and, in the design, "with the reference pair". They are
   built here (Task 5): they cost one signature each, and the default helper
   names the same parameters.

## Files Changed

| File | Change | Why there |
| --- | --- | --- |
| `orchestrator/workflow_lisp/expressions.py` | The keyword set local to `_elaborate_provider_result` becomes the module constant `_PROVIDER_RESULT_KEYWORDS` | The sibling is `agent_forms._AGENT_KEYWORDS`, which the hover-text test already reads |
| `orchestrator/py/declarations.py` | Four keyword parameters on `Provider.__init__` and `Provider.__call__`; `_delivery_token`; `bind_fills` and `_taken_in_place` | The sibling option `timeout_sec` is a parameter here, carried in the `options` of the `provider` expression. `bind_fills` sits beside `PromptApplication`, which it rebuilds |
| `orchestrator/py/trace.py` | `Trace.bind_value`; one line in `ask` | `Trace.bind` owns the binding list. The sibling move is `Expr.__getattr__`, which binds a base under `_v` before reading a field of it |
| `orchestrator/py/emit.py` | `ModuleGenerator.emit_provider_option`; one line of dispatch in `emit_provider` | `emit_provider` and `emit_boolean_thunks` are writer methods of their own with one line of dispatch |
| `orchestrator/py/build.py` | `_manifests_beside`; explicit keyword parameters on `build` and `check` | The functions and the commands then call one function, `apply_manifest_defaults` |
| `tests/test_workflow_python_language_coverage.py` | New: two pairs of tables and three tests | No test module owns "Python against the language"; the hover-text module owns the registry's own text |
| `tests/test_workflow_lisp_lsp_builtin_hover.py`, `tests/test_workflow_python_declarations.py`, `tests/test_workflow_python_build.py`, `tests/test_workflow_python_procedures.py`, `tests/test_workflow_python_host_input.py`, `tests/test_workflow_python_cli.py` | Cases | Each beside the cases of the same kind |
| `docs/python_workflow_drafting_guide.md`, `specs/cli.md`, `specs/versioning.md`, `docs/capability_status_matrix.md`, `docs/design/python_workflow_frontend.md`, the roadmap | Passages named in each task | |

## Before The First Task

- [x] Record the two tracked examples at the branch's base, from an empty
  scratch directory (`mkdir -m 700`) that is kept until the gate. `W` is the
  worktree root.

```sh
PYTHONPATH=$W python -m orchestrator py check $W/workflows/examples/python_command_loop.py --entry-workflow run --command-boundaries-file $W/workflows/examples/python_command_loop.commands.json
PYTHONPATH=$W python -m orchestrator py check $W/workflows/examples/durable_host_input/approval.py
```

Keep each `program_digest`, `build_key` and the last component of
`snapshot_path`. At `864227ecc` the digests were `sha256:2652f56c…` and
`sha256:0461787a…`.

## Tasks

Tasks 1 and 2 touch disjoint files and can run in parallel. Tasks 3 and 4 run
in that order. Task 5 shares no code or test file with Tasks 3 and 4 and can
run beside them; its entry in `specs/versioning.md` lands next to theirs, so
whoever merges resolves that one adjacency. Task 6 is last.

### Task 1: The `provider-result` keyword set is a module constant

**Files:**
- Modify: `orchestrator/workflow_lisp/expressions.py` (`_elaborate_provider_result`, the `allowed_sections` set)
- Test: `tests/test_workflow_lisp_lsp_builtin_hover.py` (`test_keywords_equal_the_parsers_own_keyword_data_where_it_has_some`)

**Interfaces:**
- Produces: `orchestrator.workflow_lisp.expressions._PROVIDER_RESULT_KEYWORDS: tuple[str, ...]`, the fourteen keywords of the present set in the present order.

- [x] **Step 1: Write the failing assertion.** Import the constant in the hover-text module and add to the named test:

```python
assert set(_PROVIDER_RESULT_KEYWORDS) <= set(FORM_TEXT["provider-result"].keywords)
```

The registry also lists the values of `:delivery` and the keywords inside
`:prompt-dependencies`, so the relation is containment, not equality.

- [x] **Step 2: Run it.** `pytest -q tests/test_workflow_lisp_lsp_builtin_hover.py::test_keywords_equal_the_parsers_own_keyword_data_where_it_has_some`. Expected: an `ImportError` at collection.
- [x] **Step 3: Move the set.** Define the tuple above `_elaborate_provider_result` and read it where `allowed_sections` was read. No branch changes.
- [x] **Step 4: Run** the selector of Step 2 and `pytest -q tests/test_workflow_lisp_provider_call_policy.py`. Expected: pass (the second holds the `provider_result_keyword_invalid` case).
- [x] **Step 5: Commit.**

### Task 2: The coverage test

**Files:**
- Create: `tests/test_workflow_python_language_coverage.py`
- Modify: `specs/versioning.md` ("Target 2.40", the paragraph that begins "The bounded `orchestrator.py` authoring package"); `docs/design/python_workflow_frontend.md` ("Staying Current"); `docs/capability_status_matrix.md` (row "Typed Python authoring", the evidence cell)

**Interfaces:**
- Produces: `FORMS_WRITTEN: dict[str, str]`, `FORMS_NOT_EXPOSED: dict[str, str]`, `KEYWORDS_WRITTEN: dict[tuple[str, str], str]`, `KEYWORDS_NOT_EXPOSED: dict[tuple[str, str], str]`, and `FIXTURE`, the Python source of one module. Tasks 3 and 4 edit these.

By reading `emit.py`, 45 of the 82 heads are written today: the twelve
arithmetic and comparison operators, `not`, `string/concat`, `list/length`,
`list/take`, `list/all`, `list/any`, `if`, `match`, `loop/recur`, `fn`,
`continue`, `done`, `let*`, `list`, `record`, `variant`, `path/join-under`,
`call`, `command-result`, `provider-result`, `request-input`, `workflow-lisp`,
`defmodule`, `import`, `export`, `defenum`, `defrecord`, `defunion`, `defpath`,
`defprompt`, `defworkflow`, `defproc` and `defun`. The third test decides; if
it finds another set, the tables follow the test.

- [x] **Step 1: Write the three tests.**

```python
def test_every_public_head_is_written_or_listed_with_a_reason():
    public = {head for head in registered_form_heads() if not head.startswith("__")}
    assert not set(FORMS_WRITTEN) & set(FORMS_NOT_EXPOSED)
    assert set(FORMS_WRITTEN) | set(FORMS_NOT_EXPOSED) == public, ADVICE
    assert all(FORMS_NOT_EXPOSED.values())

def test_every_keyword_of_a_written_form_is_written_or_listed_with_a_reason():
    registry = {(head, keyword) for head in FORMS_WRITTEN
                for keyword in (*FORM_TEXT[head].keywords, *FORM_TEXT[head].nested_keywords)}
    assert not set(KEYWORDS_WRITTEN) & set(KEYWORDS_NOT_EXPOSED)
    assert set(KEYWORDS_WRITTEN) | set(KEYWORDS_NOT_EXPOSED) == registry, ADVICE
    assert all(KEYWORDS_NOT_EXPOSED.values())

def test_the_fixture_writes_exactly_what_the_tables_say(tmp_path):
    seen = written(build_fixture(tmp_path))      # {head: {keyword, ...}}
    assert set(seen) == set(FORMS_WRITTEN)
    assert {(head, keyword) for head, keywords in seen.items() for keyword in keywords} == set(KEYWORDS_WRITTEN)
```

`ADVICE` is the sentence a language author reads when the test fails: add one
line to the table, the Python construct that writes the head or keyword, or
why Python does not write it.

`build_fixture` generates `FIXTURE` with `generate` from
`tests/test_workflow_python_declarations.py`, builds it with
`build_closed_program_bundle` (provider, prompt and command manifests as
`test_prompt_kinds_and_externs_compile` and `_compile_with_commands` supply
them) and returns the generated text. `written(text)` reads it with
`read_sexpr_text`. A list whose first item is a `SymbolAtom` naming a public
head counts for that head. Its keywords are the `KeywordAtom` values in that
list and in its sub-lists, not descending into a sub-list that itself starts
with a public head, and keeping only those the registry lists for the head.
The fixture's own names (parameters, fields, fills, binders) are none of the
registry's heads and none of the keywords of the form they sit in.

- [x] **Step 2: Fill the tables and the fixture until the three tests pass.** Reasons are sentences a reader can act on, for example: `agent`, "no reference workflow needs one conversation across steps (design, Agent Sessions And Procedure References)"; `list/map-effect`, "the parallel map is proposed and not selected"; `(defrecord, :description)`, "a Python `@record` field has no place for a description". For `provider-result`, `:prompt`, `:inputs`, `:returns`, `:model`, `:effort` and `:timeout-sec` are written. `:delivery`, its three values, `:materialization-attempts`, `:fork-session` and `:continue-session` are listed as not written yet, naming this plan. `:prompt-dependencies` with its four keywords, `:session-artifact`, `:context`, `:capture-context` and `:portable` are listed with the design's reasons.
- [x] **Step 3: Run.** `pytest -q tests/test_workflow_python_language_coverage.py`. Expected: 3 passed.
- [x] **Step 4: Show once that it can fail.** With Task 1 present, add `":probe"` to `_PROVIDER_RESULT_KEYWORDS`: the hover-text test fails. Add `":probe"` to `FORM_TEXT["provider-result"].keywords` as well: the hover-text test passes and the second coverage test fails. Revert both edits; commit neither. Without Task 1, the second half alone is the demonstration.
- [x] **Step 5: Documents.** In `specs/versioning.md`, "emits ordinary source at targets 2.35–2.40 (default 2.39)" becomes a statement that the package emits source at target 2.40, the default and the only admitted `TARGET`; the next sentence, "Native `ask` requires explicit target 2.40", loses "explicit", since the default is 2.40. In the design, "Staying Current" states what is built (the constant, the module, the three tests, the keyword read-back). In the capability matrix row, add the coverage test to the owner checks.
- [x] **Step 6: Commit.**

### Task 3: Provider options on the declaration and the call

**Files:**
- Modify: `orchestrator/py/declarations.py` (`Provider`), `orchestrator/py/emit.py` (`emit_provider`)
- Test: `tests/test_workflow_python_declarations.py`, `tests/test_workflow_python_build.py`, `tests/test_workflow_python_language_coverage.py`
- Documents: the design ("Prompts And Effects", the sentence that begins "Proposed, not built: the declaration and the call also take"; "Provider Call Options"); `specs/versioning.md` (change list)

**Interfaces:**
- Produces: `Provider(name, model=None, effort=None, timeout_sec=None, *, delivery=None, fork_session=None, continue_session=None, materialization_attempts=None)`; `Provider.__call__(fragment, *, model=MISSING, effort=MISSING, timeout_sec=MISSING, delivery=MISSING, fork_session=MISSING, continue_session=MISSING, materialization_attempts=MISSING, name=None)`. A value given at the call replaces the declaration's, and `None` at the call clears it. The `options` dictionary of the `provider` expression carries all seven names.

- [x] **Step 1: Write the failing tests.** In the coverage module, move the seven `provider-result` keywords from `KEYWORDS_NOT_EXPOSED` to `KEYWORDS_WRITTEN` and give `FIXTURE` three calls: two-turn with `fork_session`; phased with `timeout_sec` and `materialization_attempts`; `delivery="composed"` with `continue_session`. In the declarations module, with `compile_source` and the `nodes` helper:

```python
def test_provider_option_values_reach_the_closed_program(tmp_path):
    # agent = Provider("review", delivery="two-turn")
    # run(task: str, session: str) returns agent(p(task=task), fork_session=session)
    assert (effect["class"], effect["policy"]["delivery"]["v"], effect["policy"]["fork_session"]["n"]) == (
        "provider", "two-turn", "session")

def test_provider_option_phased_and_continue_session(tmp_path):
    # delivery="phased", timeout_sec=60, materialization_attempts=3  gives class "provider_phased", attempts literal 3
    # continue_session=session                                         gives repeat "never", policy key "continue_session"

def test_provider_option_none_at_the_call_clears_the_declaration(tmp_path):
    # agent = Provider("review", delivery="two-turn"); agent(p(task=task), delivery=None)
    assert "delivery" not in effect["policy"]

@pytest.mark.parametrize("value", ['"two turn"', '"two-turn :model x"', '""', "3", "task"])
def test_provider_option_delivery_must_be_a_plain_token(tmp_path, value):
    # at the declaration and at the call (`task`, a traced value, at the call only):
    # PythonFrontendError with code "python_provider_delivery_invalid"
```

In the build module, through `build(source, workspace_root=..., provider_externs_file=...)` as `test_diagnostics_preserve_python_and_orc_locations` does:

```python
@pytest.mark.parametrize(("options", "code"), [
    ('delivery="three-turn"', "provider_phased_delivery_policy_invalid"),
    ('delivery="phased"', "provider_phased_timeout_required"),
    ("materialization_attempts=2", "provider_phased_delivery_policy_invalid"),
    ("fork_session=session, continue_session=session", "provider_result_session_operands_exclusive"),
    ('delivery="two-turn", continue_session=session', "provider_result_session_two_turn_unsupported"),
    ('fork_session=concat("a", session)', "provider_result_policy_operand_not_inline_lowerable"),
])
def test_provider_option_refusals_show_the_python_call_line(tmp_path, options, code):
    # the workflow's `def` is several lines above a call written `agent(` on its own line
    diagnostic = error.value.diagnostics[0]
    line = source.read_text().splitlines()[diagnostic.span.start.line - 1]
    assert (diagnostic.code, "agent(" in line) == (code, True)
```

- [x] **Step 2: Run.** `pytest -q tests/test_workflow_python_declarations.py tests/test_workflow_python_build.py -k provider_option` and the coverage module. Expected: every new test fails, the first group on the unknown keyword.
- [x] **Step 3: Implement in `declarations.py`.** The two signatures above. `_delivery_token(value)` returns `value`, or raises `PythonFrontendError("python_provider_delivery_invalid", ...)` unless it is `None` or a `str` that matches `[a-z][a-z0-9-]*` in full; `__init__` applies it, and `__call__` applies it to a value it was given.
- [x] **Step 4: Implement in `emit.py`.** `emit_provider_option(self, name, option)`: for `delivery`, write `":" + option`; for the other three new names, write the value with `self.expression(option)` and then remove the source-map entries that call appended, so that no entry narrower than the call's holds the value. The option loop of `emit_provider` calls it for the four new names and keeps `self.expression(option)` for `model`, `effort` and `timeout_sec`.
- [x] **Step 5: Run** the selectors of Step 2, then `pytest -q tests/test_workflow_python_declarations.py tests/test_workflow_python_procedures.py`. Expected: pass, the existing mirror and four-site cases included.
- [x] **Step 6: Documents.** The design's "Prompts And Effects" states the seven options as contract, and "Provider Call Options" is corrected by points 1 and 2 of [the departures](#where-this-plan-departs-from-the-design). The versioning change list gains an entry, "Python authoring: delivery and session options on a provider call": the four keywords on `Provider` and its call; before, a `TypeError` reported as `python_import_or_trace_error`; no source that builds changes its generated text, source map or digest; the compiler's refusals are unchanged and are shown at the call.
- [x] **Step 7: Commit.**

### Task 4: A list or computed value as a prompt fill

**Files:**
- Modify: `orchestrator/py/declarations.py`, `orchestrator/py/trace.py`
- Test: `tests/test_workflow_python_declarations.py`, `tests/test_workflow_python_host_input.py`, `tests/test_workflow_python_procedures.py`
- Documents: the design ("Prompts And Effects", the paragraph that begins "A fill value is written in place"; "One-File Style", gap 1); `docs/python_workflow_drafting_guide.md` ("Author Your Own Workflow"); `specs/versioning.md` (change list)

**Interfaces:**
- Consumes: the options of Task 3, for the mirror case.
- Produces: `Trace.bind_value(self, value, annotation, *, callee: str, site) -> Expr`, which reserves the binder for `callee`, appends `(binder, value)` and returns the name typed `annotation`; `declarations.bind_fills(trace, application: PromptApplication) -> PromptApplication`.

- [x] **Step 1: Write the failing tests.**

```python
def test_fill_values_the_compiler_cannot_take_in_place_are_bound(tmp_path):
    # fills: rules=["a", task] (Value[list[str]]), verdict=Verdict.ACCEPT (Value[Verdict]), task=concat(task, "!") (Text)
    # builds; in the closed program each of the three fills is a name: "_rules", "_verdict", "_task"

def test_fill_values_taken_in_place_add_no_binder(tmp_path):
    # fills: a string literal, a parameter, a field of an earlier result; the generated text has no "_task"

def test_fill_bound_once_for_each_call_that_uses_the_application(tmp_path):
    # one application with a list fill, used in both arms of a `when`; builds; binders "_rules" and "_rules_2"

def test_fill_empty_list_is_refused_by_the_compiler(tmp_path):
    # rules=[]: LispFrontendCompileError, code "list_empty_type_context_required"
```

In the host-input module: `ask(question(task=concat(task, "!")), returns=str)` builds. In the procedures module, beside `test_generated_mirror_preserves_digest_and_sites`:

```python
def test_generated_mirror_with_provider_options_and_a_list_fill(tmp_path):
    # Python: agent = Provider("review", delivery="two-turn"); run(task, session) returns
    #         agent(work(task=task, rules=["a", "b"]), fork_session=session)
    # Mirror, module py/sample, with the generator's binders:
    #   (let* ((_rules (list "a" "b"))
    #          (_work (provider-result providers.review :delivery :two-turn :fork-session session
    #                   :prompt (work :task task :rules _rules))))
    #     _work)
    assert built.program.digest == mirrored.program.digest
    assert built.program.sites == mirrored.program.sites
```

The mirror is written by hand from the generator's names and its export line.
A digest that differs for any other reason is a finding to report, not a
reason to change the mirror.

- [x] **Step 2: Run.** `pytest -q tests/test_workflow_python_declarations.py tests/test_workflow_python_host_input.py tests/test_workflow_python_procedures.py -k "fill or mirror"`. Expected: the new cases fail with `prompt_fill_identity_unsupported`; the empty-list case fails because the code differs.
- [x] **Step 3: Implement.** `_taken_in_place(value)` is true for a `str`, `int`, `float` or `bool` and for an `Expr` of kind `ref`, `case_ref` or `field`. `bind_fills` returns an extern application (positional values) unchanged; otherwise it returns the application with each value that is not taken in place replaced by a name: `trace.bind(value, callee=fill_name)` for an `Expr`, `trace.bind_value(value, fill.annotation, callee=fill_name, site=application.site)` for any other value. `Provider.__call__` applies it to its fragment before building the `provider` expression, and `ask` applies it to a question that is a prompt application.
- [x] **Step 4: Run** the selector of Step 2, then the eight frontend modules: `pytest -q -n 8 tests/test_workflow_python_*.py`. Expected: pass.
- [x] **Step 5: Documents.** The design's paragraph states the rule as contract: what is taken in place, what is bound, the binder's name, and that an empty list is the compiler's refusal. The guide's "Author Your Own Workflow" gains two sentences on it. The versioning change list gains an entry, "Python authoring: a fill the compiler cannot take in place is bound before the call": before, `prompt_fill_identity_unsupported`; the binder is `_<fill>` by the callee rule; no source that builds changes.
- [x] **Step 6: Commit.**

### Task 5: `build`, `check` and `run` find the manifests beside the source

**Files:**
- Modify: `orchestrator/py/build.py` (`build`, `check`; not `_build`)
- Test: `tests/test_workflow_python_build.py`, `tests/test_workflow_python_cli.py`
- Documents: `specs/cli.md` ("Python authoring frontend", the sentence that begins "The API selects a source file"; "Frontend flags", the sentence that ends "applies no default"); the guide ("Run Through The Python API"; the manifest sentence of "Author Your Own Workflow"); the design ("Build, Check, Run And Frozen Inputs", the sentences from "The Python functions `build`, `check` and `run` do not"; "The API Beyond `run`"; "Packaging And Import Name", editor support); `specs/versioning.md` (change list)

**Interfaces:**
- Produces: `build(source_file, *, entry_workflow=None, source_roots=(), workspace_root=None, provider_externs_file=None, prompt_externs_file=None, command_boundaries_file=None, imported_workflow_bundles_file=None, frozen=False)` and `check` with the same parameters; `_manifests_beside(source_file, **manifests) -> dict[str, object]` over the three names of `MANIFEST_DEFAULTS`.

- [x] **Step 1: Write the failing tests.** In the build module, with a source in `tmp_path / "project"` that calls a provider and a `providers.json` beside it:

```python
def test_api_finds_the_manifest_beside_the_source(tmp_path):
    result = check(source, workspace_root=tmp_path)          # today: LispFrontendCompileError
    assert json.loads(result.provider_externs_path.read_text()) == {"providers.review": "codex"}

def test_api_explicit_manifest_wins_over_the_one_beside_the_source(tmp_path):
    # beside: {"providers.review": "codex"}; passed: a file binding "claude"; the retained manifest is the passed one

def test_api_frozen_pin_from_before_the_manifest_refuses_until_a_normal_build(tmp_path):
    # a source with no provider call: build(); write providers.json beside it;
    # check(frozen=True) raises python_frozen_changed; build(); check(frozen=True) passes

def test_api_build_and_check_name_their_parameters():
    assert list(inspect.signature(build).parameters) == list(inspect.signature(check).parameters) == [
        "source_file", "entry_workflow", "source_roots", "workspace_root", "provider_externs_file",
        "prompt_externs_file", "command_boundaries_file", "imported_workflow_bundles_file", "frozen"]
```

In the CLI module, in process with `monkeypatch.chdir`, on `_command_workflow`, whose `commands.json` is beside its source:

```python
def test_api_run_finds_the_command_manifest_beside_the_source(tmp_path, monkeypatch):
    # run(source, entry_workflow="run", inputs={...}) with no manifest keyword: exit_code 0

def test_api_run_does_not_read_inputs_json_beside_the_source(tmp_path, monkeypatch):
    # inputs.json beside the source holds the inputs; run(source, entry_workflow="run") does not bind them
```

- [x] **Step 2: Run.** `pytest -q tests/test_workflow_python_build.py tests/test_workflow_python_cli.py -k api_`. Expected: the first, third, fourth and fifth fail. The second and the sixth pass before and after; they pin that an explicit keyword wins and that `run()` differs from `py run` on `inputs.json`.
- [x] **Step 3: Implement.** `_manifests_beside` builds an `argparse.Namespace` with `workflow=str(source_file)` and the three manifest values, calls `orchestrator.cli.defaults.apply_manifest_defaults` on it (imported inside the function, as `run` imports the command line) and returns the three values. `build` and `check` take the parameters above and pass `_build` the result. `run` is unchanged: it calls `build`.
- [x] **Step 4: Run** the selector of Step 2, then `pytest -q -n 8 tests/test_workflow_python_*.py tests/test_cli_defaults_and_help.py tests/test_cli_run_output.py tests/test_launch_and_messages.py tests/test_workflow_host_input_e2e.py tests/test_workflow_lisp_loop_recur_binder.py tests/test_one_target_admission.py`. Expected: pass.
- [x] **Step 5: Documents.** `specs/cli.md`: the functions use `commands.json`, `providers.json` and `prompts.json` beside the source when the keyword is absent, an explicit keyword wins, nothing is printed, and `run()` does not read `inputs.json`. The guide and the design say the same in their passages; the design's editor-support bullet states the explicit parameters as built. The versioning change list gains an entry, "Python functions find the manifests beside the source", which states: this is a change of behaviour, not only source admitted; a call that passed no keyword and has such a file beside its source now captures it, so a build that failed for a missing binding succeeds, and a build that succeeded without the file gets another build key, program digest and snapshot, and its frozen pin refuses (`python_frozen_changed`) until a normal build; no pair of source and manifests changes its digest; a recorded run resumes as before, because its recipe holds the paths its build used and `resume` reads no default; no target and no row in the compatibility table.
- [x] **Step 6: Commit.**

### Task 6: The end-to-end check, the guide's provider section and the status lines

**Files:**
- Test: `tests/test_workflow_python_cli.py`
- Documents: the guide (a new section "Call A Provider", and its last paragraph); `docs/capability_status_matrix.md` (row "Typed Python authoring"); the design (Metadata, and the status paragraphs of "Proposed Update"); the roadmap ("Routing and records", the Phase 4 line; the extension's status paragraph)

**Interfaces:**
- Consumes: Tasks 3, 4 and 5. Reuses `workspace`, `cli`, `_env`, `requests`, `committed_value` and `without_result_path` from `tests/test_provider_two_turn.py`, and `seed_claude` and `CLAUDE_ID` from `tests/test_provider_fork_session.py`.

The workflow, written twice. The Python source, `review.py`:

```python
import sys

from orchestrator.py import Provider, Text, Value, prompt, record, run, workflow


@record
class Result:
    ok: bool


@prompt(returns=Result)
def work(task: Text, rules: Value[list[str]]) -> str:
    return "{task} {rules}"


reviewer = Provider("review", model="claude-haiku-5-5", delivery="two-turn")


@workflow
def review(task: str, session: str, effort: str = "low") -> Result:
    rules = ["Be brief.", "Name the file."]
    reviewer(work(task=task, rules=rules), effort=effort, timeout_sec=600)
    return reviewer(work(task=task, rules=rules), effort=effort, delivery=None, fork_session=session)


if __name__ == "__main__":
    run(__file__, inputs={"task": sys.argv[1], "session": sys.argv[2]}, chat=False)
```

The hand-written `main.orc` has module `main`, the same record and prompt, and:

```lisp
(defworkflow review ((task String) (session String) (effort String :default "low")) -> Result
  (let* ((rules (list "Be brief." "Name the file."))
         (first (provider-result providers.review :prompt (work :task task :rules rules)
                  :model "claude-haiku-5-5" :effort effort :timeout-sec 600 :delivery :two-turn)))
    (provider-result providers.review :prompt (work :task task :rules rules)
      :model "claude-haiku-5-5" :effort effort :fork-session session)))
```

- [x] **Step 1: Write the test.**

```python
@pytest.mark.parametrize("route", ["py-run", "file"])
def test_two_turn_and_forked_calls_match_the_hand_written_workflow(tmp_path, monkeypatch, route):
```

It sets `CLAUDE_CONFIG_DIR` and `CODEX_HOME` to directories under `tmp_path`
and seeds the source session with `seed_claude`. It makes two workspaces with
`workspace(root, ORC, "claude_unrestricted_workspace")`, which also writes the
stand-ins and a `providers.json` beside the source, and writes `review.py`
into the second. It runs `run main.orc --no-chat --input task=... --input
session=CLAUDE_ID` in the first. In the second it runs, by `route`, `py run
review.py --no-chat` with the same inputs, or `python -B review.py TASK
CLAUDE_ID` with `_env(root, [])`. No manifest flag or keyword is given on
either Python route, and no `effort`. It asserts:

- both exit 0 and `committed_value` is equal;
- the entry signatures are equal: parameter names with their type names, and
  the result type's field names with theirs, read from
  `build_closed_program_bundle(...).typed_program.entry.signature` for the
  `.orc` and for `check(review.py).request`;
- the launches are equal after normalising, and there are three;
- in each run the second launch resumes the session the first one named, and
  the third launch's arguments end `--resume CLAUDE_ID --fork-session`.

```python
def launches(root):
    names = {}
    def plain(text):
        for session, label in names.items():
            text = text.replace(session, label)
        return without_result_path(text)
    rows = []
    for row in requests(root):
        names.setdefault(row["sid"], f"session-{len(names)}")
        rows.append((row["tool"], [plain(item) for item in row["argv"]], plain(row["prompt"]),
                     row["resumed"] and plain(row["resumed"])))
    return rows
```

- [x] **Step 2: Run.** `pytest -q tests/test_workflow_python_cli.py::test_two_turn_and_forked_calls_match_the_hand_written_workflow`. Expected: 2 passed, since Tasks 3 to 5 are built.
- [x] **Step 3: Show once that it can fail.** Remove `delivery="two-turn"` from `review.py` in the test: two launches against three. Restore it; commit nothing from this step.
- [x] **Step 4: The guide.** A section "Call A Provider" holds `review.py` as its example and says: it needs a `providers.json` beside it and a provider CLI, and spends provider usage, unlike the local example; the seven options, at the declaration and at the call, with `None` at a call clearing the declaration's value; that the compiler and the runtime refuse the combinations, with a link to [providers](../../specs/providers.md) for what each delivery and session operand does, and that two-turn delivery on a template that cannot resume a session fails when the run starts; that a fork of a Claude or Codex session cannot be delivered in two turns; that an entry named `run` hides the imported `run` function. The last paragraph points to the coverage test as the list of what Python does not write.
- [x] **Step 5: Status lines.** The capability matrix row names the provider options, fill binding and the functions' manifest default, and keeps "serial" and the exclusions. The design's Metadata and the status paragraphs of "Proposed Update" say which subsections are built and which stay proposed. The roadmap's Phase 4 line under "Routing and records" and the extension's status paragraph say tranches A and B are built.
- [x] **Step 6: Commit.**

## End-To-End Check

Task 6 is the check. One workflow with a two-turn call and a call forked from
a session is written in Python and by hand in `.orc`. The Python source is
built and run through `py run` and through `run()` (the file launching
itself), against the stand-in provider, with the manifest found beside the
source. Each Python run is compared with the `.orc` run by behaviour: the
result, the entry signature, and the provider launches (tool, arguments,
prompt, and which session each launch resumes). The call that is both forked
and two-turn is covered by the mirror digest case of Task 4, because it cannot
run on a Claude or Codex binding.

## Gate

For each batch that merges (tranche A alone, or A and B together):

1. The narrow modules: `pytest -q -n 8 tests/test_workflow_python_*.py tests/test_workflow_lisp_lsp_builtin_hover.py tests/test_workflow_lisp_provider_call_policy.py tests/test_cli_defaults_and_help.py tests/test_cli_run_output.py tests/test_launch_and_messages.py tests/test_workflow_host_input_e2e.py tests/test_provider_two_turn.py tests/test_provider_fork_session.py`.
2. The two tracked examples, checked again from the scratch directory of
   [Before The First Task](#before-the-first-task): the same `program_digest`,
   `build_key` and snapshot name as recorded. This is the evidence that no
   source that builds today changed its text or its source map.
3. The sampled suite: `pytest -q -n 16 --dist=worksteal --sample 10`.
4. `python scripts/check_doc_links.py` on every changed `.md` file.
5. An independent review by a reviewer who wrote none of it. It counts the
   branch points of each new function (none above 5) and confirms that
   `_build`, `_expression`, `binding_expectations` and `validate_value` are
   untouched.

**The generated differential is not owed.** `AGENTS.md` asks for it on
compiler changes. Task 1 edits a compiler file and changes no behaviour: a
set literal read in one place becomes a constant read in the same place, and
`tests/test_workflow_lisp_provider_call_policy.py`,
`tests/test_provider_two_turn.py` and `tests/test_provider_fork_session.py`
(which holds a digest recorded on an earlier commit) pin the parser's
behaviour. The rest of the plan changes the Python emitter, whose output the
compiler checks; its equivalent evidence is items 1 and 2 and the mirror digest
case. A review finding that Task 1 changed a branch of
`_elaborate_provider_result` reverses this.

When Task 6 is merged the plan is a finished line of work: run the whole
suite once (`pytest -q -n 16 --dist=worksteal`, in tmux).

## What This Plan Makes Harder Later

- A refusal at an option's value is shown at the call for the four new
  options and at the `def` line for `model`, `effort` and `timeout_sec`.
  Making them alike changes the source map of every existing source with a
  provider option, so every such frozen pin needs a normal build.
- Fill binding adds binders the author did not write. Inserting an earlier
  call that binds a fill of the same name renames the later ones and moves
  that source's digest. If the compiler later takes a list in place, removing
  the binders moves digests again.
- An error inside a bound list (an empty list, items of two types) is still
  reported at the `def` line, as every list literal is today.
- A caller of the functions cannot say "no manifest" while a file of the
  default name sits beside the source, exactly as with the commands. `run()`
  and `py run` differ on `inputs.json`.
- `Provider.__call__` names each option. A new `provider-result` keyword needs
  a parameter there as well as its table line; the coverage test says so.
- A delivery mode whose name has a character outside `[a-z0-9-]` needs a
  change to `_delivery_token`.
- The coverage fixture is one module that must use every written construct. It
  grows with each addition, and a construct that cannot share a module with
  the others would need a second fixture.
- The end-to-end pair lives inside a test. A later tracked reference pair
  would move it to `workflows/examples/` with a registry row.

## Not Verified While Planning

- The count of 45 written heads is from reading `emit.py`; no fixture was
  built. Task 2's third test decides.
- The mirror of Task 4 was compiled by hand in `.orc`, with the options and a
  bound list; its digest was not compared with generated source, which needs
  the code of Tasks 3 and 4.
- That removing the source-map entries of an option's value leaves the call's
  entry as the smallest one was reasoned from `remap_compiler_error`, not run.
- That `source-map.json` decides the snapshot key was read in `_build`, not
  shown by moving a pin.
- The end-to-end probes ran the `.orc` side only. The Python routes need the
  code.
- The first sentence of the "Target 2.40" section of `specs/versioning.md`
  ("admission is 2.35–2.40") also reads as stale beside the one-target rule.
  It is outside the selected work and is not changed here.

## Ledger

| Date | Entry | Decision | Authority |
| --- | --- | --- | --- |
| 2026-12-02 | Selection | Tranches A and B of the roadmap's extension of Phase 4 are selected and built under this plan. Tranches C, D and E are not selected and wait for the owner's answer on who the Python frontend is for. The manifest default in the Python functions is accepted as a change of behaviour, with its versioning entry in the same change. Control flow stays as callbacks. No provider spend: every check uses stand-ins | The owner, asked what to do when the designs were complete: "once the designs are complete kick off planning and execution". Rulings by the coordinating session under that instruction |
| 2026-12-02 | Built and reviewed | Tasks 1 to 6 built test-first, one commit each: `8fab0fa29` (Task 1), `02300295a` (Task 2), `9cd5f4cf0` (Task 3), `58a05eb8f` (Task 4), `e640800b3` (Task 5), `230889fcb` (Task 6). Independent review (Opus 5.5 high): ready to merge after small changes, no behaviour defect; 41 option cases and 12 program shapes compared with the base, existing sources byte-identical. Its six accepted findings, all in documents or test strength, are applied in `1fc7979f2` and this row's commit. The two tracked examples keep their `program_digest`, `build_key` and snapshot. Spend: none | The coordinating session, under the owner's instruction recorded in the row above |
| 2026-12-02 | Merged; whole suite for the finished line | Fast-forwarded to `main` at `440677f53` on the frontend's modules (403 passed) and a sampled tenth of the suite (2,736 passed). The whole suite then ran on a clean checkout of `main` at `f3a570e25`, with the load average near 50: 27,378 passed, 1,021 skipped, 2 failed. Both failures are timing tests of an interactive client's hang-up and clean-up, outside this line's files (`test_provider_fork_session.py::test_three_sigints_during_the_step_end_the_run_at_once`, `test_provider_interactive_terminal.py::test_interactive_adapter_hang_up_ends_the_client_within_the_grace[at_prompt]`), and both passed when rerun alone on the same checkout. Tranches C to E stay proposed. | Coordinator, under `AGENTS.md`'s merge rule (owner, 2026-12-01) |
