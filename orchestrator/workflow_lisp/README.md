# Workflow Lisp Code Map

This package implements the current Workflow Lisp frontend. It is not a
separate runtime. It parses `.orc` source, typechecks it, elaborates supported
forms through the WCC middle-end (elaboration, ANF normalization), builds a
checked closed program (`closed/`, checked by
`orchestrator/contracts/closed_program/`), and the evaluated runtime
(`orchestrator/workflow/evaluated/`) executes that program. The flat route
(defunctionalization into flat steps and the step runtime that executed them;
targets through 2.34) was retired on 2026-10-13 and executable entries
through 2.34 are refused. `LoweringRoute` (`wcc/route.py`) still records the
legacy schema-1 and WCC schema-2 compile routes for typed analysis and
persisted-run metadata. Source compilation, imports and editor analysis
use only target 2.40. See [versions and compatibility](../../README.md#versions-and-compatibility)
for inspecting and continuing earlier runs.

The former broad project/design reading list is historical routing context; use the current owners below. See the [preserved record](../../docs/reports/documentation-history/orchestrator-workflow_lisp-README-history.md#historical-operational-record-3).

Start with the [frontend baseline](../../docs/design/workflow_lisp_frontend_specification.md),
[evaluated contract](../../docs/design/workflow_lisp_evaluated_execution.md) and
[retained middle-end](../../docs/design/workflow_lisp_core_calculus_middle_end.md).
The [capability matrix](../../docs/capability_status_matrix.md) distinguishes
implementation from qualification for parallel mapping, agent sessions,
phased delivery and command-only confined run references. The
[design index](../../docs/design/README.md) distinguishes current designs
from proposals and historical records. The
[Phase 4c plan](../../docs/plans/2026-10-07-evaluated-execution-phase-4c-w3-plan.md)
records qualification of the W3 `std/improve` workflow.

The [typed Python source generator](../py/) emits ordinary `.orc` at the
same target and uses the same compiler and runtime. See the
[Python guide](../../docs/python_workflow_drafting_guide.md)
and [generation contract](../../docs/design/python_workflow_frontend.md) for its
supported forms and trusted import and tracing boundary.

## Pipeline

The compile and execution path is:

```text
reader.py
  -> syntax.py
  -> macros.py
  -> modules.py
  -> definitions.py
  -> type_env.py
  -> expressions.py
  -> functions.py
  -> typecheck.py
  -> typecheck_context.py / typecheck_dispatch.py
  -> typecheck_proofs.py / typecheck_effects.py / typecheck_calls.py /
     typecheck_pure_ops.py
  -> procedure_typecheck.py
  -> workflows.py / procedures.py
  -> procedure_specialization.py
  -> compiler.py
  -> closed/frontend.py (typed program)
  -> wcc/elaborate.py (scope hygiene: wcc/hygiene.py)
  -> wcc/anf.py
  -> closed/build.py (checked closed-program tree; closed/values.py,
     closed/effects.py, closed/agent_effects.py, closed/command_templates.py,
     closed/command_interfaces.py)
  -> orchestrator/contracts/closed_program/ (sites.py, check.py, program.py)
  -> closed/artifact.py (content-addressed build)
  -> orchestrator/workflow/evaluated/ (runtime.py, machine.py)
```

`compiler.py` is the compile coordinator facade. The `wcc/` package owns the
retained middle-end: the calculus model, elaboration, scope hygiene, ANF
normalization, and scope analysis. The `closed/` package turns the typed
program into the checked closed program; `orchestrator/contracts/closed_program/`
assigns effect sites and validates the program without source access; and
`orchestrator/workflow/evaluated/` executes it. The
[executor-retirement closeout](../../docs/reports/2026-10-13-best-of-n-and-executor-retirement-closeout.md)
records accepted deletion and retained shared services.

Two rules hold across the package:

- Mutable compile state lives in the `CompilerSession` each compile creates (`compiler_session.py`), never at module level, because the REPL and the language server compile repeatedly in one process; the one module-level cache, `normalized_type_descriptor._cached_module_export_info`, is keyed by a source file's digest and holds immutable results.
- Generic traversal of authored expressions is `expression_traversal.iter_child_exprs` (with `walk_expr` and `map_expr` built on it), which raises `TypeError` on a node type it does not list, so a new `ExprNode` variant is added there before any pass uses it.

Use [../../docs/workflow_lisp_route_readiness_registry.json](../../docs/workflow_lisp_route_readiness_registry.json)
and `route_readiness.py` when deciding whether an example, fixture, or
migration target is `evaluated_execution` closed-program evidence or
`historical_negative` retained source/type history; the registry carries no
`wcc_default` flat rows. Evaluated rows omit flat
lowering route/schema fields and use public CLI evidence; the registry does
not select compiler/runtime behavior or certify evaluated LSP support.

## Runtime Boundary

The compiler and runtime meet at the checked closed program. Loading,
checking and executing that artifact, reading its recorded view and
settling or reconciling a run-reference child work without importing the
frontend. The [isolation tests](../../tests/test_workflow_closed_program_isolation.py)
block the import while exercising those paths. The CLI prepares source
for `compile`, `run` and `resume`. A run-reference child compiles at its own
process boundary.

[Editing a running program](../../docs/design/live_workflow_editing.md)
adds a compiler entry point. The reader supplies original byte ranges.
[`source_sites.py`](source_sites.py) maps an authored expression to its
checked uses across expanded forms and procedure specializations.
Selection can use the saved index. Confirmation rebuilds the pinned
source graph and checks the executed prefix before the writer can
change the program. The evaluator re-enters at the root and reuses
verified commits.

| Responsibility | Owner |
| --- | --- |
| Loading, canonical serialization and semantic digest of the artifact | `orchestrator/contracts/closed_program/program.py` |
| Source-free checker and its wire helpers | `orchestrator/contracts/closed_program/` (`check.py`, `command_check.py`, `names.py`, `sites.py`) |
| Target admission facts, shared with `syntax.py` | `orchestrator/contracts/closed_program/targets.py` |
| Normalized program identity | `orchestrator/contracts/program_identity.py`; package hashing and `compute_compiler_runtime_identity` stay in `orchestrator/workflow/run_ref/contracts.py` |
| Provider IO carriers and checked binding | `orchestrator/workflow/evaluated/provider_io.py`; the compiler selects the IO (`closed/frontend.py`) and builds the carriers before the boundary |
| Typed prompt rendering | `orchestrator/workflow/typed_prompt_inputs.py` |
| Run-reference wire and path checks | `orchestrator/workflow/run_ref/wire.py`, `path_contracts.py`; `step_config.py` holds `RunRefStepConfig` and `StepCommonConfig` |
| Reading source, typing, specialization, WCC, artifact construction | this package |

## Main Data Shapes

- `sexpr.py`: raw source parse nodes.
- `syntax.py`: source-mapped syntax nodes used by macros and diagnostics.
- `definitions.py`: type-definition records for enums, paths, records, and
  tagged unions.
- `type_env.py`: resolved type references used by expression typechecking.
- `expressions.py`: supported `.orc` expression forms.
- `typecheck_pure_ops.py`: pure-expression operator typing, including
  equality, comparison, boolean, arithmetic, string, option, and record-update
  checks over the closed implemented operator set.
- `workflows.py`: `defworkflow` definitions, call signatures, extern bindings,
  and command-boundary bindings.
- `procedures.py`: `defproc` definitions and lowering policy.
- `functions.py`: pure `defun` surface and helper typing.
- `stdlib_modules/std/phase.orc`: imported phase stdlib module that owns the
  public `review-revise-loop` protocol and body, including typed review
  decisions, typed loop results, and the explicit
  `validate_review_findings_v1` command boundary.
- `procedure_typecheck.py`: procedure-call typing, generated helper procedure
  typing, and procedure-definition typing ownership behind the `typecheck.py`
  and `compiler.py` compatibility facades.
- `procedure_specialization.py`: compile-time ProcRef / WorkflowRef
  specialization discovery, request materialization, deterministic naming,
  private-workflow eligibility for specialized procedures, and
  specialization-aware procedure catalog augmentation.
- `procedure_refs.py`: compile-time `ProcRef[...]` resolution, `bind-proc`
  partial application, specialization naming, and residual-signature
  validation. ProcRef remains compile-time-only; runtime ProcRef transport and
  dynamic dispatch are still unsupported.
- `contracts.py`: conversion from frontend record/union types to runtime
  `output_bundle`, `variant_output`, input, and output contracts.
- `stdlib_contracts.py`: certified command adapter bindings retained for
  stdlib forms, such as `validate_review_findings_v1` for `review-revise-loop`.
- `route_readiness.py`: validation and lookup for
  `docs/workflow_lisp_route_readiness_registry.json`, including route labels,
  schema identity, and target/example readiness checks.
- `compiler.py`: compile-stage coordinator facade and compatibility surface for
  procedure typing/specialization entrypoints.
- `typecheck.py`: stable compatibility facade for callers and tests. Keep
  imports here stable even when family ownership moves.
- `typecheck_context.py`: shared `TypedExpr`, recursive typecheck context,
  diagnostics helpers, and mutable pass-session state seams.
- `typecheck_dispatch.py`: recursive expression dispatcher and coordinator for
  the family owners below.
- `typecheck_proofs.py`: proof-scope data shapes plus variant-proof and
  field-access typing helpers.
- `typecheck_effects.py`: provider-result and command-result typing helpers,
  extern-operand validation, and effect-visibility checks.
- `typecheck_calls.py`: workflow, workflow-ref, proc-ref, and function-call
  typing helpers outside `procedure_typecheck.py`.
- `wcc/model.py`: WCC expression, continuation, effect, route, and schema data
  shapes.
- `wcc/elaborate.py`: elaboration from typed Workflow Lisp expressions into
  WCC.
- `wcc/anf.py`: ANF normalization and join-point shaping.
- `wcc/analysis.py`: scope and live-out analysis helpers for WCC control
  nodes.
- `wcc/hygiene.py`: scope hygiene (fresh names, renaming) for bindings the
  elaborator hoists or generates.
- `wcc/use_site_scope.py`: renames binders that would capture a name a pure
  binding reads where it is used.
- `wcc/route.py`: `LoweringRoute` enum, default-route policy, and persisted
  lowering-schema metadata.
- `closed/target.py`: entry `:target-dsl` selection and evaluated-target
  availability checks, including refusal of retired entry targets.
- `closed/frontend.py`: typed source programs (`TypedProgram`) captured from
  the compiler for evaluated execution, including import admission.
- `closed/build.py`: builds one checked closed-program tree from an admitted
  typed program (WCC elaboration and ANF, then closed forms).
- `closed/values.py`: WCC and retained surface values into checked JSON values.
- `closed/effects.py`: translation of admitted command/provider/run-reference
  effects and located gaps for excluded effect classes.
- `closed/agent_effects.py`: closed forms for `agent` allocation and
  `agent_turn` (target 2.38).
- `closed/command_templates.py` / `closed/command_interfaces.py`: command
  scopes and finite command decisions projected from one prepared WCC owner.
- `closed/context.py`, `closed/names.py`, `closed/program.py`,
  `closed/preparation_check.py`: hidden-context defaults, pure identities,
  command-configuration projection, and the preparation equality guard.
- `closed/artifact.py`: content-addressed on-disk builds for checked closed
  programs; the `compile` CLI entry.
- `orchestrator/contracts/closed_program/`: source-free closed-program
  contract: `sites.py` assigns effect sites and call frames, `check.py`
  validates the tree, `program.py` loads it and computes its digest, and
  `targets.py` holds target admission constants.
- `orchestrator/workflow/evaluated/`: the evaluated runtime (`runtime.py`,
  `machine.py`, `values.py`, memo, attempts, replay, provider IO, agent
  sessions).

## Component Design Docs

The larger design split these internal concepts into separate documents:

- [Core Workflow AST](../../docs/design/workflow_lisp_core_workflow_ast.md) (historical; code removed 2026-11-12)
- [Workflow Core Calculus Middle-End](../../docs/design/workflow_lisp_core_calculus_middle_end.md)
- [Core Statement Taxonomy](../../docs/design/workflow_lisp_core_stmt_taxonomy.md) (historical; code removed 2026-11-12)
- [Semantic Workflow IR](../../docs/design/workflow_lisp_semantic_workflow_ir.md) (historical; code removed 2026-11-12)
- [Executable IR](../../docs/design/workflow_lisp_executable_ir.md) (historical; code removed 2026-11-12)
- [Reference Catalog](../../docs/design/workflow_lisp_reference_catalog.md) (historical; rules carried into current owners 2026-11-13)
- [Type Catalog](../../docs/design/workflow_lisp_type_catalog.md) (historical; rules carried into current owners 2026-11-13)
- [Effect Graph](../../docs/design/workflow_lisp_effect_graph.md)
- [Proof Graph](../../docs/design/workflow_lisp_proof_graph.md) (historical; rules carried into current owners 2026-11-13)
- [State Layout](../../docs/design/workflow_lisp_state_layout.md) (historical; code removed 2026-11-12)
- [Source Map](../../docs/design/workflow_lisp_source_map.md) (historical; rules carried into current owners 2026-11-13)
- [Runtime Migration Foundation](../../docs/design/workflow_lisp_runtime_migration_foundation.md) (historical; rules carried into current owners 2026-11-13)
- [Post-Foundation Composition And Stdlib Migration](../../docs/design/workflow_lisp_post_foundation_composition_stdlib_migration.md)
- [Generic Core, Expression Surface, And Adapter Retirement](../../docs/design/workflow_lisp_generic_core_expression_surface_adapter_retirement.md)
- [Legacy Adapter](../../docs/design/workflow_lisp_legacy_adapter.md) (historical; rules carried into current owners 2026-11-13)
- [Debug YAML Renderer](../../docs/design/workflow_lisp_debug_yaml_renderer.md) (retired with the flat route)

Some of those docs describe intended future architecture more broadly than the
current code implements. When code and docs differ, current source and tests
determine implemented behavior. Use the capability status matrix and route
readiness registry to classify current, partial, future, and legacy surfaces
before copying examples or claiming migration evidence.

Pure expressions use the closed operator set in the frontend baseline and
`typecheck_pure_ops.py`. The closed program carries checked pure value nodes
that `orchestrator/workflow/evaluated/values.py` evaluates in lexical scope.
There is no generated pure-projection step/bundle in this execution route.

Named context/resource types and stdlib helper modules retain typed/import
contracts. Their old generic-core/materialized-view/transition target is
historical; retaining modules does not admit those evaluated effects or select
a port. Change current typed/checked owners for an admitted consumer, with its
own contract and public lifecycle evidence.

Runtime closures remain deferred. Normal Workflow Lisp artifacts must not emit
runtime-closure payloads, registries, or invocation nodes. `let-proc` remains
compile-time-only.

Future structural-constraint, imported-`.orc`, and review-loop follow-on work
should target the dedicated typecheck owner files above instead of adding more
family logic directly to `typecheck.py`.
