# Workflow Index

This file is an informative catalog of workflow examples under
`workflows/`. Ordinary `run` accepts a
case-insensitive `.orc` suffix and rejects every other source path with
`.orc required` before creating state. The former authored YAML/YML estate and
its production parser are retired.

Typed Python authoring generates ordinary `.orc` through `py build/check/run`.
Use the [Python guide](../docs/python_workflow_drafting_guide.md) for its
subset and the local command example; execution and recovery still belong to
the same evaluated runtime.

Compile or dry-run a catalogued `.orc` entry from the repository root, supplying
the entry's declared externs and inputs:

```bash
python -m orchestrator run workflows/examples/<workflow>.orc \
  --entry-workflow <module::entry> \
  --provider-externs-file <providers.json> \
  --prompt-externs-file <prompts.json> \
  --input-file <inputs.json> \
  --dry-run
```

A `providers.json`, `prompts.json` or `commands.json` beside the source is used
when its flag is absent, an `inputs.json` there when no input flag is given,
and a module that exports one workflow needs
no `--entry-workflow` ([CLI](../specs/cli.md), frontend flags and entry
selection); most catalogued examples keep their manifests under
`workflows/examples/inputs/`, so they need the flags.

Before execution, [check provider access](../specs/providers.md#provider-access-decision)
and [use a trusted workspace](../specs/security.md#provider-access-threat-model).
For [plain text and checked results](../docs/lisp_workflow_drafting_guide.md#plain-text-and-checked-results)
check the prompt declaration and the transport. For a self-contained example
that invokes a built-in provider command, see
[Codex `/review` and reusable skills](../docs/lisp_workflow_drafting_guide.md#native-provider-commands).

The [executor retirement](../docs/design/workflow_lisp_executor_retirement.md)
ends executable entries through 2.34. The Design Delta drain and generic run
watchdog are retired launch surfaces; their sources/reports remain historical.
Package 0.5.0 requires target 2.41 for source and typed-program imports
throughout their dependency graph
([migration](../docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target)).
Older library source is historical and
cannot be imported. The shared watchdog probe may
still read a run; it does not launch a watchdog or provide repair execution.

## Verified-Iteration Drain Launch

New verified-iteration launches use the promoted Workflow Lisp primary. Supply
the target-owned design and check-command paths together with any desired
provider/model overrides. The historical YAML twin is retired; this `.orc`
entry is the live family route.

```bash
python -m orchestrator run workflows/library/verified_iteration_drain/drain.orc \
  --entry-workflow verified_iteration_drain/drain::drain \
  --provider-externs-file workflows/examples/inputs/workflow_lisp_migrations/verified_iteration_drain.providers.json \
  --prompt-externs-file workflows/examples/inputs/workflow_lisp_migrations/verified_iteration_drain.prompts.json \
  --command-boundaries-file workflows/examples/inputs/workflow_lisp_migrations/verified_iteration_drain.commands.json \
  --input target_design_path=<target-design-relpath> \
  --input check_commands_path=<check-commands-relpath>
```

## Which Example Should I Copy?

| Goal | Starting point | Route status |
| --- | --- | --- |
| Write a workflow in one file, with each role (provider, model, effort, timeout) bound once | [Roles recipe](../docs/lisp_workflow_drafting_guide.md#roles-bind-a-provider-once), [one-file style](../docs/lisp_workflow_drafting_guide.md#default-style-one-file) and [`ask_roles.orc`](examples/ask_roles.orc) | Target 2.41 with `std/ask`: inline prompts, literal models, the task as the only input. Run with stand-in providers only; no live provider run is recorded. |
| Revise an abstract while preserving the author's argument and voice | [Abstract loop](examples/abstract_loop/README.md) and [inline prompts](examples/abstract_loop/abstract_loop.orc) | Target 2.41. Run offline with scripted replies. Live editing needs Pi, the paper and its style guides. |
| Author a workflow in typed Python | [Python guide](../docs/python_workflow_drafting_guide.md) and [`python_command_loop.py`](examples/python_command_loop.py) | Local command loop, explicit [command manifest](examples/python_command_loop.commands.json) and [output-bundle tool](examples/python_command_loop_tool.py); no provider setup. Generates retained `.orc`; no live-provider qualification. |
| Ask for a typed host decision | [Lisp/Python approval example](examples/durable_host_input/README.md), [Lisp recipe](../docs/lisp_workflow_drafting_guide.md#durable-host-input) and [Python guide](../docs/python_workflow_drafting_guide.md) | Target 2.41; explicit manifests and deterministic stub provider; answer/cancel then ordinary resume. No paid-provider qualification follows. |
| Check, repair and release an animated 3D asset | [The Vent Workshop](#the-vent-workshop) | Companion checkout, target 2.40 with the local 0.4.1 build. Parallel commands, measured repair and a single-command retry. |
| Generate several candidates and select one | [Best-of-N reference](../docs/lisp_library_reference.md#generate-candidates-and-select) and [suite copy](../tests/fixtures/workflow_lisp/current_examples/best_of_n.orc) | Use the 2.41 suite copy for current authoring. The [frozen 2.35 source](../experiments/orc_vs_single_call/workflows/best_of_n.orc) runs with `v0.2.1`. Prepare independent clones for bounded serial generation and judge selection without merging. |
| Have several models review one document in parallel until they agree | [`panel_review.orc`](examples/panel_review.orc) and the [parallel map](../docs/lisp_workflow_drafting_guide.md#173-parallel-map-target-237) | Target 2.41 with `std/ask`: three reviewers on `claude`, `codex` and `agy` in a parallel map, a loop bounded at four rounds with a typed outcome. Run with stand-in providers only; no live provider run is recorded. |
| Review and improve one candidate | [`std/improve` reference](../docs/lisp_library_reference.md#review-and-revise-with-stdimprove) and [`improve_experiment_proposal.orc`](examples/improve_experiment_proposal.orc) | Maintained proposal at 2.41; provider/prompt manifests and workspace-owned launcher required. |
| Keep each role's native conversation across sequential turns | [Agent Sessions guide](../docs/lisp_workflow_drafting_guide.md#agent-sessions-target-238) and [`design_review_execute_agents.orc`](examples/design_review_execute_agents.orc) | Opt-in bounded example, with deterministic consumer evidence and bounded adapter smokes. The [four-turn comparison](../experiments/pq1c/README.md#result) is historical evidence for the checked route. |
| Evaluate candidates and run iterative search | [External evaluator](../docs/lisp_library_reference.md#evaluate-with-an-external-command) and [search reference](../docs/lisp_library_reference.md#iterative-search) | Maintained compact controller at 2.41 with inferred procedure effects and deterministic Python leaves; a policy example, not a generic optimizer or sandbox. |
| Translate or audit historical YAML | [Historical YAML reference](../docs/workflow_drafting_guide.md) | Translation/history only; YAML/YML is not runnable workflow source. |

Fresh preferred starting points:

- For the smallest two-model sequence, read
  `workflows/examples/plan_review_execute.orc`: one planner drafts, a reviewer
  from another model family gives feedback, the planner revises, and the
  reviewer's model executes the revised plan. It is the README example and
  compiles with the command in its header.
- For a loop with parallel calls, read
  `workflows/examples/panel_review.orc`: one author writes a document, three
  reviewers from three model families judge it side by side, and the author
  revises until all three accept or four rounds have run. It is the README's
  second example and compiles with the command in its header.
- For the same sequence with the design kept as a markdown file, read
  `workflows/examples/design_review_execute.orc`: the planner drafts
  `artifacts/design/<slug>.md`, the reviewer reads it through a `:doc` fill,
  the planner writes the final `docs/design/<slug>.md`, and the executor
  receives that file whole. The draft is never edited after the review reads
  it, so `resume` can retry any step; the result JSON holds only typed
  paths, findings and the execution receipt.
- For the same four turns with each role keeping one native conversation,
  follow the [Agent Sessions guide](../docs/lisp_workflow_drafting_guide.md#agent-sessions-target-238)
  and its opt-in `workflows/examples/design_review_execute_agents.orc`
  (target 2.41). A designer `Agent` takes the draft and revise turns and a
  reviewer `Agent` takes the review and execute turns. Allocation, turns,
  recovery, C8 guards and instance views are implemented. The
  [qualification record](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md)
  contains deterministic consumer evidence and bounded adapter smokes;
  the [four-turn comparison](../experiments/pq1c/README.md#result) covers
  one run per cell and makes no quality claim.
- For a review loop, start with
  `workflows/examples/improve_experiment_proposal.orc`, which calls
  `std/improve`. For a review loop written by hand, start with
  `experiments/orc_vs_single_call/workflows/reviewed_change.orc`. For
  generate-and-select, `best_of_n.orc` beside it is frozen at 2.35 and refused
  by this release; start from its 2.41 copy, named in the
  [best-of-N reference](../docs/lisp_library_reference.md#generate-candidates-and-select).
- Do not start from `workflows/library/lisp_frontend_design_delta/drain.orc`:
  the Design Delta family and its pre-2.35 library source are retired.
  Its authored YAML family is archived; the historical promotion
  report remains preserved as evidence of the route decision.
- Earlier examples targeting 2.14 or 2.23 are retained as test fixtures under
  `tests/fixtures/workflow_lisp/retired_examples/`; release `v0.1.0` runs them.

Reference corpus:

- For structured variant/materialization behavior, inspect the v2.14 drain
  examples as reference corpus before copying patterns.
- For historical migration review, preserve the recorded YAML baseline and
  computed parity evidence; do not attempt to execute the retired source.
- Avoid copying examples marked legacy, negative fixture, prompt asset issue, or
  needs schema cleanup unless that status matches your purpose.

## The Vent Workshop

How much of a build should you repeat when the last inspector returns an
incomplete result? In the workshop’s separate recovery drill, ORC keeps six
completed commands. Only the failed inspection runs again, and the released
GLB matches the uninterrupted build byte for byte.

![The revised crank at 30 degrees with 400 mm lift, both mounts and the gap plot](../docs/assets/vent-workshop.jpg)

Use [hoidn/3dmodeling](https://github.com/hoidn/3dmodeling) at
`9f3ce46334ca41a9de7e75326975018e5a821e80`. Both companion workflows
at this revision declare target 2.40. Package 0.5.0 refuses those headers.
For both recipes, install the full local 0.4.1 build from
`archive/last-2.40-b014f8486` in a separate environment. Keep its
`orchestrator` first on PATH and clear any checkout-specific `PYTHONPATH`.
See [recovery builds](../specs/versioning.md#targets-and-identity).

Use Node 20.19.4. Open the pinned
[vent workflow](https://github.com/hoidn/3dmodeling/blob/9f3ce46334ca41a9de7e75326975018e5a821e80/workflows/vent/vent.orc).
Run the commands one at a time from that **3D checkout**. Installing packages
may require network access. The build and replay use no provider credentials
or model calls.

```sh
npm ci
npm run showcase
```

Open the printed `index.html`. Choose **Replay to contact**, then **Revised
arm** at the same angle. Select **30°** and drag the model to look behind the
crank. Select an inspection in the timeline to match its file digest and
attempt to the authored step. **Narrow blank** shows what happens when the
search finds no replacement. It offers only a receipt.

`vent::build` uses `list/map-effect` for parallel Fit and Motion checks on one
export. The workflow decides whether to request a new arm and whether to
release the resulting file. Local geometry tools measure clearance and make
the part. To reproduce the separate failure drill, run
`node test/vent-orc.mjs` and inspect `before.json`, `failed.json` and `resumed.json` in the
`fixture/` subdirectory of the printed evidence directory. Compare the run ID and
each effect's attempt and result digest.

Copy just the HTML to replay a decision elsewhere. Keep the raw evidence
directory private. The receipt is unsigned and the preview geometry is
extractable, even on a hold.

### One spare for two roofs

The East vent jams about 3° into a 30° turn. The West vent gets past 19°.
Can the same replacement clear both roofs? In the companion checkout, set
`CHROMIUM_PATH` to a local Chromium executable. Use the same pinned 2.40
checkout, full 0.4.1 environment and companion price table as above.
The original rehearsal used ORC 0.4.0 built from `a38862e57`.
The local 0.4.1 compiler accepts both pinned programs. That check covers
compilation only. For general 2.40 recovery use the archived build above.
The `v0.4.0` compiler predates named parallel groups and readiness checks.

```sh
node test/shared-browser.mjs
```

Open the printed release HTML. Compare the two collisions, then switch
both vents to the same revised crank. Inspect the designer calls before
and after the pause under **Design work retained**. This rehearsal runs
the real workflow with a scripted designer and synthetic usage. The file
plays offline.

In [`shared.orc`](https://github.com/hoidn/3dmodeling/blob/9f3ce46334ca41a9de7e75326975018e5a821e80/workflows/shared/shared.orc), `shared::commission` sends one export
to three parallel checks. ORC joins both fit results and one motion result,
rechecks the files and can send summaries of all three checks back to
the designer for one revision.
The 2.40 host request binds the release
question to the GLB and three measurement files. After the process
exits, a second invocation finishes the same run with a zero spending cap.
`node test/shared-recovery.mjs` exercises a failed inspection and checks
that changing a shown file prevents approval.

## Workflow Lisp Route/Readiness Labels

Workflow Lisp `.orc` copy-safety is recorded in
`docs/workflow_lisp_route_readiness_registry.json`. The registry labels and evidence identify evaluated current execution, retained typed imports, historical flat evidence,
migration-only evidence, historical negative coverage, or stale material.

WCC/schema-2 and schema-1 labels are historical route identities, not launch
permission. Use `evaluated_execution`
entries as registered evaluated-target closed-program evidence. Evaluated rows
omit flat lowering route/schema fields, preserve registry v1, and use public
CLI evidence; the classification does not certify evaluated LSP support.
Copy safety still follows the row's `copy_safety` and proving evidence. The
maintained proposal requires provider/prompt manifests and the command closure
declaration for compile/dry-run. Execution also requires the workspace-owned
`scripts/launch_experiment.py` at that exact path; the example does not ship
this launcher. Compile/dry-run do not certify its bytes. Treat
`legacy_schema1_compat` as compatibility evidence, not new authoring guidance.
Treat `migration_candidate` as non-promoted until direct owner evidence and a
reviewed registry update establish a stronger route. Do not cite
`stale_needs_update` entries as current evidence. Markdown catalog rows are a
view over that registry and direct owner evidence; route identity remains
registry metadata. Preserved parity reports are frozen historical records.

## Directory Map

- `workflows/examples/`: `.orc` examples and validation fixtures
- `workflows/examples/*.orc`: Workflow Lisp authoring examples at the evaluated
  target 2.41; check each catalog entry for required inputs
- `workflows/templates/`: frozen non-running compatibility-template inventory;
  new template work starts from a registry-approved `.orc` example
- `workflows/library/`: reusable admitted imports plus historical source; check
  each module target and catalog row before importing
- `workflows/library/prompts/`: repo-owned prompt assets bundled with reusable imported workflows
- `workflows/examples/prompts/`: prompt files used only by example workflows stored under `workflows/examples/`
- `prompts/workflows/`: shared prompt trees used by standalone or monolithic workflows

When adapting a workflow from another repository checkout, inspect the relevant
call-based stack together with its imported library workflows and bundled
prompt directory. Revalidate the adapted workflow against current specs and
guides before using it. Select the current structured route from the
route-readiness registry rather than falling back to a retired YAML monolith.

## Prompt Resolution

Resolution rules:
- `input_file` is WORKSPACE-relative and is intended for workspace-owned or runtime-generated prompt material.
- `asset_file` is relative to the workflow source file and is intended for prompt assets bundled with reusable workflows.
- `asset_depends_on` follows the same workflow-source-relative rule as `asset_file`.

## Catalog Status

- **Current canonical**: current feature demos. Check the route-readiness
  registry and its owner evidence before copying, and revalidate adaptations.
- **Reusable call-based**: examples that exercise imported library workflows and bundled prompt assets.
- **Legacy or migration**: historical `.orc` migration evidence, not the first place to copy patterns.
- **Negative fixture**: expected to fail validation or runtime checks for a specific test purpose.
- **Input-required**: requires `--input` or fixture files for dry-run validation.
- **Prompt asset issue**: references missing or external prompt assets; inspect the source-relative bindings before running.
- **Needs schema cleanup**: historical registry status for an `.orc` example
  that predates the current compiler/shared-validation schema.

## Workflow Catalog

| Path | Status | DSL | Workflow Name | Purpose |
| --- | --- | --- | --- | --- |
| `workflows/library/generic_run_watchdog/watchdog.orc` | Historical reference; executable entry retired | `2.15` | `generic_run_watchdog/watchdog::watchdog` | Retired watchdog entry; shared read-only probing is separate. No current launch; [historical catalog record](../docs/reports/documentation-history/workflows-README-history.md#historical-catalog-entries). |
| `workflows/library/lisp_frontend_design_delta/drain.orc` | Historical reference; executable entry retired | `2.14` | `lisp_frontend_design_delta/drain::drain` | Retired Design Delta drain; this 2.14 source is not importable. No current launch; [historical catalog record](../docs/reports/documentation-history/workflows-README-history.md#historical-catalog-entries). |
| `workflows/library/verified_iteration_drain/drain.orc` | Workflow Lisp production primary; input-required | `2.41` | `verified_iteration_drain/drain::drain` | Evaluated primary with command closures, captured ledger history and public run/resume evidence; use the launch recipe above. |
| `workflows/examples/improve_experiment_proposal.orc` | Workflow Lisp W3 `std/improve` evidence; input-required | `2.41` | `improve_experiment_proposal::run-experiment` | Drafts a typed proposal, uses inferred local review/revise signatures and lexical context with the four-argument helper, and passes the returned proposal to the workspace launcher in every outcome. The caller uses checked effect restrictions and imports the 2.41 library. Bounded public lifecycle evidence uses deterministic provider shims. Compile/dry-run validate manifests and the command closure declaration without certifying launcher bytes. Execution requires configured providers and the workspace-owned `scripts/launch_experiment.py` at that exact path; the example does not supply it; [recipe](../docs/lisp_library_reference.md#review-and-revise-with-stdimprove). |
| `workflows/examples/plan_review_execute.orc` | Workflow Lisp preferred current guidance; compile evidence | `2.41` | `plan_review_execute::run` | README example: a planner drafts, a reviewer from another model family gives feedback, the planner revises, and the reviewer's model executes the revised plan, as one typed sequence. Compile evidence: `tests/test_workflow_lisp_plan_review_execute_example.py`; public dry run recorded in the [consolidation closeout](../docs/reports/2026-10-12-workflow-lisp-consolidation-closeout.md); no live provider run is recorded. |
| `workflows/examples/panel_review.orc` | Workflow Lisp preferred current guidance; stand-in run evidence | `2.41` | `panel_review::run` | Second README example: one author (`claude`) writes a document under `drafts/`, three reviewers bound with `std/ask` on `claude`, `codex` and `agy` judge it in a parallel map (each in its own `reviews/<who>` directory, which must exist), unanimity ends a loop bounded at four rounds, otherwise the author revises with the three verdicts; exhaustion is the outcome `converged false`. Run evidence with a stand-in installed as the three CLIs, an invalid verdict and resume included: `tests/test_workflow_lisp_panel_review_example.py`; no live provider run is recorded. |
| `workflows/examples/design_review_execute.orc` | Workflow Lisp preferred current guidance; compile evidence | `2.41` | `design_review_execute::run` | File-based variant of the README example: the planner drafts `artifacts/design/<slug>.md`, the reviewer reads it through a `:doc` fill, the planner writes the final `docs/design/<slug>.md` as a new file so the review's input never changes and `resume` can retry any step, and the reviewer's model executes it. Compile evidence: `tests/test_workflow_lisp_design_review_execute_example.py`; live provider runs are recorded by [E-B](../docs/reports/2026-10-14-design-review-execute-versus-single-call.md) and [E-B2](../docs/reports/2026-10-15-calibrated-orc-versus-single-call.md). Both are mechanics records on tasks that were not calibration-qualified, not performance evidence. |
| `workflows/examples/design_review_execute_agents.orc` | Workflow Lisp agent-sessions example; input-required; implemented, with [PQ-1a evidence](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md); [bounded comparison](../experiments/pq1c/README.md#result) | `2.41` | `design_review_execute_agents::run` | Opt-in variant of `design_review_execute.orc`: designer `Agent` on `claude_unrestricted_workspace` (draft, revise) and reviewer `Agent` on `codex` (review, execute), four typed committed turns, two allocations and two logical tmux views. Same declarations, models, effort and timeouts as the baseline. Real execution needs both CLIs authenticated in their configured homes. |
| `workflows/examples/ask_roles.orc` | Workflow Lisp role idiom (`std/ask`); stand-in run evidence | `2.41` | `ask_roles::run` | A planner, a coder and a reviewer, each bound once with `std/ask` (provider, model, effort, timeout, written where the role is bound; the task is the only input) and called with a prompt; the coder works through at most four plan steps in a map. Run evidence with a scripted `claude`, a kill inside a role call and resume included: `tests/test_workflow_lisp_ask_roles_example.py`; no live provider run is recorded. |
| `experiments/orc_structural_search/seeds/direct.orc` | Experiment seed (structural search); compile evidence | `2.41` | `direct::run` | One coder call implements the task. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/orc_structural_search/seeds/plan_then_implement.orc` | Experiment seed (structural search); compile evidence | `2.41` | `plan_then_implement::run` | The planner drafts a plan, the reviewer reviews it, the planner revises it and the coder implements it. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/orc_structural_search/seeds/implement_review_revise.orc` | Experiment seed (structural search); compile evidence | `2.41` | `implement_review_revise::run` | The coder implements, the reviewer reviews, and the coder revises or redoes for at most three rounds; approval is `DONE`, escalation or exhaustion is `BLOCKED`. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/orc_structural_search/seeds/best_of_n.orc` | Experiment seed (structural search); compile evidence | `2.41` | `best_of_n::run` | The coder writes two proposals as planning text without edits, the judge selects one, and one coder call implements it in the single `repo`. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/orc_structural_search/seeds/implement_check_diagnose_repair.orc` | Experiment seed (structural search); compile evidence | `2.41` | `implement_check_diagnose_repair::run` | The coder implements, the `dev-check` command reports the agent-visible checks once, and on failure the reviewer diagnoses and the coder repairs once. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/seed_set/programs/direct.orc` | Experiment seed (seed set); scripted run evidence | `2.41` | `direct::run` | One implementer call. Model and effort are inputs bound by `experiments/seed_set/programs/arms.json`. Scripted-provider run evidence: `tests/experiments/test_seed_set_programs.py`; experiment program, never a maintained workflow; no live provider run is recorded. |
| `experiments/seed_set/programs/retry_until_check.orc` | Experiment seed (seed set); scripted run evidence | `2.41` | `retry_until_check::run` | Up to three fresh attempts (reset the clone to the seeded commit, implement, run the visible `dev-check`); `DONE` at the first pass, `BLOCKED` after the third failure. Model and effort are inputs bound by `experiments/seed_set/programs/arms.json`. Scripted-provider run evidence: `tests/experiments/test_seed_set_programs.py`; experiment program, never a maintained workflow; no live provider run is recorded. |
| `experiments/seed_set/programs/implement_check_repair.orc` | Experiment seed (seed set); scripted run evidence | `2.41` | `implement_check_repair::run` | Implement, run the visible `dev-check`, and on failure repair in place with the check output, at most twice; `BLOCKED` if the check still fails. Model and effort are inputs bound by `experiments/seed_set/programs/arms.json`. Scripted-provider run evidence: `tests/experiments/test_seed_set_programs.py`; experiment program, never a maintained workflow; no live provider run is recorded. |
| `experiments/seed_set/programs/implement_review_revise.orc` | Experiment seed (seed set); scripted run evidence | `2.41` | `implement_review_revise::run` | Implement, one review, and one revision when the review requests changes. Model and effort are inputs bound by `experiments/seed_set/programs/arms.json`. Scripted-provider run evidence: `tests/experiments/test_seed_set_programs.py`; experiment program, never a maintained workflow; no live provider run is recorded. |
| `experiments/long_horizon_seed/staged.orc` | Experiment seed (long-horizon; flat comparison point); stand-in run evidence | `2.41` | `staged::run` | Setup with typed guide, catalogue and log paths, spec targets and a plan; then at most four rounds of work, the `dev-check` command and an acceptance review. Inputs: `task` and `intent` only; models, efforts and loop bounds are literals. Run evidence with a scripted `claude` (every scenario, kill and resume): `tests/experiments/test_long_horizon_seed.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/long_horizon_seed/designed.orc` | Experiment seed (long-horizon; design as its own stage); stand-in run evidence | `2.41` | `designed::run` | As `staged`, with a design document between spec and plan, reviewed at most twice with one revision between (`review-design`); a design refused twice ends the run `BLOCKED` with the reviewer's reasons, and nothing is built. Inputs: `task` and `intent` only; models, efforts and loop bounds are literals. Run evidence with a scripted `claude` (every scenario, kill and resume): `tests/experiments/test_long_horizon_seed.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/long_horizon_seed/milestones.orc` | Experiment seed (long-horizon; lead candidate); stand-in run evidence | `2.41` | `milestones::run` | Setup and spec targets; then at most two acceptance rounds of plan, a work-check-review loop per milestone, the `dev-check` command and an acceptance review. A milestone refused in both attempts ends the run `BLOCKED` ("milestone refused twice") once the plan's other milestones are built and the round's check has run. At most the first eight milestones of a plan are built (`(list/take plan.milestones 8)`, `:max 8`), so the worst case is 6 + 8 × 8 = 70 provider calls; a cut plan and the refused milestone are read from the run's journal (the kit's README says where). Inputs: `task` and `intent` only; models, efforts and loop bounds are literals. Run evidence with a scripted `claude` (every scenario, kill and resume): `tests/experiments/test_long_horizon_seed.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/long_horizon_seed/roles.orc` | Experiment seed (long-horizon; Agent Sessions comparison point); stand-in run evidence | `2.41` | `roles::run` | `milestones` with conversations: one planner and one acceptance reviewer for the run, one coder and one reviewer per milestone; the same ending on a refused milestone and the same cut to eight milestones. Inputs: `task` and `intent` only; models, efforts and loop bounds are literals. Run evidence with a scripted `claude` (every scenario, kill and resume): `tests/experiments/test_long_horizon_seed.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
| `experiments/orc_structural_search/three_arm/orc/direct.orc` | Experiment seed (structural search three-arm parent); compile evidence | `2.41` | `direct::run` | The `direct` seed with its coder rebound: one coder call implements the task; the coder is Codex gpt-6.1-sol (`providers.coder: codex_unrestricted_workspace`, effort `high`). Its matched typed Python workflow is `three_arm/python/direct.py`. Compile evidence: `tests/experiments/test_orc_structural_search_seeds.py`; experiment copy, never a maintained workflow; no live provider run is recorded. |
## Reusable Library Workflows

For API signatures, hooks, complete compositions and prerequisites, use the
[Workflow Lisp Library Reference](../docs/lisp_library_reference.md). This table
locates modules; it does not grant execution support to historical entries.

| Path | DSL | Workflow Name | Purpose |
| --- | --- | --- | --- |
| `workflows/library/control/direct_task.orc` | `2.41` | `control/direct_task::direct-task` | E0 canonical direct control with typed inputs `task: String`, `model: String`, and `effort: String`, exactly one composed provider boundary, and a direct `Bool` result. `PASS_E0` makes it copy-safe only for this bounded one-call direct-task shape, not for trials, child runs, controllers, report-shaped results, or customized orchestration. |
| `workflows/library/tracked_design_phase.orc` | `2.14` | `tracked-design-phase` | Historical 2.14 source; not executable or importable. Retained tracked-design prompt/contract reference; prompt text may be adapted manually. |
| `workflows/library/tracked_plan_phase.orc` | `2.14` | `tracked-plan-phase` | Historical 2.14 source; not executable or importable. Retained tracked-plan prompt/contract reference; prompt text may be adapted manually. |
| `workflows/library/design_plan_impl_implementation_phase.orc` | `2.14` | `design-plan-impl-implementation-phase` | Historical 2.14 source; not executable or importable. Retained implementation prompt/contract reference; prompt text may be adapted manually. |

## Related Docs

- `docs/workflow_drafting_guide.md`: historical YAML-to-`.orc` translation reference
- `docs/work_definition_model.md`: explanatory split between semantic specs, work instructions, workflow mechanics, work items, and run evidence
- `docs/runtime_execution_lifecycle.md`: runtime sequencing and state transitions
