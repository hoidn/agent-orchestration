# Live Workflow Timing Implementation Plan

> **For agentic workers** — Use `superpowers:subagent-driven-development` to implement this plan one task at a time. Track steps with `- [ ]`.

**Goal** — Delay a specified body until a checked judgment succeeds and direct periodic work to a named sibling.

**Architecture** — Extend L1’s writer with durable deadlines. Expand `(when-ready condition body)` into a bounded loop with the body solely in the success arm. Schedule `every` against a version 2 branch activation, sharing bounded observation capture with version 1 while keeping their scheduling policies separate.

**Tech Stack** — Workflow Lisp, Python, the evaluated machine, memo reducer, pytest and closed-path provider stand-ins.

**Spec** — [Sequencing and periodic actions](../design/live_workflow_timing.md) and [parent proposal](../superpowers/specs/2026-12-26-live-workflows-design.md).

## Global Constraints

- L3 follows L1. Additive at 2.40 only with unchanged existing program meaning, identities and version 1 `watch` fixtures. Apply the roadmap’s migration rules on divergence.
- Use a library-owned checked `Bool` prompt for literal conditions and explicit checked `String` prompts for focus independently of L5. Read timing status from the memo without requiring L2.
- Pin concurrent writers to distinct [L1 workspace roots](../design/live_workflow_interaction.md#checked-representation). Allocate inside each branch or verify the prebound root matches. Keep evidence read-only. A judgment grants no permission or human approval.
- Use Linux boot identity and `CLOCK_BOOTTIME`. Pending deadlines require proven continuity across restart. This limits portability.
- Work from the repository root. Use `closed_path(...)` from `tests/agent_session_shims.py` for every subprocess with stand-ins. No provider spend.
- Run `pytest --collect-only -q MODULE` for each new test module before its narrow selector. Use the [shared verification](2026-12-26-live-workflows-roadmap.md#verification) checks at merge and phase gates.

## Review Focus

- Nothing in the guarded body can run early. A false-valued body finishes once. A discarded result cannot extend the guard into its caller.
- A delayed wake after restart releases one pending check and skips old periodic slots.
- A path replaced after capture cannot change a dispatched predicate’s input.
- Publication through a helper with no arguments still depends on the positive receipt.
- Shadowed sibling names in simultaneous activations select separate turns.
- Closing a source during review preserves session history and prevents a late steer.

---

## File map

Paths below use `E` for `orchestrator/workflow/evaluated/` (writer and replay), `F` for `orchestrator/workflow_lisp/` (source and lowering), and `C` for `orchestrator/contracts/closed_program/` (independent checks). Each commit covers only that task’s named files and hunks.

### Task 0. Preserve compiler behavior while sharing live traversal

**Files** — `C/{check,node_walk,sites}.py`,
`F/{expressions,expression_traversal,conditionals,effects,live,typecheck_dispatch}.py`,
`F/closed/{build,command_templates}.py`,
`F/wcc/{model,analysis,anf,elaborate}.py` and the existing live compiler tests.

- [x] Establish the complexity baseline with Ruff F and C901 at limit 12
  over the changed functions against `main`. Check the binding identity
  annotation on `NamedBranch` against the typechecker.
- [x] Use the existing child and group traversals where their semantics
  agree. Keep effect order, lexical scope, proof and capture handling,
  independent artifact checks and source provenance intact. Preserve
  both group versions. Resolve the new undefined name. Keep new helpers
  at or below 12. No complexity increases over existing exceptions,
  lint suppressions, unrelated rewrites or timing admission.
- [x] Run `pytest -q tests/test_workflow_lisp_{live,observer}.py`,
  a CLI smoke and the affected closed-program, WCC, shadowing and
  specialization cases. Review independently and compare against the
  existing generated cases, named groups and CI differential before
  building timing syntax on these paths.

**Evidence** — Independent traversal review accepted `11091ee31` after the missing-join regression and the original four group identities were checked. Ruff F / C901 at 12 shows no new compiler findings relative to `7b13da4f4`. The live, observer, closed-program, WCC and CLI selectors passed 579 cases. Generated corpora matched (220/205/136, 36/36/24 and 80/70/50 generated, admitted and replayed). The 58-export comparison reloaded 12 accepted artifacts, including 40 checked call sites. All 2,245 frozen files stayed unchanged. On Python 3.15.3 `python -m scripts.ci.checks compiler --base 7b13da4f4` reported zero changes in each of generated, compile and digests. The shared 10% run found a pre-existing decoder fixture issue on both this branch and clean main. Python 3.15.3 decodes 10,000 nested levels before rejecting the canonical form. `89b9dac8b` deepens just the decode fixture, retaining both distinct reasons and counts. The ledger passed 174 on 3.15 and all four depth cases on 3.11.18. The identical sample (seed 359419) passed 3,040 with 109 skipped on 3.15. No new syntax or scheduling here.

### Task 1. Recover deadlines without occupying a worker

**Files** — Create `E/timing.py`, `E/memo_reducer_timing.py` and `tests/test_live_deadlines.py`. Modify `E/{parallel,machine,runtime,memo_reducer,memo,replay,resume_prefix,rebase}.py` and `specs/state.md`. Include the invocation limit in `orchestrator/cli/{main,commands/evaluated,commands/resume,commands/run}.py` and `specs/cli.md`.

**Interfaces** — Extend L1’s `ParallelCoordinator`. Provide `clock() -> tuple[str, int]` (boot ID and elapsed milliseconds), `resume_clock(boot: str, last_ms: int) -> int`, `future_slot(anchor: int, interval: int, now: int) -> int` and `memo_reducer_timing.accept(reducer: _Reducer, entry: JournalEntry) -> None`.

- [x] Write these tests with a virtual clock. Also round-trip a pending schedule through the reducer before resuming.

```python
def test_fixed_slots():
    assert [future_slot(100, 40, t) for t in (100, 139, 140, 261)] == [1, 1, 2, 5]

def test_epoch_change(monkeypatch):
    monkeypatch.setattr(timing, "clock", lambda: ("B", 100))
    with pytest.raises(MemoError):
        timing.resume_clock("A", 50)
    with pytest.raises(MemoError):
        timing.resume_clock("B", 101)
```

- [x] Run `pytest -q tests/test_live_deadlines.py`. Expect missing timing support.
- [x] Persist run, revision, site, activation, epoch, anchor, interval and predecessor. Validate transitions, cuts and terminal reachability. Reject discontinuities only for pending schedules. Compute the first strictly future slot with integer division.
- [x] Park by returning control and releasing worker and provider capacity. Service requests until the nearest deadline. Re-enter by checked prefix replay. Reconstruct a missing wake registration from settlement, waking an overdue wait once. Advance periodic slots past downtime.
- [x] For the [combined case](2026-12-26-live-workflows-roadmap.md#combined-acceptance), allow an explicit `--provider-slots 4` on run and resume. Default to three managed slots and preserve lower limits. Keep one shared pool, including nested work. A running responder already occupies its reserved slot. Test both service-first and worker-first admission, invalid limits and the default. Keep invocation policy out of program identity.
- [x] Repeat the selector and expect PASS.
- [x] Commit with `git commit -m "feat(runtime): recover elapsed deadlines in the single writer"`.

**Evidence** — At `384491273`, virtual-time tests exercised occupied workers, fixed
slots, loss of clock continuity, missing registrations, service admission,
nested waits, cancellation, CLI bounds and replay. The first run lacked
timing support. The initial regression batch passed 371 tests. The
reviewer found a false terminal before first settlement, unbounded pool
retention and failure to drain on a rejected worker submission. Six
regressions reproduced those cases, including a failure after enqueue.
`53733164e` fixed them. The peak in the nested test fell from nine pools
to three, with none retained after completion. All 144 integration tests
passed. Two further failures on interrupts during admission led to
`57863373e`. The re-review approved. The final deadline module collected
and passed 24 tests. The focused scheduler, parallel failure and resume
selector passed 97. `commands/run.py` already forwards the namespace.
These tests supplied a checked schedule projection to the existing loop
engine. Task 2 connects source syntax, and Tasks 3–4 supply durable
conditions and visits.

### Task 2. Compile both timing forms and check their authority

**Files** — Create `F/stdlib_modules/std/timing.orc`, `F/timing.py`, `C/check_timing.py` and `tests/test_workflow_lisp_timing.py`. Modify `F/{form_registry,expressions,typecheck_dispatch,conditionals,expression_traversal,functions,live}.py`, `F/wcc/{model,elaborate,analysis,anf}.py`, `F/closed/{build,agent_effects}.py`, `C/{check,check_agents,check_live,node_walk,sites}.py`, `orchestrator/planning.py`, `orchestrator/cli/commands/evaluated.py` and `specs/dsl.md`.

**Interfaces** — Export the syntax `(when-ready (agent prompt :show (paths ...) :every duration :max n) body) -> T`, where `T` is the body's ordinary result type. Add `(every (ctx source) :interval duration :max n body) -> List[VisitOutcome]` to L1’s group. Provide `timing.duration_ms(text: str) -> int` and `check_timing.check_timer(node: Mapping, siblings: Mapping) -> None`.

- [x] Establish a baseline on the existing machine with the test helpers from `tests/test_workflow_evaluated_control.py`. Use fake effects and a three-iteration `loop/recur`. The true arm binds `(publish (build))` and ends with `(done result)`. Continue on false. Require `check, check, check, build, publish` when only the third check passes and just three checks on exhaustion. Make `publish` return false. This proves the branch shape only.
- [x] Build and round-trip the design examples with `tests/workflow_lisp_closed_program_helpers.py::build`, importing `std/timing`, using a text steer and pinning `draft` and `checks` via `:workspace draft-dir` and `:workspace test-dir`. Parameterize `mutated_artifact` over a removed guard, hoisted body operand, redirected source, escaped context and zero cap as in `tests/test_workflow_lisp_observer.py`.

```python
def test_literals():
    assert duration_ms("17m") == 1_020_000
    for text in ("0s", "-1h", "3d", "9999999999999999999999h"):
        with pytest.raises(ValueError):
            duration_ms(text)

def test_forged_scope_or_proof(mutated_artifact):
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(mutated_artifact)
```

- [x] Run `pytest -q tests/test_workflow_lisp_timing.py`. Expect unsupported forms.
- [x] Follow `std/phase.orc`’s private expansion origin checks. Bind the condition's agent, prompt and paths once in order outside the loop. Keep the reviewer out of loop state. Check the body's type and effects without evaluating it. Put a literal condition into a text fill of the library's `-> Bool` prompt. Admit named prompts declaring `-> Bool` and reject mismatches. Test `assert literal_predicate.result == named_predicate.result == "Bool" and ordinary_literal.result == "String"`. Generate source-mapped snapshot, checked predicate and deadline sites in `loop/recur`. Check immediately and recur only after a nonfinal negative or missing check. Expand to a checked `if` before normalization. Place the whole body in the success arm and finish with `(done result)`. Leave the caller outside the loop. Reject an escaping agent and outer `continue` or `done` captured by expansion. Test lexical shadowing and preservation of body type and operand placement through normalization. Reject cycles in declared dependencies, nonliteral or nonpositive bounds and overflow for `ms|s|m|h`. Never infer a producer from a prompt or path.
- [x] Resolve a sibling lexically. Recheck forged bypasses, cross-group, self, timer and escaped references, aliased monitors, escaped contexts, effectful joins and steering a compound or different source. Allow compound observation, finite sequential monitor calls and one final action. Account for all generated sites and bounds in dry-run.
- [x] Repeat with `tests/test_workflow_lisp_observer.py` appended. Expect PASS.
- [x] Commit with `git commit -m "feat(lisp): check bounded waits and lexical periodic branches"`.

**Evidence** — At `0516ca2bf` the compiler checked the guarded body and periodic
branches through normalization and artifact loading. Independent review
caught reused helper allocations and changed private names on old local
procedures. `4356015c6` restored all four sampled names and rejected the
second use. The release compiler differential against `7b13da4f4`
showed zero changed base outcomes. All 347 selected tests passed.

A further review caught an implicit monitor inside a steering operand,
shared monitor arguments and a compound steering source on reload.
The coordinator reproduced the first two in generated programs. All
four new negative cases failed before `2f52e632e`. The five focused
and 264 related cases then passed, including the ordinary alias control.
Independent re-review approved. The coordinator repeated the generated
differential and checked 204 timing cases with 120 admitted and 84
refused as expected. All four private procedure names matched again.
No change to 2,245 frozen files, existing digests, sites, refusals or
evaluation results. No new Ruff F or C901 findings at limit 12.
Dry runs now expose bounds. Runtime admission awaits Tasks 3–4.

### Task 3. Commit snapshots and enter the guarded body once

**Files** — Create `E/wait_evidence.py`, `tests/workflow_evaluated_timing_helpers.py` and `tests/test_live_when_ready.py`. Modify `E/{timing,memo_reducer_timing,machine,runtime,parallel,agent_turns,agent_turn_recovery,effect_execution,effect_inputs,live_profiles,provider_io,replay,resume_prefix,rebase,views}.py`, `orchestrator/providers/types.py` and `specs/{security,observability,providers}.md`.

**Interfaces** — Provide `capture(root_fd: int, paths: tuple[str, ...]) -> tuple[bytes | None, ...]`. Build test helper `exercise(root: Path, scenario: str) -> dict` using the observer CLI fixture pattern, injected writer clock, shim requests, memo rows and file counters. Each scenario runs the actual program and returns measured fields.

- [x] Use one slot, a guarded build inside a zero-argument helper, a sibling publishing evidence and a caller ignoring the guarded result. Compare `(f (when-ready c (g)) (h))` with the arguments reversed, counting `h` before release. Crash after capture, replace the guide, resume overdue, interrupt after release and replay to completion.

```python
def test_release(tmp_path):
    t = exercise(tmp_path, "release")
    assert t["decisions"] == [False, False, True]
    assert t["predicate_bytes"] == t["captures"]
    assert t["sibling_progress"] and t["publish_counts"] == [0, 0, 1]
    assert t["build_counts"] == [0, 0, 1] and t["argument_reads"] == 1
    assert t["positive_commit"] in t["publish_dependencies"]
    assert t["replay_calls"] == 0

def test_guard_scope(tmp_path):
    t = exercise(tmp_path, "discarded_result")
    assert t["body_finished_before_next"] and t["omitted_release_refused"]
    for site in ("zero_arg_helper", "inside_group", "result_consumer"):
        assert t["release"] in t[site]
    for site in ("sibling", "after_discard", "unrelated_join"):
        assert t["release"] not in t[site]

def test_body_is_not_the_predicate(tmp_path):
    t = exercise(tmp_path, "body_false")
    assert t["result"] is False and t["attempts"] == t["body_entries"] == 1
    assert exercise(tmp_path, "untaken")["snapshots_and_launches"] == []
    assert exercise(tmp_path, "body_failure")["repolls"] == 0

@pytest.mark.parametrize("blocked_scenario", [
    "cancel", "exhaust", "missing", "malformed", "unsafe", "oversized",
    "used", "tools", "aliased", "ordinal_gap", "forged_digest",
])
def test_held(tmp_path, blocked_scenario):
    assert exercise(tmp_path, blocked_scenario)["publish_count"] == 0

@pytest.mark.parametrize("order,count", [("guard_first", 0), ("guard_last", 1)])
def test_operand_order(tmp_path, order, count):
    assert exercise(tmp_path, order)["h_before_release"] == count
```

- [x] Run `pytest -q tests/test_live_when_ready.py`. Expect missing dispatch or dependency evidence.
- [x] Reserve each contiguous ordinal before capture. Recover reservations in place. Use the read root fixed on entry. Exercise an authorized publication from a sibling and refusal of its private files. Check path authorization, then use `orchestrator/_common/safe_tree.py::read_regular_file` with a proposed shared 16 KiB budget matching `E/observer.py::EVIDENCE_LIMIT`. Only an underlying `ENOENT` records a missing marker. Persist ordered paths, contracts, digests and immutable bytes before invoking the activation’s exclusive, initially fresh tool-free session. Pin its profile and restrict input to frozen instructions, snapshots and prior checks.
- [x] Bind each outcome to its snapshot and validated turn receipt, omitting the turn for missing evidence. Anchor the next deadline at settlement. Extend the immutable machine context on guard success. Include the release in checked inputs at `_perform` even without operands, through `_call`, nested groups and nested guards. Preserve it on the result. Restore context on exit. Contrast a consuming caller with a discarding caller. Keep strict argument evaluation and ordinary `_if` identities. Verify the restricted result channel without tool access. Validate release dependencies on replay, reuse and edit preview. Test nested guards with both proofs inside and just the outer proof after the inner result is discarded. Compare reload and replay when a guard surrounds a whole group or sits in only one branch. Show authorized readers condition, last decision, deadline and remaining checks through `views.py`, projecting into L2 when present. Hide evidence bytes.
- [x] Refuse interactive input, delegation, ambient reads and unverifiable profiles before launch. Verify missing files exhaust the cap without a turn or final sleep. Repeat the selector with `tests/test_workflow_evaluated_{control,loops}.py`. Expect PASS, including unchanged dependencies on ordinary branches.
- [x] Commit with `git commit -m "feat(runtime): bind contingent dispatch to frozen wait decisions"`.

**Evidence** — The first guarded execution had no dispatch. At `86606ebb2`
and `9703f5c47` the writer bound a frozen snapshot to a checked Pi
turn and the body to its release. The integrated selector passed
566 tests. Independent review found a conditional that jumped past
the guard, a missing session-continuity check and two corruption
tests that moved journal offsets. The coordinator reproduced the
compiler error in three nested forms. `8d53c31df` fixed the local
returns, rejected divergent or non-advancing native history, and
verified clean round trips before each targeted mutation. Re-review
approved. Both modules collected 152 tests. 49 focused and 449 related
tests passed. Six direct and nested probes then compiled successfully.
The existing input and reuse paths in `runtime.py` and `agent_turns.py`
carry the dependency and predicate operands.

Against `7b13da4f4` the generated, scope, interaction and group corpora
had no unexplained changes, and the four historical identities stayed
fixed. All 204 timing cases kept their compiler outcomes, digests and
sites. Exactly 108 guard cases gained a deadline, with 12 periodic
cases still awaiting scheduling. No increase in Ruff F or C901 at 12.
At `4ad947bac`, 242 merged guard, deadline, session, compiler and CLI
smoke tests passed. The one-slot public trial held publication on
false, captured changed bytes, published once on true and replayed
without the file or a new turn. See the [separate installed check](2026-12-26-live-provider-compatibility.md#predicate-checks-under-the-public-writer).

### Task 4. Settle periodic visits

**Files** — Create `tests/test_live_every.py`. Modify `tests/workflow_evaluated_timing_helpers.py`, `E/{timing,parallel,live_interaction,memo_reducer_timing,agent_turns,observer,machine,runtime,replay,resume_prefix,rebase,views}.py`, `docs/lisp_workflow_drafting_guide.md` and `docs/capability_status_matrix.md`.

**Interfaces** — Consume L1’s writer method `offer_steer(target: TurnKey, payload: Steer) -> Decision`. Return ordered integer ordinal and slot with `COMPLETED(text String)`, `ACKNOWLEDGED`, `EXPIRED`, `FAILED(code String)` or `CANCELLED`.

- [x] Script an idle first slot, overlap, starvation, downtime and closure during review. Use shadowed names in two concurrent activations, crashing after send before acknowledgement on one. Retry another source during review.

```python
def test_visits(tmp_path):
    t = exercise(tmp_path, "slots")
    assert t["starts"] == [(1, 1), (2, 5)]
    assert t["outcomes"] == ["FAILED", "CANCELLED"]
    assert t["late_commits"] == 1 and t["offers"] == []

def test_targets(tmp_path):
    t = exercise(tmp_path, "shadow")
    assert len(set(t["targets"])) == 2
    assert len(t["offers"]) == 2 and set(t["offers"]) == set(t["targets"])
    assert t["resends"] == 0 and t["unknown_blocks_join"]

def test_retry_during_review(tmp_path):
    t = exercise(tmp_path, "superseded")
    assert t["outcomes"] == ["EXPIRED"] and t["retry_offers"] == []
```

- [x] Run `pytest -q tests/test_live_every.py`. Expect missing periodic scheduling.
- [x] Anchor at source entry across retries. Skip busy, missed and unavailable slots. Atomically freeze the bounded observation with omissions and recovery gaps, group and source activation, timer site, slot, ordinal and exact target before review. Consume budget on every start, meter each attempt, enforce timeout and cost caps, expire missing or stale targets and journal before send.
- [x] Prioritize closure. Revoke, cancel, reap and settle without a final tick. Retain valid late turns once. Preserve source failure and saved siblings. Reconcile interrupted visits and send-before-ack crashes from receipts. Only proven intact monitor failures are advisory. Block join on corruption, uncertain ownership or unknown delivery.
- [x] Repeat the selector with `tests/test_workflow_evaluated_observer{,_cli,_resume,_scope}.py`. Expect PASS. Exercise public run, report and resume with stand-ins, including zero replay dispatches. Record unavailable capabilities.
- [x] If L4 Task 6 is present, include the [combined CLI scenario](2026-12-26-live-workflows-roadmap.md#combined-acceptance) in this batch.
- [x] Commit with `git commit -m "feat(runtime): settle periodic visits against their original targets"`.

**Evidence** — `18a340ee4` introduced visits on the writer’s scheduler. One integration run failed the superseded-responder test. `6bb7bf7a8` now exercises both writer orderings and their distinct receipts. Review found that a recovered literal steer could pick up an unrelated result, that a changed monitor value could retain a stale digest, and that busy and interrupted visits needed direct coverage. `5b1543472` also handles surrounding whitespace in checked Boolean replies. The reviewer accepted the corrections. Both timing modules collected and passed 59 cases, and 419 integration cases passed. A coordinator replay independently rejected a changed value and admitted one body for a padded true reply. Both guide examples ran with stand-ins, including no available review slot, two acknowledged steering visits and review without steering. Reports and replay retained the decisions without relaunch. All 204 generated timing outcomes matched the prior readback, including 108 guards and 12 timers. The compiler comparison also preserved the 220 generated cases, 36 shadowing cases, 80 group cases and 58 exports. No installed periodic skill is claimed here. The combined CLI scenario belongs to the later edit publication batch.

### Task 5. Gate optional skill actions

**Files** — Modify `F/timing.py`, `C/check_timing.py`, `E/{live_interaction,agent_turns,agent_turn_recovery,live_profiles,live_routing,live_protocol,memo_reducer_live,timing}.py`, `orchestrator/providers/{types,executor,bundled/live_codex,bundled/adapter,bundled/store}.py`, `specs/{providers,state,security}.md`, `tests/workflow_evaluated_timing_helpers.py`, `tests/test_live_every.py` and the related closed-path native fixtures and transport tests. Include command binding and rechecking in the compiler, evaluator, journal or adapter wherever the action crosses those boundaries.

**Interfaces** — Tasks 1–4 ship plain actions independently. Extend `Steer` and checker turns with the [headless command syntax](../design/workflow_lisp_frontend_specification.md#native-provider-commands), keeping the static token separate from the optional `String` argument.

- [x] Exercise stand-ins supporting just one live action and an unsafe multiline transport.

```python
def test_skill_modes(tmp_path):
    t = exercise(tmp_path, "skills")
    assert t["start_only"] == [("/skill:consistency-quality-pass", "focus")]
    assert t["steer_only"] == ["ACKNOWLEDGED"]
    assert t["wrong_mode_sends"] == t["injection_sends"] == 0
```

- [x] Run `pytest -q tests/test_live_every.py -k skill`. Expect missing skill support.
- [x] Keep token and data separate. Enforce read-only monitor and checker profiles. Check native start and steer independently at preflight and dispatch. Require the [L5 Tasks 1–2](2026-12-26-live-results-plan.md#task-2-recover-one-native-append) correlation and terminal proofs for starts and exact-turn acknowledgement for steering. Reject injection, ambiguous transports, headless-only support and simulated keystrokes.
- [x] Follow the [installed protocol results](2026-12-26-live-provider-compatibility.md#installed-codex-01800-result). For a read-only checker, exercise a Codex skill start using a unique enabled skill with no tool dependencies, registered explicitly in a confined directory. Keep the static skill and the argument separate up to the adapter. Test a substituted skill, unsafe argument, missing receipt, new key after restart and offline replay. A native mention alone may arrive without the skill body. Require positive evidence before enabling that mode. Codex 0.180.0 failed both steer variants. Keep that action closed on Codex, including when native skill start is available. Demonstrate separate capability gates with stand-ins. Leave installed checks to the coordinator and the compatibility ledger.
- [x] Repeat the complete module and expect PASS.
- [x] Commit with `git commit -m "feat(providers): gate live skill starts and steers independently"`.

**Evidence** — `2e61c98d1` added separate native start and steer checks through the managed executor and bridge. The ordinary provider adapter remains on the headless path. 52 periodic tests passed. Two 764-case integration runs each failed once. The pending-turn case refused the writer lock and the other failure involved a live answer. Both passed on serial rerun. The coordinator reproduced a global lock-list omission independently and tracks its correction with the writer.

Independent review found the checker-only profile could label a lead or ordinary turn and a lost receipt and prompt could turn an actual completion into a preparation failure. `b6dce4c96` fixes both. Nine direct regressions and 343 integration tests passed. Coordinator checks confirmed that recovery retained the pending journal and sent nothing, and that direct and helper lead substitutions both refused. A crash after directory creation and before receipt publication now needs investigation. The reviewer approved. The [guide](../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument) passed with a quick draft, two focus choices from a Pi reviewer, a fixed argument and no argument on stand-ins. Replay added no calls. At `2a03e37dc` two [installed Codex checker turns](2026-12-26-live-provider-compatibility.md#periodic-checker-through-the-public-cli) produced the body-only result and preserved native and journal bytes across replay. Native skill steering remains unavailable. All three CI differential sets matched `7b13da4f4`, as did the 204 timing cases.

## Integrated verification

The independent plan review identified gaps in public progress,
cancellation between monitor calls, exclusive reviewer use and the
effective Pi timeout. `7606ab12a` preserves the restricted observation
boundary, checks source closure before admitting another monitor,
isolates the guard from the lead and limits Pi to 600 seconds. Dry runs
also show the actual timing role and checked contract. The new cases
passed alongside 343 integration checks and 187 closed-program checks.
Re-review approved. A concurrent run also exposed an ambiguous synthetic
run ID in the timing and version 1 observation fixtures. `6a1537361`
gives them distinct IDs and preserves the production process checks.
A held sibling and 329 companion cases passed.

Against `7b13da4f4`, the generated checks at `2728b4174` included 220
programs (205 admitted, 136 evaluated), 36 additional accepted cases
and 80 scoped cases (70 accepted, 50 replayed). The three CI compiler
files had no changed base outcomes on Python 3.15.3. The 58 retained
exports kept 12 successes, 46 refusals and 40 checked calls. All 2,245
protected files matched, including the 98 release fixtures. The timing
comparison kept all 204 outcomes, including 108 guards and 12 timers
accepted. The subsequent fixture-only change left that compiler intact.

The [periodic](../lisp_workflow_drafting_guide.md#178-review-a-named-branch-at-intervals)
and [skill](../lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument)
examples passed eight public CLI scenarios using closed stand-ins. Quick
drafts had no visits. Completed visits with a fixed or omitted argument
needed no Pi reviewer. Text steering was acknowledged only on the
selected attempt. Each replay left reports, journals and launch counts
unchanged. The scoped and timed design fragments passed dry runs with
typed declarations around them. The [compatibility ledger](2026-12-26-live-provider-compatibility.md)
records the separate installed evidence. Native skill steering stays
disabled.

At `b10f3d399`, `pytest -q -n 16 --dist=worksteal --sample 10` passed
3,080 tests and skipped 89 with seed 292895. The first full run caught
an outdated exhaustive traversal fixture. At `6629221a5` the fixture
classified `WhenReadyExpr` and checked the predicate, first check,
later check and body order. All 216 focused checks passed. Seed 363762
passed 3,065 tests with 97 skips. Two subsequent suite failures came
from test setup. The retry selector could observe a bound turn before
its question. The simulated stop budget expired in a real checkpoint
helper before the fake stop. `1f5098305` waits for the question on the
same turn and isolates that simulated deadline. The three failing cases
including both attachment modes passed, followed by all 90 tests in the
affected modules. The next sample passed 3,020 and skipped 99 with seed
370274. Ruff F and C901 at 12 found no new or increased findings.

At `1f5098305`, `python -m scripts.ci.checks release` on CPython
3.11 ran the unsampled suite in 20m43s with 30,857 passing, 1,022 skipped
and two expected failures. The release summary groups the latter two
with skips. The full, core and Pi packages each passed clean wheel and
sdist installation, dependency, import and CLI compile checks. All ten
frozen recovery cases passed. These local checks use closed provider
stand-ins. The [separate installed probes](2026-12-26-live-provider-compatibility.md)
bound the claims about native commands and steering. No package was published.
