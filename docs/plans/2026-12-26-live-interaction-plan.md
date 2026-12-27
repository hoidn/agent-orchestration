# Scoped Questions and Directed Steering Implementation Plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Let two workers ask a shared lead questions while an operator can answer either request and the lead can steer only an exposed attempt.

**Architecture** — Extend the evaluated machine with scoped routes and named branches. The existing coordinator owns admission and journal writes. Adapters perform I/O outside the writer, which keeps processing events while a native call waits.

**Tech Stack** — Workflow Lisp, Python, Unix sockets, evaluated memo, pytest and subprocess stand-ins.

**Spec** — [L1 interaction design](../design/live_workflow_interaction.md) and [parent proposal](../superpowers/specs/2026-12-26-live-workflows-design.md#questions-and-the-lead).

## Global Constraints

- The [headless recipe](../lisp_workflow_drafting_guide.md#175-questions-and-steering) covers the admitted profiles. Keep [durable host input](../lisp_workflow_drafting_guide.md#durable-host-input) and [one-call observation](../../specs/dsl.md#one-call-observation-target-240) separate.
- Additive at 2.40 only with unchanged accepted program meaning, identity and replay. Keep version 1 observation, batch and ordinary chat intact. Use explicit result contracts independently of L5.
- L2 owns navigation, L3 timers and L4 edits. None is needed for L1. Dynamic routes make responders harder to infer from helper source, so report them per call.
- Work from the repository root. Install stand-ins and use `closed_path(...)` from `tests/agent_session_shims.py` for all provider subprocesses. No real providers or spend.
- For every new or renamed test run `pytest --collect-only -q MODULE` before the narrow selector. Commit only the named task hunks. Follow [shared verification](2026-12-26-live-workflows-roadmap.md#verification) at merge and phase gates.

## Review Focus

1. Two map items with identical labels must never accept one another's controls.
2. Two paused workers must leave the writer and responder able to progress.
3. A superseded response may advance session history exactly once.
4. A reply lost after send must leave continuation blocked until proven.
5. An approval disguised as a choice must stay outside delegation.

---

Use `F` for `orchestrator/workflow_lisp/`, `C` for `orchestrator/contracts/closed_program/`, `E` for `orchestrator/workflow/evaluated/` and `P` for `orchestrator/providers/`.

**First proof** — Start with the executable scenario in Task 7. Record the initial failure, then build Tasks 1–6 against narrow tests. Include the CLI scenario in the Task 7 commit. Require simultaneous open requests, outward pass, human takeover, completion during a delayed steer and identical replay before expanding coverage.

### Task 1. Check routes and named branches

**Files** — Create `F/live.py`, `C/check_live.py`, `tests/test_workflow_lisp_live.py`. Modify `F/{form_registry,expressions,expression_traversal,typecheck_dispatch,typecheck_effects,typecheck_agents}.py`, `F/wcc/{model,elaborate,anf,analysis}.py`, `F/closed/{build,agent_effects}.py`, `C/{check,check_agents,node_walk,sites}.py`, `orchestrator/planning.py`, `specs/dsl.md`.

**Interfaces** — Lower `(with-lead agent body)` to `lead-scope` returning the body type. Lower named `parallel` to ordered `par-group` version 2, with `(expose call)` on a direct provider or agent site.

- [x] In `test_checked_scope`, use `tests/workflow_lisp_closed_program_helpers.py::build` with the L1 example and inspect the reloaded artifact using `groups` from `tests/test_workflow_lisp_observer.py`. In `test_scope_forgery`, corrupt each binder, exposure and generated site.

```python
group, = groups(ClosedProgram.from_artifact(program.artifact()))
assert group["version"] == 2
assert [b["name"] for b in group["branches"]] == ["draft", "checks"]
with pytest.raises(ClosedProgramInvalid):
    ClosedProgram.from_artifact(forged)
```

- [x] Run `pytest -q tests/test_workflow_lisp_live.py`. Expect unsupported forms.
- [x] Preserve callable precedence and both observation spellings. Specialize agent operands, body, responder and operator sites together. Check transitive effects and pure joins. Bind branch results only at join. Reject escaping references, compound exposure, child runs, phased delivery, unmediated session appends and host suspension within concurrent work. Permit serialized checked agent turns with exclusive ownership. Permit direct, sequential, helper and nested group bodies. Allow item-local allocations while retaining capture and escape checks. Recheck loaded programs. Refuse live forms explicitly in plan bounds.
- [x] Repeat with `tests/test_workflow_lisp_{observer,parallel_map_closed,agent_turn_admission}.py tests/test_plan_rules.py`. Expect PASS including shadowed names and helper-hidden violations.
- [x] Commit `feat: check scoped leads and named concurrent branches`.

**Evidence** — Compiler `2733902f9` built the nested CLI scenario. Independent
review uncovered four gaps. In an additional generated set, 12 of 36 valid
local bindings and prompt applications failed. `372c15c9a` restored all 36
and corrected helper admission, join purity and checked artifact result
types. The complete selector with command scope, WCC demand, Vim, LSP and
Python coverage passed 257 tests. Both generated comparisons with
`main` at `1ec2a3e49` matched, covering 220 original cases and the 36
shadowing cases. Independent re-review cleared all four findings. The run
scenario reached the version 1 assumption in `observer.require_enabled`,
addressed by Task 3. Compilation alone grants no launch capability.
The compiler CI comparison against the same base had no deltas. On the
combined compiler and occurrence reader at `130b2ecad`, the broad sample
(seed 298254) passed 3,032 tests with 78 skipped.

**Editor consistency follow-up** — Check branch definitions from the pure
join, including shadowing and sibling isolation, against the existing
language server. Keep syntax and form help aligned with checked admission.
Use the navigation and form registry tests and regenerate only affected
editor assets.

**Editor and shared target** — Navigation and hover support in
`48cbd6771`, `0b52bb36f` and `ba5e0de6c` passed independent review.
The 458 editor checks included Neovim. After narrowing observer hover
to the review branch, 193 hover checks passed. A target guard caught a
private version comparison. `6785f2458` uses the shared current target.
Include these same forms when L5 adds the prior-target reader.

### Task 2. Bind interaction evidence to open attempts

**Files** — Create `E/{live_interaction,memo_reducer_live}.py`, `tests/test_live_memo.py`. Modify `E/{memo,memo_reducer,memo_reducer_agents}.py`, `specs/state.md`.

**Interfaces** — Define immutable `TurnKey(run, revision, site, activation, attempt, session_generation, native_turn)`, `Steer(nonce, text)`, `Decision(nonce, disposition)` in `live_interaction.py`. Implement `memo_reducer_live.accept(reducer: _Reducer, entry: JournalEntry) -> None`.

- [x] In `test_each_prefix`, adapt `_fresh` from `tests/test_workflow_evaluated_memo_incremental.py` to valid, torn and replaced histories. In `test_bad_history` insert an unmatched start, cross-activation reply, repeated winner, invalid cut or premature success.

```python
for raw in prefixes:
    assert reduce_memo(raw, sites) == _fresh(raw, sites)
with pytest.raises(MemoError):
    reduce_memo(corrupt, sites)
```

- [x] Run `pytest -q tests/test_live_memo.py`. Expect unknown records.
- [x] Record scope entry and checked activation before dispatch. Require attempt start and native binding before request open. Freeze question, evidence, route and deadline. Validate handoffs and nonce-bound dispositions. Anchor service work to an open attempt or operator scope. Only committed effects enter dependencies. Bind history in a distinct close record preserving `_same_input`. Update snapshot and cached `_STATE` together.
- [x] Repeat with `tests/test_workflow_evaluated_memo{,_incremental,_agent_classes}.py`. Expect PASS.
- [x] Commit `feat: validate interaction ownership in memo reduction`.

**Evidence** — The memo and scope projection in `77ff94059` passed the initial
174-test selector and 115 smoke tests. Independent review then exposed
four gaps. `fe0fe57e4` requires a prior outcome for the exact managed
attempt and a reservation for each named-branch turn. It binds scopes
to checked allocations, orders service by agent across aliases and
rejects a missing interaction close before writing a commit. The revised
selector passed 183 tests, including 43 live journal cases. The expanded
smoke run passed 276. Independent re-review cleared all four findings.

A raw fold without bound inputs refuses a scope with multiple active
candidate agents. Check input-dependent selection during evaluation and
replay before using it. Keep preflight scans off the ordinary append path
when adding managed dispatch.

### Task 3. Schedule managed sequential and concurrent work

**Files** — Modify `E/{runtime,machine,parallel,observer,effect_inputs,effect_execution,agent_sessions,live_interaction}.py`. Create `tests/test_live_scheduler.py`.

**Interfaces** — Extend `ParallelCoordinator.parallel_group`, `_Worker` and `has_parallel`. Add `LiveWriter.register(target: TurnKey) -> None` after checked dispatch and native binding.

- [x] In `test_reserved_capacity`, set the managed provider budget to three and synchronize two blocked calls and one responder with barriers. In `test_aliases`, try equal, nested, symlinked and allocation-mismatched roots.

```python
assert peak_processes == 3 and answered_while_both_open
assert journal_threads == {writer_thread}
assert launches_for_invalid_roots == []
```

- [x] Run `pytest -q tests/test_live_scheduler.py`. Expect missing managed dispatch.
- [x] Dispatch on group version before `observer.groups`, `require_enabled` and `launch_notices` assume version 1 fields. Exercise both versions in the same program. Push a lexical binding for the body's dynamic extent, copy routes into branches and restore on all exits. Start runs empty. Resolve each writer's explicit workspace before launch with `resolve_launch_cwd`. Only a sole writer can inherit its root. Directory separation provides no access control. Match prebound agents by allocation, exclusivity and pinned directory. Check concurrent roots across nested groups.
- [x] Register concrete activations including helper and map paths. Restrict `_sibling_frontiers` and unsettled exceptions to proven overlaps. Move managed serial I/O off the writer. Use one bounded provider pool across nesting (proposed managed default three, respecting lower limits), parking parent evaluation without occupying child slots. Drain commands, completions and deadlines while paused calls retain process accounting. Reserve a responder slot or pass outward. Cancel and reap on interruption.
- [x] In `test_one_slot` use a mock provider and fake human sink to exercise nested groups and sequential questions. Assert `peak_processes == 1 and offered_to_human`. Repeat with `tests/test_workflow_evaluated_{parallel,observer,parallel_cwd_cli}.py`. Expect PASS within bounded waits.
- [x] Commit `feat: keep the interaction writer responsive under load`.

**Evidence** — The initial public named-group check failed in version 1 view
projection. `a37e538ae` added the scheduler. Independent review led to
`9a5e9e265` and `364b646cc`. Those changes recovered an earlier watcher,
released nested workspace probes and covered two writer lifetimes with
missing workspaces. A second cold start may see a later item registered
first, even with one worker. Recovery checks the actual reachable
frontiers and enforces capacity on the current pool. It cannot infer the
history of registration from an item's index.

At `48750cbcf`, 21 scheduler tests collected and 540 scheduler, memo,
compiler, session, observer, resume and target checks passed. Stand-ins
exercised the reserved service slot, one-slot handoff and writer-only
receipts. The public CLI ran pure, command and nested groups, rejected
three overlapping workspace cases before launch and resumed two killed
commands with stable final replay. The guide example returned
`"alpha/beta"`. The sampled suite passed with 2,937 passed and 103 skipped
(seed 815692). The compiler digest check and 256 generated comparisons
against `7b13da4f4` found no changes to existing programs. Public managed
provider dispatch remains gated on the following tasks.

### Task 4. Serialize service turns and directed actions

**Files** — Modify `E/{live_interaction,parallel,agent_turns,providers,spend_cap}.py`, `P/{types,executor}.py`, `specs/{providers,security}.md`. Create `tests/test_live_routes.py`.

**Interfaces** — Add writer methods `respond(target: TurnKey, request_id: str, generation: int, nonce: str, reply: Answer | Pass) -> Decision` and `offer_steer(target: TurnKey, payload: Steer) -> Decision`. Bind sender and grants through authenticated ingress. In `P/types.py` define `Question(target, id, questions, evidence, deadline)`, `Answer(answers)` and `Pass()`. Resolve request IDs within the authenticated turn.

- [x] In `test_routing`, inject virtual time and race takeover with pass, invalid, busy and late responders. In `test_scoped_grants`, give one lead both roles, pass a question outward and attempt steering from each scope.

```python
assert winners == ["human"] and late_turn["unused"]
assert predecessor_after == late_turn["identity"]
assert visible_to_inner == [draft] and visible_to_outer == []
assert writes_to_retry == [] and max_active_turns_per_agent == 1
assert expiry_seconds == min(300, call_time_left)
```

- [x] Run `pytest -q tests/test_live_routes.py`. Expect missing decisions.
- [x] Serialize all turns by allocation, preserving program order. Queue requests in journal order before at most one pending conversation per lead. Skip self, cycles and repeated responders. Give responders the remaining route. Split the earlier of call deadline and five minutes among remaining candidates including the human. Cancel visibly on expiry. Validate all IDs exactly once, allowed choices and free text. Revoke old generations on handoff.
- [x] Use checked service sites with activation-local ordinals, native predecessor proof, metering, caps and timeout. Questions may initialize unused leads. Require first program commit and current predecessor for conversation. Restrict tools and reads before binding, including ordinary turns when per-turn restriction is unavailable. Forward only authorized evidence. Revoke grants, refuse new turns and drain started work on exit.
- [x] Extend the trusted reviewer result path for restricted profiles. Bind final JSON to the native turn and validate `Answer | Pass`, `Bool` or checked `String` without agent write tools. In `test_restricted_result` require `assert result.valid and workspace_writes == [] and mismatched_receipts_refused`. Distinguish an invalid option ID on a valid turn from a malformed continuation. Preflight a missing result channel with zero launches.
- [x] Check opaque exposed keys independently of reply authority, human selection and L3 timer grants. Journal proposals and the winner before offer. Recheck liveness before I/O. Track offered, acknowledged, rejected, expired and uncertain outcomes. Deduplicate identical nonces and reject changed payloads.
- [x] Repeat with `tests/test_workflow_evaluated_{agent_turns,spend_cap}.py`. Expect PASS including unavailable profiles and stale predecessors.
- [x] Commit `feat: serialize lead responses and exact-turn steering`.

**Evidence** — Initial checks exposed missing typed delegation and a provider
dispatch before profile preflight. `1b6401999` passed the 286-case
selector. Review then exposed a close during proposal recording, a
queued conversation surviving scope exit and decisions inconsistent with
the settled service result. Eight failing cases and three passing controls
covered the fixes in `0bd12c998`. The route and memo modules collected
and passed all 69 cases. The wider regression passed 297 cases.

In a core-only install, restricted preflight raised an import error.
`f068bb2d5` now returns the adapter refusal with installation guidance.
The installation, route and Pi checks passed all 84 cases. Independent
review cleared all four findings. These results cover stand-ins and
socket isolation of the launcher and descendant. Checked replay,
installed qualification and access through the actual owner listener
remain separate checks.

After integrating session history and agent receipts at `2df6cd71e`,
the related live, evaluated runtime, Pi and packaging selectors passed
556 tests. The 10% sample caught repeated processing of a queued child
while its predecessor owned the slot. All four injected publication
faults in `tests/test_workflow_evaluated_parallel_e1_faults.py`
reproduced it. The waiting child was examined repeatedly. Only its
predecessor launched. `6dee0ba3b` keeps the child queued and
services other eligible requests. Independent review cleared the fix.
The focused six cases and the 246 parallel and live regressions passed.
The working tree with the fix passed
`pytest -q -n 16 --dist=worksteal --sample 10` using the retained
seed 296644, with 3,008 passes and 108 skips.

### Task 5. Recover interrupted delivery

**Files** — Modify `E/{live_interaction,replay,resume_prefix,agent_turn_recovery,agent_guards,runtime}.py`. Create `tests/test_live_recovery.py`.

**Interfaces** — Add `LiveWriter.reconcile(target: TurnKey, nonce: str) -> Decision` and replay registered service turns through `_Discovery._advance_agent_cursor`.

- [x] Adapt `STOP_AFTER_RECORD` from `tests/test_workflow_evaluated_agent_turn_recovery.py` in `test_delivery_cut`. Stop before offer, after send and after acknowledgement. Simulate missing evidence and invalid continuation after an earlier committed turn.

```python
assert duplicate_sends == repeated_commits == 0
assert sibling_saved and not uncertain_joined
assert invalid_session_blocks_join
```

- [x] Run `pytest -q tests/test_live_recovery.py`. Expect unreachable service history.
- [x] Reconstruct activation and service order from checked scope, predecessor and journal positions. Use `classify_pending_turn` and exact native request evidence. Allow proven non-dispatch fallback. Preserve completed superseded turns. Unknown delivery blocks affected continuation and join, even after request cleanup or alternate settlement. Keep saved siblings readable.
- [x] Repeat with `tests/test_workflow_evaluated_{agent_turn_recovery,observer_resume,parallel_resume}.py`. Expect PASS.
- [x] Commit `fix: reconcile live delivery without redispatch`.

**Evidence** — The initial run refused computed lead bindings and interrupted
sessions. `e91322f75` passed 22 recovery cases, 112 focused journal and
writer checks and 251 replay, view and provider regressions. The
process-exit tests cover sends and replies, missing and crossed evidence,
typed Pi continuations, invalid superseded turns and service settlement.
A standalone provider with action evidence but no proven native result
stays pending.

Review found that an escaped JSON record name could avoid the checked
scope lookup. `73da53468` selects it from verified sites and preserves
the incremental reducer's state audit. Both regressions, 193 related
checks and ten computed-lead probes passed. Independent review cleared
both findings. See the [provider ledger](2026-12-26-live-provider-compatibility.md)
for installed checks.

The agent, provider, evaluated runtime, dashboard, operator and live
modules at `bd6e4b082` returned 8,336 passes, nine skips and one failure.
The growth probe missed serial effects after the handler moved.
`283d91242` restored detection by handler type and 169 tests passed.
`0510dfca3` extended the expression visitor inventory and checked
join-only bindings. Its focused run passed 257 tests. The child slot
regression and fix are recorded under Task 4.

At `3e4640113` on Python 3.11.18 and 3.15.3, each lane collected 80
recovery and expression cases and passed 237 focused tests.
`python -m scripts.ci.checks commit` against `7b13da4f4` checked 34
documentation files, all distribution layouts, 513 release-contract tests
and 1,525 tests selected by module. A prior environment had an old source
archive naming convention. The [local recipe](../release_runbook.md#reproduce-the-checks)
now uses an updated, self-contained installation.

The 10% sample (seed 72279) passed on Python 3.11, but the environment
lacked `signal.pidfd_send_signal` and let timeout fixtures finish on
their own. Both CI builds passed the two process timeout cases and 19
packaging tests outside masked temporary directories. Repeating the
sample with a private installation mask of `077` changed one fixture's
mode. The fixture and the same seed passed with the normal test
environment at `67738996e` (2,986 passed, 107 skipped, 156 seconds).

The preflight full suite at `854658f77` on Python 3.11.18
(`pytest -q -n 16 --dist=worksteal`) reported 30,341 passes, 1,022
skips, two expected failures and four retry failures. The retry fixture
omitted the new managed-attempt field. All four reproduced at `3410bc566`.
`7b015baa3` supplied the ordinary attempt default. All 401 focused checks
then passed, including both transport modules and the invalidation smoke.
At `d38dc6106` the shared 10% sample passed 3,011 tests with 99 skips
(seed 571398). The 3.15 commit check exposed a second outdated test
double. A recovery test passed no turn to the profile check. With the
ordinary profile in `4c8c05bce`, the same test and all 156 checks of
agent turns, recovery and Codex passed. Both corrections were confined
to tests. The full `python -m scripts.ci.checks commit` rerun on
3.15.3 at `4c8c05bce` against `7b13da4f4` passed all 513 release contract
tests and 1,725 changed-module tests. Recheck the full suite with the
public CLI in place.

### Task 5b. Resume an incomplete lead body

**Files** — `E/parallel.py`, `E/live_interaction.py`,
`tests/test_live_recovery.py` and `specs/state.md`. Preserve the
checked replay and terminal rules.

- [x] Fail the second call under one lead after a proven pre-turn stop.
  Resume from the same journal with working input. The first turn must
  stay committed, the second must run once at its next ordinal and a
  second replay must dispatch nothing. Include a nested scope or a
  scope inside a concurrent group and one already committed sibling.
- [x] Keep the durable scope incomplete on a failed body. Always unwind
  invocation-local handles and queued work, respecting the existing
  service drain. Append one close only after the body finishes. Never
  grant a new authority through an earlier closed scope. An ambiguous
  prior send must still block continuation.
- [x] Collect and run the updated recovery module with the scheduler,
  Pi, routing and live reducer cases. Check the scope records against
  the replayed prefix and commit the fix.

The coordinator reproduced the defect before public CLI admission.
A Pi retry that stayed under the same lead failed with `memo_inconsistent`
before dispatch because the failed body had already emitted a durable
close. A turn after scope exit did not expose that error. Check both
cases before declaring recovery complete.

**Evidence** — The failed Pi turn under one lead reproduced `memo_inconsistent` before the fix. `3d6a6ed44` keeps the scope open for a retry, including nested work and a committed sibling. `042a3ccce` rejects steering a closed scope through a new conversation and preserves cleanup after fatal drain or shutdown. Collected 29 recovery cases. `pytest -q tests/test_live_{recovery,scheduler,pi,routes,memo}.py` passed 151 after correction. The independent scope reviewer accepted the fixes. With the session fixture imports cleaned in `6fcd5f0a5`, 43 focused checks including the invalidation smoke passed. At `89668abc9` the shared 10% sample passed 3,005 with 104 skipped, seed 386516.

### Task 6. Prove three Codex capabilities separately

**Files** — Create `P/bundled/live_codex.py`, `tests/fixtures/providers/fake_live_codex.py`, `tests/test_live_codex.py`. Modify `P/{types,executor,adapters,usage}.py`, `P/bundled/{adapter,usage}.py`, `E/{providers,agent_turns}.py` and `specs/providers.md`.

**Interfaces** — Add `classify(event: Mapping) -> Question | None`, `reply(request: Question, answer: Answer) -> Decision` and `steer(target: TurnKey, payload: Steer) -> Decision` and `delivery_status(target: TurnKey, nonce: str) -> Literal["delivered", "unsent", "unknown"]` on the managed transport. An agent receipt cannot substitute for action evidence.

- [x] Replay mixed events in `test_question_provenance`, disconnect in `test_reply_evidence`, then change turns in `test_expected_turn`. Disable each capability independently.

```python
assert delegated_ids == [ordinary.id]
assert cleanup_only.disposition == "uncertain"
assert sent["expectedTurnId"] == original.native_turn
assert replacement_inputs == []
```

- [x] Run `pytest -q tests/test_live_codex.py`. Expect missing transport.
- [x] Add an explicit managed Codex App Server binding, retaining ordinary exec JSONL. Require verified ordinary provenance or a dedicated structured ORC question tool. Preserve ordered question and option IDs. Log launches to the fixture’s `requests.jsonl`. Route approvals, credentials and ambiguous requests to human handling or refuse. Require positive reply evidence and exact-turn steer acknowledgement. Preserve session receipts, usage and process controls.
- [x] Repeat with `tests/test_agent_session_transport.py tests/test_provider_session_transport.py`. Expect PASS. Record stand-in evidence per capability. Keep unsupported actions disabled. Real adapter qualification needs separate evidence.
- [x] Give the independent Pi responder an explicit, scoped steering
  tool. Use a separately pinned lead profile and retain the tool-free
  profile for other checks. Reuse the restricted JSON launch with one
  packaged extension and an explicit tool allowlist. The writer freezes
  only the current lead's exposed keys for the request. The tool records
  a proposal. After verifying the native successor and tool results, the
  adapter submits the proposal through the authenticated channel while
  the worker remains open. Only the target adapter can establish delivery.
  A lead receives no confirmation within its own turn. Never infer an
  action from a final reply or submit one again during recovery.
- [x] In `tests/test_live_routes.py` or a focused Pi module, exercise the
  two-message tool cycle against a valid checked reply, crossed tool IDs,
  a stale target, interruption and an unavailable extension. Account for
  all assistant messages. Check the extension in both full and Pi-only
  distribution layouts. Verify installed behavior separately in the
  [compatibility ledger](2026-12-26-live-provider-compatibility.md).
- [x] Commit `feat: check managed Codex interaction capabilities independently`.

**Evidence** — Task 6 ran in two independently reviewed parts. The first
Codex selector failed nine cases on missing transport, then passed
24 cases and 507 related checks at `2221010bf`. Review caught ambiguous
RPC and native evidence, sandbox argument handling and profile checks
on resume. After fixes in `72ae11f17` and `deb372032`, all 51 Codex
cases passed. Only the dedicated `orc_ask` path can delegate a question.
Cleanup alone never proves a reply. A steer needs a target-specific RPC
and matching native input. The ordinary exec path remains separate.

Seven initial Pi cases failed at the tool-free boundary. `6689aad1c`
passed 527 provider, writer, recovery and packaging checks. Independent
review found a supersession window between queue and offer and a
contradictory Pi stream that could permit a retry. `aefaa8197` rechecks
the responder grant before offer. Only its own same-generation win
retains the right to steer while current. Both restricted profiles
require an unchanged native head and no evidence of a started wire turn
to prove non-dispatch. Nine regression cases, 160 related checks and
independent re-review passed. The separate interrupted-body regression
is tracked under Task 5b.

At `0a96174c9` the full, core and Pi wheels and source packages each
passed a clean install, dependency check, import check and CLI compilation.
The 3.15.3 sample passed 2,943 with 110 skips and one expected failure
(seed 344502). After both fixes at `33edf2925`, 502 checks passed on 3.11.18
with `pytest -q -n 10 --dist=worksteal` over
`tests/test_live_{memo,routes,pi,codex,scheduler,recovery}.py`,
`tests/test_workflow_evaluated_agent_turn_recovery.py`,
`tests/test_run_retry.py`, both session transports and
`tests/test_workflow_evaluated_invalidate_smoke.py`. The new 10% sample
passed 3,055 tests with 112 skips at seed 367456.

At `5da9dec56`, `python -m scripts.ci.checks compiler --base 7b13da4f4`
with a private `--output` found zero changes in each of the three comparisons.
The supplemental 220-program comparison against that baseline admitted
205 programs and evaluated 136. It compared diagnostics, sites, digests,
effect order, dependencies and results. All 36 additional shadowing
cases compiled, including 24 local procedures evaluated in process.
A separate 80-program set for the new syntax compared against `0a96174c9`.
Seventy built and 50 ran twice with identical journal bytes and no
provider. All 58 corpus exports matched their baseline. The inventory
found no changes among 2,245 archived files.

The [installed ledger](2026-12-26-live-provider-compatibility.md#managed-codex-worker-through-the-evaluated-writer)
records three managed Codex turns and two scoped Pi invocations.
Each exercise paired an installed adapter with an independent test
participant. Both verified all acknowledgements and replayed with zero
new launches. Public control still requires Task 7.

### Task 7. Prove headless operation through the public CLI

**Files** — Create `E/live_control.py`, `orchestrator/cli/commands/live.py`, `tests/test_live_cli.py`. Modify `orchestrator/cli/{main,commands/evaluated,commands/report}.py`, `E/{runtime,parallel,views,operator_messages}.py`, `specs/{cli,observability,security}.md` and `docs/capability_status_matrix.md`.

**Interfaces** — Export `submit(run_root: Path, command: Control) -> Decision` for headless answers and L2. Tag commands as answer, steer or lead conversation, carrying writer generation, nonce, exact target and appropriate request or predecessor.

- [x] In `test_first_slice`, reuse `command`, `environment` and `cli` from `tests/test_workflow_evaluated_observer_cli.py`. Launch `python -m orchestrator run live.orc --source-root .` against Task 6's shim. Use two nested leads, an independent responder adapter stand-in and the design's two workspace roots. Give both workers the same provider-local request ID. Inject a human-only permission request with identical options. Hold both workers at questions. Let the inner lead answer one and pass the other. Race the outer lead with `orchestrator live answer RUN REQUEST --stdin` using a JSON answer. First let the inner lead steer the open exposed call and record its acknowledgement. Close that call before releasing a second delayed steer.

```python
assert peak_open == 2 and deliveries_per_request == [1, 1]
assert request_keys[0] != request_keys[1] and not delegated_permission_ids
assert outer_seen == [passed] and late_steers == []
assert ack_turns == [exposed_turn] and sibling_steers == []
assert cli(root, "resume", run.name).returncode == 0
assert (run / "memo.jsonl").read_bytes() == before
assert prior_calls and shim_requests(root) == prior_calls
assert prior_outputs == replayed_outputs
```

- [x] Run `pytest -q tests/test_live_cli.py`. Expect missing ingress.
- [x] Bind an owner-only Unix socket for the writer lifetime. Bound length-prefixed UTF-8 JSON frames before reading the body. In `test_frame_limit` require `accepted_bytes == 65536 and oversized_writes == 0`. Validate peer credentials, run root, generation, nonce and action rights at the writer. Refuse human submissions under `--no-chat`, including direct socket requests. Deny restricted roles access, disabling controls if unenforceable. Document same-user trust. Reject stale clients, forged mailbox events and legacy managed input. Try the actual socket from a child running with the proposed restricted profile. Verify `assert not child_controls_accepted` and refuse unsupported restrictions. Keep durable `input answer` separate. In `test_writer_replacement` assert `new_generation != old_generation and stale_writes == []`. In `test_control_replay` submit identical and conflicting commands. Require `first == repeated and conflict.disposition == "rejected"`.
- [x] Project routes, opaque request keys, allowed responses, deadlines, delivery and recovery guidance in `report --run-id RUN --format json`. Exclude credentials and native locators. On writer loss inspect, resume and refresh authority. Refuse unresolved continuation and offer a fresh run. Dry-run checks profiles without launching.
- [x] Kill the writer between send and acknowledgement separately for replies and steers. On restart check `assert unsent_recovered and unknown_resends == 0 and sibling_saved`. An unknown action must still block its join.
- [x] Repeat with a nested helper, reused lead, repeated map activations, retry, interruption and no operator. Compare workflow outputs from fresh reports before and after resume. In `test_map_activation` assert `draft_keys[0] != draft_keys[1] and misdirected_writes == []`. Run `pytest -q tests/test_live_cli.py tests/test_workflow_evaluated_{observer_cli,chat_launch,host_input_recovery}.py tests/test_operator_messages.py`. Require PASS and shared verification before recording the supported subset.
- [x] Commit `feat: expose headless live answers and recovery through the CLI`.

**Evidence** — At `6cbb2556e`, both CLI winner orders passed after the missing
ingress was reproduced. Review exposed a wrong root for external state,
lossy answer options and private responder output in the full report.
`5d800e07b` and `4b50d82e8` corrected these, including sibling workspaces
sharing a runs directory. All 432 selected tests passed and the reviewer
approved. From the public CLI, the coordinator demonstrated a separate
operator reply and then a Pi lead reply with a Codex worker. Both replayed
without dispatch. See [installed checks](2026-12-26-live-provider-compatibility.md#public-cli-compatibility-outcomes).

Whole-plan review of `c56c90104` and the sample found six regressions.
A writer could wait on its own unstarted reservation or block operator
input while a serial command ran. A repeated nonce could lose its first
decision. Sequential leads could ignore split delivery. Valid Pi leads
passed through procedures or conditionals could fail preflight. Sixteen
archived views changed field order. The reviewer accepted `f52516d8a`
after 594 integration tests and 18 focused regressions passed. The
coordinator reproduced the failures and verified recovery, unchanged
historical bytes, correct helper routing and a live lead conversation
during a waiting command. The original result survived the second turn
and replay started no new calls.

The release checks first exposed stale command help, an extra form-registry
argument and races during journal publication, pseudoterminal cleanup and
interrupted CLI shutdown. The correction series ended at `6eea21ca3`.
A command still has 800 ms for writer admission. An admitted command can
wait up to three seconds for the durable decision. Uncertain delivery
does not trigger a retry. Independent review covered the corrections.
A separate late-interrupt exercise preserved the report and exit 130.
The 10% sample at `0e241b8e5` (seed 916214) passed 3,089 with 97 skips.
The accepted compiler comparison against `7b13da4f4` found no changes
to base outcomes. The later corrections left compiler sources unchanged.

At `6eea21ca3`, `python -m scripts.ci.checks release` under Python
3.11.18 passed all six clean distribution installations and ten frozen
recovery checks. The unsampled suite passed 30,487 with 1,024 skips,
including 914 historical opt-ins, 89 infrastructure or live opt-ins, nine
blocked provider tests, three sealed stand-in environments, one host
prerequisite and eight other exclusions or expected failures.
`python -m scripts.ci.checks commit --base 7b13da4f4` under 3.15.3
passed 517 release contract checks, 2,265 changed-module tests and the
38-page link check. Tests used stand-ins. Only the combinations in the
[compatibility ledger](2026-12-26-live-provider-compatibility.md)
have installed evidence. No publication or remote gate was attempted.

**Exit** — Require all seven selectors, the CLI race under both winner orders, unchanged replay, and independent review of scheduling, adapter evidence and authority. Hold adoption for any deadlock, uncertain delivery treated as success, leaked grant or changed legacy effect identity.
