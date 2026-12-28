# Workflow DSL and Control Flow (Normative)

## Authored frontend and persisted compatibility boundary

Ordinary `run` accepts only Workflow Lisp source whose path suffix,
compared case-insensitively, is `.orc`. `run` rejects YAML/YML and every other
non-`.orc` path with a diagnostic containing `.orc required` before creating
run state. The production YAML parser is retired. The bounded Python frontend
is admitted through `py check/build/run`, which emits retained `.orc` into the
ordinary checked compiler; see [Python authoring](cli.md#python-authoring).

The [Python authoring frontend](../docs/design/python_workflow_frontend.md)
generates ordinary `.orc` source before this boundary. Its `py build/check/run`
commands reuse the existing compiler and evaluated runtime; Python is not an
additional runtime or a YAML admission route. See the
[CLI generation contract](cli.md#python-authoring-frontend).

Execution admission follows the [CLI support boundary](cli.md#executable-support-boundary)
and [versioning](versioning.md#executable-support-and-historical-version-gates).
Retired workflow profiles refuse before locks, source loading or mutation,
regardless of recorded source suffix, terminality or restart/repair flags;
there is no historical resume fallback. `report` and the dashboard refuse historical runs
with `workflow_execution_profile_retired`; they never parse authored YAML or
compile source to reconstruct semantics. Source compilation, transitive imports, retained
typed-program capsules, REPL loading and LSP analysis admit only the current
target 2.41 throughout the dependency graph. A 2.35–2.40 header refuses with a
message that names the guide's migration section and the [matching recovery build](versioning.md#targets-and-identity). Older headers are rejected.
Historical data readers do not reopen source admission. Direct syntax/import
analysis uses `target_dsl_unsupported`; public CLI old-entry preflight keeps
`workflow_execution_target_retired` precedence under
[CLI admission](cli.md#executable-support-boundary).

The schema below defines typed Core contracts and shared validation/services;
old-only control/effect execution details are historical. A definition here
does not widen evaluated admission or select a port of an excluded effect.
YAML-fenced snippets are structural notation, not authored workflow files.

- Top-level workflow keys
  - `version`: string. Current source admission is exactly `"2.41"`, including every imported module and retained typed-program capsule. It selects evaluated execution: public `compile`, `run`, `resume` and `invalidate` use the checked closed program and memo-backed run. The target includes [ordinary text and checked results](#ordinary-provider-and-agent-results), local hooks with inferred captures and the four-argument `std/improve`, parallel map, command-only confined run-ref children and Agent Sessions within their qualification limits, procedure contracts whose `:effects` is an optional checked upper bound (no `:lowering`; every procedure lowers inline), finite source admission, phased provider delivery and typed host input. A run recorded at 2.35–2.40 is read-only. `report`, dashboard and monitor read it. `resume`, `invalidate`, `input answer`/`cancel` and REPL attach refuse it with `run_target_retired`. See [versioning](versioning.md#version-gating-summary) for availability and historical feature-introduction gates. Strict gating: unknown fields at a given version -> validation error (exit 2).
  - `name`: optional string.
  - `strict_flow`: boolean (default true). Non-zero exit halts the run unless `on.failure.goto` is present.
  - `providers`: map of provider templates (see `providers.md`).
  - Queue defaults: `inbox_dir`, `processed_dir`, `failed_dir`, `task_extension` (see `queue.md`).
  - `context`: key/value map available via `${context.*}` (see `variables.md`).
  - `inputs`: workflow-boundary input contracts (v2.1+).
    - Separate contract family from runtime dependencies, provider prompt sources, and the v1.2+ artifact registry; no pointer semantics.
    - Keys are input names; values reuse typed contract fields:
      - `kind: relpath|scalar` (optional; default `relpath`)
      - `type: enum|integer|float|bool|string|relpath` (required)
      - `allowed: string[]` (enum only)
      - `under`, `must_exist_target` (relpath only)
      - `required: boolean` (optional; default true)
      - `default` (optional)
      - `description: string` (optional)
    - Preferred authoring style for relpath boundaries: use `type: relpath` alone; explicit `kind: relpath` remains valid for backward compatibility.
    - Successful binding is exposed inside the workflow through `${inputs.<name>}` and typed `ref: inputs.<name>`.
    - v2.19 additionally accepts the exact opaque pair `kind: value`,
      `type: value`. It forbids `allowed`, `under`, `must_exist_target`,
      `item`, `items`, `keys`, and `values`; it is never inferred from payload
      shape.
  - `outputs`: workflow-boundary output contracts (v2.1+).
    - Keys are output names; values reuse the same typed contract fields as `inputs` plus required `from`.
    - Preferred authoring style for relpath boundaries: use `type: relpath` alone; explicit `kind: relpath` remains valid for backward compatibility.
    - `from` must be exactly `{ ref: "root.steps.<Step>.artifacts.<name>|exit_code|outcome.<field>" }`.
    - Export validation runs after the workflow body completes successfully and, for v2.3+ workflows with `finally`, only after finalization completes successfully.
    - v2.15 widens `outputs`
      (not `inputs`) to accept `kind: collection` (`optional|list|map`) in
      addition to the existing scalar/enum/relpath contracts, so a public
      workflow may directly export a collection value produced by a
      Workflow-Lisp-compiled root return. Lower-level Core mappings on other DSL
      versions do not gain this widening.
    - v2.19 additionally accepts `kind: value`, `type: value` for a public
      opaque strict-JSON value. Its `from` ref and exposure semantics are
      unchanged.
  - `result_guidance` (v2.15+, optional): closed, non-empty metadata describing
    the workflow's overall declared return. It accepts only `description:
    string`, `format_hint: string`, and JSON-compatible `example`; requires at
    least one declared `outputs` entry; and is not an output, artifact, prompt
    instruction, reference target, or runtime value. It is valid with direct,
    flattened-record, and flattened-union output maps and never changes them.
  - `imports`: reusable workflow aliases (v2.5+).
    - Shape: `{ <alias>: "<workflow-source-relative path>" }`.
    - Import paths resolve relative to the directory containing the authored workflow file and must remain within WORKSPACE.
    - Imported workflows validate independently and, in the first `call` tranche, caller and callee must declare the same DSL version.
    - Imported workflows keep their own private `providers`, `artifacts`, and `context` defaults at runtime.
  - `finally`: structured workflow finalization (v2.3+).
    - Accepts either `Step[]` or `{ id?, steps: Step[] }`.
    - `id` uses the same pattern as step `id`.
    - Finalization steps are recorded under `finally.<StepName>` presentation keys and durable `step_id` ancestry rooted under `root.finally.<block-id-or-finally>`.
    - First tranche restrictions:
      - top-level only
      - `goto` / `_end` routing inside finalization steps is rejected
      - workflow outputs remain unmaterialized until finalization succeeds and are suppressed on finalization failure
  - `artifacts`: map of named artifact contracts (v1.2+).
    - `kind: relpath|scalar` (optional; default `relpath`)
    - `type: enum|integer|float|bool|string|relpath` (required)
    - `kind: relpath`:
      - requires `type: relpath`
      - requires `pointer: string` (canonical pointer file path, usually under `state/`)
      - optional constraints: `under`, `must_exist_target`
    - `kind: scalar`:
      - supports only `type: enum|integer|float|bool|string`
      - forbids `pointer`, `under`, and `must_exist_target`
    - `allowed: string[]` required for enum artifacts
    - Lowered Workflow Lisp bundles may additionally carry compiler-classified executable-private artifacts that are not part of the public Core contract. A private executable artifact does not widen the authored `.orc` surface and does not reuse the public runtime ledgers as authority.
    - v2.19 accepts `kind: value`, `type: value` without a pointer or narrower
      schema keys. It uses the ordinary artifact value/lineage store; it does
      not introduce a second payload store.
  - `steps`: ordered list of step objects.
  - `max_transitions: integer` (v1.8+; optional; must be `> 0`)
    - Counts routed transfers between settled top-level steps.
    - Terminal workflow completion does not consume another transition.
    - When exceeded, the target step fails pre-execution with `error.type: "cycle_guard_exceeded"`.
  - `observability` is intentionally not a DSL key; run observability is configured via CLI/runtime flags (see `cli.md`).

  - Workflow Lisp explicit fresh-session artifact (target 2.27):
    - A `provider-result` may include exactly one
      `:session-artifact <bare-symbol>`. The clause is admitted only in the
      selected entry workflow at its root or along its sequential `let*`
      spine. It is rejected in imported/called workflows, procedures,
      functions, branches, loops, trials, live supervision, peer groups,
      nested provider expressions, and any second occurrence.
    - The symbol must be a previously undeclared top-level artifact name. The
      compiler synthesizes exactly one `kind: scalar`, `type: string` artifact
      and lowers the provider step to existing
      `provider_session: {mode: fresh, publish_artifact: <symbol>}`. The
      provider template must declare fresh-session support. No new Core,
      Semantic IR, Executable IR, runtime step, or state family is introduced.
    - Omission preserves the provider template's ordinary transient command
      and creates no session artifact. Targets through 2.26 reject the clause.
      The clause publishes only the validated session ID; the provider's typed
      structured return remains the semantic result.
  - Workflow Lisp whole-union prompt inputs (target 2.28):
    - Ordinary `provider-result :inputs` and prompt `:value` fills admit closed
      unions and already-transportable lists containing them without new source
      syntax, manual matching, or an explicit renderer. Existing canonical JSON
      carries the discriminant and active payload, including nested values.
    - Flattened boundaries use compiler-owned `typed_union_projection` sources:
      one normalized descriptor and explicit reference/literal, record, or
      union source nodes. Union nodes keep variant-specific fields separate,
      including same-named fields with different scalar/record shapes. Resolve
      the discriminant before active payload references; inactive references
      are not prerequisites. Whole referenced and literal values remain data;
      a payload key named `ref` is never an instruction to read another value.
    - Unknown tags and missing/malformed active data fail before provider
      launch. Existing type/proof validation, current provider output-contract
      ownership, phase fallback, and one-binding/value/rendered-block/evidence
      correspondence remain unchanged. Source-tree validation is shared by
      ordinary, fragment, and phased prompt preparation.
    - The new source kind is rejected below 2.28. Existing lower-target
      scalar/record/path behavior is unchanged. No new workflow runtime node,
      result store, or persisted state schema is introduced.
  - Workflow Lisp rich loop values (target 2.29):
    - `loop/recur` admits already-transportable `List[record]` and `List[union]`
      state, at the root or inside a state record. Admission, projection and
      generated contracts carry the actual target and defining type environment;
      list elements retain their complete descriptors and tagged wire values.
    - `:on-exhausted` supports direct state roots/fields and recursively nested
      record/variant packaging, including renamed fields and scalar literals.
      `:on-exhausted` is an expression evaluated on exhaustion with the last
      state in scope. A normal `done` result
      retains its own payload even if its variant matches the exhaustion variant.
    - A record or variant field, a list element, a `path/join-under` child, a
      `list/map` or `list/map-effect` source and an `:on-exhausted` value take
      an effect only in a simple value: a literal, a name or a field read; a
      provider, command, agent or workflow call, with simple arguments; an operator application other than `and`, `or` and
      `not`, with simple operands; a record, variant, list or
      `path/join-under` of simple parts. A run reference is not simple, nor
      is any call of a procedure, a `let-proc` local or a `defun`, whatever
      the callee holds. Every part of
      a value that holds an effect there must be simple, the part with the
      effect and the parts beside it; otherwise the program is refused, at the
      part to bind with `let*` first, with the code the place gave before
      (`effect_not_permitted`, `list_map_body_effect_forbidden`,
      `list_map_effect_body_unsupported`, `loop_recur_contract_invalid`). Such
      a place that holds an effect is also refused, with its own code,
      anywhere inside an argument of a procedure, `let-proc` local or `defun`
      call and anywhere in the body of a `let-proc` local: bind the value
      first and pass its name. The
      effects of a simple value are named the same bound by `let*` or not, and
      under a pure edit that keeps it simple. Normative rule and the two older
      cases where a pure edit moves a name elsewhere:
      `docs/design/workflow_lisp_frontend_specification.md` §16.3.
    - A `continue` value that holds an effect in a record, variant, list, path
      child or map source is bound first, as a `done` value is, and runs. A
      `continue` value with a conditional (`if`, `cond`, `match`, `and`, `or`),
      a loop or a map below its top that cannot be evaluated in place is
      refused with `effect_not_permitted`, or with the code of the first such
      place in it that holds an effect (a serial map over an effectful source:
      `list_map_effect_body_unsupported`); bind it first,
      `(let* ((next <value>)) (continue next))`. A `record-update` is not a
      record here: an effect under a conditional in its field is refused. Open
      defect: a `continue` value that is an `if` with a branch that is an `if`
      holding a command or an effectful call ends in `compiler_defect`, as it
      did before; bound first, it runs.
    - A parallel `list/map-effect` whose binder a macro template introduces
      stays refused when its source holds an effect; pass the binder's name to
      the macro.
    - Top-level Optional/Map state remains unsupported. This does not widen workflow-input
      boundaries merely because a supported provider result can enter a loop.
      Targets through 2.28 retain their previous admission and emitted mappings.
      State schema remains `2.1`; end-to-end root-state/resume evidence is recorded
      in implementation-plan Task 4.
  - Historical Workflow Lisp host input (target 2.32; current 2.41 behavior is [separate](#evaluated-durable-host-input-target-240)):
    - `(request-input question)` accepts exactly one `String` expression and
      returns the closed builtin `HumanReply` union:
      `ANSWERED(text String) | CANCELLED`. It is one inferred `host-input`
      effect, not a provider or command invocation. A procedure that declares
      effects names it as `:effects ((host-input))`.
    - The operation lowers to one bundle-free `request_input` leaf with exactly
      `question: {literal: String}` or `question: {ref: String}`. Prefix work
      from `let*`, control flow, or a supported effectful question completes
      before that leaf; no prompt template, provider option, output bundle, or
      per-question result descriptor is admitted.
    - The runtime creates one root-owned durable request and suspends the root;
      answer/cancel is recorded through the host-input API and ordinary
      `resume` consumes the exact validated reply. At most one request may be
      pending or answered at a time. Existing call/loop scope and visit
      identity determine re-entry; this does not add arbitrary continuation
      serialization or native provider-session resume. Targets through 2.31
      reject the form and builtin type.
- Step schema (consolidated; MVP + v1.1.1)
  - Required: `name: string`.
  - Optional metadata: `agent: string` (informational).
  - Optional stable identity: `id: string` (v2.0+; unique within the lexical sibling scope; pattern `[A-Za-z][A-Za-z0-9_]*`)
  - Execution (mutually exclusive in a single step):
    - `provider: string` (+ optional `provider_params`; provider strings may use `${...}` substitution and resolve at provider-step execution time) OR
    - `command: string[]` OR
    - `request_input: {question: {literal: String}|{ref: String}}` (compiler-generated, v2.32+; exactly one question source, mutually exclusive with other execution forms; see host input above) OR
    - `assert: Condition|TypedPredicate` (v1.5+; exclusive with provider/command/wait_for/for_each) OR
    - `set_scalar: { artifact, value }` (v1.7+; exclusive with provider/command/wait_for/assert/for_each) OR
    - `increment_scalar: { artifact, by }` (v1.7+; exclusive with provider/command/wait_for/assert/for_each) OR
    - `wait_for: { ... }` (exclusive with provider/command/for_each)
    - Reusable execution form (v2.5; contract fixed in v2.4 docs):
      - `call: <import alias>`
      - `with: { <callee-input-name>: Literal|{ref} }`
      - first tranche requires an authored stable `id` on the outer call step so call-frame identities survive sibling insertion or import-alias reshaping
      - only declared callee `outputs` cross the boundary back to the caller
    - Adjudicated provider execution form (v2.11):
      - `adjudicated_provider` is mutually exclusive with every other execution form, including `provider`, `command`, `wait_for`, `assert`, scalar bookkeeping, `call`, and structured control forms.
      - Minimal shape:
        ```yaml
        adjudicated_provider:
          candidates:
            - id: codex_high
              provider: codex
              provider_params:
                model: gpt-5.4
          evaluator:
            provider: claude
            input_file: workflows/library/prompts/adjudication/evaluate_candidate.md
            evidence_confidentiality: same_trust_boundary
          selection:
            tie_break: candidate_order
          score_ledger_path: artifacts/evaluations/example.candidate_scores.jsonl
        ```
      - The step must declare exactly one deterministic output contract surface: `expected_outputs` or `output_bundle`.
      - The step must declare exactly one base prompt source, `asset_file` or `input_file`, unless every candidate declares its own `asset_file` or `input_file` override.
      - Candidate ids must be non-empty, unique within the step, and match the stable step-id token pattern. Candidate and evaluator providers must reference known provider templates in the active workflow provider namespace.
      - Candidate prompt overrides may use only one of `asset_file` or `input_file`. Candidate entries must not define `consumes`, `depends_on`, `publishes`, `expected_outputs`, `output_bundle`, or `output_file`; those surfaces remain step-wide.
      - Evaluator prompt source may use only one of `asset_file` or `input_file`. Evaluator rubric source may use only one of `rubric_asset_file` or `rubric_input_file`.
      - `evaluator.evidence_confidentiality` is required and must be the literal `same_trust_boundary`.
      - `evaluator.evidence_limits`, when present, may only contain literal positive integer `max_item_bytes` and `max_packet_bytes`; `max_packet_bytes` must be greater than or equal to `max_item_bytes`.
      - `provider_session`, `output_file`, `output_capture`, and `allow_parse_error` are invalid with `adjudicated_provider` in v2.11. Candidate/evaluator stdout is runtime log state only and is not projected to `steps.<Step>.output`, `.lines`, or `.json`.
      - `selection.tie_break`, when present, must be `candidate_order`; `selection.require_score_for_single_candidate`, when present, must be boolean.
      - `score_ledger_path`, when present, must resolve under `artifacts/` and must not collide with statically known step-managed output files. Dynamic relpath-target collisions fail at runtime.
      - Candidate-managed path fields that depend on `${run.root}` or name the parent run root are invalid in v2.11.
      - Evaluator score JSON must contain matching `candidate_id`, finite numeric `score` in `[0.0, 1.0]`, and non-empty `summary`.
    - Artifact materialization execution form (v2.14):
      - `materialize_artifacts` is mutually exclusive with other execution forms.
      - `values` resolves typed values from `source.input`, `source.ref`, `source.literal`, or `source.runtime: now_ns`.
      - `input_values` is an optional shorthand for repeated workflow-input materialization. Each entry supplies `names: string[]`, the literal `contract: inherit`, and a `pointer_template` containing `{name}`; frontend lowering expands it into the equivalent long-form `values` entries before shared validation.
      - `source.input` inherits the workflow input contract; `source.ref` inherits the referenced artifact contract; `source.literal` requires an explicit contract; `runtime: now_ns` uses a built-in integer scalar contract.
      - Contract refinements may only narrow the source contract. They may require an existing target, narrow `under` to a child root, or narrow enum values. Type changes, kind changes, broader roots, broader enum sets, and weakened `must_exist_target` are rejected.
      - `input_values` names must reference declared workflow inputs, must not duplicate existing `values[*].name`, and must obey the same path-safety validation as authored long-form pointers.
      - `pointer.path` is allowed only for relpath materializations. A local relpath value published to a top-level relpath artifact must either omit its local pointer or use the artifact's canonical pointer path.
      - `ensure_parent: true` creates the parent directory for a relpath target after path-safety validation.
    - Variant selector execution form (v2.14):
      - `select_variant_output` is mutually exclusive with other execution forms.
      - It selects one tagged-union variant from durable `snapshot_diff` evidence, constructs a JSON bundle in memory, validates it against the embedded variant contract, writes it with an atomic temp-file/rename commit, and exposes only the discriminant plus selected-variant fields as artifacts.
      - Phase 1 evidence mode is `snapshot_diff` with `sha256`; exactly one candidate must be created or content-changed relative to the producer step's `pre_snapshot`.
      - Variant field extractors are intentionally narrow in v2.14. The supported text extractor reads a line with an authored prefix and optional strip characters.
  - Structured control (v2.2+):
    - top-level `if: Condition|TypedPredicate`
    - `then: Step[] | { id?, steps: Step[], outputs: WorkflowOutputMap }`
    - `else: Step[] | { id?, steps: Step[], outputs: WorkflowOutputMap }`
    - branch `id` uses the same pattern as step `id`
    - branch-local steps are visible only inside that branch's local scope; downstream refs must target `root.steps.<Statement>.artifacts.<name>` from the statement outputs
    - first tranche restrictions:
      - top-level only
      - `goto` / `_end` are rejected inside branch steps
      - branch outputs must use matching contracts across `then` and `else`
    - v2.6 top-level `match:`
      - `ref: StructuredRef` resolving to an enum artifact or input
      - `cases: { <allowed-enum-value>: Step[] | { id?, steps: Step[], outputs: WorkflowOutputMap } }`
      - case `id` uses the same pattern as step `id`
      - case-local steps are visible only inside that case's local scope; downstream refs must target `root.steps.<Statement>.artifacts.<name>` from the statement outputs
      - first tranche restrictions:
        - top-level only
        - `goto` / `_end` are rejected inside case steps
        - `cases` must cover every allowed enum value on the selected ref
        - case outputs must use matching contracts across every case
    - v2.7 top-level `repeat_until:`
      - shape: `{ id?, outputs: WorkflowOutputMap, condition: TypedPredicate, max_iterations: integer, on_exhausted?, steps: Step[] }`
      - `repeat_until.id` uses the same pattern as step `id`
      - post-test semantics: iteration `0` always executes once, then `condition` is evaluated after each completed iteration
      - `condition` must be a typed predicate and may read loop-frame outputs through `self.outputs.<name>`
      - `condition` must not bypass the loop frame by reading `self.steps.<Inner>...` directly
      - selected iteration outputs are materialized onto the loop frame itself and become available at `root.steps.<Statement>.artifacts.<name>`
      - v2.12 `repeat_until.on_exhausted.outputs` is optional and maps declared loop-frame output names to literal scalar overrides applied only when the body succeeds, outputs resolve, the condition evaluates false, and `max_iterations` is exhausted
      - without `on_exhausted`, exhausting `max_iterations` remains a failed loop with `error.type: repeat_until_iterations_exhausted`
      - `on_exhausted.outputs` may override scalar loop outputs only; body-step failures, output-resolution failures, and predicate failures are still failures and do not use exhaustion overrides
      - first tranche restrictions:
        - top-level only
        - `goto` / `_end` are rejected inside body steps
        - nested `for_each` and nested `repeat_until` are rejected inside the body
        - direct nested `call`, `match`, and `if/else` bodies are lowered into loop-local executable nodes; body-local structured refs stay on `self.steps.*` and outer lexical refs stay on `parent.steps.*`
  - Cycle guards:
    - `max_visits: integer` (v1.8+; optional; must be `> 0`)
    - First tranche is limited to top-level non-`for_each` steps.
    - Visit counts increment after `when` evaluation and before consume/execution preflight; skipped steps do not consume visit budget, internal retries do not consume extra visits.
    - When exceeded, the step fails pre-execution with `error.type: "cycle_guard_exceeded"`.
  - IO:
    - `input_file: string`
      - Provider-only workspace-relative prompt source for workspace-owned or runtime-generated prompt material, even when the workflow later runs under `call`.
    - `asset_file: string` (v2.5+)
      - Provider-only workflow-source-relative prompt/template asset for bundled reusable-workflow material.
      - Mutually exclusive with `input_file`.
      - Resolves relative to the directory containing the authored workflow file and must remain within that workflow source tree.
    - `output_file: string`
      - Workspace-relative runtime path. `call` namespaces step/result identities, not authored output files.
    - `asset_depends_on: string[]` (v2.5+)
      - Provider-only list of exact workflow-source-relative reference files injected into the composed prompt.
      - Not a substitute for workspace-relative `depends_on`.
      - No globbing or optional/mode variants in the first tranche; the author controls the exact ordered file list.
    - `output_capture: text|lines|json` (default text)
    - `allow_parse_error: boolean` (json mode only)
    - `expected_outputs: ExpectedOutput[]` (optional deterministic artifact contracts)
      - `name: string` (required artifact key; exposed at `steps.<Step>.artifacts.<name>` when artifact persistence is enabled)
      - `path: string` (required, relative file written by the step)
      - `type: enum|integer|float|bool|string|relpath` (required)
      - `bool` token policy: case-insensitive `true|false|1|0|yes|no`
      - `allowed: string[]` (required when `type: enum`)
      - `under: string` (optional root for `relpath` target validation)
      - `must_exist_target: boolean` (optional, `relpath` only)
      - `required: boolean` (optional, default true; when false, missing file is allowed)
      - `description: string` (optional prompt guidance; no runtime validation impact)
      - `format_hint: string` (optional prompt guidance; no runtime validation impact)
      - `example: string` (optional prompt guidance; no runtime validation impact)
      - Runtime enforcement runs only when the step process exits with code `0`.
      - Path checks are canonicalized (`resolve`) and must remain under WORKSPACE.
    - `persist_artifacts_in_state: boolean` (optional; default true)
      - When true (default), validated `expected_outputs` are mirrored into `steps.<Step>.artifacts` in `state.json`.
      - When false, `expected_outputs` are still fully validated, but artifact values are not duplicated into `state.json`.
      - Use this when on-disk files (for example `state/*.txt` pointers) are the intended single source of truth.
      - Steps that declare `publishes` must keep this as `true` (or omit it) so publish runtime can read `steps.<Step>.artifacts`.
    - `inject_output_contract: boolean` (optional; default true)
      - Consumed only by provider steps to control prompt suffix injection.
      - Applies to provider steps with `expected_outputs`, `output_bundle`, or
        `variant_output`.
      - Accepted on non-provider steps as a compatibility no-op.
    - `inject_consumes: boolean` (optional; default true; v1.2+)
      - Provider steps only: controls automatic consumed-artifact prompt block injection for steps with `consumes`.
    - `consumes_injection_position: prepend|append` (optional; default `prepend`; v1.2+)
      - Provider steps only: controls where the consumed-artifact block is placed relative to prompt body.
    - `prompt_consumes: string[]` (optional; v1.2+)
      - Provider steps only: subset of `consumes[*].artifact` that should be injected into prompt text.
      - If omitted, all resolved consumed artifacts are injected (backward-compatible default).
      - If `[]`, no consumed-artifacts prompt block is injected.
    - `output_bundle` (optional; v1.3+): deterministic artifacts extracted from one JSON file.
      - `path: string` (required, relative JSON file written by the step)
      - `fields: OutputBundleField[]` (required, non-empty)
      - Below target 2.21, it cannot be combined with `expected_outputs` on
        the same step. At target 2.21+, `expected_outputs` may coexist with
        exactly one `output_bundle`; every other multi-contract combination
        remains invalid. The two contracts must have disjoint artifact names
        and resolved destinations.
      - `OutputBundleField`:
        - `name: string` (required artifact key; unique within `fields`)
        - `json_pointer: string` (required RFC 6901 pointer; `""` allowed for root)
        - `type: enum|integer|float|bool|string|relpath|optional|list|map|value`
          (required; collection types require v2.15 for ordinary authored DSL)
        - `allowed: string[]` (required when `type: enum`)
        - `under: string` (optional root for `relpath` target validation)
        - `must_exist_target: boolean` (optional, `relpath` only)
        - `required: boolean` (optional, default true; when false, missing pointer is allowed)
        - v2.15 optional guidance keys are `description: string`,
          `format_hint: string`, JSON-compatible and schema-valid `example`,
          and ordered `guidance_context` rows. Each context row contains an
          RFC 6901 `json_pointer` that is a strict ancestor of the field
          pointer plus at least one guidance value; rows are shallow-to-deep.
      - Runtime enforcement runs only when the step process exits with code `0`.
      - For command and provider steps, runtime must expose the resolved `path`
        as `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` before process/provider launch.
        See `specs/io.md`.
      - Parsed values are exposed as `steps.<Step>.artifacts` (unless `persist_artifacts_in_state:false`).
      - A bundle whose sole field uses `json_pointer: ""` treats the entire
        JSON document as that field's value (a "direct root" contract): the
        producer writes the plain scalar/enum/relpath JSON value, not an
        object envelope.
      - A Workflow-Lisp-compiled direct `Value` result is exactly one such
        field, named `__result__`, with `json_pointer: ""` and `type: value`.
        The producer writes the root JSON value itself; `{"value": ...}` is
        not a wire envelope. Authored Workflow Lisp cannot name or project
        `__result__`.
      - `type: value` requires v2.19. It recursively accepts only strict JSON
        (`null`, boolean, integer, finite float, string, list, or string-keyed
        object), and forbids `allowed`, `under`, `must_exist_target`, `item`,
        `items`, `keys`, and `values`. It may appear beneath v2.15
        `optional`, `list`, and `map` descriptors. `expected_outputs` remains
        a file-per-value narrower channel and does not accept `value`.
        `description` and `format_hint` guidance are allowed on a
        `Value`-bearing field, while `example` fails with
        `value_guidance_example_unsupported`.
      - `kind: scalar|collection` (optional; default `scalar`; `collection`
        requires v2.15 for ordinary authored DSL; compiler-private v2.14
        contracts may use the separately validated lowered lane).
        `kind: collection` fields use
        `type: optional|list|map` instead of the scalar type list:
        `optional` requires an `item` schema, `list` requires an `items`
        schema, and `map` requires `keys` (must resolve to `type: string`)
        and `values` schemas, each itself an `OutputBundleField`-shaped spec.
    - `variant_output` (optional; v2.14+): deterministic artifacts extracted from one JSON bundle with a tagged-union shape.
      - It is mutually exclusive with `output_bundle` and
        `select_variant_output`. Below target 2.21 it is also mutually
        exclusive with `expected_outputs`; at target 2.21+,
        `expected_outputs` may coexist with exactly one `variant_output`.
        Every other multi-contract combination remains invalid, and the two
        admitted contracts must have disjoint artifact names and resolved
        destinations.
      - The contract declares a `discriminant` artifact with enum `allowed` values and a `variants` map keyed by those values.
      - `shared_fields` is optional and defaults to `[]`. Shared fields are always present after bundle validation, are exposed without variant proof, and must not duplicate artifact names or JSON pointers used by the discriminant or any field in the same selected variant. Variant-only fields may reuse an artifact name or JSON pointer across distinct variants because only one variant is active.
      - Each variant declares required `fields` and optional `forbidden` JSON pointers. Runtime validation selects exactly one variant, enforces that variant's fields, rejects forbidden fields, and exposes the discriminant, any shared fields, and the selected-variant fields as `steps.<Step>.artifacts`.
      - Inactive-field detection respects selected JSON-pointer ownership: an
        inactive field is not present as a separate payload merely because its
        pointer equals, contains, or lies within a selected field's pointer.
        Comparisons use complete pointer segments, not textual prefixes.
        Unrelated inactive siblings remain forbidden, and selected field types
        remain authoritative. The same rule applies to union-projected
        `output_bundle` fields.
      - v2.15 may add closed non-empty bundle `guidance`, direct field
        guidance, ordered `guidance_context`, and `guidance_by_variant` on a
        shared field. `guidance_by_variant` keys must be known variants in
        discriminant order and are mutually exclusive with direct guidance on
        that field. Guidance never changes variant selection or value validity.
      - For command steps, the runtime ensures command steps receive the resolved `path` as runtime-owned `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, prepares the bundle parent before launch, and still treats the declared bundle file as authority rather than stdout during post-success validation.
      - Provider and adjudicated-provider steps inject the variant contract into the prompt unless `inject_output_contract: false`, and receive the resolved `path` as runtime-owned `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`.
      - Variant-only fields require proof before downstream use. v2.14 supports proof through a `match` over the same discriminant artifact or through step-level `requires_variant`.
    - `consume_bundle` (optional; v1.3+): materialize resolved consumes into one JSON file.
      - `path: string` (required output JSON path under WORKSPACE)
      - `include: string[]` (optional subset of consumed artifact names; default all resolved consumes)
      - Requires step `consumes`; `include` must be subset of `consumes[*].artifact`.
      - Written only after consume preflight succeeds.
    - `provider_session` (optional; v2.10+; provider steps only)
      - valid only on provider steps authored directly under the root workflow `steps:` list
      - `mode: fresh|resume`
      - `mode: fresh` requires `publish_artifact: string`
      - `mode: resume` requires `session_id_from: string`
      - `publish_artifact` and `session_id_from` must name declared top-level scalar `type: string` artifacts
      - `publish_artifact` is a runtime-owned local artifact key and must not collide with `expected_outputs.name`, `output_bundle.fields[*].name`, or `publishes.from`
      - `session_id_from` must match exactly one `consumes[*].artifact`; that reserved consume must omit `freshness` or set it to `any`
      - the reserved `session_id_from` consume is excluded from automatic prompt injection and `consume_bundle`
      - authored `retries` are invalid on session-enabled steps
      - `persist_artifacts_in_state: false` is invalid on fresh session steps
  # Future (post-v1.3): additional JSON stdout validation (opt-in, version-gated)
  # Only valid when enabled in a future version AND `output_capture: json` AND `allow_parse_error` is false
  - `output_schema?: string`                         # Path to JSON Schema under WORKSPACE; variables allowed
  - `output_require?:`                               # Simple built-in assertions on parsed JSON
      - `pointer: string`                            # RFC 6901 JSON Pointer (e.g., "/approved")
      - `exists?: boolean`                           # Default: true; require presence
      - `equals?: string|number|boolean|null`        # Optional exact match
      - `type?: string`                              # One of: string|number|boolean|array|object|null
  - Environment & secrets: see `security.md`.
  - Dependencies: `depends_on: { required[], optional[], inject }` (see `dependencies.md`).
  - Dataflow (v1.2+):
    - `publishes`: list of `{ artifact, from }`
      - `artifact`: artifact name from top-level `artifacts`
      - `from`: local `expected_outputs.name`, `output_bundle.fields[*].name`, or scalar-bookkeeping output artifact name produced by the same step
      - requires `persist_artifacts_in_state` to be `true` for that step
      - runtime: on successful step, publication appends a new artifact version record
      - compiler-classified executable-private artifacts append lineage to `private_artifact_versions`; ordinary authored artifacts continue to use `artifact_versions`
    - `consumes`: list of contracts
      - `artifact`: artifact name from top-level `artifacts`
      - `producers: string[]` (optional producer step-name filter)
      - `policy: latest_successful` (MVP)
      - `freshness: any|since_last_consume` (default `any`)
      - `prompt` (optional additive prompt-view metadata for provider/adjudicated-provider consume injection; v1.2+)
        - `mode: content|reference|none` (optional; default `content`)
        - `label: string` (optional)
        - `description: string` (optional prompt guidance only)
        - `format_hint: string` (optional prompt guidance only)
        - `example: string` (optional prompt guidance only)
        - `role: string` (optional prompt guidance only)
      - `description: string` (optional prompt guidance for consumed-artifact injection; no runtime validation impact)
      - `format_hint: string` (optional prompt guidance for consumed-artifact injection; no runtime validation impact)
      - `example: string` (optional prompt guidance for consumed-artifact injection; no runtime validation impact)
      - nested `prompt.*` guidance overrides row-level `description`, `format_hint`, and `example` when both are present
      - `prompt.mode: none` suppresses only prompt text; it does not change consume lineage, freshness, resolved values, or `consume_bundle`
      - runtime preflight:
        - `kind: relpath` artifacts:
          - `version: "1.2"` / `"1.3"`: materialize the selected value to the canonical pointer file
          - `version: "1.4"`: read-only consume resolution (no pointer-file mutation)
        - `kind: scalar` artifacts never write pointer files and use the typed value directly
        - compiler-classified executable-private artifacts resolve from `private_artifact_versions`, commit freshness to `private_artifact_consumes`, and expose resolved native values through the same `_resolved_consumes` semantic handoff used by provider prompt composition and consume-bundle materialization
      - v2.10 `provider_session.mode: resume` reserves one consume for runtime `${SESSION_ID}` binding rather than prompt or consume-bundle output
    - `managed_jobs` (v2.13, provider steps): removed on 2026-11-12 with its runtime,
      `orchestrator/managed_jobs/`; no `.orc` form or provider template reaches it. The local git
      tag `archive/old-ir-stack-2026-11-12` holds the code.
    - `pre_snapshot` (optional; v2.14+; provider, adjudicated-provider, and command producer steps):
      - Captures bounded `sha256` evidence for named candidate relpath artifacts immediately before the producer executes.
      - Snapshot records are durable under `root.steps.<Step>.snapshots.<name>` and are not ordinary artifacts.
      - Snapshot refs are valid only in `select_variant_output.evidence.snapshot.ref`; they are not publishable, consumable, prompt-injected, or valid as `materialize_artifacts.source.ref`.
      - Candidate files are hashed by streaming content. Directories, unsafe paths, and files larger than the declared limit are rejected.
    - `requires_variant` (optional; v2.14+):
      - Provides an author-time proof that a step may reference fields available only for one selected variant from a variant-producing step.
      - Runtime still checks the producer discriminant before execution and fails with `variant_unavailable` if the selected variant does not match.
      - Target 2.29: alongside legacy `{step, value}`, admit exactly `{ref, allowed}`. `ref` resolves through ordinary scoped output addresses to a declared persisted union discriminant; `allowed` is a nonempty, duplicate-free list of declared variants. Mixed forms, arbitrary enum artifacts, inaccessible/nonpersisted/multi-visit owners, and inconsistent group metadata reject.
      - New-target proof identifies the resolved lexical producer and declared discriminant, not a producer display name. Match cases refine the exact selector; field reads require a nonempty possible-variant set contained in the field's declared activity set. Independent groups and same-named scoped producers cannot transfer proof; contradictory refinement rejects.
      - The precise guard checks the bound current-scope/current-iteration discriminant before ordinary or nested execution and after restore/replay. Missing, malformed or disallowed values fail closed. At 2.29+, legacy guards require one unambiguous root discriminant; lower targets retain their historical behavior. No new opcode or persisted proof cache is introduced.
  - Control:
    - `timeout_sec: number` (applies to provider/command; exit 124 on timeout)
    - `retries: { max: number, delay_ms?: number }`
    - `when`: condition object; any of
      - `equals: { left: string, right: string }` (string comparison)
      - `exists: string` (POSIX glob; true if ≥1 match within WORKSPACE)
      - `not_exists: string` (POSIX glob; true if 0 matches within WORKSPACE)
      - v1.6 typed predicates:
        - `artifact_bool: { ref: "root.steps.<Step>.artifacts.<name>" }`
        - `compare: { left: Literal|{ref}, op: eq|ne|lt|lte|gt|gte, right: Literal|{ref} }`
        - `all_of: TypedPredicate[]`
        - `any_of: TypedPredicate[]`
        - `not: TypedPredicate`
      - v2.8 score helper:
        - `score: { ref: "root.steps.<Step>.artifacts.<name>", gt?: number, gte?: number, lt?: number, lte?: number }`
      - `score` is thin sugar over numeric `compare` / `all_of`; it requires a numeric structured ref plus at least one bound and may not declare both `gt`+`gte` or both `lt`+`lte`.
      - Initial structured refs are limited to `root.steps.<Step>.artifacts.<name>`, `root.steps.<Step>.exit_code`, and `root.steps.<Step>.outcome.{status|phase|class|retryable}`.
      - Bare `steps.<Name>`, `self.*`, `parent.*`, and untyped `context.*` are invalid in structured predicates for v1.6.
      - v2.0 scoped refs:
        - `root.steps.<Step>...` addresses the root workflow scope
        - `self.steps.<Step>...` addresses the current lexical scope
        - `parent.steps.<Step>...` addresses the immediately enclosing lexical scope
        - bare `steps.<Name>...` remains invalid in the structured `ref:` model
      - v2.29 lexical forwarding: enclosing
        scopes retain inherited lexical bindings. `parent` selects the nearest
        enclosing producer with that name; `self` remains current-scope-only and
        `root` remains root-only. Resolve the producer before checking its member:
        missing members never fall through to a more distant producer. Forwarded
        bindings retain the original producer identity, contracts, restrictions,
        and union proofs; they introduce no materialized result or new reference
        syntax. Sibling/descendant producers and stale loop iterations remain
        inaccessible. Earlier targets retain immediate-parent semantics.
      - v2.1 workflow signatures:
        - `inputs.<name>` addresses one bound workflow input
      - v2.2 structured branch outputs:
        - downstream refs target `root.steps.<IfStatement>.artifacts.<name>`
      - v2.6 structured match outputs:
        - downstream refs target `root.steps.<MatchStatement>.artifacts.<name>`
      - v2.7 structured repeat_until outputs:
        - loop conditions use `self.outputs.<name>`
        - downstream refs target `root.steps.<RepeatUntilStatement>.artifacts.<name>`
    - `assert`: gate object; any of
      - v1.5: legacy `equals|exists|not_exists`
      - v1.6+: legacy conditions or typed predicates
      - False assertions fail the step with `exit_code: 3` and `error.type: "assert_failed"`.
    - `on`: branching with goto
      - `success?: { goto: string }`
      - `failure?: { goto: string }`
      - `always?:  { goto: string }` (evaluated after success/failure)
  - Loops: `for_each`
    - `items_from: string` pointer to prior step array (`steps.X.lines` or `steps.X.json[.dot.path]`)
    - `items: any[]` literal array alternative
    - `as: string` alias for current item (default `item`)
    - `steps: Step[]` nested steps executed per item
    - v1.2 planned: `on_item_complete` (see `versioning.md`)

- Mutual exclusivity and validation
  - A step may specify exactly one of `provider`, `command`, `assert`, `set_scalar`, `increment_scalar`, `wait_for`, `adjudicated_provider`, `call`, `materialize_artifacts`, or `select_variant_output`.
  - `assert` is a first-class execution form and cannot be combined with `provider`/`command`/`wait_for`/`for_each` on the same step.
  - `set_scalar` and `increment_scalar` are first-class execution forms and cannot be combined with `provider`/`command`/`wait_for`/`assert`/`for_each` on the same step.
  - `for_each` is a block form and cannot be combined with `provider`/`command`/`wait_for`/`assert` on the same step.
  - `goto` targets must reference an existing step name or `_end`. Unknown targets are a validation error (exit code 2) reported at workflow load time.
  - Deprecated `command_override` is not supported and must be rejected by the frontend/shared validator.
  - Historical feature-introduction gates (these do not override the current
    2.41 source/import/tooling boundary or admit retired effects):
    - `depends_on.inject` requires `version: "1.1.1"` or higher.
    - `artifacts`, `publishes`, `consumes`, `inject_consumes`, `consumes_injection_position`, and `prompt_consumes` require `version: "1.2"` or higher.
    - `output_bundle` and `consume_bundle` require `version: "1.3"` or higher.
    - `assert` requires `version: "1.5"` or higher.
    - Typed predicates and structured `ref:` require `version: "1.6"` or higher.
    - `set_scalar` and `increment_scalar` require `version: "1.7"` or higher.
    - `max_transitions` and `max_visits` require `version: "1.8"` or higher.
    - scalar `string`, `provider_session`, and provider `session_support` require `version: "2.10"` or higher.
    - `adjudicated_provider` requires `version: "2.11"` or higher.
    - `managed_jobs` requires `version: "2.13"` or higher.
    - `materialize_artifacts`, `pre_snapshot`, `variant_output`, `select_variant_output`, and `requires_variant` require `version: "2.14"` or higher.
    - `type: value` and `kind: value` were introduced at `version: "2.19"`;
      direct syntax/import analysis rejects pre-2.35 source/imports with
      `target_dsl_unsupported`, subject to public CLI preflight precedence.
  - authored step `id` plus scoped `self`/`parent` refs require `version: "2.0"` or higher.
  - top-level `inputs`, `outputs`, and `inputs.*` typed refs require `version: "2.1"` or higher.
  - structured `if` / `then` / `else` require `version: "2.2"` or higher.
  - top-level `finally` requires `version: "2.3"` or higher.
  - structured `match` requires `version: "2.6"` or higher.
  - structured `repeat_until` requires `version: "2.7"` or higher.
  - `repeat_until.on_exhausted` requires `version: "2.12"` or higher.
  - Advisory authoring-time linting:
    - `orchestrate run --dry-run` may surface non-fatal warnings for migration patterns such as shell gates that should become `assert`, stringly `when.equals` routing that should become typed predicates, raw `goto` diamonds that should become structured control, and imported/exported output-name collisions.
    - Lint warnings are advisory only in the first pass and never change workflow load validity or runtime exit codes.

  - <a id="native-provider-command-syntax"></a>A target 2.41
    [native provider command](providers.md#native-provider-commands)
    such as `(providers.codex /review focus)` calls a `Provider` value with an
    unbound bare command in the prompt position and zero or one pure
    `String` argument. Only `:model`, `:effort` and `:timeout-sec` may follow,
    using the rules below. The result is `String`. A quoted prompt uses
    ordinary provider delivery, and a bound operand retains its lexical
    meaning. See the
    [frontend specification](../docs/design/workflow_lisp_frontend_specification.md#native-provider-commands)
    for the token grammar and checked effect shape.
  - Workflow Lisp `provider-result` call policy:
    - The source grammar adds exactly `:model <String expr>`, `:effort <String
      expr>`, `:timeout-sec <positive Int literal, name or field>`, `:delivery
      :composed|:phased|:two-turn`, and `:materialization-attempts <Int literal>` as
      optional keyword/value pairs. Each occurs at most once; missing values,
      duplicates, and unknown keywords fail with the established
      provider-result diagnostics.
    - Model and effort must typecheck as exact `String`, have no direct or
      transitive runtime effects, and belong to the existing inline-lowerable
      scalar/template subset. Procedure-reference edges alone are allowed;
      computed expressions outside that subset are rejected rather than lowered
      through a generated projection.
    - Timeout must be a literal exact `Int` greater than zero or, except with
      `:delivery :phased`, an effect-free `Int` name or field, whose value below
      1 refuses the step before its `started` (`provider_timeout_nonpositive`).
      It lowers to the existing `timeout_sec` field and retains the ordinary
      elapsed-time exit `124` contract; computed, boolean, float, string, zero,
      and negative timeout forms are invalid.
    - Present call-policy values lower to the closed compiler-owned
      `provider_call_policy` mapping in canonical `model`, `effort`, `delivery`,
      then `materialization_attempts` order. Model and effort are
      provider-bound. Delivery and materialization attempts are runtime-only
      coordinator inputs and never become provider parameters or argv
      fragments. Timeout remains outside this mapping as `timeout_sec`.
      Absent keywords remain absent; no empty mapping, parameter, argv
      fragment, or serialized `null` is synthesized.
    - The phased delivery keywords were introduced at 2.23. Below target 2.23 either
      fails with `provider_phased_delivery_requires_dsl_2_23`.
      `:materialization-attempts` is legal only with explicit
      `:delivery :phased`; it must be a non-boolean literal exact `Int` in
      `1..3` and defaults to `2` only for explicit phased delivery. Omitted
      delivery carries neither delivery key. Explicit `:delivery :composed`
      carries only `delivery: composed` and forbids materialization attempts.
    - For a text prompt, the compiler checks delivery options first and
      refuses phased delivery with `provider_text_delivery_unsupported`.
      For a checked call, phased delivery requires a direct fragment application
      whose rendered provider contract has a non-empty contract suffix.
      A checked call that fails this requirement gets
      `provider_phased_delivery_policy_invalid` with reason
      `fragment_application_required` or `contract_suffix_required`.
    - In the historical target-2.23 profile a phased call carries exact
      `workflow_prompt_attempt_identity.v2`; an omitted or explicit composed
      call retains identity v1. Missing, malformed, downgraded, or mixed
      delivery/identity carriers fail closed with
      `provider_phased_delivery_carriage_mismatch`; identity-version
      disagreement uses reason `attempt_identity_version_mismatch`.
    - Authored `.orc` cannot directly supply `provider_call_policy` or
      `call_policy_bindings`; both are compiler/runtime-owned internal surfaces.
      The lower-level Core `provider_params` and `timeout_sec` semantics remain
      unchanged.
    - Runtime plans, semantic/runtime reports, dashboard/debug projections,
      `expanded.debug.yaml`, and source maps are non-authoritative views for
      call-policy execution. `expanded.debug.yaml` is an intentionally
      historical filename for a JSON-rendered projection; it is not authored
      YAML and is never reparsed. The validated executable provider-step
      configuration is execution authority.

  - Workflow Lisp prompt values, roles and list forms (introduced at 2.40, [versioning](versioning.md#source-admitted-without-a-new-target-surface-coherence)
    entries L, O and P1 to P5). The [frontend specification](../docs/design/workflow_lisp_frontend_specification.md)
    §7.8, §8.7.1, §10.2 and §10.3 own the rules:
    - L: `(list :of T item…)` states a list's item type in any position.
    - O: `list/take`, `list/all` and `list/any` are pure list operators.
    - P1: a fully applied `defprompt` is a value of type `Prompt[T]`, written
      as the `:prompt` of a call or as the argument of a `Prompt[T]`
      parameter; any other position is `prompt_value_escape`.
    - P2: a `defproc` parameter may have type `Prompt[T]` or `Provider`; each
      call builds one procedure per prompt and provider extern, whose name
      (`wrap<m::p@providers.a>`) is part of the call's identity.
    - P3: a `let*`-bound `bind-proc` over a generic procedure is called by its
      name and infers the type parameters at each call.
    - P5: the packaged module `std/ask` exports `ask`, the wrapper a role is
      bound over.
  - Workflow Lisp prompt output positions (target 2.21):
    - Only checked calls admit output slots. See [ordinary results](#ordinary-provider-and-agent-results).
    - The sole output-position grammar is
      `(slot-name :path :out [PathType])`. `:out` occurs at most once,
      immediately after `:path`, and is a role modifier rather than a kind,
      type, caller keyword, or result-field mapping.
    - The optional refinement and resolved fill type must each be a
      workspace-relative `relpath` with `must_exist=false`. The ordinary named
      fill and placeholder rules still apply.
    - The compiler projects one declaration-ordered `expected_outputs` row
      named after the slot, with the same binding-ref or literal path source,
      `type: string`, and `required: true`. No caller-authored output
      declaration may override that row.
    - A Q2 application carries
      `compiled_prompt_fragment_identity.v2` and
      `compiler_prompt_fragment_contract.v2`. The latter's ordered
      `output_positions[*].expected_output` objects are pair-validated against
      the exact provider `expected_outputs` rows before provider preparation.
    - Q2 was introduced at target 2.21; the original feature-specific gate is
      retired. Direct syntax/import analysis rejects pre-2.35 source and imports
      with `target_dsl_unsupported`, subject to public CLI preflight precedence.
      At introduction, applications without `:out` retained the target-2.20 v1
      identity and carrier. Historical payload readers preserve that distinction
      without admitting old source or old-profile resume.

  - Workflow Lisp prompt-attempt identity and diagnostics (target 2.22):
    - Every direct fragment-backed `provider-result` carries the exact pair
      `prompt_attempt_identity_version =
      "workflow_prompt_attempt_identity.v1"` and
      `compiler_prompt_attempt_binding_plan.v1`. Targets 2.20 and 2.21 omit
      both fields byte-for-byte.
    - The compiler-owned binding plan is declaration ordered and agrees
      exactly with the existing document, rendered-slot, renderer, refinement,
      and output-position carriers. Runtime never reconstructs it from source.
    - Missing, malformed, or disagreeing version/plan carriers fail before
      provider preparation with the exact diagnostics
      `prompt_attempt_identity_version_missing`,
      `prompt_attempt_identity_version_invalid`,
      `prompt_attempt_identity_version_mismatch`,
      `prompt_attempt_binding_plan_missing`,
      `prompt_attempt_binding_plan_invalid`, or
      `prompt_attempt_binding_plan_mismatch`.
    - The remaining closed runtime diagnostics are
      `prompt_attempt_identity_role_invalid`,
      `prompt_attempt_identity_policy_invalid`,
      `prompt_attempt_identity_final_prompt_mismatch`,
      `prompt_attempt_identity_composition_invalid`, and
      `prompt_identity_composition_mismatch`.
    - These carriers and records are compiler/runtime evidence surfaces, not
      caller-authored fields, workflow values, result contracts, checkpoint
      results, or resume guards. Coordinated-provider and non-fragment calls
      are outside target 2.22 Q3.

  - Workflow Lisp phased contract delivery (target 2.23):
    - Omitted delivery and explicit `:delivery :composed` execute the ordinary
      composed provider route. They do not create the phased coordinator or
      infer support from provider capability.
    - Explicit `:delivery :phased` requires the exact structural
      `interactive_terminal_turn_queue.v1` capability. Missing, malformed, or
      unsupported capability fails closed without composed fallback.
    - The compiler renders one canonical prompt `C` once and partitions it
      into exact byte slices `T1 || T2 == C`; protocol, submit, and retry
      diagnostic frames are outside `C`. The task is offered exactly once.
      Initial materialization is submission one; a bounded correction reuses
      unchanged `T2` for submission two or three with separately accounted
      diagnostics.
    - A phased call requires attempt identity v2 and functional evidence v3.
      Canonical composition and actual delivered turns remain distinct,
      content-free claims. The phase ledger, reports, submit receipts, stdout,
      and protocol frames are never workflow result authority.

  - Workflow Lisp pinned child execution (target 2.24):
    - `run-ref` is a step-level durable effect, distinct from `call`, command,
      provider, closure, and runtime evaluation. Its two closed authored forms
      are:

      ```lisp
      (run-ref
        :source (:repo "<canonical-locator>" :commit "<40-lowercase-hex>")
        :program (:bundle <static-workflow-name>)
        :inputs (:name <value-expr> ...)
        :policy (:setup ((:argv ("/absolute/program" "literal" ...)
                          :env (:NAME "literal" ...)) ...)))
      ```

      ```lisp
      (run-ref
        :source (:repo "<canonical-locator>" :commit "<40-lowercase-hex>")
        :program (:path "relative/program.orc" :entry <static-workflow-name>)
        :inputs (:name <value-expr> ...)
        :returns Value
        :policy (:environment :deterministic-effect-free :setup ()))
      ```

    - Keys are closed, unique, and compile-time literal except input value
      expressions. Source and program discriminators are mutually exclusive.
      A commit is exactly one lowercase 40-hex object ID. Accepted locators
      are canonical absolute paths normalized to `file://`, canonical
      `file://`, `https://`, or `ssh://` URIs; userinfo, query, fragment, scp
      shorthand, and implicit relative paths reject. A clone program path is
      normalized relative POSIX `.orc` with no empty, dot, parent, absolute,
      or backslash segment.
    - Mode 1 (`:bundle`) statically selects a workflow from the reachable
      compiled catalog, validates all inputs against its exact signature, and
      derives its exact return type. It forbids `:returns` and
      `:environment`. Its reachable compiled graph and exact source/asset
      closure travel in a private, version-local
      `run_ref_bundle_capsule.v1`; the child validates the parent-bound capsule
      digest and existing IR cross-views, stages closure bytes below its own
      `.orchestrate`, and executes the ordinary loaded-bundle route without
      recompiling or reading mutable controller source.
    - Mode 2 (`:path`) runs the ordinary full compiler in the pinned child
      root. Its result defaults to exact opaque `Value`; optional
      `:returns T` may name any existing transportable type and is a runtime
      claim checked exactly against the child signature. V1 requires
      `:environment :deterministic-effect-free`; any provider, command,
      unknown, or otherwise non-pure effect rejects with
      `trial_candidate_environment_not_admissible`. Compiler rejection is the
      stable structured `trial_program_compile_rejected` envelope, never a
      parallel checker or parsed human stderr.
    - Every target-2.19 transportable value is valid as an input and result,
      including direct roots, records, unions, optionals, lists, maps,
      relpaths, and exact `Value`. Relpath inputs are copied to deterministic
      child-workspace destinations and rebound only after contract validation;
      host source paths do not cross the boundary.
    - Each site has one compiler-generated monomorphic result type:

      ```text
      RunRefResult$<site-digest> = {
        value: T,
        workspace_delta: WorkspaceDelta,
        accounting: RunRefAccounting
      }

      WorkspaceDelta = {
        base: RepositoryRevisionId,
        changed_files: List[WorkspaceEntryDelta],
        deleted_files: List[WorkspaceEntryDelta],
        untracked_files: List[WorkspaceEntryDelta],
        normalized_diff: NormalizedWorkspaceDiff,
        declared_artifacts: List[DeclaredWorkspaceArtifact]
      }

      RunRefAccounting = {
        child_run_id: RunId,
        attempt_ordinal: Int,
        terminal_status: String,
        elapsed_ms: Int,
        setup_ms: Int,
        compile_ms: Int,
        provider_attempts: Value,
        token_usage: Value,
        cost: Value
      }
      ```

      `WorkspaceDelta` carries the exact `RepositoryRevisionId`, complete
      sorted changed/deleted/untracked metadata, bounded normalized diff, and
      declared artifacts. `RunRefAccounting` carries child run/attempt/status
      and elapsed/setup/compile/provider/token/cost facts; unknown usage or
      cost is the exact string `"UNKNOWN"`, never numeric zero. The specialized
      result-contract encoder preserves the child's exact root contract under
      `value`; it does not introduce general generic records.
    - `RepositoryRevisionId` hashes exactly normalized locator, resolved
      commit SHA, materializer version, submodule policy, LFS policy, and
      authored setup-command identity. Verified Git tree, compiler/runtime
      identity, and post-setup baseline digest are separate bound facts; setup
      output is evidence, not repository identity.
    - Setup is an ordered literal argv plus declared-env list, never a shell.
      `argv[0]` is absolute or a canonical `./` workspace-relative executable.
      Setup receives only that declared environment plus runtime-owned `PWD`
      and evidence variables. Its output is evidence and excluded from the
      workspace delta. V1 rejects `.gitmodules` and committed LFS filters.
      Materialization uses a sealed content-addressed mirror followed by one
      ordinary fresh detached clone; Git worktrees are not used.
    - `run-ref` is admitted in ordinary workflow bodies, `let*`, `if`,
      `match`, reusable calls, and effectful procedures. Target 2.24 rejects it
      in pure functions, pure settlement/evaluation bodies, `loop/recur`,
      `list/map-effect`, and generated repeat/for-each effect frames. A later
      reviewed target owns effect-loop settlement. Under a 2.35 or 2.36 entry a
      path-mode `run-ref` is additionally admitted in a loop body, in a
      budget or seed expression, as a `match` subject and as the one-effect
      body of a serial `list/map-effect`, directly or through admitted
      calls, including older-target helpers; a run reference stays refused
      in `:on-exhausted`, a map source, a record or variant field, a list
      element, a path child and the pure places, and trials, bundle mode and effectful
      children stay excluded. Older entries (2.24–2.34) keep the rejection
      above.
      Evidence: `tests/test_workflow_evaluated_run_ref.py`,
      `tests/test_workflow_evaluated_run_ref_kills.py`,
      `tests/test_workflow_evaluated_totality.py`.
    - The closed structural refusal codes owned by E1 are
      `trial_source_unresolvable`, `trial_source_submodules_unsupported`,
      `trial_source_lfs_unsupported`,
      `trial_source_revision_digest_mismatch`,
      `trial_materialization_digest_mismatch`,
      `trial_workspace_preexisting`, `trial_setup_failed`,
      `trial_program_missing`, `trial_program_compile_rejected`,
      `trial_program_signature_mismatch`, and
      `trial_candidate_environment_not_admissible`. Each envelope carries
      `code`, `rejected_value`, and stable secondary causes. Runtime-only
      failures use the separate closed codes `run_ref_ledger_invalid`,
      `run_ref_capsule_invalid`, `run_ref_child_launch_failed`,
      `run_ref_child_result_invalid`, `run_ref_delta_capture_failed`, and
      `run_ref_workspace_discard_failed`. Human prose is never routing
      authority.
    - Targets below 2.24 reject the form with
      `run_ref_target_dsl_unsupported`. Missing values, duplicate or unknown
      keys, nonliteral identity/policy fields, mixed program discriminators,
      or placement outside the admitted effect contexts reject through the
      closed compiler diagnostics `run_ref_shape_invalid`,
      `run_ref_literal_required`, `run_ref_program_mode_invalid`, and
      `run_ref_placement_invalid`; each carries a stable reason and source
      span.
    - The external child compile boundary emits exactly one
      `workflow_lisp_compile_diagnostics.v1` JSON document. It has
      `status: accepted|rejected`, ordered existing serialized diagnostics,
      and, on acceptance, the selected entry/signature and normalized program
      identity. The opt-in surface is
      `orchestrator compile <program.orc> --diagnostics-json`; accepted exits
      zero and rejected exits two. Human compiler output remains unchanged
      when this machine surface is not requested.

  - Workflow Lisp run-ref confined workflow children (target 2.38):
    - Public admission is command-only under `:network :none`, including
      recovery and typed exports. Confined provider sites refuse with
      `run_ref_provider_transport_unavailable` before run-state creation or
      holder launch; the provider contract below requires separate transport
      qualification and public admission. Target 2.38 also independently admits
      the bounded [Agent Sessions surface](../docs/design/workflow_lisp_agent_sessions.md); Agent allocation and turns are excluded from
      confined children.

      Path mode, its admission, configuration bytes, recovery and
      internal target `2.35` are unchanged. Authority:
      [run-ref confined child environments](../docs/design/workflow_lisp_run_ref_expression_environments.md#authored-contract)
      (D2, D4, D6); the
      [plan](../docs/plans/2026-10-14-run-ref-expression-environments-plan.md)
      owns delivery and qualification evidence.
    - The named-workflow program locus:

      ```lisp
      (run-ref
        :source (:repo "<canonical-locator>" :commit <String-expression>)
        :program (:workflow <static-workflow-name>)
        :inputs (:name <value-expr> ...)
        :policy (:environment :confined
                 :image "<repository>@sha256:<64-lowercase-hex>"
                 :network <:none | :model-only>
                 :limits (:wall-seconds N :memory-mib N :cpus N :pids N
                          :workspace-mib N :output-mib N)))
      ```

      `:program` accepts exactly one of `(:path ...)` and
      `(:workflow <name>)`; `:bundle` stays refused and old `:bundle`
      artifacts are never reinterpreted. `:returns` and `:setup` are refused
      in workflow mode.
    - `<static-workflow-name>` resolves in the parent module graph and need
      not be exported. It compiles through the ordinary closed-program
      pipeline as a private child entry with its own site table, source maps,
      owner configuration and effect summary; its dependency closure becomes
      an immutable contribution to the parent's checked program, and the
      clone cannot override manifests, provider registry, prompts or
      executable configuration. `:inputs` bind by name to the workflow's
      signature with its ordinary exact-arity and type checks; the result
      type derives from the signature.
    - `:repo` is a compile-time literal canonical locator, as in path mode.
      `:commit` is a pure `String` expression evaluated once in the parent in
      authored order before child allocation, validated as 40 lowercase hex
      and included in the effect input digest; a changed revision is ordinary
      resume input drift.
    - Policy keys are closed, unique and literal; `:environment :confined`
      is required. `:image` names a repository
      and a SHA-256 digest; a mutable tag is not authority. `:network` is
      exactly `:none` or `:model-only` and never means general network
      access. All six limit keys are required, with no defaults, and are
      positive bounded integers: `:cpus` is an integer
      quota, `:output-mib` bounds exports only, and `:wall-seconds` is the
      child's cumulative budget for guest execution and the host-side work
      done for it. It belongs to the parent visit across K4 replacements;
      acknowledged active intervals include controller downtime and host
      suspension under the fixed Linux `CLOCK_BOOTTIME` clock. An open
      interval from another boot refuses resume, without resetting allowance
      or estimating duration from UTC. Closed pauses do not consume budget.
      [State owns the durable accounting and recovery rule](state.md#confined-wall-budget-recovery).
      Installation maxima are checked at admission.
    - Compile-time refusals, transitive by effect kind through calls,
      procedures and hooks over the closed effect summary:
      `run_ref_environment_effect_unsupported` for nested `run-ref`, parallel
      effect execution, dynamic evaluation, human input,
      session/context capture or Agent allocation/turns in the child; for
      `:network :none` with any provider effect in the child's summary; and
      for `:memory-mib` below `:workspace-mib + 960` (the profile's scratch,
      `/dev/shm`, result and process headroom constants).
      `run_ref_child_transport_unsupported` for `provider-bundle-path` in the
      child, an authority-bearing input (`ProcRef`, provider roles,
      Context/session values, resources), and a result path descriptor
      without a nonempty workspace-relative `:under` outside reserved
      control/Git roots or with `:must-exist false`. Shape and literal
      violations keep the closed run-ref compiler diagnostics above. The
      child admits the target's ordinary pure forms, commands and static calls.
      Portable tool-enabled provider calls are the separately qualified target
      contract; their public admission remains closed as stated above.
    - The site's type is a compiler-owned per-site union:

      ```text
      RunRefOutcome$<site-digest> =
        COMPLETED (result RunRefResult$<site-digest>)
        FAILED    (code String) (detail String) (accounting RunRefAccounting)
      ```

      `RunRefResult$<site-digest>` keeps its three fields. `FAILED` carries
      child runtime failure, wall-time or budget exhaustion, environment
      refusal after release and environment loss after release; structural,
      compile and admission failures before release abort the parent effect
      under ordinary evaluated rules. A genuine pure runtime fault after
      valid admission may be FAILED before the first effect or holder.
      Budget exhaustion before the release of the attempt being resolved
      aborts the parent, including initial admission or preparation of a
      fresh K4 ordinal; after its durable release it can produce FAILED at
      dispatch, recovery or final shutdown without a new holder. A previous
      ordinal's release does not count for the new one. Evidence, authority,
      publication and quiescence failures are not reclassified as pure faults.
      A bare `.value` on the site does not typecheck. For this profile the `RepositoryRevisionId` setup component
      is the literal `none` and `setup_ms` is `0`.
    - New codes: `run_ref_child_target_unavailable`,
      `run_ref_child_transport_unsupported`,
      `run_ref_environment_effect_unsupported`,
      `run_ref_environment_unavailable`, `run_ref_environment_changed`,
      `run_ref_environment_escape_rejected`, `run_ref_environment_lost`,
      `run_ref_provider_transport_unavailable`, `run_ref_budget_exhausted`
      and `run_ref_export_invalid`; the
      [design's diagnostics table](../docs/design/workflow_lisp_run_ref_expression_environments.md#diagnostics-and-contract-changes)
      owns their refusal points. Runtime contracts:
      [State](state.md#proposed-run-ref-confined-child-state-target-238),
      [IO](io.md#proposed-run-ref-confined-child-io-target-238),
      [Security](security.md) and [Providers](providers.md).
    - Placement: a confined site is admitted where a 2.35+ path-mode
      `run-ref` is admitted above, except inside any `list/map-effect` frame,
      serial or parallel, and inside trial arms.
    - For signatures reaching run-ref transport checking, authority-bearing
      inputs and child results refuse with `run_ref_child_transport_unsupported`.
      Ordinary workflow/type validation may reject an invalid signature earlier;
      this rule does not change diagnostic precedence.

  - Workflow Lisp bounded static trials (target 2.25): the `trial` form was
    removed on 2026-11-11; the last version with it is git tag
    `archive/dead-executors-2026-11-11`. Elaboration refuses a `trial` list head
    that no user definition or binding shadows with `form_retired`, at every
    target and also where the entry does not reach it; a user's own definition
    named `trial` is called normally. The `runs-trial` effect atom gets
    `procedure_effect_invalid`.

  - Workflow Lisp WCC child-call argument projection:
    - Within existing bounded `list/map-effect`, an existing typed
      `path/join-under` expression may be evaluated in the caller iteration
      scope and its typed path value passed as an ordinary child input through
      the admitted WCC route.

  - reusable-call contract boundary:
    - `imports`, `call`, `with`, `asset_file`, and `asset_depends_on` have the
      retained source/type semantics below at version 2.5 or higher. Their
      historical flat execution is retired; evaluated entries use checked
      definitions and their admitted call contracts.
    - `version: "2.4"` is a documentation/contract boundary, not a promise that the current compiler/runtime executes reusable-call workflows.

### Retired YAML authoring surface

The former fresh-load YAML/YML deprecation advisory is retired with its parser.
Fresh non-`.orc` execution now fails at the frontend boundary described above;
there is no YAML warning followed by parsing. Historical warning records and
YAML-shaped state fields remain evidence only. Their presence does not reopen
an authored YAML frontend or affect `.orc` compilation, validation, bundle
identity, execution, or exit codes.

- Control flow defaults
  - `strict_flow: true`: any non-zero exit halts unless an applicable `on.failure.goto` exists.
  - `_end`: reserved goto target that terminates the run successfully.
  - Precedence: step `on.*` handlers are evaluated first; if none apply, `strict_flow` and CLI `--on-error` govern.
  - `cycle_guard_exceeded` always stops routed step execution; step-level `on.failure.goto` cannot continue past a tripped guard, even when CLI `--on-error continue` is set.
  - Retry policy defaults: provider steps consider exit codes `1` and `124` retryable; raw `command` steps are not retried unless a per-step `retries` block is set. Step-level settings override CLI/global defaults.

- Loop scoping and state
  - Loop variables inside `for_each`: `${item}` (or alias), `${loop.index}` (0-based), `${loop.total}`.
  - Inside the loop, `${steps.<StepName>.*}` references results from the current iteration only.
  - State storage is indexed per iteration: `steps.<LoopName>[i].<StepName>` (see `state.md`).
  - v2.0 adds durable per-iteration internal identities for lineage/freshness bookkeeping while keeping those indexed keys as compatibility views.

- For-Each pointer syntax
  - Allowed forms: `steps.<Name>.lines` or `steps.<Name>.json[.<dot.path>]`.
  - The referenced value must resolve to an array; otherwise the step fails with exit 2 and error context.
  - Dot-paths do not support wildcards or advanced expressions.

<a id="planned-reusable-call-contract-boundary-v24-docs-v25-execution"></a>

## Reusable-Call Source And Boundary Contract (v2.5 and later)

- Path taxonomy
  - Workflow-source-relative paths:
    - `imports`
    - nested import targets
    - `asset_file`
    - `asset_depends_on`
  - Workspace-relative runtime paths:
    - `input_file`
    - `depends_on`
    - `output_file`
    - `expected_outputs.path`
    - `output_bundle.path`
    - `consume_bundle.path`
    - deterministic `relpath` outputs and authored `state/*` / `artifacts/*` paths
  - `call` does not reinterpret authored workspace-relative paths; it only introduces call-scoped identities for state, lineage, freshness, and logs.

- Boundary semantics
  - Current admitted calls remain within the evaluated run and checked
    definition graph. The following `steps.*`/call-frame projections describe
    the historical flat v2.5 wire contract, not current executable state.
  - Caller-visible results remain on the outer step at `steps.<CallStep>.artifacts.<output-name>`.
  - Only declared callee `outputs` cross back into the caller.
  - Imported workflow `providers`, `artifacts`, and `context` defaults remain private to the callee unless a future contract explicitly binds or exports them.
  - The first tranche requires caller/callee same-version execution to avoid mixed-version lowering and state semantics.

- Accepted-risk constraint
  - Reusable workflows may still include `command` and `provider` steps.
  - The first tranche does not claim sandboxing or frontend-proved isolation of child-process filesystem effects.
  - Every DSL-managed reusable-workflow write root that must remain distinct across invocations is expected to be surfaced as a typed `relpath` workflow input and bound explicitly by each call site.
  - Call sites are expected to bind distinct per-invocation values whenever repeated or concurrent calls could otherwise alias the same managed paths.

## Workflow Schema (Top-Level)

```yaml
version: string                 # Workflow DSL version (e.g., "1.1"); independent of state schema_version
name: string                    # Human-friendly name
strict_flow: boolean            # Default: true; non-zero exit halts unless on.failure.goto present
context: { [key: string]: any } # Optional key/value map available via ${context.*}
max_transitions: integer        # v1.8+ optional workflow-level cycle budget (> 0)
inputs: { [name: string]: WorkflowInput }   # v2.1+ workflow-boundary typed inputs
outputs: { [name: string]: WorkflowOutput } # v2.1+ workflow-boundary typed outputs
imports: { [alias: string]: string }        # v2.5 reusable workflow aliases (workflow-source-relative)

# v1.2+: canonical artifact contracts for publish/consume dataflow
artifacts:                      # Optional
  <artifact-name>:
    kind: relpath|scalar        # Optional, default relpath
    type: string                # enum|integer|float|bool|string|relpath
    pointer: string             # Required for kind=relpath; forbidden for kind=scalar
    allowed: string[]           # enum only
    under: string               # kind=relpath only (optional)
    must_exist_target: boolean  # kind=relpath only (optional)

# Provider templates available to steps
providers:                      # Optional
  <provider-name>:
    command: string[]           # May include ${PROMPT} in argv mode
    input_mode: argv|stdin      # Default: argv
    defaults: { [key: string]: any }
    session_support:            # v2.10+ optional provider-session command variants
      metadata_mode: string
      fresh_command: string[]
      resume_command: string[]  # Optional unless a resume-capable step uses this provider

# Directory configuration (all paths relative to WORKSPACE)
inbox_dir: string               # Default: "inbox"
processed_dir: string           # Default: "processed" (must be under WORKSPACE)
failed_dir: string              # Default: "failed"   (must be under WORKSPACE)
task_extension: string          # Default: ".task"

steps: Step[]                   # See Step Schema
```

Path safety: Absolute paths and any path containing `..` are rejected; symlinks must resolve within WORKSPACE (see `security.md`).

### Control Flow Defaults (MVP)
- `strict_flow: true` means any non-zero exit halts the run unless an `on.failure.goto` is defined for that step.
- `_end` is a reserved `goto` target that terminates the run successfully.
- Precedence: `on` handlers on the step (if present) are evaluated first; if none apply, `strict_flow` and the CLI `--on-error` setting govern whether to stop or continue.

## Ordinary provider and agent results

A callable Provider or Agent accepts a string literal or an applied prompt.
A literal such as `(providers.codex "Summarize the change.")` selects
[terminal text](providers.md#ordinary-text-delivery). For a named prompt,
the declaration chooses delivery in both `(worker (brief))` and
`(provider-result worker :prompt (brief))`. With
`(defprompt brief (:fills) "Summarize the change.")` the result is the exact
assistant text as `String`. Write `-> String` before the template for a
checked JSON string, `-> Value` for opaque JSON or another admitted explicit
result for its checked contract. A prompt extern in the long form requires
both `:inputs` and `:returns`. A named application owns its fills and return
declaration. Adding `:returns` there fails with
`prompt_return_redeclaration_forbidden`.

The actual prompt retains this choice through imports, aliases, specialization,
forwarding and `std/ask`. A `Prompt[String]` parameter can receive either
string mode. The expected type of a function or workflow supplies no arrow.
Text accepts ordinary composed delivery. An output slot fails with
`provider_text_output_slot_unsupported`. Phased or two-turn delivery and
materialization options on otherwise eligible calls fail with
`provider_text_delivery_unsupported`. A `provider-bundle-path` projection
requires a proven bundle-producing origin even through aliases and specialized
parameters. Text fails with `provider_bundle_path_source_invalid`.
See [the checked representation](../docs/design/workflow_lisp_evaluated_execution.md)
and [adapter limits](providers.md#ordinary-text-delivery).

A quoted slash line is prompt data. A bare direct command uses
[its own route](#native-provider-command-syntax). The periodic checker,
observer reviewer, managed work and host questions have separate rules below.
The `when-ready` literal supplies a fill to a checked Boolean prompt.
Command returns and path-mode `run-ref`'s default `Value` keep their own rules.

<a id="evaluated-command-authoring-targets-235240"></a>

## Evaluated Command Authoring (Target 2.41)

`command-result` requires `:returns`. When both `:argv` and `:adapter` are absent,
the named external-tool binding supplies its complete literal `stable_command`.
Explicit `:argv ()`, a missing binding or implicit certified-adapter mode refuse.
Additional or dynamic arguments require explicit argv; required tool argument
counts are not inferred. Absent `:inputs`, empty `:inputs ()` and populated
inputs retain distinct document modes. Typechecking resolves argv before typed
export and closed construction. Typed imports require concrete operands and
retain producer-owned bindings; malformed imports cannot acquire ambient argv.

Command manifests support a flat map or an envelope with exactly `$schema`,
`shared_closure` and `commands`. The string schema is
`workflow-command-boundaries.v1`; unknown schema strings refuse. Object-valued
flat rows with those names remain valid. Each envelope row receives shared plus
local closure paths; omitted or empty local arrays add nothing, while `null`
refuses. All supplied rows, including unused and certified rows, are validated.
Flat-map missing closures remain undeclared and refuse under C1. Raw
configuration capture and runtime/persisted binding schemas are unchanged.
The [command boundary contract](../docs/design/workflow_command_adapter_contract.md)
owns the complete grammar and canonicalization rules.

## Evaluated Durable Host Input (Target 2.40)

Since 2.40 the evaluated profile admits one serial `request_input` effect. Earlier targets
continue refusing evaluated host-input execution; the target-2.32 `HumanReply`
format above remains historical. Import the ordinary generic union from `std/host`:

```lisp
(import std/host :only (HostReply))
(defenum Approval APPROVED DENIED)
(defproc approval ((question String)) -> HostReply[Approval]
  (request-input question :returns Approval :timeout-sec 86400))
```

`request-input` requires a question. `:returns AnswerType` is required for raw
`String` expressions and prompts without an explicitly declared answer contract.
A direct, fully applied typed `defprompt` supplies its declared answer type when
`:returns` is omitted. Inference retains the canonical declaring owner through
aliases, specialization and typed imports. At an authored imported-prompt call,
the answer type, including its generic head and nested type arguments, must be
available through normal caller imports. Inference does not expose private types
or rebind them to caller-local names. Typed producer capsules retain their own
type environment. An explicit `:returns` must agree with the prompt contract.
Implicit/default prompt returns do not permit inference. Optional `:timeout-sec` and `:show` occur
at most once. Rendering uses the ordinary typed
fills and content-bound `:doc` reads, then adds the answer contract without
provider output-file instructions. Prompt applications at this position do
not introduce general runtime prompt values.

The answer type is `String`, an enum, or a closed union whose complete
instantiated payload meets the existing structured transport rules. `Any`,
open unions, unresolved generics, handles, procedure references and closures
are refused. The host submits the JSON encoding of the answer, not a reply
wrapper. The returned ordinary union is:

```lisp
(defunion HostReply :forall (A)
  (ANSWERED (value A) (by String))
  (CANCELLED (by String))
  (EXPIRED))
```

`:timeout-sec` is an expression yielding an exact positive integer; booleans,
floats, zero, negative values and non-finite resulting deadlines are refused.
Omission means no deadline. `:show (path-expression ...)` is an ordered syntactic
list of typed `relpath` expressions, not strings or JSON objects. Empty `:show ()`
means no evidence. Initial snapshots require regular readable files under the
ordinary safe workspace rules; the path type alone does not distinguish files
from directories.

The subject-free inferred effect is `(host-input)`. As at 2.39, omitted procedure
restrictions infer effects; explicit `:effects ((host-input))` permits the
request and `:effects ()` refuses it directly or transitively. Defining-module
target rules remain in force for imports. Target 2.41 preserves the previously
admitted 2.39 procedure and phased-provider contracts.

One run has at most one outstanding request. Serial procedure/workflow calls
and loop visits may ask sequential questions. Pure functions, transitive
`par-map` workers and every child program invoked through `run-ref`, including
confined children, refuse host input. Child admission refuses before child
creation or launch. The checked-program validator independently enforces these
bounds; same-memo calls do not create child suspension coordinators.

The checked node carries `class: request_input`, its assigned site, question
or typed prompt operands, optional timeout, ordered show operands, and full
closed answer/reply descriptors. The [state contract](state.md#evaluated-durable-host-input-target-240)
owns durable lifecycle and typed replay; [CLI](cli.md#evaluated-host-input-target-240)
owns settlement. Native Python `ask` emits this same effect.

<a id="one-call-observation-target-240"></a>

## Observation of sequential work (target 2.40)

`(with-observer (AGENT :every "5m" :max 4) PROMPT SOURCE)` evaluates a direct sequence of
independent provider calls and commands returning `String` alongside one continuing
reviewer. `AGENT` is allocated before the group. Use an explicitly declared checked
`PROMPT` in both spellings. A callable string literal or omitted arrow
in the reviewer position fails with `observer_result_mode`. The result has `value` (the saved source result) and `reviews` (ordered
validated replies). Explicit wiring is `(parallel ((work SOURCE) (reviews
(watch (ctx work) :every "5m" :max 4 (AGENT PROMPT :context ctx)))) JOIN)`.
`JOIN` is pure. Both spellings lower to the same checked locally versioned
`par-group` shape, version 1. Existing lexical call names retain precedence.

The source is a direct sequential spine with at least one provider or command
effect and a pure local return; `let*` may bind intermediate results. Provider
sources require unmodified built-in metered Codex or Pi profiles. They can use
ordinary composed checked delivery, supported Codex text or a [native command](#native-provider-command-syntax)
supported by the selected profile. The reviewer contains one direct agent turn.
A native command in the reviewer position fails with `observer_slash_command`.
One source clock, reviewer session, evidence cursor and visit cap span all source effects
and attempts. Attempt starts, outcomes and superseded attempts are explicit;
late progress from an older attempt is tagged stale. Ordinary retry policy
applies: eligible provider failures may retry within the invocation budget,
while a command failure is retried through resume.

Effects hidden in helper procedures, effectful branches or loops, agent sources,
nested groups, host input, child runs, multiple watchers and independent
heterogeneous fan-out refuse. Explicit `--chat` refuses observation during [preflight](cli.md#sequential-observation),
including `run --dry-run`. `Observation`
is lexical and nonportable. It cannot escape through a result or storage.

`:every` is a positive literal integer duration in `ms`, `s`, `m` or `h`;
`:max` is a positive literal visit cap. The coordinator owns a monotonic clock,
freezes bounded new evidence before dispatch and coalesces ticks while busy.
Idle ticks and source starts alone produce no calls; progress, outcomes and
retry supersession qualify as changes, including omitted activity. Reserve the last visit for completion; `:max 1`
is completion-only. A fast source gets one final review. Source success closes
the scope durably only after the full expression returns, before final dispatch.
The close retains every source effect dependency even for a pure constant result. A source failure starts no success
visit. Reviewer failure lets the source finish, preserves its saved result and
fails the join. A failed visit is not an empty finding. Completed interim
reviews remain provisional until the group joins.

The first source and reviewer provider timeouts must be positive and are checked
before source dispatch; subsequent data-dependent policies are checked when reached.
Unspecified provider timeouts default to 600 seconds. Interim visits require capacity
for two overlapping provider calls; completion-only needs one. Every attempt
uses ordinary metering and spend-stop rules. The coordinator drains workers on
failure or interrupt. Public launch and dry-run disclose the sharing boundary;
see [CLI](cli.md#one-call-observation), [providers](providers.md#scoped-observation-adapter)
and [state](state.md#observation-journal).

## Scoped leads and named concurrent work (target 2.40)

`(with-lead AGENT BODY)` resolves a lexical `Agent` binding and evaluates
`BODY` with that agent at the front of the question route. Helper invocations
inherit the caller's route. Each nested scope restores the previous route when
its body ends and returns the body's value. The checked `lead-scope` retains the
agent operand, its provider origins and stable sites for responder and operator
turns.

Version 1 observation requires its own scope outside `with-lead`, including
when reached through a helper. A workflow may use observation and scoped leads
in separate sequential expressions. Managed provider calls under a lead,
including sequential calls reached through helpers, require a checked result
and accept omitted or explicit `:delivery :composed`. Text also refuses on an
allocation shared with managed work, including through an alias or across scopes. The checker refuses `:two-turn`, `:phased` and native
slash commands on those managed provider calls. See the separate
[periodic checker position](#checked-timing-forms-target-240).

`(parallel ((NAME [:workspace PATH] BODY) ...) JOIN)` evaluates ordered named
branches. A branch body can include sequential work, helper invocations and
nested named groups. Workspaces are pure String or path expressions in the
enclosing environment. Each of multiple writing branches requires its own
workspace. A single writing branch may inherit the enclosing root. Workspace
paths and pinned agent directories must satisfy the parallel workspace and
exclusive ownership checks.

Only the pure join sees the branch result bindings. Agents cannot leave a
branch or lead scope in its result. Concurrent live work rejects child runs,
phased and legacy interactive delivery, unmediated session appends and durable
host input, including through helpers. Checked agent turns use exclusive
allocation ownership. Parallel map items can allocate their own agents for live
work and cannot capture a shared agent.

`(expose CALL)` in a named branch grants the nearest lead steering access to one
direct provider or agent call for the life of that attempt. Exposure is a
property of the checked call site. It produces the call's ordinary result.
Named branches lower to `par-group` version 2. Both observation spellings use
version 1. Lexically available callables take precedence over these forms.
Entering a named group infers the subject-free effect `(live-parallel)`.
Procedures that declare their effects can list it alongside the effects of
their branch bodies.

## Checked timing forms (target 2.40)

The compiler and artifact reader check the forms below. Use a dedicated
tool-free Pi Agent for readiness decisions and periodic String prompts.
A skill checker uses its own Codex Agent. Plain steering requires a
managed Codex destination. Skill steering is unavailable.

In both forms DURATION is a literal string containing a positive integer
and `ms`, `s`, `m` or `h`. N is a positive integer literal. Both the
interval in milliseconds and N must fit a signed 64-bit integer. Timing
prompts require a declared result and cannot use document or output slots.
Dry runs show sites and per-activation limits. Plan cards refuse both
forms, including through helpers. See [timing design](../docs/design/live_workflow_timing.md)
and [compiler expansion rules](../docs/design/workflow_lisp_frontend_specification.md#target-239-source-admission).

Import `when-ready` from `std/timing`. In
`(when-ready (REVIEWER PROMPT :show (PATH ...) :every DURATION :max N) BODY)`,
REVIEWER names an exclusive Agent. A string literal supplies a text fill
to the library's Boolean prompt. A named prompt must declare `-> Bool`.
Evidence operands are typed relative paths. The compiler binds the reviewer,
fills and paths once in order. The checked loop has a single predicate and
a conditional. Only the positive arm evaluates BODY, returning its ordinary
loop-projectable type even when its value is false. The negative arm continues
with constant state. Exhaustion fails. The reader checks the success body
digest, lexical inputs, result and transfers, including inside helpers.
The writer checks immediately and parks after a negative or missing
observation when checks remain. A positive decision is a dependency of
every effect inside BODY and of the returned value. A caller discarding
that value still waits for BODY to finish. See the
[timing journal](state.md#elapsed-deadline-records).

Import `VisitOutcome` from `std/timing` for periodic work. A version 2
`parallel` branch can contain
`(every (CTX SOURCE) :interval DURATION :max N VISIT)`. SOURCE is a distinct
non-timer sibling. Omit `:workspace` on the timer branch. A visit can
sequence direct Agent calls with
`:context CTX` and end in a String checker turn or `(steer SOURCE TEXT)`.
The text is a literal or the last checked String result. Steering requires
a direct provider or Agent source and binds its exact site. Compound
sources permit observation. The visit returns String locally. The pure join
sees `List[std/timing/VisitOutcome]`, carrying ordinal, slot and the checked
outcome union. The reader verifies sibling identity, monitor ownership and
the visit and action sites. The context is confined to the visit's monitor
arguments.

Only the final action of a visit can request a native command.
`(CHECKER /skill:name [ARG])` starts a separate read-only Agent turn and
returns its exact String reply. The checker has its own allocation in
the invocation workspace. A fixed skill call needs no monitor.
`(steer SOURCE /skill:name [ARG])` requires independent native steering
support for the exact attempt. Both forms accept an optional String
argument. For steering, use a literal or the last checked String monitor
result. In each form an authored bare token selects the command. Neither
generated text nor a quoted string can select it.
Reject unsupported modes before dispatch. See the
[profile and delivery rules](providers.md#managed-restricted-turns-target-240).

The first slot falls one interval after the source branch enters. Slots
remain fixed across source retries. Skip missed slots, overlapping visits,
unavailable provider capacity and steering slots without an open target.
Each durable start consumes one visit, including failed or cancelled work.
The writer freezes the bounded observation and, for steering, the exact
native target before starting the reviewer. A changed target expires the
action. The join receives one record per started visit in ordinal order.
`COMPLETED` carries the checker's text. `ACKNOWLEDGED` records acceptance
of the steering input. `EXPIRED`, `FAILED` with a code, and `CANCELLED`
record the remaining outcomes. Closing the source revokes future visits
and cancels active reviews. A late validated turn can remain in the Agent's
history without authorizing an action. Unknown delivery or uncertain
native history blocks the join. See the [journal](state.md#elapsed-deadline-records).

Both forms require positive literal integer caps and positive literal
durations in `ms`, `s`, `m` or `h` within signed 64-bit milliseconds.
Timing roles require dedicated Agents and inline checked prompts without
document reads or output slots. Snapshot, deadline, visit and action sites
are control metadata. The effect table continues to list actual performs.
