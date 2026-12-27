# Workflow Lisp Language Server

Evaluated availability: CLI/LSP source graph, builtin-helper, root/hash and
read-trace selection parity does not establish a successful evaluated snapshot,
semantic navigation or terminal diagnostic parity.
F2 remains **OPEN_NOT_WAIVED**. Navigation, hover and highlighting do answer on
saved 2.40 sources ([Navigation index](#navigation-index), [Hover](#hover),
[Highlighting](#highlighting)); F2 is about proving parity with the CLI, not
about whether they answer. Completion alone answers from a document's last
good compile while it is unsaved, compiling or failing
([Completion From The Last Good Compile](#completion-from-the-last-good-compile));
every other request stays current-only. Use the [setup guide](../workflow_lisp_language_server_setup.md)
for supported editor use.

The source-floor migration retains current-target navigation obligations;
known navigation failures remain represented in its verification population.
Header refusal or successful source selection does not waive those failures.

- **Status:** current tooling contract through L0–L5, with these built on it:
  hover (H1 to H4; [Hover](#hover)), find-references and the wider
  go-to-definition rows ([Navigation index](#navigation-index)), highlighting
  (S1 to S3; [Highlighting](#highlighting)) and completion from the last good
  compile ([Completion From The Last Good Compile](#completion-from-the-last-good-compile)).
  Of the accepted L6 utility design, the built hover and find-references
  replace L6a and L6b; only L6c, a TextMate grammar, stays unselected. The
  repository's Neovim files (`editors/nvim`) are a client of this contract;
  the [setup guide](../workflow_lisp_language_server_setup.md#neovim) owns them.
- **Kind:** feature / developer tooling architecture decision
- **Owner:** Workflow Lisp frontend (tooling consumer)
- **Related docs / plans:**
  - `docs/design/workflow_lisp_frontend_specification.md` (the language
    reference; its former §76.1 "Editor And Lint Tooling Compatibility" rules
    are [Compiler Artifact Compatibility](#compiler-artifact-compatibility) below)
  - `docs/design/workflow_lisp_frontend_mvp_specification.md` (historical record) §9.1 "Linter And
    LSP Compatibility" (historical prerequisite; current v1 status lives here)
  - `docs/plans/LISP-FRONTEND-AUTONOMOUS-DRAIN/design-gaps/lisp-frontend-cli-diagnostics-surface/`
    (predecessor: built the machine-readable diagnostics surface "suitable for
    future lint/LSP tooling" while explicitly excluding "editor/LSP
    implementation, background daemons, or persistent compile servers")
  - [core calculus, provenance](workflow_lisp_core_calculus_middle_end.md#pipeline-provenance-and-private-contexts) (source-map rules; `docs/design/workflow_lisp_source_map.md` is the historical record)
  - `docs/design/workflow_language_design_principles.md`
  - `docs/plans/2026-07-09-procedure-first-roadmap-execution-sequence.md`
    (governing roadmap; see Dependencies And Sequencing)
<a id="original-delivery-metadata"></a>
<a id="original-delivery-metadata-1"></a>

Review receipts, implementation history and original qualification notes are
[preserved as evidence](../reports/documentation-history/workflow_lisp_language_server-history.md);
the availability boundary above remains current.

## Compiler Artifact Compatibility

The compiler exposes, for every compile, stable diagnostic codes with source
spans and form paths for parse, syntax, type, effect, proof and checked-program
failures, with the expansion frames of macro-generated or imported code; symbol
locations for authored definitions and module exports; and typed catalogs of
types, callable signatures and declared effects. Editor and lint tooling
consumes the same compiler diagnostics, catalogs and validation results that
normal compilation produces. It implements no parallel parser,
type checker, linter or workflow validator.

## Summary

Every source dependency must declare the one admitted target, 2.40
([targets and identity](../../specs/versioning.md#targets-and-identity));
passages below on definition origins 2.35–2.38 describe the release tagged
`v0.2.1`. Old module headers receive the shared
unsupported-target diagnostic; no legacy analysis, import fallback or stale
callable snapshot survives the refusal. Current evaluated inspection and
no-effect guarantees remain. Source migration does not qualify an otherwise
unsupported editor/runtime capability.


`.orc` authors can now use an **LSP (Language Server Protocol) server for
`.orc`**: a
stdio server in a new `orchestrator/lsp/` package that is a **pure consumer**
of the existing compile entry points, exactly as
[Compiler Artifact Compatibility](#compiler-artifact-compatibility) requires (it
implements "no parallel parser, type checker, linter or workflow validator"). Version 1 performs one serialized, full Stage-3
compile when an opened document exactly matches disk text and after each save.
It delivers diagnostics, go-to-definition, find-references, hover, nine-kind
direct-authored document symbols, semantic tokens for names, and completion of
the document's visible names with compiler-rendered callable signatures, from
that compile's structured diagnostics and closed symbol surfaces
([Navigation index](#navigation-index)). It never imports Stage 1, falls back
to Stage 1, performs a two-phase compile, or compiles a dirty buffer;
completion alone answers for a dirty buffer, from its last good compile and
the text before the cursor
([Completion From The Last Good Compile](#completion-from-the-last-good-compile)). Imported workflow bundles
remain supported through one shared read-only in-memory extraction of the
production build pipeline. Successful snapshots are current only while exact
compiler-read SHA-256 source and immutable initialization-context vectors
remain current; dependency changes invalidate and recompile affected open
entries. V1 owns exactly one canonical workspace root; multi-root ownership is
deferred. Trace-read `.orc` dependencies may additionally live under the exact
canonical compiler-owned `_builtin_stdlib_source_root()` injected by
`_effective_source_roots`; that fixed dependency allowance is not another
workspace or caller source root. Direct-call navigation uses optional
compiler-owned authored-callee provenance, not LSP parsing. L5 extends the
same read-only index to exact authored prompt-application heads and only final
unexpanded direct-retained `proc-ref` name tokens in authored non-generated,
non-specialized owners.
Capabilities P1, P2, P4 and P5 (multi-diagnostic error recovery, as-you-type
checking, and incrementality) remain wholly deferred. Hover, with a narrowed
P3, is built ([Hover](#hover)).

## L4 Shipped Amendment: Current Diagnostics And Compile Progress

The implemented
[L4 diagnostic-lifecycle and compile-progress amendment](workflow_lisp_lsp_diagnostic_lifecycle_and_progress.md) (historical record)
replaces the target anti-flicker policy with a current-only publication view
while preserving retained contribution ownership internally. It also defines
one capability-gated, indeterminate, non-blocking work-done lifecycle per
logical serialized compile-pump busy interval.

Current-only diagnostic presentation hides dirty, pending, invalidated,
unavailable, server-failed, configuration-stale, closed, and unassociated
owners without deleting their retained contribution tuples. A current success
or language error reveals its complete replacement contribution atomically.
Supporting clients receive one non-cancellable progress lifecycle for one
logical serialized compile-pump busy interval; coalesced entries and
superseding generations share it. Progress acknowledgment and transport
failure never delay, cancel, validate, or otherwise control compilation.

## L3 Shipped Amendment: Immutable Per-Source Entry Selection

L3 replaces the process-wide `initializationOptions.entry_workflow` scalar
with one immutable `initializationOptions.entry_workflows` object:

```json
{
  "entry_workflows": {
    "apps/review.orc": "review",
    "apps/publish.orc": "publish"
  }
}
```

Each object key is a workspace-relative or absolute source path. Each value is
a non-empty exported-workflow name passed unchanged to the production
`FrontendBuildRequest.entry_workflow` field. Relative keys resolve from the
one canonical workspace root. Every key must canonicalize to a `.orc` path
contained by that root. Initialization rejects a non-object value, an
empty key, a non-string or empty mapped value, a path that cannot be
canonicalized, an uncontained path, or two distinct spellings of the same
canonical path. File existence is checked at the ordinary open/save compile
boundary, not during option normalization.

Normalization does not trim, case-fold, Unicode-normalize, parse, or check
that a configured export exists. Shape, path-canonicalization, and suffix
failures use `lsp_initialization_option_invalid`; containment and
canonical-alias collisions use `lsp_entry_workflow_path_uncontained` and
`lsp_entry_workflow_path_duplicate`, respectively. The removed scalar uses
`lsp_initialization_option_unsupported`.

Every L3 initialization refusal is returned as `InvalidParams` with this
closed `data` object; message prose is not an API:

```json
{
  "schema": "workflow_lisp_lsp_initialization_error.v1",
  "code": "lsp_initialization_option_invalid",
  "field": "entry_workflows",
  "rule": "entry_value_nonempty_string_required",
  "rejected_value": null,
  "entry_key": "apps/review.orc"
}
```

`schema`, `code`, `field`, `rule`, and `rejected_value` are always present.
`LspInitializationError` owns this data and the server forwards it unchanged
into `JsonRpcInvalidParams.data`. The closed variants are:

| Rule | Code | Field | `rejected_value` source | Conditional fields |
| --- | --- | --- | --- | --- |
| `unsupported_field` | `lsp_initialization_option_unsupported` | `entry_workflow` | the old scalar's exact JSON value | none |
| `mapping_required` | `lsp_initialization_option_invalid` | `entry_workflows` | the whole supplied field value | none |
| `key_nonempty_string_required` | `lsp_initialization_option_invalid` | `entry_workflows` | the empty raw key | none |
| `entry_value_nonempty_string_required` | `lsp_initialization_option_invalid` | `entry_workflows` | the raw mapped value | `entry_key` |
| `canonical_path_required` | `lsp_initialization_option_invalid` | `entry_workflows` | the raw key whose filesystem path cannot be canonicalized | `entry_key` |
| `orc_suffix_required` | `lsp_initialization_option_invalid` | `entry_workflows` | the raw key | `entry_key`, `canonical_path` |
| `workspace_containment_required` | `lsp_entry_workflow_path_uncontained` | `entry_workflows` | the raw key | `entry_key`, `canonical_path` |
| `canonical_path_unique` | `lsp_entry_workflow_path_duplicate` | `entry_workflows` | the lexically second raw spelling | `entry_key`, `canonical_path`, `conflicting_entry_key` (the lexically first spelling) |

The LSP and `initialize_lsp_state` contract for this field is JSON-compatible
input only: object keys are strings and every `rejected_value` above is
therefore an exact JSON value. A non-JSON programmatic input is outside this
embedding contract and raises `TypeError` before L3 option normalization; the
design does not serialize arbitrary Python objects or unstable `repr` output.

Validation order is deterministic. Generic unsupported-option validation runs
first in lexical field-name order; if `entry_workflow` is the selected
unsupported field, the first row above applies. Then `entry_workflows` is
checked for object shape. Its entries are processed in lexical raw-key order,
with rules applied in table order from key shape through containment. A
filesystem canonicalization exception is represented only by
`canonical_path_required`; because no canonical path exists, that row must
not invent or include `canonical_path`. After all individual entries pass,
canonical paths are grouped in canonical-path order; within a duplicate
group, lexical raw-key order selects the first spelling as
`conflicting_entry_key` and the second as the rejected `entry_key`. The first
failing rule terminates initialization.

Acceptance tests bind every code/rule/conditional-field variant at the state
boundary and through real stdio initialization. They assert structured data,
not message phrasing.

The normalized value is a canonical-path-sorted immutable tuple of
`(source_path, exported_workflow)` pairs. A compile request performs one exact
canonical-path lookup. A listed source receives its configured workflow; an
unlisted source request carries `entry_workflow=None`. That value does not
disable production selection: the unchanged Stage-3 compiler returns no
selection for zero exported workflows, auto-selects one exported workflow, or
reports `entry_workflow_required` for multiple exported workflows.
There is no default workflow, basename match, directory inheritance,
source-content inference, or editor-focus inference.

The old scalar is removed from the accepted initialization schema rather than
retained as a competing default. Supplying `entry_workflow` therefore follows
the existing unsupported-option failure path. This makes mixed application
and library operation unambiguous and keeps one source of request policy.

The mapping is process-lifetime initialization state and no notification
mutates it. Moving or renaming a listed source makes the new canonical path
unlisted in the running process; changing the intended export has no effect
until client reinitialization. Neither event invents a mutable configuration
watcher or by itself latches `configuration_stale`. This intentionally
preserves exact request reproducibility at the cost of hot configuration and
focus-driven convenience.

The production CLI remains the parity authority per request. For a listed
source, the parity CLI uses the same source and explicit
`--entry-workflow <name>`; for an unlisted source it uses the same source with
no entry-workflow flag. Both comparisons use the existing normalized F2
pre-selection request capture and must agree before selection/input binding.
For the zero-export library case, parity binds that attached capture even
though the persistent CLI subsequently rejects the non-runnable build; it
does not claim successful CLI artifact parity. L3 adds no compiler mode,
selection algorithm, prompt instruction, nominal source type, per-entry extern
configuration, or second workspace process.

The minimum same-process proof initializes one mapping, opens a multi-export
application source and a library-only source under the same root, and executes
their serialized Stage-3 requests in both orders. It proves:

1. the application request alone carries its configured workflow;
2. the library request carries `None`;
3. each request exactly matches an independently captured production CLI
   request with the corresponding presence/absence of the entry flag;
4. each accepted result and diagnostic sequence matches its isolated-process
   peer; and
5. canonical-alias duplicates, malformed mappings, uncanonicalizable or
   uncontained paths, and the removed scalar fail closed.

MR-4 supplies the accepted compile-path-reentrancy prerequisite for this
workload. L3 consumes that substrate but does not reopen compiler-session
state, parallelize the single worker, or add multi-root ownership.

## Context And Authority

Verified implementation behavior this design builds on (amendment evidence
refreshed 2026-07-25):

- **The integration contract already exists.** Frontend specification §76.1
  requires machine-readable diagnostics, stable codes, source spans, symbol
  locations, and hover metadata from compiler artifacts, lists
  "diagnostics-on-save through LSP", go-to-definition, completion, and
  document symbols as the anticipated deferred tooling, and mandates: "These
  tools must consume the same compiler diagnostics, source maps, catalogs, and
  validation results used by normal compilation. They must not implement a
  parallel parser, type checker, linter, or workflow validator." This design
  is the implementation architecture for that contract; it invents no new
  policy.
- **Spans survive end-to-end.** `SourcePosition` carries path/line/column/
  offset and `SourceSpan` is a start→end pair (`spans.py:9-23`); every parse
  node (`sexpr.py`), every expression node (`expressions.py` — `span` is a
  mandatory field on every `ExprNode` variant), every definition
  (`definitions.py`, `procedures.py`, `workflows.py`), and every typed root
  (`TypedExpr`, `typecheck_context.py:30`) records its span. Positions are
  1-based lines/columns; LSP requires 0-based UTF-16 positions, so the server
  owns a coordinate translation layer. The server announces
  `positionEncoding: "utf-16"` whatever encodings the client offers, so every
  range it sends and reads is in UTF-16 units.
- **Direct call heads carry one metadata refinement.** `CallExpr` and
  `ProcedureCallExpr` retain both their whole-form `span` and the optional
  exact authored callee syntax-datum span. V1 uses the metadata-only
  `authored_callee_span: SourceSpan | None` on those nodes. The direct authored
  expression constructors set it only when the exact callee datum has
  unambiguous authored provenance; specialization/traversal/copy preserve that
  value. WCC reconstruction and generated, expanded, or ambiguous calls set
  `None`. This changes no parse judgment, typecheck, lowering, or runtime
  behavior.
- **Diagnostics are structured and already serializable.**
  `LispFrontendDiagnostic` (`diagnostics.py:239`) carries code, message, span,
  severity, phase, notes, and `expansion_stack`; `LispFrontendCompileError`
  (`diagnostics.py:255`) transports a tuple of them; `serialize_diagnostic` /
  `serialize_diagnostics` (`diagnostics.py:290,318`) already emit a JSON
  envelope with path/line/column. Expansion frames (`ExpansionFrame` /
  `HelperExpansionFrame`, `syntax.py:25,36`) carry both `call_span` and
  `definition_span`, so errors inside macro expansions map to the authored
  call site.
- **A no-execute full-compile entry point exists.**
  `compile_stage3_entrypoint` runs the full
  parse→expand→typecheck→effect→lower pipeline with the production
  configuration and bundle inputs and executes nothing. The CLI run path
  reaches that same Stage-3 pipeline. Stage 1 has materially different
  validation scope and therefore is not a parity-preserving editor fallback.
- **The production build pipeline owns imported-bundle semantics.**
  `build_frontend_bundle_in_memory` loads provider/prompt/command/imported
  manifests, recursively compiles `.orc` imported bundles, selects the
  exported workflow, reattaches provenance/semantic IR, and computes
  fingerprints without persistence. The persistent wrapper alone calls
  `_emit` to write `.orchestrate/build`; the LSP consumes the same read-only
  prefix and threaded source-map payload rather than recreating loader
  semantics.
- **Callable registries record definition locations.** `ProcedureCatalog` /
  `WorkflowCatalog` map names to definition nodes whose spans include the
  defining path, and import scopes are built per module
  (`modules.py`, `build_import_scope`). That is sufficient for the deliberately
  closed procedure/workflow navigation matrix; v1 does not expose a nominal
  type-navigation surface.
- **The pipeline is fail-fast.** The reader raises on the first lexical error
  with no partial tree (`reader.py`, `_raise_error` call sites); expression
  typecheck raises on the first error through the shared `raise_error` /
  `raise_required_lint` helpers (`typecheck_context.py:169,190`); the
  validation pipeline stops after the first blocking failure
  (`validation.py`, `run_validation_pipeline`). In the common case one compile
  yields one diagnostic.
- **Compile-phase mutable state is session-scoped.** MR-4 threads one
  `CompilerSession` through elaboration, typecheck, and lowering and proves
  sequential multi-entry/recovery reentrancy. The language server retains one
  serialized worker as its deterministic v1 scheduling contract, not because
  compile-phase registries require a module-global reset.
- **Sub-expression types are not retained.** Typecheck persists `typed_body`
  roots on definitions but discards intermediate `TypedExpr` results during
  dispatch; the one span→type record is the tooling-only rows of the
  [hover design](#hover) (`TypedExpr.expression_types`).
- **A source-map subsystem exists** (`source_map.py`, schema
  `workflow_lisp_source_map.v1`) mapping generated IR back to authored spans —
  v1 preserves that payload's existing build/IR provenance semantics
  in memory, although surfacing runtime diagnostics through LSP remains
  future work.
- **The language server exists. The repository holds a generated Vim syntax
  file and Neovim runtime files that start the server (`editors/nvim`;
  [Highlighting](#highlighting), [setup guide](../workflow_lisp_language_server_setup.md#neovim)), and no
  TextMate or tree-sitter grammar or packaged editor extension.**
  Whole-program compilation has no caching or incrementality;
  every compile resolves the entry file's full import closure plus the
  injected stdlib source root (`compiler.py`, `_effective_source_roots`).
- **Full-compile latency is known.** The Stage-8 feasibility probe measured
  one representative clean, full Stage-3 compile at **1.87 seconds**. That
  save-driven latency is accepted for v1. It does not justify a Stage-1 fast
  path, a two-phase protocol, caching, or incrementality.
- **Timestamps are not source identity.** Freshness must use SHA-256 over
  exact raw file bytes, with explicit distinct missing/unreadable sentinels.
  File-watch notifications can reduce detection latency but cannot prove
  snapshot currentness.
- **The compiler exposes the bytes it parsed as content-addressed trace
  metadata.** `read_sexpr_file` performs one raw-byte read while module
  resolution and Stage-3 helpers may visit a source more than once. V1's
  explicit metadata-only `SourceReadTrace` plumbing runs from
  `compile_stage3_entrypoint` through module loading to `read_sexpr_file`, with
  three views derived from the same single raw-byte read: unchanged
  `raw_bytes` for hashing, its strict UTF-8 `raw_decoded_text` for exact
  disk/editor equality, and `parser_text` with the universal-newline behavior
  of current `Path.read_text(encoding="utf-8")`, which uses text I/O's
  implicit `newline=None` translation. No second file read is permitted.

Ambiguities resolved by this design are both sequencing and authority. Editor
tooling shipped first as a save-driven consumer of the fail-fast Stage-3
pipeline, and parity is established on the complete normalized compile
request before entry selection and input binding rather than inferred from
similar output. Stage 1 and all P1-P5 frontend work remain outside v1.

## Problem Addressed

- Before v1, authoring feedback was terminal-only and manual. An author
  editing a workflow that imported stdlib modules had to leave the editor, run
  a CLI compile, read one diagnostic, fix, and repeat.
- Before v1, there was no navigation across the growing cross-module
  procedure and stdlib import surface.
- The compiler already produces everything an editor needs — structured
  diagnostics with spans and stable codes, definition locations, expansion
  provenance — and v1 now delivers the closed supported subset to an editor.
- Doing this wrong is cheap and tempting: a regex/tree-sitter side-analyzer
  would ship fast and then drift from the real language forever. §76.1
  prohibits exactly that, which makes the architecture a design-level
  decision rather than a tooling detail.

## Goals And Non-Goals

Goals:

1. Diagnostics on open and save for `.orc` files, published with correct
   ranges, stable diagnostic codes, severities, and expansion-stack
   provenance — sourced exclusively from the production compiler, with
   CLI parity: the same broken file and exact normalized compile request yield
   the same stable diagnostic metadata tuple from the server and from
   `run --dry-run`.
2. Go-to-definition for direct procedure/workflow call heads (including
   imported and stdlib targets), document symbols for modules/procedures/
   workflows, and visible callable/form-head completion, sourced from
   compiler expression nodes with non-null exact
   `authored_callee_span` provenance, catalogs, registries, and import scopes.
3. Editor-agnostic delivery: a stdio LSP server usable from any LSP client;
   no editor-specific coupling in the server, within one canonical workspace
   root per v1 server process.
4. Zero language-semantics, typecheck, lowering, or runtime behavior changes
   in v1. The only shared changes are one read-only in-memory extraction of
   the production build prefix, metadata-only exact-byte source read tracing,
   and metadata-only authored callee spans; the runtime dependency footprint
   of non-LSP installs is unchanged.
5. Honest capability boundaries: the symbol surface is a closed matrix,
   dirty/pending/dependency-invalidated/failed documents return null
   navigation, and frontend work P1-P5 is deferred rather than approximated
   in the server.

Non-Goals (intentionally excluded from v1):

- **As-you-type checking (`didChange`) and unsaved-buffer overlay.** The
  compile pipeline reads modules from disk. `didChange` only marks a document
  dirty; it never compiles. A path→text overlay through module resolution is
  deferred P4 work. Completion's answer for a dirty buffer
  ([Completion From The Last Good Compile](#completion-from-the-last-good-compile))
  compiles nothing.
- **Hover** in v1 as shipped. It is built on v1 with a narrowed P3:
  [Hover](#hover).
- **Multi-diagnostic error recovery.** Requires diagnostic accumulation in
  the typecheck helpers and reader recovery (prerequisites P1/P2). v1
  publishes what the pipeline produces — usually one blocking diagnostic —
  and states so in its documentation.
- **Rename, formatting, code actions and, in v1 as shipped, semantic tokens.**
  Tokens for prompts and for the other names are built on v1
  ([Highlighting](#highlighting)).
- **Non-default editor lint/lowering configuration.** V1 fixes both values to
  unchanged `run --dry-run` production defaults; a shared CLI/workspace
  configuration surface is a separate design.
- **Standalone Stage-1 checking for library modules and any Stage-3→Stage-1
  fallback.** Library-only modules compile directly through full Stage 3 with
  a null `entry_workflow`.
- **A syntax-highlighting grammar** (TextMate/tree-sitter). Independent
  deliverable; usually wanted alongside an LSP but architecturally separate.
  The generated Vim syntax file of [Highlighting](#highlighting) is built; it
  is an editor file, not such a grammar.
- **Editor extension packaging** (VS Code marketplace etc.). v1 documents
  generic client configuration; packaging is an open question. The Neovim
  files in `editors/nvim` are plain runtime files put on the editor's path by
  hand, not a packaged extension ([setup guide](../workflow_lisp_language_server_setup.md#neovim)).
- **Multi-root workspaces and per-root caches.** V1 accepts exactly one
  canonical workspace root. Root-set changes require restart; multi-root
  ownership, arbitration, and caches need a separate design.
- **A persistent compile daemon beyond the LSP process itself**, compile
  caching, or incrementality. Whole-closure compile per save is the v1 cost
  model; the measured 1.87-second result has been accepted.

## Decision

The implemented stdio LSP server in `orchestrator/lsp/` drives the
existing compile entry points and translates their structured results into
LSP messages.

- **Chosen approach:** pure-consumer server (per §76.1); clean-open/save-driven
  full Stage-3 compile model reading from disk; single serialized compile
  worker as the deterministic v1 scheduling contract; pygls as the LSP
  transport library, isolated under a new `lsp` optional-dependency extra
  (the project already uses the extras pattern for `dev`); v1 capability set
  = diagnostics plus the closed navigation matrix below; reverse-dependency
  invalidation plus a compiler-populated exact-byte `SourceReadTrace` and
  authoritative digest rechecks keep snapshots current across imported-file
  revisions; one canonical workspace root owns every non-builtin analyzed
  `.orc` path, while the exact compiler-owned builtin stdlib root is the only
  external dependency allowance; imported manifests use the shared read-only
  production build core;
  direct-call navigation uses compiler-owned non-null
  `authored_callee_span`; frontend-dependent capabilities P1-P5 fully
  deferred.
- **Alternatives rejected:**
  - *Parallel lightweight analyzer* (tree-sitter grammar or hand-rolled
    parser inside the server). Rejected: violates §76.1 verbatim, and every
    language change would have to land twice or drift.
  - *Artifact-watching design* (shell out to the CLI compile, parse
    `diagnostics.json` from `.orchestrate/build/`). Rejected: process-spawn
    latency per save, build-directory churn inside the user's workspace for
    every keystroke of feedback, and no in-memory access to catalogs for
    navigation. The entry points are the sanctioned in-process seam.
  - *A second LSP/imported-bundle loader or compiler wrapper.* Rejected: it
    would duplicate production selection, reattachment, recursive import, and
    fingerprint semantics. Both persistent builds and read-only consumers must
    call the same extracted in-memory core.
  - *Embedding the server in the run CLI* (`orchestrator run --lsp`-style).
    Rejected: conflates run lifecycle with editor lifecycle; a separate
    module keeps the runtime path untouched and the dependency optional.
  - *Tolerance-first sequencing* (land reader recovery and diagnostic
    accumulation before any server). Rejected: inverts value delivery —
    diagnostics-on-save with one diagnostic per compile is immediately
    useful and already strictly better than the terminal loop, while
    recovery is the expensive tail. Shipping the consumer first also gives
    the tolerance work a concrete, measurable client.
  - *Stage-3→Stage-1 fallback or two-phase publishing.* Rejected: Stage 1
    answers a narrower language question and cannot preserve full CLI
    diagnostic parity. The measured 1.87-second full compile is accepted, so
    a second compile tier would add identity, ordering, and stale-result
    states without a demonstrated v1 need.
- **Tradeoffs accepted:** one blocking diagnostic per compile in the common
  case (documented v1 limitation); dirty, pending, and failed documents have
  no navigation answer; every clean open and save recompiles the full import
  closure plus stdlib; dependency changes can enqueue multiple serialized
  entry recompiles; v1 requires one workspace root and restart on root-set
  changes; the compiler-owned builtin stdlib root is a fixed non-workspace
  dependency allowance; every compiler read hashes the exact bytes it parses
  and every compile acceptance/navigation request rechecks relevant raw
  source/config bytes; and the accepted save-driven compile latency is 1.87
  seconds.
- **Left open:** only editor client packaging remains a future choice.
  Compile configuration (including fixed lint/lowering defaults),
  single-root scope, compiler-read trace authority, compile tiering,
  diagnostic parity, dependency invalidation, navigation scope, and P1-P5
  ownership are closed by this amendment.

## Design Details

### Server lifecycle and workspace model

- The server uses stdio transport with one process per client and exactly one
  immutable canonical `workspace_root`. At `initialize`, it canonicalizes the
  non-null `rootUri` and every declared workspace-folder URI, then deduplicates
  identical canonical paths. The resulting set must contain exactly one path.
  Zero roots or multiple distinct roots reject initialization; supplying
  `rootUri` and one workspace folder for the same canonical path is one root,
  not two.
- That single root must contain every client-opened `.orc` entry and every
  non-builtin dependency admitted to analysis. An uncontained
  `didOpen`/`didSave` URI is rejected without entry state, compilation,
  diagnostics, or navigation. A trace-read `.orc` path is allowed only when
  its canonical path is under either (a) the one canonical `workspace_root` or
  (b) the exact canonical compiler-owned `_builtin_stdlib_source_root()`
  injected by production `_effective_source_roots`. Any other external path is
  discarded fail-closed and cannot publish. Cross-root import ownership, root
  arbitration, and per-root caching are deferred.
- `workspace/didChangeWorkspaceFolders` cannot hot-add, remove, or replace the
  root. Any such notification latches the existing restart-required
  `configuration_stale` state, invalidates all entries, and blocks further
  compile/navigation until the server is restarted with a valid single root.
- `initializationOptions.source_roots` is the only editor source for caller
  `source_roots`. Its canonical ordered entries correspond one-for-one to the
  parity CLI's ordered explicit `--source-root` values. With no explicit
  values, both caller tuples contain empty `source_roots`. Every explicit
  source root must be contained by the one `workspace_root`; an uncontained
  value rejects initialization. Workspace/root declarations are **never**
  implicitly inserted into caller `source_roots`.
- Both paths call the same production `_effective_source_roots` function, so
  their effective roots remain identical. That function uses the first
  containing explicit caller root as the production-selected entry root;
  otherwise it uses `_infer_entry_source_root`, which may infer an ancestor
  from `defmodule`. It then adds the builtin stdlib and explicit caller roots
  according to the production ordering/deduplication rule. The workspace root
  itself does not participate unless the author also supplies it explicitly
  as a source root.
- During `initialize`, the server obtains and canonicalizes
  `_builtin_stdlib_source_root()` directly from the production compiler and
  freezes that exact identity for its lifetime. It is an immutable allowed
  dependency root, not a workspace root, not a caller `source_root`, never
  client-configurable, and grants no allowance for a sibling, parent, or any
  other external path. Its presence only in production effective roots
  preserves exact CLI parity and never changes the caller `source_roots`
  tuple.
- `initializationOptions` may additionally supply the immutable
  `entry_workflows` source-to-export object defined by the L3 amendment and
  paths for provider externs, prompt externs, command boundaries, and imported
  workflow bundles. The server resolves exactly one selection by canonical
  compile-entry path and passes it to the shared in-memory core, which resolves
  context paths and invokes the production loaders before compilation.
- V1 `initializationOptions` **must not expose** `lint_profile` or
  `lowering_route`. Lint uses the exact production default of `run --dry-run`;
  `lowering_route` is a removed compiler argument, not a configurable default.
  Validation and boundary admission normalize to `SHARED_CALLABLE` in the F2
  parity tuple. Non-default editor lint configuration requires shared
  CLI/workspace authority, not LSP-only options.
- Every source uses the one initialized `workspace_root`. F2 compares it with
  the unchanged CLI launched with that root as its working directory; a CLI
  invocation from a different working workspace is not a parity peer.
- The server is stateless across restarts: all snapshots are in-memory;
  nothing is written to the workspace.
- Stdout is exclusively the LSP transport: only correctly framed JSON-RPC/LSP
  messages may be written there. Logs go through `window/logMessage` or
  stderr; compiler rendering, tracebacks, and ordinary prints must never
  contaminate stdout.

### Compile driver

- On `didOpen` for an `.orc` document, the server reads the disk file and
  strictly decodes that read's `raw_bytes` as UTF-8 into
  `raw_decoded_text`. It compares the opened text to `raw_decoded_text`
  exactly, without universal-newline or Unicode normalization; `parser_text`
  is never used for clean/dirty equality. Exact equality marks the document
  clean and schedules a full Stage-3 compile. Inequality, a missing or
  unreadable file, or a strict UTF-8 decode failure marks it
  dirty/unavailable and schedules no compile.
- `didChange` only marks the document dirty and invalidates navigation. It
  neither parses nor compiles the buffer. `didSave` re-reads the authoritative
  disk file and recomputes that URI's exact raw-byte SHA-256/sentinel revision;
  notification text is not a source overlay. The reverse-dependency rules
  below schedule the saved entry and every affected importer. A
  missing/unreadable file cannot start its own compile, but its sentinel
  transition still invalidates affected importers.
- `didClose` removes the document's compile-entry state, contribution map,
  snapshot, dependency closure/vector, reverse-index membership, diagnostic
  target ownership, and pending generations, then republishes every formerly
  targeted URI from the remaining entries' aggregate. It removes only edges
  owned by the closed compile entry; another entry's dependency edge targeting
  that URI remains. A late result for the closed entry is discarded.
- Requests are debounced and coalesced per compile-entry URI (latest
  generation wins). Here "entry" means the `source_path` submitted to
  `compile_stage3_entrypoint`, not necessarily a workflow definition; a
  source with no configured selection is an entry with
  `entry_workflow=null`. A **single worker** executes every compile strictly
  serially. Compiler state is session-scoped under MR-4; serialization remains
  the v1 scheduling contract rather than a state-safety workaround.
- The driver calls the shared read-only in-memory build core defined below.
  Each generation allocates one fresh `SourceReadTrace` collector and passes
  it through the core. That core invokes `compile_stage3_entrypoint` exactly
  once with the collector. The source path must be a valid Stage-3 source;
  `entry_workflow` is either the workflow mapped to the exact canonical source
  path or null when that path is absent from the map. There is no import or
  call of `compile_stage1_entrypoint`, no
  fallback, and no first/second-phase diagnostic publication.
- `LispFrontendCompileError` is caught and its structured diagnostics
  translated as the failed result of the current generation. Any other
  exception is a server-side failure: logged via `window/logMessage`,
  previously published diagnostic contributions left untouched, navigation
  invalidated, and never converted into a synthetic language diagnostic.

### Shared read-only build core and imported bundles

- `build_frontend_bundle_in_memory(request, *, source_read_trace=None)` returns
  `FrontendInMemoryBuildResult`: `resolved_request`, `selected_workflow_name`,
  `diagnostics`, `entry_selection`, `imported_workflow_bundles`, typed
  `compile_result`, immutable `source_read_trace`, `configuration_trace` and
  `compile_request_capture`.
- The shared core resolves the request and configuration, loads admitted typed
  imported manifests, captures their source/configuration evidence, then calls
  `compile_stage3_entrypoint` once for the entry. The LSP remains one read-only
  consumer of that analysis, without a parser, compiler or selection fallback.
- Library-only analysis with `entry_workflow=null` returns typed catalogs without
  selection. Selected analysis returns the same typed result with entry selection;
  neither manufactures `LoadedWorkflowBundle`, flat IR, source-map artifacts,
  prospective flat build paths or a runtime plan. Every source and typed
  imported dependency must target 2.40; old-header analysis/imports
  refuse before catalog publication and invalidate callable snapshots.
- Persistent executable builds use the checked closed-program route. The LSP
  never creates or mutates `.orchestrate/build`. Source spans/catalogs and exact
  raw-byte source/configuration traces still govern diagnostics, navigation,
  revision ownership and freshness.
- The [retirement contract](workflow_lisp_executor_retirement.md) supersedes the
  former `_select_and_reattach`/flat-payload extraction contract. L0/L1/L2/L3/L4/L5
  implementation and verification records below retain their historical claims
  and outcomes; references to flat payload parity in those records are historical
  evidence, not obligations to restore the removed emitter. Evaluated navigation
  qualification remains separately bounded; this change supplies no broader claim.

### Dependency revisions and reverse invalidation

- A source or configuration revision is exactly one of:
  - `sha256:<hex>` over the file's exact raw bytes (no text decoding,
    newline normalization, or metadata inputs);
  - the explicit `missing` sentinel; or
  - the explicit `unreadable` sentinel.
  Modification times, sizes, inode identities, watcher versions, and editor
  document versions are never revision authority.
- `orchestrator/workflow_lisp/reader.py` defines the metadata-only
  `SourceReadTrace` collector and immutable `SourceReadRecord` values. Each
  record contains the canonical path, its exact revision, and a monotonically
  increasing read ordinal. The collector retains every read attempt in order
  and also derives the unique canonical-path→revision vector. The exact
  universal-newline projection below is the fixed parser-view contract; an
  implementation may bind that fixed semantics/version alongside the
  raw-byte revision, but must not introduce an extensible source-view schema
  or persist source contents.
- `read_sexpr_file(path, *, source_read_trace: SourceReadTrace | None = None)`
  canonicalizes the path, assigns the next ordinal, and calls `read_bytes`
  exactly once for that invocation. That one read produces:
  - `raw_bytes`, retained unchanged and hashed for the exact source revision;
  - `raw_decoded_text = raw_bytes.decode("utf-8", errors="strict")`, retained
    in memory when exact disk/editor comparison is required; and
  - `parser_text`, computed exactly as
    `raw_decoded_text.replace("\r\n", "\n").replace("\r", "\n")`.
  `read_sexpr_text` receives only `parser_text`, exactly preserving the
  universal-newline semantics of current
  `Path.read_text(encoding="utf-8")`, whose text I/O uses implicit
  `newline=None`, including CRLF and bare-CR handling. The reader must not
  reopen the file or call `read_text`; the digest remains over unchanged
  `raw_bytes`, and exact editor comparison remains against
  `raw_decoded_text`, never `parser_text`. A missing or unreadable attempt
  records its distinct sentinel before preserving existing failure behavior.
  Successfully read bytes that are not valid UTF-8 retain their raw-byte
  revision and propagate the same strict decode failure as the current
  reader. ASTs, spans, and diagnostics therefore retain current parser
  behavior while every view derives from one physical read.
- `compile_stage3_entrypoint(..., source_read_trace: SourceReadTrace | None =
  None)`, its Stage-3 validation/compiler helpers, and
  `resolve_module_graph(..., source_read_trace: SourceReadTrace | None = None)`
  explicitly thread one collector through every reachable `read_sexpr_file`
  call, including lowering helpers that reread `.orc` source. There is no
  module-global/current collector and no Stage-1 trace path.
- Repeated reads of one canonical path in a compile are allowed only when
  every recorded SHA-256 revision is identical. The collector rejects a
  mismatch immediately; the core returns no acceptable generation, and the
  LSP discards/reschedules rather than selecting first-read, last-read, or
  union semantics. Repeated identical reads retain their distinct ordinals but
  contribute one digest to the accepted source vector.
- The server recomputes revisions eagerly on `didOpen`, `didSave`, and
  observed disk create/change/delete events. It registers/watches workspace
  `.orc` changes when the client supports that capability, but watcher
  delivery is only an optimization; correctness never depends on receiving a
  notification.
- Every accepted successful compile result records:
  1. the immutable ordered compiler `SourceReadTrace`;
  2. its unique canonical-path dependency closure, including the compile entry
     and every `.orc` source actually read; and
  3. the exact SHA-256 source vector derived only from that trace; and
  4. the frozen canonical `_builtin_stdlib_source_root()` identity used for
     containment.
  Neither a pre-compile filesystem probe nor LSP text parsing contributes a
  successful generation's accepted source vector.
- A current language-error completion may replace diagnostic contributions.
  It records a trace-derived closure/vector only when the compiler marks the
  trace complete and internally consistent; otherwise the entry is explicitly
  closure-unknown and triggers the conservative rule below.
- Pre-compile entry/last-known-closure probes remain scheduling and clean-buffer
  checks only. They do not become the accepted source vector and cannot
  override the compiler trace. The immutable configuration vector remains a
  separate precondition.
- After the core returns and before accepting any result, the server
  re-reads every canonical path in the trace-derived source closure, computes
  SHA-256 from those current raw bytes, and recomputes the complete
  configuration vector. Acceptance requires the entry generation to remain
  current; the trace to be complete/consistent; every trace path to remain
  under the canonical workspace root or exact frozen canonical builtin stdlib
  root; the production `_builtin_stdlib_source_root()` identity to remain
  equal to that frozen identity; every compiler-read digest, including every
  traced builtin stdlib file, to equal the current digest; and configuration
  to remain live. A missing/unreadable sentinel, unexpected external path, or
  any other mismatch discards the result in full and invokes
  invalidation/rescheduling.
- Before **every** go-to-definition, document-symbol, or completion response,
  the server re-reads and recomputes every raw-byte digest in the candidate
  snapshot's trace-derived source closure and rechecks the frozen builtin
  stdlib root identity. Any digest/identity mismatch, unexpected external
  path, or missing/unreadable sentinel atomically invalidates affected entries
  through the reverse rules, schedules eligible recompiles, and returns
  null/no items for the current request (completion: the rows of the
  document's last good compile, [Completion From The Last Good Compile](#completion-from-the-last-good-compile)). Previously published diagnostics,
  even when `accepted_generation`-stamped, are not freshness authority.
- When URI B's SHA-256/sentinel revision changes, the server atomically
  advances the affected entries'
  generations, invalidates them, and schedules every open compile entry whose
  last trustworthy closure **or current diagnostic target set** contains B.
  It also schedules B itself when B is open, clean/readable, and otherwise
  eligible for Stage 3. All affected navigation becomes null before any
  recompile begins.
- A failed or unavailable entry may lack a trustworthy complete closure. If
  any affected/open ownership state is unknown, the server conservatively
  advances every open entry's generation, invalidates **every open entry**,
  and schedules every open entry whose own source is readable/eligible;
  entries that cannot currently read their own source remain invalidated.
  Diagnostic target sets may identify additional affected entries, but they
  never prove that an unknown closure is complete.
- An unrelated URI C does not invalidate entry A when all open entries have
  trustworthy closures/target ownership and C is absent from A's closure and
  diagnostic target set. This is the bounded negative control; conservative
  all-open invalidation is reserved for unknown ownership, not the default.
- A result superseded by an entry request, source digest, sentinel transition,
  or configuration-stale transition is discarded in full. The server
  schedules the current generation again when permitted; it never publishes a
  result compiled across a moving source/config vector.
- Missing/unreadable B is therefore not a local no-op: B cannot start its own
  compile, but importers whose closure/targets include B are invalidated and
  recompiled. Their expected import diagnostic contributions may replace the
  old contributions only through a current accepted generation.

### Immutable initialization configuration

- After production loading during `initialize`, the server freezes one
  server-lifetime configuration vector. It contains the exact raw-byte
  SHA-256 revisions and canonical paths for every configured provider-extern,
  prompt-extern, command-boundary, and imported-workflow manifest, plus the
  complete recursively imported source/config closure read by the shared
  in-memory core and the canonical identity of
  `_builtin_stdlib_source_root()`. Traced stdlib file content revisions remain
  in the compiler source trace; the immutable configuration vector binds which
  compiler-owned root may supply them. An unconfigured optional input is
  represented as an absent option; a configured missing/unreadable input fails
  initialization.
- Before compile acceptance and before every navigation/symbol/completion
  response, the server recomputes that entire vector. A changed digest,
  changed builtin-root identity, `missing` sentinel, or `unreadable` sentinel
  latches the server into `configuration_stale`.
- `configuration_stale` atomically invalidates every entry, discards/cancels
  pending results, blocks all further compiles and navigation, and emits one
  restart-required configuration-stale notice through
  `window/showMessage` plus `window/logMessage` (never stdout text). Reverting
  the bytes does not unlatch the state. The user must reinitialize/restart the
  server; v1 performs no context hot reload.
- `didOpen`, `didSave`, and watched-file events eagerly check configured paths
  and recursively imported source/config paths, but these checks only detect
  staleness early. The mandatory pre-accept and pre-navigation recomputation
  remains authoritative.

### Compile-request and diagnostic parity

F2 is an equality contract, not a comparison of whichever diagnostics happen
to be rendered. The server and the parity dry-run CLI must expose the following
normalized compile-request tuple at the shared seam **before** CLI entry
selection and input binding:

1. canonical `source_path`;
2. canonical `workspace_root`, equal to the workspace from which the parity
   CLI is launched;
3. canonical, ordered caller `source_roots`, containing exactly
   `initializationOptions.source_roots` on the LSP side and the one-for-one
   ordered explicit `--source-root` values on the CLI side;
4. the per-request `entry_workflow` resolved by exact canonical-path lookup,
   including null for an unlisted source;
5. `validation_profile=SHARED_CALLABLE`;
6. normalized `lint_profile`, fixed to unchanged `run --dry-run`'s production
   default;
7. normalized `boundary_admission_profile=SHARED_CALLABLE`;
8. the provider-extern bundle loaded through the production loader;
9. the prompt-extern bundle loaded through the production loader;
10. the command-boundary bundle loaded through the production loader; and
11. the imported-workflow bundle loaded through the production loader.

Parity first requires exact equality of that tuple, including source-root
order, both admission profiles, the lint default and normalized loaded bundle values.
File-path spelling or the absence of an option is not accepted as a proxy for
bundle/default equality. The parity CLI must be launched from the same
workspace root as the LSP source and receive the same ordered explicit
`--source-root` flags and other explicit context flags. It is called a
**bare** dry-run only when all explicit options are absent; in that case both
caller `source_roots` tuples are empty and `_effective_source_roots`
identically uses the production-inferred entry root (which may be a
`defmodule` ancestor) and builtin stdlib. Changing the CLI working workspace,
implicitly adding the initialized workspace root to caller `source_roots`, or
adding/removing/reordering an explicit source root is a configuration
mismatch, not an editor discrepancy. A
mismatch fails the parity check before either side selects an entry or binds
workflow inputs.

After the compiler applies `with_diagnostic_metadata`, parity compares the
ordered diagnostic sequence, with each diagnostic represented by this ordered
structured tuple:

1. `code`;
2. `diagnostic_kind`;
3. `severity`;
4. `phase`;
5. `validation_pass`;
6. `authority_layer`;
7. canonical raw span path plus start and end, each position including line,
   column, and offset;
8. `form_path`; and
9. ordered structured expansion frames, each containing frame kind,
   macro/function name, `expansion_id` or null, canonical call span or null,
   and canonical definition span or null.

Rendered `message` and `notes` are intentionally excluded from parity. They
remain user-facing information, but wording is not compiler identity and
tests must not freeze it.

### Diagnostics translation and publication

- The translation consumes the raw `LispFrontendDiagnostic`, not the existing
  serialized diagnostic envelope: the serializer omits the span end required
  for an LSP range. The raw canonical start/end span maps to a range
  (1-based line/column → 0-based line/UTF-16 code unit, converted against the
  exact disk text for the accepted generation); `code` maps to the stable
  diagnostic code; severity maps onto LSP severities; and `source` is
  `"orc"`.
- `Diagnostic.data` preserves the structured compiler metadata needed for
  inspection: diagnostic kind, phase, validation pass, authority layer,
  canonical raw path and start/end coordinates (line, column, offset), form
  path, ordered notes, ordered structured expansion frames, and the entry's
  canonical `compile_entry_uri` plus `accepted_generation`. Notes are data,
  not fake locations.
- Only real, structured expansion-frame spans become
  `relatedInformation`: the call span and definition span are emitted in
  frame order when their paths are readable. The server does not derive
  related locations from note or message text.
- A diagnostic with a synthetic or unreadable span path is published on the
  triggering entry URI at the zero-width range `(0,0)→(0,0)`. Its original
  path and raw start/end coordinates remain in `Diagnostic.data`; the server
  neither invents a file URI nor drops the location evidence.
- Each compile entry owns a contribution map
  `target URI -> ordered diagnostics` and a monotonically increasing compile
  generation. A current language-error result atomically replaces that
  entry's whole contribution map from the exception diagnostics; a current
  successful result replaces it from the result's structured diagnostics
  (including fixed-production-profile warnings), which may be empty. The server
  republishes the union of old and new target URIs so removed contributions
  clear.
- Publication for a target URI aggregates contributions from all entries,
  deduplicates diagnostics by the structured parity tuple above, and uses a
  deterministic order. If parity-identical contributions differ only in
  excluded message/note wording, the entry with the lexicographically first
  canonical URI supplies the displayed representative. Recompiling or closing
  one entry cannot clear an equivalent contribution still owned by another
  entry.
- Only a result whose generation, complete trace-derived raw-byte source
  vector, and immutable configuration vector all satisfy the currentness
  contract above may replace contributions or a navigation snapshot. Results
  superseded by a newer entry generation, source digest/sentinel, or
  configuration-stale transition are discarded in full and never published.
  Publication is a current-only projection over those retained tuples. A
  newer saved/dependency generation, dirty buffer, invalidation, unavailable
  entry, server failure, configuration staleness, close, or unassociated state
  hides that owner's contribution and republishes its retained target URIs.
  A current success or language-error completion reveals its replacement
  contribution atomically.

### Navigation index

From each current successful Stage-3 result, the server builds only the span
lookup and catalog/scope views needed by the following closed matrix. It does
not reinterpret tokens, parse text, or broaden the compiler's symbol
categories. The one request that reads source text is completion, for the rows
that fit at the cursor
([Completion From The Last Good Compile](#completion-from-the-last-good-compile)).
The extern rows are the one place the server, not the index, reads a file:
at each definition or references request on an extern or command name it
reads the manifest it was initialized with to place the key:

| Request | Supported compiler shape | Result |
| --- | --- | --- |
| go-to-definition | non-null exact `authored_callee_span` of a direct local or imported `ProcedureCallExpr` | defining `defproc` span |
| go-to-definition | non-null exact `authored_callee_span` of a direct local or imported workflow `CallExpr` | defining `defworkflow` span |
| go-to-definition | exact authored head token of one final unexpanded `PromptApplicationExpr` uniquely joined by whole span and canonical identity to original syntax and the prompt catalog | defining `defprompt` span |
| go-to-definition | exact authored name token of one final unexpanded direct-retained `ProcRefLiteralExpr` in an authored non-generated, non-specialized procedure/workflow owner, uniquely joined by whole span and canonical identity to original syntax and the procedure catalog | defining `defproc` span |
| document symbols | `defmodule`, `defproc`, `defworkflow`, `defenum`, `defpath`, `defrecord`, `defunion`, `defschema` and `defprompt` definitions written directly in the requested document (a `defprompt` cross-checked against the module's own prompt catalog, not produced by a macro) | exactly those symbols and authored spans; a prompt's kind is `String` |
| completion | visible local/imported procedure names, visible local/imported workflow names, and form heads from the compiler registry; visible local/imported prompts (`PromptCatalog` names) and record, union, enum and path types (module definitions and the import scope's type bindings); the names the file's authored parameters and binders bind (`_binder_kinds`), with the `name: Type` lines of the file's typed names | exactly that set, deterministically ordered, after the rows that fit at the cursor ([Completion From The Last Good Compile](#completion-from-the-last-good-compile)) |
| semantic tokens (full) | the name of each unexpanded `defprompt` catalog entry; the head of each unexpanded `PromptApplicationExpr` held by a `provider-result`, a `request-input` question or a value position in any typed owner, specializations included; at each call of a prompt specialization, the head of the argument list holding the call's fill operands (calls with one prompt share one specialization, which retains one call's spans); an extern prompt `NameExpr` in `:prompt`; a `Prompt[T]` parameter of an unspecialized authored `defproc` and its free uses. Each joined by exact span to an original syntax list or identifier; a fact that does not join is skipped, not raised ([plan](../plans/2026-11-29-lsp-prompt-highlighting-plan.md)) | `macro` / `parameter` tokens with the custom `prompt` modifier, `declaration`+`definition` at a declaring name; `ContentModified` without a current snapshot, and `workspace/semanticTokens/refresh` (when the client supports it) after each compile that makes a document current. The other names: [Highlighting](#highlighting) |
| go-to-definition | the head of a prompt application wherever a prompt semantic token is produced (passed to a role or a `Prompt[T]` parameter, a `request-input` question, any spelling), its target from the `PromptApplicationExpr` or, at a call of a prompt specialization, from the bound prompts with the head resolved by the caller's `PromptCatalog` ([coverage plan](../plans/2026-11-29-lsp-go-to-definition-coverage-plan.md)) | defining `defprompt` span |
| go-to-definition | a compiler-kept `(type_name, span)` (parameters, results, prompt slots, record and union fields, `record`/`variant`/`:returns` in typed bodies, each `loop-state` seed field's type at its `(name Type value)` span) joined to its identifier, resolved by `linked_module_type_environment` to a type holding exactly one record, union, enum or path definition | that definition's span |
| go-to-definition | a free `NameExpr` (of a dotted access, its root part only, the columns split from the identifier's text) in the scope of an authored parameter (a `let-proc` local's own included) or of a `let*`, `list/map`, `list/map-effect`, `loop/recur` (body and `:on-exhausted`, specification §13; the `:state` form's binder is its `(fn (name) …)`), `match`, or named `parallel` branch binder, the scope taken from `expression_traversal.map_expr` and the binder joined by the form's span to its original binding name; a named branch result is in scope only in its pure join, not in a branch body or workspace; a `let-proc` capture is not covered | the binding name |
| go-to-definition | the module name and each `:only` name of an `import`, by `ImportDirective.module_name_span`/`only_spans` and the export surface | the module form; the exported procedure, workflow, prompt, type or macro definition (a macro's from the exporting module's `collect_macro_catalog`) |
| go-to-definition | each name of a module's `export`, by `ExportDirective.name_spans` (tooling-only, like the import spans) and the module's own export surface ([utility plan](../plans/2026-11-30-lsp-nvim-utility-plan.md), C1) | the exported procedure, workflow, prompt, type or macro definition |
| go-to-definition | a macro call's head: the identifier heading the original list at an `ExpansionFrame.call_span`, from the expansion stacks of the definitions and of the nodes of the unspecialized bodies; not one inside a `defmacro` or inside another frame's call span (a macro call's arguments). Covers the module's own macro, an imported one and a library form called as a macro (`review-revise-loop`), under any spelling the import allows; a `macro-call` link, so find-references lists its uses ([coverage plan](../plans/2026-11-29-lsp-go-to-definition-coverage-plan.md)) | the `defmacro` form at the frame's `definition_span` |
| go-to-definition | a field: each part after a dot of an original identifier whose `FieldAccessExpr` is in the rows or the walk of the body (one written as `:on-exhausted` or as a `record` field value has rows of its base only), its columns split from the identifier's own text and span, the type read from the row of the base (`TypedExpr.expression_types`) and then from each field type; a keyword of a `RecordExpr`, `UnionVariantExpr` or `LoopStateUpdateExpr` (`(loop-state :like s …)`; `:like` names no field) that has a row, joined by its value's exact span to the keyword written just before it. The type gives the fields: an authored record; the record the compiler makes for a `loop-state` seed (the `:state` binder's type), joined to the seed by the seed form's span, whose fields are the seed's; a `match` binder's `VariantCaseTypeRef`, only where the variant is written as `(NAME …)` in a `defunion` (not one built from a `:where` constraint); a `variant`'s union and variant name. A `record` or `variant` with no row (written as `:on-exhausted` or as another constructor's field value) is typed from the name written by `linked_module_type_environment(…).resolve_type`, the owner's type parameters in scope, and its keywords and variant name link as with a row; a name the environment refuses is skipped. The root part has the local-name link; a later part without a field link has none ([utility plan](../plans/2026-11-30-lsp-nvim-utility-plan.md), C3, fourth and fifth rounds) | the field's `(name Type)` list in an authored `defrecord` or in its variant in the `defunion`; the seed field's `(name Type value)` list |
| go-to-definition | a prompt fill keyword, joined by the fill value's exact span: of each `PromptApplicationExpr` fill, and at a call of a prompt specialization of the trailing fill operands, paired with the bound prompts' fills in order (C4) | the slot's `(name :kind …)` list in the `defprompt` |
| go-to-definition | a `BindProcBinding.keyword_span` of a `bind-proc` over a `proc-ref`; a keyword of a workflow `CallExpr` binding, joined by its value's span (C4) | the parameter's binding name in the callee's definition |
| go-to-definition | a `match` arm's variant name, with the union from the row of the subject; the variant name of a `UnionVariantExpr` with a row; the variant name of a `UnionVariantExpr` with no row, typed as in the field row; the member part of an `EnumMemberExpr` with a row, its enum found through the type environment's own entry under the row type's name (canonical for an imported enum), whose declaring module and name give the `defenum` (C5) | the variant's list in an authored `defunion`; the value in its `defenum` |
| go-to-definition | a provider or prompt extern token (also one passed to a `Provider` or `Prompt[T]` parameter, joined at each call through the call's list and the specialization's bindings) and the command a `command-result` binds (its step name, or with `:adapter` the adapter's name), each recorded with its kind and name in `NavigationIndex.extern_names`; not the name in `(uses-command …)` (no span kept) nor one inside a macro's arguments | the key in the provider, prompt or command manifest the server was initialized with, read by the server at the request: a key of the manifest's top-level object only (one scan that skips strings and tracks nesting), the last of duplicates; `null` without the manifest or the key. A manifest is part of the frozen configuration, so an edited one latches the restart-required state ([Immutable initialization configuration](#immutable-initialization-configuration)) |
| find-references | the link under the cursor (the innermost), or a definition whose own name is under the cursor: `NavigationIndex.own_names` maps each definition span to its name (an authored symbol's selection, a `defprompt` or module name, a field, slot or variant list's first identifier, a variant's field and a `loop-state` seed field, an enum value, a binder itself, a `defmacro` name) (slice B) | the definition is read from the requesting document's index; the answer is every link with that definition span in the index of each open document with a current snapshot (each through the same `_current_navigation` gate, one cached index per open document), without duplicates, in path and source order, the definition's name first when `includeDeclaration` is true; an open document without a current snapshot adds nothing; an empty list, never null, when there is nothing to list: no current snapshot of the requesting document, or no definition under the cursor (a built-in form or type). Some Neovim builds raise on a null answer to this request. A use in a file that is not open is not listed |
| find-references | an extern or command name (the extern row above) | every token in the `extern_names` of each open document's index naming the same kind and name, in path and source order, the manifest key first when `includeDeclaration` is true and the manifest has it; empty when a token cannot be placed in its accepted text |
| hover | the head of a list headed by a public registered form, a keyword whose nearest enclosing list headed by an identifier is a registered form's (or, under a list headed by a name the author chose, the next such form's nested keyword), a compiler-kept written type naming built-in types; read from the original syntax of each module, not inside a `defmacro` or a macro call's arguments, and not at a link's reference or a definition's own name (H4); the root `workflow-lisp`, the header keywords, each directive's head and `import`'s `:as` and `:only`, from the syntax module's tooling-only `header_tokens`; a built-in symbol written as the value of a keyword on an allowlist (`relpath` after `:kind` of `defpath`) | the form's, keyword's or type's text from `form_registry.FORM_TEXT` and `BUILTIN_TYPE_TEXT` ([Hover](#hover)); a library form called as a macro (`review-revise-loop`) shows this text at its head, its `defmacro` name and its `:only` and `export` names, through the hover target of its `defmacro` |
| hover | a `macro-call` link, a `defmacro` name, an `:only` or `export` macro name, the macro not a library form (a standard-library macro such as `with-phase` included) | `**macro** name · file:line` and the `defmacro` form as written, as any authored form (the block limits apply); no line about the call, since the typechecker keeps no row at a macro call's span nor on an expansion's nodes |
| any other node, identifier, definition kind, built-in form head, keyword or type (other than its hover), erased/expanded/generated-owner/specialized-owner `proc-ref`, or position | unsupported | null / no item |

For target-2.39 procedure contracts, procedure-completion detail distinguishes
an authored restriction/absence from the compiler-derived inferred summary,
and marks unresolved generic dependencies incomplete. It must not label a
permitted ceiling as the procedure's actual effect set. This uses the existing
compiled typed owner and completion response; no new hover request or
span-to-type service is introduced. Form completion follows the versioned
source-admission registry, including private/compatibility-form exclusions.

Every definition edge is one immutable five-field row:

```text
(reference_kind, reference_span, canonical_target, target_kind, definition_span)
```

`reference_kind` keeps procedure calls, workflow calls, prompt applications,
and proc-refs distinct. The reference span is the exact authored token; the
canonical target and definition span come only from the compiler result.
Prompt and proc-ref projection require exactly one matching original-syntax
list of the expected kind at the same whole span and exactly one matching
compiler-catalog definition. Missing, duplicate, kind-mismatched,
identity-mismatched, span-mismatched, generated, or conflicting facts fail the
whole navigation index. No best-effort row, whole-form fallback, source-text
parse, or server-side name resolution is allowed.

A definition is a place in `.orc` source: built-in forms, operators, their
keywords and the built-in types are implemented by the compiler, so they have
hover (their registry text) and no definition, while a library form written as
a standard-library `defmacro` (`review-revise-loop`) goes to it like any other
macro and keeps its registry text in hover.

The coverage rows (prompt references beyond L5, type names, local names,
imports; [plan](../plans/2026-11-29-lsp-go-to-definition-coverage-plan.md))
are lenient instead: a fact that does not join is skipped, a token given two
different targets gets none, and a token an exact row already links keeps that
row. They still parse no text and resolve no name in the server: each target
comes from a compiler fact (a resolved prompt, the module's type environment,
the compiler's scope traversal, the export surface).

Every new L5 row enters through the same current-success definition preflight
as direct calls. It therefore remains null for unavailable, unreadable, dirty,
compile-pending, dependency-invalidated, language-failed, server-failed,
superseded, closed, unassociated, configuration-stale, source-stale,
source/configuration-stale, clean-idle, malformed, internally inconsistent,
or navigation-index-failed state. The exact L5 rows give a macro head no
row, because the retained expansion facts do not prove a
canonical/module-qualified own-definition identity; the lenient `macro-call`
coverage row covers it, from the expansion frame's `definition_span`.
Macro-consumed, erased, expanded, generated-owner,
and specialized-owner proc-refs likewise remain null. Existing direct
procedure/workflow behavior is unchanged, and WCC-reconstructed/generated
calls remain excluded.

The metadata seam is exact:

- add optional provenance metadata
  `authored_callee_span: SourceSpan | None = None` to `CallExpr` and
  `ProcedureCallExpr`;
- the existing direct authored constructors in
  `orchestrator/workflow_lisp/expressions.py` set it from the exact authored
  callee `SyntaxDatum`: the list-head datum for a procedure call and the
  explicit callee datum of a `(call ...)` workflow call. They set it only when
  that datum's provenance is unambiguously authored;
- specialization, expression traversal, and every copy/replace path preserve
  the value unchanged, including `None`; they never synthesize provenance;
- WCC-to-frontend reconstruction in
  `orchestrator/workflow_lisp/wcc/defunctionalize.py`, and every
  generated/expanded/ambiguous call construction, sets `None` rather than
  copying a whole-form or generated span;
- before execution normalization erases direct calls, the compiler retains
  immutable `AuthoredDirectCall` facts on `Stage3CompileResult`, carrying
  the owner kind/name, callee kind/canonical name, and exact authored callee
  span. Only non-generated, non-specialized, unexpanded authored owners
  and unexpanded call occurrences contribute these facts. The LSP projects
  them through the same namespace lookup, duplicate/conflict checks and
  current-success preflight, and checks
  that the final owner is still eligible. Prompt applications and proc-refs
  continue to require their supported final retained AST shapes; and
- the LSP indexes only a non-null `authored_callee_span`. A null value, a
  cursor elsewhere in the whole-form span, or any unsupported call shape
  returns null.

Imported stdlib procedures/workflows obey the same two direct-call rules
because stdlib modules are ordinary members of the compiled module graph.
"Direct" means the authored call-head expression, not a same-spelled string
in an argument, binding, field, comment, or another part of the call form.
The LSP neither parses the head nor approximates it with the whole-form span.
- Completion does no nominal-type filtering and requires no nominal taxonomy.
  Visibility and compiler-registry membership are the only filters, consistent
  with Principle 29 ("Types Are Opt-In Constraints, Not Mandatory
  Taxonomies"). V1 also does no inferred structural filtering; adding such
  filtering requires its own evidence and design.
- **Freshness contract:** navigation is available only while the requested
  document is clean, the relevant entry's latest requested generation has
  completed successfully, the retained snapshot belongs to that exact
  generation, every recomputed SHA-256/sentinel source revision equals its
  accepted vector, and the immutable configuration remains live. Dirty,
  compile-pending,
  dependency-invalidated, language-failed, server-failed, superseded, closed,
  configuration-stale, or unassociated documents return null/no items. A last
  good snapshot is never served as stale navigation. Completion is the one
  exception
  ([Completion From The Last Good Compile](#completion-from-the-last-good-compile));
  definition, hover, references, document symbols and semantic tokens have
  none.

### Hover

**Status: designed 2026-11-29; H1 and H2 built 2026-11-29; H3 (keywords) built with C2 to C5 of the [utility plan](../plans/2026-11-30-lsp-nvim-utility-plan.md) and H4 (built-in forms, their keywords and built-in types) as its second round** (owner request "implement hover";
Neovim's `K` sends `textDocument/hover`). Slices, tasks and measurements are
in the [plan](../plans/2026-11-29-lsp-hover-plan.md); the
[capability matrix](../capability_status_matrix.md) says what is served. This
section replaces [L6a](#l6a-exact-authored-symbol-and-callable-hover).

Hover is one more view of the navigation index. It is built from the same
current successful compile through the same `_current_navigation` preflight,
and every answer joins a compiler fact to the reader's syntax by exact span.
The server parses no text, resolves no name and infers no type. Its rows are
lenient, like the coverage rows: a fact that does not join gives no answer
and never fails the index.

**What it shows.** The cursor must be inside an identifier of the reader's
original syntax; the answer's `range` is that token.

| Under the cursor | Hover shows | Slice |
| --- | --- | --- |
| a prompt reference (every head that gets a prompt token) | the `defprompt` header as written (the accepted text from the declaration's start to its template), the first lines of the decoded template text, file and line | H1 |
| a procedure or workflow call head, `(proc-ref name)`, and the name in its own `defproc` or `defworkflow` (any definition's own name: what a reference to it shows) | the compiler-rendered parameters, result and effects: the text completion shows, from the same renderer. At a call of a specialization (a role, a wrapper): the procedure it was made from, then this call's result type and inferred effects, read from the specialization the call names. A generated name is never shown | H1 |
| a type name where go-to-definition answers | the definition form as written | H1 |
| a use of a parameter or local name | the line that binds it; with H2 also `name: Type` | H1, H2 |
| an `:only` name; a module path in `import` | what the exported definition shows above; `module M` and its file | H1 |
| a dotted access (`plan.steps`) | `plan.steps: List[String]` and `plan: Plan` | H2 |
| the head of a form or call | the type of the whole form | H2 |
| a binding name (`let*`, parameter, `list/map`, `loop/recur`, `match`) | its type, when all its uses have one type | H2 |
| a provider or prompt extern name | the provider template or the prompt file it is bound to | H2 |
| a command name of `command-result` (the step name, or the name after `:adapter`) | `**command** name` and the command manifest's `stable_command` for it | utility plan, fourth round |
| a fill keyword (`:task`), a slot's own name | the slot's name, kind and type as declared (`task :text`), and its line | H3 (C4) |
| a `bind-proc` or `call` keyword (`:who`) | the parameter's type lines (those of its binding name, when every use has one type) and its binding line | H3 (C4) |
| a field after a dot, a `record` keyword, a field's declaration | `Plan.steps: Type` as the `defrecord` writes it, and the field's line | C3 |
| a variant's field or a `loop-state` seed field after a dot, as a `variant` or `loop-state :like` keyword, or where declared | `Union.VARIANT.field: Type`; `name: Type` as the seed writes it; and the field's line | utility plan, fourth round |
| a variant or enum member and its declaration | `Union.MEMBER` and the member's line | C5 |
| the head of a built-in form | after the form's type, when it has one: the form's syntax line, one sentence of what it does and one line per keyword it takes, from `FORM_TEXT` in the form registry | H4 |
| a built-in form's keyword (`:max`), a slot's kind (`:text` inside `:fills`) | the keyword's line and the form it belongs to | H4 |
| a built-in type written as a type (`String`, `List[String]`, `Prompt[T]`) | one line per built-in type name it holds, from `BUILTIN_TYPE_TEXT`; a prelude path type (`Path.state-root`) from its `PRELUDE_PATH_TYPES` definition (`under`, `must_exist`). A link whose definition is a prelude span (`<prelude:…>`) is never made: there is no file to go to | H4; utility plan, sixth round (L3) |
| a `:forall` type parameter: each identifier of a generic `defproc` or `defunion` (original syntax) whose type-name parts name one of its `:forall` names, unless the token has a link, is a definition's own name or holds a dot (a field access) | `**type parameter** S · owner`, with the parameter's `:where` clauses as written; inside a written type, after that type's built-in lines | utility plan, sixth round (L2) |
| the module header and directives: the root `workflow-lisp`, `:language`, `:target-dsl`, the `defmodule`, `import` and `export` heads, `:as`, `:only` | the form's or keyword's text, as above; the reader keeps their spans as the syntax module's tooling-only `header_tokens` | utility plan, fifth round |
| a built-in symbol as a keyword's value: `relpath` after `:kind` in `defpath` (an allowlist; an author's name after a keyword gets no keyword text) | that keyword's text | utility plan, fifth round |
| a type in a `loop-state` seed field (`Doc` in `(outline Doc first)`); a keyword or variant name of a `record` or `variant` with no typechecker row | what a type name, a field or a member shows elsewhere | utility plan, fifth round |
| a macro call's head (its `macro-call` link), a `defmacro`'s own name, an `:only` or `export` macro name, the macro not a library form | `**macro** name · file:line` and the `defmacro` form as written | coverage plan, 2026-12-03 |
| the same places for a library form called as a macro (`review-revise-loop`) | the form registry's text, as at a built-in head | coverage plan, 2026-12-03 |
| anything inside a `defmacro` or a macro call's arguments, a name inside `List[A B]`, a literal | nothing | not built |

In H1 the target of a definition link decides the answer: a `defprompt`
declaration, a procedure or workflow definition, a module, or any other span
(its lines of the accepted text). Hover does not repeat diagnostics: the
editor shows them, and a file that fails to compile has no snapshot (below).

**Expression types (H2).** The compiler records one row `(node, type, mark)`
at the one point every sub-expression's typecheck returns through (`recurse`
in `typecheck_dispatch._typecheck`), for a node with an empty expansion
stack. `mark` is the count of rows recorded when that node's typecheck
began, so a row holds exactly the rows between its mark and itself.
`typecheck_expression` returns the rows of its run on the typed body
(`TypedExpr.expression_types`), a tooling-only field beside
`binding_environment`: out of equality, hash, `repr`, build JSON and semantic
identity. A typecheck that fails or is abandoned returns no body, so no rows.
Recording is not optional: the command line and the server run one code path
(the parity rule of this document). The frozen-digest invariant
(`scripts/invariants/inv.sh`, base against tip, byte-identical outside new
fixture files) is the gate that no program identity or compile outcome moved.

A type is shown only for the text the compiler typed:

1. Only the tables of authored owners are read (not specialized, not
   expanded: the rule of the local-name links). A generic body shows `T`,
   never one caller's type; the caller's own table types the call site.
2. A row answers only when its node's span is an original list or identifier,
   and a name answers only under the name its node carries: the root `plan`
   of the token `plan.steps` is shown as `plan: Plan`, never as the token's
   type.
3. A lowered form reuses its span for the nodes it makes (`list/map-effect`:
   eight types at one span). The row that holds all the others at that span
   answers; when none does (the node was typed twice with different results)
   or two owners disagree, no type is shown.
4. A node made by a macro expansion has no row, so text inside an expansion
   has no type.

As built (2026-11-29), three refinements keep these rules from showing a
wrong fact: a name node at a list's span is one the compiler made for the
form (inside `list/map` a call is lowered to a generated argument name at the
call's span), so it labels nothing; a type whose rendering holds a generated
name is not shown, except a `loop/recur` state record, which is shown as
its fields (`{round: Int, notes: String}`, each field type rendered like any
other type line, so an imported one reads `common::DocPath`); a `done`, a
`continue` and a loop body form whose type is the loop-control type show what
they hand the loop: `loop result R`, `next state {…}`, or `loop result R, or
next state {…}` only when a `continue` of that loop (not of a nested one) is
in the form, since the type carries a state even where only `done` can be
reached (utility plan, sixth round, L1). A binding name answers with the type its name has at every
use (the local-name links reversed); a `let*` name with no such type (no use)
answers with its value's line, read from the original `(NAME VALUE)` list, since
the compiled `let*` keeps no span for a name (sixth round, L4). An extern name
answers with its binding.
`recurse` is not the only typing path: record and variant field values and
two other forms in `typecheck_dispatch`, and the operands `provider-result`
types itself, call the typecheck directly and record nothing, so a field
access written as a `record` field value shows only its root's type (the
plan's known gap). Recording there too is a second recording point, which
this design does not take.

Rejected: types of `let*` bindings kept on the binding form (names only, and
one change per binding form instead of one recording point); typechecking
again on request (a second compile path); reading types off signatures in the
server (a second type checker, which
[Compiler Artifact Compatibility](#compiler-artifact-compatibility) forbids).

**Without a compile, and with nothing to say.** A document with no current
snapshot (unsaved changes, a compile in flight, saved text that does not
compile, no compile at all) gets a one-line hover that says which, and for
unsaved changes that saving refreshes it; it carries no range and no stale
fact. Neovim prints "No information available" for `null` and for an error
alike, which would not tell an author to save. With a current snapshot and
no fact under the cursor the answer is `null`. The reason line costs noise in
an editor that hovers on mouse rest.

**Format and limits.** `contents` is Markdown: when types are known, a
`text` block of `name: Type` lines; one line `**kind** name · file:line`; then
one block of what is there (`lisp` for authored text, with common indentation
removed; `text` for decoded prompt text and compiler-rendered signatures).
Everything authored sits in a fenced block or a code span whose delimiter is
longer than any backtick run inside it, so nothing is escaped and prompt text
is never read as Markdown. A block holds at most 12 lines and 800 characters;
what is cut is replaced by a last line `… (+N lines)`. A line is cut at a
column only when it alone passes 800 characters (one long template line); it
then ends in `…`. Otherwise the hover float wraps. A client that asks for plain text gets the
same Markdown.

### Highlighting

**Status: designed 2026-11-30; the lexical layer (S1), names (S2) and
members, fields and macros (S3, without the text passed to a macro call)
built 2026-11-30** (owner request: colour the
whole language, not only prompts). Slices, tasks, measurements and the owner's
editor lines are in the
[plan](../plans/2026-11-30-lsp-whole-language-highlighting-plan.md); setup in
the [setup guide](../workflow_lisp_language_server_setup.md#highlighting).

An `.orc` file is coloured by two layers, each with its own kind of fact.

| | Lexical layer | Semantic layer |
| --- | --- | --- |
| Knows | a token's spelling, whether it heads a list, the compiler's form registry | what a name is: the compiler's facts of the current compile |
| Colours | comments, strings, escapes, placeholders, numbers, booleans, keyword operands, registered form heads by kind, two spelling conventions | names: definitions, calls, types, parameters, local names, externs, modules, prompts, members, fields, macros |
| Present | always, at once, in a file that does not parse and in unsaved text | after a compile of saved text succeeds; kept by the editor, moved with the text, while the buffer is edited |
| Delivered | a Vim syntax file in this repository, generated | `textDocument/semanticTokens/full` |

The semantic layer sends no token for anything the lexical layer owns, so a
form head, a literal or a keyword has one colour in every state of the file.
Where both speak about one token (a type name, a binder spelled like a form
head) the semantic token is drawn over the lexical colour.

**Lexical layer.** One generated file, `editors/nvim/syntax/orc.vim`, for the
filetype `orc`. `orchestrator/lsp/vim_syntax.py` renders it from
`form_registry` (`python -m orchestrator.lsp.vim_syntax` prints it); a test
fails when the committed file differs from the rendering by one byte, so a
form added to the registry cannot be missing from the file. It is not package
data and the server does not read it. Rules:

| Group | Matches | Default link |
| --- | --- | --- |
| `orcDefine` | a head of registry kind `top_level_definition` (`defworkflow`, `defrecord`, `import`, …) | `Define` |
| `orcSpecial` | a head of kind `core_special` without the `pure_expression_core` tag (`let*`, `if`, `match`, `bind-proc`, `parallel`, `watch`, `with-lead`, `with-observer`, `expose`, …) | `Statement` |
| `orcBuiltin` | a head of kind `core_special` with that tag (`list/take`, `=`, `string/concat`, …) | `Function` |
| `orcEffect` | a head of kind `core_effect` (`provider-result`, `command-result`, `request-input`, `agent`, `run-ref`, `list/map-effect`, the two live-provider forms) | `Exception` |
| `orcMacro` | a head of kind `stdlib_extension` (`review-revise-loop`) | `Macro` |
| `orcKeyword` | a keyword atom (`:who`, `:fills`, `:text`) | `PreProc` (out of the effect colour's family) |
| `orcString`, `orcEscape`, `orcPlaceholder` | a string to its closing quote or the end of the line; the reader's four escapes; `{name}` inside a string, not after `{` | `String`, `SpecialChar`, `Special` |
| `orcNumber`, `orcBoolean`, `orcComment` | as the reader reads them | `Number`, `Boolean`, `Comment` |
| `orcParen` | `(` and `)`; `(` leads to the head groups | none: the normal text colour |
| `orcType`, `orcConstant` | by spelling only: an atom that starts with a capital letter (with its brackets, `List[String]`); an atom of two or more capitals, digits and `_` | `Type`, `Constant` |

A head is a registered name directly after `(` and before a delimiter, matched as a `contained` keyword that only the `(` rule's `nextgroup` reaches (the syntax's `iskeyword` is the atom characters), so a head costs one table lookup:
`:max` and an argument named `max` are not heads. Every rule is line-local.
The reader refuses a string that holds a line break, so an unclosed quote
costs one line and an unbalanced parenthesis costs nothing. The two spelling
rows are guesses and are named so; every other row is the reader's or the
registry's own classification. Not coloured: retired heads (the compiler's
diagnostic says so), compiler-private heads (`__…__`, `phase-target`), `->`,
and any name the registry does not hold.

**Semantic layer.** One more view of the navigation index, built with it and
kept with it for the snapshot (the per-snapshot cache that comes with
hover). The legend is append-only, so the prompt rows keep their numbers:
types `macro`,
`parameter`, `function`, `type`, `variable`, `namespace`, `enumMember`,
`property` (the last two appended by S3);
modifiers `declaration`, `definition`, `prompt`, `effect`,
`readonly`. `effect` is custom, like `prompt`; a client that does not know a
modifier ignores it.

| Name | Token | Fact |
| --- | --- | --- |
| a `defproc` or `defworkflow` name; a `defrecord`, `defunion`, `defenum`, `defpath` or `defschema` name; a `defmodule` name | `function`; `type`; `namespace`; each with `declaration`, `definition` | the document symbol's name span |
| a procedure or workflow call head, the name in `(proc-ref name)` | `function`; with `effect` when the procedure the call names (at a role call, its specialization; at a `let-proc` local's call, the local's generated procedure, joined by the call's exact span) has a non-empty inferred effect set, or is generic and some specialization of it in the program has one | the definition link; the callee's `transitive_effect_summary`; the specializations' `base_name` |
| a `let*` name bound to a `bind-proc` or `proc-ref` value (a role) and its uses | `function`, `declaration`+`definition` at the binder | the binding's value node |
| a written type (signature, field, `->`, `:returns`, constructor, slot, `loop-state` seed field) | `type` | the compiler-kept `(type name, span)` of the type links, without their one-definition filter |
| a parameter and its uses; a `let*`, `list/map`, `list/map-effect`, `loop/recur`, `match`, or named `parallel` branch binder and its uses in the pure join | `parameter`; `variable`; `declaration`+`definition` at the binder | the binders and scope traversal of the local-name links |
| a provider or prompt extern name | `variable` with `readonly` | the extern rows hover reads |
| a module path in `import`; an `:only` name or an `export` name | `namespace`; the type of what it names | the import and export links and the kind of their target |
| prompts | unchanged | the prompt tokens |
| a variant or enum member where declared, in a `match` arm, in `variant`, and a whole `Enum.MEMBER` token | `enumMember`; `declaration`+`definition` where declared | the members' declaration spans hover reads; the `member-name` links, placed on the identifier that ends where the link ends |
| a record field, a variant's field, a `loop-state` seed field or a prompt slot name where declared | `property`, `declaration`+`definition` | the field, variant, seed and slot declaration spans |
| a `defmacro` name; a macro call head | `macro` with `declaration`+`definition`; `macro` | each module's macro catalog; each expansion frame's call span and macro name, unless the head is a registered form the lexical layer colours (`review-revise-loop`) |

A dotted access (`plan.steps`) is one reader token and gets its root's token.
`readonly` marks an extern and nothing else: every binding is immutable, so
on a local it would say nothing.

Placement. A token is sent only for an identifier of the reader's original
syntax whose exact span a compiler fact carries and whose text is the name
that fact carries; nothing is found by searching text. An identifier of the
original syntax is an item of a list the reader read, or a module name, an
`import` module path, an `:only` name or an `export` name, whose spans the
syntax layer keeps on the directive; none lies inside a `defmacro` form, except that form's name. Facts are read from
authored owners only and from nodes with an empty expansion stack, and a
record's or union's field types only from a definition whose original form
is its own `defrecord` or `defunion`. So:

- a specialization's body, which repeats the generic body's spans with one
  caller's meaning, gives no token; the generic body is coloured as written,
  and a call site takes only the callee's effect set from its specialization
  (a call in the generic body: from any specialization of its callee);
- a node a macro expansion made carries the template's spans and a stack, so
  a `defmacro` template and the text passed to a macro call get no semantic
  token (the lexical layer colours them); the call head is the one token an
  expansion gives, read from the frame's call span;
- a node the compiler made at a list's span (a lowered form, an inlined body
  at its call site) names no identifier and gives no token.

Sources are read in a fixed order (prompts, declaring names, call heads,
roles and their uses, types, other binders and uses, externs, imports and
exports, members and fields, macros) and
the first to name an identifier decides; when one source gives one identifier
two answers it gets none. A role call is a call head, so it is `function` with
`effect`, not the plain `function` of a role's other uses. An `:only` or
`export` name
takes only the token type of what it names: a prompt there is `macro` without
`prompt`, so the prompt rows are those of the prompt view. Rows are lenient like the coverage rows: a fact that does not join is
skipped and never fails the index.

Without a current snapshot the answer stays `ContentModified` and the refresh
after each compile stays as for prompts, so the lexical layer is what a
broken or never-compiled file shows, and the names of the last good compile
stay where the editor has them. `range` and `delta` are not served.

Cost: the view is built once per snapshot, with the index; a request then
encodes one UTF-16 range per token. A prototype of the first semantic slice
over the present index took 11 ms for `ask_roles.orc` (47 tokens) and 50 ms
for a 210-line entry with three modules (168 tokens), unoptimised, beside
index builds of 19 and 123 ms.

Editor defaults. A standard type is coloured by any theme. Two meanings have
no standard type, so the syntax file also links, as defaults a user can
override, `@lsp.typemod.function.effect.orc` to `orcEffect` (a role call
looks like `provider-result`) and `@lsp.typemod.variable.readonly.orc` to
`Constant`. In an editor without the file an effectful call is a `function`
and an extern a `variable`. No default is set for `macro`: prompts carry that
type too, and a default link also applies over a group a user cleared with
`nvim_set_hl(0, name, {})`, so it would change a prompt style already set. A
macro call therefore has the theme's macro colour, as a prompt has without a
prompt style; the setup guide gives the lines that separate them.

Rejected:

- *A tree-sitter grammar.* It recovers from errors better than line rules,
  but it is a second parser written by hand, and it needs a compiled parser
  and query files installed in the editor. The line rules lose little: the
  reader's lexical grammar is line-local.
- *Lexical tokens computed by the server from the reader, with no compile.*
  It needs no editor file and cannot drift. But the reader stops at the first
  error, so a broken file needs a second, tolerant tokenizer in the server
  (the parallel parser [Compiler Artifact Compatibility](#compiler-artifact-compatibility)
  forbids); a full response replaces every mark the editor holds, so an
  answer for unsaved text either drops the semantic colours on each edit or
  is `ContentModified` and adds nothing; and it arrives after a round trip
  where the syntax file is immediate.
- *Sending the lexical classes as semantic tokens too* (`keyword`, `string`,
  `number`). They would vanish and return with each compile; it is the route
  for an editor without the file and is not built.
- *Colouring text passed to a macro call from the expanded nodes.* One
  argument can be expanded into two places with two meanings. It needs its
  own measurement and is the one part of S3 not built.

[L6c](#l6c-standalone-textmate-grammar) stays accepted and unselected: it is
the route for an editor that reads TextMate grammars. This section reverses
one of its judgements for the Vim file: the file is generated from the form
registry, and the byte-for-byte test is the synchronization contract L6c
avoided.

### Deferred capabilities and their frontend prerequisites

Each item below is a frontend change with its own blast radius; none is part
of this design's implementation scope, and each needs its own design
treatment (amendment to this document or a follow-on) plus a roadmap slot.
Stage 8 must not add interfaces, partial implementations, preparatory
refactors, configuration placeholders, or ordering decisions for any of them:

- **P1 — diagnostic accumulation.** Teach the shared typecheck raise helpers
  and the validation-pipeline continuation policy to collect multiple
  diagnostics per pass before failing.
- **P2 — reader error recovery.** Partial-AST production from malformed
  buffers (synchronize on list boundaries). Required before any
  mid-keystroke analysis is meaningful.
- **P3 — span→type sidecar.** Optional collection of per-subexpression
  `TypeRef`s during typecheck dispatch, keyed by span/form path, to power
  hover. The [hover design](#hover) selects a narrowed form of it (rows
  returned on each typed body, read for authored owners only) as its second
  slice; nothing wider is selected.
- **P4 — source overlay.** An optional path→text provider threaded through
  module resolution and the reader so unsaved editor buffers can shadow disk
  content; unlocks `didChange` checking.
- **P5 — compile caching/incrementality.** Module-level reuse across
  compiles.

The list records ownership boundaries only. It is not a priority order and
does not authorize successor work.

The `authored_callee_span` addition is optional metadata-only v1 work, not
P1-P5: a non-null value records an already-authored syntax location while
`None` records that the compiler cannot prove that provenance. It changes no
language judgment, type, effect, lowering, persistence, or runtime semantics.
Likewise, extracting the read-only production build core and adding
exact-byte source/config trace metadata does not authorize any P1-P5 behavior.

## Contracts And Interfaces

- **New:** `orchestrator/lsp/` package with a `python -m orchestrator.lsp`
  stdio entry point; `lsp` extras group in `pyproject.toml` (pygls); the
  exact compile-request normalization/parity seam; the raw-diagnostic
  translation contract; per-entry contribution/generation bookkeeping;
  exactly one immutable canonical workspace root plus the exact immutable
  compiler-owned builtin-stdlib dependency root; compiler-populated
  `SourceReadTrace`/`SourceReadRecord` metadata, trace-derived canonical
  dependency closures/revision vectors, and reverse invalidation; the
  separate immutable configuration trace/configuration-stale state; the closed
  navigation matrix; and a documented `initializationOptions` schema that
  excludes lint/lowering overrides and cannot configure the builtin root.
- **Reader/module/compiler metadata change:** thread an optional
  `SourceReadTrace` explicitly through `compile_stage3_entrypoint`, every
  Stage-3 source-loading helper, `resolve_module_graph`, and
  `read_sexpr_file`. The reader performs one raw-byte read per invocation,
  hashes the unchanged bytes, strictly decodes them for exact editor
  comparison, applies the fixed legacy universal-newline projection, and
  parses only that derived parser view. This is observation metadata only; it
  changes no AST, span, diagnostic, or other parser judgment and adds no
  Stage-1 or module-global path.
- **Shared build change:** extract one read-only in-memory compile/select/
  reattach core from the existing production build pipeline; make the
  in-memory source-map payload authoritative across Core AST, executable,
  runtime-plan, and semantic-IR attachment. The persistent CLI/dashboard
  wrapper and the LSP/imported-manifest loader call that same core; only the
  persistent wrapper calls `_emit`.
- **Frontend metadata change:** add
  `authored_callee_span: SourceSpan | None = None` to `CallExpr` and
  `ProcedureCallExpr`, populate it only from an unambiguous direct-authored
  callee syntax datum, preserve it through all specialization/traversal/copy
  paths, and leave WCC/generated/expanded/ambiguous reconstruction as `None`.
- **Unchanged behavior:** no language semantics, parser judgments, typecheck,
  effect, lowering, runtime, provider, CLI request, bundle-selection,
  fingerprint, or imported-loader behavior changes. Imported bundles remain
  v1-supported. The default runtime dependency set remains unchanged.
- **Spec deltas required at implementation time:** an implementation note
  under frontend specification §76.1 (the tooling now exists and consumes the
  named surfaces); capability matrix row; no `specs/` contract changes — the
  server executes nothing and owns no run state.

## Dependencies And Sequencing

- **Feasibility: resolved for the v1 capability set.** Structured diagnostics
  retain raw full spans and expansion frames; the no-execute full Stage-3
  entry point, callable catalogs, compiler form registry, and import scopes
  are existing seams. V1 requires only the reviewed shared-build extraction,
  explicit exact-byte reader/module/compiler trace metadata, single-root
  enforcement, and optional authored-callee provenance; it changes no
  language or runtime semantics.
- **F1 — compile tier: positively proven.** Direct
  `compile_stage3_entrypoint` compilation succeeds for all four probed
  zero-workflow stdlib modules (`std/context.orc`, `std/drain.orc`,
  `std/phase.orc`, and `std/resource.orc`). V1 therefore performs the same
  full Stage-3 compile for a library-only clean open/save with
  `entry_workflow=null`; it never imports Stage 1 or triggers a fallback.
- **F2 — CLI parity: contract fixed.** The exact pre-entry normalized
  compile-request tuple and post-`with_diagnostic_metadata` diagnostic tuple
  are specified above. Implementation must prove both-direction equality
  against the production dry-run CLI seam; comparing codes alone is
  insufficient. Initialization has exactly one canonical workspace root; the
  parity CLI runs from it, and the LSP passes the same ordered explicit
  `--source-root` and context flags. The workspace/root declaration never
  enters caller `source_roots` implicitly, and the LSP has no v1
  lint/lowering override with which to diverge from the two production
  defaults.
- **F3 — latency: accepted.** The representative serialized clean full
  Stage-3 compile measured **1.87 seconds**. V1 accepts that save-driven cost
  and does not introduce Stage 1, two-phase publishing, P5 caching, or a
  provisional fast path.
- **Roadmap sequencing:** completed as Stage 8, the final stage of the
  procedure-first roadmap execution sequence (2026-07-13 amendments;
  renumbered from Stage 7 when provider live binding was inserted ahead of
  it). V1 touches the production build boundary and expression
  metadata narrowly; it does not change executor, typecheck, effect, lowering,
  or runtime behavior. The prerequisites P1–P5 are explicitly outside
  Stage 8's scope: they touch reader/typecheck/module-resolution surfaces,
  and each requires its own design treatment and a further roadmap
  amendment.
- Future syntax-highlighting grammar and editor client packaging decisions
  remain independent of the implemented server.

## Invariants And Failure Modes

Invariants that must hold after implementation:

1. **No parallel frontend.** The server contains no parser, typechecker,
   linter, or validator logic; every language judgment originates from a
   compiler entry-point result (§76.1). Outside the compiler's metadata-only
   exact-byte read trace, the server owns only coordinate conversion,
   preflight raw-byte hashing, and equality checks. Completion's forward scan
   of the editor text before the cursor
   ([Completion From The Last Good Compile](#completion-from-the-last-good-compile))
   makes no language judgment: it chooses which rows of the index to offer
   first, and a row offered wrongly is refused by the next compile.
2. **Compiles are strictly serialized** within the server process as the v1
   scheduling contract. Each receives a fresh MR-4 compiler session and goes
   through the shared read-only build core and its single full Stage-3 entry
   point. Stage 1 is never imported or invoked.
3. **Published diagnostics derive only from structured
   `LispFrontendDiagnostic` objects** — never from parsing rendered log
   strings. Raw start/end spans, not the lossy serialized envelope, drive LSP
   ranges.
4. **Contribution ownership and visible currentness are exact.** Each entry replaces
   only its own contribution map, target publication aggregates all entries,
   and no result superseded by an entry generation, raw-byte source revision,
   or configuration-stale transition may publish diagnostics or navigation.
   Retained tuples remain internal ownership evidence, but only clean,
   terminal, generation-matched owners enter the visible aggregate.
5. **Source currentness is compiler-read, content-addressed, and
   fail-closed.** Every successful snapshot's canonical closure and exact
   SHA-256 vector derive only from its internally consistent
   `SourceReadTrace`. Each reader invocation hashes unchanged `raw_bytes` and
   parses the fixed universal-newline `parser_text` derived from the same one
   read; exact disk/editor equality uses the intervening
   `raw_decoded_text`. A repeated-path digest mismatch rejects the generation.
   Pre-accept and pre-navigation recomputation of workspace and builtin-stdlib
   trace members is mandatory; the frozen canonical builtin-root identity is
   also rechecked. Reverse invalidation schedules known importers, and unknown
   ownership invalidates every open entry. Pre-hoc probes, timestamps, and
   watchers are never snapshot authority.
6. **Initialization configuration is immutable.** The production-loaded
   context, recursive imported source/config closure, and canonical
   `_builtin_stdlib_source_root()` identity have one server-lifetime vector.
   Any mismatch latches `configuration_stale`, invalidates all entries, blocks
   compile/navigation, and requires restart.
7. **Navigation derives only from the current successful entry generation,
   current trace-derived source revision vector, live configuration, exact
   compiler-owned non-null `authored_callee_span`, and closed symbol matrix.**
   Dirty,
   pending, dependency-invalidated, failed, stale, or unsupported requests
   return null/no items; there is no heuristic position patching or
   nominal-type filtering. Completion is the one request that also answers
   from a document's last good compile
   ([Completion From The Last Good Compile](#completion-from-the-last-good-compile)).
8. **Editor compile policy is fixed.** V1 uses
   `validation_profile=SHARED_CALLABLE` and the unchanged dry-run CLI's
   production-default normalized lint profile and
   `boundary_admission_profile=SHARED_CALLABLE`;
   `initializationOptions` cannot override them. Initialization yields exactly
   one immutable canonical `workspace_root`; every client entry and explicit
   source root is contained by it; and every trace-read `.orc` path is under
   either it or the exact immutable compiler-owned builtin stdlib root.
   Neither workspace/root declarations nor that builtin root enter caller
   `source_roots`; that tuple contains exactly the ordered explicit
   `initializationOptions.source_roots`.
9. **Build semantics have one owner.** LSP and recursive imported analysis use
   the shared typed core: normalized request, entry selection, typed compile
   result/catalogs, imported bindings and source/configuration traces. Executable
   persistence checks the closed program through its ordinary build owner.
10. **The LSP never writes to the workspace.** Read-only typed analysis neither
    emits flat payloads nor creates `.orchestrate/build`; persistent executable
    publication belongs to the checked closed-program build.
11. **Stdout contains protocol frames only.** Logs, rendered compiler output,
   prints, and tracebacks cannot share the stdio transport stream.
12. **Absence of the `lsp` extra changes nothing** for any other orchestrator
   surface; the runtime dependency set of a default install is unchanged.
13. **Progress is transport-local observability.** Only a client advertising
    `window.workDoneProgress=true` receives a create request and balanced
    begin/end frames. One logical serialized compile-pump busy interval owns
    one token even across coalescing or supersession; client cancellation ends
    presentation only, and every local terminal path settles without changing
    compiler or driver authority.

Failure behavior:

- Zero or multiple distinct initialization roots, an uncontained explicit
  source root, or an uncontained entry URI → reject before compilation/state
  creation. A later workspace-folder change latches restart-required
  `configuration_stale`.
- A path discovered by the compiler trace outside both the workspace root and
  exact compiler-owned builtin stdlib root, or two different digests for
  repeated reads of one canonical path → reject the generation in full,
  publish no result from it, and reschedule only when current
  source/config/root eligibility permits.
- Malformed/broken clean source → the pipeline's (typically single)
  diagnostic atomically replaces that entry's contribution and navigation
  returns null.
- Dirty buffer → no compile; retained clean-generation contributions become
  invisible immediately, their old targets receive empty/current aggregate
  publication as needed, and navigation returns null until a new clean
  generation succeeds.
- Compile pending → retained prior contributions stay hidden; navigation
  returns null and only the current entry generation/source/config vector may
  replace and reveal the contribution.
- Source SHA-256/sentinel revision → every known affected importer is
  invalidated before scheduling; old contributions remain retained but hidden,
  and no affected navigation remains current.
- Unknown closure ownership → every open entry is invalidated and every
  readable/eligible open entry is recompiled rather than leaving a possibly
  dependent snapshot fresh.
- Missing/unreadable dependency → its importers are still invalidated and
  scheduled even though the dependency cannot start its own compile.
- Initialization-context or recursive imported-closure change → all entries
  are invalidated, compile/navigation remain blocked, and the latched
  restart-required notice is emitted; byte reversion does not hot-reload.
- Server-internal exception during compile → `window/logMessage` error;
  existing diagnostic contributions untouched; navigation returns null; no
  synthetic language diagnostic.
- Synthetic/unreadable diagnostic path → triggering entry URI at zero-width
  `(0,0)` with the original path/raw coordinates preserved in
  `Diagnostic.data`.
- Workspace-contained entry outside all explicit source roots → compiled with
  the production-inferred entry root from `_infer_entry_source_root` plus the
  exact compiler-owned builtin stdlib root (same behavior as the CLI on a
  standalone file).
- Editor kill / crash → no residue: no workspace writes, no external state.

## Security, Operations, And Performance

- The server reads workspace files and executes nothing: no provider
  invocations, no network, no run-state creation. It grants no authority the
  editor user does not already have.
- Cost model: one whole-closure compile per affected open entry, serialized
  and debounced. A dependency save may therefore enqueue multiple entry
  compiles. Every acceptance and navigation request also hashes the complete
  relevant raw-byte source/config closure. The representative 1.87-second
  clean full-Stage-3 measurement is accepted for v1. No Stage-1 fast path,
  two-phase publishing, or P5 work is authorized.
- pygls is confined to the `lsp` extra; CI for the package runs only where
  the extra is installed.

## Evidence And Implementation Boundaries

- The translation layer (raw-span coordinates, severity/code/data mapping,
  structured-frame related information, synthetic/unreadable-path fallback,
  and multi-entry contribution aggregation) is pure and unit-testable against
  synthesized diagnostics.
- Integration evidence drives the real server over stdio against fixture
  `.orc` workspaces, including at least one fixture that imports real stdlib
  modules — no fixture-only shortcut around module-graph resolution.
- Tests assert the complete parity tuple, LSP ranges/data, counts, URIs,
  contribution ownership, and generations — never rendered message or note
  phrasing (repo rule: behavioral/contract assertions that survive wording
  revisions).
- The CLI-parity check proves equality of the normalized pre-entry compile
  request first, then equality of the post-`with_diagnostic_metadata`
  structured diagnostic tuple. Codes-only parity is not sufficient evidence.
- Shared-core evidence compares normalized typed requests, selected entries,
  compile catalogs, imported bindings and exact source/configuration traces.
  Pre-floor imported analysis refuses without publishing callables. Filesystem before/after
  checks prove zero writes; no flat-bundle/source-map parity is required.
- Freshness evidence mutates raw bytes without LSP notifications and proves
  that the accepted vector hashes the exact `raw_bytes` whose strictly decoded
  text produced the parsed universal-newline view under `SourceReadTrace`,
  and that mandatory post-compile and pre-navigation digest checks, not
  pre-hoc hashes, timestamps, or watchers, drive invalidation.

## Compatibility And Migration

- Additive at the language/runtime boundary. Existing workflow meaning,
  frontend judgments, CLI results, typecheck/effect/lowering behavior, and
  runtime behavior do not change. The production build prefix is extracted
  read-only, compiler file reads gain metadata-only exact-byte tracing, and
  call nodes gain optional provenance metadata. Reader compatibility tests
  require ASTs, spans, and diagnostics to remain identical to the current
  universal-newline reader for both CRLF and bare-CR inputs; no YAML surface
  is involved.
- The server's capability documentation states the v1 limitations explicitly
  (clean-open/save-driven full compile, typically one diagnostic per compile,
  1.87-second representative latency, one canonical workspace root, fixed
  production-default lint/lowering, compiler-read raw-byte freshness checks,
  immutable initialization context/root requiring restart on drift,
  reverse-dependency recompiles, null navigation while
  dirty/pending/dependency-invalidated/configuration-stale/failed, and the
  closed symbol matrix) so editor users' expectations match the pipeline's
  semantics.

## L0 Reliability And Diagnostic Actionability Amendment

**Amendment status:** implemented 2026-07-26. The design was accepted after
ordered independent review: `L0_DESIGN_SPEC_APPROVED`, then
`L0_DESIGN_QUALITY_APPROVED`. The implementation and watcher-disabled
real-stdio gate are recorded in the L0 implementation plan.

This bounded post-v1 amendment corrects four reliability/presentation defects.
It does not add a language feature, source overlay, incremental compiler,
parallel analyzer, runtime debugger, or new diagnostic authority.

### One-Probe Save Observation

`didSave` obtains exactly one authoritative `DiskSourceSnapshot` through
`probe_disk_source`. One pure state transition consumes that same snapshot:

- when its revision differs from the saved entry's retained disk revision, it
  delegates to
  `observe_file_revision` only; that existing observer owns the saved entry,
  trustworthy importers, unknown-closure conservative invalidation,
  diagnostic-target ownership, pending-generation cancellation, and scheduling;
- when the revision is unchanged, it delegates to `save_entry` only so the
  existing one local save generation still occurs.

Revision equality is tested first and includes equal missing or unreadable
sentinels. Thus an unchanged sentinel takes the local-save branch; a transition
to, from, or between different sentinels takes the observer branch. The two
branches are mutually exclusive.

The server must not call `observe_disk_path` from `didSave`, because that owner
performs a second probe. A changed save must not then call `save_entry`; doing
both would advance the saved entry twice. A dirty or unavailable saved source
may be unable to schedule itself, but its changed revision/sentinel still
invalidates every affected importer through the existing observer rules.
Watcher delivery remains an eager optimization, not correctness authority.

### Intentional Initialization Failures

Production initialization loading remains owned by the existing compile-driver
initializer. The LSP boundary catches only `LispFrontendCompileError` from that
loading and translates it to JSON-RPC invalid params (`-32602`) with:

- the fixed-shape human message
  `Workflow Lisp initialization failed (<N> compiler diagnostics); see data`;
  and
- closed structured `data={"diagnostics":[...]}` preserving the compiler
  exception's diagnostic tuple order, with exactly one `{"code":..., "path":...}`
  row per diagnostic. `path` is the canonical path when canonicalization is
  available, otherwise the retained raw path.

No text-document diagnostic is synthesized because initialization has no
accepted document generation. `OSError`, `RuntimeError`, `UnicodeDecodeError`,
permission failures, and other unstructured exceptions are not reclassified as
client mistakes and continue through the existing internal/server-failure path.

### Visible Notes And Expansion Roles

`DiagnosticContribution.message`, parity identity, aggregation key,
representative selection, and structured `data` remain byte-for-byte semantic
authority. LSP presentation derives a visible message by appending the
compiler's ordered `data["notes"]` to the unchanged raw contribution message.
Tests bind order and sentinel containment rather than the complete human prose.

Every expansion-related-information row retains closed structured fields for:

- frame role: `macro` or `helper`;
- location role: `call` or `definition`;
- authored frame name; and
- nullable compiler-owned expansion ID.

The LSP label is a deterministic view of those fields. It does not parse prose,
change the diagnostic span, or mint a new identity.

### Content-Keyed Pure-Projection Source Cache

The untraced pure-projection module-export cache must not key by source path
alone. Its cache key is the canonical source path plus a digest of the exact
raw bytes to be parsed, and the cached parser consumes those same bytes. A
same-path content change therefore cannot reuse the earlier export result;
unchanged bytes may. The compiler-traced path continues to bypass this cache so
`SourceReadTrace` remains the authoritative single-read owner.

This is a local reentrancy correction, not compile caching/incrementality P5 and
not the substrate track's broader MR-4 session-state refactor.

### L0 Acceptance Boundary

Acceptance requires both-direction tests for changed/unchanged saves,
dirty/unavailable dependencies, unknown closures, diagnostic-target ownership,
active-ticket cancellation, exactly one `didSave` probe, structured and
unstructured initialization failures (including missing-manifest and
malformed-manifest positive cases plus an unstructured negative control),
diagnostic aggregation and visible notes/roles, changed/unchanged cached
source content, traced-read bypass, and one watcher-disabled real-stdio
importer save.
Eager `didOpen` reverse
observation, unsaved-buffer analysis, multi-diagnostic recovery, full
`form_path` rendering, and runtime debugging remain excluded.

The accepted boundary is implemented. L1 authored symbols and callable
signatures and L2 recovery-safe static completion are also implemented and
retain this L0 reliability boundary.

## Accepted L1 Authored Symbols And Callable Signatures Amendment

**Amendment status:** implemented after independent specification review
`L1_DESIGN_SPEC_APPROVED`, independent quality review
`L1_DESIGN_QUALITY_APPROVED`, the reviewed five-task implementation plan, and
its repository-real stdio/status closure. The implementation does not change
the v1/L0 freshness or compiler-authority bounds above.

L1 extends only the successful-snapshot navigation index. It does not add a
parser, source-text classifier, partial AST, hover surface, reference graph,
rename operation, type-directed completion, or new freshness authority.

### Compiler-Owned Authored Symbol Projection

The compiler owns one closed original-syntax projection over each
`ResolvedModuleSource.syntax_module`. The projection emits immutable rows with
exactly:

```text
(kind, name, definition_span, selection_span, source_ordinal)
```

The admitted `kind` values are `module`, `procedure`, `workflow`, `enum`,
`path`, `record`, `union`, `schema` and `prompt` (a `defprompt` cross-checked
against the module's own prompt catalog; LSP kind `String`) (`authored_symbols.py`; the former
`resource` and `transition` kinds went with their removed forms). The
projection uses only compiler-retained original syntax and compiler-owned
syntax/definition helpers. It does not read source text, ask the LSP to parse
or classify a form, or inspect expanded syntax as authored provenance.

For every directly authored original-syntax row, the compiler must find exactly
one matching definition in the successful compiled module:

- `module` matches the compiled module identity;
- `procedure` and `workflow` match their separate compiler catalogs; and
- `enum`, `path`, `record`, `union` and `schema`
  match their corresponding compiled semantic definition collections; and
- `prompt` matches a declaration of the module's own prompt catalog, not an
  imported one and not one a macro produced.

A missing, multiply matching, kind-mismatched, name-mismatched, or
span-ambiguous direct row fails index construction. There is no whole-form,
same-spelled-name, or expanded-node fallback. Conversely, a compiled definition
introduced only by expansion or generation has no direct original-syntax row
and is deliberately excluded; its absence is not an index error. Specialized
procedures/workflows and compiler-generated local procedures remain excluded
by their existing compiler markers. The compiler projection may add the
minimal metadata needed to retain an exact authored definition-name token, but
the LSP may not reconstruct that token from text.

Each document symbol uses:

- `range = definition_span`, the complete authored definition form; and
- `selectionRange = selection_span`, the exact authored name token.

This applies uniformly to all nine admitted kinds. A missing or invalid
selection span omits no individual best-effort answer: it fails the index
closed. Symbols are returned in `(definition_span.start.offset,
source_ordinal)` order. Their protocol presentation is fixed:

| Internal kind | LSP `SymbolKind` |
| --- | --- |
| `module` | `Module` |
| `procedure` | `Function` |
| `workflow` | `Function` |
| `enum` | `Enum` |
| `path` | `Class` |
| `record` | `Struct` |
| `union` | `Enum` |
| `schema` | `Interface` |
| `prompt` | `String` |

This table is presentation, not a nominal subtype hierarchy. What
go-to-definition covers is the [navigation index](#navigation-index) table
(type names, local names, fields, variant and enum members among its rows);
it does not cover schemas or standard operators. An extern or
command name goes to its manifest key (the extern row of the same table).
Existing exact direct procedure/workflow call-head definition behavior
is unchanged.

### Namespace-Preserving Completion Rows

Completion rows have three distinct internal kinds: `procedure`, `workflow`,
and `form`. A procedure and workflow with the same visible label are two
completion items, not one merged callable. A form with the same label is also a
separate form item. The rows added since rank after them, in the order
`prompt`, `record`, `union`, `enum`, `path`, `local`; the completion row of
the [navigation index](#navigation-index) says where they come from, and
[Completion From The Last Good Compile](#completion-from-the-last-good-compile)
specifies the rows that fit at the cursor.

Callable labels come only from:

- directly authored local procedure/workflow definitions; and
- the exact keys in the current module's corresponding
  `ModuleImportScope.procedure_bindings` or
  `ModuleImportScope.workflow_bindings`.

Thus compiler-admitted `alias.member`, `module/member`, and `:only`
unqualified spellings are preserved exactly. The LSP must not derive a visible
label by stripping a canonical catalog key, invent an alias, or union the two
callable namespaces. Each callable row retains its compiler canonical target
solely for signature lookup and deterministic ordering. Form labels remain the
exact registered form heads, with the form head itself as their canonical
target. The complete list is sorted by:

```text
(label, kind_rank, canonical_target)
```

where `kind_rank` is `procedure`, then `workflow`, then `form`.

For definition origins 2.35–2.38, completion detail is a deterministic view
of existing compiler signatures:

```text
procedure (<name>: <render_type_ref>, ...) -> <render_type_ref> effects <render_effect_set>
workflow (<name>: <render_type_ref>, ...) -> <render_type_ref>
form
```

Zero parameters render as `()`. Procedure details use
`ProcedureSignature.params`, `ProcedureSignature.return_type_ref`, and
`ProcedureSignature.declared_effects`, rendered only through
`render_type_ref` and `render_effect_set`. They do not use direct or transitive
inferred effect summaries for those origins. At 2.39, use the authored
restriction and inferred-summary distinction specified above, including
incomplete generic dependencies, through the same detail renderer.
Workflow details use only
`WorkflowSignature.params` and `WorkflowSignature.return_type_ref`; L1 does not
infer or display workflow effects. Form rows have no invented signature.
Procedure and workflow protocol kinds remain `CompletionItemKind.Function`;
form remains `CompletionItemKind.Keyword`. The distinct internal kind and
detail preserve same-label namespace identity without assigning a misleading
protocol category.

### Freshness, Failure, And Deferred Work

The existing successful-snapshot preflight remains the sole availability
authority. A current successful snapshot returns the complete L1 list with
`isIncomplete=false`. Dirty, pending, dependency-invalidated,
language-failed, server-failed, superseded, closed, configuration-stale,
source/configuration-stale, or unassociated documents retain the implemented
v1 null/empty behavior; no last-good symbol or callable row is served as
current. Index-construction failure also returns null/empty through the
existing internal-failure boundary.

L2 alone owns recovery-safe incomplete completion. L1 does not expose form-head
completion for failed or dirty documents and does not change definition or
document-symbol freshness. P1-P5, nominal filtering, rename, signature
inference, snippets, and callable insertion rewriting remain deferred. Hover
and references are not part of L1; they are built on it ([Hover](#hover), the
find-references row of the [navigation index](#navigation-index)).

### L1 Design Verification And Implementation Surface

Acceptance requires both-direction evidence for:

- every directly authored document-symbol kind, exact full/selection spans,
  protocol mappings, and cross-kind source order;
- exclusion of expansion-only/generated definitions, specialized callables,
  generated local procedures, and ambiguous or mismatched projection rows;
- a failing cross-check for every missing, duplicate, kind, name, and exact-span
  mismatch, with no LSP text-parsing fallback;
- distinct same-label procedure/workflow/form rows;
- local labels and every compiler-admitted qualified, canonical-module, and
  `:only` import-scope key, with exact deterministic ordering;
- zero-, one-, and multiple-parameter procedure/workflow details, nested
  resolved types, empty/nonempty declared procedure effects at definition
  origins 2.35–2.38 with inferred/transitive effects excluded from those details;
  distinct authored-restriction/inferred-summary presentation and incomplete
  generic dependencies at 2.39;
- unchanged current-success, dirty, pending, invalidated, failed, stale,
  closed, and unassociated response behavior; and
- one repository-real stdio LSP check in addition to compiler-projection,
  navigation, server, and integration tests.

The likely carrier and implementation owners are the compiler definition or a
small compiler-owned authored-symbol projection module,
`orchestrator/lsp/navigation.py`, and `orchestrator/lsp/server.py`. Owning
evidence belongs in compiler definition/projection tests,
`tests/test_workflow_lisp_lsp_navigation.py`,
`tests/test_workflow_lisp_lsp_integration.py`,
`tests/test_workflow_lisp_lsp_stdio.py`, and
`tests/test_workflow_lisp_lsp_e2e.py`. That evidence is implemented under the
reviewed L1 plan.

## Implemented L2 Recovery-Safe Static Completion Amendment

**Amendment status:** implemented after independent specification review
`L2_DESIGN_SPEC_APPROVED` and independent quality review
`L2_DESIGN_QUALITY_APPROVED`, the ordered
`L2_PLAN_SPEC_APPROVED` / `L2_PLAN_QUALITY_APPROVED` plan gate, four reviewed
implementation commits through `10e3ccc3`, and ordered final reviews
`L2_FINAL_SPEC_APPROVED` then `L2_FINAL_QUALITY_APPROVED`.

L2 adds one recovery-only completion source without weakening compiler,
snapshot, or freshness authority. The server captures a **process-frozen form
registry** exactly once after production initialization has succeeded:

```text
static_form_heads = tuple(registered_form_heads(target_dsl_version=None))
```

The capture must already be unique and lexicographically ordered. Each head is
projected once to the existing immutable form completion shape
`(label=head, kind=form, canonical_target=head, detail=form)`. The frozen tuple
is retained for the server lifetime and is shared by both full completion
construction and recovery completion. A request must not call the registry
again, parse source text, derive a target version, or augment the tuple from a
last-good navigation index. Capturing with no target is deliberate: an
eligible recovery state has no accepted source-derived target authority, and
the existing full L1 form list is likewise target-neutral. A future
target-aware recovery surface requires a new immutable initialization
contract; L2 does not guess.

### Closed Three-Way Selector

Every completion request first performs the existing immutable-configuration
preflight. Configuration drift latches `configuration_stale` and selects the
empty branch. With live configuration, the request classifies exactly one
associated open entry into `full`, `static-incomplete`, or `empty`:

| Entry state after preflight | Selection | Rationale |
| --- | --- | --- |
| clean, current successful snapshot, and successful navigation-index construction | `full` | Return the complete L1 callable-plus-form union with `isIncomplete=false`. |
| dirty with the normal idle/no-pending shape | `static-incomplete` | The editor has no current compiled callable authority. |
| clean with exactly the current generation pending, including dependency invalidation or supersession | `static-incomplete` | A current compile may later replace this provisional list. |
| clean current `language_error` or `server_error`, with no accepted success snapshot or pending generation | `static-incomplete` | Recovery forms remain useful, but failed output supplies no callable authority. |
| configuration-stale, unavailable/unreadable, closed, unassociated, clean-idle, malformed/internally inconsistent, or current-success index failure | `empty` | Fail closed; do not reinterpret an impossible state or conceal an index defect with fallback data. |

The classifier validates the complete admitted state shape, not only one
status field. In particular, an absent or non-current pending generation,
an accepted snapshot in a recovery row, an unknown status value, or any
contradictory buffer/compile combination selects `empty`. A late result cannot
change the classification unless the existing single-writer coordinator first
accepts it into current state.

For a document with no successful compile since it was opened, the
`static-incomplete` response contains exactly the process-frozen form rows, in
lexicographic label order, with `CompletionItemKind.Keyword`, `detail="form"`,
`sortText=head`, and `isIncomplete=true`. For a document with one, it is that
compile's rows ([Completion From The Last Good Compile](#completion-from-the-last-good-compile)). The `empty` response
retains the current closed shape `items=()` and `isIncomplete=false`.

### Authority And Non-Goals

Full completion continues through the existing source/configuration
currentness checks and successful compiler-derived navigation index. Recovery
completion for a document with no successful compile since it was opened is
only a frozen compiler-registry view; for a document with one it is that
compile's rows
([Completion From The Last Good Compile](#completion-from-the-last-good-compile)).
Neither claims that a row is valid at the cursor, in the current target
version, or in the unfinished buffer. Definition and document-symbol requests
keep their existing null behavior outside a current successful snapshot.

L2 does not add a parser, partial AST, overlay compile, saved-source compile
trigger, cursor/prefix/type filtering, target inference, general compile cache, diagnostic recovery, hover, rename,
formatting, or any P1–P5 prerequisite. It does not change compile scheduling,
generation acceptance, diagnostic ownership, configuration restart rules, or
the one-root model. The rows that fit at the cursor are not part of L2; they
are specified with the last good compile.

### L2 Acceptance Boundary

Implementation evidence proves both directions:

- the frozen tuple is captured only after successful initialization, is used
  by both full and recovery rows, and is unaffected by later registry mutation;
- dirty-idle, current-pending (including invalidated/superseded),
  language-error, and server-error open entries with no last good compile
  return the exact frozen form rows with `isIncomplete=true`;
- a current successful entry still returns the complete namespace-preserving
  L1 union with `isIncomplete=false`;
- configuration-stale, unavailable, closed, unassociated, clean-idle,
  malformed, missing/non-current pending, and navigation-index-failed states
  return the exact empty response;
- recovery rows of a document with no last good compile contain no
  procedure/workflow labels or signature details. As L2 shipped, this held
  even when an earlier accepted snapshot existed; the owner's ruling of
  [Completion From The Last Good Compile](#completion-from-the-last-good-compile)
  replaced that part, and such a document now gets that snapshot's rows; and
- one repository-real stdio check demonstrates static recovery followed by a
  successful full completion replacement without changing definition or
  document-symbol freshness.

The direct implementation owners are `orchestrator/lsp/state.py`,
`orchestrator/lsp/compile_driver.py`, `orchestrator/lsp/navigation.py`, and
`orchestrator/lsp/server.py`, with focused evidence in the corresponding LSP
state, driver, navigation, integration, stdio, and end-to-end test modules.

## Completion From The Last Good Compile

**Authority:** the owner's ruling of 2026-11-30, recorded with the question
and the answer in the
[utility plan](../plans/2026-11-30-lsp-nvim-utility-plan.md)'s ledger: a
stale name offered by completion is harmless, because a wrong one gets a
diagnostic at the next save. It changes completion only.

**Last good compile.** The server keeps, per open document, the newest
snapshot that was its current successful compile (`_remember_last_good`,
beside `_token_snapshots` and `_navigation_cache`, after every transition)
and the index built from it once. It forgets a document when it is no longer
open, so a reopened document starts with none. The state machine,
`navigation_snapshot` and the three-way selector are unchanged: where the
selector gives `static-incomplete` (dirty, current-pending, language or
server error), completion answers the remembered compile's rows with
`isIncomplete=true`, and the frozen form rows only without one; the remembered
compile is the one held when the request arrives, before the request drains
queued compiles. `empty` stays empty. Definition, hover, references, document
symbols and semantic tokens are unchanged.

**What fits at the cursor.** Completion is the one request that reads source
text: the open document's editor text before the cursor, scanned forward once
with the reader's lexical rules, forgiving where the reader refuses (a string
ends at its quote or its line, `;` runs to the line's end, an unmatched `)` is
dropped, `[...]` keeps a type atom whole). Nothing fits inside a string or a
comment. The index holds, per file, the rows of each context
(`NavigationIndex.completion_contexts_by_path`):

| Typed before the cursor | Rows | From |
| --- | --- | --- |
| `name.` or `name.part` | the fields of the record type a parameter called `name` declares, used or not, and of each record type recorded for a `NameExpr` called `name` in the file's authored owners; after an enum's name, its values | the parameters' written types; `TypedExpr.expression_types`, `RecordTypeRef.field_types`; the enum definitions in scope |
| an open list headed by a prompt | its slots as keywords | `PromptCatalog` |
| `(call WORKFLOW …` | the workflow's inputs as keywords | its `WorkflowSignature` |
| `(bind-proc (proc-ref PROC) …` | the procedure's parameters as keywords | its `ProcedureSignature` |
| an open list headed by a registered form | the form's keywords | `form_registry.FORM_TEXT` |

Keywords already written in the list are left out, whether bare
(`:task "t"`) or heading a closed child list (`(:fills …)`,
`(:language …)`). A procedure or role call
takes positional arguments (`keyword_argument_invalid`), so it gets no
keyword rows. These rows come first (their `sortText` starts with a space),
then the document's rows. `.`, `:` and `(` are trigger characters. A guess
that does not fit offers a name that the next save refuses, nothing worse.

**Limits.** Local names are per file, not per scope; the upgrade is scope
ranges from the compiler's traversal. A binder without a written type (a
`let*`, map, loop or `match` binder) gets its field rows from a typed use of
the name, so one that the last good compile never uses offers no fields; a
parameter offers its declared type's fields whether used or not.

## Accepted L6 Utility Design Amendment

**Amendment status:** accepted design at commit
`e7de48e2710dddefbf14717575973b4ce41b5a06`, tree
`0a2bb399c10b4242c314f9fcc924cf89f6a6b9b6`, with accepted design SHA-256
`3c52e3d0fb9c5683eae80ae3d81aae7d6e75bef71ef72c7daf19e6da1ecee338`
after ordered `L6_DESIGN_SPEC_APPROVED` then
`L6_DESIGN_QUALITY_APPROVED`. The initial proposal was commit
`848cee55b15a14189a54fd497ebbe24b37cba71d`; the exact binding and resolved
findings are recorded in the
[L6 design review](../../artifacts/review/workflow-lisp-language-server-l6-design-review.md).

**Current state.** L6a and L6b were never selected; the built
[Hover](#hover) and the find-references row of the
[navigation index](#navigation-index) replace them and differ from the text
below, which is kept as the record of the accepted design and does not
describe the server. L6c stays accepted and unselected.

Acceptance does not change the implemented L0-L5 status or authorize L6
implementation: no implementation is selected. The
[L6 utility component plan](../plans/2026-07-31-workflow-lisp-language-server-l6-utility-component-plan.md)
is accepted at `df2b468c284585d7de3740e791df0eb427283148`, tree
`f86be7c721a4fcd992c1572b88fdd2ebc94961b8`, after ordered
`L6_PLAN_SPEC_APPROVED` then `L6_PLAN_QUALITY_APPROVED`; see the
[plan review](../../artifacts/review/workflow-lisp-language-server-l6-plan-review.md).
It selects nothing. Explicit owner activation must name the exact
independently selected L6 unit or units before implementation begins.

L6 is three independently selectable utility units over already-retained
compiler or navigation facts:

- **L6a:** current-success signature and declared-header hover at exact L1
  authored definition-name tokens plus signature hover at exact already-shipped
  L5 procedure/workflow/proc-ref reference tokens (replaced by
  [Hover](#hover), 2026-11-29; kept below as the record of the accepted
  design);
- **L6b:** `textDocument/references` as the exact reverse of the existing L5
  five-field definition-link rows (replaced by the find-references row of the
  [navigation index](#navigation-index), 2026-11-30: every link of the index,
  anchored also at a definition's own name; kept below as the record of the
  accepted design); and
- **L6c:** one standalone repository TextMate JSON grammar for `.orc` files.

The units do not depend on one another. Dropping or deferring L6c changes
nothing about L6a/L6b, and selecting either server unit does not select the
other. L6 does not reopen the completed L0-L5 roadmap, does not select or
accelerate P1-P5, and does not add a compiler/frontend, runtime, diagnostic,
prompt, provider, or CLI behavior change.

### Common L6a/L6b Authority And Availability

Both server units reuse `WorkflowLispLanguageServer._current_navigation` and
the existing `LspCompileDriver.snapshot_if_current` preflight. The only
admissible authority is one current successful snapshot whose source and
configuration vectors pass the mandatory live-disk checks and whose complete
navigation index builds successfully. Neither request reads or parses source
text, resolves a spelling, invokes another compile, consults a last-good
snapshot, or merges snapshots from multiple entries.

The request is **closure-local**: it queries only the successful linked
Stage-3 result associated with the requested open entry. Another open entry's
snapshot is neither a fallback nor an additional workspace-wide occurrence
source. This preserves the existing one-entry ownership and freshness model;
workspace-wide reference aggregation would require a separate ownership and
deduplication design.

Unavailable/unreadable, dirty, compile-pending, dependency-invalidated,
language-failed, server-failed, superseded, closed, unassociated,
configuration-stale, source-stale, source/configuration-stale, clean-idle,
malformed/internally inconsistent, or navigation-index-failed states return
protocol `null`. A preflight transition may schedule the existing recompile,
but the triggering request still returns `null`. Unsupported positions,
missing accepted text, invalid UTF-16 coordinate conversion, an incomplete or
ambiguous projection, and a location whose exact accepted text is unavailable
also return `null`; no partial response is emitted and no language diagnostic
is invented. These silent-null cases are capability absence under the
existing navigation contract, not new compiler refusal paths under Principle
28.

### L6a Exact Authored-Symbol And Callable Hover

Replaced by [Hover](#hover) (2026-11-29) and not to be built: it predates
prompts as values and the coverage rows, answers nothing for a prompt, a type
or a local name, and returns plain text. L6b and L6c are unaffected.

L6a implements `textDocument/hover` and advertises the corresponding server
capability only when that unit is selected and shipped. It is deliberately
narrower than arbitrary type-at-cursor. It admits exactly two anchor sources:

1. the exact `selection_span` of one of the ten L1
   `AuthoredSymbolProjectionRow` kinds; and
2. the exact `reference_span` of an already-shipped L5
   `procedure-call`, `workflow-call`, or `proc-ref` row.

The second source reuses the implemented L5 index as retained occurrence
metadata; it does not select or depend on L6b's new reverse-reference query.
L6a does not hover a prompt-application reference, parameter, local binding,
field, variant, type use, call argument, arbitrary expression, completion
row, generated name, macro head, or same-spelled source token. Supporting
arbitrary expression types still requires P3's compiler-retained span-to-type
sidecar; L6a neither approximates nor partially implements P3.

Each admitted hover fact is one immutable row:

```text
(anchor_kind, anchor_span, target_kind, canonical_target, definition_span, presentation)
```

For a definition anchor, `anchor_kind="definition"`, `anchor_span` is the L1
row's non-empty authored `selection_span`, `target_kind` is its L1 symbol kind,
and the remaining identity fields come from the exactly cross-checked compiled
definition or catalog fact. For a callable reference anchor, `anchor_kind` is
the unchanged L5 `reference_kind`; the next four fields are the existing
`DefinitionLink` fields, and `presentation` is derived by joining
`(target_kind, canonical_target)` to exactly one compiler signature.
`procedure-call` and `proc-ref` require a `ProcedureSignature`;
`workflow-call` requires a `WorkflowSignature`. A missing, duplicate,
kind-mismatched, target-mismatched, or definition-span-mismatched join fails
the complete navigation index.

The occurrence key is the canonical anchor path plus start/end offsets.
Byte-identical duplicates may collapse. Two different rows at one occurrence,
overlapping admitted anchors that make one cursor ambiguous, or disagreement
between any row and its compiled definition/catalog fact fails the complete
navigation index. There is no whole-definition-span, whole-call-span,
same-name, or source-text fallback.

The closed presentation table is:

| L1 symbol kind | Required retained fact | Plain-text `presentation` |
| --- | --- | --- |
| `module` | the already cross-checked compiled module identity | `module <name>` |
| `procedure` | exactly one matching local `ProcedureSignature` | the existing versioned L1 procedure completion detail, including compiler-rendered parameter/return types and the definition-origin effect presentation |
| `workflow` | exactly one matching local `WorkflowSignature` | the existing L1 workflow completion detail, including compiler-rendered parameter/return types |
| `enum` | the already cross-checked `EnumDef` header | `enum <name>` |
| `path` | the already cross-checked `PathDef` header | `path <name>` |
| `record` | the already cross-checked `RecordDef` header | `record <name>` |
| `union` | the already cross-checked `UnionDef` header | `union <name>` |
| `schema` | the already cross-checked `SchemaDef` header | `schema <name>` |
| `resource` | exactly one matching `ResourceDef` | `resource <name>: <state_type_name>` |
| `transition` | exactly one matching `TransitionDef` | `transition <name> (<request_type_name>) -> <result_type_name>` |

Procedure/workflow presentation must call the same pure L1 detail renderer as
completion; it may not copy or fork that renderer. Types use only
`render_type_ref`, and procedure effects follow the same definition-origin
rules as L1: declared effects for 2.35–2.38, restriction versus inference for
2.39. Resource and transition type names are
the retained declared names; the server does not resolve, narrow, or infer a
different type. The other header rows identify an authored declared kind and
name only. They do not expand enum values, path policy, record/schema fields,
union variants, resource backing, transition writes, or proof context.
Every admitted L5 callable anchor uses that same renderer and therefore shows
the canonical target's signature regardless of whether the authored token is
local, alias-qualified, canonical-module-qualified, or admitted through
`:only`. Prompt-application rows have no L1 callable signature and remain
null rather than receiving a prompt-specific presentation.

The protocol result is exactly one `Hover` with:

```json
{
  "contents": {
    "kind": "plaintext",
    "value": "<presentation>"
  },
  "range": "<the anchor_span converted against accepted snapshot text>"
}
```

The JSON string above describes the field contract; `range` is the ordinary
LSP range object, not a literal string. Cursor membership is the existing
half-open, zero-based UTF-16 check. A cursor on the first in-token position
matches; the exact end, adjacent whitespace, delimiter, another part of the
definition/call form, a prompt-application head, or any token outside the two
closed anchor sources returns `null`.
Plain text is intentional: L6a adds no Markdown escaping, documentation
prose, source excerpt, or syntax reconstruction.

The pure query consumes one `NavigationIndex`, source path, LSP line and
character, and the accepted-text map, and returns one hover row or `None`.
The server is only protocol translation around that lookup. It advertises no
work-done progress, partial-result token, or dynamic-registration extension
for hover.

This projection complies with Principle 29 because its kind table is a
presentation mapping over definitions already accepted by the compiler, not
a new nominal hierarchy or admission constraint. It complies with Principle
30 because the deterministic server renders retained types and effects
itself; no provider instruction or guidance prose is added.

### L6b Exact Reverse Reference Query

Replaced by the find-references row of the
[navigation index](#navigation-index) and not to be built. Find-references as
built is also anchored at a definition's own name, covers every link of the
index, not only the four L5 kinds, and gathers the uses from the index of
every open document with a current compile.

L6b implements `textDocument/references` and advertises the corresponding
server capability only when that unit is selected and shipped. It consumes
`NavigationIndex.definition_links` unchanged. It adds no reference discovery
and admits exactly the four existing L5
`reference_kind` values: `procedure-call`, `workflow-call`,
`prompt-application`, and `proc-ref`. Macro-consumed, erased, expanded,
generated-owner, specialized-owner, WCC-reconstructed, ambiguous, and every
other unsupported shape remain absent exactly as in L5.

A references query is anchored **only** at an existing L5
`reference_span`. The cursor must match exactly one row through the existing
half-open UTF-16 membership check. Invoking references on a definition name,
whole definition form, non-reference argument, opening/closing delimiter,
same-spelled token, or unsupported source shape returns `null`, even when
`includeDeclaration=true`. This restriction is load-bearing: prompt
definitions are not part of L1's ten-kind authored-symbol projection, so
definition-token entry would require a different, cross-catalog query surface
rather than a faithful reverse of L5.

The selected row's target identity is exactly:

```text
(target_kind, canonical_target, definition_span)
```

Every `DefinitionLink` in the same navigation index with that exact target
identity is one reference result, including links with different admitted
reference kinds (for example, a direct procedure call and a retained
`proc-ref` to the same authored procedure). Same-spelled targets with a
different target kind, canonical target, or definition span never merge.
The existing L5 collision rules remain authoritative: conflicting target or
occurrence facts fail index construction before a query can run.

Reference locations are deduplicated by canonical source path plus exact
start/end offsets and ordered by canonical path, start offset, end offset,
then `reference_kind`. Each location range comes only from that row's exact
`reference_span`. If `ReferenceContext.includeDeclaration` is false, the
response contains exactly those reference locations. If it is true, the one
existing whole `definition_span` is added once and the complete location set
is ordered by canonical path and start/end offset, with `declaration` before
an otherwise identical reference discriminator. L6b does not invent a
definition-name span or substitute an L1 selection span. The declaration may
therefore cover the complete authored definition form, matching the target
span already used by go-to-definition.

An anchored admitted query necessarily includes at least its own reference;
it therefore returns a non-empty `Location[]`. Unsupported or unavailable
queries return `null`, not an empty list. If any selected reference or the
optional declaration lacks accepted snapshot text, cannot be converted to a
same-path LSP range, or lies outside the current trace-derived closure, the
whole request returns `null`; L6b never drops a bad row and reports a partial
answer. It performs no filesystem/workspace scan, no text search, no
cross-snapshot aggregation, and no definition/callable name resolution.

The pure query consumes one `NavigationIndex`, source path, LSP line and
character, the accepted-text map, and the exact boolean
`ReferenceContext.includeDeclaration`; it returns an ordered tuple of source
spans or `None`. The server converts the complete tuple to `Location[]` only
after every location succeeds. It advertises no work-done progress,
partial-result streaming, or dynamic-registration extension for references.

### L6c Standalone TextMate Grammar

L6c is one repository asset at:

```text
grammars/workflow-lisp.tmLanguage.json
```

The root JSON object has `name="Workflow Lisp"`,
`scopeName="source.workflow-lisp"`, `fileTypes=["orc"]`, and explicit
`patterns` plus a `repository`. The grammar uses only TextMate JSON regular
expressions and the common scope taxonomy. The exact scope contract is:

| Token category | Required scope name |
| --- | --- |
| `;` line comment | `comment.line.semicolon.workflow-lisp`; the introducing `;` also receives `punctuation.definition.comment.workflow-lisp` |
| double-quoted string | `string.quoted.double.workflow-lisp`; the delimiters receive `punctuation.definition.string.begin.workflow-lisp` and `punctuation.definition.string.end.workflow-lisp` |
| valid string escape | `constant.character.escape.workflow-lisp` |
| invalid string escape | `invalid.illegal.escape.workflow-lisp` |
| exact boolean atom | `constant.language.boolean.workflow-lisp` |
| integer atom | `constant.numeric.integer.workflow-lisp` |
| floating-point atom | `constant.numeric.float.workflow-lisp` |
| non-empty keyword atom | `constant.other.keyword.workflow-lisp` |
| recognized balanced generic-type atom at nesting depth 1 through 20, including its brackets | `entity.name.type.generic.workflow-lisp` |
| fixed declaration head in list-head position | `keyword.declaration.workflow-lisp` |
| other atom in list-head position | `entity.name.function.workflow-lisp` |
| opening parenthesis | `punctuation.section.parens.begin.workflow-lisp` |
| closing parenthesis | `punctuation.section.parens.end.workflow-lisp` |
| remaining accepted atom | `variable.other.symbol.workflow-lisp` |
| residual same-line bracket-bearing atom or atom segment not recognized as the bounded generic region | `variable.other.symbol.workflow-lisp` |
| reader-rejected `nil`, bare `:`, or bracketless quote-prefixed atom | `invalid.illegal.workflow-lisp` |
| exact standalone `[` or `]` | `invalid.illegal.workflow-lisp` |

The source scope remains the first element of every emitted scope stack.
Where a row names an additional delimiter scope, the delimiter has both its
enclosing region scope and the named delimiter scope. Brackets inside a
recognized generic atom retain the one generic-region scope; L6c deliberately
promises no separate nested-bracket punctuation captures. A bracket-bearing
recognizer miss is ordinary-symbol presentation, never `invalid.illegal`.
This table is exhaustive for L6c, so a consumer or acceptance test does not
infer scope spellings from a generic TextMate taxonomy label.

The resulting closed lexical presentation surface is:

- `;` line comments outside strings;
- double-quoted strings and the reader's four valid escapes (`\\`, `\"`,
  `\n`, and `\t`), with other backslash escapes marked invalid;
- exact `true` and `false` atoms;
- integer and floating-point atoms with the same lexical boundaries as the
  reader;
- non-empty colon-prefixed keyword atoms;
- a conservative, single-line generic-type presentation subset as one symbol
  region through at most 20 nested bracketed constructors, including
  horizontal whitespace inside the brackets;
- the fixed top-level declaration heads (`defmodule`, `defenum`, `defpath`,
  `defschema`, `defrecord`, `defunion`, `defresource`, `deftransition`,
  `defproc`, `defworkflow`, `defprompt`, `defmacro`, and implemented `defun`)
  when they occupy a list-head position;
- any other list-head atom as a generic form/function head, without claiming
  registry membership or semantic validity;
- parentheses as punctuation, with remaining accepted atoms left as ordinary
  symbols; and
- reader-rejected exact `nil`, exact standalone `[` or `]`, every bracketless
  quote-prefixed atom, and bare `:` under `invalid.illegal` scopes. Reader
  precedence deliberately makes a recognized balanced bracket-bearing atom
  such as `'List[T]` a generic symbol instead. Every other bracket-bearing
  recognizer miss is conservatively an ordinary symbol or ordinary-symbol
  segments, even when the production type parser rejects it.

Generic recognition is one atom-bounded, full-token Oniguruma match. It
recognizes an arbitrary unary bracketed head plus the production `Map[K,V]`
binary shape; other callable or malformed generic shapes fall through rather
than being styled as compiler-invalid. The grammar expresses the recognized
subset as the following free-spacing pattern (JSON escaping is added
mechanically in the grammar asset):

```text
(?x)
(?<![^\s();])
(?<generic>
  (?:
    Map\[
      \s*(?:[^\s,\[\]();]+|\g<generic>)\s*,
      \s*(?:[^\s,\[\]();]+|\g<generic>)\s*
    \]
    |
    (?!Map\[)
    [^\s,\[\]();]+\[
      \s*(?:[^\s,\[\]();]+|\g<generic>)\s*
    \]
  )
)
(?![^\s();])
```

The named `generic` subexpression calls itself through Oniguruma's
`\g<generic>` syntax, so `Map[String,List[Optional[Int]]]` and
`List[ Optional[String] ]` are each one full match. The surrounding assertions
require source start/end or the reader's top-level whitespace, parenthesis, or
comment boundary; a balanced prefix followed by more atom content therefore
cannot be accepted as a generic token. TextMate evaluates the bounded-generic
rule before boolean, number, keyword, and ordinary-symbol rules. With the
pinned `vscode-oniguruma@2.0.1` engine, this recursive expression recognizes
canonical nesting through depth 20, where the outermost bracketed constructor
is depth 1, but does not recognize depth 21. Depth 20 is therefore the exact
L6c presentation contract; neither the grammar nor its tests claim
arbitrary-depth generic recognition or validation.

After the generic rule, exact atom-bounded standalone `[` and `]` rules assign
`invalid.illegal.workflow-lisp`. Those exact rules precede this residual
atom-bounded bracket-bearing fallback:

```text
(?x)(?<![^\s();])(?=[^\s();]*[\[\]])[^\s();]+(?![^\s();])
```

The fallback assigns `variable.other.symbol.workflow-lisp`, never an invalid
scope. It presents a maximal same-line atom containing `[` or `]` only after
the bounded generic rule and exact standalone-bracket rules fail. A miss with
interior whitespace may therefore appear as several ordinary-symbol segments
rather than one region. This is deliberately conservative: depth 21, 50, or
100 may be valid to the production reader/type parser, while an unbalanced or
wrong-arity form may be invalid, but neither fact can be inferred from a
TextMate recognizer miss. The reader also permits a type atom to span a
newline, while TextMate `match` rules are line-local; multiline generic
highlighting is an explicit presentation non-goal rather than an
approximation presented as a compiler fact.

Let `G(n)` denote `List[` repeated `n` times, followed by `String`, followed
by `]` repeated `n` times. The minimum lexical vectors bind the reader and
presentation boundaries explicitly:

| Source vector | Required grammar result |
| --- | --- |
| `true`, `false`, `-2`, `3.5`, and `:status` | exact boolean, integer, float, and non-empty-keyword scopes respectively |
| `List[Optional[String]]`, `Map[String,List[Optional[Int]]]`, and `List[ Optional[String] ]` | each complete vector receives one `entity.name.type.generic.workflow-lisp` region, including every nested bracket and interior space |
| `true[T]`, `3[T]`, `:status[T]`, and `'List[T]` | each complete atom receives only the generic-type category, never the boolean, numeric, keyword, or bracketless-quote invalid category |
| `G(20)` | the production reader and type parser accept it, and the complete atom receives one generic-type region |
| `G(21)`, `G(50)`, and `G(100)` | the production reader and type parser accept each; TextMate emits no invalid scope and uses the conservative ordinary-symbol fallback |
| `(defun normalize ((value String)) -> String value)` | `defun` receives the declaration-head scope; the surrounding list remains ordinary punctuation/symbol presentation |
| `List[String, List]`, `Map[String,List[Int]`, and `List[String]]` | each receives only conservative ordinary-symbol fallback scope(s), never an invalid scope; production parsing remains the sole validity authority |
| `nil`, `:`, `'quoted`, `[`, and `]` | the first three bracketless rejected atoms and the two exact standalone brackets receive `invalid.illegal.workflow-lisp` |

Comment, valid/invalid string-escape, generic non-declaration list-head, and
ordinary-symbol vectors remain required alongside this table.

Rule order must keep comments from starting inside strings and must keep
string content from being reclassified as a keyword, number, delimiter, or
form head. The grammar is presentation only: a highlight is not a compiler
judgment, and the grammar emits no diagnostic, completion, navigation,
symbol, type, or semantic-token fact. Its recursive-subexpression rule keeps
one recognized, single-line generic type expression through depth 20 in a
single accepted symbol region. Deeper, malformed, unsupported-shape, or
otherwise missed bracket-bearing text follows the ordinary-symbol fallback,
not an invalid rule. The grammar need not recognize macro expansion, module
visibility, target version, or the complete compiler form registry. Adding a
new registered form therefore does not require a grammar update merely to
retain generic list-head highlighting.

The grammar is deliberately not Python package data and is not included in
the wheel. L6c adds no editor-extension manifest, marketplace package,
language configuration, automatic grammar discovery, tree-sitter grammar,
parser generator, native production build, or server registration. Generic
editor setup may point users at the repository file manually after
implementation. Packaging or automatic discovery remains a separate owner
decision.

Acceptance uses one bounded development-only tokenizer oracle under
`tools/textmate-oracle/`. Its `package.json` contains exact, non-range pins for
only `vscode-textmate@9.2.0` and `vscode-oniguruma@2.0.1`;
`package-lock.json` records their complete resolved dependency and integrity
graph. A small `tokenize.mjs` loads the committed grammar through
`vscode-textmate.Registry`, initializes `vscode-oniguruma` from that package's
`onig.wasm`, tokenizes the committed fixture line by line, and emits canonical
JSON rows containing source ranges and complete scope stacks. The Python
acceptance test invokes this oracle and asserts the exact table and precedence
vectors above. Installing the locked packages and running Node are therefore
explicit L6c acceptance dependencies; they are not orchestrator runtime
dependencies, Python wheel contents, editor extension assets, or automatic
editor setup. The lockfile and exact pins bound that development-only
toolchain cost, while the real TextMate engine avoids a false proof from a
Python regular-expression substitute.

### Alternatives Rejected And Deliberate Costs

- **Arbitrary expression or parameter/local hover:** rejected for L6a because
  no compiler-owned span-to-type sidecar exists. That remains P3; the server
  must not infer it from source or surrounding declarations.
- **Prompt, macro, or other unsupported occurrence hover:** rejected because
  no existing L1 callable signature can be joined to those anchors. L6a
  reuses only the already-shipped L5 procedure/workflow/proc-ref spans and
  does not broaden reference discovery or select L6b.
- **Definition-anchored or workspace-wide references:** rejected because L6b
  is the exact reverse of one current L5 occurrence index. Cross-entry
  aggregation and a complete definition-token index need explicit ownership,
  freshness, collision, and deduplication contracts. (The find-references row
  that replaced L6b is definition-anchored through `own_names` and gathers
  links from the index of every open document with a current snapshot; a
  search of files that are not open stays rejected.)
- **Server-side parsing, token search, or name resolution:** rejected by the
  standing pure-consumer contract and frontend specification §76.1.
- **Tree-sitter or an editor extension for L6c:** rejected as disproportionate
  for a separable lexical asset. Either adds a second parser/toolchain or a
  packaging lifecycle not needed to deliver repository syntax scopes.
- **Python-only regular-expression checks for L6c:** rejected as the lexical
  oracle because Python does not execute the Oniguruma recursive-subexpression
  contract or TextMate precedence/scope stacking. Python still owns JSON,
  packaging, and server-isolation assertions; the pinned Node oracle owns
  real-engine tokenization only.
- **Arbitrary-depth generic highlighting or grammar-side type validation:**
  rejected because the pinned engine's recursive match stops at depth 20 while
  the production reader/type parser accepts deeper valid expressions. L6c
  presents recognizer misses as ordinary symbols and leaves every validity
  judgment to production compilation.
- **Generating the grammar from the live form registry:** rejected because
  the registry is Python runtime state while the grammar is a static editor
  asset. Generic list-head styling avoids a generated-artifact synchronization
  contract. (The Vim syntax file of [Highlighting](#highlighting), designed
  2026-11-30, takes the other side for itself: it is generated and a test
  compares the committed bytes.)

These choices make richer declaration bodies, prompt/macro hover, arbitrary
expression hover, definition-anchored references, cross-entry/workspace-wide
references, semantic highlighting, arbitrary-depth generic styling, and
automatic editor installation harder later: each must add an explicit
retained-fact, ownership, parser, engine, or packaging contract instead of
silently widening L6. Depth greater than 20 and some interior-whitespace
recognizer misses intentionally receive lower-fidelity ordinary-symbol
presentation. That cost is accepted to keep this stage frontend-free,
independently selectable, and free of false-invalid grammar claims.

### L6 Verification, Implementation Surfaces, And Sequencing

L6a acceptance requires both-direction evidence for all ten L1 symbol kinds;
exact first/last in-token and outside-token bounds; zero/one/many callable
parameters; nested resolved types; declared procedure effects at 2.35–2.38
without substituting inferred effects, plus distinct restriction/inference and
incomplete-generic presentation at 2.39; resource/transition declared-type headers; exact local,
alias-qualified, canonical-module-qualified, and `:only` procedure/workflow
call anchors; retained proc-ref anchors; prompt-application/macro/unsupported
reference negatives; duplicate, overlapping, and conflicting projection rows;
missing/mismatched signature or catalog facts; and the full common null
matrix. Tests must prove that definition and reference hover share the one L1
renderer, that L6a does not require or select the L6b query, and that it does
not read/parse source text or expose arbitrary expression types. One
repository-real stdio request must return the exact plain-text definition and
callable-reference hover/range and then return `null` after the source becomes
dirty.

L6b acceptance requires target-key grouping across every admitted L5 shape;
same-target procedure-call plus proc-ref union; same spelling across target
kinds remaining separate; deterministic ordering and deduplication;
`includeDeclaration` both ways; exact reference-token bounds; definition-token
and unsupported-shape negative controls; missing accepted text and coordinate
failure; every L5 collision refusal; and the full common null matrix. One
repository-real stdio request must return closure-local locations for an
existing L5 fixture and prove that no run/build/artifact file is written.

L6c acceptance requires JSON parsing; exact root metadata; unique named
repository rules; and successful load and tokenization by the locked
`vscode-textmate` plus `vscode-oniguruma` oracle. Table-driven positive and
negative vectors cover comments, strings and escapes, booleans, integers,
floats, non-empty keywords, nested and interior-space bounded generic type
expressions, declaration heads including `defun`, generic list heads,
punctuation, and ordinary symbols. Precedence vectors prove that `true[T]`,
`3[T]`, `:status[T]`, and `'List[T]` are generic regions only. The production
reader and `parse_type_expression` must independently accept `G(20)`, `G(21)`,
`G(50)`, and `G(100)`. The real TextMate oracle must show one generic region
for `G(20)`, ordinary-symbol fallback and no invalid scope for the three deeper
valid vectors, and ordinary-symbol fallback with no invalid scope for the
three named malformed vectors. Exact `nil`, bare `:`, bracketless
quote-prefixed atoms, standalone `[`/`]`, and invalid string escapes retain
their exact `invalid.illegal` scopes. No test may infer production validity
from generic or ordinary-symbol presentation.

The test compares source ranges and complete scope stacks, not merely regex
match/no-match results. The exact acceptance owners are
`tests/test_workflow_lisp_textmate_grammar.py` and
`tests/fixtures/workflow_lisp/grammar/lexical_vectors.orc`; the latter
exercises all categories. Tests must prove the grammar is absent from Python
wheel package data and that importing or running `orchestrator.lsp` does not
discover or load it. Node and the two lockfile-pinned JavaScript packages are
acceptance-only dependencies when L6c is selected; no tree-sitter,
editor-extension build, production JavaScript dependency, or network access
during the tokenization test is required after the locked packages have been
provisioned. Unselected L6a/L6b work does not provision or run this oracle.

The expected L6a/L6b production owners are only
`orchestrator/lsp/navigation.py` and `orchestrator/lsp/server.py`, plus focused
navigation, integration, stdio, and end-to-end tests. `state.py` and
`compile_driver.py` should remain unchanged because the existing current
snapshot preflight is sufficient; a need to change either routes back to
design review. Compiler/frontend, diagnostics, runtime, provider, prompt,
workflow, and CLI modules are protected. L6c owns only the grammar asset, its
exact fixture and Python acceptance test named above, the minimal
`tools/textmate-oracle/{package.json,package-lock.json,tokenize.mjs}` harness,
and later setup/routing documentation.

Implementation must proceed under one reviewed component plan after this
exact amendment passes ordered independent specification then quality review.
That plan must preserve L6a/L6b/L6c as separate selection units and may order
shared navigation work without making an unselected unit implicit. Each
selected unit uses TDD, narrow then broad non-security checks, its named
repository-real gate where applicable, ordered implementation reviews, and
capability-matrix/setup-doc closure. Accepted design or plan status alone is
not evidence that any L6 capability ships.

## Verification Strategy

These are the checks of v1 as shipped. Where a bullet says a request returns
"only" some set (document symbols, completion, the go-to-definition shapes),
that is v1's set: the rows added on it are those of the
[navigation index](#navigation-index), [Hover](#hover),
[Highlighting](#highlighting) and
[Completion From The Last Good Compile](#completion-from-the-last-good-compile),
and their evidence is listed per row in the
[capability matrix](../capability_status_matrix.md).

- **Unit (translation layer):** 1-based→0-based and UTF-16 conversion
  including non-BMP characters and spans at line boundaries; severity and
  code/data mapping from raw full spans; notes retained only in data;
  structured expansion-frame spans → relatedInformation locations;
  synthetic/unreadable paths → triggering-entry zero-width fallback with raw
  metadata retained.
- **Unit (contributions/generations):** two entries contributing an identical
  imported-file diagnostic deduplicate without losing ownership; replacing
  one entry preserves the other's contribution; removed target URIs clear;
  results superseded by an entry generation or source/config revision cannot
  publish; a retained pending/dirty/dependency-invalidated contribution
  exposes its earlier `accepted_generation`; `didClose` removes only the
  closed entry's ownership/index state; current generation ordering is
  deterministic.
- **Unit (reverse dependencies):**
  - trusted closure `A -> B`: advancing B advances/invalidates A and schedules
    A;
  - trusted unrelated C: advancing C does not invalidate or schedule A;
  - unknown closure on any failed/unavailable open entry: advancing a disk URI
    invalidates every open entry and schedules every readable/eligible one;
  - missing/unreadable B still invalidates/schedules A even though B cannot
    compile itself;
  - a result whose compiler trace is inconsistent or whose trace-derived
    source vector changes before acceptance is discarded and rescheduled.
- **Unit (workspace-root contract):**
  - one `rootUri`, one workspace-folder URI, and both spellings of the same
    canonical root each initialize the same single-root state;
  - zero roots, two distinct canonical roots, an uncontained explicit source
    root, and an uncontained opened entry each reject fail-closed;
  - a trace-discovered `.orc` path beneath the exact canonical
    `_builtin_stdlib_source_root()` is accepted and its digest/root identity
    enter freshness state, while the same-shaped path under any other external
    directory rejects fail-closed;
  - `workspace/didChangeWorkspaceFolders` latches restart-required
    `configuration_stale`, and no workspace/root declaration appears in caller
    `source_roots` unless it is separately explicit; the builtin root never
    appears there.
- **Unit (compiler-read revision identity and preflight):**
  - SHA-256 is over exact raw bytes; byte/line-ending changes alter identity,
    while timestamp-only changes do not;
  - a counting reader proves each `read_sexpr_file` invocation calls
    `read_bytes` exactly once and derives `raw_decoded_text`, `parser_text`,
    the raw-byte digest, AST, spans, and diagnostics from that one returned
    byte value;
  - for successful and diagnostic fixture cases, the LF source and its CRLF
    encoding produce identical `parser_text`, AST, every source span, and
    structured diagnostics under the proposed reader and the current
    `Path.read_text(encoding="utf-8")` behavior with text I/O's implicit
    `newline=None` translation;
  - the same old/current compatibility comparison covers the LF source and
    its bare-CR encoding. The reverse identity control proves the LF, CRLF,
    and bare-CR `raw_bytes` have pairwise-distinct SHA-256 revisions despite
    their parser-view equality;
  - `raw_decoded_text` retains CRLF or bare CR exactly. Matching disk/editor
    code points compare clean, and both mismatch directions compare dirty
    (CRLF-or-bare-CR disk against LF editor text, and LF disk against
    CRLF-or-bare-CR editor text), even though the corresponding parser views
    are identical;
  - simulated reads `A(v1) -> B(v1) -> A(v1)` retain three ordered read records
    and accept one digest per canonical path, while
    `A(v1) -> B(v1) -> A(v2)` rejects the generation before publication;
  - a pre-compile probe that differs from the later compiler read does not
    poison the accepted vector when the compiler trace and pre-accept
    recomputation agree, proving pre-hoc hashes are not authority;
  - missing and unreadable produce distinct explicit sentinels;
  - mutation between the compiler's exact-byte read and pre-accept
    recomputation discards the result;
  - an external edit delivered by no watcher invalidates on the mandatory
    pre-navigation recomputation;
  - B may be closed in the editor: changing closed imported B still
    invalidates open importer A before A's next navigation response.
- **Unit (immutable configuration):**
  - unchanged production-loaded provider/prompt/command/imported configuration
    and recursively imported source/config bytes pass compile-acceptance and
    navigation preflight;
  - changing, deleting, or making unreadable each configured manifest or any
    recursively imported source/config file invalidates all entries, blocks
    compile/navigation, and emits one restart-required notice;
  - restoring original bytes does not unlatch `configuration_stale`; only a
    fresh initialize/restart does.
- **Unit (compiler-owned call-head provenance):**
  - direct authored workflow/procedure constructors set
    `authored_callee_span` to exactly the authored callee datum and
    specialization, traversal, and copy/replace preserve it byte-for-byte;
  - the reverse direction proves WCC reconstruction plus
    generated/expanded/ambiguous construction yields `None`, remains `None`
    through those same paths, and is never indexed;
  - cursor positions elsewhere in the whole-form span, including arguments,
    return null. No test permits a whole-form fallback.
- **Shared-core parity and zero writes:**
  - LSP and recursively imported analysis share typed requests, selection,
    compile catalogs and exact source/configuration evidence;
  - changed requests or imported bytes break parity/freshness in either direction;
  - both read-only consumers leave the workspace tree unchanged. Persistent
    checked closed-program publication is a separate ordinary build operation.

- **Integration (stdio, fixture workspace):**
  - exactly one initialized canonical root accepts contained entries; zero or
    multiple roots reject, an uncontained entry produces no state, and a
    workspace-folder change latches restart-required stale state;
  - with the fixture workspace outside the compiler installation, an import
    resolved under the production `_builtin_stdlib_source_root()` compiles,
    its external stdlib file remains in the trace/freshness vector, and
    go-to-definition reaches that file; redirecting the same import to an
    arbitrary external `.orc` path rejects the generation;
  - clean `didOpen` on a file with a type error → one full Stage-3 compile and
    one diagnostic with the expected structured tuple and authored range;
  - `didOpen` text unequal to disk → dirty state, no compile, null navigation;
  - `didChange` → dirty state, no compile, null navigation;
  - fix and `didSave` → diagnostics cleared, snapshot refreshed;
  - an error in an imported module → diagnostic published on the imported
    file's URI and cleared when resolved;
  - A imports B; saving B changes and then clears the A-owned diagnostic,
    keeps A navigation null while pending, and refreshes A navigation only
    from the new trace-derived raw-byte source revision vector;
  - saving unrelated C leaves A's accepted generation/navigation untouched
    when all closures are trustworthy;
  - an unknown-closure failure triggers conservative all-open invalidation;
  - deleting or making B unreadable still invalidates A even though B cannot
    start its own compile;
  - an external edit to open or closed imported B, with no watcher event,
    invalidates A on its next navigation request;
  - watcher delivery causes the same invalidation eagerly but is not required;
  - changing any initialization context or recursively imported source/config
    latches restart-required `configuration_stale`, blocks compile/navigation,
    and does not hot reload after byte reversion;
  - imported workflow bundles compile through the read-only shared core and
    remain available to the entry with no workspace writes;
  - direct local/imported procedure and workflow calls with non-null
    `authored_callee_span` resolve to their defining spans, including an
    imported stdlib procedure;
  - every unsupported go-to-definition shape in the closed matrix returns
    null;
  - documentSymbol returns only `defmodule`, `defproc`, and `defworkflow`;
  - completion returns only visible local/imported procedure/workflow names
    plus compiler-registry form heads, with no nominal filtering;
  - null `authored_callee_span` and cursor positions outside a non-null exact
    authored span, including arguments and unsupported generated/WCC calls,
    return null;
  - dirty, compile-pending, dependency-invalidated, configuration-stale,
    language-failed, and server-failed documents return null/no navigation
    items;
  - each of the four library-only stdlib probes compiles directly through one
    full Stage-3 call with `entry_workflow=null` and triggers no Stage-1
    import, call, or fallback.
- **Concurrency:** a rapid save storm produces serialized compiles with
  latest-entry-generation/latest-trace-derived-source-and-config-vector-only
  diagnostics/navigation and no interleaved-state corruption.
- **CLI parity (F2):** positive parity first asserts the exact normalized
  compile-request tuple at the pre-entry-selection/input-binding seam and then
  the complete structured diagnostic tuple:
  - default positive: no explicit LSP source roots and no CLI `--source-root`
    flags produce empty caller `source_roots`; both effective root lists then
    gain the same production-inferred entry root (including a possible
    `defmodule` ancestor) and builtin stdlib through the same production
    `_effective_source_roots`;
  - explicit positive: ordered `initializationOptions.source_roots` and the
    same one-for-one ordered CLI `--source-root` flags produce equal caller
    roots, and both effective lists select the first containing explicit root
    as the production-selected entry root;
  - negative controls in both directions: an extra, missing, replaced, or
    reordered explicit source root fails parity; the one workspace root is
    absent from caller `source_roots` unless it was separately supplied;
  - `rootUri` and a workspace-folder URI that canonicalize to the same path
    produce the same single `workspace_root`; zero or more than one distinct
    canonical root rejects before parity compilation.
  Tampering any other request field, a loaded bundle, raw span end, metadata
  field, form path, or expansion-frame order must fail; message/note wording
  changes must not. The positive CLI launches from the same workspace with the
  same explicit context flags. Supplying `lint_profile` or `lowering_route` in
  `initializationOptions` is rejected. The capture contains the exact lint and
  admission defaults and has no lowering-route field.
- **Compile tier:** a spy/import guard proves the server invokes exactly one
  full Stage-3 compile through the shared core for each accepted
  clean-open/save generation and never imports/calls Stage 1 or starts a
  second phase.
- **Latency evidence (F3):** preserve the measured 1.87-second result and the
  explicit v1 acceptance in the implementation report; remeasurement is
  informational, not authority to absorb P5.
- **Transport:** capture server stdout and prove it contains only valid
  framed protocol messages; logging/error paths use stderr or
  `window/logMessage`.
- **End-to-end (repo rule):** the real server, launched as an editor would
  launch it, against a real workflow entry in this repository, producing
  correct diagnostics and navigation — recorded as the required
  frontend-adjacent integration check.

## Declarative Acceptance Scenario

An author opens this repository in an editor with a generic LSP client
configured to run `python -m orchestrator.lsp` with this repository as its one
canonical workspace root. They open a contained saved workflow whose editor
text exactly equals disk and that imports stdlib modules, then introduce a type
error in a provider form and save:

- the server performs one serialized full Stage-3 compile using a normalized
  request tuple exactly equal to the tuple from an unchanged dry-run CLI
  launched from the same workspace, including fixed production-default lint
  and lowering values;
- on save, the editor shows one diagnostic whose complete structured parity
  tuple equals the tuple from
  `python -m orchestrator run <file> --dry-run`, with the squiggle exactly on
  the raw authored start/end span;
- the diagnostic's related information points at the macro call site when
  the error originates inside an expansion, while notes and raw metadata
  remain in `Diagnostic.data`;
- go-to-definition inside the non-null exact compiler-owned
  `authored_callee_span` of an imported procedure call jumps to its definition
  in the stdlib module file, while a cursor in its arguments or a call whose
  provenance is `None` returns null;
- changing the unsaved buffer makes navigation return null without compiling;
- fixing the error and saving clears the diagnostic and refreshes document
  symbols;
- when the imported stdlib source B changes on disk, the server invalidates
  this entry A through the recorded reverse dependency, serves null navigation
  while A recompiles, and accepts A's new snapshot only when the digest of the
  exact B `raw_bytes` whose derived `parser_text` was parsed under
  `SourceReadTrace` equals B's current raw-byte SHA-256 revision;
- if a configured context or recursive imported-bundle source changes, the
  server invalidates all entries, refuses further compile/navigation, and
  requires restart rather than hot-reloading it.

This proves the intended integration because every assertion is on stable
configuration identity, structured diagnostic metadata, authored spans,
entry/source/config generation ownership, and CLI parity — not on message
phrasing or on any analysis the server could have produced without the
production compiler.

## Success Criteria

- All Verification Strategy checks implemented and green, including the
  stdio integration tests, the CLI-parity test, and the end-to-end check on a
  real repository workflow.
- F1's positive four-module library-only Stage-3 result enforced; F2's exact
  request and diagnostic tuples proven in both directions; F3's accepted
  1.87-second result recorded.
- F2 fixes validation/boundary admission to `SHARED_CALLABLE`, lint to the
  production default, and workspace-root parity to a CLI launched from that
  one canonical workspace; every client entry/explicit source root is
  contained by it, every trace-read `.orc` path is under it or the exact
  compiler-owned builtin stdlib root, caller source roots are exactly the
  ordered explicit LSP/CLI roots, neither allowed root is implicit there, and
  v1 exposes no lint/lowering editor overrides.
- The closed symbol matrix and entry/source/config-current freshness rules are
  exact: unsupported, dirty, pending, dependency-invalidated,
  configuration-stale, failed, and stale requests return null/no items.
- Direct navigation uses only non-null exact compiler-owned
  `authored_callee_span`; `None`, arguments, whole-form-only approximations,
  WCC reconstructions, and ambiguous generated/expanded calls return null.
- Reverse invalidation passes both directions: B changes invalidate importer
  A, unrelated C does not when ownership is trustworthy, and unknown
  ownership invalidates all open entries. Missing/unreadable dependencies,
  notification-free external edits, closed imports, `didClose` cleanup, and
  superseded source vectors are covered.
- Each accepted source vector comes only from an internally consistent
  compiler `SourceReadTrace`: each read hashes unchanged `raw_bytes`, compares
  editors against strict UTF-8 `raw_decoded_text`, and parses only the fixed
  universal-newline `parser_text` derived from that same read. CRLF and
  bare-CR compatibility preserves current ASTs, spans, and diagnostics while
  raw revisions remain distinct. Repeated identical reads collapse only in
  the vector, repeated-read digest mismatch rejects, and
  pre-accept/navigation rechecks bind current workspace and builtin-stdlib
  bytes plus the frozen builtin-root identity. An arbitrary external
  dependency rejects.
- LSP and recursive imported analysis share exact typed request/selection,
  catalogs and source/configuration evidence, with zero writes. Persistent
  executable builds publish only the checked closed program.
- Initialization configuration and its recursively imported source/config
  closure, single workspace root, and compiler-owned builtin-root identity are
  immutable: every change/missing/unreadable/root-set/identity case latches
  restart-required stale state and blocks compile/navigation.
- Stdout contains protocol frames only.
- Default-install dependency set unchanged; `lsp` extra installs cleanly.
- Capability matrix row and doc-index routing are present.
- Independent design and quality review approved the design before
  implementation; the completed implementation plan owns the ordered task and
  final implementation reviews.

## Stop / Revise Criteria

- The LSP and CLI cannot construct exactly equal normalized pre-entry
  compile-request tuples through production loaders → stop; do not weaken F2
  to output similarity or add LSP-only defaults.
- Initialization cannot establish exactly one immutable canonical workspace
  root plus the exact compiler-owned builtin stdlib dependency root, with
  trace paths confined to those two roots → reject/stop; do not add any other
  external allowance, root arbitration, cross-root ownership, or per-root
  caches to v1.
- LSP and recursive imported analysis cannot share one typed core and exact
  normalized requests, selection, catalogs and source/configuration traces with
  zero writes → stop. Do not restore flat emission, emit/delete temporary files,
  remove admitted typed imports or duplicate loader semantics.
- A requested v1 lint/lowering override would require divergence from
  unchanged dry-run CLI configuration → reject the option and return it to a
  shared CLI/workspace-configuration design; do not add it to
  `initializationOptions`.
- `read_sexpr_file` cannot derive unchanged `raw_bytes`, strict
  `raw_decoded_text`, and the exact legacy universal-newline `parser_text`
  from one read; CRLF or bare-CR AST/span/diagnostic compatibility changes;
  raw digests cease to distinguish byte encodings; exact editor comparison
  uses the normalized parser view; the collector cannot reach every Stage-3
  source read; repeated-path mismatches cannot reject; or mandatory
  post-return/pre-navigation recomputation cannot be enforced → stop/revise
  the explicit `SourceReadTrace` seam. Do not read the file twice, hash
  `parser_text`, or use pre-hoc hashes, timestamps, watcher delivery,
  diagnostics, or entry generation as source-vector authority.
- Initialization context and recursive imported source/config closure cannot
  be frozen/rechecked as one immutable digest vector → stop; do not hot-reload
  partial context or continue after configuration drift.
- The server cannot obtain raw full diagnostic spans or the complete
  post-`with_diagnostic_metadata` tuple → stop; do not parse rendered or
  lossy serialized diagnostics.
- A future latency observation challenges the accepted 1.87-second v1 tradeoff
  → return to design review. Stage-1 fallback, two-phase publishing, and P5
  remain forbidden until separately designed and scheduled.
- The server cannot answer navigation without doing its own parsing → stop;
  the closed compiler-shape lookup is wrong, and §76.1 forbids the workaround.
- `authored_callee_span` cannot be captured only for unambiguous direct-authored
  syntax, preserved through specialization/traversal/copy, and kept `None`
  across WCC/generated/expanded/ambiguous reconstruction → stop direct-call
  navigation; do not parse in the LSP or substitute a whole-form span.
- pygls proves unsuitable → substitute the transport library; the
  translation and driver contracts are library-independent by construction.

## Documentation Impact

Implementation supplies the capability-matrix and routing updates, frontend
specification §76.1 implementation note, Workflow Lisp drafting-guide pointer,
and `docs/workflow_lisp_language_server_setup.md`. The setup guide owns client
configuration, optional installation, exact single-root initialization,
clean-open/save behavior, fixed compile-policy defaults, compiler-read
raw-byte invalidation, restart-required configuration/root drift,
imported-bundle support, zero writes, and null-navigation behavior. It also
owns the Neovim files in `editors/nvim`: what they set and how they find a
file's options. This design states none of those rules.

<a id="implementation-record-and-handoff"></a>

Historical Stage-8 implementation handoff; current contracts above and the [implementation plan](../plans/2026-07-25-workflow-lisp-language-server-implementation-plan.md) own behavior and evidence respectively. See the [preserved record](../reports/documentation-history/workflow_lisp_language_server-history.md#implementation-record-and-handoff).

## Open Questions

1. **Editor client packaging** — whether a thin VS Code extension (bundling
   a grammar and server discovery) lives in this repo, a sibling repo, or
   nowhere (generic client config only). Owner: user decision at
   implementation time. Blocking: no. Neovim needs no extension: its runtime
   files are in `editors/nvim` ([setup guide](../workflow_lisp_language_server_setup.md#neovim)).

The following are **not** open questions: compile configuration is the exact
production-normalized tuple; lint/lowering use the fixed unchanged dry-run
defaults and cannot be overridden by v1 `initializationOptions`; workspace
root parity uses a CLI launched from the one immutable canonical root; more
than one distinct root and root-set changes are rejected/restart-required;
caller `source_roots` are only the ordered explicit LSP/CLI roots and never
implicit workspace declarations; successful-source freshness is
entry-generation plus an internally consistent compiler `SourceReadTrace`
whose exact-byte SHA-256 vector passes mandatory
pre-accept/pre-navigation checks; missing/unreadable sentinels and
initialization configuration/recursive imported closure remain immutable
until restart;
imported bundles use the shared read-only production build core; direct-call
navigation uses only non-null compiler-owned `authored_callee_span`; v1
performs one full Stage-3 compile per affected entry; there is no Stage-1
fallback or two-phase publication; and P1-P5 are fully deferred with no
ordering decision in this design.
