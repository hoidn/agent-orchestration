# Agent-Orchestration Documentation Hub

Start here to choose the contract, guide, capability owner or work plan for a
task. Normative runtime behavior lives in [specs/](../specs/index.md); accepted
component designs explain the language and architecture. This index routes to
those owners and does not independently select work or qualify a capability.

Read role labels separately from implementation status: **current contract/guide**
owns present rules or instructions, **plan** owns only its stated selection and
gates, and **historical/captured evidence** records past decisions or results.
A date or directory does not decide the role. See the
[role conventions](documentation_conventions.md#current-guidance-and-historical-records);
use the capability matrix to determine what is implemented and qualified.

<a id="quick-start"></a>
<a id="workflow-author-fast-path"></a>
<a id="finding-information"></a>
<a id="by-task"></a>
<a id="by-audience"></a>
<a id="testing-and-validation"></a>
<a id="workflow-runbooks-and-examples"></a>

## Fast Triage

| Need | Start here | Scope |
| --- | --- | --- |
| Understand the system | [Architecture overview](architecture_overview.md) and [orchestration model](orchestration_start_here.md) | Concepts, authority and component boundaries |
| Check available behavior | [Capability matrix](capability_status_matrix.md) | Implemented, partial, library, designed, future and historical surfaces; implementation does not imply public qualification |
| Author a workflow | [Workflow Lisp drafting guide](lisp_workflow_drafting_guide.md) or [typed Python guide](python_workflow_drafting_guide.md) | Direct `.orc` authoring, by default [one file with inline prompts and literal data](lisp_workflow_drafting_guide.md#default-style-one-file) launched with its manifests found beside it, or serial Python generation into the same compiler/runtime; prerequisites and admitted shapes at each destination |
| Ask for a durable decision | [Host-input recipe](lisp_workflow_drafting_guide.md#durable-host-input) and [approval example](../workflows/examples/durable_host_input/README.md) | Target 2.40 typed settlement, evidence and explicit resume |
| Choose a reusable helper | [Library reference](lisp_library_reference.md) | Typed inputs, outputs, composition and examples |
| Bind a role once and call it with prompts | [Roles recipe](lisp_workflow_drafting_guide.md#roles-bind-a-provider-once), [`std/ask`](lisp_library_reference.md#roles-with-stdask) and the rules in the [frontend specification §8.7.1 and §7.8](design/workflow_lisp_frontend_specification.md#871-defprompt-target-220) | A provider, model, effort and timeout bound once with `std/ask`; target 2.40, run with stand-in providers only; [limits](capability_status_matrix.md#prompt-values-and-roles) |
| Copy a complete example | [Workflow catalog](../workflows/README.md#which-example-should-i-copy) | Route readiness and copy safety; a compile check alone is not live-provider qualification |
| Write a first pipeline | [Tutorial](tutorial_first_pipeline.md) | Start here if you have not used the tool; no model is called |
| Compile, run, resume or invalidate | [Lifecycle](runtime_execution_lifecycle.md) and [CLI contract](../specs/cli.md) | Evaluated execution is the sole current workflow runtime; old profiles remain read-only |
| Change a prompt in the middle of a run | [Edit a prompt and continue](runtime_execution_lifecycle.md#edit-a-prompt-and-continue) | Works for prompts kept in files and bound through the prompt manifest; an inline prompt edit changes the program: resume refuses and prints a plan with the command that accepts it |
| Fix a failed step's script and continue | [Lifecycle: a command step failed because of its script](runtime_execution_lifecycle.md#edit-a-prompt-and-continue) and [CLI contract](../specs/cli.md) | Plain `resume` retries after a failure that left the script unchanged; other cases need `resume --accept-changes`. After an edit of the workflow itself, `resume` prints a plan and the command that accepts it ([Lifecycle: edit the workflow and continue](runtime_execution_lifecycle.md#edit-the-workflow-and-continue)) |
| See what a run cost, or cap its spend | [Tokens and cost of a run](workflow_monitoring.md#tokens-and-cost-of-a-run) and [metered templates](../specs/providers.md#metered-templates-and-usage) | Every call of a built-in `claude*`, `codex*` or `agy` name records its usage (`<name>_plain` does not); `report` usage and model figures and `--max-cost-usd` |
| Inspect or monitor a run | [Monitoring](workflow_monitoring.md), [observability](../specs/observability.md) and [CLI readers](../specs/cli.md#evaluated-readers) | Reports and dashboards are views, not execution authority; they read evaluated runs only and refuse retired runs (old readers at the git tag `archive/retired-run-readers-2026-11-11`) |
| Watch a running call, or interrupt a run and continue it | [Watch a running run](workflow_monitoring.md#watch-a-running-run) and [Interrupt a run](runtime_execution_lifecycle.md#interrupt-a-run) | Console lines labelled per map item, `report`'s "In Flight" with each call's readable stream (`activity.txt` for calls of a built-in `claude*`, `codex*` or `agy` name, agent turns and two-turn calls) and the dashboard's Activity tab; Ctrl-C exits 130 with a `resume` line; `resume_attempt_process_alive` and how to clear it. What is built: the [capability matrix](capability_status_matrix.md#run-visibility) |
| Change the language/compiler | [Design index](design/README.md), [frontend baseline](design/workflow_lisp_frontend_specification.md) and [evaluated execution](design/workflow_lisp_evaluated_execution.md) | Retained types/imports and checked closed-program execution |
| Use editor tooling | [LSP setup](workflow_lisp_language_server_setup.md) and [tooling contract](design/workflow_lisp_language_server.md) | Diagnostics, completion, document symbols, [go-to-definition](workflow_lisp_language_server_setup.md#what-go-to-definition-covers), [find-references](workflow_lisp_language_server_setup.md#find-references), [hover](workflow_lisp_language_server_setup.md#hover) and [highlighting](workflow_lisp_language_server_setup.md#highlighting) (a Vim syntax file generated from the form registry, at once in any state of the file, and semantic tokens for names and prompts), from the current compile of saved text. Evaluated semantic/LSP qualification F2 remains OPEN_NOT_WAIVED; a TextMate grammar (L6c) remains unselected; the REPL and source-site inspection are [not updated for prompt values](capability_status_matrix.md#prompt-values-in-tools) |
| Use phased provider delivery | [Recipe](lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239) (introduced at 2.39; source declares 2.40), [accepted contract](design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration) and [migration plan](plans/2026-10-16-phased-execution-239-plan.md) | Bounded deterministic lifecycle; explicitly capable interactive provider required; paid live-provider qualification unselected |
| Give a call its output contract in a second turn | [Two-turn recipe](lisp_workflow_drafting_guide.md#two-turn-contract-delivery) and [providers contract](../specs/providers.md#two-turn-contract-delivery) | `:delivery :two-turn`: no interactive client; templates with session support; run once against each of the Claude, Codex and agy CLIs; [limits](capability_status_matrix.md) |
| Start a call from an existing Claude, Codex or agy session | [Recipe](lisp_workflow_drafting_guide.md#provider-calls-from-an-existing-session) and [providers contract](../specs/providers.md#provider-calls-from-an-existing-session) | `:fork-session` leaves the source session unchanged; `:continue-session` appends to an agy conversation and never repeats in a run; provider calls only |
| Use agent instances | [Agent Sessions](lisp_workflow_drafting_guide.md#agent-sessions-target-238) | Bounded native session turns (introduced at 2.38; source declares 2.40); qualification and remaining comparisons have separate owners |
| Run a confined child | [Command-only recipe](lisp_workflow_drafting_guide.md#confined-workflow-children-target-238-command-only) and [confinement contract](design/workflow_lisp_run_ref_expression_environments.md) | Command-only `:network :none` is implemented; private transport does not open public confined providers |
| Evaluate parallel work | [Parallel-map recipe](lisp_workflow_drafting_guide.md#173-parallel-map-target-237), [evaluated execution §11](design/workflow_lisp_evaluated_execution.md#11-parallel-effects) and [capability matrix](capability_status_matrix.md) | Bounded parallel map (introduced at 2.37; source declares 2.40) is qualified through the public command line with stand-in providers and commands, and it ran once with a real provider on 2026-11-13 (one run of five calls; the map, the kill mid-map, the resume and the metering behaved as specified); open items are in the [execution record's addendum](reports/2026-10-07-evaluated-execution-phase-5-closeout.md#addendum-2026-11-12-public-qualification) |
| Select implementation work | [Current roadmap](plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md) first; then the [delivery plan](plans/2026-09-29-workflow-lisp-evaluated-execution-plan.md), the [evolution roadmap](plans/2026-07-22-workflow-lisp-evolution-follow-on-roadmap.md) for its axis lifecycle only, and the [simplification execution record](plans/2026-10-15-orc-simplification-roadmap-extension.md) | Current selection, dependencies and remaining gates; the extension records completed selected lanes, explicit deferrals and verification limits, with existing gates preserved |
| Review proposals and backlog | [Work definition model](work_definition_model.md) and [backlog inventory](backlog/README.md) | Historical inventory, archived 2026-11-11; the token-usage item moved to roadmap Phase 2 |
| Choose review/revision/search patterns | [Workflow design lessons](orc_workflow_design_lessons.md) and [comparison harness](../experiments/compare/README.md) | Separate executable recipes, task calibration and measured quality; historical results do not establish general utility |
| Work with provider prompts | [Prompt catalog](../prompts/README.md), [providers](../specs/providers.md) and [dependencies](../specs/dependencies.md) | Manual reuse, typed imports and executable consumers have distinct prerequisites |
| Verify a change | [Testing guide](../tests/README.md), [acceptance](../specs/acceptance/index.md) and [verification manifest](workflow_lisp_g6_verification_gate.json) | Use current selectors and scoped evidence |
| Maintain documentation | [Documentation conventions](documentation_conventions.md) | Current contracts, active plans, evidence preservation and historical scope |

## Clarifications ⚠️

- [CLI admission](../specs/cli.md#executable-support-boundary) and
  [executor retirement](design/workflow_lisp_executor_retirement.md) govern
  execution and source/import/tooling admission: one target, 2.40. Historical
  YAML/flat contracts and frozen source do not supply current analysis,
  execution or recovery permission.
- Workflow Lisp has one source target, 2.40, on the evaluated runtime. It includes [procedure authoring](lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239), finite source admission, [bounded phased delivery](lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239) and [durable host input](design/workflow_lisp_durable_host_input.md); native Python `ask` uses the same settlement/resume lifecycle, and Python's `TARGET` defaults to 2.40.
- Source at 2.35–2.39 refuses and its message names the guide's [migration section](lisp_workflow_drafting_guide.md#migrating-from-an-older-target). A run recorded at one of those targets is read-only (`report`, the dashboard and the monitor read it; `input get` still reads; `resume`, `invalidate`, `input answer`/`cancel` and REPL attach refuse with `run_target_retired`) and is finished with the release tagged `v0.2.1`.
- Source admission covers transitive source and typed-program imports,
  REPL loading and LSP analysis. `report` and the dashboard read evaluated
  runs only and refuse historical ones; evaluated LSP F2 remains OPEN_NOT_WAIVED.
- Validated typed values, closed artifacts and memo records own current runtime
  meaning. Reports, stdout, debug projections and pointer files are views unless
  their owning contract explicitly says otherwise.
- Implementation, executable admission, live qualification and research utility
  are separate claims. Follow the capability owner and its evidence rather than
  inferring one from another.
- Plans own selection and remaining work; reports preserve captured results.
  Neither an old imperative nor an index entry selects a new workflow run.

## Reading Paths

Use these paths when you know the kind of work you are doing but not yet which
document owns the answer.

### When Changing Specs

- Start with [Master Spec](../specs/index.md).
- Read the relevant normative spec, usually [DSL](../specs/dsl.md),
  [Step IO](../specs/io.md), [State](../specs/state.md),
  [Providers](../specs/providers.md), or [Dependencies](../specs/dependencies.md).
- Check the [Workflow Lisp](lisp_workflow_drafting_guide.md) or
  [typed Python](python_workflow_drafting_guide.md) drafting guide for the
  affected authoring surface; use the historical YAML guide only when
  interpreting retired source.
- If docs and specs disagree, specs win; update explanatory docs afterward.

### When Writing Or Revising Design Docs

- Start with [Design Template](templates/design_template.md).
- Read [Workflow Language Design Principles](design/workflow_language_design_principles.md).
- Read the closest existing design document before adding a new one.
- If the design changes discoverability, update this index.
- If the design introduces runtime or validation obligations, add or plan the
  corresponding `specs/` update.

### When Working On Workflow Lisp

- Start with [Workflow Lisp Drafting Guide](lisp_workflow_drafting_guide.md).
- Check the parent [Workflow Lisp Frontend Specification](design/workflow_lisp_frontend_specification.md).
- Use [evaluated execution](design/workflow_lisp_evaluated_execution.md) for
  the checked closed program, evaluator, effect identity and memo authority.
  The frontend specification owns retained types, macros and typed imports.
- Semantic IR, Executable IR and State Layout are historical records; their code
  was removed on 2026-11-12 (local tag `archive/old-ir-stack-2026-11-12`). Stdlib Lowering documents
  historical flat execution and retained data contracts. They do not admit
  excluded evaluated effects such as views or resource transitions; check
  the capability matrix before using those surfaces.
- For a historical promotion decision, read the frozen
  [Workflow Lisp Key Migration Parity Architecture](design/workflow_lisp_key_migration_parity_architecture.md);
  use route readiness and direct owner tests for current claims.

### When Auditing Historical YAML-To-`.orc` Migrations

- Start with [Workflow Lisp Key Migration Parity Architecture](design/workflow_lisp_key_migration_parity_architecture.md).
- Read [Workflow Lisp Drafting Guide](lisp_workflow_drafting_guide.md) and
  [Workflow Language Design Principles](design/workflow_language_design_principles.md).
- Check the relevant runtime specs and preserved reports for the behavior that
  was promoted.
- Treat compile, validation, and dry-run as current regression evidence, not a
  request to regenerate the retired manifest/report gate.

### When Authoring Workflows

- Choose [Workflow Lisp Drafting Guide](lisp_workflow_drafting_guide.md) for
  direct `.orc` source or [Typed Python Workflows](python_workflow_drafting_guide.md)
  for typed serial source generation. Both use the same compiler and runtime.
- Use [Workflow Lisp Library Reference](lisp_library_reference.md) to choose a
  reusable helper or complete candidate generation/evaluation/selection example.
- Read [Designing `.orc` Workflows That Beat A Single Call](orc_workflow_design_lessons.md)
  before choosing a review, revise, or select pattern.
- Check the [Capability Status Matrix](capability_status_matrix.md) and the
  route-readiness registry before selecting a form or copy-safe `.orc` example.
- Check [DSL](../specs/dsl.md), [Step IO](../specs/io.md), and
  [Providers](../specs/providers.md) for normative behavior.
- Use [Prompt Index](../prompts/README.md) when provider prompts are involved.
- Use [Workflow Drafting Guide](workflow_drafting_guide.md) only to interpret
  or translate historical YAML/YML source; the retired frontend cannot execute it.

### When Reviewing Plans Or Backlog Drains

- Start with [Work Definition Model](work_definition_model.md).
- Read the relevant work instructions under `docs/plans/`.
- For generated gap designs, use
  [Design Gap Architecture Template](templates/design_gap_implementation_architecture_template.md).
- Check the active design, backlog item, run evidence, and any generated
  summaries before changing status labels.

---

<a id="informative-guides-docs"></a>
<a id="normative-spec-modules-specs"></a>

## Document Catalog

These links retain the detailed catalog's destinations and section anchors.
Use the routes above for a new task; consult each destination's scope before
reusing instructions. Plans can contain active obligations as well as history.

| Document | Role |
| --- | --- |
| <a id="readme---project-overview"></a>[README](../README.md) | Guide or reference; prerequisites and limits at destination |
| <a id="orchestration-start-here"></a>[Orchestration Start Here](orchestration_start_here.md) | Guide or reference; prerequisites and limits at destination |
| <a id="tutorial-first-pipeline"></a>[Tutorial: Your First Pipeline](tutorial_first_pipeline.md) | Current guide for a new author: one provider-free pipeline from an empty directory with the installed CLI (wrap a script, run, read a failure, resume, report, a bounded loop, invalidate); its blocks are executed as written by `tests/test_first_hour_e2e.py` |
| <a id="runtime-execution-lifecycle"></a>[Runtime Execution Lifecycle](runtime_execution_lifecycle.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-monitoring"></a>[Workflow Monitoring](workflow_monitoring.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-drafting-guide"></a>[Workflow Drafting Guide](workflow_drafting_guide.md) | Historical YAML interpretation; current authoring uses the Lisp or Python guide |
| <a id="workflow-lisp-drafting-guide"></a>[Workflow Lisp Drafting Guide](lisp_workflow_drafting_guide.md) | Guide or reference; prerequisites and limits at destination |
| [Typed Python Workflows](python_workflow_drafting_guide.md) | Current guide; provider-free build/check/run recipe and serial frontend limits |
| <a id="workflow-lisp-library-reference"></a>[Workflow Lisp Library Reference](lisp_library_reference.md) | Guide or reference; prerequisites and limits at destination |
| <a id="work-definition-model"></a>[Work Definition Model](work_definition_model.md) | Guide or reference; prerequisites and limits at destination |
| <a id="procedure-first-roadmap-execution-sequence"></a>[Procedure-First Roadmap Execution Sequence](plans/2026-07-09-procedure-first-roadmap-execution-sequence.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-quality-and-domain-semantics-roadmap"></a>[Workflow Lisp Language Quality And Domain Semantics Roadmap](plans/2026-07-26-workflow-lisp-language-quality-domain-semantics-roadmap.md) | Plan or decision record; check current selection |
| <a id="substrate-maintenance-and-persistence-parsimony-track"></a>[Substrate Maintenance And Persistence Parsimony Track](plans/2026-07-26-substrate-maintenance-track.md) | Closed 2026-11-11 by the current roadmap; historical record |
| <a id="workflow-lisp-pure-result-replay"></a>[Workflow Lisp Pure-Result Replay](design/workflow_lisp_pure_result_replay.md) | Historical design; current owner linked at destination |
| <a id="pure-result-replay-feasibility-component-plan"></a>[Pure-Result Replay Feasibility Component Plan](plans/2026-07-30-pure-result-replay-feasibility-component-plan.md) | Plan or decision record; check current selection |
| <a id="pure-result-replay-activation-component-plan"></a>[Pure-Result Replay Activation Component Plan](plans/2026-07-30-pure-result-replay-activation-component-plan.md) | Plan or decision record; check current selection |
| <a id="mc-common-helper-consolidation-component-plan"></a>[MC Common-Helper Consolidation Component Plan](plans/2026-07-30-mc-common-helper-consolidation-component-plan.md) | Plan or decision record; check current selection |
| <a id="m0-green-baseline-implementation-plan"></a>[M0 Green Baseline Implementation Plan](plans/2026-07-29-m0-green-baseline-component-plan.md) | Plan or decision record; check current selection |
| <a id="m1-estate-shrink-implementation-plan"></a>[M1 Estate Shrink Implementation Plan](plans/2026-07-29-m1-estate-shrink-component-plan.md) | Plan or decision record; check current selection |
| <a id="provider-at-least-once-recovery-component-plan"></a>[Provider At-Least-Once Recovery Component Plan](plans/2026-07-30-provider-at-least-once-recovery-component-plan.md) | Plan or decision record; check current selection |
| <a id="provider-attempt-allocator-simplification-component-plan"></a>[Provider Attempt Allocator Simplification Component Plan](plans/2026-07-30-provider-attempt-allocator-simplification-component-plan.md) | Plan or decision record; check current selection |
| <a id="adjudication-rerun-recovery-component-plan"></a>[Adjudication Rerun Recovery Component Plan](plans/2026-07-30-adjudication-rerun-recovery-component-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-compiler-session-state-implementation-plan"></a>[Workflow Lisp Compiler Session State Implementation Plan](plans/2026-07-27-workflow-lisp-compiler-session-state-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="orc-effectiveness-lean-pilot-design"></a>[`.orc` Effectiveness Lean Pilot Design](superpowers/specs/2026-07-26-orc-effectiveness-lean-pilot-design.md) | Historical study design; preserve original conditions |
| <a id="lean-pilot-forensics-and-post-e2-study-inputs"></a>[Lean Pilot Forensics And Post-E2 Study Inputs](reports/2026-08-01-lean-pilot-forensics-and-e2-study-inputs.md) | Captured evidence; not a behavioral contract |
| <a id="orc-effectiveness-comparison-harness"></a>[Orc Effectiveness Comparison Harness](design/orc_effectiveness_comparison_harness.md) | Component contract or target; check admitted scope |
| <a id="task-difficulty-calibration"></a>[Task-Difficulty Calibration](reports/2026-10-14-task-difficulty-calibration.md) | Captured evidence; not a behavioral contract |
| <a id="calibration-continuation-rung-1s-third-sample"></a>[Calibration Continuation: Rung 1's Third Sample](reports/2026-10-15-calibration-continuation.md) | Captured evidence; not a behavioral contract |
| <a id="e-b2-historical-not-calibration-qualified"></a>[E-B2: Historical Workflow Comparison And Calibration Limits](reports/2026-10-15-calibrated-orc-versus-single-call.md) | Captured evidence; not a behavioral contract |
| <a id="e-b3-orc-versus-single-call-rung1"></a>[E-B3: Workflows Versus A Single Call On Calibration Rung 1 (claims not evaluated)](reports/2026-10-16-eb3-orc-versus-single-call-rung1.md) | Captured evidence; not a behavioral contract |
| <a id="effectiveness-harness-and-experiments-plan"></a>[Effectiveness Harness And Experiments Plan](plans/2026-10-14-effectiveness-harness-and-experiments-plan.md) | Plan or decision record; check current selection |
| <a id="orc-research-charter"></a>[ORC Research Charter](plans/2026-09-08-orc-research-charter.md) | Plan or decision record; check current selection |
| <a id="orc-structural-search-roadmap"></a>[ORC Structural Search Roadmap (R3 Implementation Sequence)](plans/2026-10-18-orc-structural-search-roadmap.md) | Plan/decision record; closed 2026-11-11 by owner decision: Phases 0–1 have measure-free readouts, the C1 apparatus is built offline, Phases 2–5 are not selected and no spend is authorized; reopening needs a new owner selection and the recorded gates |
| <a id="orc-usable-pipelines-then-evolution-roadmap"></a>[ORC Roadmap: Usable Pipelines First, Then Program Evolution](plans/2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md) | Current roadmap; selected 2026-11-11 by owner approval. Owns order, gates and dispositions; authorizes no provider spend by itself. Its "Routing and records" section lists each phase plan and its state |
| [Roadmap Phase 0: Records And Baseline Plan](plans/2026-11-11-roadmap-phase-0-records-and-baseline-plan.md) | Implementation plan; executed 2026-11-11 (records, dispositions, housekeeping and the test baseline) |
| [Test Baseline And Suite Runtime, 2026-11-11](reports/2026-11-11-test-baseline.md) | Captured evidence: the launch recipe, the failing ids later phases gate against, the load-sensitive tests, and the suite runtime before and after (51 minutes to 8) |
| [Seed-Set Calibration Plan](plans/2026-11-11-seed-set-calibration-plan.md) | Experiment plan (owner direction 2026-11-11): calibrate a small task set and a blind judge, then select two to four simple workflows (under 50 lines each) as seeds for a search over programs. Smoke and calibration spend authorized. The third smoke passed all its checks on 2026-11-23 (the first stopped on an isolation incident, the second failed its check on scanner false positives), and the ladder probe drew the 20 calibration tasks. The calibration tranche, restarted on 2026-11-26 under a 2,400 s call limit, ended in a stop the same day: no judge passed its gate and the stronger arm's advantage was not observed, so the study has no quality figure and no seed (calibration priced USD 10.6495). What follows is the owner's choice among the options of the [proposal](plans/2026-11-26-seed-set-calibration-v2-proposal.md); seed evaluation not authorized. The kit's entry point is its [README](../experiments/seed_set/README.md): how a tranche is run again after a stop, how scan hits are adjudicated, the credential route and the limit of the anchors' record |
| [`gpt-6-luna` Third Tier Plan](plans/2026-11-23-gpt-6-luna-third-tier-plan.md) | Experiment plan (owner directive 2026-11-23): what makes `gpt-6-luna`, run by the Codex CLI on the ChatGPT subscription login, a runnable third model tier in the seed-set kit beside Haiku and Sonnet. The route's first tasks (price row, CLI pin, login copy, reading and auditing a Codex call) are built and reviewed; the model tables and the paid smoke are not, so no Luna unit can run yet. No spend; Luna enters after the seed-set calibration. |
| [Google Antigravity (`agy`) Provider Backend Plan](plans/2026-11-24-google-antigravity-provider-backend-plan.md) | Plan and record; executed 2026-11-24. Built-in `agy` and `agy_metered` provider templates, the `agy_stream_json_stdout` codec and usage reader, and the credential-variable rule; [Providers](../specs/providers.md#metered-templates-and-usage) owns the contract. Not built: Gemini price rows, a native-store adapter (so no agent turns), interactive sessions |
| [Seed Evaluation Apparatus Plan](plans/2026-11-25-seed-evaluation-apparatus-plan.md) | Implementation plan, zero spend: the offline apparatus for Step 3 and Step 4 of the seed-set study (tasks, open decisions, hazards). The seed-set plan stays the authority and the spend is not authorized. Read it when building or reviewing the seed evaluation's tranche, pools, selection or readout. |
| [Seed-Set Calibration: What Next After The Stop](plans/2026-11-26-seed-set-calibration-v2-proposal.md) | Proposal for the owner, zero spend, nothing started: why the 2026-11-26 calibration stopped (no judge passed; the Sonnet arm shows no advantage over Haiku on these tasks), four options with priced costs, a recommendation and the decisions owed. The seed-set plan stays the authority. Decided 2026-11-30: Option 3 behind an arm-separation probe, Option 1 as the exit (its section 6); no spend is open yet. |
| [Seed-Set Study 2 Plan](plans/2026-11-30-seed-set-study-2-plan.md) | Experiment plan, zero spend, nothing built: the second seed-set study (the proposal's Option 3). The zero-spend build (two apparatus fixes, V2 and within-task V4, one hidden node per test function, a hand fitness audit with statements naming every checked behaviour, 20 check-withheld T3 and T4 tasks, the network reach of fix commits), the paired arm-separation probe on 16 tasks with its frozen margin, then the smoke and calibration, its proposed experiment-rule paragraph and its ledger; revised after its independent review (rulings R1 to R10). No spend is approved yet. |
| [Roadmap Phase 1: First Hour And Long Run Plan](plans/2026-11-11-roadmap-phase-1-first-hour-plan.md) | Implementation plan; executed 2026-11-11. Its ledger records the ten tasks, the exit test, the authoring check (six Haiku sessions, USD 0.07) and the gaps left for later |
| [Authoring Check Kit](../experiments/authoring_check/README.md) | Experiment kit for the roadmap Phase 1 authoring check (six `claude-haiku-5-5` sessions, owner-approved cap USD 12); spends only through its launcher with explicit authorization; nothing spent yet |
| [PQ-1c Kit](../experiments/pq1c/README.md) | Experiment kit for the Agent Sessions comparison of roadmap Phase 2 (four cells on `claude-haiku-5-5`, at most 20 paid calls). Run on 2026-11-12; its README holds the result, and the approval is used up. It spends only through its launcher with an explicit authorization and the frozen manifest hash from the Phase 2 plan's ledger; reports measure-free figures only. Not copy-safe guidance beyond the kit |
| [Roadmap Thread M: Zero-Spend Measurement Plan](plans/2026-11-11-roadmap-thread-m-zero-spend-measurement-plan.md) | Plan; reduced by the owner 2026-11-11. Step 0 (input snapshot and no-provider stubs) is done; the other items are not selected or replaced by the seed-set plan |
| [Low-Value Test Removal Plan](plans/2026-11-11-low-value-test-removal-plan.md) | Implementation plan; executed 2026-11-11 (3,134 tests removed; closed-campaign tests made opt-in) |
| [Dashboard Migration To Evaluated Runs Plan](plans/2026-11-11-dashboard-evaluated-runs-migration-plan.md) | Implementation plan (owner decision 2026-11-11); executed 2026-11-12. The dashboard and `report` read evaluated runs only and refuse retired runs; about 11,500 production lines deleted, plus attempt, timing, failed-effect and attempt-file views and a `Host` check |
| [Roadmap Phase 2: Qualification, Metering And Stable Names Plan](plans/2026-11-11-roadmap-phase-2-qualification-metering-names-plan.md) | Implementation plan; accepted 2026-11-11, in execution. Four lanes: public kill and resume tests for parallel map, a `usage.json` per provider attempt with a spend cap and token figures in `report`, generated step names that survive an insertion, and the kit for the Agent Sessions comparison. Not copy-safe guidance; its budget request is not approved |
| [Roadmap Phase 3a: Script-Fix Retry Plan](plans/2026-11-11-roadmap-phase-3a-script-fix-retry-plan.md) | Implementation plan; implemented. After a command step fails without touching its own script, plain `resume` retries with the fixed script; other cases need `resume --accept-changes`. Evaluated execution (§8.1) and `specs/cli.md` own the behavior; the plan keeps the order of work, the tests and its ledger |
| [Roadmap Phase 3b: Edited-Program Resume Plan](plans/2026-11-12-roadmap-phase-3b-edited-program-resume-plan.md) | Implementation plan; implemented (T1 to T8, 2026-11-13), then stopped by owner decision 13. `resume RUN_ID --accept-changes=plan-<token>` continues a run under an edited program. Evaluated execution (C10) and `specs/cli.md` own the behavior; the plan keeps the order of work, the tests and its ledger, including what stays open |
| [Lane D Stages 1 And 2: Dead Executors, `StateManager` Methods And CLI Vestiges](plans/2026-11-11-lane-d-dead-executors-and-state-manager-plan.md) | Implementation plan; executed 2026-11-12 except Task 5, on hold. Deletes the trial, adjudication, provider-peer-group and provider-supervision executors with their commands and tests and the `trial` source form, then uncalled `StateManager` methods and CLI helpers. The two live-provider source forms stay (owner decision 9). Not copy-safe guidance; `specs/` describe the checkout until each task lands |
| [Lane D Stage 3: Delete The Old IR Stack](plans/2026-11-12-lane-d-stage-3-old-ir-stack-plan.md) | Implementation plan; executed 2026-11-12. Deletes the bundle-era intermediate representations under `orchestrator/workflow/` (about 12,600 lines) after moving the nine names live code still uses. Not copy-safe guidance; `specs/` and the code describe the checkout until each task lands |
| [Lane D Stage 4: One Target](plans/2026-11-12-lane-d-stage-4-one-target-plan.md) | Implementation plan; accepted 2026-11-12, done. Target 2.40 is the one admitted source target: the refused forms are deleted, the recorded resume fixtures re-recorded, the sources swept and the cut made; a run recorded at 2.35-2.39 is read-only and is finished with the tag `v0.2.1`. Its Final Figures section and ledger hold the measured result |
| [Surface Coherence](design/workflow_lisp_surface_coherence.md) | Accepted design (Lane D stage 5): one rule each for where an effect may be written, the iteration forms and how callables are called. The callables, map-body, loop-binder and effects-in-fields changes are on `main` (effects in fields narrower than first accepted). The [frontend specification](design/workflow_lisp_frontend_specification.md) describes what compiles today |
| [Staged-Workflow Authoring](design/workflow_lisp_staged_workflow_authoring.md) and its [plan](plans/2026-11-13-staged-workflow-authoring-revisions-plan.md) | Historical design and executed plan (Lane D stage 6): a timeout as a name, a typed list literal, three list operators, prompts as values and roles with `std/ask` are on `main`; the rules are in the [frontend specification](design/workflow_lisp_frontend_specification.md) (§7.8, §8.7.1, §10.2, §10.3, §22.4); the REPL and source-site inspection are not updated for prompt values, and the language server in part ([matrix row](capability_status_matrix.md#prompt-values-in-tools)) |
| [Design Corpus Consolidation Plan](plans/2026-11-13-workflow-lisp-design-corpus-consolidation-plan.md) | Documentation plan; accepted 2026-11-13, in execution. Its [rule ledger](reports/2026-11-13-design-corpus-rule-ledger.md) records where each retired design's rules went |
| [Long-Horizon Task Family And Staged Seed Plan](plans/2026-11-13-long-horizon-task-family-and-seed-plan.md) | Experiment plan (roadmap Phase 5b); third revision accepted 2026-11-13 for the subscription-only credential. The live probe ran on 2026-11-17 (3 requests, priced USD 0.0017). The effort ladder (`AGENTS.md`, experiment rules) runs the 15 tasks that qualify unchanged; a pilot precedes it and needs its own recorded approval. The [kit's README](../experiments/long_horizon_tasks/README.md) says how it is operated: the preconditions and who owns each, the run order, the stops and how each is lifted, and what the readout's classes mean. Evidence: [benchmark survey and feasibility report](reports/2026-11-13-long-horizon-benchmark-survey-and-feasibility.md); a second source is assessed in the [MLE-bench subset feasibility report](reports/2026-11-13-mle-bench-subset-feasibility.md) |
| [MLE-bench Task Family Plan](plans/2026-11-15-mle-bench-family-plan.md) | Experiment plan (roadmap Phase 5b, steps 10 to 12); written 2026-11-15 and revised the same day after an independent review; accepted for its Tasks 1 to 9, which are built and reviewed with Task 10a (the download script): the kit and the wrapper around the long-horizon launcher, the fixture on containers and the zero-spend rehearsal of the screen on containers; revised 2026-11-29 for the machine's GPU, an RTX 5080 with 16 GB. Tasks 10 to 16 wait for the owner's actions; nothing spent and nothing paid approved. A second long-horizon task family from single MLE-bench competitions: preparation, a two-stage screen of 39 to 78 attempts and the placement, through a small kit that wraps the long-horizon launcher unchanged. It owns the competition list, the success definition, the qualification check, the limits and its ledger, and lists the owner's actions. Evidence: the [MLE-bench subset feasibility report](reports/2026-11-13-mle-bench-subset-feasibility.md), a desk study |
| [Compiler And Runtime Defect Backlog Plan](plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md) | Implementation plan; accepted 2026-11-13 and cut by the owner to eight tasks. Every known defect, fixed or not, is a row of `tests/test_workflow_lisp_defect_backlog.py` |
| [Phase 6 Mutant Generator Plan](plans/2026-11-13-phase-6-mutant-generator-plan.md) | Implementation plan (roadmap Phase 6, readiness item R3); accepted 2026-11-13. Mechanical mutants of the seed workflows, a compile check, and how much of a finished run `resume` reuses after each kind of edit |
| [P2 Live Smoke Kit](../experiments/p2_smoke/README.md) | Experiment kit for the roadmap Phase 2 live smoke (parallel best-of-N, killed and resumed, on `claude-haiku-5-5`). Ran once on 2026-11-13; the tranche is used up; the result is in the Phase 2 plan's ledger |
| [Project Audit Working Notes, 2026-11-11](reports/2026-11-11-project-audit/README.md) | Captured evidence: four independent audit slices (core, roadmaps, research, authoring) at `bb63b03b`; not a contract; scratch paths inside are not durable |
| [Roadmap Reviews, 2026-11-11](reports/2026-11-11-roadmap-review/README.md) | Captured evidence: five independent reviews of roadmap revision 1 (`87c9325c`), answered by revision 2 (`e6ae6cf4`); not a contract |
| [What The Experiments Established, July–October 2026](reports/2026-11-11-what-the-experiments-established.md) | Captured evidence: one row per provider-spending experiment, established and not-established lists, sources for the resume retrospective; each cited report owns its numbers |
| [Adversarial DAQ Study: Record](../experiments/adversarial_daq/RECORD.md) | Captured result (2026-10-23): ORC vs LangGraph or strict Python builder/skeptic search, INCONCLUSIVE, no ORC advantage; lists committed and excluded files |
| [ORC Structural Search Phase 0 Offline Apparatus Implementation Plan](plans/2026-10-18-orc-structural-search-phase0-offline-plan.md) | Implementation plan; executed (offline, scripted providers) |
| [ORC Structural Search Live Phase 0 Gates And Phase 1 Implementation Plan](plans/2026-10-18-orc-structural-search-live-phase1-plan.md) | Implementation plan; live Phase 0 gates and Phase 1; run ([report](reports/2026-10-18-orc-structural-search-phase1.md)) |
| [ORC Structural Search Phase 2 (I2 And Adaptive Search) Implementation Plan](plans/2026-10-18-orc-structural-search-phase2-plan.md) | Implementation plan; mode 2, I2 episodes and validation split built offline (scripted providers); not selected by the Phase 1 decision; live runs need a new owner selection and budget approval |
| [ORC Structural Search Three-Arm Compile-Only Readout Implementation Plan](plans/2026-10-19-orc-structural-search-three-arm-readout-plan.md) | Implementation plan; executed 2026-10-19 (I1, I2, I3; measure-free, judge stage not run under the calibration rule; [report section](reports/2026-10-18-orc-structural-search-phase1.md#three-arm-readout)) |
| [ORC Structural Search Stage C1: Cumulative Whole-Program Campaign Pilot Implementation Plan](plans/2026-10-19-orc-structural-search-cumulative-pilot-plan.md) | Implementation plan; offline Tasks 1–7 implemented and verified; live Tasks 8–13 retain separate owner gates; the [functional task-difficulty plan](plans/2026-10-22-functional-calibration-plan.md) owns the selected weak/strong pilot; artificial-control checks do not establish task difficulty |
| [ORC Structural Search: The `module` Condition (Rewrite, Compile, Repair)](plans/2026-10-19-orc-structural-search-module-rewrite-plan.md) | Maintained module decision and live-selection gates; revised apparatus delivered offline, with fresh evidence in the active implementation plan; no live study or budget selected |
| [ORC Structural Search `module` Condition Implementation Plan](plans/2026-10-19-orc-structural-search-module-condition-implementation-plan.md) | Offline delivery/verification record including reviewed main-integration policy-set/five-class and cache-write corrections; scripted providers only, no live arm |
| [ORC Structural Search Measurement Calibration Implementation Plan](plans/2026-10-19-orc-structural-search-measurement-plan.md) | Measurement selection and coordination ledger; LS10 closed at Luna4/Sol low2, gap −2, not qualified, five new/73 overall starts; LS11 selects two fresh Sol-high generations and one judge with both Luna captures reused, cap76 |
| [Simple Evaluation Implementation Plan](plans/2026-10-22-simple-evaluation-plan.md) | Offline evaluator delivery and verification: independent rubric components and three-control mean separation; historical AT failure unchanged; artificial-control checks do not qualify task difficulty |
| [Luna Effort Task-Difficulty Calibration](plans/2026-10-22-simple-evaluation-calibration-plan.md) | Completed execution record; LH failed both separation rules, with original rubric and all observations preserved; no new launch authorization |
| [Functional Task-Difficulty Calibration](plans/2026-10-22-functional-calibration-plan.md) | Functional protocol and historical decisions; LS10 command-only PRR failed qualification; current continuation is the Sol-high LS11 successor, with earlier criteria and scores preserved |
| [Functional Calibration: In-Place Failed-Call Recovery](plans/2026-10-23-functional-calibration-inplace-failure-plan.md) | LS6 implementation and incident record: reviewed historical task packages and preflight; stopped after seven starts/50 overall on three undeclared nested Sol CLI roots; two Luna captures preserved, no PRR/judging or quality result; continuation belongs to the single-call recovery plan |
| [Functional Calibration: Single-Call Enforcement And Recovery](plans/2026-10-23-functional-calibration-single-call-recovery-plan.md) | LS7 correction and incident record: guard verified; stopped after six new starts/56 overall when a PRR attempt copied an unmasked historical implementation; four RPI captures valid and unscored, both PRR attempts incomplete, no judges; continuation belongs to the filesystem isolation plan |
| [Functional Calibration: Filesystem Isolation And LS8 Recovery](plans/2026-10-23-functional-calibration-filesystem-isolation-plan.md) | Completed isolation implementation and LS8 execution record: eight fresh generations and two judges, 66 total starts; raw ratings preserved, RPI judge brief contradicts its solver contract, no task qualification; continuation belongs to shared-contract LS9 |
| [Functional Calibration: Shared-Contract Rejudging](plans/2026-10-23-functional-calibration-shared-contract-rejudging-plan.md) | Completed LS9 reassessment: two full-contract Sol-high judgments of eight unchanged LS8 captures, 68 overall starts; neither task qualified; subsequent LS10 closure and LS11 selection are linked separately |
| [Functional Calibration: Command-Only Recovery](plans/2026-10-23-functional-calibration-command-recovery-plan.md) | Completed LS10 record: Luna 4/4 versus Sol low 2/2, gap −2, not qualified, five new/73 overall starts; capture/admission history preserved; successor selection belongs to LS11 |
| [Functional Calibration: Sol-High Successor](plans/2026-10-23-functional-calibration-sol-high-plan.md) | Completed LS11: selected PRR task-difficulty criterion passed, Sol high 6.5/Luna 3, gap 3.5, three-new/76-overall; unchanged Luna solutions rejudged 3/3 versus historical LS10 4/4; no new study or broader qualification selected |
| [PRR Direct Versus ORC Pilot](plans/2026-10-23-prr-direct-orc-pilot-plan.md) | Closed INCOMPLETE: evaluator PASS, two direct deliveries, integrity stop before either ORC attempt and no final judge. Four new/80 overall starts; no comparative outcome or continuation launch; bounded correction verified offline |
| [PRR Direct Versus ORC Pilot: Closed Incomplete](reports/2026-10-24-prr-direct-orc-pilot.md) | Captured preparation/evaluator PASS and incomplete comparison: two of four author attempts completed, bound private-config mismatch stopped ORC dispatch; four new/80 overall starts, all consumption retained and no arm-quality claim |
| [PRR Pilot: Natural-Control Preflight](reports/2026-10-23-prr-pilot-control-preflight.md) | Captured independent checks: both selected patches recovered the command and passed tested authority refusals; the differential fixture failure contradicted permitted skipped-row persistence. Control order inconclusive; zero new starts, historical total 76; no ORC comparison |
| [LS11: Sol-High Command-Recovery Calibration](reports/2026-10-23-luna-sol-high-command-recovery-calibration.md) | Captured LS11 PASS: Sol high 7/6 versus reused Luna 3/3, mean 6.5 versus 3 and gap 3.5; three-new/76-overall accounting, reassessment/chronology/native-default limits and all separate scientific gates preserved |
| [LS10: Command-Recovery Difficulty Calibration](reports/2026-10-23-luna-sol-command-recovery-calibration.md) | Captured result: Luna4/Sol low2, gap −2, failed original predicates and five-new/73-overall accounting; mechanics/default limitations and original execution incidents preserved; no broader qualification |
| [LS9: Shared-Contract Reassessment Of LS8](reports/2026-10-23-luna-sol-shared-contract-calibration.md) | Captured corrected judgments: RPI Luna/Sol means 4/5.5 and PRR 3.5/2; neither qualifies; eight unchanged solutions, two new judges and 68 overall starts; no evaluator, ORC or Pareto claim |
| [LS8: Luna/Sol Functional Calibration With Filesystem Isolation](reports/2026-10-23-luna-sol-filesystem-isolation-calibration.md) | Captured LS8 evidence: recorded RPI means 3.5/5.5 and PRR 3.5/0, no qualification; confirmed RPI briefing contradiction prevents a reliable difficulty inference; original ratings and ten-call accounting preserved |
| [Luna High / Sol Low Functional Calibration: Both Tasks Exceed The Target](reports/2026-10-23-luna-sol-functional-calibration.md) | Captured LS5 evidence: Luna/Sol means RPI 4/6 and PRR 3.5/6; gaps pass, strict upper target fails on both; 43 total starts, three fresh LS5 calls and seven carried observations; no ORC benefit or task qualification claim |
| [Luna Low/High Task-Difficulty Calibration Results](reports/2026-10-22-luna-effort-task-difficulty-calibration.md) | Captured LH evidence: means 6/5 and 4.5/4, negative high-minus-low gaps; valid integrity, coarse additive-rubric limitation, no qualification or ORC-benefit claim |
| [Natural Task-Difficulty Pilot: Isolation Incident](reports/2026-10-22-natural-task-difficulty-calibration.md) | Captured evidence: two interrupted Luna roots and four forbidden Claude/Fable probes; six starts count against the original ten-session cap; no accepted quality observations |
| [Natural Task-Difficulty Recovery: RPI Gap Fails, PRR Judge Excluded](reports/2026-10-22-natural-task-difficulty-recovery.md) | Captured TD2 evidence: RPI gap −1.5 with environment uncertainty; PRR judge excluded for sandbox-induced deletions; all 16 authorized starts spent, no two-task qualification; proper environment fix verified offline |
| [ORC Structural Search Measurement Calibration: Step A](reports/2026-10-19-orc-structural-search-measurement-calibration.md) | Captured calibration evidence; A failed the frozen RPI spread rule, PRR passed; 8 calls with complete receipts; no ORC benefit claim |
| [ORC Structural Search Measurement Calibration: Interrupted Terra-Only AT](reports/2026-10-20-orc-structural-search-measurement-at.md) | Captured interrupted calibration evidence; RPI passed both frozen batches, PRR committed none after two native-agent control incidents; four CLI plus six native child sessions exhausted cap10, all Terra high; combined calibration OPEN and total cost unavailable; no ORC benefit claim |
| [ORC Structural Search Measurement Calibration: Completed Terra-Only AT](reports/2026-10-20-orc-structural-search-measurement-at-completion.md) | Captured final evidence; all four pairs complete, RPI passes and PRR fails P2 in one batch; 12/20 sessions, all Terra high; two continuation sessions without new children; observed list-price cost ≥USD4.3461492, complete total unavailable; no ORC benefit claim |
| <a id="orc-structural-search-phase1"></a>[ORC Structural Search Phase 1: Catalog And Unguided I1 Sampling On Family (a)](reports/2026-10-18-orc-structural-search-phase1.md) | Captured evidence; not a behavioral contract |
| [Source-Site Inspection Feasibility And Manifest Implementation Plan](plans/2026-10-18-source-site-inspection-feasibility-plan.md) | Implementation plan; executed (offline, scripted providers) |
| <a id="workflow-lisp-source-site-inspection"></a>[Workflow Lisp Source-Site Inspection](design/workflow_lisp_source_site_inspection.md) | Component contract or target; Partial: implemented offline (scripted providers); unselected for live use; not copy-safe |
| <a id="orc-structural-search-driver"></a>[ORC Structural Search Driver](design/orc_structural_search_driver.md) | Component contract or target; Partial apparatus implemented offline; mode-2 helpers historical and fresh adaptive launch unsupported; live Phase 1 measure-free; measurement plan owns final Terra-only AT failure (PRR P2), with gate 2 FAIL_NOT_QUALIFIED and gate 3 unmeasured; no live Phase 2/module selection; not copy-safe |
| <a id="orc-structural-search-cumulative-campaigns"></a>[ORC Structural Search Cumulative Campaigns](design/orc_structural_search_cumulative_campaigns.md) | Component contract or target; Partial: Stage C1 implemented offline; no live campaign or accepted measure; criterion-selected calibration follows the harness contract; Stage C2 fragment evidence remains unselected |
| <a id="orc-programmability-composition-and-improvement"></a>[ORC Programmability, Composition, And Improvement](design/orc_reuse_introspection_search_experiment.md) | Component contract or target; check admitted scope |
| <a id="orc-session-patterns-and-research-inputs"></a>[ORC Session Patterns And Research Inputs](reports/2026-09-08-orc-session-patterns.md) | Captured evidence; not a behavioral contract |
| <a id="workflow-lisp-evolution-follow-on-roadmap"></a>[Workflow Lisp Evolution Follow-On Roadmap](plans/2026-07-22-workflow-lisp-evolution-follow-on-roadmap.md) | Axis lifecycle current; workstream ledger closed 2026-11-11 by the current roadmap |
| <a id="e0-canonical-direct-control-component-plan"></a>[E0 Canonical Direct-Control Component Plan](plans/2026-07-31-workflow-lisp-e0-direct-control-component-plan.md) | Plan or decision record; check current selection |
| <a id="e1-run-ref-component-plan"></a>[E1 `run-ref` Component Plan](plans/2026-07-31-workflow-lisp-e1-run-ref-component-plan.md) | Plan or decision record; check current selection |
| <a id="e2-trial-component-plan"></a>[E2 `trial` Component Plan](plans/2026-08-01-workflow-lisp-e2-trial-component-plan.md) | Plan or decision record; check current selection |
| <a id="es-first-effectiveness-study-component-plan"></a>[ES First Effectiveness Study Component Plan](plans/2026-08-02-workflow-lisp-es-first-effectiveness-study-component-plan.md) | Plan or decision record; check current selection |
| <a id="es-task-5-study-controller-execution-plan"></a>[ES Task 5 Study Controller Execution Plan](plans/2026-08-03-es-task5-study-controller-execution-plan.md) | Plan or decision record; check current selection |
| <a id="es-f1-large-scope-pre-run-refreeze-plan"></a>[ES F1 Large-Scope Pre-Run Refreeze Plan](plans/2026-08-03-es-f1-large-scope-refreeze-execution-plan.md) | Plan or decision record; check current selection |
| <a id="lsp-frontend-prerequisites-p-series-roadmap"></a>[LSP Frontend Prerequisites P-Series Roadmap](plans/2026-07-30-lsp-frontend-prerequisites-p-series-roadmap.md) | Closed 2026-11-11 by the current roadmap; historical record |
| <a id="workflow-lisp-recursion-rec-series-roadmap"></a>[Workflow Lisp Recursion REC-Series Roadmap](plans/2026-08-01-workflow-lisp-recursion-rec-series-roadmap.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server-l6-utility-roadmap"></a>[Workflow Lisp Language Server L6 Utility Roadmap](plans/2026-07-31-workflow-lisp-language-server-l6-utility-roadmap.md) | Closed 2026-11-11 by the current roadmap; historical record |
| [Language Server: Utility In Neovim](plans/2026-11-30-lsp-nvim-utility-plan.md) | Implementation plan (owner goal 2026-11-30), selected: a probe of what definition and hover answer on real files; slice A moves the Neovim lines into `editors/nvim` with the CLI's discovery of manifests and source roots, slice B adds find-references, slice C answers export names, own names, fields, fill and argument keywords and variant members; decisions, what is not selected and ledger |
| [Language Server: Highlighting Of The Whole Language](plans/2026-11-30-lsp-whole-language-highlighting-plan.md) | Implementation plan (owner request 2026-11-30); its first two slices (S1, the generated Vim syntax file; S2, semantic tokens for names) are built and the third (S3) is not selected: what a reader of an `.orc` file tells apart and which layer colours it; a Vim syntax file generated from the form registry for the lexical layer, semantic tokens for names; slices, literal token rows, the owner's editor lines, owner questions and ledger. Rules in the [language-server design](design/workflow_lisp_language_server.md#highlighting) |
| [Language Server: Highlighting Of Prompt Definitions And References](plans/2026-11-29-lsp-prompt-highlighting-plan.md) | Implementation plan (owner request 2026-11-29), built: semantic tokens for prompt names and `Prompt[T]` parameters from the compiler's retained nodes; design, tests, owner questions and ledger |
| [Language Server: Go-To-Definition Coverage](plans/2026-11-29-lsp-go-to-definition-coverage-plan.md) | Implementation plan (owner report 2026-11-29, "go to definition doesnt work"), built: why each kind of name answered nothing; go-to-definition for prompts passed as arguments, type names, local names and imports; unsaved buffers; owner questions and ledger |
| [Language Server: Hover](plans/2026-11-29-lsp-hover-plan.md) | Implementation plan (owner request 2026-11-29, "implement hover"); its first two slices are built and the third (fill and argument keywords) is not selected: what hover shows for each kind of name and where the fact comes from; a first slice from the navigation index, a second that records expression types during typecheck; measurements, owner questions and ledger. Rules in the [language-server design](design/workflow_lisp_language_server.md#hover) |
| [OMP Providers And Native Continuation](design/omp_provider_and_native_continuation.md) | Current retained contract; upgrade procedure in the runbook |
| [Workflow Lisp Provider Call Policy](design/workflow_lisp_provider_call_policy.md) | Current component contract; provider choice, defaults and registry binding |
| [Provider Calls From An Existing Session](design/provider_call_fork_session.md) and its [plan](plans/2026-11-29-provider-session-context-plan.md) | Design and executed plan, 2026-11-29: implemented, reviewed, probed against the three CLIs and on `main`; [Providers](../specs/providers.md#provider-calls-from-an-existing-session) owns the contract. `:fork-session` on `provider-result` forks a Claude or Codex session by id without modifying it; `:continue-session` appends an agy call by explicit opt-in, never twice. Agents from a session are left to a second slice |
| [Two-Turn Contract Delivery](design/provider_two_turn_contract_delivery.md) and its [plan](plans/2026-11-29-two-turn-contract-delivery-plan.md) | Design and executed plan, 2026-11-29: implemented, reviewed, probed against the three CLIs (2026-11-30) and on `main`; [Providers](../specs/providers.md#two-turn-contract-delivery) owns the contract. `:delivery :two-turn` on `provider-result` sends the task in a fresh non-interactive launch and the output contract, then one correction, in launches that resume the same session; an ordinary provider call, admitted wherever a composed call is, for templates with session support (the unrestricted Claude, Codex and agy templates); no interactive client |
| [Run Visibility For The Operator](design/run_operator_visibility.md) and its [plan](plans/2026-11-29-run-operator-visibility-plan.md) | Design and plan in execution (roadmap owner decision 20). Built: process ownership and interrupts, the refusal of `resume` and `invalidate` beside a surviving attempt process, live attempt files with the readable `activity.txt` stream, readable rows in `report` and the dashboard, usage recorded by default for every call of a built-in name, launch defaults and messages, the restyled dashboard; `specs/` own what is built, the guides are [Watch a running run](workflow_monitoring.md#watch-a-running-run) and [Interrupt a run](runtime_execution_lifecycle.md#interrupt-a-run), and the [capability matrix](capability_status_matrix.md#run-visibility) has the status per contract. Not built: the stall signal; the records tranche is partly done |
| [Dashboard: The Workflow Source On The Run Page](plans/2026-11-30-dashboard-source-tab-plan.md) | Implementation plan (owner request 2026-11-30), selected: a Source tab on the run page showing the `.orc` file of the selected step, coloured, with the step's form marked and scrolled into view and each effect site's form linking to its step; no script; what is read and how it is confined; tasks and ledger |
| [A Chat Tab On The Run Page](design/dashboard_chat.md) and its [plan](plans/2026-11-29-dashboard-chat-plan.md) | Design and plan, 2026-11-29 (owner request); level 1 is built (the tab shows why a call cannot be messaged and the commands to follow, attach to or continue it), the rest is not. A Chat tab on the dashboard's run page: commands to copy, then a message box for a live Claude call launched with its input open (`run --chat`, `orchestrator message`, `dashboard --write`), and a link to a terminal in the browser for an ended call's continued conversation (`dashboard --terminal`, with `ttyd` and tmux; decided by the owner on 2026-11-30, designed and planned, not built). A live call has no terminal in the browser; every live check but the first is unapproved |
| <a id="omp-integration-design-and-roadmap-extension"></a>[OMP Integration Design And Roadmap Extension](plans/2026-08-14-omp-integration-design-and-roadmap.md) | Historical delivery record; current contract linked above |
| <a id="omp-pin-upgrade-runbook"></a>[OMP Pin Upgrade Runbook](omp_upgrade_runbook.md) | Guide or reference; prerequisites and limits at destination |
| <a id="procedure-first-reuse-contract"></a>[Procedure-First Reuse Contract](design/workflow_lisp_procedure_first_reuse_contract.md) | Component contract or target; check admitted scope |
| <a id="procedure-migration-identity-compatibility"></a>[Procedure-Migration Identity Compatibility](design/workflow_lisp_procedure_migration_identity_compatibility.md) | Durable identity contract; migration machinery/evidence historical |
| <a id="procedure-migration-identity-compatibility-prerequisites-plan"></a>[Procedure-Migration Identity Compatibility Prerequisites Plan](plans/2026-07-13-procedure-migration-identity-compatibility-plan.md) | Plan or decision record; check current selection |
| <a id="tracked-plan-procedure-first-pilot"></a>[Tracked-Plan Procedure-First Pilot](plans/2026-07-13-procedure-first-pilot-plan.md) | Plan or decision record; check current selection |
| <a id="procedure-identity-store-match-scoped-counts-plan"></a>[Procedure Identity Store Match-Scoped Counts Plan](plans/2026-07-14-procedure-identity-store-match-scoped-counts-plan.md) | Plan or decision record; check current selection |
| <a id="resume-projection-integrity-hardening-design-and-planning-plan"></a>[Resume Projection Integrity Hardening Design And Planning Plan](plans/2026-07-13-resume-projection-integrity-hardening-design-plan.md) | Plan or decision record; check current selection |
| <a id="resume-projection-integrity-hardening-design"></a>[Resume Projection Integrity Hardening Design](design/resume_projection_integrity_hardening.md) | Historical design; current owner linked at destination |
| <a id="resume-projection-integrity-hardening-implementation-plan"></a>[Resume Projection Integrity Hardening Implementation Plan](plans/2026-07-13-resume-projection-integrity-hardening-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="procedure-first-migration-waves-implementation-plan"></a>[Procedure-First Migration Waves Implementation Plan](plans/2026-07-13-procedure-first-migration-waves-plan.md) | Plan or decision record; check current selection |
| <a id="user-facing-yaml-retirement-program"></a>[User-Facing YAML Retirement Program](plans/2026-07-07-yaml-retirement-program.md) | Plan or decision record; check current selection |
| <a id="yaml-retirement-task-2-commit-lineage-restart-design"></a>[YAML-Retirement Task 2 Commit-Lineage Restart Design](plans/2026-07-22-yaml-retirement-task-2-commit-lineage-restart-design.md) | Plan or decision record; check current selection |
| <a id="yaml-retirement-task-2-commit-lineage-restart-implementation-plan"></a>[YAML-Retirement Task 2 Commit-Lineage Restart Implementation Plan](plans/2026-07-22-yaml-retirement-task-2-commit-lineage-restart-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="yaml-to-workflow-lisp-gap-list"></a>[YAML-to-Workflow-Lisp Gap List](workflow_yaml_orc_gap_list.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-lisp-provider-prompt-dependencies"></a>[Workflow Lisp Provider Prompt Dependencies](design/workflow_lisp_provider_prompt_dependencies.md) | Current component contract; delivery history linked by owner |
| <a id="yaml-deprecation-surface-design"></a>[YAML Deprecation Surface Design](plans/2026-07-17-yaml-deprecation-surface-design.md) | Plan or decision record; check current selection |
| <a id="tracked-design-phase-identity-retirement-plan"></a>[Tracked-Design Phase Identity-Retirement Plan](plans/2026-07-16-tracked-design-phase-identity-retirement-plan.md) | Plan or decision record; check current selection |
| <a id="stack-implementation-phase-identity-retirement-plan"></a>[Stack Implementation Phase Identity-Retirement Plan](plans/2026-07-16-design-plan-impl-implementation-phase-identity-retirement-plan.md) | Plan or decision record; check current selection |
| <a id="same-file-build-checks-identity-retirement-decision"></a>[Same-File Build-Checks Identity-Retirement Decision](plans/2026-07-16-same-file-build-checks-identity-retirement-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-exported-workflow-retention-decision"></a>[Design Delta Exported-Workflow Retention Decision](plans/2026-07-16-design-delta-exported-workflow-retention-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-finalizer-projection-checkpoint-retention-decision"></a>[Design Delta Finalizer-Projection Checkpoint-Retention Decision](plans/2026-07-16-design-delta-finalizer-projection-checkpoint-retention-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-blocked-recovery-lowering-retention-decision"></a>[Design Delta Blocked-Recovery Lowering-Retention Decision](plans/2026-07-16-design-delta-blocked-recovery-lowering-retention-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-phase-orchestration-retention-decision"></a>[Design Delta Phase-Orchestration Retention Decision](plans/2026-07-16-design-delta-phase-orchestration-retention-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-completed-finalization-lowering-retention-decision"></a>[Design Delta Completed-Finalization Lowering-Retention Decision](plans/2026-07-16-design-delta-completed-finalization-lowering-retention-plan.md) | Plan or decision record; check current selection |
| <a id="design-delta-drain-builder-checkpoint-retention-decision"></a>[Design Delta Drain-Builder Checkpoint-Retention Decision](plans/2026-07-16-design-delta-drain-builder-checkpoint-retention-plan.md) | Plan or decision record; check current selection |
| <a id="procedure-first-reuse-inventory"></a>[Procedure-First Reuse Inventory](plans/2026-07-13-procedure-first-reuse-inventory.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-autonomous-drain-work-instructions"></a>[Workflow Lisp Autonomous Drain Work Instructions](plans/LISP-FRONTEND-AUTONOMOUS-DRAIN/work_instructions.md) | Plan or decision record; check current selection |
| <a id="local-workflow-steering"></a>[Local Workflow Steering](steering.md) | Optional local input; empty content selects no work |
| <a id="verified-iteration-drain"></a>[Verified-Iteration Drain](design/verified_iteration_drain.md) | Component contract or target; check admitted scope |
| <a id="prompt-index"></a>[Prompt Index](../prompts/README.md) | Guide or reference; prerequisites and limits at destination |
| <a id="design-template"></a>[Design Template](templates/design_template.md) | Guide or reference; prerequisites and limits at destination |
| <a id="design-gap-architecture-template"></a>[Design Gap Architecture Template](templates/design_gap_implementation_architecture_template.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-language-design-principles"></a>[Workflow Language Design Principles](design/workflow_language_design_principles.md) | Component contract or target; check admitted scope |
| <a id="workflow-command-adapter-contract"></a>[Workflow Command Adapter Contract](design/workflow_command_adapter_contract.md) | Component contract or target; check admitted scope |
| [Frontend deduplication decisions](design/workflow_lisp_frontend_deduplication.md), [implementation plan](plans/2026-10-26-frontend-deduplication-plan.md) and [verification](reports/2026-10-26-frontend-deduplication-verification.md) | Incorporated authoring forms; current rules live in the frontend, command and host-input contracts; plan/report own delivery and evidence |
| <a id="workflow-lisp-mvp-comparison"></a>[Workflow Lisp MVP Comparison](workflow_lisp_mvp_comparison.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-lisp-unified-design-for-unimplemented-surfaces"></a>[Workflow Lisp Unified Design for Unimplemented Surfaces](design/workflow_lisp_unified_frontend_design.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-repl-introspection"></a>[Workflow Lisp REPL Introspection](design/workflow_lisp_repl_introspection.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-repl"></a>[Workflow Lisp REPL](design/workflow_lisp_repl.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-frontend-specification"></a>[Workflow Lisp Frontend Specification](design/workflow_lisp_frontend_specification.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-refactor-architecture"></a>[Workflow Lisp Refactor Architecture](design/workflow_lisp_refactor_architecture.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-semantic-workflow-ir"></a>[Workflow Lisp Semantic Workflow IR](design/workflow_lisp_semantic_workflow_ir.md) | Retained typed-analysis and historical-reader contract |
| <a id="workflow-lisp-executable-ir"></a>[Workflow Lisp Executable IR](design/workflow_lisp_executable_ir.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-macro-surface-contract"></a>[Workflow Lisp Macro Surface Contract](design/workflow_lisp_macro_surface_contract.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-frontend-mvp-specification"></a>[Workflow Lisp Frontend MVP Specification](design/workflow_lisp_frontend_mvp_specification.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-procedure-references-and-partial-application"></a>[Workflow Lisp Procedure References And Partial Application](design/workflow_lisp_proc_refs_partial_application.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-local-procref-bindings"></a>[Workflow Lisp Local ProcRef Bindings](design/workflow_lisp_let_proc_local_proc_refs.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-provider-prompt-queue"></a>[Workflow Lisp Provider Prompt Queue](design/workflow_lisp_provider_prompt_queue.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-provider-live-binding"></a>[Workflow Lisp Provider Live Binding](design/workflow_lisp_provider_live_binding.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-provider-peer-messaging"></a>[Workflow Lisp Provider Peer Messaging](design/workflow_lisp_provider_peer_messaging.md) | Historical design; current owner linked at destination |
| <a id="provider-peer-messaging-v11-implementation-plan"></a>[Provider Peer Messaging v1.1 Implementation Plan](plans/2026-07-24-provider-peer-messaging-v1.1-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-pure-list-traversal"></a>[Workflow Lisp Pure List Traversal](design/workflow_lisp_pure_list_traversal.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-pure-list-traversal-implementation-plan"></a>[Workflow Lisp Pure List Traversal Implementation Plan](plans/2026-07-25-workflow-lisp-pure-list-traversal-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-transportable-value-type"></a>[Workflow Lisp Transportable `Value` Type](design/workflow_lisp_transportable_value_type.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-prompt-calculus"></a>[Workflow Lisp Prompt Calculus](design/workflow_lisp_prompt_calculus.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-phased-contract-delivery"></a>[Workflow Lisp Phased Contract Delivery](design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration) | Accepted target-2.39 contract; [migration plan](plans/2026-10-16-phased-execution-239-plan.md) owns implementation/evidence; retained target-2.23 sections are historical |
| <a id="workflow-lisp-phased-contract-delivery-implementation-plan"></a>[Workflow Lisp Phased Contract Delivery Implementation Plan](plans/2026-07-27-workflow-lisp-phased-contract-delivery-implementation-plan.md) | Historical target-2.23 Q5 plan; preserved delivery evidence |
| [Phased Execution At Target 2.39 Implementation Plan](plans/2026-10-16-phased-execution-239-plan.md) | Current selected migration plan; implementation evidence, review and verification obligations |
| <a id="workflow-lisp-prompt-output-positions-implementation-plan"></a>[Workflow Lisp Prompt Output Positions Implementation Plan](plans/2026-07-26-workflow-lisp-prompt-output-positions-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-prompt-identity-diagnostics"></a>[Workflow Lisp Prompt Identity Diagnostics](design/workflow_lisp_prompt_identity_diagnostics.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-judgment-views"></a>[Workflow Lisp Judgment Views](design/workflow_lisp_judgment_views.md) | Historical; the report projection is removed |
| <a id="workflow-lisp-judgment-views-implementation-plan"></a>[Workflow Lisp Judgment Views Implementation Plan](plans/2026-07-29-workflow-lisp-judgment-views-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-prompt-identity-diagnostics-implementation-plan"></a>[Workflow Lisp Prompt Identity Diagnostics Implementation Plan](plans/2026-07-27-workflow-lisp-prompt-identity-diagnostics-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server"></a>[Workflow Lisp Language Server](design/workflow_lisp_language_server.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-lsp-diagnostic-lifecycle-and-compile-progress"></a>[Workflow Lisp LSP Diagnostic Lifecycle And Compile Progress](design/workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-l4-diagnostic-lifecycle-and-compile-progress-implementation-plan"></a>[Workflow Lisp L4 Diagnostic Lifecycle And Compile Progress Implementation Plan](plans/2026-07-28-workflow-lisp-language-server-l4-diagnostic-lifecycle-progress-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-lsp-authored-reference-navigation"></a>[Workflow Lisp LSP Authored Reference Navigation](design/workflow_lisp_lsp_authored_reference_navigation.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-l5-authored-reference-navigation-implementation-plan"></a>[Workflow Lisp L5 Authored Reference Navigation Implementation Plan](plans/2026-07-27-workflow-lisp-l5-authored-reference-navigation-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server-setup"></a>[Workflow Lisp Language Server Setup](workflow_lisp_language_server_setup.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-lisp-language-server-implementation-plan"></a>[Workflow Lisp Language Server Implementation Plan](plans/2026-07-25-workflow-lisp-language-server-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server-l1-implementation-plan"></a>[Workflow Lisp Language Server L1 Implementation Plan](plans/2026-07-26-workflow-lisp-language-server-l1-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server-l2-implementation-plan"></a>[Workflow Lisp Language Server L2 Implementation Plan](plans/2026-07-27-workflow-lisp-language-server-l2-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-language-server-l3-per-source-entry-selection-implementation-plan"></a>[Workflow Lisp Language Server L3 Per-Source Entry Selection Implementation Plan](plans/2026-07-28-workflow-lisp-language-server-l3-per-source-entry-selection-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-parametric-type-system"></a>[Workflow Lisp Parametric Type System](design/workflow_lisp_parametric_type_system.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-compile-time-parametric-specialization"></a>[Workflow Lisp Compile-Time Parametric Specialization](design/workflow_lisp_compile_time_parametric_specialization.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-structural-parametric-constraints"></a>[Workflow Lisp Structural Parametric Constraints](design/workflow_lisp_structural_parametric_constraints.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-reviewrevise-stdlib-parametric-integration"></a>[Workflow Lisp Review/Revise Stdlib Parametric Integration](design/workflow_lisp_review_revise_stdlib_parametric_integration.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-runtime-closures-boundary"></a>[Workflow Lisp Runtime Closures Boundary](design/workflow_lisp_runtime_closures_boundary.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-run-ref-confined-child-environments"></a>[Workflow Lisp Run-Ref Confined Child Environments](design/workflow_lisp_run_ref_expression_environments.md) | Component contract or target; check admitted scope |
| <a id="lisp-procref-partial-application-work-instructions"></a>[Lisp ProcRef Partial Application Work Instructions](plans/LISP-PROC-REFS-PARTIAL-APPLICATION/work_instructions.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-refactoring-backlog"></a>[Workflow Lisp Refactoring Backlog](plans/2026-05-23-workflow-lisp-refactoring-backlog.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-refactoring-and-retirement-plan-set"></a>[Workflow Lisp Refactoring And Retirement Plan Set](plans/2026-07-07-refactoring-dead-code-and-lowering-consolidation.md) | Plan or decision record; check current selection |
| <a id="workflow-lisp-key-migration-parity-architecture"></a>[Workflow Lisp Key Migration Parity Architecture](design/workflow_lisp_key_migration_parity_architecture.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-runtime-migration-foundation"></a>[Workflow Lisp Runtime Migration Foundation](design/workflow_lisp_runtime_migration_foundation.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-post-foundation-composition-and-stdlib-migration"></a>[Workflow Lisp Post-Foundation Composition And Stdlib Migration](design/workflow_lisp_post_foundation_composition_stdlib_migration.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-generic-core-expression-surface-and-adapter-retirement"></a>[Workflow Lisp Generic Core, Expression Surface, And Adapter Retirement](design/workflow_lisp_generic_core_expression_surface_adapter_retirement.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-private-runtime-state-and-consumer-value-flow"></a>[Workflow Lisp Private Runtime State And Consumer Value Flow](design/workflow_lisp_private_runtime_state_and_consumer_value_flow.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-runtime-native-drain-authoring"></a>[Workflow Lisp Runtime-Native Drain Authoring](design/workflow_lisp_runtime_native_drain_authoring.md) | Historical record; its forms were removed 2026-11-12 |
| <a id="workflow-lisp-shared-owner-lane-prerequisites"></a>[Workflow Lisp Shared Owner-Lane Prerequisites](design/workflow_lisp_shared_owner_lane_prerequisites.md) | Component contract or target; check admitted scope |
| <a id="workflow-lisp-consumer-side-rendering"></a>[Workflow Lisp Consumer-Side Rendering](design/workflow_lisp_consumer_side_rendering.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-lexical-execution-checkpoints"></a>[Workflow Lisp Lexical Execution Checkpoints](design/workflow_lisp_lexical_execution_checkpoints.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-core-calculus-and-compiler-middle-end"></a>[Workflow Lisp Core Calculus And Compiler Middle-End](design/workflow_lisp_core_calculus_middle_end.md) | Component contract or target; check admitted scope |
| <a id="lisp-migrate-key-workflows-execution-plan"></a>[Lisp Migrate Key Workflows Execution Plan](plans/2026-05-29-lisp-migrate-key-workflows-execution-plan.md) | Plan or decision record; check current selection |
| <a id="lisp-migrate-key-workflows-execution-summary"></a>[Lisp Migrate Key Workflows Execution Summary](plans/2026-05-29-lisp-migrate-key-workflows-execution-summary.md) | Plan or decision record; check current selection |
| <a id="dashboard-observability-summary-gui"></a>[Dashboard Observability Summary GUI](design/dashboard_observability_summary_gui.md) | Historical; the Summary Hub was removed. Current dashboard behavior is in the [CLI readers](../specs/cli.md#evaluated-readers) |
| <a id="dsl-v214-variant-surface-decision"></a>[DSL v2.14 Variant Surface Decision](design/dsl_v214_variant_surface_decision.md) | Historical design; current owner linked at destination |
| <a id="dsl-v214-materialization-and-variant-draft"></a>[DSL v2.14 Materialization And Variant Draft](design/dsl_v214_materialization_variants_draft.md) | Historical design; current owner linked at destination |
| <a id="dsl-v214-pointer-authority"></a>[DSL v2.14 Pointer Authority](design/dsl_v214_pointer_authority.md) | Historical design; current owner linked at destination |
| <a id="dsl-v214-yaml-ergonomics-and-loc-reduction"></a>[DSL v2.14 YAML Ergonomics And LOC Reduction](design/dsl_v214_yaml_ergonomics.md) | Historical design; current owner linked at destination |
| <a id="minimal-neurips-v214-behavior-matrix"></a>[Minimal NeurIPS v2.14 Behavior Matrix](design/neurips_v214_behavior_matrix.md) | Historical design; current owner linked at destination |
| <a id="workflow-lisp-g6-verification-gate"></a>[Workflow Lisp G6 Verification Gate](workflow_lisp_g6_verification_gate.json) | Scoped machine-readable registry or verification input |
| <a id="slide-decks"></a>[Slide Decks](slides/README.md) | Historical presentation |
| <a id="master-spec"></a>[Master Spec](../specs/index.md) | Normative contract within its stated profile/version scope |
| <a id="orchestration-start-here-1"></a>[Orchestration Start Here](orchestration_start_here.md) | Guide or reference; prerequisites and limits at destination |
| <a id="runtime-execution-lifecycle-1"></a>[Runtime Execution Lifecycle](runtime_execution_lifecycle.md) | Guide or reference; prerequisites and limits at destination |
| <a id="workflow-drafting-guide-1"></a>[Workflow Drafting Guide](workflow_drafting_guide.md) | Historical YAML interpretation; current authoring uses the Lisp or Python guide |
| <a id="local-workflow-steering-1"></a>[Local Workflow Steering](steering.md) | Optional local input; empty content selects no work |
| <a id="master-spec-index"></a>[Master Spec Index](../specs/index.md) | Normative contract within its stated profile/version scope |
| <a id="workflow-dsl-and-control-flow"></a>[Workflow DSL and Control Flow](../specs/dsl.md) | Normative contract within its stated profile/version scope |
| <a id="variable-model-and-substitution"></a>[Variable Model and Substitution](../specs/variables.md) | Normative contract within its stated profile/version scope |
| <a id="dependencies-and-injection"></a>[Dependencies and Injection](../specs/dependencies.md) | Normative contract within its stated profile/version scope |
| <a id="providers-and-prompt-delivery"></a>[Providers and Prompt Delivery](../specs/providers.md) | Normative contract within its stated profile/version scope |
| <a id="step-io-and-output-capture"></a>[Step IO and Output Capture](../specs/io.md) | Normative contract within its stated profile/version scope |
| <a id="run-identity-and-state"></a>[Run Identity and State](../specs/state.md) | Normative contract within its stated profile/version scope |
| <a id="queues-and-wait-for"></a>[Queues and Wait-For](../specs/queue.md) | Normative contract within its stated profile/version scope |
| <a id="cli-contract"></a>[CLI Contract](../specs/cli.md) | Normative contract within its stated profile/version scope |
| <a id="observability-and-status-json"></a>[Observability and Status JSON](../specs/observability.md) | Normative contract within its stated profile/version scope |
| <a id="security-and-path-safety"></a>[Security and Path Safety](../specs/security.md) | Normative contract within its stated profile/version scope |
| <a id="versioning-and-migration"></a>[Versioning and Migration](../specs/versioning.md) | Normative contract within its stated profile/version scope |
| <a id="acceptance-tests"></a>[Acceptance Tests](../specs/acceptance/index.md) | Normative contract within its stated profile/version scope |
| <a id="prompt-management-and-qa-patterns"></a>[Prompt Management and QA Patterns](../specs/examples/patterns.md) | Historical YAML example; not runnable guidance |
| <a id="file-dependencies-example"></a>[File Dependencies Example](../specs/examples/file-dependencies.md) | Historical YAML example; not runnable guidance |
| <a id="injection-modes-example"></a>[Injection Modes Example](../specs/examples/injection-modes.md) | Historical YAML example; not runnable guidance |
| <a id="multi-agent-inbox-example"></a>[Multi-Agent Inbox Example](../specs/examples/multi-agent-inbox.md) | Historical YAML example; not runnable guidance |
| <a id="debugging-example"></a>[Debugging Example](../specs/examples/debugging.md) | Historical YAML example; not runnable guidance |
| <a id="workflow-index"></a>[Workflow Index](../workflows/README.md) | Workflow catalog/source; check registry and executable admission |
| <a id="generic-run-watchdog-historical-source"></a>[Generic Run Watchdog Historical Source](../workflows/library/generic_run_watchdog/watchdog.orc) | Workflow catalog/source; check registry and executable admission |
| <a id="workflow-examples-directory"></a>[Workflow Examples Directory](../workflows/examples/) | Workflow catalog/source; check registry and executable admission |
| <a id="augustoctober-durable-documentation-consistency-pass"></a>[August–October Durable Documentation Consistency Pass](plans/2026-10-01-durable-documentation-consistency-pass.md) | Plan or decision record; check current selection |
| <a id="project-consistency-quality-pass--2026-09-08"></a>[Project Consistency Quality Pass — 2026-09-08](reports/2026-09-08-project-consistency-quality-pass.md) | Captured evidence; not a behavioral contract |
| <a id="e2e-testing-guide"></a>[E2E Testing Guide](../tests/README.md) | Guide or reference; prerequisites and limits at destination |
| <a id="acceptance-criteria"></a>[Acceptance Criteria](../specs/acceptance/index.md) | Normative contract within its stated profile/version scope |
| <a id="active-backlog-items"></a>[Active Backlog Items](backlog/active/) | Proposal inventory; directory name does not select work |
| <a id="plans-and-adr-style-notes"></a>[Plans and ADR-Style Notes](plans/) | Plan or decision record; check current selection |
| <a id="adjudicated-provider-step-design"></a>[Adjudicated Provider Step Design](plans/2026-04-20-adjudicated-provider-step-design.md) | Plan or decision record; check current selection |
| <a id="adjudicated-provider-step-implementation-plan"></a>[Adjudicated Provider Step Implementation Plan](plans/2026-04-20-adjudicated-provider-step-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="major-project-implementation-escalation-ladder-design"></a>[Major-Project Implementation Escalation Ladder Design](plans/2026-04-26-major-project-implementation-escalation-ladder-design.md) | Plan or decision record; check current selection |
| <a id="major-project-implementation-escalation-ladder-implementation-plan"></a>[Major-Project Implementation Escalation Ladder Implementation Plan](plans/2026-04-26-major-project-implementation-escalation-ladder-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="major-project-escalation-ladder-routing-revision-plan"></a>[Major-Project Escalation Ladder Routing Revision Plan](plans/2026-04-26-major-project-escalation-ladder-routing-revision-plan.md) | Plan or decision record; check current selection |
| <a id="repeat-until-exhaustion-escalation-implementation-plan"></a>[Repeat-Until Exhaustion Escalation Implementation Plan](plans/2026-04-27-repeat-until-exhaustion-escalation-design-implementation-plan.md) | Plan or decision record; check current selection |
| <a id="roadmap-revision-soft-review-implementation-plan"></a>[Roadmap Revision Soft Review Implementation Plan](plans/2026-04-27-roadmap-revision-soft-review-implementation-plan.md) | Plan or decision record; check current selection |

<a id="informative-spec-examples-specsexamples"></a>
<a id="backlog-and-design-history"></a>

## Historical Records

[Reports](reports/), [closed plans and decision records](plans/),
[extracted design history](reports/documentation-history/), the
[historical YAML guide](workflow_drafting_guide.md), [YAML estate](workflow_yaml_estate_triage.md)
and [orientation map](../MIND_MAP.md) preserve provenance. Their captured
commands, status and results do not override current contracts or select work.
Frozen inputs, fixture documents and generated run evidence remain unchanged.
