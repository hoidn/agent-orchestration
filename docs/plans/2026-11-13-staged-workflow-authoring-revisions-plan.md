# Staged-Workflow Authoring Revisions: Implementation Plan

**Status: Plan, revised 2026-11-13 after an independent review (accept after fixes: 0 blockers, 8
majors, 11 minors) and the coordinator's rulings on it; accepted 2026-11-13.** Implements stage 6 of
[Lane D](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#lane-d-delete-and-unify-background-time-boxed)
(owner decisions 14 and 15). Its specification is the design
[Staged-Workflow Authoring](../design/workflow_lisp_staged_workflow_authoring.md) ("the design"
below); this page does not restate it and assumes it is accepted as written. This page owns the
order of work, the tests and the gates. Behavior is owned by `specs/`, the
[frontend specification](../design/workflow_lisp_frontend_specification.md) and
[evaluated execution](../design/workflow_lisp_evaluated_execution.md); until a task lands those
documents and the code describe the checkout, and nothing here is copy-safe guidance. No provider
call is made or authorized by any task. Planned against `main` at `4bae0a7c`, revised against
`b9b5680d`.

**Goal:** an author binds each role of fresh calls (provider, model, effort, timeout) once and
calls it with a prompt; a timeout can be an input; an empty list needs no carrier; a list can be
shortened and reduced.

**Not in this plan** (design §8, each with what is lost): the snapshot fill for living documents;
an `Agent` bound into a role and `ask-agent`; prompt values bound by `let*` or `bind-proc`; a
`let*` alias of a provider; a role passed to a procedure.

**Approach:** the timeout operand and the list operators first: both are prototyped and wait on
nothing. The typed list literal after surface coherence E1 merges (C1, I1 and I2a, which it also
waited on, merged on 2026-11-13). Then the defects
the seeds meet, then prompts and roles in four steps that each merge alone (the prompt as an
argument; `Prompt[T]` and `Provider` parameters; a called reference over a generic procedure; the
library wrapper), then the documents. Every change is prototyped on `spike/authoring-revisions`,
and the seeds compile and run there as written. What this makes harder is listed
[below](#what-this-makes-harder).

**Headline exit test** (`tests/test_staged_authoring_e2e.py`, installed command line, scripted
`claude`): `test_three_roles_bound_once_run_a_staged_workflow_and_resume_after_a_kill`. A program
with `std/ask` roles for a planner, a coder and a reviewer, a timeout from an input, a loop that
starts from `(list :of String)`, a map over `(list/take plan.milestones 8)` whose body calls two
roles, and a `list/all` gate runs to `DONE`, is killed inside a role call and resumes with one
dispatch of that call. Today it does not compile: `std/ask` does not exist, and its wrapper is
refused (`generic_union_not_generic`). The program holds no run reference: a map body that calls
two roles is not one call, and such a body compiles only in a program that contains no run
reference (`list_map_effect_body_unsupported` otherwise; the rule of I1 as merged).

## Global Constraints

- **Nothing that compiles today may move.** Every task ends with the three invariant files
  byte-identical to the base recorded in Task 0 (the corpus snapshot, the compile of every tracked
  `.orc`, the run-reference program digests; method of the
  [stage 3 plan](2026-11-12-lane-d-stage-3-old-ir-stack-plan.md) ledger), both trees exported to
  the same path. A task that cannot show this stops.
- **The compile invariant must reach the code a task changes.** A bare compile stops every program
  with a provider call at `provider_result_provider_invalid`, before typecheck reaches timeouts,
  prompts or providers. The kit therefore gives each compile a generated provider externs file
  naming every `providers.<x>` the source mentions, and prints how many files build and how many
  of those name a provider (`experiments/authoring_revisions/inv/compile_all.py` on the spike
  branch). A task reports those two counts with its hashes.
- No task changes the serial map's behaviour at its cap, the `agent` form, `:doc`, the macro rule
  of the specification's §36, or what a phased call accepts. No task adds a checked construct, a
  component of the checked definition key or an identity rule; O adds three operator names to the
  checked program, only in programs that use them.
- Versioning: each change admits source refused today and moves no identity of source that
  compiles, so none adds a target (the versioning rule, point 2); each adds one entry to the
  change list of `specs/versioning.md`.
- Tests first: see each new test fail for its stated reason, then implement. Tests assert
  behaviour, diagnostic codes and values, never prompt text. New `.orc` test sources declare
  `(:target-dsl "2.40")`. Provider-launching tests use the stand-ins and `closed_path(...)` of
  `tests/agent_session_shims.py`.
- Pathspec commits; no assistant attribution; no `git stash`; a separate worktree per task;
  `PYTHONPATH` set to the working tree; `experiments/thread_m/no_provider` first on `PATH`;
  `mkdir -m 700` for any basetemp.
- **Gate for every merge:** the task's narrow run, `pytest --collect-only` on each module added or
  edited, `pytest -q -n 16 --dist=worksteal --sample 10`, and before the merge the whole suite; no
  failure outside the ids of the [test baseline](../reports/2026-11-11-test-baseline.md).
- Function cyclomatic complexity at most 12 for new code. New logic for prompt values goes in one
  new module, `orchestrator/workflow_lisp/prompt_values.py`; the large modules get calls only.

## What Must Merge First

| Work, in flight unless marked merged | Files it edits that this plan also edits | Rule |
| --- | --- | --- |
| Surface coherence C1 (merged 2026-11-13, `b6646fde`) | `expressions.py`, `procedure_typecheck.py`, `typecheck_calls.py`, `typecheck_dispatch.py`, `compiler_session.py`, `workflows.py`, `closed/build.py` | Met. L starts from the one diagnostic a keyword in a positional form now gets (`keyword_argument_invalid`); D4 is `proc_ref_literal_required`, which 0b pins; P3 builds on it |
| Surface coherence E1 (merged 2026-11-14, `ecd57051`, narrower than first accepted: a direct effect beside simple parts, frontend specification §16.3) | `typecheck_dispatch.py`, `typecheck_structural_values.py`, `expressions.py`, `wcc/elaborate.py` | Met. L, 0b and P1 start from the merged rule: a typed list with an effect element follows the same admission as an untyped one |
| Surface coherence I1 (merged 2026-11-13, `624ff688`) | `typecheck_structural_values.py`, `expressions.py`, `expression_traversal.py`, `procedure_typecheck.py`, `closed/build.py`, `closed/command_templates.py`, `closed/names.py`, `wcc/elaborate.py`, `wcc/model.py`, `workflow/evaluated/machine.py` | Met. The exit test's map body calls two roles, which is not one call: it compiles because the test program holds no run reference; a program that holds one keeps one call with pure arguments per iteration. D3's test body is one generic call, refused on `main` with or without I1 (`procedure_call_unknown`) until 0b |
| Surface coherence I2a (merged 2026-11-13, `bdf49443`) | `expressions.py`, `macros.py`, `scripts/migrate_orc_sources.py`; not `orchestrator/py/emit.py`, whose change moved to I2b | Met: the binder form, where `(list :of T)` reads best, builds beside the `fn` form. The Python frontend still emits the `fn` form |
| Stage 4 cut (one target; the `fn` form removed) | every tracked `.orc`; the packaged library's target | `std/ask` (P5) is written at 2.40 and merges after Task 4a of that plan; no source in this plan uses the `fn` form |
| Corpus consolidation | The frontend specification; the files that plan lists under "Blocked files" (another session's uncommitted edits: the guide, `docs/index.md`, Agent Sessions, evaluated execution among them) | The reference coverage test is on `main`, so O adds its three operator rows in its own merge. P6 edits a blocked file only once `git status` shows it clean on `main` |

T and O wait on none of these. `macros.py` is not edited by this plan.

## Tasks

Order: Task 0; T and O, in parallel (disjoint files); L, once E1 is merged (C1, I1 and I2a are); then
0b, P1, P2, P3, P5, P6, F in sequence.

| Task | Files | Hours | Waits on |
| --- | --- | --- | --- |
| 0 Baselines and the kit | scratch; the kit | 4 | — |
| T Timeout operand | `typecheck_effects.py`, `contracts/closed_program/check.py`, `workflow/evaluated/providers.py` | 4 | — |
| O List operators | `workflow/pure_expr.py`, `typecheck_pure_ops.py`, `wcc/elaborate.py`, `result_guidance.py`, `orchestrator/py/trace.py`, three rows of the specification's §10.2 | 7 | — |
| L Typed list literal | `expressions.py`, `typecheck_structural_values.py`, `typecheck_dispatch.py`, `functions.py` | 6 | E1 merged (C1, I1 and I2a are) |
| 0b Defects the seeds meet | `wcc/elaborate.py`, `typecheck_structural_values.py`, `procedure_typecheck.py` | 10 | E1 merged (C1 and I1 are) |
| P1 A prompt as an argument | `type_env.py`, `expressions.py`, `expression_traversal.py`, `typecheck_dispatch.py`, `typecheck_proofs.py`, new `prompt_values.py` | 10 | 0b |
| P2 `Prompt[T]` and `Provider` parameters | `procedure_typecheck.py`, `procedure_specialization.py`, `procedures.py`, `specialization_typecheck.py`, `closed/names.py`, `typecheck_effects.py`, `prompt_values.py`, `typecheck_proofs.py` | 16 | P1, T |
| P3 A called reference over a generic procedure | `typecheck_dispatch.py`, `procedure_typecheck.py`, `prompt_values.py` | 8 | P2 |
| P5 `std/ask` and the role idiom | `stdlib_modules/std/ask.orc`, `workflows/examples/`, the registry row | 4 | P3; stage 4 Task 4a |
| P6 Documents | the specification entries, guide, library reference, `specs/` change lists, capability matrix | 6 | P5; blocked files clean |
| F Closeout | the exit test, ledger | 4 | all |

Total about 79 hours: T, O and L 17; prompts and roles 44; defects 10; the rest 8.

The basis of the prompt estimates is the prototype (12 files, 270 lines, built and run in one
working session, [below](#baselines-recorded-while-planning)), not a reading of the code. What it
leaves out is what the hours are for: the non-generic call path, the refusals and their messages,
exact effect summaries, tests. P1 to P3 were 46 hours before the prototype, with P3 a general
change to procedure references; they are 34 now, with P3 narrowed to a reference called where it
is bound.

### Task 0: Baselines and the kit (4 h)

- [ ] Move the kit of `experiments/authoring_revisions/inv/` (spike branch) to the task's scratch.
      Export `main` to a scratch path and make the three invariant files; record their hashes, the
      number of files that build and the number of those that name a provider in the ledger.
- [ ] Record `python experiments/authoring_revisions/probe.py step1_spec.py` output as the
      "today" table every later task flips rows of.
- Reviewer: a tracked program whose provider names are not of the form `providers.<x>`, or that
  needs a commands file to reach typecheck; say how many such files the gate still cannot see.

### Task T: The timeout operand (4 h)

- [ ] `tests/test_workflow_lisp_provider_call_policy.py`: the case
      `timeout_value … provider_result_timeout_literal_required` of
      `test_timeout_provider_call_policy_enforces_literal_type_and_positive_domain` becomes
      `test_timeout_accepts_a_name_or_a_field` (a workflow input, a `let*` name, a record field, a
      procedure parameter, a `bind-proc` argument, an agent turn all build);
      `test_timeout_refuses_a_computed_expression` keeps the code for `(+ t 1)`;
      `test_phased_timeout_stays_a_literal` (in `test_workflow_lisp_phased_239.py`, unchanged
      code).
- [ ] `tests/test_workflow_evaluated_provider_timeout.py::test_timeout_from_an_input_reaches_the_launch_and_the_policy_part`
      (the stand-in records the timeout it was launched with; the committed `policy` part equals
      that of the literal spelling);
      `::test_nonpositive_timeout_refuses_before_started` (code `provider_timeout_nonpositive`,
      exit 1, no `started` record, no provider call);
      `::test_run_recorded_with_a_literal_timeout_resumes_unchanged` (a run root recorded by the
      base build, never regenerated).
- [ ] Closed check: `test_closed_check_admits_an_inline_timeout_for_a_composed_call_only` (a
      `name` operand on `provider_phased` fails `effect_shape`).
- [ ] `tests/test_python_frontend_emit.py`: a Python provider whose `timeout_sec` is a workflow
      input emits a name and the program builds.
- [ ] Invariants identical.
- Reviewer: a timeout that differs between run and resume (an input cannot change; a field of an
  effect's result can) must diverge through `policy`; the refusal must precede the attempt
  directory; `report` must show the resolved value.

### Task O: Three list operators (7 h)

- [ ] `tests/test_workflow_pure_expr.py`: golden vectors for `list/take` (0, n, more than the
      length, negative), `list/all` and `list/any` (empty, mixed); the operator justification
      fixture gains three rows.
- [ ] `tests/test_workflow_lisp_list_traversal.py::test_list_traversal_authored_head_inventory_is_exact`
      gains the three heads; `::test_reduction_operators_are_pure_everywhere` (a `defun`, a
      `list/map` body, a condition).
- [ ] `tests/test_workflow_evaluated_loops.py::test_take_keeps_a_long_list_under_the_map_cap`
      (nine items, `list/take … 8`, `:max 8`: eight logged calls, exit 0) and
      `::test_run_that_failed_at_the_cap_before_the_change_resumes_to_the_same_code` (a run root
      recorded by the base build).
- [ ] The three operators are registered heads, so the specification's operator table (§10.2)
      gains their three rows in this task and
      `tests/test_workflow_lisp_reference_coverage.py` passes at this merge.
- [ ] Python frontend: `take`, `all_of`, `any_of` in `orchestrator/py/trace.py`, one emit test.
- [ ] Invariants identical.
- Reviewer: an old build reading a program with a new operator must fail closed
  (`pure_expr_operator_unsupported`), not misread it; `list/take` with a `Float` count.

### Task L: The typed list literal (6 h)

- [ ] `tests/test_workflow_lisp_list_traversal.py::test_typed_empty_list_in_every_position`
      (parametrized over a `let*` binding, a loop's initial state in both loop forms, `continue`,
      `done`, `:on-exhausted`, a `list/append` operand, a map source, an `=` operand). Before the
      change each case is `keyword_argument_invalid`, the one diagnostic C1 gives a keyword in a
      positional form; before C1 merged it was an uncaught `TypeError`, which is why L waited on C1.
      `::test_typed_list_has_the_digest_of_the_contextual_list` (a field, an argument, an `if`
      arm); `::test_typed_list_checks_its_items_and_its_context`
      (`pure_expr_operand_type_mismatch`, `type_unknown`, and `list_item_type_invalid` for
      `(list :of)`); `::test_empty_list_takes_its_type_from_continue_and_a_defun_argument`.
- [ ] The Python frontend emits `(list :of T)` where it emits a `loop-state` carrier only for
      typing an empty list (`tests/test_python_frontend_emit.py`, one case); emitted programs that
      build today keep their digest.
- [ ] Invariants identical.
- Reviewer: `:of` inside a generic procedure (the type name is a type parameter); a macro that
  produces `(list :of T)`.

### Task 0b: The defects the seeds meet (10 h)

The numbers are those of the design's §2.

- [ ] D1, `tests/test_workflow_lisp_staged_authoring.py::test_map_with_a_match_body_is_a_condition_inside_a_loop`:
      builds and runs to the value the `let*` spelling gives. Today: `compiler_defect`
      (`KeyError`).
- [ ] D2, `::test_empty_list_in_a_match_arm_is_typed_by_the_workflow_result`: builds; today
      `compiler_defect`. The arm's type comes from the position the `match` stands in, not from
      the other arm.
- [ ] D3, `::test_generic_procedure_called_in_a_map_body_runs_once_per_item` (two items, two
      logged commands, the list of results); today `procedure_call_unknown` naming an internal
      specialization. Prototyped: a typed call already rewritten to a specialization requested in
      the same pass is that specialization's call (15 lines in `procedure_typecheck.py`).
- [ ] D4, `::test_reference_chosen_by_if_refuses_with_one_diagnostic`
      (`proc_ref_literal_required`): passes on `main` since C1 merged; this task only pins it, for
      a plain reference and for one over a generic procedure.
- [ ] D5, `::test_bound_reference_over_a_parameter_passed_on`: first find the cause (4 hours at
      most). If the fix is local, the program builds and runs; if not, the test pins one named
      refusal that is not a compiler-owned message, and the defect goes to the roadmap's open
      list. The role idiom does not pass through this path.
- [ ] Invariants identical. D1 to D3 are refused today, so nothing that builds can move; show it.
- Reviewer: D1's cause was not found while planning: is the fix in the condition normalisation or
  in the map's binder scope, and do `cond` and an `and` operand share it; D3 inside a parallel
  map and inside a `let-proc` local.

### Task P1: A prompt as an argument (10 h)

A prompt application becomes an expression of type `Prompt[T]`, and `Prompt[T]` and `Provider`
become parameter types. Nothing consumes a prompt value until P2: after this task a call that
passes one still refuses, now with `prompt_value_escape`. The task ships the type, the
expression node, the head rule and the refusals, and must show that nothing else moved.

- [x] `tests/test_workflow_lisp_prompt_values.py::test_programs_whose_prompt_shares_a_name_keep_their_digests`:
      seven programs with digests recorded by the base build: a `let*` binding named like the
      prompt, used in `:prompt`; the same with the binding's value a provider call; a procedure
      named like the prompt; a prompt without slots; a prompt without slots named like a
      procedure, both used; a prompt named like a form (`record`); a prompt named like an operator
      (`list/length`). The first three are the review's.
- [x] `::test_prompt_application_has_type_prompt_of_its_result` (through a refusal that prints the
      type); `::test_prompt_value_positions_refuse` (parametrized over a `let*` binding, a
      `bind-proc` argument, a record field, a list element, loop state, an `if` value, a procedure
      result, a `defun` argument, a workflow input and result: `prompt_value_escape`);
      `::test_prompt_type_is_a_parameter_type_only` (a record field, a union field,
      `List[Prompt[X]]`, a workflow parameter, a `defun` parameter, a result type, inside
      `ProcRef[...]`: `prompt_value_escape`);
      `::test_provider_used_as_a_value_refuses_with_one_diagnostic` (D7: a `let*` binding, a
      record field, an `if` value, a procedure result, in reached code: `prompt_value_escape`
      where the base build gives `compiler_defect`);
      `::test_unreached_definition_that_names_provider_keeps_its_digest` (six programs recorded
      by the base build: `Provider` in a record field, a list item, a `defun` parameter, a result
      type, a `ProcRef` type and a `defproc` parameter);
      `::test_partial_application_and_proc_ref_of_a_prompt_stay_refused`.
- [x] `tests/test_workflow_lisp_prompt_identity_runtime.py` and
      `tests/test_workflow_lisp_prompt_calculus*.py` pass unedited.
- [x] Invariants identical.
- Reviewer: the application is a new expression node: every traversal that enumerates node
  classes, and `typecheck_proofs.py:_kept_match_subject`, which keeps the authored subject of a
  `match` unless it is on a list (the prototype needed one more entry there); a prompt value in a
  phased call and in `request-input`.

### Task P2: `Prompt[T]` and `Provider` as compile-time parameters (16 h)

- [x] `::test_wrapper_called_with_three_prompts_builds_three_specializations` (one checked
      procedure per prompt declaration and provider extern, in the wrapper's module; parameters
      are the values plus one per fill);
      `::test_two_prompts_with_equal_slots_get_two_specializations` and
      `::test_one_prompt_asked_of_two_externs_gets_two_specializations` (the prototype's first
      version failed both with "contradictory prepared bodies");
      `::test_specialization_name_carries_the_prompt_and_the_extern` (qualified names);
      `::test_wrapper_imported_from_another_module_holds_the_callers_prompt`;
      `::test_prompt_parameter_forwarded_to_another_wrapper`;
      `::test_non_generic_wrapper_with_a_prompt_parameter`;
      `::test_provider_argument_is_an_extern_name_or_a_forwarded_parameter` (a `String`, a `let*`
      alias and an `if` refuse).
- [x] `tests/test_workflow_evaluated_prompt_values.py::test_wrapper_calls_have_the_policy_parts_and_prompt_texts_of_calls_written_in_place`
      (stand-in run of both spellings: three calls in sequence, two map items, four in two loop
      rounds; nine distinct identities, each the in-place identity followed by the
      specialization's frame);
      `::test_kill_inside_a_wrapper_call_resumes_with_one_dispatch`.
- [x] `tests/test_workflow_evaluated_spend_cap.py::test_cap_refuses_an_unpriced_model_through_a_wrapper_before_launch`;
      `tests/test_workflow_evaluated_provider_usage.py::test_wrapper_call_reports_the_usage_of_the_call_written_in_place`.
- [x] Invariants identical; `tests/test_workflow_lisp_let_proc_bindings.py` and the procedure
      specialization tests pass unedited.
- Stop point: after the first three tests pass, compare the size of the change with the
  prototype's; more than about three times its lines for the same behaviour goes back to the
  coordinator before the rest is written.
- Reviewer: the effect summary of a generic wrapper (the prototype types the call provisionally
  and names no provider until specialized: what does an `:effects` ceiling on the wrapper see);
  a wrapper with two prompt parameters; source positions of diagnostics raised inside a
  specialization; a prompt declared in a third module.

### Task P3: A reference over a generic procedure is called where it is bound (8 h)

- [x] `tests/test_workflow_lisp_generic_references.py::test_bound_generic_procedure_is_called_at_two_types`
      (today `type_mismatch`);
      `::test_role_bound_once_is_called_with_prompts_of_three_result_types`;
      `::test_name_bound_into_a_reference_and_rebound_before_the_call_keeps_its_binding_site_value`
      (the stand-in records the model it was launched with; the prototype without the
      pre-binding launched the rebound value);
      `::test_operand_with_an_effect_runs_once_at_the_binding` (one logged command, two calls);
      `::test_uncalled_reference_over_a_generic_procedure_keeps_its_digest` (recorded by the base
      build; the prototype's first version moved it);
      `::test_bound_generic_reference_passed_to_a_procref_parameter_stays_refused`
      (`proc_ref_signature_invalid`);
      `::test_binding_an_argument_whose_type_is_a_type_parameter_stays_refused`;
      `::test_type_parameter_is_never_a_prompt_or_a_provider` (`(keep (work …))`:
      `prompt_value_escape`);
      `::test_role_bound_inside_a_procedure_from_its_parameter`.
- [x] `tests/test_workflow_evaluated_prompt_values.py::test_edited_role_literal_plans_a_cut_at_that_roles_first_step`
      (plain `resume` after the edit: no identity moves; the cut names `policy` and `values`; the
      commits before it are kept).
- [x] Invariants identical; `tests/test_workflow_lisp_callables_coherence.py` passes unedited.
- Reviewer: a reference called only inside a nested `let*`, a loop body, a map body or a
  `let-proc` local (the prototype decides "called" by walking the `let*` it is bound in); two
  roles over one wrapper sharing an operand name; a role bound in a macro expansion.

### Task P5: `std/ask` and the role idiom (4 h)

- [x] `orchestrator/workflow_lisp/stdlib_modules/std/ask.orc`: `ask`, with the signature of
      design §4.4.
- [x] `tests/test_workflow_lisp_std_ask.py::test_ask_is_importable_and_bindable_across_modules`;
      `::test_macro_over_a_role_call_compiles_and_a_template_that_writes_the_call_refuses`
      (`macro_hidden_effect` for the second).
- [x] One example under `workflows/examples/` with its registry row and a stand-in smoke run.
- Reviewer: a role with a template that needs no model; the import line's cost in a short
  program.

### Task P6: Documents (6 h)

- [x] The specification entries of design §14, each as one sentence and its codes, stated without
      "today" or "after"; the sentences listed under "Text that leaves" removed;
      `tests/test_workflow_lisp_reference_coverage.py` passes with the new codes
      (`prompt_value_escape`, `provider_timeout_nonpositive`, `list_item_type_invalid`).
- [x] Guide: a "Roles" recipe, the loops section with `(list :of T)`, meeting a map's cap, and the
      standing guidance of design §8.1 on living documents. Library reference: `std/ask`.
      Change-list entries in `specs/dsl.md` and `specs/versioning.md`; the timeout operand in
      `specs/providers.md`. Surface coherence: the amendment of design §10.
- [x] `docs/index.md` and the capability matrix: one row for prompt values and roles, and one that
      records the language server, the REPL and source-site inspection as not updated for prompt
      values.
- [x] From the review of P3 and P5 (2026-11-29): the library reference documents `std/ask`; the
      specification states that a call through a reference over a generic procedure is rewritten
      by the name it is bound under only (an alias keeps `type_mismatch`); the capability matrix
      carries the `let-proc` limit as a caveat (a role with a provider bound, called in a local,
      is refused; record row let-proc-role-capture); and the compiler's names hold `;`, which no
      authored name can (versioning entry P3).
- Reviewer: every sentence about `:doc` on a living document must match design §8.1.

### Task F: Closeout (4 h)

- [ ] The headline exit test. The three seeds of `experiments/authoring_revisions/seeds/` compile
      as written and pass the seed's demo.
- [ ] Ledger: each task's commit, review result, the invariant hashes and the two counts.
- [ ] Re-run on the final tree the alias probe and the `let-proc` guard shapes of the review of P3
      (`tests/test_workflow_lisp_generic_references.py`: the alias, guard and outside-the-guard
      tests).

## Baselines Recorded While Planning

Spike branch `spike/authoring-revisions`; every tree exported to the same path; kit under
`experiments/authoring_revisions/inv/`.

**T, the `:of` part of L, and O** (prototype `fd527d04` on base `4bae0a7c`, bare compile): the
invariant files are byte-identical.

| Invariant | Base `4bae0a7c` and prototype `fd527d04` |
| --- | --- |
| Corpus snapshot (55 rows, 11 built) | `810baec5c6db3bf8fb22989a4c2cdc2fdff076c71ca5416f0c44b6f9df2a1ce0` |
| Compile of every tracked `.orc` (634 files: 45 exit 0, 589 exit 2), raw output | `18e2cf6f9998c4afa057b58437ebcb16c598d5a8cc4284d9ad8a12e9d8727966` |
| Same, normalized hashes of the 45 built programs | `a2fce34d1e244872c305003dc931d3af3668cace9d351cefdd1b02d257fe9690` |
| Run-reference program digests (249 files, 125 test folders, 128 programs) | `04939fb6f2c2fabcebef837438f65d7fa44196238db81dc1289e27735f30d801` |

None of the 45 files that build bare uses `:timeout-sec` or `(list)`. The review therefore
compiled the 59 tracked files that do, on the same two commits, each with a generated provider
externs file: 21 build, and every file has the same exit code and program digest on both. That
result is the baseline for T, L and O until Task 0 re-records with the changed kit.

**Prompts and roles** (prototype `bf4fed6b`, 12 files and 270 lines over `7efd102b`, the spike
with T, L, O, I1 and I2a; kit with generated provider externs):

| Invariant | `7efd102b` and `bf4fed6b` |
| --- | --- |
| Corpus snapshot (55 rows, 11 built) | `810baec5c6db3bf8fb22989a4c2cdc2fdff076c71ca5416f0c44b6f9df2a1ce0` |
| Run-reference program digests (249 files, 125 test folders, 128 programs) | `04939fb6f2c2fabcebef837438f65d7fa44196238db81dc1289e27735f30d801` |
| Compile of every tracked `.orc` outside the probe directory, each with a generated provider externs file (635 files; 61 build, 40 of them name a provider), raw output | identical; rows hash `b51ae26fe9298101d3b05541ad3190b18a915e6550ef74a18c2027db015f1a21` |
| Same, normalized hashes of the 61 built programs | identical; rows hash `30ef3badbfadba24077a7879f9f613b7d004fb53c54ddbb866ec6da6bb9f9b28` |

The first two files are byte-identical and equal those of `4bae0a7c` above. The two trees differ
in the probe directory itself, so `inv/cmp_inv.py` compares the compile rows of every other file
and prints the hash of the compared rows. With a bare compile 45 files build and none names a
provider; with generated externs 40 programs with provider calls are inside the gate. The spike
tip `4aca9f81` adds two lines after `bf4fed6b`, on a path only a unit test without an extern
environment reaches.

Runs with the stand-in on the prototype (`experiments/authoring_revisions/README.md` names each
scenario):

- A wrapper in a library module, three roles, nine calls (three in sequence, two map items, four
  in two loop rounds): nine identities; `policy` parts and prompt texts equal, step for step, to the program
  written in place; a kill resumes with one dispatch; an edited role literal plans a cut at that
  role's first step.
- With a metered template and a stand-in that reports usage, under `--max-cost-usd`: `usage.json`
  rows and `report` usage equal to the program written in place; an unpriced model refuses
  before launch.
- `staged.orc` (39 lines) and `milestones.orc` (44), written with `std/ask` roles, and
  `roles.orc` (48, agent turns in place) compile as written and pass the 14 scenarios of the
  seed's own demo with the call and conversation counts of the originals.
- Narrow run on the spike tip `a84ff86e`, 462 tests of the prompt calculus, prompt identity,
  structured results, `let-proc`, provider policy, agent composition, corpus and site modules:
  461 pass; the failure is the flip named in Task T.
- Sampled broad run on `bf4fed6b` (`--sample 10`, seed 548290): 1,486 passed, 102 skipped, 1
  failed, a unit test that calls the provider typecheck without an extern environment; the tip
  fixes that path (two lines) and the test passes. The whole suite was not run.

## What This Makes Harder

- **Finding a program's prompts.** A prompt is no longer used only inside `provider-result`:
  source-site inspection, the language server and any tool that lists prompts by scanning calls
  must follow a prompt argument into the wrapper.
- **A definition's name is now more than its declaration.** A specialization's declared name
  carries a prompt and an extern; anything that parses a canonical name, or assumes one declared
  name per source procedure, must allow `<…>`.
- **Renaming a prompt or switching a role's extern moves identities,** where the same edit to a
  call written in place moves only its `declaration`.
- **The specialization pass.** Two more kinds of compile-time argument; a diagnostic raised inside
  a specialization must still point at the author's call.
- **A `let*` that binds a called generic reference also binds its operands.** Tools that show a
  workflow's bindings see compiler names there.
- **Relaxing the argument-only rule later.** A `let*`-bound prompt, a prompt in `bind-proc`, a role
  as an argument and an agent in a role (design §8) each relax one refusal and add a case to the
  passes above.
- **Static budgets.** A timeout that is an input is not known at compile time; a tool that sums
  literal timeouts sees a name.
- **Three spellings for a list's type** (context, `:of`, the carrier) until the carrier's
  single-field use is migrated.
- **The operator table.** Each new operator is five code sites, golden vectors, a Python name and
  a reference row.

## Not Verified While Planning

- **The prototype is not the implementation.** It handles generic wrappers only; it has no
  diagnostics for the refused positions and types of design §4.1 and admits some of them; it
  prints short names (`role<work@b>`) where the design asks for qualified ones.
- A non-generic wrapper with a `Prompt[X]` parameter; a wrapper with an `:effects` ceiling; a
  prompt declared in a third module; `std/ask` supplied through a compiled import (the seeds
  supplied it from a source root).
- A role call inside a parallel map and inside a `let-proc` local; a role bound in a macro
  expansion.
- An operand with an effect bound into a role: the pre-binding makes it run once by construction;
  no run checked it.
- The causes of D1 and D5 (Task 0b).
- `request-input :timeout-sec`: the probe failed on an import and was not repeated.
- The language server, the REPL and source-site inspection on any new form.
- E1 and C1 together with these changes: the spike merged I1 and I2a only. The whole suite was
  never run on the spike; two sampled runs were (before and after the prompt prototype).
- The seeds against I1 as merged: the spike holds I1 from before its review rounds, without the
  program-level run-reference rule. The seeds hold no run reference; a map body of their
  milestone shape (a loop over two calls) was probed on `main` after the merge and builds and
  runs in a program with no run reference. The seeds themselves were not recompiled.
- The per-change columns of the design's size table are an attribution between two compiled end
  points, not separate compiled versions.
- That `(list :of T)` inside a generic procedure substitutes the type parameter.
- Wording of every new diagnostic.

## Rulings

Coordinator's rulings on the review, 2026-11-13:

| # | Ruling | Applied as |
| --- | --- | --- |
| M1 | One resolution rule for a prompt head, chosen so every program that compiles today keeps its meaning and digest | Design §4.1; seven pinned programs in P1 |
| M2 | The macro rule is the specification's §36, not widened | Design §4.7; the amendment is gone; a test in P5 |
| M3 | The snapshot fill is deferred | Design §8.1; S0 to S2 removed |
| M4 | The compile invariant generates provider externs | Global constraints; Task 0; the kit on the spike |
| M5 | Feasibility of the specialization settled by probe before acceptance | The prototype and its results above; P2 and P3 re-estimated; D3, D4 and D5 in Task 0b |
| M6 | Design §9 true edit by edit | Design §9 |
| M7 | One type-formation rule with its diagnostic | Design §4.1; tests in P1 and P3 |
| M8 | An `Agent` in `bind-proc` and `ask-agent` deferred; the `let*` provider alias dropped; `let*`-bound prompts kept only if free | Design §8.2 and §8.3: they are not free, so deferred; P4 removed |
| 9 | T and O first; L after the four branches; then 0b, P1, P2, P3, P5, P6, F | Tasks |
| 10 | Decide whether the specialization is named after the prompt | Yes, and after the extern: design §4.2. The name is identity, and no program that compiles today has such a definition |
| 11 | Minors | m1 to m6 and m9 to m11 applied; m7 and m8 fall with the deferred snapshot and their content is in design §8.1 |

Planner's rulings, with the cost if wrong:

| # | Ruling | Reason | Cost if wrong |
| --- | --- | --- | --- |
| 1 | A prompt value exists only as an argument | Every other position needs a compile-time binding that is erased, or a run-time value; no seed needs one | A relaxation of design §4.1, position by position |
| 2 | Files are read at the call | Only an effect can record a read | None found |
| 3 | The prompt and the extern go in the specialization's declared name, not in a new key component | The key format and its checker stay as they are, and step names gain what they lacked | A rename moves identities; a later key component would move them once more |
| 4 | A generic reference is rewritten only when called, by pre-binding its operands | Sound for rebinding and for effects; touches nothing that compiles today; avoids the bound-reference path with its open defects | A role cannot be passed on; taking that up means that path |
| 5 | `(list :of T)`, not a typed binder | One spelling for every position | A second spelling if a binder annotation is added later |
| 6 | `list/all` and `list/any` take a `List[Bool]`; no binder form | `list/map` already maps | `(list/all (list/map …))` is longer than a binder form at each use |
| 7 | A timeout below 1 from a name refuses the step; it is not clamped | A silent clamp changes what the author wrote | A run that would have continued stops |
| 8 | The library module is `std/ask`, with one wrapper | One import line; a second wrapper arrives with design §8.2 | A rename |

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-13 | Design and plan committed as proposed (`a0de5902`). Independent review: accept after fixes, 0 blockers, 8 majors, 11 minors. Coordinator's rulings recorded above. Scope cut to what the seed and the search need: the snapshot fill, an `Agent` bound into a role and `ask-agent` are deferred with no task; total from about 118 to about 79 hours. No provider spend |
| 2026-11-13 | M5 settled by probe on `spike/authoring-revisions` (`bf4fed6b`): a compiler prototype of prompt values and roles, 12 files and 270 lines, builds and runs the role idiom over a wrapper in a library module and the three seeds as written. The specialization belongs to the wrapper's module; identities are the caller's with the specialization's frame; `policy` parts, prompt texts and reported usage equal the program written in place. Found on the way: the definition key needs the prompt and the extern (carried in the declared name); a generic call in a map body is refused on `main` (D3); a rebound operand needs pre-binding; an uncalled generic reference must not be rewritten. The three invariants, the compile with generated provider externs, are identical before and after the prototype. P1 to P3 re-estimated from 46 to 34 hours |
| 2026-11-13 | Design and plan accepted by the coordinator (`713cfe94`). The review's eight majors are applied and the feasibility question (M5) is settled by a compiler prototype, not by argument. Scheduling ruling: no task of this plan starts before the surface-coherence branches E1, I1 and C1 are merged, T and O included, although they do not depend on them: six code branches are already in review on a loaded machine and three of them edit the same typecheck and elaboration modules. Open question put to the owner, not blocking: with the agent half deferred (design §8.2), fresh against continued is still an edit at each call site; it comes back into the plan (about 8 hours and an Agent Sessions amendment) when the conversation dimension is searched, which the first search space (effort per role) does not do. |
| 2026-11-13 | Corrected after surface coherence C1 (`b6646fde`), I2a (`bdf49443`) and I1 (`624ff688`) merged to `main`; E1 is not merged and every sentence about it is unchanged. Why: the page named the three as branches in flight, listed their files from the accepted design and assumed a map body that is not one call compiles everywhere. What: the three rows of "What Must Merge First" (status; file lists from `git diff --stat` of each merge against its first parent: C1 also `typecheck_dispatch.py` and `workflows.py`, I1 eight more files, I2a `macros.py` and the migration script and not `orchestrator/py/emit.py`); the waits of L and 0b; Task L's starting diagnostic (`keyword_argument_invalid` in each of its nine positions, probed); D4's pin (probed for a plain reference and one bound over a generic procedure); the headline exit test and the I1 row now state the condition under which a two-role map body compiles (probed through `orchestrator run`: a loop over two calls as a map body runs with no run reference in the program and is `list_map_effect_body_unsupported` beside one; one call with pure arguments runs beside one, an effect in its argument refuses); one line under "Not Verified While Planning". D3 is still `procedure_call_unknown` on `main` (probed). Ruling 9 and the rows above are left as recorded. No provider spend |
| 2026-11-14 | Task 0 done on `feat/authoring-timeout` (kit `ff5bcf37`). The kit lives in `scripts/invariants/` (the defect backlog's `inv.sh`, not a second copy): `compile_all.py` now gives each source that mentions `providers.<x>` a generated provider externs file and prints the files, the builds and how many builds name a provider; `RUNREF=DIR` runs the run-reference test modules serially and `program_digests.py` writes their digests. Left out of the spike kit: the normalized hashes (`norm.py`; no task here changes the target) and `cmp_inv.py` (no tree differs in a probe directory; `cmp` of the files). The probe `experiments/authoring_revisions/probe.py` (the spec loaded with `runpy`, not `exec`) and `step1_spec.py` are in the repository; `step1_today.txt` is the "today" table on `main`. Baselines on `main` at `9bb55dda`, re-recorded with the changed kit: corpus snapshot 55 rows, 11 built, `a28d522c4460ded4e98e73ff470e5118daca7f43502fb8cd4d329c16bae4df3b` (planning: same counts, `810baec5…`); compile of every tracked `.orc`, each with generated externs, 638 files, 64 build, 43 of them name a provider, `f10ece03fdb90355dd28e7facfd54efb8115a2ae38df910ef2a17107ae9a22bf` (planning: 635, 61, 40, hashed by `cmp_inv.py`, not comparable); run-reference digests 235 program files, 118 test folders, 121 distinct programs (422 tests passed), `c493c1f433fc566185ddb8b66ed3a58ab61ad6dd5467d561293397bb107581e2` with `RUNREF=/tmp/autht/ex` (the programs embed the directory, so the hash holds only for it; planning: 249, 125, 128, `04939fb6…` in `/tmp/lr-tmp/rr`, which no run elsewhere can match). The corpus hash moved inside `e0a978ad..6a646c74` of the defect backlog's ledger (`810baec5…` at `e0a978ad`, `a28d522c…` by `6a646c74`, likely the stage 4 Task 3a and 3c-A retargets, not traced further), before E1 and the call-site fix merged; the compile counts of planning were taken on the spike tree `7efd102b`, not on `main`; the fall in run-reference counts was not traced. What the gate still cannot see, by first diagnostic of the 574 that do not build: 42 `command_boundary_closure_missing` and 45 `command_adapter_missing_contract` (need a commands file), 35 `provider_result_prompt_invalid` (need prompt externs), 5 `provider_result_provider_invalid` (three dotted names such as `providers.worker.codex`, two named only in an imported module), 75 `entry_workflow_required`, 255 `workflow_execution_target_retired`. No provider spend |
| 2026-11-14 | Task T done on `feat/authoring-timeout` (`5617e367`, base `main` `9bb55dda`). `:timeout-sec` on a composed `provider-result` or an agent turn takes an `Int` literal of at least 1, or a name or a field with no effect: a workflow input, a `let*` name, a record field, a procedure parameter, a `bind-proc` argument and an agent turn build (`test_timeout_accepts_a_name_or_a_field`); `(+ t 1)` stays `provider_result_timeout_literal_required`, a `String` name is `provider_result_timeout_type_invalid`, a literal `0` `provider_result_timeout_nonpositive`; a phased call with a name or an input keeps `provider_result_timeout_literal_required`, and the closed check fails a `name` operand on `provider_phased` with `effect_shape`. At run time a value below 1 refuses the step before its `started` with `provider_timeout_nonpositive`, nothing launched and no attempt directory, with exit 1, not the exit 2 the task text names: a step reached during a run that refuses before `started` exits 1 by the CLI contract (`input_file_read_failed`, the output-slot codes); exit 2 is a refusal before execution. A timeout from an input reaches the launch (the failed attempt and `report` show `timeout_sec` 1 under a hanging stand-in), its `policy` part equals that of the literal spelling and differs for another value; the run recorded by the base build (`tests/fixtures/provider_timeout_literal_pre_change`) resumes with one new launch. Through the CLI with the stand-in, a name timeout also resolves correctly in a loop body, a map body, under `let*` shadowing, through a procedure in a map body, in a `let-proc` local and through a `bind-proc` whose name is rebound. The Python frontend emits the name (`test_workflow_python_declarations.py`; the plan's `test_python_frontend_emit.py` does not exist). One flip the plan did not list: the `timeout_not_positive_literal` case of `test_workflow_lisp_closed_program_check.py` forged a name, now admitted, and forges a literal `0`. No defect-backlog row moved. `specs/versioning.md` gains the entry (the other documents: fix round 1 below). Invariants with the kit of Task 0: corpus snapshot and run-reference digests byte-identical (`a28d522c…`, `c493c1f4…`); every compile row of the 638 files of the base is equal on the tip (the tip's `compile.json` restricted to the base's files and written as `compile_all.py` writes it hashes to the base file's own `f10ece03…`), the tip adds one tracked file, the fixture's `main.orc`, which builds: 639 files, 65 build, 44 of them name a provider. No provider spend |
| 2026-11-14 | Tasks 0 and T, fix round 1 after the independent review (approve after fixes: 0 blockers, 2 majors, 9 minors). Coordinator's ruling: exit 1 for `provider_timeout_nonpositive` is what `specs/cli.md` prescribes for a step refused during a run; Task T's text above now says exit 1 (it said exit 2). M1: the refusal printed a pointer to a table without its row and then `resume`, which reaches the same value forever; `orchestrator/cli/recovery.py` now prints a fresh `run` with the recorded inputs to correct, and, for a value in the source, the edit and the plan that `resume` then prints, with no plain `resume` line, and `specs/cli.md` has the recovery row and the code row. M2: the operand is stated in `specs/dsl.md` (two places), `specs/providers.md`, the frontend specification (two sentences), the drafting guide and the capability matrix. Minors: the versioning entry names the one refusal whose code moves (a non-`Int` name: `literal_required` to `type_invalid`); the run-time check and the closed-check test of the operand are helpers, so `resolve_provider_input` (13) and `_Checker._check_effect_node` (98) are no higher than on `main`; the ledger's unreproducible rows hash, the merges named for the moved corpus hash and the run-reference directory are corrected in the rows above; the kit README compares the rows of the base instead of `cmp` when a task adds a tracked `.orc`, says the run-reference hash holds for its directory, and lists what the gate misses with counts; `program_digests.py` says `RUNREF=DIR`; the fixture is re-recorded by the base build `9bb55dda` with a scratch `HOME` and holds no home path; the kit binds dotted provider names and `prompts.<x>` externs. Not changed (m9): `report` shows a timeout only in a timed-out attempt's error, as for a literal; the refusal message carries `value=`. Baselines with the widened kit on `main` (`9bb55dda`; `99726a3d`, merged, changes documents only): 638 files, 75 build, 54 of them name a provider, `compile.json` `3b3184d59fb4b434ada6c713acf00f0e3eb83d387cda8661a85621aa61bf905b`, corpus snapshot `a28d522c…` unchanged. Tip `a4ad4d27`: every base row equal (the tip's rows of the base's files hash to `3b3184d5…`), plus the fixture's `main.orc`, which builds (639, 76, 55); corpus snapshot identical. No provider spend |
| 2026-11-14 | Tasks 0 and T, fix round 2 after the re-review (approve after fixes; M1 and the minors closed, one sentence of M2 open, three new minors). R1: `docs/design/workflow_lisp_provider_call_policy.md` states the operand; a further grep of `specs/`, `docs/` and the READMEs finds only phased, historical (the YAML gap list) and the search driver's own admission rule. n1 to n3: the recovery lines of `provider_timeout_nonpositive` name the refused step and say that it launched nothing; a value from an earlier step's result (the operand's dependencies, which the runtime has) gets one route, correct what the first committed of those steps reads, then the printed `invalidate` and `resume`; any other value gets two conditional routes, a new run with the input corrected, its `:default` included, and, for a value written at or before the step that is not an input's default, the edit and the plan `resume` prints. The refusal carries the step's identity and the dependencies (`ProviderTimeoutNonpositive`, the identity set in `effect_inputs`); the `specs/cli.md` recovery row says the same. Two CLI tests, failing first: a `:default 0` edited to 5 continues by the printed `run`, and no `--accept-changes` advice leaves the default out; in a map whose first item launched, a second item's value from a command's result names the refused step and continues by the printed `invalidate` and `resume`. `main` `e2cbc14c` merged (experiment kits and ledgers only). No provider spend |
| 2026-11-14 | Task T, fix round 3 after a narrow check of round 2 (one major). R2: the steps a refused timeout depends on at run time are not only its data sources: a serial map's earlier items are among them, so for a map over a list written in the source or over an input, round 2 told the user to invalidate the previous item, which launches it again and is refused again. Ruling applied: the runtime cannot tell the two apart, so when there are dependencies the recovery supposes and does not assert: "if the timeout comes from the result of P …" with the printed `invalidate` and `resume` for each named step (at most three in journal order, else the first and "or a later step"), then "otherwise:" the new-run and edit routes; with no dependency only the latter, as before. m10: when the journal cannot be read the named steps are said to be in an order not known. `specs/cli.md`'s recovery row says the same. Two CLI tests, failing first: a map over a list written in the source whose second item is 0 continues by the edit and the plan `resume` prints; a map over `(list 5 t)` with `t=0` continues by the printed `run` with `t=5`; the producer test continues by the printed `invalidate` of the true producer and `resume`. The reviewer's `rr2_cases.py` on `b586a393`: cases 1 to 6c print only true statements and each completes by a printed route; 7b and 7c now suppose item 1 and print the routes that apply (7c by the printed `run` with `t=5`, checked by hand). `main` unchanged at `e2cbc14c`. No provider spend |
| 2026-11-14 | Task 0b done on `feat/authoring-0b` (base `main` `1b910fc8`; fixes `21b86417`, corpus `eb49a332`). Reproduced on the base first: D1 `crash KeyError wcc/elaborate.py:_infer_expr_type` (record row D8), also with `cond` and an `and` operand; D2 `crash TypeError wcc/elaborate.py:_elaborate_list_to_value`, no `KNOWN` row (the design's program crashes on its subject, a variant with a list field, which is finding T8.1 of the corpus rule ledger; with the subject bound first the `(list)` arm is `list_empty_type_context_required`, since a `let*` body passes no expected type); D3 `procedure_call_unknown` (row E7); D4 `proc_ref_literal_required` (pinned, plain and over a generic procedure); D5 `procedure_lowering_unresolved` (row E8). **D1:** the cause is the map's binder scope, not the condition normalisation: a loop's command scope does not bind a pure `list/map`'s binder, so any `let*` in the body whose value reads it (one written there, or the one the normalisation writes for a `match` in an `if`, `cond` or `and` condition) raised `KeyError`; `cond` and `and` share it. Fix: the body is elaborated as before and, only when that raises `KeyError` for the binder, again with the binder bound as a parallel map binds its item. **D2:** the `match` keeps its subject as written, whose lists and maps carry no item types; a subject holding a list or a `list/map` outside a `let-proc` local's body now carries its typechecked form, as one holding a `cond` did (rows D14 and D20-map-argument fixed with it). **D3:** a serial map's body is typed as written and again inside its loop, where the generic call already names the specialization the first typing requested; that call is now typed as the rewrite typed it. Parallel maps and a local written outside the map already built (pinned); a `let-proc` written in a serial map body is `proc_ref_unknown` whatever it calls (new row E7-local). **D5** (cause found in about an hour): the pure procedure is expanded where it is called and its parameters renamed, and the reference over the renamed parameter matches no specialization made from the definition; a row found by identity would copy in the definition's names, so the fix belongs to the bound-reference path beside rows `E23-*`, not local. Named refusal `proc_ref_binding_parameter_unsupported` (row E8 amended; roadmap open list, twelfth batch). Also found: a `match` arm whose value is its own binder fails the closed check (new row D26). Tests `tests/test_workflow_lisp_staged_authoring.py`: 22, of which 17 fail on the base and 5 are pins (D4 twice, the D5 workaround, D3 in a parallel map and through a local outside the map); three are runs killed inside a command and resumed to the value and committed identities of a clean run. Differential corpus `tests/test_workflow_lisp_staged_authoring_differential.py`, 571 programs, expectations by the committed generator on an export of `1b910fc8` and on the tip: 368 build on the base and keep their digest; of 64 refusals 4 keep their code, 40 (D3) build, 20 (D5) change to the named code; of 139 crashes 129 build and 10 keep `KNOWN` keys (D4-subject-match, D25); all 169 newly built programs give the value and command log of their bound spelling on the base. Invariants with the kit, base and tip `21b86417`, byte-identical: `compile.json` `f13ed765cf8eebd967394efb0aa14dc8b919c02ce4dbc2cfb4b65591376fc7e0` (644 files, 80 build, 59 of them name a provider), `digests.json` `00cc8eb235925f779aa7e264094de8bf0fbd0e11364c17c02c042c3ecb29a059`; run-reference digests not run. No provider spend |
| 2026-11-14 | Task L implemented on `feat/authoring-typed-list` (base `main` `9bb55dda`, `main` `fc07bfea` merged). `(list :of T item…)` at every target and in every position: `T` resolves as a `loop-state` field type does (a type parameter in scope included), items are checked against it, a position that states another list type is `pure_expr_operand_type_mismatch`, `(list :of)` or a non-name after `:of` is `list_item_type_invalid`, an unknown name `type_unknown`. An empty `(list)` takes its type from a `continue` value and a `defun` argument. Where the position states `List[T]` the typed list builds the untyped list's program (equal digests, tested for a field, a workflow argument, an `if` arm and a non-empty list); with an effect element it is admitted and refused exactly as the untyped list (E1). Deviations: an `=` operand gets `=`'s own list refusal (`pure_expr_operand_type_mismatch`, as for two named lists); a prompt fill takes the typed list through a `let*` name, since a list written in place is outside the fill identity grammar (`prompt_fill_identity_unsupported`, as `(list "a")`) and widening that grammar would add an identity rule; the Python frontend emits no carrier, so its case is `cont([])`, which now builds, and the emitter is unchanged; a `List[T]` in a generic body stays `list_collection_contract_unsupported` with or without `:of`; the `match` arm (D2) is left to 0b. Invariants: `scripts/invariants/inv.sh` identical (`compile.json` `c834ad3e…`, `digests.json` `a28d522c…`; 638 files, 49 built); compile with generated provider externs identical (638 files, 64 built, 43 of them name a provider; normalized programs `126f59e6…`). No provider spend |
| 2026-11-14 | Task L fix round 1 after the independent review (approve after fixes; 0 blockers, 1 major, 5 minors; the seven deviations accepted). F1: a name after `:of` resolves as a type, a binding only when it is that type parameter; a value's name is `type_unknown`, and a type named like a value is the type. F2: only an empty `(list)` without `:of` takes the loop state's type as a `continue` value, so every other wrongly typed `continue` value keeps `loop_recur_continue_type_mismatch`. F3 to F5: §10.3 states the defun-argument check as an open defect, lists the positions that type an empty `(list)` as they build, and states the keyword refusals. F6: six new test cases. `main` `99726a3d` merged (docs only); `inv.sh` on `99726a3d` and the tip identical (`c834ad3e…`, `a28d522c…`). Defect for the backlog: a `loop-state` field type reads a value's type before a type of the same name (on `main`). No provider spend |
| 2026-11-14 | Task L after the T8 merge: `main` `644870e7` merged (§10.3 rewritten there). Conflicts in the frontend specification, `specs/versioning.md` and this ledger only. `main`'s §10.3 taken whole; the typed form, its refusals and two open defects (a `defun` argument's type unchecked; `:of` in a macro template that binds a value named like a type) placed in its "Constructor" paragraph; the `defun` argument and the `continue` value moved from the refused to the accepted places of "Empty list", with the conditional-branch exception, `:on-exhausted` and a `let-proc` local's result added to the refused ones. L's versioning entry moved into the change list whose heading now names both designs. Every listed position re-probed on the merged tree and on `main`: they differ only where L admits (a `defun` argument, a `continue` value, the `:of` forms). `inv.sh` on `644870e7` and the tip identical (`compile.json` `f13ed765…`, `digests.json` `00cc8eb2…`; 644 files, 80 built, 59 of them name a provider). No provider spend |
| 2026-11-14 | Task O implemented on `feat/authoring-list-ops` (code `3844e1fe`, documents `f711793c`, base `9bb55dda`). `list/take` (`List[T]`, `Int` to `List[T]`), `list/all` and `list/any` (`List[Bool]` to `Bool`) are catalog operators of the list group; a count that is not an `Int` or a reduced list that is not a `List[Bool]` refuses with `pure_expr_operand_type_mismatch` (a `Float` count included). New logic sits in two helpers per layer; the existing dispatch functions only route to them (`evaluate_pure_operator` grows by one branch; it was over the complexity limit before). Python frontend: `take(xs, n)`, and `all_of`/`any_of` given one non-callable argument (a list) emit `list/all`/`list/any`; with thunks they keep their short-circuit meaning, since both names already existed. The run root for the resume test was recorded by the base build (`tests/fixtures/map_effect_cap_before_take`); its source lives in the test module so the compile of every tracked `.orc` is unchanged. An old build refuses a source that uses one of the operators, also on `resume` (`pure_expr_operator_unsupported`), and a closed program that holds one (`closed_program_invalid`, naming the operator): probed. Invariants (`scripts/invariants/inv.sh`, bare compile): base and tip byte-identical, compile `c834ad3e…` (638 files, 49 built), corpus `a28d522c…` (55 rows, 11 built); the generated-externs counts of Task 0 were not recorded here (that kit is re-recorded on `feat/authoring-timeout`). Narrow run of the changed modules and every module importing the changed files: 2,545 passed. Sampled broad run (seed 930725): 1,658 passed, 103 skipped, 1 failed, the baseline timing test `test_host_work_is_charged_to_the_wall_budget`, which passed alone. No defect-backlog row moved. After merging `main` at `fc07bfea` (documents only): invariants of `fc07bfea` and the merge byte-identical (same two hashes), the changed modules with the reference-coverage and defect-backlog tests 526 passed. No provider spend |
| 2026-11-14 | Task O, revision after the independent review (spec compliance approve after fixes, quality approve; 0 blockers, 1 major, 4 minors). `main` merged at `718617bb` and then `644870e7` (corpus T8): the versioning intro is `main`'s and the entry is now "O, three list operators" after T's; §10.3's operator table, which names the list operators by name, gains the three rows and their refusals; the Form Index keeps `main`'s rows for the five older operators and this task's three. M1: `docs/design/python_workflow_frontend.md` names `take` and the list form of `all_of`/`any_of`. m3: `all_of`/`any_of` take the reduction only for a Python list or a value typed as a list (or not typed in the frontend); one argument that is neither a callback nor a list keeps `python_when_thunk_required` (test, three cases). m4: the recorded-run fixture re-recorded with the base build `9bb55dda` in a scratch workspace and `HOME`; its command is the executable `./step.py`, so `run.json` pins no interpreter and names no path of this machine (the timeout fixture has no command, so it had nothing to show here). m1, m2: `scripts/invariants/inv.sh` with `RUNREF` on `main` `718617bb` and the tip `bb72eb4e` (the later commits change documents only): compile `f13ed765…` (644 files, 80 build, 59 of them name a provider), corpus `00cc8eb2…` (55 rows, 11 built), run-reference digests `c727bc8d…` (235 program files, 118 test folders, 121 programs; 422 passed each side), all three byte-identical. The review's 75 and 54 were measured on `fc07bfea`; `main` has gained files since. Gate: the changed modules, their importers, the td21 differential, defect backlog, doc-link and reference-coverage modules, `-n 8`: 3,902 passed; `check_doc_links.py` ok. Sampled broad run (seed 930725, repeated from the first round): 1,834 passed, 103 skipped, 2 failed, both in `tests/test_provider_isolation_environment_cli.py`, the baseline's basetemp-mode case (this round's scratch directory was group-writable); with it at mode 700 the module passes 30 of 30. No provider spend |
| 2026-11-14 | Task 0b, fix round 1 after the independent review (D1 and D5 accept; D2 accept after fixes, blocker B1; D3 accept after fixes, major M1; four minors, all taken). `main` merged as it moved: `644870e7`, `b7e2e2b5`, `4d74364c` and last `524ed71a` (merge `742cc5e3`, the last commit with code); the corpus expectations are regenerated whole from an export of `524ed71a`. **B1:** `typecheck_proofs._reached_unlowerable` counts a list or a `list/map` only outside every `let-proc` form of the subject, the local's call included (typecheck replaces the form by its rewrite, so a list there lowered and the subject built as written); a `cond` counts as on `main`. **M1:** a call already renamed to its specialization is typed again only while a serial map's own loop is typed (`procedure_typecheck.retyping_serial_map` puts the specialization names of the loop's calls in the session state for that typing); a local that captures a generic call's result keeps `main`'s `procedure_call_unknown`, which names the generated procedure for a program the language admits, so it is row let-proc-generic-capture (wanted 6). **m4:** the retry on `KeyError(binder)` is replaced by binding a pure map's binder in the command scope from the start; no digest of a program that builds on `main` moved (220 of them take that path); it also builds a local in such a body that captures the binder, and record row D29 of the bound-value fix (a `bind-proc` in a pure `list/map` body reading the item), removed from `KNOWN` at the merge of `4d74364c` (§7.8's table no longer cites it). **m1:** design §6 corrected (an arm takes its type from the position of the whole form, never from the other arm); the test is `::test_empty_list_in_a_match_arm_is_typed_by_the_workflow_result`. **m2:** `(match (mk (list)) …)` (`list_empty_type_context_required` to builds) and a recursive generic call in a serial map body (`procedure_call_unknown` to `parametric_specialization_cycle`, its code outside a map) are corpus shapes and named in the versioning entry, whose lead names the codes. **m3:** row D26 is match-arm-binder; a record test fails when a table literal repeats an id. New record rows, each read on `524ed71a`: let-proc-generic-capture, let-proc-effect-capture (a local capturing the result of a procedure with an effect and calling one: `crash ValueError closed/build.py:Builder.call`), D20-subject-tag (a subject that is an `if` on a variant test reading the tested field: `crash KeyError wcc/elaborate.py:_infer_expr_type`; the review's `d2b-lp-tag`, built on the first tip, has this cause). Corpus `tests/test_workflow_lisp_staged_authoring_differential.py`: 1,036 programs, among them the review's 233 probe programs (269 less 36 duplicates of the TD1 corpus) with 14 reference spellings, typed-list forms of the D2 shapes and `list/take`, `list/all` and `list/any` over a map's result as a D1 loop condition: 641 build on `main` and keep their digests; of 149 refusals 63 keep their codes, 58 build (48 D3, 10 an empty list as a subject's argument), 6 change to `parametric_specialization_cycle`, 22 to `proc_ref_binding_parameter_unsupported`; of 246 crashes 224 build, 22 keep `KNOWN` keys (one moves between two); all 282 newly built programs give their bound or reference spelling's value and command log on `main`. Conditions over this corpus and TD1's (2,300 programs, 1,614 building on `main`, none moved): D1 up-front binding 339 hits, 220 on programs that build on `main`; D2 through a `cond` 86 (78; `main`'s own test); a list beside a `cond` 17 (17; `main`'s route); a list alone 227 (59, all in definitions never called: 17 uncalled procedures, 42 probes whose uncalled `defun` matches on a list); D3 54 (0); D5 22 (0). Invariants, base `524ed71a`, tip `742cc5e3`, `RUNREF=/tmp/a0b/rr`: `compile.json` `f13ed765…`, `digests.json` `00cc8eb2…`, `runref.json` `60149be5…` (422 passed on each side), byte-identical. No provider spend |
| 2026-11-14 | Task 0b after acceptance (the re-review of `5dccc0f1` accepts all four items; three text items and one merge). `main` `5d3dacb6` (TD6, the captured-role fix) merged as `6a27b389`: the code merged without conflict (`procedure_typecheck.py`, `compiler_session.py`); the record, §7.8's table and the defect plan's ledger kept both sides; `KNOWN` keeps D7 and D7-hoisted of the two branches' removals. `main` then at `ef821464` (the long-horizon seeds: experiments and documents) merged as `6ce3d4dc`; the seed record recomputes unchanged on the tip. The expectations are regenerated whole from an export of `5d3dacb6`: every entry they held is byte-identical, and the captured-role and TD1 differentials pass unchanged (1,918 tests). On `5d3dacb6` let-proc-generic-capture keeps `procedure_call_unknown`. **n1:** a new record row, D20-let-proc-branch (not a widened D20-let-proc-subject, whose body passes the local's call in an `if` argument and fails on a `WccJoin`; this one fails on a `WccIf`): in a subject that lowers typed (a list, a typed list, a map or a `cond`), an `if` whose condition is an `and` or `or` and whose branch is a `let-proc` form, `crash TypeError wcc/elaborate.py:_body_to_prefix_and_value` on the tip, `_infer_expr_type` on `main`, wanted 2 (the `let*`-bound spelling's value on both); §16.3's open list and the roadmap name it. **n2:** the versioning D1 bullet names the calls with the binder as an argument (a `defproc`, a generic procedure, a `defun`, a local), a `bind-proc` over the binder (row D29) or another value, and in an `if` condition a field read after a tag test and a `match` body; the corpus gains the re-review's 65 D1 probes (`d1-call-`, with the map computed before the loop as the bound spelling), 28 of which crash on `main` and build on the tip, each family named. **n3:** the defect plan's Defect Table gives D29 as fixed by Task 0b, row `D29` no longer in `KNOWN`. Corpus, 1,146 programs on `5d3dacb6`: 722 build and keep their digests; of 150 refusals 64 keep their codes, 58 build, 28 change code as before (6 `parametric_specialization_cycle`, 22 `proc_ref_binding_parameter_unsupported`); of 274 crashes 252 build and 22 keep `KNOWN` keys; all 310 newly built programs give their bound or reference spelling's value on `main`. Invariants, base `5d3dacb6`, tip `4a923e1f`, `RUNREF=/tmp/a0b/rr`: `compile.json` `f13ed765…`, `digests.json` `00cc8eb2…`, `runref.json` `60149be5…` (422 passed on each side), byte-identical. No provider spend |
| 2026-11-15 | Owner direction: P1, P2, P3 and P5 at high priority ([roadmap decision 19](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#owner-decisions): "promote those to high priority in the roadmap") | The four tasks had been parked on 2026-11-14 with the rest of the language-lane work. They start on 2026-11-15 in the plan's order, each merging alone, against `main` at `a5f3ab2a` or later: after the one-target cut (stage 4, `ecce34ba`), so every source and test of these tasks is at target 2.40 and P5's wait on stage 4 Task 4a is met. No provider call is made or authorized. **Ruling: the documents task (P6) and the closeout (F) follow P5 at the same priority, though the owner's words name the four code tasks** — a surface on `main` that no specification entry, guide or library reference describes contradicts the repository's rule that behavior conforms to its specifications, and nobody can find `std/ask` without them — if wrong, ten hours the owner did not ask for. **Ruling: no frozen program's digest may move in these tasks** — the four long-horizon seeds and the seed-set programs are frozen or about to be, and a moved digest costs a re-freeze — so each task runs the digest check of the cut's invariant kit (`scripts/invariants/inv.sh`) over them before and after, and a task that moves one stops and reports — if wrong, a task is held back that could have merged. |
| 2026-11-15 | Correction to the row above: the owner's direction covers the whole of what this plan has left | After that row was written the owner made the scope plain: "i meant, promote the the staged-workflow authoring work". P6 and F are therefore promoted by the owner's direction with P1, P2, P3 and P5, and the row's first ruling (that P6 and F follow P5) is no longer a coordinator ruling and carries no cost of its own. Its second ruling (no frozen program's digest may move) stands. |
| 2026-11-18 | Task P1 on `feat/authoring-p1` (first commit `fb49e2f4`; `main` merged as `ce4be416`, `81cc42c5` and last `b62c5d75`, at `main` `6c39802a`, without conflict). A prompt application is a value of type `Prompt[T]`, refused outside `:prompt` with `prompt_value_escape`; `Prompt[T]` is a `defproc` parameter type only; a provider extern used as a value is refused with the same code where the closed build's lowering fails to find it (`wcc/elaborate.py:_infer_expr_type` calls `prompt_values.refuse_provider_value`, which reads the program from a context variable the build sets), at the name as written (its `authored_span` inside an inlined procedure), unless a binder or parameter of the program has the extern's name, which keeps `compiler_defect`; record row D18 is fixed. **Review record:** the earlier rounds' reviews and fix rounds appear only in the commit subjects (`6d07e87c` to `b1f9dcd3`); no verdict of theirs is written here or elsewhere in this plan. The last rework, `9813af6e` (its tests, written first) to `4e9ce801` (refusal at the name lookup instead of a missing key at the build boundary; `defect_location` and the build's `_provider_extern_names` deleted; the binder scan public), had no independent review: it was read on 2026-11-18 by the implementer who finished the branch, not by an independent reviewer, and found no fault that needs a change (`binder_names` walks dataclasses, tuples and lists, not mappings, so a name declared only as a mapping key would be missed and the refusal given where `compiler_defect` was meant; no such binder was found). **Fix:** the tip `4e9ce801` failed its own `::test_the_binder_scan_holds_each_kind_of_binder[a let-proc local]`: typecheck rewrites a `let-proc` local into a generated procedure, whose metadata holds the name as `authored_local_name`, which the scan did not read; `47555819` adds it to `_BINDER_FIELDS` (seen failing before, passing after). **Verification** on `b62c5d75`, `PYTHONPATH` the worktree: `--collect-only` of the three edited test modules 317 tests; `tests/test_workflow_lisp_prompt_values.py` 107 passed; the narrow set (prompt values, prompt identity runtime, the three prompt calculus modules, compiler session state, defect backlog, staged authoring and the staged-authoring, d22, let-proc capture and td21 differentials), `-n 8`, 5,767 passed; `scripts/invariants/inv.sh` on `main` `6c39802a` and the tip byte-identical: `compile.json` `7ffbb1ca689b7e2889182f0d2ca6e659f86780fe3a269bde2ba6e112d678c3e0` (662 files, 80 build, 59 of them name a provider; the long-horizon seeds among them), `digests.json` `5d5c3c897d025ca7b1ae70b2541be832931e2d4a7bbec64abb03f1e5be73ce8c` (55 rows, 9 built); sampled broad run `-n 8 --sample 10` (seed 893528) 2,386 passed, 104 skipped, 0 failed. **Not verified:** the whole suite (the coordinator runs it before the merge); the run-reference digests (`RUNREF` not run); the plan's reviewer item on `typecheck_proofs.py:_kept_match_subject` and on a prompt value in a phased call and in `request-input` (not re-read here). No provider spend |
| 2026-11-29 | Independent review of P1 on `main` `d81f36da`, and its closeout. **Verdict:** P1 sound as a base for P2 after fixes. **Found:** (1) a defect not caused by P1 and not in the backlog: `(match (request-input (approve :number n) :returns Approval) …)` is a `compiler_defect` (`CanonicalNameError` in `closed/names.py:canonical_type_descriptor`), while the same request bound by `let*`, or with a literal question, builds; the keep list of `typecheck_proofs._kept_match_subject` names a provider call with a prompt application but not a `request-input` with one; (2) no test pinned what P2 must not change: a `Prompt[T]` parameter in a phased call or as a `request-input` question; (3) P2's file list lacked `typecheck_proofs.py`, which the prototype edits; the P1 row's rework range left out its tests-first commit `9813af6e`; the versioning entry said a `:prompt` naming a prompt parameter stays `frontend_parse_error`, which holds for a composed call only; (4) to ride with P2: `refuse_provider_value`'s whole-program binder scan gives `compiler_defect` for `(let* ((p providers.a)) n)` beside an unreached `(defproc z ((providers.a Int)) -> Int 1)`, and the refusal message reads oddly for a name in a question position. **Done (Part A):** reproduced (1) and entered it as record row request-input-subject (its signature read before the fix; the defect plan's ledger row of this date), fixed by one entry in the keep list; (2) as pins in `tests/test_workflow_lisp_prompt_values.py`: a phased call with a prompt parameter, unreached and passed a value, `provider_phased_delivery_policy_invalid`; a question, unreached and passed a value, `prompt_value_escape` at the name; a prompt value passed into a `match` subject, `prompt_value_escape`, a test P2 changes on purpose; (3) corrected here and in `specs/versioning.md`. Invariants (`scripts/invariants/inv.sh`) on `d81f36da` and on the fix `f90b45ab`, byte-identical: `compile.json` `40e40621e02fbb416eca0c0783be3f43d771f15c5488818907fec1ff671aacd9` (662 files, 80 build, 59 of them name a provider), `digests.json` `5d5c3c897d025ca7b1ae70b2541be832931e2d4a7bbec64abb03f1e5be73ce8c` (55 rows, 9 built). The review's modules (prompt values, compiler session state, defect backlog, prompt identity runtime, the three prompt calculus modules), `-n 8`: 456 passed (448 on `d81f36da` and the 8 new tests). No provider spend |
| 2026-11-29 | Task P2 on the branch of the P1 closeout (base `main` `d81f36da`; closeout `f90b45ab`, `3ea3c85e`; P2 tests `0b447c92`, failing first with `frontend_parse_error` for the wrapper; code `46ebee78`). **Built:** a call of a `defproc` with a `Prompt[T]` or built-in `Provider` parameter, generic or not, goes through the generic call path and requests one specialization per procedure, type arguments, prompt declaration (with its fill types) and provider extern, in the procedure's module; its parameters are the value parameters and then one per fill (`%prompt__<param>__<slot>`), its checked key's declared name is `wrap<m::ask@providers.a>` (qualified prompt names and extern names in parameter order, design §4.2). While a definition is typed, `TypecheckSessionState.compile_time_arguments` binds each such parameter to its argument (a specialization) or to nothing (the definition itself, typed provisionally: a provider call over an unbound parameter has the prompt's result type and its policy operands' effects, and a call that passes an unbound parameter on is typed as a non-concrete generic call); `typecheck_provider_result_expr` replaces a bound `:prompt` or provider by its argument and types the call as written in place. The elaborator admits `:prompt <bound name>` without `:inputs`/`:returns`; a name that is not a `Prompt[T]` parameter is `provider_result_prompt_invalid` (was `frontend_parse_error`). A `match` subject that calls such a procedure keeps its typed form. **Rode with it (the review's items):** a provider used as a value is refused by a mark typecheck sets on a root-bound name of type `Provider` (`NameExpr.denotes_provider`, omitted from every identity), so the whole-program binder scan, its context variable and its 22 tests are deleted and `(let* ((p providers.a)) n)` beside an unreached `(defproc z ((providers.a Int)) -> Int 1)` is `prompt_value_escape` (was `compiler_defect`); a `Provider` parameter used as a value in a called procedure is `prompt_value_escape` at typecheck; a prompt parameter as a `request-input` question has its own message. **Flipped on purpose:** P1's "a procedure argument" cases of `::test_prompt_value_positions_refuse` and `::test_provider_used_as_a_value_refuses_with_one_diagnostic` (now legal, removed) and Part A's match-subject pin, now `::test_prompt_value_passed_in_a_match_subject_builds`; `test_workflow_lisp_compiler_session_state.py` lists the new session field; the `SimpleNamespace` context of one `test_workflow_lisp_provider_call_policy.py` unit test gains `session_state`. **Deviation:** only the first three tests were written before the code; the other P2 tests (the five further compile tests, two added for the reviewer's items, the four runtime tests) were written after it and seen failing on an export of `3ea3c85e`. **Size:** `orchestrator/` +319 −104 lines over 13 files (P2's own part about 290 of the additions with docstrings; the binder scan's replacement adds about 25 and deletes about 95), against about 134 lines of the prototype `bf4fed6b` for the same behaviour (the prototype's 270 include P1 and P3): about 2.2 times, under the stop rule's 3 times, measured after the first three tests passed. **Invariants** (`scripts/invariants/inv.sh`) on `d81f36da`, `f90b45ab` and `46ebee78`, byte-identical: `compile.json` `40e40621e02fbb416eca0c0783be3f43d771f15c5488818907fec1ff671aacd9` (662 files, 80 build, 59 of them name a provider), `digests.json` `5d5c3c897d025ca7b1ae70b2541be832931e2d4a7bbec64abb03f1e5be73ce8c` (55 rows, 9 built); run-reference digests not run. **Tests:** the review's modules 445 passed (456 after Part A, less the 22 deleted scan tests and the two removed positions, plus 13 new); with the four runtime tests and the evaluated spend-cap, usage, `let-proc`, procedures and provider-policy modules 763 passed; the narrow set of 24 modules (staged authoring and its differential, d22, `let-proc` capture and td21 differentials, generic unions, host input, phased among them) 6,347 passed before the last refactor; `--collect-only` of the seven edited modules 422; sampled broad run (`-n 16 --sample 10`, seed 569406) 2,527 passed, 104 skipped, 0 failed. The runtime tests are the end-to-end check: `orchestrator run` with the stand-in CLIs, nine wrapper calls (three in sequence, two map items, four in two loop rounds) with nine identities, each the in-place identity followed by `=procedure:lib::wrap<main::work@providers.review>[…] / #1`, equal `policy` parts and prompt texts; a kill inside a wrapper call resumes with one dispatch; the cap refuses an unpriced model through a wrapper before launch; usage files and `report` usage equal. **Left for P3 and the reviewer:** a reference bound over a generic wrapper (the role idiom) is P3; the generic definition is typed provisionally and its effect summary names no provider (corrected after the review of 2026-11-29: this does not weaken an `:effects` ceiling, since every specialization of a called wrapper is checked against it: `:effects ()` and `(uses-provider providers.b)` refuse a call with `providers.a`, `(uses-provider providers.a)` builds); a prompt declared in a third module not probed; the `prompt` input part of a wrapper call differs from the call written in place (its fills read the fill parameters), as `declaration` does. No provider spend |
| 2026-11-29 | Task P2, independent review of `46ebee78` (ready after fixes) and its revision (`main` `8ec9b62d` merged by the coordinator as `5cce2095`; pins `46dfbc28`, failing first; fix `6faa0f48`). **1 (major):** fill parameters were named after the authored parameter and slot, so `p__x` with slot `q` and `p` with slot `x__q` shared one and the first prompt was sent the second's fill; they are named by position (`%prompt__<parameter index>__<slot index>`). Pin `test_workflow_evaluated_prompt_values.py::test_each_prompt_argument_reads_its_own_fills_whatever_the_parameter_and_slot_names` (the prompt texts of the wrapper's two calls equal those written in place; on `46dfbc28` the first call was sent the second fill). **2 (major):** a wrapper whose `match` subject is its own provider call over a `Prompt[T]` or `Provider` parameter kept the authored subject (`type_unknown` on an internal type); the typed subject is kept (`prompt_values.lowers_only_typed`); pin `::test_wrapper_that_matches_on_its_own_provider_call_builds` (two shapes). **3 (ruling of the coordinator):** P2 refused at typecheck what `d81f36da` builds in unreached code; a `Provider` parameter used as a value in a specialization is now replaced by its extern, marked, at the name's place, and a provider value as a `Provider` argument is typed as a value (the call is not specialized for that parameter; a non-generic call with no compile-time argument is typed as on the base), so the lowering refuses them in reached code. Pins `::test_provider_value_through_a_call_builds_where_unreached` (the digest of the program without them, which `d81f36da` gives) and `::test_provider_value_through_a_call_refuses_where_reached` (`prompt_value_escape`), each over a `Provider` parameter used as a value, an `if` argument and a `let*` alias. **4 (minor):** the provider mark was lost on an authored `match` subject (`compiler_defect`); `prompt_values.carry_provider_marks` copies typecheck's marks onto it; pin `::test_provider_bound_in_a_match_subject_refuses` (a `let*`, the same under an `if`; `prompt_value_escape` on `d81f36da`). **5 (minor):** the effect-ceiling message names the specialization as declared, `m::wrap<m::ask@providers.a>` (`::test_effect_ceiling_refusal_through_a_wrapper_names_the_specialization_as_declared`). **6:** the ledger row above corrected on ceilings; design §4.2 gains the `prompt` row; the P1 and P2 boxes ticked. **For P3:** `procedure_typecheck._typecheck_parametric_procedure_call` is at complexity 28 (24 before P2) and `procedure_specialization.specialize_typed_procedure` at 26 (24 before), by the reviewer's count; P3 must not grow them and should take out what it touches. Invariants on `6faa0f48` byte-identical to `d81f36da`: `compile.json` `40e40621…acd9`, `digests.json` `5d5c3c89…ce8c`. Tests at 8 workers: the reviewer's first set 653 passed (641 and the 12 pins); generic, procedure, effect-ceiling, host-input and phased modules with staged authoring, callables coherence and the staged-authoring and td21 differentials 3,319 passed. No provider spend |
| 2026-11-29 | P1 closeout and Task P2: re-check, whole suite and merge (review_code re-check by the reviewer of P1 and P2, who wrote none of it; merge by the coordinator). **Re-check of `6daedd9f`:** ready to merge; the six findings settled by the reviewer's own probes (three distinct fill references under every name pair tried; the wrapper matching on its own call builds; the three unreached probes build with the digest they have on `d81f36da` and refuse when reached; no path found by which a provider value runs); `inv.sh` on `6daedd9f` equals the `d81f36da` pair. **Whole suite** on `6daedd9f` (16 workers): 25,453 passed, 6 failed, 1,021 skipped, 2 expected failures, in 774 s. Four failures are the two nanoBragg reference-harness modules, which fail on `main` without this work. Two were this work's: `tests/test_workflow_lisp_provider_prompt_dependencies.py` builds its typecheck context by hand, and the context now carries the session's compile-time arguments; both pass on `8ec9b62d` and failed on `6daedd9f` (`AttributeError … session_state`, `prompt_values._parameter_argument`). The coordinator added the field to the two stubs (`051c034d`, a test-only change, the same as the author's for `test_workflow_lisp_provider_call_policy.py`); that module and the policy module then pass (92). The whole suite was not run again after it. An earlier whole-suite run (278 failures in ten evaluated-run modules) is void: the author was editing the tree under it and another session's test runs held the machine at a load above 40; the ten modules pass on the committed tree (1,020). The run-reference digests were not run: the reviewer found no way for P2 to move them. **Merged** to `main` by fast-forward at `051c034d`. **For P3:** two diagnostics still show an internal name (`proc_lowering_cycle` for a recursive wrapper; `procedure_return_type_invalid` when an authored parameter is spelled like a fill parameter): use `shown_name`; names that start with `%` can be authored and can collide with the compiler's own, a hazard older than P2 that needs a ruling (refuse authored `%` names) before it is closed; the stale spelling `%prompt__<param>__<slot>` in the row of P2 is corrected by the row after it. No provider spend |
| 2026-11-29 | Task P3 (base `main` `b6f5ca70`; code `cb2a3751`, follow-up `c6e35e1a`). **Built:** in a `let*`, `(name (bind-proc (proc-ref g) :x operand …))` with `g` generic, called by name in the `let*`'s scope (decided by the scoped traversal `expression_traversal.map_expr`, so an inner binder of the same name shadows it): the `let*` first binds each operand that is not a literal, a provider extern's name or a compile-time parameter under `%bound__<name>__<operand>` just before the reference (`prompt_values.prebind_called_references`, idempotent for a serial map's second typing), and a call through the reference is the direct call of `g` (`prompt_values.generic_reference_call`, typed by `_typecheck_parametric_procedure_call` unchanged); a reference never called is left as written. Carried items: **a** `proc_lowering_cycle` (`compiler.py`) and `procedure_return_type_invalid` (`procedure_typecheck.py`) name a specialization by `shown_name` (`m::rw<m::ask@providers.a>`), pinned by `test_workflow_lisp_prompt_values.py::test_diagnostic_names_a_specialization_as_declared`; **b** `_typecheck_parametric_procedure_call` and `specialize_typed_procedure` untouched; the call path's bound-reference block moved to `_typecheck_bound_reference_call` (4), so `typecheck_procedure_call_expr` went from 24 to 22 (an `ast` count of radon's rules; it gives those two 29 each where the reviewer counted 28 and 26); every new function at most 12; **c** a `match` subject that calls through a generic reference, or binds and calls one, keeps its typed form (`lowers_only_typed`), pinned by `test_workflow_lisp_generic_references.py::test_role_call_as_a_match_subject_builds` (bound outside and inside the subject). **Tests**, written first, in the plan's order: `tests/test_workflow_lisp_generic_references.py` (16) and the two (a) pins; on the base 11 of these 18 failed for their stated reasons (`type_mismatch`, `prompt_value_escape`, the internal name) and 7 were pins already true (the three uncalled digests recorded on `b6f5ca70`, the `ProcRef` refusal and the type-parameter binding refusal, a prompt as a type argument); `tests/test_workflow_evaluated_prompt_values.py::test_edited_role_literal_plans_a_cut_at_that_roles_first_step` was written after the code and fails on an export of `b6f5ca70` (the program does not compile): plain `resume` exits 2, keeps the first role's step, cuts at the edited role's first step "(parts: policy, values; files: none)" and names the same identities. **Size:** `orchestrator/` +206 −45 over 4 files, of which about 40 lines are the moved block; about 98 lines of code without docstrings and comments, about 165 with them, against about 58 of the prototype's part (`6aacb190` call shortcut, `53ac62fa` and `31d121bb` pre-binding): 1.7 and 2.8 times. **Found** (reviewer items probed): calls in a nested `let*`, a loop body, a serial map body (roles bound outside or inside it, two roles), a macro that binds a role or wraps its call, two roles sharing an operand name: build. A role called inside a `let-proc` local with a provider extern bound is `compiler_defect` (`ValueError closed/build.py:Builder._bound_name_capture`; refused with `prompt_value_escape` on the base); a plain reference with an extern bound in a local is already `compiler_defect` on the base (`KeyError compiler.py:_compile_stage3_graph`); both entered as record rows let-proc-role-capture and let-proc-provider-capture (the defect plan's ledger row of this date), not fixed: the fix belongs to the closed build's reference captures. A role in a local with only a literal or a name bound builds. A parallel map needs its `:workspace` (not probed further). `specs/versioning.md` gains the P3 entry. **Invariants** (`scripts/invariants/inv.sh`) on `b6f5ca70` and `cb2a3751` byte-identical: `compile.json` `40e40621…acd9` (662 files, 80 build, 59 of them name a provider), `digests.json` `5d5c3c89…ce8c` (55 rows, 9 built). No provider spend |
| 2026-11-29 | Task P5 (`03630ab6`, on P3). **Built:** `orchestrator/workflow_lisp/stdlib_modules/std/ask.orc`, `ask` with the signature of design §4.4 (14 lines; the prototype's seed module 5); `workflows/examples/ask_roles.orc` (a planner, a coder in a map over `(list/take plan.steps 4)`, a reviewer, each bound once with `std/ask`, the timeout an input) with `workflows/examples/inputs/ask_roles/providers.json`, its entry in `docs/workflow_lisp_route_readiness_registry.json`, one row of the catalog in `workflows/README.md`, and its corpus expectation (`tests/test_workflow_lisp_closed_program_corpus.py`: `Built(3)`, 56 workflows, 10 built); `specs/versioning.md` gains the P5 entry. **Tests:** `tests/test_workflow_lisp_std_ask.py` (2; on the base `module_not_found`): the specializations of `ask` are `std/ask`'s, `ask<m::pick@providers.a>` and `ask<lib::tally@providers.b>` for a role bound in the entry and one bound in another module from a `Provider` parameter; a macro over a role call builds and a template that writes the call is `macro_hidden_effect`. `tests/test_workflow_lisp_ask_roles_example.py` (3), the end-to-end check through `python -m orchestrator run` with the scripted `claude` of `tests/agent_session_shims.py` on a closed `PATH`: the documented compile command builds (3 sites); a run ends with the reviewer's verdict, each role launching its model; a run killed inside the second coder call resumes with one more dispatch of that call and none of a committed step. **Invariants** on `03630ab6` and `c6e35e1a`: `compile.json` `237b17e3…a378` (664 files, 81 build, 60 of them name a provider), every row of the base equal (the base's rows of the tip, written as `compile_all.py` writes them, hash to `40e40621…`), two rows added: `std/ask.orc` (exit 2, no entry workflow) and `workflows/examples/ask_roles.orc` (exit 0); `digests.json` `42520ef8…8df4` (56 rows, 10 built), every row of the base equal, one row added, `workflows/examples/ask_roles.orc::run` `sha256:f7258181…adbca`. **Checks on the committed tree `6eb2d661`:** the narrow set (these tasks' modules with prompt values, evaluated prompt values, provider prompt dependencies, provider call policy, callables coherence, compiler session state, defect backlog, the generic, procedure, effect-ceiling, host-input, phased, staged-authoring, `let-proc`, spend-cap, provider-usage, route-readiness and corpus modules), `-n 8`: 3,435 passed; `--collect-only` of the seven added or edited modules 445; no typecheck-context field added, so no `SimpleNamespace` stub changed; whole suite (`-n 16`, 843 s): 25,483 passed, 4 failed, 1,022 skipped, 2 expected failures; the four are the two nanoBragg reference-harness modules, which fail on `main` without this work. **Left for P6:** the specification entries for a called generic reference and `std/ask`, the guide's "Roles" recipe, the library reference row, the capability matrix; for F: the exit test and the seeds with `std/ask`. **Needs a ruling (not P3's):** names that start with `%` can be authored and can collide with the compiler's own (an authored parameter `%prompt__1__0` builds beside a fill parameter of that name; P3's `%bound__…` names share the hazard). No provider spend |
| 2026-11-29 | Tasks P3 and P5, independent review of `41a6db72` (ready after fixes; P5 sound) and its revision (`974fdf79` P3, `774ddcf0` P5), with the coordinator's rulings. Each fix's tests were written first and seen failing on `41a6db72`. **1 (major):** a call through an alias of a role read the hidden operand where it was made, so an inner `let*` that rebound the role's name made it read the other role's (102020 for 101020; through a loop body 2020 for 1020). A call is now rewritten only when every pre-bound operand is named after the callee (`prompt_values._called_by_its_name`); an alias keeps the base's `type_mismatch` (`test_workflow_lisp_generic_references.py::test_call_through_an_alias_of_a_pre_bound_reference_stays_refused`, a `let*` and a loop body; both built with the wrong value before the fix). **2 (major, ruling):** inside a `let-proc` local, a call through a reference of the scope the local is written in, with a provider bound (`BoundProcArg.type_ref` is `Provider`), takes the base's path (`_captured_with_a_provider`; the scope's references are put in a new session field, `TypecheckSessionState.captured_references`, by `_typecheck_let_proc_expr_impl` and `_prepare_local_hook_call`, and compared by value, since `_bind_captured_references` copies a captured reference into the local's body). `::test_role_with_a_provider_bound_called_in_a_local_keeps_the_base_refusal`: the record row's shape, inside a procedure, a `Provider` parameter bound, the local called in a map body (`prompt_value_escape`) and a generic procedure without a prompt (`type_mismatch`), each `compiler_defect` before (three `_bound_name_capture`, one `_compile_stage3_graph`, one `Context.bind`); `::test_role_calls_outside_the_guard_build` (9, built before and after): a local with a literal or a name bound, a role bound inside the local, serial and parallel map bodies and loop bodies with an extern bound or not. Record row let-proc-role-capture now `refused prompt_value_escape` in `KNOWN` and `KNOWN_AT_T0` (the row is not yet on `main`), wanted unchanged (`ran 0 1 0`); let-proc-provider-capture unchanged. **3:** the reader ends a token at `;` (whitespace, `(`, `)`, `[`, `]` and `;` end a token; `;` is never inside a name), so both hidden-name families now hold it: `%bound;<role>;<operand>` and `%prompt;<i>;<j>` (`prompt_values.HIDDEN_SEPARATOR`; the two name builders and the prefix test only). Pins: `::test_an_authored_name_spelled_like_a_pre_bound_operand_does_not_shadow_it` (an authored `%bound__f__x` gave 99, now 7) and `test_workflow_evaluated_prompt_values.py::test_an_authored_parameter_spelled_like_a_fill_parameter_keeps_its_own_value` (an authored `%prompt__0__0` was launched with the fill `hi` as its model, now the call written in place's). The earlier pin of `procedure_return_type_invalid` was this collision; that program now builds (`test_an_authored_parameter_spelled_like_a_fill_parameter_is_its_own`); the message keeps `shown_name`. **4:** `workflows/examples/ask_roles.orc` takes `plan_model` and `code_model` as inputs with `:default` (`::test_roles_take_their_models_from_the_inputs`, failing first with an input binding error); registry entry, catalog row text and evidence updated. **5:** P6 and F lines added above. `specs/versioning.md`'s P3 entry states the by-name rule, the refusal in a local and the separator. **Invariants** on `774ddcf0`: `compile.json` `ba788198…958c` (664 files, 81 build, 60 of them name a provider), `digests.json` `b380e3e1…5095` (56 rows, 10 built); against the base `b6f5ca70` no row moved, the same two `compile.json` rows and one `digests.json` row added; against the last report (`03630ab6`) one row each moved, both `workflows/examples/ask_roles.orc` (its digest now `sha256:b06a06f5…429d`). **Tests:** the reviewer's set 609 passed (590 and the new pins); the rest of the narrow set 2,845 passed; `--collect-only` of the six changed modules 371; doc links ok; whole suite (`-n 16`, 1,565 s, load above 50): 25,500 passed, 6 failed, 1,022 skipped, 2 expected failures. Four are the nanoBragg reference-harness modules; `test_provider_observation_execution.py::test_observed_nonstream_timeout_is_not_blocked_by_unread_large_stdin[False]` and `test_provider_materialization_protocol.py::test_request_worker_start_failure_closes_connection_and_cleans_sets` pass alone at 4 workers on the tip and on an export of `b6f5ca70` (109 each): load. No provider spend |
| 2026-11-29 | Tasks P3 and P5: re-check and merge (review_code re-check by the reviewer of P1 to P5, who wrote none of it; merge by the coordinator). **Re-check of `b1d998f1`:** ready to merge; the six items settled by the reviewer's own probes: an alias call is refused as on the base (`type_mismatch`), also for an alias of an alias and an alias captured by a local; the five `let-proc` shapes with a provider bound refuse with the base's codes and the shapes that must build keep their digests; no name read from source can contain `;` (the reader's three token loops end a token there), and both collision probes are closed; the example's models are inputs with defaults; the defect row is within the record's rules. `inv.sh` on `b1d998f1`: `compile.json` `ba788198…958c`, `digests.json` `b380e3e1…5095`; no row of the base `b6f5ca70` moved. **Whole suite** (the author's run on `774ddcf0`, 16 workers, machine load above 50, 1,565 s): 25,500 passed, 6 failed, 1,022 skipped, 2 expected failures; four failures are the two nanoBragg reference-harness modules; `test_provider_observation_execution.py` (one case) and `test_provider_materialization_protocol.py` (one case) pass alone at 4 workers on the tip and on an export of the base, and are put down to load; the suite was not run again on a quiet machine. Not checked by anyone: a stand-in run of a role in a parallel map (compile only); the run-reference digests. **Merged** to `main` by fast-forward at `b1d998f1`. **Left:** P6 (documents) and F (closeout). No provider spend |
| 2026-11-29 | Task P6 (documents; base `main` `837bb7fc`). **Coordinator's ruling (2026-11-29):** the plan's precondition "blocked files clean" is not met (another session holds uncommitted edits in the drafting guide, `docs/index.md`, `specs/providers.md`, `workflows/README.md`, `README.md`, the other `docs/design/workflow_lisp_*.md`, `specs/cli.md` and the design lessons); P6 proceeds on the clean files and on the parts of those files at least 15 lines (the index: 10) from the other session's hunks, and reports what it had to leave out. Nothing was left out: every item fell outside those regions, and no P6 item needed `specs/cli.md`, `workflows/README.md`, `README.md` or a design other than this plan's design and surface coherence. **Written:** the frontend specification's §8.7.1 (a fully applied prompt is a `Prompt[T]` value, its two positions and `prompt_value_escape` elsewhere, the head rule, where `Prompt[T]` may be written, `Prompt[T]` and `Provider` parameters and the specialization's name as identity; the text "A prompt is not a value … an application anywhere else is an unknown call" removed), §7.8 (a reference over a generic procedure called where it is bound, its limits: the alias rule, a reference over a procedure that is not generic, the `let-proc` limit, the compiler names with `;`; defect rows `let-proc-provider-capture` and `let-proc-role-capture` in its table), §22.6 (`:prompt` and the provider through parameters); the library reference's "Roles with `std/ask`" and its row in "Choose by task"; the guide's "Roles: bind a provider once" recipe, the prompt-value paragraph of "Authoring Prompt Fragments", the standing guidance of design §8.1 on living documents beside the slot-kind table, §17's binder form with `(list :of T)`, §17.2's operators and "Meeting a map's cap"; `specs/dsl.md` one entry (L, O, P1 to P5), `specs/providers.md` the timeout operand, `specs/versioning.md`'s P3 entry corrected (below); surface coherence rule 3 amended as design §10 says; the capability matrix rows "Prompt values and roles" (the `let-proc` caveat with both record rows) and "Prompt values in the language server, the REPL and source-site inspection" (Future: not updated); `docs/index.md` a triage row, the editor-tooling row and the design's row; the design's status and its `docs/design/README.md` row. **Found by probe and stated as found** (compiles of small programs on `837bb7fc`, scratch directory): a call through an alias of a role whose operands are all literals or extern names builds, with the digest of the direct call; only a reference that pre-binds an operand refuses an alias call, with `prompt_value_escape` when the call passes a prompt (`type_mismatch` without one, the test's shape); the versioning P3 entry said every alias keeps `type_mismatch`. A reference over a wrapper that is not generic cannot be called with a prompt (`prompt_value_escape`, inside or outside a local): a role's wrapper must be generic. A `Provider` parameter bound by `let*` and used as the provider is `provider_result_provider_invalid`, not `prompt_value_escape`. The guide's role snippet and loop example compiled. **Checks:** `check_doc_links.py` on each changed `.md` file: ok; `tests/test_workflow_lisp_reference_coverage.py` and `tests/test_authoring_check_kit.py`: 35 passed (the three new codes are named in the reference and are string literals of the code). No code or test changed. No provider spend |
