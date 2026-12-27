# Live Workflow Editing Implementation Plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Let an operator replace one future expression in a running workflow while preserving every committed result and leaving the checkout untouched.

**Architecture** — Capture the compiler's source graph on opt-in and index authored expressions against the checked program. The navigator edits a private selection and the existing run writer checks the full replacement program at a safe boundary. A single rebase record switches both program and source before replay from the root.

**Tech Stack** — Python, Workflow Lisp reader and closed compiler, evaluated memo, POSIX editor subprocesses and pytest.

**Spec** — [L4 editing](../design/live_workflow_editing.md) and [parent proposal](../superpowers/specs/2026-12-26-live-workflows-design.md#editing-a-running-program).

## Global Constraints

- Depends on the [L1 writer](2026-12-26-live-interaction-plan.md) and [L2 resolver and navigator](2026-12-26-live-sessions-plan.md).
- Additive at 2.40 only while existing meaning, identities and replay stay stable. Preserve ordinary launch, checkout-based resume, offline acceptance and historical bytes.
- Only an authenticated operator can apply. Never launch providers during preview. Draining a group can delay application indefinitely. Cancellation remains available.
- From the repository root run `pytest --collect-only -q MODULE` on each module with new tests before narrow runs. Use `closed_path(...)` from `tests/agent_session_shims.py` with stand-ins only. Follow [shared verification](2026-12-26-live-workflows-roadmap.md#verification) including the compiler differential and independent review.

## Review Focus

1. Renaming an imported source after launch must leave the pinned build reproducible.
2. Duplicate literals following multibyte text and CRLF must select distinct exact byte ranges.
3. An editor's atomic save must work while a substituted symlink fails closed.
4. A helper reached in iteration one must protect that result when selected in iteration four, including when its source lowers into several closed owners.
5. A lost acknowledgement after publication must never trigger a second dispatch or rebase.

---

Paths use `F` for `orchestrator/workflow_lisp/`, `E` for `orchestrator/workflow/evaluated/` and `C` for `orchestrator/cli/`. Commit only the named task changes.

### Task 1. Pin source at launch and rebuild independently

**Files** — Create `E/live_source.py`, `tests/test_live_source.py`. Modify `F/{reader,modules,build,build_manifest_io,build_artifacts,compiler,closed/artifact,closed/target}.py`, `E/{authority,providers,run_header}.py`, `C/{main,commands/evaluated}.py`, `specs/{cli,state}.md`.

**Interfaces** — In `live_source.py` add `rebuild(request: FrontendBuildRequest, bundle: SourceBundle) -> ClosedProgramBuildResult` using `prepare_closed_program_bundle`.

- [x] In `test_pinned_import`, launch with `--editable` without joining. Rename an imported module and a typed-import producer, remove the entry and repeat with a shadowing symlink at each old locator. Compare an ordinary launch and exercise both forms of offline acceptance.

```python
assert rebuild(request, bundle).program.digest == header["program_digest"]
assert "source_revision" not in ordinary_header
assert bare_accept.returncode == token_accept.returncode == 2
```

- [x] Run `pytest -q tests/test_live_source.py`. Expect unknown flag.
- [x] Register `run --editable` independently of `--join`. Return configuration trace digests from `_prepare_closed_program_bundle`. Capture `SourceBundle` from those digests, launch `SourceReadTrace.records`, `raw_bytes_by_path`, resolved edges and build recipe. Keep ordered logical locators and exact bytes with their digests. Mark stdlib and immutable imports read-only. Exclude credentials, external assets and mutable data.
- [x] In `publish_run_authority`, publish canonical owner-only `source.<sha256-hex>.json` through retained `WorkspaceFiles.publish_new` before recording optional `source_revision` in the header. Verify content on reuse and read. Leave dry runs unpublished.
- [x] Use one pinned resolver for `build_manifest_io._resolve_request`, module lookup in `_resolve_import_path` and reader byte access. Check membership and logical paths before touching checkout entries or resolving symlinks. Pass the trace into `_load_closed_imports` and its transitive loads. Refuse unpinnable producers before dispatch. In `prepare_evaluated_resume` use pinned sources for editable runs, revalidating non-source dependencies and inputs normally. Refuse offline `--accept-changes` before planning.
- [x] Require `pytest -q tests/test_live_source.py tests/test_workflow_evaluated_edit_resume_{baseline,accept}.py` to pass including missing or corrupt bundles.
- [x] Commit `feat: pin editable source graphs at launch`.

**Evidence** — `aa12d5aed`, `76ab78331` passed independent review after a
correction to resolved library ownership. The original library remains
read-only when symlinked into the workspace. The pinned graph supplies
its private macro identity even after reinstalling the same code in
another directory. Collected 13 source tests. The source, build,
authority, run and resume selectors passed 176 tests, including both
launch paths and damaged bundles. The coordinator repeated both
relocation and vendoring in a separate package. A closed-path
`--editable --join` run completed two lead turns and one worker, then
replayed with the entry removed, identical memo and zero launches.
The generated comparison against `7b13da4f4` covered 220 programs
(205 accepted, 136 evaluated), 36 scope cases, 80 interaction cases
(70 accepted, 50 replayed) and 58 group cases. No unexplained
differences or changes to 2,245 frozen files. The phase suite follows
integration.

### Task 2. Build and verify the edit origin index

**Files** — Create `tests/test_workflow_lisp_edit_origins.py`. Modify `F/{reader,functions,source_sites,closed/frontend,closed/build}.py` and `E/live_source.py`. Inspect `F/{syntax,macros,compiler,prompts,procedure_specialization,wcc/model,wcc/elaborate,wcc/anf,closed/effects,closed/command_templates}.py` for the propagation points below.

**Interfaces** — Add `build_edit_origin_index(result: ClosedProgramBuildResult, *, root: Path, files: Sequence[Path]) -> EditOriginIndex` beside `build_manifest` in `source_sites.py`. `live_source.py` supplies the pinned inputs and binds the result to its revision. Each row identifies one authored occurrence by revision, logical file and digest, authored owner, form path and exact half-open byte range. It records zero or more checked uses. Executable uses carry actual closed owners and site labels. Pure and elided uses have no executable label.

- [x] In `test_edit_origins`, use the real builds from `tests/test_workflow_lisp_source_sites.py`. Across its prepared owners, the `shared_procedure` fixture has two `WccLiteralAtom`s and the current manifest has no literal rows. `inlined_procedure` has normalized literals positioned at a call. `improve_experiment_proposal` has one perform start shared by three specialized owners. Assert exact authored slices, distinct call and callee occurrences, pure or elided uses without fabricated sites and one edit row with every checked use of a source that lowers multiple times. Include an inline prompt template and Unicode with mixed CRLF/CR.
Use the [compiler design](../design/live_workflow_editing.md#from-a-source-token-to-its-uses) for the distinction between a shared definition and an ambiguous selection.

```python
assert len(index.uses(shared_expression)) == len(expected_uses) > 1
assert {use.owner for use in index.uses(shared_expression)} == expected_owners
assert index.slice(inlined_literal) == authored_definition_bytes
assert not index.editable(ambiguous_origin)
assert original.program.digest == indexed.program.digest
```

- [x] In `test_edit_origin_exclusions`, require refusal for ambiguous macro material, generated Python, read-only sources, external templates, binders and declarations. Exercise an unambiguous authored macro argument and call. Include equal literal values and overlapping normalized positions so either heuristic alone gives the wrong origin. Run `pytest -q tests/test_workflow_lisp_edit_origins.py`. Expect missing index.
- [x] Read the pinned syntax for authored form paths and exact bytes. Convert normalized reader offsets through the UTF-8 and newline decoding pass. Anchor provenance before expansion, track authored macro arguments and calls through expansion and typing, use `authored_direct_calls` for workflow and procedure calls, and follow specialization to actual prepared owners through `prepared_by_key`.
- [x] Preserve pure helper origins separately. In `functions.py`, retain each original occurrence before `_clone_function_expr` replaces its span and form path with the caller's. Keep the expansion frame. With two calls to `bump` check that a selection of the cloned literal resolves to the single definition in both cases and neither caller is replaced.
- [x] Trace WCC elaboration and ANF with `source_sites.py`'s `owner_wcc_bodies` and `WccNodeMetadata.source_span`, `form_path` and `expansion_stack`. Trace inline prompt templates through their own carriers outside `WccLiteralAtom`. At closed projection tie proven uses to the assigned site labels in each owner. Where a fixture demonstrates lost origin, add only the nonsemantic provenance needed at that pass. Require affirmative provenance for a literal origin. Group copies under their one authored occurrence and omit generated or ambiguous material from targets.
- [x] Capture the index at editable launch and refresh it for each accepted revision. Persist it as a private, rebuildable companion keyed by source revision and checked program digest for inspection without compiling. Keep browsing read-only when the companion is missing. The writer may regenerate it from the authoritative pair. Check it against both and verify selected rows against a rebuild before accepting an edit. Refuse stale or forged index data. Keep provenance out of semantic identity and the checked program's execution payload.
- [x] Require `pytest -q tests/test_workflow_lisp_edit_origins.py tests/test_workflow_lisp_source_sites{,_probe}.py tests/test_workflow_lisp_functions.py tests/test_live_source.py` and the shared compiler differential. Compare pre-index and indexed builds for identical program digests, binding and effect identities and closed site labels. Require an independent compiler review.
- [x] Commit `feat: index authored origins across checked lowerings`.

**Evidence** — `7c56f4faf` and `1cd34ad0f` passed independent code review. A separate probe reproduced the first build’s missing enum and parameter origins and duplicate macro and timing uses. The corrected index reports a single use for each tested occurrence, including the binding in the generated owner. The author collected 18 origin cases and ran 736 focused checks. The coordinator also compared generated cases, source owners, explicit builds and the 2,245 frozen files. Python 3.15’s compiler differential against `7b13da4f4` reported zero changed base outcomes. Ruff reported no new or increased F or C901 findings. The index is private to editable admission. No public substitution command is enabled by this step.

### Task 3. Replace exactly one authored expression

**Files** — Modify `F/reader.py`, `E/{live_source,live_sessions}.py`, `tests/test_live_source.py`, `specs/io.md`.

**Interfaces** — Add `splice(bundle: SourceBundle, node: Node, replacement: bytes) -> SourceBundle` in `live_source.py`. Use L2's `resolve(run: Path, selection: str, action: str) -> Node`.

- [x] In `test_imported_literal` select the second identical string after Unicode and mixed CRLF/CR in an imported helper. Repeat with a compound expression and an inline template.

```python
assert raw[first.start:first.end] == raw[node.start:node.end]
assert first.end <= node.start
assert changed == raw[:node.start] + replacement_expression + raw[node.end:]
```

- [x] Run `pytest -q tests/test_live_source.py -k imported_literal`. Expect no splice.
- [x] Resolve selections through the Task 2 index so `project(run: Path) -> Projection` shows all checked uses of the selected occurrence.
- [x] Recheck source revision, file digest, path and selected bytes. Require one `read_sexpr_text` item, splice its span only and reparse to verify siblings. Test token absorption, stale selections, a new out-of-scope name and ambiguous origins.
- [x] Require `pytest -q tests/test_live_source.py tests/test_workflow_lisp_{reader,source_sites}.py` to pass.
- [x] Commit `feat: resolve authored expressions to exact source bytes`.

**Evidence** — `37983d680` and `dfa94e1b3` passed independent review. The first build passed 50 narrow tests and 51 integration tests. An extra navigation probe exposed 33 edit rows to ordinary inspection. Four were numbered. Removing the companion while focused raised repeated selection errors. The correction keeps ordinary navigation independent, shares pinned file bytes and reuses validation positions. Six regressions and 102 adjacent checks passed. With the imported source removed, the coordinator round-tripped all 33 private selections, rejected eight invalid inputs, checked lexical rejection by rebuild and changed one Unicode token without updating the original memo or starting another call. The joined editable example preserved its result and replayed with no dispatch. Generated cases, 2,245 frozen files, the Python 3.15 compiler differential and the changed-file complexity check passed. No public application path is opened here.

### Task 4. Prepare a private candidate

**Files** — Create `C/commands/live_edit.py`, `tests/test_live_editor.py`. Modify `C/commands/join.py`, `E/live_source.py`, `specs/security.md`.

**Interfaces** — Add `edit_expression(original: bytes) -> bytes` in `live_edit.py`. Pass its output to Task 3's splice, then rebuild through Task 1 and regenerate the Task 2 index.

- [x] In `test_editor_save`, use executable stand-ins with quoted arguments, atomic replacement and a symlink swap.

```python
assert edit_expression(original) == saved
assert not temporary.exists()
with pytest.raises(ValueError):
    edit_expression(unsafe_case)
```

- [x] Run `pytest -q tests/test_live_editor.py`. Expect missing editor.
- [x] Offer **Edit expression** only for authorized selections with a snapshot. Otherwise show inspection and offline guidance. Open just the selected bytes in a private directory outside provider worktrees and run directories. Choose `$VISUAL`, then `$EDITOR`, then `vi`. Use `shlex.split` and argv. Reopen without following links, require a regular UTF-8 file whose encoded command fits the writer's 64 KiB frame limit and reject failed exits. Clean up and restore the terminal on every exit.
- [x] Rebuild the entire graph locally without holding dispatch. Preserve entry, target, representation, inputs, interpreter pins, frozen bindings, external manifests and execution policy. Reject added imports, configuration drift and expanded permissions. Keep errors local. For unchanged program digests offer separate diff export only.
- [x] Require `pytest -q tests/test_live_editor.py tests/test_live_source.py` to pass including invalid bytes, oversize, editor failure, shell metacharacters and zero preview launches.
- [x] Commit `feat: preview private expression edits in the navigator`.

**Evidence** — `53c1b86d1` added private selection, edit and source diff preview. The first 96 integration cases passed. Independent review and coordinator reproductions caught a stale private selection after queued input and an unchecked change to the evidence passed to a reviewer. `fd9ac74c4` closes both and permits prompt changes inside a guard without changing the evidence. Re-review approved. The expanded check passed 221 cases. A coordinator used Vi and Neovim in noninteractive edit mode through a real navigator pseudoterminal. Each changed only the copy, showed both versions, restored terminal settings, removed its temporary file and left the run, checkout and call count unchanged. A queued selection after switching views or losing the pinned companion returned to ordinary history. Unproven changes to computed authority can still refuse. Publication is separate.

### Task 5. Hold dispatch and prove full reuse

**Files** — Create `E/live_edit.py`, `tests/test_live_edit.py`. Modify `E/{live_control,live_interaction,live_sessions,parallel,runtime,rebase,replay,machine}.py`, `C/commands/live_edit.py`, `specs/observability.md`.

**Interfaces** — Extend L1's `submit(run_root: Path, command: Control) -> Decision` with hold, cancel and confirm. Add `require_reuse(plan: Plan) -> None` in `E/live_edit.py`.

- [x] Move a completed, effect-free lead scope across a committed effect. Also change a captured allocation or the order of nested scopes. Strict replay must preserve each binding and the positions of its entry and exit in the committed prefix. An unchanged ordinary call sequence alone cannot establish reuse.
- [x] In `test_shared_helper` select iteration four, change a helper used in iteration one and exercise another closed owner of the same source. Verify refusal keeps the prior source and program active and preserves the committed result. Compare a future-only literal. Exercise the protected C8, C10 and agent guards. In `test_hold` race sibling progress, two clients and expiry under virtual time.

```python
with pytest.raises(PlanRefusal):
    require_reuse(helper_plan)
assert require_reuse(future_plan) is None
assert sibling_finished and next_launches == 0
assert expired_at - preview_at == 60
```

- [x] Run `pytest -q tests/test_live_edit.py`. Expect missing hold.
- [x] Send the selection and replacement through L1. Reject restricted worker attempts to hold or confirm with `assert not forged_apply and checkout == original`. Let one proposal request a volatile hold. Report blockers while draining admitted attempts, retries, questions and monitor cleanup. Stop before the next enclosing effect. Require a nonterminal root without pending starts, unsettled coordinators, deferred deliveries, active timers or host requests. Freeze idle lead input and prove identical replayed binding, route and predecessor.
- [x] Re-resolve and rebuild under the writer. Call `compute_plan` with candidate provider I/O. Require strict prefix replay, `record == "rebased"`, `cut is None` and empty cancelled, retired and unproven sets. Preserve C8, C10 and agent guards. Show first conflict, affected uses and explicit fresh rerun on refusal.
- [x] Show final diff, binding, uses, kept calls, new effects, permissions, known costs and next dispatch. Bind confirmation to client nonce, writer generation, run, both source revisions, selection range, current program, full journal prefix digest and length, recipe, policy and C10 token. Recompute before accepting. Service controls continuously. Release on cancellation, error, disconnect, writer loss, terminal race or 60 seconds from preview.
- [x] Require `pytest -q tests/test_live_edit.py tests/test_workflow_evaluated_edit_resume_plan.py` to pass including stale frontier, changed lead and forged confirmation.
- [x] Commit `feat: reserve a safe boundary for future-only changes`.

**Evidence** — `08b6e77b7` introduced the prefix proof. Independent
review caught scope-order, retry and recovery cases. `4139a6237`,
`139d2951e` and `024cb5559` cover matching service receipts, branch
barriers, failed attempts, same-table reads and retained retry chains
after explicit invalidation. The respective checks included 245 + 7,
240 and 209 passes. `b6235a252` preserved the checked skill pin on a
future-only rebuild. Changed or missing skill content failed the proof
and left the run intact. No permit or credential is created by a plan.

`a7cacae88` added holds while the existing writer drains active work.
`40666ce7b` fixed a post-hold dispatch after fatal error, expiration
with a silent client, cancellation during long reproof and parent-only
interruption during child setup and execution. The regressions failed
on the earlier implementation. All 232 hold and child checks and 119
CLI, editor and join checks passed. `5ac9cecc3` covered interruption
while a phased provider awaited submission or natural shutdown.
The first correction copied the prepared attempt and failed same-run
resume. Keeping the original attempt restored exact proof. All 470
checks passed. A separate run passed 78 ordinary recovery tests.


`86cadb7bd` closed two races identified by review. Stop admission runs
before launch. The worker keeps a validated handle for cleanup if a
registration fails. Emergency group and server signalling independently
require a pinned process descriptor and a matching recorded identity.
The signal handler never substitutes an unverified numeric target for
either one. The ten focused interruption cases passed. Two fixtures
now wait for the actual binding or startup condition under load.
The 476 phased, adapter and hold checks passed along with 161 ordinary
signal and CLI tests and nine interactive cases.

At `c6aa50b4a` the terminal rehearsal used Neovim with closed Pi and
Codex stand-ins. It previewed a real edit, held dispatch, cancelled and
ran the original call exactly once. Timed rehearsals inside and after a
lead scope retained six calls, delivered the review, released the guard,
ran the future call once and replayed the same 42 and 39 rows. The Ruff
comparison at complexity 12 found no new or increased findings.

Review required portable coverage of supported and unavailable
operations. At `fd7f0b6b3` a signal-zero capability probe guards the
real group test. Eight targeted checks passed on this host, including
actual termination. Removing both pidfd APIs under test passed seven
and skipped only the real-delivery case. Simulated group failure still
exercised a separate server signal. All 62 module cases passed on the
host. Independent re-review approved. The [interrupt rules](../../specs/providers.md#evaluated-phased-provider-delivery-target-239)
and the [operator guide](../runtime_execution_lifecycle.md#interrupt-a-run)
describe the remaining cleanup obligation.

### Task 5c. Offer recovery commands that apply to pinned source

**Files** — Modify `C/recovery.py`, `C/commands/evaluated.py` if
needed, and the recovery and script retry tests. Align the recovery
table in `specs/cli.md`, the drafting guide and the lifecycle guide.

- [x] Reproduce `effect_input_diverged` with a changed command script
  on a run launched with `--editable`. For both a committed script
  and an unfinished attempt without a clean failure, follow the printed
  acceptance instructions. They currently fail with
  `resume_editable_acceptance`. Exercise a shared file and the dynamic
  timeout correction too.
- [x] Use the recorded launch mode to offer only applicable actions.
  Keep both `--accept-changes` forms refused for editable history.
  A command file is outside the pinned source. Offer to restore it
  before resuming or start a new run from the checkout when the change
  is unproved. Retain a valid explicit invalidation path for committed
  calls where permitted. Respect committed coordinator, repeat and
  shared-file restrictions. Do not suggest an offline edit for a
  source timeout fixed by the run’s snapshot.
- [x] Exercise the printed commands and check history on refusal.
  Collect and run the new cases, `tests/test_cli_recovery_messages.py`,
  `tests/test_workflow_evaluated_script_fix_retry.py` and
  `tests/test_live_source.py`. Keep ordinary recovery unchanged.
- [x] Commit `fix: scope recovery advice to the run's source policy`.

**Evidence** — The first public checks at `9bb33e64c` exercised a committed
script, an unproved attempt and a committed child. Independent review
identified different rules for plan acceptance and explicit invalidation,
a hidden unfinished attempt, the actual pinned rebuild codes and a
timeout derived from a committed child. At `b3c3d4e14` recovery advice
uses the journal's read-only invalidation checks and the shared guard
for unfinished protected commands. `4219b4175`, `728d46dd5`, `4f3d9e98a` and `9f90dcbba` update the recovery
table and both guides. The four modules (the three named here and
`tests/test_workflow_evaluated_provider_timeout.py`) passed all 99
cases across the two revisions. The adjacent invalidation and edit suites passed 156 tests
at `fa94961a5`. Independent shell checks executed the suggested
commands, including an explicit repeat of the chosen protected step,
recovered a parent and child with unchanged history and refused
invalidations across a protected suffix. The child-supplied timeout
launched no worker. A protected unfinished attempt remained blocked
after restoration. The editor cache checks on the preceding change
also caught a stale test wrapper. `23e0472e7` corrected the forwarded
preview offset. All 15 memo checks and the same 10% sample (seed
911185, 3,071 passed, 91 skipped) then passed. These checks used local
commands and closed provider stand-ins.

A second review exposed missing advice after a failed configuration
read, and a timeout with both a committed child and a legal later
supplier. The CLI now retains the original frontend code and span
when a recorded read proves a change. It can offer the later command
even when the first candidate cannot be invalidated. The coordinator
checked that two damaged manifests were identified in read order,
a well-formed manifest missing a command contract could be restored,
and the suggested commands worked with both two and four dependencies.
Invalid UTF-8 and a directory in place of a manifest both retained
`resume_preflight_failed` and offered restoration. The final 65
CLI and live-source checks passed. The [operator
guide](../runtime_execution_lifecycle.md#edit-a-prompt-and-continue)
distinguishes ordinary and editable recovery.
The four adjacent frontend modules passed 213 checks. The Python 3.15.3 compiler comparison against
`7b13da4f4` at `6f88e1469` found no changes to the generated,
compile or digest outputs. The 540 complementary cases included
204 timing programs with no unexpected outcomes. All 2,245 frozen
files matched. The last change extended error handling only. The
coordinator reran the 213 frontend checks and the damaged and unread
manifest cases. At `f1e7ec88d`, the Python 3.11 sample with seed 273629
passed 3,123 tests with 106 skips. The checks found no new Ruff F or
C901 findings and no broken links on the 42 changed pages. An earlier
check at `4f3d9e98a` also verified all 1,675 links into those pages
across 327 documentation files.

### Task 6. Publish once and recover through replay

**Files** — Modify `E/{live_edit,rebase,authority,memo_reducer_lineage,memo_reducer_live,live_interaction,live_control,live_sessions,replay,parallel,runtime,views}.py`, `C/commands/{evaluated,live_edit}.py`, `tests/test_{live_edit,workflow_evaluated_edit_resume_kills}.py`, `specs/state.md`, `docs/{runtime_execution_lifecycle,capability_status_matrix}.md`.

**Interfaces** — Extend `accept_plan` with keyword `source_bundle: SourceBundle | None = None` and retain its `RunAuthority` result.

**Delivery order** — Work in three reviewable changes. Task 6a closes
the retry gap below. Task 6b publishes revisions and runs the apply,
scope and kill checks. Task 6c runs the combined public CLI scenario.
The first check of 6b must still fail for missing publication before
implementing it. All three changes are required for acceptance.

**Task 6a, definite failure before the combined retry** — The timer
tests inject a transient error. The initial public managed worker kept
all transport failures pending. The combined test needs an ordinary
retry while a visit still refers to the previous attempt. Preserve that
test through the public adapter and scheduler. Use only closed stand-ins.

- [x] Demonstrate the missing retry with a fresh direct Codex provider
  through the real CLI. Require a proven close, an ordinary failed
  outcome with a retry time and a new native binding.
- [x] Limit this path to an exact request, thread, started turn and
  keyed user item. Require a single terminal `serverOverloaded` error
  with `willRetry` false, the same error on a failed completion, no
  contrary terminal or delivery evidence, stream exhaustion, successful
  app-server exit and verified process cleanup. Use a private bridge
  receipt with the same identity and a distinct failure exit. Keep
  partial usage incomplete and never persist arbitrary failure text in
  the receipt. Do not infer closure from a stale file during recovery.
- [x] Preserve pending outcomes for missing or contradictory evidence,
  interrupted work, unknown delivery and unverified cleanup. Exercise
  limit, timeout, crossed identity, malformed frame, live descendant,
  missing acknowledgement and late event cases. Prove that attendance,
  repeat policy, remaining budget and allocation still constrain retry.
  Never enable retries of Agent, checker or responder turns.
- [x] Keep the change in `orchestrator/providers/bundled/live_codex.py`
  and `E/live_codex.py` with the existing completion and retry checks.
  Extend the adjacent control or channel only where needed to carry
  trustworthy evidence. Add stand-in scenarios in `tests/fixtures/providers/fake_live_codex.py`
  and focused provider and live CLI tests. Collect and run these plus
  the managed recovery and retry suites. Update the provider contract.
  Record installed support only if demonstrated independently. The
  installed schema alone establishes no failure ordering.

**Evidence for 6a** — Before this change a complete overload report
left one pending worker and no retry. The same public CLI now starts
a fresh native turn after an acknowledged lead answer and steer. A human answer
or a spend cap stops the retry. Missing acknowledgement leaves the
original attempt pending. One retry followed by a second overload
starts exactly two attempts. Resuming a settled success changes neither
the memo nor the launch count. Recovery refuses to infer settlement
from a captured receipt alone.

Review of `d394c216f` found that contradictory root or caller
identity and unmatched user item starts could still allow retry.
Eighteen new cases failed before `811677000`. With the correction,
all 62 focused checks, 437 adjacent provider, retry and recovery
checks and 33 joined and checker tests passed. Using the original
stand-in the coordinator exercised 22 identity cases, 27 protocol
cases and four interaction paths through the CLI. A matching start
and completion allowed retry. A changed item ID, key or text did not.
These use local stand-ins. The installed Codex 0.180.0 schema constrains
the permitted envelopes. No installed-provider overload was induced.

The sample at `55c07e32d` exposed an import of the bundled Codex
adapter during an ordinary Pi Agent turn. Checking the component
installs separately revealed the same dependency when constructing
the managed adapter. `5538a9b88` and `d67aaa558` isolate both paths.
The four package checks passed, including the new installed guard
test. The independent installed CLI ran and resumed a Pi lead in both
full and core plus Pi installations, with one stand-in launch in each.
Core alone returned `provider_adapter_missing` before dispatch.

An adjacent run then reproduced a lost question. The native turn could
close while its question was queued. A denied registration left no
journal request and the original retry check accepted the empty set.
A deterministic regression failed before `2f3bcfc26` and passed after
it. All 375 live checks passed. With six concurrent CLI clients in
separate workspaces, 36 runs and their resumes each made one stand-in
launch and left the unanswered attempt pending. In five of those runs
the turn closed before registration. Independent review accepted both
corrections.
The original sample failed one of 3,277 cases. Repeating seed 598821
at `2f3bcfc26` passed 3,176 tests with 100 skips and one expected
failure. Ruff found no new F or C901 findings. Links on all 42
changed pages and 1,675 links into those pages passed.

**Task 6b, publication and recovery**

- [x] In `test_apply_once` adapt `tests/stand_in_kit.py` for two Claude items and a serial call with an inline literal in an imported helper. Run `--editable`, join during `converse_block`, edit while a sibling finishes, request the hold, release, explicitly apply, disconnect before acknowledgement and reopen without the editor. Compare `kit.sent_as_digested("serial")` by digest with the checked candidate.

```python
assert kit.launches("item0") == kit.launches("item1") == kit.launches("serial") == 1
assert len(records(run, "rebased")) == 1
assert serial_digest == expected_digest and checkout == original
```

- [x] Run `pytest -q tests/test_live_edit.py -k apply_once`. Expect missing publication.
- [x] Recheck Task 5 against the recomputed plan inside `accept_plan`. Publish verified immutable bundle and program before one synchronized `rebased` row with `parent_source_revision` and `source_revision`. Check uninterrupted ancestry from header through every switch, preserving legacy shapes. Reload authority and view, discard frames and resume through checked root replay. Stop dispatch on uncertain sync or view failure and report `change_in_force`.
- [x] Apply two successive edits with the same idle lead. Rebuild historical turns via `program_at` and rotate live selections. Check `assert old_turns_readable and not stale_input_accepted and lead_predecessor == before_switch`.
- [x] Switch twice in one open lead scope, including a return to an earlier semantic digest. Require a single entry and close, one history of service ordinals, preserved turn identities at their original reservations and fresh human authority at each switch. A stale command with the correct predecessor must still fail.
- [x] Extend kill gates through source publication and W1–W5. Require the previous program and source revision before a complete record, referenced artifacts afterwards, ignored orphan artifacts and index companions, refused broken ancestry and unchanged launch counts after recovery. Rebuild a deleted index companion from the recovered pair. Document opt-in, limits and demonstrated scope.
- [x] Require `pytest -q tests/test_live_edit.py tests/test_workflow_evaluated_{edit_resume_kills,lineage_readers}.py` to pass.
- [x] Commit `feat: publish editable revisions through checked rebase recovery`.

**Evidence for 6b** — At `4d371d094` the initial apply, two-switch and
crash-window checks passed. Independent review found a mismatched
intermediate source and program could pass inspection, a long final
proof could disconnect the operator, and an orphan artifact could be
reused without a directory sync. All three reproduced. The coordinator
also reproduced a lost source identifier on return to an earlier
unbound header, four compiler-isolation regressions and a cold history
read that required the compiler. At `9b65bcd3e`, 657 checks passed with
eight workers, including the eight compiler isolation cases, source
selection, LSP and the existing offline acceptance suite. The original
offline run-reference check lost its plan once during concurrent edits.
It passed in isolation and again on a stationary tree.

R2 at `750782460` corrected an additional review finding. Both
`project` and `resolve` now return recorded attempts without the
frontend. With the checkout removed and the compiler blocked, all
three attempts were available after two switches. A real authored
selection from the same run failed closed. Review accepted both fixes.
The focused run passed 285 checks. It also reproduced the unanswered
question failure from 6a on the separate branch before `2f3bcfc26`.
After integration, 36 public runs and their resumes each retained one
unsettled attempt and one launch. In ten, the native turn closed before
question registration.

The integrated `a5b59cf15` passed 763 tests with
`pytest -q -n 8 --dist=worksteal tests/test_live*.py tests/test_workflow_closed_program_isolation.py tests/test_workflow_lisp_source_sites{,_probe}.py tests/test_workflow_evaluated_{edit_resume_kills,lineage_readers,invalidate_smoke}.py`.

The differential at `9b65bcd3e` kept the outcomes for 220 earlier
programs, 36 additional accepted cases and 80 scoped cases. Timing
checks kept all 204 outcomes with 108 guards and 12 timers admitted.
The 58 exports had no unexplained differences. All 2,245 protected
files matched, including 98 frozen recovery files.
All links on 43 changed pages and 1,676 incoming links passed.

A real Neovim terminal applying the guide's edit showed the expected
source and program digests and retained one lead and one author call.
For two identical multibyte literals in a mixed-line-ending import,
only the selected bytes changed after moving the checkout entry and
replacing the checkout import. Two reopens made no calls. A→B→A
preserved three launches on replay, even after deleting the navigation
companion. The same round trip from an original header created using
`19a2a32a8` restored that exact earlier revision. Inspection and resume
both refused the unrelated source C substituted for B. The writer
serviced polling and cancellation during both stages of final checking.
A directory sync preceded the journal append even when all names
already existed.

The W0–W6 cases verified the selected revision, launch counts and
recovery after process death. Injected journal sync and view failures
stopped dispatch. In the open-lead variant a kill at W3 or W5 restored
the old or new program respectively. Four lead turns in one scope and
two workers survived with their original predecessors and ordinals.
An old control failed and replay remained byte-identical. A readiness
check and acknowledged periodic visit survived a confirmed change
inside and outside the lead scope, retaining six commits. The providers
were stand-ins on a closed PATH. These checks cover process failure
and operation ordering. Physical power loss was not simulated.

The broad sample at `d2d0e9257` found a validation-order regression.
A phased provider in a parallel item could reach the edit replay
check before the unconditional `parallel_provider_boundary` rejection.
`48c978791` moved that rejection first. The regression and all 226
phased, edit and recovery cases passed. Repeating the failed sample
with `pytest -q -n 16 --dist=worksteal --sample 10` (seed 47486)
passed 3,021 tests with 97 skips. Ruff F and C901 at 12 found no
additional or increased findings. Links on 43 pages and 1,676 incoming
links from 326 pages passed.

At the same revision the guide's named branches returned `alpha/beta`.
A lead answered one worker question, and a positive check released its
body once. Eight interval runs covered fast completion, steering,
insufficient capacity and a separate skill with a supplied, fixed or
omitted argument. The timed runs used a shorter interval. All provider
routes used closed stand-ins. Replays of the question and timed cases
kept their journals and launch counts.

**Task 6c, public acceptance**

- [x] Collect and run the [combined CLI scenario](2026-12-26-live-workflows-roadmap.md#combined-acceptance)
  in `tests/test_live_workflow_cli.py` against 6a and 6b. Preserve real
  process checks, disposition, retry and durable replay. Use the fake
  elapsed clock only for readiness and periodic scheduling. Retain a
  redacted trace and the usage and launch counts.

**Evidence for 6c** — The combined [CLI test](../../tests/test_live_workflow_cli.py)
failed at `26baa5937`, before publication. At `87eb15548`,
`pytest --collect-only -q tests/test_live_workflow_cli.py` collected
one test and
`pytest -q tests/test_live_workflow_cli.py::test_live_workflow_lifecycle`
passed. The neighboring live checks passed 366 cases.
The independent review improved two assertions on persisted bytes.
The new check reads the recorded `from_offset` and compares the
checkout and header before and after replay. Four simultaneous runs
at `206140828` passed. Three additional repetitions at `4878e19ef` passed,
along with 135 public CLI, phased recovery and invalidation checks.


The trace below omits prompts, run IDs, local paths and native identifiers.
It uses target 2.40 and an explicitly checked `String` publisher.

| Boundary | Observation |
| --- | --- |
| Launch with `--join --editable` | The draft and checks workers held two questions. The lead and the reviewer overlapped those workers in four slots. The guard found no guide. |
| First draft attempt | The lead answer and steer were acknowledged. A confirmed overload closed the attempt. A fresh retry started while the timed visit still named the first turn. |
| Rejoin | The first terminal closed. A new navigator found the failed draft and opened the verified earlier service exchange. The delayed visit expired. No proposal or instruction reached the retry. |
| Drain and confirm | A human answered the passed question. The guide became available and the predicate returned true. One timer closed. Nine commits matched, the scope closed and one rebase recorded both new digests. |
| Kill after journal sync | The writer died before the next view publication. Seven attempts remained in the report. The old token and authored key could no longer apply the edit. |
| Resume and replay | The eighth launch used the updated prompt digest and original operands. Its checked value matched the workflow result. Replay kept the journal, usage and launches fixed. |

The eight calls comprise two draft attempts, one checks worker, two
lead service turns, one reviewer, one predicate and one publisher.
Before the restart the report counted 45 input, 14 output and 16
cache-read tokens. The total rose to 55, 17 and 18 with no cache
writes, including 9, 3 and 6 across the two lead turns. The
simulated cost rose from USD 0.00001166 to USD 0.00001418.
The failed attempt remained partial, with no unknown attempts.
These are fixture counters. The CLI used pseudoterminals, process
checks and journal writes. Only elapsed scheduling and the W5 stop
used injected hooks. All providers were stand-ins on a closed path.
The [results plan](2026-12-26-live-results-plan.md) owns the 2.41
repeat with implicit text.

## Integrated verification

Independent review of `cfad3ab38..389d9e6c8` and the corrections
through `8a2aff7be` closed six issues. The stopped-run notice now
distinguishes a changed checkout from an editable run pinned to its
snapshot. When a selected turn closes, the navigator drops its stale
selection. The final preview lists the work that can actually start,
including entry into a lead scope in either branch order. After a
switch, admission distinguishes the retained group from a later group
with the same label. A missing origin trace preserves retirement
diagnostics. The process tests leave timed subprocess waits usable on
Python 3.15.

At `8a2aff7be`, 419 adjacent tests passed. Independent CLI probes used
the printed recovery commands, compared the next dispatches to actual
starts and repeated same-label groups and maps through a W5 stop,
resume and a second replay. Three concurrent runs of
`pytest -q tests/test_live_workflow_cli.py::test_live_workflow_lifecycle`
passed. The README examples compiled to the same programs as their
linked sources. The drafting guide checks reproduced the documented
slot error, ran both branches, exercised the guard and timed calls,
and applied an edit in Neovim. The provider cases used stand-ins.

Against `7b13da4f4`, the generated, compile and digest comparisons
from `python -m scripts.ci.checks compiler` found no changed outcomes.
The additional generated checks covered 220 ordinary, 36 interaction,
80 scoped and 204 timing inputs. All 58 tracked exports kept their
outcomes, including 40 checked calls in the 12 successful builds.
All 2,245 protected files, including 98 recovery files, were unchanged.
The 10% sample with seed 254166 passed 3,147 with 83 skipped and one
expected failure. Ruff found no new or increased F or C901 findings
at complexity 12. The link check covered 43 changed pages and 1,676
incoming links from 326 other pages.

### Findings during verification

Two release gates caught edit races at `8a2aff7be`. The CPython
3.11 commit check lost the status stream during an idle lead edit
(3,887 passed, one failure and one skipped). Python 3.15 passed 3,888
with one skip on this run. It had lost the stream at a different
preview in an earlier run. Injecting delays at result append and rebase
sync exposed the 800 ms queue timeout on a read-only status query.
`e34b66e7e` and `9fe23f1f3` give that query a single 3.8 s deadline
including queue time. Late replies are discarded. Mutations retain
800 ms for admission, up to 3 s after admission and one submission.

The full 3.11 suite also found a valid hold refused immediately after
an invalid request (31,085 passed, one failure, 1,022 skips and two
expected failures). A synchronized check reproduced this on cancellation
too. `eea9d694c` allows bounded cleanup of the exiting session after the
peer has disconnected. A connected or half-closed peer retains its place.
A stalled cleanup still refuses a second owner. The writer retains
exclusive control. Both corrections passed independent review. The
handoff had 187 passing adjacent checks on 3.11 and 13 on 3.15.
Separate probes on both interpreters verified acceptance at 2.2 s,
refusal beyond 3.8 s and immediate handoff after a terminal disconnect.

At `eea9d694c`, the 10% sample passed 3,064 with 118 skipped (seed
281438). Three concurrent lifecycle runs passed. The README, drafting
guide, terminal editing, 540 generated cases, export and protected-file
checks passed again. The commit gates each passed the 524 release
contract cases.

The 3.15 changed-module check at `eea9d694c` passed 3,895 with one
skip. The 3.11 check passed 3,894 with one skip and one failure in
`test_public_retry_after_turn_closes[steer]`. After the second steer
was acknowledged, the answer produced a connection diagnostic and
no proposal. Nine instrumented runs of the original build and three
of the corrected build passed. The cause of this diagnostic remains
unconfirmed.

Separate synchronized runs on both versions exposed a stale response
when a steering acknowledgement arrived after a headless client read
the journal. The writer and the open question had not changed.
`b9ab1df2b` separates the workspace-bound generation query from
the inspection rights for an exact prefix. The writer still validates
the selection and decides once. Both interpreters passed 144 adjacent
tests. Independent socket probes confirmed a winning answer without
retry, an identical decision for the same nonce and rejection of a
conflicting payload. The old report prefix still grants no rights.

The 3.11 unsampled run at `eea9d694c` passed 31,092, skipped
1,022 and had two expected failures and one failure. All selection
assertions in `test_queued_selection_cannot_cross_views[expressions]`
passed. Shutdown timed out after 10 s. The usage record appeared
when the 300 s worker deadline expired. A separate reproduction on
3.11 and 3.15 at `b9ab1df2b` delivered a termination signal to a
helper thread. A stack dump placed the writer in a queue wait of
about 299 s. The main thread handled the signal only on a second wake.

At `b014f8486`, the main thread limits each blocking queue wait
to 100 ms while retaining the original deadline. Zero-time polls, the
timer clock and background writers keep their existing behavior.
Independent review accepted the fix and its regression. The adjacent
3.11 run passed 276 tests. The focused 3.15 run passed seven. Separate
public CLI probes on both versions delivered HUP, INT and TERM from a
helper during a pending question and TERM during a turn with no question.
All eight writers exited with 128 plus the signal number in 171–244 ms
after delivery. The provider PID disappeared. The question or turn
remained pending with no commit or terminal. The previous status, handoff
and nonce probes passed on both versions.

The 10% sample passed 3,090 tests with 98 skips (seed 644919).
Three concurrent lifecycle checks, CLI recovery, both README examples,
the drafting guide through 17.9 and the Neovim replacement passed.
The CLI compiler differential across `generated.json`, `compile.json`
and `digests.json` again found no changes against `7b13da4f4`.
All 540 additional inputs retained their outcomes. Of 220 ordinary
cases, 205 built and 136 evaluated. All 36 interaction cases built.
Of 80 scoped cases, 70 built and 50 replayed. Of 204 timing cases,
108 guards and 12 timers built. The 58 exports and 2,245 protected
files also matched. All 43 changed pages and 1,676 incoming links passed
the link checks.

### Delivery when a response is late

At `b014f8486` the two changed-module checks overlapped the 16-worker full suite
on the same volume. Each passed the 524 release checks and 3,896
changed-module cases, with one skip and one failure. Python 3.11
failed in `test_public_retry_after_turn_closes[answer]`.
Sixteen traced concurrent retries with the steering
variant passed. In the 3.11 answer variant, the second request's retained
journal contained one proposal, `won` and `offered`. The second stand-in
had not recorded the reply when the caller stopped the writer.

Controlled delays during the proposal and decision reproduced the
connection diagnostic on both Python versions. At 700 ms per append
the client received `won`. At 1.74 s per append the listener's three
seconds elapsed after the proposal and before the durable decision.
The CLI returned 2 with no disposition. The writer completed the decision,
the stand-in saw one reply and an identical command with the same nonce
returned that decision. Replay launched nothing. This accounts for the
observed behavior under slow writes without proving the cause of either
original failure.

The Python 3.15 failure was the intentional expiry case of
`test_joined_conversation_shows_exact_operator_outcome`. The terminal
reported unknown delivery. The recorded frontier advanced from 7,104
to 7,481 bytes at the worker's turn binding. No operator turn followed.
In a separate public terminal reproduction, delaying command handling
by 1.3 s exhausted the 800 ms admission window and produced the same
notice. The writer discarded the late command. With zero injected delay
the same writer queued the conversation and showed expiry. Neither
case launched an operator turn or changed replay. Both passed on 3.11
and 3.15. They demonstrate the handling of a late request. We did not measure
the original delay directly.

Independent review confirmed the difference between a command
that has already won and one that misses admission. In the original
3.15 run a volatile queue entry could also have expired before its
first durable reservation. That would leave no operator record.
This build warns on a lost response and never resubmits. It cannot
follow a conversation whose queue response was lost. The
[successor client](2026-12-26-live-results-plan.md) addresses that
visibility gap. Interaction liveness is checked before recording the
offer. A slow synchronous write can cross the deadline before native
delivery. The check does not guarantee a native send time.

### Local recovery build

At `b014f8486`, the five affected CLI cases passed unchanged on both
interpreters. We repeated
`python -m scripts.ci.checks commit --base "$(git rev-parse main)"`
against `7b13da4f4` without the simultaneous 16-worker suite.
CPython 3.11.18 and 3.15.3 each passed all 524 release checks and
3,897 changed-module tests with one skip. We made no timing or
assertion changes between these runs. Heavy I/O can still expose
the bounded response windows described above.

On Linux with CPython 3.11.18,
`python -m scripts.ci.checks release --retain-distributions`
passed six package installs and ten frozen recovery cases.
`pytest -q -n 16 --dist=worksteal` passed 31,095 with 1,022 skipped
and two expected failures in 1,485.35 s. The exclusions and expected failures comprised
914 historical campaign cases, 89 live or infrastructure opt-ins,
nine guarded provider calls, three unavailable sealed environments,
one host prerequisite and eight other prerequisites or expected failures.

We installed the retained artifacts in six separate environments
(full, core and core with Pi from wheel and source). Each passed
`pip check` and the ten recovery cases. The full wheel also passed
six recorded editing baselines, the combined CLI case and seven
next-dispatch previews from a tests-only export. It handled HUP,
INT and TERM during a question and TERM during a turn in 187–211 ms.
The child exited and each pending state survived. Compile, dry-run and
run accepted the current parent and child pair. Five prior, future and
mixed combinations refused without publication. Four checked turns in
one Agent session retained their ordinals, output and digest after a
normal run and four separate stops before or after recording the result.
Neither recovery nor replay added a dispatch. The providers were stand-ins.

The annotated local tag `archive/last-2.40-b014f8486`
(`b81932217592bf2c260de67c54834a082f9a32df`) points to
`b014f8486934ac7cc801f72bcd85ad06b9d694a4`. Its package is 0.4.1.
Use the [recovery instructions](../release_runbook.md#verify-the-installed-wheels-and-rehearse-rollback) for the
compatible source and installation. These hashes identify the local
Linux 3.11 release check's artifacts. Rebuilds can differ.

| File | SHA-256 |
| --- | --- |
| `orchestrator-0.4.1-py3-none-any.whl` | `b9ebfb64e5f9d6a09e6dc5312ee50ea667fe957c4aed5c9cd73de431679dde12` |
| `orchestrator-0.4.1.tar.gz` | `8f17aca63880f86cf74e22d0444d41e02a9e636c0fb2682c9d7f2cf2c6fb6662` |
| `orchestrator_core-0.4.1-py3-none-any.whl` | `c3cf2a915a9ee1c11a6c8e565a8368b7a9f2789ffad35913003904efb81fe365` |
| `orchestrator_core-0.4.1.tar.gz` | `66a1e33cb816a41b1a150128b04fc99ba0e2b4936b23d84bed04397c4696a73e` |
| `orchestrator_pi-0.4.1-py3-none-any.whl` | `b9d2ceb6d4488f32aa0182ff87261784e115aec1dd37e6b99b0ac7896cacb2a5` |
| `orchestrator_pi-0.4.1.tar.gz` | `6339067ce23a1ccfb2f2fc9f2567ea5a516c9704e374c081bfb929804bf635d6` |

One diagnostic limit remains. A registration exception before task
start can leave the optional `phases.jsonl` audit without a final
entry. The operational receipt still records the abort. No physical
power loss was tested.

Hosted checks, the isolated provider runner and publication remain
outside this local verification. No public tag or package was published.
See the [adapter ledger](2026-12-26-live-provider-compatibility.md)
for installed provider evidence and unqualified actions.
