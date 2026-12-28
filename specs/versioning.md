# Versioning and Migration (Normative)

## Executable support and historical version gates

Package releases are tagged `vMAJOR.MINOR.PATCH`. A release that retires an
executable target increments the minor version, and the last release that
executes that target stays tagged (`v0.1.0` executes targets 2.14 through 2.37,
including the flat runtime through 2.34). The `v0.2.1` compiler admitted
2.35 through 2.40 with the features available in that release. It cannot
continue later 2.40 features such as named parallel groups. Use the
[recovery table](#targets-and-identity) to choose a build for a saved run.

The local package `0.5.0` admits only **2.41** in every module of a source
graph, for compilation, `run`, dry-run, imports and typed imports, `run-ref`
children, the Python frontend, REPL and LSP analysis. A 2.35–2.40 header refuses
with the existing codes (`workflow_execution_target_retired` for an executable
entry, `target_dsl_unsupported` elsewhere) and a message naming the guide's
migration section and the [matching recovery tag](#targets-and-identity). Lower headers refuse as before.
Mixed ranges below describe earlier compiler gates. The owner-selected
2026-10-13 retirement cutoff follows the CLI support boundary; the
[closeout](../docs/reports/2026-10-13-best-of-n-and-executor-retirement-closeout.md)
records implementation and delivery status.
The evaluated profile retains the 2.35/2.36 base, the registered bounded
2.37 surface, the bounded 2.38 command-only confined run-ref and agent-sessions
surfaces, the 2.39 procedure authoring and bounded phased-provider contracts,
and target-2.40 serial typed host input
with their existing limits. Target 2.41 adds [ordinary result modes](#target-241-ordinary-results-and-operator-turns). The
[CLI support boundary](cli.md#executable-support-boundary) owns refusal
codes/exits and precedence. Old entry builds/runs/dry-runs refuse before
publication; old-profile resume/restart/repair/invalidation refuse without
mutation. No old-to-evaluated representation/profile conversion is provided.

The additions and stability receipts through 2.34 below describe historical
language/artifact semantics, not continued flat execution or recovery in the
new package. Typed imports and parser/REPL/LSP analysis require a source graph
whose every module declares 2.41. Shared services retain current consumers. Trials/SDK, ES/research trial execution, workflow watchdog,
flat `explain`/IR APIs and `prompt run`/`import` execution are retired without
ports; native compiler-free `prompt resume [--in-place]` and historical readers
remain separate. Original run data stays unchanged. Recovery is promised only
for families demonstrated under an exact retained complete release/environment
([policy](../docs/design/workflow_lisp_executor_retirement.md#7-recovery-policy-and-one-deletion-gate));
no new package version or universal recovery guarantee is inferred.

The historical source-floor migration changed package support without a new DSL target
or state schema. Maintained stdlib source now uses 2.41. Changing imported
stdlib bytes is an explicit source migration: preserve behavior and lineage,
but do not claim old source fingerprints, compiler-runtime identity or
cross-package resume. Unchanged current artifacts keep their existing checked
read/recovery contract; old source graphs are not silently rebuilt, retargeted
or backfilled. Unsupported historical recovery uses a qualified pinned release.
Historical feature tables below record their original introductions, not
continued source admission. The [source-floor contract](../docs/design/workflow_lisp_executor_retirement.md#source-floor-235)
owns the finite retained-reader boundary; its implementation plan owns status.

**Additive frontend authoring deduplication.**

The [frontend](../docs/design/workflow_lisp_frontend_specification.md),
[command](../docs/design/workflow_command_adapter_contract.md) and
[host-input](../docs/design/workflow_lisp_durable_host_input.md) contracts admit
source normalization at 2.41. Omitted external-tool
argv is resolved from its binding, and an explicit shared-closure manifest is
expanded to concrete per-command declarations. Since 2.40, a directly applied
prompt with a declared answer contract can supply omitted host-input `:returns`.
This scoped additive extension introduces no target, state schema, runtime
protocol or reinterpretation of existing explicit forms. Typed imported owners
retain concrete operands, canonical types and their original admission rules.
It grants no cross-build or cross-package resume compatibility. The
[implementation plan](../docs/plans/2026-10-26-frontend-deduplication-plan.md)
and [verification report](../docs/reports/2026-10-26-frontend-deduplication-verification.md)
own delivery status and captured evidence.

- Tracks
  - DSL version: governs available fields and validation behavior.
  - State schema version: `schema_version` stored in `state.json`.

- ML-0 contract pivot (provider attempts)
  - Provider attempt recovery changes from exactly-once quarantine to
    at-least-once discard-and-rerun without changing the DSL version or state
    schema version. This applies uniformly to ordinary, session, phased, and
    exact-scope adjudication recovery.
  - The normative contract was accepted before its runtime tranches. ML-1,
    ML-2, and ML-4 are now historical complete, so the at-least-once runtime
    contract is implemented across the named provider families and exact-scope
    adjudication recovery. This closure does not select a successor phase.
  - Compatible completed-result reuse, managed jobs, declared resource
    transitions, source/checkpoint guards, lineage, and atomic publication
    remain unchanged.
  - The provider-isolation transfer journal remains unchanged. Its separately
    owner-gated ML-3 simplification is deferred and no security surface is
    selected by this pivot.

- v1.1 baseline
  - Core DSL: steps with provider/command/wait_for, conditionals, for_each.
  - No dependency injection.

- v1.1.1 additions (dependency injection)
  - `depends_on.inject`: shorthand `true` or object form `{ mode, instruction?, position? }`.
  - Validation is strict: workflows using injection MUST set `version: "1.1.1"` or any later supported DSL version.
  - Migration from 1.1 to 1.1.1
    - Before: duplicate file lists in prompt and depends_on.
    - After: declare files once in `depends_on`; orchestrator injects into the prompt.
    - Benefits: DRY, glob support, maintainability, generic prompts.

- v1.2 additions (artifact dataflow contracts)
  - Top-level `artifacts` registry with `kind: relpath|scalar` contracts.
    - `relpath` (default) retains canonical pointer-file materialization.
    - `scalar` supports typed values (`enum|integer|float|bool`) without pointer-file indirection.
  - Step-level `publishes` and `consumes` for producer/consumer linkage.
  - Provider prompt convenience controls for consume dataflow:
    - `inject_consumes` (default true)
    - `consumes_injection_position` (`prepend|append`, default `prepend`)
    - `prompt_consumes` (optional subset of consumes to inject into prompt)
  - Runtime enforcement:
    - publication ledger in state (`artifact_versions`)
    - consume preflight (`latest_successful`) with optional freshness (`since_last_consume`)
    - deterministic contract failures (`exit_code: 2`, `error.type: "contract_violation"`).

- v1.3 additions (JSON-bundled deterministic I/O)
  - Step-level `output_bundle` allows one JSON file to publish multiple deterministic artifacts with typed validation.
  - Step-level `consume_bundle` writes resolved consumes into one JSON file after consume preflight.
  - `publishes.from` may reference either `expected_outputs.name` or `output_bundle.fields[*].name`.
  - Existing v1.2 behavior remains valid; relpath consume pointer materialization still applies in v1.3.
  - Recommended workflow policy:
    - Heavy execution/fix steps: keep flexible (`output_capture: text|lines`), minimal deterministic outputs.
    - Assessment/review/gate steps: keep strict (`output_capture: json`, `allow_parse_error: false`), publish decision artifacts.
    - Control flow should branch on strict published artifacts, not raw prose logs.

- v1.4 additions (read-only consume pointer semantics)
  - Relpath consume preflight no longer mutates registry pointer files.
  - Consumed values continue to resolve through runtime state (`_resolved_consumes`) and optional `consume_bundle`.
  - Backward compatibility: v1.2/v1.3 workflows retain legacy pointer-materialization consume behavior.
  - Migration recommendation for command steps: read consumed artifact values from `consume_bundle` JSON rather than relying on consume-time pointer rewrites.

- v1.5 additions (first-class gates)
  - Step-level `assert` becomes a first-class execution form.
  - `assert` reuses the legacy `equals|exists|not_exists` condition surface and is exclusive with `provider|command|wait_for|for_each`.
  - False assertions fail with `exit_code: 3` and `error.type: "assert_failed"`.
  - Assertion failure remains observable to normal `on.failure.goto` routing.

- v1.6 additions (typed predicates and normalized outcomes)
  - `when` and `assert` accept typed predicates:
    - `artifact_bool`
    - `compare` with `eq|ne|lt|lte|gt|gte`
    - `all_of|any_of|not`
  - Typed predicates use structured `ref:` operands and do not reuse legacy `${...}` string interpolation.
  - Initial structured refs are limited to `root.steps.<Step>...` and reject bare `steps.`, `self.`, `parent.`, and untyped `context.*`.
  - Step results gain normalized `outcome.{status,phase,class,retryable}` fields for observable results.
  - This tranche remains on state schema `1.1.1`; the added `outcome` object is an additive field under existing step results.

- v1.7 additions (scalar bookkeeping runtime primitive)
  - Step-level `set_scalar` emits one declared scalar artifact as a local step result without shelling out.
  - Step-level `increment_scalar` reads the latest published version of the same declared scalar artifact, adds a numeric literal, and emits the updated local step artifact.
  - Both forms are exclusive with `provider|command|wait_for|assert|for_each`.
  - Publication still happens only through `publishes.from`; scalar bookkeeping does not mutate the top-level artifact ledger directly.
  - This tranche remains on state schema `1.1.1`; local scalar artifacts reuse the existing `steps.<Step>.artifacts` and `artifact_versions` surfaces.

- v1.8 additions (cycle guards)
  - Workflow-level `max_transitions` bounds routed transfers between settled top-level steps.
  - Step-level `max_visits` bounds top-level non-skipped step entries after `when` evaluation.
  - Guard failures use `error.type: "cycle_guard_exceeded"` and fail the target step in pre-execution state.
  - Guard failures stop the run even when the guarded step declares `on.failure.goto` and even when CLI `--on-error continue` is set.
  - `transition_count` and `step_visits` persist under state schema `1.1.1`; skipped steps do not consume visit budget and internal retries do not consume extra visits.
  - The first tranche rejects nested/`for_each` `max_visits` usage until stable internal IDs land.

- v2.0 additions (scoped refs and stable internal step ids)
  - Steps may declare an authored stable `id` distinct from display `name`.
  - The loader assigns internal `step_id` values to every step; authored ids stabilize those values across sibling insertion, while compiler-generated ids are only checksum-stable.
  - Typed predicates extend structured refs to `self.steps.<Step>...` and `parent.steps.<Step>...`.
  - State schema moves to `schema_version: "2.0"` and persists `step_id` on step/current-step records.
  - Artifact lineage/freshness bookkeeping moves to qualified internal identities, including per-iteration `for_each` producer/consumer keys.
  - Resume from pre-v2.0 state is rejected unless a future tranche ships an explicit upgrader.

- v2.1 additions (workflow signatures)
  - Top-level `inputs` and `outputs` declare typed workflow-boundary contracts without pointer-file semantics.
  - CLI `run` supports `--input name=value` and `--input-file <json>` binding for top-level workflow inputs.
  - Successful binding is exposed inside the workflow through `${inputs.<name>}` and typed `ref: inputs.<name>`.
  - Successful workflow completion may export `workflow_outputs` by validating each declared `outputs.<name>.from` binding against the same typed contract family.
  - This tranche remains on state schema `2.0`; `bound_inputs` and `workflow_outputs` are additive top-level state fields.

- v2.2 additions (structured `if/else`)
  - Top-level steps may use structured `if` / `then` / `else` instead of raw `goto` diamonds.
  - `if` reuses the existing condition surface (`equals|exists|not_exists` or typed predicates).
  - `then` and `else` accept either a bare `Step[]` list or an object with:
    - optional stable `id`
    - required `steps`
    - required `outputs` for this tranche when statement outputs are exposed downstream
  - Branch-local steps are not addressable from the root workflow scope; downstream refs must target the statement node itself.
  - Branch outputs are materialized onto the statement node and become available at `root.steps.<Statement>.artifacts.<name>`.
  - The loader lowers the authored statement into stable branch markers, lowered branch-body steps, and a join node whose `step_id` derives from the authored statement/branch ancestry.
  - The first tranche is conservative:
    - only top-level structured `if/else` is accepted
    - `goto` / `_end` routing inside branch steps is rejected
    - state schema remains `2.0`; lowered-node metadata is additive under existing step results

- v2.3 additions (structured finalization)
  - Workflows may declare a top-level `finally` block as either `Step[]` or `{ id?, steps: Step[] }`.
  - Finalization steps are lowered into stable top-level execution nodes under `finally.<StepName>` presentation keys and `root.finally.<block-id-or-finally>.*` durable ancestry.
  - Finalization runs once after the workflow body settles on either success or failure.
  - Resume restarts from the first unfinished finalization step instead of replaying completed cleanup.
  - When the workflow body succeeds and finalization fails, the run fails with `error.type: "finalization_failed"`.
  - When the workflow body already failed and finalization also fails, the original body failure remains primary and the finalization failure is recorded as secondary diagnostic state under `finalization.failure`.
  - Workflow `outputs` remain withheld until finalization succeeds and are suppressed on finalization failure.
  - This tranche remains on state schema `2.0`; `finalization` bookkeeping and lowered cleanup-step metadata are additive top-level fields.

- v2.4 contract boundary (reusable-call docs lock; not executable by itself)
  - Reserves the future reusable-workflow path taxonomy before runtime support lands:
    - workflow-source-relative `imports`, nested imports, `asset_file`, and `asset_depends_on`
    - workspace-relative runtime paths unchanged for `input_file`, `depends_on`, `output_file`, deterministic relpath outputs, and bundle paths
  - Locks the first `call` tranche as inline and non-isolating.
  - Requires reusable workflows to surface DSL-managed write roots as typed `relpath` inputs and requires call sites to bind distinct values where multiple invocations could alias the same managed paths.
  - Locks the first-tranche same-version caller/callee rule and callee-private `providers` / `artifacts` / `context` defaults.
  - Schedules a state-schema bump for Task 11 because the current bare artifact-name ledger cannot represent call-scoped internal lineage and freshness safely.
  - Current loader/runtime support still stops at the implemented v2.3 surface; `v2.4` is a contract boundary, not an already-executable workflow version.

- v2.5 additions (imports + `call`)
  - Top-level `imports` plus step-level `call` / typed `with:` binding.
  - Only declared callee outputs cross the boundary and materialize on the outer call step.
  - State schema moves to `schema_version: "2.1"` with persisted `call_frames`, deferred export state, and preserved internal provenance for exported outputs.
  - Callee-private artifact lineage and freshness stay inside the call-frame-local nested state rather than the caller-global ledgers.

- v2.6 additions (structured `match`)
  - Top-level steps may use structured `match` over a typed enum ref.
  - `match.cases` must cover every allowed enum value on the selected artifact or input.
  - Cases reuse the same block/output pattern as v2.2 `if/else`: `Step[]` or `{ id?, steps, outputs }`.
  - Case-local steps stay scoped to the selected case; downstream refs target the statement node outputs.
  - This tranche remains on state schema `2.0`; lowered case markers/join metadata are additive `steps.*` payload fields.

- v2.7 additions (post-test `repeat_until`)
  - Top-level steps may use structured `repeat_until` with `{ id?, outputs, condition, max_iterations, steps }`.
  - Iteration `0` always executes once; `condition` is evaluated only after each completed iteration.
  - `condition` reads loop-frame outputs through `self.outputs.<name>` and must not read inner multi-visit body steps directly.
  - Loop-frame outputs materialize on the authored step itself, so downstream refs target `root.steps.<Statement>.artifacts.<name>`.
  - Resume persists `repeat_until` iteration bookkeeping (`current_iteration`, `completed_iterations`, `condition_evaluated_for_iteration`, `last_condition_result`) under state schema `2.1`.
  - First tranche remains conservative: body steps reject `goto`, nested `for_each`, and nested `repeat_until`.
  - Direct nested `call`, `match`, and `if/else` bodies are allowed and lower into loop-local executable nodes that keep body-local structured refs on `self.steps.*` and outer lexical refs on `parent.steps.*`.

- v2.8 additions (score-aware gates)
  - Typed predicates also accept `score: { ref, gt?, gte?, lt?, lte? }` for benchmark-style threshold and band checks.
  - `score` remains predicate sugar over numeric typed refs; it does not add a separate routing or decision surface.
  - `score` requires a numeric structured ref, at least one bound, and rejects mixed `gt`+`gte` or `lt`+`lte` declarations.

- v2.9 additions (authoring linting and normalization)
  - CLI dry-run and report surfaces may emit advisory lint warnings without turning them into validation failures.
  - Initial warnings cover shell gates that should become `assert`, stringly `when.equals` routing that should become typed predicates, raw `goto` diamonds that should become structured control, and imported/exported output-name collisions.
  - Advisory lint also warns when top-level workflow-boundary `inputs` or `outputs` redundantly declare `kind: relpath` together with `type: relpath`; prefer `type: relpath` alone on workflow boundaries.
  - This warning is intentionally scoped away from top-level `artifacts`, `expected_outputs`, and `output_bundle`, where relpath/storage semantics still rely on artifact-style contracts.
  - Warning presence does not change runtime or workflow-load exit codes in the first pass.

- v2.10 additions (provider-session resume)
  - Scalar `string` becomes a general typed scalar contract for workflow `inputs`/`outputs`, top-level scalar `artifacts`, `expected_outputs`, `output_bundle.fields`, and scalar bookkeeping.
  - `type: string` preserves exact values end-to-end; unlike the older text-backed scalar types, the runtime does not trim leading/trailing whitespace.
  - Provider steps authored directly under the root workflow `steps:` list may declare `provider_session`:
    - `mode: fresh` requires `publish_artifact`
    - `mode: resume` requires `session_id_from`
  - Provider templates may declare `session_support` with:
    - `metadata_mode`
    - `fresh_command`
    - optional `resume_command`
  - `${SESSION_ID}` is legal only inside `session_support.resume_command`, which must contain exactly one placeholder when present.
  - Fresh session handles are runtime-owned publications: the handle is materialized on `steps.<Step>.artifacts.<publish_artifact>` and appended to `artifact_versions` only after the exact visit's final step result, same-visit lineage appends, and matching `current_step` clearance are committed together.
  - Resume consumes still participate in ordinary lineage selection, but the reserved `session_id_from` consume is excluded from prompt injection and `consume_bundle`.
  - Session-enabled visits create canonical observability artifacts under `.orchestrate/runs/<run_id>/provider_sessions/`.
  - The original v2.10 release quarantined interrupted session-enabled visits.
    The ML-0 contract pivot supersedes that recovery policy with validated
    discard-and-rerun; the session schema and completed-result reuse are
    unchanged.

- v2.11 additions (adjudicated provider steps)
  - Step-level `adjudicated_provider` runs one logical artifact-producing provider step through one or more isolated candidates, scores output-valid candidates with an evaluator provider, selects the highest finite score, and promotes only the selected candidate's declared deterministic outputs.
  - `adjudicated_provider` is mutually exclusive with `provider`, `command`, `wait_for`, `assert`, scalar bookkeeping, structured control forms, and `call`.
  - Adjudicated steps must declare `expected_outputs` or `output_bundle`, must not use stdout-derived step capture surfaces, and do not populate `steps.<Step>.output`, `.lines`, or `.json` from candidate/evaluator stdout.
  - Candidate workspaces are copied from one immutable frame/step/visit baseline using `adjudicated_provider.baseline_copy.v1`; V1 supports artifact promotion only, not arbitrary source-edit patch promotion.
  - Evaluator scoring requires `evaluator.evidence_confidentiality: same_trust_boundary`, complete bounded UTF-8 score-critical evidence packets, and strict JSON evaluator output with `candidate_id`, finite `score` in `[0.0, 1.0]`, and `summary`.
  - Selected outputs are promoted through a manifest-backed transaction with preimage checks, staged replacements, rollback metadata, parent output revalidation, and publication withholding until promotion and any score-ledger mirror finalization succeed.
  - State schema remains `2.1`; adjudication state is additive under `steps.<Step>.adjudication` and run-owned sidecars under `.orchestrate/runs/<run_id>/adjudication/`, `candidates/`, and `promotions/`.
  - The adjudicated-provider executor was removed on 2026-11-12 (packages kept at git tag
    `archive/dead-executors-2026-11-11`; the whole runtime: commit `08cdd59b`). See the
    [salvage record](../docs/design/trial_and_adjudication_salvage.md).

- v2.12 additions (`repeat_until.on_exhausted`)
  - `repeat_until.on_exhausted.outputs` lets an authored loop complete with literal scalar loop-frame output overrides when the loop body succeeds but the post-test condition remains false through `max_iterations`.
  - The feature is opt-in. Existing `repeat_until` loops without `on_exhausted` retain the prior `repeat_until_iterations_exhausted` failure behavior.
  - Exhaustion overrides apply only to condition non-convergence after successful body execution and output resolution. Body-step failures, output contract failures, and predicate failures still fail the loop.
  - State schema remains `2.1`; loop-frame debug state adds `debug.structured_repeat_until.exhausted`.

- v2.16 additions (Workflow Lisp provider supervision)
  - Target DSL `2.16` installs the reserved non-shadowable prelude union
    `ProviderSteeringDirective` and accepts the `.orc`-only
    `with-live-providers` form.
  - The form permits exactly one worker, one supervisor and one observation
    edge.
  - Targets below `2.16` neither accept the form nor reserve the prelude name.
    An older module's authored type with the same name therefore retains its
    prior meaning. There is no YAML spelling.
  - The `provider_supervision.v1` executor was removed on 2026-11-11 (packages kept at git tag
    `archive/dead-executors-2026-11-11`; the whole runtime with its step-executor
    bindings: commit `08cdd59b`). The form still parses and checks; the
    closed build refuses it with `[closed_program_gap]`. See the
    [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

- v2.17 additions (Workflow Lisp provider peer groups)
  - Target DSL `2.17` reserves and accepts the `.orc`-only
    `with-live-provider-peers` form. It declares an authored-order static group
    of two through eight provider members, all-other-members messaging, and one
    pure transportable settlement.
  - Targets below `2.17` do not reserve the peer-group form, so an older
    authored binding or macro of the same name retains its prior meaning.
    There is no YAML spelling.
  - The `provider_peer_group.v1` executor and the `peer-ready`, `peer-send`,
    `peer-ack` and `peer-finish` commands were removed on 2026-11-11 (packages kept at git tag
    `archive/dead-executors-2026-11-11`; the whole runtime with its step-executor
    bindings: commit `08cdd59b`). The form still parses and checks; the
    closed build refuses it with `[closed_program_gap]`. See the
    [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

- v2.18 additions (Workflow Lisp bounded list traversal)
  - Target `2.18` adds the `(list ...)` constructor; total
    `list/head`, `list/rest`, `list/empty?`, `list/append`, and `list/length`
    operators; pure `list/map`; bounded `list/map-effect :max`; pure
    `path/join-under`; and eligible `List[T]` loop-state slots.
  - Both map surfaces are lexical binder forms rather than function values.
    `list/map-effect` erases to the existing bounded loop/call/checkpoint
    machinery and fails closed with `list_map_effect_cap_exceeded`; it adds no
    Core, Executable IR, runtime-plan, scheduling, or checkpoint node kind.
  - Collection eligibility is exactly the shared whole-list predicate
    `is_transportable_result_type(List[T])`. Unsupported list shapes fail
    closed; record/union elements, higher-order mapping, indexing, broader
    effect bodies, and unbounded traversal remain excluded.
  - `path/join-under` proves rooted lexical containment without checking
    filesystem existence; existing path-boundary contracts own later
    existence checks.
  - Pure payloads that use the new forms select
    `pure_expr_schema_version: 2`; payloads using only the older surface
    retain schema 1 byte-for-byte. State schema remains `2.1`, and targets
    below `2.18` do not reserve the new forms.

- v2.19 additions (Workflow Lisp transportable `Value`)
  - Target `2.19` reserves compiler-owned `Value` as an exact opaque transport
    contract over recursively valid strict JSON. It is distinct from
    non-transportable `Json` and from every concrete record, union, scalar,
    path, optional, list, and map contract; source compatibility is exact in
    both directions.
  - Direct results use the existing sole compiler-owned `__result__` field
    with `json_pointer: ""` and `type: value`, so the wire document is the
    value itself rather than a `{"value": ...}` envelope. Public workflow and
    artifact contracts use `kind: value`, `type: value`.
  - `Value` is valid in the shared transportable function, procedure,
    provider-result, command-result, workflow-call, public-workflow,
    record/union payload, and supported `Optional`/`List`/`Map` positions.
    There is no implicit narrower-to-`Value` or `Value`-to-narrower conversion.
  - Strict file-backed parsing rejects malformed JSON and non-standard
    non-finite constants. In-memory validation rejects non-finite floats,
    non-string object keys, cycles, and other non-JSON leaves with the first
    invalid path. `description` and `format_hint` guidance are accepted;
    `example` is rejected.
  - Classic and WCC preserve the same literal descriptor through compiled
    contracts, state, checkpoint identity, and resume. State schema remains
    `2.1`; payload shape does not specialize the contract. Targets below
    `2.19` reject the source type or descriptor, and v2.15 narrower returns
    and result guidance remain unchanged.

- v2.20 additions (Workflow Lisp prompt fragments)
  - Target `2.20` admits importable `defprompt` declarations with the closed
    `doc`, `text`, `value`, and `path` slot kinds, fully applied named fills,
    prompt-owned structured returns, and byte-stable
    `compiled_prompt_fragment_identity.v1` /
    `compiler_prompt_fragment_contract.v1` carriage.
  - Fragment snapshots remain non-authoritative schema-2.1 attempt evidence.
    Compatible completed-result reuse validates the ordinary program and
    checkpoint guards and does not execute the provider again.

- v2.21 additions (Workflow Lisp prompt output positions)
  - Target `2.21` adds exactly `(slot :path :out [PathType])`. One authored
    fill drives both POSIX path rendering and one compiler-owned required
    UTF-8 `expected_outputs` row.
  - A fragment containing `:out` uses
    `compiled_prompt_fragment_identity.v2` and
    `compiler_prompt_fragment_contract.v2`; every ordered
    `output_positions[*].expected_output` object must equal the corresponding
    provider-configuration `expected_outputs` row exactly at every compiler,
    persisted, runtime, checkpoint, and resume boundary.
  - The generated file contract may coexist with exactly one prompt-owned
    `output_bundle` or `variant_output`. Names and resolved destinations must
    be disjoint before provider launch. Prompt blocks and post-attempt
    validation use output-position-then-structured-result order, and neither
    artifact mapping enters state unless both validations pass.
  - Target-2.20 source, diagnostics, v1 carrier/identity bytes, runtime
    behavior, and compatible completed-result reuse remain unchanged.
    State schema remains `2.1`.

- v2.22 additions (Workflow Lisp prompt-attempt identity and diagnostics)
  - Direct fragment-backed `provider-result` calls require the exact
    `workflow_prompt_attempt_identity.v1` version carrier and
    `compiler_prompt_attempt_binding_plan.v1` declaration-ordered plan.
    Targets 2.20 and 2.21 omit both fields.
  - Each successfully prepared attempt publishes closed
    `workflow_prompt_fragment_snapshot.functional.v2` evidence before launch,
    separating fragment program, resolved bindings, injected dependencies,
    runtime contributions, and prepared provider policy. The exact prepared
    final-prompt and composition digests close the record without persisting
    prompt or role bytes.
  - The fixed-order comparator and the `prompt_context` JSON and Markdown
    report projections were provenance only; they read runs of the retired
    runtime and are removed (kept at the git tag `archive/retired-run-readers-2026-11-11`). `report` no longer
    has a `prompt_context` key for any target.
  - Compiled fragment identities/contracts remain v1 or v2 according to the
    existing Q1/Q2 shape. Target-2.20/2.21 compiler, runtime, checkpoint,
    provider, evidence, and completed-result reuse bytes remain unchanged.
    State schema remains `2.1`.

- v2.23 additions (Workflow Lisp phased contract delivery)
  - Target `2.23` adds the optional direct-fragment provider-call policy
    `:delivery :composed|:phased` and the phased-only non-boolean literal
    `:materialization-attempts 1..3`, defaulting to `2` only when phased
    delivery is explicit. Omitted delivery remains composed and carries
    neither key.
  - Omitted and explicit composed calls retain the ordinary route,
    attempt-identity-v1, and functional-v2 evidence. Explicit phased delivery
    requires `interactive_terminal_turn_queue.v1`, has no composed fallback,
    and requires attempt-identity-v2 plus functional-v3 evidence.
  - The phased runtime partitions one canonical composition as exact
    `T1 || T2 == C`, delivers the task once, permits bounded
    materialization-only correction in the same provider process, validates
    output positions then the structured result, and publishes one jointly
    valid candidate only after natural shutdown and one guarded state commit.
  - `provider_phased_protocol_frame.v1`,
    `provider_prompt_phase_ledger.v1`,
    `provider_phased_candidate_digest_manifest.v1`,
    `provider_phased_delivery_diagnostic.v1`, and
    `workflow_prompt_context_report.v2` are additive, content-free,
    non-authoritative evidence/report surfaces. Completed reuse does not read
    the ledger; ML-0 supersedes sticky quarantine for interrupted nonterminal
    phased visits with whole-visit discard and a fresh attempt.
  - The closed `provider_call_policy` ordering becomes `model`, `effort`,
    `delivery`, `materialization_attempts`. Only model/effort are
    provider-bound; delivery/attempts are runtime-only, and `timeout_sec`
    remains the one whole-attempt deadline outside the mapping.
  - State schema remains `2.1`. Target-2.22 and earlier source, omitted/composed
    invocation bytes, compiled Q1/Q2 identities, and completed-result reuse
    remain compatible.

- v2.24 additions (Workflow Lisp pinned child execution)
  - Target `2.24` adds the durable `run-ref` effect with exact pinned
    repository identity and two program loci: a statically selected workflow
    from the caller's already-compiled bundle, or a clone-relative committed
    `.orc` entry compiled by the ordinary full child compiler.
  - Mode 1 carries a parent-digest-bound `run_ref_bundle_capsule.v1` containing
    the reachable compiled graph and source/asset closure. The child validates,
    stages, and executes the ordinary loaded-bundle path without recompilation
    or mutable controller-source reads. Mode 2 defaults to exact `Value`, may
    declare any transportable `:returns T` refinement, and v1 admits only the
    declared deterministic effect-free environment.
  - Every existing transportable input/result shape is admitted. Each site
    returns compiler-generated `RunRefResult$<site-digest>` containing exact
    typed `value`, deterministic `WorkspaceDelta`, and `RunRefAccounting`.
    `RepositoryRevisionId` retains its exact six accepted inputs; Git tree,
    compiler/runtime, and post-setup baseline identities remain separate
    digest-bound facts.
  - `run_ref_attempt_ledger.v1` plus the parent `StepResult.run_ref` implement
    at-least-once settlement. The atomic parent state transition is the sole
    settlement point; a missing adjacent committed-ledger transition may be
    reconciled from a fully validated result, incomplete attempts are retained
    as incident evidence then exactly discarded and rerun at a fresh ordinal,
    and committed results validate and reuse.
  - `run-ref` is excluded from pure and effect-loop settlement contexts at
    2.24. The structural `trial_*` refusal family and runtime-only
    `run_ref_*` failures are closed and machine-routed. State schema remains
    `2.1`; targets through 2.23 retain their source, compiler, IR, state,
    checkpoint, and runtime bytes.

- v2.25 additions (Workflow Lisp bounded static trials)
  - Target `2.25` added one durable `trial` effect over 2–16 statically authored
    E1 `run-ref` arms with a blinded evaluator verdict, the `orchestrate trial` command and the
    `run_trial_entry` SDK. All of them were removed on 2026-11-12 (packages kept at git tag
    `archive/dead-executors-2026-11-11`; the whole runtime: commit `08cdd59b`). See the
    [salvage record](../docs/design/trial_and_adjudication_salvage.md).
  - Target 2.25 also makes one generic transport correction: recursively
    transportable records and closed unions may occur below bounded list,
    optional, and string-keyed map containers. The maximum descriptor/value
    nesting depth is 64 with root depth 0 and rejection at the first child at
    depth 65. The maximum canonical compact UTF-8 JSON value is 16,777,216
    bytes inclusive after direct-value normalization with sorted keys,
    `ensure_ascii=False`, and separators `(",", ":")`; raw bundle or file
    bytes are not the measurement surface. These are transport resource
    bounds, not security or isolation claims.
  - `trial` and the nested structural transport widening are gated at 2.25;
    earlier targets cannot opt in through Core fields or internal carriers.
    Targets through 2.24 remain byte-compatible in accepted source, compiler,
    IR, state, checkpoint, runtime, and provider behavior.
- v2.26 additions (Workflow Lisp strict Boolean control flow)
  - Target `2.26` generalizes Workflow Lisp `if` and adds `cond`. An `if`
    condition may be any expression whose final inferred type is exactly
    `Bool`; condition effects execute left to right and at most once,
    `and`/`or` short-circuit, and `not` evaluates its operand once and inverts.
    `cond` is frontend sugar for nested `if` with typed exhaustiveness: each
    clause holds exactly one condition and one result expression, an `else`
    clause is required unless a pure statically true terminal or typed variant
    facts make the final false environment unreachable, and every result
    expression has a compatible type.
  - A typed `.variant` discriminant comparison (`(= x.variant V)` /
    `(!= x.variant V)`) establishes sound branch-local union proof through the
    closed binding-identity possible-set algebra. That proof is carried into
    the existing `requires_variant` runtime guard and lexical-checkpoint resume
    descriptor; a missing guard is a compile error and every emitted guard
    fails closed under contradictory runtime or persisted state.
  - No new runtime execution form, public Core/Semantic/Executable IR envelope,
    or state family is introduced: effectful selection reuses structured `if`
    and effect-free selection uses the existing pure-projection `kind: "if"`
    payload. State schema stays `2.1`. Targets through 2.25 remain
    byte-compatible in accepted source, compiler, IR, state, checkpoint,
    runtime, and provider behavior. Subsequent target additions are specified
    below.
  - Existing `match` source remains valid; no automatic rewrite or migration is
    required.
- v2.27 additions (Workflow Lisp explicit fresh-session artifact)
  - Target `2.27` admits one optional
    `provider-result :session-artifact <bare-symbol>` only in the selected
    entry workflow at its root or sequential `let*` spine. The compiler
    synthesizes one top-level scalar String artifact and lowers the call to the
    existing fresh `provider_session` publication contract.
  - Placement, duplicate, collision, non-symbol, unsupported-template,
    imported/called-workflow, branch/loop/trial, supervision, and peer-group
    uses fail at compile time. Omission is byte-compatible transient behavior.
  - No public Core/Semantic/Executable IR or state schema changes. State schema
    remains `2.1`; targets through 2.26 keep their existing accepted source.
- v2.28 additions (Workflow Lisp whole-union prompt inputs)
  - Ordinary typed provider inputs and prompt value fills admit closed unions
    and already-transportable lists of those unions through canonical JSON.
    No new authored syntax or manual match-and-repackage step is required.
  - Compiler-owned `typed_union_projection` sources retain a normalized type
    and explicit variant-shaped reference/literal sources. Consumer resolution
    selects the discriminant before the active payload; whole values are atomic
    data. Variant-specific same-named scalar/record fields remain distinct.
  - Ordinary, fragment, and phased paths share source validation/resolution.
    Missing active data and malformed tags fail before provider invocation;
    inactive fields are not read. Existing output contracts and phase fallback
    remain authoritative. Lower targets reject the new carrier and preserve
    their prior source/lowering behavior.
  - State schema remains `2.1`; there is no new workflow execution form or result
    store.

- v2.29 additions (Workflow Lisp rich loop values)
  - Already-transportable record/union lists may be whole `loop/recur` state
    or state-record fields. The actual target and defining type environment
    govern admission and complete element descriptors throughout lowering.
  - Exhaustion permits direct state roots/fields and recursive record/variant
    packaging with renamed fields and scalar literals, using existing updated
    `continue` result construction. Normal `done` keeps its own data even when
    its variant matches the exhaustion variant. No new exhaustion evaluator,
    top-level Optional/Map state, or workflow-input widening is introduced.
  - Prior-target admission/mappings and state schema `2.1` remain unchanged.
    Whole-root state snapshots retain the anonymous `""` projection, including
    empty lists, across committed resume. Pure-only default resume without a
    prior semantic boundary retains its existing refusal.
  - The shared proof correction adds the closed `{ref, allowed}`
    alternative to `requires_variant`, with exact scoped producer/discriminant
    identity and finite activity-set proof. Ordinary guard execution, nested
    execution and restore/replay use the same bound reference. No opcode, pure
    expression schema or state schema changes; <=2.28 behavior stays unchanged.

- v2.30 additions (Workflow Lisp resolved-inline pure-call composition)
  - The development catalog admits resolved-inline pure-call normalization and
    ordered schema-3 lexical bindings. Earlier targets preserve their existing
    pipeline and payload behavior, apart from the scope corrections listed under
    "Exceptions to target stability" below. No runtime procedure interpreter is
    added.
  - Selected-hook context, strict effect/representation diagnostics, eager
    once-only evaluation and public committed-boundary resume are covered by
    Package C. Private/effectful/unrepresentable calls remain excluded. See the
    composition implementation plan for reviewed evidence and baseline limits.
  - State schema remains `2.1`.

- v2.31 additions (portable ordinary provider context)
  - Ordinary `provider-result` accepts typed `:context` input and opt-in
    `:capture-context :portable`. Capture returns `Contextual[T]` with an
    atomically published validated result/context pair. The model still writes
    `T`; fresh quoted-history binding is not native session resume.
  - The fixed inline Context schema and supported Codex exposed-event codec
    are governed by `providers.md` and `io.md`. Other transports/event kinds
    require explicit support; native/cross-provider continuation is not implied.
  - Persisted executable graphs select closed v5 exactly for reachable context
    configuration. Absent fields preserve older graph bytes. Run-state schema
    remains `2.1`; there is no additional context store.

- v2.32 additions (Workflow Lisp durable host input)
  - `(request-input question)` accepts one exact `String` question and returns
    the fixed builtin `HumanReply = ANSWERED(text String) | CANCELLED` union.
    It infers the subject-free `host-input` effect and lowers to one closed
    bundle-free `request_input` leaf with a literal or typed reference question.
    No provider, command, prompt interpolation, or per-call output descriptor
    is involved.
  - A request suspends only the aggregate root and records one root-owned
    `human_input` record. Existing nested call frames, loop cursors, visits,
    result publication, and dataflow remain the authority for later resume.
    The root accepts at most one pending or answered request. Exact answer or
    cancellation submission is durable but never resumes execution; ordinary
    `resume` validates the reached scope/node/visit and atomically consumes the
    complete reply as the normal union result.
  - The persisted executable graph selects closed v6 exactly for reachable
    request-input nodes. Older graphs retain their version and bytes. State
    schema remains `2.1`: `human_input` is an optional root field and is absent
    from unaffected historical runs. Native continuation, a second request
    store, and provider-session impersonation are not introduced.

- v2.33 additions (Workflow Lisp first-order generic unions and `std/improve`)
  - `defunion :forall (T ...)` declares a first-order generic union. Its
    applications, such as `Outcome[Int String]`, are admitted in type
    positions, `ProcRef` signatures, and `variant` constructors, and are
    instantiated to ordinary concrete union descriptors by compile-time
    specialization; no type parameter reaches executable IR, state, or
    contracts. The
    [parametric type-system design](../docs/design/workflow_lisp_parametric_type_system.md#proposed-cf-1-first-order-generic-unions)
    owns application, argument binding, identity, and diagnostics.
  - `provider-result :returns` and a `defprompt` result may name an applied
    generic union. The instantiated concrete descriptor is the provider's
    output contract, and no type parameter reaches it. Provider output that
    does not satisfy it fails at the provider boundary with
    `variant_discriminant_invalid`, `variant_required_field_missing`,
    `variant_forbidden_field_present`, or `variant_field_type_invalid`, and no
    later step runs. Below 2.33 an applied union in a `defprompt` result is
    rejected with `generic_union_requires_dsl_2_33` at the declared result
    type.
  - The inferred effects of a procedure include the effects of the imported
    procedures it calls, and of hooks declared in another module and passed
    with `proc-ref`. A declared `:effects` clause had to match that inference:
    a local wrapper that calls an imported command-backed procedure and
    declares `:effects ()` was rejected with `procedure_effect_mismatch`, which
    named the missing effect (since the one-target cut the clause is an upper
    bound and such a wrapper refuses `procedure_effect_ceiling_exceeded`). Older targets keep their earlier inference, which
    omits imported effects, so such a wrapper compiles there and the same
    module retargeted to 2.33 is rejected.
  - A procedure with no effects may construct an applied generic union over
    its own type parameters, called from its own module or imported. Its
    inlined copy carries each record and variant constructor's type, resolved
    in the defining module and specialized for the call, so the copy may build
    a type that its caller cannot name. `if` and `cond` join two applied
    unions when they have the same declaration and arguments, whether the
    types were written in the caller or in an imported module. Older targets
    resolve those constructor types in the caller, as before.
  - An effectful call may be written inside a `loop-state :like` field under
    `continue`, and a `match` subject may be an expression whose elaboration
    produces bindings, such as a `let*` or an inlined procedure with effects.
    The program returns the same value and runs the same commands, once each
    and in the same order, as the program that binds the call with `let*`
    first. Older targets keep the failure they had.
  - A call to a generic procedure that passes a hook whose declared type uses
    one of the procedure's type parameters, such as `improve`, may be written
    directly as a `match` subject, and so may the application of a typed
    prompt. In exactly these cases the typed `match` carries the typechecked
    subject; in every other case it carries the authored subject, so a program
    that compiled before these forms were admitted keeps its lowered output and
    step identities. A generic call without such a hook is accepted directly as
    a subject and bound by `let*`, and the two forms lower to different step
    identities; target 2.34 retains this distinction. Targets below 2.33 keep
    their rejection of the direct generic form with a type-dependent hook
    (`proc_ref_signature_invalid`).
  - The bundled `std/improve` module exports `Decision`, `Improvement`, and the
    value-returning review helper `improve`; the
    [composition-first design](../docs/design/workflow_lisp_composition_first.md)
    owns its contract.
  - A union variant's record-typed field may be filled from a bound name or
    field access, such as `state.current`. Older targets keep their behavior.
    Below 2.29 such a field is rejected at compile time wherever the variant is
    built. At 2.29 to 2.32 it is rejected, with
    `workflow_return_not_exportable`, only where the variant is a `loop/recur`
    result (`done` or `:on-exhausted`). At 2.33 it is accepted there too.
  - Target admission is per defining module. A module below 2.33 is rejected
    with `generic_union_requires_dsl_2_33` where its own source writes a
    generic union declaration (`defunion :forall`) or a generic union type
    application such as `Decision[F B]`. Importing a 2.33 module, calling a
    procedure defined in one, and passing such a procedure with `proc-ref` do
    not trigger this rejection at any target. Two consequences follow. The inlined body of a
    2.33 procedure is lowered under 2.33, so a bundle built from an
    older-target module carries 2.33 lowering for that procedure. An
    older-target module can hold, `match` and pass on applied-union values
    whose type it cannot name.
  - It does not add generic records or explicit procedure type arguments.
    State schema remains `2.1`.

- Exceptions to target stability (every target)
  - A name bound inside an expression that the compiler hoists no longer
    captures a reference to an outer binding of the same name. The hoisted
    expressions are a `let*` binding value, including a condition; a `match`
    subject; an operand of a pure operator or of a record, record-update or
    variant constructor; an argument of an effect call; and a loop's seed or
    `:max`.
  - A pure binding's free names resolve in the scope of its definition, not
    where the binding is used. A binder between the definition and the use
    that spells a name the binding reads (a `let*` or `match` arm binding, a
    loop or join parameter, or the parameter or specialization binding of an
    inlined procedure: a `bind-proc` value, a `let-proc` capture, a bound
    procedure reference) does not capture that name. Below target 2.30, a
    `defun` argument is evaluated in the caller's scope, not in the scope of
    the parameters bound before it. From 2.30, a value bound by `bind-proc` or
    captured by `let-proc` keeps the names of its definition when it is
    expanded inside another procedure.
  - A `bind-proc` or `let-proc` capture retains its creation-scope binding
    identity and type through specialization and actual consuming expansion;
    a later binder cannot replace its value. A `let-proc` capture of an already
    produced effect result reads that value instead of evaluating its producer
    again. The remaining known defect is capture of a pure binding by a
    `with-live-providers` member in the settlement body.
  - Silent wrong lexical values are corrected at every accepting target. A
    form rejected solely because of that capture may now compile; unrelated
    refusals stay refused. Programs without such a shadow retain byte-identical
    build artifacts, except for the bounded correction of generated duplicate
    effect evaluation demonstrated at 2.30/2.33: even without an authored
    shadow and with the same terminal value, removing the duplicate producer
    may change its executable artifacts and consequent identities/checkpoints.
    This is a material exception, not raw equality or the separate latent
    typed-specialization exception. Accepted-correct programs retain their
    raw-artifact and compatible-resume requirements; truthful implementation
    pins are preserved and genuine pin differences reported separately.
  - A retained incorrect legacy checkpoint whose semantic digest changes from
    this duplicate-effect correction must fail closed before further effects.
    For the historical demonstrated 2.30 case, legacy resume exited 1 with
    `lexical_restore_invalid` / `lexical_restore_semantic_digest_mismatch`,
    preserved committed results, checkpoint records and effect-log bytes, and
    wrote only failure/session state, monitor state and default/restore reports.
    This receipt predates the retirement cutoff, which rejects that profile
    without those writes; it is not successful compatible resume or the
    evaluated route's `resume_program_changed` refusal without writes. No new runtime policy,
    representation or target is introduced. The [correction report](../docs/reports/2026-10-07-workflow-lisp-pure-capture-correction.md)
    records the bounded evidence and original failed gates.
  - A procedure call is identified by its span, form path and expansion
    stack together, and a call cloned into the caller when a pure procedure
    is inlined keeps its own span. Before, calls that shared a span and form
    path shared one target. Four kinds of program are corrected:
    - two expansions of one macro template in one owner that call different
      targets (every target);
    - two calls in the body of an inlined pure procedure to different
      `let-proc` locals, written directly or by a macro (every target);
    - a procedure specialized more than once in one chain of bound procedure
      references (targets 2.39 and 2.40);
    - two expansions of a macro whose template calls a procedure specialized
      by a `WorkflowRef` (targets 2.39 and 2.40).

    In the first three the shared target was chosen in an order that varied
    with `PYTHONHASHSEED` and the absolute source path: one source built on one
    run and stopped with `compiler_defect` on the next, built a program that
    called the wrong procedure and computed a wrong value, or built the right
    value under several digests. In the fourth every expansion called the last
    expansion's workflow. Each such program now builds one program, the one
    its source means, with one digest, and some that stopped with
    `compiler_defect` now build. A program without such a collision keeps its
    closed program, digest and effect identities. A run recorded by a build
    whose digest changes meets a changed program at `resume`, because the
    compiler changed, not the source. Without acceptance the recorded result
    stands and `resume` refuses with `resume_program_changed` and the
    edited-program plan; accepting the plan (`--accept-changes=TOKEN`)
    re-runs what the plan cancels and the code between effects, so the
    result, also of a completed run, can change. During elaboration a call
    site that records two targets stops the build with `compiler_defect`
    naming the site; no lookup reads such a site.
  - A value bound by `bind-proc` that is not a literal, a name or a field
    access is identified by its source position, as before, and, when it is
    made only of stable kinds (literals, operator applications other than
    `and`, `or` and `not`, workflow references, enum members, records, union
    variants and lists), also by its content: the value without its source
    position, form path, expansion stack and types. The content only splits
    what the position joins: two bindings at different positions keep
    different identities, and two expansions of one macro template, which
    share a position, get their own specializations when their stable values
    differ. Corrected, on every target: two expansions of one template that
    bind different stable values, where every expansion used the first
    expansion's value, now each use their own. Two expansions of one template
    whose stable values differ in text but have equal or unobserved results
    (`(* k 0)` bound with 1 and 7, for example) keep their result and change
    their digest, because they now build the program their source means; a
    run recorded by such a build, as by a corrected one, meets a changed
    program at `resume` and goes through the edited-program route, as for the
    call-site correction above. Other programs keep their closed program,
    digest and effect identities. Not corrected: two expansions of one
    template whose bound value is of another kind (a conditional, a `let*`, a
    `match`, a loop, a call) or reads a local still share one specialization
    by position, and such a program can compute the first expansion's value
    or stop with `compiler_defect`; two equal bound workflow references
    written at two sites still stop with `procedure_lowering_unresolved`.
  - The refusal of an integer overflow keeps its code, `pure_expr_overflow`,
    its stage and its exit code at every target. Its message, which a failed
    run records in `state.json`, now names the operator and prints its
    operands before the value and the bounds (``operator `+` with operands
    [9223372036854775807, 1]: ...``), and its metadata gains `operator` and
    `operands` beside `min`, `max` and `value`.
  - A provider call that lacks a parameter which its provider's command
    requires is refused when the workflow is validated, with
    `provider_parameters_missing` at the call. Before, validation accepted
    the workflow and the run failed when it reached the call. A workflow
    whose call is never reached ran before and is refused now. That check
    belonged to the flat route's validation and was retired with it
    (2026-10-13): the evaluated route does not check provider parameters at
    compile or dry run, and a call that lacks one fails when it is reached,
    with `provider_preparation_failed`.
  - A provider prompt's output contract shows the structure of a record or
    union inside a `list`, `optional` or `map`, at any depth: its fields, or
    its discriminant and variants with their fields. Before, a contract
    without provider-context capture showed only `type: record` or
    `type: union` there, while validation enforced the complete schema. The
    nominal `record_name` and `union_name` lines still render only with
    portable capture, so captured prompts keep their bytes. Only uncaptured
    prompts whose contract holds such a record or union change, and such
    contracts exist only from target 2.25; nothing changes through 2.24.
    Compile artifacts, digests and output validation are unchanged. A target
    2.35 run whose committed provider effect has such a contract and predates
    this change is refused on resume, because the effect's prompt digest
    differs, until that effect is invalidated.

- Amendment of targets 2.30 to 2.33 (pure payloads)
  - A nontrivial local expression that reaches a pure payload by name and is
    used more than once is emitted once and referred to, in payload schema 3.
    Sharing can affect repeated `let*` values, loop state, and compiler-generated
    values such as `list/map-effect` state. Simple names, literals, field reads
    and enum members remain inline. A `let*` inside a `loop/recur` update can be
    expanded before payload construction, so its value can still be copied
    at each use and the update can exceed the 256-node payload limit. Shared
    values used only inside an `if` branch, a short-circuit operand, or a
    list-map body are not moved out of that region. If multiple operations
    in one payload would be refused, sharing can change which refusal is
    reported. Programs whose named and generated payload bindings are each
    used once build the artifacts they built before. A program that changes
    builds different checkpoint identities, so a run of it that started
    before the change is refused on resume.
  - A payload over the pure-expression size bound is refused with its node
    count and the 256-node limit, plus up to three source-backed subexpression
    sizes and locations. The reported subtrees can overlap, and repeated
    copies at one source location are not aggregated. The added numeric
    diagnostic guarantees for pure-expression and iteration/cap refusals do
    not extend to older transport-value byte and depth refusals, which can
    omit the measured size or depth and their limit. Diagnostic codes and
    exit codes are unchanged.

- v2.34 additions (Workflow Lisp numeric surface)
  - Target 2.34 exists. Apart from the surface listed below, it accepts and
    lowers exactly what 2.33 accepts; only the version recorded in each build
    artifact, and the digests and build key computed over it, differ.
  - Decimal literals and numeric operators (the reference is the
    [pure-expression surface](../docs/design/workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface)):
    - A decimal literal is an expression wherever an expression is admitted.
      In a module at 2.34, a token with an exponent (`2e-3`, `1.0E6`,
      `-1.25e+2`) reads as a float; below 2.34 it still reads as a symbol. A
      literal that does not fit a finite double is refused when the module is
      read, with `float_literal_not_finite`.
    - `+`, `*`, `-`, `min` and `max` accept all-`Float` operands as well as
      all-`Int` ones. `/`, `float/abs`, `float/sqrt` and `float/log` take
      `Float`. `int/div` rounds toward negative infinity and `int/mod` has the
      sign of the divisor. `int/to-float`, `float/floor` and `float/round`
      (halves to even) convert explicitly. Mixed operands are refused at
      compile time; nothing converts silently. `=` and `!=` still refuse
      `Float`.
    - A refusal (`pure_expr_division_by_zero`, `pure_expr_float_domain`,
      `pure_expr_float_not_finite`, `pure_expr_overflow`) names the operator
      and prints the operands. An application whose operands are all literals
      is evaluated at compile time, so its refusal is a compile error.
    - The type rules and the evaluation of these operators live once, in the
      pure-expression catalog. Below 2.34 none of this surface is admitted and
      each refusal is the one of 2.33.
  - Repetition reduction remains a separate unapproved proposal; no repetition
    syntax is implemented at target 2.34. State schema remains `2.1`.
  - Finite values at boundaries: at 2.34 a
    non-finite `Float` in a workflow input, a command or provider result field
    or an expected output file is refused with `float_not_finite`, which names
    the field (`specs/io.md`, deterministic artifact contracts). Compilation
    and build artifacts are unchanged; 2.33 and older accept such values as
    before. Resuming a 2.34 run refuses saved state that holds a non-finite
    number. A `Float` enters a digest as the shortest decimal that reads back
    as the same double, as the serialisers already write it; `-0.0` and `0.0`
    have different digests.

- v2.35 additions
  - `print`: a one-operand pure-surface operator that writes the operand's
    canonical JSON line to the process's stdout and returns the operand. It is
    evaluation-time observation without effect identity or memo record: the
    run's own evaluation writes, so `resume` prints what it re-evaluates, while
    readers that replay the program (views, `report`, the REPL) do not print
    ([frontend §10.2](../docs/design/workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface)).
    Evidence: `tests/test_workflow_lisp_print.py`.
  - Closed-program compilation is implemented: `orchestrator compile` writes
    `closed_program.json` (`workflow-lisp/closed-program/1`, `table/1`)
    and `manifest.json`, with canonical configuration, typed callee
    bodies, a perform-site table and a provenance-independent program digest.
    The artifact is validated on build and read-back. Evidence:
    `orchestrator/workflow_lisp/closed/artifact.py` and
    `tests/test_workflow_lisp_closed_program_compile_cli.py`.
  - The compiler admits commands, the portable composed-provider subset
    (without context capture), procedure/workflow calls and captures, bounded
    local procedures, and path-mode run references. Selected effects outside
    that subset refuse with `closed_program_gap`; admission and the corpus
    partition are owned by the [Phase 2 plan](../docs/plans/2026-09-29-workflow-lisp-evaluated-execution-phase-2-plan.md)
    and `tests/test_workflow_lisp_closed_program_corpus.py`.
  - Every supplied command boundary and every used compiler-injected boundary
    requires a closure declaration, including `[]` when nothing is
    declared (C1). Canonical declarations enter program identity; compilation
    does not read their file contents (C2). See [IO](io.md) and
    `tests/test_workflow_lisp_command_boundary_closure.py`.
  - Evaluated execution: a target-2.35 entry runs through the public `run`,
    `resume` and `invalidate` entries on a memo-backed run with
    `result_persistence_profile: evaluated_execution.v1` and state schema
    `3.0`, under which `state.json` is a derived view. The run contract
    (header, rebuild recipe, run-reference and result roots, interpreter
    pins, memo records, attempt directories, coordinator proof, view) is
    owned by [State](state.md#evaluated-execution-persistence-profile-target-235);
    command and provider requests, closure evidence and typed input documents
    by [IO](io.md#evaluated-command-and-provider-io-target-235); commands,
    resume precedence and diagnostics by
    [CLI](cli.md#evaluated-execution-target-235); the model by the
    [evaluated-execution design](../docs/design/workflow_lisp_evaluated_execution.md).
    Availability: implemented at target 2.35; Phase 3 is complete and
    delivered at `06130a53`
    ([closeout report](../docs/reports/2026-10-02-workflow-lisp-evaluated-execution-phase-3-closeout.md)). Evidence:
    `tests/test_workflow_evaluated_cli.py`,
    `tests/test_workflow_evaluated_resume_replay_boundary.py`,
    `tests/test_workflow_evaluated_invalidate.py`,
    `tests/test_workflow_evaluated_run_ref.py`,
    `tests/test_workflow_evaluated_views.py`.
  - Evaluated journals are read forward only. The optional `closure` field
    of a command's `failed` row ([State](state.md#memo-records)) changes
    neither `evaluated_execution.v1` nor schema `3.0`: a build that predates
    it answers `memo_inconsistent` (from `resume`, `invalidate` and `report`)
    once a host command has failed under a build that writes it, and
    journals without the field reduce as before. The optional `retry_at`
    field of a `failed` row (retry inside a run, [State](state.md#memo-records))
    is read the same way: a build that predates it answers
    `memo_inconsistent` once a retry was scheduled in the run, and journals
    without it reduce as before. An accepted edit appends a
    `rebased` record and adds a program artifact to the run root
    ([State](state.md#memo-records)). Neither changes
    `evaluated_execution.v1` or schema `3.0`: a build that predates the
    record answers `memo_inconsistent` (from `resume`, `invalidate` and
    `report`) for such a run and writes nothing, and journals without the
    record reduce as before.
  - Admission at 2.35 is unchanged by execution: an effect class or form
    outside the first release still refuses at build with
    `closed_program_gap`, a scope exclusion rather than a defect list. A
    2.35 module may import an admitted module whose definitions the
    closed program could express. The historical source floor originally required
    typed imports at 2.35 or newer. An older-target executable entry refuses before publication under the
    support boundary above. Historical profile (`2.1`) and artifact bytes are
    preserved for reading, not converted or resumed by this package.
  - Path-mode run references at a 2.35 entry are admitted in a loop body, in
    a budget or seed expression, as a `match` subject and as the one-effect
    body of a serial `list/map-effect`, directly or through admitted calls
    including imported helpers at target 2.35 or newer; a run reference stays
    refused in `:on-exhausted`, a map source, a record or variant field, a
    list element, a path child and the pure places, trials, bundle mode and effectful children stay
    excluded; retired old child entries refuse before child publication.
    Older executable entries (2.24–2.34) are retired ([DSL](dsl.md)).
    Evidence: `tests/test_workflow_evaluated_run_ref.py`,
    `tests/test_workflow_evaluated_run_ref_kills.py`,
    `tests/test_workflow_evaluated_totality.py`.
  - Source forms added at 2.35: external-tool `:argv` plus `:inputs`.
    Historically, older entries refused that form with
    `command_result_adapter_invalid`, and through-2.34 binding identity
    accepted and ignored the valid `closure` manifest field. Those comparisons
    describe the old build contract; public compile/run of a retired entry
    now refuses first with `workflow_execution_target_retired`, before build
    or publication. The spelling of a target-2.35 provider's
    `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` is given by [Providers](providers.md);
    command transport retains its own contract.
  - `evaluated_execution_unavailable` refuses `resume --force-restart` on an
    admitted evaluated run. Historical schema-2.1 resume now refuses first with
    `workflow_execution_profile_retired`, even if its source has an evaluated
    header; it never chooses a flat runtime. Old entry compile/run/dry-run use
    `workflow_execution_target_retired`;
    `prompt run`/`import` use `prompt_execution_retired`. Flat `explain` views
    refuse with `workflow_explain_retired`, exit 2 before reads/writes, with
    no evaluated replacement. Sites/exits:
    [CLI](cli.md#diagnostics). Candidate cutoff evidence:
    `tests/test_executor_retirement_cutoff.py`; final qualification belongs to R.

  - For evaluated file delivery, the output
    contract block leads with the delivery the runtime selected (the attempt's
    result file, initially `file/1`, now `file/2` with nested JSON type shapes),
    attaches relpath guidance to path nodes, and records the rendering as the
    provider input part `delivery`; a committed effect replays with the
    rendering it recorded, preserving historical bytes when a new rendering
    version is introduced. The separate `slash/1` rendering binds a
    [native provider command](providers.md#native-provider-commands) to
    its canonical request before adapter translation and its coordinator-owned
    String result. Providers
    bound to `omp` templates keep the earlier rendering (`legacy`). A
    `provider_result_missing` failure carries the head of the provider's
    stdout in its error text. The original through-2.34 flat prompt comparison
    is historical retained-release/snapshot evidence; those executable entries
    now refuse under the [CLI cutoff](cli.md#executable-support-boundary).
    Preserving `legacy` for evaluated replay, OMP integration and retained
    shared composition does not admit a flat executor. Evidence:
    `tests/test_prompt_contract.py`,
    `tests/test_workflow_evaluated_resume_replay.py`,
    `tests/test_workflow_evaluated_provider_delivery.py`,
    `tests/test_workflow_evaluated_providers.py` and the checked-in pre-change
    run `tests/fixtures/provider_delivery_pre_change/`, whose public resume
    fails if the `legacy` bytes drift
    ([design](../docs/design/provider_result_delivery.md)).

- v2.36 additions (W3)
  - Target 2.36 selects the existing evaluated route. The closed program's
    top-level `target` is the entry's source target, also recorded in its build
    manifest. W3 adds `"2.36"` alongside `"2.35"`; registered `"2.37"`
    retains its separate bounded qualification below.
    Schema `workflow-lisp/closed-program/1`, representation `table/1`, runtime
    profile `evaluated_execution.v1`, state schema `3.0`, read-back equality
    and the separate internal run-reference target `2.35` retain their contracts.
  - W3 extends `let-proc` with several nonempty local bindings, inferred lexical
    captures and bounded expected `ProcRef` signatures; the
    [frontend specification §7.8](../docs/design/workflow_lisp_frontend_specification.md#78-procedure-references)
    owns the grammar and its diagnostics. An incomplete signature requires exactly one
    authored direct consumer call site; complete signatures retain reuse.
    Only used lexical captures are retained, ordered by resolved name at 2.36.
    Older targets preserve authored capture order and syntax admission.
    Declared provider/prompt externs remain available in local bodies without
    becoming captures; eligible lexical aliases retain ordinary admission rules.
    No runtime closure, nesting, recursion or effect-annotation change is added.
  - One builtin `std/improve` API: `stdlib_modules/std/improve.orc`, now at target
    2.41. The 2.40 change removed the five-argument module and the
    entry-target selection of a second root. The API uses
    `improve(initial, review, revise, limit)`, `review(S) -> Decision[F B]` and
    `revise(S F) -> S`. An importer at an older target refuses at its own
    header (`target_dsl_unsupported`); a five-argument call refuses
    with `procedure_arity_mismatch`. Defining-module syntax admission,
    other roots and ambiguity checks remain unchanged.
  - Complete imported snapshots retain producer authority without reopening
    or retargeting source. Admitted 2.41 helper authority remains usable.
    Differing canonical overlap still refuses
    `compiled_workflow_snapshot_conflict`.
  - Retargeting changes the program digest after caller migration. An older
    run refuses `run_target_retired` before any rebuild or evidence write.
    For edits within the admitted target, a changed program can still trigger
    `resume_program_changed` or the original compile refusal. Genuine package/command-closure pin changes retain their
    existing guards; rejection does not prove compatible retained-run resume.
    Qualification and delivery status belong to the
    [bounded Phase 4c plan](../docs/plans/2026-10-07-evaluated-execution-phase-4c-w3-plan.md)
    and [recovery plan](../docs/plans/2026-10-10-phase4c-recovery-plan.md).

- DSL evolution rollout roadmap
  - `v1.5`: D1 `assert`
  - `v1.6`: D2 typed predicates + structured `ref:` + normalized outcomes
  - `v1.7`: D2a scalar bookkeeping
  - `v1.8`: D3 cycle guards
  - `v2.0`: D4-D5 scoped refs + stable internal IDs
  - `v2.1`: D6 workflow signatures
  - `v2.2`: D7 structured `if/else`
  - `v2.3`: D8 `finally`
  - `v2.4` (docs/contract boundary): D9 reusable-call contract
  - `v2.5`: D10 imports + `call`
  - `v2.6`: D11 `match`
  - `v2.7`: D12 `repeat_until`
  - `v2.8`: D13 score-aware gates
  - `v2.9`: D14 authoring linting and normalization
  - `v2.10`: first-class provider-session resume
  - `v2.11`: adjudicated provider steps
  - `v2.12`: deterministic repeat-until exhaustion outputs
  - `v2.13`: managed provider jobs
  - `v2.14`: materialization, snapshots, and variant-output contracts
  - `v2.15`: native transportable returns and typed result guidance
  - `v2.16`: bounded Workflow Lisp provider supervision
  - `v2.17`: static Workflow Lisp provider peer groups and recorded
    turn-boundary messaging
  - `v2.18`: bounded Workflow Lisp list traversal, mapping, list loop state,
    and rooted path joining
  - `v2.19`: exact opaque transportable `Value`
  - `v2.20`: Workflow Lisp prompt fragments
  - `v2.21`: Workflow Lisp prompt output positions
  - `v2.22`: Workflow Lisp prompt-attempt identity and diagnostics
  - `v2.23`: Workflow Lisp phased contract delivery
  - `v2.24`: Workflow Lisp pinned child execution through `run-ref`
  - `v2.25`: Workflow Lisp bounded static trials over `run-ref`
  - `v2.26`: Workflow Lisp strict Boolean control flow
  - `v2.27`: explicit fresh provider-session artifact
  - `v2.28`: whole-union typed provider inputs and prompt value fills
  - `v2.29`: rich loop-state lists and state-derived exhaustion results
  - `v2.30`: resolved inline pure-call composition and ordered lexical bindings
  - `v2.31`: portable ordinary provider-context capture and fresh binding
  - `v2.32`: durable host input, `HumanReply`, and checked resume
  - `v2.33`: first-order generic unions and `std/improve`
  - `v2.34`: implemented decimal literals in expressions, numeric operators and finite boundary values; repetition reduction remains an unapproved proposal
  - `v2.35`: evaluated execution: closed-program compilation and the memo-backed public `run`/`resume`/`invalidate` route (Phase 3 complete; [closeout](../docs/reports/2026-10-02-workflow-lisp-evaluated-execution-phase-3-closeout.md))
  - `v2.36`: W3 local-hook and graph-selected helper contract on the existing evaluated route; [qualification record](../docs/reports/2026-10-07-evaluated-execution-phase-4c-w3-closeout.md)
  - `v2.38`: Workflow Lisp agent sessions: `agent`/`Agent` and sequential native-session turns through `provider-result` on an agent, memo commit per turn, two session adapters (Claude, Codex). First slice implemented; [PQ-1a qualification evidence](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md) records deterministic proofs and bounded adapter smokes; acceptance comparison (PQ-1c) has not run.

- Ordering note
  - D2a scalar bookkeeping is intentionally sequenced before D3 cycle guards.
  - Rationale: scalar bookkeeping only extends the current top-level name-keyed execution/result shape, while cycle guards introduce persisted counters and resume-sensitive control-flow state.
  - The first durable identity and schema migration remains reserved for the later D4-D5 tranche.

- Planned future (declarative per-item lifecycle)
  - `for_each.on_item_complete` with `success.move_to` / `failure.move_to` directories.
  - Version gating and rollout details are deferred until feature implementation.

## Declarative Task Lifecycle for for_each (Planned)

Status: Planned future feature. Opt‑in, version-gated. Does not change current defaults.

Version gating:
- To be finalized at implementation time.

Purpose:
- Reduce boilerplate by declaratively moving a per‑item task file after an iteration completes, based on item success/failure.

Schema (inside `for_each`):
```yaml
on_item_complete?:
  success?:
    move_to?: string   # Destination directory under WORKSPACE; variables allowed
  failure?:
    move_to?: string   # Destination directory under WORKSPACE; variables allowed
```

Semantics:
- Trigger timing: Evaluated once per item after its `steps` finish.
- Success: All executed steps ended with `exit_code: 0` after retries, and no `goto` escaped the loop before finishing.
- Failure: Any step failed after retries, or a timeout (124) remained, or a `goto` jumped outside the loop/`_end` before finishing.
- Recovery: If a step fails but is recovered by `on.failure` and the item completes, the item counts as success.
- Variable substitution: `${run.*}`, `${loop.*}`, `${context.*}`, `${steps.*}` are supported in `move_to`.
- Path safety: `move_to` follows the same rules as other paths and must resolve within WORKSPACE. Absolute/parent‑escape paths are rejected.
- Missing source: If the original item path no longer exists when applying the action, record a lifecycle error; do not change the item's result.
- Idempotency/resume: Lifecycle is idempotent; on resume, previously applied actions are not repeated.

State recording (per iteration):
```json
{
  "lifecycle": {
    "result": "success|failure",
    "action": "move",
    "from": "inbox/engineer/task_001.task",
    "to": "processed/20250115T143022Z/task_001.task",
    "action_applied": true,
    "error": null
  }
}
```

Example:
```yaml
version: "1.2"
steps:
  - name: CheckEngineerInbox
    command: ["find", "inbox/engineer", "-name", "*.task", "-type", "f"]
    output_capture: "lines"

  - name: ProcessEngineerTasks
    for_each:
      items_from: "steps.CheckEngineerInbox.lines"
      as: task_file
      on_item_complete:
        success:
          move_to: "processed/${run.timestamp_utc}"
        failure:
          move_to: "failed/${run.timestamp_utc}"
      steps:
        - name: Implement
          provider: "claude"
          input_file: "${task_file}"

        - name: CreateQATask
          command: ["bash", "-lc", "echo 'Review ${task_file}' > inbox/qa/$(basename \"${task_file}\").task"]

        - name: WaitForQAVerdict
          wait_for:
            glob: "inbox/qa/results/$(basename \"${task_file}\").json"
            timeout_sec: 3600

        - name: AssertQAApproved
          command: ["bash", "-lc", "jq -e '.approved == true' inbox/qa/results/$(basename \"${task_file}\").json >/dev/null"]
          on:
            failure: { goto: _end }  # Forces item failure; lifecycle will move to failed/
```

Planned acceptance:
1. Success path moves to `processed/…`; failure path moves to `failed/…`.
2. Failure recovered by `on.failure` and item completes → success move.
3. `goto` escaping the loop triggers failure move.
4. Unsafe `move_to` (outside WORKSPACE) rejected at validation.
5. Variable substitution in `move_to` resolves correctly.
6. Idempotent on resume; no double move.
7. Missing source logs lifecycle error; item result unchanged.

- Future planned (JSON stdout validation assertions)
  - For steps with `output_capture: json`: optional `output_schema` and `output_require[...]` assertions.
  - Incompatible with `allow_parse_error: true`.
  - Version-gating target will be finalized when implemented.

## Targets and identity

1. One target is admitted. `:target-dsl` names the source language, nothing
   else. Every build compiles source at that target, including the rebuild of an
   existing run and an accepted edit of one.
2. A change to what source that compiles means, or one that makes it stop
   compiling, adds a target; the same change migrates all tracked source and
   removes the previous target. Two source dialects never coexist in the
   compiler. A change that only admits source refused before, and moves no
   identity of source that compiles, adds no target; it gets an entry in this
   document's change list. The one-target cut (`0.3.0`) is the one release that
   removes source forms without adding a target: it removes the older targets.
3. A change that moves an identity without changing what source means (a
   program digest, an effect identity, a memo row, the checked representation)
   adds no target. It either keeps recorded runs resumable, and proves it with a
   run root recorded before the change by the build that preceded it and never
   regenerated at test time, or it breaks them: resume refuses through the
   digest check, the package minor version increments, the last release that
   resumes them is tagged, and the change gets a row in the
   [compatibility table](#compatibility-table).
4. A removed target stays a **read-only label**: `report`, the dashboard and the
   monitor read a run recorded at it; nothing continues or rewrites it.
   `resume` (with or without `--accept-changes`), `invalidate`, `input answer`
   and `input cancel`, and REPL attach refuse such a run with
   `run_target_retired` before any lock, compile or write. A run in flight at a
   removed target can be continued only with the compatible build below.
   The [CLI boundary](cli.md#executable-support-boundary) also covers live
   controls, messaging and forks. The 2.40 archive is local (package 0.4.1).
   Before a public 2.41 release, align the diagnostic with the published
   recovery tag under the [release runbook](../docs/release_runbook.md#verify-one-release-candidate).

| Label | Read by | Continued by | Removal condition |
| --- | --- | --- | --- |
| 2.35-2.39 | `report`, dashboard, monitor | `v0.2.1` only | A release whose checker no longer reads the stored representation of these runs, or a ledger entry. The wire value `"2.35"` of path-mode run-reference configs is not this label and does not go with it |
| 2.40 | `report`, dashboard, monitor | `archive/last-2.40-b014f8486` only | A release whose checker no longer reads the stored representation of these runs, or a ledger entry. |

The checker's readable labels (`READABLE_PROGRAM_TARGET_DSL_VERSIONS`) and the
source admission set (`SUPPORTED_TARGET_DSL_VERSIONS`) are both in
`orchestrator/contracts/closed_program/targets.py`.

### Release support and ownership

Use the latest `v*` tag (`v0.4.0`) as the release baseline. For
recovery, first check the features used by the saved program. That tag
cannot open every newer 2.40 run, including a named parallel group.
Keep the exact working build for unreleased features and [rehearse
rollback](../docs/release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback)
on a copy before choosing another build.
The release maintainer records the exact commit, supported inputs, changed
identities, last compatible tag and end of support in each release note.
Patch support lasts until the next minor release. Retained tags remain
available for recovery under the rules above.

| Surface | Responsible maintainer | Commitment and migration | Blocking checks |
| --- | --- | --- | --- |
| Workflow Lisp, typed Python and CLI | Frontend maintainer | Preserve documented inputs, outputs, diagnostics and exit codes within the patch line. Both frontends produce target 2.41. Announce any replacement and migrate all source together under rule 2. | [Equivalent command loops and refusal](../tests/test_release_frontends.py), [all entry points](../tests/test_one_target_admission.py) |
| Saved runs | Runtime maintainer | Read and resume compatible 2.41 runs. Read 2.35–2.40 until the removal condition above. Use the matching build above for continuation. | [Frozen runs](../tests/test_release_recovery.py) on copies, including refusals without mutation |
| Providers | Adapter maintainer | Preserve the documented manifest names and result protocols within the patch line. Publish transport or access changes before enforcing them. | [Provider execution](../tests/test_workflow_evaluated_providers.py), [isolation policy](../tests/test_provider_isolation_policy.py) and the transport checks below |
| Distribution | Release maintainer | Ship the CLI, the public [Python authoring API](../docs/python_workflow_drafting_guide.md) and their resources together. Internal modules are private unless explicitly exported. | [Package and installed CLI](../tests/test_packaging_contract.py) |

#### Provider coverage

The following versions identify protocol evidence, not a promise about every
combination of client and mode. The tests use stand-ins. All ordinary calls
below use the **host**. No version in this table qualifies an isolated profile.
See the [provider contract](providers.md) for the limits on each template,
including [existing sessions](providers.md#provider-calls-from-an-existing-session).

| Adapter | Transport and session scope | Version evidence | Blocking check |
| --- | --- | --- | --- |
| Claude Code | Text or stream JSON, fresh calls, session turns and forks | 2.1.332 for messages and fork | [Claude transport](../tests/test_provider_session_transport_claude.py) |
| Codex | Text or JSONL, fresh calls, session turns and forks | 0.172.0 for fork | [Session transport](../tests/test_provider_session_transport.py), [fork](../tests/test_provider_fork_session.py) |
| Antigravity (`agy`) | Stream JSON or plain, sessions, fork and continue | 1.5.20 and 1.5.23 for fork | [Antigravity](../tests/test_provider_agy_stand_in.py) |
| Pi | RPC, JSON or plain, sessions, fork and continue | [0.84.2 protocol](providers.md#pi-transport-and-sessions) | [Pi transport](../tests/test_provider_pi_transport.py), [sessions](../tests/test_provider_pi_sessions.py) |
| OMP | JSON stdout, fresh evaluated calls. [Native continuation](../docs/design/omp_provider_and_native_continuation.md) has separate constraints. | [17.3.4 pin](../orchestrator/providers/omp_pin.py) | [OMP transport](../tests/test_provider_omp_transport.py) |
| Gemini CLI (`gemini`) | Plain text, one shot | No live version qualified here | [Template policy](../tests/test_provider_call_policy.py) |

### Compatibility table

The following same-target exceptions apply within the historical 2.40 line (rule 3).
The [retirement check](#targets-and-identity) takes precedence on 2.41.
Each names its entry in the [change list](#source-admitted-without-a-new-target-surface-coherence),
which states the programs whose digest moved. A run of such a program recorded by the release in
the third column, or an earlier one at target 2.40, was refused by `resume` of a later 2.40 release with
`resume_program_changed`, also with a bare `--accept-changes`, and no recorded file of the run
changes. The refusal prints a plan; accepting it with `resume RUN_ID --accept-changes=TOKEN`
continues the run under the corrected program, as for an edit of the source ([CLI](cli.md)). The
release in the third column continues the run with the behaviour it was recorded with.

| Change-list entry | What moved | Last release that resumes a recorded run of it | What the author does |
| --- | --- | --- | --- |
| A loop state or `match` arm binder hides a bound argument of its name | The digest of a specialization for a `bind-proc` bound value or a `ProcRef` argument whose loop state or arm binder reuses that parameter's name; it read the bound value where its own is right | `v0.3.0` | Start a new run |
| A role with a provider extern bound is called inside a `let-proc` local | The digest of a program whose local calls a role with an operand bound from a name or an expression; with the name bound again before the local's call it launched the rebound model | `v0.3.0` | Start a new run |
| A `let-proc` local called by name reads each capture where the local is written | The digest of a program whose local with an effect, called by name, captures a `let*` name bound to something other than a literal, or a name with no `let*` value bound again before the call | `v0.3.0` | Start a new run |
| A captured effect's result is read, not run again, when its local is passed | The digest of a program whose local, passed with `proc-ref`, captures an effect's result; the effect ran again at the call | `v0.3.0` | Start a new run |
| A loop written as an operand or a map body runs its body's effects inside the loop | The digest of a program with a `loop/recur` as an operand or as a `list/map-effect` body; the command its body ends with ran outside the loop | `v0.3.0` | Start a new run |
| A loop in an operand evaluates its head in the order the specification gives | The digest of a program with a `loop/recur` operand whose `:state` and `:max` both hold effects; `:max` ran first | `v0.3.0` | Start a new run |
| A `let-proc` local called by name reads a computed capture from its binder only | The digest of a program whose local with an effect, called by name, captures a `let*` name computed from another name; the value was prepared again at the call | `v0.3.0` | Start a new run |
| A specialization is named by the binder its bound value reads | The digest of a program with two `bind-proc`s, in a procedure with no effect or a workflow, over one spelling of a name bound again between them and passed to a `ProcRef` parameter; the second read the first binding | `v0.3.0` | Start a new run |

## Version Gating Summary

The sole source target 2.41 includes parallel
map, confined `run-ref` children, Agent Sessions, the procedure contract
(optional `:effects` as a checked upper bound, no `:lowering`, every procedure
inline), multi-binding `let-proc` with inferred captures, phased provider
delivery, typed host input and [ordinary text](#target-241-ordinary-results-and-operator-turns). Where a paragraph says a target "adds" or
"registers" a capability, it records when it arrived; no source selects it by
target any more, and the checker keeps the older targets' gates only to read
stored programs at their labels.

The rows through 2.34 below retain historical feature gates; they do not
admit old executable entries after the [support cutoff](#executable-support-and-historical-version-gates).

The owner selected **2.37** for evaluated-execution Phase 5 parallel map on
2026-10-12 ([Phase 5 D1](../docs/plans/2026-10-07-evaluated-execution-phase-5-plan.md#status-entry-and-decisions)).
Target 2.37 is registered, and parallel checked-program compilation/read-back
is qualified ([bounded record](../docs/reports/2026-10-07-evaluated-execution-phase-5-closeout.md#task-1c--checked-compilation-and-read-back)).
Bounded parallel execution is implemented and reviewed ([Task 4 record](../docs/reports/2026-10-07-evaluated-execution-phase-5-closeout.md#task-4--bounded-workers-and-coordinator));
its public command-line qualification with stand-in providers and commands is
recorded in the [execution record's addendum](../docs/reports/2026-10-07-evaluated-execution-phase-5-closeout.md#addendum-2026-11-12-public-qualification),
which lists what remains open; one run with a real provider is recorded in the [Phase 2 plan's ledger](../docs/plans/2026-11-11-roadmap-phase-2-qualification-metering-names-plan.md#ledger). Existing
2.35/2.36 contracts remain unchanged.

Target **2.38** is registered for run-ref confined workflow children
(`run-ref :program (:workflow ...)` under the sibling profile
`run_ref_confinement.v1`), whose command, recovery and export paths are implemented; public confined
provider dispatch and native provider qualification remain pending. The complete provider
surface is not copy-safe; current command-only use follows the
[drafting guide recipe](../docs/lisp_workflow_drafting_guide.md#confined-workflow-children-target-238-command-only)
with its host/image prerequisites
([design](../docs/design/workflow_lisp_run_ref_expression_environments.md),
[plan](../docs/plans/2026-10-14-run-ref-expression-environments-plan.md)).
Confined command sites use the runtime-owned child and holder path. Confined
providers refuse with `run_ref_provider_transport_unavailable`; private Holder
transport evidence does not admit public provider dispatch. Agent allocation and
agent turns remain excluded from confined children. Target 2.38 also independently
adds the bounded agent-sessions surface; no earlier target widens. Path
children keep the internal run-reference target 2.35, their configuration
bytes and recovery. Contracts:
[DSL](dsl.md), [State](state.md#run-ref-confined-child-state-target-238),
[IO](io.md#run-ref-confined-child-io-target-238),
[Security](security.md), [Providers](providers.md) and the
[CLI completed-resume amendment](cli.md#evaluated-execution-target-235).
Rollback means declining the target and profile while retaining read-only
diagnostics for their recorded artifacts.

Target **2.39** selects inference-default procedure contracts and caller-owned
procedure composition. Its accepted frontend contract is
[effect-ledger simplification](../docs/design/workflow_lisp_effect_ledger_simplification.md)
and [procedure lowering/source admission](../docs/design/workflow_lisp_frontend_specification.md#106-procedure-lowering-policy-resolved).
In the earlier mixed compiler, origins 2.35–2.38 kept exact declarations, specialization
exceptions and authored/default lowering. New definitions omit `:effects` for
unrestricted inference, use empty/named clauses as checked restrictions, and
reject authored `:lowering`; an explicit workflow/call expresses a semantic
boundary. The finite private/compatibility-form admission rule is applied after
macro expansion using actual builtin template provenance. The earlier compiler let a 2.39 module
import definitions from 2.35–2.38 unchanged. A module below 2.39 refused new definitions.

Target 2.39 also admits fragment-backed `provider-result` with
`:delivery :phased`, a positive `Int` literal `:timeout-sec` and phased-only
literal `:materialization-attempts` in `1..3` (default `2`, total submissions).
The checked reader requires at least 2.39 for this class. Current source requires 2.41.
The selected provider must explicitly validate
`interactive_terminal_turn_queue.v1`; there is no composed fallback. One new
checked coordinator class `provider_phased` uses existing closed-program format
`workflow-lisp/closed-program/1`, representation `table/1`, with class-specific
inline proof `evaluated_phased_provider_commit.v1`. Ordinary composed artifact
and memo shapes retain their meaning. Older readers reject the new class;
there is no artifact or persisted-profile rewrite. [Providers](providers.md#evaluated-phased-provider-delivery-target-239),
[State](state.md#evaluated-phased-provider-attempts-target-239) and the
[accepted design](../docs/design/workflow_lisp_phased_contract_delivery.md#target-239-evaluated-migration)
own publication, K3 settlement and K4 whole-visit rerun after exact cleanup.
The [migration plan](../docs/plans/2026-10-16-phased-execution-239-plan.md)
owns deterministic implementation evidence; paid-provider qualification is
unselected. Agent-valued/session/capture, parallel phased workers and confined
phased-provider admission remain excluded.

These additions do not change state schema `3.0`, `evaluated_execution.v1`,
ordinary provider launch defaults, coercion policy or confinement qualification.
Old artifacts and frozen evidence are not rewritten; source or
boundary migration does not promise old fingerprint/checkpoint reuse. Target
registration is separate from public qualification. Inference-default checked
restrictions, inferred inspection, caller-owned inline composition and finite
source admission use the existing frontend and evaluated runtime. The
[drafting guide](../docs/lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239)
and [library reference](../docs/lisp_library_reference.md#target-239-local-hooks)
provide current recipes; their bounded evidence does not qualify arbitrary
composition or evaluated LSP. Current source and child admission require 2.41. The path-mode run-ref
config retains the literal wire value `2.35` and its independent feature restrictions.

| DSL version | Key features enabled | Notes |
| --- | --- | --- |
| 1.1 | Baseline DSL; providers (argv/stdin), `wait_for`, `depends_on` (required/optional), `when` (equals/exists/not_exists), retries/timeouts, strict path safety | State schema initially 1.1.1 (separate track). Unknown DSL fields rejected. |
| 1.1.1 | `depends_on.inject` (list/content/none), injection truncation recording | Workflows must declare `version: "1.1.1"` or a later supported version to use `inject`. |
| 1.2 | `artifacts(kind=relpath|scalar)`, `publishes`, `consumes`, `prompt_consumes` with runtime publish/consume enforcement | Keeps `expected_outputs` as file-validation primitive; adds provenance/freshness guarantees plus optional prompt-noise reduction and scalar consume flow. |
| 1.3 | `output_bundle`, `consume_bundle`, and `publishes.from` support for bundle fields | Reduces deterministic I/O fragmentation while preserving v1.2 publish/consume guarantees. |
| 1.4 | Read-only relpath consume semantics (no consume-time pointer mutation) | Preserves v1.2/v1.3 behavior by version; command steps should prefer `consume_bundle` for deterministic consumed values. |
| 1.5 | `assert` gate steps with dedicated `assert_failed` failure channel | First-class control-flow gates without shell glue; still uses legacy condition forms. |
| 1.6 | Typed predicates, structured `ref:`, normalized `outcome.*` fields | Opt-in typed gate surface; no reinterpretation of legacy `${steps.*}` semantics. |
| 1.7 | `set_scalar`, `increment_scalar` | Narrow runtime primitive for local scalar artifact production plus normal `publishes.from` lineage. |
| 1.8 | `max_transitions`, `max_visits` | Resume-safe cycle guards for top-level raw-graph workflows with persisted transition/visit counters. |
| 2.0 | Stable step `id`, scoped `self.steps.*` / `parent.steps.*` refs, qualified lineage/freshness | Establishes the durable internal identity boundary and the `schema_version: "2.0"` state model. |
| 2.1 | Top-level `inputs`/`outputs`, `${inputs.*}`, `ref: inputs.*`, and CLI input binding | Typed workflow-boundary signatures layered on top of the v2.0 identity/state model. |
| 2.2 | Top-level structured `if/else` with lowered branch markers/join nodes | Branch-local work stays scoped to `then` / `else`; downstream refs target statement outputs on the join node. |
| 2.3 | Top-level `finally` with resume-safe cleanup progress and deferred workflow outputs | Cleanup runs once after body success/failure, keeps stable finalization ids, and suppresses workflow outputs on cleanup failure. |
| 2.4 | Reusable-call contract boundary only (not executable by itself) | Locks path taxonomy, same-version rule, write-root parameterization, and accepted operational-risk language before runtime work lands. |
| 2.5 | `imports` + inline `call` with typed `with:` binding | Uses `schema_version: "2.1"` for persisted call-frame lineage/export state. |
| 2.6 | Top-level structured `match` with exhaustive enum case coverage | Case-local work stays scoped to the selected case; downstream refs target statement outputs on the join node. |
| 2.7 | Top-level post-test `repeat_until` with loop-frame outputs and resume-safe iteration bookkeeping | Loop conditions read only `self.outputs.*`; downstream refs target the loop frame outputs on the authored step; direct nested `call`, `match`, and `if/else` bodies are allowed. |
| 2.8 | Score-aware predicate helper `score` for thresholds and score bands | Thin sugar over numeric typed predicates; keeps benchmark gating inside the existing `when` / `assert` / structured-control surfaces. |
| 2.9 | Advisory authoring linting / normalization hints surfaced in CLI dry-run and report output | Warns about migration candidates without turning valid workflows into validation failures. |
| 2.10 | Scalar `string` contracts and first-class provider-session resume | Adds runtime-owned fresh/resume session handles for root-level provider steps. Its original interrupted-visit quarantine is superseded by the ML-0 at-least-once recovery contract. |
| 2.11 | `adjudicated_provider` steps | Runs isolated artifact-producing candidates, scores valid outputs through a same-trust-boundary evaluator, promotes the selected declared outputs, and records adjudication ledgers/state without stdout-derived step output. Removed on 2026-11-12 ([salvage record](../docs/design/trial_and_adjudication_salvage.md)). |
| 2.12 | `repeat_until.on_exhausted.outputs` | Lets bounded post-test loops route deterministic non-convergence through authored scalar loop-frame outputs while preserving hard failures for body, output, and predicate errors. |
| 2.13 | `managed_jobs` provider-step modifier | Added runtime-owned managed job interception, guard/shim execution, watcher classification, audit/recovery state, and managed outcome routing for provider-launched training jobs. Removed on 2026-11-12 with `orchestrator/managed_jobs/` (local git tag `archive/old-ir-stack-2026-11-12`). |
| 2.14 | `materialize_artifacts`, `pre_snapshot`, `variant_output`, `select_variant_output`, and `requires_variant` | Adds deterministic typed materialization, durable snapshot-diff evidence, tagged-union output validation, atomic variant bundle selection, and author-time variant availability proof. |
| 2.15 | Direct JSON root results (`output_bundle` fields with `json_pointer: ""`), public `optional\|list\|map` output and structured-result schemas, strict effect-boundary `guidance` / `guidance_context` / `guidance_by_variant`, and top-level workflow `result_guidance` | Promoted after the combined native-transportable-return and typed-result-guidance gate. Ordinary loader entrypoints, Workflow Lisp shared validation, CLI run/resume/report, dashboard projection, and imported-bundle loading accept the same version. v2.14 rejects the new guidance containers and retains its existing record/union contracts. Guidance changes no artifact name and no value validity. Guidance written on a provider or command result is part of that effect's declaration and so of the program's identity: editing it edits the program, and `resume` of a run started before the edit refuses with `resume_program_changed`. Guidance on a workflow, procedure or function return is checked when the module compiles and is not kept in the checked program. |
| 2.16 | `.orc` `with-live-providers`, reserved `ProviderSteeringDirective`, structural `session_support.turn_boundary_resume`, default provider observation, and `provider_supervision.v1` | Adds exactly-two-member bounded provider overlap inside one atomic workflow node, one validated observation edge, pure settlement, and at most one exact-session resume. Its original interrupted-visit quarantine is superseded by ML-0 at-least-once recovery. General authored concurrency and parallel blocks remain unsupported. State schema remains `2.1`. Executor removed 2026-11-11 (tag `archive/dead-executors-2026-11-11`); the form still parses and the closed build refuses it. |
| 2.17 | `.orc` `with-live-provider-peers`, structural `interactive_session_support`, exact-attempt peer ingress, and `provider_peer_group.v1` | Adds static two-through-eight-member bounded provider overlap with durable record-before-offer receiver ledgers, cooperative acknowledgement/finish, typed direct-root member bundles, pure atomic settlement, natural-shutdown proof, and failed cleanup. Its original interrupted-visit quarantine is superseded by ML-0 at-least-once recovery. It adds no forcing edge and leaves target-2.16 supervision artifacts unchanged. State schema remains `2.1`. Executor and `peer-*` commands removed 2026-11-11 (tag `archive/dead-executors-2026-11-11`); the form still parses and the closed build refuses it. |
| 2.18 | Workflow Lisp bounded list traversal, mapping, list loop state, and rooted path joining | Adds `(list ...)`, five total list operators, pure `list/map`, bounded `list/map-effect`, structurally eligible `List[T]` loop state, and pure containment-checked `path/join-under`. New pure expressions use payload schema 2 and effectful mapping erases to existing loop/call/checkpoint machinery; state schema remains `2.1`. |
| 2.19 | Compiler-owned exact `Value`, `type: value`, and public `kind: value` | Adds an opaque strict-JSON transport contract with exact source compatibility, sole direct-root `__result__` carriage and no envelope, recursive failure paths, description/format-hint guidance without examples, and unchanged state schema `2.1`. Classic/WCC, state, checkpoint, and resume preserve the declared type rather than payload shape; targets below 2.19 reject it. |
| 2.20 | Workflow Lisp `defprompt`, closed fragment slots, and prompt-owned structured returns | Adds fully applied importable fragments, exact v1 fragment identity/carriage, schema-2.1 prompt snapshots, and compatible completed-boundary reuse. |
| 2.21 | Workflow Lisp `(slot :path :out [PathType])`, `compiled_prompt_fragment_identity.v2`, and `compiler_prompt_fragment_contract.v2` | One authored path fill drives rendering plus one required UTF-8 file contract. The generated file contract composes with exactly one prompt-owned structured result in fixed order, rejects name/destination collisions before launch, and commits both artifact maps state-atomically. |
| 2.22 | Workflow Lisp direct-fragment prompt-attempt identity, functional-v2 evidence, and additive prompt-context reports | Requires the compiler-owned identity-version/binding-plan pair, seals five content-free roles plus exact prepared-prompt composition after invocation preparation and before launch, classifies retry drift in fixed order, and preserves target-2.20/2.21 execution and evidence bytes. |
| 2.23 | Workflow Lisp explicit phased contract delivery | Adds optional `:delivery :composed|:phased` and phased-only literal materialization attempts, exact `T1 || T2 == C` delivery inside one provider process, bounded same-client correction, identity-v2/functional-v3/phase-ledger evidence, and report-v2 actual-delivery comparison. Omitted/explicit composed calls preserve the ordinary path and identity-v1/functional-v2 bytes; state schema remains `2.1`. |
| 2.24 | Workflow Lisp pinned child execution through `run-ref` | Adds exact repository/materialization identity, statically compiled-bundle and ordinary full child-compile program modes, all transportable inputs/results, deterministic workspace/accounting evidence, separate parent/child roots and writers, and at-least-once incomplete-attempt discard/fresh-rerun plus validated committed reuse. Mode 1 never recompiles; mode 2 v1 admits only deterministic effect-free candidates; effect-loop placement is deferred. State schema remains `2.1`. |
| 2.25 | Workflow Lisp bounded static `trial` over `run-ref` | Added the `trial` effect with frozen blinded evaluation and its SDK/CLI; removed on 2026-11-12 ([salvage record](../docs/design/trial_and_adjudication_salvage.md)). It also admits generically bounded recursive structural transport at depth 64 and at most 16,777,216 canonical UTF-8 JSON bytes. State schema remains `2.1`; no security mechanism is added. |
| 2.26 | Workflow Lisp strict Boolean control flow: arbitrary exact-`Bool` `if`/`cond` conditions, effectful short-circuit normalization, and `.variant`-derived union proof | Generalizes `if` and adds `cond` as nested-`if` sugar with typed exhaustiveness; condition effects run left to right at most once with `and`/`or` short circuit; typed `.variant` comparisons establish branch-local proof carried into the existing `requires_variant` guard and resume descriptor. State schema stays `2.1`; no new runtime/public-IR/state form. |
| 2.27 | Workflow Lisp explicit fresh-session artifact | Adds one optional entry-root/sequential-spine `provider-result :session-artifact <bare-symbol>` that synthesizes a scalar String artifact and reuses existing fresh `provider_session` publication. Omission stays transient; invalid placement, duplicates, collisions, unsupported templates, and targets below 2.27 reject. State schema remains `2.1`; no new public IR/runtime form. |
| 2.28 | Workflow Lisp whole-union prompt inputs | Adds direct closed-union and eligible list-of-union inputs through the existing canonical renderer. Variant-shaped compiler sources resolve only active payloads; literal/ref data remain distinct. Existing output contracts, phase fallback, old targets, and state schema `2.1` are preserved. |
| 2.29 | Workflow Lisp rich loop values and precise scoped union guards | Complete record/union list descriptors, state-derived exhaustion packaging and exact discriminant `{ref, allowed}` proof, with public committed-resume delivery. No new state store or schema; existing pure-only default-resume limits remain. |
| 2.30 | Workflow Lisp pure-call expression composition | Resolved-inline normalization and schema-3 ordered lexical bindings, including selected hooks and committed-boundary resume. Private/effectful/unrepresentable calls remain excluded; state schema stays unchanged, and old targets are unchanged apart from the scope corrections under "Exceptions to target stability". |
| 2.31 | Portable provider context values | Ordinary `Context`/`Contextual[T]` capture, transformation, carriage and fresh binding; closed graph v5 when reachable. Codex exposed-history subset, not native or cross-provider continuation; state schema stays 2.1. |
| 2.32 | Workflow Lisp durable host input | Adds `(request-input String)`, fixed `HumanReply`, one `host-input` effect, closed `request_input` graph v6 carriage, one root-owned durable request, thin answer/cancel clients, and exact checked resume consumption. It neither serializes arbitrary continuations nor turns a reply into provider/session state; state schema remains 2.1. |
| 2.33 | Workflow Lisp first-order generic unions and `std/improve` | Adds first-order generic union declarations (`defunion :forall`), type applications in type positions, `ProcRef` signatures and constructors, `provider-result :returns` and `defprompt` results of an applied union with violations reported at the provider boundary, and the `std/improve` value-returning review helper. Applications instantiate to concrete descriptors at compile time. Effect inference includes imported procedures and hooks; effectful calls are admitted in `loop-state :like` fields under `continue` and in `match` subjects, including generic calls with a type-dependent hook. Typed match-subject preservation is limited to typed prompts and type-dependent hooks; a direct generic subject without either still lowers differently from the same call bound by `let*`, including at 2.34. Admission is per defining module: a module below 2.33 accepts the same source forms as before and may call procedures defined in a 2.33 module. It adds no generic records and no explicit procedure type arguments. State schema remains 2.1. |
| 2.34 | Workflow Lisp numeric surface | Adds decimal literals in expressions, exponent forms included, and the numeric operators `/`, `int/div`, `int/mod`, `float/abs`, `float/sqrt`, `float/log`, `int/to-float`, `float/floor` and `float/round`, with `Float` operands for `+ - * min max`; their type rules and evaluation live once in the pure-expression catalog. A non-finite `Float` is refused at every boundary and on resume. Otherwise accepts and lowers exactly what 2.33 does. Repetition reduction remains a separate unapproved proposal; no repetition syntax is implemented here. State schema remains 2.1. |
| 2.35 | Workflow Lisp evaluated execution | Public compile writes and validates a closed program for commands, portable composed providers without context capture, procedure/workflow calls and captures, and path run references; public run, resume and invalidate evaluate it on a memo-backed run (`evaluated_execution.v1`, state schema `3.0`) with derived views, command closures bound by content, one pin per distinct bare interpreter token fixed for the run, typed external-tool input documents, an immutable rebuild recipe plus run-reference and result roots in the header, and whole-suffix invalidation. Selected excluded effects refuse with `closed_program_gap`. See the v2.35 additions above for availability and admission limits. Pre-2.35 module headers are retired from source/import/tooling admission; old executable entries/profiles remain retired without artifact conversion. |
| 2.36 | W3 local hooks and graph-selected `std/improve` | Uses the existing evaluated schemas/profile. Inferred lexical captures, several local bindings and one-site incomplete signatures; four-argument helper selected per source graph, with old-caller migration on retargeting and unchanged snapshot/resume guards. See v2.36 additions and the Phase 4c plan for qualification status. |
| 2.38 (command path implemented; provider qualification pending) | Workflow Lisp run-ref confined workflow children | Command, recovery and export paths are implemented; public confined providers and native provider qualification remain pending. Agent allocation and turns are excluded from confined children. Named private child entry, `:commit` expression, closed confinement policy, `COMPLETED`/`FAILED` site union, `run_ref_static_config.v2` and `run_ref_confinement.v1`. See the 2.38 paragraph above. |
| 2.38 | Workflow Lisp agent sessions: `agent` constructor, opaque `Agent`, `provider-result` on an agent as a coordinator `agent_turn` effect | Implemented and additive; 2.35/2.36/2.37 unchanged. Allocation/turn runtime, recovery, C8 guards and views are delivered by [Plan B](../docs/plans/2026-10-14-agent-sessions-implementation-plan-b.md); [PQ-1a evidence](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md) records deterministic proofs and bounded adapter smokes, with the acceptance comparison pending. State schema `3.0`, profile `evaluated_execution.v1` unchanged (additive `effect_class` values and class-specific `proof`). |
| 2.39 | Inferred effects with optional checked restrictions, caller-owned inline defproc composition, explicit workflow boundaries, finite private/compatibility-form admission and bounded fragment-backed phased provider delivery | Definition-origin compatibility; additive `provider_phased` coordinator and inline proof under unchanged closed-program/state/profile versions. Explicit interactive capability, total-submission cap and positive literal timeout required. Deterministic evidence is separate from paid-provider qualification; confinement, LSP and other qualification gates remain separate. See the 2.39 paragraph above. |
| 2.40 | Typed serial durable host input and bounded native Python authoring | Generic `HostReply[A]`, one pending request, typed external settlement, resume-only expiration and retained generated `.orc` through the existing runtime; unchanged schema/profile. See [2.40 contract](#target-240-typed-host-input-and-bounded-python-authoring). |
| 2.41 | Ordinary text and checked results, writer-bound operator turns | Explicit ordinary mode on checked programs and generation on operator service payloads. See [2.41 contract](#target-241-ordinary-results-and-operator-turns). |
| future (planned) | `for_each.on_item_complete` declarative per-item lifecycle (move_to on success/failure) | Opt-in lifecycle automation; detailed gating/version target will be set when implemented. |
| future (planned) | JSON stdout validation: `output_schema`, `output_require` for steps with `output_capture: json` | Enforces schema and simple assertions; incompatible with `allow_parse_error: true`. |

## Target 2.41: Ordinary Results And Operator Turns

An omitted prompt arrow or callable literal now selects [terminal text](dsl.md#ordinary-provider-and-agent-results).
Previously an omitted arrow selected checked `Value` and a callable literal
selected checked `String`. Migrate the entire graph before rebuilding. Write
`-> Value` to retain opaque JSON. For a checked literal use a zero-fill
`defprompt` with `-> String` and double literal braces in its template.
Review every omission, including generated calls, imports, roles and children.
See [migration](../docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target).

Only 2.41 ordinary provider and Agent nodes carry a mandatory `result_mode`.
Only 2.41 operator reservations carry `writer_generation` in their service
payload. The reader selects each shape by the recorded program target.
The older shapes remain exact. The profile, schema and representation
stay `evaluated_execution.v1`, `3.0` and `table/1`. See [state](state.md#live-interaction-journal-target-240)
and [provider transport](providers.md#ordinary-text-delivery).

## Target 2.40: Typed Host Input And Bounded Python Authoring

The earlier mixed-target compiler admitted 2.35–2.40 with defining-target
and independent qualification rules. Current source requires 2.41 throughout.
The 2.40 profile retained the 2.39 inference-default optional effect restrictions,
caller-owned procedure composition, finite source admission and bounded phased
providers. In mixed graphs, older definitions kept their original contracts.
Earlier targets refuse the new evaluated
host-input effect. Historical target-2.32 `HumanReply` is unchanged and does
not authorize execution or settlement of retired runs.

Target 2.40 admits typed `request-input`, full `std/host::HostReply[A]`, one
serial pending request, external host answer/cancel and runtime-only expiration
consumed through ordinary resume. The [DSL](dsl.md#evaluated-durable-host-input-target-240),
[state](state.md#evaluated-durable-host-input-target-240),
[IO](io.md#evaluated-host-input-io-target-240) and
[CLI](cli.md#evaluated-host-input-target-240) own the contract. The additive
`request_input` class and `suspended`/host payload fields use unchanged state
schema `3.0`, profile `evaluated_execution.v1` and checked representation `table/1`.
Requests in transitive parallel workers or child `run-ref` programs are refused;
public provider, confinement, parallel and LSP qualification gates stay separate.

The bounded `orchestrator.py` authoring package traces once at explicit build,
emits ordinary source at target 2.41, the default and the only admitted
`TARGET`, captures supplied
extern manifests without changing their binding meaning, and invokes the
checked compiler. Native `ask` uses the host-input contract introduced at 2.40. Immutable sources,
configuration and source maps are retained under `.orchestrate/python/` through
the canonical isolated-worker and frozen-pin build protocol. It adds no executor,
checkpoint format, provider adapter, Python resume or old-target bypass.
Generated source remains a retained rebuild input. Python/module/template edits
do not change existing runs; generated source/manifest changes and runtime
Doc divergence follow their existing refusal rules. Supported declarations,
exclusions and immutable publication are owned by the [frontend design](../docs/design/python_workflow_frontend.md)
and [Python guide](../docs/python_workflow_drafting_guide.md).

Implementation and deterministic public acceptance are distinct from paid
provider or live-notification qualification. The [delivery plan](../docs/plans/2026-10-22-durable-host-input-plan.md)
owns execution evidence and remaining verification; it does not redefine these
contracts or authorize provider spend.

### Source admitted without a new target (surface coherence)

Under versioning rule 2 as ruled on 2026-11-12, a change that admits source refused before and moves
no closed program, digest or effect identity of source that compiles adds no target. One entry per
change of the [surface-coherence design](../docs/design/workflow_lisp_surface_coherence.md) and of
the [staged-workflow authoring design](../docs/design/workflow_lisp_staged_workflow_authoring.md):

- **C1, a local called by name.** A `let-proc` local that declares its signature is called by
  name with positional arguments and builds the program of its alias call
  `(let* ((g (proc-ref f))) (g a))`; a local named like a `defun` or a built-in form does not
  shadow it. A keyword in a positional call, a local calling a sibling or itself, a local without
  a signature called by name, `(w n)` on a workflow, `(call p …)` on a procedure and a workflow
  that reaches itself are each one diagnostic. One exception to "only source refused before": a
  procedure that binds, with `let*`, a procedure reference chosen by a conditional, or one it
  cannot resolve, is refused at its definition with `proc_ref_literal_required`, also when it is
  never called; such a procedure compiled before only when nothing called it. No closed program,
  digest or effect identity of a program that still compiles changes.
- **I2a, the binder form of `loop/recur`.** `(loop/recur ((state init)) :max n [:on-exhausted e]
  body)` is accepted beside the `fn` form and builds the same closed program, digest and effect
  identities. Inside a macro template the loop state, a `let-proc` parameter and each item of a
  `cond` clause are bindings or expressions of the template, in both forms. One exception to
  "a program that built before keeps its program": a macro template that binds one of these three
  itself (a loop state in the `fn` form, a `let-proc` parameter, a name in a `cond` clause) under
  a name the caller's code also binds or uses built before with the two confused, and now builds
  with the template's own binding. Such a program can change its value and its digest, and a run
  recorded before the change resumes only through the edited-program route. It is kept as a
  correction of a silent wrong value, not deferred to the release that removes the older targets;
  the closed-program corpus test over the repository's workflows and examples kept every digest.
- **A variant-only field after a discriminant test.** `(if (= x.variant V) x.f …)` and the `cond`
  form, which the typechecker accepted and the closed build then failed on, build and run, also
  when the read is inside an effect's payload. The shapes that stay refused are stated in the
  [frontend specification](../docs/design/workflow_lisp_frontend_specification.md), section 7.5.
  A program that built before keeps its closed program, digest and identities.
- **I1, map bodies and a computed serial `:max`.** In a program that contains a run reference
  anywhere, every `list/map-effect` iteration is exactly one call with pure arguments, as before
  (`list_map_effect_body_unsupported`); a program that contains no run reference admits any
  expression as a map body. A later change may admit more bodies beside a run reference by
  analysing each iteration. A serial map's `:max` is any `Int` expression,
  evaluated once after the source and before the first item; a parallel map's `:max` and `:parallel`
  stay positive integer literals. A list longer than `:max` fails `list_map_effect_cap_exceeded` as
  before (a serial map after its first `:max` items, a parallel map before any); a computed `:max`
  below 1 fails the same way over a non-empty list, and an empty list gives the empty list. A
  parallel map may be written directly in a serial map or loop body. Every program that compiled
  before keeps its closed program, digest and identities, and its recorded runs resume.
- **T, a provider timeout from a name.** The `:timeout-sec` of a composed `provider-result` or
  of an agent turn is an `Int` literal of at least 1, or a name or a field with no effect (a
  workflow input, a `let*` name, a record field, a procedure or `bind-proc` parameter); its value
  enters the step's `policy` part, so a value that changes between a run and its resume diverges
  the step. A value below 1 from a name or a field refuses the step when it resolves its input,
  with `provider_timeout_nonpositive`: exit 1 during a run, nothing launched and no `started`
  record, as for the other refusals before `started` in the [CLI diagnostics](cli.md). A computed
  expression stays `provider_result_timeout_literal_required`, and so does any operand but a
  literal on a phased call, whose deadline is read before its inputs. One refusal changes code: a
  name or field of a type other than `Int` was `provider_result_timeout_literal_required` and is
  `provider_result_timeout_type_invalid`. Every program that compiled
  before keeps its closed program, digest and identities, and its recorded runs resume.
- **O, three list operators.** `(list/take xs n)` gives the first `n` items of a list (all of
  them when `n` exceeds its length, none when `n` is below 1); `(list/all bools)` and `(list/any bools)` reduce a `List[Bool]`, `true`
  and `false` on the empty list. They are pure operators of the list group of the frontend
  specification's section 10.2, usable in a `defun` and a `list/map` body, under every target the
  other list operators are. Each was refused before (`pure_expr_operator_unsupported`); a build that
  predates them still refuses such a source with that code, also on `resume`, and a closed program
  that holds one with `closed_program_invalid`, naming the operator. A serial map's cap is
  unchanged. Every program that compiled before keeps its closed program, digest and identities,
  and its recorded runs resume.

- **Provider calls from an existing session.** `provider-result` accepts `:fork-session` and
  `:continue-session` (before: `provider_result_keyword_invalid`), each a `String` lowered to the
  node's `policy` as `fork_session` or `continue_session`; a node with `continue_session` is
  `repeat: never` ([providers](providers.md#provider-calls-from-an-existing-session)). A program
  without them builds the same closed program, digest and effect identities. At run time,
  `invalidate` now refuses `invalidate_must_not_repeat_committed` where the range it would cancel
  holds another committed never-repeat step; such a run used to repeat a `must_not_repeat` command
  on the next `resume` (defect backlog row `E28`).

- **Two-turn contract delivery.** `provider-result` accepts `:delivery :two-turn` (before:
  `provider_phased_delivery_policy_invalid`), lowered to a `provider` node whose `policy` holds
  `delivery: "two-turn"` ([providers](providers.md#two-turn-contract-delivery)). It is refused on an
  agent turn and beside `:fork-session` or `:continue-session`. A program without it builds the same
  closed program, digest and effect identities, and a composed call's prompt bytes are unchanged.

- **agy fork, and two-turn forks.** `:fork-session` with `:delivery :two-turn` compiles (before:
  `provider_result_session_two_turn_unsupported`, which now covers `:continue-session` only, also in the
  independent checker); bound to Claude or Codex, such a call is refused at preflight
  (`provider_session_fork_unsupported`) before any launch or memo row, so no program that compiled
  before changes behaviour. `:fork-session` on `agy` and `agy_metered` runs the TUI fork step instead of
  being refused `provider_session_fork_unsupported` ([providers](providers.md#agy-fork)). Its steps
  record the new rendering `file/2-absolute`, which no step selected before; every other call keeps its
  rendering, and no closed program, digest or effect identity of compiling source moves.

- **The result path a provider is sent.** The prompt sent to a provider call or agent turn launched outside the
  workspace root (`:workspace`), and its attempt's `prompt.txt`, carry the result file's absolute path on the
  output contract's `- path:` line (before: the workspace-relative path, which `agy` resolved against its launch
  directory). The digested and journaled prompt keeps the
  workspace-relative line, so `input_parts`, input digests, effect identities and recorded runs are unchanged. A
  run recorded before the change resumes as it is: a failed `:workspace` step, such as an `orchestrator review`
  folder whose Gemini seat failed `provider_result_missing`, is launched again with the same input digest and is now
  sent the absolute path, so `orchestrator review --resume DIR` can complete such a review.

- **E1, an effect inside a value.** A record or variant field, a list element, a
  `path/join-under` child, a `list/map` or `list/map-effect` source and an `:on-exhausted` value
  may hold an effect when every part of the value is simple, and a `continue` value and a `match`
  subject may hold one under the same exceptions; before, each of these places refused any effect.
  What counts as simple, the order of evaluation, the refusal codes (unchanged from before for
  every value that is not simple) and the places where nothing new is admitted (the body of a
  `let-proc` local; an argument of a procedure or function call) are stated in the
  [frontend specification](../docs/design/workflow_lisp_frontend_specification.md), section 16.3.
  The effect names of an admitted program are the same whether the value is bound with `let*`
  first or written in place. Every program that compiled before keeps its closed program, digest
  and identities, and its recorded runs resume.

- **Defect backlog, crashes made to build or refused by name.** Source that passed typecheck and
  then stopped with `compiler_defect` now builds, or is refused with a named code
  ([defect backlog plan](../docs/plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md)):
  - a `let-proc` local whose body is a loop with state, or a serial map, in the binding-list
    spelling, builds and runs (Task TD5);
  - a variant field read of a name subject inside its arm, `(match u ((A a) u.n) …)`, builds
    and reads the arm's variant (TD2; frontend specification §11);
  - a pure `match` as a loop's `:max` or `:state` or a serial map's `:max`, and a pure value with
    a `match` in it there that did not build (`(if c (match …) 4)`, `(let* ((k 1)) (match …))`,
    a `cond` or a pure procedure call holding a `match`, a loop as `:state`, a nested `:max`),
    build and run; a value with a `match` in it that built before, such as a record, keeps its
    program (TD1, D4);
  - a `match` subject whose effect lowers to a join (a procedure call or a `let*` whose argument
    or binding holds an effect under a conditional, a loop or beside a pure `match`, or a `cond`
    choosing one) builds and runs as its `let*`-bound spelling (TD1, D20; §16.3);
  - a `match` subject holding a `cond` outside a `let-proc` local's body, pure or not, builds:
    directly, in a call argument, a variant field, a `let*` binding or body, an `if` branch or
    condition, an `and` operand or a macro expansion, and with it a `list/map` or
    `list/map-effect` in the subject's argument (TD1; §16.3). The open subject shapes §16.3
    lists still end in `compiler_defect` (a subject with a map and no `cond` builds since the entry
    below);
  - a `continue` value that is an `if` whose branch is an `if` or `cond` holding a command or an
    effectful call of a workflow, a `defproc` or a `let-proc` local is refused with
    `effect_not_permitted` (TD1, D19; §16.3);
  - a `done` or `continue` as the value of a `let*` binding is refused by the build with
    `loop_recur_contract_invalid` (D21; §13.1); so is one, or a form every branch of which is one,
    as the elements of a `list` or the body of a `list/map` or `list/map-effect`, which crashed in
    typecheck: a program that crashed is now refused, and nothing that compiled changes (D22;
    §13.1; `tests/test_workflow_lisp_d22_differential.py`);
  - a `let-proc` local that captures a `proc-ref`, or a role bound with `bind-proc` over one whose
    bound values are literals or names, builds from target 2.39 when it is called by name, is a
    map body or is passed by `proc-ref`, and runs to the value of the same uses written with the
    reference (TD6, D10, D11; frontend specification §7.8). Where a name the role reads is bound
    again between the role and the local, the local keeps its capture parameters and builds, or
    ends in `compiler_defect`, exactly as before (rows `D10-rebound-*`).

  Every program that compiled before keeps its closed program, digest and identities, and its
  recorded runs resume; a differential corpus test over the shapes around these fixes and every
  loop and map operand position holds the digests and refusal codes read on `main` before them,
  pins the digest of each program the fixes newly build, and runs a fixed sample of those against
  the value of its `let*`-bound spelling on `main` (`tests/test_workflow_lisp_td21_differential.py`).

- **Staged-workflow authoring Task 0b, the defects the seeds meet.** Source the language admits
  that stopped with `compiler_defect`, or was refused with `procedure_call_unknown` naming the
  compiler's own specialization or with `list_empty_type_context_required`, now builds; two
  refusals change code
  ([staged-workflow authoring plan](../docs/plans/2026-11-13-staged-workflow-authoring-revisions-plan.md)):
  - a `let*` in a pure `list/map` body whose value reads the map's binder, written there or put
    there by a `match` in an `if`, `cond`, `and`, `or` or `not` condition, builds and runs in a loop
    body, a parallel map body and a `match` arm there, as does a `let-proc` local in such a body
    that captures the binder. In a loop that holds a command, a pure map body that passes the
    binder to a `defproc`, a generic procedure, a `defun` or a `let-proc` local, or that holds a
    `bind-proc` over the binder (row D29) or over another value, builds too, in an `if` condition
    and as the `done` value; in an `if` condition also a body that reads a
    field of the binder after a tag test or is a `match` on it (D1; frontend specification §10.3);
  - a `match` whose subject holds a list (with `:of` or without) or a `list/map` outside every
    `let-proc` form of the subject builds and runs as its `let*`-bound spelling, wherever the `match` is written (a
    `defun` and a local's body included), also with an empty `(list)` in an arm whose position
    states its type; `(match (mk (list)) …)`, before `list_empty_type_context_required`, is one of
    them. A list in a `let-proc` form of the subject, the local's call included, keeps the program
    it had. The open subject shapes §16.3 lists still end in `compiler_defect` (D2; §11, §16.3);
  - a generic procedure called in a serial `list/map-effect` body or `:max`, before
    `procedure_call_unknown` naming the compiler's specialization, builds and runs once per item;
    a recursive one there is refused with `parametric_specialization_cycle`, the code it has
    outside a map, instead. A `let-proc` local that captures a name bound to a generic call is
    refused with `procedure_call_unknown` as before (D3; §10.3, §7.8);
  - a `bind-proc` whose value reads a parameter of the procedure without effects it is written in,
    passed to a `ProcRef` parameter, was `procedure_lowering_unresolved` and is
    `proc_ref_binding_parameter_unsupported` (D5, not fixed by this change; admitted, except at a
    call the expansion keeps, by the entry *Bound values and captures read in an expanded
    procedure* below; §7.8).

  Every program that compiled before keeps its closed program, digest and identities, and its
  recorded runs resume; a differential corpus test over these shapes, their neighbours and the
  probe programs of the task's review and re-review holds the digests and refusal codes read on `main` before
  the change, pins the outcome of each program that moved, and runs every newly built program
  against the value of its `let*`-bound spelling, or of a spelling without the fixed form, on
  `main` (`tests/test_workflow_lisp_staged_authoring_differential.py`).

- **L, the typed list literal.** `(list :of T item…)` writes a list's item type, at every target,
  in every position; it was refused (`keyword_argument_invalid`). An empty `(list)` passed to a
  `defun` or written as a `continue` value takes its type from the parameter or the loop state; it
  was refused (`list_empty_type_context_required`); a `continue` value of another type keeps
  `loop_recur_continue_type_mismatch`. A value's name after `:of` is not a type (`type_unknown`).
  Where the position states `List[T]`,
  `(list :of T …)` builds the closed program, digest and effect identities of the list without
  `:of`. A list element that holds an effect is admitted and refused as in a list without `:of`.
  Every program that compiled before keeps its closed program, digest and identities.
- **P1, a prompt application is a value.** `(name :slot value …)`, with `name` a visible
  `defprompt` declared `-> T`, is an application of type `Prompt[T]` wherever it is written, unless
  `name` is also a language form or an operator; `(name)` is the application only when no binding,
  procedure, function or `let-proc` local has that name. Nothing consumes a prompt value yet:
  outside the `:prompt` of `provider-result` and a `request-input` question, each position (a
  binding, a field, a list element, loop state, an `if` or `match` value, a result, a call argument,
  a workflow input) refuses with `prompt_value_escape`, after the fills are checked; before it was
  `procedure_call_unknown`, or `keyword_argument_invalid` where a binding or procedure has the
  prompt's name. `(name)` with slots outside `:prompt` is `prompt_slot_undischarged`, as inside it.
  Where no declared or imported type is named `Prompt`, `Prompt[T]` is the type of a `defproc`
  parameter only: such a procedure builds when it is not called; in a record or union field, inside
  `List`, `Optional`, `Map` or `ProcRef`, in a `defworkflow`, `defun` or `let-proc` signature or as a
  result type it is `prompt_value_escape` (before `generic_union_not_generic`). The `:prompt` of a
  composed call that names such a parameter stays `frontend_parse_error`, which the change that
  consumes prompt values replaces; the `:prompt` of a phased call that names one is
  `provider_phased_delivery_policy_invalid`, and a `request-input` question that names one is
  `prompt_value_escape` at the name, whether or not the procedure is reached. A `request-input`
  whose question is a prompt application, written as a `match` subject, which ended in
  `compiler_defect`, builds as the same request bound by `let*` does. A user's own type named `Prompt` or `Provider`, and a type parameter named `Prompt`, keeps
  its meaning. A provider extern that the closed build's lowering reads as a value, which ended in
  `compiler_defect` (a `let*` binding, a record or variant field, an `if`, `cond` or `match` value, a
  result, a procedure or `defun` argument, a call through a `bind-proc` reference over it), is
  `prompt_value_escape`, located at the provider's name in the file that holds it, inside an inlined
  or imported procedure too. The refusal is raised where that lowering failed, so a provider it never
  reads (an uncalled `bind-proc` over one, an unreached definition) builds as before; where a binder
  or parameter of the program has the extern's name, the failure stays `compiler_defect`; a provider
  as a list element or a workflow `call` input keeps its typecheck refusal. Every program that
  compiled before keeps its closed program, digest and identities.
- **P2, `Prompt[T]` and `Provider` parameters.** A call of a `defproc` with a parameter of type
  `Prompt[T]` or of the built-in `Provider` builds one procedure per procedure, type arguments,
  prompt declaration (with its fill types) and provider extern, in the called procedure's module;
  its parameters are the value parameters and one per fill, and its declared name carries the
  prompt's qualified name and the extern's name (`wrap<m::ask@providers.a>`), so a call through it
  has the identity of the call written in place followed by that procedure's frame. The argument
  of a `Prompt[T]` parameter is a prompt application written at the call or such a parameter passed
  on; that of a `Provider` parameter is a provider extern's name or such a parameter passed on;
  anything else is `prompt_value_escape` (for a provider, before: `compiler_defect` in reached code).
  The `:prompt` of a composed call may name a `Prompt[T]` parameter and its provider a `Provider`
  parameter (before: `frontend_parse_error` and `provider_result_provider_invalid`); a `:prompt` that
  names another binding without `:inputs` and `:returns` is `provider_result_prompt_invalid`
  (before: `frontend_parse_error`). A `Provider` parameter used as a value in a called procedure is
  `prompt_value_escape`. A phased call and a `request-input` question keep their refusals of a
  prompt parameter. A procedure with such parameters that is not called builds as before. A
  provider extern used as a value is refused by what typecheck resolved its name to, so a binder
  spelled like the extern elsewhere in the program no longer turns that refusal into
  `compiler_defect`. Every program that compiled before keeps its closed program, digest and
  identities.
- **P3, a reference over a generic procedure is called where it is bound.** In a `let*`,
  `(name (bind-proc (proc-ref g) :x operand …))` with `g` a generic procedure may be called by name in
  the scope of that `let*` (before: `type_mismatch`, or `prompt_value_escape` for a prompt argument):
  the call is the direct call of `g` with the bound operands and the call's arguments, and infers
  `g`'s type parameters from them, so one role binding over `ask`-like wrappers is called with
  prompts of several result types. The `let*` first binds each operand that is not a literal, a
  provider extern's name or a `Prompt[T]` or `Provider` parameter once, under a compiler name, just
  before the reference: an operand with an effect runs once, at the binding, and a name rebound
  before a call does not change what the call reads. Only a reference that is called is rewritten,
  and, when the `let*` binds an operand so, only a call by the name the reference is bound under:
  a call through an alias of it keeps the refusal it had (`type_mismatch`, or
  `prompt_value_escape` with a prompt argument). An alias of a reference whose operands are all
  literals, extern names or such parameters is called as the reference is.
  Passing such a reference to a `ProcRef` parameter stays `proc_ref_signature_invalid`, binding an
  argument whose type is a type parameter `proc_ref_binding_type_invalid`, and a prompt (in reached
  code, a provider) as a type parameter's argument `prompt_value_escape`. A `match` subject that calls through such a
  reference builds. `proc_lowering_cycle` and `procedure_return_type_invalid` name a procedure
  specialized for a prompt or provider as declared (`m::rw<m::ask@providers.a>`), not by an internal
  name. Inside a `let-proc` local, a call through such a reference of the enclosing scope with a
  provider bound (an extern's name or a `Provider` parameter) keeps the refusal it had
  (`prompt_value_escape`, or `type_mismatch` with no prompt argument; record row
  let-proc-role-capture). The compiler's names for pre-bound operands and for P2's fill parameters
  hold `;`, which ends a token, so no authored name is spelled like one: an authored binding or
  parameter named `%bound__f__x` or `%prompt__0__0` is an ordinary name. A wrapper whose authored
  parameter was spelled like a fill parameter, which compiled to a call that read the fill for the
  parameter (P2), now compiles to the program it was written as; every other program that compiled
  before keeps its closed program, digest and identities.
- **P5, `std/ask`.** The packaged library gains the module `std/ask` (before: `module_not_found`),
  which exports `ask`, `:forall (T) ((who Provider) (model String) (effort String) (timeout Int)
  (prompt Prompt[T])) -> T`, one `provider-result` with those four options and that prompt. A role
  is `(bind-proc (proc-ref ask) :who … :model … :effort … :timeout …)` bound by `let*`; each call's
  specialization belongs to `std/ask` (`std/ask::ask<m::work@providers.coder>`). No module or
  definition of a program that compiled before changes.
- **A loop state or `match` arm binder hides a bound argument of its name.** In a procedure
  specialized for a `bind-proc` bound value or a `ProcRef` argument, a `loop/recur` state (binder
  or `fn` form, a macro's included) or an arm binder that reuses that parameter's name now reads
  its own value in its scope, as `let*` and the map binders already did: a program that compiled
  to the bound value there (`9` where `2` is right, rows `bound-argument-*` of the
  [defect backlog plan](../docs/plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md)) now
  computes the right value under a new digest, and one that crashed builds. It is a correction of
  a silent wrong value; every other program keeps its closed program, digest and identities.
- **A role with a provider extern bound is called inside a `let-proc` local.** A local that calls a
  reference of the enclosing scope copies it into its own body; a provider extern's name the
  reference binds is now read there as the extern instead of becoming a capture of the local. A
  call through a role (P3) with an extern's name bound, made in a local, builds (before:
  `prompt_value_escape`, or `type_mismatch` with no prompt argument; row let-proc-role-capture); the
  same call through a reference over a procedure that is not generic is `prompt_value_escape`, as
  outside a local (before: `compiler_defect`; row let-proc-provider-capture). A role whose provider
  is a `Provider` parameter, or one the local keeps as a capture because the extern's name is bound
  again before the local, keeps that refusal. In a procedure specialized for a provider, a role
  bound from its `Provider` parameter and called where an inner binder gives that parameter's name
  another type is `prompt_value_escape` (before: `compiler_defect`; row
  role-provider-parameter-shadowed); the procedure, not called, builds as before. A local passed a
  `Provider` it captured (a parameter of its procedure) is `prompt_value_escape` at the local's call
  (before: `compiler_defect`; row let-proc-provider-parameter-capture). A local that captures a
  role's pre-bound operand now reads it by its compiler name, which holds where the `bind-proc` is
  written (and each macro expansion it came from), not by the expression it was bound to: a name
  that expression reads, bound again between the local and the local's call, or a second role bound
  under the same name, no longer changes the call. A program that binds `:model m` without `:who`,
  calls the role in a local, and binds `m` again before the local's call now launches the model
  bound at the role, where it launched the rebound one before. Such a program, and any program
  whose local calls a role with an operand bound from a name or an expression, compiles under a new
  digest, so `resume` of a run of it recorded before this change refuses with
  `resume_program_changed`: start a new run. Every other program that compiled before keeps its
  closed program, digest and identities. This correction, the correction of a loop state or
  `match` arm binder that hides a bound argument, above, and the six below that move digests break
  resume of recorded runs under rule 3 of [Targets and identity](#targets-and-identity), with no
  resume proof: package `0.4.0` is the minor version that breaks them, `v0.3.0` is the last release
  that resumes them, and each has a row in the [compatibility table](#compatibility-table).
- **A `let-proc` local called by name reads each capture where the local is written.** A local
  called by name (or through a `let*` name bound to it and called) passed each capture the
  expression its name was bound to, read where the local was called: a name that expression read,
  or the captured name itself, bound again between the binding and the call changed the value
  (`100` where `1` is right, row let-proc-alias-capture-rebound and its neighbours), and an
  expression with an effect or a record ended in `compiler_defect` (rows let-proc-effect-capture,
  `D24`, finding T9.6). The call now reads the captured binder, as a local passed with `proc-ref`
  already did; a binder hidden at the call by another of its name is kept before it. A program
  whose local with an effect, called so, captures a `let*` name bound to something other than a
  literal (another name, a field read, a computed value, an effect's result), or captures a name
  with no `let*` value (a parameter, a loop state, an arm binder) that is bound again before the
  call, compiles under a new digest, so `resume` of a run of it recorded before this change refuses
  with `resume_program_changed`: start a new run. A captured `let*` name bound to a literal and
  bound again before the call keeps its digest, and so does a local with no effect. A local that
  captures a `Provider` parameter of a procedure expanded into its caller (called with a `Provider`
  parameter passed on, for example) is `prompt_value_escape` at that procedure's call, also in a
  procedure no call reaches (before: `compiler_defect`; row
  let-proc-provider-parameter-capture-forwarded); where that local is passed with `proc-ref`, the
  code changes from `proc_ref_binding_parameter_unsupported` to `prompt_value_escape` (row
  let-proc-provider-parameter-capture-passed-forwarded). Every other program that compiled before
  keeps its closed program, digest and identities.
- **A captured effect's result is read, not run again, when its local is passed.** A `let-proc`
  local that captures a name holding an effect's result (a command, a procedure with an effect, an
  `if` or a loop with one, a provider or role call), passed with `proc-ref` to a procedure, ran
  that effect again at the call: once more for each `proc-ref` written in an operand, a `let*`
  value, an `if` branch or a loop body, and once more where a procedure maps or loops over it; a
  provider was launched twice (rows let-proc-effect-capture-passed and its neighbours). The value
  was right; the command log and the provider launches were not. The build's elaboration now
  treats such a bound value as the binder's, as the closed program already did, so the effect runs
  once. Such a program compiles under a new digest, so `resume` of a run of it recorded before this
  change refuses with `resume_program_changed`: start a new run. A local called by name twice in an
  operand, or passed into a `list/map-effect` body, built nothing before (`compiler_defect` or
  `procedure_lowering_unresolved`) and now builds. The same elaboration change corrects the two
  loop shapes below, which move digests of their own; besides those three, every program that
  compiled before keeps its closed program, digest and identities: over 2,432 generated programs
  the digest moved only where the effect had run again, the TD21, staged-authoring and let-proc
  capture corpora keep theirs, and the experiments inventory is unchanged.
- **A loop written as an operand or a map body runs its body's effects inside the loop.** A
  `loop/recur` written as an operand of an operator (directly or in the `done` value of another
  loop there), or as the body of a `list/map-effect` (the map body itself or a `let*` value in it,
  whatever encloses the map), ran the command its body ends with outside the loop: also at zero
  rounds, before an `:on-exhausted` effect that then ran after a `done`, and out of order. For
  example `(+ 1 (loop/recur ((t 0)) :max 2 :on-exhausted 0 (done (loop/recur ((u t)) :max (- 1 1)
  :on-exhausted <command ex> (done <command i>)))))` logged `i ex` and now logs `ex`, as
  [specification 16.3](../docs/design/workflow_lisp_frontend_specification.md#163-effect-placement) states (an effect runs once
  per loop round); the value was right (rows loop-body-effect-outside-loop and its
  neighbours). A nested loop used as an operand that crashed (`D7`, `D7-hoisted`) now builds, and
  one that built moves its digest even where its log is unchanged (with `:max 1` above, `i` on
  both sides). Such a program compiles under a new digest, so `resume` of a run of it recorded
  before this change refuses with `resume_program_changed`: start a new run. A loop inside an
  operator within the map body, or bound by `let*` outside it, was already right and keeps its
  digest (two programs of the D22 corpus move).
- **A loop in an operand evaluates its head in the order the specification gives.** A
  `loop/recur` written as an operand (also in another loop's `done` operand) whose `:state` and
  `:max` both hold effects ran `:max` first. The binder form now evaluates `:state` before `:max`,
  and the `fn` form in its written order, as the same loop bound by `let*` or passed as a call
  argument already did: `(+ <command A> (loop/recur ((s <command Bs>)) :max <command Bm> …))`
  logged `A Bm Bs` and now logs `A Bs Bm` (rows loop-head-order-operand and -fn). Such a program
  compiles under a new digest, so `resume` of a run of it recorded before this change refuses with
  `resume_program_changed`: start a new run.
- **A `let-proc` local that captures a `Provider` binder is refused at the local.** A local whose
  captures include a `Provider` parameter of its procedure or a `let*` name bound to a provider (an
  extern's name included) is `prompt_value_escape`, with the diagnostic at the local's binding
  (`(g ((t String)) -> … )` in its `let-proc`) where it was at the local's call or at the call of
  the procedure holding it. Codes change: such a local passed with `proc-ref` from a procedure
  called with an extern was `proc_ref_binding_parameter_unsupported`; one in a procedure called
  with an extern that captures another parameter too, or is called in a `list/map-effect` body, or
  captures a `let*` name bound to an extern, was `compiler_defect`. Because the check runs where the
  local is typed, a program with two errors may now report `prompt_value_escape` first where it
  reported another code (`name_unknown`, for example). A program that built before and
  is refused now holds such a local that is never called, or sits in a procedure no call reaches:
  it could not be called without the refusal (rows let-proc-provider-parameter-capture-uncalled,
  -unreached). No program that is still built changes its closed program, digest or identities.
- **A `let-proc` local called by name reads a computed capture from its binder only.** A local
  with an effect, called by name (directly, twice in an operand, through a `let*` or in an `if`
  branch), that captures a `let*` name bound to a value computed from another name also prepared
  that value again from its expression where the local was called. With an effect in the value (an
  `if`, `match` or `cond` with one in a branch or its condition, a `let*` with one), the program
  built and its run stopped with `checked command has no argv transport` (rows
  let-proc-effect-capture-if-called, -twice and their neighbours); now it runs, the effect once.
  With a pure value (`(+ k 1)`, a record, a field read such as `a.n`, a pure `if` or `match`) the second computation was dead
  and the run was right. Both kinds compile under a new digest, so `resume` of a run of one
  recorded before this change refuses with `resume_program_changed`: start a new run. A local with
  no effect, a capture bound to a literal, a name or an effect itself, and a local passed with
  `proc-ref` keep their digests: over 504 generated programs the digest moved for 120 (the 72 that
  stopped and 48 pure ones), and the experiments inventory and the corpora are unchanged.
- **A `let-proc` local that is never referenced copies a role it captures.** A local over a role
  bound outside it with a provider extern's name (`(bind-proc (proc-ref role) :who providers.review
  …)`), never called, kept the role as a capture parameter and was refused `prompt_value_escape`
  at its call of the role; the same local called ran (row let-proc-extern-role-uncalled, also a
  group member never called, the role's name bound again after the local, in a procedure). Every
  local now copies the role into its body, as a called one did, and such a program builds. No
  program that built before changes its closed program, digest or identities (over 363 generated
  programs, and the experiments inventory).
- **A specialization is named by the binder its bound value reads.** The procedure the compiler
  makes for a `let-proc` local's captures, or for a `bind-proc`, was named from the spelling of
  each bound value (`name:k`). A procedure with no effect is expanded where it is called, and the
  expansion renames its parameters, so inside it a local or a role over a parameter, or over a
  `let*` name read from one, asked for a specialization under another name and stopped with
  `compiler_defect` (`KeyError` in `compiler.py:_compile_stage3_graph`): for example
  `(defproc pan ((k Int) (x Int)) -> Int (let-proc ((h ((v Int)) -> Int (+ v k))) (h x)))` called
  as `(pan 1 n)` (rows `D25`, `D25-plain`, `D10-input-pure`, `D10-literal-let-pure`,
  let-proc-string-capture-in-provider-procedure; a local or a role called by name, twice, through
  a `let*` or in an `if`, in such a procedure or in a local with no effect, also through a second
  procedure, a generic one or a macro). A bound value with a binder is now named by that binder,
  and those rows build and run; a local whose result is passed to a role as its model stays a
  `compiler_defect`, another one (row let-proc-local-result-as-role-model). A `bind-proc` whose
  bound value is computed (`(+ v 1)`) has no binder and keeps the crash. A `bind-proc` or a local
  whose bound value reads a parameter of the expanded procedure, passed to a `ProcRef` parameter,
  stays refused with `proc_ref_binding_parameter_unsupported` (`E8`). Keying by binder also
  separates two `bind-proc`s of one procedure with no effect over the same spelling of a name bound
  again between them (a workflow input bound again by `let*`, a nested `let*`, a loop state), both
  passed to a `ProcRef` parameter, in a workflow or a procedure: keyed by spelling they shared one
  specialization, and the second read the first binding, against [specification 7.8](../docs/design/workflow_lisp_frontend_specification.md#78-procedure-references)
  (a later binding of a name a bound value reads does not change the value). For example
  `(let* ((k 3) (r1 (bind-proc (proc-ref add) :n k))) (let* ((k 100) (r2 (bind-proc (proc-ref add)
  :n k))) (+ (ap r1 1) (* 1000 (ap r2 1)))))` ran to 4004 and now runs to 101004, and the model
  passed through two such references launched `hainet` where `sonnet` was bound (rows
  bind-proc-rebound-name-passed, -models). Such a run was wrong before; the program compiles
  under a new digest, so `resume` of a run of it recorded before this change refuses with
  `resume_program_changed`: start a new run. With an effect in the procedure or in the one taking
  the references the program crashed before and now runs right. No other program that built
  before changes its closed program, digest or identities (the experiments inventory, the defect
  record's rows, the let-proc capture corpus and the generated programs compared).
- **Bound values and captures read in an expanded procedure.** Four changes admit source that
  stopped with `compiler_defect` or was refused, among them the shapes the entry above left open.
  A role's model or task that is an `if` the build cannot decide (a procedure's result computed
  with a local, a `let*` name bound to such an `if`) runs and launches the model chosen at run time
  (rows let-proc-local-result-as-role-model, role-model-*). A local that captures an effect's
  result, called in an `if` condition or a `list/map-effect` body, or passed to a procedure that
  calls it in a loop's condition, and a `let*`-bound `bind-proc` whose bound value holds an effect,
  written inside an operand or as a map body, run, the effect once where the value is evaluated
  (rows T9.1-*, let-proc-role-result-capture-passed-loop-in-procedure). In a procedure with no
  effect, a `bind-proc` whose bound value is computed (`(+ v 1)`) or a field of a parameter, called
  by name, runs (rows T9.5-*, E8-computed-literal). A `bind-proc` or a local whose bound or captured
  value reads a parameter of such a procedure, passed to a `ProcRef` parameter of a procedure the
  expansion copies into its caller, runs to the value read where it is written, also with two
  procedures of one name in two modules, through a procedure with a `ProcRef` parameter, and for a
  local's own parameter; so does a local capturing a parameter bound again before its call, and an
  argument `bind-proc` over a workflow input (rows E8, E8-let, E8-local, E8-same-name-module,
  let-proc-alias-capture-rebound-pure-parameter, procref-parameter-bound-call,
  local-parameter-reference-passed and their neighbours, E23-input). The shapes that stay refused or crash are the
  open-defect table of
  [specification 7.8](../docs/design/workflow_lisp_frontend_specification.md#78-procedure-references).
  No program that compiled before and still compiles changes its closed program, digest or
  identities: differentials of 1,800 to 6,100 generated programs per change, each built and run on
  the base and the change, found none that compiled and moved and none refused that now crashes
  beyond the exception below, and the invariant scripts (`scripts/invariants`, compile corpus and
  digest table) are byte-identical on both sides. Three exceptions to "only source refused before":
  - nine programs that compiled and ran to a wrong value are refused `name_unknown`: an argument
    `bind-proc` over a name `k`, passed to a procedure that binds `k` only in its body (a `let*`, a
    loop state, a `list/map-effect` item), read that binding (`1001` or `[2]` where `3` or `[3]` is
    right; rows kept-callee-let-binds-name-input, kept-callee-map-binds-name-input, W.arg.ploop).
    Such a program no longer compiles, so `resume` of a run of it refuses at its fresh build
    ([resume preflight](cli.md#resume-preflight-precedence), step 7: compile errors refuse);
    `v0.4.0` continues the run with the behaviour it was recorded with. Bind the `bind-proc` with
    `let*` and pass the name;
  - one refused program now crashes: a procedure of another module whose `let-proc` local captures
    its own parameter, given an argument `bind-proc` over a workflow input named `a` (row
    c-mod-lib-local-input). It was refused only because of the input's name; spelled otherwise it
    crashed before too;
  - refusals change code, each still a refusal: an argument `bind-proc` over a computed value that
    reads a `let*` name in a procedure, `procedure_lowering_unresolved` to `name_unknown`; an
    argument `bind-proc` over a workflow input passed to a procedure with an effect that binds the
    name in a `match` arm, `pure_expr_operand_type_mismatch` to `name_unknown`; one hook call of a
    `let-proc` local without declared types, `proc_ref_binding_parameter_unsupported` to
    `name_unknown`; and one program of three modules, to `procedure_call_unknown`.
- **A procedure called with a literal reads its parameter through a reference or a local.** A
  `defproc` with an effect, or one passing a reference to a procedure with an effect, called with a
  literal argument, whose body calls a `let*`-bound
  `bind-proc` or a `let-proc` local that reads the parameter, or passes one bound with `let*`
  (directly, through a field, after the name is bound again, in an `if` condition, an operand or a
  map body), stopped with
  `compiler_defect` (`Renamer.ref` or `resolved_binding_name`); with a workflow input it ran. So
  did a procedure with an effect reading a field of a record a `bind-proc` binds (row D26). For
  example `(defproc p ((v Int)) -> Int (+ (command-result ...) (let* ((r (bind-proc (proc-ref add)
  :n v))) (r 1))))` called as `(p 1)` (rows effect-literal-*, D26, D10-literal-let,
  E8-same-name-module-effect and its same-module spelling, bound-record-field-effect). Such a program
  now builds and runs, the capture reading the literal. So does a local capturing the parameter passed
  as `(proc-ref g)` to a procedure with an effect, also to one whose parameter has the captured name
  or that maps the reference in `list/map-effect` (rows effect-literal-local-passed-effect-consumer,
  effect-literal-local-passed-consumer-parameter, effect-literal-local-passed-map-consumer). An
  argument `bind-proc` over the literal parameter, or over such a local, keeps the crash (rows
  effect-literal-argument-bind-proc, effect-literal-argument-bind-proc-local; bind the reference with
  `let*`, then pass the name). No program that compiled before changes its closed program, digest or identities: a
  differential of 10,512 generated programs built and run on the base and the change found none that
  compiled and moved, no refusal that now crashes or changes code, and none that builds and fails at
  run, and a differential of 17,784 programs for the passed local found the same; the invariant scripts are
  byte-identical on both sides. Where such a procedure is also given an
  argument `bind-proc` whose bound value reads a caller's name equal to its parameter's (the name or
  a value computed from it), which it would read as its own parameter (the `bound-argument-consumer-parameter` defect of
  [specification 7.8](../docs/design/workflow_lisp_frontend_specification.md#78-procedure-references)),
  the program, which crashed before, is refused `proc_ref_binding_parameter_unsupported` (rows
  effect-literal-argument-consumer-parameter, -computed, -computed-local, -computed-procedure); bind the `bind-proc` with `let*`, then pass the name.
  Since the passed-local change this also refuses such a procedure that never calls that argument
  and passes a local capturing its parameter (row effect-literal-local-passed-beside-uncalled-argument; it crashed before).
- **A local capturing a name bound to a literal, passed to a procedure with an effect.** A `let-proc`
  local whose body reads a `let*` name bound to a literal (also one that hides the procedure's
  parameter, or read beside a captured parameter), passed as `(proc-ref g)` (directly, bound with
  `let*`, twice, also called) to a `defproc` with an effect, or one that maps it in `list/map-effect`,
  stopped with `compiler_defect` (`CommandScopeContext.bind`), with a literal or a workflow input
  argument alike; passed to a pure procedure it ran. For example `(defproc p ((v Int)) -> Int (let*
  ((u 5)) (let-proc ((g ((x Int)) -> Int (+ x u))) (apey (proc-ref g) 10))))`, `apey` running a
  command. Such a program now builds and runs when the local is in the entry module, the capture
  reading the literal where the procedure it is passed to copies the local into its own body (rows
  let-proc-literal-binder-passed-*). A local in an imported module keeps the crash (rows
  let-proc-literal-binder-imported*): that module is compiled before the modules that import it. So
  does a program that also passes a `bind-proc` written as an argument whose bound value reads a
  name the procedure it is passed to binds (its parameter, or a binder in its body), which would
  read its own binding (the `bound-argument-consumer-parameter` defect of
  [specification 7.8](../docs/design/workflow_lisp_frontend_specification.md#78-procedure-references);
  row let-proc-literal-binder-passed-beside-consumer-parameter); the check covers every procedure of
  the program, so it also keeps the crash where such an argument goes to a pure procedure or is
  nested. No program that compiled before changes its closed program, digest, value or log, and no
  refusal changes: a differential of 39,355 generated programs built and run on the base and the
  change found none that compiled and moved, no refusal that now crashes or changes code, none that
  builds and fails at run, and no crash that became a wrong value; the invariant scripts are
  byte-identical on both sides.
- **A local capturing a `match` arm binder.** A `let-proc` local whose body reads an arm binder (a
  field `a.n`, a nested field `a.r.n`, the binder through a `let*` alias, the binders of nested
  `match` forms, in a loop, a `list/map` or an `if`; called, passed, bound with `let*`, under
  `bind-proc`, mapped in `list/map-effect`), for example `(match (variant U A :n 7) ((A a) (let-proc
  ((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0))`, stopped with `compiler_defect` in typecheck
  (`AttributeError`: an arm binder's type has no name). Such a program now builds and runs (rows
  let-proc-arm-binder-field-capture, -nested-field, -passed-effect-consumer, -nested-match,
  -in-procedure, -imported-union) in a workflow, in a procedure with or without an effect, in a
  pure procedure copied into its caller and with the union of an imported module, when no command
  shares the expression that holds the `match` and the `match` is not in an `if` condition. There
  the local still stops with `compiler_defect`, now in elaboration (rows
  let-proc-arm-binder-beside-command, -if-condition; bind the command's result, or the field, to a
  `let*` name first; it builds since the next change, but for a `match` in a procedure whose name another
  module also defines). Some are refused instead, with the code the base gives the same program with
  the field bound to a `let*` name first: a local called by name in a procedure of an imported
  module (`proc_ref_unknown`), a local whose body is a loop passed to a pure procedure
  (`procedure_call_unknown`), a call in a pure `list/map` (`list_map_body_effect_forbidden`), an
  argument `bind-proc` over a field (`name_unknown`). An argument `bind-proc` whose bound value reads
  a field of an arm binder that hides an `Int` parameter is refused `record_field_unknown`, as the
  base refuses the program without the local. An arm binder that hides a `let*` name passes the
  hidden name's value as the capture: called, the local is refused `proc_ref_binding_type_invalid`;
  passed with `(proc-ref g)`, it runs for some hidden unions and records, a hidden `Int` is refused
  `record_field_unknown`, and other spellings stop with `compiler_defect` at another site (rows
  let-proc-arm-binder-hides-let, -hides-int-passed; name the arm binder otherwise). No program that compiled before changes its closed program, digest, value or log, and
  no refusal changes: a differential of 11,225 generated programs built and run on the base and the
  change found none that compiled and moved, no refusal that now crashes or changes code, none that
  builds and fails at run, and no crash that became a wrong value; the invariant scripts are
  byte-identical on both sides.
- **A `bind-proc` over a computed value, passed to a procedure with an effect.** A `bind-proc` bound by `let*`
  over a computed value that reads a name (`(+ v 1)`, an `if`, a `let*`, a field `b.n` or an arm binder's
  `a.n`, a record), passed to a `defproc` with an effect or one that maps it in `list/map-effect`, from a
  workflow or a procedure, stopped with `compiler_defect` (`CommandScopeContext.bind`); bound to a `let*` name
  first it ran. For example `(let* ((r (bind-proc (proc-ref add) :n (+ v 1)))) (ape r 7))`, `ape` running a
  command. Such a program now builds and runs, the value computed where the `bind-proc` is written (rows
  computed-capture-kept-callee, -effect-consumer, -field-effect-consumer, -if-effect-consumer,
  -effect-consumer-in-procedure, -arm-field-effect-consumer). So does a workflow's `let-proc` local that captures
  such a reference, called by name or passed to a pure procedure (rows computed-capture-local-passed,
  -local-passed-input, -local-called). Not changed: a `bind-proc` that a macro template writes, a callee that
  copies in a procedure of another module named like the creator, and a record of an imported type passed through
  a procedure of that module still stop or are refused as before (rows computed-capture-macro-written,
  -same-name-helper, -imported-record-via). Passed to a procedure with an effect, a loop or a mapping one, such a
  local is now refused `procedure_call_unknown`, the code given when the bound value holds an effect, where it
  stopped with `compiler_defect` or was refused with another code; with a bound value that reads no name it still
  stops (row computed-capture-local-passed-effect-consumer); written in a procedure it stops or is refused
  `procedure_lowering_unresolved`. A few other such programs that crashed are refused
  `proc_ref_binding_parameter_unsupported`. A record bound value passed directly to a procedure in an imported
  module, refused `type_unknown` before, now builds in some spellings. No program that compiled before changes its
  closed program, digest, value or log: two differentials, of 20,634 and of 12,354 generated programs, built and
  run on the base and the change found none that compiled and moved, no refusal that now crashes, none that builds
  and fails at run, and no crash or refusal that became a wrong value; the invariant scripts are byte-identical on
  both sides.
- **A local capturing a `match` arm binder, beside a command or in an `if` condition.** Such a
  local whose `match` is written in one expression with a command (before or after it, nested,
  also in a procedure with an effect), in an `if` condition, or as a loop written as an operand
  whose body is the `match`, for example `(+ (command-result c …) (match (variant U A :n 7) ((A a)
  (let-proc ((g ((x Int)) -> Int (+ x a.n))) (g 10))) ((B b) 0)))`, stopped with `compiler_defect`
  (`CommandScopeContext.bind`: the normalization of the operand gave the arm no binder identity).
  Such a program now builds and runs (rows let-proc-arm-binder-beside-command, -if-condition,
  -after-command, -beside-command-in-procedure, -loop-operand, -beside-command-hidden-at-call,
  -if-condition-passed-other-module, -copy-in-own-arm, -copy-in-own-arm-beside-command); where such
  a program now builds and the local, called by name, is called under an inner arm binding the
  captured name again, it reads the arm it captured (row -beside-command-hidden-at-call). Where the
  `match` is in a procedure whose name another module of the program also defines (directly or by a
  macro, generic or not), it still stops with `compiler_defect`: a binder's identity names its procedure and not its
  module, so the two procedures' binders could be taken for each other (rows
  let-proc-arm-binder-two-modules-beside-command, -two-modules-own-local,
  -two-modules-own-local-generic, -two-modules-own-local-generic-callee; name the procedures
  otherwise); programs of that shape that built before are unchanged (rows
  let-proc-arm-binder-two-modules, -macro-two-modules-command-in-lib, -nested-macro-two-modules,
  digests pinned). Still open: such a `match` nested in
  another `match`'s subject, or in a loop's `continue` value with the local under an inner arm, and
  a local called in a `match` arm that a loop body binds with `let*`, stop with `compiler_defect`
  (rows let-proc-arm-binder-in-match-subject, -loop-state-hidden-at-call,
  -operand-loop-composition); and a program that built before is unchanged, so such a `match`
  written as an operand, whose local's body is a loop or which is passed to a procedure with an
  effect, called under an inner arm binding the captured name again, still reads the inner binder
  (rows let-proc-arm-binder-operand-hidden-at-call, -passed), as does such a local passed to a
  procedure of the same name in another module whose own `match` is not rewritten (row
  let-proc-arm-binder-two-modules-tail); correcting them moves those programs' values or digests.
  No program that compiled before changes its closed program, digest, value or log, and no refusal
  changes: a differential of 37,284 generated programs (in one module and in two or more, with
  macros of other modules expanded directly and through wrapper macros, generic procedures and
  same-named workflows) built and run on the base
  and the change found none that compiled and moved, no refusal that now crashes or changes code,
  none that builds and fails at run, and no crash that became a wrong value; the invariant scripts
  are byte-identical on both sides.
- **A pure procedure called inside an operand of an effect.** A `defproc` without effects, or a
  `ProcRef` parameter bound to one, called inside an operand of a call of a procedure with an
  effect, of a workflow call or of a command's `:argv` (in `string/concat`, `+`, a record field, an
  `and`, `or`, `if` or `cond` condition), for example
  `(role providers.review (string/concat m (f t)) 60 (work :task t))` with `role` a generic
  procedure over `provider-result`, stopped with `compiler_defect` (`TypeError` in
  `_elaborate_atomic_value`): the call is inlined as a `let*` whose bindings come before the
  operand's value, and the operand was bound before the effect only when it was itself a `let*` or
  `match`. Such a program now builds and runs as the spelling that binds the call with `let*` first
  (rows role-model-procref-call, -literal, -input, role-model-defproc-call, -workflow,
  -workflow-input, role-timeout-defproc-call, procedure-model-defproc-call, procedure-task-,
  procedure-record-argument-, workflow-call-binding-defproc-call, command-argv-defproc-call,
  effect-procedure-argument-defproc-call, effect-procedure-int-argument-defproc-call,
  effect-procedure-argument-let, effect-procedure-and-argument-defproc-call, -or-, -input, -in-let,
  effect-procedure-if-condition-defproc-call). An operand is bound first only when its elaboration
  leaves bindings before its value; one whose `let*` only renames a reference or holds a `match`
  builds as before (row effect-procedure-record-argument-procref-rename, digest pinned). Not
  changed: `provider-result` written with such a `:model` or `:timeout-sec` is refused as before,
  and so is such a prompt fill (`prompt_fill_identity_unsupported`). No program that compiled
  before changes its closed program, digest, value or log, and no refusal changes: differentials
  of 13,460 generated role and provider programs, 2,280 programs of renames inside an effect's
  operand, an independent reviewer's 4,000 generated and 312 rename programs, and two samples of
  10,000 programs of the earlier corpus, built and run on the base and the change, found only
  crashes that now give the right value (4,364, 856 and 719) and one program that crashes at
  another site; the owner's workflows compile byte-identically on both sides.
- **Python authoring: delivery and session options on a provider call.** `Provider` and its call
  take `delivery`, `fork_session`, `continue_session` and `materialization_attempts`, written as
  the `provider-result` keywords of those names (before: Python's `TypeError`, reported as
  `python_import_or_trace_error`). A `delivery` that is not one plain token is refused while
  tracing (`python_provider_delivery_invalid`). No Python source that builds today changes its
  generated text, source map or program digest. The compiler's refusals are unchanged; a refusal
  at the value of one of the four new options is shown at the Python call line, and one at the
  value of `model`, `effort` or `timeout_sec` at the workflow's `def` line, as before ([frontend design](../docs/design/python_workflow_frontend.md#provider-call-options)).
- **Python authoring: a fill the compiler cannot take in place is bound before the call.** A
  prompt fill, of a provider call or a host question, that is not a Python `str`, `int`, `float`
  or `bool`, a traced name or a field of one (a Python list, an enum member, a computed value) is
  bound in `let*` before the call, as `_<fill>` by the callee rule, and the fill reads that name
  (before: `prompt_fill_identity_unsupported`). No Python source that builds today changes its
  generated text, source map or program digest
  ([frontend design](../docs/design/python_workflow_frontend.md#prompts-and-effects)).
- **Python functions find the manifests beside the source.** `orchestrator.py.build`, `check` and
  `run` use the `commands.json`, `providers.json` or `prompts.json` beside the source when its
  keyword is absent, as `py build`, `py check` and `py run` do, and `build` and `check` take
  explicit keyword parameters. This is a change of behaviour, not only source admitted: a call
  that passed no keyword and has such a file beside its source now captures it, so a build that
  failed for a missing binding succeeds, and a build that succeeded without the file gets another
  build key, program digest and snapshot, and its frozen pin refuses (`python_frozen_changed`)
  until a normal build. No pair of source and manifests changes its digest. A recorded run resumes
  as before, because its recipe holds the paths its build used and `resume` reads no default. No
  target and no row in the compatibility table ([CLI](cli.md#python-authoring-frontend)).
- **Python authoring: a parallel map, list readers and Boolean operators.** `parallel_map`,
  `first`, `rest`, `or_else` and `&`, `|`, `~` write `list/map-effect` with `:parallel` and
  `:workspace`, `list/head`, `list/rest`, `or-else`, `and`, `or` and `not` (before: `ImportError`
  or Python's `TypeError`, reported as `python_import_or_trace_error`). Three codes are refused
  while tracing: `python_parallel_map_bound_invalid`, `python_parallel_map_workspace_effect` and
  `python_parallel_map_items_untyped`. No Python source that builds today changes its generated
  text, source map or program digest. No target and no row in the compatibility table
  ([frontend design](../docs/design/python_workflow_frontend.md#parallel-map)).
- **Frozen command closures.** `"frozen": true` on a command boundary row of the commands manifest
  is given a meaning ([IO](io.md#evaluated-command-and-provider-io-target-235), "Frozen
  closures"): the configuration row of that binding in the closed program carries the key, the run
  header carries the optional field `frozen_closures`
  ([State](state.md#evaluated-execution-persistence-profile-target-235)), and a reached frozen
  command whose declared closure changed is refused with `frozen_closure_changed`. No target is
  added. No closed program, digest, effect identity, header or journal row of a program whose
  manifests lack the key moves, and its recorded runs resume (a generated differential against
  the base, `tests/test_frozen_closure_differential.py`, and the closed-program corpus show it).
  One exception: a manifest that already carried a key named `frozen` compiled before with the key
  ignored, and now builds another program (with `true`), the same program (with `false`), or is
  refused with `command_boundary_manifest_invalid` (any other value, or `true` on a certified
  adapter or on a row with no closure entry); a run of it recorded before with `true` is refused by
  `resume` with `resume_program_changed`. No tracked manifest carries the key. A release that does
  not know `frozen_closures` refuses a header that has it. No row in the compatibility table.

### Run-time corrections without a new target

- **Retry inside a run.** `--max-retries` and `--retry-delay` of `run`, `py run` and `resume`, accepted
  and unread before, are read ([CLI](cli.md#evaluated-execution-target-235), "Retry"): a provider
  call whose launch failed (`provider_exit_nonzero`, `provider_timeout`) is tried again inside the
  run as its next attempt, at most that many times, after a wait. The default is `0`, so a command
  line without the flags behaves as before. No target, compile outcome, program digest, effect
  identity or input part changes; the journal gains the optional `retry_at` on a `failed` row
  (above). A run stopped before the change resumes as before.
- **Output slots checked before a fresh launch.** A provider, phased provider or agent turn about
  to be started whose output slot is named like an artifact that every result has, whose two
  slots, or one slot and the result bundle, resolve to one file, or whose slot path leaves the
  workspace is refused before its `started` ([CLI diagnostics](cli.md)), as [IO](io.md) and
  [providers](providers.md) already required. No target, compile outcome or digest changes; a step
  committed before the check replays and its run resumes. A run left open at such a step before
  the check, by kind:
  - a plain provider's pending start: `resume` refuses it in preflight (exit 2, the journal
    unchanged); a failed attempt: `resume` refuses its retry (exit 1). Either run finishes after a
    source change accepted with `resume RUN_ID --accept-changes=TOKEN`;
  - a phased step's pending or failed attempt: `resume` first cleans up the old attempt as before
    (its provider and terminal session stopped, its receipt abandoned), closes a pending one
    `failed` with the refusal's code, and refuses the new attempt (exit 1); the run then finishes
    after a source change accepted the same way;
  - an agent turn whose work already completed in the provider's store: `resume` commits that work
    with no new call; a pending turn with nothing to recover: refused in preflight (exit 2, the
    journal unchanged); a first turn that failed: its restart is refused (exit 1, no call).

## Observation group identity at target 2.40

Observation of a call or direct sequential body adds a checked `par-group` with local `version: 1` and
scoped source/watch site segments. Within the 2.40 line this addition preserved earlier meaning, effect identities
and ordinary resume behavior. Current readers retain the original group shape. Both
observation spellings lower to the same effect identity structure. New observer
memo records are additive to the evaluated profile and checked independently;
old artifacts stay readable. Sequential source admission preserves the one-call
shape, sites and frozen inputs; source completion remains a full-expression
close, including pure returns. A later source/body admission extension must
preserve these identities and frozen input/recovery rules or apply the ordinary
target/identity migration rules.

## Named groups and leads at target 2.40

[Named groups](dsl.md#scoped-leads-and-named-concurrent-work-target-240)
use local `par-group` version 2, with one site per named branch and a pure
join. `lead-scope` owns separate responder and operator sites. Exposure
marks the checked call without inserting another effect. Existing callable
bindings kept their meaning within the 2.40 line. Version 1 observation,
ordinary calls and previously accepted maps kept their program and site
identities there. The 2.41 mode is part of the program digest.
