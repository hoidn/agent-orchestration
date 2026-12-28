# Workflow Lisp Drafting Guide

Status: informative current-authoring guide
Authored workflow frontend: Workflow Lisp / `.orc`
Normative contracts: `specs/`
Primary audience: workflow authors, workflow-library maintainers, and
prompt/workflow reviewers
Compatibility audience: maintainers inspecting generated Core mappings,
historical migration fixtures, and persisted legacy state

This guide explains how to author deterministic workflows using the Workflow
Lisp frontend. It is about authoring choices, not runtime implementation.
Normative DSL and runtime contracts live under `specs/`.

For typed Python source generation into the same compiler/runtime, use
[Typed Python Workflows](python_workflow_drafting_guide.md). Its subset
does not expose every Lisp feature.

Before choosing a review, revise, or select pattern, use the
[Workflow Lisp Library Reference](lisp_library_reference.md) for the task chooser,
complete examples and operating limits, and read
[Designing `.orc` Workflows That Beat A Single Call](orc_workflow_design_lessons.md)
for the design tradeoffs.

Current contract reading path:

- [Frontend baseline](design/workflow_lisp_frontend_specification.md): language,
  typed modules/imports, static procedures, proof and effect rules.
- [Evaluated execution](design/workflow_lisp_evaluated_execution.md) and
  [runtime lifecycle](runtime_execution_lifecycle.md): checked program, memo,
  public compile/run/resume/invalidation and read-only views.
- [Capability matrix](capability_status_matrix.md) and [Section 2A](#2a-program-shapes-what-runs-today):
  admitted shapes, bounded qualification and explicit refusals.
- [Prompt calculus](design/workflow_lisp_prompt_calculus.md),
  [typed result/delivery contract](design/provider_result_delivery.md),
  [parametric types](design/workflow_lisp_parametric_type_system.md) and
  [local procedures](design/workflow_lisp_let_proc_local_proc_refs.md): focused authoring rules.
- [Command adapter contract](design/workflow_command_adapter_contract.md):
  explicit external-tool/closure boundaries and validation.
- [Language server setup](workflow_lisp_language_server_setup.md): supported
  editor use; evaluated F2 remains **OPEN_NOT_WAIVED**.

Use this guide for authoring judgment. Use
[Capability Status Matrix](capability_status_matrix.md) for current
availability and copy-safety status. Use the component-contract docs for
current behavior. Future/deferred surfaces require their focused accepted
design and selection gate; the historical unified proposal selects no work.
Use `specs/` for normative runtime and DSL behavior.

The Design Delta family (`workflows/library/lisp_frontend_design_delta/`) is
deprecated, apart from its reusable library procedures. Do not start new work
from it, and read
[Workflow Lisp Runtime-Native Drain Authoring](design/workflow_lisp_runtime_native_drain_authoring.md)
as a historical checklist for that family's shape. Write a new workflow in the
[default one-file style](#default-style-one-file). Start current authoring from
[`improve_experiment_proposal.orc`](../workflows/examples/improve_experiment_proposal.orc)
for a `std/improve` review loop, or the
[complete lifecycle recipe](#a-complete-235-recipe-compile-run-resume-report-invalidate).
[`reviewed_change.orc`](../experiments/orc_vs_single_call/workflows/reviewed_change.orc)
targets 2.41. For serial candidate selection use the [2.41 suite copy](lisp_library_reference.md#generate-candidates-and-select).
The [frozen 2.35 source](../experiments/orc_vs_single_call/workflows/best_of_n.orc)
requires `v0.2.1`. The [experiment recipe](../experiments/orc_vs_single_call/README.md)
supplies manifests and workspace prerequisites. Keep historical results
with their original inputs and [matching release](#migrating-from-an-older-target).

Use the retired [Workflow Drafting Guide](workflow_drafting_guide.md) only to
translate or audit historical YAML/YML definitions and evidence. It is not an
authoring or runtime route.

Ordinary `run` accepts a path whose suffix
compares case-insensitively as `.orc` and rejects every other source with
`.orc required` before creating state. Python authoring uses `py build/check/run`
to generate and validate ordinary `.orc` first. The production YAML parser and PyYAML
runtime dependency are removed. `report` and the dashboard refuse persisted
legacy runs with `workflow_execution_profile_retired`. Old workflow profiles
refuse `resume`, force-restart and invalidation with
`workflow_execution_profile_retired` before changing retained run contents.
Native `prompt resume` remains separate. The
[executable support boundary](../specs/cli.md#executable-support-boundary)
owns the exact refusal and retained-release limits.

If new work needs a form that the current `.orc` frontend does not support, do
not create a lower-level or YAML workflow as a workaround. Record a capability
gap so the missing surface can be designed and implemented deliberately.

For historical migration review, preserve the captured YAML baseline and its
computed parity evidence. Do not attempt to rerun the retired source or infer
parity merely because an `.orc` version compiles.

## Editor Diagnostics And Navigation

The features below work on any saved source at target 2.41, the one target,
which runs on the evaluated runtime. What stays open is the formal
qualification F2 (**OPEN_NOT_WAIVED**): the server's diagnostics are not yet
proved equal to the CLI's, so treat them as editor help and let `compile` or
`run --dry-run` decide. See the
[language-server owner](design/workflow_lisp_language_server.md) and
[capability matrix](capability_status_matrix.md) for exact scope.

The optional Workflow Lisp language server gives an editor compiler
diagnostics, go-to-definition, find-references, hover, an outline, completion
and highlighting for `.orc` files. The
[setup guide](workflow_lisp_language_server_setup.md) owns how to install and
start it, what each request covers and what answers nothing; in Neovim the
checkout's `editors/nvim` plugin starts it with the options found for each
file ([Neovim](workflow_lisp_language_server_setup.md#neovim)). The server
writes no workspace files. What to keep in mind while authoring:

- **Save first.** The server compiles the file on disk on open and on save,
  through the production full-Stage-3 path, never the unsaved buffer.
  Diagnostics are those of the saved text and disappear on an unsaved edit.
  Go-to-definition, find-references, hover, the outline and the name colours
  come only from a current successful compile of the saved text; in an
  unsaved, compiling or failing file they answer nothing (hover says why).
- **Completion keeps answering.** In an unsaved, compiling or failing file it
  offers the names of the file's last good compile, and first the fields and
  keywords that fit at the cursor
  ([Completion](workflow_lisp_language_server_setup.md#completion)). A name
  offered there is a suggestion, not a check: the next save's diagnostics
  decide.
- **Answers are compiler facts, joined by exact span.** A name is never
  matched by spelling, so a same-spelled token proves nothing; a name inside a
  macro's arguments or expansion answers nothing. The tables of
  [go-to-definition](workflow_lisp_language_server_setup.md#what-go-to-definition-covers),
  [find-references](workflow_lisp_language_server_setup.md#find-references),
  [hover](workflow_lisp_language_server_setup.md#hover) and
  [highlighting](workflow_lisp_language_server_setup.md#highlighting) say
  which names answer.
- **Usually one diagnostic per compile.** The compiler stops at its first
  blocking error.
- **Restart on configuration drift.** A changed manifest, source root or
  workspace root needs a server restart
  ([Freshness And Restart Rules](workflow_lisp_language_server_setup.md#freshness-and-restart-rules)).

Not provided: analysis of unsaved text, multi-diagnostic recovery,
incrementality, rename and formatting
([Current Limits](workflow_lisp_language_server_setup.md#current-limits)).

Before copying a checked-in `.orc` example or fixture, check
`docs/workflow_lisp_route_readiness_registry.json`. Registry labels provide
the copy-safety and route/readiness classification: `wcc_default` records
historical WCC/schema-2 evidence, `legacy_schema1_compat` is historical compatibility evidence,
`evaluated_execution` is checked closed-program evidence for a registered
evaluated entry target, `migration_candidate` is not a promotion claim, and
`stale_needs_update` is not current guidance. Old flat entries are now `historical_negative` with no executable readiness
or flat metadata; preserved route labels do not permit launch. Evaluated evidence uses the
public CLI and checked closed artifact, with both flat lowering fields unset.
The registry remains v1. Its label does not select runtime behavior or certify
editor support; `copy_safety` and direct owner evidence still govern guidance. Leaf compile/runtime
labels are useful progress evidence, but they are not promotable
workflow-family evidence.

Migration promotion checklist:

- Treat compile, typecheck, lower, shared validation, and dry-run as necessary
  evidence, not as promotion approval.
- Require output contract parity, terminal-state parity, artifact parity, and
  resume/reuse parity against the characterized historical baseline.
- Treat `non_regressive` values in preserved reports as frozen historical
  evidence; do not edit or regenerate them.
- Keep structured bundles, typed artifacts, runtime state, and variant proof as
  authority. Do not route migration behavior through reports, stdout, pointer
  files, or `expanded.debug.yaml`.
- Do not expose compiler-generated write roots or result-bundle paths as public
  entrypoint inputs. Debug projections may show generated bindings only with
  origin metadata.
- Do not treat `output_bundle` fields as variant-specific proof. Use
  `variant_output`, `match` proof, `requires_variant`, or a compiler-owned
  validator/projection that establishes equivalent proof.
- Keep review decisions and terminal loop results separate. `REVISE` must run a
  revise/fix path or exhaust explicitly; it is not completion.
- Validate schema-backed JSON, such as carried review findings, before it is
  published to loop state and again before it is consumed after resume.
- Evidence paths are produced by workflow, checks, or materializer steps.
  Review providers inspect and judge evidence, but they should not author
  evidence identity. Do not put consumed evidence paths such as `checks_report`
  in provider output contracts unless the provider actually produces that
  artifact; carry them from state or inputs when terminal results need them.
- When a provider already owns a validated structured-output bundle path, use
  `provider-bundle-path` to expose a typed relpath view such as
  `selection_bundle_path`; do not add a helper script or pointer file that only
  echoes the same bundle identity.

The manifest-driven parity generator is retired. Preserved per-target JSON and
Markdown reports remain immutable historical evidence, not current route
authority. For current claims, validate
`docs/workflow_lisp_route_readiness_registry.json` and run the direct owner
compile/runtime/resume tests cited by the selected registry entry.

Choose new examples from the workflow
catalog's [copy-safety table](../workflows/README.md#which-example-should-i-copy).
The earlier examples that targeted DSL 2.14 or 2.23, such as
`review_revise_design_docs.orc` and `kiss_backlog_item.orc`, are now test
fixtures under `tests/fixtures/workflow_lisp/retired_examples/`; release
`v0.1.0` runs them.

## Core Rule

Start with the result the user needs. What would a workflow add to one
call? An executable check can catch a wrong answer. Independent candidates
can expose alternatives. If the task is to pick the best candidate, a final
rewrite can undo the selection. Return the winner directly. If two drafts
have complementary strengths, judge a synthesis against the better draft
before replacing it.

Use workflows for public run, resume, invocation and publication boundaries.
Compose typed provider and command results with procedures, pure helpers
and bounded control. See [Section 13.3](#133-improve) for review and revision.

## Default Style: One File

Before using a provider, [check its access policy](../specs/providers.md#provider-access-decision)
and [choose a trusted workspace and inputs](../specs/security.md#provider-access-threat-model).
Ordinary providers run with host access and can modify files, including run
records. A dry run checks bindings without launching the provider.

Write a workflow so that it reads top to bottom in one `.orc` file. This is
the default for new workflows; step outside it only for a reason listed below.

- **Prompts** are `defprompt` declarations in the source
  ([Authoring Prompt Fragments](#authoring-prompt-fragments)), not prompt
  externs with a `prompts.json` and a file per prompt.
- **Fixed data** (the models of a panel, the documents every call reads, the
  rules every prompt carries) is written as literals with `list` and `record`,
  not loaded from an input file.
- **Inputs** are only what changes from one run to the next, such as the
  document under review or the output directory. Give `--input NAME=VALUE`
  for each; no input file is needed.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule panel) (export run)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defrecord Reviewer (dir String) (model String))

  (defprompt review (:fills (document :text) (dir :text)) -> Report
    "Review the document at {document}. Write your report to review.md in your current directory. Your result is the path {dir}/review.md.")

  (defprompt synthesize (:fills (reports :value List[Report])) -> Report
    "Read the reviews at {reports} and write one synthesis to reviews/synthesis.md. Your result is that path.")

  (defworkflow run ((document String)) -> Report
    (let* ((reviewers (list
             (record Reviewer :dir "reviews/r1" :model "claude-opus-5-5")
             (record Reviewer :dir "reviews/r2" :model "claude-sonnet-5-5")))
           (reports
             (list/map-effect ((r reviewers)) :max 4 :parallel 2 :workspace r.dir
               (provider-result providers.claude :model r.model :effort "high"
                 :prompt (review :document document :dir r.dir)))))
      (provider-result providers.claude :model "claude-opus-5-5" :effort "high"
        :prompt (synthesize :reports reports)))))
```

Save `panel.orc` and the provider binding below in a trusted workspace.
Replace the example path with a readable document. The final command can
spend three calls with an authenticated `claude` on PATH.

```bash
mkdir -p reviews/r1 reviews/r2
python -m orchestrator run panel.orc --input document=/absolute/path/paper.pdf --dry-run
python -m orchestrator run panel.orc --input document=/absolute/path/paper.pdf
```

What stays outside the file, and limits to know:

- The provider binding. `providers.json` beside the source maps each
  `providers.<name>` to a provider template
  (`{"providers.claude": "claude_unrestricted_workspace"}`) and is found
  without a flag ([CLI](../specs/cli.md)). A call bound to
  `claude_unrestricted_workspace`, `agy` or `pi` (plain, or in the task turn of a
  two-turn call) can be messaged while it runs, unless the run is started with
  `--no-chat` ([watch a running run](workflow_monitoring.md#watch-a-running-run)).
- A string literal cannot span lines, so an inline prompt is one line of
  source: write a paragraph break as `\n`. Only `\\`, `\"`, `\n` and `\t` are
  valid escapes; any other backslash (such as LaTeX `\kappa` or regex `\d`)
  refuses with `frontend_parse_error` (`invalid string escape`) unless escaped
  as `\\`.
- `(defmodule name)` must match the file path under the source root (default:
  the file's own directory, so `(defmodule panel)` lives at `panel.orc`;
  nested module segments use `/`, as in `std/ask`), or `compile` refuses with
  `module_path_mismatch`.
- A prompt fill is a name or a field (`round`, `r.dir`), not an expression.
  Bind a computed value with `let*` first: `(next (+ s.round 1))`, then
  `:next next`.
- A directory named by `:workspace` must exist before the run starts.
- Only one admitted run executes in a physical workspace at a time
  (`workspace_run_already_active`, [CLI, "Workspace execution ownership"](../specs/cli.md#workspace-execution-ownership)).
  Changing `--state-dir` does not bypass this lock; concurrent runs require
  separate workspaces (such as git worktrees or clones).

Use the other forms when one of these holds:

| Reason | Form |
| --- | --- |
| The prompt is long enough that one line of source hides it, or several workflows share it | A [prompt extern](#prompt-externs) with an `asset_file` |
| The prompt text is produced in the workspace or at run time | A prompt extern with an `input_file` |
| The call needs its own `:inputs`, `:prompt-dependencies` or `:returns` | An extern-backed `provider-result` call |
| The result is the final assistant reply | [Plain text](#plain-text-and-checked-results) on an eligible transport |
| The provider already has a skill or built-in that returns text | A [native command](#native-provider-commands) such as `(providers.codex /review focus)` |
| The data is large, or changes between runs | A workflow input, given with `--input` or `--input-file` |

## Plain text and checked results

Choose delivery in the prompt. The same rules apply to a provider and to an
ordinary Agent turn, both in callable form and with `provider-result`.

| Prompt | Result |
| --- | --- |
| `(providers.codex "Give a headline.")` or `(writer "Give a headline.")` for an Agent | Exact terminal assistant text as `String` |
| `(defprompt brief (:fills) "Give a headline.")` | The same text mode for `(writer (brief))` or `(provider-result writer :prompt (brief))` |
| `(defprompt title (:fills) -> String "Give a headline.")` | Checked JSON string |
| `(defprompt data (:fills) -> Value "Give the findings.")` | Checked opaque JSON, including objects, lists, scalars and null |

Text preserves quotes, spaces, newlines and even an empty reply. The five
characters `"yes"` stay five. A checked bundle containing the same JSON
string decodes to the three characters `yes`. Text leaves `true`, numbers
and fences untouched. It adds no result instructions, output path,
materialization or correction turn. Ordinary fills and documents still apply.
Use an explicit checked contract for decisions or a required output file.

[Check the access policy](../specs/providers.md#provider-access-decision)
and [workspace trust rules](../specs/security.md#provider-access-threat-model)
first. Built-in Codex can bypass approval and sandbox checks. Work in a
trusted directory with package 0.5.0. Save these two programs beside a shared
`providers.json` containing `{"providers.codex":"codex"}`.

Save as `reply.orc`. Both applications go through one `Prompt[String]`
parameter. Their declarations determine delivery through imports, aliases,
specialization and forwarding, including `std/ask`. The workflow's return
type supplies no arrow.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule reply) (export run)
  (defprompt brief (:fills) "Reply with the word yes in double quotes.")
  (defprompt checked (:fills) -> String "Return the word yes.")
  (defproc ask-once ((question Prompt[String])) -> String
    (provider-result providers.codex :prompt question))
  (defworkflow run () -> List[String]
    (let* ((raw (ask-once (brief)))
           (decoded (ask-once (checked))))
      (list raw decoded))))
```

Save as `turns.orc`. The same Agent starts a conversation with a literal
and continues it with an explicitly checked prompt.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule turns) (export run)
  (defprompt title (:fills) -> String "Give that reply a short title.")
  (defworkflow run () -> String
    (let* ((writer (agent providers.codex))
           (first (writer "Describe a sunrise.")))
      (provider-result writer :prompt (title)))))
```

```bash
python -m orchestrator run reply.orc --dry-run
python -m orchestrator run turns.orc --dry-run
```

Check the `[provider_result_mode]` lines on stderr for `text` and `checked`.
Dry runs launch no provider. To execute either program, use an authenticated
`codex` on PATH and repeat its command without `--dry-run`. Each run can
spend two model calls. Model replies may vary.

**Transport limits.** Ordinary calls on built-in `codex` and `codex_metered`
use the metered exec JSONL stream. Ordinary `codex_plain` lacks terminal evidence.
Unsupervised text Agent turns require fresh and continuation support. The
built-in `codex_plain` also supports those turns. The
`codex_exec_jsonl_stdout` metadata check gates a keyed app-server RPC bridge.
It checks command, model and effort, saves the session locator before sending
input and uses the ordinary `danger-full-access` policy. Managed read-only
turns have separate rules and require checked results. Keep the ordinary text
publisher outside the lead scope and on its own allocation.

Text is unavailable on Claude, Pi, workflow overrides, open input, forks,
session append, managed work and any Agent allocation shared with it. For
these routes use an eligible checked contract. An observed text source
needs the same Codex stdout stream. The reviewer must
use a checked prompt. [Installed checks](../specs/providers.md#ordinary-text-delivery)
cover a modified read-only Codex 0.180.0 invocation and read-only keyed turns.
CLI, observation and crash recovery checks use stand-ins. These installed
probes establish extraction and correlation for the tested routes only.

**Failures.** A text prompt with `:out` fails with
`provider_text_output_slot_unsupported`. Phased, two-turn or materialization
options fail with `provider_text_delivery_unsupported`. Projecting its bundle
path fails with `provider_bundle_path_source_invalid`. An unsupported
adapter or mode fails preflight with `provider_final_text_unsupported` before
launch. A missing or ambiguous terminal response after dispatch cannot
commit. Inspect the transport error for `provider_final_text_missing`.
An ordinary provider call with a missing checked bundle fails with
`provider_result_missing`. For a completed Agent turn with a missing or
invalid checked bundle, the first turn fails with `provider_result_invalid`
and a continuation fails with `agent_turn_result_invalid`.
See [ordinary calls](../specs/dsl.md#ordinary-provider-and-agent-results)
and [checked contracts](#8-structured-provider-results).

## Native provider commands

Put a bare slash command after the provider. `(providers.codex /review focus)`
starts a native review and returns a `String` you can pass to the next step.
The bare command uses `slash/1` and the coordinator writes its JSON result.
`(providers.codex "/review")` sends the quoted slash as ordinary prompt data
and selects [plain text](#plain-text-and-checked-results).

[Install the orchestrator](../README.md#try-it). In a trusted Git repository,
save this as `review.orc` and run the commands below from the same directory.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule review) (export run)
  (defworkflow run ((focus String)) -> String
    (providers.codex /review focus)))
```

Place `{"providers.codex":"codex"}` in `providers.json` beside it.
The dry run checks the binding for every compiled call, even in branches
that won’t run. The second command needs an authenticated `codex` on `PATH`
and can spend a model turn.

```bash
python -m orchestrator run review.orc --input 'focus=Check the pending changes for regressions' --dry-run
python -m orchestrator run review.orc --input 'focus=Check the pending changes for regressions'
```

This workflow requires `focus`. Use `--input 'focus='` for the uncommitted
diff, or write `(providers.codex /review)` in a workflow that needs no input.
Any nonempty argument becomes custom review instructions on stdin. Codex omits
the nested review’s usage, so `--max-cost-usd` refuses `/review` before launch.

| Task | Expression |
| --- | --- |
| Review uncommitted changes | `(providers.codex /review)` |
| Invoke an installed Codex skill | `(providers.codex /skill:triage focus)` |
| Invoke a Claude Code skill with a time limit | `(providers.claude /triage focus :timeout-sec 120)` |
| Read Claude Code's context report | `(providers.claude /context)` |
| Invoke an Antigravity skill | `(providers.agy /triage focus :model "gemini-4-hydrogen" :effort "low")` |
| Invoke a Pi skill | `(providers.pi /skill:triage focus :model "gpt-6-luna")` |
| Apply a Pi prompt template | `(providers.pi /triage focus :model "gpt-6-luna")` |

To try another row, map its provider name to the corresponding built-in in
`providers.json`, for example `{"providers.agy":"agy"}`. Replace `triage`
with an installed resource. Choose a model and effort available to your
account (`agy models` for Antigravity). Pi requires an explicit model and
uses user-level skills and templates.

- Use a provider binding or a `Provider` parameter. Keep the command fixed
  in source. Pass at most one pure `String` expression, such as
  `(string/concat "Check " file)`. Bind the result of an earlier effect with
  `let*` first. The only call options are `:model`, `:effort` and `:timeout-sec`,
  after the argument.
- Check the [dispatch table](../specs/providers.md#native-provider-commands)
  before running. An unsupported route fails with `provider_slash_unsupported`.
  Only the CLI can resolve installed names. A typo can cost a turn, and
  changing an installed skill can change a new attempt without changing
  the workflow digest.
- Leave [automatic retries](../specs/providers.md#retry-inside-a-run) off
  for skills that must run only once. A retry can repeat work left by a
  timed-out command. Check the workspace before resuming a failed call.
- Native commands keep input closed even with `--chat`. For a typed record,
  output file or checked result, use a
  [structured provider call](#8-structured-provider-results). A
  [periodic skill checker](#179-let-a-reviewer-choose-a-skill-argument)
  has separate admission and a dedicated session.

## Runtime-Native Authoring Direction

For new high-level Workflow Lisp, pass typed domain values by default and let
lowering/runtime own execution mechanics.

Preferred authoring shape:

- provider calls render supported scalar, record, relpath, exact
  `Value`, and recursively renderer-admitted `List[T]` values from `:inputs`
  at the prompt consumer seam; other composite shapes require an implemented
  checked route;
- private runtime context, generated paths, checkpoint identity, and write roots
  are hidden from public entrypoints and ordinary user-facing calls;
- deterministic local reshaping uses pure typed projection instead of Python;
- durable resource changes require an admitted, reviewed effect; and
- prompt text, public summaries, observability, and compatibility files are
  renderings at consumer seams.

For example, the high-level call should usually be:

```lisp
(run-work-item item)
```

not:

```lisp
(run-work-item item item-ctx state-root artifact-root summary-path)
```

The checked builder may supply an admitted private helper context without
exposing runtime bookkeeping as a public authored input. Its typed ownership
and exact source provenance remain inspectable; historical flat IR projection
is not part of current execution.

## Prompt Externs

Write a prompt as an inline `defprompt` by default
([Default Style: One File](#default-style-one-file)); use a prompt extern for the
cases that section lists.

Prompt externs are compile-time build bindings, not workflow-boundary inputs.
They tell the Workflow Lisp frontend which shared provider prompt source field
to emit when a workflow refers to a named prompt extern.

- String shorthand means `asset_file`.
- Use `asset_file` for reusable library prompts and other workflow-source-owned
  prompt assets.
- Use explicit `input_file` object bindings for workspace-owned or
  runtime-generated prompt material.
- Path-root enforcement and prompt-read diagnostics belong to the shared
  provider/runtime layer. `run` (before its first call) and `run --dry-run`
  also check that each `asset_file` prompt and each provider template the
  program uses exists ([CLI, "Extern targets"](../specs/cli.md#evaluated-execution-target-235));
  `compile` does not.

Examples:

```json
{
  "prompts.implementation.execute": "prompts/implementation/execute.md",
  "prompts.project.review": {
    "input_file": "prompts/workspace/project-review.md"
  }
}
```

## 1. Mental Model

Think in five layers.

| Layer | Author concern | Typical `.orc` forms | Runtime/lowering concern |
| --- | --- | --- | --- |
| Types and contracts | What values exist? | `defpath`, `defenum`, `defrecord`, `defunion`, `defschema` | Contracts, path safety, artifact shapes |
| Procedures and workflows | Which boundary is public, and what behavior is internally reusable? | `defworkflow`, `defproc`, `defun`, `call`, `let*` | Public run/resume identity, graph structure, procedure lowering, workflow calls |
| Structured results | What did a provider or command produce? | `provider-result`, `command-result`, `match` | Output validation, prompt contract, variant proof |
| Effects | What work occurs? | Admitted `provider-result`, `command-result`, calls and path-mode `run-ref` | Effect identity, validated results, memo commits |
| Runtime substrate | How is it executed? | Usually not hand-authored | Core AST, semantic IR, snapshots, bundles, artifacts |

Within the admitted feature scope,
the compiler elaborates and checks `.orc` source into a
closed program; the evaluator computes its values and memoizes its effects.
The checked `closed_program.json` is execution authority. The memo is effect
result authority, and `state.json` is a derived view. The
[evaluated-execution design](design/workflow_lisp_evaluated_execution.md)
owns the full model.

Ask these first:

- What typed input does this workflow receive?
- What typed result does it return?
- Does this need durable public run/resume/invocation/publication identity, or
  is it an internal procedure or pure helper?
- Which provider, command, filesystem, state, or ledger effects occur?
- Which result is fixed-shape state and which result is an outcome union?
- Where should variant proof be established?
- Which state transition is being performed?

If the answer starts with "I need a step that checks whether a file exists,"
step back. You probably need a typed result, a transition, or a certified
adapter.

## 2. Availability Model

Use the [Capability Status Matrix](capability_status_matrix.md) to distinguish
implemented, library-provided, designed, future and legacy surfaces. Workflow
Lisp in package 0.5.0 admits only target **2.41**. Every module of a source graph declares
`(:target-dsl "2.41")`, including dependencies supplied as typed programs or
compiled bundles, and it selects evaluated execution. A 2.35–2.40 header refuses
at `compile`, `run`, dry-run, imports, REPL load, LSP analysis and the Python
frontend; see [Migrating from an older target](#migrating-from-an-older-target).
Headers below 2.35 refuse as before; historical source is preserved as evidence
and no header or run conversion is performed. A heading in this guide that
carries a target number records when that capability arrived; all of them are
part of 2.41. [Section 2A](#2a-program-shapes-what-runs-today) owns the current
shape limits.

The shared authoring surface includes declarations (`defenum`, `defpath`,
`defrecord`, `defunion`, `defschema`), modules/imports/exports, `defworkflow`,
`defproc`, `defun`, bounded deterministic macros, `let*`, strict-`Bool` `if`
and `cond`, `match`, `loop/recur`, the closed pure operator and list surfaces,
`call`, `provider-result`, `command-result`, and fully applied `defprompt`
fragments, which a procedure can take as a `Prompt[T]` parameter
([Roles](#roles-bind-a-provider-once)). A checked prompt may own one required UTF-8 file
through an output slot. See the effect admission limits in Section 2A
before using any library helper.

The surface also includes `agent`, which allocates a run-local
`Agent`, and `provider-result` on an `Agent`, which takes one turn in that
agent's native conversation. Both compile and run; the bounded four-turn
comparison (PQ-1c) observed 1.4 to 1.7 times the plain-handoff cost, no
invalidation across committed turns, and made no quality claim. See
[Agent sessions](#agent-sessions-target-238).

Native transportable results need no one-field record wrapper: use the actual
scalar, enum, path, optional, list, map, record, union or exact opaque `Value`
contract. Optional typed guidance uses
`(result T :description ... :format-hint ... :example ...)`; examples are
typed pure constants and safe path examples need not exist at compile time.
Exact `Value` permits description/format guidance, but not an example.

Procedure composition remains compile-time-only: `ProcRef[...]`,
`(proc-ref ...)`, `bind-proc`, and `WorkflowRef[...]` are specialized before
execution. They cannot cross transport seams, become provider-produced values,
or survive in runtime state. Generic `defproc` is supported; generic
`defworkflow`, dynamic runtime dispatch and runtime closures remain outside
current authoring.

`let-proc` binds one or several local procedures
([W3](design/workflow_lisp_write_once.md#63-language-changes-to-let-proc)),
with inferred lexical captures and incomplete signatures
inferred from exactly one authored direct consumer site. Complete signatures
retain reuse. Nested local definitions and recursion remain excluded. See
[Section 13.3](#133-improve) for the maintained proposal recipe.

The [macro contract](design/workflow_lisp_macro_surface_contract.md),
[parametric type contract](design/workflow_lisp_parametric_type_system.md), and
[local-binding contract](design/workflow_lisp_let_proc_local_proc_refs.md)
own their detailed language limits. Historical YAML migration records preserve
captured baselines and parity evidence; they do not select a current runtime
route.

### Migrating from an older target

Package 0.5.0 runs target 2.41. For an existing run, keep the original source,
manifests, workspace and provider environment. Use the matching full build
in a separate environment to continue it. Check the [recovery limits](../specs/versioning.md#targets-and-identity)
for the run family.

| Recorded target | Build for continuation |
| --- | --- |
| 2.35–2.39 | `v0.2.1` |
| 2.40 | `archive/last-2.40-b014f8486` (local package 0.4.1) |

Package 0.5.0 reads these histories with `report`, the dashboard and the
monitor. Use `input get` to inspect a pending host question. Live controls,
messages and forks are unavailable. `resume` with
or without `--accept-changes`, `invalidate`, `input answer`, `input cancel`
and `repl --run-id` refuse with `run_target_retired` and exit 2 before any
lock, compilation or write. In an open REPL, `:attach` prints the refusal and
keeps the session open. Start a new run from migrated source. Never retarget
a saved run.

Source at 2.35–2.40 refuses with `workflow_execution_target_retired` for
the entry of `compile`, `run` or `run --dry-run`. Other modules, typed imports,
REPL `:load`, LSP analysis and the Python frontend use `target_dsl_unsupported`.
Migrate a working copy of the entire graph, including libraries, generated
Python sources and pinned children. Keep historical fixtures and release
inputs intact.

**Review every omission before changing headers.** Inspect declarations and
callable literals, including those introduced by macros and passed through
roles. To preserve JSON from a prompt with no arrow, write `-> Value`. To
preserve a checked string literal, replace the literal with an application
of a zero-fill prompt. Double literal braces in the template.

```lisp
(defprompt literal (:fills) -> String "Return {{name}}.")
(providers.codex (literal))
```

Keep an omission only for intentional [plain text](#plain-text-and-checked-results)
on a supported route. Review host questions, reviewer prompts and managed
calls separately. A header change alone can change the result or prevent
dispatch.

For a source below 2.40, the legacy script can prepare an intermediate
copy. Run it from the repository root of the matching 2.40 checkout with
that checkout on `PYTHONPATH`. Supply a working file or directory.

```bash
python scripts/migrate_orc_sources.py --check PATH
python scripts/migrate_orc_sources.py PATH
```

The check exits 1 when it finds changes. The second command rewrites files
in place to **2.40**. It removes old `:lowering` and pre-2.39 `:effects`
clauses and can rewrite loop binders and embedded test or experiment sources.
Read the diff. The final migration is manual.

1. **Header.** Write `(:target-dsl "2.41")` in every module after reviewing
   delivery. Rebuild typed imports and regenerate Python output. Compile
   the graph and use `run --dry-run` with the actual manifests and inputs.
2. **Reserved names.** `agent` is a form and `Agent` a type; rename a
   definition that uses either name (`prelude_type_name_reserved` for a type).
3. **`:lowering`.** Delete every `:lowering` clause; one that remains refuses
   with `proc_lowering_annotation_invalid`. Every procedure now composes
   inline in its caller. A procedure that an older target lowered as a private
   workflow (by `:lowering private-workflow`, by the default `auto`, or when
   called in a loop) computes the same result inline, under different step
   identities. For a deliberate call boundary, write a `defworkflow` and
   `call` it ([procedure contract](#procedure-contracts-at-target-239)).
4. **`with-phase` and private heads.** Import `with-phase` from `std/phase`; a
   bare `with-phase` refuses with `procedure_call_unknown`. A hand-written
   `__with-phase__` or `__generated-relpath-seed__` refuses with
   `private_form_not_admitted`; for the second write
   `(path/join-under PathType "name")`.
5. **`request-input`.** Give it `:returns T`, or a prompt that declares a
   return contract; the one-question `(request-input question)` refuses with
   `request_input_keyword_invalid`. Its result is a `HostReply`, imported
   from `std/host` ([Durable Host Input](#durable-host-input)). Steps 4 and 5
   are reported by position in the source.
6. **`std/improve`.** The call is `(improve initial review revise limit)`. A
   five-argument call refuses with `procedure_arity_mismatch`, and the message
   names the edit: remove the `inputs` argument and capture it in the local
   `review` and `revise` hooks
   ([example](lisp_library_reference.md#target-239-local-hooks)).
7. **`:effects`.** The clause is now optional and a checked upper bound on the
   procedure's transitive effects, a hook's effects included. A clause written
   for the older exact rule on a procedure that takes a hook lists only the
   body's own effects and refuses with `procedure_effect_ceiling_exceeded`.
   Delete the clause to infer the effects (the script deletes every `:effects`
   clause of a module below 2.39), or keep one where you want the bound:
   `:effects ()` means "stays effect-free".
8. **Python sources.** `TARGET` defaults to `"2.41"`, the only accepted value;
   remove an older `TARGET` or set it to `"2.41"`.

A single-binding `let-proc` with an explicit `:captures` list still compiles
and needs no edit. The forms of [Section 13.1](#131-removed-forms) refuse with
`form_retired`, as they did before. A path-mode `run-ref` child is compiled
from its pinned commit: when that commit holds older-target source the child
does not compile, the parent run fails at that step with
`trial_program_compile_rejected`, whose message carries the child's own
refusal, and no child run is created; pin a commit with migrated source.

Before, a 2.35 module with one hook-taking procedure (`review.orc`):

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.35")
  (defmodule review)
  (export run)

  (defproc apply-step ((step ProcRef[Int -> Int]) (value Int)) -> Int
    :effects ()
    :lowering inline
    (step value))

  (defproc measure ((value Int)) -> Int
    :effects ((uses-command measure))
    :lowering inline
    (command-result measure :argv ("python" "measure.py") :returns Int))

  (defworkflow run ((value Int)) -> Int
    (apply-step (proc-ref measure) value)))
```

With only the header changed it refuses at the first `:lowering`; with the
`:lowering` clauses also removed it refuses at `apply-step`, whose `:effects ()`
does not cover the command its hook runs. After the script, or the same three
edits by hand, it compiles:

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule review)
  (export run)

  (defproc apply-step ((step ProcRef[Int -> Int]) (value Int)) -> Int
    (step value))

  (defproc measure ((value Int)) -> Int
    (command-result measure :argv ("python" "measure.py") :returns Int))

  (defworkflow run ((value Int)) -> Int
    (apply-step (proc-ref measure) value)))
```

Before and after, the module needs a `commands.json` beside it that binds
`measure`, for example
`{"measure": {"stable_command": ["python", "measure.py"], "closure": ["measure.py"]}}`;
without it the compile refuses with `command_adapter_missing_contract`.

## 2A. Program Shapes: What Runs Today

Values are evaluated in lexical scope; they are not stored as generated steps.
Effects execute in source order and are recorded in `memo.jsonl`. A committed
effect is reused on resume. The public shape evidence lives in
[`tests/test_workflow_evaluated_totality.py`](../tests/test_workflow_evaluated_totality.py)
and [`tests/test_workflow_evaluated_programs.py`](../tests/test_workflow_evaluated_programs.py),
not in the historical flat-route workaround catalogue.

| Shape | Current guidance |
| --- | --- |
| Branches, nested loops, and helpers in loops | Compose admitted forms directly; selected branches are lazy and lexical bindings retain their scope. |
| Records, unions, lists, and repeated pure bindings | Keep typed native values; no flattening or value-as-step wrapper is needed to reach a command. |
| Effectful arguments and conditions | Admitted effects run in structural evaluation order, once per activation; boolean operators short-circuit. |
| Pure contexts | Keep `:on-exhausted` and pure `list/map` bodies effect-free; union reads still require proof. |
| Serial `list/map-effect` | Supply an explicit traversal bound and one admitted effect per body; for concurrent items use the bounded [parallel map](#173-parallel-map-target-237). |
| Decimal arithmetic | Use the closed numeric operator surface in Section 9A; mixed numeric types and non-finite results fail closed. |
| Path-mode `run-ref` | Admitted directly or through calls in effect-admitting branches, loops, budgets, seeds, `match` subjects and serial effect maps; retain pure-context restrictions. |

The admitted effects are commands (external tools and certified adapters),
portable composed providers, procedure/workflow calls and path-mode run
references. Portable providers admit extern `asset_file`/`input_file` prompts
and supported `defprompt` slots, including `:path :out`, but no
context binding/capture, managed job or secrets. A provider call may start
from an existing session
([Provider Calls From An Existing Session](#provider-calls-from-an-existing-session))
or take its output contract in a second turn of its own session
([Two-Turn Contract Delivery](#two-turn-contract-delivery)).

Live provider
supervision/peer groups and bundle-mode `run-ref` are unavailable
and refuse at build with `closed_program_gap`. The forms
listed in [Section 13.1](#131-removed-forms) and `trial` were removed and
refuse with `form_retired`.
Provider session artifacts and materialization attempts are also excluded.
Recursive calls and runtime closures remain excluded. Frontend/typechecking
may reject a source before this admission check; retargeting an old workflow
is not an acceptance guarantee. Exact scope is owned by
[evaluated execution §1.1](design/workflow_lisp_evaluated_execution.md#11-the-first-release)
and the [located-gap tests](../tests/test_workflow_lisp_closed_program_effects.py).

Public `compile` writes `closed_program.json` and `manifest.json`; `run`
evaluates that checked program, `resume` rebuilds it from the recorded recipe
and reuses committed effects, and `invalidate RUN_ID IDENTITY` cancels a
commit and every later commit for the next resume. Reports, dashboard and
monitor consume derived views. Exact persistence, IO and command contracts
live in [State](../specs/state.md#evaluated-execution-persistence-profile-target-235),
[Step IO](../specs/io.md#evaluated-command-and-provider-io-target-235),
[CLI](../specs/cli.md#evaluated-execution-target-235) and
[Versioning](../specs/versioning.md#version-gating-summary).

Every supplied command manifest row, even unused, and every used injected
binding needs a closure declaration. Flat maps give each row a `closure` array,
including `[]` when nothing is declared; the optional shared envelope supplies
common plus local paths to every row. Compilation records logical paths without
reading their contents;
execution binds the declared bytes and pins the interpreter for the run.
This declaration is not a sandbox. See the
[command closure contract](design/workflow_command_adapter_contract.md#command-closure-declaration)
and the complete lifecycle below.

### Static command arguments and shared closures

Omit `:argv` when the external-tool binding already names
the complete invocation:

```lisp
(command-result inspect :returns Inspection)
(command-result inspect :inputs () :returns Inspection)
(command-result inspect :inputs ((target task.path)) :returns Inspection)
```

These send no document, an empty `{}` document and a populated document,
respectively. Keep `:returns` explicit. Additional or dynamic arguments need
explicit `:argv`; the compiler cannot infer a tool's required argument count.
An explicitly empty `:argv ()` is an error. Certified adapters keep their
explicit `:adapter` route.

Use a flat command map for independent closures. If every command needs the
same files, use the opt-in envelope:

```json
{
  "$schema": "workflow-command-boundaries.v1",
  "shared_closure": ["tools/common.py"],
  "commands": {
    "inspect": {"stable_command": ["python", "tools/inspect.py"], "closure": ["tools/inspect.py"]}
  }
}
```

Every command receives common plus local files, including unused and certified
rows. An absent or empty local closure adds nothing; `null` is invalid. Local
`[]` cannot remove common files. All three envelope keys are required; flat
maps remain fully supported. See the [command contract](design/workflow_command_adapter_contract.md)
for validation and producer-owned import behavior. These forms normalize at
compilation; public `resume` still checks recorded source/configuration
currentness before reusing retained authority. Rewriting source or manifests
is a migration and does not promise cross-build resume.

### Freezing a check an agent must not change

When a command checks an agent's work, an agent of the same run can edit the
check script, and a later check then runs the weaker script. Freeze the check:
put it in a directory of its own, declare that directory, name the script in
the stable command, launch it with `python -I -B`, and add `"frozen": true`:

```json
{"check": {"stable_command": ["python", "-I", "-B", "checks/check.py"], "closure": ["checks"], "frozen": true}}
```

The run records the bytes of the declared closure before its first step
(`frozen_closures` in `run.json`), including any `__pycache__` inside the
directory. If they differ when the command is about to start again, or when
`resume` reaches its committed step, the run ends `failed` with
`frozen_closure_changed`, naming the file and both digests, and the check does
not start. Restore the file and `resume`, which continues with nothing
cancelled; no `--accept-changes` form accepts the change. Your own edit of a
frozen check, and adding, removing or changing a freeze, need a new run, and a
new run after a tamper takes the weakened bytes as its baseline, so restore the
files first. With an import, any change to an imported configuration that
holds a frozen binding (even a row added to a commands manifest it shares)
needs a new run, and the refusal says so.

Start the run with `PYTHONDONTWRITEBYTECODE=1` in its environment, so that the
agent's own Python, importing the check's helper or running the suite itself,
writes no cache into the frozen directory. If a refusal names a `__pycache__`
or `.pytest_cache` the run did not start with, remove it and `resume`.

Why each part of the recipe:

- **Its own directory, declared.** A file the script reads but the closure
  does not declare is not covered. Declaring the directory covers its helper
  modules and data. A script at the workspace root cannot have its directory
  declared without freezing the whole workspace: move it into a directory of
  its own. Declare the directory, not its modules one by one: Python can load
  a module from the `__pycache__` beside it, which only a directory entry
  fixes, so the run refuses to start (`command_boundary_manifest_invalid`)
  when a frozen row declares a Python module as a single file outside any
  declared directory.
- **The script in the stable command, inside the closure.** The run refuses to
  start (`command_boundary_manifest_invalid`) when a stable-command token of a
  frozen row exists as a path inside the workspace and no declared entry
  covers it. A link inside the declared directory is covered, wherever it
  points, since the directory's evidence hashes its target. A fixed argument
  naming a workspace directory is refused too: declare it, or move the
  argument from `stable_command` to `:argv`. Not checked: a dotted `-m` module
  (`-m checkpkg.__main__`), a script named by an absolute path outside the
  workspace, anything a wrapper script runs, and a path resolved from an
  item's directory in a parallel map. Name the script itself, by a path in the
  workspace.
- **`python -I`.** It leaves the script's directory, the user site directory
  and `PYTHON*` variables off the module path, so a module of the same name
  planted beside the script or a `usercustomize` under the home directory is
  not imported. It also means the script cannot import its sibling modules
  by name: keep the check in one file, or have it add its own directory to
  `sys.path`.
- **`-B`.** `-I` ignores `PYTHONDONTWRITEBYTECODE`, so without `-B` a check
  that imports a sibling writes a cache into its frozen directory and is
  refused at its next attempt.

**A pytest suite as the check.** pytest reads configuration from the
directories above the suite and writes a cache of its own, so the suite needs
a runner that pins both. Lay out `checks/` as a runner `check.py`, a
`pytest.ini`, a `conftest.py` and the held-out `tests/`; freeze the directory
with the same row (`"stable_command": ["python", "-I", "-B",
"checks/check.py"]`, `"closure": ["checks"]`, `"frozen": true`), and start the
run with `PYTHONDONTWRITEBYTECODE=1`. The runner:

```python
import json, os, sys
import pytest

here = os.path.dirname(os.path.abspath(__file__))
code = pytest.main(["-c", os.path.join(here, "pytest.ini"), "--rootdir", here, "-q",
                    os.path.join(here, "tests"), "--candidate", sys.argv[1]])
with open(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w") as out:
    json.dump({"passed": code == 0}, out)
```

- **`-c` and `--rootdir` pinned to `checks/`.** Without them pytest looks for
  its configuration and `conftest.py` above the suite: a `conftest.py` an
  agent plants at the workspace root then runs inside the check and can make
  it pass.
- **`pytest.ini` with `addopts = -p no:cacheprovider`.** pytest otherwise
  writes `.pytest_cache` into the frozen directory, and the next check is
  refused.
- **`conftest.py`** adds the `--candidate` option and loads the file under
  test from its path, so the candidate is an argument, not a frozen file.
- **The verdict in the output bundle, exit 0.** Write the fields the binding's
  result contract declares; a failing suite is a result (`"passed": false`),
  not a failed command.

Freeze only the verifier. Pass the files being checked as arguments (`:argv`
path values); they are expected to change, and the rule does not read them. Do
not freeze a command whose files an agent is meant to change (a test suite the
agent writes, a script it repairs); leave that row without the key, or split
the held-out part into its own frozen row.

What the rule does not do. It detects a change between comparisons; it does
not stop the write, and the agent runs as your user. A process an agent leaves
running can replace a frozen file after the comparison and restore it before
the check exits, and the record then shows the baseline digest; closing that
needs the check to run where the agent cannot write. The interpreter, what is
on `PATH`, and `run.json` itself, which holds the baseline, are not protected.
Confined children ignore the key, since their closures are pinned in their
image; a path child runs no command and is built with no commands manifest, so
the key never applies there. Contract:
[Step IO](../specs/io.md#evaluated-command-and-provider-io-target-235),
"Frozen closures".

<a id="a-complete-235-recipe-compile-run-resume-report-invalidate"></a>

### A complete recipe: compile, run, resume, report, invalidate

Everything below is the public fixture of
[`tests/test_workflow_evaluated_invalidate_smoke.py`](../tests/test_workflow_evaluated_invalidate_smoke.py)
(`test_public_compile_run_resume_invalidate_resume_keeps_provider_command_evidence`),
including the files it writes, the commands it issues and what it asserts.
`$T` is the workspace, the current directory of every command. Run the test to reproduce it.

The source at `$T/main.orc` exports `main::run`. One command feeds
one provider, with a typed `String` input.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String)) -> Result
    (let* ((built (command-result build :argv ("python" "command.py" message) :returns String))
           (review (provider-result providers.review :prompt prompts.base
             :inputs (message built) :model "chosen-model" :effort "low" :returns Result)))
      review)))
```

**Command** (`$T/command.py`): appends its argv to `command-requests.jsonl`
and writes its result, a JSON string, to the file named by
`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` (workspace-relative for a command).

```python
import json
import os
import sys
from pathlib import Path

with Path("command-requests.jsonl").open("a", encoding="utf-8") as stream:
    stream.write(json.dumps({"argv": sys.argv[1:]}, ensure_ascii=False) + "\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(
    json.dumps("command artifact ñ", ensure_ascii=False), encoding="utf-8"
)
```

**Manifests**: the command boundary with its closure, the provider extern
and the prompt extern. The prompt is an extern, not an inline `defprompt`,
because the recipe reproduces the test's fixture as it is.

```json
// $T/commands.json
{"build": {"stable_command": ["python", "command.py"], "closure": ["command.py"]}}
// $T/providers.json
{"providers.review": "codex"}
// $T/prompts.json
{"prompts.base": {"asset_file": "prompt.md"}}
```

`$T/prompt.md` holds `ASSET SOURCE`. The provider is a stand-in: `_fixture()`
in [`tests/test_workflow_evaluated_providers.py`](../tests/test_workflow_evaluated_providers.py)
writes `$T/bin/codex` (its `SHIM` text behind a `#!<python>` line, mode
0700). It reads the prompt on stdin, appends the request to `requests.jsonl`
and writes `{"ok":true,"extra":7}` to the absolute
`ORCHESTRATOR_OUTPUT_BUNDLE_PATH` a provider receives. The runtime
validates that file against `Result` and commits `{"ok": true}`; `extra` is
not part of the contract. `:model "chosen-model"` is the fixture's
placeholder; a real provider needs a real model alias, and Task 14D ran the
three maintained programs live with their own manifests, not with this one.
The environment of every command below is the fixture's: `PATH=$T/bin:$PATH`,
`PYTHONPATH=<repository root>` (this checkout's `orchestrator` must be the
one `python -m orchestrator` imports; another installed checkout may refuse
the target), `PYTHONDONTWRITEBYTECODE=1`, `PROVIDER_SHIM_MODE=success`,
`PROVIDER_SHIM_RESULT='{"ok":true,"extra":7}'`; `$T` is the current directory.

**1. Compile.** Writes `$T/.orchestrate/build/<key>/closed_program.json` and
`manifest.json`; stdout is JSON whose `artifact_paths.closed_program` names
the artifact. Exit 0.

```bash
python -B -m orchestrator compile $T/main.orc --entry-workflow main::run \
  --source-root $T --provider-externs-file $T/providers.json \
  --prompt-externs-file $T/prompts.json --command-boundaries-file $T/commands.json
```

**2. Run**, with the typed input. Exit 0. The run root
`$T/.orchestrate/runs/<run_id>/` holds `run.json` (header with the rebuild
recipe), `closed_program.json`, `memo.jsonl`, `state.json` (derived view),
`run.lock` and `effects/<sha256 of the identity>/attempt-1/` for each effect
(`result.json`, `stdout.txt`, `stderr.txt`; `prompt.txt` for the provider).
The last memo record is
`{"outcome":"completed","record":"terminal","value":{"ok":true}}` (keys
sorted, compact); `state.json` has that value under `workflow_outputs`. `command-requests.jsonl`
has one line, `{"argv": ["typed input"]}`; `requests.jsonl` has one provider
request whose argv names `chosen-model` and `model_reasoning_effort=low`. The
build directory is unchanged by the run.

```bash
python -B -m orchestrator run $T/main.orc --entry-workflow main::run \
  --source-root $T --provider-externs-file $T/providers.json \
  --prompt-externs-file $T/prompts.json --command-boundaries-file $T/commands.json \
  --input 'message=typed input'
```

The short launch. The three manifests above sit beside the source under their
default names, and `inputs.json` beside the source is the default input file
when no input flag is given
([CLI, "Frontend flags"](../specs/cli.md#evaluated-execution-target-235));
`main` exports one workflow, so no `--entry-workflow` is needed. With
`$T/inputs.json` holding `{"message": "typed input"}`, the same run is:

```bash
cd $T && python -B -m orchestrator run main.orc
```

Its first stderr lines name each file it used: `using commands.json beside
main.orc`, then the same for `providers.json`, `prompts.json` and `inputs.json`. Passing `--input` or
`--input-file` turns the input default off; an explicit manifest flag replaces
only its own default. The fixture itself passes every flag, as above.

`--dry-run` on the same arguments builds and binds the inputs, exits 0 and
creates no run root; an invalid input exits 2 the same way
([`tests/test_workflow_evaluated_cli.py`](../tests/test_workflow_evaluated_cli.py),
`python -m orchestrator run $T/evaluated/inputs.orc --dry-run --input score=0.75`
on its pure fixture).

**3. Resume a completed run.** Exit 0, and nothing under `.orchestrate`
changes: no new request, no new attempt, same `memo.jsonl` bytes.

```bash
python -B -m orchestrator resume <run_id>
```

**Stop and resume.** A run killed inside its command attempt resumes from
the memo: the interrupted effect gets `attempt-2`, and the pinned interpreter
is launched even after `PATH` changed (its changed bytes are logged as
`interpreter_changed`). The fixture is
[`tests/test_workflow_evaluated_resume_replay_boundary.py`](../tests/test_workflow_evaluated_resume_replay_boundary.py)
(`test_public_pending_retry_uses_pinned_path_after_path_and_bytes_change`):
`run $T/pinned.orc --command-boundaries-file $T/commands.json`, killed by the
test, then `resume <run_id>`, exit 0.

**4. Report.** Reads header, program and memo and reconstructs the view in
memory when `state.json` is missing, stale or unparseable; it writes nothing.
Exit 0 ([`tests/test_workflow_evaluated_readers.py`](../tests/test_workflow_evaluated_readers.py)).

```bash
python -m orchestrator report --run-id <run_id> --runs-root $T/.orchestrate/runs --format json
```

**5. Invalidate the command**, by its canonical identity, one shell argument.
Exit 0; stdout is the appended row,
`{"from_commit": <byte offset of the command's commit>, "record": "invalidated", "time": ...}`
(the memo stores it compact, keys sorted). The memo grows by that one row; `attempt-1` files, `run.json`,
`closed_program.json` and the build directory are unchanged. Repeating the
same command exits 2 with `invalidate_not_committed` and changes nothing.

```bash
python -B -m orchestrator invalidate <run_id> "workflow:main::run / built"
```

**6. Resume after invalidation.** Exit 0. The command and the provider run
once more, as `attempt-2` of the same identities (`command-requests.jsonl` and
`requests.jsonl` each gain one line); the terminal is `completed` with
`{"ok": true}` again; `attempt-1` evidence and the program digest are
unchanged.

```bash
python -B -m orchestrator resume <run_id>
```

What the recipe does not show: context capture
and the other classes of
[§1.1](design/workflow_lisp_evaluated_execution.md#11-the-first-release)
refuse at build with `closed_program_gap`; external kills at every window of
every effect of the three maintained programs are owned by
[`tests/test_workflow_evaluated_recovery.py`](../tests/test_workflow_evaluated_recovery.py)
(Phase 3 Task 15, integrated).

### Edit a workflow mid-run: what is kept

If you started with `--editable`, the run uses its saved source. Open
[the navigator](workflow_monitoring.md#edit-a-future-expression) to change
future work while the writer is active. Editing the checkout leaves that
run unchanged. Both forms of `resume --accept-changes` are unavailable.

On an ordinary run, edit the source and try `resume RUN_ID`. If the
change can be accepted, ORC prints a plan and the
`--accept-changes=plan-…` command to apply it. See
[the lifecycle guide](runtime_execution_lifecycle.md#edit-the-workflow-and-continue).
ORC keeps the uninterrupted prefix of committed steps with matching
identities and inputs. Later steps run again. To keep completed work
when you edit a workflow, follow these guidelines.

- **Python-built runs.** A run started from a Python workflow records the
  generated `.orc` copy, and `resume` rebuilds that copy. An edit of the
  `.py` file is not seen and nothing refuses: `resume` continues under the
  program the run started with. Start a new run to use the edited file.
- **Parallel maps.** The cut is one journal offset. An edit to one item's
  step cancels that step's commit and every commit after it in the journal,
  so the other items' steps that committed later run again too, and a kept
  item's step may have committed while the cancelled one was running and
  read its files. Put a step you expect to edit after the map, not inside it,
  when its siblings are costly.
- **Workspace files are not rolled back.** A step that runs again sees the
  files the cancelled steps wrote, and repeats its own writes. A step that
  appends to a file appends again; write results to fresh paths, or have the
  step overwrite what it writes.

### Print a value during a run

`(print value)` writes the value's compact JSON line to the
run's stdout and returns the value, so a `let*` binding such as
`(shown (print feedback.findings))` shows a committed result while the run goes
on. `print` is an operator, not an effect: it has no memo record, `resume`
prints again what it re-evaluates, and readers that replay the program (views,
`report`, the REPL) evaluate it as the identity.

### Inspect a run with the Workflow Lisp REPL

`orchestrator repl` lets you discover a loaded
module's declarations, inspect their contracts/source, ask for expression types,
and inspect captured run bindings. From the repository root, use the maintained
[`plan_review_execute.orc`](../workflows/examples/plan_review_execute.orc) and
its required [provider extern manifest](../workflows/examples/inputs/plan_review_execute/providers.json).
Loading and the first queries below
compile the module and publish its ordinary build bundle; they do not run the
providers. No prompt extern manifest is required for this module:

```bash
python -m orchestrator repl workflows/examples/plan_review_execute.orc \
  --provider-externs-file workflows/examples/inputs/plan_review_execute/providers.json
```

Inside the session, before running or attaching anything:

```text
:browse
:info Plan
:info revise-plan
:source revise-plan
:type (list/length (list "first step" "second step"))
```

`:browse` lists module/entry/target, imports and available names. `:info Plan`
shows `steps: List[String]`; `:info revise-plan` shows the text slot `task`,
value slots `steps` and `findings`, their refinements/output roles and return
type `Plan`. `:source revise-plan` prints the complete authored prompt form
with its loaded snapshot revision. The type query prints `type: Int` and
`effects: ()` without evaluating the expression.

Coverage is named types, functions, procedures, workflows, prompts and externs.
Names use the compiler's accepted import/alias spellings; distinct namespace
matches are labelled, and aliases share one declaration. Macros, schemas,
resources, transitions, operator documentation, applied generic type syntax as
a name, and generated local definitions/specializations are excluded. Extern
inspection does not read external prompt files or display provider payloads.

To inspect an existing run, replace `RUN_ID` below with its actual run ID:

```text
:attach RUN_ID
:bindings
:type revised.steps
:type feedback.findings
feedback.findings
(list/length revised.steps)
(list/empty? feedback.findings)
:result
:where revised
:quit
```

For a completed run of this module, `revised.steps` and `feedback.findings` have
type `List[String]`. `:bindings`, ordinary expressions and `:result` inspect
the checked captured frame; `:info` and `:source` continue to query declarations.
Values print as compact sorted JSON on one line and `: <type>` on the next.
Terminal output escapes control characters and Unicode line separators in the JSON.
`:result` returns the entry result; a stopped/failed run instead reports
`repl_no_result`. `:where` on a performed text result stored inline reports
`repl_no_result_file`.
For a checked binding, `:where revised` prints the path of the `result.json` that
binding was read from (its directory also holds `prompt.txt`, `stdout.txt`
and `stderr.txt`); `:where` alone does the same for the entry result, and a
computed binding reports `repl_no_result_file`. REPL/runtime errors print `[code] detail`; frontend errors
retain localized compiler diagnostics with `kind`/`form` context. Expected
session errors leave the session available for the next line. `list/empty?`
tests list emptiness; `=` / `!=` keep the ordinary supported-scalar/same-enum
contract, without deep list equality. See
[frontend §10.2](design/workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface).

You can also add `--run-id RUN_ID` to the launch command; add `--state-dir DIR` for a
custom run root. Without a loaded workflow, `repl --run-id RUN_ID` rebuilds
its persisted recipe in memory and requires the same program digest. Its source
is labelled `reconstructed module source`: it may differ in comments/formatting
from the historical run. Explicit loads say `loaded snapshot`; editing or
deleting files after loading cannot change that snapshot, and a failed load
keeps the previous one. No historical source archive is supplied.

No run files change during attachment or inspection. `:type` also accepts
effectful expressions as static analysis, preserving ordinary frontend errors
without lowering or evaluation. Entered effectful expressions,
including transitive procedure effects, refuse `repl_effect_refused`; only
explicit `:run` executes effects. To create a new run in a workspace intended
for execution, use `:run --input task="Inspect this workspace and summarize the planned changes"`;
this invokes the real providers selected by the manifest. Input is one expression per line, with no
session resume, new definitions, editing or multiline support.

The [CLI contract](../specs/cli.md#workflow-lisp-repl-targets-235-and-236)
owns flags and diagnostics; the [REPL design](design/workflow_lisp_repl.md)
owns the capture/expression boundary, and the
[introspection design](design/workflow_lisp_repl_introspection.md) owns module
queries and source provenance. Behavioral public integration coverage is
[`tests/test_workflow_evaluated_repl.py`](../tests/test_workflow_evaluated_repl.py)
and [`tests/test_workflow_evaluated_repl_introspection.py`](../tests/test_workflow_evaluated_repl_introspection.py);
provider stand-ins in tests prove integration rather than live provider quality.

## 3. Semantic Authority Rules

These rules apply across `.orc`, generated Core AST, the JSON-rendered
`expanded.debug.yaml` view, and runtime IR.

For evaluated execution, the checked closed program is execution authority and
the memo owns committed effect results. State, runtime plans, source maps,
summaries and reports are views. Semantic/Executable IR described older compiler
routes; their code was removed on 2026-11-12 (local tag `archive/old-ir-stack-2026-11-12`).

### 3.1 Structured State Is Authority

Structured records, unions, bundles, and typed artifacts are semantic authority.

Reports, rendered plans, summaries, the JSON-rendered
`expanded.debug.yaml`, logs, and pointer files are views or materialized
representations.

Bad:

```lisp
(command-result extract-blocker
  :argv ("python" "scripts/extract_line.py" "--prefix" "Blocker Class:")
  :returns BlockerClass)
```

Better:

```lisp
(defunion ImplementationAttempt
  (COMPLETED
    (execution-report Path.execution-report))
  (BLOCKED
    (progress-report Path.progress-report)
    (blocker-class BlockerClass)
    (blocker-reason String)))

(provider-result providers.execute
  :prompt prompts.implementation.execute
  :inputs (inputs.design inputs.plan)
  :returns ImplementationAttempt)
```

The provider may write a markdown report, but the markdown report is not parsed
later to recover semantic state.

### 3.2 Reports Are Views

Use reports for human review, provenance, explanation, and diagnostics.

Do not use reports as the only source of:

- review decision;
- blocker class;
- phase status;
- selected item path;
- drain status;
- resource transition result.

If a report contains those values, the same values must also exist in structured
state.

### 3.3 Artifact Values Are Authority

A path artifact value is the semantic value. A pointer file may contain or
represent that value, but the pointer file path is not the value unless the
contract explicitly says so.

Bad:

```text
execution-report := "state/execution_report_path.txt"
```

Better:

```text
execution-report := implementation.execution-report
```

The runtime may materialize `state/execution_report_path.txt` for a legacy
command or prompt, but that file is a representation.

### 3.4 Freshness Requires Durable Evidence

Do not use mtime-only freshness for routing or semantic selection.

Use snapshot/hash evidence through the lowered runtime substrate. High-level
`.orc` should normally express `provider-result`, `command-result`, or another
structured producer result. The compiler/runtime may lower that to snapshots,
content hashes, validated bundle commits, and variant selection.

mtime may be recorded for debugging only.

### 3.5 Validate Before Committing State

Validate type, contract, path, variant and effect constraints before committing
an effect result. Evaluated execution appends and synchronizes the validated
memo record, then derives and atomically replaces `state.json` before the next
dispatch. The memo record remains authority if view replacement fails;
`view_write_failed` stops execution without revoking the commit or fabricating
a failure record. See the
[writer sequence](../specs/state.md#writer-sequence-and-durability).

### 3.6 Contracts May Only Narrow

If a value comes from an input, artifact, or reference, later declarations may
refine it only by narrowing. They may not weaken:

- type;
- path kind;
- `under` root;
- must-exist requirement;
- target-existence requirement;
- variant availability.

### 3.7 Variant-Specific Fields Need Proof

For unions, the discriminant is always available. Variant-specific fields are
available only inside a proof context.

Good:

```lisp
(match attempt
  ((COMPLETED c)
    c.execution-report)

  ((BLOCKED b)
    b.progress-report))
```

Bad:

```lisp
attempt.execution-report
```
A computed pure `Bool` condition, such as `(= status "READY")`, may route
control flow, but it is proof-neutral: it does not unlock variant-specific
fields, optional payloads, or union narrowing. Typed `.variant` equality and
inequality comparisons such as `(= attempt.variant COMPLETED)` establish
branch-local variant proof.

### 3.8 Do Not Hand-Manage Runtime State

Avoid hand-authoring:

- state bundle paths;
- snapshot names;
- candidate paths;
- temporary bundle paths;
- pointer files;
- report line-prefix extractors;
- manual variant selectors;
- manual gate outputs.

If high-level `.orc` contains many of those, it is probably written at the wrong
abstraction level.

## 4. Choosing The Right Authoring Unit

Use the smallest unit that represents the behavior truthfully.

| Need | Use | Avoid |
| --- | --- | --- |
| Durable public run/resume/invocation/publication boundary | `defworkflow` | Workflow solely for internal reuse |
| Reusable effectful graph behavior | `defproc` | Copy-pasted steps |
| Pure path/record/schema helper | `defun` | Command step |
| Compile-time syntax abbreviation | `defmacro` | Effectful macro |
| Provider returns structured state | `provider-result` | Markdown parsing |
| Command returns structured state | `command-result` | Stdout scraping |
| Outcome-shaped result | `defunion` + `match` | Stringly gates |
| Fixed-shape result | `defrecord` | Fake tagged union |
| Queue/ledger movement | No authored resource effect; see Section 13.1 | Shell move + hidden ledger update |
| Continue an interrupted run | Public memo-backed `resume` | File-existence recovery gate |
| Review/fix loop | Exercised `std/improve` composition in Section 13.3 | Raw back-edge or shell counter |
| Select/run/gap/repeat | Bounded admitted composition; the resource drain was removed | Hidden state/resource effects |

## 5. Types First

Start every workflow family by defining the values it moves across boundaries.

Scope note (design principle 29, adopted 2026-07-25): "types first" describes
where a production workflow family should end up, not an admission price.
Exploratory authoring may begin with generic primitives (`String`, `Int`,
`List[...]`, general path families) and loose result contracts, then narrow
under "contracts may only narrow" as fields get consumed and outcomes get
routed on. Reserve specific nominal types for boundaries where the name
carries a real contract — rooted/existence path families, variants callers
route on with proof, persisted identities — and prefer structural
constraints (`is-record`, `has-field`, `has-union-variant`) over demanding
bespoke nominal types in reusable procedures.

### 5.1 Paths

Use `defpath` for reusable path contracts.

```lisp
(defpath Path.state-file
  :kind relpath
  :under "state"
  :must-exist false)

(defpath Path.state-existing
  :kind relpath
  :under "state"
  :must-exist true)

(defpath Path.execution-report
  :kind relpath
  :under "artifacts/work"
  :must-exist true)

(defpath Path.execution-report-target
  :kind relpath
  :under "artifacts/work"
  :must-exist-target false)

(defpath Path.progress-report
  :kind relpath
  :under "artifacts/work"
  :must-exist true)

(defpath Path.check-commands
  :kind relpath
  :under "state"
  :must-exist true)
```

A value of type `Path.execution-report` is the report path value. It is not the
pointer file path.

### 5.2 Enums

Use `defenum` for stable decision tokens.

```lisp
(defenum DrainStatus
  CONTINUE
  BLOCKED
  EMPTY)

(defenum BlockerClass
  missing_resource
  unavailable_hardware
  roadmap_conflict
  external_dependency_outside_authority
  user_decision_required
  unrecoverable_after_fix_attempt)
```

For the first-tranche parametric review/revise route, `ReviewDecision` is not a
two-value enum example. That route uses the stdlib-owned `ReviewDecision` union
defined in
`docs/design/workflow_lisp_review_revise_stdlib_parametric_integration.md`.

Enums support contract validation, stable equality-based routing,
prompt-contract generation, and typed diagnostics. Workflow Lisp `match`
currently consumes unions, not enums; use `if` with same-type enum equality
when routing on an enum value.

### 5.3 Records

Use `defrecord` for fixed-shape state.

```lisp
(defrecord ImplementationInputs
  (design Path.design)
  (plan Path.plan)
  (check-commands Path.check-commands)
  (execution-report-target Path.execution-report-target)
  (checks-report-target Path.checks-report-target)
  (review-report-target Path.review-report-target))
```

Use a record when all fields are part of one fixed shape. Good candidates are
workflow inputs, provider settings, resolved selected-item inputs, target path
bundles, command result bundles, and context records.

### 5.4 Unions

Use `defunion` for outcome-shaped state.

```lisp
(defunion ImplementationAttempt
  (COMPLETED
    (execution-report Path.execution-report))

  (BLOCKED
      (progress-report Path.progress-report)
      (blocker-class BlockerClass)
      (blocker-reason String)))
```

Use a union when different outcomes have different valid fields. Do not use a
union when every variant has the same fields. That is a fixed-shape record with
an enum field.

Construct one declared union variant with the explicit `variant` form:

```lisp
(variant ImplementationAttempt COMPLETED
  :execution-report execution-report-path)
```

Keep the union type and variant name explicit. Use the same keyword/value field
shape as `record`. Constructing a union does not prove later field access;
variant-specific reads still need `match` or a branch proven
by a typed `.variant` equality or inequality comparison.

Bad:

```lisp
(defunion SelectedItemInputs
  (ACTIVE_SELECTION)
  (RECOVERED_IN_PROGRESS))
```

Better:

```lisp
(defrecord SelectedItemInputs
  (selection-mode SelectionMode)
  (selected-item-active-path Path.backlog-active)
  (selected-item-in-progress-path Path.backlog-in-progress)
  (selected-item-context-path Path.state-existing)
  (check-commands-path Path.state-existing))
```

### 5.5 Schemas

Use `defschema` when several records share a field group.

```lisp
(defschema ReportTargets
  (execution-report-target Path.execution-report-target)
  (checks-report-target Path.checks-report-target)
  (review-report-target Path.review-report-target))
```

A schema is not a workflow. It is reusable contract structure.

### 5.6 Loose Transport With `Value`

Use compiler-owned `Value` only when the useful contract is
"one transportable JSON value" and consumers do not yet need named fields,
variants, path constraints, or element guarantees:

```lisp
(defproc pass-through ((payload Value)) -> Value
  :effects ()
  payload)
```

`Value` accepts `null`, booleans, integers, finite floats, strings, lists, and
string-keyed objects recursively. It is not `Json`: `Json` remains an internal,
non-transportable type. It is also not shorthand for a record or union.
Compatibility is exact, so neither a concrete value nor `Value` implicitly
converts to the other. Narrow the authored contract later when consumers need
more guarantees; do not expect an unchecked cast in the same program.

Exact `Value` is available in the usual transportable parameter, return,
provider/command result, workflow-call, and record/union payload positions.
`Optional[Value]`, `List[Value]`, and `Map[String, Value]` are supported where
their surrounding collection position is supported. `Value` does not make a
Bool condition, `match` subject, path operand, or otherwise ineligible form
valid.

The evaluated program and memo retain the declared opaque type and validated
payload; they never infer a narrower type from a previous run's JSON shape.

## 6. Workflows, Procedures, Pure Helpers, And Macros

### 6.1 `defworkflow`

Use `defworkflow` for durable public workflow boundaries.

```lisp
(defworkflow implementation/run
  ((ctx PhaseCtx)
   (inputs ImplementationInputs)
   (providers ImplementationProviders))
  -> ImplementationResult

  ...)
```

Current parameter forms are:

- `(name Type)`
- `(name Type :default <literal>)`

Use `:default` only on public workflow-boundary inputs that flatten to one
workflow input contract. Supported authored defaults in the current slice are:

- string literals for `String` and path / relpath boundary types
- integer literals for `Int`
- float literals for `Float`
- boolean literals for `Bool`
- enum-member symbols for enum boundary types

Do not use `:default` for record or union boundaries, collections, `nil`,
`WorkflowRef`, `ProcRef`, or computed expressions. Omitting a defaulted binding
uses the callee's compiled workflow-input default; passing a value still
overrides the default.

Use `defworkflow` when:

- operators or external callers run or resume the unit directly;
- the unit has an externally invocable CLI/API workflow-entry registration or
  export contract;
- the unit has an independently addressable child-workflow identity;
- the unit owns stable public inputs, defaults, outputs, or terminal lifecycle;
- the unit should appear as an operator-visible workflow boundary in run state;
- the unit owns public artifact names or publication policy; or
- callers depend on its independent checkpoint/state namespace.

Keep workflow boundaries narrow. Pass typed inputs in and typed outputs out.
Being called from another unit or belonging to a library does not by itself
justify `defworkflow`; ordinary module export of a reusable procedure is not a
workflow-entry export. Use `defproc` for internal reuse.

### 6.2 `defproc`

Use `defproc` for reusable internal effectful graph behavior.

#### Procedure contracts at target 2.39

Omit `:effects` to infer a procedure's transitive effects
without an authored restriction. Use `:effects ()` when the procedure must
remain free of tracked effects, including after generic or ProcRef
specialization. A named clause is a checked upper bound: the inferred effects
must fit the resolved declared subjects, and unused allowed effects are valid.
For example, `:effects ((uses-provider providers.review))` permits that provider
and refuses a substitution with another provider. Omission never means purity.

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule procedure_contracts)
  (export run)

  (defproc inferred ((value Int)) -> Int
    (+ value 1))

  (defproc pure-wrapper ((value Int)) -> Int
    :effects ()
    (inferred value))

  (defworkflow run ((value Int)) -> Int
    (pure-wrapper value)))
```

Do not write `:lowering`: the clause refuses with
`proc_lowering_annotation_invalid`, and procedures compose inline in
the caller. To express an intentional call/frame/checkpoint boundary, define
an ordinary `defworkflow` and invoke it with `call`. An unexported workflow
can still be selected locally as an entry; its inputs and result must satisfy
workflow transport rules. Compile-time ProcRef/WorkflowRef values and generic
parameters cannot be transported across that boundary. Moving an old private
procedure into a workflow changes definition identity and does not promise
old fingerprints or cross-version resume.

Use the genuine imported `std/phase` binding for `with-phase`; a bare
`with-phase` without that import refuses with `procedure_call_unknown`. Private expansion heads are admitted only when
introduced by the actual packaged `std/phase` macro template. This preserves genuine imported
expansion without admitting hand-written private syntax; it does not admit
excluded state/resource effects to evaluated execution.

The [effect-ledger contract](design/workflow_lisp_effect_ledger_simplification.md)
and [frontend lowering/source admission](design/workflow_lisp_frontend_specification.md#106-procedure-lowering-policy-resolved)
own the full rules. REPL `:info` and LSP procedure-completion detail distinguish
authored restrictions from inferred effects. REPL `:type` reports the expression
type and inferred effects only; unresolved generic hooks are marked incomplete.
Evaluated LSP qualification F2 remains
OPEN_NOT_WAIVED. The [proposal recipe](lisp_library_reference.md#target-239-local-hooks)
shows an intentional empty restriction and command ceiling; the
[compact search](lisp_library_reference.md#iterative-search) omits its mirrored
command ledger.

Resolved effect-free helpers can compose in expressions, with eager once-only
arguments and lexical scope; admitted effectful calls still follow Section 2A.

A macro rewrites syntax. A procedure represents reusable internal workflow
behavior. If
the abstraction has effects, prefer `defproc` or a compiler-owned
standard-library form over `defmacro`.

The evaluated route retains typed callee bodies and lexical call activations.
Choose public workflow boundaries for actual public identity; internal reuse
does not require generated private workflow state.

Procedure effects have two useful views. The direct summary covers effects
introduced by the body. The caller-visible transitive summary also includes
called procedures, selected ProcRef hooks, and child workflows. The accepted
model requires generic specialization to recompute that transitive summary
after type and ProcRef resolution and before lowering. Provider, command,
transition, bridge,
publication, and child-workflow effects must remain explicit. Returning a
value or artifact from a procedure never publishes it implicitly; public
publication stays on the workflow boundary.

This is the current carrier shape. `TypedProcedureDef.direct_effect_summary`
retains body-local effect atoms plus procedure-call edges, and the compiler
recomputes `transitive_effect_summary` over the materialized monomorphic
procedure set after generic and ProcRef specialization. That implementation
does not make every private workflow an eligible procedure: public identity,
checkpoint, state, publication, and live-consumer compatibility gates still
decide each migration.

Current parametric boundary: generic `defproc` headers with `:forall` are
implemented for compile-time-only specialization. The compiler infers concrete
type bindings from call sites, materializes monomorphic specializations before
lowering, and erases those type parameters before runtime-visible artifacts
such as lowered workflows, source maps, Semantic IR, and Executable IR are
emitted. `:where` clauses for generic `defproc` use the fixed clause order
`:forall`, params, `:where`, `->`. The constraint vocabulary, subset
semantics, and specialization pipeline are owned by
[Workflow Lisp Parametric Type System](design/workflow_lisp_parametric_type_system.md);
the stable spellings, summarized:

- `(T is-record)`
- `(T is-union)`
- `(T has-field field Type)`
- `(T has-union-variant VARIANT)`
- `(T has-union-variant VARIANT (field Type) ...)`
- `(T has-shared-union-field field Type)`

The `Type` position in `has-field`, `has-union-variant`, and
`has-shared-union-field` may name another `:forall` parameter, which is how
cross-parameter contracts are expressed — for example, constraining a hook's
payload parameter to be the same type as the selector union's
`SELECTED.selection` field.

Constraint checks run against resolved concrete call-site types before the
specialization is accepted, and every clause carries subset semantics: it
proves a required capability; no clause forbids extra caller fields or
variants or proves exact shape. `has-shared-union-field` is intentionally
narrow: it allows branch-free projection only of the named field after the
constraint is validated; it does not prove which variant is present, and it
does not make variant-specific fields available outside a proof-bearing
`match` — and adding a caller variant that lacks the shared field breaks that
constraint. Variant and field names referenced by a stdlib definition's
`:where` clauses are frozen public vocabulary for callers. Generic
`defworkflow` remains out of scope in the current compiler surface.

### 6.3 `defun`

Use `defun` for pure helper logic.

```lisp
(defun phase-target
  ((ctx PhaseCtx)
   (name String))
  -> Path.state-file

  (path/join ctx.state-root name))
```

A `defun` may construct records, construct symbolic paths, select fields,
combine strings, compute constants, and build type-level descriptors. Pure
computation inside a `defun` uses the closed pure-expression operator surface
(Section 9A); the body either folds at compile time or lowers to the same
pure-expression payload the runtime evaluator executes.

A `defun` may not read files, write files, call providers, call workflows, run
commands, inspect wall-clock time, or generate random values.

If it has an effect, it is not a `defun`.

### 6.4 `defmacro`

Macros are for syntax, not hidden workflow behavior.

A macro may construct AST, introduce hygienic bindings, expand shorthand into
typed forms, and emit source-map frames.

A macro may not perform filesystem I/O, perform network I/O, depend on
wall-clock time, call providers, run commands, weaken contracts, emit executable
IR directly, or hide effects.

The current `defmacro` surface is a deterministic frontend-only syntax
expander. It supports top-level template macros, hygienic introduced names,
imported macro visibility, source-map provenance, and validation through the
ordinary frontend pipeline. It does not support compile-time I/O, runtime macro
values, intentional capture syntax, alternate validators, or direct Semantic IR
or Executable IR generation.

Macro-origin failures are owned by the same layer that would own the expanded
form without a macro. Macro provenance is additive; it does not create a second
validation stack. See the macro surface contract for the current diagnostic
ownership matrix.

Ordinary workflow authors should rarely need user-defined macros. Prefer
standard-library procedures and compiler-owned forms until there is evidence
that custom macros are needed.

## 7. Modules, Imports, And Exports

Use modules to make workflow libraries navigable. `(defmodule ...)` is a
standalone top-level directive taking one symbolic module name before any
`import`, `export`, or definition; nested module segments use `/` and must
match `<source-root>/<module>.orc` (default source root: the file's directory)
or `compile` refuses with `module_path_mismatch`.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule neurips/implementation)
  (import neurips/common :as common)
  (export
    ImplementationInputs
    ImplementationProviders
    ImplementationResult
    run)

  ...)
```

Prefer explicit imports:

```lisp
(import neurips/implementation :as impl)
(import neurips/plan :as plan)
```

Then call workflows clearly:

```lisp
(call impl/run
  :ctx implementation-ctx
  :inputs implementation-inputs
  :providers providers.implementation)
```

Reserve cross-module `call` for callees that own a durable public boundary
under the section 4 table and
`docs/design/workflow_lisp_procedure_first_reuse_contract.md`. Reuse that
does not need its own run/resume identity belongs in an exported `defproc`,
not a workflow call.

Rules:

- export only stable workflow/library surfaces;
- keep internal helpers private;
- avoid wildcard imports;
- avoid duplicate names that canonicalize to the same field name (the
  compiler rejects duplicate import aliases and duplicate exports outright).

## 8. Structured Provider Results

Choose [plain text or checked results](#plain-text-and-checked-results) at
the prompt declaration. Use a checked result for structured state. A
[native command](#native-provider-commands) always returns `String`,
even if the reply looks like JSON.

The long form with a prompt extern requires both `:inputs` and `:returns`.
It also accepts `:prompt-dependencies`. For a new workflow, start with an
[inline prompt](#authoring-prompt-fragments) that declares its inputs in
`:fills` and its checked result after `->`.

`:returns` may name a record, a union, or any currently transportable
narrower type directly — `Bool`, `Int`, `Float`,
`String`, an enum, a declared path, `Optional[T]`, `List[T]`, or
`Map[String, T]`, including exact opaque `Value`. The provider writes the
plain JSON value to its runtime-bound result bundle; a `Value` object, boolean,
list or `null` is written directly, never inside `{"value": ...}`.

```lisp
(let* ((attempt
         (provider-result providers.execute
           :prompt prompts.implementation.execute
           :inputs (inputs.design inputs.plan)
           :returns ImplementationAttempt)))

  ...)
```

Supported scalar, record, relpath, exact `Value`, closed
union, and recursively renderer-admitted `List[T]` values in `:inputs` are
rendered at the provider prompt consumer seam without family-profile metadata.
Scalars, records, unions, `Value`, and admitted lists use the canonical-JSON default;
relpaths use the registered POSIX-path default. Selection follows static
structural type/kind recursively rather than nominal type names:
`List[ReviewReportPath]` is admitted, while `List[RunId]` is not. Typed state
remains authority and the rendered bytes are ephemeral provider input.

Pass a union result directly to the next call with
`:inputs (decision)`, or fill a prompt's `:value Decision` slot. The provider
receives canonical JSON containing the discriminant and only the active
payload, including nested records and lists. No `match`-and-repackage step is
needed. This does not grant source-level access to an unproven variant's fields.

Use `:prompt-dependencies` additionally when the provider needs a relpath
target's file contents. Rendering a relpath value supplies the path, not the
file body.

When one call needs authored model, effort, or deadline policy, use the bounded
generic surface rather than a provider-specific parameter map:

```lisp
(let* ((attempt
         (provider-result providers.execute
           :prompt prompts.implementation.execute
           :inputs (inputs.design inputs.plan)
           :model inputs.worker-model
           :effort inputs.worker-effort
           :timeout-sec 7200
           :returns ImplementationAttempt)))

  ...)
```

`:model` and `:effort` must be exact `String` expressions in the effect-free
inline-lowerable scalar/template subset. String literals, typed inputs or
procedure parameters, names, references, and supported projections are the
intended shape; computed calls, records, operators, and other general
expressions are not silently materialized. `:timeout-sec` is a positive
exact-`Int` literal, or an `Int` name or field except on a phased call. Omit a keyword to preserve provider defaults; omission does
not synthesize policy, argv fragments, or `null` fields.

Provider externs remain compiler-known. Their declarative bindings decide how
canonical model/effort reach native argv; workflow authors do not construct
`provider_call_policy`, `call_policy_bindings`, or arbitrary provider params in
`.orc`. Unsupported canonical options fail before launch. Public evaluated
resume treats policy changes as ordinary source/program drift and preserves its
program, bound-input and memo integrity guards. Runtime plans, reports,
dashboard/debug projections, `expanded.debug.yaml`, and source maps are
inspection views, not call-policy or resume authority.

### Portable Provider Context

Provider context binding and capture are unavailable and
refuse with `closed_program_gap`. Use typed results or artifact handoffs within
the admitted provider subset. The
[provider-context contract](design/workflow_lisp_provider_context_values.md)
preserves the historical context/type contract and its coverage limits;
its executable route is retired, with no evaluated capture port selected.

### Provider Calls From An Existing Session

Use a checked result for a fork. A call can start from the conversation of a Claude Code, Codex or `agy` session
you name by its id: `:fork-session` forks it, answers your prompt with a typed
result and leaves the session as it was
([design](design/provider_call_fork_session.md),
[providers](../specs/providers.md#provider-calls-from-an-existing-session)).
Probed against the real CLIs on 2026-11-29; the
[capability matrix](capability_status_matrix.md) says what ran.

```lisp
(defworkflow review-in-context ((source_session String) (task String)) -> Review
  (provider-result providers.review
    :prompt prompts.review :inputs (task)
    :fork-session source_session
    :returns Review))
```

Bind `providers.review` to `claude_unrestricted_workspace` (or `codex`); a
built-in name records usage by default. Pass the session's UUID:
`--input source_session=<uuid>`. Under plain `claude` the default permission
mode can deny the write of the result file, and the step fails
`provider_result_missing`. A Claude fork
keeps the source's recorded system prompt. The source is looked up in
`CLAUDE_CONFIG_DIR` / `CODEX_HOME` (or `~/.claude`, `~/.codex`) before the step
starts; a missing, malformed or unsupported one refuses before `started`, and
`resume` continues once it is fixed. A committed fork is reused even after the
session moved on; to fork its newer state, start a new run or `invalidate` the
step.

This works on a provider call only. An agent cannot start from a session yet:
`(agent ... :fork-session ...)` is designed and not built
([design](design/agent_session_fork.md)), and `:fork-session` on an agent turn is
refused.

A role made by `bind-proc` over `std/ask`'s `ask` cannot fork: `ask` has no
session parameter. Write your own wrapper, `ask` plus a `session` parameter;
each call of a role bound from it is its own step with its own fork:

```lisp
(defproc ask-in-session :forall (T)
    ((who Provider) (model String) (session String) (prompt Prompt[T])) -> T
  (provider-result who :model model :fork-session session :prompt prompt))
```

**agy.** Bound to `agy` (or `agy_metered`), `:fork-session conversation` forks
through the TUI's `/fork`: before the call's first launch the runtime opens
`agy --conversation <id>` in a private tmux server, types `/fork` and `/exit`,
reads the fork's id, and every launch then resumes the fork; no model request is
made and nothing else is typed. The fork step ran against `agy` 1.5.20 and
again against 1.5.23, each time as a two-turn call in a parallel map, the second
time with one item in a directory nobody had trusted (the
[capability matrix](capability_status_matrix.md) says what ran and what did not).

- Write the paths in the prompt as absolute paths. Where a fork's model puts a
  relative path is not stable (the source's workspace and the directory the call
  ran from have both been seen), declared output slots included; the runtime
  already gives the result file's path absolute.
- The step trusts its launch directory for the TUI's session only, as an
  interactive `agy` turn does, so it shows no trust dialog in any directory;
  that directory's `.agents/` hooks (shell commands) and agents are loaded with
  no question ([security](../specs/security.md)). A dialog shown all
  the same is refused (`trust_dialog`): open `agy` once in that directory,
  answer it, and `resume`.
- The step needs `tmux` and runs outside `:timeout-sec` (up to about four
  minutes). A `result`'s `duration_seconds` on a fork counts from the source
  conversation's start, not the launch's.
- Each attempt leaves a fork the size of the source in the store, named in the
  attempt's `session_source.json`. A step refused after it pressed Enter on
  `/fork` (`fork_not_confirmed`, `exit_not_seen`, `no_fork_id`), interrupted, or
  crashed can leave a fork that no record names: find it with
  `agy conversations list`. Remove forks with `agy conversations clean <id>…`.
  The newest fork becomes the source workspace's most recent conversation, so
  `agy -c` there resumes it.
- `:delivery :two-turn` works with an agy fork (every launch resumes the fork;
  under `run --chat` its task launch stays headless, its input closed); with a
  Claude or Codex fork it is refused before the step starts.

`:continue-session conversation` with `agy` appends
your prompt and the reply to that conversation, so the step never repeats in a
run: after a failed or interrupted attempt, `resume` refuses it
(`lexical_restore_pending_effect_unsafe`); check the conversation and start a
new run. `invalidate` of the step itself appends once more; `invalidate` of an
earlier step is refused while the append is committed after it. A second
`orchestrator run` appends again. An append is refused in a parallel-map worker.
Run the append from the workspace the conversation was started in. From another
directory the conversation's earlier paths can pull the model's writes back to
the first workspace. The step then fails closed with a missing result, and files
may have been written outside the run's workspace.

- The call runs with the template's flags in the run's workspace, but the copied
  conversation knows the source's paths: under a template that bypasses
  permission prompts (`claude_unrestricted_workspace`, the Codex templates) it can
  edit files outside the workspace.
- Every call pays for the whole inherited context, and a spend cap is checked
  before a call, not during it: use a built-in name or its `_metered` twin (not
  `_plain`) under `--max-cost-usd`, leave at least one long call of headroom, and prefer a short
  or recently compacted session; a parallel map of forks pays per item.
- An experiment arm uses these operands only when its plan declares the source
  sessions and how the arms get equal context.

### Agent sessions (target 2.38)

Status: allocation, turns, recovery, C8 guards and instance views are implemented.
The [qualification record](reports/2026-10-14-agent-sessions-pq1a-qualification.md)
contains deterministic proofs and bounded adapter smokes. The clean and failed/resumed
comparison (PQ-1c) ran once per cell on a four-turn pattern: both variants completed and
resumed, the agent variant cost 1.4 to 1.7 times the plain handoff, and a committed agent
turn could not be invalidated ([result](../experiments/pq1c/README.md#result)). It made no
quality claim. The
[Agent Sessions design](design/workflow_lisp_agent_sessions.md) owns the contract.

Choose an agent when later calls should continue the same native conversation; use independent
calls and artifact handoffs when typed inputs suffice. The cost: invalidating a
suffix containing a committed agent turn is refused (C8); earlier work cannot
be rerun in place. An interrupted first turn may run more than once.

The opt-in [worked example](../workflows/examples/design_review_execute_agents.orc)
uses this complete four-turn body. Its `defworkflow` inputs, path/record types and
inline `defprompt` declarations are in that file:

```lisp
(let* ((designer (agent providers.claude :model planner_model :effort "high"))
       (reviewer (agent providers.codex :model reviewer_model :effort "high"))
       (draft (provider-result designer :timeout-sec 3600
                :prompt (draft-design :task task)))
       (feedback (provider-result reviewer :timeout-sec 3600
                   :prompt (review-design :task task :design draft.doc)))
       (revised (provider-result designer :timeout-sec 3600
                  :prompt (revise-design :task task :design draft.doc :draft_path draft.doc
                                         :blocking feedback.blocking :notes feedback.notes))))
  (provider-result reviewer :timeout-sec 14400
    :prompt (execute-design :task task :design revised.doc)))
```

`designer` and `reviewer` are separate conversations. The designer retains its
draft context for revision; the reviewer retains its review context for execution.
Each turn also returns its own checked value: `Draft` carries `doc`, `Feedback`
carries `blocking` and `notes`, `Design` carries the revised `doc`, and `Execution`
carries the final summary, commits, checks and unfinished work. The `:doc` fills
still deliver the current typed document; native history does not replace current
inputs or result contracts.

`(agent <provider-extern> [:model String] [:effort String])` allocates one
`Agent` without launching a provider. Its provider must be compiler-known;
model/effort are its only options and must be inline `String` operands.
`(provider-result <agent> :prompt ... [:timeout-sec N])` takes a turn and returns
its typed result. The [prompt selects delivery](#plain-text-and-checked-results)
on an ordinary unsupervised turn. Use explicit checked prompts for managed
turns and the four-turn example above. Turns run in source order. Aliases,
aggregates, branches and same-run `defproc` arguments and returns reuse the
same agent.

Constructor `:model`/`:effort` pin instance policy; prompts, inputs and timeouts
belong to turns. The example keeps the baseline's models (`claude-opus-5-5`,
`gpt-6.1-sol`), effort and timeouts. Override models initially with
`--input planner_model=...` / `--input reviewer_model=...`, never on a turn.

Use the existing manifests, from the repository root:

- [providers.json](../workflows/examples/inputs/design_review_execute_agents/providers.json)
  binds `providers.claude` to `claude_unrestricted_workspace` and `providers.codex`
  to `codex`.
- [inputs.json](../workflows/examples/inputs/design_review_execute_agents/inputs.json)
  supplies a sample `task` string. Select the intended task before a real run;
  your own input JSON can use the same fields.
- No prompt manifest is required: the four prompts are inline `defprompt` declarations.

Prerequisites: a repository/worktree containing `AGENTS.md`, `docs/index.md` and
`docs/templates/design_template.md`, and installed Python dependencies. Real work
requires authenticated `claude`/`codex` on `PATH`, using existing
`CODEX_HOME`/`CLAUDE_CONFIG_DIR` or default homes; no homes/credentials are provisioned.
The final turn modifies and commits the workspace. [Tmux views](../specs/observability.md) are read-only,
best-effort and optional.

Compile and dry-run validate the maintained example without invoking providers:

```bash
python -m orchestrator compile workflows/examples/design_review_execute_agents.orc \
  --provider-externs-file workflows/examples/inputs/design_review_execute_agents/providers.json

python -m orchestrator run workflows/examples/design_review_execute_agents.orc \
  --provider-externs-file workflows/examples/inputs/design_review_execute_agents/providers.json \
  --input-file workflows/examples/inputs/design_review_execute_agents/inputs.json \
  --dry-run
```

To opt into paid provider work after checking the task and workspace, run the
second command with `--dry-run` removed, using the intended input JSON. Use its
`RUN_ID` to continue or inspect the run from that same workspace:

```bash
python -m orchestrator resume RUN_ID
python -m orchestrator report --run-id RUN_ID --format json
```

Use `resume`, including admitted first-turn bootstrap; `--force-restart` is
unavailable. Native loss or external advancement can block new turns; completed
replay needs no native session. See the normative
[resume contract](../specs/cli.md#evaluated-execution-target-235) and
[Agent persistence/recovery limits](design/workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
for refusal/invalidation rules. This example remains opt-in with bounded evidence;
the recipe earns no further qualification, and the PQ-1c comparison made no quality claim for it.
Use `report` here.

Refused at compile time:

| Code | When |
| --- | --- |
| `agent_provider_invalid` | The first operand is not a compiler-known provider extern |
| `agent_keyword_invalid` | A keyword other than `:model` or `:effort`, such as `:timeout-sec`, on `agent` |
| `agent_model_type_invalid`, `agent_effort_type_invalid` | `:model` or `:effort` is not a `String` |
| `agent_policy_operand_not_inline_lowerable` | `:model` or `:effort` is a `String` expression the compiler cannot inline, such as an `if` |
| `frontend_parse_error` | A malformed `agent` form: an odd key/value list, an entry that is not a keyword, a duplicated keyword, or a keyword where the provider belongs |
| `agent_turn_policy_override_forbidden` | `:model` or `:effort` on a turn; change the constructor instead |
| `agent_turn_option_unsupported` | Context capture, `:session-artifact`, phased delivery or another option outside the bounded turn |
| `agent_transport_forbidden` | An `Agent` in provider or command data: `:inputs`, a prompt `:value` fill, `:argv` |
| `workflow_boundary_type_invalid`, `workflow_return_type_invalid` | An `Agent`, or a record or union carrying one, in a `defworkflow` parameter or return, a `call` argument, or a `run-ref` input or result |
| `provider_result_return_type_invalid`, `command_result_return_type_invalid` | A provider or command result type that carries an `Agent` |
| `loop_state_runtime_transport_forbidden` | An `Agent` in `loop/recur` state |
| `parallel_agent_boundary` | An `Agent` crosses a parallel-map boundary, or a worker uses an agent without reaching a lead scope or named group. This includes indirect calls. |
| `let_proc_capture_agent_forbidden` | A `let-proc` or `bind-proc` capturing an `Agent` |
| `pure_expr_operand_type_mismatch` | Equality or printing of an `Agent` |
| `agent_origin_mismatch` | Closed-program check: a turn's provider origins omit a provider its `Agent` operand can reach, as in a hand-edited closed program |

The [state spec](../specs/state.md) owns allocation/turn records. Agent sessions
supersede `prompt-queue`, which is not implemented.

### Durable Host Input

Use target **2.41** to ask a typed question, exit suspended and consume its reply
through ordinary resume. This complete provider-free example needs the installed
project environment and runs from the repository root; no credentials or extern
manifests are needed. Save and run this command sequence:

```bash
set -euo pipefail
ANSWER='"APPROVED"'
PRINCIPAL='alice'
mkdir -p .orchestrate/host-guide
EXAMPLE_DIR=$(mktemp -d .orchestrate/host-guide/approval.XXXXXX)
STATE_DIR="$EXAMPLE_DIR/runs"
cat > "$EXAMPLE_DIR/approval.orc" <<'ORC'
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule approval)
  (import std/host :only (HostReply))
  (export decide)
  (defenum Approval APPROVED DENIED)
  (defworkflow decide ((question String)) -> HostReply[Approval]
    (request-input question :returns Approval :timeout-sec 3600)))
ORC
python -m orchestrator compile "$EXAMPLE_DIR/approval.orc" --entry-workflow approval::decide
python -m orchestrator run "$EXAMPLE_DIR/approval.orc" --entry-workflow approval::decide --input 'question=Approve this operation?' --state-dir "$STATE_DIR"
RUN_ID=$(python -c 'from pathlib import Path; import sys; print(next(Path(sys.argv[1]).iterdir()).name)' "$STATE_DIR")
python -m orchestrator input get "$RUN_ID" --state-dir "$STATE_DIR" > "$EXAMPLE_DIR/request.json"
REQUEST_ID=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["request_id"])' "$EXAMPLE_DIR/request.json")
python -m orchestrator input answer "$RUN_ID" "$REQUEST_ID" --value "$ANSWER" --by "$PRINCIPAL" --state-dir "$STATE_DIR"
python -m orchestrator resume "$RUN_ID" --state-dir "$STATE_DIR"
python -m orchestrator report --run-id "$RUN_ID" --runs-root "$STATE_DIR" --format json
```

The first run exits `0` without continuing or appending a terminal. `input get`
reads the frozen request; answer only commits `ANSWERED(value, by)`. Resume
returns the typed union, whose variants are `ANSWERED`, `CANCELLED(by)` and
`EXPIRED`. Match all three in workflows with a continuation; only an explicitly
approved answer should select repair. The complete [diagnose/verify/repair
example](../workflows/examples/durable_host_input/README.md) supplies real
provider/command boundaries, unchanged manifests, a recording provider stub and
all outcome paths; follow its workspace/setup instructions before executing it.
The [Python guide](python_workflow_drafting_guide.md) authors the same request.

Answer types are `String`, enum or fully transportable closed union. A typed
`defprompt` application may supply the question. When its answer contract is
explicitly declared, omit `:returns` to reuse that canonical type:

```lisp
(defprompt approval-question (:fills (summary :text)) -> Approval
  "Approve this recovery? {summary}")
(request-input (approval-question :summary diagnosis.summary)
  :timeout-sec 3600 :show (diagnosis.report))
```

Raw questions and prompts with an omitted arrow still need a host answer
type, such as `:returns Approval` for an enum. An explicit host return must
agree with any explicit prompt declaration. Imported aliases preserve the
type's original owner, including
through specialization and typed export. To author a call to an imported prompt,
import its answer type normally, including any generic head and nested type
arguments. Inference does not expose private types or substitute caller-local
names; typed producer capsules retain their own type environment. No answer
type is inferred from text or surrounding expected types. The runtime renders
fills/`:doc` and adds the answer contract without provider delivery instructions. Optional `:timeout-sec` is an exact
positive integer expression; omission means no deadline. `:show (evidence ...)`
accepts ordered typed relpaths to readable regular files, not strings.

Question/`:doc`/producer bytes remain semantic replay inputs. Show-only bytes
are presentation snapshots: changed, missing or unreadable evidence refuses
settlement unless the host explicitly supplies `--accept-changed-evidence`.
The override records original/observed differences and never waives path safety,
semantic replay or must-exist input checks. After settlement, current show-only
bytes need not match. Inspect the exact ID, contract, evidence hashes and deadline
before answering; enum `--value` is a JSON string, not raw text.

Cancel uses `input cancel RUN_ID REQUEST_ID --by PRINCIPAL`, with the same
state-directory and optional `--attestation`/evidence flags. Principal and opaque
attestation provide attribution, not independently verified authentication. A late
answer refuses; resume alone commits `EXPIRED` when it observes the frozen
deadline. Inspection/monitoring never expires or settles a request. Identical
settlement retries return the recorded reply; conflicting/stale IDs refuse.

One serial request is pending per run. Procedures, same-run workflow calls and
loop visits may ask sequentially; pure contexts, transitive parallel workers
and child `run-ref` programs refuse. Omitted procedure effects infer at 2.41;
explicit empty restrictions still reject host input. Older target execution and
the fixed historical `HumanReply` remain unavailable. [State](../specs/state.md#evaluated-durable-host-input-target-240),
[CLI](../specs/cli.md#evaluated-host-input-target-240), [IO](../specs/io.md#evaluated-host-input-io-target-240)
and [monitoring](workflow_monitoring.md) own details and recovery.


### Explicit OMP Session Publication

Provider session artifacts are unavailable and refuse
with `closed_program_gap`. An explicit contract uses its validated result
bundle. An ordinary text call commits its reply inline. See the [session publication contract](../specs/providers.md)
and [OMP runbook](omp_upgrade_runbook.md) for historical session publication and retained verified native `prompt resume`
(including `--in-place`), without creating scaffolds or compiling old workflows.

### Provider Prompt Dependencies

When provider prompt semantics require workspace file contents, declare exact
typed prompt dependencies on the provider result:

```lisp
(provider-result providers.execute
  :prompt prompts.implementation.execute
  :inputs (request)
  :prompt-dependencies
    (:required (inputs.work-order inputs.target-design)
     :optional (inputs.prior-findings)
     :position prepend
     :instruction "Use these files as authoritative inputs:")
  :returns ImplementationAttempt)
```

Each operand must already have a declared workspace `relpath` type. Required
paths must exist; optional paths may be absent. Optional does not mean
`Optional[Path]`. `:position` defaults to `prepend`; use `append` only when the
provider contract needs the dependency block after the base prompt. An omitted
instruction uses the standard required/optional label; an authored instruction
must be literal text.

Do not substitute strings, globs, broad ambient documentation sets, dynamic
instructions, or commands that copy file contents into an intermediate bundle.
The runtime resolves and de-duplicates present targets, renders them in
deterministic canonical path order, and bounds the exact UTF-8 dependency block
to `262144` bytes with explicit truncation. One attempt uses one immutable
snapshot; a retry reads a fresh snapshot. Evaluated resume rereads prompt
sources and dependencies to compare their digests before reusing a committed
provider result. Changed, missing or unreadable committed inputs refuse with
`effect_input_diverged` before launch; compatible results are reused without
redispatch. See [evaluated provider IO](../specs/io.md#evaluated-command-and-provider-io-target-235).

The compiler-owned typed contract and per-attempt content-free evidence are not
authoring surfaces. `runtime_plan` remains topology-only, and evidence or its
offline index never controls execution or resume. Historical YAML
content-injection behavior may remain in parity evidence, but no fresh authored
YAML path reaches it.

For a checked call the provider writes JSON matching the return type at the
runtime-bound location supplied with the output contract. The validated bundle
is the sole result channel for that call. Printing JSON to stdout cannot
satisfy the contract. For [plain text](#plain-text-and-checked-results) the
adapter verifies the terminal assistant response on the selected transport.
Logs and activity remain evidence.

Markdown reports may be written and referenced by fields in the structured
result, but the report is not parsed later for semantic state.

Good pattern: pass the validated typed provider result directly to `match`
and carry its actual report path as data. The complete evaluated recipe above
shows supported provider transport.

Bad pattern:

```lisp
(let* ((report
         (provider-result providers.execute
           :prompt prompts.implementation.execute
           :returns Path.execution-report))

       (blocker-class
         (command-result parse-blocker-class
           :argv ("python" "extract_line.py" report "Blocker Class:")
           :returns BlockerClass)))

  ...)
```

This turns a human-facing report into semantic state. That belongs only in a
marked legacy adapter.

### Prompt Obligations

An explicit return type defines the checked result contract. Use the prompt to
explain the task and the evidence needed to decide it. See
[Provider Prompt Guidance](#14-provider-prompt-guidance).

<a id="authoring-prompt-fragments---target-220"></a>

### Authoring Prompt Fragments

`defprompt` is the default way to write a provider prompt
([Default Style: One File](#default-style-one-file)): the prompt sits in the
workflow source and owns its complete visible input contract and delivery.

```lisp
(defprompt review-design-doc
  (:fills
    (target_doc :doc DesignDocPath)
    (context_docs :value List[DesignDocPath])
    (review_focus :text)
    (checks_report :path WorkReportPath))
  -> ReviewDecision
  "Review the injected target using this focus: {review_focus}\nContext document paths: {context_docs}\nChecks report path: {checks_report}")

(provider-result providers.review
  :prompt
    (review-design-doc
      :target_doc completed.target_doc
      :context_docs completed.context_docs
      :review_focus inputs.review_focus
      :checks_report inputs.checks_report)
  :model inputs.review_model
  :effort inputs.review_effort
  :timeout-sec 3600)
```

A `defprompt` without an arrow selects terminal text. Write `-> String`
to check a JSON string, or specify another explicit contract such as
`-> Value` for opaque JSON. The application is named and fully applied.
Each declared slot appears once.
The compiler normalizes fill order to declaration order. The prompt owns
delivery and fills. Adding `:returns` to an application fails with
`prompt_return_redeclaration_forbidden`. Its fills replace call-site
`:inputs` and `:prompt-dependencies`.

Choose slot kinds by delivery:

| Kind | Use |
| --- | --- |
| `:doc PathType` | Inject one required existing workspace file through the fixed prepend dependency lane. Do not put `{slot}` in the template. |
| `:text` | Insert exact `String` bytes inline. |
| `:value T` | Insert canonical JSON for a uniquely supported static type. Includes recursively supported `List[T]`, such as `List[DesignDocPath]`. |
| `:path PathType` | Insert one POSIX path reference line, not file content. |

A `:doc` fill makes the file's bytes an input of the step, and `resume`
compares a committed step's input with the workspace as it is now. For a
document that a later step of the same run edits (a plan, notes, a memory
file), pass the path (`:path`) or name the document in the prompt; use `:doc`
only for documents nothing in the run writes, and never on a living document
read by an agent turn. Otherwise `resume` finds that step's input changed,
although only the run itself edited the file.

Every `:text`, `:value`, and `:path` slot needs at least one `{slot-name}`
placeholder. `{{` and `}}` produce literal braces. Placeholders do not support
format operators, indexing, attribute access, whitespace, or expressions.

Refinements are optional constraints, not nominal prompt brands. They may only
narrow an already supported kind/renderer pairing. In particular, `:value`
does not convert `T` to the Workflow Lisp `Value` type. Closed unions and
eligible lists of unions use canonical JSON; optional, map, reference,
resource and schema fragment rendering are not generally admitted.

A fully applied prompt is a value of type `Prompt[T]`, where `T` is its
result, including `String` for an omitted arrow. Use it only as an argument.
Write it as the `:prompt` of a call or pass it to a procedure parameter of
type `Prompt[T]` (see
[Roles](#roles-bind-a-provider-once)). Do not bind it with `let*`, partially
apply it, store it in a record or list, return it, pass it as a procedure
reference or nest it in another fragment; each is refused, most with
`prompt_value_escape` ([frontend specification §8.7.1](design/workflow_lisp_frontend_specification.md#871-defprompt-target-220)).
Keep an existing extern-backed call when it needs
independent `:inputs`, authored `:prompt-dependencies`, or an authored
`:returns`.

The compiler and runtime bind the fragment program with
`compiled_prompt_fragment_identity`; authors do not construct or persist that
field. A changed declaration, result contract, or fill expression changes
program identity and is ordinary resume drift. Runtime prompt snapshots are
evidence views, not an authoring or recovery surface.

### Roles: bind a provider once

A workflow with a planner, a coder and a reviewer repeats the same provider,
model, effort and timeout at every call of each. Bind each role once with
`ask` from `std/ask` and call it with a prompt:

```lisp
(import std/ask :only (ask))
...
(defworkflow run ((task String)) -> Verdict
  (let* ((planner (bind-proc (proc-ref ask) :who providers.claude :model "claude-opus-5-5" :effort "high" :timeout 1800))
         (coder (bind-proc (proc-ref ask) :who providers.claude :model "claude-sonnet-5-5" :effort "medium" :timeout 1800))
         (plan (planner (plan-steps :task task)))
         (changes (list/map-effect ((step (list/take plan.steps 4))) :max 4
                    (coder (do-step :task task :step step)))))
    (planner (judge :task task :steps plan.steps :changes changes))))
```

`plan-steps`, `do-step` and `judge` are `defprompt` declarations with result
types `Plan`, `Change` and `Verdict`: one role is called with prompts of
several result types, and each call returns its prompt's type. The complete
program is [`workflows/examples/ask_roles.orc`](../workflows/examples/ask_roles.orc);
compile it with
`python -m orchestrator compile workflows/examples/ask_roles.orc --provider-externs-file workflows/examples/inputs/ask_roles/providers.json`.
It has been run with stand-in providers only.

- **Prerequisites.** Target 2.41, `defprompt` declarations and each provider
  extern in the manifest. The actual prompt selects delivery through `std/ask`.
  See [the two string modes](#plain-text-and-checked-results).
- **Literals for fixed models, an input for one that changes per run**
  ([Default Style: One File](#default-style-one-file)). A role whose model is
  fixed has it written where the role is bound: `:model "claude-opus-5-5"`.
  When a search or an operator varies the model from run to run, take it from
  a workflow input, `((task String) (code_model String))`, and bind
  `:model code_model`; the value is fixed for the run. A timeout below 1
  refuses the call when it is reached (`provider_timeout_nonpositive`).
- **Bind the role in a `let*`, call it by that name.** Its operands are
  evaluated once, at the binding. Do not pass a role to a procedure, return
  it or choose one with `if`: those are refused. Calling it through a second
  name bound to it is refused when the role binds a name or an expression, as
  one bound from inputs does; with only literals and extern names bound the
  call builds. A role bound with a provider extern can be called inside a
  `let-proc` local; one bound from a `Provider` parameter cannot. A workflow
  called with `call` binds its own roles.
- **Your own wrapper** when `ask`'s four options do not fit, for example to
  keep the provider template's default model: a generic `defproc` with a
  `Provider` and a `Prompt[T]` parameter, bound the same way.

  ```lisp
  (defproc ask-default :forall (T) ((who Provider) (prompt Prompt[T])) -> T
    (provider-result who :prompt prompt))
  ```

- **What a call's identity holds.** Each call has the identity of the same
  call written in place, followed by the wrapper's frame, which names the
  prompt and the extern (`std/ask::ask<ask_roles::do-step@providers.claude>`).
  Editing a literal model, effort or timeout in a role's binding after a run
  makes plain `resume` print a plan whose cut is that role's first committed
  step; renaming a prompt or binding another extern moves the identities of
  its calls.
- **Not covered.** An agent turn is written in place, since `ask` makes fresh
  calls; a phased call and a `request-input` question take a prompt written in
  place. `ask` makes composed calls: a role that forks a session or uses
  two-turn delivery is bound from your own wrapper, shown in
  [Provider Calls From An Existing Session](#provider-calls-from-an-existing-session)
  and [Two-Turn Contract Delivery](#two-turn-contract-delivery).

The rules are the [frontend specification's §8.7.1](design/workflow_lisp_frontend_specification.md#871-defprompt-target-220)
and [§7.8](design/workflow_lisp_frontend_specification.md#78-procedure-references);
the API is in the [library reference](lisp_library_reference.md#roles-with-stdask).

### Authoring Prompt Output Positions

Use an explicit checked return and one `:path :out` slot when the prompt must
tell the provider where to write one required UTF-8 file and the runtime must
validate that same path.

```lisp
(defprompt review-design-doc
  (:fills
    (target_doc :doc DesignDocPath)
    (review_report_target_path :path :out ReviewReportTargetPath))
  -> ReviewDecision
  "Review the injected target. Write the review to {review_report_target_path}.")

(provider-result providers.review
  :prompt
    (review-design-doc
      :target_doc completed.target_doc
      :review_report_target_path inputs.review_report_target_path)
  :model inputs.review_model
  :effort inputs.review_effort
  :timeout-sec 3600)
```

The slot's one named fill drives both the rendered POSIX path and one required
file postcondition. The prompt still owns one structured result:
`ReviewDecision` remains semantic authority for the decision and its declared
fields, while the generated file contract validates the human-facing report.
The historical first consumer, `review-design-docs` in
`tests/fixtures/workflow_lisp/retired_examples/review_revise_design_docs.orc`,
is not an evaluated copy target; the slot contract itself remains admitted.

Do not add a call-site output declaration, duplicate the path in another
contract, or infer a general relationship between an output slot and a result
field. Output-position names and resolved destinations must be disjoint from
the structured-result bundle before the provider starts. The prompt and
post-attempt validators process the output position first and the structured
result second; neither artifact mapping enters state unless both pass.

Output positions do not add optional files, directories, globs, dynamic
output sets, arbitrary file schemas or a second result channel. Diagnostic
prompt-identity and judgment-view contracts are scoped separately below.

### Inspecting Prompt-Attempt Identity

Prompt identity and drift evidence is diagnostic, never a workflow value or
resume decision. The [prompt-identity contract](design/workflow_lisp_prompt_identity_diagnostics.md)
owns Q3's versioned snapshot and report behavior; its older-route evidence does
not establish evaluated-profile availability. Use the evaluated lifecycle and
reader contracts for reports from an evaluated run.

### Inspecting Judgment Views

Q4 judgment views are removed from `report` with the retired-run readers (kept
at the git tag `archive/retired-run-readers-2026-11-11`); there is nothing to
inspect on current runs. See the
[judgment-view contract](design/workflow_lisp_judgment_views.md) and the
[capability matrix](capability_status_matrix.md) for the panel's exact scope;
older-profile snapshot evidence does not qualify evaluated readers.

### Authoring Phased Contract Delivery (Target 2.39)

Compile a fragment-backed phased provider call, then exercise its public
lifecycle with a deterministic interactive provider. You get a validated review,
its report file and a downstream typed result without credentials or paid calls.

Phased delivery offers the task once, then the generated result contract in a
second turn of the same client. Invalid submissions receive bounded correction
in that client. The [provider contract](../specs/providers.md#evaluated-phased-provider-delivery-target-239)
and [phased design](design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration)
own admission and lifecycle; the [migration plan](plans/2026-10-16-phased-execution-239-plan.md)
tracks deterministic evidence separately from live-provider qualification.
Phased delivery needs a template validated for an interactive client. For the
same split of task and contract on the ordinary session templates, with no
interactive client, use [Two-Turn Contract Delivery](#two-turn-contract-delivery).

1. Use a checkout containing
   [`tests/fixtures/phased_239/main.orc`](../tests/fixtures/phased_239/main.orc)
   and its sibling provider/command manifests and `after.py`. Follow the
   [repository setup](../README.md#try-it) for Python 3.11+ and development
   dependencies (including pytest-xdist), and have tmux installed. Run from the
   repository root. No external input files, provider CLI or authentication are
   needed: the tests supply a temporary Codex shim backed by
   [`fake_phased_interactive.py`](../tests/fixtures/providers/fake_phased_interactive.py).
   The fixture takes a subject string and a report path under `outputs` that
   must initially be absent. Its typed review contains an approval Boolean;
   the declared downstream command converts that value to an integer.
2. Inspect the fixture's call shape. This is an excerpt, not a standalone module:

   ```lisp
   (provider-result providers.review
     :prompt (review :subject subject :report report)
     :delivery :phased
     :materialization-attempts 2
     :timeout-sec 60
     :model "bound-model"
     :effort "low")
   ```

   The prompt must be a fragment application
   with a generated nonempty result contract. Materialization attempts must be
   an integer literal from 1 through 3, defaulting to 2 when omitted. This counts
   **total submissions**, including the first, within one provider attempt.
   It is legal only with phased delivery. An explicit positive integer literal
   timeout is required; booleans, expressions and inherited defaults do not
   supply it. Task, correction, shutdown and first commit share that one deadline.
3. Run this complete command sequence from the repository root. Compilation
   needs no external provider. The fixture is recorded at 2.39 and kept so;
   this release refuses that header. Its prompt already declares a checked
   result, so compile a copy with the 2.41 header as the tests do. The last command is the deterministic public
   smoke and should run in a tmux session, as required for multi-module suites:

   ```bash
   COPY="$(mktemp -d)" && cp tests/fixtures/phased_239/* "$COPY"/
   sed -i 's/(:target-dsl "2.39")/(:target-dsl "2.41")/' "$COPY/main.orc"
   python -m orchestrator compile "$COPY/main.orc" --entry-workflow main::run --source-root "$COPY" --provider-externs-file "$COPY/providers.json" --command-boundaries-file "$COPY/commands.json"
   pytest -q -n 16 --dist=worksteal tests/test_workflow_evaluated_phased.py tests/test_workflow_evaluated_phased_recovery.py -k public_phased
   ```

What happens:

- Compilation validates the source, named provider binding and declared command
  closure, and writes the checked build artifacts at its reported build root.
- The tests create temporary workspaces and report/result candidates, exercise
  public run/resume with the interactive shim and inspect the memo and typed
  downstream result. Successful publication requires joint file/result
  validation, natural zero exit and complete ingress/transport shutdown before
  the evaluator commits; forced termination cannot establish success.
- Correction stays in the same client. Exhaustion publishes no result. A crash
  before commit follows K4: prove exact old-attempt cleanup, discard provisional
  candidates, then rerun the **whole visit** at a fresh ordinal. It may repeat
  paid work in a real provider. Ambiguous cleanup blocks redispatch. A committed
  visit follows K3: validate its inline memo proof and finish settlement without
  launching the provider or requiring diagnostic ledgers/candidate files.

A passing smoke establishes this deterministic lifecycle, not paid-provider
qualification. For a real call, bind the named provider to a template explicitly
validated for interactive_terminal_turn_queue.v1; a provider name, TTY or native
session support is insufficient. Missing/malformed capability refuses before
launch without composed fallback. Agent-valued calls, session/context capture,
parallel phased workers, supervision/peer groups and confined phased providers
remain excluded. Historical target-2.23 Q5 fixtures and results remain historical.

### Two-Turn Contract Delivery

Use a checked prompt with `:delivery :two-turn` to give the agent its output
contract after it finishes the task. For Pi, choose an explicit `:model`.
All three bindings can open the task in Pi's terminal with `--chat`. If the
task runs headlessly, the binding determines whether you can message it.

| Binding | Headless two-turn task | Ordinary one-turn checked call |
| --- | --- | --- |
| `pi` | RPC messages by default, closed JSON with `--no-chat` | Same |
| `pi_metered` | Closed JSON | Closed JSON |
| `pi_plain` | Closed JSON | Closed, unmetered CLI stdout |

Contract and correction turns use the same checked native file with input
closed. See the [Pi contract](../specs/providers.md#pi-transport-and-sessions)
for setup and usage limits. The ordinary transport has stand-in and synthetic
SDK coverage. [Managed Pi leads](#175-questions-and-steering) have separate
installed-provider checks.

For a minimal Pi workflow, save this as `pi.orc` in a new directory and put
`{"providers.review": "pi"}` in `providers.json` beside it:

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule pi) (export run)
  (defprompt task (:fills) -> String
    "Explain the purpose of this repository in one paragraph.")
  (defworkflow run () -> String
    (provider-result providers.review
      :model "gpt-6-luna" :effort "medium" :timeout-sec 600
      :delivery :two-turn
      :prompt (task))))
```

From the repository root, substitute the path where you saved it:

```sh
python -m orchestrator run /path/to/pi.orc --chat --dry-run
```

Dry-run validates without starting Pi. Remove `--dry-run` to launch its native
TUI task and use the printed attach command; finishing the task hands its checked
session to the closed contract turn. This needs installed Pi and tmux and an
existing subscription login for Pi's `openai-codex` provider. Use a model that
login supports. Drop `:delivery :two-turn` for an ordinary call: without CLI flags
it accepts operator messages through RPC; `--no-chat` closes input. `--chat`
selects the native TUI only for two-turn calls, not ordinary calls or agent turns.
Pi disables ambient skills and context files, so put instructions in the prompt
or supply an explicit readable path. It trusts the host and can edit files;
this recipe supplies no filesystem sandbox. For observation, use the headless
[observer recipe](#observe-one-provider-call), which refuses `--chat`.

The example shares one 600-second deadline across the task, the output
contract and at most one correction quoting the validator's message.
The template must have session support with a resume command
(`claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `agy`, `pi`, their `_metered` and `_plain`
twins and the built-in `codex` templates), and the call is metered on any of them; any other is refused `provider_two_turn_unsupported` before the step
starts. The [providers contract](../specs/providers.md#two-turn-contract-delivery) and the
[design](design/provider_two_turn_contract_delivery.md) own the details.

To write the keyword once per role, pass a checked prompt through a role procedure and bind each role with
`bind-proc` ([Roles](#roles-bind-a-provider-once)); `std/ask` stays composed:

```lisp
(defproc ask2 :forall (T)
    ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
  (provider-result who :model model :effort effort :timeout-sec timeout :delivery :two-turn :prompt prompt))
```

Under `run --chat`, a two-turn call bound to `claude_unrestricted_workspace`,
`codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace`, `agy`, `pi`, `pi_metered` or `pi_plain` can run its task turn in its
CLI's own terminal, which a person can attach to and type into
([providers](../specs/providers.md#interactive-task-turns-run---chat),
[monitoring guide](workflow_monitoring.md#type-into-a-live-call)). Nothing in the source changes. Give
such a call a `:timeout-sec`: a person attached to type, background work a Claude or `agy` agent
started, or a Codex sub-agent, holds the turn open, and the timeout is what ends it. An `agy` or Pi call
without one runs its task launch (`interactive_no_timeout`). A call started in a git
repository Claude has never opened shows a folder-trust question (Codex may show a trust or sign-in
screen) and falls back to its task launch unless it is answered within 60 seconds; a person attached
read-write holds those 60 seconds, which start again when they detach. A task of one
word runs its task launch too, since a CLI could read the word as one of its commands. A Codex call
does not wait for a shell command the agent left running in the background, and in the live check
such a command appeared to end with the tool call that started it (seen once; inferred). Do not rely
on one outliving its tool call: a task that needs a command's result should tell the agent to wait
for it.

An `agy` call runs in its terminal in any directory: the runtime trusts the call's launch directory
(its `:workspace`, or the workspace root) for that `agy` session only, and writes nothing to `agy`'s
settings. Trust makes `agy` load that directory's `.agents/hooks.json`, shell commands it runs on events
without the model choosing them, and its project agents, so point an `agy` call only at a directory
whose `.agents/` you accept ([security](../specs/security.md)). A trust question shown all the same is
never answered: the call runs its task launch at once and the console line names the directory. The
call waits for background commands, subagents
and timers the agent set, so a long or recurring timer holds it to its timeout: a task should not ask
the agent to schedule work for later. It does not wait for a daemon (a command that never ends, such as
a development server), so a task must not rely on one being alive for the contract turn. A foreground
command that runs longer than about 3 seconds is moved to the background by the CLI, and its end
starts a turn the call waits for.

A run interrupted between the launches runs the whole call again on `resume`, task included, over
files the task may already have edited. A capped parallel map can overshoot its cap by every item
running at once, each making up to three launches. A task whose work depends on the result's shape
should say what the result means, or stay composed.

What ran against the real CLIs (2026-11-30, one probe run each; the
[capability matrix](capability_status_matrix.md) row has the detail): `claude_unrestricted_workspace`
(Claude Code `2.1.332`), `codex_unrestricted_workspace` (`codex-cli 0.172.0`) and `agy` (`agy
1.5.20`) each ran the task and contract launches in one session and committed a word only the task
launch was given. Not run live: the correction launch, a kill between launches, a parallel map, the
`_metered` and built-in `codex` templates. A call's recorded usage is the whole call: Claude and Codex
report a resumed launch's session totals, so their last launch is kept; agy and Pi sum headless launch usage. Interactive task usage is incomplete.

## 8A. Bounded Live Provider Supervision

`with-live-providers` is unavailable and refuses with
`closed_program_gap`. See the
[live-binding contract](design/workflow_lisp_provider_live_binding.md) for the
historical one-worker/one-supervisor surface. For a reviewer that follows
progress without steering the writer, use [`with-observer`](#observe-one-provider-call).
For a lead that can answer questions and steer an exposed worker, use
[`with-lead`](#175-questions-and-steering). For periodic feedback on a named
branch, use [`every`](#178-review-a-named-branch-at-intervals).

## 8B. Recorded Provider Peer Groups

`with-live-provider-peers` is unavailable and refuses with
`closed_program_gap`. See the
[peer-messaging contract](design/workflow_lisp_provider_peer_messaging.md) for
the historical cooperative-provider surface; its execution is retired.
[Named branches](#174-named-branches) can run concurrently and combine
results at a pure join. They have no peer mailbox. The
[salvage record](design/live_provider_supervision_and_peers_salvage.md)
preserves the unscheduled peer-group design.

## Pinned Child Runs And Trials

Path-mode `run-ref` is admitted. Pin an exact literal
40-character lowercase Git commit, supply every child input, and preserve the
child's exact result contract and `:deterministic-effect-free` environment.
Relpath inputs are copied and rebound into the pinned child workspace after
validation; cloning and process boundaries are not an OS sandbox.

Use the exercised path-child fixtures in
[`tests/test_workflow_evaluated_run_ref.py`](../tests/test_workflow_evaluated_run_ref.py)
and the [path-child lifecycle](design/workflow_lisp_evaluated_execution.md#931-path-child-admission-authority-and-return)
for source, pin and root requirements. The public lifecycle recipe above
records the run-reference root used on resume.

Bundle-mode run references are unavailable on the evaluated route and
refuse with `closed_program_gap`; the `trial` form was removed and refuses
with `form_retired`. The `trial` command and the old trial SDK were removed on
2026-11-12; `orchestrator trial` exits 2 with `invalid choice`. The [DSL contract](../specs/dsl.md) and
[CLI contract](../specs/cli.md#evaluated-execution-target-235) own those boundaries.

### Confined workflow children (target 2.38, command-only)

Use `:program (:workflow name)` when commands must execute in a runtime-owned
clone and OS confinement boundary. The child is a static workflow from the
parent's checked module graph; the candidate repository supplies project files,
not executing `.orc` source or configuration. Command-only `:network :none`,
recovery and typed exports are admitted. The
[design](design/workflow_lisp_run_ref_expression_environments.md) explains the
full target; the [plan/report](plans/2026-10-14-run-ref-expression-environments-plan.md)
records command acceptance and the separate provider blocker.

Prepare a Linux x86_64 host with root-owned `/usr/bin/bwrap` and
`/usr/bin/systemd-run`, unprivileged user/network namespaces, a reachable user
systemd manager with delegated cgroup v2 `cpu`, `memory` and `pids`, and Yama
`ptrace_scope >= 1`. Admission verifies scope limits, quota and release controls;
a missing prerequisite refuses rather than falling back to host execution.
Provide a trusted Linux/amd64 OCI image layout containing `/bin/sh`,
`/usr/bin/env`, `/usr/bin/setsid`, `python3` and the project's dependencies.
Use its repository plus manifest digest, not a tag or an illustrative digest.
No provider login or API key is needed for this command-only recipe.

Image preparation is an installation step outside the workflow. There is no
public image-import CLI: use the existing `import_oci_layout` API on a local OCI
layout. The runtime reads the sealed store at `<run-ref-root>/images`, with
`records/<digest-hex>.json` and `rootfs/<digest-hex>`; it rehashes the descriptor
before launch. Obtaining the OCI layout is operator provisioning, not a runtime
registry pull. From the repository root, set `IMAGE` to the real reference and
`OCI_LAYOUT` to its existing absolute layout directory, then:

```bash
export IMAGE='your-registry/your-image@sha256:YOUR_REAL_MANIFEST_DIGEST'
export OCI_LAYOUT='/absolute/path/to/your/oci-layout'
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export DEMO_ROOT="$(mktemp -d /tmp/orc-confined-command.XXXXXX)"
export RUN_REF_ROOT="$DEMO_ROOT/run-ref"
python - <<'PY'
import os
from pathlib import Path
from orchestrator.workflow.run_ref.image_store import import_oci_layout
import_oci_layout(Path(os.environ["RUN_REF_ROOT"]) / "images",
                  os.environ["IMAGE"], Path(os.environ["OCI_LAYOUT"]))
PY
```

This minimal example has one confined producer and one ordinary host command
that consumes the exported file after child cleanup. The producer writes its
typed result through the runtime-selected bundle path. Create a pinned local
candidate repository and parent source; these setup commands are outside the
workflow, and the workflow itself contains no clone/setup shell step:

```bash
mkdir "$DEMO_ROOT/candidate" "$DEMO_ROOT/parent"
cat > "$DEMO_ROOT/candidate/produce.py" <<'PY'
import json, os
from pathlib import Path
path = Path("out/result.txt")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text("hello from the confined child\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(path)))
PY
git -C "$DEMO_ROOT/candidate" init --quiet
git -C "$DEMO_ROOT/candidate" add produce.py
git -C "$DEMO_ROOT/candidate" -c user.name=Demo -c user.email=demo@example.invalid commit --quiet -m candidate
export REVISION="$(git -C "$DEMO_ROOT/candidate" rev-parse HEAD)"
cat > "$DEMO_ROOT/parent/consume.py" <<'PY'
import json, os, sys
from pathlib import Path
text = Path(sys.argv[1]).read_text()
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(text))
PY
python - <<'PY'
import json, os
from pathlib import Path
root = Path(os.environ["DEMO_ROOT"])
parent = root / "parent"
source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule run_ref_confined) (export main)
  (defpath Artifact :kind relpath :under "out" :must-exist true)
  (defworkflow candidate-body ((seed Int)) -> Artifact
    (command-result produce :argv ("python3" "produce.py") :returns Artifact))
  (defworkflow main ((seed Int) (revision String)) -> String
    (let* ((child (run-ref :source (:repo "REPOSITORY" :commit revision)
                    :program (:workflow candidate-body) :inputs (:seed seed)
                    :policy (:environment :confined :image "IMAGE" :network :none
                             :limits (:wall-seconds 300 :memory-mib 1024 :cpus 1 :pids 64
                                      :workspace-mib 32 :output-mib 8)))))
      (match child
        ((COMPLETED c)
          (command-result consume :argv ("python3" "consume.py" c.result.value) :returns String))
        ((FAILED f) f.code)))))'''
(parent / "run_ref_confined.orc").write_text(
    source.replace("REPOSITORY", (root / "candidate").as_uri()).replace("IMAGE", os.environ["IMAGE"]))
(parent / "commands.json").write_text(json.dumps({
    "produce": {"stable_command": ["python3", "produce.py"], "closure": []},
    "consume": {"stable_command": ["python3", "consume.py"], "closure": []}}))
(parent / "providers.json").write_text("{}")
(parent / "inputs.json").write_text(json.dumps({"seed": 1, "revision": os.environ["REVISION"]}))
PY
```

Run the public lifecycle from the parent workspace so its command paths and
resume recipe remain stable. `RUN_REF_ROOT` must retain its canonical absolute
spelling. Read `RUN_ID` from the new directory beneath `runs` (or its `run.json`):

```bash
cd "$DEMO_ROOT/parent"
python -m orchestrator compile run_ref_confined.orc --entry-workflow run_ref_confined::main --source-root . --command-boundaries-file commands.json --provider-externs-file providers.json
python -m orchestrator run run_ref_confined.orc --entry-workflow run_ref_confined::main --source-root . --command-boundaries-file commands.json --provider-externs-file providers.json --input-file inputs.json --state-dir "$DEMO_ROOT/runs" --run-ref-root "$RUN_REF_ROOT"
export RUN_ID='the-new-run-directory-name'
python -m orchestrator resume "$RUN_ID" --state-dir "$DEMO_ROOT/runs" --run-ref-root "$RUN_REF_ROOT"
python -m orchestrator report --run-id "$RUN_ID" --runs-root "$DEMO_ROOT/runs" --format json
```

Resume the **parent** run after interruption; the public CLI does not provide
an independent confined `CHILD_ID` resume entry. Its coordinator recovers the same
child once a child effect is committed, reuses that prefix and reruns only a
permitted pending attempt. A durable child terminal is reused even with zero
commits. This is at-least-once command execution before commit, so retain the
ordinary `must_not_repeat` boundary for work that cannot safely repeat. Completed
resume dispatches nothing; a recorded cleanup obligation is retried, with exit 2
and `run_ref_cleanup_pending` while still pending, then exit 0 after completion.
The public command integration test
[`test_increment_a_public_lifecycle_with_commands`](../tests/e2e/test_e2e_run_ref_confined.py)
adds a second child command, kills externally after the first commit, and checks
same-child recovery, parent consumption and repeated completed resumes/reports.

The call returns `COMPLETED` with `result.value`, `workspace_delta` and
`accounting`, or `FAILED` with `code`, `detail` and `accounting`; pre-release
structural/admission failures still abort the parent. Match the union before
reading its value. Output paths require a nonempty workspace-relative `:under`
and `:must-exist true`; runtime copies and rebases validated files under
`<under>/.run-ref-exports/<parent-run>/...` before clone cleanup. Exports survive
cleanup; manually retiring the parent means removing its run root and associated
export directories. The 32 MiB workspace requires at least 992 MiB memory under
the profile's `workspace + 960` rule; the example supplies 1024 MiB.

Confined children exclude nested run references, parallel effects, sessions/context,
Agent allocation/turns, dynamic evaluation, trials, human/resource effects and
`provider-bundle-path`. A confined site is also excluded from serial or parallel
`list/map-effect` frames. Image-pinned interpreters execute project scripts as
arguments; command `closure` entries cannot resolve into the mutable clone.
The independent [Agent recipe](#agent-sessions-target-238) runs outside this
child profile and does not widen it.

Public confined provider sites still refuse with
`run_ref_provider_transport_unavailable` before state/holder creation. Private
per-leaf Holder transport and synthetic checks do not qualify native auth/TLS or
the public `:model-only` route. The selected native Codex transport uses existing
managed ChatGPT login (`authMethod=chatgpt`), with no API key; managed-policy
qualification remains blocked in the [plan/report](plans/2026-10-14-run-ref-expression-environments-plan.md#task-10-provider-transport).
Claude and other transports require separate qualification. The full provider
module in the design and the future best-of-N migration are not runnable templates.

## 9. Structured Command Results

Use `command-result` when a deterministic command or certified adapter returns
structured state.

`:returns` may name a record, a union, or any currently transportable type
directly. If current behavior genuinely
has a meaningful fixed result shape, model that shape as a record. Otherwise,
prefer a direct scalar/enum/path/optional/list/map return over inventing a
transport-only one-field wrapper.

```lisp
(defrecord ChecksResult
  (checks-report Path.checks-report)
  (status String))

(command-result run-checks
  :argv
    ("python"
     "workflows/library/scripts/run_checks.py"
     "--commands" inputs.check-commands
     "--report" inputs.checks-report-target)
  :returns ChecksResult)
```

`command-result` requirements:

- the command has declared inputs;
- the command has declared outputs;
- the command exposes structured result state;
- the command's effects are visible;
- the result is exposed only after validation succeeds;
- stdout parsing is not semantic authority.

### Certified Command Adapters

Use a certified adapter when the runtime does not yet have a native effect.

Examples:

- legacy queue move script;
- legacy ledger update script;
- legacy report normalizer;
- legacy path resolver;
- legacy external tool wrapper.

A certified adapter must have a registered adapter name, declared argv shape,
declared input/output contracts, declared effects, fixtures, source-map origin,
and a migration/deprecation note if it should become runtime-native later.

Bad:

```lisp
(command-result move-item
  :argv ("python" "-c" "... complex inline script ...")
  :returns Json)
```

Better:

```lisp
(command-result normalize-summary
  :adapter normalize_result
  :inputs
    ((execution_report completed.execution_report)
     (review_report approved.review_report))
  :returns ImplementationSummary)
```

Use direct `command-result :adapter` only for non-resource, non-resume
certified adapters with declared typed fields. Resource transitions and
reusable-state helpers were removed ([Section 13.1](#131-removed-forms)); do not
hide those semantics in an arbitrary command workaround.

## 9A. Pure Computation And Typed Projection

If the logic is a comparison, a count, a boolean combination, a default, a
reason string, or typed record/union construction over values you already
have, write it in the language. Do not shell out.

The operator surface is closed and shared by compile-time folding and the
runtime evaluator (normative table:
[Workflow Lisp Frontend Specification](design/workflow_lisp_frontend_specification.md),
Section 10.2):

| Group | Operators |
| --- | --- |
| Equality | `=`, `!=` over `String`, `Int`, `Bool`, `Symbol`, same-type enums |
| Ordering | `<`, `<=`, `>`, `>=` over `Int` pairs or `Float` pairs |
| Boolean | `and`, `or`, `not` |
| Arithmetic | `+`, `*`, `min`, `max` over two or more operands, all `Int` or all `Float`; `-` over two; `/` over two `Float`; `int/div` (rounds toward negative infinity) and `int/mod` (sign of the divisor) over two `Int`; `float/abs`, `float/sqrt`, `float/log` (natural) over one `Float` |
| Conversion | `int/to-float`; `float/floor` and `float/round` (halves to even) to `Int`, refused outside 64 bits |
| String | `string/concat`, `string/empty?`, `symbol/name` |
| Option | `some?`, `or-else` |
| Record | `record-update` |

A decimal literal (`1.5`, `-0.25`, `2e-3`) is admitted wherever an expression
is admitted. Mixed numeric operands refuse at compile time; conversion must
be explicit. Integer arithmetic fails closed on 64-bit overflow, and
non-finite floats at input/result/resume boundaries refuse with
`float_not_finite`. The [numeric contract](design/workflow_lisp_numeric_surface.md)
owns exact arities, rounding and domain rules.

There is no float equality, path-string concatenation, regex, time, randomness
or IO in pure expressions. Use the list surface in Section 17.2 for collection
operations; record a capability gap rather than inventing operators.

Typed projection example — compare, default, and construct without Python:

```lisp
(defworkflow orchestrate
  ((approved Bool)
   (status String))
  -> SelectorSummary
  (record-update
    (record SelectorSummary
      :status status
      :ready false)
    :ready (or approved (= status "READY"))))
```

Choosing the surface:

| Behavior | Use |
| --- | --- |
| Compare, count, combine, default, build a reason string or typed value | Pure expressions / `defun` |
| Produce a typed record/union from existing typed values | Pure typed projection in lexical scope |
| External tool, process spawn, network, git, real shell work | `command-result` with a certified adapter |
| Durable resource mutation | No authored form; see Section 13.1 |

Pure values stay in the lexical environment; they have no generated step,
private projection bundle or memo entry. Resume recomputes them while reusing
committed effect results. The historical flat-route `pure_projection` payload
limit and split-expression workarounds do not govern evaluated programs.

Pure evaluation fails closed on overflow, invalid operand types, division by
zero, float domain errors and non-finite results. See the numeric contract for
exact diagnostics and Section 2A for public evaluated evidence.

Routing is not generally proof. `(if (= status "READY") ...)` may choose a
branch, but it never makes union variant fields readable. Typed
`.variant` equality and inequality comparisons are the deliberate exception.

## 10. Pattern Matching And Variant Proof

Use `match` when directly deconstructing a union:

```lisp
(match implementation
  ((COMPLETED c)
    (record-completed
      :execution-report c.execution-report))

  ((BLOCKED b)
    (record-blocked
      :progress b.progress-report
      :class b.blocker-class
      :reason b.blocker-reason)))
```

Inside the `COMPLETED` arm, `c.execution-report` is available. Inside the
`BLOCKED` arm, `b.progress-report`, `b.blocker-class`, and
`b.blocker-reason` are available. The proof is arm-local.

Ordinary `if` and `cond` may establish the same branch-local
proof from a typed union discriminant:

```lisp
(if (= attempt.variant COMPLETED)
    (record-completed :execution-report attempt.execution-report)
    ...)

(cond
  ((= attempt.variant COMPLETED)
   (record-completed :execution-report attempt.execution-report))
  ((= attempt.variant BLOCKED)
   (record-blocked :progress attempt.progress-report)))
```

Each condition must resolve to exact `Bool`. Condition effects execute left to
right and at most once; `and` and `or` skip unselected operands. A `cond`
without `else` is accepted only when a pure statically true terminal or the
closed variant facts make its final false environment unreachable. The
compiler retains runtime `requires_variant` guards and resume-time proof
validation for narrowed field reads.

Ordinary scalar predicates and status mirrors remain proof-neutral:

```lisp
;; Bad: a status mirror does not prove the union discriminant
(if (= implementation.status "COMPLETED")
    implementation.execution-report
    ...)
```

Prefer `match` for exhaustive deconstruction; use typed discriminant `if` or
`cond` when branch control is clearer. Current evaluated composition evidence,
including nested native union values, is in
[`tests/test_workflow_evaluated_totality.py`](../tests/test_workflow_evaluated_totality.py).

### 10.1 A Step That May Be Unable To Answer

When a provider may be unable to do its task, give its result a variant that
says so, instead of leaving it to invent a value or fail the attempt:

```lisp
(defunion MoveOutcome
  (Moved (position String))
  (Blocked (reason String)))

(let* ((white (provider-result providers.white :prompt prompts.white
                :inputs (state.position) :returns MoveOutcome)))
  (match white
    ((Moved w) (continue (loop-state :like state :position w.position)))
    ((Blocked w)
      (done (variant GameOutcome Blocked :side "White" :reason w.reason)))))
```

`Blocked` is an ordinary committed result; the runtime does not retry it, and
`match` routes it to a typed outcome of the loop (here the workflow's own
`GameOutcome` union). Authored prompts carry no transport instructions, such as
result-file paths or environment variables: the runtime renders the delivery
contract for the transport it selects. The full example, whose prompts are
externs, is
[`experiments/agent_chess/chess.orc`](../experiments/agent_chess/chess.orc).

## 11. Contexts And Derived State

These private context concepts remain useful for admitted helper composition.
Resource transitions, materialized views and reusable phase state were removed
([Section 13.1](#131-removed-forms)); consult Section 2A before copying a
library recipe.

High-level Lisp should derive state paths from private context, not from public
path plumbing. Public workflow inputs are for caller
intent; runtime context is for allocation, checkpointing, idempotency, resume,
and provenance.

Common library/internal context records:

```lisp
(defrecord RunCtx
  (run-id RunId)
  (state-root Path.state-root)
  (artifact-root Path.artifact-root))

(defrecord PhaseCtx
  (run RunCtx)
  (phase-name Symbol)
  (state-root Path.state-root)
  (artifact-root Path.artifact-root))

(defrecord ItemCtx
  (run RunCtx)
  (item-id String)
  (state-root Path.state-root)
  (artifact-root Path.artifact-root)
  (ledger Path.state-existing))

(defrecord DrainCtx
  (run RunCtx)
  (state-root Path.state-root)
  (manifest Path.state-existing)
  (ledger Path.state-existing))
```

These records may appear in stdlib modules, reusable helper internals, low-level
fixtures, executable contracts, source maps, and Semantic IR. They should not
be exposed as ordinary public inputs for a promoted high-level workflow unless
the workflow is explicitly a low-level fixture or compatibility bridge.

When a promoted entry workflow omits one of these context parameters for an
internal reusable call, Workflow Lisp records that omission as private
executable-context metadata. Public authored inputs stay public; runtime-owned
context bindings, managed write roots, and historical compatibility-bridge values
stay off the public boundary.

### 11.1 Boundary Authority Classes

Classify every path-like boundary value of a parent-callable candidate by
authority before exposing it:

| Class | Meaning | Treatment |
| --- | --- | --- |
| `public_authored` | The caller genuinely chooses the value: steering doc, target design, explicit output root | Keep public |
| `compatibility_bridge` | Historical state/artifact path retained for a supported persisted consumer | Keep only while that consumer contract remains, labeled with a retirement route |
| `runtime_derived` | Derivable from run context or resource identity | Bind internally; not a public input |
| `generated_internal` | Compiler/runtime-owned bundle, write root, temp, or sidecar | Allocate privately |
| `materialized_view` | Deterministic rendering of a typed value | Allocate as a view; never semantic authority |

If most of a workflow's inputs are bookkeeping paths, the boundary is
YAML-shaped: derive or hide the internals and keep only authored inputs plus
labeled bridges public. The classification taxonomy, census evidence, and
promotion gates are owned by
`docs/design/workflow_lisp_generic_core_expression_surface_adapter_retirement.md`.

Use helpers:

```lisp
(phase-ctx ctx 'implementation)
(phase-target ctx "execution-report.md")
```

Use those helpers inside library or lower-level procedures that already receive
private context. At higher-level call sites, prefer domain calls that allow the
compiler/runtime to provide the context privately:

```lisp
(run-work-item item)
```

Avoid:

```text
"${inputs.state_root}/implementation_state.json"
"${inputs.state_root}/execution_report_path.txt"
"${inputs.state_root}/implementation_outcome_before"
```

Those paths may exist after lowering, but they should not be ordinary high-level
authoring concerns.

### 11.2 Path Management

Before adding a path field, decide who semantically owns that path:

| Path class | Examples | Authoring rule |
| --- | --- | --- |
| Public authored input | target design doc, baseline design doc, steering doc, explicit output root | Keep as a typed public input when the caller genuinely chooses it. |
| Source or context document | prompt context doc, design reference doc, check-command spec | Model as a typed path value or typed request field. |
| Provider/command result bundle | structured `provider-result` or `command-result` bundle | Let the runtime bind the output target and validate the declared bundle. |
| Generated internal path | write root, checkpoint path, temp path, result-bundle sidecar | Let the runtime place it under the run root ([State](../specs/state.md#attempt-directories)); never expose as ordinary public input. |
| Public report or summary | drain summary, review report, operator-facing artifact | Prefer boundary publication policy or observability rendering over body plumbing. |
| Prompt rendering | provider prompt input text | Pass supported scalar, record, relpath, exact `Value`, closed union, or recursively renderer-admitted `List[T]` values in `:inputs`; use `:prompt-dependencies` when the provider also needs a relpath target's body. Other composite shapes require an implemented checked route. |
| Compatibility file | YAML-era pointer, selection bundle, legacy ledger view | Declare a labeled bridge with owner, source value, renderer/schema, and retirement condition. |
| Durable resource state | backlog item state, drain state, recovery state | No authored form changes durable resource state; do not emulate one with arbitrary writes. |

Litmus test: if deleting the path field would not change the workflow's
semantic domain input or output, the path is probably private, generated,
runtime-derived, a materialized view, or a compatibility bridge. It should not
be ordinary authored data.

If the only way to compute a path is string concatenation such as
`"${inputs.state_root}/..."`, stop and classify the value first. The fix is
usually one of:

- move the value into a typed request record;
- derive it from private context (the runtime owns generated paths);
- make it a provider/command structured-output target;
- publish it at the boundary;
- declare it as a compatibility bridge; or
- keep it behind a certified adapter if it is truly legacy protocol work.

## 12. Transitions Instead Of Gates

A gate asks: may I continue?

A transition says: given state `S` and event/output `E`, validate `E`, produce
`S'`, expose typed outputs, and route by explicit outcome.

Do not fix brittle gates by adding more gates. Replace gate-shaped logic with
typed outcomes and transitions.

Avoid:

- `(file-exists? path)`
- `(status-string-equals? path "APPROVED")`
- `(parse-report-line report "Review Decision:")`
- `(pointer-file-points-to? path)`
- `(mtime-newer-than? output phase-start)`
- `(recovery-gate ...)`

Prefer typed `match`, admitted provider/command results, and ordinary bounded
composition. State/resource effects remain governed by Section 2A; the
high-level helpers below have their own availability limits.

## 13. Standard High-Level Forms

This section describes high-level forms. Availability depends on current
frontend support and on the form having a reviewed lowering contract. A
standard-library form is safe authoring guidance only when it lowers through
visible generated statements, effects, state layout, proof behavior, and source
maps.

Treat these forms as stdlib authoring conveniences backed by generic `.orc`
composition, not opaque language builtins. The stdlib owns concrete helper
schemas and loop policy; the language/compiler owns generic typed dataflow,
effect visibility, source maps, and generated path handling.

A stdlib form must reduce a recurring correctness burden, not only punctuation.
Every effect it generates stays visible and source-mapped, and a command-backed
form uses certified command adapters, not hidden inline glue.

Do not replace a missing or unsupported standard-library lowering with ad hoc
inline command text, report parsing, pointer choreography, or macro-generated
hidden effects. Either use the supported form, add a reviewed lowering
contract, or record a capability gap. The lower-level Core mapping remains a
compiler/runtime contract, not an alternate authored surface.

| Missing-form context | Required disposition |
| --- | --- |
| Historical migration evidence | `preserve_captured_baseline` |
| New authoring | `record_capability_gap` |
| New YAML/YML workaround | `prohibited` |

### 13.1 Removed forms

`run-provider-phase`, `produce-one-of` (with its `provider` producer),
`resume-or-start`, `resource-transition`, `finalize-selected-item`,
`backlog-drain`, `materialize-view`, `defresource` and `deftransition`, and the
library modules `std/drain` and `std/resource`, were removed: no evaluated
target admitted them. Each head refuses with `form_retired` at every target,
and an import of either module refuses with `module_not_found`. The last
version with them is git tag `archive/pre-one-target-2026-11-12`.

### 13.2 `review-revise-loop`

This ordinary stdlib composition is usable only when its selected hooks and
generated effects are admitted by the evaluated graph. Its context/publication
recipe is not a current copy target. The [frontend review-loop baseline](design/workflow_lisp_frontend_specification.md#27-review-revise-loop)
owns the promoted schemas; the original integration delta is historical; use [Section 13.3](#133-improve) for the
publicly exercised evaluated review/revise recipe.

<a id="137-improve"></a>

### 13.3 `improve`

`std/improve` reviews and revises a typed record under a bounded round limit,
then returns the candidate with APPROVED, BLOCKED or EXHAUSTED. Use that returned
candidate downstream; EXHAUSTED may contain an unreviewed final revision.
The [library reference](lisp_library_reference.md#review-and-revise-with-stdimprove)
owns the target-specific APIs, complete examples, dependencies, operating route
and composition limits. Choose review/revise versus generating alternatives
using the [task chooser](lisp_library_reference.md#choose-by-task).

<a id="target-236-local-hooks"></a>
<a id="target-239-local-hooks"></a>

#### Target 2.40 local hooks

See the [complete local-hook example](lisp_library_reference.md#target-239-local-hooks)
and its inference/capture limits. The hooks use the W3 local-hook API; the
caller and the imported library both target 2.41.

#### Compile, run and resume the maintained proposal

See the [proposal operating route](lisp_library_reference.md#compile-run-and-resume-the-maintained-proposal),
including the workspace-owned launcher requirement.

#### `improve` rejections

See the [rejections and remaining composition limits](lisp_library_reference.md#improve-rejections).

## 14. Provider Prompt Guidance

Give each provider a specific task, the inputs it needs and the criteria
for success. Name any human-facing file it must write. Leave routing,
state paths and session IDs out of the prompt. For [plain text](#plain-text-and-checked-results)
ask for the exact reply you want. For [structured calls](#8-structured-provider-results)
the runtime supplies the result schema and delivery instructions. A
[native command](#native-provider-commands) receives only its command and argument.

### Choosing Whether to Keep a Revision

Give the author and reviewers the same audience, constraints and success
criteria. Ask reviewers what a change gains and what it loses.

**Separate evidence from corrections.** A verifier may need a full timing
breakdown to check a speed claim. The reader may need just “after training”.
If the writer sees the whole audit every round, optional caveats can crowd
out the result. Keep the evidence in the review record. Pass the reviser
a separate correction field identifying any misleading claim, why it matters
and the smallest fix.

**Separate eligibility from improvement.** Check constraints such as a
word limit with a command. Review a minimal repair before adopting it.
Allow a valid original to stand. In a long revision loop, compare the
proposed winner with the original to catch cumulative losses.

**Make tradeoffs explicit.** If clarity and accuracy must both hold, ask
reviewers to judge them separately and cite the decisive change. A pure
`defun` can require a gain on one criterion and no loss on either, keeping
the current version on a tie. A repair that restores eligibility may tie
on both. If tradeoffs are acceptable, state which criterion takes priority.
The [abstract example](#comparing-two-abstracts) shows how to turn these
judgments into a decision.

### Result Guidance

Use plain return types when the type and field names are sufficient. Add
guidance at the narrowest authored return occurrence when the producer needs
semantic help:

```lisp
:returns
  (result Bool
    :description "True only when no blocking findings remain."
    :format-hint "Write a JSON boolean."
    :example true)
```

Payload fields accept the same keys after the field type. `:example` is a
typed pure constant; for path types it is checked for path safety but the
target need not exist during compilation. Schema inclusion, imports, and
generic specialization preserve field guidance without changing type identity.

Exact `Value` is the opaque-type exception: it accepts `:description` and
`:format-hint`, but rejects `:example` because ordinary narrower literals are
not implicitly `Value`. The provider contract describes one JSON document
root; the text guidance never adds fields, an envelope, or narrower runtime
validation.

Provider/command occurrence guidance reaches the generated effect contract and
provider prompt. A `defworkflow` or effectful `defproc` return annotation is
overall callable guidance: it becomes top-level `result_guidance`, survives
shared IR, and is deliberately not injected into a provider prompt. Neither
form changes runtime validation, artifacts, routing, checkpoints, or resume.

For an extern-backed call, build a typed prompt-input record and pass that
record to `:inputs` (with an inline `defprompt`, the record is a `:value`
fill). This keeps provider inputs named, typed, and separate from runtime
bookkeeping:

```lisp
(defrecord ImplementationRequest
  (target-design TargetDesignDoc)
  (baseline-design BaselineDesignDoc)
  (approved-plan PlanDoc)
  (checks CheckSpec)
  (output-targets ImplementationOutputTargets))

(provider-result providers.execute
  :prompt prompts.implementation.execute
  :inputs request
  :returns ImplementationAttempt)
```

For supported scalar, record, relpath, exact `Value`,
closed union, and recursively renderer-admitted `List[T]` bindings, the runtime renders each
value at the provider prompt seam through the unique registered default.
Missing, unknown, shape-incompatible, or ambiguous renderer selection fails
before provider launch. The provider output still comes only from the
declared structured result contract.

Prompt rendering does not grant source-level variant proof. Use only the
renderer-admitted input shapes and keep unsupported composites behind a
separately implemented checked route; do not assume a historical phase
materialization fallback exists on the evaluated route.

Flat input lists are fine for small calls:

```lisp
(provider-result providers.execute
  :prompt prompts.implementation.execute
  :inputs (inputs.design inputs.plan)
  :returns ImplementationAttempt)
```

then the provider must produce `ImplementationAttempt`. The report explains the
work; the union value controls routing.

Do not put generated report targets, state roots, checkpoint paths, or
compatibility pointer paths in provider inputs merely so a prompt can tell the
provider where runtime-owned files live. Output targets belong in typed target
records, provider structured-output bindings, publication policy, bridge
metadata, or lower-level compatibility adapters according to their authority
class.

## 15. Operational Notes

The Lisp guide should not become a catalog of every provider/runtime feature.
Put detailed operational mechanics in provider/runtime docs. Keep these rules
visible:

- Provider aliases are typed values. Pass provider roles through typed inputs or
  provider records.
- Sessions are runtime-owned. Do not ask providers to echo, store, or restate
  session IDs in prompt content.
- Managed jobs remain runtime-managed. Do not hand-author guard wrappers,
  ad hoc audit paths, manual recovery steps, shell counters, or job
  resurrection scripts unless they are compatibility adapters with declared
  contracts and fixtures.
- Use explicit [candidate generation and selection](lisp_library_reference.md#generate-candidates-and-select)
  when comparing alternatives. The maintained example returns a typed selection;
  it requires separate clones and does not merge the winner. Declare evaluator
  evidence in domain result types when downstream policy needs it.

## 16. Reuse And Modularity

Prefer narrow public workflows over reusable procedures and pure helpers rather
than one-off monoliths.

Before drafting a new unit, check the workflow and procedure libraries for:

- existing public phase boundary or internal phase procedure;
- existing design/plan/implementation stack;
- existing review loop;
- existing selected-item runner;
- existing adapter;
- existing result type.

Caller-visible outputs should come only through the declared return type.

Pass narrow cross-boundary data:

- typed inputs;
- typed context;
- typed provider roles;
- typed result records/unions.

Avoid:

- ambient globals;
- workspace-wide file globs;
- prompt-text routing;
- caller/callee provider-template merging;
- out-of-band pointer files.

Use typed `WorkflowRef[...]` parameters only for static orchestration strategies
that abstract over whole public workflow boundaries whose independent identity
matters. Workflow refs resolve at compile/module-link time, not by runtime
dynamic loading. Compile-time formal WorkflowRef/ProcRef parameters are
supported and erased. References cannot become runtime-bound public workflow
input contracts or cross outputs, records, artifacts, provider or command
results, or state. Prefer `ProcRef[...]` for internal behavior.

Use `ProcRef[...]` for compile-time procedure composition: typed procedure
parameters, explicit `(proc-ref name)` literals, keyword-only `bind-proc`
partial application, forwarding through `ProcRef[...]` parameters, and lexical
call-through after residual specialization. Keep ProcRef values on the
compile-time side of the boundary: do not route them through workflow outputs,
records, unions, artifacts, provider results, command results, ledgers, or
loop-carried runtime state, and do not model provider-selected, command-
produced, or dynamically dispatched procedures.

## 17. Loops

Use `loop/recur` for bounded typed iteration and the exercised `std/improve`
recipe for review/revise loops. A stdlib helper must compose only effects
admitted by the selected evaluated target.

Every loop must have:

- bounded iteration or explicit termination proof;
- typed loop state;
- typed terminal result;
- clear exhaustion behavior;
- no shell-managed counters;
- no raw back-edge hidden in command text.

Exhaustion should be a typed result when it is part of workflow semantics.

Give every loop `:on-exhausted`. Its expression is the loop's value when the
loop reaches `:max` without `done`, so it has the loop's result type; the
loop binder is in scope there and holds the last state (the first example
below builds its result from `state`). Without it, the compiler warns with
`loop_missing_on_exhausted` at the loop, and a run that reaches `:max` fails
with `loop_exhausted` instead of returning a value.

Loop state carries typed values, not file-path authority. Counters are `Int`
fields updated in-language; statuses and reasons are typed values; durable
state is a typed result or resource reference, not a `state/...` path
threaded through every iteration and re-read from disk. The pure-expression
surface makes the value-carrying shape direct:

```lisp
(loop/recur
  :max 6
  :state (record CounterState
           :count 0
           :label "seed")
  :on-exhausted (record CounterResult
                  :count state.count
                  :label state.label)
  (fn (state)
    (if (< state.count 3)
      (continue
        (record-update state
          :count (+ state.count 1)
          :label "tick"))
      (done
        (record CounterResult
          :count state.count
          :label state.label)))))
```

The binder form names the state and its initial value, `(loop/recur ((name
init)) :max n …)`, and the body reads `name` and gives `continue` the next
value. A state that starts as an empty list states its item type with
`(list :of T)`; no `loop-state` carrier is needed for one field. Here the
review's reasons are the next round's notes:

```lisp
(loop/recur ((notes (list :of String))) :max 3
  :on-exhausted (variant Outcome BLOCKED :reason "round limit reached")
  (match (reviewer (review :task task :notes notes))
    ((MET met) (done (variant Outcome DONE :summary met.evidence)))
    ((NOT_MET gap) (continue gap.reasons))))
```

A bare `(list)` takes its type only where the position states it: a field, an
argument, a result, a `loop-state` field or a `continue` value. A `let*`
binding, an operand of a list operator and a loop's initial value state none,
so there write `(list :of T)`; an arm of `if`, `cond` or `match` takes the type
of the position the whole form stands in, never the other arm's
([frontend specification §10.3](design/workflow_lisp_frontend_specification.md#103-target-218-bounded-list-traversal)).

### 17.1 `loop-state`

Use `loop-state` when `loop/recur` needs a typed local carrier but the carrier
does not deserve a top-level reusable `defrecord`.

```lisp
(loop/recur
  :max 2
  :state (loop-state
           (report ReviewReportPath report_path)
           (done Bool false))
  :on-exhausted current.report
  (fn (current)
    (if current.done
      (done current.report)
      (continue (loop-state :like current :done true)))))
```

`loop-state` rules:

- carriers are local and compile-time-only; the generated carrier name is not a
  public runtime contract;
- seed fields use `(field-name TypeName value)` and updates use
  `(loop-state :like existing :field replacement ...)`;
- use `loop-state` as the author-facing way to keep typed loop-frame state
  without introducing a generic top-level record just for one loop;
- runtime-forbidden values cannot be carried across the loop boundary,
  including `ProcRef[...]`, `WorkflowRef[...]`, provider refs, prompt refs, and
  `Json`.

### 17.2 Bounded list traversal

The total list operators are `list/empty?`, `list/head`, `list/rest`,
`list/append`, `list/length`, `list/take` (the first `n` items), and
`list/all` and `list/any` (a `List[Bool]` reduced to `Bool`), with `(list ...)`
and `(list :of T ...)` construction, pure `list/map` and bounded serial
`list/map-effect`. Transportable records and unions may be list elements;
source-level variant field reads still require proof. Eligible lists can also
be loop state. `path/join-under` constructs safe paths below a declared root.

`list/map-effect` requires an explicit `:max`; in a program with no run
reference its body is any expression, and beside a run reference it is one
call with pure arguments
([frontend specification §10.3](design/workflow_lisp_frontend_specification.md#103-target-218-bounded-list-traversal)).
Pure `list/map` bodies remain effect-free. To ask whether every item passed,
map to `Bool` and reduce:
`(list/all (list/map ((v built)) (match v ((MET e) true) ((NOT_MET g) false))))`.

**Meeting a map's cap.** A serial map over a list longer than `:max` runs the
first `:max` items and then fails with `list_map_effect_cap_exceeded`; a
parallel map refuses before any item. When a provider writes the list (a plan's
milestones), choose what a long list means before the map:

- take the first `n`: `(list/map-effect ((m (list/take plan.milestones 8))) :max 8 …)`;
- refuse it, with a check of `(list/length xs)` before the map, and ask for a
  shorter plan;
- make its length the budget, `:max (list/length xs)` (a serial map only).

Indexing, filtering, folding, general ProcRef mapping and
unbounded traversal are outside the current surface; parallel `list/map-effect`
is described in [Section 17.3](#173-parallel-map-target-237). Traversal does
not grant prompt visibility: a provider input still needs an admitted renderer.
See [evaluated totality evidence](../tests/test_workflow_evaluated_totality.py)
for record/union/list transport and pure-context refusals.

### 17.3 Parallel map (target 2.37)

`:parallel N :workspace E` on `list/map-effect` evaluates up to `N` items at a
time, each in its own working directory. It is qualified through the public
command line (`compile`, `run`, `resume`, `invalidate`, `report`) with
stand-in providers and commands, and ran once with a real provider on
2026-11-13 (one run of five calls; the map, mid-map kill, resume and metering
behaved as specified, supporting no rate; recorded in the
[Phase 2 plan's ledger](plans/2026-11-11-roadmap-phase-2-qualification-metering-names-plan.md#ledger)).
The [execution record's addendum](reports/2026-10-07-evaluated-execution-phase-5-closeout.md#addendum-2026-11-12-public-qualification)
lists the remaining open items.

`main.orc`: one command per repository, at most two at a time.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defrecord Checked (repo String) (passed Bool))
  (defworkflow run ((repos List[String])) -> List[Checked]
    (list/map-effect ((repo repos)) :max 8 :parallel 2 :workspace repo
      (command-result check :argv ("python" "check.py" repo) :returns Checked))))
```

`commands.json` is `{"check": {"stable_command": ["python", "check.py"], "closure": []}}`,
`inputs.json` is `{"repos": ["repos/alpha", "repos/beta", "repos/gamma"]}`,
and each repository directory holds its own `check.py`, which writes a
`Checked` value to `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`.

```bash
python -m orchestrator compile main.orc --entry-workflow main::run --source-root . \
  --command-boundaries-file commands.json
python -m orchestrator run main.orc --command-boundaries-file commands.json --input-file inputs.json
python -m orchestrator resume <run_id>
```

The run prints `start` and `commit` lines for `par-map:repo[0]` to `[2]` as
they happen, then the three results in input order. The
[Python guide](python_workflow_drafting_guide.md#run-items-side-by-side)
writes the same form with `parallel_map`, tracing the work per item once; it
says when to write the map here instead.
[`panel_review.orc`](../workflows/examples/panel_review.orc) is a complete map
of provider calls, one reviewer per item on its own provider, inside a
bounded `loop/recur`.

What to rely on:

- **The batch.** The list is fixed before any item starts; a list longer than
  `:max` refuses with `list_map_effect_cap_exceeded` before any item starts.
  `N` is a positive integer literal and bounds this map only: nested maps
  have their own bound and there is no global limit. The result is in input
  order whatever the completion order. Without `:parallel` the form is the
  serial one; `:parallel 1` still uses the parallel identities.
- **Working directories.** `E` is a pure expression over the item naming an
  existing directory, relative to the run workspace or absolute. Two items
  that resolve to one directory refuse with `parallel_workspace_shared`,
  and an item whose directory does not exist with
  `parallel_workspace_missing`, both before any item starts. Commands and
  providers launch in the item directory, and a relative argv token is looked up there as written: a
  script in the outer workspace is not found from an item, so name it by an
  absolute path or run it as a package (`python -m ...`). Typed paths,
  artifacts and results stay relative to the outer workspace, which the
  runtime names in `ORCHESTRATOR_WORKSPACE_ROOT`. The runtime rewrites no
  prompt prose: a provider prompt that names a repository needs an absolute
  path (the best-of-N test passes absolute repository inputs for this
  reason). A run reference in an item keeps the outer workspace as its
  parent (a typed path input is copied from there, not from the item
  directory) and runs its child in its own clone below the run-reference
  root.
- **Failure.** When an item fails, its siblings still run and commit, and
  each failed item keeps its own `failed` row; the run then fails with an
  item's error code (the lowest failing input index's, though the message
  does not name the index). A running item is not cancelled.
- **Kill and resume.** `resume` reuses every committed effect, continues each
  item from its first missing effect and dispatches no committed effect
  again; a completed resume writes nothing. A pending `must_not_repeat` command refuses with
  `lexical_restore_pending_effect_unsafe`.
- **A script changed before resume.** A failed or killed parallel item
  with a changed script stops plain resume with `effect_input_diverged`
  and leaves the journal intact. On an ordinary run, review the affected
  steps before using `resume --accept-changes`. For an `--editable` run,
  restore the script if ORC offers to resume after restoration. An
  unfinished `must_not_repeat` attempt still blocks retry. For a committed
  item, use `invalidate` followed by `resume` only if ORC offers that path.
  A fresh run repeats all steps. Check for effects first. See
  [resume preflight](../specs/cli.md#resume-preflight-precedence), step 10.
- **Invalidate.** `invalidate` cancels the whole journal suffix from its
  anchor, across items; a committed run-reference suffix refuses.
- **Spend cap.** Under `--max-cost-usd` each provider step needs a
  metered template (a built-in name, not `<name>_plain`) and a priced model
  ([metered templates](../specs/providers.md#metered-templates-and-usage));
  every item is checked before it starts, so a batch overshoots the cap by at
  most the metered calls already running.

Keep `Agent` handles inside the worker that owns them. A worker can allocate
its own agent only when it reaches a [lead scope or named group](../specs/dsl.md#scoped-leads-and-named-concurrent-work-target-240),
including through a helper. Check [launch support](capability_status_matrix.md)
before using this form. Sharing the same handle across map items fails
with `parallel_agent_boundary`.

Parallel maps reject phased providers (`parallel_provider_boundary`),
`:continue-session` (`parallel_session_append_boundary`), host input
(`parallel_host_input_boundary`) and confined run-reference sites. Use a
sequential loop if each result selects the next candidate.

Evidence: `tests/test_workflow_evaluated_parallel_cwd_variants.py`,
`tests/test_workflow_evaluated_parallel_reserved_root.py`,
`tests/test_workflow_evaluated_parallel_run_ref_clone.py`,
`tests/test_workflow_evaluated_parallel_kill_resume.py`,
`tests/test_workflow_evaluated_parallel_invalidate.py`,
`tests/test_workflow_evaluated_parallel_consumers.py`,
`tests/test_phase2_exit_e2e.py` (best-of-N killed, resumed and reported), and
the `parallel` cases of `tests/test_workflow_evaluated_script_fix_retry.py`.

### 17.4 Named branches

Use `parallel` when the branches do different jobs and a pure expression
combines their results. Use the [parallel map](#173-parallel-map-target-237)
for the same job over a list.

Run this Bash example with `python` in the environment where ORC is installed.
It uses no model calls. Each command returns its own working directory name.

```bash
(
  set -eu
  work=$(mktemp -d)
  cd "$work"
  mkdir alpha beta
  cat > alpha/check.py <<'PY'
import json
import os
from pathlib import Path

Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(Path.cwd().name))
PY
  cp alpha/check.py beta/check.py
  echo '{"check":{"stable_command":["python","check.py"],"closure":[]}}' > commands.json
  cat > main.orc <<'ORC'
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defworkflow run () -> String
    (parallel
      ((first :workspace "alpha"
         (command-result check :argv ("python" "check.py") :returns String))
       (second :workspace "beta"
         (command-result check :argv ("python" "check.py") :returns String)))
      (string/concat first "/" second))))
ORC
  python -m orchestrator run main.orc --source-root . --no-chat \
    --command-boundaries-file commands.json
)
```

The result is `"alpha/beta"` whichever command finishes first. Only the
join sees the two new names. Each branch sees the enclosing environment.
If more than one branch writes, give each writer its own existing
workspace. Keep them disjoint even after resolving symlinks. Choosing a
directory does not limit what a process can access.

For [scoped questions and steering](../specs/dsl.md#scoped-leads-and-named-concurrent-work-target-240)
check the [capability matrix](capability_status_matrix.md) before choosing
a provider. The [observation form](#observe-a-call-or-sequential-task)
has its own source and reviewer requirements.

### 17.5 Questions and steering

Use `with-lead` when a worker may need advice from an agent in the
enclosing workflow. The workflow still decides what runs. Put `expose`
around one call in a named branch to let the lead propose steering
while answering a question. Omit `expose` to allow questions alone.
To converse with a lead yourself, include an ordinary call to that lead
before the group. The example below uses a responder only.

This example uses a [Pi lead](../specs/providers.md#scoped-pi-leads)
and a [Codex worker](../specs/providers.md#managed-codex-workers).
The [managed checks](plans/2026-12-26-live-provider-compatibility.md#public-cli-compatibility-outcomes)
used Pi 1.10.0 and Codex 0.180.0. Keep the default chat setting for
operator input. Use [`--join`](#176-open-the-leads-conversation-at-launch)
for the ORC navigator. Managed providers reject `--chat`.
Use a trusted Linux host with the
[managed process restriction](../specs/security.md#restricted-managed-provider-processes).
Use Linux Landlock ABI 6 and put `pi` and `codex` on PATH even for the
dry run. Run these commands in an empty directory with ORC installed. The last
command checks the workflow and provider configuration without launching
either model.

```bash
echo '{"responder":"pi","worker":"codex"}' > providers.json
cat > live.orc <<'ORC'
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule live) (export run)
  (defprompt draft (:fills) -> String
    "Ask via orc_ask whether to add a heading. Use question ID pick and options yes and no. The editor prefers yes. Return the chosen option.")
  (defworkflow run () -> String
    (let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
      (with-lead lead
        (parallel
          ((article
             (expose
               (provider-result worker :model "gpt-6-luna" :effort "low"
                                :prompt (draft) :timeout-sec 120))))
          article)))))
ORC
python -m orchestrator run live.orc --source-root . --max-retries 0 --dry-run
```

To run it, repeat the last command without `--dry-run`. This uses your
provider accounts. A lead may use ordinary program turns and
additional turns to answer questions. Each counts toward usage. Only a
structured `orc_ask` request opens a question. A worker can also finish without
asking. A permission request never goes to an agent for approval.

The nearest enclosing lead can answer or pass. Passing a question
outward leaves steering with the original lead. Only the selected
attempt may receive a steer. A retry has a new key. A conversation with
the lead adds context. To steer a worker yourself, select it directly.
Give a lead access only to branches whose information it can share.
To intervene from a second terminal, see
[answer a live question](workflow_monitoring.md#answer-a-live-question).

### 17.6 Open the lead's conversation at launch

A lead that only answers worker questions has no ordinary turn to open.
To start with a conversation, give the lead a task in the program.
In the same directory with the Pi and Codex bindings from
[the preceding example](#175-questions-and-steering), save this as
`joined.orc`.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule joined) (export run)
  (defprompt outline (:fills) -> String "Give one topic for a short guide.")
  (defprompt draft (:fills (brief :text)) -> String "Draft the guide about {brief}.")
  (defworkflow run () -> String
    (let* ((lead (agent responder :model "gpt-6-luna" :effort "low")))
      (with-lead lead
        (let* ((brief (provider-result lead :prompt (outline) :timeout-sec 120))
               (article
                 (parallel
                   ((work (expose
                            (provider-result worker :model "gpt-6-luna" :effort "low"
                                             :prompt (draft :brief brief) :timeout-sec 120))))
                   work)))
          article)))))
```

Check the profiles first. The second command uses your provider accounts
and needs a terminal.

```bash
python -m orchestrator run joined.orc --source-root . --max-retries 0 --dry-run
python -m orchestrator run joined.orc --source-root . --max-retries 0 --join
```

The navigator follows the first program turn of the unique outer lead.
While the worker runs, `converse What remains uncertain?` starts another
metered turn if the lead is idle. That answer can inform later turns.
The worker still has the original `brief`. To change its instructions
during this attempt, select the worker and use `steer` when offered.
The workflow can finish while you type. See
[launch and rejoin](workflow_monitoring.md#launch-and-rejoin-a-workflow)
for selection, detaching and reading the committed exchanges. To change
the next call while the lead works, launch with `--editable` and
[edit the template in `draft`](workflow_monitoring.md#edit-a-future-expression).

### 17.7 Wait for evidence before starting work

Use `when-ready` to hold one expression until a reviewer judges the
evidence ready. This workflow returns `ready for review` only after the
reviewer finds recovery instructions. It cannot approve a release.

1. Use an empty directory on a trusted Linux host with ORC installed.
   The dry run requires `pi` on PATH and Linux Landlock ABI 6.
   For a live run, Pi needs a subscription login, access to the selected
   model and the [tool-free profile](../specs/providers.md#managed-restricted-turns-target-240).
2. Prepare a guide and check the workflow. The dry run lists the limits
   without calling the reviewer.

```bash
mkdir -p out/public
printf '%s\n' 'To recover, stop the writer and restore the last saved copy.' > out/public/guide
printf '%s\n' '{"pi":"pi"}' > providers.json
cat > release.orc <<'ORC'
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule release)
  (import std/timing :only (when-ready))
  (export run)
  (defpath Guide :kind relpath :under "out/public" :must-exist false)
  (defworkflow run ((guide Guide)) -> String
    (let* ((reviewer (agent pi :model "gpt-6-luna" :effort "low")))
      (when-ready
        (reviewer "Does the latest guide explain how to restore a saved copy?"
                  :show (guide) :every "30s" :max 3)
        "ready for review"))))
ORC
python -m orchestrator run release.orc --source-root . --input guide=out/public/guide \
  --no-chat --provider-slots 1 --max-retries 0 --max-cost-usd 0.01 --dry-run
```

3. To run it, repeat the final command without `--dry-run`. This sends
   the guide to the provider and allows up to three metered checks.
   Use [the wait report](workflow_monitoring.md#inspect-a-readiness-check)
   to see the decision and remaining checks.

The writer checks immediately. A negative answer or a missing file uses
one check. Missing evidence consumes no provider turn. With checks
left, the writer waits 30 seconds before capturing the guide again.
Exhaustion fails without a final sleep. A malformed reply fails the
check. Publish a changing guide by replacing it atomically. Keep the
paths relative and free of hidden or symlink components. All files
together must fit in 16 KiB. Snapshots persist in the private journal.

Use a dedicated reviewer. A literal question uses the library's Boolean
prompt. A named prompt must declare `-> Bool`. Keep document and output
slots out of timing prompts. Pass evidence paths through `:show`. Write
a literal interval such as `"20s"` and a positive integer literal for
`:max`. To delay both building and publishing, replace the final string
with `(publish (build-docs))`. Binding the draft before the guard would start
the build immediately. Ordinary arguments still evaluate left to right.
Other branches can run while this branch waits. A positive result
selects the body once and returns its value, including `false`.
For a decision that only a person can make, use
[host input](lisp_library_reference.md#host-replies-with-stdhost).

### 17.8 Review a named branch at intervals

Use `every` when a reviewer should get a chance to help while a
particular expression runs. Choose the source by its name in the
same `parallel` group. If the rest of the workflow must wait for a
positive judgment, use [`when-ready`](#177-wait-for-evidence-before-starting-work).

This example gives a Pi reviewer up to two chances to guide a Codex
writer. The reviewer chooses a short instruction from a bounded
observation of `draft`. Only that attempt can receive the text.
The join returns the draft and a record of the visits that started.

Use an empty directory with ORC installed. Check the
[managed provider requirements](../specs/providers.md#managed-restricted-turns-target-240)
on a trusted Linux host. Put `codex` and `pi` on PATH and use Landlock ABI 6.
The last command checks the program without calling either model.

```bash
printf '%s\n' '{"worker":"codex","monitor":"pi"}' > providers.json
cat > periodic.orc <<'ORC'
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule periodic)
  (import std/timing :only (VisitOutcome))
  (export run)
  (defrecord Draft (text String) (visits List[VisitOutcome]))
  (defprompt write-guide (:fills) -> String
    "Draft a guide to restoring an interrupted copy. Include a worked example.")
  (defprompt advise (:fills) -> String
    "Give the writer one short instruction for making the guide consistent.")
  (defworkflow run () -> Draft
    (let* ((reviewer (agent monitor :model "gpt-6-luna" :effort "low")))
      (parallel
        ((draft (provider-result worker :prompt (write-guide)
                                 :model "gpt-6-luna" :effort "low" :timeout-sec 120))
         (checks (every (ctx draft) :interval "10s" :max 2
                   (let* ((advice (reviewer (advise) :context ctx)))
                     (steer draft advice)))))
        (record Draft :text draft :visits checks)))))
ORC
python -m orchestrator run periodic.orc --source-root . --provider-slots 2 --max-retries 0 --dry-run
```

To run the example, remove `--dry-run`. This spends provider usage.
One slot lets the writer work while the other lets the reviewer run.
Choose a positive integer with `ms`, `s`, `m` or `h`. For an hourly
schedule use `:interval "1h"` and a source that can run that long.

The first slot opens one interval after source entry. A quick draft may
return an empty list. ORC skips slots during downtime, while the reviewer
is busy or when capacity is full. It adds no final check. Each start
counts against `:max`, even if the visit fails. The slot records the
scheduled interval. The ordinal counts starts. `ACKNOWLEDGED` means the
adapter accepted the instruction. It says nothing about how the writer
used it. If the worker retries during review, the old advice expires.

For feedback without intervention, replace the whole `let*` inside
`every` with `(reviewer (advise) :context ctx)`. A successful visit
then returns `COMPLETED` with the review text. See the
[visit report](workflow_monitoring.md#inspect-periodic-reviews) to distinguish
missed slots from unfinished work. This review-only action also works for a
compound source. A steer needs a direct call. See the
[timing contract](../specs/dsl.md#checked-timing-forms-target-240)
for the exact restrictions.

### 17.9 Let a reviewer choose a skill argument

Use a separate checker when you want a review back. Keep the skill name
in the program. The reviewer chooses a focus from the writer's public
progress and tool names. There may be no progress to see yet. The
checker gets the skill, the argument and its own session history. It
cannot inspect the writer's workspace or run tools.

Start from [the periodic example](#178-review-a-named-branch-at-intervals)
in a fresh, trusted workspace with the same `providers.json`. Add this
small local skill. Keep existing skills in your own workspace intact.

```bash
mkdir -p .agents/skills/guide-review
cat > .agents/skills/guide-review/SKILL.md <<'SKILL'
---
name: guide-review
description: Turn a reviewer's focus into one question for the guide's author.
---
Return one question that would help the author address the supplied focus.
SKILL
```

Keep the declarations above `defworkflow` in `periodic.orc`. Replace the
entire `defworkflow` through the closing parenthesis of `workflow-lisp`
with the following.

```lisp
  (defworkflow run () -> Draft
    (let* ((reviewer (agent monitor :model "gpt-6-luna" :effort "low"))
           (checker (agent worker :model "gpt-6-luna" :effort "low")))
      (parallel
        ((draft (provider-result worker :prompt (write-guide)
                                 :model "gpt-6-luna" :effort "low" :timeout-sec 120))
         (checks (every (ctx draft) :interval "10s" :max 2
                   (let* ((focus (reviewer (advise) :context ctx)))
                     (checker /skill:guide-review focus)))))
        (record Draft :text draft :visits checks)))))
```

Check the edited file with the same dry run. The reviewer and checker
use the second slot in sequence. A completed visit returns the checker's
text in `visits`. The writer receives no instruction. To use a fixed
argument instead, replace the inner `let*` with
`(checker /skill:guide-review "Check the rollback step")`. You can also
omit the argument. To steer an open Codex turn use the
[plain text action](#178-review-a-named-branch-at-intervals). Codex skill
steering is unavailable.

Use a dedicated Codex Agent and a unique name in the invocation
workspace. A periodic skill checker uses a separate keyed skill proof.
Keep `:workspace` off the timer branch. The skill file
must be UTF-8, at most 64 KiB, with only the name and description
metadata shown above. It must have no tool dependencies. Keep the
argument to one trimmed printable line of at most 8,192 UTF-8 bytes,
without `/` or `$`. A dry run can reject a bad literal. The adapter
also checks computed text at dispatch. A changed resource or an
unverifiable receipt can stop the run. See the
[managed checker contract](../specs/providers.md#codex-skill-checkers)
and the [installed check](plans/2026-12-26-live-provider-compatibility.md#periodic-checker-through-the-public-cli).

## 18. Effects

Procedural abstraction must not hide effects.

```lisp
(defworkflow implementation/run
  ((ctx PhaseCtx)
   (inputs ImplementationInputs)
   (providers ImplementationProviders))
  -> ImplementationResult

  :effects
    ((reads inputs.design inputs.plan inputs.check-commands)
     (uses-provider providers.execute providers.review providers.fix)
     (writes Path.execution-report)
     (writes Path.checks-report)
     (writes Path.review-report)
     (updates-state ctx))

  ...)
```

The compiler accepts exactly these effect kinds and refuses any other with
`unsupported procedure effect kind`:

- `reads`
- `writes`
- `publishes`
- `updates-state`
- `uses-provider`
- `uses-command`
- `calls-workflow`
- `runs-ref` (one child workflow name)
- `host-input` (no subject)
- `live-parallel` (no subject) for a [named group](../specs/dsl.md#scoped-leads-and-named-concurrent-work-target-240)

If a procedure's effects are hard to explain, the procedure is probably too
broad.

The evaluated route records admitted effects and their typed results in the
memo. Pure computation is not an effect or a generated step. Provider prompts
render values at their consumer seam; reports and dashboard render derived
views. Boundary publication machinery from older resource recipes remains
outside current evaluated admission; `materialize-view` was removed
([Section 13.1](#131-removed-forms)).

## 19. Source Maps And Debugging

Debug high-level `.orc` in this order.

First, look at the `.orc` source diagnostic:

```text
variant_ref_unproved
at workflows/neurips/implementation.orc:42:9

field: attempt.execution-report
reason: field is available only for ImplementationAttempt.COMPLETED
hint: access it inside match
```

Located diagnostics retain authored source provenance, including file,
line/column and the refused form. For evaluated compilation inspect the
checked `closed_program.json` and `manifest.json`; at run time inspect
`run.json`, `memo.jsonl`, the derived `state.json`, attempt requests,
stdout/stderr and validated result bundles. The complete lifecycle recipe and
[State contract](../specs/state.md#evaluated-execution-persistence-profile-target-235)
own their exact layout and authority.

Older Core/Semantic/Executable IR and `expanded.debug.yaml` are historical
projections. Their emitters/executors are retired, and the Core/Semantic/Executable
IR code was removed on 2026-11-12 (local tag `archive/old-ir-stack-2026-11-12`);
inspect current checked artifacts and memo evidence rather than requesting an
old flat build.

## 20. Lints

The frontend and lint tools should warn on brittle authoring patterns.

| Code smell | Bad pattern | Preferred pattern |
| --- | --- | --- |
| `semantic_field_extracted_from_report` | Parse a markdown line for a decision or blocker | Structured provider/command result |
| `pointer_used_as_semantic_authority` | Publish a pointer file path as the value | Publish the typed artifact value |
| `variant_output_without_variant_specific_fields` | Union variants with no fields | Record plus enum |
| `recovery_gate_without_canonical_state` | File-existence recovery gate | Public memo-backed resume |
| `resource_move_without_transition` | Shell move plus hidden ledger update | Record the resource-effect gap; Section 13.1 |
| `manual_when_requires_variant_pair` | Manual condition/proof pairing | `match`, or typed discriminant `if`/`cond` |
| `manual_state_path` | Hand-built state path | Context helper such as `with-phase` |
| `command_step_for_pure_computation` | Python/`jq` step that only compares, counts, defaults, or formats | Closed pure-expression surface / typed projection (Section 9A) |
| `loop_state_carries_path_authority` | Loop state threading state-file paths between iterations | Typed value state plus `record-update` (Section 17) |
| `low_level_state_path_in_high_level_module` | `state/...` path types on a high-level public boundary | Derived context, private bindings, or a labeled compatibility bridge (Section 11.1) |

<a id="21-historical-yaml-to-core-translation-surfaces"></a>
<a id="22-historical-migration-from-yaml-to-orc"></a>
<a id="23-example-implementation-phase"></a>
<a id="24-example-selected-backlog-item"></a>
<a id="25-example-top-level-backlog-drain"></a>

The original YAML/Core translation map, migration stages and resource/drain examples are historical. They do not supply admitted effects or new-work recipes; current typed composition and public examples are above. See the [preserved record](reports/documentation-history/docs-lisp_workflow_drafting_guide-history.md#historical-operational-record-2).

## 26. Prompt Examples

### Trimming an approved abstract

An author needs to cut a 152-word abstract to 150 words. Asking several
writers for fresh drafts reopens decisions the author already made. Give
one editor the paragraph and a narrow task.

```text
Cut this paragraph to at most 150 words. Preserve the claims, qualifications
and sentence order. Return the paragraph alone.
```

Changing “In this study we introduce” to “Here we introduce” saves two
words. Check the length using the submission system's counting rule.
Once the text fits and preserves the claims, stop.

### Checking a claim before revision

Suppose a draft claims “The system processes 2,900 diffraction patterns
per second from acquisition to display.” The table times only reconstruction
after training. Passing every timing detail to the editor can turn a short
result into a list of exclusions. An abstract editing workflow gives its
verifier separate `evidence` and `correction` fields and this instruction.

> Only for CORRECTABLE, put the offending words and smallest necessary
> replacement in correction. Otherwise leave correction empty. Keep
> methodological detail and optional precision in evidence.

| Field | Example result |
| --- | --- |
| `evidence` | The table times reconstruction on one GPU with known illumination. It excludes training, acquisition and display. |
| `correction` | Replace the claim with “Once trained with known illumination, the system processes 2,900 diffraction patterns per second on one GPU.” |

Pass the correction alongside the draft, retain the evidence for inspection
and check the revised claim. If the original already states the measured
scope, the empty correction saves a rewrite.

### Comparing two abstracts

In the [complete abstract workflow](../workflows/examples/abstract_loop/abstract_loop.orc),
a draft that beats a previous revision must also beat the author's original.
The [offline examples](../workflows/examples/abstract_loop/README.md#try-it-offline)
show what happens when the editors disagree or a draft exceeds 150 words.

An editor shortens “fits a smooth correction by maximizing the likelihood”
to “fits a smooth correction”. The sentence reads more easily but loses
the link to the maximum-likelihood baseline. A single overall vote can hide
that loss. The same workflow asks editors to judge each quality separately.

> For prose choose the one that reads more naturally in a single pass.

> For argument judge the explanatory insight, evidence, practical consequence
> and close as a whole.

> On each axis use A or B for a material advantage and TIE otherwise. In
> reason quote the decisive wording and explain the tradeoff.

This excerpt applies the rule to one editor's vote. `wanted` is the letter
assigned to the proposed revision in that editor's copy.

```lisp
(defenum Choice A B TIE)
(defrecord Vote (argument Choice) (prose Choice) (reason String))

(defun approves ((v Vote) (wanted Choice) (repairOnly Bool)) -> Bool
  (and (or (= v.prose wanted) (= v.prose Choice.TIE))
       (or (= v.argument wanted) (= v.argument Choice.TIE))
       (or repairOnly (= v.prose wanted) (= v.argument wanted))))
```

Suppose this editor sees the original as A and the revision as B.

| Argument | Prose | Decision |
| --- | --- | --- |
| A | B | Keep A. The shorter version omits the fitting objective. |
| TIE | B | Approve B. The same argument is easier to follow. |
| TIE | TIE | Keep A unless B fixes a submission constraint that A fails. |

Check the revision's eligibility first. Set `repairOnly` to true for a
minimal repair that restores eligibility and false for discretionary edits.
The two editors see opposite orders, so `wanted` is B for one and A for the other.
Both must approve. A task that permits sacrificing detail for brevity
needs a different rule.

### Keeping the best draft across rounds

Draft A explains the method clearly. Draft B separates a speed comparison
against one baseline from an accuracy comparison against another. If B
also preserves the explanation, return B. If it loses the explanation,
try borrowing just its comparison sentences. The writer's prompt includes
this instruction.

> If a coauthor offers an alternative, borrow only what makes the whole
> paragraph stronger. Retain the starting text if you see no improvement.

Check the combined draft and compare it with the current winner. If it
wins, compare it with the author's original too. This catches a qualification
lost over several small edits. Bound the search. For example, allow up to
six rounds and stop after two consecutive rounds without an accepted change.
If round two improves the draft and rounds three and four do not, return
the exact text from round two. If no draft meets the submission constraints,
report what still needs editing.

### Implementing a plan

```text
Implement the approved plan in the current checkout. Check the result
against the design's acceptance criteria. Record the changes and check
results in the supplied report file. If blocked, describe the concrete
failure and the work that remains.
```

Bad implementation prompt framing:

```text
Write a report. Somewhere in the report include:

Blocker Class:
Review Decision:
Execution Report Path:

The workflow will parse these lines later.
```

This makes prose the semantic state. Avoid it.

## 27. Drafting Checklist

Before running a new `.orc` workflow, confirm:

| Area | Check |
| --- | --- |
| Scope | What does each step contribute beyond a single call? |
| Types | Every boundary has its actual transportable type; no wrapper is required. Exact `Value` remains opaque. Typed result guidance does not alter validation. |
| Paths | Path contracts are reusable `defpath` definitions. |
| Authority | Validated typed values, checked artifacts and the committed memo own runtime meaning; provisional provider files await validation/commit. Reports are views. |
| Providers | Check the [result mode](#plain-text-and-checked-results) and the transport for each ordinary call. Use explicit contracts for checked state. Bounded Agent Sessions are available; [fragment-backed phased delivery](#authoring-phased-contract-delivery-target-239) requires an explicitly capable interactive provider, and [two-turn delivery](#two-turn-contract-delivery) a template with session support. Context capture, supervision and peer groups remain unavailable. |
| Commands | Command semantics use `command-result` or certified adapters. |
| Reports | No markdown report is parsed for semantic state in new high-level code. |
| Pointers | Pointer files are not treated as artifact values. |
| Variants | Variant-specific fields are used only inside a proof-bearing `match` arm or typed discriminant branch. |
| State | The memo owns committed effects; run state and reports are derived views. Resource/reusable-state helpers remain outside current admission. |
| Effects | Provider, command, write, move, ledger, state, and call effects are visible. |
| Reuse | Durable public run/resume/invocation/publication identity is a `defworkflow`; repeated internal effectful behavior is a `defproc`; pure behavior is a `defun`. |
| Gates | Gates have been replaced by typed outcomes or transitions where possible. |
| Revision | [When should a revision replace the original?](#choosing-whether-to-keep-a-revision) Can the workflow keep a valid original unchanged and report when no version qualifies? |
| Prompts | Prompts are inline `defprompt` declarations and fixed data is literal, unless a reason listed under [Default Style: One File](#default-style-one-file) holds. Fully discharge `defprompt` slots without duplicating its input/dependency/result contract. A checked prompt with `:path :out` may own one required UTF-8 file alongside the result. |
| Evaluation | Compile a checked closed program; declared command closures and typed input contracts match the intended execution. |
| Diagnostics | Errors map back to useful `.orc` source forms. |

## 28. Review Checklist

When reviewing a `.orc` workflow, look for these failure modes.

### Unintended Feedback

If several writers repeat the same defect, inspect their shared instructions,
the feedback they see and the reasons reviewers give for preferring a draft.
Another round can reinforce the defect. Use scripted replies to check what
reaches the next prompt and which draft survives a tie or a tradeoff.

### Hidden Command Semantics

Look for inline Python, inline Bash, subprocess chains, `jq` gates, report
parsers, pointer writers, and ledger updates hidden inside command text. Require
`command-result`, a certified adapter, or a runtime-native effect.

### Manual State Choreography

Look for manual state file paths, snapshot names, candidate paths, commit
bundles, and temporary paths. Require contexts or standard-library forms.

### Fake Outcome Types

Look for unions whose variants do not have variant-specific fields. Require a
record with an enum field instead.

### Report-As-State

Look for line-prefix extraction from markdown. Require structured
provider/command results.

### Pointer-As-Authority

Look for pointer file paths being published or passed as semantic values.
Require artifact values.

### Unproved Variant Access

Look for variant-specific fields outside a proof-bearing context. Require
`match` or a typed `.variant` equality or inequality branch.

## 29. Persisted Legacy And Historical Compatibility Policy

Persisted legacy runs and historical evidence may retain YAML-era path names,
shell glue, report parsing, and pointer conventions. Fresh workflows cannot
retain authored YAML and should not introduce those mechanics through `.orc`.

A legacy adapter should declare:

- why it exists;
- what behavior it preserves;
- what structured result it returns;
- what effects it has;
- which fixtures prove it;
- when it can be retired.

Compatibility does not imply authority. A legacy script may still need pointer
files or markdown reports. That does not make those files semantic authority.
The `.orc` boundary should expose typed values.

<a id="30-low-level-core-surfaces"></a>

The low-level flat/Core inventory is historical format/debugging context, not an available emitter or alternate authoring route. See the [preserved record](reports/documentation-history/docs-lisp_workflow_drafting_guide-history.md#historical-operational-record-2).

## 31. Quick Translation Table

| Old authoring thought | New authoring thought |
| --- | --- |
| "I need a gate." | "What typed outcome or transition proves this?" |
| "I need to parse the report." | "The provider/command should return structured state." |
| "I need a pointer file." | "What artifact value does the downstream step need?" |
| "I need when status == X." | "This is probably a match over a union." |
| "I need a recovery step." | "Use public `resume` to reuse committed effects; reusable-state helpers are unavailable here." |
| "I need to move a file and update the ledger." | "Resource transitions are outside evaluated admission; record the gap." |
| "I need a custom review loop." | "Can the exercised `std/improve` composition express it?" |
| "I need to select/run/gap/repeat." | "Use bounded admitted composition; the historical resource drain recipe is unavailable." |
| "I need a tiny Python helper to compare, count, or format." | "This is pure computation; use the operator surface and typed projection." |
| "I need to write a lot of target paths." | "These should derive from context or typed target schemas." |
| "I need an external prompt plus separately repeated inputs, dependencies, and return guidance." | "Can one `defprompt` own the complete fill and result contract?" |
| "I need prompt text and runtime validation to agree on a required report path." | "Can one `:path :out` slot own both while the prompt keeps one structured result?" |
| "`expanded.debug.yaml` looks unusual." | "It is a historical projection. Inspect the checked artifact, run header, memo and authored diagnostic provenance for current runs." |

## 32. Minimal Safe Subset

For conservative examples, tutorials, and compatibility fixtures, prefer this
small subset before introducing procedures, macros, loops, or library forms
(the `defmodule`/`export` header is mandatory in every module):

- `defmodule` and `export`
- `defenum`
- `defpath`
- `defrecord`
- `defunion`
- `defworkflow`
- `let*`
- `match`
- `call`
- `provider-result`
- `command-result`

Context/library helpers have independent effect admission; they are not part
of this conservative runnable subset merely because their types import.

Minimal syntax example, with its prompt inline
([Default Style: One File](#default-style-one-file)); the provider binding is
supplied by `providers.json` beside the source:

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")

  (defmodule minimal_subset)
  (export implementation-execute)

  (defenum BlockerClass
    missing_resource
    unavailable_hardware
    roadmap_conflict
    external_dependency_outside_authority
    user_decision_required
    unrecoverable_after_fix_attempt)

  (defpath WorkReport
    :kind relpath
    :under "artifacts/work"
    :must-exist true)

  (defunion ImplementationAttempt
    (COMPLETED
      (execution-report WorkReport))
    (BLOCKED
      (progress-report WorkReport)
      (blocker-class BlockerClass)))

  (defprompt execute (:fills (design :path WorkReport) (plan :path WorkReport)) -> ImplementationAttempt
    "Carry out the plan at {plan} for the design at {design} and write your report under artifacts/work.")

  (defworkflow implementation-execute
    ((design WorkReport)
     (plan WorkReport))
    -> WorkReport

    (let* ((attempt
             (provider-result providers.execute
               :prompt (execute :design design :plan plan))))

      (match attempt
        ((COMPLETED c)
          c.execution-report)

        ((BLOCKED b)
          b.progress-report)))))
```

Do not use forms from an active design tranche in ordinary authoring examples
until the implementation and fixtures have landed.

The [previous broad design reading list](reports/documentation-history/docs-lisp_workflow_drafting_guide-history.md#historical-operational-record-1)
is historical routing provenance; use current focused owners at the start of this guide.

## 33. Final Rule

Author typed compositions over admitted effects, lexical values, explicit
outcomes and bounded control. Keep runtime bookkeeping and report parsing out
of domain code. A helper's existence at another target does not make its
resource, publication or session effects available on the evaluated route.

<a id="observe-one-provider-call"></a>

## Observe a call or sequential task

Use [`live.orc`](../experiments/consistency_decisions/observer/live.orc) for one
Codex writer with a continuing Codex consistency reviewer. Allocate the monitor
before the group. The example declares `review-inline` with `-> String`.
Use `(with-observer (monitor :every "5m" :max 4) (review-inline) SOURCE)`.
`SOURCE` can be a composed provider call, a [native provider command](#native-provider-commands)
or a direct `let*` sequence of provider calls and commands ending in `String`.
The reviewer takes a checked prompt. The result has
`value` and ordered `reviews` fields. Both spellings require a named prompt
with an explicit result. A literal or an omitted arrow on a reviewer fails
with `observer_result_mode`. The one-prompt shorthand uses the
provider launch defaults. Use `provider-result` to pin model, effort or
timeout for a prompt call. Native source commands take those options directly.

Keep the one-call example for a single writer. To follow successive authors,
use [`live-sequence.orc`](../experiments/consistency_decisions/observer/live-sequence.orc):

```lisp
(with-observer (monitor :every "5m" :max 4)
  (review-inline)
  (let* ((draft (providers.codex (write-guide :brief brief)))
         (finished (providers.codex (revise-guide :draft draft))))
    finished))
```

Direct `command-result` bindings can run between calls. The same monitor,
clock, cursor and visit cap follow the sequence. The final visit follows the
expression's return, including a pure suffix; the last effect alone cannot
finish observation. Provider retries use the ordinary invocation budget;
commands retry through `resume` after their failure is corrected. Resume reuses
committed authors and marks any lost buffered evidence as a recovery gap.

The explicit equivalent is `(parallel ((work SOURCE) (reviews (watch (ctx work)
:every "5m" :max 4 (monitor (review-inline) :context ctx)))) JOIN)`, with a pure `JOIN`
that reads `work` and `reviews`. `Observation` is lexical evidence, not a value to
return, store or pass elsewhere. Existing procedures named `parallel`, `watch` or
`with-observer` keep their meaning.

Every provider source and the reviewer require unmodified built-in metered Codex or Pi profiles;
either can review either provider. Pi requires an explicit `:model` on its call or agent allocation.
For an ordinary text source, use Codex on the same observed stdout stream.
Pi sources need checked results or an admitted native command.
The example's `$consistency-quality-pass` instruction relies on Codex skill discovery.
The Pi reviewer disables ambient skills (`--no-skills`). Supply review criteria in the prompt
or give the reviewer a readable file path containing them.
Before launching,
`run` and `run --dry-run` disclose the source, recipient, shared data, file access
and cap. The runtime checks the first source and reviewer timeouts before starting work;
later data-dependent timeouts are checked when reached. Provider attempts default
to 600 seconds. Interim observation requires two provider slots; `:max 1`
reserves a completion-only visit. Every attempt uses ordinary metering and spend
stops. Busy ticks coalesce; starts alone do not trigger interim review. Progress,
outcomes and retries do. The last visit is reserved for completion. A fast
writer may receive only that final review.

Review tools use Codex native read-only sandboxing or Pi's trusted local
`read,grep,find,ls` allowlist with ambient extensions disabled. Pi has no OS
filesystem isolation. The host saves only Pi's settled last assistant response
as the typed result, excluding earlier prose. Progress
can contain sensitive prose; current files can change during review. There is no
confidentiality guarantee. Reports show provisional committed reviews until the
join and preserve the writer's result on reviewer failure. An empty committed
finding is distinct from a failed or incomplete review. Resume reuses settled
turns, preserves frozen inputs and does not generate downtime ticks. Uncertain
native continuations can block recovery; it never silently resets the monitor.

See the [launch command](../experiments/consistency_decisions/README.md#observe-a-live-writer),
[DSL contract](../specs/dsl.md#one-call-observation-target-240) and
[current design and proposed extensions](design/workflow_lisp_structured_concurrency.md).
Effects hidden in helper procedures, effectful branches or loops, agent sources,
nested groups, host input, child runs and general fan-out are not admitted.
Omit `--chat` or pass `--no-chat` for observation. Explicit `--chat` refuses
even a dry run with a headless source. Qualification uses stand-ins.
The sequential [replay](../experiments/consistency_decisions/observer/observer.orc)
remains available.
