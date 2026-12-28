# Run Identity and State (Normative)

## Execution and historical-format scope

The [CLI support boundary](cli.md#executable-support-boundary) governs the
selected retirement contract. The [closeout](../docs/reports/2026-10-13-best-of-n-and-executor-retirement-closeout.md)
records implementation and delivery status.
Only the evaluated profile below supports current workflow execution. Schema
`2.1`, its bundle-backed and `derived_pure_replay.v1` profiles, lexical
checkpoints and the flat-family resume/recovery descriptions in this document
are historical wire contracts for retained evidence. The new package creates,
replays, repairs and translates none of those profiles. Public resume (including
restart/repair) and invalidation refuse them before locks or mutation; they
do not proceed to the historical checksum, projection or numeric validators.

`report` and the dashboard read evaluated runs only and refuse a run these
profiles wrote with `workflow_execution_profile_retired`, reading nothing of it
beyond the view-hint check; the old readers are kept at the git tag
`archive/retired-run-readers-2026-11-11`. Original data is never rewritten. Shared result/provider IO contracts
remain applicable where used by admitted evaluated effects. A historical
provider family or host-input format does not confer evaluated admission.
Recovery is qualified only for the exact retained complete release/environment
and demonstrated family, under the [retirement recovery policy](../docs/design/workflow_lisp_executor_retirement.md#7-recovery-policy-and-one-deletion-gate).

- Run identification
  - `run_id` format: `YYYYMMDDTHHMMSSZ-<6char>` (UTC timestamp + random suffix)
  - `RUN_ROOT`: `.orchestrate/runs/${run_id}` under WORKSPACE
  - Reserved: `.orchestrate/workspace.lock` and `.orchestrate/workspace.guard`
    under WORKSPACE hold the workspace execution lock (see
    [CLI](cli.md), "Workspace execution ownership"). They are not run state and
    are never removed.

- Historical state file schema (formerly authoritative for targets through
  2.34; admitted evaluated runs publish a derived view instead, see
  [Evaluated Execution Persistence Profile](#evaluated-execution-persistence-profile-target-235))
  - `schema_version: "2.1"`
  - `run_id`, `workflow_file`, `workflow_checksum`
  - Timestamps: `started_at`, `updated_at`
  - `status`: `running | suspended | completed | failed`
  - `context`: key/value map
  - Target-2.31 portable provider context is an ordinary typed result/artifact
    value: it uses existing result validation, atomic finalization, and
    artifact/dataflow lineage, not a new root context store or mutable session
    authority. See [Providers](providers.md) and [Step IO](io.md).
  - `human_input`: optional root-only durable host-request record. It is absent
    from unaffected and historical runs; nested call-frame state never owns a
    second request record.
  - `result_persistence_profile`: optional additive schema-2.1 selector. Absence
    means historical bundle-backed result persistence. The only supported
    present value under schema `2.1` is `derived_pure_replay.v1`; an unknown
    profile fails closed. The pair `evaluated_execution.v1` with
    `schema_version: "3.0"` selects the evaluated profile below and is
    recognized from `run.json` before any schema-2.1 check.
    Historical creation wrote this field atomically before visits in a root
    or call frame. The creation/restart/child selection policy belonged to the
    retired runtime; it is not an opt-in for new execution. Existing fields,
    rows and sidecars are preserved, never backfilled or upgraded by the
    current package.
  - `bound_inputs`: v2.1+ typed workflow inputs bound before execution starts
  - `workflow_outputs`: v2.1+ typed workflow outputs exported after successful workflow completion
  - `finalization`: v2.3+ workflow finalization bookkeeping (`status`, `body_status`, `current_index`, `completed_indices`, `workflow_outputs_status`, optional `failure`)
  - `error`: optional run-level error object for workflow-boundary failures such as output export contract violations
    - provider interruption recovery is not a run-level failure; a validated
      in-flight visit is discarded and re-run under the at-least-once contract
      below
  - `resume_diagnostics`: optional additive array of bounded diagnostic rows
    recorded at effect redispatch. Each row has a diagnostic code, effect and
    step identity, discarded visit, and actual dispatch visit; a validated
    source location is included when available. Empty arrays are omitted.
  - `runtime_observability`: optional additive executor-session accounting used only for reports and status projections. It records one session per `run` or `resume` executor process under `executor_sessions[]`, with `session_id`, `entrypoint`, `pid`, optional `process_start_time`, `started_at`, `ended_at`, `status`, and `duration_ms`. Closed session durations contribute to active runtime; gaps between sessions do not.
  - `steps`: map of step results
  - `for_each`: loop bookkeeping: `items`, `completed_indices`, `current_index`
  - `repeat_until`: loop bookkeeping: `current_iteration`, `completed_iterations`, `condition_evaluated_for_iteration`, `last_condition_result`, optional `exhausted`
  - v2.5+ reusable-call fields:
    - `call_frames`: call-frame records keyed by durable `call_frame_id`, with caller step identity, import alias, callee workflow file, bound inputs, body/finalization/export status, current nested execution position, and nested call-frame-local state
  - v1.2+ runtime dataflow fields:
    - `artifact_versions`: `{artifact_name: [{version, value, producer, producer_name?, step_index}, ...]}`
    - `artifact_consumes`: `{consumer_identity: {artifact_name: last_consumed_version}}` with optional `__global__` aggregate entry
    - `private_artifact_versions`: additive executable-private lineage ledger for compiler-classified lowered-only artifacts; same row shape as `artifact_versions`, plus optional stable catalog metadata such as `catalog_ref`
    - `private_artifact_consumes`: additive executable-private freshness ledger for compiler-classified lowered-only artifacts; same shape as `artifact_consumes`
  - v1.8 control-flow fields:
    - `transition_count`: integer count of routed top-level step-to-step transfers
    - `step_visits`: `{step_name: visit_count}` for top-level non-skipped step entries
  - v2.0 identity fields:
    - `steps.<PresentationKey>.step_id`: durable internal identity for the recorded step result
    - `steps.<PresentationKey>.name`: human-facing display name retained for reports and compatibility views
    - `current_step.step_id`: durable identity for the currently running top-level step
    - `current_step.visit_count`: visit ordinal for the in-flight top-level step visit, when the runtime has already incremented `step_visits`
  - v2.10 provider-session observability:
    - canonical visit metadata records live under `.orchestrate/runs/<run_id>/provider_sessions/<step_id>__v<visit>.json`
    - non-OMP masked transport spools use `.orchestrate/runs/<run_id>/provider_sessions/<step_id>__v<visit>.transport.log`, with retention governed by `io.md`. OMP raw JSON transport is memory-only; its empty compatibility spool is removed on fresh-visit finalization, including failure and debug mode.
    - successful fresh session steps may expose `steps.<Step>.debug.provider_session = {mode, session_id, metadata_path, publication_state, ...}`
    - target-2.27 Workflow Lisp `:session-artifact <name>` is compile-time
      sugar for one existing fresh provider-session publication. On successful
      atomic step finalization, the validated session ID is stored at
      `steps.<Step>.artifacts.<name>` and participates in the ordinary typed
      artifact/version lineage contract. Failure publishes neither a handle
      nor a partial authoritative artifact.
    - A persisted OMP visit owns these run-root-relative siblings:
      `provider_sessions/<visit-key>.json` (credential-minimized parent
      metadata), `provider_sessions/<visit-key>/` (child-writable live
      journals), `provider_sessions/<visit-key>.snapshot/` (immutable
      close-time journal observation), optional
      `provider_sessions/<visit-key>.conf/` (admitted profile conf),
      `provider_sessions/<visit-key>.session-link.json`, and
      `provider_sessions/<visit-key>.continuations/<n>.json`.
    - Historical successful `prompt run` published the closed `session_link.v1`
      no-replace only after state, provider-session metadata, scaffold, live
      tree, frozen snapshot, optional conf, launch frame, and the unique
      primary journal agree. It binds run/step/visit/workspace identity,
      run-relative paths, active session id and primary basename, canonical
      live/snapshot/conf/scaffold/prompt/source/semantic digests, public
      provider/model/lane, scaffold identity, non-secret launch argv and
      sorted environment names, and the lane's null-or-closed confinement
      record. It is a consistency record under an operator-trusted run root,
      not authenticated provenance.
    - Native `prompt resume [--in-place]` remains compiler-independent and
      verifies the historical link/scaffold bytes before continuing the native
      session. It does not resume a retired workflow or publish a new scaffold.
      `session_continuation.v1` records are a no-replace contiguous chain
      beginning at 1. Each `previous_sha256` binds exact link bytes or the
      preceding record; each record binds source/result journal identity,
      mode, timestamps, child exit, stable failure, binary/conf/launch/
      confinement observations, and pre/post live-tree manifests. Preflight
      failures start no child and append nothing. Every post-start outcome
      appends exactly one success or failure record; only a successful fork or
      in-place resume advances the active primary.
    - Live and frozen journal bytes remain sensitive, model-authored local
      observations. They never replace typed result bundles, state, scaffold
      source, or artifact lineage as semantic authority.
  - v2.13 managed provider observability: removed with its runtime on
    2026-11-12 (local git tag `archive/old-ir-stack-2026-11-12`).
  - v2.17 provider-peer-group evidence: removed with its executor on
    2026-11-11 (git tag `archive/dead-executors-2026-11-11`).
  - v2.14 declared resource-transition sidecars: removed with the resource forms on
    2026-11-12 (local git tag `archive/pre-one-target-2026-11-12`).
  - v2.2 structured-control additions:
    - lowered branch markers and lowered branch-body steps are recorded as ordinary top-level step entries under presentation keys such as `RouteReview.then` and `RouteReview.then.WriteApproved`
    - the lowered join node keeps the authored statement presentation key (for example `RouteReview`) and materializes branch outputs there
  - v2.6 structured enum-branching additions:
    - lowered case markers and lowered case-body steps are recorded as ordinary top-level step entries under presentation keys such as `RouteDecision.APPROVE` and `RouteDecision.APPROVE.WriteApprovedAction`
    - the lowered join node keeps the authored statement presentation key (for example `RouteDecision`) and materializes case outputs there
  - v2.7 structured looping additions:
    - `steps.<RepeatUntilStatement>` stores the loop-frame result and latest materialized loop outputs
    - `steps.<RepeatUntilStatement>[i].<StepName>` stores one iteration's nested step result using qualified per-iteration `step_id` ancestry
    - `repeat_until.<RepeatUntilStatement>` persists `current_iteration`, `completed_iterations`, `condition_evaluated_for_iteration`, `last_condition_result`, and optional `exhausted` for resume/debug
  - v2.3 finalization additions:
    - lowered finalization steps are recorded as ordinary top-level step entries under presentation keys such as `finally.ReleaseLock`
    - `finalization.workflow_outputs_status` records whether workflow outputs are `pending`, `completed`, `failed`, `suppressed`, or `not_configured`
    - workflow outputs remain `{}` until finalization succeeds
  - v2.5 reusable-call additions:
    - `call_frames` persist nested execution state for inline `call` steps under schema `2.1`.
    - callee-private `artifact_versions` / `artifact_consumes` and additive `private_artifact_versions` / `private_artifact_consumes` remain inside the call-frame-local nested state rather than leaking bare artifact names into the caller-global ledger.
    - caller-visible exported output provenance remains attached to the outer call step result and any published outer-step lineage entries.

- Step status semantics
  - Step `status`: `pending | running | completed | failed | skipped`.
  - `when` false → `skipped` with `exit_code: 0` and no process execution.
  - Step results may include `output`, `lines`, `json`, `text`, `error`, `debug`, and `artifacts`.
  - Step results may include `name` and `step_id`; the presentation key in `steps` remains compatibility-oriented, while `step_id` is the durable lineage/resume identity.
  - Step results for top-level steps may include `visit_count`, meaning the visit ordinal of the recorded completed/skipped/failed result stored at that presentation key.
  - Resume uses persisted state only to choose the initial top-level restart point. After the executor reaches that point, repeated visits to the same top-level step name follow normal control flow and are not auto-skipped solely because an earlier visit completed.
  - v1.6 step results may also include normalized `outcome`:
    - `status`: `completed|failed|skipped`
    - `phase`: `pre_execution|execution|post_execution`
    - `class`: normalized failure/success classification (for example `completed`, `assert_failed`, `command_failed`, `provider_failed`, `timeout`, `contract_violation`, `pre_execution_failed`)
    - `retryable`: boolean
  - `artifacts` is a map of typed values parsed from `expected_outputs` and is available at `steps.<Step>.artifacts` when `persist_artifacts_in_state` is not set to `false`.
  - v2.10 fresh provider-session steps publish their runtime-owned session handle on that same `steps.<Step>.artifacts.<publish_artifact>` surface only after the exact visit's atomic state finalization succeeds.
  - v1.7 `set_scalar` / `increment_scalar` reuse that same `steps.<Step>.artifacts` surface for local produced scalar values; successful publication still advances `artifact_versions` only through `publishes.from`.
  - v1.8 cycle-guard failures use `error.type: "cycle_guard_exceeded"` with `outcome.phase: "pre_execution"` and `outcome.class: "pre_execution_failed"`.
  - Tasks 1-5 of the DSL evolution roadmap were additive under schema `1.1.1`; v2.0 is the explicit stable-ID migration boundary.
  - Resume from pre-v2.0 state is rejected unless a dedicated upgrader is introduced in a later tranche.
  - v2.1 workflow signatures append `bound_inputs` / `workflow_outputs`; the later v2.5 reusable-call tranche moves the top-level schema to `2.1`.
  - v2.2 structured `if/else` also reuses schema `2.0`; lowered branch markers/join metadata are additive `steps.*` payload fields rather than a new schema boundary.
  - v2.6 structured `match` also reuses schema `2.0`; lowered case markers/join metadata are additive `steps.*` payload fields rather than a new schema boundary.
  - v2.3 structured finalization also reuses schema `2.0`; finalization bookkeeping and lowered `finally.*` step entries are additive fields.
  - v2.5 reusable `call` is the schema boundary that moves state to `2.1`, because bare artifact-name ledgers cannot preserve callee-private lineage or freshness safely.
  - v2.7 `repeat_until` extends schema `2.1` additively; loop-frame bookkeeping lives under the new top-level `repeat_until` map.
  - v2.13 managed provider jobs extend schema `2.1` additively; managed recovery metadata lives on the step result and run-owned sidecars rather than the artifact lineage surfaces.
  - v2.27 Workflow Lisp session-artifact publication reuses schema `2.1` and
    the existing v2.10 fresh provider-session step/result fields; it adds no
    top-level state member or alternate journal authority.

## Derived Pure-Result Persistence Profile

Historical format only: the retirement candidate provides no new creation,
execution replay or repair of this profile. Under exact
`result_persistence_profile: derived_pure_replay.v1`, a successful
eligible, acyclic, single-visit compiler-generated `pure_projection` persists
this exact value-free completion shell:

```json
{
  "name": "<presentation-key>",
  "step_id": "<qualified-node-id>",
  "visit_count": 1,
  "status": "completed",
  "exit_code": 0,
  "outcome": {
    "status": "completed",
    "phase": "execution",
    "class": "completed",
    "retryable": false
  },
  "result_storage": "derived_pure_replay.v1"
}
```

The exact value-free completion shell permits no other keys. In particular it
contains no `output`, `lines`, `json`, `text`, `artifacts`, private-lineage
value, `error`, `debug`, duration/timestamp field, bundle reference, or result
value. A value-bearing or structurally different purported shell is a
`pure_result_replay_unavailable` failure with reason `profile_conflict`.
Failed and skipped rows remain full durable rows. Historical-profile,
noneligible, recurrent, and loop-owned pure nodes retain their existing durable
row and bundle behavior.

Eligible-pure visit increment plus matching `current_step` publication is one
atomic state transaction. Successful exact-shell settlement or ordinary
full-failure settlement plus cursor clearing is another atomic state
transaction. A positive visit without a matching current cursor or exact shell,
a mismatched visit, or a conflicting bundle/private-lineage/checkpoint/restore
surface fails closed before mutation or effect dispatch. Replay validates only
the required dependency leaves and reconstructs typed values into a
process-local overlay; it never executes an effect or writes durable state.
Pure binding value documents may contain exact `{"ref": ...}` leaves and
ordinary literal leaves. Exact refs alone form dependency edges; every literal
subtree must match its declared pure binding type, and malformed ref objects
fail closed. Consumer/checkpoint value documents may additionally carry
compiler metadata and JSON literals that form no edge. For a union pure result,
the static replay catalog retains every possible typed address, while the
transient result row contains exactly the discriminant, shared outputs, and
active variant outputs. Missing active or extra inactive members are invalid;
row presence, not presence of every possible union address, proves that the
transient overlay has been reconstructed. A retained overlay row never
overrides current state authority: every cache hit must revalidate the exact
visit and must observe either the exact durable completion shell or the exact
validated active-executor full result already held in that private cache. The
active-result form is valid only when `current_step` is absent or belongs to an
unrelated node; a cursor targeting the same presentation name or step identity
conflicts with the completed row and fails closed. Missing or non-one visits,
missing or malformed rows, and mismatched active rows also fail closed.

Historical automatic creation selected this profile for typed public `.orc`
roots, force-restart roots and fresh non-iterative typed children. Those
creation and replay paths are retired; the exact completion shell above is
preserved as a historical decoding contract, not a migration to evaluated
memo authority.

## Evaluated Execution Persistence Profile (target 2.35)

Availability: this is the run contract that the public `compile`, `run`,
`resume`, `invalidate` and reader entries exercise on the evaluated route introduced at 2.35
([Phase 3 plan](../docs/plans/2026-10-02-workflow-lisp-evaluated-execution-phase-3-plan.md)).
Phase 3 is complete and delivered at `06130a53`; the
[closeout report](../docs/reports/2026-10-02-workflow-lisp-evaluated-execution-phase-3-closeout.md)
records availability and evidence scope. This section states the integrated
capability and its proved scope. The [evaluated-execution design](../docs/design/workflow_lisp_evaluated_execution.md)
(§§7–10) owns the model; this section owns the durable wire. Owners:
`orchestrator/workflow/evaluated/{authority,memo,attempts,views,interpreters,run_ref}.py`
and `orchestrator/contracts/closed_program/program.py`. Evidence: the public
fixtures of `tests/test_workflow_evaluated_cli.py`,
`tests/test_workflow_evaluated_readers.py`,
`tests/test_workflow_evaluated_views.py`,
`tests/test_workflow_evaluated_result_root.py`,
`tests/test_workflow_evaluated_run_ref_root.py`,
`tests/test_workflow_evaluated_run_ref_settlement.py` and
`tests/test_workflow_evaluated_invalidate.py`.

Target 2.41 uses this persistence contract with its class-specific extensions.
Runs recorded at 2.35–2.40 keep it as read-only labels. `resume` (with or without `--accept-changes`), `invalidate`,
`input answer`/`cancel` and REPL attach read the stored program's `target` first
and refuse a 2.35–2.40 label with `run_target_retired` (naming the matching recovery tag) before
any lock, compile or write; `report`, the dashboard and the monitor read such a
run unchanged ([targets and identity](versioning.md#targets-and-identity)).
[Versioning](versioning.md#version-gating-summary) owns the 2.37 and 2.38
qualification limits; W3 changes authoring and the packaged `std/improve` API without changing
this profile, journal or resume guards.

### Authority and run root

Under exact `result_persistence_profile: "evaluated_execution.v1"` with
`schema_version: "3.0"`, `RUN_ROOT` (`.orchestrate/runs/<run_id>`, or
`<state-dir>/<run_id>` under `--state-dir`) holds:

| Entry | Role |
| --- | --- |
| `run.json` | Immutable run header (below): authority for identity, bound inputs, interpreter pins, rebuild recipe and roots |
| `closed_program.json` | The checked closed program (`schema: workflow-lisp/closed-program/1`, `representation: table/1`, `target` equal to the entry source target): authority for the run's first program; never replaced. Its provenance-free digest equals the header `program_digest`; its byte content equals the canonical artifact serialization |
| `closed_program.<digest>.json` | A program the run switched to, named by the 64 hex digits of its digest: authority for the records after the `rebased` record that names it (below). It loads, passes the checker and has that digest, else the run is `memo_inconsistent`; its bytes need not equal a fresh build's, since positions are not part of the digest. A file that no complete record names is not authority |
| `source.<digest>.json` | For an editable run, a canonical source bundle named by the 64 hex digits of a `source_revision` in the header or a complete `rebased` record. Owner-only, published without replacement and verified on reuse and read. An unreferenced bundle carries no authority |
| `memo.jsonl` | Append-only effect journal: the only authority for results |
| `run.lock` | The run writer lock (`flock`); empty, and never authority |
| `effects/<digest>/attempt-N/` | Per-attempt evidence directories (below) |
| `run-ref-attempts.jsonl` | The run-reference coordinator ledger, present only once a run reference has allocated a child attempt ([Target 2.24](#target-224-run-ref-state-settlement-and-resume)) |
| `state.json` | Derived view (below), absent until the first journal record; never authority |

The artifact's top-level `target` must be a readable label: the current
`"2.41"`, or one of `"2.35"`–`"2.40"`, which the checker still reads for
recorded runs. A fresh build writes `"2.41"`. It is not the representation
version.
The separate internal run-reference target remains `2.35` (a wire value, not a
label). Schema, profile, representation and read-back equality are unchanged.
A run at a 2.35–2.40 label refuses `run_target_retired` before any rebuild, so a
retarget of its source is never compiled against it.

`run.json`, the program artifact and the empty journal are published, each
synchronized, before the first record; no attempt is allocated or dispatched
until all three are durably present. A nonempty journal beside missing or
invalid authority is `memo_inconsistent` and is never rebuilt from current
source. Authority files are never replaced after journal activity begins.

Byte encodings differ per file and are a publication property, not a reader
requirement: `run.json` is canonical JSON (sorted keys, compact separators,
UTF-8 unescaped) without a trailing newline; `closed_program.json` and each
memo row are canonical JSON plus `\n`; `state.json` is `json.dumps` with
default separators in insertion order plus `\n`. Readers parse JSON, refuse
duplicate keys and non-finite constants, and do not require canonical bytes.

### Run header (`run.json`)

Exactly these keys and no others:

| Key | Presence | Value |
| --- | --- | --- |
| `schema_version` | required | `"3.0"` |
| `result_persistence_profile` | required | `"evaluated_execution.v1"` |
| `run_id` | required | Equals the run root's directory name |
| `workflow_file` | required | Source locator: workspace-relative when inside the workspace, absolute otherwise |
| `workflow_checksum` | required | `sha256:` of the entry source bytes. Editable runs verify it against the initial bundle. Ordinary runs use it for information |
| `started_at` | required | ISO-8601 UTC timestamp |
| `program_digest` | required | `ClosedProgram.digest` of `closed_program.json` |
| `input_digest` | required | Canonical sha256 of `bound_inputs` |
| `bound_inputs` | required | Object of checked, normalized values, exactly one per program parameter (defaults applied) |
| `representation` | required | `"table/1"` |
| `interpreters` | required | `{<bare command[0] token>: {path, digest}}`: one entry per distinct bare first token of an emitted `command` site in the entry or any definition body, reached or not; `{}` otherwise. `path` is the absolute `PATH` resolution made at run creation, spelling preserved and not symlink-resolved; `digest` hashes the resolved executable's bytes |
| `resume_request` | every new publication | The eight-field rebuild recipe below |
| `run_ref_root` | every new publication | Canonical absolute run-reference root: the explicit `--run-ref-root`, or the default `~/.local/state/orchestrator/run-ref`, captured without creating or scanning it |
| `result_root` | every public `run` and every evaluated path child (a direct publication that names no workspace omits it) | The run root relative to the effective workspace: `.orchestrate/runs/<run_id>`, or the normalized relative spelling of `<state-dir>/<run_id>` (for example `external-state/<run_id>`, or with leading `..` components outside the workspace); its last component equals `run_id` and it is never absolute |
| `frozen_closures` | a host run whose program has a frozen command binding ([IO](io.md#evaluated-command-and-provider-io-target-235), "Frozen closures"); absent otherwise and in a confined child | Nonempty array of `{scope, boundary, files}`, one per frozen binding of the root and imported configurations: `scope` null for the root configuration, else the import's configuration digest; `boundary` the binding's lookup name; `files` the C2 evidence map of its declared closure entries only (keys without a token position), taken before the run root is made. Rows sorted by scope (null first) and boundary, unique. Never rewritten, by `resume` or an accepted plan |
| `source_revision` | `run --editable` only | `sha256:` of the initial canonical source bundle bytes. Requires the rebuild recipe |

The source bundle records the absolute logical entry, ordered source reads,
effective search roots including the resolved launch root of the standard
library, resolved module and producer edges, build recipe
digest and configuration locators with their digests. Each distinct source
has its exact UTF-8 text, a byte digest and an editability flag. Standard
library, typed producer graphs, generated Python snapshots and sources
outside the workspace are read-only. Configuration contents, bound inputs
and external assets stay outside the bundle. A missing, corrupt or
inconsistent named bundle is `memo_inconsistent`.

Every public `run` and every evaluated path child writes the fourteen keys
above `frozen_closures`. A present malformed `frozen_closures` (a row with
other fields, an empty or non-canonical evidence map, a key with a token
position, rows unsorted or repeated) is `memo_inconsistent` in every loader.
A release that does not know the field refuses such a header.
A header without `resume_request`, `run_ref_root` or `result_root` is
historical: loaders accept every absence combination and never infer,
default or backfill a value; what each absence refuses, and when, is given
by the [resume precedence](cli.md#resume-preflight-precedence). A present
malformed value of any of the three is `memo_inconsistent` in every loader,
including read-only views and invalidation. Header validation checks
spellings only: it opens, resolves and creates none of the locators.

`resume_request` has exactly `source_roots` (an ordered array, order and
multiplicity preserved), `entry_workflow` (the requested name, or `null`
when none was requested), `provider_externs_path`, `prompt_externs_path`,
`imported_workflow_bundles_path`, `command_boundaries_path` and `input_file`
(each a locator or `null`), and `input_overrides` (a finite JSON object of
the explicitly supplied `--input` values as the parser's strings, before
binding, last duplicate name winning). Locators are nonempty, NUL-free,
normalized POSIX paths, relative to the effective workspace when inside it
(`.` for its root) and absolute otherwise, with no parent components in a
relative path and no process-descriptor aliases. The recipe captures the
effective invocation, not process argv, monitor metadata, build caches or the
stored program; applied defaults are not copied into it, and it adds no
program or input identity component.

Interpreter pins are checked on resume against the recorded path only, never
by re-resolving `PATH`: changed bytes log `interpreter_changed` and the run
continues on the recorded path; a missing or non-launchable path refuses
`resume_interpreter_missing`.

### Memo records

`memo.jsonl` holds one JSON object per line. A final line without its
newline was never written whole: readers ignore it, and only the next writer
truncates it, after its preflight. Exactly these record kinds and keys:

| `record` | Keys (required unless noted) | Meaning |
| --- | --- | --- |
| `started` | `identity`, `attempt`, `input_digest`, `input_parts`, `implementation_files`, `result_path`, `time`; `host_request` only, and always, for `request_input` | Reserves ordinal `attempt`, the next for the identity counting failed and invalidated attempts, synchronized before the attempt directory exists; not proof of a launch |
| `committed` | `identity`, `attempt`, `input_digest`, `input_parts`, `value`, `result_path`, `result_digest`, `implementation_files`, `depends_on`, `effect_class`, `time`; `host_reply` only, and always, for `request_input`; `proof` only, and always, when the class is a coordinator (`run_ref`: `{settled_result, artifacts}`; `agent_turn`: `{adapter, locator, position {turn_id, end_line}, predecessor, agent, config_digest}` with the [keyed extension](#text-results-and-agent-recovery) where required, `agent` naming the active allocation commit, `predecessor` the previous active committed turn of that agent or `null`, `config_digest` equal to the allocation's pinned configuration) | The validated typed `value` is the result; `result_digest` is the sha256 of the validated result file when used. Text uses the [canonical inline digest](#text-results-and-agent-recovery). For a provider result whose unpaired surrogate escapes were replaced ([Providers](providers.md#result-repair)), the digest covers the repaired bytes, while the file keeps what the provider wrote. For `request_input` use the canonical inline reply instead. `input_digest`, `input_parts`, `implementation_files` and `result_path` equal the matching `started`; `depends_on` lists identities with active commits whose values the resolved input read (C9: computed per value, a superset of the parts actually read), plus, for an `agent_turn`, its predecessor turn even when the prompt does not consume its result; `effect_class` ∈ `command`, `provider`, `run_ref`, `agent`, `agent_turn`, `request_input` and must agree with the checked site |
| `failed` | `identity`, `attempt`, `code`, `exit_info`; optional `violations`; optional `closure`; optional `retry_at` | Closes the pending attempt without a result; forbidden for `request_input`, which only suspends, commits or is invalidated. `exit_info` is `{exit_code, error}` for `command_exit_nonzero`, `provider_exit_nonzero`, `provider_timeout` and a post-launch `provider_slash_unsupported`, `{error}` for `provider_preparation_failed`, `{errno}` for `effect_attempt_path_exists` and `effect_attempt_allocation_failed`, otherwise `{}`; `violations` accompanies ordinary-provider `provider_result_invalid` and a command result that fails its contract (code `evaluated_execution_failed`). Agent invalid-result failures use `exit_info {}` and omit `violations` (including first-turn `provider_result_invalid`). `closure` is `unchanged` or `changed`, only on a host command's dispatched attempt. `unchanged` proves exactly: when the attempt failed, no same-user process whose environment carries `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` or `ORCHESTRATOR_ATTEMPT_PROMPT_PATH` under this run's `effects/` was alive (read from `/proc`; any attempt of the run counts), and the declared files, rehashed after that check, equal its `started` evidence. Otherwise `changed`, also when the rehash cannot complete or the platform has no `/proc`. It does not prove that nothing the run started is running: a process whose initial environment lacks both variables or whose `/proc` entry this user cannot read: one started with a scrubbed environment (`env -i`), work handed to an already-running service that never inherited the attempt's environment (a `tmux` server, `systemd-run`, `at`, a container runtime, a build daemon), a same-user process that made itself non-dumpable, or a process of another user is outside this proof; absent on an allocation failure, in a confined child and for every other class. `retry_at` is a number from `0` to `253402300799` (the last second of the year 9999), the Unix time before which the invocation that wrote the row will not start the effect's next attempt by itself ([CLI](cli.md#evaluated-execution-target-235), "Retry"); it is present exactly when that invocation admitted a retry at this failure. It is a note for readers: the reducer checks its type and keeps no state from it, `resume` does not read it, and a run stopped during the wait has no terminal row after it. No other timestamp |
| `settled` | `identity`, `attempt`, `by` ∈ `settle`, `reconcile` | A coordinator's final commit, after its `committed` |
| `invalidated` | `from_commit`, `time` | The byte offset of the first byte of an active `committed` record: cancels that commit and every later active commit in one record and reopens a terminal; no identity or dependent list |
| `terminal` | `outcome: "completed"`, `value`; or `outcome: "failed"`, `code`, `message` | `completed` only after `halt` with every reached effect committed and every coordinator settled; `failed` only with no pending start and no unsettled coordinator |
| `suspended` | `identity`, `attempt`, `request_id` | `request_input` at 2.40 or later only; one suspension referring to the matching start's immutable payload; see [host input](#evaluated-durable-host-input-target-240) |
| `rebased` | `program_digest`, `from_offset` (integer or `null`), `time`. Editable source switches also require both `parent_source_revision` and `source_revision` | Switches the run to a different checked program whose artifact `closed_program.<digest>.json` is in the run root. Ordinary rebases cancel active commits and retire pending starts at or after a non-null `from_offset`, the offset of an active commit or pending start, as an `invalidated` range does. They may reopen a terminal. Editable source switches require a nonterminal root and `from_offset: null` |

The [phased-provider extension](#evaluated-phased-provider-attempts-target-239) further defines its coordinator class and proof fields. The [host-input extension](#evaluated-durable-host-input-target-240) defines full conditional request/reply payloads and reducer rules.

The additive classes `agent`/`agent_turn` appear only in journals of
programs from 2.38 onward; the profile, schema and representation are unchanged,
and journals of earlier targets reduce exactly as before.

The optional `closure` of `failed` also leaves the profile, schema and
representation unchanged. Journals are read forward only: a build that
predates the field answers `memo_inconsistent` for a journal in which a host
command failed under a build that writes it, and journals without the field
reduce as before ([versioning](versioning.md)).

For Agent typed-result validation failures (`provider_result_invalid` on a first turn,
`agent_turn_result_invalid` on a later turn), the public diagnostic contains only logical
agent identity and the safe failure code. Do not copy raw provider output, result details,
exception chains, exit information or schema violations into that diagnostic, derived
state or reports; the required journal `exit_info` remains `{}` and `violations` is absent.
Ordinary-provider diagnostics retain their existing detail.

Reducer rules (`orchestrator/workflow/evaluated/memo.py`): after a terminal
only `started` (after a `failed` terminal), `invalidated` or `rebased` is
accepted, and each clears the terminal; `started` refuses an identity with an active commit
or a non-next ordinal; `committed` and `failed` require the matching pending
`started`; a `failed` row's `closure` must be `unchanged` or `changed` and
is refused on any site that is not a `command`; an ordinary effect may not carry `proof`; a coordinator is a
`run_ref` or `agent_turn` site; `settled` requires an unsettled coordinator
commit of either class with that identity and attempt; an invalidation
anchor must be an active commit and its suffix must contain no coordinator
commit; an `agent_turn` `started` requires an active allocation (`agent`)
commit and no pending earlier attempt of that turn; an `agent_turn` proof's predecessor must be the same agent's latest
active committed turn; an invalidation anchor at or before a pending agent
turn attempt, or one closed `failed` with `agent_bootstrap_restarted`,
`agent_turn_result_invalid` or `provider_result_invalid`, is
`memo_inconsistent` (these journal-only agent guards live in
`memo_reducer_agents.py`; receipt-based guards are applied by the
`invalidate` write preflight and by resume, never by the reducer); a terminal must leave no pending attempt or unsettled coordinator,
and adjacent terminals are refused. `input_digest`, `result_digest` and
`depends_on` are checked for spelling, matching and active-commit membership,
not generally recomputed from `input_parts` or from files: a committed result is never
revalidated against the filesystem. A committed `value` is the result, not the files the effect
wrote: replay returns it without running the effect again, without restoring a file it names
and without checking that file, also for a path type declared `:must-exist true`. It records
what the effect was given (`input_parts`), not what a provider read on its own. Since 2.40 request rows additionally validate
their frozen payload, semantic parts, canonical inline reply and provenance
under the [host-input rules](#evaluated-durable-host-input-target-240).
The proposed [isolated replay exception](io.md#evaluated-isolated-result-delivery)
checks the retained provider target before returning the memo value.

An `invalidated` record also removes the pending obligation of each
uncommitted `started` record whose byte offset is at or after `from_commit`
in the preceding journal prefix. Pending starts before the anchor remain.
The journal history, latest start and next attempt ordinal are preserved:
retiring a pending obligation does not authorize repeating the effect or
bypass C4/§8.1. A later start lies outside the closed range.

A run's programs, its *lineage*, are the first program (the header's) and
then the program of each complete `rebased` record in journal order; the last
is the current program. Every record is validated with the site table of the
program in force where it lies, the number of `rebased` records before it, so
a row keeps its class when a later program gives its identity another one.
A reader refuses (`memo_inconsistent`) a record that names the program in
force or whose artifact is missing or does not verify; the reducer refuses a
`from_offset` that is neither an active commit nor a pending start, a cut
over a committed coordinator or over the agent attempts an invalidation
anchor may not cover, and any commit or pending start that stays but is not a
site of the new program with the same class. A journal whose last record's
program does not have the reader's site table is `memo_inconsistent`. Interpreter pins are the
first program's bare interpreters; a later program may use only pinned ones
and need not use all of them (`memo_inconsistent` otherwise). Every later
program binds the header's `bound_inputs` in checked form, the same
parameters with the same types (`memo_inconsistent`, "cannot bind the run's
inputs", otherwise). A reader without the run writer lock that loaded
authority before reading the journal can meet a record appended in between;
it loads the lineage again once, and if the journal then ends at yet another
program it reports `memo_inconsistent` saying that the run is being rebased.
It never writes. A parent never
accepts a run-reference child's terminal or recovery evidence whose journal
holds a `rebased` record: those reductions use the child's one program.

An editable run starts its source chain at the header's `source_revision`.
Each `rebased` record names the preceding source revision and a different
source revision. The reader checks both canonical SHA-256 digests, the named
bundles, and every link from the header onward. Each new bundle binds its
checked `program_digest` along with the build recipe, configuration digests,
graph and read-only files. Only the source revision and program already paired
by a legacy header may omit the bundle's program digest. A source switch
edits one authorized file. Mixing offline rebases with editable authority
is `memo_inconsistent`. Orphan bundles, programs and navigation companions
carry no authority. A writer can rebuild a missing navigation companion from
the verified current source and program after checking the retained prefix.

A source switch keeps every active commit and attempt. It requires all
admitted work, native turns, host requests, deadlines and monitors to be
settled. A dormant lead may remain open. Reduction checks every switch by
replaying its retained work against both adjacent programs, including reached
scope entries, exits, bindings and predecessors. Historical turn keys bind
the program at reservation. The live selection changes even when the source
and program digests return to earlier values.

Identities are the canonical site and activation texts of the checked
program, for example `workflow:main::run / built`; a `[*]` site is
instantiated with its dynamic index (`[3]`) in identities.

`input_parts` names depend on the effect class, each value a `sha256:`
digest: a command has `argv`, `contract`, `closure`, `implementation_files`,
plus `document` for a checked input document and `input_contract` for an
external-tool document; a provider has `declaration` (the digest of the
checked node without source positions; a value written before that rule is
accepted on replay or recovery only when it equals the earlier,
position-bearing digest of the same node), `values`, `policy`,
`params`, `prompt` (the SHA-256 of the canonical request. For ordinary file delivery, its output contract's `- path:` line is the attempt's
`result.json` relative to the workspace, R3; for a call launched outside the workspace root, `:workspace`, the
prompt sent, which `prompt.txt` holds, carries that file's absolute path on the line instead, and putting back
the relative form gives the digested bytes. For other ordinary calls, the digest is of the prompt in
`prompt.txt`. For a native command, it is of the canonical request in `prompt.txt` before adapter translation),
`dependency_rows`,
`delivery` (the canonical digest of
the name of the delivery rendering the attempt used, `legacy`,
`file/1`, `file/2`, `file/2-absolute`, `text/1` or `slash/1`. A
[native provider command](providers.md#native-provider-commands) requires
`slash/1` on new attempts and replay. Ordinary text requires `text/1` on both.
New checked file-transport attempts select `file/2`, a new
attempt of an agy `:fork-session` call selects `file/2-absolute` (the `file/2` text with the result
file's absolute path on its `- path:` line, [providers](providers.md#agy-fork)),
and OMP selects `legacy`. Replay reads older ordinary rows without `delivery`
as `legacy`. It recomputes a committed provider effect's parts with the recorded
rendering and refuses `effect_input_diverged` for an unknown or incompatible
delivery digest), plus `source:<asset_file|input_file>:<path>`
only for an extern prompt source and one
`dependency:<path>` per prompt dependency; a run reference has `config` and
`inputs`. `implementation_files` is `{}` for providers and run references;
for a command it is the C2 evidence map whose keys are canonical JSON
`[base, path, position]` strings (`base` ∈ `workspace`, `absolute`,
`package:orchestrator`; `position` the argv index, or `null` for a closure
entry) and whose rows are `{kind: file|directory, digest}` with optional
`target`; `__pycache__` directories contribute nothing. The committed map is
the post-attempt rehash and equals the start's. Rules:
[design §7.3](../docs/design/workflow_lisp_evaluated_execution.md#73-what-a-command-boundary-declares);
request and file bindings: [Step IO](io.md#evaluated-command-and-provider-io-target-235).

### Text results and agent recovery

For an ordinary `result_mode: "text"` node, `input_parts.delivery` is the
canonical digest of `"text/1"`. Hash the delivered prompt and the
position-free declaration including the mode, also in the Agent's provider
view. Retain the normal operands, dependency digests and policy. The writer
commits the string inline with `result_digest` equal to its canonical JSON
string digest. The reserved `result_path` supplies no file authority.
Fresh returns, reuse and replay omit `committed_result_path`. Replay
recomputes input parts with the recorded rendering. A mode change shifts
the program digest and effect input without changing the site or activation.
Mismatched inputs refuse with `effect_input_diverged`. A mode-only edit
shows the affected call in the preview even when the prompt and result agree.

For an ordinary text Agent turn, write `agent_turn_receipt.v2` intent before
delivery. Bind the existing reservation and input digest to a unique
`request_key`, the `generation` (the fresh request key or resumed locator)
and the predecessor position. Prove the immediate closed native successor
with that key and generation. Compare its completion and turn identity with
the live reply. A matching prompt or process locator alone supplies no proof.
The completed receipt binds the position and atomically records
`prepared_text` and `result_digest` together. Its commit proof adds
`request_key`, `generation` and `position_before` to the ordinary proof.

On recovery, establish quiescence and reconcile the same ordinal. Recover
unprepared text only from the proven native completion. An incomplete
captured stream can still permit recovery. A conflicting captured turn ID
or reply blocks recovery with `agent_turn_unresolved`. Check any prepared
text and digest against that evidence before committing once. Preserve the
first-turn bootstrap limits and block uncertain continuations. For an
existing commit, validate the inline proof and settle once if needed.
Replay and settlement require neither the native store nor the receipt and
never append another native turn. See [Agent recovery](../docs/design/workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
and [attempt files](io.md#evaluated-command-and-provider-io-target-235).

For keyed Codex turns, including managed Agents and skill checkers, retain
the first observed turn ID and the SHA-256 digest of the completed final
item's UTF-8 text in private transport evidence as they arrive. Compare
each available fact with the proven native successor, even when the stream
ends before completion. These observations carry no authority to publish
text. Record a known conflict in the receipt on failure so it survives
loss of the capture.

### Attempt directories

Each attempt owns `effects/<sha256 hex of the identity's UTF-8 bytes>/attempt-N/`,
created exclusively after its `started` is synchronized and never removed,
reused or overwritten; `result_path` in the records is
`effects/<digest>/attempt-N/result.json`, run-root-relative. Contents by
class and outcome: a committed command leaves `result.json`, `stdout.txt`,
`stderr.txt`, plus `inputs.json` (mode `0600`) for an external-tool input
document; a failed command at least `stdout.txt` and `stderr.txt`, plus
`inputs.json` (written before launch) and any `result.json` the command
wrote; a provider
`prompt.txt` first (see `prompt` above), then `result.json` when the coordinator
published a native command result or a checked provider wrote one (kept when
invalid, and kept as written when unpaired surrogate escapes in it were replaced
before validation, which `result-repair.json` then counts:
[providers](providers.md#result-repair)), `stdout.txt` and `stderr.txt`; a run reference `result.json` only,
and an empty directory when it failed before its child; an agent allocation
`result.json` only (the Agent descriptor, no process); an agent turn
`prompt.txt`, `receipt.json` (`agent_turn_receipt.v1` for ordinary checked turns,
`agent_turn_receipt.v2` for keyed text and periodic skill checkers, or
`agent_turn_receipt.v3` for managed Codex checked turns, written before
dispatch and updated monotonically), then `result.json` when the provider
wrote one, `stdout.txt`, `stderr.txt`, and `abandoned.json` when a bootstrap
resume abandoned the candidate. A pending agent turn with an existing
attempt directory must have its receipt before recovery can retire the
attempt or read native completion. An absent directory with no live binding
is the pre-creation crash window. The `stdout.txt` and `stderr.txt` of a command,
a provider call and an agent turn are created, exclusively, when the call is
launched (a provider's before its invocation is prepared) and grow as the
runtime reads the child's pipes; when the call ends they hold exactly the
captured bytes (a provider's raw transport stdout when it has one), are synced
and closed, and are never rewritten. A command whose stderr is redacted (a
redaction token is configured) gets its `stderr.txt` at exit instead. A
provider call or agent turn whose stdout is a Claude, Codex or `agy` transport
also has `activity.txt`, created at launch and appended as events arrive: its
readable stream (the assistant text and one notice per tool call,
[observability](observability.md)). An eligible open-input provider call (the default of `run` and `resume` for those templates, not under `--no-chat`;
[providers](providers.md#open-input-calls-run---chat)) also has `messages/`, mode `0700`,
created before its launch; its presence means the attempt accepts, or accepted, messages. A
`:delivery :two-turn` attempt whose task launch is an open-input call has it too. The
runtime creates the empty file `messages/closed` exclusively before the call's input closes (a
two-turn attempt's when its task launch ends, before its contract launch), and
in any case before the attempt's `committed` or `failed` row (an attempt killed with its run may
lack it). The directory is written partly by a process that is not the run writer: `orchestrator
message` ([CLI](cli.md)) creates `messages/NNNN.json` atomically and exclusively, numbered from
`0001` to at most `0100` (`{"schema_version": "operator_message.v1", "text", "by", "via", "sent_at"}`,
mode `0600`; ASCII digits only; a number whose outcome file exists already is skipped), and refuses once
`closed` exists. The run's own process offers each new file once, in
number order, as one input line of the call, and then creates `messages/NNNN.outcome.json`
exclusively (`{"status": "offered" or "offer_failed", "reason", "at"}`); it decides from the
numbers it has handled, kept in memory, never from outcome files. When an `offered` outcome cannot
be written the call is cancelled, so a steered result is never committed beside a record that
denies it. Readers treat everything there as untrusted (the call's own agent can write it): only
regular files of those names, never through a symlink, of at most 64 KiB, are read, and a `messages/`
that cannot be opened (for one, its mode was changed) reads as one with no messages. One that can be opened but not searched reads as closed to a sender (`input_closed`). The messages
are evidence beside the attempt, like `usage.json`: they are not part of the step's input digest
and the memo has no record of them, so `resume` reuses a committed step that was steered like any
commit, an attempt killed before its commit is run again in a new attempt that receives none of
the old attempt's messages, and `invalidate` runs the step again without them. A two-turn attempt whose task turn runs in its CLI's own terminal
([providers](providers.md#interactive-task-turns-run---chat)) has no `messages/` (unless its client did not
take the task and its task launch then opened its input) and has three files of its own:
`interactive.json` (`{"schema_version": "interactive_task_turn.v1", "cli", "reservation"}`, with
`"session_id"` only for a row that pins one, Claude's; created exclusively before the client starts: the CLI's
name, the tmux reservation, as `phased-attempt.json` holds one, and the pinned session id); for `agy`,
`interactive-status.jsonl` (mode `0600`, appended by the status filter while the client lives: one line
`{"time", "value"}`, or `{"time", "too_long": true}`, for each status the CLI wrote to its terminal, and nothing
else of the pane's output; the pipe is attached after the client has started, so the first status, the start's
`blocked` for a sign-in, can be missing); and, once the client
has ended, however its turn ended (a start cut short by a run's signal included, once the client may have taken
the task; before that nothing ran, and neither file is written), `session.jsonl` (mode `0600`,
created exclusively: a byte copy of the session's store file as it stood at hang-up, Claude's transcript,
the Codex rollout the runtime claimed, without the rollouts of its sub-agent threads, or the claimed `agy`
conversation's `transcript_full.jsonl` (else `transcript.jsonl`; never its database); unmasked provider
content, labelled so where it is linked) and `interactive-turn.json`
(`{"schema_version": "interactive_turn.v1", "session_id", "ended", "typed", "peer", "models", "registry"}`:
how the turn ended: `idle` (the end rule held), `not_taken` (the client did not take the task within the start
grace, or exited before taking it), `client_exited`, `timeout`, `signal` (a run's signal, in the main thread or as a
map item's latched cancellation), `session_switched`, `interactive_store_unreadable` or
`interactive_session_ambiguous` (`agy`) (the failure's own code) or
`error` (any other exception while the turn ran); the session's id (Claude's pinned one; for Codex the claimed
rollout's, for `agy` the claimed conversation's, and `null` when nothing was claimed, as after `not_taken`, which leaves no `session.jsonl`); the
lines a person submitted after the task (Codex: the claimed rollout's `UserMessage` items after the first) and
the messages from other Claude sessions (always 0 for Codex); the models the assistant rows (Claude) or the
`turn_context` lines (Codex) name, in order of use; for Claude only, `registry`, the last `sessionId` and `status`
the runtime read from Claude's process registry; for `agy` only, `status` (the `state` and `kind` of the last
terminal status read, or `null`), `index` (the last `status` and `not_fully_idle` of the conversation's index row
the poll read) and `agy_version` (`agy --version` before the start, `null` when unknown), with `typed` the
transcript's `USER_INPUT` rows from a person after the first, `peer` 0 and `models` the `PLANNER_RESPONSE` rows'
models). When the store file cannot be copied (gone or unreadable) or
its facts cannot be read, the record is still written, with `ended` and what the runtime knows without reading
the file (`session_id`, for Claude `registry`, for `agy` `status`, `index` and `agy_version`) and without
`typed`, `peer` and `models`, and the attempt
fails `interactive_store_unreadable` unless another failure is already its own; `session.jsonl` then exists only
when the copy succeeded.
Its `activity.txt` starts with the runtime's own lines (the attach commands, a line when a hold starts and
when it ends, `Operator (terminal): <text>` for submissions observed while polling
Claude, Codex or Pi, one when the turn ends) before the contract launch's readable stream.
A submission saved after the last poll can count toward `typed` without appearing in the stream.
These activity entries are evidence like
`messages/`: the agent can write them, readers treat them as untrusted, and no digest or memo record
holds them. A file's existence never means the attempt
ended: the memo's `committed` or `failed` row is the only completion
authority, and an attempt killed mid-call keeps its partial files (the next
attempt gets a new directory). Phased providers and confined run-reference
leaves write their files when the call ends, and OMP calls have no
`activity.txt`. A host request instead has rebuildable
`request.prompt.txt`, `request.json` and, after settlement, `reply.json`; no
`result.json` is needed. Its writer may reopen/recreate the same checked
attempt's view directory during recovery, never allocate that ordinal to a new
request. A result file
without a `committed` record is evidence, never a result, including a file
left by an attempt that was killed before any outcome row. A directory whose
exclusive creation for an ordinary external attempt collides records `failed` with `effect_attempt_path_exists`
and preserves the existing directory. The identity digest of attempt
directories (`sha256(identity)`) differs from the coordinator step id
`root.<canonical_sha256(identity)>`, which hashes the JSON-quoted text.

### Recorded exchanges

A completed managed provider or agent turn can bind an owner-only
`exchange.txt` in that exact attempt directory. The writer publishes it
durably before `committed`. The row carries a top-level `exchange_digest`
(SHA-256 of the file bytes) and `exchange_omissions` together. The reducer
checks the pair and its managed turn independently of the result digest
and coordinator proof. It also admits older commits with neither field.

The attachment holds at most 64 KiB of UTF-8 display text from the
resolved task and the validated reply or typed result. Its sorted
omissions include `contract` for generated output instructions,
`interaction` for other messages, and `transport` for transport and
native store data. The list also records `prompt` when the resolved task
has no separate task slice, `sanitized` when escape or redaction changes
the text, and `truncated` when either section exceeds its budget and is
omitted in full. Treat the remaining authored and provider text as
sensitive. Any native action requires a separate proof.

Verified recovery of a pending turn can reuse an identical staged file after
synchronizing the file and attempt directory, or publish it from the
revalidated task input and completion of that ordinal. A publication failure
leaves the attempt pending.
Readers use the checked occurrence's committed row and the fixed file name
under its descriptor-rooted attempt directory. A completed occurrence with
both fields can report verified or truncated text, absent bytes as missing,
and invalid, mismatched or unsafe bytes as corrupt. Earlier commits and
attempts without a commit report unavailable. The result is validated and
replayed independently of the attachment.

### Optional Pi checkpoint evidence

A checked `pi-restricted-json.v1` agent turn can carry
`proof.checkpoint` alongside its native position. The reducer requires
the matching managed reservation and Pi adapter. The object contains
exactly `size` (1 through 4,194,304 bytes), `digest` (SHA-256 of the
complete file) and `location` (SHA-256 of the path and the file's device,
inode and change time). Both digests use the canonical `sha256:` form.
The writer hashes the same stable bytes it uses to confirm the final
reply. The checkpoint carries no native path or transcript.

A closed linear history with an exact successor and no tool use can
supply this evidence at original completion. A recovered, unpinned or
unsupported history can still provide a normal result. Neither recovery
nor a reader adds a checkpoint to an existing outcome. Reading or
replaying the result never requires the native file. A historical fork
requires the current complete file to match the checkpoint, the verified
exchange and the result. A later row makes an earlier selection ineligible.

### Coordinator records and child runs

A run reference commits as `committed` with `effect_class: "run_ref"` and
`proof: {settled_result, artifacts}`. `settled_result` is the ledger's
settled record with exactly `accounting_digest`, `attempt_ordinal`,
`child_run_id`, `child_terminal_state_digest`, `evidence_manifest_digest`,
`pending_row_digest`, `result_contract_digest`, `result_payload_digest`,
`run_ref_root`, `step_config_digest`, `visit`, `workspace_delta_digest` and
`workspace_path` (`run_ref_root` and `workspace_path` absolute) and
`visit: {parent_run_id, execution_frame_id: "root", call_frame_id: null, step_id: "root.<digest>", visit_count: 1}`
bound to the identity; `artifacts` holds the flattened `accounting__*` and
`workspace_delta__*` entries and `value`. `run-ref-attempts.jsonl` keeps its
2.24 wire (stages `allocated`, `materialized`, `setup_completed`,
`program_prepared`, `launched`, `child_completed`, `delta_captured`,
`completed_pending_parent_commit`, `committed`). The sequence is `started`,
the child attempt through the ledger, `result.json`, `committed` with the
proof, `settled` with `by: settle`. A stop after `committed` is reconciled
on the next resume from the proof without a second child, appending `settled`
with `by: reconcile`. A committed coordinator is never superseded: an
invalidation whose suffix contains one refuses whole with
`invalidate_coordinator_committed`. A run reference that fails before its
child records `failed` with code `evaluated_execution_failed` and `exit_info {}`;
resume retries it at the next ordinal.

An agent turn commits with `effect_class: "agent_turn"` and the inline
continuation proof; `settled` with `by: settle` follows immediately (local
bookkeeping, no prompt); a stop after `committed` is reconciled on the next
resume from the proof with `by: reconcile`, with no native append. A
committed turn is never superseded (`invalidate_coordinator_committed`).

A target-2.35 path child is an ordinary evaluated run in the clone's
`.orchestrate/runs/<child_run_id>` with its own fourteen-key header:
`workflow_file` relative to the clone root, recipe `source_roots: ["."]`,
`entry_workflow` the program entry, the four manifests and `input_file`
`null`, `input_overrides` the child's inputs, `run_ref_root` the host default
(the child publication names none), `result_root: .orchestrate/runs/<child_run_id>`,
`interpreters: {}`, and a journal of exactly one `terminal` `completed`
record. Its private `run_ref_path_child_result.v2` carries
`path_compile.program_identity.program_digest` equal to that header's
`program_digest`. `run_ref_path_child_result.v1` is retained only as the
historical result format of 2.24 children. The retirement candidate neither
creates nor executes those children; their entries refuse before child
publication under the [CLI support boundary](cli.md#executable-support-boundary).
Admitted child authority and return:
[design §9.3.1](../docs/design/workflow_lisp_evaluated_execution.md#931-path-child-admission-authority-and-return).

### Derived view (`state.json`)

`state.json` is rewritten atomically by the writer after each synchronized
record and reconstructed read-only by readers; it is never authority and
never supplies the profile: a stored view carrying the schema `3.0` or the
profile only routes a reader to the checked authority loaders. Exactly
these keys:

| Key | Value |
| --- | --- |
| `schema_version`, `result_persistence_profile`, `run_id`, `workflow_file`, `workflow_checksum`, `started_at`, `bound_inputs` | Copied from the header; `resume_request`, `run_ref_root` and `result_root` are not copied |
| `updated_at` | ISO timestamp of the last record that carries `time`, else `started_at` |
| `status` | `suspended` for an active durable host request before the writer-lock cases; `completed` or `failed` from a terminal; otherwise `settling` (a writer holds the lock and replay reaches `halt`), `running` (a writer holds the lock) or `interrupted` (no writer). Execution writers publish as active. Suspension publishes `suspended` even while its writer holds the lock; external host settlement publishes `interrupted` because it requires resume. Other `interrupted` projections use the reader's `run.lock` probe, never a heartbeat, PID or modification time |
| `memo_offset` | Exclusive end byte offset of the complete journal prefix the view represents (`0` for an empty journal) |
| `steps` | Object keyed by identity, one row per identity for its latest attempt, in order of first `started`. Row keys: `name` and `identity` (both the identity), `status`, `effect_class`, `attempt`, `result_path`, `started_at`; a committed attempt adds `value` and `output` (the same value), `completed_at`, `duration_ms` and `result_digest`, with status `completed`, `invalidated` (covered by a range record or a cut) or `settling` (a coordinator between `committed` and `settled`); a failed attempt adds `error: {type, code, exit_info}` with status `failed` (an `agent_turn` row's `exit_info` omits the journal's `locator`), and, while the run's status is `running`, `retry_at` (ISO time) when its `failed` record carries one and the promise is still the running invocation's: no later row is a `terminal`, an `invalidated` or a `rebased` record, a `started` row that replaces an attempt left pending, or a row whose `time` is past it; a start without an outcome has status `running`, except an active host suspension is `suspended` and a start a range or cut retired is `invalidated`; a committed `agent_turn` row adds `agent` (allocation identity), `predecessor` (turn identity or `null`), `continuation` (`initial` when `predecessor` is `null`, else `continued`) and `locator_present: true` from its proof; a committed `agent` row adds `agent` (its own identity); no locator, position, native path or tmux target ever enters the view. Only when the journal has a `rebased` record: every row adds `program`, the index in `programs` of the program in force when its latest attempt started; a row whose attempts were written under programs that make some of them provider-class (`provider`, `provider_phased`, `agent_turn`, `run_ref`) and some not adds `metered_attempts`, the ordinals of its provider-class attempts (never empty), which `report` meters instead of `1` to `attempt`; a class change that stays on one side of that split adds nothing. Rows stay for identities the current program no longer has |
| `programs` | Present only when the journal has a `rebased` record: one `{digest, time, cut}` per program in lineage order, the first with the header's `program_digest`, `started_at` and `cut: null`, each later one with its record's `program_digest`, `time` as an ISO timestamp and `from_offset`. Editable runs include each program's `source_revision` |
| `pending_host_input` | Present only for an active host suspension; frozen request plus `identity`, `attempt`, `result_path` and observational `deadline_elapsed`; absent otherwise |
| `current_step` | `{name, identity, attempt, result_path}` of the latest pending start or unsettled coordinator, else `null` |
| `next_effect` | The identity of the first uncommitted effect replay reaches when nothing is in flight, else `null` |
| `error` | `{type, code, message}` from a failed terminal, else `null` |
| `workflow_outputs` | The completed terminal's value, exactly as the program returned it (object, list, scalar or `null`), else `null` |

The view carries no `step_visits`, `transition_count`, `call_frames`,
`for_each`, `repeat_until`, `context`, observability sessions, summaries,
prompt audits or heartbeat, and no step-name keys.

Projection is one read-only pure replay of the checked program over the
active commits, using stored values only: it performs no fresh build,
locator IO, C4 or C6 preparation, dispatch, reconciliation or tail repair,
and it reads nothing under `effects/`. `report_snapshot` additionally reads
only `effects/<sha>/attempt-<n>/usage.json` of provider-class steps, or of the attempts a row's `metered_attempts` lists (the
[usage rules](observability.md#report-usage)), never a recipe, prompt,
stdout or result file.
A completed terminal must agree with replay's `halt` value and every
coordinator commit must be settled, else the reader reports
`memo_inconsistent` (V3) with no outputs; a replay that stops at a pure
failure before any terminal is reported as the run stands, with no error row.
Readers snapshot a complete-line prefix and ignore a partial tail without
truncating it. A missing, stale or malformed stored view is reconstructed
in memory from authority, not repaired, and an older completed snapshot is
never the current terminal.

View owner: `orchestrator/workflow/evaluated/views.py`
(`has_evaluated_authority`, `load_evaluated_view`, `report_snapshot`).
Consumers: `orchestrator/state.py` (`RunState`),
`orchestrator/cli/commands/report.py`, `orchestrator/dashboard/scanner.py`,
`orchestrator/monitor/scanner.py` and `orchestrator/monitor/classifier.py`.
Authority is recognized by the presence of `run.json`, `closed_program.json`
or `memo.jsonl`, or by a view carrying the schema `3.0` or the profile,
before any flat-route status or schema check.

### Writer sequence and durability

1. Run creation: create the run root and synchronize its ancestors; under the
   run writer lock create the empty `memo.jsonl`, publish `closed_program.json`
   and then `run.json` by synchronized atomic replacement, and synchronize the
   root. An editable run publishes its source bundle before `run.json`.
   Nothing is dispatched before the required authority files exist.
2. Each record: validate, append one line, `fsync`; then reduce the
   synchronized prefix, replay it and atomically replace `state.json`; only
   then continue to the next dispatch. If the view replacement fails
   (`view_write_failed`), the appended record remains authority, no `failed`
   row or terminal is fabricated, and execution stops with exit `1`.
3. An external attempt: `started` appended and synchronized, then exclusive
   creation of the attempt directory, then launch; `committed` or `failed`
   afterwards; a coordinator's `settled` after its `committed`. A host request
   instead publishes rebuildable views and one `suspended` row, with later
   ordinary inline commit and no launch, `failed` closure or `settled` row.
4. A completed terminal is appended only when no attempt is pending and no
   coordinator is unsettled; a failed terminal likewise, and an unchanged
   failed terminal is never duplicated.
5. Resume holds the same writer lock, runs the read-only preflight of
   [CLI](cli.md#resume-preflight-precedence), and only then repairs a torn
   tail and continues. A resume whose replay reaches the recorded completed
   terminal returns it with no change to authority, memo, attempts or views,
   however often it is repeated.
6. A second writer on the run root and a competing run in the workspace are
   refused; the codes are in [CLI](cli.md#diagnostics).
7. A source switch publishes its verified bundle and program without replacing
   prior artifacts. The writer synchronizes the retained directory before
   appending the record, including when it reuses existing artifacts. The
   synchronized `rebased` record is the publication point.
   An incomplete record leaves the prior revision in force. After a complete
   record the named artifacts are required. On uncertain sync or view failure,
   the writer reports that the change may be or is in force and stops before
   dispatch. Otherwise it reloads authority and replays from the root under
   the same writer lock.

Snapshots and forks ([CLI](cli.md#run-fork-and-tune-prototype)) add no file and no
field to a run root. A snapshot directory, `DIR/<run id>/<seq>/`, and its
`index.jsonl` lie outside the workspace and are not run state: the runtime writes
them when an invocation asks and never reads them. A fork's run root is a copy
of its parent's, at the same relative place in the fork's workspace, cut back to
what existed when the snapshot was taken: the journal's first `journal_bytes`, the
attempt directories started before them, and no `state.json`. It carries the
parent's run id; the fork then appends to its own copy only, under the ordinary
records (`rebased` for a changed setting, none of its own for `--rerun`).
`FORK_DIR/fork.json` and `tune`'s `OUT/tune.jsonl` are evidence beside run roots,
read by no runtime path (`resume` and `invalidate` test only whether a
`fork.json` lies beside the working directory, to refuse a fork's workspace).

Commands, resume precedence, the diagnostic table and invalidation are in
[CLI](cli.md#evaluated-execution-target-235); command and provider requests,
closure evidence and typed input documents in
[Step IO](io.md#evaluated-command-and-provider-io-target-235); target
admission in [Versioning](versioning.md).

## Durable Host Input State And Recovery

Historical target-2.32 workflow contract (the current target-2.41
[contract](#evaluated-durable-host-input-target-240) is separate): new request execution and
`input answer`/`cancel` settlement are retired; those public commands refuse
before locks or writes. `input get` remains a read-only reader of the stored
request ([CLI](cli.md#executable-support-boundary)).

Target 2.32 defines one host-operation contract. A participating root run has
at most one `human_input` record, with exactly `request_id`,
`resume_scope` (`root_workflow_file` plus ordered `call_frame_ids`),
`runtime_step_id`, `enclosing_step` (`step_name`, `step_id`, `visit_count`),
`loop_iteration` (null or the existing loop identity), `question`, `status`,
and, once settled, `reply`. The status is only `pending`, `answered`, or
`consumed`; cancellation is `reply.variant: CANCELLED`, not a status. A
reply is exactly `ANSWERED(text: String)` or `CANCELLED`; only the `ANSWERED`
variant has text, while cancellation has no inactive text member.

Creating a request preserves the reached root/frame/node/visit/loop identity,
marks only the aggregate root `suspended`, and leaves reached child frames and
their cursors `running`. A later overlapping pending or answered request is
rejected. The latest request supplies the bounded idempotency window: an
identical submission is accepted, conflicting submissions reject, and an ID is
stale after another request replaces it. Submission holds the existing root
writer lock, records only the validated reply, and never executes or resumes a
workflow. It does not alter original `bound_inputs`, recorded launch arguments,
or program identity.

Consumption is one aggregate-root atomic write: it validates the exact answered
request and reached position, finalizes the complete fixed `HumanReply` result,
applies ordinary result/dataflow publication at the existing direct or
iteration-qualified placement, marks the request consumed, and returns the root
to `running`. No consumed record may exist without that finalized result, and a
consumed request cannot republish it. Failed writes refresh from the durable
snapshot and preserve atomicity; no separate request store, lock, child-frame
status, or provider-style bundle is authoritative.

Completed replies use only `reuse_validated_human_reply`. Its effect and
boundary kinds are both `request_input`; its sole requirement is the fixed
HumanReply result-contract digest. A completed reference contains the existing
checkpoint base identity, `evidence_kind: human_reply`, that contract digest,
and the canonical digest of the complete committed artifact mapping.
Authoritative reuse resolves exactly one completed runtime node and positive
visit through the existing scoped state/iteration projection, validates the
full active reply, and compares both digests. Display names, highest visits,
the latest root request, and fabricated provider bundles are not authority.
Missing, malformed, ambiguous, or mismatched evidence fails closed.

An unanswered resume remains suspended without dispatching work. An answered
resume reaches and consumes the recorded reply through the normal checked
path; completed upstream work remains subject to its existing reuse guards.
For a crash after consumption and before checkpoint publication, recovery uses
the existing completed-effect policy or fails closed. It never automatically
creates or asks a replacement question.

- Output contract failure shape
  - If `expected_outputs`, `output_bundle`, or another deterministic structured
    output contract fails validation after a successful execution
    (`exit_code: 0`), the step is marked failed with:
    - non-zero `exit_code` (currently `2`)
    - `error.type: "contract_violation"`
    - `error.context.violations: []` describing individual contract violations

- Loop state representation
  - Per-iteration indexing: `steps.<LoopName>[i].<StepName>` stores step results for each iteration.
  - These indexed keys are presentation views. v2.0 lineage/freshness bookkeeping uses the qualified `step_id` embedded in each result payload (for example `root.loop_publish#0.produce_in_loop`).

- State integrity
  - Atomic writes: write temp file then rename.
  - Call result files are read, created, checked, and cleared beneath a
    descriptor-rooted workspace owner pinned before effects; run-owned bundles
    outside that workspace use one aggregate run-root owner pinned by the
    executor. Parent components are opened descriptor-relative as no-follow
    directories; result-file reads use no-follow, nonblocking opens and require
    a regular file by `fstat`, so symlinks and FIFOs fail closed. Call-frame
    and per-attempt roots are independent descendant leases, closed after their
    scoped work; promotion opens a fresh descendant from the cached run owner.
    The owning executor closes each cached owner at its lifecycle boundary.
    This authority covers expected outputs and result bundles, not state
    metadata or logs.
  - Include workflow checksum to detect modifications.
  - Historical corruption recovery used backup repair or a force-restart
    root. The current package refuses these historical profiles before locks
    or mutation; neither flag restores this execution path.
  - Provider attempts are at-least-once. After all ordinary source, checksum,
    projection, bound-input, checkpoint, and completed-result guards pass, an
    exact interrupted in-flight visit is discarded and re-run; malformed,
    ambiguous, or checksum-incompatible state still fails closed.

- State backups and cleanup
  - `--backup-state` and `--debug` are accepted and write no state backups.
  - `clean --older-than <duration>` removes old run directories (see `cli.md`).

- Logs directory (see `observability.md`)
  - `logs/` contains `orchestrator.log`, `StepName.stdout` (when large or parse error), `StepName.stderr` (when non-empty), and optional debug artifacts.

## Provider-Call Policy Identity And Resume

- Present Workflow Lisp provider-call policy is execution input. Authored
  `:model`, `:effort`, and `:timeout-sec` syntax and the resulting executable
  provider-step fields participate in the existing authored-source, build,
  program, and workflow-checksum identity surfaces. Adding, removing, or changing
  a keyword or binding expression is program drift, not report, debug, or
  source-map-only drift.
- Runtime model/effort values remain ordinary bound workflow/procedure inputs and
  are governed by existing bound-input, checkpoint, and completed-boundary reuse
  validation. Timeout remains ordinary `timeout_sec`; no second timeout or state
  path is introduced.
- Public `.orc` resume rebuilds the candidate through the ordinary frontend build
  path before applying source/build/program identity, root and callee workflow
  checksum, bound-input, checkpoint, call-frame, and provider-step guards.
  Unchanged policy may reuse a completed provider boundary only through those
  normal guards. Changed policy is rejected; resume may not patch old state,
  ignore the difference, or manufacture a compatibility alias.
- Provider registry/template drift remains operational configuration and is not
  newly checksum-bound. No checksum exception, identity remap, migration upgrader,
  or family/provider-name special case is authorized by this policy surface.
- State, compiled Core/executable provider configuration, and existing identity
  guards remain authoritative. Runtime plans, semantic/runtime reports,
  dashboards, debug YAML, and source maps may describe the call but are not
  policy or resume authority.

## Provider Prompt-Dependency Attempt State And Resume

- Provider attempts are at-least-once across ordinary, session, and phased
  provider execution. An exact interrupted in-flight
  visit is marked `interrupted` where truthful evidence is available, its
  partial result authority is discarded, and ordinary dispatch allocates a
  fresh attempt. The runtime emits the named operator-visible diagnostic
  `provider_attempt_interrupted_rerun` exactly once before re-paying the
  provider call. Provider prompts do not carry this runtime obligation.
- A Workflow Lisp provider boundary with a typed prompt-dependency contract
  allocates its attempt ordinal in root `RunState.provider_attempt_allocations`.
  The member is omitted while empty. It is root-owned across ordinary, loop,
  call-frame and phased execution;
  nested state managers do not maintain competing counters.
- Each allocation entry is a plain monotonic counter: its closed current form
  contains the exact scope plus `last_allocated_ordinal`, and a Q3-bound scope
  additionally retains its existing optional
  `prompt_fragment_identity_schema_version` authority. The current form never
  contains lifecycle events. One exclusive run-lifetime lock serializes all
  state writers for `run` or `resume`; inside it, an in-process lock increments
  the counter and the ordinary atomic state writer persists it. A discarded
  ordinal and any partial attempt directory are never reused for different
  execution content. Historical lifecycle-event lists may be read only to
  derive the same counter and are omitted by the next write; evidence paths and
  records never allocate an ordinal.
- The provider lexical checkpoint identity includes the typed dependency
  contract, including required/optional partition, position, and instruction.
  Changing that contract is incompatible program input. Mutable file-content
  digests observed by one attempt are not automatic invalidation input for a
  compatible completed result.
- Pending or failed execution allocates a new attempt and takes a fresh
  immutable dependency snapshot. Compatible completed-result reuse returns the
  committed structured result without reopening dependency files.
- Workflow Lisp attempt records are content-free evidence views derived from
  the immutable in-memory snapshot. They do not contain dependency bodies or
  prompt text and are not provider selection, execution, checkpoint, or resume
  authority. They are best-effort audit evidence: absence, truncation, or an
  incomplete record after interruption does not fail recovery. Runtime does
  not enumerate or validate earlier records when resuming.
- A terminal-only offline validator may derive a content-addressed validated
  index from a frozen authoritative allocation projection and immutable record
  digests. That index is reproducible, non-authoritative evidence; runtime and
  resume never read it. A later authoritative state change makes an older
  index stale rather than changing runtime behavior.
- Compatible completed-result reuse remains authoritative and returns the
  committed structured result without invoking the provider. At-least-once
  discard-and-rerun applies only to a validated in-flight visit. Missing,
  malformed, ambiguous, foreign, or checksum-incompatible state still fails
  closed before any provider launch.
- The Provider-Isolation Bundle-Transfer Journal section is not amended by this
  contract pivot. Its transfer reconciliation and implementation remain
  unchanged until the separately owner-gated ML-3 tranche; recovery may not
  discard or bypass isolation-transfer authority.

## Workflow Lisp Prompt Fragment Attempt State And Resume

- A target-2.20 fragment-backed provider boundary uses the same root-owned,
  monotonic provider-attempt allocation as typed prompt dependencies. Its
  compiler dependency contract has origin `workflow_lisp_prompt_fragment`;
  even a fragment with no document slots allocates and publishes an explicit
  prompt snapshot for the receiving attempt.
- The provider lexical checkpoint and executable provider configuration retain
  the paired `CompilerPromptFragmentContract` and
  `compiled_prompt_fragment_identity`. Construction, bundle validation, and
  pre-provider preparation reject an absent, malformed, or mismatched pair and
  reject disagreement with the Semantic IR carrier. (Semantic and Executable IR were the flat
  route's carriers; their code was removed on 2026-11-12, local git tag `archive/old-ir-stack-2026-11-12`.)
- The receiving attempt publishes one closed
  `workflow_prompt_fragment_snapshot.functional.v1` record with
  `record_kind: prompt_snapshot`. It extends the established functional
  prompt-dependency record with the required fragment identity while retaining
  the schema-2.1 allocator projection, immutable publication, and terminal
  validation owners. Extern-backed dependency records remain byte-compatible
  and do not acquire a fragment identity.
- Compatible completed-result reuse validates the ordinary source, program,
  call-frame, bound-input, lexical-checkpoint, and completed-boundary guards,
  then returns the committed structured result without reopening document
  fills or re-executing the provider. Missing or changed fragment carriage is
  incompatible program state, not a reason to reuse or reconstruct evidence.
- Runtime and resume do not read prompt snapshot evidence or its offline index.
  The record contains digests and closed attempt/compiler metadata, not
  semantic result authority. Schema 2.1 state remains authoritative; the
  fragment snapshot adds no state field, alternate checkpoint, or recovery
  channel.

## Target 2.21 Prompt Output-Position Attempt State And Resume

- A fragment application containing `:out` retains the paired
  `compiled_prompt_fragment_identity.v2` and
  `compiler_prompt_fragment_contract.v2` through Semantic IR, Executable IR,
  persisted configuration, lexical checkpoint, and runtime preparation (the
  flat route's carriers, removed on 2026-11-12).
- The carrier's declaration-ordered
  `output_positions[*].expected_output` objects must equal the provider
  configuration's `expected_outputs` rows exactly. Missing, extra, reordered,
  malformed, v1/v2-mixed, or unequal carriage is incompatible program state
  and fails before provider preparation.
- After a successful provider process, the output-position contract and the
  one prompt-owned structured-result contract validate into local mappings.
  The step commits neither mapping until both succeed, then merges the
  disjoint maps into one ordinary step-artifact update.
- Compatible completed result reuse applies the existing source, root,
  call-frame, bound-input, checkpoint, and completed-boundary guards and
  returns the committed result without a second provider call. Identity or
  projected-contract drift is ordinary program drift. Runtime does not reopen
  the output file or reconstruct the v2 carrier from current source.
- Target-2.20 Q1 applications retain exact v1 identity/carrier bytes,
  snapshot evidence, runtime behavior, and compatible completed result reuse.
  This additive contract does not change state schema `2.1` or create another
  result, artifact, checkpoint, snapshot, or recovery channel.

## Target 2.22 Prompt-Attempt Identity State And Resume

- The optional identity-version and compiler binding-plan carriers participate
  in ordinary target-2.22 program/configuration and lexical-checkpoint
  compatibility. A direct fragment-backed target-2.22 boundary requires the
  exact pair through persisted provider configuration and `RuntimeStep`.
- The root-owned counter-only provider-attempt allocation remains the sole
  ordinal authority. Each successfully prepared attempt writes one closed
  `workflow_prompt_fragment_snapshot.functional.v2` before launch. A provider
  policy that cannot be prepared publishes the closed Q3 preparation-failure
  record; failed publication leaves an ordinary allocation-only gap.
- The v2 snapshot retains and validates the complete v1 projection, then adds
  the five-role attempt identity with exact cross-field equality for final
  prompt, compiled fragment, document rows, shown groups, and injection.
  Content sealing and report-time loading both fail closed on a
  malformed, open, tampered, or mismatched record.
- Attempt identity records and role digests are non-authoritative. Compatible completed-result reuse uses the
  existing source, root, call-frame, bound-input, checkpoint,
  result-contract, and completed-boundary guards without reading Q3 evidence.
  A pending or failed boundary allocates a fresh attempt and evidence record.
- Target-2.20/2.21 state, checkpoints, functional-v1 evidence, and reuse stay
  byte-compatible. Q3 does not change state schema `2.1`.

## Workflow Prompt-Attempt Result Binding State And Resume

- State schema `2.1` is unchanged. A newly executed provider result that
  satisfies the complete ordinary identity-v1 eligibility predicate in
  `providers.md` carries one runtime-owned
  `StepResult.debug.prompt_attempt_result_binding`. The member is optional at
  the state-schema level so ineligible and pre-Q4 results remain valid, but it
  is required for every newly executed eligible result. The closed locator has
  exactly these fields:
  - `schema_version`:
    `workflow_prompt_attempt_result_binding.v1`;
  - `scope_sha256`: the canonical key of the root-owned provider-attempt
    scope;
  - `attempt_ordinal`: the positive ordinal of the successful attempt;
  - `evidence_relative_path`: the deterministic scope-and-ordinal
    run-relative evidence path;
  - `evidence_file_sha256`: the canonical digest of those exact evidence
    bytes; and
  - `record_kind`: exact `prompt_snapshot`.
  Other independently owned `debug` members remain admissible, but the closed
  locator admits no additional field and contains no result, prompt, role,
  score, provider-output, or report data.
- Runtime constructs the locator from the retained in-memory publication result
  only after the provider result and every
  prompt output-position and structured-result contract have passed the
  unchanged state-atomic Q2 validation boundary in `io.md`, and after the
  evidence path and digest agree with the retained scope and successful attempt
  ordinal. It attaches the locator to that same result dictionary before the
  normal reached-state commit. Top-level, call-frame, and generated loop-step
  persistence therefore commit the validated result, its artifacts, and its
  locator in the same state mutation; there is no separate result-commit
  event or second persistence authority.
- A failure before that reached-state mutation commits no binding. If the
  state mutation fails, neither the reached result nor its locator is
  available at that boundary. A completed-boundary resume reuses the
  co-persisted result and locator through the ordinary compatibility guards
  without preparing a provider or reopening evidence.
- The locator is optional, non-authoritative debug state and does not
  participate in source, program, checkpoint, result-contract, or
  completed-boundary compatibility. A compatible pre-Q4 completed result
  without it remains loadable and reusable. Its judgment view reports the
  association as unavailable; runtime and reporting never backfill the
  locator, select the last attempt, or make missing or damaged evidence
  invalidate that completed result.

## Evaluated Phased Provider Attempts (Target 2.39)

This selected target extends only the evaluated persistence profile. It does
not reopen historical schema-2.1 phased execution. The
[phased design](../docs/design/workflow_lisp_phased_contract_delivery.md#evaluated-prepare-commit-and-settlement)
defines the closed proof and attempt-receipt fields.

- `provider_phased` is one coordinator class throughout checked programs,
  site classification, memo reduction and replay. Its normal evaluated
  identity, full activation path, input/dependency digest and ordinal are the
  only attempt identity. Source compilation gates the defining source at
  2.39; source-free artifact validation gates the closed program's top-level
  target and exact class shape. Existing `provider` nodes remain composed.
- `prepare` validates and freezes the full candidate, proves natural shutdown
  and ingress completion, restores/verifies bytes, then persists the pending
  coordinator receipt. The evaluator alone writes `committed` with inline
  `evaluated_phased_provider_commit.v1`; only afterward may the coordinator
  settle and the evaluator append `settled` (K2).
- The inline proof binds identity, ordinal, input digest, result path/canonical typed-value digest,
  exact frozen candidate manifest (with separate raw-byte hashes), canonical prompt digest, actual-delivery
  seal and natural shutdown proof to that commit. Its closed shape and
  contextual bindings are validated before settlement or reuse. Cross-run,
  cross-activation or cross-attempt substitution fails closed. Ordinary
  descriptor-rooted IO validates bytes before commit; memo-hit settlement
  does not reopen candidate files or require diagnostic evidence.
- `phased-attempt.json`, schema `evaluated_phased_provider_attempt.v1`, is the
  minimal attempt-local operational receipt. It binds candidate-absence
  ownership and exact private transport reservation durably before backend
  allocation. Its states are `intent`, `prepared`, `settled`, `abandoned`;
  prepared/settled retain the same inline proof. The settled variant has only
  schema version, state and proof; it requires no transport reconstruction.
  This record owns cleanup,
  never a workflow result or a phase-resumption cursor. Paths and transport
  locators are checked against the memo-derived attempt and checked effect
  before any read, deletion or adapter cleanup. The transport reservation binds
  the exclusive namespace, full token and namespace/lease identities; the
  adapter's durable command, server, pre-exec group and revocation records supply
  private resource-cleanup authority. Their exact shapes and ownership belong
  to the [adapter design](../docs/design/workflow_lisp_phased_contract_delivery.md#adapter-reservation-and-resource-ownership),
  separate from the inline commit proof and diagnostic phase ledger.
  The controller-owned submit endpoint separately records its process and
  observed socket identity in `submit.json`; its [ownership protocol](../docs/design/workflow_lisp_phased_contract_delivery.md#submit-endpoint-ownership-and-recovery)
  proves worker quiescence or controller death before recovery cleanup. The run
  writer lock alone is not such proof. Endpoint admission is read-only before
  adapter cleanup; endpoint cleanup then precedes candidate cleanup.
- On a committed memo hit, validate the inline proof and idempotently finish
  settlement (K3), without provider dispatch, candidate reconstruction or
  phase-ledger reads. Inline proof may reconstruct an absent/torn receipt as
  settled under a no-follow, memo-derived directory pinned for that operation;
  a foreign-bound receipt or root replacement observed during the operation
  fails closed without overwrite. No file descriptor is presumed to survive
  a process restart. After the ordinary input/memo/proof checks, an absent exact
  attempt directory and its required canonical parents may be recreated under
  the retained run root and writer lock, then pinned to write only the settled
  receipt. Unsafe ancestors,
  symlinks, non-directory paths and permission errors are not absence; no
  candidate or transport files are recreated. Preserve committed
  authority if settlement fails. A
  committed phased coordinator cannot be superseded or invalidated (K8).
- An exact uncommitted interrupted attempt follows generic K4: bound cleanup
  to its private namespace, settle all resource-creating clients, durably revoke
  late provider launch, prove its owned group empty and bound server absent,
  then clear only
  its owned provisional candidates, preserve its attempt evidence, emit
  `provider_attempt_interrupted_rerun`, and allocate the next ordinal. Even a
  prepared-but-uncommitted result is discarded. No partial task/client/queue
  state is resumed. Incomplete or ambiguous ownership/cleanup refuses launch;
  it does not create historical sticky quarantine. The same cleanup rule
  applies before retrying a latest uncommitted `failed` attempt; a live failure
  may mark ownership abandoned only after resource and candidate cleanup.
  Active/unresolved command state, identity mismatch or missing socket after
  failed/timed-out creation is incomplete cleanup, not absence proof; candidates
  remain untouched and no replacement attempt is allocated. Cleanup has a
  separate bounded recovery deadline and cannot renew the expired live attempt.
- Initial ownership publication uses file fsync, atomic rename and directory
  fsync before backend allocation. All later receipt transitions atomically
  replace the canonical file; no admitted operation removes it. Assuming the
  filesystem honors that durability, checked absence of the first missing
  component of the fixed memo-derived path below the retained run root
  (`effects`, identity-hash directory, attempt directory or canonical receipt)
  classifies the latest uncommitted attempt as not dispatched. Open each
  existing directory descriptor-relatively without following symlinks; accept
  only `ENOENT` from the immediate child lookup after revalidating the retained
  root and every opened ancestor identity. Missing or replaced owners and
  unsafe or ambiguous operations refuse, including errors during identity
  revalidation. Preserve its files, perform no candidate
  cleanup or transport scan, and invent no abandoned receipt before the next
  ordinal. Unsafe/ambiguous reads and present malformed ownership refuse without
  mutation. External deletion or rollback of previously durable evidence is
  outside this crash model; it is not distinguishable from pre-publication
  interruption. See the [absence rule](../docs/design/workflow_lisp_phased_contract_delivery.md#initial-ownership-publication-and-absence-classification).
- Diagnostic phase-ledger loss or truncation alone does not block recovery.
  The adapter covers the crash window between resource allocation and returning
  a live handle through its preallocated private reservation. Diagnostic files
  do not establish operational ownership or dispatch.
- The existing phase ledger remains content-free audit evidence.
  `publication_succeeded` can be emitted only after memo commit and cannot
  substitute for it. Old Q3/Q5 reports, functional snapshots and schema-2.1
  state/checkpoint fields remain historical and are not recovery inputs.

## Target 2.23 Phased Contract Delivery State And Resume

- Phased delivery remains on state schema `2.1`. Persisted provider
  configuration and lexical checkpoint configuration carry the ordinary
  provider call policy extended by exact `delivery` and
  `materialization_attempts`, the exact
  `workflow_prompt_attempt_identity.v2` selection, and the retained
  `compiler_prompt_attempt_binding_plan.v1`. Missing, extra, downgraded, or
  unequal carriers fail closed before provider preparation and during
  checkpoint/completed-boundary compatibility validation.
- Runtime evidence and report surfaces form a separate version-closed family:
  `workflow_prompt_attempt_composition.v2`,
  `workflow_prompt_attempt_provider_policy.v2`,
  `provider_phased_protocol_frame.v1`,
  `workflow_prompt_fragment_snapshot.functional.v3`,
  `provider_phased_candidate_digest_manifest.v1`,
  and `provider_phased_delivery_diagnostic.v1`. They are validated evidence
  schemas, not persisted provider-configuration/checkpoint carriers and not
  workflow-state authority. Missing, malformed, downgraded, or mixed-version
  evidence fails its owning validation boundary closed.
- Identity v2 preserves canonical-composed identity separately from its exact
  ordered `actual_deliveries`. A requested or offered turn is not an actual
  delivery until its durable receipt proves delivery. Functional-v3 evidence
  is content-free and validates this distinction; it never stores prompt,
  candidate, result, submit, command, or environment bytes.
- Historical: `workflow_prompt_context_report.v2`, the report's projection of
  v1 and v2 attempts and their comparison, is no longer produced; `report`
  reads evaluated runs only. Its contract and producer are kept at the git tag
  `archive/retired-run-readers-2026-11-11`.
- Each phased attempt owns one append-only
  `provider_prompt_phase_ledger.v1` JSONL sidecar. Its header is sequence zero,
  subsequent events are contiguous, and terminal rows close the grammar.
  Offline validation reads only ledger bytes and returns a closed validation
  status. The ledger, its digests, candidate manifests, diagnostics, receipts,
  and terminal events are evidence only and cannot satisfy a result,
  checkpoint, route, retry, or resume guard.
- Provider output positions and the structured result publish in one guarded
  state commit only after the candidate is jointly valid, frozen, naturally
  closed, restored, and verified. No provisional artifact map, bundle value,
  lineage row, success state, or route value enters authoritative state.
- Compatible completed-boundary reuse validates ordinary source, root,
  call-frame, bound-input, checkpoint, result-contract, completed-state, and
  persisted completed-boundary event invariants. It does not open the phase
  ledger, candidate files, or attempt-evidence records and does not reconstruct
  evidence from current source.
- An interrupted nonterminal phased visit is detected from authoritative
  `current_step` state. After ordinary guards validate the exact visit, its
  partial ledger/candidate authority is discarded and the whole phased visit
  re-enters at the task turn with a fresh attempt and
  `provider_attempt_interrupted_rerun`. Same-attempt materialization-only retry
  remains unchanged. Missing, malformed, conflicting, or ambiguous
  authoritative state needed to classify the boundary fails closed; missing
  or torn evidence alone does not.

## Target 2.24 `run-ref` State, Settlement, And Resume

- Target-2.24 `run-ref` remains on state schema `2.1`. The parent keeps one
  append-only `run_ref_attempt_ledger.v1` beneath its run root, keyed by the
  complete runtime step identity and visit. Ordinals are positive, contiguous
  per key, and never reused. Every row binds source, program, input, policy,
  step-config, capsule-or-compiler, checked-out tree, post-setup baseline,
  child-run, result contract/payload, workspace delta, accounting, and evidence
  manifest digests plus closed stage/status and timestamps.
- `RepositoryRevisionId` contains exactly normalized locator, resolved commit
  SHA, materializer version, submodule policy, LFS policy, and authored
  setup-command identity. The verified Git tree ID, compiler/runtime identity,
  and post-setup baseline tree digest are distinct row/config/evidence fields;
  none silently widens repository identity. The canonical absolute run-ref
  root is persisted and must agree on resume. Its default is
  `~/.local/state/orchestrator/run-ref`; an explicitly configured replacement
  must be absolute.
- The parent state manager is the sole writer of parent state and the attempt
  ledger. Each child is an ordinary top-level run in the fresh clone's
  `.orchestrate/runs/<child-run-id>` and holds its own ordinary run-lifetime
  writer lock. Child state never becomes nested parent state, and a child never
  writes the parent ledger.
- The settlement sequence is closed: allocate/persist an ordinal; materialize,
  setup, decode-or-compile, bind inputs, and launch; validate terminal child
  state and declared outputs; freeze delta/accounting/evidence; atomically mark
  the row `completed_pending_parent_commit`; atomically persist one parent
  state transition that stores `StepResult.run_ref` plus typed artifacts and
  clears `current_step`; then append the row's `committed` transition. The
  parent state transition is the sole result settlement point. The settled
  result binds the exact pending-row and evidence digests.
- A crash after parent settlement but before the adjacent `committed` row is
  reconciled only from that fully validated settled result and exact pending
  row; reconciliation appends the missing transition and launches no child. A
  row without a settled parent result, including
  `completed_pending_parent_commit`, is incomplete and non-authoritative. Its
  available incident evidence is retained, exactly its attempt workspace is
  removed, a fresh ordinal is allocated, and execution rematerializes and
  reruns through ordinary control flow.
- Completed reuse requires the current `RunRefStepConfig`, settled result,
  unique bound ledger row, child terminal result, exact result contract and
  payload, delta, accounting, and evidence digests all to validate. Multiple
  candidates, result/row disagreement, missing or malformed authority,
  unreadable evidence, changed root, or failed exact discard fails closed and
  never silently restarts or reuses.
- The lexical checkpoint policy is exactly
  `reuse_validated_run_ref_result`. Its identity includes the canonical
  `RunRefStepConfig` digest and retains all existing root, callee-checksum,
  call-frame, bound-input, and checkpoint validation. A validated committed
  `run-ref` result may be reused as a durable effect result; no effect-identity
  memo key or cross-run memo is created.
- `WorkspaceDelta` metadata rows are complete and ordered by UTF-8 path bytes.
  Only text-diff content is bounded: 256 KiB per entry and 8 MiB total, with
  explicit truncation, complete catalog digest, omitted counts, sizes, modes,
  and old/new digests. `.git`, clone-local `.orchestrate`, and setup evidence
  are excluded. Declared artifacts remain child-contract-validated typed
  outputs; ledger/evidence views never substitute for them or for
  `RunRefResult$<site-digest>`.
- Under a target-2.35 evaluated parent the same ledger and child protocol
  apply, but the parent's settlement point is the memo `committed` record
  carrying the coordinator proof, not a parent state transition; see
  [coordinator records](#coordinator-records-and-child-runs).

<a id="proposed-run-ref-confined-child-state-target-238"></a>

## Run-Ref Confined Child State (target 2.38)

The command-only profile admits this persistence, recovery, export and cleanup
contract. Provider-specific authority below remains a prerequisite for separately
qualified public provider admission, not permission to dispatch providers.
The target-2.24 contract above, the evaluated
[coordinator records](#coordinator-records-and-child-runs), path-mode
configuration bytes and recovery, and the oracle that every pre-parent crash
of a path child discards the exact workspace and reruns fresh are unchanged.
Authority:
[run-ref confined child environments](../docs/design/workflow_lisp_run_ref_expression_environments.md#lifecycle-cancellation-and-recovery)
(D3, D5, D-f, R1, R2, N1, N5, P2, P3, Q1);
[evaluated execution](../docs/design/workflow_lisp_evaluated_execution.md)
carries the named amendments.

- Versions. Workflow mode uses `run_ref_static_config.v2` (checked child
  contribution, operand schema and the `run_ref_confinement.v1` policy with
  its profile constants); path mode keeps its configuration version and
  bytes. New operands, child artifacts, environment headers, image pins,
  external control roots, checkpoint headers, typed exports and the K4
  refinement are versioned together, discriminated by validated profile;
  mixed or unknown records refuse, old rows keep their meaning, and no old
  run or child is rewritten or adopted into the profile. Wire discriminators:
  `run_ref_confined_child_request.v1`,
  `run_ref_confined_child_terminal.v1` (proof of both outcomes),
  `run_ref_attempt_ledger.v2` (rows of this profile),
  `run_ref_checkpoint_header.v1`, `run_ref_image_executable_pins.v1`,
  `run_ref_environment_admission.v1` and `run_ref_exports.v1`.
  The ledger reader validates both v1 path rows and v2 confined rows in
  `run-ref-attempts.jsonl`; neither version reinterprets the other's authority.
- Identity. Parent program identity covers the child workflow's canonical
  definition, its signature, its canonical dependency/configuration closure
  and the image and policy literals. Runtime input identity additionally
  binds the resolved revision, explicit inputs and path content snapshots.
  Child admission binds the verified Git tree, materialization policy,
  imported snapshot digest/platform, executable/config closure and profile
  version. Source paths and lines are provenance, not identity. Each loop or
  call activation has a distinct K7 visit, even for identical inputs; the
  child's sites never alias the parent's.
- Allocation reserves the checked request/configuration, resolved revision
  (an ordinary reached effect input), inputs, child run id, workspace/control
  identities and budget opening before the first charged admission/rehash.
  This reservation does not assert successful environment admission. Complete
  the child artifact/environment bindings before any candidate release.
  Budget belongs to the semantic parent visit; K4 replacement advances the
  attempt ordinal without renewing its allowance or inheriting release from
  the preceding attempt. The durable algorithm is
  [confined wall-budget recovery](#confined-wall-budget-recovery).
- Control root: beneath the parent run root, next to
  `run-ref-attempts.jsonl`, outside the clone and every guest mount. It holds
  the child run header, checked child artifact, memo, attempt evidence,
  checkpoint header and holder release gate; there is no receipt object. The
  child's attempt ledger rows, the failed terminal row included, are rows of
  the parent's `run-ref-attempts.jsonl`. A confined child never compiles in
  the clone and creates no `.orchestrate` entry there. Its header records
  image executable pins (snapshot digest/platform, guest executable path,
  immutable executable/config closure) instead of host interpreter pins, the
  child-recipe variant within the existing schema `3.0` / profile
  `evaluated_execution.v1`. `workflow_file` is the absolute protected control-root
  `closed_program.json` locator, not authored source; `workflow_checksum` and
  `program_digest` equal the parent-bound checked child digest. The unchanged
  eight-field `resume_request` has `source_roots=[]`, `entry_workflow` equal to
  the checked child entry, all four manifest locators and `input_file` null,
  and `input_overrides` equal to the explicit child inputs; `bound_inputs` are
  ordinarily typed. `run_ref_root` is retained and `result_root` is the external
  child control root relative to the clone. Child recovery validates this checked
  artifact/recipe and image pins, without compiling source from that locator or
  from the clone. Parent public resume still fresh-builds and compares normally.
- Each holder launch has a boot- and attempt-bound containment identity
  (its exact scope unit and cgroup) and one `DurableLaunchReleaseGate`
  release fact, held in the control root's holder release gate. Persist the
  inventory before release; recovery distinguishes allocated-but-not-released
  from possibly released and kills every exact remnant, including `host`,
  under the writer lock before reading or repairing the checkpoint. An old
  boot's scope name alone never authorizes killing an object in a new boot.
- Checkpoint header, two-phase and keyed by effect identity and attempt
  ordinal: after provisioning, `committed` with identity `none`, ordinal 0
  and the baseline manifest digest; per checkpointed leaf, `intent`
  fsync-durable before the first clone write, then `committed` with the
  manifest digest after the clone's bytes are durable and before the
  effect's memo `committed`. It counts skipped sockets, FIFOs and device
  nodes. A leaf killed by the clamped timeout or wall exhaustion, a
  cancellation and a holder death are never checkpointed. A checkpoint that
  fails under a live controller kills the scope, re-freezes the partial
  clone, publishes `committed` for that attempt and ends the child as
  `FAILED` with holder-death mechanics, coded
  `run_ref_environment_escape_rejected` when the copier refused and
  `run_ref_environment_lost` otherwise.
- Header states on resume, after the recorded scope, including the `host`
  slot, is killed and empty: an `intent` header is repaired by re-freezing
  the clone and publishing `committed` for its attempt, which then reruns
  under §8.1; a `committed` header must match the clone's fresh manifest and
  name the last committed attempt or an uncommitted attempt newer than it.
  Only a digest mismatch fails closed, with `run_ref_environment_changed`,
  before release.
- Attempt snapshots: at `started`, clone files named by stable-command
  tokens, document fills and prompt dependencies are selected through the
  no-follow reader, checked against the evidence allowance before any byte
  is copied (`run_ref_budget_exhausted`), stored content-addressed against
  the checkpoint manifest digests, and recorded with their digests and the
  evidence map in `started`. On resume the snapshot bytes are verified
  against those digests before recomputation; a mismatch is tampered
  evidence and fails closed, never `effect_input_diverged`.
- Failed terminal row: a child concludes `FAILED` only through a row in
  `run-ref-attempts.jsonl`, binding code, detail, accounting, child/config
  identity, captured memo prefix length/digest, the acknowledged budget
  closure and one of the four
  [failed-terminal boundaries](#confined-failed-terminal-boundaries).
  First prove scope quiescence, persist and acknowledge the budget closure,
  then append and acknowledge this row under the parent writer lock; only
  then publish the child's effect `failed` (if a real started attempt needs
  it) and failed terminal under the child writer lock, before preparing the
  parent value. A crash before the row remains an interruption whose actual
  boundary and budget must be resolved; it is not unconditional permission
  to rerun. After the row, the child is terminal and never reruns, whatever
  its commit count; the row precedes K4 and §8.1. Resume repairs the missing
  effect `failed` only for `started_attempt`, and the missing child terminal
  for every variant. No site, ordinal or effect record is invented.
- Recovery follows the
  [design's recovery table](../docs/design/workflow_lisp_run_ref_expression_environments.md#lifecycle-cancellation-and-recovery)
  and the K4/K8 amendments. Rules the table does not hold: holder death
  under a live controller is not retried in the run; cancellation and
  wall-time exhaustion kill the scope, revoke the model capability, prove
  quiescence without checkpointing, and end as `FAILED` when the child
  cannot continue or as a pending child otherwise; `must_not_repeat` on a
  pending attempt after the first commit prevents further execution requiring
  that rerun, since K8 forbids `invalidate`, but does not prevent validating
  or repairing a terminal FAILED or failing on proven postrelease budget
  exhaustion without dispatch; resume validates image executable pins and
  refuses drift of snapshot/platform, profile, executable or fixed
  configuration with `run_ref_environment_changed` before dispatch;
  `run_ref_environment_unavailable` and `run_ref_environment_changed` stop a
  run or resume before release and never produce `FAILED`; budget/terminal
  resolution precedes K4 and any new holder. A validated durable COMPLETED
  also takes precedence, even for a pure child with zero commits; K4
  replacement applies only to a nonterminal child with zero commits.
  Continuation requires valid remaining budget and the ordinary C4/§8.1
  retry permission.
- Terminal proofs. `COMPLETED`: capture the protected header, checked
  artifact and complete memo prefix once under retained roots; require a
  completed terminal, valid committed-effect proofs and no unfinished or
  unsettled effect; replay pure control with the ordinary evaluator over
  the committed values, matching every reached commit in order by
  site/activation/input authority from retained attempt snapshots, without
  dispatch, reconciliation or reading mutable clone files; require canonical
  equality of the replayed halt, terminal value and the child's typed
  result; bind that evidence to the parent settlement before export rebases
  the value. `FAILED`: validate the committed prefix and recorded boundary
  under the obligations below, without dispatch or a retry preflight; bind
  the failed row, its acknowledged budget closure and the child's repaired
  terminal the same way. Missing snapshots block settlement and cleanup
  rather than being reconstructed from current source. An already durable
  COMPLETED is not replaced by FAILED because of later replay/settlement.
  Settled validation reads only retained child authority, protected evidence
  and committed exports. It does not require the clone, a materialized
  baseline, or the shared image store. Retain the exact result, variable
  input, snapshot and configuration bytes the read-only validators consume.
  For image executable/closure identity, retain the complete canonical
  inventory hashed by `image_store.tree_digest`, captured from the admitted
  image and bound to its protected image/platform/tree-digest admission.
  Validate canonical bytes, row shapes, unique safe paths, directory parents
  and canonical traversal order, and require the complete inventory's hash
  to equal that admitted tree digest. Resolve guest symlinks under the same
  image path rules and recompute file or directory-subtree evidence and
  targets exactly as `image_implementation_files`; compare with the live
  checked rows before commitment and the recorded rows on retained replay.
  This authenticates pins without retaining large executable binaries;
  isolated digests copied from memo rows do not establish membership in the
  admitted image. Charge the complete inventory to the evidence allowance;
  missing, malformed or over-budget inventory refuses. Bytes needed as
  actual input/configuration content still require retention, even if they
  originated in the image. Live admission and precommit image checks remain.
  Bind the live-validated baseline/final manifests and canonical delta to
  settlement before deleting the clone. Read-only reuse validates this
  retained capture and its bindings without rebuilding a diff from deleted
  files. This does not waive environment checks for an attempt that must
  execute again or ordinary parent resume preflight.
- Retention and cleanup: after terminal validation, export (none for
  `FAILED`) and parent settlement of either outcome, the coordinator deletes
  the clone and its checkpoint header, recording cleanup intent and
  completion in the ledger under the parent writer lock after revalidating
  the exact owned root, the absence of a live scope and quiescence; it never
  deletes a pending or live workspace. A failure preserves all surviving
  workspace/evidence and leaves cleanup pending, retried by completed resume
  ([CLI](cli.md#evaluated-execution-target-235)). Cleanup starts only after
  the parent coordinator's `settled` memo record is durable. Its obligation
  binds the original owned root, parent and mount identities established during
  valid provisioning, not identities first observed at deletion time. Under
  the parent writer lock, prove no live scope and quiescence, validate those
  roots/parents/mounts and isolate the clone by a no-overwrite rename to a
  private name bound to the same obligation. Revalidate the moved root
  against retained identity before removing any content. If rename moved a
  replacement, preserve it intact at the private name, leave cleanup pending
  and durably record a diagnostic identifying that location. Do not
  automatically restore, adopt or delete it. Every retry checks the original
  bound identity at the original or private name; a replacement at either
  name blocks cleanup, and the private name alone grants no authority. Do
  not pursue an original clone displaced elsewhere. Failure may leave a
  partial or absent clone or a displaced replacement; neither an intact
  workspace nor its original pathname is guaranteed. Preserve protected
  evidence and every surviving object. Remove only the checked clone and
  its exact checkpoint header, reject nested mounts, and acknowledge
  completion only after absence and parent-directory fsync. Partial deletion
  or a crash before completion does not invalidate the settled result and
  does not permit reconstructing proof from the remnants. Protected child
  artifact, header and memo, the failed terminal row, environment
  admission, baseline and final manifests, delta, accounting, attempt
  snapshots, export manifest and committed exported bytes are kept for the
  parent run's retention lifetime and suffice for settled reuse without the
  clone. Nothing is removed automatically: retiring a run means removing its
  run root, which holds the control roots, and its
  `<under>/.run-ref-exports/<parent-run>` directories
  ([IO](io.md#proposed-run-ref-confined-child-io-target-238)).
- Accounting records host-side time (rehash, seeding, checkpoints, snapshot
  copies, result import) charged to `:wall-seconds`. `elapsed_ms` projects the
  durable conservative wall charge, including open-interval downtime; it is
  not measured CPU use. A lost host/guest split is explicitly unavailable,
  never reconstructed as zero guest use or all host use. Unavailable provider
  usage is likewise explicit, not zero. `budget.json`, when emitted, is only
  a diagnostic projection of the ledger, never recovery authority.
- Checkpoint identity validation is independent of its tree digest. An ordinal
  naming neither the last committed attempt nor a newer uncommitted attempt
  refuses `run_ref_evidence_invalid` with `checkpoint_attempt_identity_invalid`,
  even when the digest matches. Validate before repair or zero-commit K4 discard;
  a matching manifest cannot authorize an impossible attempt identity.

### Confined provider capacity and binding

This internal authority is part of the target-2.38 profile, not public provider
admission. It extends the existing parent ledger and emit/ack protocol with two
semantic facts; no second journal, gateway writer or counter has authority.
Path-mode v1 rows and command-only v2 behavior retain their meanings.

Installation request and per-request byte limits are bound as effective
transport policy in the existing parent run-ref ledger. Their unit is the
semantic parent visit, shared by its provider leaves and retained across
owner/holder replacement and K4. Before native startup for a leaf, reserve
one request and its full byte allowance durably; that reservation covers
preflight and at most the first inference transaction. Each subsequent
transaction requires another acknowledged reservation before native auth.
Reservations are never refunded or reused after failure or interruption.
Persist the initial account/origin/routing binding before issuing any guest
capability, without persisting bearer material or auth RPC responses.
Recovery uses the original policy, binding and consumed total; it does not
infer unsent work from missing completion evidence. Aggregate body ceilings
derive from the request count and per-request maxima. These are conservative
capacity limits, not actual provider usage, token or cost measurements.

The first reservation retains the canonical effective transport policy and its
digest: effective limits, native/CLI/relay pins, catalog, fixed configuration
recipe, admitted tool schemas and selected endpoint/model/routing. Every later
reservation must match exactly. Validate expanded private leaf paths against the
recipe, not as new policy identity. Retain exact configuration bytes consumed by
validators. Installation drift refuses further execution; it does not change or
increase the retained allowance. No new authored dimension, flag or setting is
introduced, and probe constants do not define production policy.

The two facts are:

- A request reservation binds its next visit-wide request ordinal, reached
  provider leaf identity/attempt, current run-ref attempt and effective policy.
  Each row consumes exactly one permit and its full per-request byte capacity,
  including unused bytes. The first acknowledged reservation precedes native
  startup, which may already acquire or refresh auth; it covers preflight and
  at most one first POST for this leaf/incarnation, even if no POST occurs.
- The initial binding is set once after a reservation and valid native protocol,
  before any capability or provider release. Retain a domain-separated canonical
  digest of `(auth_mode=chatgpt, chatgptAccountId, backendOrigin,
  accountRoutingOverride)`, bound to visit and policy, from the qualified native
  acquisition with both admitted account reads. No email, bearer, bearer hash,
  raw account tuple, authfile, capability, capability hash or complete auth RPC
  is retained in these runtime-authored control/auth facts or their projections.
  The digest is not independent proof of auth or a promise of anonymity.

The [capability retention and teardown rule](security.md#confined-capability-retention-and-transport-teardown)
explicitly narrows the former universal exclusion: guest-authored literal or
encoded capability copies in ordinary result/workspace content, permitted names
or targets may be retained after irreversible revocation, subject to existing
IO, evidence and retention bounds. This includes manifests, snapshots, result
memo and later inputs derived from that content; it does not permit the token
in runtime control/configuration/ledger/admission/diagnostic fields. Arbitrary
guest names/targets must become closed error categories before persistence,
not be interpolated into durable error details. No retained value can create or
reactivate a grant, binding or permit. Import, checkpoint and publication wait
for revocation, channel closure, reap, quiescence and verified script retirement;
failed teardown blocks them. Recovery validates and retires recognized inert
script residue before further effects, never adopting its bytes as authority.

Every subsequent transaction requires its own exact durable reservation ack
before acquiring native auth again; every acquisition and replacement owner
compares the tuple's digest with the original binding. Discard the bearer used
for initial binding preflight. A new owner cannot adopt another account, origin
or routing policy. A reservation without binding after crash may establish the
first binding only because no capability could yet have been issued; a binding
that persisted without its ack is already authoritative. Capability also binds
visit, run-ref ordinal, leaf identity/attempt and current incarnation. Never
reactivate an old permit after failure, interruption or recovery.

Use the same lifecycle owner, parent writer and serial/parallel emit/ack
validation for visit, ordinal, sequence, adjacency and durable head. Duplicate,
foreign, stale or reused acknowledgements grant no extra transaction. These
facts interleave with wall events without advancing/repeating work stages;
validate both reducers and their ordering. Do not rename or ignore budget
open/close events. Gateway threads request reservations over their private
controller channel and never append directly. Headers from an unauthenticated
client cannot reserve for another leaf; serve only the active leaf serially.

Before the first reservation emit/ack and native startup, fix one absolute
`CLOCK_BOOTTIME` deadline as `now_ns + min(provider_timeout_ns,
durable_remaining_ns_at_now)` and activate the independent bounded observer
of [Security](security.md). Startup, preflight, binding and all durable waits
consume it; no ack, release or later request restarts it. The observer can only
revoke irreversibly, close owned channels and stop/empty the validated scope,
including host and leaf, independently of the lifecycle writer and its waits.
It cannot bind, grant, append, close wall intervals or publish terminal records.
A late ack cannot activate startup, capability, release, acquisition or POST;
a reservation that became durable during cancellation remains consumed. Only
the lifecycle, after regaining control and validating durable authority, reap
and quiescence, publishes ordinary terminal facts. If persistence remains
blocked, administrative response may remain pending; transport still closes
and the wall interval is neither fabricated closed nor truncated. This adds
no autonomous watchdog when the controller is absent.

Recovery loads policy, binding and the monotone consumed total for the whole
visit, including discarded K4 ordinals and reservations without ack, request or
completion evidence. Resolve terminality first: retained COMPLETED/FAILED never
starts an owner or reserves capacity. Actual continuation needs a fresh permit
and ordinary §8.1 permission; this may rerun a portable effect, never replay its
old transport POST or partial stream. The final permit admits its transaction
within its byte/wall limits; no remaining permit rejects only the next required
reservation, not a valid halt or work without inference. Proven request
exhaustion uses `run_ref_budget_exhausted` at the existing appropriate boundary;
prove it from policy/rows, not invented wall exhaustion. Prerelease refusal,
four FAILED boundaries and durable terminal priority are unchanged; corrupt or
missing authority cannot be treated as zero balance.

Retain policy bytes/digest, binding and reservations as protected result
authority under the existing evidence allowance and parent retention lifetime.
They remain verifiable after clone/baseline/shared-image removal; missing,
tampered or over-budget evidence blocks settlement/cleanup. Terminal replay
uses retained evidence without native login, current policy, new auth or new
debits. Transport temporaries are cleaned only after quiescence under the
[validated retirement rule](security.md#confined-capability-retention-and-transport-teardown);
a revoked script pending ACK or recovery is not completed cleanup or retained
evidence. Native real credential storage is never part of clone/transport
cleanup. Capacity counts are not provider usage: incomplete usage and unsupported cost remain UNKNOWN,
with no token, economic, remote-generation or native-auth traffic guarantee.

### Confined wall-budget recovery

This algorithm belongs only to the target-2.38 confined profile. The existing
parent ledger and emit/ack coordinator protocol own its durable state. Per
semantic visit, retain the checked limit, the integer nanoseconds charged by
closed intervals, and at most one active interval `{boot_id, since_ns,
attempt_ordinal}`. The fixed Linux clock is
`clock_gettime_ns(CLOCK_BOOTTIME)` for both live execution and recovery,
including all wall-budget remaining/deadline calculations. It includes host
suspension; there is no clock selector, UTC estimate or fallback clock.
Unavailable clock/boot identity refuses admission with
`run_ref_environment_unavailable`; contradictory or malformed evidence fails
closed.

An opening must be persisted and acknowledged before charged work, including
the first admission/rehash. With the same kernel boot identity:

```text
effective_charge_ns = closed_charge_ns + now_boottime_ns - active.since_ns
remaining_ns = limit_ns - effective_charge_ns
```

A backward clock reading refuses; never clamp it to zero. Accumulate integer
nanoseconds and convert only for accounting projection. Recovery validates
ledger bindings and the boot-bound inventory, kills and empties all exact
scopes, then durably closes the interval with this charge. It includes all
time from opening through recovery quiescence, even if the controller died,
the scope vanished early or the host suspended. The closure references its
opening and prior total and is acknowledged exactly once: a second crash
before closure uses the same opening/base, while one after closure loads the
new total without charging the interval again. Failed quiescence leaves it
open and blocks recovery; it cannot produce an invented FAILED.

With an active interval from another boot, reject resume with
`run_ref_environment_changed`, detail `budget_clock_epoch_changed`; preserve
the known closed total and unknown interval. Do not subtract clocks across
boots, consult UTC, assume zero lost use, grant a fresh allowance or infer
budget exhaustion. With only closed intervals, load the total across boots
and use normal admission for further work. A closed pause consumes no budget
until the next acknowledged opening. The next interval opens before any
additional charged recovery/admission/checkpoint work. Necessary validation
and teardown remain allowed after exhaustion; record the resulting charge
without truncating it to the limit. Terminal witness/export/settlement do not
reopen a child's closed execution interval.

Resolve terminality before reopening execution accounting or applying K4:
validated durable COMPLETED and FAILED are reused, including a pure child
with zero commits. For a nonterminal child, resolve budget before replacement.
Proven exhaustion on a retained attempt with a valid consumed release gate
(the possibly-released
state) produces FAILED at its actual boundary without a new holder. A gate
intent alone, the `launched` stage or an in-memory holder is not a release
fact. Exhaustion before that attempt's release aborts the parent effect under
ordinary EE rules, including a pure child exhausted during initial admission.
If K4 permits replacement with remaining budget, the new ordinal carries the
visit's total but needs its own release: exhaustion during its preparation
still aborts the parent. A controller death is not holder death and does not
by itself produce `run_ref_environment_lost`.

The v2 event protocol must validate both beginnings explicitly: a fresh
reservation's first `allocated` event includes the budget opening and exact
checked request bindings, without claiming admission; a retained continuation
begins from the verified ledger head/ordinal/bindings without allocating the
child again. Budget open/close events do not advance or repeat work stages.
The v1 first-event rule remains unchanged; v2 retains grant/ack checks for
visit, ordinal, sequence and adjacency, including parallel workers. A worker
never writes the ledger directly or acquires a second parent writer. A child
callback emits and waits for ack; that ack cannot depend on the child first
publishing `failed` or reacquiring its held writer. The captured prefix and
bindings authorize the parent row before full terminal proof is possible.

This provides conservative accounting and live-controller deadline checks,
not an autonomous wall deadline while the controller is absent. Recovery
quiesces remnants before any replacement. No watchdog or time broker is
selected; the cost is that downtime/suspension can exhaust the visit and an
open interval cannot resume across reboot.

### Confined failed-terminal boundaries

The failed-terminal row has one closed discriminant; its common bindings and
publication order are defined above. Use the ordinary evaluator and retained
input/commit validators to prove past execution, without applying C4/§8.1
authorization for a future attempt or reading current mutable clone inputs.

| Boundary | Required evidence and ordinary replay result |
| --- | --- |
| `started_attempt` | Exact effect identity/ordinal and its real uncommitted `started` with verified attempt snapshots; replay reaches that frontier. Publish/repair its `failed` after the parent row acknowledgement, then the child terminal. |
| `before_start` | Exact reached effect identity/site with no invented new attempt ordinal; replay reaches it. Covers dispatch refusal and exhaustion before the next dispatch after this child's release. Publish only the child terminal. |
| `pure_fault` | Canonical fingerprint of the ordinary pure evaluator's structured diagnostic (code, source and metadata); validated replay reproduces that fault, not a halt or unresolved frontier. No effect record is invented. |
| `finalization` | Canonical digest of the replayed halt value, no fault, frontier, pending start or unsettled coordinator, plus a proven finalization cause. The selected cause is `run_ref_budget_exhausted` after this attempt's release, with exhausted acknowledged budget closure and empty scopes. The halt value is not published as COMPLETED. |

All variants validate the captured committed prefix, its ordered reached
commits, lineage and input authority from retained snapshots; no later
attempt may exist beyond the recorded boundary. Terminal proof of an existing
nonrepeatable `started_attempt`, or terminalizing it for proven postrelease
budget exhaustion, requires no permission to repeat it. Only actual
continuation without a terminal row and with remaining budget runs the
ordinary C4/§8.1 preflight and enforces `must_not_repeat`. Do not turn a retry
preflight refusal into terminal evidence.

A genuine pure runtime fault after valid admission may produce `pure_fault`
even before the first effect and without a holder. This does not turn
prerelease budget exhaustion into FAILED. Compilation, structural/admission,
authority, evidence, publication and quiescence failures are not pure faults
and are never reclassified merely by an exception type or diagnostic code.
For a budget failure every boundary still requires this attempt's release.
The halt-only case covers final shutdown exhausting the budget after the
last commit and before completed-terminal publication. A crash between budget
closure and failed row preserves the charge but still requires proving the
actual boundary; it does not establish terminality by itself.

## Target 2.25 Trial State, Settlement, And Replay

The trial executor, its ledger, settlement and replay state were removed on 2026-11-12. Its
packages are kept at git tag `archive/dead-executors-2026-11-11`; the last tree with the
whole runtime is commit `08cdd59b`. See the
[salvage record](../docs/design/trial_and_adjudication_salvage.md).

## Workflow Lisp Typed Prompt-Input Evidence

- Each provider invocation's prompt composition returns one closed, validated
  evidence row for every lowered typed prompt input. Rows bind the input name,
  structural type/kind, renderer id/version, source-map origin, value digest,
  and rendered-byte digest.
- Evidence contains no raw typed value, prompt text, producer bundle, or bundle
  path authority. It is an audit view; authoritative typed values remain in
  ordinary step state and results.
- Evidence cardinality must exactly match the lowered binding set. Missing,
  duplicate, extra, reordered, or mismatched rows fail before provider launch.
- Root and nested calls write through the aggregate run-local diagnostic owner.
  Persistence is additive under state schema `2.1`; it adds no state field,
  attempt ledger, routing input, checkpoint input, or resume authority.

## Evaluated provider access and recovery

**Proposed for enforcement.** The warning release still writes the
[3.0 header](#run-header-runjson). The [access decision](providers.md#provider-access-decision)
changes authority, never program identity. Enforcement has two closed
`evaluated_execution.v1` header variants. Version 3.0 retains its existing
shape for legacy and new provider-free runs. New provider-capable runs use
3.1, which adds exactly one required field, `provider_access`. Never rewrite
a legacy header. Readers that do not understand 3.1 must refuse it.

The closed `provider_access` object carries `schema_version` equal to
`provider_access.v1` and `mode` equal to `unrestricted` or `isolated`.
The unrestricted variant has only those fields. The isolated variant
additionally requires the following bindings.

- Record the canonical policy, deployment and network inventory locators
  and digests, the backend name and identity digest, and the sealed
  environment digest. Keep locators private. Reopen the recorded authorities
  on resume and check them before any repair or replay.
- Record the [product and runtime identity](security.md#isolated-product-and-inputs)
  from `ProviderIsolationRuntimeAuthority`. A different product, mount,
  runtime directory or ancestry is a refusal. A completed replay must also
  pass these checks, without recreating an absent authority.

On 3.0 resume, inspect the original and every accepted program for provider
history. Any provider-capable program makes the lineage a host provider
lineage. Check the proposed program too and refuse a provider-free lineage's
first provider. Reject isolated edits and forbidden
[input locators](security.md#isolated-product-and-inputs) before binding inputs
or computing an edit plan.

Apply the [CLI consent rules](cli.md#provider-access-migration) before any host
provider continuation, including plan acceptance, memo tail repair, pending
cleanup and new work. A recorded mode grants no consent. Only validated,
completed replay that preserves all run state is exempt. The reserved
[execution locks](cli.md#workspace-execution-ownership) still record
ownership during preflight. Isolated replay always rechecks
recorded authority. Access preflight refusal exits 2 and leaves saved evidence
unchanged. A refusal after durable attempt allocation requires an attempt
outcome under the rules below. Acceptance checks cover both refusal boundaries.

### Isolated attempts

The synchronized `started` row reserves the ordinal before exclusive attempt
directory creation or scratch allocation. Keep a controller-private, versioned
attestation for each attempt, beside its logs when allocated. Bind it to the
run, checked effect identity, ordinal, input digest and digest of
`provider_access`. Record the network decision, launch outcome, quiescence
proof, [broker disposition](#provider-isolation-bundle-transfer-journal), result
digest and validation outcome, with explicit absence for stages never reached.
Record refusals and timeouts even without a bundle. Close a start interrupted
before exclusive directory creation with explicit never-allocated evidence
only when absence of allocation is proved.

Before spawn, durably bind the slot name and identity digest, release gate
and its slot binding, and the scratch relative path and device, inode and
mount identity. Record the exit classification and proof of quiescence
durably before removing the slot, including during error teardown. On restart,
terminate and drain only an exactly owned surviving slot. Missing ownership
or a vanished slot without durable exit and quiescence evidence blocks
recovery. Release alone is insufficient evidence of exit. Only proved zero
exit and quiescence permit publication.

Finalize the attestation durably to authorize removal of the exact scratch
tree. Persist a separate cleanup receipt bound to its attestation digest.
After a crash between removal and receipt, prior durable authorization and
verified absence allow idempotent receipt completion. A changed identity or
unexplained absence blocks recovery. For a proved never-allocated attempt,
the receipt records that no cleanup was needed. Public summaries expose only
mode, identifiers, digests and dispositions.

The isolated [memo](#memo-records) requires the closed field
`isolation: {attestation_digest, cleanup_digest}` with two canonical SHA-256
digests on every provider
`committed` and `failed` row. Both digests must match the final durable
records. The field is forbidden in other rows and modes. Commit requires a
proved zero exit, quiescence, a validated target and completed cleanup.
Reduction permits only one pending start across the run, requires its
closure before retry and rejects `invalidated` and `rebased`. Any reduction
cache must distinguish access modes.

Before recovery writes, validate the entire original sequence, including all
failed attempts and their evidence. At the reached site, recompute the
pending attempt's result path, inputs and dependencies at its original ordinal.
Leave ambiguous ownership or inconsistent evidence pending for operator
reconciliation. Follow the [isolated transfer rules](io.md#evaluated-isolated-result-delivery)
at the original ordinal. A retry uses a new ordinal and may repeat external
actions. Recovery authority is the header, memo and their bound evidence.

## Provider-Isolation Bundle-Transfer Journal

- Every published isolated workflow-provider bundle has one controller-owned,
  canonical `provider_isolation_bundle_transfer.v1` journal at the deterministic
  path for its exact provider-attempt `scope` and positive `ordinal`. The
  packaged schema is recursively closed. Its base fields are
  `schema_version`, `state`, `invocation_identity`, `scope`, `ordinal`,
  `staged_identity`, `target_identity`, `bundle_digest`, and `bundle_size`.
  Each file identity binds a bounded path plus device, inode, and mount ID; all
  digests are exact lowercase `sha256:` identities. `bundle_size` is bounded by
  `16777216`, and numeric identity fields and the ordinal are bounded unsigned
  64-bit integers.
- Journal state advances monotonically through the closed set `prepared`,
  `published`, `validated`, `rotation_pending`, and `rotated`. Exact replay of
  the current bytes is idempotent. State regression, state skipping, a changed
  immutable field, unknown field or state, conflicting duplicate, or
  scope/ordinal/invocation mismatch is
  `provider_isolation_bundle_broker_failed`.
- `prepared` and `published` contain no validation or archive fields.
  `validated` and every later state require `contract_digest` and the exact
  `validation_disposition: valid|invalid`. A `valid` disposition additionally
  requires `normalized_value_digest`; `invalid` forbids that field.
  `rotation_pending` and `rotated` are valid only for an `invalid` disposition
  and require `archive_identity`. Earlier states forbid `archive_identity`.
- Durability ordering is fixed:
  1. The broker writes and fsyncs the deterministic same-filesystem staged
     file, then atomically writes and fsyncs `prepared` with the exact staged
     and target identities, bundle digest, and size.
  2. It atomically renames the staged file to the canonical target, fsyncs the
     destination directory, revalidates the target identity and bytes, then
     atomically replaces and fsyncs the journal as `published`. Before
     returning success it reconciles that durable journal and target again.
  3. The existing typed validator may run idempotently over the immutable
     target and declared contract. Exactly one validation disposition is
     atomically written and fsynced as `validated`.
  4. An invalid result advances to and fsyncs `rotation_pending`, atomically
     renames the canonical target to the deterministic archive, fsyncs the
     containing directory, and atomically advances and fsyncs `rotated`.
- Recovery validates the journal, exact file identities, digest, size, and
  locations before mutation:
  - With no journal, staged, canonical, and archive paths must all be absent. An
    unexplained file fails closed.
  - `prepared` with only the exact staged file completes the canonical rename.
    `prepared` with only the exact canonical file advances to `published`.
    Both or neither location fails closed.
  - `published` requires only the exact canonical target. If no durable
    validation outcome exists, the idempotent validator may run again, but only
    one exact `validated` outcome may be persisted.
  - `validated(valid)` requires only the exact canonical target and never
    rotates it. `validated(invalid)` requires only the exact canonical target
    and may advance only to `rotation_pending`.
  - `rotation_pending` with only the exact canonical target completes the
    archive rename. With only the exact archive it advances to `rotated`. Both
    or neither location fails closed.
  - `rotated` requires only the exact archive; staged and canonical locations
    must be absent.
- Any wrong path, byte digest, size, device, inode, mount ID, illegal
  state/location combination, duplicate location, journal-byte change, or
  pre-existing target/archive not explained by the same scope and ordinal fails
  closed without unlinking, overwriting, or selecting one location by
  preference. A positive caller acknowledgement while the journal is
  `validated(invalid)` authorizes the broker to begin rotation; it is not retry
  authorization. The result must then reach `rotated` before the caller may
  authorize retry and before a new attempt can use the canonical target.
- Symlink or mount ancestry, and any product-visible symlink/hardlink alias of
  a staged, canonical, or archive authority, fails before transfer or
  reconciliation mutation.
- Missing, broker-rejected, and noneligible outcomes create no transfer journal:
  the journal explains canonical file movement only. A controller attempt with
  `result_channel: "none"` likewise has no bundle journal. The attempt owner,
  not the journal, remains responsible for execution eligibility, typed-value
  publication, retry authorization, and lifecycle closure.
- This sidecar contract does not itself add public executor/resume lifecycle
  state, atomically commit the validated value into `state.json`, or publish or
  finalize isolation attestation. Those integrations must not be inferred from
  a valid transfer journal.

## Provider-Supervision State And Resume (v2.16)

The provider-supervision executor and its state were removed on 2026-11-11. Its packages are
kept at git tag `archive/dead-executors-2026-11-11`; the last tree with the
whole runtime, including its step-executor bindings, is commit `08cdd59b`. The closed
build refuses the `with-live-providers` form with `[closed_program_gap]`; see the
[salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

## Provider-Peer-Group State And Resume (v2.17)

The provider-peer-group executor and its state were removed on 2026-11-11. Its packages are
kept at git tag `archive/dead-executors-2026-11-11`; the last tree with the
whole runtime, including its step-executor bindings, is commit `08cdd59b`. The closed
build refuses the `with-live-provider-peers` form with `[closed_program_gap]`; see the
[salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

## Reusable-Call State Contract (v2.5)

- Caller-visible exports
  - Declared callee outputs materialize only on the outer call step as `steps.<CallStep>.artifacts.<name>`.
  - When an exported call output enters caller-visible lineage, the outer call step is the external producer identity.
  - The callee-internal `outputs[*].from` origin is preserved as secondary provenance/debug metadata and does not masquerade as the caller-visible producer.

- Callee-private lineage
  - Callee-private artifact names must not occupy bare names in the caller-global artifact ledger.
  - Internal publish/consume state, including additive executable-private ledgers, lives inside the call-frame-local state snapshot instead of the caller-global ledgers.
  - `since_last_consume` freshness inside a call frame is therefore enforced against the callee-private ledgers persisted under that frame.

- Resume boundary
  - Because call frames add new durable lineage and resume keys, resume from pre-`schema_version: "2.1"` state is rejected unless a tested upgrader ships with the same tranche.

## State File Schema (example)

The historical state file (`${RUN_ROOT}/state.json`) was the authoritative
record of flat execution (schema `2.1`); this example is read-only history.
An admitted evaluated run
publishes a schema-`3.0` derived view with the keys given in
[Derived view](#derived-view-statejson) instead; this example does not apply
to it.

```json
{
  "schema_version": "2.1",
  "run_id": "20250115T143022Z-a3f8c2",
  "workflow_file": "workflows/pipeline.yaml",
  "workflow_checksum": "sha256:abcd1234...",
  "started_at": "2025-01-15T14:30:22Z",
  "updated_at": "2025-01-15T14:35:47Z",
  "status": "running",
  "context": { "key": "value" },
  "bound_inputs": {
    "max_cycles": 4
  },
  "workflow_outputs": {},
  "artifact_versions": {
    "execution_log": [
      {
        "version": 1,
        "value": "artifacts/work/latest-execution-log.md",
        "producer": "ExecutePlan",
        "step_index": 2
      }
    ]
  },
  "artifact_consumes": {
    "ReviewImplVsPlan": {
      "execution_log": 1
    },
    "__global__": {
      "execution_log": 1
    }
  },
  "private_artifact_versions": {
    "context_docs": [
      {
        "version": 1,
        "value": ["docs/design/state-layout.md"],
        "producer": "CollectContext",
        "step_index": 1,
        "catalog_ref": "context_docs"
      }
    ]
  },
  "private_artifact_consumes": {
    "ReviewImplVsPlan": {
      "context_docs": 1
    },
    "__global__": {
      "context_docs": 1
    }
  },
  "transition_count": 3,
  "step_visits": {
    "ExecutePlan": 1,
    "ReviewPlan": 2
  },
  "steps": {
    "StepName": {
      "status": "completed",
      "name": "StepName",
      "step_id": "root.step_name",
      "exit_code": 0,
      "started_at": "2025-01-15T14:30:23Z",
      "completed_at": "2025-01-15T14:30:25Z",
      "duration_ms": 2145,
      "output": "...",
      "truncated": false,
      "debug": {
        "command": ["echo", "hello"],
        "cwd": "/workspace",
        "env_count": 42
      },
      "artifacts": {
        "plan_path": "docs/plans/plan-a.md",
        "review_score": 82
      }
    }
  },
  "for_each": {
    "ProcessItems": {
      "items": ["file1.txt", "file2.txt"],
      "completed_indices": [0],
      "current_index": 1
    }
  },
  "repeat_until": {
    "ReviewLoop": {
      "current_iteration": 2,
      "completed_iterations": [0, 1],
      "condition_evaluated_for_iteration": 1,
      "last_condition_result": false,
      "exhausted": false
    }
  }
}
```

## State Integrity and Recovery

Current recovery uses the evaluated [writer sequence](#writer-sequence-and-durability)
and [resume precedence](cli.md#resume-preflight-precedence). Historical profiles
refuse before locks, checksum/projection checks, repair or executor construction
with `workflow_execution_profile_retired`, exit 2, without changing original
data. Retained-release recovery is family-specific and requires exact evidence;
no universal recovery or atomic conversion is promised.

The checksum, projection, lexical-checkpoint and backup details below describe
the retired flat runtime, retained to interpret historical evidence.

Corruption detection and backups (historical):
- Include `workflow_checksum` to detect workflow modifications.
- Atomic updates: write to a temp file then rename.
- When `--backup-state` or `--debug` is enabled, before each step copy `state.json` to `state.json.step_<Step>.bak` and keep the last 3 backups.

Checksum and program-identity compatibility:
- The initial public CLI default-resume checksum precheck rejects a root workflow checksum mismatch before `WorkflowExecutor` construction and before any mutation of the persisted run tree.
- An imported-callee checksum mismatch rejects before child-workflow or child provider/command execution and must not remap child-state identities. The parent executor may already have been constructed, and ordinary parent-level metadata may already have been recorded before the child boundary rejects.
- Equality of step, checkpoint, call-frame, or other persisted identities is not by itself evidence that a run can resume across changed source. The root workflow checksum remains an independent compatibility guard.
- Any future cross-source compatibility mechanism must be a tested atomic upgrader that owns both checksum and program-identity compatibility, validates the complete old-to-new transition, and either commits the compatible state as one operation or leaves the old state unchanged. Evidence records, identity deltas, aliases, or partial remaps are not such an upgrader.

Checksum-compatible resume projection integrity:
- Scope ownership and ordering
  - After schema and root-checksum acceptance, every ordinary root resume validates the persisted root scope against the current entry workflow projection. The CLI performs this validation before observability overrides, executor-session/process metadata, executor construction, or execution prologue. A structurally root executor revalidates the authoritative checksum and root projection immediately before prologue; a child call-frame executor does not repeat the root guard.
  - A scope audit validates its locally stored call-frame shape, caller boundary, persisted alias, and deterministic cardinality/lineage before execution reaches future call binding. A reached call revalidates those properties so a checksum-compatible race cannot bypass them.
  - A reached call resolves its persisted caller identity against the current parent projection. Exactly one current parent call boundary owns the caller identity, and that boundary's current unique import alias selects the callee bundle; the persisted alias is validation input and cannot redirect selection. Duplicate authored import aliases are rejected before bundle construction, so a loaded import mapping is uniquely keyed.
  - The selected current callee projection owns frame-local state. Reached-callee validation occurs after ordinary parent call visit/start publication and the reached call's authored-input, managed/runtime-input, write-root, checksum, and applicable resume-bound-input validation, but before creation or mutation of the selected callee frame/state and before callee effects. Nested scopes apply the same rule recursively.
- Explicit identities and omission compatibility
  - Every present explicit durable step or call-boundary identity must resolve exactly to one candidate in its owning current scope. Stale, presentation-mismatched, out-of-scope, unclaimed, missing-required, or ambiguous identities fail closed before effects. Qualified loop/call identities are resolved through projection-owned candidates; resume validation does not split, normalize, prefix-match, reconstruct, remap, or backfill IDs.
  - An absent `step_id` remains compatible for every recognized schema-valid `steps.*` result row supported by the existing presentation/name/order fallback, regardless of result status, including supported completed, skipped, failed, and running loop-frame/result shapes. Resume leaves the field absent. A present `step_id` is always audited.
  - `current_step.step_id`, `call_frames.*.call_step_id`, call-frame current position, loop/current progress selectors, and other non-step-result identities required by schema remain mandatory.
- Loop projection integrity
  - Loop bookkeeping is shape- and domain-valid before it can generate qualified identity candidates. `for_each` indices are unique non-boolean nonnegative integers within `items`; the optional current index is in range and not completed.
  - `repeat_until` admits exactly four consistent progress forms: active; terminal condition success; terminal successful exhaustion with completed `on_exhausted` outputs; and terminal failed exhaustion without such outputs. Active progress has a nonnegative current iteration not in completed history and consistent condition/result fields. Every terminal form has `current_iteration: null`, retains completed-iteration identity candidates, and identifies the terminal completed/evaluated iteration. Success has `last_condition_result: true` and is not exhausted. Successful exhaustion covers the declared maximum range, has `last_condition_result: false`, `exhausted: true`, and a completed repeat frame. Failed exhaustion covers the declared maximum range, has `last_condition_result: false`, absent/false `exhausted`, and a failed repeat frame with `error.type: "repeat_until_iterations_exhausted"`.
  - Structurally valid bookkeeping does not excuse a stale or out-of-scope loop-local step or loop-contained call-boundary ID; exact generated-candidate resolution still applies before effects.
- Call frames and Workflow Lisp retry lineage
  - Every mapping frame validates caller identity, import alias, boundary ownership, and status. Completed frames are unlimited historical records and never resumable. A non-Workflow-Lisp boundary has at most one non-completed resumable frame; multiple candidates are ambiguous.
  - A Workflow Lisp boundary is identified only by typed loaded-bundle frontend capability and has one validated retry lineage, zero or one running member, and any number of failed predecessors. Retry lineage parsing is centralized and deterministic; mixed lineages, multiple running members, duplicate ordinals, malformed ordinals, or malformed statuses fail closed without mapping-order selection.
  - With a running Workflow Lisp member, its checksum and resume-bound-input validation run first and win on failure. If they pass, every failed predecessor is checksum-validated and recursively projection-audited in ordinal order, then the running member's local scope is audited and resumed. Without a running member, every failed predecessor is checksum-validated and recursively audited in ordinal order; the latest failed member's bound inputs and local scope are then validated before resuming that same frame. Failed predecessor state is never exempt from audit, and resume does not allocate a fresh retry frame.
- Failure and mutation envelopes
  - The initial CLI root-checksum precheck retains its existing byte-immutable exit-`1` behavior before session/executor creation.
  - A direct or post-CLI-race structurally root checksum recheck failure persists `error.type: "workflow_checksum_mismatch"` with message `"Workflow has been modified since the run started"` and context fields `workflow_file`, `persisted_checksum`, and `current_checksum` (each string or JSON `null`) plus `reason`, which is exactly one of `workflow_modified`, `missing_recorded_checksum`, `missing_workflow_path`, or `workflow_unavailable`. It changes root `status`, `error`, and `updated_at`, leaves current step/steps/visits/loops/frames unchanged, and stops before projection audit or prologue. Already-open session/process metadata may remain; failed session closure cannot replace the checksum diagnostic.
  - An early CLI or direct root projection failure changes only root `status`, `error`, and `updated_at`. A checksum-compatible identity race caught by the second root audit uses the same three-field projection delta, preserves already-open session/process metadata, stops before prologue, and closes the session failed without replacing the projection diagnostic. Run-level failed status/error are authoritative; an unchanged `current_step` is forensic and is not live for status, heartbeat, or stalled-run interpretation.
  - A reached-callee pre-construction projection failure becomes the current caller's failed call-step result and scope/run error. The selected callee frame/state remains untouched. Already-existing ancestor frames persist ordinary failed step/current/visit/frame snapshots while promoting the exact same diagnostic unchanged to the root.
  - `resume_projection_integrity_error` is a sticky, non-routable terminal failure after ordinary failure persistence: authored success/failure/`always` routes, `on_error=continue`, and loop/container continuation cannot consume it. Configured finalization may run under existing semantics, but any finalization failure remains supplemental and cannot wrap, replace, clear, or downgrade the projection diagnostic. Epilogue and session closure preserve it.
- Diagnostic, privacy, and compatibility
  - Projection-integrity diagnostics use `error.type: "resume_projection_integrity_error"`, a stable bounded `error.message`, and a stable bounded context. `diagnostic_schema` is exactly `"resume_projection_integrity_error.v1"`. `reason` is exactly one of `unknown_explicit_step_id`, `presentation_slot_mismatch`, `out_of_scope_step_id`, `unclaimed_explicit_step_row`, `missing_required_identity`, `missing_call_boundary`, `ambiguous_call_boundary`, `ambiguous_resumable_call_frame`, `persisted_import_alias_mismatch`, `missing_imported_bundle`, `unsupported_shape`, or `invalid_loop_progress`.
  - The context always includes ordered identity-only `scope_path`, `field`, `offending_value` (JSON `null` when absent), `expected_owner` with exactly `workflow_file`, `workflow_checksum`, and `projection_scope`, `candidate_count` (integer or JSON `null`), and `call_boundary_step_id` (string or JSON `null`). These fields are present rather than omitted.
  - Diagnostics do not expose bound inputs, context values, artifacts, prompts, provider output, secrets, whole frame state, or whole projections.
  - This contract is additive under state schema `2.1`. Pre-v2.0 state and pre-`schema_version: "2.1"` reusable-call state remain rejected unless a tested atomic upgrader ships with the same tranche.
  - Resume projection integrity does not read, require, or interpret procedure-migration, identity-retirement, or other migration evidence, and it does not select behavior by workflow/module/procedure name, basename, family, or persisted alias.

Workflow Lisp lexical-checkpoint default resume:
- Node-local restore selection is primary. A prior-boundary fallback is allowed only when the restart node owns lexical checkpoint metadata and restore selection positively reports typed `record_absent` for that node's next boundary.
- On resume, an effect with no committed result runs again when its last settled attempt failed or its current visit was interrupted. A committed result is validated and reused; it is never dispatched again. The runtime records `workflow_effect_rerun` in the owning root or call-frame state's `resume_diagnostics` for each dispatch. The provider-specific `provider_attempt_interrupted_rerun` remains one-per-dispatch and is also recorded there.
- A command boundary may explicitly set `must_not_repeat: true`. If the current command has no committed result, resume fails at that command with `lexical_restore_pending_effect_unsafe` and its validated authored source location, including when the command is inside a called workflow. The default is at-least-once; failure or interruption alone is not evidence that an external command had no effect.
- A command after a committed provider group resumes from that group's result when its lexical checkpoint shadow record validates. A state written before this record was emitted fails closed at the command with `lexical_default_resume_prior_boundary_not_restorable`; resume never reruns the group to reconstruct a missing record.
- The current-effect zero-record case is narrow: the canonical selector must report `record_absent`, runtime state must identify the exact running step, exact failed run-ref cursor, or exact failed result row with its matching visit counter, `bound_inputs` must be present, and any pure prefix must still pass its exact replay witnesses. The runtime restores the nearest validated prior effect boundary when one exists; only a current effect with no prior boundary can enter at frame entry. This does not treat a present unreadable, malformed, incomplete, foreign, stale, or otherwise invalid index as absent, and does not admit a corrupt record, foreign identity, or general prior-boundary bypass.
- Under exact `derived_pure_replay.v1`, replay-eligible pure points are filtered
  from the durable checkpoint candidate set before unique-nearest selection.
  They are replay-only: the runtime validates exact shells and dependency
  leaves without reading, reusing, or writing a pure-result bundle or
  pure-boundary checkpoint. Historical and noneligible pure points retain their
  existing replay-or-reuse policy.
- `VALIDATED_FRAME_ENTRY_REPLAY` remains the pure-replay zero-record case; it
  requires validated bound-input leaves and exact profile/progress witnesses.
  The separate current-effect frame-entry case requires the exact current
  effect cursor and bound inputs as described above, whether the current
  attempt failed or was interrupted. Neither case
  relaxes root/callee checksum or projection validation or creates a durable
  checkpoint.
- Only the canonical checkpoint index whose `program_point_id` matches the runtime-plan point and whose `storage_allocation_id` matches the canonical lexical-checkpoint-index allocation may establish absence. A missing canonical index or a valid canonical index with an empty `records` list is `record_absent`; a present unreadable, malformed, incomplete, foreign, stale, or otherwise invalid index is `record_present_unusable` and fails closed with a stable diagnostic.
- Every index `record_id` must be one safe filename component and cannot introduce absolute or relative path structure, separators, traversal components, NULs, or unsupported filename characters. Its record reference must equal the canonical workspace-relative record path derived from that ID, checkpoint point, and storage scope. The lexical path must be a direct child of the canonical record family; after normalization and symlink resolution it must remain a direct child of the resolved family and below the resolved workspace. Absolute paths, parent escapes, record-path symlinks, and symlinked components below the workspace fail closed before record I/O. Entry `record_id`, `program_point_id`, `point_kind`, and `frame_identity` must match the runtime-plan point and loaded record as applicable, and the loaded record plus restore payload must pass the ordinary checkpoint-record and restore validators.
- When the state manager belongs to an active call frame, only an index entry with the exact non-empty `frame_identity.call_frame_id` belongs to that frame's candidate set. Structurally valid entries from other frames do not establish record presence for it; a malformed entry or a record claimed by the active frame that fails ordinary validation remains invalid, not absent.
- Canonical checkpoint index and record JSON must be read beneath a trusted workspace directory descriptor. Each parent component is opened descriptor-relative as a directory with no-follow semantics, and the final file is opened descriptor-relative with no-follow and nonblocking semantics, verified as a regular file with `fstat`, and decoded from that already-open descriptor; pathname validation followed by pathname reopen is not permitted. Nonblocking final-open support is required so a FIFO or other nonregular target is rejected without waiting for a peer; unavailable support fails closed. Missing canonical index state is `record_absent` only when the descriptor-relative open reports `FileNotFoundError`; symlink, permission, invalid-parent, nonregular target, unsupported descriptor-relative operation, or mutation-during-read state is present-unusable and fails closed. Record-side equivalents fail as reference-invalid or unreadable without weakening malformed-JSON diagnostics.
- The runtime must derive the complete nearest-prior effect-boundary candidate set only from canonical `runtime_plan.ordered_node_ids`. The restart node and every eligible point must be uniquely ordered, and exactly one nearest candidate is required. That candidate's checkpoint ID must occur exactly once across all `runtime_plan.lexical_checkpoint_points`, including older, later, and non-effect points; missing, unordered, duplicate, or ambiguous state fails closed before checkpoint-ID restore selection.
- The globally unique prior checkpoint ID must pass the same restore validator used for node-local selection. Root/callee checksum, checkpoint/program identity, effect policy, completed-effect reference, source lineage, binding schema, and authoritative-state validation remain unchanged.
- A successful prior-boundary selection activates its validated restore payload but preserves the original restart node. An invalid, unsafe, absent, or non-restorable nearest point fails closed; default resume never searches an older point. Any coarse or older-boundary recovery is explicit/operator-directed or future functionality.
- Pure-replay leaf audit and reconstruction do not dispatch effects, increment
  visits, settle results, or mutate state. An invalid nearest durable boundary
  remains terminal; filtering an admitted pure point never permits scanning
  past that boundary.

Current evaluated recovery:
```bash
# Resume an admitted evaluated profile with memo validation
orchestrate resume <run_id>
```

An admitted evaluated run recovers from its memo alone: `resume` replays the
committed prefix and retries the first uncommitted effect. `--force-restart`
is refused; `--repair`, `--backup-state` and the historical checksum/projection
guards above do not apply. Historical `resume --repair`/`--force-restart`
recipes are retired rather than recovery commands for this package.

Schema boundary note:
- Post-v2.0 runtimes reject resume from pre-v2.0 state rather than silently remapping old name-keyed lineage/freshness data.
- Ordinary resumed execution clears `current_step` when it reaches terminal state. Accepted pre-prologue root checksum or projection failure envelopes may retain an unchanged forensic `current_step`; root failed `status`/`error` are authoritative, and that step is not live for status, heartbeat, or stalled-run interpretation.

## Adjudicated Provider State (v2.11)

The adjudicated-provider executor and its state were removed on 2026-11-12. Its
packages are kept at git tag `archive/dead-executors-2026-11-11`; the last tree with the
whole runtime is commit `08cdd59b`. See the
[salvage record](../docs/design/trial_and_adjudication_salvage.md).

## Evaluated Durable Host Input (Target 2.40)

This extends the existing schema `3.0`, profile `evaluated_execution.v1` and
checked representation without changing historical `HumanReply` data. Runtime,
read-only pending/report/dashboard and external mutations all bind request
contracts and values to the checked site in `RunAuthority.program`; trusting
only the memo's claimed nominal contract is insufficient. The memo reducer
validates shape and transitions; checked request validation supplies type and
program authority, including full instantiated constraints and provenance.

### Request identity and frozen payload

The dynamic effect identity is the ordinary owner/site, procedure activation
and loop-index identity. `request_id` is a versioned canonical SHA-256 over
`schema_version: 1`, `run_id`, the canonical complete immutable header digest,
`program_digest`, dynamic `identity` and attempt ordinal. `program_digest` is
that of the program in force when the request started, and a later program
of the run checks the ID against that one. It remains stable on
replay and differs for new attempts, activations, loop visits or separately
created run authority. A complete copy of the same authority is the same run,
not a separately authenticated tenant.

The ordinary synchronized `started` row adds `host_request` and uses empty
`implementation_files`. Its exact payload keys are:

| Key | Contract |
| --- | --- |
| `schema_version`, `request_id` | Integer `1` and the run-bound request identity |
| `question`, `question_digest` | Fully rendered question and SHA-256 of its UTF-8 bytes |
| `answer_contract`, `reply_contract` | Full closed descriptors for `A` and canonical `std/host::HostReply[A]` |
| `answer_contract_digest`, `reply_contract_digest` | Canonical descriptor SHA-256 values |
| `show` | Authored-order rows `{path, contract, sha256}` for safely read workspace-relative presentation files |
| `created_at`, `timeout_sec`, `deadline` | Finite runtime creation timestamp; exact positive integer duration or `null`; creation plus duration or `null` |
| `depends_on` | Sorted unique active committed operand dependencies |
| `payload_digest` | Canonical SHA-256 of all preceding payload keys, excluding itself |

Semantic `input_parts` are exactly `question`, `answer_contract`, `reply_contract`,
`timeout_sec`, `show` and `documents`, each a digest. They bind rendered question,
full contracts, duration, ordered show paths/contracts and content-bound prompt
documents. Show bytes, creation time and absolute deadline are frozen payload
facts, not replay-varying semantic inputs. The start's `time` equals `created_at`;
recovery never recomputes that attempt's ID, time or deadline.

### Transitions and settlement

After the durable start, publish request evidence views and append one
`suspended` row with exactly `record`, `identity`, `attempt`, `request_id`.
Only a matching request start at 2.40 or later may suspend, and only one request
may be outstanding. Suspension is nonterminal: the evaluator stops before its
continuation, exits `0`, and releases its locks. Repeated resume before an
answer/deadline returns the same request without another start/suspension or
upstream dispatch.

Answer/cancel appends one ordinary `committed` row, including `effect_class:
request_input`, normal identity/input/path/dependency fields, typed inline
`value`, canonical inline `result_digest`, and `host_reply`. The input fields,
implementation files and result locator match the start. The effect is not a
coordinator: it carries no `proof` and needs no `settled` row. Both the full
answer and wrapper are validated, then restored with their checked reply
descriptor, dependencies and effect provenance so branch refinement survives.

For host outcomes, `host_reply` has exactly `request_id`, `origin: host`,
`attestation` (opaque string or `null`), explicit boolean
`accept_changed_evidence`, and `evidence_changes`. The principal is the
nonempty, non-whitespace, NUL-free `by` in the typed `ANSWERED`/`CANCELLED` value;
the API constructs the wrapper. A host commit records runtime acceptance time
strictly before the deadline. It does not run continuation or add a terminal;
the post-settlement no-executor status is `interrupted`, requiring resume.

For expiration, the value is `{"variant":"EXPIRED"}` and provenance has exactly
`request_id`, `origin: runtime`, `reason: deadline`,
`accept_changed_evidence: false`, `evidence_changes: []`; no principal or
attestation is allowed. Resume alone commits expiration, at or after the frozen
deadline and after ordinary prefix preflight, then immediately continues.
Read-only inspection may expose `deadline_elapsed` without writing expiration.

All settlement, resume, expiration and invalidation use the existing run writer
lock. A held lock refuses `memo_busy`. New host settlements rebuild and validate
the ordinary resume recipe, program, inputs and reached prefix before any
mutation; semantic divergence refuses without repairing tails or writing views.
Immediately before append, the writer samples runtime time: at/after deadline
host settlement refuses `host_input_deadline_elapsed`. A host commit accepted
before the deadline wins over subsequent expiration; caller timestamps have no
authority.

An identical answer/cancel retry against any still-active committed request
returns the recorded value without a row, including after its deadline,
completion, or while a later request waits. Equality binds outcome, canonical
typed value, exact principal, attestation and override choice; it does not reread
current evidence or require a changed source recipe to rebuild. Conflicting
retries refuse `request_already_settled`; unknown, cross-run and invalidated IDs
refuse `host_input_stale`.

### Recovery, views and invalidation

| Surviving boundary | Required behavior |
| --- | --- |
| No complete start | Normal evaluation may create the first request |
| Complete start without suspension | Resume validates its reached effect, recreates views and appends the one suspension using the same ID/ordinal/deadline; host mutation refuses `host_input_not_suspended` until then |
| Durable suspension with absent/stale views | Pending derives from memo; read-only consumers do not repair; the next successful writer may rebuild views |
| Torn reply append | No complete commit exists; repair only the validated torn tail under the lock after successful preflight |
| Durable reply with failed publication/process completion | Reply remains authoritative; identical retry returns it and resume consumes it without asking again |

The attempt directory has rebuildable `request.prompt.txt`, `request.json` and
`reply.json` views. The conventional memo `result_path` still locates
`.../result.json`, but this inline effect writes no redundant result file.
Readers never use those views to settle or restore a reply. The derived view
adds `pending_host_input` (the frozen payload plus `identity`, `attempt`,
`result_path`, `deadline_elapsed`) only while a request is suspended; the field
is absent otherwise. Request effect rows may be `suspended`, and committed rows add `host_reply` and `host_settlement`
(`request_id`, `variant`, `by` or `null`, `settled_at`).

Existing suffix invalidation from an active commit also removes later pending
starts/suspensions, making their request IDs stale. A committed request may
anchor invalidation under existing coordinator/session guards; its new attempt
gets a new ordinal and deadline. There is no direct pending-request invalidation
door: cancel yields a typed outcome; changing a question requires invalidating
an earlier active commit or starting a new run. See [IO](io.md#evaluated-host-input-io-target-240)
for evidence drift and replay.

## Observation journal

The evaluated memo owns observation group version 1. `observer_open` binds a
concrete source activation, checked source/reviewer sites, interval and visit
cap. `observer_frozen` records exact UTF-8 evidence, digest, ordinal, interim or
final reason and cursor before dispatch. `observer_input` binds the rendered
and canonical prompt, input parts/digest, attempt result path and native
predecessor before `started`. `observer_closed` records the validated source
result, dependency barrier, residual events, cursor and recovery-gap marker
before final review. Closure follows the full expression return, including a
pure suffix, and retains all sequential source effect dependencies. Attempt
boundaries and outcomes span author changes; retries keep the same scope, cap
and evidence cursor. These records use ordinary retained memo publication.

The pure reducer rejects altered bindings/digests, orphan evidence, overlapping
visits, noncontiguous ordinals and misuse of the completion reservation. Each
frozen visit counts once across retries. Ordinary agent-turn commits and native
settlement retain authority; a view cannot authorize a call. Recovery reuses
settled turns and exact frozen inputs, reconciles pending native completion and
continues only an eligible uncommitted visit. Completed resume makes no calls.
Downtime generates no ticks; lost buffered evidence is marked as a recovery gap.
Uncertain native continuation blocks recovery without resetting the reviewer.
Invalidation/rebase refuse orphaned evidence or a closed source cut; existing
agent-history guards still apply.

## Live interaction journal (target 2.40)

The live interaction reducer validates the following record extension. See
[scoped interactions](../docs/design/live_workflow_interaction.md) for runtime
admission and adapter requirements.

A turn key has `run`, `revision`, `site`, `activation`, `attempt`,
`session_generation` and `native_turn`. The checked site includes the call
frames from the entry to the definition and retains its wildcards.
The activation supplies all concrete indices. Attempt and session generation
are positive integers. The run, checked program revision and all fields of
the bound turn key must agree on later interaction records. Native turn
keys and adapter evidence belong to the journal.

| Record | Fields beyond `record` | Admission |
| --- | --- | --- |
| `live_scope_entered` | `scope`, `agent`, optional `profile` | Open one concrete checked lead activation with its lexical Agent allocation, following aliases and checked helper arguments. The raw reducer requires exactly one active concrete allocation reachable from that operand. With verified run authority, checked prefix replay through the entry proves which concrete allocation the operand selected. Enclosing lead scopes must already be open. |
| `live_turn_reserved` | `activation`, `attempt`, `run`, `revision`, `site`, `agent`, `predecessor`, `anchor`, optional `profile`, optional `service_input` | Reserve the next attempt before `started`. Ordinary turns carry a null anchor. Provider turns also carry null agent and predecessor. A responder anchor is `{scope, turn, request_id, generation}` of the current request route. An operator anchor is `{scope}` after the lead's first settled program turn. Service ordinals start at zero per concrete scope and kind. |
| `live_turn_bound` | `turn` | Bind the native turn once, after its ordinary start. Managed agent starts bind the allocation and latest predecessor in their ordinary input parts. The agent commit proof must agree with the reserved allocation and predecessor and the bound native turn. |
| `live_request_opened` | `turn`, `request_id`, `questions`, `evidence`, `route`, `deadline`, optional `version` | Freeze the request once for that bound turn and ID. The route lists concrete scopes in nearest-first order, omitting the caller's allocation and repeated allocations. A responder turn inherits only the remainder of the question's route. A finite positive deadline and initial route generation zero apply. |
| `live_handoff` | `turn`, `request_id`, `generation`, `reason` | Advance the current generation by one and revoke the previous responder. Reasons are `pass`, `invalid`, `busy`, `timeout`, `unavailable` and `cycle`. Pass and invalid answer require the corresponding result from a settled service turn at that generation. The operator is available throughout the request and is the final fallback. |
| `live_request_cancelled` | `turn`, `request_id`, `reason` | Record cancellation of a request with no winning delivery, or after the winner was rejected or expired. Cancellation precludes a successful parent commit. |
| `live_proposed` | `turn`, `nonce`, `action`, `scope`, `request_id`, `generation`, `payload`, optional `version` | Consume one run-local nonce. `reply` binds the current request generation and a checked object payload. A version 1 lead reply must equal its current settled service result. `steer` carries text, a null request ID and null generation. Lead steering requires exposure to the nearest scope. Null scope identifies an operator submission. |
| `live_decision` | `turn`, `nonce`, `disposition`, `evidence` | Append the next disposition for the same proposed action and native turn. A reply records its single `won` decision before `offered`. An offer can become `acknowledged`, `rejected` or `uncertain`. Acknowledgement and rejection after offer require adapter evidence. Uncertain delivery remains open until evidence proves acknowledgement or rejection. Unoffered actions can expire or be rejected. |
| `live_turn_closed` | `activation`, `attempt`, `history_digest` | Close the interactions of a pending attempt after all actions have terminal dispositions, each request was acknowledged or cancelled, and all owned service starts have finished and their commits settled. Its history digest folds the managed records in journal order, including owned service closes and outcomes. |
| `live_scope_closed` | `scope` | Close one entered scope only after its body completes and its nested scopes and managed turns have finished, including coordinator settlement. A failing body still drains started services, unwinds its invocation-local scope handle and expires any queued operator conversation but writes no close, so checked resume can continue the unfinished body. A closed scope cannot own new interactions. |

A restricted allocation carries its code-owned profile on every managed
reservation. Its start binds the profile as `input_parts.live_profile`.
Version 1 service inputs include the exact rendered service task, frozen
request evidence or operator submission, result descriptor, contract and
dispatched timeout. The start binds that object as `input_parts.live_service`.
An operator submission at 2.41 requires `service_input.payload` with
exactly `prompt`, `nonce`, `expected_predecessor` and `writer_generation`.
The generation is the accepting writer's 64 lowercase hex digits. The start
binds the entire service input. The reducer checks this shape and the
allocation's profile even after the scope closes. A 2.40 operator payload
has exactly the original three fields. An extra generation there or a missing
one at 2.41 is inconsistent. Reconcile a queued submission against the
accepting generation even after that writer exits. A different writer's
matching nonce, prompt and predecessor cannot establish its delivery.

A version 1 question supplies ordered unique question IDs, display text,
option IDs and each question's free-text permission. Its reply names every
question exactly once. An adapter's receipt for an acknowledgement or proven
rejection of a version 1 proposal carries a `native_key` derived from the
action type, nonce and exact turn. The writer verifies the binding and preserves the native receipt
with the disposition. A managed attempt with acknowledged owner input
counts as attended for [automatic retry](../docs/design/run_retry.md#rt6-an-attempt-a-person-took-part-in-is-never-retried).

The writer consults the recorded action disposition for duplicate nonces and
refuses reuse with changed input. Authentication, question payload validation
against the provider contract and interpretation of native receipts belong to
the writer and adapter. The reducer checks the durable transitions and their
ownership without reading files or clocks. The turn close is separate from
the ordinary `started`, `committed` and `failed` rows. Their input and
result rules still apply. Only effect identities with active commits can
appear in ordinary result dependencies.

Provider and agent turns reached within a named branch require a reservation,
including calls through helper frames. A managed retry requires an ordinary
outcome for the exact previous attempt. Queued responder and operator service
use allocation identity for ordering, including when two scopes alias one
agent. Each request or steering grant still identifies its exact scope.
Scoped Pi responder reservations bind their `steering_targets` map into
the frozen service payload and prompt. Each key refers to an open native
binding at a checked exposed call in that scope. Replay validates those
references and recomputes the reserved input. The checked writer validates
ordinary appends against outstanding live obligations before sync.

A complete reservation, native binding or offer may be the last record of
an interrupted prefix. An ordinary reservation without a start can resume
only the same checked activation, attempt, allocation and predecessor. It
still excludes other turns on that allocation. Recovery reconstructs each
checked service at its original activation and attempt, including its launch
workspace, predecessor and frozen input. It preserves settled service history
even after a requester chooses another responder. A native continuation that
produces an invalid result after a committed turn blocks the affected join.

Recovery expires actions that were never offered. For an offered action, a
new acknowledgement or rejection requires an independent exact native proof
of the turn, nonce, native action key and, for a reply, its request and
generation. A request cleanup notification and a completed native turn
alone do not prove action delivery. Uncertain delivery prevents a commit and
its dependents while completed siblings remain readable. A native completion
with a recoverable result commits under its existing ordinal after all
interaction obligations are resolved. Proven non-dispatch permits ordinary
retry or service fallback. A successful terminal requires every managed turn
finished and scope closed. Invalidation and rebase reject active interaction
cuts or retirement of evidence needed by a recorded close. Torn tails are
ignored by readers and repaired under the ordinary writer preflight rules.

## Elapsed deadline records

The [timing design](../docs/design/live_workflow_timing.md) describes
the source forms. The writer accepts timing records only for control
sites projected from the checked program. All records carry
`run`, `revision`, static `site` and concrete `activation` including all
call and loop indices. For guards, the last index identifies the one-based
check. A periodic timer uses its branch activation and a separate one-based
visit ordinal. Monitor sites instantiate `visit[*]` with that ordinal.

| Record | Additional fields | Rule |
| --- | --- | --- |
| `timing_reserved` | `binding`, `root` | Reserve a predicate ordinal before capture. Bind its Agent, profile, condition, input digest, ordered path contracts, workspace, releases, dependencies and read root device and inode. |
| `timing_captured` | `reservation`, `contents`, `digest` | Reference the exact reservation offset. Record ordered base64 bytes with SHA-256 digests or null for missing files. Digest the reservation and contents together. |
| `timing_decided` | `capture`, `digest`, `value`, `commit`, `receipt`, `deadline` | Reference the exact capture offset and digest. Missing evidence records null for value, commit and receipt. Otherwise bind the Bool, settled commit offset and digest of the validated inline turn proof. |
| `timing_settled` | `boot`, `anchor_ms`, `interval_ms`, `predecessor` | One nonfinal check has settled. The predecessor names its exact committed byte offset. Coordinator commits require settlement first. |
| `timing_woken` | `settlement`, `at_ms` | Consume that pending settlement by byte offset once, at or after its elapsed deadline. |
| `timing_timer_opened` | `boot`, `at_ms`, `interval_ms`, `maximum`, `source` | Anchor the checked timer at the source expression's entry. |
| `timing_visit_started` | `ordinal`, `slot`, `at_ms`, `target`, `observation`, `digest` | Bind the next ordinal, fixed elapsed slot, complete target key or null for a checker, and bounded observation. Digest the opening and this start together, excluding the digest field itself. |
| `timing_visit_ready` | `ordinal`, `text` | The checked visit returned its String. Every monitor commit must be settled. After interruption, replay the visit expression with the saved commits, including a literal following a monitor. |
| `timing_visit_settled` | `ordinal`, `outcome` | Record the outcome for the active visit after any native delivery decision. |
| `timing_timer_closed` | `failed` | Revoke new visits at source exit. Any active monitor still owes settlement. |
| `timing_timer_resumed` | `closure` | Resume a failed source from its closure offset with its original anchor and prior visits. |

Predicate and monitor commits carry private `timing_terminal` evidence.
This String preserves the exact UTF-8 terminal JSON, including whitespace
and escape spelling. The reducer checks the SHA-256 digest of those bytes
against `result_digest` and the decoded Bool or String against the committed
value. The same check applies to a late monitor commit in a cancelled visit.
It requires only journal evidence. Earlier predicate commits without the
field remain valid when their digest matches the canonical Boolean.

A skill checker uses `agent_turn_receipt.v2` and the keyed String proof.
The checked declaration binds the static command. The prompt input binds
the token and argument as separate JSON fields. The `live_skill` input
part pins the SHA-256 digest of the selected file, and `live_profile` and
`visit_snapshot` bind the checker profile and visit. Every continuation
must retain that digest. The writer verifies the exact native successor,
the user key and input, a distinct body message in that turn and the
terminal reply before commit. Recovery of a pending checker must prove
the same facts and follows the [attempt receipt rules](#attempt-directories).
Completed results replay from the journal without the skill file or native
store.

A command steer adds `command` to the periodic proposal and keeps the
argument in `payload`. The reducer requires the checked timer command,
the ready visit String, exact target and visit nonce. An acknowledgement
must bind the native turn, client action key, command and argument.

For `when-ready`, the first three records use the checked snapshot site
and concrete predicate identity. Only a nonfinal false or missing
decision includes a deadline with `boot`, `anchor_ms` and `interval_ms`.
Its offset is the settlement consumed by the wake at the checked deadline
site. The separate `timing_settled` record is unavailable for guards.
Recovery resumes a reserved ordinal, reuses an existing capture and
reconciles a started turn before deciding. The actual turn input binds
`wait_snapshot`. A body start binds `wait_releases` to its active positive
identities, snapshot digests and receipt digests. Host requests use their
checked dependency list. Body commits include these positive identities
even for zero-argument calls. An unconsumed guarded result contributes
no implicit dependency to an unrelated named join.

A periodic observation uses the [observation journal](#observation-journal)
limits, with a cursor, omitted events and a recovery gap marker. It has
no final result. Monitor starts bind the visit digest as `visit_snapshot`.
A timer's `live_proposed` steer carries its concrete `timer` activation,
the visit digest as the nonce, and the exact frozen target and ready text.
The existing delivery transitions authorize one native offer and require
its acknowledgement before `ACKNOWLEDGED`. Recovery resolves an outstanding
offer by its native evidence. An unknown disposition blocks continuation.
A visit interrupted before any monitor launch can settle as
`FAILED` with code `interrupted`. A verified late commit remains in
the session history. The writer requires closure and ordered settlements
before the join. A cut cannot discard recorded timer history, and a rebase
must retain its checked schedule and destinations.

The interval must equal the checked positive duration. The sum with the
nonnegative anchor must fit a signed 64-bit millisecond count. A later
check requires the preceding wake. Recovery reconstructs a pending
deadline from the settlement alone. The writer requires the same Linux
boot identity and a `CLOCK_BOOTTIME` reading at least as large as the
anchor. An overdue wait wakes once. Completed deadlines replay from
history without a clock check. On an open timer, the writer checks clock
continuity through its latest start and resumes at the first future slot.
Readers and reduction use saved evidence.

A pending deadline blocks terminal publication and rebase. An undecided
reservation blocks rebase. Invalidation
and rebase may only cut after retained deadline evidence. Rebase must
preserve each recorded deadline's checked descriptor. Checked replay
must reach all retained records and reproduce the completed result.
