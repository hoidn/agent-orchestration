# ORC structured concurrency implementation plan

> **Implementation record.** Tasks 1–7 passed independent review through
> `e93f64b1f`. Checkmarks track delivered behavior. Test names, internal
> signatures and commit titles below are the original implementation sketches.
> The [current design](../design/workflow_lisp_structured_concurrency.md)
> describes the supported scope.

**Goal** — Let one continuing reviewer decide when a consistency pass is useful
while a writer keeps working. The operator should never have to remember to
start the review or relay the writer's progress.

**Architecture** — The frontend expands one convenient form into two checked
branches. The evaluated coordinator owns the clock, evidence and journal.
Provider workers can overlap, while the reviewer keeps its own native session.

**Tech stack** — Workflow Lisp, Python, the existing evaluated executor,
session adapters, memo journal and pytest provider stand-ins.

**Design** — [Structured concurrency in ORC](../design/workflow_lisp_structured_concurrency.md).
The [sequential replay](../../experiments/consistency_decisions/observer/observer.orc)
remains runnable as written.

## First working example

```lisp
(with-observer (monitor :every "5m" :max 4)
  "Run $consistency-quality-pass if warranted."
  (writer (write-guide :brief brief)))
```

Here `writer` resolves to a noninteractive provider and `monitor` to a persistent
agent allocated before the group. The equivalent explicit wiring, given
`(defrecord Observed (value String) (reviews List[String]))`, is

```lisp
(parallel
  ((work (writer (write-guide :brief brief)))
   (reviews (watch (ctx work) :every "5m" :max 4
              (monitor "Run $consistency-quality-pass if warranted." :context ctx))))
  (record Observed :value work :reviews reviews))
```

**First proof** — Hold review one open. Have the writer make another change
and finish. Release the reviewer. The same session must receive only the
remaining evidence and completion on turn two. The join must return the
writer's saved result and both replies in order. A serial implementation
cannot pass this test.

**Scope tradeoff** — Start with one shareable string result and a single
reviewer turn per visit. This leaves a whole `execute-plan` body, independent
heterogeneous branches and multiple observers for later. Tasks 1–6 deliver
the first example. Task 7 separately extends the source to a sequence.
Independent fan-out can ship separately without blocking either milestone.

## Global constraints

- Preserve target 2.40 under [Targets and identity](../../specs/versioning.md#targets-and-identity)
  only while existing programs keep their meaning and identities. Version the
  new group shape locally. Keep old artifacts readable and ordinary runs resumable.
  Stop and apply the versioning rules if a compatibility check fails.
- Keep `list/map-effect :parallel`, ordinary calls, agent ownership and
  [native recovery](../design/workflow_lisp_agent_sessions.md#persistence-recovery-and-invalidation)
  intact. No detached jobs, concurrent writers, host input, nested groups,
  child runs, Git polling or workflow-specific helpers.
- One positive literal interval and one positive literal visit cap. Use finite
  timeouts, charge every attempt and reserve the last visit for completion.
  A spend stop wins. Show incomplete review and preserve the writer's result.
- Use [agent stand-ins](../../tests/agent_session_shims.py) with
  `install_agent_shims` and `closed_path` for every provider subprocess in tests.
  Assert identities, dataflow and outcomes. Never match instruction wording.
- Keep new forms out of public execution until preflight, isolation and
  recovery work together. Use internal fixtures through Task 5.

## Review focus

| Case | Required outcome | Task |
| --- | --- | --- |
| Existing procedure named `watch` or a local role shadows a provider | Preserve resolution and old program identity | 1, 3 |
| Forged checked program points a visit at another group | Reject before launch, including transitive aliases | 3 |
| A tool tries to replace a file through a symlink | Writer's workspace stays unchanged | 2 |
| Completion arrives during a busy tick with the cap nearly spent | One final visit with the tail, no queued ticks | 4 |
| Crash after native append but before the commit | Reconcile the same input or block visibly | 5 |

## Execution order and file map

Tasks 1 and 2 can proceed independently. Task 3 uses the call lowering from
1. Task 4 combines 2 and 3. Then do 5 and 6 in order. Each task lists the
files it owns relative to its stated directory. Test paths start at the repo root.

For each task, collect new tests with `pytest --collect-only -q <module>`,
then run `pytest -q <module>` before implementation and check the indicated
failure. Run the same selector and the named regressions after the change.
Review the diff and commit only that task's files when green. Use tmux for
long runs. Apply the merge checks below to each batch.

---

### Task 1 — Make agents and providers callable

**Files** under `orchestrator/workflow_lisp/` — `expressions.py`, `syntax.py`,
`typecheck_effects.py`, `typecheck_agents.py` and `form_registry.py`.
Extend `tests/test_workflow_lisp_prompt_values.py` and
`tests/test_workflow_evaluated_prompt_values.py`.

- [x] In `test_callable_agent_matches_provider_result` pair `(reviewer (review :doc draft))` with
  `(provider-result reviewer :prompt (review :doc draft))`. Compare inferred
  type, effect site, closed operands, rendered inputs and resume behavior.
  Add literal, imported provider, shadowing and invalid prompt cases. Confirm
  that a bare agent call currently fails.
- [x] Resolve the operator in the existing lexical environment. Preserve
  procedures and bound `std/ask` roles. Lower a resolved Agent or Provider
  application to `ProviderResultExpr` with the caller's source span.
  `Prompt[R]` yields `R`. A literal uses a zero-fill string prompt.
  Preserve effect restrictions, including hidden effects in macros.
- [x] Run both modules and `tests/test_workflow_lisp_agent_turn_admission.py`.
  Commit `Lower callable agents and providers through provider-result`.

### Task 2 — Prove the adapter can observe and inspect safely

**Files** under `orchestrator/providers/` — `session_transport.py`, `types.py`,
`registry.py`, `executor.py` and the applicable isolation backend. Trace launch
through `orchestrator/workflow/evaluated/{providers,agent_turns}.py`.
Create `tests/test_observer_adapter.py`.

- [x] In `test_progress_before_exit` feed fragmented session events with a second session, wrong identities,
  private reasoning, tool arguments, output and operator input. Require only
  eligible progress and tool names from the authorized attempt. Prove that
  a progress event arrives before process exit.
- [x] Add an optional `on_progress: Callable[[str, str], None] | None = None`
  to `CodexExecJsonlAccumulator` and forward it through the launch path.
  Emit only `("progress", text)` and `("tool", name)` after checking the
  session. The coordinator stamps each accepted event with
  `(activation, effect, attempt, sequence)`. Never scrape `activity.txt` or
  forward a tool summary containing arguments. Keep existing displays intact.
- [x] Use the trusted local Codex read-only tool sandbox on initial and
  resumed turns. Check that a reviewer can inspect changing files and that
  the CLI saves the final answer for ordinary typed validation.
- **Scope decision.** The owner prioritized a working local reviewer. We
  deferred the proposed separate workspace, session, journal and credential
  isolation. The local host and writer are trusted. Read-only tools do not
  guarantee confidentiality.
- [x] Document the trust boundary in the adapter contract. The writer
  retains its existing host authority. Separate scratch does not protect
  reviewer state from an unrestricted writer. Use only trusted writers
  under this profile. Task 5 tests detection of native session divergence.
- [x] Run the new module and `tests/test_attempt_activity_stream.py`. Record
  the supported adapter and platform in the test matrix. Commit
  `Expose scoped progress and enforce reviewer access at launch`.

### Task 3 — Bind evidence in the checked group

**Files** under `orchestrator/workflow_lisp/` — Task 1 files plus `typecheck_dispatch.py`,
`wcc/{model,elaborate,anf,analysis,hygiene}.py` and
`closed/{program,effects,agent_effects}.py`. Under
`orchestrator/contracts/closed_program/` update
`check.py`, `check_agents.py`, `node_walk.py` and `sites.py`.
Create `tests/test_workflow_lisp_observer.py`.

- [x] In `test_observer_expansion` compile both examples and the explicit typed turn
  `(provider-result monitor :prompt (consistency-check) :context ctx)`.
  Compare source/consumer links, return fields and effect sites modulo source
  locations and record names. Check that existing procedure names still work.
- [x] Elaborate `with-observer` hygienically into the restricted `parallel`
  shape shown above. Build a hygienic `RecordTypeRef` with fields `value: String`
  and `reviews: List[R]` following the compiler-owned record pattern in
  `typecheck_run_ref.py`. Test projecting both fields into a declared output.
  Only the pure join can read finished sibling results.
- [x] Give the checked group a version, source and reviewer sites, interval,
  cap and pure join. Resolve `work` specially only in the source slot of
  `watch`. Bind `ctx` as an immutable `Observation` tied to that site.
  Encode a reference on the direct agent turn. The evaluator supplies its
  bytes at each visit. Do not serialize a general-purpose context value.
- [x] Require exactly one use as `:context ctx`. Reject strings, prompt fills,
  capture, aliases, escape, stale bindings and the retired portable `Context`.
  Preserve existing refusals for ordinary `:context` and `:capture-context`.
  Reject invalid bounds, shared agents, effectful joins and unsupported bodies.
- [x] Mutate closed artifacts to cross-wire sites, forge ownership through a
  helper, or bypass the cap. Recheck all invariants on read-back. Run the new
  module plus `tests/test_workflow_lisp_{provider_context_types,provider_context_values,parallel_map_closed}.py`.
  Commit `Check scoped observation bindings and lower both observer forms`.

### Task 4 — Run the writer and reviewer concurrently

**Files** under `orchestrator/workflow/evaluated/` — `machine.py`, `runtime.py`,
`parallel.py`, `effect_inputs.py`, `agent_turns.py`, `prompts.py`, `spend_cap.py`
and new `observer.py`. Create `tests/test_workflow_evaluated_observer.py`.

- [x] Write `test_writer_finishes_during_review` using a fake monotonic clock,
  process barriers and bounded waits. After emitting `a`, the writer waits
  for the first review to start before emitting `b`. Block that review until
  the coordinator records the writer's commit. Release all barriers on
  test teardown, including on timeout.

  ```python
  assert reviewer_started.wait(timeout=5)
  assert writer_committed.wait(timeout=5)
  assert not reviewer_released.is_set()
  reviewer_released.set()
  result = run.result(timeout=5)
  assert result == {"value": "saved", "reviews": ["defer", "finding"]}
  assert [turn.event_ids for turn in turns] == [["a"], ["b"]]
  assert [turn.final for turn in turns] == [False, True]
  assert turns[0].session_id == turns[1].session_id
  ```

- [x] Add reversed completion, idle ticks, simultaneous tick and finish, overflow, `:max 1`,
  early finish, insufficient capacity and spend stop.
- [x] Register both siblings before starting the writer. Extend
  `ParallelCoordinator` to service a checked group and dispatch `agent_turn`
  as well as `provider` on workers. Keep preparation and publication on the
  owner thread. Limit overlapping pending starts to registered siblings in
  `_ensure_effect_can_start`. Retain the existing map and child-run checks.
- [x] Implement `next_visit(state: ObserverState, *, tick: bool) -> Literal["interim", "final"] | None`
  in `observer.py`. The coordinator handles the first three terminal states
  before calling it. Start the clock at source launch. An idle reviewer holds
  no worker slot. Skip missed intervals and never queue a catch-up turn.

| Input, in priority order | Action |
| --- | --- |
| Fatal interruption or exhausted budget | Stop dispatch and reconcile outstanding work |
| Writer failed permanently | Drain the active turn and fail without a success visit |
| Reviewer failed | Let the writer finish, save its result and fail the join |
| Writer succeeded | Stop ticks, drain any active visit and deliver one owed final visit |
| Tick, idle, new evidence and at least two visits left | Freeze an interim visit and dispatch it |
| Other tick | Do nothing |

- [x] Keep one bounded buffer of complete events. Start with a proposed
  16 KiB UTF-8 evidence limit per visit. Keep the newest events that fit,
  reserve room for completion metadata and mark omissions, oversized results
  and recovery gaps. Exclude reviewer activity at ingestion. Reuse the same
  frozen bytes in the digest and prompt. Extend `resolve_turn_input` with
  keyword-only `observation: bytes | None = None`. Prepend the evidence
  once at prompt assembly without changing the result contract.
- [x] Run the new module and `tests/test_workflow_evaluated_parallel.py`.
  Commit `Run a bounded reviewer alongside a live source call`.

### Task 5 — Recover exactly the visit that was due

**Files** under `orchestrator/workflow/evaluated/` — `observer.py`,
`memo.py`, `memo_reducer.py`, `memo_reducer_agents.py`, `agent_turn_recovery.py`,
`replay.py`, `resume_prefix.py` and `rebase.py`. Create
`tests/test_workflow_evaluated_observer_resume.py`.

- [x] In `test_resume_observer_at_cut` inject stops before and after freeze, native append, typed commit,
  settlement, writer completion and final dispatch. Compare replay with an
  uninterrupted run. Include an interim turn still pending at writer exit.
- [x] Persist activation, ordinal, reason, exact rendered input, source
  ranges, cursor, omissions and predecessor before sending. Bind them to
  the attempt digest. Count each frozen ordinal once. Advance the cursor
  with the typed commit and derive remaining budget from durable records.
- [x] Couple successful writer completion to a durable residual batch.
  If an interim turn is pending, record the tail after its frozen range.
  Settle that turn before consuming the tail. If the writer commit survives
  without the tail, recover the validated result and signal a gap.
- [x] Reconcile native receipts first. Permit existing first-turn bootstrap
  recovery. Block an uncertain continuation. Never dispatch a settled visit
  again. An open scope resumes without catch-up ticks. A closed successful
  scope owes at most its final visit. Mark lost buffered activity.
- [x] In `test_writer_advances_reviewer_session` have the writer stand-in
  append a foreign turn between visits. Require `_head_or_refuse` to report
  `agent_session_diverged` before another dispatch. Preserve the writer's
  result. Reuse the foreign append fixture from
  `tests/test_workflow_evaluated_agent_consumer_smoke.py`.
- [x] Reject orphan visits, changed input digests and edits or invalidation
  that remove committed agent turns. Check incremental and full reduction
  agree. Verify no surviving worker after interruption. Run the new module
  and `tests/test_workflow_evaluated_{agent_turn_recovery,parallel_kill_resume,parallel_invalidate,memo_incremental}.py`.
  Commit `Journal observation inputs and recover the owed visit`.

### Task 6 — Ship the one-call example through the CLI

**Files** — `orchestrator/cli/commands/evaluated.py`,
`orchestrator/workflow/evaluated/{runtime,views,agent_views}.py`,
`orchestrator/workflow_lisp/form_registry.py`, new
`experiments/consistency_decisions/observer/live.orc` and
`tests/test_workflow_evaluated_observer_cli.py`.
Update `experiments/consistency_decisions/README.md`,
`docs/{capability_status_matrix,lisp_workflow_drafting_guide}.md` and
`specs/{dsl,providers,state,observability,security,cli,versioning}.md`
where behavior changes.

- [x] In `test_live_observer_cli` run the proposed example from a temporary
  workspace through `python -m orchestrator` with stand-ins. Exercise
  `run --dry-run`, `run`, `report` and `resume`. Use a short test interval
  and the same barriers as Task 4. Have the reviewer defer once and report an unresolved
  contradiction on completion. Verify session continuity and exactly two
  committed turns without asserting prompt text.
- [x] Show source, recipient, shareable data classes, file access and cap
  before launch. Refuse unsupported profiles, timeouts or insufficient
  overlap capacity before the writer starts. Show committed reviews as
  provisional until join and distinguish failure from an empty finding.
- [x] Enable only proven adapter/profile combinations. Keep the sequential
  replay available. Document that shared progress can contain sensitive
  prose and that file contents can change during review. Link the example
  from the guide and distinguish implemented scope from proposed extensions.
- [x] Run the CLI module with both spellings and verify completed resume
  sends no calls. Commit `Expose one-call consistency observation through the CLI`.
  Run the merge checks on this commit.

### Task 7 — Follow the whole expression

**Files** — Extend Tasks 3–5 in their existing files. Add
`tests/test_workflow_evaluated_observer_scope.py` and update the example,
guide, matrix and affected contracts from Task 6.

- [x] In `test_final_visit_follows_pure_return` run two authors, a failing command, its successful retry and a pure
  final expression. Confirm the single-call restriction refuses this first.
  Add an unrelated activation and a retry that exhausts its budget.
- [x] Admit sequential provider calls, commands and retries with checked
  descendant ownership. Tag step outcomes and stale attempts. Preserve one
  clock, reviewer, cursor and cap across changes of author.
- [x] Persist scope completion, final value and remaining batch at expression
  return. Interrupt on both sides of that boundary. Verify that the last
  effect alone cannot cause a final visit and that recovery delivers exactly
  one final visit on success. Retain all other exclusions.
- [x] Run the scope module and all observer modules. Update public examples
  to show the supported sequence. Commit
  `Observe sequential work through retries and pure completion`.

## Verification record

The CLI stand-ins overlapped a writer and reviewer, delivered the remaining
evidence to the same session, and resumed completed runs without another
launch. The final scope selector passed 208 tests and the tooling selector
passed 72. Sample seed 101412 passed 2,958 tests and skipped 104. On Linux,
all 736 previous compile results and 57 digests matched `main` at
`6d3b43336`. Both new examples compiled. The generated comparison covered
44 cases plus two name collisions. No subscription calls were made.
An integration check caught an interim review triggered by a start event
alone. The scheduler now waits for actual progress or an outcome and includes
the start in the next evidence batch. Eight regression cases cover the change.
See the [combined suite results](2026-12-13-pi-provider-parity-plan.md#integration-evidence)
for the Pi integration and remaining baseline failures.

These checks establish scheduling and recovery behavior. The supervision
comparison below remains open.

## Merge checks and evidence

- [x] Run the task selectors, then `pytest -q -n 16 --dist=worksteal --sample 10`.
  Use `pytest -q -n 16 --dist=worksteal` once at line completion and at
  release or roadmap phase gates.
- [x] For compiler changes, generate paired long and short programs covering
  prompts, names, imports and invalid operands. Compare accepted long forms
  on `main` against both spellings on the branch, including effect identities.
  Separately run `bash scripts/invariants/inv.sh main "$base"` and
  `bash scripts/invariants/inv.sh HEAD "$tip"` with distinct temporary output
  directories. Compare `digests.json` and `compile.json` for existing inputs.
  Investigate each difference. Obtain independent review before merge.
- [x] Run `git diff --check` and `python -B scripts/check_doc_links.py` on the
  touched Markdown paths. Record test outcomes, limitations and unsupported
  platforms with the implementation.

## Does it save supervision?

Passing the CLI test establishes concurrent execution and delivery. It leaves
the value of interim review open. In a separate
[consistency trial](../superpowers/specs/2026-12-12-intervention-design.md#a-consistency-observer-alongside-the-primary-agent),
compare `:max 4` with `:max 1` using the same reviewer, task, access and
equivalent evidence. Also record how often an operator had to request or
relay a pass manually. Count premature interventions, unresolved reader
errors, priced tokens and delay after handoff. Credit prevention only if a
finding led to action before the mistake mattered.

This plan uses no live provider calls. Before a paid comparison, record
models, effort, caps and actual usage in its experiment ledger and apply
the repository's task qualification and evaluator calibration rules.
