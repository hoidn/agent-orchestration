# Design Documentation Index

This page routes to design documents; it defines no rule. [Specs](../../specs/index.md) govern
runtime and DSL behavior and the documents under "Read first" and "Feature contracts" own their
stated language and architecture contracts. "Tooling, compiler internals and research apparatus"
also lists the one internal page whose rules a later task checks; the
fourth part holds proposals and accepted designs that have not landed. The
[capability matrix](../capability_status_matrix.md) and [workflow catalog](../../workflows/README.md)
say what is available and copy-safe. Admission of source targets is in the
[CLI contract](../../specs/cli.md#executable-support-boundary). Every file of this directory is listed
once, in one of five parts. The [design corpus consolidation plan](../plans/2026-11-13-workflow-lisp-design-corpus-consolidation-plan.md)
moves documents between parts; its [rule ledger](../reports/2026-11-13-design-corpus-rule-ledger.md)
shows where the rules of each retired document went.

An author reads the [tutorial](../tutorial_first_pipeline.md), the
[drafting guide](../lisp_workflow_drafting_guide.md), the frontend specification and the
[library reference](../lisp_library_reference.md), in that order.

## Read First

| Document | What it owns | Status |
| --- | --- | --- |
| [workflow_lisp_frontend_specification.md](workflow_lisp_frontend_specification.md) | The Workflow Lisp language reference | Current contract |
| [workflow_lisp_evaluated_execution.md](workflow_lisp_evaluated_execution.md) | The sole workflow runtime: evaluation, effect identity, the memo, resume, command closures, coordinators, parallel map | Current contract |
| [workflow_language_design_principles.md](workflow_language_design_principles.md) | Cross-frontend semantic authority principles | Design guidance |
| [workflow_command_adapter_contract.md](workflow_command_adapter_contract.md) | Command boundaries, static argv, closures, adapters | Current contract |
| [workflow_lisp_executor_retirement.md](workflow_lisp_executor_retirement.md) | The 2.35 source floor, old-executor retirement and recovery policy | Current contract |

## Feature Contracts

Read the one for a feature when you use it.

| Document | What it owns | Status |
| --- | --- | --- |
| [workflow_lisp_durable_host_input.md](workflow_lisp_durable_host_input.md) | Typed host requests, settlement and resume (`request-input`) | Current contract, target 2.40 |
| [workflow_lisp_agent_sessions.md](workflow_lisp_agent_sessions.md) | Run-scoped agent identity and native-session turns (`agent`) | First slice implemented at 2.38 |
| [workflow_lisp_parametric_type_system.md](workflow_lisp_parametric_type_system.md) | Generics, structural constraints, specialization | Partial (tranche one) |
| [workflow_lisp_composition_first.md](workflow_lisp_composition_first.md) | Generic unions and the `std/improve` helper | Implemented |
| [workflow_lisp_phased_contract_delivery.md](workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration) | Phased provider delivery and its recovery | Accepted 2.39 contract; paid qualification unselected |
| [provider_call_fork_session.md](provider_call_fork_session.md) | Provider calls from an existing session by id: `:fork-session` forks a Claude or Codex session and leaves it unmodified; `:continue-session` appends an agy call by explicit opt-in, as a non-repeatable step; preflight diagnostics, records, metering; agents from a session left to a second slice | Implemented and probed against the three CLIs on 2026-11-29; [Providers](../../specs/providers.md#provider-calls-from-an-existing-session) owns the contract; [plan](../plans/2026-11-29-provider-session-context-plan.md). The agy fork (D9, the TUI's `/fork`) is built, tested with stand-ins, and ran against `agy 1.5.20` (live check L1) and `agy 1.5.23` with the session-only trust (L2): [plan](../plans/2026-11-30-agy-fork-session-plan.md) |
| [agent_session_fork.md](agent_session_fork.md) | Agents from an existing session by id: `(agent p :fork-session ID)` forks a Claude or Codex session on the first turn and continues the fork; the fork read from its origin, never the copied history; preflight, recovery and one new code; the amendment to Agent Sessions | Designed 2026-11-30, revised after one review (accept after fixes); [plan](../plans/2026-11-30-agent-session-fork-plan.md) with a live probe awaiting approval |
| [provider_two_turn_contract_delivery.md](provider_two_turn_contract_delivery.md) | `:delivery :two-turn` on `provider-result`: the task in a fresh non-interactive launch, the output contract and one correction in launches that resume the same session, for templates with session support (the unrestricted Claude, Codex and agy templates); an ordinary provider call that delivers the two slices of the canonical prompt cut, with no protocol frame and no interactive client; timing, metering, the spend cap and the crash rule | Implemented and probed against the three CLIs on 2026-11-30; [Providers](../../specs/providers.md#two-turn-contract-delivery) owns the contract; [plan](../plans/2026-11-29-two-turn-contract-delivery-plan.md) |
| [workflow_lisp_run_ref_expression_environments.md](workflow_lisp_run_ref_expression_environments.md) | Static named-workflow children and command-only confinement | Partial at 2.38; provider confinement dropped |
| [workflow_lisp_provider_call_policy.md](workflow_lisp_provider_call_policy.md) | Provider policy and registry binding | Implemented |
| [workflow_lisp_provider_prompt_dependencies.md](workflow_lisp_provider_prompt_dependencies.md) | `:prompt-dependencies` | Implemented |
| [provider_result_delivery.md](provider_result_delivery.md) | Result type shapes, delivery rendering, the inability channel | Implemented |
| [python_workflow_frontend.md](python_workflow_frontend.md) | Typed Python generation into checked `.orc` | Subset implemented, with a parallel map; [guide](../python_workflow_drafting_guide.md) |
| [omp_provider_and_native_continuation.md](omp_provider_and_native_continuation.md) | OMP provider calls and native-session continuation | Partial; creation and import routes retired |
| [verified_iteration_drain.md](verified_iteration_drain.md) | The verified-iteration drain workflow | Implemented |
| [workflow_lisp_program_search_boundaries.md](workflow_lisp_program_search_boundaries.md) | Boundary invariants for program search and evolution | Adopted position statement |
| [workflow_lisp_runtime_closures_boundary.md](workflow_lisp_runtime_closures_boundary.md) | The runtime-closure boundary | Deferred acceptance guardrail |
| [workflow_lisp_pure_call_composition.md](workflow_lisp_pure_call_composition.md) | Effect-free procedure calls in expressions | Implemented |
| [workflow_lisp_effect_ledger_simplification.md](workflow_lisp_effect_ledger_simplification.md) | Inference-default procedure effects | Implemented at 2.39 |
| [workflow_lisp_procedure_first_reuse_contract.md](workflow_lisp_procedure_first_reuse_contract.md) | Procedure boundary roles, lowering identity, effects | Accepted; adoption gated |
| [cross_vendor_review_panel.md](cross_vendor_review_panel.md) | `orchestrator review`: a panel of referees from different vendors' CLIs on one document or change, and its self-contained report | Implemented with stand-in referees, not accepted for outside use; not yet run against real agents; [guide](../review_panel.md), [plan](../plans/2026-12-09-cross-vendor-review-panel-plan.md) |
| [agent_plan_and_apply.md](agent_plan_and_apply.md) | `orchestrator plan` and `apply`: an agent drafts a workflow for a one-sentence job, the compiler and the plan rules check it, a person approves a card computed from the checked program by its digest, then it runs | Proposed, not accepted; partly built on branch `pivot/plan-apply` with stand-in tests; small live checks only, nothing judged; [plan](../plans/2026-12-09-agent-plan-and-apply-plan.md) |
| [workflow_lisp_value_and_continuation_composition.md](workflow_lisp_value_and_continuation_composition.md) | Union prompt inputs, rich loop values, helper composition | Current for Increments 1–3 |

## Tooling, Compiler Internals And Research Apparatus

| Document | What it owns | Status |
| --- | --- | --- |
| [workflow_lisp_language_server.md](workflow_lisp_language_server.md) | The `.orc` language server | L0–L5, prompt semantic tokens, wider go-to-definition, find-references, hover, whole-language highlighting (generated Vim syntax file, name tokens) and completion from the last good compile implemented; a TextMate grammar (L6c) unselected. Editor setup, the Neovim files included, is in the [setup guide](../workflow_lisp_language_server_setup.md) |
| [workflow_lisp_repl.md](workflow_lisp_repl.md) | The REPL over source and evaluated runs | Implemented |
| [workflow_lisp_repl_introspection.md](workflow_lisp_repl_introspection.md) | REPL module, type and effect queries | Implemented |
| [workflow_lisp_source_site_inspection.md](workflow_lisp_source_site_inspection.md) | Read-only source-site manifest for program search | Implemented offline; unselected for live use |
| [workflow_lisp_core_calculus_middle_end.md](workflow_lisp_core_calculus_middle_end.md) | WCC elaboration, normalization, scope, effect and proof analysis | Accepted architecture |
| [workflow_lisp_effect_graph.md](workflow_lisp_effect_graph.md) | Effect visibility | Current-checkout component contract; rule check pending |
| [observability_step_visit_summaries.md](observability_step_visit_summaries.md) | Step visit summaries | Partial; dashboard pages removed |
| [orc_effectiveness_comparison_harness.md](orc_effectiveness_comparison_harness.md) | Comparing `.orc` workflows with single agent calls | Implemented apparatus |
| [orc_structural_search_driver.md](orc_structural_search_driver.md) | The structural search driver | Partial apparatus, offline |
| [orc_structural_search_cumulative_campaigns.md](orc_structural_search_cumulative_campaigns.md) | Cumulative multi-generation search campaigns | Partial, offline |
| [orc_reuse_introspection_search_experiment.md](orc_reuse_introspection_search_experiment.md) | Reuse and introspection research axes | Research design; follow-on unselected |

## Proposals And Designs Not Yet Landed

| Document | What it proposes | Status |
| --- | --- | --- |
| [workflow_lisp_checked_program_evaluation.md](workflow_lisp_checked_program_evaluation.md) | Generated source checked and evaluated through the existing compiler | Proposed; parked 2026-11-11 |
| [workflow_lisp_progressive_execution.md](workflow_lisp_progressive_execution.md) | Agreed goal, task refinement, replanning | Draft; not implemented |
| [workflow_lisp_typed_program_gates.md](workflow_lisp_typed_program_gates.md) | Typed compiler verdicts and child-run adapters | C2 dropped, C1 and C3 parked |
| [Provider-phase isolation](../superpowers/specs/2026-07-23-provider-phase-information-isolation-design.md) | Information isolation between provider phases | Partial, pre-integration; remaining integration dropped or archived ([roadmap](../plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md#dispositions)) |
| [workflow_lisp_edit_and_continue.md](workflow_lisp_edit_and_continue.md) | Resume under an edited program | Implemented (Phase 3b, 2026-11-13); evaluated execution (C10) and `specs/cli.md` own resume; the H-G3 measurement is not done |
| [workflow_lisp_surface_coherence.md](workflow_lisp_surface_coherence.md) | One rule each for effect placement, iteration forms and callables | Accepted; the callables, map-body, loop-binder and effects-in-fields changes are implemented (effects in fields narrower than first accepted: a direct effect beside simple parts); the specification describes what compiles today |
| [orc_search_checkpoint_controller.md](orc_search_checkpoint_controller.md) | Roadmap readiness item R1. Part 1: a stop at a named effect site (`--stop-after`, exit status 3, no new record or file) and a documented harness procedure that copies a stopped run whole, with its preconditions. Part 2, deferred: a snapshot store, a fork at an earlier step, the container route, the pause at a usage limit | Draft; in review, not accepted, not implemented. Not built until the comparison step's design says where a staged seed's workspace lives and the first paid seed runs show whether stage signals predict the result |
| [run_operator_visibility.md](run_operator_visibility.md) | What an operator sees of a run: live output of a running call, described rows and the in-flight set in `report` and the dashboard, metering by default, a stall signal, process ownership and interrupt behavior, failure messages | Designed 2026-11-29; implemented: process ownership and interrupts (P1 to P3), live output and the readable stream (V1 to V3), readable rows (R1 to R6), metering by default (M1 to M3), launch and messages (E1 to E5), the dashboard's presentation (D1 to D5) and liveness (L1, L2) are built and stated in `specs/` ([capability matrix](../capability_status_matrix.md#run-visibility)); the plan's records tranche is not finished; [plan](../plans/2026-11-29-run-operator-visibility-plan.md) |
| [attested_runs.md](attested_runs.md) | A check an agent cannot change during a run (`"frozen": true` on a command's manifest row: its declared files are fixed when the run starts and a change refuses the check with `frozen_closure_changed`), and a proposed record of a run that a third party can verify and re-run the checks from (`attest`, `verify`). | Partial: the frozen rule (F1 to F6) is implemented and owned by [Step IO](../../specs/io.md); the receipt is proposed and not built. |
| [run_retry.md](run_retry.md) | Retry inside a run: with `--max-retries`, a plain provider call that exits non-zero or times out is tried again as the next attempt of the same effect after a wait, with what is never retried, the spend cap on every attempt, and what the surfaces show while a call waits. | Partial: the mechanism is implemented and owned by the [CLI contract](../../specs/cli.md) and [providers](../../specs/providers.md); retries are off unless the flag is given; the default and the leftover-child rule (RT14) wait for the owner. |
| [dashboard_chat.md](dashboard_chat.md) | A Chat tab on the dashboard's run page in three levels (a command to copy; a message box; a link to a terminal in the browser, `ttyd` and tmux under `dashboard --terminal`, for an ended call's continued conversation and a live interactive task turn's pane), a provider call whose input stays open so that a person can message it while it runs, the record of such messages, and the dashboard's write path with its access control; a live headless call has no terminal | Designed 2026-11-29, level 3 on 2026-11-30; implemented: level 1 (the tab, its reason and the commands to copy), open input and operator messages (Claude and `agy`, plain and two-turn task turns), the message box under `dashboard --write` (level 2) and the browser terminal, its link to a live interactive pane included, are built and stated in `specs/`; the owner's checks of the terminal in a browser are not recorded; [plan](../plans/2026-11-29-dashboard-chat-plan.md) |
| [provider_interactive_calls.md](provider_interactive_calls.md) | Interactive mode for `:delivery :two-turn` calls under `run --chat` given explicitly (the default keeps their task launch: Claude's and `agy`'s headless with open input, Codex's headless): the task turn in the CLI's own TUI in a private tmux server a person can attach to and type into, its end read from the session's store (Claude's transcript and process registry, the Codex rollout the client's own process holds) or, for `agy`, from the CLI's terminal status, then the contract as two-turn's headless resume of the same session; built for Claude Code, Codex and `agy`; the Chat design's option (c) | Designed 2026-11-30; reviewed twice (ready after changes), the coordinator's rulings applied; L0 and a registry probe run; built for Claude, with the browser link (its browser check not recorded); built for Codex (plan T3; L1-Codex run, what it did not show live covered by stand-ins only); built for `agy` (plan T5; its live check L3 run by hand and through the built turn, what it did not show live covered by stand-ins only; trust passed for the session in the launch directory by the owner's choice of 2026-12-03, run live through the built turn on `agy` 1.5.23 (L3 stage D); a hold covering the start grace, covered by stand-ins only); [plan](../plans/2026-11-30-interactive-provider-calls-plan.md), L1-Claude passed |
| [Binding identity: module and macro expansion](../plans/2026-12-08-binding-identity-module-and-expansion-design.md) | An `origin` (source file and macro expansions) on a binder's identity, so binders of same-named procedures in two modules, or of two expansions of one macro, stop colliding; the fix of the parked arm-binder branch | Task 1 on `main` (recorded, not compared); Task 2 on `main` (the arm-binder crashes beside a command, in an `if` condition or a loop operand; a `match` in a procedure whose name two modules define keeps its crash); Task 3 waits on the owner's rule-3 decision. Open rows: the [backlog plan](../plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md#defect-table) |
| [Cross-module local identity](../plans/2026-12-09-cross-module-local-identity-design.md) | A module resolves another module's `let-proc` locals by their generated names (the fix of `generic-instance-local-other-module` and its siblings), and each local's name and each `bind-proc` specialization key holds its module, so Task 3 of the binding-identity design can compare `origin` | Designed 2026-12-09 and revised after two reviews; nothing on `main`. Task 1 (resolution under a guard set) is parked, not merged: each of its guards was bypassed, every bypass reaching the open `cross-module-local-capture` crash; it is folded into the `0.5.0` batch with Tasks 2 and 3 (names and keys, `origin` compared), to land with a real fix of that crash |

## Historical

These records preserve decisions and evidence and select no work. Follow the owner each one names.

| Document | What it was | Current owner |
| --- | --- | --- |
| [workflow_lisp_macro_surface_contract.md](workflow_lisp_macro_surface_contract.md) | `defmacro` | [Frontend specification §8.7](workflow_lisp_frontend_specification.md#87-defmacro) and [Part VII](workflow_lisp_frontend_specification.md#part-vii-macro-system) |
| [workflow_lisp_native_transportable_returns.md](workflow_lisp_native_transportable_returns.md) | Native returns and `(result T ...)` guidance | [Frontend specification §8.10](workflow_lisp_frontend_specification.md#810-return-types-and-result-guidance); [IO](../../specs/io.md) |
| [workflow_lisp_numeric_surface.md](workflow_lisp_numeric_surface.md) | Decimal literals and arithmetic | [Frontend specification §10.2](workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface) |
| [workflow_lisp_transportable_value_type.md](workflow_lisp_transportable_value_type.md) | The transport type `Value` | [Frontend specification §7.1.1](workflow_lisp_frontend_specification.md#711-transportable-value-target-219); [IO](../../specs/io.md) |
| [workflow_lisp_prompt_calculus.md](workflow_lisp_prompt_calculus.md) | Prompt core, output positions, attempt diagnostics (Q1–Q3) | [Frontend specification §8.7.1](workflow_lisp_frontend_specification.md#871-defprompt-target-220) and [§22.6](workflow_lisp_frontend_specification.md#226-workflow-lisp-prompt-fragments-target-220) |
| [workflow_lisp_staged_workflow_authoring.md](workflow_lisp_staged_workflow_authoring.md) | Prompt values, roles by partial application, a timeout as a name, the typed list literal, three list operators; deferred designs (§8) and the owner's decisions (§15) | [Frontend specification §7.8](workflow_lisp_frontend_specification.md#78-procedure-references), [§8.7.1](workflow_lisp_frontend_specification.md#871-defprompt-target-220), [§10.2](workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface), [§10.3](workflow_lisp_frontend_specification.md#103-target-218-bounded-list-traversal) and [§22.4](workflow_lisp_frontend_specification.md#224-call-local-provider-policy) |
| [workflow_lisp_prompt_identity_diagnostics.md](workflow_lisp_prompt_identity_diagnostics.md) | Prompt-attempt identity and comparison | [Frontend specification §8.7.3](workflow_lisp_frontend_specification.md#873-implemented-prompt-attempt-identity-target-222); [evaluated execution §7.2](workflow_lisp_evaluated_execution.md#72-the-resolved-input) |
| [workflow_lisp_proof_graph.md](workflow_lisp_proof_graph.md) | Variant proof and value authority | [Frontend specification §11](workflow_lisp_frontend_specification.md#11-pattern-matching) and [§12](workflow_lisp_frontend_specification.md#12-conditionals) |
| [workflow_lisp_proc_refs_partial_application.md](workflow_lisp_proc_refs_partial_application.md) | `ProcRef` and `bind-proc` | [Frontend specification §7.8](workflow_lisp_frontend_specification.md#78-procedure-references) and [§14](workflow_lisp_frontend_specification.md#14-workflow-calls) |
| [workflow_lisp_let_proc_local_proc_refs.md](workflow_lisp_let_proc_local_proc_refs.md) | `let-proc` local procedure bindings (V1) | [Frontend specification §7.8](workflow_lisp_frontend_specification.md#78-procedure-references) |
| [workflow_lisp_write_once.md](workflow_lisp_write_once.md) | W3 local hooks, graph-selected `improve`; W0, W1, W4, W5 not built | [Frontend specification §7.8](workflow_lisp_frontend_specification.md#78-procedure-references); [§8.8](workflow_lisp_frontend_specification.md#88-defproc) (inferred effects); [versioning](../../specs/versioning.md) (v2.36, `std/improve`) |
| [workflow_lisp_strict_boolean_control_flow.md](workflow_lisp_strict_boolean_control_flow.md) | Strict `Bool` conditions, `cond`, discriminant proof | [Frontend specification §12](workflow_lisp_frontend_specification.md#12-conditionals), [§12.1](workflow_lisp_frontend_specification.md#121-cond) and [§12.2](workflow_lisp_frontend_specification.md#122-discriminant-tests) |
| [workflow_lisp_pure_list_traversal.md](workflow_lisp_pure_list_traversal.md) | List construction, the list operators, `list/map`, `list/map-effect`, `path/join-under` | [Frontend specification §10.3](workflow_lisp_frontend_specification.md#103-target-218-bounded-list-traversal) |
| [workflow_lisp_type_catalog.md](workflow_lisp_type_catalog.md) | Type catalog | [Frontend specification §7](workflow_lisp_frontend_specification.md#7-types) and [§8.10](workflow_lisp_frontend_specification.md#810-return-types-and-result-guidance) |
| [workflow_lisp_reference_catalog.md](workflow_lisp_reference_catalog.md) | Reference kinds | [Frontend specification §11](workflow_lisp_frontend_specification.md#11-pattern-matching) and [§7.3](workflow_lisp_frontend_specification.md#73-path-types) |
| [workflow_lisp_source_map.md](workflow_lisp_source_map.md) | Source-map provenance | [Core calculus, provenance](workflow_lisp_core_calculus_middle_end.md#pipeline-provenance-and-private-contexts) |
| [workflow_lisp_legacy_adapter.md](workflow_lisp_legacy_adapter.md) | Legacy adapter boundary | [Command adapter contract, Legacy Adapters](workflow_command_adapter_contract.md#legacy-adapters) |
| [workflow_lisp_procedure_migration_identity_compatibility.md](workflow_lisp_procedure_migration_identity_compatibility.md) | Procedure-migration identity compatibility | [Procedure-first reuse contract](workflow_lisp_procedure_first_reuse_contract.md#migration-test); [CLI, resume](../../specs/cli.md#resume-preflight-precedence) |
| [workflow_lisp_consolidation.md](workflow_lisp_consolidation.md) | Ownership after consolidation onto evaluated execution | [Code map, Runtime Boundary](../../orchestrator/workflow_lisp/README.md#runtime-boundary); [State](../../specs/state.md#memo-records) |
| [workflow_lisp_runtime_migration_foundation.md](workflow_lisp_runtime_migration_foundation.md) | Command outputs, private values, generated paths | [Step IO](../../specs/io.md#evaluated-command-and-provider-io-target-235); [frontend specification §17.1](workflow_lisp_frontend_specification.md#171-private-frontend-lowered-value-lane) |
| [workflow_lisp_private_runtime_state_and_consumer_value_flow.md](workflow_lisp_private_runtime_state_and_consumer_value_flow.md) | Private runtime checkpoints and consumer-side rendering | [State](../../specs/state.md#state-integrity-and-recovery); [frontend specification §17.1](workflow_lisp_frontend_specification.md#171-private-frontend-lowered-value-lane) |
| [workflow_lisp_edit_and_continue_spike.md](workflow_lisp_edit_and_continue_spike.md) | Feasibility spike for edit and continue | [Evaluated execution](workflow_lisp_evaluated_execution.md#81-what-the-memo-decides); [State, memo records](../../specs/state.md#memo-records) |
| [workflow_lisp_frontend_deduplication.md](workflow_lisp_frontend_deduplication.md) | Argv, host-input and closure deduplication decisions | [Command adapter contract](workflow_command_adapter_contract.md#static-command-argv); [durable host input](workflow_lisp_durable_host_input.md) |
| [workflow_lisp_refactor_architecture.md](workflow_lisp_refactor_architecture.md) | The June 2026 frontend refactor architecture | [Core calculus](workflow_lisp_core_calculus_middle_end.md#current-ownership-and-invariants); [code map](../../orchestrator/workflow_lisp/README.md#pipeline) |
| [workflow_lisp_shared_owner_lane_prerequisites.md](workflow_lisp_shared_owner_lane_prerequisites.md) | Adoption gates for the removed `std/drain` and `std/resource` | [Frontend specification §6](workflow_lisp_frontend_specification.md#6-name-resolution) and [§11](workflow_lisp_frontend_specification.md#11-pattern-matching) |
| [workflow_lisp_trial_runs.md](workflow_lisp_trial_runs.md) | The removed `trial` platform | [Evaluated execution §1.2](workflow_lisp_evaluated_execution.md#12-ordinary-path-run-reference-placement-at-235); [comparison harness](orc_effectiveness_comparison_harness.md) (reusable decisions: [salvage record](trial_and_adjudication_salvage.md)) |
| [mlevolve_workflow_lisp_system_architecture.md](mlevolve_workflow_lisp_system_architecture.md) | An MLEvolve-style workflow; never built, dropped 2026-11-11 | [Frontend specification §4](workflow_lisp_frontend_specification.md#4-file-format-and-module-form); others linked in the record |
| [workflow_lisp_judgment_views.md](workflow_lisp_judgment_views.md) | Q4 judgment views, removed | [Observability](../../specs/observability.md#workflow-lisp-judgment-views-historical) |
| [workflow_lisp_lexical_execution_checkpoints.md](workflow_lisp_lexical_execution_checkpoints.md) | The predecessor checkpoint architecture | [State](../../specs/state.md#state-integrity-and-recovery) |
| [workflow_lisp_provider_live_binding.md](workflow_lisp_provider_live_binding.md) | Live provider supervision, removed | [Providers](../../specs/providers.md) (reusable design: [salvage record](live_provider_supervision_and_peers_salvage.md)) |
| [workflow_lisp_provider_peer_messaging.md](workflow_lisp_provider_peer_messaging.md) | Provider peer groups, removed | [Providers](../../specs/providers.md) (reusable design: [salvage record](live_provider_supervision_and_peers_salvage.md)) |
| [workflow_lisp_provider_context_values.md](workflow_lisp_provider_context_values.md) | First-class provider context | Linked in the record |
| [workflow_lisp_provider_prompt_queue.md](workflow_lisp_provider_prompt_queue.md) | Native transport within one queue effect | Linked in the record |
| [workflow_lisp_runtime_native_drain_authoring.md](workflow_lisp_runtime_native_drain_authoring.md) | Drain authoring; its forms removed | Linked in the record |
| [workflow_lisp_stdlib_lowering.md](workflow_lisp_stdlib_lowering.md) | Stdlib lowering; its forms removed | Linked in the record |
| [workflow_lisp_semantic_workflow_ir.md](workflow_lisp_semantic_workflow_ir.md) | Semantic IR; code removed | Linked in the record |
| [workflow_lisp_executable_ir.md](workflow_lisp_executable_ir.md) | Executable IR | Linked in the record |
| [workflow_lisp_state_layout.md](workflow_lisp_state_layout.md) | Generated path and state layout; code removed | Linked in the record |
| [workflow_lisp_core_workflow_ast.md](workflow_lisp_core_workflow_ast.md) | Core Workflow AST; code removed | Linked in the record |
| [workflow_lisp_core_stmt_taxonomy.md](workflow_lisp_core_stmt_taxonomy.md) | Core statement classification; code removed | Linked in the record |
| [workflow_lisp_debug_yaml_renderer.md](workflow_lisp_debug_yaml_renderer.md) | Debug YAML projection | Linked in the record |
| [workflow_lisp_frontend_mvp_specification.md](workflow_lisp_frontend_mvp_specification.md) | MVP tranche boundary | Linked in the record |
| [workflow_lisp_unified_frontend_design.md](workflow_lisp_unified_frontend_design.md) | Deferred frontend surfaces | Linked in the record |
| [workflow_lisp_key_migration_parity_architecture.md](workflow_lisp_key_migration_parity_architecture.md) | YAML-to-`.orc` promotion and parity gates | Linked in the record |
| [workflow_lisp_post_foundation_composition_stdlib_migration.md](workflow_lisp_post_foundation_composition_stdlib_migration.md) | Post-foundation stdlib migration roadmap | Linked in the record |
| [workflow_lisp_generic_resource_context_core.md](workflow_lisp_generic_resource_context_core.md) | Generic resource and context core | Linked in the record |
| [workflow_lisp_generic_core_expression_surface_adapter_retirement.md](workflow_lisp_generic_core_expression_surface_adapter_retirement.md) | Generic runtime core and adapter retirement | Linked in the record |
| [workflow_lisp_lexical_checkpoint_resumability.md](workflow_lisp_lexical_checkpoint_resumability.md) | Early checkpoint resumability target | Linked in the record |
| [workflow_lisp_pure_result_replay.md](workflow_lisp_pure_result_replay.md) | Pure-result replay | Linked in the record |
| [workflow_lisp_consumer_side_rendering.md](workflow_lisp_consumer_side_rendering.md) | Consumer-side rendering | Linked in the record |
| [workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md](workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md) | LSP L4 diagnostic lifecycle | Linked in the record |
| [workflow_lisp_lsp_authored_reference_navigation.md](workflow_lisp_lsp_authored_reference_navigation.md) | LSP L5 reference navigation | Linked in the record |
| [workflow_lisp_compile_time_parametric_specialization.md](workflow_lisp_compile_time_parametric_specialization.md) | Parametric specialization | Linked in the record |
| [workflow_lisp_structural_parametric_constraints.md](workflow_lisp_structural_parametric_constraints.md) | Structural record and union constraints | Linked in the record |
| [workflow_lisp_review_revise_stdlib_parametric_integration.md](workflow_lisp_review_revise_stdlib_parametric_integration.md) | Review/revise stdlib integration | Linked in the record |
| [live_provider_supervision_and_peers_salvage.md](live_provider_supervision_and_peers_salvage.md) | Salvage record of supervision and peer groups | None; an unscheduled future direction |
| [trial_and_adjudication_salvage.md](trial_and_adjudication_salvage.md) | Salvage record of `trial` and adjudication | [Comparison harness](orc_effectiveness_comparison_harness.md) |
| [dashboard_observability_summary_gui.md](dashboard_observability_summary_gui.md) | Dashboard summary GUI | Linked in the record |
| [dashboard_summary_invocation_tabs.md](dashboard_summary_invocation_tabs.md) | Dashboard invocation tabs; never implemented | Linked in the record |
| [resume_projection_integrity_hardening.md](resume_projection_integrity_hardening.md) | Resume projection-integrity auditing | Linked in the record |
| [lisp_frontend_review_fix_loops.md](lisp_frontend_review_fix_loops.md) | Review/fix loop semantics | Linked in the record |
| [dsl_v214_materialization_variants_draft.md](dsl_v214_materialization_variants_draft.md) | v2.14 materialization and variant outputs | Linked in the record |
| [dsl_v214_pointer_authority.md](dsl_v214_pointer_authority.md) | Pointer authority and artifact identity | Linked in the record |
| [dsl_v214_variant_surface_decision.md](dsl_v214_variant_surface_decision.md) | Variant-output surface decision | Linked in the record |
| [dsl_v214_yaml_ergonomics.md](dsl_v214_yaml_ergonomics.md) | YAML ergonomics around v2.14 | Linked in the record |
| [neurips_v214_behavior_matrix.md](neurips_v214_behavior_matrix.md) | NeurIPS v2.14 behavior matrix | Linked in the record |
| [Evolution substrate and feature design](../superpowers/specs/2026-07-22-workflow-lisp-evolution-substrate-and-feature-design.md) | Variant substrate and evolution features (outside this directory) | Linked in the record |
| [Type/runtime boundary issues](../reports/2026-06-19-workflow-lisp-type-runtime-boundary-issues.md) | Diagnostic of the type/runtime boundary (a report) | Dispositioned 2026-07-08 |
